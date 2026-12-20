# NSPanel Lovelace UI – Home Assistant integration

[Polska wersja](INTEGRATION.pl.md)

`custom_components/nspanel_lovelace_ui` is a native Home Assistant integration that replaces both the AppDaemon
app and the add-on (now called an "app" in Home Assistant). It runs inside Home Assistant, so it works on **every
installation type** (OS, Supervised, Container, Core), needs no access token and no second MQTT connection.

| | AppDaemon app (legacy) | Add-on / app `mqtt-manager` | Integration (this) |
|---|---|---|---|
| Runs in | AppDaemon | separate container (HA OS / Supervised only) | Home Assistant itself |
| HA connection | AppDaemon HASS plugin | websocket + token | in-process (`hass`) |
| MQTT | AppDaemon MQTT plugin | own paho client | HA MQTT integration |
| Config | `apps.yaml` | `panels.yaml` + web editor | `panels.yaml` (same format) |
| Install | HACS (blocked since 2026.11) | app repository | Marketplace (custom repository) or manual copy |

The panel protocol (Tasmota Berry driver `CustomSend`/`CustomRecv` over MQTT, or the ESPHome component with
`use_ha_api: true`) is unchanged, so no panel or firmware change is needed.

## Requirements

- Home Assistant **2026.10 or newer** (tested with 2026.12.0: the tests use `pytest-homeassistant` 2026.12.0, the editor was checked in Home Assistant 2026.12.0).
- Tasmota **15.4 or newer** (build `tasmota32-nspanel.bin` or `tasmota32.bin`; 15.4.0.1 tested on a panel,
  16.0.0 checked against its changelog) with the Berry driver of this release – see
  [HMI/FIRMWARE.md](HMI/FIRMWARE.md#5-tasmota-updates).
- Tasmota firmware: the [MQTT integration](https://www.home-assistant.io/integrations/mqtt/) must be set up
  (same broker as the panels). ESPHome firmware: the ESPHome integration with the NSPanel component.
- Only one backend may control a panel: **stop the AppDaemon app and the add-on/app** before you enable the integration.

## Installation

HACS cannot be installed on Home Assistant 2026.11 or newer. It was replaced by the built-in **Marketplace**
(Settings → Marketplace), which reads the same `hacs.json`. Use one of these ways:

### A) Marketplace (custom repository)

1. Settings → Marketplace → connect GitHub (needed for custom repositories).
2. **Add from link** → `franekSoftSF/nspanel-lovelace-ui` (the repository must be public; it contains `hacs.json`).
3. Install *NSPanel Lovelace UI*, restart Home Assistant if asked.

If you used the AppDaemon variant through HACS: after the migration to Marketplace, AppDaemon apps keep working
but are no longer updated. Switch to this integration step by step: [MIGRATION.md](MIGRATION.md).

### B) Manual copy (always works, no GitHub connection)

1. Copy `custom_components/nspanel_lovelace_ui` into `<config>/custom_components/nspanel_lovelace_ui`
   (Samba / SSH / File editor / `scp`). On Container installs `<config>` is the folder mounted as `/config`.
2. Restart Home Assistant.

Updates: copy the folder again and restart.

## Configuration

1. Create `<config>/nspanel_lovelace_ui/panels.yaml` – the same format as the add-on
   ([example](examples/panels.yaml)). MQTT server/credentials and
   `home_assistant_*` keys are ignored: the integration uses Home Assistant's own connections.
2. Settings → Devices & services → Add integration → **NSPanel Lovelace UI**.
3. *Configuration file*: `nspanel_lovelace_ui/panels.yaml` (relative to the config folder).

### Importing an existing configuration

In the same dialog, enter *Import from*:

- AppDaemon: e.g. `appdaemon/apps/apps.yaml` – entries with `module: nspanel-lovelace-ui` or
  `class: NsPanelLovelaceUIManager` are converted (same converter as the add-on editor: `timezone` → `timeZone`,
  screensaver weather → explicit entities, etc.), other apps are skipped.
- Add-on: `/addon_configs/<slug>/panels.yaml` is outside the HA config folder – copy it into the config folder first.

The import writes the configuration file and **never overwrites** an existing one. Warnings are shown as a
notification – review them.

### Changing the configuration

Use the **card editor** (below), or edit `panels.yaml` and call the action `nspanel_lovelace_ui.reload`
(or reload the integration). To use another file: integration menu → *Reconfigure*.

## Card editor

Sidebar → **NSPanel** (administrators only). The editor works directly on the file the integration
reads (`nspanel_lovelace_ui/panels.yaml`, or the file chosen in the setup) – it also opens when that file
is broken, so you can fix it there.

![Card editor: entities card (Polish interface)](images/editor/cards.png)

- **Panels and sections:** cards, hidden cards, screensaver, panel settings, global options and the whole
  file as YAML. Forms for every card type the integration can show: entities, grid, QR code, power
  flow, media player, thermostat, alarm, unlock (PIN), bar chart and line chart.
- **Cards:** add (choose the type), duplicate, delete (with a confirmation), reorder by dragging or with
  the arrow buttons (keyboard: Alt+↑ / Alt+↓). Entities of a card the same way; entity fields suggest
  your Home Assistant entities.
- **Icons:** every icon field shows the icon the panel will show. Click it to choose from a gallery of
  the icons the panel font contains (MDI 7.4.47): search by name or alias (Polish words like *lampa* work
  too), suggestions for the entity, recently used, MDI categories; arrow keys and Enter, full screen on a
  phone. You can still type the name – suggestions with a preview appear under the field. An empty field
  shows the **default icon** (dashed, “Default: …”), the one the integration picks from the domain,
  state and device class; *Use the default* clears the field. A name the font does not have is a warning
  (the panel would show `alert-circle-outline`).
- **QR card – Wi-Fi:** switch *Code content* between *Text / URL* and *Wi-Fi*. For Wi-Fi enter the network
  name, the security (WPA/WPA2/WPA3, WEP or none), the password and *Hidden network*; the editor builds the
  standard `WIFI:T:WPA;S:…;P:…;;` code (with `\ ; , : "` escaped) and shows it next to the form, so you
  can scan it with your phone before saving. A card with a ready `WIFI:` code offers *Edit as Wi-Fi
  fields* (the AppDaemon import converts it by itself). See *Wi-Fi QR code* below.
- **Validation while you type**, from the same rules the integration uses when it loads the file:
  errors appear at the field (and in the *Problems* list with a link to the field) and block saving;
  an entity that does not exist in Home Assistant, or of an unexpected type, is only a warning.
- **Save** (Ctrl+S): checked again on the server, written atomically; the previous file is kept as
  `panels.yaml.bak` and in `.nspanel-backups/` (last 5). If the file changed on disk after the editor
  loaded it, you choose: overwrite, or load the file and drop your changes. Comments in the file are not
  kept (the editor tells you when the file has some).
- **Reload panels:** reloads the integration with the saved file, without restarting Home Assistant.
  With unsaved changes it asks first (save and reload / reload without saving); leaving the page with
  unsaved changes asks too.
- **Undo / redo** (Ctrl+Z / Ctrl+Y), **load from file**.
- English and Polish (the Home Assistant language), light and dark theme, phone layout.

### Card wizard

**Add card → From devices / scripts** makes ready cards from what is in Home Assistant:

| Pattern | Card |
|---|---|
| Scripts | a grid of the chosen scripts; a script with required fields is called as an action with those fields in `data` (you fill them in) |
| Vacuum | a grid with the vacuum and buttons for the actions it supports (`supported_features`): Start/Pause, Stop, dock, spot, locate |
| Lights in an area | a list of the area's lights |
| Covers | a list of the area's or the chosen covers |
| Climate, media player, alarm | the thermostat, media or alarm card for each chosen entity |

Action buttons are ordinary `service.<domain>.<action>` items with static `data`. Start and Pause share
one place: `state_not: cleaning` and `state: cleaning` of the vacuum (as `status`) show the one that makes
sense, for example:

```yaml
- entity: service.vacuum.start
  name: Start
  icon: mdi:play
  status: vacuum.living_room
  state_not: cleaning
  data: {entity_id: vacuum.living_room}
- entity: service.vacuum.pause
  name: Pause
  icon: mdi:pause
  status: vacuum.living_room
  state: cleaning
  data: {entity_id: vacuum.living_room}
```

More items than a page shows (grid 8, US portrait 9; list 4, US portrait 6) are split into several cards
one after another, so the arrows lead from one to the next. Names are in the language of the editor (short
names in English and Polish, Home Assistant's names of the actions in other languages), at most 30
characters. The wizard only adds cards to the editor: it creates nothing in Home Assistant (no scripts,
no helpers), Undo removes the added cards, and they are kept only after **Save**.

### Preview

Under the form of a card and of the screensaver. Home Assistant renders the card with the same code that
sends it to the panel, so the preview shows what the panel would show now, with unsaved changes:

- templates as their results (never `{{ … }}`), states, icons, colours and hidden items as on the panel;
- the positions of the display pages for the selected model (EU, US landscape, US portrait): the 3×2 or
  4×2 grid by the number of visible items, entity rows with their controls, navigation arrows (none on a
  hidden card or a single card), the QR code at its place, the screensaver with time, date, status icons
  and the alternative layout;
- other cards (thermostat, media, chart, alarm, power, unlock) as a simple list, also with results;
- a template that fails, or gives a colour or icon the panel cannot use, is marked at its field; the
  panel uses the default there, and so does the preview;
- a Wi-Fi password is never sent to the browser (the code comes as a picture, the row as dots).

The preview is live: it changes with the editor and whenever an entity it shows changes in Home
Assistant – entities of the card, `status` entities and entities read by its templates (also all
states of a domain, `states.light`). Templates with the time (`now()`) and the screensaver follow the
clock each minute. At most two updates a second, the newest state wins. When the connection to Home
Assistant is lost the preview says so and resumes by itself.

![Card preview in the editor](images/editor/preview.png)

### Template editor

The **{ }** button next to a name, icon, colour or other field that takes a template opens the template
editor with three kinds of value:

- **Value** – a fixed text, icon (`mdi:…`) or colour (colour picker or `[r, g, b]`);
- **HA template** – a Home Assistant template (Jinja). Home Assistant checks and renders it while you type,
  like for the panel: the result (an icon for icons, a colour sample for colours), a syntax or rendering
  error, a result the panel cannot use (no colour, an icon not in the panel font), the entities it uses
  and whether it depends on the time;
- **From entity** – the state or an attribute of an entity, with an optional **default value** for when it
  has none (`unknown`, `unavailable`, no attribute).

Every kind is saved as before: a value, or an ordinary template (`ha:{{ … }}`), so `panels.yaml` keeps
its format and works without the editor. *From entity* writes for example
`ha:{{ states('sensor.example') if has_value('sensor.example') else "none" }}` and recognises it again.
With the [simulation](#simulation) on, results use the simulated states.

### Simulation

**Simulation** above the preview shows the card with other states, without touching Home Assistant:
the states exist only in the preview, nothing is run (also no scripts) or changed, and nothing is saved
to the file. Useful for a card that changes with a state you cannot easily cause (a vacuum cleaning, an
alarm triggered, a running script).

- The list has the entities of the card and its `status` entities, the entities its templates read,
  entity IDs written in its templates (also in a branch that did not run) that exist in Home Assistant,
  and the entities you add. It is found again after each change of the card.
- States to choose from by domain: on/off (script, automation, switch, light, input_boolean,
  binary_sensor, …), the options of a select, the HVAC modes of a climate entity, the standard states
  of a cover, media player, timer, lock, vacuum, alarm panel, person and weather, *now* for scenes and
  buttons (last used); a slider for number and input_number. Always also `unknown`, `unavailable` and
  your own value.
- Attributes can be changed as JSON (for example `brightness` of a light).
- **Template results** lists the result of each template of the card, with a colour sample for colours.
- Entities you do not simulate stay live.

## Wi-Fi QR code

In the card editor (example data):

![Wi-Fi fields of the QR card](images/editor/wifi-qr.png)

In `panels.yaml`:

```yaml
- type: cardQR
  title: Guest Wi-Fi
  wifi:
    ssid: Guests                 # required, at most 32 bytes
    security: WPA                # WPA (WPA/WPA2/WPA3), WEP or nopass
    passwordSecret: wifi_guests  # recommended: from <config>/secrets.yaml
    # password: plain text (8-63 characters for WPA), or a template "ha: {{ … }}"
    # passwordEntity: input_text.wifi_guests
    hidden: false
    show: ssid                   # ssid | ssid_password | none: rows next to the code
```

- Use one password source. With `passwordSecret` or `passwordEntity` the password is not stored in
  `panels.yaml`; it is read from `secrets.yaml` (next to `panels.yaml` or in the Home Assistant
  configuration folder) when the integration loads, or from the entity state.
- Anyone in front of the panel can scan the code, so the panel always shows the password in the code.
  `show: ssid_password` also shows it as text.
- When the card has no `entities`, the panel shows the network name (and with `ssid_password` the
  password) next to the code.
- The panel keeps at most 80 bytes of the code: a 32-character network name leaves about 30
  characters for the password.
- The integration does not log the password: debug messages and diagnostics hide it. Home Assistant's
  own MQTT debug log (`homeassistant.components.mqtt`) prints every payload, the code included.

## Charts

```yaml
- type: cardChart          # bars; cardLChart: a line
  title: Power
  entity: sensor.house_power
  hours: 24                # time shown (1-744)
  bars: 12                 # cardChart: 2-48 bars; cardLChart: points (2-200, default 48)
  aggregate: mean          # mean | max | min | last | change (growth of an energy counter)
  color: [255, 152, 0]
  yAxisLabel: W            # default: the unit of the entity
```

- The data comes from the Home Assistant **recorder** (history), so the entity must be recorded.
- The chart is drawn when its page opens, not on every state change.
- Limits of the display firmware:
  - The panel shows y values with one decimal.
  - Bars cannot be negative (they start at 0).
  - The highest bar must stay small, so bigger values are divided by 10, 100, … and the y label
    shows the factor (e.g. `W ×100`: 16 on the axis = 1600 W).
  - A bar chart command has at most 275 characters. If the bars do not fit, the oldest ones are left out.
- This is the first version of the charts in this fork: the original project had only an unfinished
  draft (`cardChart` with fixed values). Check them on your panel and report what looks wrong.

## Entities and notifications

Each panel is a device with these entities:

| Entity | What it does |
|---|---|
| **Notification** (`notify`) | `notify.send_message`: on the screensaver the text replaces the weather until a touch; on a card it opens a notification page |
| **Wake up screen** (`button`) | like a touch on the screensaver |
| **Screen awake** (`switch`) | on: a card is shown; off: the screensaver. Turning it off switches the screen off (brightness 0) until a touch |
| **Screensaver gesture** (`event`) | swipes on the screensaver: `swipe_up`, `swipe_down`, `swipe_left`, `swipe_right` (trigger: the entity's event type); the screen stays asleep |
| **Page** (`sensor`) | `screensaver` or the title of the card on the screen (attributes `card_type`, `card_key`) |
| **Card** (`select`) | shows a card, e.g. a camera card when the doorbell rings; the back button returns to the previous card |
| **Display firmware** (`update`) | display firmware update with progress |

More options with the action `nspanel_lovelace_ui.notify`:

```yaml
action: nspanel_lovelace_ui.notify
data:
  panel: nspanel-1        # optional, empty = all panels
  title: Washing
  message: The washing machine has finished
  mode: popup             # auto | screensaver | popup | clear (closes the screensaver notification)
  timeout: 60             # seconds until it closes (page and screensaver text); 0 = until closed
  buzzer: true            # Tasmota: Buzzer 2,2,2
```

Sleep and wake the screen from automations, e.g. the screen goes dark when the alarm is armed:

```yaml
triggers:
  - trigger: state
    entity_id: alarm_control_panel.satel_all
    to: armed_away
actions:
  - action: nspanel_lovelace_ui.sleep_screen
    data:
      panel: nspanel-1    # optional, empty = all panels
      brightness: 0       # screensaver brightness while asleep; 0 = screen off
```

- `nspanel_lovelace_ui.sleep_screen` shows the screensaver at that brightness. It stays until someone
  touches the panel (the touch wakes it as usual) or `nspanel_lovelace_ui.wake_screen` runs; then the
  normal brightness settings apply again.
- `nspanel_lovelace_ui.wake_screen` works like a touch on the screensaver, also with `doubleTapToUnlock`.
- The **Screen awake** switch does the same and its state can trigger automations.

Diagnostics for a bug report: Settings → Devices & services → NSPanel Lovelace UI → ⋮ → *Download diagnostics*.

## Known differences from the add-on

- The card editor is in the Home Assistant sidebar (*Card editor* above), not in an add-on.
- One integration entry controls all panels (`single_config_entry`).
- `timeZone` defaults to Home Assistant's time zone instead of `Europe/Berlin`.

## Development

```bash
docker build -t nspanel-ha-tests -f tests_ha/Dockerfile .
docker run --rm -v "$PWD:/work" nspanel-ha-tests
```

Tests use `pytest-homeassistant` (Home Assistant's own test package, the version matches Home Assistant; Python 3.14). Home Assistant does not run on Windows, so use
Docker (or WSL / Linux / macOS with a Python 3.14 venv: `pip install -r requirements_test.txt && pytest`).
The Tasmota Berry driver has its own tests in Tasmota's Berry interpreter: see [tests_berry/README.md](tests_berry/README.md).

### Screensaver options (firmware 55)

| Option (panel level) | Default | Meaning |
|---|---|---|
| `weatherIcons` | `color` | `color`: colour weather pictures (Meteocons) on firmware 55+ with the default black screensaver background; `font`: always the single-colour MDI icons |
| `weatherPictureBase` | 26 (EU), 24 (US) | ID of the first weather picture, if you imported them at another position (HMI/BUILD-55.md) |
| `timeTemplate` | – | template shown instead of the clock, e.g. `"{{ states('sensor.nspanel_temp') }}°"` (`°` needs firmware 55) |
| `largeIconFontId` | 8 (US portrait: 7) | font index of the 64 px icons for `font: large-icon` |

Forecast icons now use the condition and colour of their own day, partly cloudy nights show the moon,
and grids switch between 3×2 and 4×2 by the number of *visible* items.

## Display firmware

The integration can serve the display firmware (.tft) and the Tasmota Berry driver from Home Assistant
and flash it with the **Display firmware** update entity of each panel. Building the firmware with the
MDI 7 icon fonts, publishing it and installing the package: [HMI/FIRMWARE.md](HMI/FIRMWARE.md).

## Changelog

### 5.2.16
- Card editor: [card wizard](#card-wizard) in **Add card → From devices / scripts** – scripts (also with
  required fields), a vacuum with buttons by its supported features (Start/Pause in one place), lights of
  an area, covers, climate, media and alarm cards; split into several cards when a page is full. Only
  ordinary configuration is added; nothing is created in Home Assistant.

### 5.2.15
- Card editor: [template editor](#template-editor) for names, icons, colours and other template fields –
  value, HA template or from an entity with a default value, checked and rendered by Home Assistant while
  you type (result, errors, used entities, icon and colour samples). Saved as ordinary values and
  templates; the YAML format does not change.

### 5.2.14
- Card editor: [simulation](#simulation) of states in the preview – entities of the card, of its
  templates and added by hand, states proposed by domain, attributes, template results with colour
  samples. Nothing in Home Assistant is run or changed.

### 5.2.13
- Card editor: the [preview](#preview) is live – it follows the entities the card and its templates use
  and the clock (at most two updates a second), says when the connection is lost and resumes by itself.

### 5.2.12
- Card editor: the [preview](#preview) is rendered by Home Assistant like for the panel – template
  results instead of template code, the positions of the display pages for EU, US landscape and US
  portrait, hidden items, arrows, hidden cards, the QR card (also with a template) and the screensaver;
  template errors and unusable results are shown at their field.
- Tests: the messages sent to the panel are recorded for all card types and models (a change of
  the panel's code that changes them fails the tests).

### 5.2.11
- Card editor:
  - the preview shows each entity's icon in the colour the panel uses (`color` as a list, `#rrggbb`,
    `rgb()`, per state or a template; otherwise the default for the state), and follows changes at once;
  - the QR code in the preview is no longer cut off;
  - the Wi-Fi password field looks like the other fields;
  - a warning when a code is longer than the 80 bytes the panel can show.
- Wi-Fi password:
  - numbers without quotes in `secrets.yaml` are used as written (`01234567` became `342391`, so the code
    on the panel had a wrong password). In `panels.yaml` such a value needs quotes; the editor warns;
  - an empty `password` next to `passwordEntity` uses the entity on the panel too.
- A `color` template without `ha:` passes the configuration check.

### 5.2.10
- **Tasmota:** the integration reads the Tasmota version (`Status 2`) and the Berry driver version
  (`GetDriverVersion`): shown in the diagnostics, a repair issue for an outdated driver or a Tasmota
  older than 15.4. Tasmota 16.0.0 checked against its changelog; test procedure in HMI/FIRMWARE.md.
- Berry driver 11:
  - several events the display sends within 100 ms reach Home Assistant in the order they were sent
    (they were reversed);
  - the "Flashing complete" log line shows the time (it passed it as the log level);
  - the packaged `.tapp` is checked to contain `autoexec.be`.
- **Berry driver tests** in Tasmota's own Berry interpreter (16.0.0 and 15.4.0) with simulated display,
  HTTP server and Tasmota: protocol, flashing with resume and errors, driver update (`tests_berry/`, CI).

### 5.2.9
- **Home Assistant 2026.12:** tested with 2026.12.0. The tests moved to Home Assistant's own test
  package `pytest-homeassistant` (`pytest-homeassistant-custom-component` is discontinued). The editor
  uses the panel background of the theme (`--ha-panel-background`).
- Fixes from upstream issues:
  - templates moved from AppDaemon work without `ha:` (`name`, `icon`, `color`, `value`, `qrCode`
    with `{{ }}` or `{% %}`; #1477, #1318);
  - an icon template that returns `mdi:…` shows the icon (#1463, #1415);
  - media_player rows on entities and grid cards can be pressed (play/pause; #1289);
  - other domains show their state instead of "unsupported" (#688);
  - a card's own `sleepTimeout` is sent when the card opens (it was used only after a restart);
  - the thermostat row on entities cards follows `temp_unit` (it always showed °C).
- Small features from upstream issues:
  - `timeout` of `nspanel_lovelace_ui.notify` also closes the screensaver text (#699);
  - `cardThermo` option `hideDetails` (#977);
  - **Screensaver gesture** event entity: swipes on the screensaver for automations (#943);
  - `defaultCard` can be a template (#1490).

### 5.2.8
- **Every card and popup checked against the display code**, field by field (tests per view). Fixed:
  - fan speed slider (it called a non-existent action; now `fan.set_percentage`);
  - closing a popup on a card other than the first one returned to the first card;
  - timer popup: no longer fails for unavailable timers, keeps hours (1:30:00 shows 90:00), Cancel
    and Finish when paused, no extra refresh threads (one countdown per second while it is open);
  - media card: shuffle (`shuffle_set`) and the on/off and shuffle buttons appear for the right
    players; a missing player no longer stops the card; `~` in titles;
  - alarm card: arm buttons that are no longer valid disappear after arming; the open sensors
    button shows the list of open sensors;
  - thermostat card: switching from a two set point mode to one no longer keeps both controls;
  - power card: an item hidden by a state filter no longer moves the others;
  - unlock card: the PIN is compared as text ("0123" is not "123");
  - covers without set position get no position slider; empty mode buttons and option lists with
    `?` or `~` no longer select a wrong option; long lists are cut to what the display holds.
- **Charts:** `cardChart` (bars) and `cardLChart` (line) from the recorder history, with time labels,
  the scaling the display needs, and forms in the card editor; see *Charts*.
- Actions **`sleep_screen`** (screensaver at a brightness, 0 = screen off, until a touch or wake) and
  **`wake_screen`**, and the **Screen awake** switch per panel – for automations such as an armed
  alarm switching the screens off.

### 5.2.7
- **QR code missing on the panel** (Wi-Fi with the default `show: ssid`, or a `cardQR` with one entity):
  the display firmware draws the code only with no rows or with two rows, so the integration now adds a
  blank second row. Only the first two rows are sent (the card has two places).
- Codes longer than the 80 bytes the panel keeps are a warning in the editor and in the log.

### 5.2.6
- **Card editor – icon picker:** a gallery of the panel's icons (search by name and alias, Polish
  words, suggestions for the entity, recently used, categories, keyboard, phone layout), a preview at
  every icon field, the **default icon** of the entity when the field is empty, suggestions with a
  preview while typing. Replaces the hard-to-read icon placeholder next to the name.
- Unknown icon names (not in the panel font) are a warning at the field instead of a silent
  `alert-circle-outline` on the panel.
- **Wi-Fi QR codes:** `cardQR` with `wifi:` (SSID, security, password from text, a template, an entity or
  `secrets.yaml`, hidden network, network rows on the panel); validation of the SSID length and the
  password; a scannable preview in the editor; a ready `WIFI:` code is recognised (editor and import).
  Wi-Fi passwords are hidden in the debug log and in the diagnostics. New requirement `segno` (preview).

### 5.2.5
- **Card editor** in the sidebar (administrators): forms for every card type, live validation at the
  field, Save (atomic, backups, conflict check) and Reload panels; see *Card editor*.
- One schema for loading and editing (`backend/config_schema.py`): the integration and the editor use
  the same rules; a timeFormat/dateFormat/locale at the top level now also counts for the panels.

### 5.2.4
- **Wake up screen** works like a touch on the screensaver (the panel shows its card at normal
  brightness); the HMI command `wake` it sent before did not brighten a real panel.

### 5.2.3
- Entities per panel: **Notification** (`notify.send_message`), **Wake up screen** button, **Page** sensor,
  **Card** select; action `nspanel_lovelace_ui.notify` (screensaver text or notification page, timeout,
  buzzer, close); diagnostics download.

### 5.2.2
Found while migrating a real panel (HMI 53 from 2023, AppDaemon from HACS) to firmware 55:
- Displays that do not ask for the screensaver content (older HMI 53 builds) get it right after the page
  switch, like AppDaemon did – the weather no longer stays empty before the firmware update.
- A display update prompt that is not on the screen (covered by another backend) no longer blocks the
  panel: the next touch dismisses it.
- Import: a panel without cards gets a sample card instead of failing; a missing `timeZone` takes Home
  Assistant's time zone; the setup dialog also finds the AppDaemon apps file in subfolders of
  `appdaemon/apps`; the add-on-only connection hint is gone.
- Integration icon (Home Assistant 2026.3+ reads it from `brand/`); README: remote updates.
- The repository contains only the integration now: the AppDaemon app, the add-on, ioBroker, IP-Symcon,
  Node-RED, the mkdocs documentation and their workflows were removed (the git history and the original
  project keep them). Example configuration: [examples/panels.yaml](examples/panels.yaml).

### 5.2.1
- The display firmware package is downloaded automatically from the GitHub release with the integration's
  version when it is missing or older (SHA-256 checked, then a reload). Action
  `nspanel_lovelace_ui.download_firmware`; turn it off with `firmware_download: false` in `panels.yaml`.
  A failed download shows in Repairs.

### 5.2.0
- Weather: each forecast day has its own icon and colour (it used the current weather's colour),
  night variants, Home Assistant colours, `windy-variant` colour fixed, `exceptional` icon.
- Colour weather pictures (Meteocons) with firmware 55 (`weatherIcons`), `timeTemplate` instead of the
  clock (upstream #1405), grid layout by visible items (upstream #1190).
- Display update progress and errors in the update entity (Berry driver 10 reports them, upstream #995).
- Icons: Material Design Icons 7.4.47 (7447 icons, aliases of renamed icons work). New icons need display
  firmware 55; see HMI/FIRMWARE.md.
- Update entity "Display firmware" per panel and action `nspanel_lovelace_ui.update_berry_driver`: the .tft
  and the Berry driver are served locally by Home Assistant from `<config>/nspanel_lovelace_ui/firmware/`.
- New grid font `font: large-icon` (64 px icon font of firmware 55, `largeIconFontId`, default 8).
- Optional `firmware_base_url` in panels.yaml (plain HTTP address the panels download from).
- Migration: an `nspanel-firmware.zip` dropped into `<config>/nspanel_lovelace_ui/` is checked and unpacked on
  reload; the `apps.yaml` import resolves `!secret`, the setup dialog finds `appdaemon/apps/apps.yaml` and
  disables the imported AppDaemon apps (`disable: true`, copy `apps.yaml.nspanel-backup`).
  Step-by-step move from the AppDaemon/HACS version: [MIGRATION.md](MIGRATION.md).

### 5.1.0
- Duplicate keys in `panels.yaml` no longer stop the integration: the last value is used (as with AppDaemon) and
  a warning with the line number appears under Settings → Repairs (upstream #1480).
- Only state changes of entities used in `panels.yaml` (plus `sun.sun`) wake the panels; templates still follow
  every entity they use (upstream #1465).
- `defaultCard` can be a template that returns a card key (or `navigate.<key>`), e.g.
  `defaultCard: "{{ 'night' if is_state('input_boolean.night', 'on') else 'home' }}"` (upstream #1490).
- `cardThermo` with `hideDetails: true` has no details button (presets, swing, fan modes; upstream #977).
- `navItem1` / `navItem2` with an `entity` replace the left / right navigation button on every card, including
  hidden cards – e.g. `navItem1: {entity: navigate.home}` instead of the up arrow (upstream #1470, AppDaemon behaviour).
- Unloading the integration while a panel is starting no longer leaves its thread running for 5 seconds.
