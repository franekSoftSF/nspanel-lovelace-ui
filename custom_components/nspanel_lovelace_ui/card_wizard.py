"""Card wizard of the editor: ready cards from devices and scripts.

The wizard only writes ordinary configuration (the cards it returns are added to the editor and saved
with "Save" like any other change). It never creates or changes anything in Home Assistant: no scripts,
no helpers, no service calls. Buttons for actions use the existing service.<domain>.<action> items with
static data; a Start/Pause pair shows one of the two by the state of its status entity.
"""
from __future__ import annotations

import re
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers.service import async_get_cached_service_description
from homeassistant.helpers.template import Template
from homeassistant.helpers.translation import async_get_translations

MAX_NAME = 30  # longer names do not fit on the panel's buttons
PATTERNS = ("scripts", "vacuum", "lights", "covers", "climate", "media", "alarm")
SINGLE_CARD = {"climate": ("climate", "cardThermo"), "media": ("media_player", "cardMedia"),
               "alarm": ("alarm_control_panel", "cardAlarm")}
# Vacuum buttons by supported_features (VacuumEntityFeature): action, feature bit, icon.
VACUUM_BUTTONS = (("start", 8192, "mdi:play"), ("pause", 4, "mdi:pause"), ("stop", 8, "mdi:stop"),
                  ("return_to_base", 16, "mdi:home-import-outline"), ("clean_spot", 1024, "mdi:target-variant"),
                  ("locate", 512, "mdi:map-marker-radius"))
# Short labels: a grid button shows about 12 characters. Other languages get Home Assistant's own
# (longer) names of the actions, at most MAX_NAME characters.
VACUUM_NAMES = {
    "en": {"start": "Start", "pause": "Pause", "stop": "Stop", "return_to_base": "Dock", "clean_spot": "Spot",
           "locate": "Locate"},
    "pl": {"start": "Start", "pause": "Pauza", "stop": "Stop", "return_to_base": "Do bazy", "clean_spot": "Miejscowo",
           "locate": "Zlokalizuj"},
}
TITLES = {"scripts": {"en": "Scripts", "pl": "Skrypty"}, "lights": {"en": "Lights", "pl": "Światła"},
          "covers": {"en": "Covers", "pl": "Rolety"}}


def slots(model: str, layout: str) -> int:
    """How many items a page shows: grid 8 (US portrait 9), list 4 (US portrait 6)."""
    if layout == "grid":
        return 9 if model == "us-p" else 8
    return 6 if model == "us-p" else 4


def short(name: Any) -> str:
    text = " ".join(str(name or "").split())
    return text if len(text) <= MAX_NAME else text[:MAX_NAME - 1].rstrip() + "…"


def _name(hass: HomeAssistant, entity_id: str) -> str:
    state = hass.states.get(entity_id)
    return short(state.attributes.get("friendly_name") if state else entity_id) or entity_id


def _entities(hass: HomeAssistant, domain: str) -> list[dict[str, Any]]:
    return [{"entity": state.entity_id, "name": _name(hass, state.entity_id)}
            for state in sorted(hass.states.async_all(domain), key=lambda s: s.entity_id)]


def _area_entities(hass: HomeAssistant, area_id: str, domain: str) -> list[str]:
    """Entities of an area, also through their device (as the area_entities template)."""
    found = Template("{{ area_entities(area) | list }}", hass).async_render({"area": area_id})
    ids = found if isinstance(found, list) else []
    return sorted(entity for entity in ids if str(entity).startswith(f"{domain}.") and hass.states.get(entity))


async def _script_fields(hass: HomeAssistant) -> dict[str, dict[str, Any]]:
    """Fields of each script, from the description its entity registers for its action."""
    fields = {}
    for entity_id in hass.states.async_entity_ids("script"):
        description = async_get_cached_service_description(hass, "script", entity_id.split(".", 1)[1]) or {}
        fields[entity_id] = description.get("fields") or {}
    return fields


async def async_options(hass: HomeAssistant) -> dict[str, Any]:
    """What the wizard can offer in this Home Assistant."""
    fields = await _script_fields(hass)
    scripts = []
    for row in _entities(hass, "script"):
        required = [{"key": key, "name": str(spec.get("name") or key), "required": bool(spec.get("required")),
                     "default": spec.get("default", spec.get("example", ""))}
                    for key, spec in fields.get(row["entity"], {}).items() if isinstance(spec, dict)]
        scripts.append({**row, "fields": [field for field in required if field["required"]]})
    vacuums = []
    for row in _entities(hass, "vacuum"):
        features = int(hass.states.get(row["entity"]).attributes.get("supported_features") or 0)
        vacuums.append({**row, "buttons": [action for action, bit, _ in VACUUM_BUTTONS if features & bit]})
    areas = []
    for area in sorted(ar.async_get(hass).async_list_areas(), key=lambda a: a.name.lower()):
        counts = {domain: len(_area_entities(hass, area.id, domain)) for domain in ("light", "cover")}
        areas.append({"id": area.id, "name": area.name, "lights": counts["light"], "covers": counts["cover"]})
    return {"patterns": list(PATTERNS), "scripts": scripts, "vacuums": vacuums, "areas": areas,
            "covers": _entities(hass, "cover"), "climate": _entities(hass, "climate"),
            "media": _entities(hass, "media_player"), "alarm": _entities(hass, "alarm_control_panel")}


