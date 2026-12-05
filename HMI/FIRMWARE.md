# Display firmware (.tft): MDI 7 icon fonts, build, release, install

[Polska wersja](FIRMWARE.pl.md)

The display shows icons as characters of its fonts: the Material Design Icons are merged into the
Noto Sans fonts (32 px regular, 48 px regular, 80 px bold) in the code points U+E000..U+FD16. The
backend sends the character for an icon name (`backend/libs/icon_mapping.py`). Font and mapping
must come from the same MDI release, so both are generated from one pinned MDI version.

| | before | now |
|---|---|---|
| MDI | ~6.x, 6896 icons | 7.4.47, 7447 icons (+551), 13 659 names incl. aliases |
| Icon fonts | 32 / 48 / 80 px | 32 / 48 / 80 px (same size and position) + **64 px** (sharp, 48 px icons on a 2 px/unit grid) |
| Anti-aliasing | Nextion Editor | 4x4 supersampling, exact coverage, 8 alpha levels (the most a .zi font supports) |
| HMI version | 54 | **55** |

## 1. Generate fonts and mapping (any OS, Python 3.12+)

```bash
pip install pillow
python HMI/code_gen/icons/update_mdi.py     # icons.json + integration icon_mapping.py
python HMI/code_gen/fonts/build_fonts.py    # HMI/fonts/generated/*.zi + report.json
```

Both download the pinned MDI release (`HMI/code_gen/fonts/mdi.py`, checked with SHA-256) into
`HMI/fonts/.mdi-cache/` (not committed). The text glyphs (U+0020..U+00FF) are not re-rendered:
they come from `HMI/fonts/base/`, extracted from the current HMI with `extract_base.py`.
The .zi writer reproduces Nextion Editor's output byte for byte (checked on the existing icon
fonts), and the output is deterministic. `tests_ha/test_icons.py` checks that every mapped name
has a glyph in every icon font and that the flash budget holds.

Flash budget (NX4832F035 display: 16 MB for the whole .tft, `report.json`):

| Variant | current .tft (54) | estimated with new fonts |
|---|---|---|
| EU | 8.15 MiB | 10.88 MiB |
| US portrait | 8.24 MiB | 10.97 MiB |
| US landscape | 9.73 MiB | 12.46 MiB |

The estimate assumes the editor stores fonts uncompressed (as the HMI does). Check the real size
after compiling (step 2).

Compatibility of the new mapping: no old name disappears except 11 names that MDI removed without
an alias (`android-messages`, `book-variant-multiple`, `calendar-week-end(-outline)`,
`desktop-mac(-dashboard)`, `discord`, `google-controller(-off)`, `google-home`, `tablet-android`):
they show `alert-circle-outline`, because MDI 7 reuses their code points for other icons. 11
renamed names show the current MDI design (as in the Home Assistant frontend), e.g. `cloud-check`.

## 2. Nextion Editor (manual, Windows only)

Nextion Editor has no command line, so this step cannot run in CI. Step-by-step guide with the
editor version and download link, the font index table of every variant, simulator test, export,
pre-flash check, checklist and common errors: **[BUILD.en.md](BUILD.en.md)**. In short: replace
fonts 1, 3, 4 with the generated ones, append `icons-64.zi` (index 8; US portrait 7), set
`pageStartup.tVersion` to 55, compile, export, `hmi_info.py --check`.

## 3. Release

```bash
python scripts/make_firmware_package.py --version 55 --release v5.2.0 \
  --eu HMI/nspanel.tft --us-p HMI/US/portrait/nspanel_US_P.tft \
  --us-l HMI/US/landscape/nspanel_US_L.tft --berry tasmota/nsp-lovelace-driver.tapp \
  --out dist/nspanel-firmware --zip
gh release upload v5.2.0 dist/nspanel-firmware.zip --repo franekSoftSF/nspanel-lovelace-ui
```

The package is `firmware.json` (version, SHA-256 and size of every file) plus the files.
`--version` must equal the `tVersion` of the compiled HMI.

## 4. Install (Home Assistant integration)

1. The integration downloads the release asset of its own version automatically (`firmware_download: false` turns that off; action `nspanel_lovelace_ui.download_firmware` retries). Otherwise drop the release asset `nspanel-firmware.zip` into `<config>/nspanel_lovelace_ui/` (the integration checks and unpacks it on reload), or unzip it yourself so that `<config>/nspanel_lovelace_ui/firmware/firmware.json` exists.
2. Reload the integration (or call `nspanel_lovelace_ui.reload`).
3. Each panel has an update entity **Display firmware**. When the display reports an older version
   at startup, *Install* sends `FlashNextion http://<home-assistant>/api/nspanel_lovelace_ui/firmware/<token>/<file>`
   to Tasmota (`cmnd/<topic>/FlashNextion`; ESPHome: the api call with command 255). The panel downloads
   the .tft from Home Assistant, flashes it (several minutes) and restarts; the entity finishes when the
   display reports the new version.
4. Berry driver: action `nspanel_lovelace_ui.update_berry_driver` (optional `panel`) sends
   `UpdateDriverVersion <url>/nsp-lovelace-driver.tapp`; Tasmota restarts afterwards. Package the
   `.tapp`: the driver refuses a `.be` update when the `.tapp` is installed, but moves an
   `autoexec.be` install to the `.tapp`.
