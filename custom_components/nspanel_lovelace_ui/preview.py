"""Card preview of the editor: the same code that draws the cards for the panel, with a model as output.

The card from the editor (not saved yet) is built and rendered by backend/ha_cards.py exactly like for
a panel, but against a PreviewSource instead of the bridge, and its messages are read back into a model
that the editor draws (frontend/panel-layout.json has the positions). Nothing is sent anywhere, and a
PreviewSource has no way to call a Home Assistant action.

Runs on the event loop; warm_up() loads the translations in the executor first.
"""
from __future__ import annotations

from copy import deepcopy
from functools import lru_cache
import logging
import re
from types import SimpleNamespace
from typing import Any

from homeassistant.core import HomeAssistant, State, valid_entity_id
from homeassistant.exceptions import HomeAssistantError, TemplateError
from homeassistant.helpers.template import Template
from homeassistant.util import dt as dt_util

from .backend.libs import home_assistant as bridge
from .backend.libs.helper import template_of
from .runtime import panel_settings

_LOGGER = logging.getLogger(__name__)

LAYOUT_CARDS = ("cardEntities", "cardGrid", "cardQR")  # drawn at the display's own positions
PASSWORD_DOTS = "••••••••"
_ICON_TEMPLATE_NAME = re.compile(r"mdi:[a-z0-9-]+")


@lru_cache(maxsize=1)
def _icon_names() -> dict[str, str]:
    """Panel font character -> MDI name Home Assistant's frontend knows (aliases only as a fallback)."""
    from .backend.libs.icon_mapping import icons  # noqa: PLC0415 - large
    from .editor_schema import icon_picker  # noqa: PLC0415

    names = {char: name for name, char in icons.items()}
    names.update({icons[row[0]]: row[0] for row in icon_picker()["icons"] if row[0] in icons})
    return names


@lru_cache(maxsize=16)
def warm_up(locale: str) -> None:
    """Blocking: load what rendering reads from files, so that it can run on the event loop."""
    import datetime  # noqa: PLC0415

    import babel.dates  # noqa: PLC0415

    from .backend import panel  # noqa: F401, PLC0415
    from .backend.libs.localization import get_translation  # noqa: PLC0415

    _icon_names()
    for name in (locale, "en_US"):
        get_translation(name, "frontend.ui.card.button.press")
    try:
        babel.dates.format_datetime(datetime.datetime.now(), "EEEE d MMMM", locale=locale)
    except Exception:  # noqa: BLE001 - an unknown locale is reported by the preview itself
        _LOGGER.debug("No date formats for locale %s", locale)


# --- simulation: states that exist only in the preview ---------------------------------------------

ON_OFF = ("on", "off")
UNSET = ("unknown", "unavailable")
# Standard states of a domain (Home Assistant's own state constants).
DOMAIN_STATES: dict[str, tuple[str, ...]] = {
    **dict.fromkeys(("script", "automation", "switch", "light", "input_boolean", "binary_sensor", "fan", "siren",
                     "remote", "humidifier", "group", "schedule", "update", "calendar"), ON_OFF),
    "cover": ("open", "closed", "opening", "closing"),
    "valve": ("open", "closed", "opening", "closing"),
    "media_player": ("off", "on", "idle", "playing", "paused", "standby", "buffering"),
    "timer": ("idle", "active", "paused"),
    "lock": ("locked", "unlocked", "locking", "unlocking", "jammed", "open", "opening"),
    "vacuum": ("cleaning", "docked", "idle", "paused", "returning", "error"),
    "lawn_mower": ("mowing", "docked", "paused", "returning", "error"),
    "alarm_control_panel": ("disarmed", "armed_home", "armed_away", "armed_night", "armed_vacation",
                            "armed_custom_bypass", "pending", "arming", "disarming", "triggered"),
    "person": ("home", "not_home"),
    "device_tracker": ("home", "not_home"),
    "sun": ("above_horizon", "below_horizon"),
    "weather": ("sunny", "clear-night", "partlycloudy", "cloudy", "fog", "rainy", "pouring", "snowy", "snowy-rainy",
                "hail", "lightning", "lightning-rainy", "windy", "windy-variant", "exceptional"),
}
# The states of these come from an attribute of the entity.
OPTIONS_ATTRIBUTE = {"select": "options", "input_select": "options", "climate": "hvac_modes",
                     "water_heater": "operation_list", "sensor": "options"}
