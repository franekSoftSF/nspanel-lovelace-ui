"""Runtime: wires the panel backend to Home Assistant's MQTT, event bus and time tracking."""
from __future__ import annotations

import asyncio
from collections.abc import Callable
from datetime import datetime, timedelta
import json
import logging
import queue
import re
import threading
from typing import Any

from homeassistant.components import mqtt
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.event import async_call_later, async_track_time_change, async_track_time_interval

from .backend.wifi import redact
from .backend.libs import home_assistant as bridge
from .const import BERRY_DRIVER_VERSION, DOMAIN, ESPHOME_EVENT, SIGNAL_GESTURE, SIGNAL_PANEL_STATE, TASMOTA_TESTED

_LOGGER = logging.getLogger(__name__)

_STOP = object()


def panel_settings(settings: dict[str, Any], default_time_zone: str) -> dict[str, dict[str, Any]]:
    """Per-panel settings with the same inheritance as the add-on (main.setup_panels)."""
    panels = {}
    for name, panel in settings["nspanels"].items():
        panel = dict(panel)
        panel.setdefault("timeZone", settings.get("timeZone", default_time_zone))
        panel.setdefault("locale", settings.get("locale", "en_US"))
        panel.setdefault("hiddenCards", settings.get("hiddenCards", []))
        panel.setdefault("timeFormat", settings.get("timeFormat", "%H:%M"))
        panel.setdefault("dateFormat", settings.get("dateFormat", "full"))
        panels[name] = panel
    return panels


_ENTITY_ID = re.compile(r"^[a-z0-9_]+\.[a-z0-9_]+$")
# Not Home Assistant entities: panel-internal pseudo domains.
_PSEUDO_DOMAINS = {"navigate", "iText", "delete", "service"}
# Read by the backend without being configured (brightness schedules use sunrise/sunset).
_ALWAYS_RELEVANT = {"sun.sun"}


def referenced_entities(settings: Any) -> frozenset[str]:
    """Every string in the configuration that looks like an entity ID."""
    found: set[str] = set(_ALWAYS_RELEVANT)
    pending = [settings]
    while pending:
        value = pending.pop()
        if isinstance(value, dict):
            pending.extend(value.values())
        elif isinstance(value, list):
            pending.extend(value)
        elif isinstance(value, str) and _ENTITY_ID.match(value) and value.split(".", 1)[0] not in _PSEUDO_DOMAINS:
            found.add(value)
    return frozenset(found)


class OutQueue:
    """``queue.put`` used by the backend; forwards messages to the loop in order."""

    def __init__(self, hass: HomeAssistant, sink: asyncio.Queue) -> None:
        self._hass = hass
        self._sink = sink

    def put(self, msg: tuple, block: bool = True, timeout: float | None = None) -> None:  # noqa: ARG002
        self._hass.loop.call_soon_threadsafe(self._sink.put_nowait, msg)


def card_info(card: Any) -> dict[str, Any]:
    """What the entities show about a card (read in the worker thread, plain values only)."""
    return {"type": card.type, "title": card.title or card.type, "iid": card.iid,
            "key": card.navigate_key, "hidden": card.hidden}


def panel_text(text: Any) -> str:
    """Text for a CustomSend field: '~' separates fields, so it may not appear in it."""
    return str(text).replace("~", "-").replace("\r\n", "\n").replace("\n", "\r\n")


def tasmota_version(text: Any) -> tuple[int, int] | None:
    """(major, minor) of a Tasmota version such as "16.0.0(release-nspanel)" or "15.4.0.1(tasmota32)"."""
    match = re.match(r"\s*(\d+)\.(\d+)", text) if isinstance(text, str) else None
    return (int(match.group(1)), int(match.group(2))) if match else None