5. With `updateMode: auto-notify` (default) the panel itself asks to update; with the package
   installed this also uses the local file.

Requirements:
- The panel must reach Home Assistant over **plain HTTP** (the Berry driver has no TLS). The
  integration uses Home Assistant's internal URL; if that is HTTPS or a name the panel cannot resolve,
  set `firmware_base_url: http://192.168.1.10:8123` at the top of `panels.yaml`.
- The download URL contains a random token that changes on every Home Assistant start; it serves only
  the files listed in `firmware.json`, without authentication (Tasmota cannot authenticate).
- Use the large icons: `font: large-icon` on `cardGrid` entities (firmware 55 or newer).

## 5. Tasmota updates

Versions:
- **Tested:** Tasmota 15.4.0.1 on a real panel.
- **Tasmota 16.0.0** (2026-10-16, ESP-IDF 5.5.5, Arduino core 3.3.12): checked against its changelog
  and release notes up to 16.0.0.7, and the driver tests pass in its Berry interpreter; not yet on a panel. The driver only uses Berry functions that did
  not change: `serial`, `tcpclient`, `webclient`, `tasmota.urlfetch`, `add_driver`, `add_cmd`,
  `publish_result`, and `.tapp` loading from `/`.
- **Build:** `tasmota32-nspanel.bin` (or `tasmota32.bin`). Do not also run another NSPanel Berry driver
  (e.g. the `nspanel.be` of an autoconf template): two drivers would read the same serial port.

The integration checks the versions itself:
- It sends `Status 2` and `GetDriverVersion` when it starts, when MQTT reconnects and after a panel
  restart.
- The answers show in the diagnostics (`tasmota`).
- A repair issue appears when the Berry driver is older than the integration's one, or when Tasmota
  is older than 15.4.
- This needs Tasmota's default FullTopic (`cmnd/<topic>/…`, answers on `stat/<topic>/…`).

### Test on a real panel (order: Tasmota → Berry driver → .tft)

**Before you start:**
1. In Tasmota, *Configuration → Backup configuration*.
2. In the console, note `Status 2` (version) and `GetDriverVersion`.
3. Keep the URL or file of the current Tasmota build, for example
   `http://ota.tasmota.com/tasmota32/release-15.4.0/tasmota32-nspanel.bin` (check the exact folder on
   ota.tasmota.com).
4. Keep the Tasmota console open while you work.

**1. Tasmota.**
- *Firmware Upgrade* → *Upgrade by web server*, using
  `http://ota.tasmota.com/tasmota32/release/tasmota32-nspanel.bin`. With a safeboot partition the
  panel restarts twice.
- After the restart, check:
  - `Status 2` shows `16.0.0`;
  - the log contains `NXP: Initializing Driver` and no `BRY:` exceptions;
  - `GetDriverVersion` answers;
  - the screensaver appears, and a touch shows `tele/<topic>/RESULT {"CustomRecv":…}`;
  - Home Assistant: the page sensor changes, and Repairs shows no Tasmota issue.

**2. Berry driver.** Run the action `nspanel_lovelace_ui.update_berry_driver`.
- The console prints `tapp in URL…` and Tasmota restarts.
- `GetDriverVersion` then answers `11`, and the driver repair issue disappears.

**3. Display .tft** (only when there is a newer firmware). On the **Display firmware** update entity,
press *Install*.
- In the console you should see:
  - `FLH: host: …`;
  - `FLH: HTTP Respose is 200 OK…`;
  - progress `{"Flashing":{"complete":…}}`;
  - finally `FLH: Flashing complete`.
- Do not cut the power. If it is interrupted, run the update again: the driver resumes at the offset
  the display asks for.

**Roll back:**
- **Tasmota:** *Upgrade by web server* with the previous `.bin` URL, then *Restore configuration* if
  needed. If the panel no longer boots, flash the factory `.bin` of the old release over serial
  (USB-UART, GPIO0 to GND).
- **Berry driver:** `UpdateDriverVersion http://<home-assistant>/…/nsp-lovelace-driver.tapp` from the
  previous release package, or upload the old `.tapp` in *Manage File System* and restart. Driver 10
  works with the current integration; only the version check warns.
- **Display:** `FlashNextion <url-of-the-previous-.tft>`.

## What has been verified

- Automatically (tests, Docker): .zi reader/writer (byte-identical with Nextion Editor's icon fonts),
  generated fonts ↔ mapping, flash budget estimate, firmware package validation, HTTP serving with
  Range/Content-Length as the Berry driver requests it, update entity (version from the startup event,
  FlashNextion command, progress until the new version is reported), Berry driver action, and the Berry
  driver itself in Tasmota's Berry interpreter (16.0.0, 15.4.0) with a simulated display and HTTP
  server (`tests_berry/`: protocol, flashing, resume, errors).
- Only statically / not at all: compiling in Nextion Editor, the real .tft size, how the icons look on
  the display, flashing a real panel through Tasmota or ESPHome. The font indexes are read from the projects and checked by a test.