NUMBER_DOMAINS = ("number", "input_number", "counter")
TIME_DOMAINS = ("scene", "button", "input_button", "event", "notify", "text_input")  # state = last use
_ENTITY_IN_TEXT = re.compile(r"(?<![\w.])([a-z][a-z0-9_]*\.[a-z0-9_]+)(?![\w(])")


class _States:
    """The state machine with some states replaced; only what templates and the cards read."""

    def __init__(self, states: Any, overlay: dict[str, State]) -> None:
        self._states, self._overlay = states, overlay

    def get(self, entity_id: str) -> State | None:
        return self._overlay.get(entity_id.lower()) if entity_id.lower() in self._overlay else self._states.get(entity_id)

    def async_all(self, domain_filter: Any = None) -> list[State]:
        states = {state.entity_id: state for state in self._states.async_all(domain_filter)}
        domains = None if domain_filter is None else (
            {domain_filter} if isinstance(domain_filter, str) else set(domain_filter))
        states.update({entity_id: state for entity_id, state in self._overlay.items()
                       if domains is None or state.domain in domains})
        return list(states.values())

    def async_entity_ids(self, domain_filter: Any = None) -> list[str]:
        return [state.entity_id for state in self.async_all(domain_filter)]

    def async_entity_ids_count(self, domain_filter: Any = None) -> int:
        return len(self.async_all(domain_filter))

    def __getattr__(self, name: str) -> Any:
        return getattr(self._states, name)


class _TemplateHass:
    """Home Assistant as templates of a simulation see it: the same, but with the simulated states.

    Templates keep their environment in hass.data, and the environment remembers its hass, so this
    one gets its own copy of data without the environments.
    """

    def __init__(self, hass: HomeAssistant, states: _States) -> None:
        self._hass = hass
        self.states = states
        self.data = {key: value for key, value in hass.data.items() if not str(key).startswith("template.environment")}

    def __getattr__(self, name: str) -> Any:
        return getattr(self._hass, name)


def simulated_states(hass: HomeAssistant, simulation: dict[str, Any] | None) -> dict[str, State]:
    """{entity_id: {"state": ..., "attributes": {...}}} -> states; attributes default to the real ones."""
    now = dt_util.utcnow()
    states = {}
    for entity_id, value in (simulation or {}).items():
        entity_id = str(entity_id).lower()
        if not valid_entity_id(entity_id) or not isinstance(value, dict):
            continue
        real = hass.states.get(entity_id)
        attributes = value.get("attributes")
        if not isinstance(attributes, dict):
            attributes = dict(real.attributes) if real else {}
        try:
            states[entity_id] = State(entity_id, str(value.get("state", ""))[:255], attributes,
                                      last_changed=now, last_updated=now)
        except HomeAssistantError:
            continue
    return states


class PreviewSource:
    """States and templates for a preview; records what was used and what failed."""

    def __init__(self, hass: HomeAssistant, simulation: dict[str, Any] | None = None) -> None:
        self.real = hass
        self.overlay = simulated_states(hass, simulation)
        self.states = _States(hass.states, self.overlay) if self.overlay else hass.states
        self.hass = _TemplateHass(hass, self.states) if self.overlay else hass
        self.sensor_display_precision = bridge.sensor_display_precision
        self.entities: set[str] = set()  # read by the card or by one of its templates
        self.results: dict[str, Any] = {}  # template (without ha:) -> result
        self.errors: dict[str, str] = {}  # template -> message
        self.domains: set[str] = set()  # a template read all states of these domains
        self.all_states = False  # a template read all states
        self.has_time = False  # a template result depends on the time (now(), today_at, ...)

    def get_entity_data(self, entity_id: str) -> dict[str, Any] | None:
        if not isinstance(entity_id, str):
            return None
        self.entities.add(entity_id)
        state = self.states.get(entity_id)
        return None if state is None else bridge.state_to_dict(state)

    def cache_template(self, template: str, displayed_entity_id: str | None = None) -> bool:  # noqa: ARG002
        return True

    def get_template(self, template: str, displayed_entity_id: str | None = None) -> Any:  # noqa: ARG002
        text = template.removeprefix("ha:")
        if text in self.results:
            return self.results[text]
        result = None
        try:
            info = Template(text, self.hass).async_render_to_info()
            self.entities |= info.entities
            self.domains |= info.domains | info.domains_lifecycle
            self.all_states |= info.all_states or info.all_states_lifecycle
            self.has_time |= info.has_time
            result = info.result()
        except TemplateError as err:
            self.errors[text] = str(err)
        self.results[text] = result
        return result

    def get_forecast(self, entity_id: str, forecast_type: str) -> dict:
        self.entities.add(entity_id)
        return bridge.get_forecast(entity_id, forecast_type)

    def get_history(self, *_args: Any) -> list:
        return []  # charts are not drawn in the preview


