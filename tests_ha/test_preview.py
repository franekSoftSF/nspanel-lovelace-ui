"""Card preview of the editor: the same content as on the panel, scalable QR codes, exact Wi-Fi passwords."""
from __future__ import annotations

import json
from pathlib import Path
import re

import pytest
import segno
import yaml

from homeassistant.core import HomeAssistant

from pytest_homeassistant.common import async_fire_mqtt_message

from custom_components.nspanel_lovelace_ui import editor, editor_schema, preview
from custom_components.nspanel_lovelace_ui.backend.config_schema import collect_issues
from custom_components.nspanel_lovelace_ui.backend.libs.helper import rgb_dec565
from custom_components.nspanel_lovelace_ui.config import read_secrets
from custom_components.nspanel_lovelace_ui.const import DOMAIN

from .conftest import published, wait_for
from .test_entities import _recv, _setup, _unload
from .test_payloads import SNAPSHOT, cards, register_forecast, set_states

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
    await client.send_json({"id": 1, "type": f"{DOMAIN}/editor/preview", "config": config, "panel": "living_room",
                            "section": "cards", "index": 0})
    model = (await client.receive_json())["result"]
    for (item, expected), sent, shown in zip(ITEMS, panel(), model["items"], strict=True):
        assert shown["color"] == editor_schema._hex(sent), item
        if expected is not None:
            assert sent == rgb_dec565(expected), item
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
    assert all("type=" in tag for tag in re.findall(r"<input\b[^>]*", source))  # unstyled without a type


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


# --- the model is what the panel gets ---------------------------------------------------------

def _config(model: str = "eu", **panel) -> dict:
    return {"nspanels": {"hall": {"panelSendTopic": "cmnd/x/CustomSend", "panelRecvTopic": "tele/x/RESULT",
                                  "locale": "pl_PL", "timeZone": "Europe/Warsaw", "timeFormat": "%H:%M",
                                  "dateFormat": "full", "model": model, **panel}}}


def _build(hass: HomeAssistant, config: dict, section: str = "cards", index: int = 0):
    return preview.build_model(hass, config, "hall", section, index)


def _icon_text(parts: list[dict]) -> str:
    from custom_components.nspanel_lovelace_ui.backend.libs.icon_mapping import get_icon_char

    return "".join(get_icon_char(f"mdi:{part['icon']}") if "icon" in part else part["text"] for part in parts)


def _compare(fields: list[str], items: list[dict]) -> None:
    groups = [fields[i:i + 6] for i in range(0, len(fields) - 5, 6)]
    assert len(groups) == len(items)
    for (kind, ident, icon, colour, name, value), item in zip(groups, items, strict=True):
        if kind == "delete":
            assert item["kind"] == "delete"
            continue
        shown = _icon_text(item["icon"]) + (f"¬{item['font']}" if item["font"] is not None else "")
        assert (item["kind"], shown, item["name"]) == (kind, icon, name)
        assert item["color"] == (editor_schema._hex(int(colour)))
        if kind == "shutter":
            assert [_icon_text(b["icon"]) for b in item["buttons"]] == value.split("|")[:3]
            assert [b["enabled"] for b in item["buttons"]] == [flag == "enable" for flag in value.split("|")[3:]]
        else:
            assert item["value"] == ("••••••••" if ident == "iText.wifi_password" else value)


