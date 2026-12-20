"""Snapshots of the messages sent to the panel: a refactoring may not change a single byte.

UPDATE_SNAPSHOTS=1 writes fixtures/payloads.json again (only for an intended change).
"""
from __future__ import annotations

from datetime import UTC, datetime
import itertools
import json
import os
from pathlib import Path
from unittest.mock import patch

import pytest
import yaml

from homeassistant.core import HomeAssistant, SupportsResponse

FIXTURES = Path(__file__).parent / "fixtures"
SNAPSHOT = FIXTURES / "payloads.json"
NOW = datetime(2026, 1, 15, 12, 0, tzinfo=UTC)


def cards() -> dict:
    return yaml.safe_load((FIXTURES / "payload_cards.yaml").read_text(encoding="utf-8"))


def set_states(hass: HomeAssistant, active: bool = False) -> None:
    """Ordinary entities of many domains; active: the second set of states."""
    on = "on" if active else "off"
    for entity_id, state, attributes in (
        ("light.lamp", "on", {"rgb_color": (255, 120, 0), "brightness": 128, "supported_color_modes": ["rgb"]}),
        ("switch.a", on, {}), ("switch.b", "on", {}), ("binary_sensor.door", on, {"device_class": "door"}),
        ("cover.blind", "open", {"current_position": 40, "supported_features": 15, "device_class": "blind"}),
        ("number.level", "5", {"min": 0, "max": 10}), ("input_select.mode", "Home", {"options": ["Home", "Away"]}),
        ("timer.tea", "active" if active else "idle", {"duration": "0:03:00"}), ("fan.air", on, {"percentage": 33}),
        ("sensor.temperature", "21.5", {"device_class": "temperature", "unit_of_measurement": "°C"}),
        ("sensor.energy", "1234", {"device_class": "power", "unit_of_measurement": "W"}),
        ("script.evening", on, {"current": int(active)}), ("script.vacuum_toggle", "off", {}),
        ("vacuum.robot", "cleaning" if active else "docked", {}), ("lock.door", "locked", {}),
        ("scene.movie", "unknown", {}), ("button.restart", "unknown", {}), ("person.somebody", "home", {}),
        ("media_player.tv", "playing" if active else "off",
         {"media_title": "Film", "volume_level": 0.4, "supported_features": 33152, "shuffle": False}),
        ("alarm_control_panel.home", "armed_away" if active else "disarmed", {"supported_features": 7}),
        ("climate.room", "heat", {"temperature": 21, "current_temperature": 20.5, "min_temp": 7, "max_temp": 30,
                                  "hvac_modes": ["off", "heat", "cool"], "preset_modes": ["eco"], "target_temp_step": 0.5}),
        ("input_text.note", "Note", {}), ("sun.sun", "above_horizon", {}),
        ("weather.home", "rainy" if active else "sunny", {"temperature": 5, "humidity": 70}),
    ):
        name = entity_id.split(".")[1].replace("_", " ").title()
        hass.states.async_set(entity_id, state, {"friendly_name": name, **attributes})


def register_forecast(hass: HomeAssistant) -> None:
    async def _forecast(call):
        return {"weather.home": {"forecast": [
            {"datetime": f"2026-01-{15 + i}T{i:02}:00:00+00:00", "condition": ("sunny", "snowy", "cloudy")[i % 3],
             "temperature": i, "humidity": 50 + i} for i in range(4)]}}
    hass.services.async_register("weather", "get_forecasts", _forecast, supports_response=SupportsResponse.ONLY)


class Capture:
    def __init__(self) -> None:
        self.messages: list[str] = []

    def put(self, message, *_args) -> None:
        self.messages.append(message[1])


async def _messages(hass: HomeAssistant, model: str, active: bool) -> dict[str, list[str]]:
    from custom_components.nspanel_lovelace_ui.backend import panel_cards
    from custom_components.nspanel_lovelace_ui.backend.libs import home_assistant as bridge
    from custom_components.nspanel_lovelace_ui.backend.panel import LovelaceUIPanel

    set_states(hass, active)
    register_forecast(hass)
    bridge.async_init(hass, lambda entity_id: None)
    counter = itertools.count()
    out = Capture()
    settings = {"panelSendTopic": "t", "panelRecvTopic": "r", "locale": "pl_PL", "timeZone": "Europe/Warsaw",
                "timeFormat": "%H:%M", "dateFormat": "full", "model": model, **cards()}
    result: dict[str, list[str]] = {}

    def _render_all(panel) -> None:
        for card in [*panel.cards.values(), *panel.hidden_cards.values(), panel.screensaver]:
            out.messages.clear()
            if card is panel.screensaver:
                card.invalidate()
                panel.display_version = 55
            card.render()
            result[card.config.get("title") or card.type] = list(out.messages)

    try:
        with patch.object(panel_cards, "iid", lambda: f"id{next(counter)}"):
            panel = await hass.async_add_executor_job(LovelaceUIPanel, "test", settings, out)
            for _ in range(2):  # the first render subscribes templates and the forecast
                await hass.async_block_till_done()
                await hass.async_add_executor_job(_render_all, panel)
                for _ in range(20):
                    await hass.async_add_executor_job(__import__("time").sleep, 0.02)
                    await hass.async_block_till_done()
            await hass.async_add_executor_job(_render_all, panel)
    finally:
        bridge.async_shutdown()
    return result


@pytest.mark.parametrize("active", [False, True])
@pytest.mark.parametrize("model", ["eu", "us-l", "us-p"])
async def test_messages_to_the_panel_are_unchanged(hass: HomeAssistant, model: str, active: bool) -> None:
    messages = await _messages(hass, model, active)
    key = f"{model}/{'active' if active else 'idle'}"
    stored = json.loads(SNAPSHOT.read_text(encoding="utf-8")) if SNAPSHOT.exists() else {}
    if os.environ.get("UPDATE_SNAPSHOTS"):
        stored[key] = messages
        SNAPSHOT.write_text(json.dumps(stored, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        return
    assert messages == stored[key]