class _Messages:
    """Takes the place of the message queue to the panel."""

    def __init__(self) -> None:
        self.last: dict[str, str] = {}  # command -> its data

    def put(self, message: tuple[str, str], *_args: Any) -> None:
        command, _, data = message[1].partition("~")
        self.last[command] = data


def _entity_ok(value: Any) -> bool:
    return isinstance(value, dict) and isinstance(value.get("entity"), str) and (
        value["entity"] == "delete" or ("." in value["entity"] and not value["entity"].endswith(".")))


def _clean(card: Any) -> dict[str, Any]:
    """A copy the backend can build: rows that are not filled in yet keep their place, empty."""
    card = deepcopy(card) if isinstance(card, dict) else {}
    if "entities" in card:
        rows = card["entities"] if isinstance(card["entities"], list) else []
        card["entities"] = [row if _entity_ok(row) else {"entity": "delete"} for row in rows]
    for key in ("statusIcon1", "statusIcon2"):
        if key in card and not _entity_ok(card[key]):
            del card[key]
    if "entity" in card and not _entity_ok(card):
        del card["entity"]
    return card


def _panel_class():
    from .backend.panel import LovelaceUIPanel  # noqa: PLC0415 - loads Babel (see warm_up)

    class PreviewPanel(LovelaceUIPanel):
        """Just enough of a panel to render one card: no subscriptions, no page, no messages out."""

        ha = None

        def __init__(self, settings: dict[str, Any], source: PreviewSource) -> None:  # no super().__init__
            self.ha = source
            self.settings = settings
            self.model = settings.get("model", "eu")
            self.temp_unit = settings.get("temp_unit", "celsius")
            self.msg_out_queue = _Messages()
            self.sendTopic = "preview"
            self.display_version = None  # font icons: the colour pictures are in the firmware
            self.current_card = None
            self.titles: dict[str, str] = {}

        def searchCard(self, iid: str):  # noqa: N802
            return SimpleNamespace(title=self.titles[iid]) if iid in self.titles else None

    return PreviewPanel


def _icon(text: str) -> tuple[list[dict[str, str]], int | None]:
    """Icon field -> parts ({"icon": mdi name} or {"text": ...}) and the font index ("...¬8")."""
    font = None
    if len(text) >= 2 and text[-2] == "¬" and text[-1].isdigit():
        font, text = int(text[-1]), text[:-2]
    names = _icon_names()
    parts: list[dict[str, str]] = []
    for char in text:
        if char in names:
            parts.append({"icon": names[char]})
        elif parts and "text" in parts[-1]:
            parts[-1]["text"] += char
        else:
            parts.append({"text": char})
    return parts, font


def _colour(value: str) -> str | None:
    from .editor_schema import _hex  # noqa: PLC0415

    return _hex(int(value)) if value.isdigit() else None


def _items(fields: list[str]) -> list[dict[str, Any]]:
    """Groups of six fields (type, id, icon, colour, name, value) as the display reads them."""
    items = []
    for start in range(0, len(fields) - 5, 6):
        kind, ident, icon, colour, name, value = fields[start:start + 6]
        if kind in ("", "delete"):
            items.append({"kind": "delete"})
            continue
        parts, font = _icon(icon)
        if ident == "iText.wifi_password":
            value = PASSWORD_DOTS
        item = {"kind": kind, "icon": parts, "font": font, "color": _colour(colour), "name": name, "value": value}
        if kind == "shutter":  # up | stop | down | enable or disable for each
            flags = (value.split("|") + [""] * 6)[:6]
            item["buttons"] = [{"icon": _icon(char)[0], "enabled": flag == "enable"}
                               for char, flag in zip(flags[:3], flags[3:], strict=True)]
            item["value"] = ""
        items.append(item)
    return items


def _padded(text: str) -> list[str]:
    fields = text.split("~")
    return fields + [""] * (-len(fields) % 6)


def _record(entity: Any, outputs: dict[int, str], index: int) -> None:
    render = entity.render

    def _render(*args: Any, **kwargs: Any) -> str:
        outputs[index] = render(*args, **kwargs)
        return outputs[index]

    entity.render = _render


