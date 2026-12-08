"""Card preview of the editor: colours as on the panel, scalable QR codes, exact Wi-Fi passwords."""
from __future__ import annotations

import json
from pathlib import Path
import re

import pytest
import segno
import yaml

from homeassistant.core import HomeAssistant

from pytest_homeassistant.common import async_fire_mqtt_message

from custom_components.nspanel_lovelace_ui import editor, editor_schema
from custom_components.nspanel_lovelace_ui.backend.config_schema import collect_issues
from custom_components.nspanel_lovelace_ui.backend.libs.helper import rgb_dec565
from custom_components.nspanel_lovelace_ui.config import read_secrets
from custom_components.nspanel_lovelace_ui.const import DOMAIN

from .conftest import published, wait_for
from .test_entities import _recv, _setup, _unload

ROOT = Path(__file__).resolve().parents[1]
BLUE, YELLOW = [68, 115, 158], [253, 216, 53]

# item -> colour the panel gets (RGB); every form the schema allows
ITEMS = [
    ({"entity": "switch.a", "color": [242, 7, 7]}, [242, 7, 7]),
    ({"entity": "switch.b", "color": "#079d09"}, [7, 157, 9]),
    ({"entity": "switch.a", "color": "rgb(1, 200, 30)"}, [1, 200, 30]),
    ({"entity": "switch.a", "color": "[10, 20, 250]"}, [10, 20, 250]),
    ({"entity": "switch.a", "color": {"on": [0, 255, 0], "off": [255, 0, 0]}}, [255, 0, 0]),
    ({"entity": "switch.on", "color": {"off": [255, 0, 0]}}, YELLOW),      # state not in the map: default
    ({"entity": "switch.a", "color": "ha:{{ [9, 90, 200] }}"}, [9, 90, 200]),
    ({"entity": "switch.a", "color": "{{ '#ff8000' if is_state('switch.a', 'off') }}"}, [255, 128, 0]),
    ({"entity": "switch.a", "color": 63488}, BLUE),                        # numbers are ignored by the panel
    ({"entity": "switch.a"}, BLUE),
    ({"entity": "switch.on"}, YELLOW),
    ({"entity": "light.rgb"}, [255, 0, 0]),
    ({"entity": "climate.room"}, None),
    ({"entity": "weather.home"}, None),
    ({"entity": "switch.missing"}, None),
    ({"entity": "iText.Hello", "color": [1, 2, 200]}, [1, 2, 200]),
    ({"entity": "navigate.other"}, BLUE),
    ({"entity": "navigate.other", "status": "switch.on"}, YELLOW),
    ({"entity": "navigate.other", "status": "switch.on", "color": {"on": [200, 0, 200]}}, [200, 0, 200]),
    ({"entity": "service.light.toggle", "status": "switch.on"}, YELLOW),
]


async def test_preview_colours_equal_the_panel(hass: HomeAssistant, mqtt_mock, panels_file: Path, hass_ws_client) -> None:
    hass.states.async_set("switch.a", "off")
    hass.states.async_set("switch.b", "off")
    hass.states.async_set("switch.on", "on")
    hass.states.async_set("light.rgb", "on", {"rgb_color": (255, 0, 0), "brightness": 255})
    hass.states.async_set("climate.room", "heat", {"temperature": 21})
    hass.states.async_set("weather.home", "sunny", {"temperature": 5})
    hass.states.async_set("sun.sun", "below_horizon")
    config = yaml.safe_load(panels_file.read_text(encoding="utf-8"))
    cards = [{"type": "cardEntities", "title": "Kolory", "entities": [item for item, _ in ITEMS]},
             {"type": "cardEntities", "title": "Inna", "key": "other", "entities": [{"entity": "switch.a"}]}]
    config["nspanels"]["living_room"]["cards"] = cards
    assert [i.text() for i in collect_issues(config) if i.severity == "error"] == []
    panels_file.write_text(yaml.safe_dump(config, allow_unicode=True), encoding="utf-8")
    entry = await _setup(hass, mqtt_mock)
    _recv(hass, "event,buttonPress2,screensaver,bExit,1")
    _recv(hass, "event,renderCurrentPage")

    def panel() -> list[int]:
        updates = [p for p in published(mqtt_mock) if p.startswith("entityUpd~Kolory~")]
        fields = updates[-1].split("~")[14:] if updates else []
        return [int(fields[i + 3]) for i in range(0, len(fields) - 5, 6)]

    # Templates are rendered asynchronously: wait for the update that has their colours.
    await wait_for(hass, lambda: len(panel()) == len(ITEMS) and panel()[6] == rgb_dec565([9, 90, 200])
                   and panel()[7] == rgb_dec565([255, 128, 0]))
    client = await hass_ws_client(hass)
    await client.send_json({"id": 1, "type": f"{DOMAIN}/editor/colors", "items": [item for item, _ in ITEMS]})
    preview = (await client.receive_json())["result"]["colors"]
    for (item, expected), sent, shown in zip(ITEMS, panel(), preview, strict=True):
        assert shown == editor_schema._hex(sent), item
        if expected is not None:
            assert sent == rgb_dec565(expected), item
    await client.send_json({"id": 2, "type": f"{DOMAIN}/editor/colors", "items": [{}, {"entity": "delete"}, {"entity": 5}]})
    assert (await client.receive_json())["result"]["colors"] == [None, None, None]
    await _unload(hass, entry)