@pytest.mark.parametrize("active", [False, True])
@pytest.mark.parametrize("model", ["eu", "us-l", "us-p"])
async def test_preview_equals_the_messages_to_the_panel(hass: HomeAssistant, model: str, active: bool) -> None:
    """Every card of many domains: the same names, icons, colours and values as in payloads.json."""
    from custom_components.nspanel_lovelace_ui.backend.libs import home_assistant as bridge

    set_states(hass, active)
    register_forecast(hass)
    sent = json.loads(SNAPSHOT.read_text(encoding="utf-8"))[f"{model}/{'active' if active else 'idle'}"]
    config = _config(model, **cards())
    await hass.async_add_executor_job(preview.warm_up, "pl_PL")
    bridge.async_init(hass, lambda entity_id: None)
    try:
        _build(hass, config, "screensaver")  # asks for the forecast
        await wait_for(hass, lambda: len(bridge.forecast_cache) == 2
                       and not any(entry["pending"] for entry in bridge.forecast_cache.values()))
        for section in ("cards", "hiddenCards"):
            for index, card in enumerate(cards()[section]):
                result, _, code = _build(hass, config, section, index)
                if card["type"] not in preview.LAYOUT_CARDS:
                    assert result["layout"] == "list"
                    continue
                message = sent[card["title"]][-1]
                fields = message.split("~")[1:]
                assert result["title"] == fields[0]
                _compare([field for start in (1, 7) for field in fields[start:start + 6]],
                         [{**item, "name": fields[5 + 6 * i]} if item["kind"] != "delete" and fields[2 + 6 * i].startswith(
                             "navigate.id") else item for i, item in enumerate(result["nav"])])
                rest = fields[13:]
                if card["type"] == "cardQR":
                    assert code == rest.pop(0)
                _compare(rest, result["items"])
        result, _, _ = _build(hass, config, "screensaver")
        _compare(sent["screensaver"][0].split("~")[1:], result["items"])
        status = sent["screensaver"][-1].split("~")[1:]
        assert [_icon_text(icon["icon"]) for icon in result["status"]] == [status[0], status[2]]
        assert [icon["font"] for icon in result["status"]] == [int(status[4]), int(status[5])]
        assert result["theme"]["time"] == editor_schema._hex(rgb_dec565([200, 200, 200]))
    finally:
        bridge.async_shutdown()


async def test_preview_shows_results_never_code(hass: HomeAssistant) -> None:
    set_states(hass)
    broken = ["{{ 'x' if ", "{{ 1 / 0 }}", "ha:{{ foo.bar }}", "{{ states('sensor.nothing') }}", "{% if %}"]
    entities = [{"entity": "switch.a", "name": t, "icon": t, "color": t} for t in broken]
    config = _config(cards=[{"type": "cardEntities", "title": "T", "entities": entities},
                            {"type": "cardThermo", "entity": "climate.room", "name": broken[0]}])
    await hass.async_add_executor_job(preview.warm_up, "pl_PL")
    result, source, _ = _build(hass, config)
    drawn = json.dumps([result["items"], result["title"], result["nav"]])
    assert "{{" not in drawn and "{%" not in drawn and "ha:" not in drawn
    assert [item["name"] for item in result["items"]] == ["A", "A", "A", "unknown", "A"]  # the panel's fallback
    assert len(source.errors) == 4
    errors = {(tuple(row["path"]), row["error"]) for row in result["templates"] if "error" in row}
    assert (("entities", 0, "name"), "template_error") in errors
    assert (("entities", 3, "color"), "template_color") in errors  # "unknown" is no colour
    assert "{{" not in json.dumps(_build(hass, config, index=1)[0]["main"])


async def test_preview_reports_unusable_results(hass: HomeAssistant) -> None:
    set_states(hass)
    config = _config(cards=[{"type": "cardGrid", "title": "T", "entities": [
        {"entity": "switch.a", "icon": "{{ 'mdi:no-such-icon' }}", "color": "{{ [300, 0, 0] }}"},
        {"entity": "switch.b", "icon": "{{ 'mdi:home' }}", "color": "{{ '' }}"}]}])
    await hass.async_add_executor_job(preview.warm_up, "pl_PL")
    rows = {tuple(row["path"]): row.get("error") for row in _build(hass, config)[0]["templates"]}
    assert rows == {("entities", 0, "icon"): "template_icon", ("entities", 0, "color"): "template_color",
                    ("entities", 1, "icon"): None, ("entities", 1, "color"): None}


async def test_grid_follows_the_visible_items(hass: HomeAssistant) -> None:
    """7 items, one hidden by its state: 3x2 like on the panel, and the rest keep their order."""
    for i in range(7):
        hass.states.async_set(f"switch.s{i}", "off")
    config = _config(cards=[{"type": "cardGrid", "title": "T", "entities": [
        {"entity": f"switch.s{i}", **({"state": "on"} if i == 2 else {})} for i in range(7)]}])
    await hass.async_add_executor_job(preview.warm_up, "pl_PL")
    result = _build(hass, config)[0]
    assert result["layout"] == "cardGrid" and [item["index"] for item in result["items"]] == [0, 1, 3, 4, 5, 6]
    hass.states.async_set("switch.s2", "on")
    result = _build(hass, config)[0]
    assert result["layout"] == "cardGrid2" and [item["index"] for item in result["items"]] == list(range(7))


