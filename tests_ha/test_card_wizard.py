"""Card wizard of the editor: cards from scripts and devices, ordinary configuration only."""
from __future__ import annotations

from pathlib import Path

import pytest
from pytest_homeassistant.common import async_mock_service

from homeassistant.const import EVENT_CALL_SERVICE
from homeassistant.core import HomeAssistant
from homeassistant.helpers import area_registry as ar, entity_registry as er
from homeassistant.setup import async_setup_component

from custom_components.nspanel_lovelace_ui import card_wizard, preview
from custom_components.nspanel_lovelace_ui.backend import ha_control
from custom_components.nspanel_lovelace_ui.backend.libs import home_assistant as bridge
from custom_components.nspanel_lovelace_ui.const import DOMAIN

from .test_entities import _setup, _unload

VACUUM_ALL = 8192 | 4 | 8 | 16 | 1024 | 512


def _config(model: str = "eu", **panel) -> dict:
    return {"nspanels": {"hall": {"panelSendTopic": "cmnd/x/CustomSend", "panelRecvTopic": "tele/x/RESULT",
                                  "locale": "en_US", "model": model, **panel}}}


async def _scripts(hass: HomeAssistant, count: int = 2) -> None:
    scripts = {f"s{i}": {"alias": f"Script {i}", "sequence": []} for i in range(count)}
    scripts["clean_room"] = {"alias": "Clean a room", "sequence": [], "fields": {
        "room": {"name": "Room", "required": True, "example": "kitchen", "selector": {"text": {}}},
        "passes": {"name": "Passes", "required": False, "default": 1}}}
    assert await async_setup_component(hass, "script", {"script": scripts})
    await hass.async_block_till_done()


async def test_start_pause_pair_shows_one_and_calls_the_action(hass: HomeAssistant) -> None:
    """The pattern the wizard uses for vacuums: service.<domain>.<action> + status + state/state_not."""
    hass.states.async_set("vacuum.living_room", "docked", {"supported_features": VACUUM_ALL})
    cards = await card_wizard.async_build(hass, {"pattern": "vacuum", "entities": ["vacuum.living_room"]}, "eu", [])
    config = _config(cards=cards)
    await hass.async_add_executor_job(preview.warm_up, "en_US")

    def shown() -> list[str]:
        items = preview.build_model(hass, config, "hall", "cards", 0)[0]["items"]
        return [cards[0]["entities"][item["index"]]["entity"] for item in items]

    assert "service.vacuum.start" in shown() and "service.vacuum.pause" not in shown()
    hass.states.async_set("vacuum.living_room", "cleaning", {"supported_features": VACUUM_ALL})
    assert "service.vacuum.pause" in shown() and "service.vacuum.start" not in shown()

    calls = async_mock_service(hass, "vacuum", "start")
    bridge.async_init(hass, lambda entity_id: None)
    try:
        start = next(item for item in cards[0]["entities"] if item["entity"] == "service.vacuum.start")
        ha_control.button_press(start["entity"], "button", start)
        await hass.async_block_till_done()
    finally:
        bridge.async_shutdown()
    assert [call.data for call in calls] == [{"entity_id": "vacuum.living_room"}]


async def test_vacuum_buttons_follow_supported_features(hass: HomeAssistant) -> None:
    hass.states.async_set("vacuum.small", "docked", {"supported_features": 8192 | 16, "friendly_name": "Small"})
    cards = await card_wizard.async_build(hass, {"pattern": "vacuum", "entities": ["vacuum.small"]}, "eu", [])
    assert [item["entity"] for item in cards[0]["entities"]] == [
        "vacuum.small", "service.vacuum.start", "service.vacuum.return_to_base"]
    assert cards[0]["title"] == "Small"
    assert all(len(item.get("name", "")) <= card_wizard.MAX_NAME for item in cards[0]["entities"])


async def test_vacuum_names_in_the_language_of_home_assistant(hass: HomeAssistant) -> None:
    hass.states.async_set("vacuum.robot", "docked", {"supported_features": VACUUM_ALL})

    async def names(**request) -> dict[str, str]:
        cards = await card_wizard.async_build(hass, {"pattern": "vacuum", "entities": ["vacuum.robot"], **request}, "eu", [])
        return {item["entity"]: item.get("name") for item in cards[0]["entities"]}

    english = await names()
    polish = await names(language="pl")  # the language of the user in the editor
    assert (english["service.vacuum.pause"], polish["service.vacuum.pause"]) == ("Pause", "Pauza")
    hass.config.language = "pl"
    assert await names() == polish
    german = await names(language="de")  # Home Assistant's own names of the actions
    assert german["service.vacuum.pause"] not in ("Pause", "Pauza", "", None)
    assert all(len(name or "") <= card_wizard.MAX_NAME for name in [*english.values(), *polish.values(), *german.values()])
    assert all(len(name or "") <= 12 for name in [*english.values(), *polish.values()])  # fit on a grid button