def _fields_with_templates(value: Any, path: list) -> list[tuple[list, str]]:
    """(path, template) of every template in a card, at any depth."""
    if isinstance(value, dict):
        return [hit for key, item in value.items() for hit in _fields_with_templates(item, [*path, key])]
    if isinstance(value, list):
        return [hit for index, item in enumerate(value) for hit in _fields_with_templates(item, [*path, index])]
    template = template_of(value)
    if template is None and path and path[-1] == "state_template" and isinstance(value, str) and value:
        template = value
    return [(path, template.removeprefix("ha:"))] if template else []


def _rgb(result: Any) -> str | None:
    from .backend.ha_colors import _normalize_rgb  # noqa: PLC0415

    rgb = _normalize_rgb(result) if result not in (None, "") else None
    return "#{:02x}{:02x}{:02x}".format(*rgb) if rgb else None


def check_template(hass: HomeAssistant, text: str, field: str,
                   simulation: dict[str, Any] | None = None) -> dict[str, Any]:
    """The template editor: result, error, used entities of one field's value (simulated states too)."""
    from .backend.config_schema import icon_known  # noqa: PLC0415

    template = template_of(text)
    if template is None:
        return {"template": False, "result": text, "entities": [], "has_time": False}
    source = PreviewSource(hass, simulation)
    result = source.get_template(template)
    body = template.removeprefix("ha:")
    out: dict[str, Any] = {"template": True, "result": _json_safe(result), "entities": sorted(source.entities),
                           "has_time": source.has_time}
    if body in source.errors:
        out["error"] = source.errors[body]
    elif problem := _problem(field, result):
        out["problem"] = problem
    if field == "color" and (rgb := _rgb(result)):
        out["swatch"] = rgb
    if field == "icon" and isinstance(result, str) and _ICON_TEMPLATE_NAME.fullmatch(result.strip()) \
            and icon_known(result.strip()):
        out["icon"] = result.strip()
    return out


def _problem(key: Any, result: Any) -> str | None:
    """A template that works but gives something the panel cannot use in this field."""
    from .backend.config_schema import icon_known  # noqa: PLC0415
    from .backend.ha_colors import _normalize_rgb  # noqa: PLC0415

    if result in (None, ""):
        return None  # "nothing" means the default
    if key == "color" and _normalize_rgb(result) is None:
        return "template_color"
    if key == "icon" and isinstance(result, str) and _ICON_TEMPLATE_NAME.fullmatch(result.strip()) \
            and not icon_known(result):
        return "template_icon"
    return None


def templates(card: Any, source: PreviewSource) -> list[dict[str, Any]]:
    """Result or error of every template field the preview used."""
    rows = []
    for path, text in _fields_with_templates(card, []):
        if text not in source.results or "password" in path:
            continue
        result = source.results[text]
        row: dict[str, Any] = {"path": path, "result": _json_safe(result)}
        if path[-1] == "color" and (rgb := _rgb(result)):
            row["swatch"] = rgb
        if text in source.errors:
            row["error"] = "template_error"
            row["detail"] = source.errors[text]
        elif problem := _problem(path[-1], result):
            row["error"] = problem
            row["detail"] = str(result)
        rows.append(row)
    return rows


def locale_of(config: dict[str, Any], panel_name: str) -> str:
    return _settings(config, panel_name, "UTC")["locale"]


def _settings(config: dict[str, Any], panel_name: str, time_zone: str) -> dict[str, Any]:
    panel = (config.get("nspanels") or {}).get(panel_name) if isinstance(config.get("nspanels"), dict) else None
    panel = panel if isinstance(panel, dict) else {}
    settings = panel_settings({**{k: v for k, v in config.items() if v is not None}, "nspanels": {
        panel_name: {k: v for k, v in panel.items() if v is not None}}}, time_zone)[panel_name]
    for key, kind, default in (("locale", str, "en_US"), ("timeFormat", str, "%H:%M"), ("dateFormat", str, "full"),
                               ("cards", list, []), ("hiddenCards", list, [])):
        if not isinstance(settings.get(key), kind):
            settings[key] = default
    if settings.get("model") not in ("eu", "us-l", "us-p"):
        settings["model"] = "eu"
    return settings


def _texts(value: Any) -> list[str]:
    if isinstance(value, dict):
        return [text for item in value.values() for text in _texts(item)]
    if isinstance(value, list):
        return [text for item in value for text in _texts(item)]
    return [value] if isinstance(value, str) else []


