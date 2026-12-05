"""Tasmota side: the Berry driver files, and the Tasmota / driver versions the integration reads."""
from __future__ import annotations

import json
from pathlib import Path
import re
import zipfile

from homeassistant.core import HomeAssistant
from homeassistant.helpers import issue_registry as ir

from pytest_homeassistant.common import async_fire_mqtt_message

from custom_components.nspanel_lovelace_ui.const import BERRY_DRIVER_VERSION, DOMAIN
from custom_components.nspanel_lovelace_ui.diagnostics import async_get_config_entry_diagnostics
from custom_components.nspanel_lovelace_ui.runtime import tasmota_version

from .conftest import published, wait_for
from .test_entities import _setup, _unload

ROOT = Path(__file__).resolve().parents[1]
DRIVER = ROOT / "tasmota" / "autoexec.be"


def test_tapp_contains_the_current_driver() -> None:
    """Releases ship nsp-lovelace-driver.tapp: it must be the same code as autoexec.be."""
    with zipfile.ZipFile(ROOT / "tasmota" / "nsp-lovelace-driver.tapp") as tapp:
        assert tapp.namelist() == ["autoexec.be"]
        packed = tapp.read("autoexec.be").decode("utf-8")
    assert packed.splitlines() == DRIVER.read_text(encoding="utf-8").splitlines()


def test_driver_version_matches_the_integration() -> None:
    match = re.search(r"var version_of_this_script = (\d+)", DRIVER.read_text(encoding="utf-8"))
    assert match and int(match.group(1)) == BERRY_DRIVER_VERSION


def test_driver_has_no_preprocessor_like_comments() -> None:
    """Tasmota 15.4+ has a Berry pre-processor: comments must not look like #if/#define directives."""
    for line in DRIVER.read_text(encoding="utf-8").splitlines():
        assert not re.match(r"\s*#\s*(if|ifdef|ifndef|define|else|elif|endif|include|undef)\b", line), line


def test_tasmota_version_parsing() -> None:
    assert tasmota_version("16.0.0(release-nspanel)") == (16, 0)
    assert tasmota_version("15.4.0.1(tasmota32)") == (15, 4)
    assert tasmota_version("unknown") is None and tasmota_version(None) is None


async def test_versions_are_read_and_checked(hass: HomeAssistant, mqtt_mock, panels_file: Path) -> None:
    entry = await _setup(hass, mqtt_mock)
    # Asked at start (and again when the panel restarts or MQTT reconnects).
    await wait_for(hass, lambda: published(mqtt_mock, "cmnd/nspanel_test/Status") and
                   published(mqtt_mock, "cmnd/nspanel_test/GetDriverVersion"))
    assert published(mqtt_mock, "cmnd/nspanel_test/Status")[0] == "2"
    issues = ir.async_get(hass)

    async_fire_mqtt_message(hass, "stat/nspanel_test/STATUS2", json.dumps(
        {"StatusFWR": {"Version": "14.3.0(tasmota32)", "Core": "3_1_1"}}))
    async_fire_mqtt_message(hass, "stat/nspanel_test/RESULT", json.dumps({"nlui_driver_version": "9"}))
    await hass.async_block_till_done()
    assert issues.async_get_issue(DOMAIN, "tasmota_old_living_room") is not None
    assert issues.async_get_issue(DOMAIN, "berry_driver_outdated_living_room") is not None

    # After the updates (the driver may answer on tele/.../RESULT too).
    async_fire_mqtt_message(hass, "stat/nspanel_test/STATUS2", json.dumps(
        {"StatusFWR": {"Version": "16.0.0(release-nspanel)", "Core": "3_3_12"}}))
    async_fire_mqtt_message(hass, "tele/nspanel_test/RESULT", json.dumps({"nlui_driver_version": str(BERRY_DRIVER_VERSION)}))
    await hass.async_block_till_done()
    assert issues.async_get_issue(DOMAIN, "tasmota_old_living_room") is None
    assert issues.async_get_issue(DOMAIN, "berry_driver_outdated_living_room") is None
    data = await async_get_config_entry_diagnostics(hass, entry)
    assert data["panels"]["living_room"]["tasmota"] == {
        "tasmota": "16.0.0(release-nspanel)", "core": "3_3_12", "driver": BERRY_DRIVER_VERSION}

    # A panel restart asks again.
    count = len(published(mqtt_mock, "cmnd/nspanel_test/Status"))
    async_fire_mqtt_message(hass, "tele/nspanel_test/RESULT", json.dumps({"CustomRecv": "event,startup,55,eu"}))
    await wait_for(hass, lambda: len(published(mqtt_mock, "cmnd/nspanel_test/Status")) > count)
    await _unload(hass, entry)