class PanelWorker:
    """One thread per panel, like the add-on: the panel code is synchronous."""

    def __init__(self, name: str, settings: dict[str, Any], out: OutQueue, use_ha_api: bool,
                 on_page: Callable[[str, dict[str, Any]], None] | None = None,
                 on_gesture: Callable[[str, str], None] | None = None) -> None:
        self.name = name
        self.settings = settings
        self.recv_topic = settings["panelRecvTopic"]
        self.inbox: queue.Queue = queue.Queue()
        self.panel = None
        self._out = out
        self._use_ha_api = use_ha_api
        self._on_page = on_page
        self._on_gesture = on_gesture
        self._thread = threading.Thread(target=self._run, name=f"nspanel-{name}", daemon=True)

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self.inbox.put(_STOP)

    def join(self, timeout: float) -> None:
        self._thread.join(timeout)

    def _run(self) -> None:
        from .backend.panel import LovelaceUIPanel  # imported here: loads Babel/translations off the loop

        try:
            self.panel = LovelaceUIPanel(self.name, self.settings, self._out, use_ha_api=self._use_ha_api)
        except Exception:  # noqa: BLE001
            _LOGGER.exception("Failed to initialize panel '%s'", self.name)
            return
        if self._on_page is not None:
            self.panel.on_page_change = lambda card: self._on_page(self.name, card_info(card))
        if self._on_gesture is not None:
            self.panel.on_gesture = lambda gesture: self._on_gesture(self.name, gesture)
        while True:
            msg = self.inbox.get()
            if msg is _STOP:
                return
            try:
                kind, value = msg
                if kind == "MQTT:":
                    self.panel.customrecv_event_callback(value)
                elif kind == "HA:":
                    self.panel.ha_event_callback(value)
                elif kind == "TIME:":
                    self.panel.on_time_tick(value)
                elif kind == "NOTIFY:":
                    self.panel.show_notification(*value)
                elif kind == "SLEEP:":
                    self.panel.sleep_screen(value)
                elif kind == "WAKE:":
                    self.panel.wake_screen()
            except Exception:  # noqa: BLE001
                _LOGGER.exception("Panel '%s' failed while handling %s", self.name, msg)