@pytest.mark.parametrize("text", ["WIFI:T:WPA;S:Dom;P:krowka12;;", "WIFI:T:WPA;S:Dóm;P:królówka;;", "x" * 300])
def test_qr_preview_scales_and_uses_utf8(text: str) -> None:
    svg = editor._qr_svg(text)
    head = svg[:svg.index(">")]
    assert "viewBox=" in head and "width=" not in head and "height=" not in head  # fixed size = cut off
    # The same picture as for the raw UTF-8 bytes the panel gets (not ISO 8859-1).
    raw = segno.make(text.encode("utf-8"), error="m", mode="byte")
    assert segno.make(text, error="m", encoding="utf-8", mode="byte").matrix == raw.matrix
    assert re.findall(r' d="[^"]+"', svg) == re.findall(
        r' d="[^"]+"', segno.make(text, error="m", encoding="utf-8").svg_inline(scale=5, border=2, dark="#000", light="#fff"))


def test_every_text_like_input_is_styled() -> None:
    source = (ROOT / "custom_components" / DOMAIN / "frontend" / "nspanel-editor.js").read_text(encoding="utf-8")
    used = set(re.findall(r'<input type="(\w+)"', source)) - {"checkbox", "radio", "range", "color"}
    rule = next(line for line in source.splitlines() if line.startswith("input[type=text],"))
    assert used == set(re.findall(r"input\[type=(\w+)\]", rule))


@pytest.mark.parametrize("password", ["01234567", "12_345_678", "12345678", "0x1234567", "1:30:00:00", "zażółć#1", "true"])
def test_unquoted_secrets_keep_their_text(tmp_path: Path, password: str) -> None:
    (tmp_path / "secrets.yaml").write_text(f"wifi_pw: {password}\n", encoding="utf-8")
    assert read_secrets(tmp_path / "panels.yaml", tmp_path) == {"wifi_pw": password}


async def test_wifi_preview_warns_about_cut_codes_and_numbers(hass: HomeAssistant, mqtt_mock, panels_file: Path,
                                                             hass_ws_client) -> None:
    entry = await _setup(hass, mqtt_mock)
    client = await hass_ws_client(hass)
    hass.states.async_set("input_text.pw", "p" * 50)
    for number, (data, expected) in enumerate([
            ({"wifi": {"ssid": "Dom", "passwordEntity": "input_text.pw"}}, False),
            ({"wifi": {"ssid": "S" * 20, "passwordEntity": "input_text.pw"}}, True),
            ({"text": "ż" * 41}, True)], start=1):
        await client.send_json({"id": number, "type": f"{DOMAIN}/editor/wifi", **data})
        assert (await client.receive_json())["result"]["too_long"] is expected
    config = yaml.safe_load(panels_file.read_text(encoding="utf-8"))
    config["nspanels"]["living_room"]["cards"] = yaml.safe_load(
        "[{type: cardQR, title: x, wifi: {ssid: Dom, password: 12345678}}]")
    issues = {(i.path[-1], i.code, i.severity) for i in collect_issues(config)}
    assert ("password", "wifi_quote", "warning") in issues
    await _unload(hass, entry)


async def test_empty_password_falls_back_to_the_entity(hass: HomeAssistant, mqtt_mock, panels_file: Path) -> None:
    """password: "" next to passwordEntity: panel and preview both take the entity."""
    hass.states.async_set("input_text.pw", "zażółć;12")
    config = yaml.safe_load(panels_file.read_text(encoding="utf-8"))
    config["nspanels"]["living_room"]["cards"] = [{"type": "cardQR", "title": "Kod", "wifi": {
        "ssid": "Dom", "password": "", "passwordEntity": "input_text.pw"}}]
    panels_file.write_text(yaml.safe_dump(config, allow_unicode=True), encoding="utf-8")
    entry = await _setup(hass, mqtt_mock)
    async_fire_mqtt_message(hass, "tele/nspanel_test/RESULT", json.dumps({"CustomRecv": "event,buttonPress2,screensaver,bExit,1"}))
    _recv(hass, "event,renderCurrentPage")
    await wait_for(hass, lambda: any(p.startswith("entityUpd~Kod~") for p in published(mqtt_mock)))
    update = next(p for p in published(mqtt_mock) if p.startswith("entityUpd~Kod~"))
    assert update.split("~")[14] == "WIFI:T:WPA;S:Dom;P:zażółć\\;12;;"
    await _unload(hass, entry)