def _language(hass: HomeAssistant, request: dict[str, Any]) -> str:
    """The language of the user in the editor, else the one of Home Assistant."""
    return str(request.get("language") or hass.config.language or "en")


async def _vacuum_names(hass: HomeAssistant, language: str) -> dict[str, str]:
    """Names of the vacuum actions in the language of the user."""
    if (own := VACUUM_NAMES.get(language.split("-")[0])) is not None:
        return own
    texts = await async_get_translations(hass, language, "services", ["vacuum"])
    return {action: short(texts.get(f"component.vacuum.services.{action}.name") or name)
            for action, name in VACUUM_NAMES["en"].items()}


def _title(language: str, pattern: str) -> str:
    return TITLES[pattern].get(language.split("-")[0], TITLES[pattern]["en"])


def _key(title: str, taken: set[str]) -> str:
    base = re.sub(r"[^a-z0-9]+", "_", title.lower()).strip("_") or "card"
    key, number = base, 2
    while key in taken:
        key, number = f"{base}_{number}", number + 1
    taken.add(key)
    return key


def _pages(title: str, kind: str, groups: list[list[dict[str, Any]]], per_page: int,
           taken: set[str]) -> list[dict[str, Any]]:
    """Cards of at most per_page visible items; a group (Start/Pause) takes one place and is not split."""
    pages: list[list[dict[str, Any]]] = [[]]
    used = 0
    for group in groups:
        if used >= per_page:
            pages.append([])
            used = 0
        pages[-1].extend(group)
        used += 1
    cards = []
    for number, items in enumerate(pages, 1):
        if not items:
            continue
        name = title if len(pages) == 1 else short(f"{title} {number}/{len(pages)}")
        cards.append({"type": kind, "title": name, "key": _key(name, taken), "entities": items})
    return cards


async def async_build(hass: HomeAssistant, request: dict[str, Any], model: str, taken_keys: list[str]) -> list[dict]:
    """Cards for one pattern of the wizard."""
    pattern = request["pattern"]
    chosen = [entity for entity in request.get("entities") or [] if hass.states.get(entity)]
    taken = set(taken_keys)
    grid, rows = slots(model, "grid"), slots(model, "list")
    if pattern in SINGLE_CARD:
        domain, kind = SINGLE_CARD[pattern]
        return [{"type": kind, "title": _name(hass, entity), "key": _key(_name(hass, entity), taken), "entity": entity}
                for entity in chosen if entity.startswith(f"{domain}.")]
    if pattern == "scripts":
        fields = await _script_fields(hass)
        data = request.get("data") or {}
        groups = []
        for entity in (e for e in chosen if e.startswith("script.")):
            required = [key for key, spec in fields.get(entity, {}).items() if isinstance(spec, dict) and spec.get("required")]
            if required:  # a script with required fields needs them: call it as an action with data
                values = data.get(entity) or {}
                groups.append([{"entity": f"service.script.{entity.split('.', 1)[1]}", "name": _name(hass, entity),
                                "icon": "mdi:script-text-play", "status": entity,
                                "data": {key: values.get(key, "") for key in required}}])
            else:
                item = {"entity": entity}
                state = hass.states.get(entity)
                if len(str(state.attributes.get("friendly_name") or "")) > MAX_NAME:
                    item["name"] = _name(hass, entity)
                groups.append([item])
        return _pages(request.get("title") or _title(_language(hass, request), "scripts"), "cardGrid", groups, grid, taken)
    if pattern == "vacuum":
        names = await _vacuum_names(hass, _language(hass, request))
        cards = []
        for entity in (e for e in chosen if e.startswith("vacuum.")):
            features = int(hass.states.get(entity).attributes.get("supported_features") or 0)
            button = {action: {"entity": f"service.vacuum.{action}", "name": names[action], "icon": icon,
                               "status": entity, "data": {"entity_id": entity}}
                      for action, bit, icon in VACUUM_BUTTONS if features & bit}
            groups: list[list[dict[str, Any]]] = [[{"entity": entity}]]
            if "start" in button and "pause" in button:  # one place: Start, or Pause while cleaning
                groups.append([{**button.pop("start"), "state_not": "cleaning"}, {**button.pop("pause"), "state": "cleaning"}])
            groups.extend([item] for item in button.values())
            cards.extend(_pages(_name(hass, entity), "cardGrid", groups, grid, taken))
        return cards
    domain = "light" if pattern == "lights" else "cover"
    if request.get("area"):
        area = ar.async_get(hass).async_get_area(request["area"])
        chosen = _area_entities(hass, request["area"], domain) if area else []
        title = area.name if area else _title(_language(hass, request), pattern)
    else:
        chosen = [entity for entity in chosen if entity.startswith(f"{domain}.")]
        title = _title(_language(hass, request), pattern)
    return _pages(request.get("title") or title, "cardEntities", [[{"entity": entity}] for entity in chosen], rows, taken)