def _entity_ids(value: Any) -> set[str]:
    """Entity IDs in the card: as entities and written in templates."""
    found = set()
    for text in _texts(value):
        found |= {match.lower() for match in _ENTITY_IN_TEXT.findall(text)}
    return found


def simulation_entities(source: PreviewSource, card: Any, extra: list[str]) -> list[dict[str, Any]]:
    """What the simulation offers: entities the preview read, written in the card's templates, added."""
    found = {entity for entity in source.entities if isinstance(entity, str) and valid_entity_id(entity)}
    found |= {entity for entity in _entity_ids(card) if source.states.get(entity) is not None}
    found |= {entity.lower() for entity in extra if valid_entity_id(entity.lower())}
    return [_describe(source, entity_id) for entity_id in sorted(found)]


def _describe(source: PreviewSource, entity_id: str) -> dict[str, Any]:
    domain = entity_id.split(".", 1)[0]
    real = source.real.states.get(entity_id)
    state = source.states.get(entity_id)
    attributes = dict(state.attributes) if state else {}
    row: dict[str, Any] = {
        "entity": entity_id, "name": str(attributes.get("friendly_name") or entity_id),
        "state": state.state if state else None, "real": real.state if real else None,
        "simulated": entity_id in source.overlay, "exists": real is not None,
        "attributes": _json_safe(attributes), "kind": "text", "options": []}
    options = attributes.get(OPTIONS_ATTRIBUTE.get(domain, ""))
    number = None
    try:
        number = float(state.state) if state else None
    except ValueError:
        pass
    if domain in DOMAIN_STATES:
        row.update(kind="options", options=list(DOMAIN_STATES[domain]))
    elif isinstance(options, list) and options:
        row.update(kind="options", options=[str(option) for option in options])
    elif domain in NUMBER_DOMAINS:
        row.update(kind="number", min=_number(attributes.get("min"), 0), max=_number(attributes.get("max"), 100),
                   step=_number(attributes.get("step"), 1))
    elif domain in TIME_DOMAINS:
        row["kind"] = "time"
    elif domain == "sensor" and number is not None:
        row["kind"] = "number"
    return row