@pytest.mark.parametrize("card", [
    {}, {"type": "cardEntities"}, {"type": "cardGrid", "entities": None}, {"type": "nothing"},
    {"type": "cardEntities", "entities": [{}, {"entity": ""}, None, {"entity": "light"}, {"entity": "switch.a"}]},
    {"type": "cardMedia"}, {"type": "cardThermo", "entity": "climate.missing"}, {"type": "cardAlarm", "entity": ""},
    {"type": "cardQR", "qrCode": None}, {"type": "cardQR", "wifi": {}}, {"type": "cardChart", "entity": "sensor.x"}])
async def test_half_edited_cards_do_not_fail(hass: HomeAssistant, mqtt_mock, panels_file: Path, hass_ws_client, card) -> None:
    entry = await _setup(hass, mqtt_mock)
    client = await hass_ws_client(hass)
    for number, config in enumerate((_config(cards=[card]), {"nspanels": {"hall": {"cards": [card], "locale": "xx"}}}), 1):
        await client.send_json({"id": number, "type": f"{DOMAIN}/editor/preview", "config": config, "panel": "hall",
                                "section": "cards", "index": 0})
        result = (await client.receive_json())["result"]
        assert result["layout"] != "failed", result
    await _unload(hass, entry)


async def test_preview_never_returns_the_password(hass: HomeAssistant, mqtt_mock, panels_file: Path, hass_ws_client) -> None:
    entry = await _setup(hass, mqtt_mock)
    (panels_file.parent / "secrets.yaml").write_text("wifi: Example-secret\n", encoding="utf-8")
    client = await hass_ws_client(hass)
    for number, wifi in enumerate(({"password": "Example-secret"}, {"passwordSecret": "wifi"},
                                   {"password": "ha:{{ 'Example-' ~ 'secret' }}"}), 1):
        await client.send_json({"id": number, "type": f"{DOMAIN}/editor/preview", "panel": "hall", "section": "cards",
                                "config": _config(cards=[{"type": "cardQR", "title": "Q", "wifi": {
                                    "ssid": "Guests", "show": "ssid_password", **wifi}}])})
        result = (await client.receive_json())["result"]
        assert result["qr"]["svg"] and len(result["items"]) == 2
        assert "Example-secret" not in json.dumps(result)
    await _unload(hass, entry)