class NSPanelRuntime:
    """Everything one config entry runs; created and stopped on the event loop."""

    def __init__(self, hass: HomeAssistant, settings: dict[str, Any]) -> None:
        self.hass = hass
        self.settings = settings
        self.use_ha_api = bool(settings.get("use_ha_api"))
        self.workers: dict[str, PanelWorker] = {}
        self._outbox: asyncio.Queue = asyncio.Queue()
        self._unsubs: list[Callable[[], None]] = []
        self._sender: asyncio.Task | None = None
        # Reported by the display in "event,startup,<version>,<model>": name -> {version, model}.
        self.panel_state: dict[str, dict[str, Any]] = {}
        # Progress of a running display update (Berry driver): name -> {complete, error}.
        self.panel_flash: dict[str, dict[str, Any]] = {}
        # Card the panel shows (card_info), set on every page switch: name -> info.
        self.panel_page: dict[str, dict[str, Any]] = {}
        # Tasmota panels: firmware ("16.0.0(release-nspanel)") and Berry driver version: name -> info.
        self.panel_tasmota: dict[str, dict[str, Any]] = {}
        self._stat_topics: dict[str, PanelWorker] = {}
        # Screensaver notifications with a timeout: name -> cancel callback.
        self._notify_timers: dict[str, Callable[[], None]] = {}
        # Local firmware package and how panels reach it (set by __init__ before async_start).
        self.firmware: Any = None
        self.firmware_base_url: str | None = None
        self.http_state: Any = None

    def firmware_url(self, filename: str) -> str | None:
        if self.firmware_base_url is None or self.http_state is None:
            return None
        return self.firmware_base_url + self.http_state.path(filename)

    async def async_start(self) -> None:
        hass = self.hass
        bridge.async_init(hass, self._on_ha_update, referenced_entities(self.settings))
        out = OutQueue(hass, self._outbox)
        for name, panel in panel_settings(self.settings, hass.config.time_zone).items():
            self.workers[panel["panelRecvTopic"]] = PanelWorker(name, panel, out, self.use_ha_api,
                                                               on_page=self._on_page_threadsafe,
                                                               on_gesture=self._on_gesture_threadsafe)
        self._sender = hass.async_create_background_task(self._async_send_loop(), "nspanel_lovelace_ui sender")

        if self.use_ha_api:
            self._unsubs.append(hass.bus.async_listen(ESPHOME_EVENT, self._on_esphome_event))
        else:
            for topic in self.workers:
                self._unsubs.append(await mqtt.async_subscribe(hass, topic, self._on_mqtt_message, qos=0))
            # Command results (Status 2, GetDriverVersion) arrive on stat/<topic>/... (default FullTopic).
            for worker in self.workers.values():
                if prefix := self._stat_prefix(worker):
                    for topic in (f"{prefix}/RESULT", f"{prefix}/STATUS2"):
                        self._stat_topics[topic] = worker
                        self._unsubs.append(await mqtt.async_subscribe(hass, topic, self._on_stat_message, qos=0))
            self._unsubs.append(mqtt.async_subscribe_connection_status(hass, self._on_mqtt_connection))

        self._unsubs.append(async_track_time_change(hass, self._on_minute, second=0))
        # Brightness schedules and the countdown of an open timer popup.
        self._unsubs.append(async_track_time_interval(hass, self._on_second, timedelta(seconds=1)))

        for worker in self.workers.values():
            worker.start()
            # The add-on asked for a redraw after subscribing; the panel ignores it until a page is set.
            worker.inbox.put(("MQTT:", "event,renderCurrentPage"))
            self._ask_versions(worker)

    async def async_stop(self) -> None:
        while self._unsubs:
            self._unsubs.pop()()
        while self._notify_timers:
            self._notify_timers.popitem()[1]()
        for worker in self.workers.values():
            worker.stop()
        await self.hass.async_add_executor_job(self._join_workers)
        if self._sender is not None:
            self._sender.cancel()
        bridge.async_shutdown()

    def _join_workers(self) -> None:
        for worker in self.workers.values():
            worker.join(5)

    @staticmethod
    def _has_schedule(settings: dict[str, Any]) -> bool:
        return any(isinstance(settings.get(key), list) for key in ("sleepBrightness", "screenBrightness"))

    # --- inbound ------------------------------------------------------------------------

    def _broadcast(self, msg: tuple[str, str]) -> None:
        for worker in self.workers.values():
            worker.inbox.put(msg)

    @callback
    def _on_ha_update(self, entity_id: str) -> None:
        self._broadcast(("HA:", entity_id))

    @callback
    def _on_mqtt_message(self, msg: mqtt.ReceiveMessage) -> None:
        worker = self.workers.get(msg.topic)
        if worker is None:
            return
        payload = msg.payload
        if isinstance(payload, bytes):
            try:
                payload = payload.decode("utf-8")
            except UnicodeDecodeError:
                _LOGGER.warning("Ignoring non UTF-8 payload on %s", msg.topic)
                return
        if not payload:
            return
        try:
            data = json.loads(payload)
        except ValueError:
            _LOGGER.debug("Ignoring non-JSON payload on %s: %s", msg.topic, payload)
            return
        if isinstance(data, dict) and isinstance(data.get("CustomRecv"), str):
            self._observe(worker, data["CustomRecv"])
            worker.inbox.put(("MQTT:", data["CustomRecv"]))
        elif isinstance(data, dict) and isinstance(data.get("Flashing"), dict):
            self._observe_flashing(worker, data["Flashing"])
        elif isinstance(data, dict):
            self._observe_versions(worker, data)

    @callback
    def _on_esphome_event(self, event: Event) -> None:
        worker = self.workers.get(event.data.get("device_id"))
        if worker is not None and isinstance(event.data.get("CustomRecv"), str):
            self._observe(worker, event.data["CustomRecv"])
            worker.inbox.put(("MQTT:", event.data["CustomRecv"]))

    @callback
    def _observe_flashing(self, worker: PanelWorker, flashing: dict[str, Any]) -> None:
        """Berry driver: {"Flashing": {"complete": <percent>}} or {"Flashing": {"error": "..."}}."""
        state = dict(self.panel_flash.get(worker.name, {}))
        if isinstance(flashing.get("error"), str):
            state["error"] = flashing["error"][:200]
        complete = flashing.get("complete")
        if type(complete) is int and 0 <= complete <= 100:
            state["complete"] = complete
        if state != self.panel_flash.get(worker.name):
            self.panel_flash[worker.name] = state
            async_dispatcher_send(self.hass, SIGNAL_PANEL_STATE, worker.name)

    @callback
    def _observe(self, worker: PanelWorker, message: str) -> None:
        """Remember the display firmware version and model from the startup event."""
        fields = message.split(",")
        if len(fields) >= 4 and fields[0] == "event" and fields[1] == "startup":
            try:
                version = int(fields[2])
            except ValueError:
                return
            state = {"version": version, "model": fields[3]}
            self._ask_versions(worker)  # the panel restarted (maybe after a Tasmota or driver update)
            if self.panel_state.get(worker.name) != state:
                self.panel_state[worker.name] = state
                async_dispatcher_send(self.hass, SIGNAL_PANEL_STATE, worker.name)

    @callback
    def _on_mqtt_connection(self, connected: bool) -> None:
        if connected:
            self._broadcast(("MQTT:", "event,renderCurrentPage"))
            for worker in self.workers.values():
                self._ask_versions(worker)

    # --- Tasmota and Berry driver versions (diagnostics, repairs) -------------------------

    @staticmethod
    def _stat_prefix(worker: PanelWorker) -> str | None:
        """stat/<topic> for cmnd/<topic>/CustomSend (Tasmota's default FullTopic %prefix%/%topic%/)."""
        parts = worker.settings["panelSendTopic"].split("/")
        if len(parts) >= 3 and parts[0] == "cmnd" and parts[-1] == "CustomSend":
            return "/".join(["stat", *parts[1:-1]])
        return None

    @callback
    def _ask_versions(self, worker: PanelWorker) -> None:
        if self.use_ha_api or self._stat_prefix(worker) is None:
            return
        self._outbox.put_nowait((self._command_topic(worker, "Status"), "2"))
        self._outbox.put_nowait((self._command_topic(worker, "GetDriverVersion"), ""))

    @callback
    def _on_stat_message(self, msg: mqtt.ReceiveMessage) -> None:
        worker = self._stat_topics.get(msg.topic)
        payload = msg.payload.decode("utf-8", "replace") if isinstance(msg.payload, bytes) else msg.payload
        try:
            data = json.loads(payload)
        except (TypeError, ValueError):
            return
        if worker is not None and isinstance(data, dict):
            self._observe_versions(worker, data)

    @callback
    def _observe_versions(self, worker: PanelWorker, data: dict[str, Any]) -> None:
        info = dict(self.panel_tasmota.get(worker.name, {}))
        if "nlui_driver_version" in data:
            try:
                info["driver"] = int(str(data["nlui_driver_version"]).strip())
            except ValueError:
                return
        elif isinstance(data.get("StatusFWR"), dict) and isinstance(data["StatusFWR"].get("Version"), str):
            info["tasmota"] = data["StatusFWR"]["Version"]
            if isinstance(data["StatusFWR"].get("Core"), str):
                info["core"] = data["StatusFWR"]["Core"]
        else:
            return
        if info != self.panel_tasmota.get(worker.name):
            self.panel_tasmota[worker.name] = info
            self._version_issues(worker.name, info)
            async_dispatcher_send(self.hass, SIGNAL_PANEL_STATE, worker.name)

    @callback
    def _version_issues(self, name: str, info: dict[str, Any]) -> None:
        driver = info.get("driver")
        if driver is not None and driver < BERRY_DRIVER_VERSION:
            ir.async_create_issue(
                self.hass, DOMAIN, f"berry_driver_outdated_{name}", is_fixable=False,
                severity=ir.IssueSeverity.WARNING, translation_key="berry_driver_outdated",
                translation_placeholders={"panel": name, "version": str(driver), "current": str(BERRY_DRIVER_VERSION)})
        elif driver is not None:
            ir.async_delete_issue(self.hass, DOMAIN, f"berry_driver_outdated_{name}")
        version = tasmota_version(info.get("tasmota"))
        if version is not None and version < TASMOTA_TESTED:
            ir.async_create_issue(
                self.hass, DOMAIN, f"tasmota_old_{name}", is_fixable=False,
                severity=ir.IssueSeverity.WARNING, translation_key="tasmota_old",
                translation_placeholders={"panel": name, "version": str(info["tasmota"]),
                                          "tested": ".".join(map(str, TASMOTA_TESTED))})
        elif version is not None:
            ir.async_delete_issue(self.hass, DOMAIN, f"tasmota_old_{name}")

    @callback
    def _on_minute(self, now: datetime) -> None:
        self._broadcast(("TIME:", "minute"))
        if now.minute == 0:
            self._broadcast(("TIME:", "hour"))

    @callback
    def _on_second(self, now: datetime) -> None:  # noqa: ARG002
        for worker in self.workers.values():
            panel = worker.panel
            if self._has_schedule(worker.settings) or (panel is not None and panel.timer_popup_open):
                worker.inbox.put(("TIME:", "second"))

    # --- outbound -----------------------------------------------------------------------

    def worker_by_name(self, name: str) -> PanelWorker:
        for worker in self.workers.values():
            if worker.name == name:
                return worker
        raise KeyError(name)

    def _command_topic(self, worker: PanelWorker, command: str) -> str:
        prefix, separator, suffix = worker.settings["panelSendTopic"].rpartition("/")
        if not separator or suffix != "CustomSend":
            raise ValueError("panelSendTopic must end with /CustomSend to send Tasmota commands")
        return f"{prefix}/{command}"

    @callback
    def async_flash_display(self, name: str, url: str) -> None:
        """Tasmota: FlashNextion <url>; ESPHome: the api call with command 255 (as the add-on)."""
        worker = self.worker_by_name(name)
        self.panel_flash[name] = {}
        if self.use_ha_api:
            self._outbox.put_nowait((worker.settings["panelSendTopic"], url, 255))
        else:
            self._outbox.put_nowait((self._command_topic(worker, "FlashNextion"), url))
        _LOGGER.info("Requested display firmware update of %s from %s", name, url)

    @callback
    def async_update_berry_driver(self, name: str, url: str) -> None:
        """Tasmota: UpdateDriverVersion <url> (downloads autoexec.be and restarts)."""
        if self.use_ha_api:
            raise ValueError("the Berry driver exists only on Tasmota")
        worker = self.worker_by_name(name)
        self._outbox.put_nowait((self._command_topic(worker, "UpdateDriverVersion"), url))
        _LOGGER.info("Requested Berry driver update of %s from %s", name, url)

    # --- page, navigation and notifications (entities and actions) ----------------------

    def _on_gesture_threadsafe(self, name: str, gesture: str) -> None:
        """Called from a worker thread: a swipe on the screensaver (event entity)."""
        self.hass.loop.call_soon_threadsafe(async_dispatcher_send, self.hass, SIGNAL_GESTURE, name, gesture)

    def _on_page_threadsafe(self, name: str, info: dict[str, Any]) -> None:
        """Called from a worker thread after a page switch."""
        self.hass.loop.call_soon_threadsafe(self._async_on_page, name, info)

    @callback
    def _async_on_page(self, name: str, info: dict[str, Any]) -> None:
        if self.panel_page.get(name) != info:
            self.panel_page[name] = info
            async_dispatcher_send(self.hass, SIGNAL_PANEL_STATE, name)

    def cards(self, name: str) -> list[dict[str, Any]]:
        """Cards of a panel (top level first, then hidden ones), empty until the worker is ready."""
        panel = self.worker_by_name(name).panel
        if panel is None:
            return []
        return [card_info(card) for card in [*panel.cards.values(), *panel.hidden_cards.values()]]

    @callback
    def async_navigate(self, name: str, iid: str) -> None:
        """Show a card like a navigate.<iid> button would (the back button returns to the current one)."""
        self.worker_by_name(name).inbox.put(("MQTT:", f"event,buttonPress2,navigate.{iid},button"))

    def on_screensaver(self, name: str) -> bool:
        return self.panel_page.get(name, {}).get("type", "screensaver").startswith("screensaver")

    @callback
    def async_notify(self, name: str, message: str, title: str = "", mode: str = "auto",
                     timeout: int = 0) -> None:
        """mode: screensaver (text on the screensaver), popup (notification page) or auto."""
        worker = self.worker_by_name(name)
        title, message = panel_text(title), panel_text(message)
        if mode == "screensaver" or (mode == "auto" and self.on_screensaver(name)):
            self._outbox.put_nowait((worker.settings["panelSendTopic"], f"notify~{title}~{message}"))
            self._cancel_notify_timer(name)
            if timeout:  # the screensaver text disappears after timeout seconds (#699)
                self._notify_timers[name] = async_call_later(
                    self.hass, timeout, callback(lambda _now: self.async_clear_notification(name)))  # in the loop
        else:
            worker.inbox.put(("NOTIFY:", (title, message, timeout)))

    def _cancel_notify_timer(self, name: str) -> None:
        if cancel := self._notify_timers.pop(name, None):
            cancel()

    @callback
    def async_clear_notification(self, name: str) -> None:
        """Close a screensaver notification (the display asks for the screensaver again)."""
        self._cancel_notify_timer(name)
        self._outbox.put_nowait((self.worker_by_name(name).settings["panelSendTopic"], "notify~~"))

    @callback
    def async_wake(self, name: str) -> None:
        """Like a touch on the screensaver: the panel shows its card at normal brightness.

        Goes through the panel logic (the event a touch sends), not the HMI command 'wake': that one
        only clicks the screensaver's touch area and did not brighten the screen on a real panel.
        Also ends a sleep_screen (on a card the screen is awake already).
        """
        self.worker_by_name(name).inbox.put(("WAKE:", None))

    @callback
    def async_sleep(self, name: str, brightness: int = 0) -> None:
        """Show the screensaver at this brightness (0 = dark) until a touch or async_wake."""
        self.worker_by_name(name).inbox.put(("SLEEP:", brightness))

    @callback
    def async_buzzer(self, name: str, pattern: str = "2,2,2") -> None:
        """Tasmota: Buzzer <count>,<on>,<off> (tenths of a second)."""
        if self.use_ha_api:
            raise ValueError("the buzzer command exists only on Tasmota")
        self._outbox.put_nowait((self._command_topic(self.worker_by_name(name), "Buzzer"), pattern))

    async def _async_send_loop(self) -> None:
        while True:
            msg = await self._outbox.get()
            try:
                await self._async_send(msg)
            except Exception:  # noqa: BLE001
                _LOGGER.exception("Failed to send %s", tuple(redact(str(part)) for part in msg))

    async def _async_send(self, msg: tuple) -> None:
        if self.use_ha_api:
            service = f"{msg[0]}_nspanelui_api_call"
            data = {"data": msg[1], "command": msg[2] if len(msg) > 2 else 2}
            if not self.hass.services.has_service("esphome", service):
                _LOGGER.error("ESPHome action esphome.%s not found", service)
                return
            await self.hass.services.async_call("esphome", service, data, blocking=False)
            return
        topic, payload = msg[0], msg[1]
        await mqtt.async_publish(self.hass, topic, payload, qos=0, retain=False)