def _number(value: Any, default: float) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _json_safe(value: Any) -> Any:
    if isinstance(value, dict):
        return {str(key): _json_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [_json_safe(item) for item in value]
    return value if isinstance(value, (str, int, float, bool)) or value is None else str(value)


def build_model(hass: HomeAssistant, config: dict[str, Any], panel_name: str, section: str, index: int = 0,
                *, secrets: dict[str, Any] | None = None, source: PreviewSource | None = None,
                extra: list[str] | None = None) -> tuple[dict[str, Any], PreviewSource, str | None]:
    """Render one card (section "cards" / "hiddenCards") or the screensaver.

    Returns the model for the editor, the source (what was used) and the text of a QR code, which
    may hold the Wi-Fi password and therefore is not part of the model.
    """
    source = source or PreviewSource(hass)
    settings = _settings(config, panel_name, hass.config.time_zone)
    panel = _panel_class()(settings, source)
    if section == "screensaver":
        raw = settings.get("screensaver") if isinstance(settings.get("screensaver"), dict) else {}
        model = _screensaver(panel, _clean(raw))
        model["background"] = "#000000"
        # Paths from the panel: the time templates are panel settings, not part of the screensaver.
        model["templates"] = [{**row, "path": ["screensaver", *row["path"]]} for row in templates(raw, source)] + templates(
            {key: settings.get(key) for key in ("timeTemplate", "timeAdditionalTemplate", "dateAdditionalTemplate")}, source)
        model["model"] = settings["model"]
        if extra is not None:
            model["simulation"] = simulation_entities(source, [raw, settings.get("timeTemplate"),
                                                              settings.get("timeAdditionalTemplate"),
                                                              settings.get("dateAdditionalTemplate")], extra)
        return model, source, None

    cards = settings[section] if section in ("cards", "hiddenCards") else []
    if not 0 <= index < len(cards) or not isinstance(cards[index], dict):
        return {"layout": "empty", "model": settings["model"], "items": [], "templates": []}, source, None
    raw = cards[index]
    model, code = _card(panel, _clean(raw), section, len(cards), secrets or {})
    background = settings.get("defaultBackgroundColor", "ha-dark")
    model["background"] = "#000000" if background in ("black", 0) else _colour(str(background)) or "#1c1c1c"
    model["templates"] = templates(raw, source)
    model["model"] = settings["model"]
    if extra is not None:
        model["simulation"] = simulation_entities(source, raw, extra)
    return model, source, code


def _card(panel: Any, config: dict[str, Any], section: str, count: int,
          secrets: dict[str, Any]) -> tuple[dict[str, Any], str | None]:
    from .backend.ha_cards import HACard, card_factory  # noqa: PLC0415

    kind = config.get("type")
    for cards in (panel.settings["cards"], panel.settings["hiddenCards"]):
        panel.titles.update({card["key"]: str(card.get("title") or "") for card in cards
                             if isinstance(card, dict) and isinstance(card.get("key"), str)})
    wifi = config.get("wifi")
    if kind == "cardQR" and isinstance(wifi, dict) and wifi.get("passwordSecret"):
        wifi["password"] = str(secrets.get(str(wifi["passwordSecret"]), ""))
    drawn = kind in LAYOUT_CARDS
    card = card_factory(panel.settings["locale"], config, panel)[1] if drawn else HACard(
        panel.settings["locale"], config, panel)
    if section == "hiddenCards":
        card.hidden = True
    elif count > 1:
        card.iid_prev, card.iid_next = "preview_prev", "preview_next"
        panel.titles.update(preview_prev="", preview_next="")
    outputs: dict[int, str] = {}
    offset = 1 if "entity" in config else 0  # the card's own entity comes first
    for position, entity in enumerate(card.entities):
        _record(entity, outputs, position - offset)

    if not drawn:
        nav = card.gen_nav()
        for entity in card.entities:
            entity.render()
        items = _items([field for out in outputs.values() if out for field in _padded(out[1:])[:6]])
        shown = [position for position, out in outputs.items() if out]
        for position, item in zip(shown, items, strict=False):
            item["index"] = position
        main = items.pop(0) if offset and items else None
        return {"layout": "list", "type": kind, "title": str(card.title or ""), "nav": _items(_padded(nav)),
                "main": main, "items": items}, None

    card.render()
    data = panel.msg_out_queue.last["entityUpd"]
    title = str(card.title)
    fields = data[len(title) + 1:].split("~")
    nav, rest = fields[:12], fields[12:]
    code = None
    if kind == "cardQR":
        code, rest = rest[0] if rest else "", rest[1:]
    items = _items(rest)
    for position, item in zip([i for i, out in sorted(outputs.items()) if out], items, strict=False):
        item["index"] = position
    return {"layout": card.type, "type": kind, "title": title, "nav": _items(nav), "items": items}, code


def _screensaver(panel: Any, config: dict[str, Any]) -> dict[str, Any]:
    from .backend.ha_cards import DEFAULT_SCREENSAVER_COLOR_MAPPING, Screensaver  # noqa: PLC0415

    saver = Screensaver(panel.settings["locale"], config, panel)
    if saver.type not in ("screensaver", "screensaver2", "screensaver3"):
        saver.type = "screensaver"
    if not isinstance(saver.theme, dict):
        saver.theme = None
    outputs: dict[int, str] = {}
    for position, entity in enumerate(saver.entities):
        _record(entity, outputs, position)
    saver.render()
    for update in (panel.update_time, panel.update_date):
        try:
            update()
        except Exception:  # noqa: BLE001 - a wrong format or locale: the rest is still worth showing
            _LOGGER.debug("No time or date in the preview", exc_info=True)
    last = panel.msg_out_queue.last
    items = _items(last.get("weatherUpdate", "").split("~"))
    for position, item in zip([i for i, out in sorted(outputs.items()) if out], items, strict=False):
        item["index"] = position
    status = (last.get("statusUpdate", "").split("~") + [""] * 6)[:6]
    icons = []
    for number in (0, 1):
        parts, _ = _icon(status[2 * number])
        icons.append({"icon": parts, "color": _colour(status[2 * number + 1]),
                      "font": int(status[4 + number]) if status[4 + number].isdigit() else None} if parts else None)
    time, _, extra = last.get("time", "").partition("~")
    colours = [_colour(value) for value in last.get("color", "").split("~")]
    theme = dict(zip(DEFAULT_SCREENSAVER_COLOR_MAPPING, colours, strict=False)) if len(colours) > 1 else {}
    return {"layout": saver.type, "type": saver.type, "title": "", "nav": [], "items": items, "status": icons,
            "time": time, "timeAdd": extra, "date": last.get("date", ""), "theme": theme}
