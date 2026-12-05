"""Upstream issues (joBr99/nspanel-lovelace-ui) that also affected the integration."""
from __future__ import annotations

from pathlib import Path

import yaml

from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.helpers import entity_registry as er

from custom_components.nspanel_lovelace_ui.backend.ha_cards import template_of
from custom_components.nspanel_lovelace_ui.backend.libs.icon_mapping import get_icon_char

from .conftest import published, wait_for
from .test_entities import _recv, _setup, _unload


def _write(panels_file: Path, cards: list[dict], **panel) -> None:
    config = yaml.safe_load(panels_file.read_text(encoding="utf-8"))
    config["nspanels"]["living_room"]["cards"] = cards
    config["nspanels"]["living_room"].update(panel)
    panels_file.write_text(yaml.safe_dump(config, allow_unicode=True), encoding="utf-8")


def test_templates_without_prefix_like_appdaemon() -> None:
    assert template_of("{{ states('sensor.t') }} °C") == "ha:{{ states('sensor.t') }} °C"
    assert template_of("{% if true %}x{% endif %}").startswith("ha:")
    assert template_of("ha:{{ 1 }}") == "ha:{{ 1 }}"
    assert template_of("Salon") is None and template_of(None) is None


async def test_rows_from_appdaemon_configurations(hass: HomeAssistant, mqtt_mock, panels_file: Path) -> None:
    _write(panels_file, [{"type": "cardEntities", "title": "Dom", "entities": [
        {"entity": "sensor.t", "name": "{{ 'Temp ' ~ states('sensor.t') }}", "value": "{{ states('sensor.t') }} st."},
        {"entity": "light.bed_light", "icon": "ha:{{ 'mdi:lamp' if is_state('light.bed_light', 'on') else 'mdi:lightbulb' }}"},
        {"entity": "input_datetime.alarm"},
        {"entity": "media_player.tv"}]}])
    hass.states.async_set("sensor.t", "21")
    hass.states.async_set("input_datetime.alarm", "06:30:00")
    hass.states.async_set("media_player.tv", "playing")
    entry = await _setup(hass, mqtt_mock)
    play = []
    hass.services.async_register("media_player", "media_play_pause", play.append)
    _recv(hass, "event,buttonPress2,screensaver,bExit,1")
    _recv(hass, "event,renderCurrentPage")
    await wait_for(hass, lambda: _row_text(published(mqtt_mock), "Dom", 0)[4] == "Temp 21")
    rows = _rows(published(mqtt_mock), "Dom")
    assert rows[0][4:6] == ["Temp 21", "21 st."]                    # name and value templates (#1477, #1318)
    assert rows[1][2] == get_icon_char("mdi:lightbulb")             # icon template returning a name (#1463)
    assert rows[2][0] == "text" and rows[2][5] == "06:30:00"        # was "unsupported" (#688)
    assert rows[3][0] == "button" and rows[3][5] == "playing"       # media_player row can be pressed (#1289)
    _recv(hass, f"event,buttonPress2,{rows[3][1]},button")
    await wait_for(hass, lambda: play)
    await _unload(hass, entry)


def _rows(payloads: list[str], title: str) -> list[list[str]]:
    updates = [p for p in payloads if p.startswith(f"entityUpd~{title}~")]
    if not updates:
        return []
    fields = updates[-1].split("~")[14:]
    return [fields[i:i + 6] for i in range(0, len(fields) - 5, 6)]


def _row_text(payloads: list[str], title: str, index: int) -> list[str]:
    rows = _rows(payloads, title)
    return rows[index] if len(rows) > index else [""] * 6


async def test_card_sleep_timeout_on_page_switch(hass: HomeAssistant, mqtt_mock, panels_file: Path) -> None:
    _write(panels_file, [
        {"type": "cardEntities", "title": "A", "entities": [{"entity": "light.bed_light"}]},
        {"type": "cardEntities", "title": "B", "sleepTimeout": 90, "entities": [{"entity": "light.bed_light"}]}])
    entry = await _setup(hass, mqtt_mock)
    assert "timeout~20" in published(mqtt_mock)
    _recv(hass, "event,buttonPress2,screensaver,bExit,1")
    await wait_for(hass, lambda: hass.states.get("sensor.nspanel_living_room_page").state == "A")
    card_b = next(c for c in entry.runtime_data.cards("living_room") if c["title"] == "B")
    count = len(published(mqtt_mock))
    entry.runtime_data.async_navigate("living_room", card_b["iid"])
    await wait_for(hass, lambda: "timeout~90" in published(mqtt_mock)[count:])   # card B's own timeout
    count = len(published(mqtt_mock))
    _recv(hass, "event,buttonPress2,navigate.UP,button")
    await wait_for(hass, lambda: "timeout~20" in published(mqtt_mock)[count:])   # back to the panel's
    await _unload(hass, entry)


