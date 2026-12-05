"""Event per panel: swipes on the screensaver (the display firmware sends them; upstream #943).

Automations trigger on the entity's event type: swipe_up, swipe_down, swipe_left, swipe_right.
"""
from __future__ import annotations

from homeassistant.components.event import EventEntity
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import NSPanelConfigEntry
from .const import SIGNAL_GESTURE
from .entity import NSPanelEntity

GESTURES = {"swipeUp": "swipe_up", "swipeDown": "swipe_down", "swipeLeft": "swipe_left", "swipeRight": "swipe_right"}


async def async_setup_entry(hass: HomeAssistant, entry: NSPanelConfigEntry,
                            async_add_entities: AddConfigEntryEntitiesCallback) -> None:
    async_add_entities(GestureEvent(entry, worker.name) for worker in entry.runtime_data.workers.values())


class GestureEvent(NSPanelEntity, EventEntity):

    _attr_event_types = list(GESTURES.values())

    def __init__(self, entry: NSPanelConfigEntry, panel: str) -> None:
        super().__init__(entry, panel, "gesture")

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self.async_on_remove(async_dispatcher_connect(self.hass, SIGNAL_GESTURE, self._on_gesture))

    @callback
    def _on_gesture(self, panel: str, gesture: str) -> None:
        if panel == self._panel and gesture in GESTURES:
            self._trigger_event(GESTURES[gesture])
            self.async_write_ha_state()