def test_layout_is_generated_from_the_display_project() -> None:
    import importlib.util

    spec = importlib.util.spec_from_file_location("make_panel_layout", ROOT / "scripts" / "make_panel_layout.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert module.TARGET.read_text(encoding="utf-8") == module.text()
    for model, rows in (("eu", 4), ("us-l", 4), ("us-p", 6)):
        pages = module.build()[model]["pages"]
        assert sum(key.startswith("tEntity") for key in pages["cardEntities"]) == rows
        assert sum(key.startswith("tEntity") for key in pages["cardGrid"]) == 6


# --- live preview -------------------------------------------------------------------------------

async def _subscribe(client, config: dict, section: str = "cards", index: int = 0, number: int = 1) -> dict:
    await client.send_json({"id": number, "type": f"{DOMAIN}/editor/preview_subscribe", "config": config,
                            "panel": "hall", "section": section, "index": index})
    assert (await client.receive_json())["success"]
    return (await client.receive_json())["event"]


async def _message(client, timeout: float = 3) -> dict | None:
    import asyncio

    try:
        return await asyncio.wait_for(client.receive_json(), timeout)
    except TimeoutError:
        return None


async def _next(client, timeout: float = 3) -> dict | None:
    message = await _message(client, timeout)
    return None if message is None else message["event"]


async def test_live_preview_follows_the_entities_it_uses(hass: HomeAssistant, mqtt_mock, panels_file: Path,
                                                         hass_ws_client) -> None:
    """Entities of the card, of its templates and the status entity; not other entities."""
    entry = await _setup(hass, mqtt_mock)
    for entity, state in (("script.evening_mode", "off"), ("vacuum.living_room", "docked"), ("light.desk", "off"),
                          ("sensor.other", "1")):
        hass.states.async_set(entity, state)
    client = await hass_ws_client(hass)
    config = _config(cards=[{"type": "cardGrid", "title": "T", "entities": [
        {"entity": "script.evening_mode", "status": "vacuum.living_room",
         "name": "{{ 'Pause' if is_state('vacuum.living_room', 'cleaning') else 'Start' }}"},
        {"entity": "light.desk", "color": "{{ [255, 0, 0] if states('sensor.used_by_template') == 'x' else [0, 0, 255] }}"}]}])
    first = await _subscribe(client, config)
    assert first["items"][0]["name"] == "Start"
    assert "{{" not in json.dumps(first)

    hass.states.async_set("vacuum.living_room", "cleaning")
    assert (await _next(client))["items"][0]["name"] == "Pause"
    hass.states.async_set("sensor.used_by_template", "x")
    assert (await _next(client))["items"][1]["color"] == editor_schema._hex(rgb_dec565([255, 0, 0]))
    hass.states.async_set("light.desk", "on")
    assert (await _next(client))["items"][1]["kind"] == "light"
    hass.states.async_set("sensor.other", "2")
    assert await _next(client, 1.5) is None

    await client.send_json({"id": 2, "type": "unsubscribe_events", "subscription": 1})
    assert (await client.receive_json())["success"]
    hass.states.async_set("vacuum.living_room", "docked")
    assert await _next(client, 1.5) is None
    await _unload(hass, entry)


async def test_live_preview_limits_the_rate(hass: HomeAssistant, mqtt_mock, panels_file: Path, hass_ws_client) -> None:
    import asyncio

    entry = await _setup(hass, mqtt_mock)
    hass.states.async_set("sensor.counter", "0")
    client = await hass_ws_client(hass)
    await _subscribe(client, _config(cards=[{"type": "cardEntities", "title": "T", "entities": [
        {"entity": "sensor.counter"}]}]))
    for value in range(1, 21):
        hass.states.async_set("sensor.counter", str(value))
        await asyncio.sleep(0.02)
    models = []
    while (model := await _next(client, 1.5)) is not None:
        models.append(model)
    assert 1 <= len(models) <= 3
    assert models[-1]["items"][0]["value"].strip() == "20"  # the last state wins
    await _unload(hass, entry)


async def test_live_preview_follows_the_clock(hass: HomeAssistant, mqtt_mock, panels_file: Path, hass_ws_client) -> None:
    """The screensaver and templates with now() are sent again each minute; other cards are not."""
    from datetime import timedelta

    from homeassistant.util import dt as dt_util
    from pytest_homeassistant.common import async_fire_time_changed

    entry = await _setup(hass, mqtt_mock)
    hass.states.async_set("sensor.counter", "1")
    client = await hass_ws_client(hass)
    config = _config(cards=[
        {"type": "cardEntities", "title": "T", "entities": [{"entity": "iText.clock", "name": "{{ now().minute }}"}]},
        {"type": "cardEntities", "title": "S", "entities": [{"entity": "sensor.counter"}]}])
    await _subscribe(client, config, number=1)
    await _subscribe(client, config, index=1, number=2)
    await _subscribe(client, config, "screensaver", number=3)
    async_fire_time_changed(hass, dt_util.utcnow().replace(second=0, microsecond=0) + timedelta(minutes=1))
    ids = set()
    while (message := await _message(client, 1.5)) is not None:
        ids.add(message["id"])
    assert ids == {1, 3}
    await _unload(hass, entry)


# --- simulation ---------------------------------------------------------------------------------

def _simulate(hass: HomeAssistant, config: dict, simulation: dict | None = None, extra: list | None = None,
              section: str = "cards", index: int = 0) -> dict:
    source = preview.PreviewSource(hass, simulation)
    return preview.build_model(hass, config, "hall", section, index, source=source, extra=extra or [])[0]


SIM_CARD = {"type": "cardGrid", "title": "T", "entities": [
    {"entity": "script.evening_mode", "status": "vacuum.living_room",
     "name": "{{ 'Pause' if is_state('vacuum.living_room', 'cleaning') else 'Start' }}",
     "color": "{{ [255, 180, 0] if states.vacuum | selectattr('state', 'eq', 'cleaning') | list else [0, 200, 80] }}"},
    {"entity": "light.desk", "name": "{{ state_attr('light.desk', 'brightness') or 'off' }}"},
    {"entity": "iText.x", "name": "{{ 'Mode ' ~ states('input_select.house_mode') if false else 'x' }}"
                                 "{{ states('sensor.not_in_ha') if false else '' }}"}]}


def _sim_states(hass: HomeAssistant) -> None:
    hass.states.async_set("script.evening_mode", "off", {"friendly_name": "Evening mode"})
    hass.states.async_set("vacuum.living_room", "docked")
    hass.states.async_set("light.desk", "off")
    hass.states.async_set("input_select.house_mode", "Home", {"options": ["Home", "Away", "Night"]})
    hass.states.async_set("input_number.level", "20", {"min": 0, "max": 50, "step": 5})
    hass.states.async_set("climate.room", "heat", {"hvac_modes": ["off", "heat", "auto"]})
    hass.states.async_set("sensor.power", "120.5", {"unit_of_measurement": "W"})
    hass.states.async_set("scene.movie", "2026-12-20T10:00:00+00:00")


async def test_simulation_changes_only_the_preview(hass: HomeAssistant) -> None:
    from homeassistant.const import EVENT_CALL_SERVICE

    _sim_states(hass)
    calls = []
    hass.bus.async_listen(EVENT_CALL_SERVICE, calls.append)
    await hass.async_add_executor_job(preview.warm_up, "pl_PL")
    config = _config(cards=[SIM_CARD])
    real = _simulate(hass, config)
    assert real["items"][0]["name"] == "Start"
    simulated = _simulate(hass, config, {"vacuum.living_room": {"state": "cleaning"},
                                         "light.desk": {"state": "on", "attributes": {"brightness": 128}},
                                         "script.evening_mode": {"state": "on"}})
    assert simulated["items"][0]["name"] == "Pause"
    assert simulated["items"][1]["name"] == "128"
    colours = {tuple(row["path"]): row.get("swatch") for row in simulated["templates"]}
    assert colours[("entities", 0, "color")] == "#ffb400"  # states.vacuum sees the simulated state
    assert {row["entity"]: row["simulated"] for row in simulated["simulation"]}["vacuum.living_room"] is True
    await hass.async_block_till_done()
    assert hass.states.get("vacuum.living_room").state == "docked"
    assert hass.states.get("script.evening_mode").state == "off"
    assert hass.states.get("light.desk").attributes == {}
    assert calls == []  # nothing was run
    assert _simulate(hass, config)["items"][0]["name"] == "Start"  # templates of other previews are real


async def test_simulation_finds_the_entities_and_proposes_states(hass: HomeAssistant) -> None:
    _sim_states(hass)
    await hass.async_add_executor_job(preview.warm_up, "pl_PL")
    rows = {row["entity"]: row for row in _simulate(hass, _config(cards=[SIM_CARD]), extra=[
        "input_number.level", "climate.room", "sensor.power", "scene.movie", "sensor.added_by_hand"])["simulation"]}
    # card, status, read by a template, written in a template branch that did not run, added by hand
    assert set(rows) == {"script.evening_mode", "vacuum.living_room", "light.desk", "input_select.house_mode",
                         "input_number.level", "climate.room", "sensor.power", "scene.movie", "sensor.added_by_hand"}
    assert rows["script.evening_mode"]["options"] == ["on", "off"]
    assert "cleaning" in rows["vacuum.living_room"]["options"]
    assert rows["input_select.house_mode"]["options"] == ["Home", "Away", "Night"]
    assert rows["climate.room"]["options"] == ["off", "heat", "auto"]
    assert (rows["input_number.level"]["kind"], rows["input_number.level"]["max"], rows["input_number.level"]["step"]) == (
        "number", 50, 5)
    assert rows["sensor.power"]["kind"] == "number"
    assert rows["scene.movie"]["kind"] == "time"
    assert rows["sensor.added_by_hand"]["exists"] is False


@pytest.mark.parametrize("simulation", [{"not an id": {"state": "on"}}, {"light.desk": "on"},
                                        {"light.desk": {"state": "on", "attributes": "x"}}])
async def test_simulation_ignores_wrong_entries(hass: HomeAssistant, simulation: dict) -> None:
    _sim_states(hass)
    await hass.async_add_executor_job(preview.warm_up, "pl_PL")
    model = _simulate(hass, _config(cards=[SIM_CARD]), simulation)
    assert model["layout"] == "cardGrid"


async def test_simulation_over_websocket(hass: HomeAssistant, mqtt_mock, panels_file: Path, hass_ws_client) -> None:
    entry = await _setup(hass, mqtt_mock)
    _sim_states(hass)
    client = await hass_ws_client(hass)
    await client.send_json({"id": 1, "type": f"{DOMAIN}/editor/preview_subscribe", "config": _config(cards=[SIM_CARD]),
                            "panel": "hall", "section": "cards", "simulation": {"vacuum.living_room": {"state": "cleaning"}},
                            "simulate_entities": ["sensor.power"]})
    assert (await client.receive_json())["success"]
    model = (await client.receive_json())["event"]
    assert model["items"][0]["name"] == "Pause"
    assert "sensor.power" in {row["entity"] for row in model["simulation"]}
    hass.states.async_set("light.desk", "on", {"brightness": 7})  # not simulated: still live
    assert (await _next(client))["items"][1]["name"] == "7"
    await _unload(hass, entry)


async def test_template_errors_point_at_their_field(hass: HomeAssistant, mqtt_mock, panels_file: Path,
                                                    hass_ws_client) -> None:
    entry = await _setup(hass, mqtt_mock)
    client = await hass_ws_client(hass)
    config = _config(timeAdditionalTemplate="{{ 1 / 0 }}", screensaver={"entities": [
        {"entity": "sensor.x", "name": "{{ 1 / 0 }}"}]}, cards=[{"type": "cardEntities", "title": "T", "entities": [
            {"entity": "sensor.x", "color": "{{ 'red' }}"}]}])
    for number, (section, expected) in enumerate((
            ("screensaver", {("nspanels", "hall", "screensaver", "entities", 0, "name"),
                             ("nspanels", "hall", "timeAdditionalTemplate")}),
            ("cards", {("nspanels", "hall", "cards", 0, "entities", 0, "color")})), 1):
        await client.send_json({"id": number, "type": f"{DOMAIN}/editor/preview", "config": config, "panel": "hall",
                                "section": section})
        issues = (await client.receive_json())["result"]["issues"]
        assert {tuple(issue["path"]) for issue in issues} == expected
    await _unload(hass, entry)


# --- template editor ----------------------------------------------------------------------------

@pytest.mark.parametrize(("text", "field", "expected"), [
    ("Kitchen", "name", {"template": False, "result": "Kitchen"}),
    ("ha:{{ states('sensor.t') }}", "name", {"result": 21.5, "entities": ["sensor.t"]}),  # parsed, as for the panel
    ("{{ states('sensor.t') | float + 1 }}", "name", {"result": 22.5}),
    ("ha:{{ states('sensor.none') if has_value('sensor.none') else \"No \\\"value\\\"\" }}", "name",
     {"result": 'No "value"'}),
    ("ha:{{ state_attr('sensor.t', 'x') if state_attr('sensor.t', 'x') is not none else \"0\" }}", "name",
     {"result": 0}),
    ("ha:{{ states('sensor.none') if has_value('sensor.none') else [255, 0, 0] }}", "color",
     {"swatch": "#ff0000"}),
    ("{{ [0, 128, 255] }}", "color", {"swatch": "#0080ff"}),
    ("{{ 'blue-ish' }}", "color", {"problem": "template_color"}),
    ("{{ 'mdi:lightbulb' }}", "icon", {"icon": "mdi:lightbulb"}),
    ("{{ 'mdi:no-such-icon' }}", "icon", {"problem": "template_icon"}),
    ("{{ states('sensor.t' }}", "name", {"error": True}),  # syntax
    ("{{ 1 / 0 }}", "name", {"error": True}),  # rendering
    ("{{ now().year }}", "name", {"has_time": True}),
])
async def test_template_editor(hass: HomeAssistant, mqtt_mock, panels_file: Path, hass_ws_client, text, field,
                               expected) -> None:
    entry = await _setup(hass, mqtt_mock)
    hass.states.async_set("sensor.t", "21.5")
    client = await hass_ws_client(hass)
    await client.send_json({"id": 1, "type": f"{DOMAIN}/editor/template", "template": text, "field": field})
    result = (await client.receive_json())["result"]
    for key, value in expected.items():
        assert bool(result.get(key)) if value is True else result.get(key) == value, (key, result)
    if "error" not in expected:
        assert "error" not in result
    await _unload(hass, entry)


async def test_template_editor_uses_the_simulation(hass: HomeAssistant, mqtt_mock, panels_file: Path,
                                                   hass_ws_client) -> None:
    entry = await _setup(hass, mqtt_mock)
    hass.states.async_set("vacuum.living_room", "docked")
    client = await hass_ws_client(hass)
    await client.send_json({"id": 1, "type": f"{DOMAIN}/editor/template", "field": "name",
                            "template": "{{ 'Pause' if is_state('vacuum.living_room', 'cleaning') else 'Start' }}",
                            "simulation": {"vacuum.living_room": {"state": "cleaning"}}})
    assert (await client.receive_json())["result"]["result"] == "Pause"
    assert hass.states.get("vacuum.living_room").state == "docked"
    await _unload(hass, entry)