@pytest.mark.parametrize(("model", "sizes"), [("eu", [8, 3]), ("us-l", [8, 3]), ("us-p", [9, 2])])
async def test_scripts_split_into_cards(hass: HomeAssistant, model: str, sizes: list[int]) -> None:
    await _scripts(hass, 10)
    entities = sorted(hass.states.async_entity_ids("script"))
    cards = await card_wizard.async_build(hass, {"pattern": "scripts", "entities": entities,
                                                 "data": {"script.clean_room": {"room": "kitchen"}}}, model, ["scripts"])
    assert [len(card["entities"]) for card in cards] == sizes
    assert [card["title"] for card in cards] == ["Scripts 1/2", "Scripts 2/2"]
    assert len({card["key"] for card in cards}) == 2 and "scripts" not in {card["key"] for card in cards}
    room = next(item for card in cards for item in card["entities"] if item.get("status") == "script.clean_room")
    assert room == {"entity": "service.script.clean_room", "name": "Clean a room", "icon": "mdi:script-text-play",
                    "status": "script.clean_room", "data": {"room": "kitchen"}}  # only the required field


async def test_lights_of_an_area(hass: HomeAssistant) -> None:
    area = ar.async_get(hass).async_create("Living room")
    registry = er.async_get(hass)
    for i in range(7):
        entry = registry.async_get_or_create("light", "demo", f"l{i}", suggested_object_id=f"living_{i}")
        registry.async_update_entity(entry.entity_id, area_id=area.id)
        hass.states.async_set(entry.entity_id, "off")
    hass.states.async_set("light.elsewhere", "on")
    options = await card_wizard.async_options(hass)
    assert {"id": area.id, "name": "Living room", "lights": 7, "covers": 0} in options["areas"]
    for model, sizes in (("eu", [4, 3]), ("us-p", [6, 1])):
        cards = await card_wizard.async_build(hass, {"pattern": "lights", "area": area.id}, model, [])
        assert [len(card["entities"]) for card in cards] == sizes
        assert {card["type"] for card in cards} == {"cardEntities"}
        assert "light.elsewhere" not in str(cards)


async def test_single_cards(hass: HomeAssistant) -> None:
    hass.states.async_set("climate.room", "heat", {"friendly_name": "A very long name of a climate entity here"})
    hass.states.async_set("media_player.tv", "off")
    hass.states.async_set("alarm_control_panel.home", "disarmed")
    for pattern, entity, kind in (("climate", "climate.room", "cardThermo"), ("media", "media_player.tv", "cardMedia"),
                                  ("alarm", "alarm_control_panel.home", "cardAlarm")):
        cards = await card_wizard.async_build(hass, {"pattern": pattern, "entities": [entity, "light.wrong_domain"]}, "eu", [])
        assert [(card["type"], card["entity"]) for card in cards] == [(kind, entity)]
        assert len(cards[0]["title"]) <= card_wizard.MAX_NAME


async def test_wizard_creates_nothing_and_its_cards_are_valid(hass: HomeAssistant, mqtt_mock, panels_file: Path,
                                                             hass_ws_client) -> None:
    entry = await _setup(hass, mqtt_mock)
    await _scripts(hass)
    hass.states.async_set("vacuum.robot", "docked", {"supported_features": VACUUM_ALL})
    hass.states.async_set("cover.blind", "open", {"supported_features": 15})
    calls = []
    hass.bus.async_listen(EVENT_CALL_SERVICE, calls.append)
    states_before = sorted(hass.states.async_entity_ids())
    client = await hass_ws_client(hass)
    await client.send_json({"id": 1, "type": f"{DOMAIN}/editor/wizard_options"})
    response = await client.receive_json()
    assert response["success"], response
    options = response["result"]
    assert {"entity": "script.clean_room", "name": "Clean a room",
            "fields": [{"key": "room", "name": "Room", "required": True, "default": "kitchen"}]} in options["scripts"]
    assert next(row for row in options["vacuums"] if row["entity"] == "vacuum.robot")["buttons"] == [
        "start", "pause", "stop", "return_to_base", "clean_spot", "locate"]
    cards = []
    for number, request in enumerate(({"pattern": "scripts", "entities": ["script.s0", "script.clean_room"],
                                       "data": {"script.clean_room": {"room": "hall"}}},
                                      {"pattern": "vacuum", "entities": ["vacuum.robot"]},
                                      {"pattern": "covers", "entities": ["cover.blind"]}), 2):
        await client.send_json({"id": number, "type": f"{DOMAIN}/editor/wizard", **request})
        cards += (await client.receive_json())["result"]["cards"]
    await hass.async_block_till_done()
    assert calls == [] and sorted(hass.states.async_entity_ids()) == states_before
    config = _config(cards=cards)
    await client.send_json({"id": 9, "type": f"{DOMAIN}/editor/validate", "config": config})
    issues = (await client.receive_json())["result"]["issues"]
    assert [issue for issue in issues if issue["severity"] == "error" and issue["path"][2:3] == ["cards"]] == []
    await hass.async_add_executor_job(preview.warm_up, "en_US")
    for index in range(len(cards)):
        assert preview.build_model(hass, config, "hall", "cards", index)[0]["layout"] in ("cardGrid", "cardGrid2",
                                                                                         "cardEntities")
    await _unload(hass, entry)
