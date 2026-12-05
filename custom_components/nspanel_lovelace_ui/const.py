"""Constants for the NSPanel Lovelace UI integration."""
from __future__ import annotations

from typing import Final

DOMAIN: Final = "nspanel_lovelace_ui"
CONF_CONFIG_FILE: Final = "config_file"
CONF_IMPORT_FILE: Final = "import_file"
CONF_DISABLE_APPS: Final = "disable_appdaemon"
DEFAULT_CONFIG_FILE: Final = "nspanel_lovelace_ui/panels.yaml"
ESPHOME_EVENT: Final = "esphome.nspanel.data"
SERVICE_RELOAD: Final = "reload"
SERVICE_UPDATE_BERRY_DRIVER: Final = "update_berry_driver"
SIGNAL_PANEL_STATE: Final = f"{DOMAIN}_panel_state"
SIGNAL_GESTURE: Final = f"{DOMAIN}_gesture"  # (panel, gesture) - swipes on the screensaver
FIRMWARE_FOLDER: Final = "nspanel_lovelace_ui/firmware"
CONF_FIRMWARE_BASE_URL: Final = "firmware_base_url"
CONF_FIRMWARE_DOWNLOAD: Final = "firmware_download"
SERVICE_DOWNLOAD_FIRMWARE: Final = "download_firmware"
SERVICE_NOTIFY: Final = "notify"
SERVICE_SLEEP_SCREEN: Final = "sleep_screen"
SERVICE_WAKE_SCREEN: Final = "wake_screen"
DATA_DOWNLOAD_ATTEMPTED: Final = f"{DOMAIN}_download_attempted"
ATTR_PANEL: Final = "panel"
# Berry driver in tasmota/autoexec.be (version_of_this_script); older drivers lack flash progress/errors.
BERRY_DRIVER_VERSION: Final = 11
# Oldest Tasmota release the fork was checked with (a real panel ran 15.4.0.1; 16.0 by its changelog).
TASMOTA_TESTED: Final = (15, 4)