async def test_climate_row_follows_the_temperature_unit(hass: HomeAssistant, mqtt_mock, panels_file: Path) -> None:
    _write(panels_file, [{"type": "cardEntities", "title": "Klima", "entities": [{"entity": "climate.room"}]}],
           temp_unit="fahrenheit")
    hass.states.async_set("climate.room", "heat", {"temperature": 70, "current_temperature": 68})
    entry = await _setup(hass, mqtt_mock)
    _recv(hass, "event,buttonPress2,screensaver,bExit,1")
    _recv(hass, "event,renderCurrentPage")
    await wait_for(hass, lambda: "°F" in _row_text(published(mqtt_mock), "Klima", 0)[5])
    assert "70°F" in _row_text(published(mqtt_mock), "Klima", 0)[5]   # was always °C
    await _unload(hass, entry)


# --- small features from upstream issues ---------------------------------------------------------

async def test_screensaver_notification_timeout(hass: HomeAssistant, mqtt_mock, panels_file: Path) -> None:
    entry = await _setup(hass, mqtt_mock)
    await hass.services.async_call("nspanel_lovelace_ui", "notify", {
        "message": "Drzwi otwarte", "mode": "screensaver", "timeout": 1}, blocking=True)
    await wait_for(hass, lambda: "notify~~Drzwi otwarte" in published(mqtt_mock))
    assert "notify~~" not in published(mqtt_mock)
    # The text disappears by itself after the timeout (upstream #699).
    await wait_for(hass, lambda: "notify~~" in published(mqtt_mock))
    await _unload(hass, entry)


async def test_thermostat_details_can_be_hidden(hass: HomeAssistant, mqtt_mock, panels_file: Path) -> None:
    _write(panels_file, [{"type": "cardThermo", "title": "Grzanie", "entity": "climate.room", "hideDetails": True}])
    hass.states.async_set("climate.room", "heat", {"hvac_modes": ["heat"], "temperature": 21, "min_temp": 7,
                                                   "max_temp": 35, "preset_modes": ["eco", "comfort"]})
    entry = await _setup(hass, mqtt_mock)
    _recv(hass, "event,buttonPress2,screensaver,bExit,1")
    _recv(hass, "event,renderCurrentPage")
    await wait_for(hass, lambda: any(p.startswith("entityUpd~Grzanie~") for p in published(mqtt_mock)))
    fields = [p for p in published(mqtt_mock) if p.startswith("entityUpd~Grzanie~")][-1].split("~")
    assert fields[58] == "1"  # cardThermo.txt: "1" hides btDetail (upstream #977)
    await _unload(hass, entry)


async def test_screensaver_swipes_are_events(hass: HomeAssistant, mqtt_mock, panels_file: Path) -> None:
    entry = await _setup(hass, mqtt_mock)
    gesture = next(e.entity_id for e in er.async_get(hass).entities.values()
                   if e.platform == "nspanel_lovelace_ui" and e.domain == "event")
    _recv(hass, "event,buttonPress2,screensaver,swipeLeft")  # firmware 55 (upstream #943)
    await wait_for(hass, lambda: hass.states.get(gesture).attributes.get("event_type") == "swipe_left")
    assert hass.states.get("sensor.nspanel_living_room_page").state == "screensaver"  # it does not wake up
    await _unload(hass, entry)


async def test_default_card_from_a_template(hass: HomeAssistant, mqtt_mock, panels_file: Path) -> None:
    _write(panels_file, [
        {"type": "cardEntities", "title": "A", "key": "a", "entities": [{"entity": "light.bed_light"}]},
        {"type": "cardEntities", "title": "B", "key": "b", "entities": [{"entity": "light.bed_light"}]}],
        defaultCard="{{ 'b' if is_state('input_boolean.night', 'on') else 'navigate.a' }}")
    hass.states.async_set("input_boolean.night", "on")
    entry = await _setup(hass, mqtt_mock)
    _recv(hass, "event,buttonPress2,screensaver,bExit,1")  # upstream #1490
    await wait_for(hass, lambda: hass.states.get("sensor.nspanel_living_room_page").state == "B")
    await _unload(hass, entry)
