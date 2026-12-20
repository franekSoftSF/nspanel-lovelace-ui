"""Panel state machine, derived from the add-on mqtt-manager (panel.py).

Integration changes: no own scheduler thread (the runtime enqueues minute/hour/tick
messages from Home Assistant's time tracking) and zoneinfo instead of dateutil.
"""
import datetime
import logging
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from . import libs  # noqa: F401
from .libs import home_assistant as _home_assistant  # noqa: F401
from .libs import panel_cmd as _panel_cmd  # noqa: F401
import babel.dates
from .ha_cards import Screensaver, card_factory, detail_open, template_of
from . import ha_control
from .firmware import FirmwareUpdater

NOTIFY_ID = "nspanelNotify"  # internal name of the integration's notification page
# Popups the display opens itself over a card (their close button sends buttonPress2,<page>,bExit).
DETAIL_POPUPS = ("popupLight", "popupShutter", "popupFan", "popupThermo", "popupInSel", "popupTimer")

def _tz(name):
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError, TypeError):
        logging.warning("Unknown timeZone %r, using local time", name)
        return None


class LovelaceUIPanel:

    @property
    def ha(self):
        """Source of states and templates (the card editor's preview replaces it)."""
        return libs.home_assistant

    def __init__(self, name_panel, settings_panel, msg_out_queue, use_ha_api=False):
        self.updater = FirmwareUpdater(settings_panel, msg_out_queue, use_ha_api)
        self.display_version = None
        # Page types that ask for their content (event,renderCurrentPage). Older HMI builds
        # (e.g. 53 before November 2023) do not ask on the screensaver: those are rendered
        # right after the page switch, like the AppDaemon backend did.
        self._requesting_pages = set()
        # Integration: called with the new card after every page switch (current card sensor).
        self.on_page_change = None
        # Integration: called with "swipeUp" / "swipeDown" / "swipeLeft" / "swipeRight" (event entity).
        self.on_gesture = None
        self._last_dim_command = None
        self._last_timeout = None
        # Integration: screensaver brightness set by the sleep_screen action, until a touch or wake_screen.
        self.forced_sleep = None
        self._active_detail = None
        self._last_detail_payload = None
        self.name = name_panel
        self.settings = settings_panel
        self.msg_out_queue = msg_out_queue
        self.sendTopic = self.settings["panelSendTopic"]
        self.recvTopic = self.settings["panelRecvTopic"]
        self.model = self.settings.get("model", "eu")

        self.temp_unit = self.settings.get("temp_unit", "celsius")

        self.current_card = None
        self.privious_cards = []
        self.cards = {}
        self.hidden_cards = {}
        self.screensaver = None
        self.navigate_keys = {}
        self.entity_iids = {}

        # generate cards for input settings
        for c in self.settings.get("cards"):
            iid, card = card_factory(self.settings["locale"], c, self)
             # Check if we acually got a card
            if card:
                self.cards[iid] = card
                # collect nav keys of cards
                if card.navigate_key:
                    self.navigate_keys[card.navigate_key] = iid
                # collect iids of entities
                for e in card.get_iid_entities():
                    self.entity_iids[e[0]] = e[1]

        # setup prev and next iids
        top_level_cards = list(self.cards.values())
        card_iids = [card.iid for card in top_level_cards]
        prev_iids = card_iids[-1:] + card_iids[:-1]
        next_iids = card_iids[1:] + card_iids[: 1]
        if len(card_iids) > 1:
            for prev_iids, card, next_iids in zip(prev_iids, top_level_cards, next_iids):
                (card.iid_prev, card.iid_next) = (prev_iids, next_iids)

        # generate cards for input settings
        for c in self.settings.get("hiddenCards", []):
            iid, card = card_factory(self.settings["locale"], c, self)
            card.hidden = True
            self.hidden_cards[iid] = card
            # collect nav keys of cards
            if card.navigate_key:
                self.navigate_keys[card.navigate_key] = iid
            # collect iids of entities
            for e in card.get_iid_entities():
                self.entity_iids[e[0]] = e[1]

        # check if ha state cache is already populated
        ha_control.wait_for_ha_cache()

        #request templates on cards
        if isinstance(self.settings.get("sleepBrightness",""), str) and self.settings.get("sleepBrightness", "").startswith("ha:"):
            libs.home_assistant.cache_template(self.settings.get("sleepBrightness"))
        if isinstance(self.settings.get("screenBrightness",""), str) and self.settings.get("screenBrightness", "").startswith("ha:"):
            libs.home_assistant.cache_template(self.settings.get("screenBrightness"))
        if template_of(self.settings.get("defaultCard")):
            libs.home_assistant.cache_template(template_of(self.settings.get("defaultCard")))
        # Subscribe now so the first time/date message already carries the text.
        for key in ("timeAdditionalTemplate", "dateAdditionalTemplate", "timeTemplate"):
            self.additional_text(key)
        for c in self.cards.values():
            if hasattr(c, "qrcode"):
                if template_of(c.qrcode):
                    libs.home_assistant.cache_template(template_of(c.qrcode))
            for e in c.entities:
                e.prerender()
        for c in self.hidden_cards.values():
            if hasattr(c, "qrcode"):
                if template_of(c.qrcode):
                    libs.home_assistant.cache_template(template_of(c.qrcode))
            for e in c.entities:
                e.prerender()
        self.screensaver = Screensaver(self.settings["locale"], self.settings["screensaver"], self)
        if self.screensaver.statusIcon1:
            self.screensaver.statusIcon1.prerender()
        if self.screensaver.statusIcon2:
            self.screensaver.statusIcon2.prerender()
        for e in self.screensaver.entities:
            e.prerender()

        libs.panel_cmd.page_type(self.msg_out_queue, self.sendTopic, "pageStartup")


    @property
    def has_brightness_schedule(self):
        return any(isinstance(self.settings.get(key), list) for key in ("sleepBrightness", "screenBrightness"))

    def on_time_tick(self, kind):
        """Called by the runtime: "minute" (second 0), "hour" (minute 0) or "second" (brightness
        schedules, and while a timer popup is open)."""
        if kind == "minute":
            self.update_time()
        elif kind == "hour":
            self.update_date()
        if kind in ("second", "minute") and self.has_brightness_schedule:
            self.dimmode(only_if_changed=True)
        if kind == "second" and self.timer_popup_open:
            self._render_detail()  # the countdown (sent only when it changed)

    @property
    def timer_popup_open(self):
        return self._active_detail is not None and self._active_detail[0] in ("popupTimer", "timer")

    def additional_text(self, key):
        # AppDaemon treats these settings as templates, so the "ha:" prefix is optional.
        # The setting name is the update target: ha_event_callback resends time/date on change.
        template = self.settings.get(key)
        if not isinstance(template, str) or not template:
            return ""
        result = self.ha.get_template(template, key)
        return "" if result is None else str(result)

    def update_time(self):
        use_timezone = _tz(self.settings["timeZone"])
        time_string = datetime.datetime.now(
            use_timezone).strftime(self.settings["timeFormat"])
        # Issue #1405: a template (e.g. the panel's own temperature) instead of the clock.
        # Firmware 55 adds the degree sign to the 128 px clock font; older fonts show only ASCII.
        replacement = self.additional_text("timeTemplate")
        if replacement:
            time_string = replacement
        libs.panel_cmd.send_time(self.msg_out_queue, self.sendTopic, time_string,
                                 self.additional_text("timeAdditionalTemplate"))

    def update_date(self):
        dateformat = self.settings["dateFormat"]
        date_string = babel.dates.format_date(
            datetime.datetime.now(_tz(self.settings["timeZone"])), dateformat, locale=self.settings["locale"])
        # Like AppDaemon, the extra text follows the date directly (use dateFormat: '' for text only).
        libs.panel_cmd.send_date(self.msg_out_queue, self.sendTopic,
                                 date_string + self.additional_text("dateAdditionalTemplate"))

    def searchCard(self, iid):
        if iid in self.navigate_keys:
            iid = self.navigate_keys[iid]
        if iid in self.cards:
            return self.cards[iid]
        if iid in self.hidden_cards:
            return self.hidden_cards[iid]

    def ha_event_callback(self, entity_id):
        if self.updater.active:
            return
        if entity_id in ("timeAdditionalTemplate", "timeTemplate"):
            return self.update_time()
        if entity_id == "dateAdditionalTemplate":
            return self.update_date()
        active_detail = getattr(self, "_active_detail", None)
        if active_detail:
            if entity_id == active_detail[1]:
                self._render_detail()
        elif self.current_card and entity_id in self.current_card.get_entities():
            self.render_current_page(requested=True)

        involved_entities = ha_control.calculate_dim_values(
            self.settings.get("sleepTracking"),
            self.settings.get("sleepTrackingZones", ["not_home", "off"]),
            self.settings.get("sleepBrightness"),
            self.settings.get("screenBrightness"),
            self.settings.get("sleepOverride"),
            timezone=self.settings.get("timeZone", "Europe/Berlin"),
            return_involved_entities=True
        )
        if entity_id in involved_entities:
            self.dimmode()


    def _render_detail(self, force=False):
        detail_type, entity_id, panel_id, options = self._active_detail
        payload = detail_open(self.settings["locale"], detail_type, entity_id, panel_id,
                              self.msg_out_queue, sendTopic=self.sendTopic, options_list=options)
        if payload is None:
            return
        if force or payload != self._last_detail_payload:
            command = libs.panel_cmd.entityUpdateDetail2 if detail_type == "popupInSel" else libs.panel_cmd.entityUpdateDetail
            command(self.msg_out_queue, self.sendTopic, payload)
            self._last_detail_payload = payload

    def render_current_page(self, switchPages=False, requested=False, force=False):
        if self.updater.active:
            return
        if not self.current_card:
            return
        if switchPages or force:
            self._active_detail = None
            self._last_detail_payload = None
        if (switchPages or force) and self.current_card is self.screensaver:
            self.screensaver.invalidate()
        if switchPages:
            self.current_card._layout = None  # the page starts clean (HACard.send_update)
            self._send_sleep_timeout()
            libs.panel_cmd.page_type(self.msg_out_queue, self.sendTopic, self.current_card.type)
            if self.on_page_change:
                self.on_page_change(self.current_card)
        if requested:
            self._requesting_pages.add(self.current_card.type)
            self.current_card.render()
        elif switchPages and self.current_card.type not in self._requesting_pages:
            self.current_card.render()

    def show_notification(self, title, message, timeout=0):
        """Integration: a notification page (popupNotify); its close button returns to the current card."""
        if self.updater.active or not self.current_card:
            return
        self.privious_cards.append(self.current_card)
        self._active_detail = None
        libs.panel_cmd.page_type(self.msg_out_queue, self.sendTopic, "popupNotify")
        libs.panel_cmd.entityUpdateDetail(
            self.msg_out_queue, self.sendTopic,
            f"{NOTIFY_ID}~{title}~65535~~~~~{message}~65535~{int(timeout)}")

    def _send_sleep_timeout(self, force=False):
        """sleepTimeout of the card on the screen (cards may override the panel's), sent when it changes."""
        card = self.current_card
        timeout = self.settings.get("sleepTimeout", 20)
        if card is not None and card is not self.screensaver and card.config.get("sleepTimeout"):
            timeout = card.config.get("sleepTimeout")
        if force or timeout != self._last_timeout:
            libs.panel_cmd.timeout(self.msg_out_queue, self.sendTopic, timeout)
            self._last_timeout = timeout

    def sleep_screen(self, brightness=0):
        """Integration action: show the screensaver at this brightness (0 = dark) until woken.

        The HMI applies the sleep brightness on the screensaver page (dimmode there sets
        dim=dimValue), so the value goes out first and then the page switches.
        """
        if self.updater.active or self.screensaver is None:
            return
        self.forced_sleep = max(0, min(100, int(brightness)))
        self.dimmode()
        if self.current_card is not self.screensaver:
            if self.current_card is not None:
                self.privious_cards.append(self.current_card)
            self.current_card = self.screensaver
            self.render_current_page(switchPages=True)

    def wake_screen(self):
        """Integration action: like a touch on the screensaver (also with doubleTapToUnlock)."""
        if self.updater.active:
            return
        if self.current_card is self.screensaver:
            self.customrecv_event_callback("event,buttonPress2,screensaver,bExit,2")
        if self.forced_sleep is not None:  # on a card already (or the screensaver is disabled)
            self.forced_sleep = None
            self.dimmode()

    def dimmode(self, only_if_changed=False):
        if self.updater.active:
            return
        # send dimmode
        dimValue, dimValueNormal = ha_control.calculate_dim_values(
            self.settings.get("sleepTracking"),
            self.settings.get("sleepTrackingZones", ["not_home", "off"]),
            self.settings.get("sleepBrightness"),
            self.settings.get("screenBrightness"),
            self.settings.get("sleepOverride"),
            timezone=self.settings.get("timeZone", "Europe/Berlin"),
        )
        if self.forced_sleep is not None:
            dimValue = self.forced_sleep

        backgroundColor = self.settings.get("defaultBackgroundColor", "ha-dark")
        if backgroundColor == "ha-dark":
            backgroundColor = 6371
        elif backgroundColor == "black":
            backgroundColor = 0
        fontColor = ""
        featExperimentalSliders = self.settings.get("featExperimentalSliders", 0)
        command = (dimValue, dimValueNormal, backgroundColor, fontColor, featExperimentalSliders)
        if not only_if_changed or command != self._last_dim_command:
            libs.panel_cmd.dimmode(self.msg_out_queue, self.sendTopic, *command)
            self._last_dim_command = command

    def _current_items(self):
        """Card entities plus navItem1/navItem2 overrides (they are addressed by iid too)."""
        items = list(self.current_card.entities)
        navigation = getattr(self.current_card, "navigation_entities", None)
        return items + (navigation() if navigation else [])

    def get_default_card(self):
        defaultCard = self.settings.get("defaultCard")
        if template_of(defaultCard):
            # A template (e.g. by time of day, upstream #1490) gives navigate.<key> or just <key>.
            resolved = libs.home_assistant.get_template(template_of(defaultCard))
            defaultCard = "" if resolved is None else str(resolved).strip()
            if defaultCard and "." not in defaultCard:
                defaultCard = f"navigate.{defaultCard}"
        if defaultCard and "." in defaultCard:
            card = self.searchCard(defaultCard.split(".")[1])
            if card:
                return card
        return list(self.cards.values())[0]

    def customrecv_event_callback(self, msg):
        logging.debug("Recv Message from NsPanel (%s): %s", self.name, msg)
        msg = msg.split(",")
        if len(msg) < 2:
            logging.error("Malformed panel message on '%s': %s", self.name, msg)
            return
        if msg[0] == "event" and msg[1] == "startup" and len(msg) >= 4:
            try:
                self.display_version = int(msg[2])  # firmware features (weather pictures: 55+)
            except ValueError:
                self.display_version = None
            self.current_card = (self.get_default_card() if self.settings.get("screensaver", {}).get("disable", False) else self.screensaver)
            if self.updater.startup(msg):
                return
        if msg[0] == "event" and msg[1] == "buttonPress2":
            result = self.updater.button(msg)
            if result == "resume":
                self.customrecv_event_callback("event,startup")
                return
            if result is not None:
                return
        if self.updater.active:
            return
        # run action based on received command
        if msg[0] == "event":
            if msg[1] == "startup":
                self.update_date()
                self.update_time()

                if self.settings.get("screensaver", {}).get("disable", False):
                    self.current_card = self.get_default_card()
                else:
                    self.current_card = self.screensaver
                self.render_current_page(switchPages=True)

                self._send_sleep_timeout(force=True)
                self.dimmode()

            if msg[1] == "sleepReached":
                self.privious_cards.append(self.current_card)
                self.current_card = self.screensaver
                self.render_current_page(switchPages=True)
            if msg[1] == "renderCurrentPage":
                self.render_current_page(requested=True, force=True)
            if msg[1] == "buttonPress2":
                if len(msg) < 4:
                    logging.error("Malformed buttonPress2 payload on '%s': %s", self.name, msg)
                    return
                entity_id = msg[2]
                if entity_id == "":
                    return
                btype = msg[3]
                if entity_id.startswith("screensaver") and btype.startswith("swipe"):
                    # Swipes on the screensaver (firmware 55); automations use the event entity (#943).
                    if self.on_gesture is not None:
                        self.on_gesture(btype)
                    return
                value = msg[4] if len(msg) > 4 else None
                entity_config = {}
                action_context = {
                    "panel": self.name,
                    "btype": btype,
                    "value": value,
                }
                if btype == "bExit":
                    if entity_id in DETAIL_POPUPS:
                        # Closing a popup the display opened over the card: show that card again
                        # (like AppDaemon; the cards history is for the screensaver and notifications).
                        self._active_detail = None
                        self.render_current_page(switchPages=True)
                        return
                    if entity_id in ["screensaver", "screensaver2"] and self.settings.get("screensaver").get("doubleTapToUnlock") and value == "1":
                        return

                    # in case privious_cards is empty add a default card
                    if len(self.privious_cards) == 0:
                        self.privious_cards.append(self.get_default_card())

                    if self.settings.get("defaultCard") and entity_id in ["screensaver", "screensaver2"]:
                        logging.debug("Defaulting to card %s", self.settings.get("defaultCard"))
                        self.privious_cards = [self.get_default_card()]

                    self.current_card = self.privious_cards.pop()
                    self.render_current_page(switchPages=True)
                    if self.forced_sleep is not None and entity_id.startswith("screensaver"):
                        # A touch ends a sleep_screen; the card page keeps full brightness.
                        self.forced_sleep = None
                        self.dimmode()
                    return

                # replace iid with real entity id
                if entity_id.startswith("iid."):
                    iid = entity_id.split(".")[1]
                    for e in self._current_items():
                        if e.iid == iid:
                            entity_id = e.entity_id
                            entity_config = e.config

                match btype:
                    case 'button':
                        match entity_id.split(".")[0]:
                            # handle internal stuff
                            case 'navigate':
                                card_iid = entity_id.split(".")[1]
                                if card_iid == "UP":
                                    if len(self.privious_cards) == 0:
                                        self.privious_cards.append(self.get_default_card())
                                    self.current_card = self.privious_cards.pop()
                                    self.render_current_page(switchPages=True)
                                else:
                                    self.privious_cards.append(self.current_card)
                                    self.current_card = self.searchCard(card_iid)
                                    self.render_current_page(switchPages=True)
                            # send ha stuff to ha
                            case _:
                                ha_control.handle_buttons(
                                    entity_id,
                                    btype,
                                    value,
                                    entity_config=entity_config,
                                    action_context=action_context,
                                )
                    case 'cardUnlock-unlock':
                        card_iid = entity_id.split(".")[1]
                        # Compare as text: "0123" is not "123", and an empty code is just wrong.
                        if str(self.current_card.config.get("pin")) == str(value or "").strip() \
                                and self.searchCard(card_iid) is not None:
                            self.privious_cards.append(self.current_card)
                            self.current_card = self.searchCard(card_iid)
                            self.render_current_page(switchPages=True)
                    case 'opnSensorNotify':
                        # cardAlarm: the button shown when the alarm entity reports open_sensors.
                        data = libs.home_assistant.get_entity_data(entity_id) or {}
                        sensors = (data.get("attributes") or {}).get("open_sensors") or []
                        names = []
                        for sensor in sensors if isinstance(sensors, (list, dict)) else []:
                            info = libs.home_assistant.get_entity_data(sensor) or {}
                            names.append(str((info.get("attributes") or {}).get("friendly_name", sensor)))
                        title = str((data.get("attributes") or {}).get("friendly_name", entity_id))
                        self.show_notification(title.replace("~", "-"),
                                               "\r\n".join(f"- {name}" for name in names).replace("~", "-"))
                    case 'mode-light':
                        ha_control.handle_buttons(
                            entity_id,
                            btype,
                            value,
                            entity_config=entity_config,
                            action_context=action_context,
                        )
                    case _:
                        ha_control.handle_buttons(
                            entity_id,
                            btype,
                            value,
                            action_context=action_context,
                        )

            if msg[1] == "pageOpenDetail":
                if len(msg) < 4:
                    logging.error("Malformed pageOpenDetail payload on '%s': %s", self.name, msg)
                    return
                entity_id = msg[3]
                effectList = None
                # replace iid with real entity id
                if entity_id.startswith("iid."):
                    iid = entity_id.split(".")[1]
                    for e in self._current_items():
                        if e.iid == iid:
                            entity_id = e.entity_id
                            if entity_id.startswith("light"):
                                effectList = e.config.get("effectList")
                self._active_detail = (msg[2], entity_id, msg[3], effectList)
                self._last_detail_payload = None
                self._render_detail(force=True)
