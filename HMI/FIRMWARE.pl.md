# Firmware ekranu (.tft): fonty ikon MDI 7, budowa, wydanie, instalacja

[English version](FIRMWARE.md)

Ekran wyświetla ikony jako znaki swoich fontów. Ikony Material Design są wtopione w fonty Noto Sans
(32 px regular, 48 px regular, 80 px bold) pod kodami U+E000..U+FD16. Backend wysyła znak dla nazwy
ikony (`backend/libs/icon_mapping.py`). Font i mapowanie muszą pochodzić z tego samego wydania MDI,
dlatego oba są generowane z jednej przypiętej wersji MDI.

| | wcześniej | teraz |
|---|---|---|
| MDI | ~6.x, 6896 ikon | 7.4.47, 7447 ikon (+551), 13 659 nazw razem z aliasami |
| Fonty ikon | 32 / 48 / 80 px | 32 / 48 / 80 px (ten sam rozmiar i położenie) + **64 px** (ostre ikony 48 px na siatce 2 px/jednostkę) |
| Antyaliasing | Nextion Editor | nadpróbkowanie 4x4, dokładne pokrycie, 8 poziomów alfa (maksimum formatu .zi) |
| Wersja HMI | 54 | **55** |

## 1. Generowanie fontów i mapowania (dowolny system, Python 3.12+)

```bash
pip install pillow
python HMI/code_gen/icons/update_mdi.py     # icons.json + icon_mapping.py integracji
python HMI/code_gen/fonts/build_fonts.py    # HMI/fonts/generated/*.zi + report.json
```

Oba skrypty pobierają przypięte wydanie MDI (`HMI/code_gen/fonts/mdi.py`, sprawdzane SHA-256) do
`HMI/fonts/.mdi-cache/` (poza repo). Litery (U+0020..U+00FF) nie są renderowane od nowa: pochodzą z
`HMI/fonts/base/`, wyciągniętych z obecnego HMI skryptem `extract_base.py`. Zapis .zi odtwarza wynik
Nextion Editora bajt w bajt (sprawdzone na istniejących fontach ikon), a wynik jest deterministyczny.
`tests_ha/test_icons.py` sprawdza, że każda nazwa z mapowania ma glif w każdym foncie ikon i że
mieści się budżet flash.

Budżet flash (ekran NX4832F035: 16 MB na cały plik .tft, `report.json`):

| Wariant | obecny .tft (54) | szacunek z nowymi fontami |
|---|---|---|
| EU | 8,15 MiB | 10,88 MiB |
| US pionowy | 8,24 MiB | 10,97 MiB |
| US poziomy | 9,73 MiB | 12,46 MiB |

Szacunek zakłada, że edytor przechowuje fonty bez kompresji (tak jak HMI). Prawdziwy rozmiar sprawdź
po kompilacji (krok 2).

Zgodność nowego mapowania: żadna stara nazwa nie znika, poza 11 nazwami, które MDI usunął bez aliasu
(`android-messages`, `book-variant-multiple`, `calendar-week-end(-outline)`, `desktop-mac(-dashboard)`,
`discord`, `google-controller(-off)`, `google-home`, `tablet-android`). Pokazują one
`alert-circle-outline`, bo MDI 7 użył ich kodów dla innych ikon. 11 przemianowanych nazw pokazuje
obecny wygląd z MDI (tak jak frontend Home Assistant), np. `cloud-check`.

## 2. Nextion Editor (ręcznie, tylko Windows)

Nextion Editor nie ma wiersza poleceń, więc tego kroku nie da się zrobić w CI. Instrukcja krok po
kroku z wersją edytora i linkiem do pobrania, tabelą indeksów fontów każdego wariantu, testem w
symulatorze, eksportem, kontrolą przed flashowaniem, checklistą i typowymi błędami:
**[BUILD.md](BUILD.md)**. W skrócie: podmień fonty 1, 3, 4 na wygenerowane, dodaj na końcu
`icons-64.zi` (indeks 8; US pionowy 7), ustaw `pageStartup.tVersion` na 55, skompiluj, wyeksportuj,
`hmi_info.py --check`.

## 3. Wydanie

```bash
python scripts/make_firmware_package.py --version 55 --release v5.2.0 \
  --eu HMI/nspanel.tft --us-p HMI/US/portrait/nspanel_US_P.tft \
  --us-l HMI/US/landscape/nspanel_US_L.tft --berry tasmota/nsp-lovelace-driver.tapp \
  --out dist/nspanel-firmware --zip
gh release upload v5.2.0 dist/nspanel-firmware.zip --repo franekSoftSF/nspanel-lovelace-ui
```

Pakiet to `firmware.json` (wersja, SHA-256 i rozmiar każdego pliku) plus same pliki.
`--version` musi być równe `tVersion` skompilowanego HMI.

## 4. Instalacja (integracja Home Assistant)

1. Integracja sama pobiera pakiet z wydania o swoim numerze (`firmware_download: false` to wyłącza; akcja `nspanel_lovelace_ui.download_firmware` ponawia). W przeciwnym razie wrzuć plik z wydania `nspanel-firmware.zip` do `<config>/nspanel_lovelace_ui/` (integracja sprawdzi go i rozpakuje przy przeładowaniu) albo rozpakuj go sam tak, żeby istniał `<config>/nspanel_lovelace_ui/firmware/firmware.json`.
2. Przeładuj integrację (albo wywołaj `nspanel_lovelace_ui.reload`).
3. Każdy panel ma encję aktualizacji **Firmware ekranu**. Gdy ekran przy starcie zgłosi starszą wersję,
   *Zainstaluj* wysyła do Tasmoty `FlashNextion http://<home-assistant>/api/nspanel_lovelace_ui/firmware/<token>/<plik>`
   (`cmnd/<temat>/FlashNextion`; ESPHome: wywołanie API z komendą 255). Panel pobiera .tft z Home Assistant,
   wgrywa go (kilka minut) i się restartuje. Encja kończy instalację, gdy ekran zgłosi nową wersję.
4. Sterownik Berry: akcja `nspanel_lovelace_ui.update_berry_driver` (opcjonalnie `panel`) wysyła
   `UpdateDriverVersion <url>/nsp-lovelace-driver.tapp`. Tasmota potem się restartuje. Do pakietu
   dawaj plik `.tapp`: sterownik odmawia aktualizacji z `.be`, gdy zainstalowany jest `.tapp`, a
   instalację `autoexec.be` sam przenosi na `.tapp`.
5. Przy `updateMode: auto-notify` (domyślnie) panel sam pyta o aktualizację. Gdy pakiet jest
   zainstalowany, również wtedy używany jest lokalny plik.

Wymagania:
- Panel musi łączyć się z Home Assistant po **zwykłym HTTP** (sterownik Berry nie obsługuje TLS).
  Integracja używa wewnętrznego adresu Home Assistant. Jeśli jest to HTTPS albo nazwa, której panel nie
  rozwiąże, ustaw `firmware_base_url: http://192.168.1.10:8123` na początku `panels.yaml`.
- Adres pobierania zawiera losowy token, zmieniany przy każdym starcie Home Assistant. Serwowane są
  tylko pliki z `firmware.json`, bez logowania (Tasmota nie umie się uwierzytelnić).
- Duże ikony: `font: large-icon` w encjach `cardGrid` (firmware 55 lub nowszy).

## 5. Aktualizacje Tasmoty

Wersje:
- **Sprawdzone:** Tasmota 15.4.0.1 na prawdziwym panelu.
- **Tasmota 16.0.0** (16.10.2026, ESP-IDF 5.5.5, rdzeń Arduino 3.3.12): sprawdzona na podstawie
  changeloga i informacji o wydaniu do 16.0.0.7, a testy sterownika przechodzą w jej interpreterze Berry; jeszcze nie na panelu. Sterownik używa tylko funkcji
  Berry, które się nie zmieniły: `serial`, `tcpclient`, `webclient`, `tasmota.urlfetch`, `add_driver`,
  `add_cmd`, `publish_result` oraz ładowania `.tapp` z `/`.
- **Build:** `tasmota32-nspanel.bin` (albo `tasmota32.bin`). Nie uruchamiaj równocześnie innego
  sterownika Berry dla NSPanel (np. `nspanel.be` z szablonu autoconf): dwa sterowniki czytałyby ten
  sam port szeregowy.

Integracja sama sprawdza wersje:
- Wysyła `Status 2` i `GetDriverVersion` przy starcie, po ponownym połączeniu MQTT i po restarcie
  panelu.
- Odpowiedzi widać w diagnostyce (`tasmota`).
- W Naprawach pojawia się zgłoszenie, gdy sterownik Berry jest starszy niż ten w integracji albo
  Tasmota jest starsza niż 15.4.
- Wymaga to domyślnego FullTopic Tasmoty (`cmnd/<topic>/…`, odpowiedzi na `stat/<topic>/…`).

### Test na prawdziwym panelu (kolejność: Tasmota → sterownik Berry → .tft)

**Przed zmianami:**
1. W Tasmocie wybierz *Configuration → Backup configuration*.
2. W konsoli zapisz wynik `Status 2` (wersja) i `GetDriverVersion`.
3. Zachowaj adres albo plik obecnego buildu Tasmoty, np.
   `http://ota.tasmota.com/tasmota32/release-15.4.0/tasmota32-nspanel.bin` (sprawdź dokładny folder na
   ota.tasmota.com).
4. Przez cały czas trzymaj otwartą konsolę Tasmoty.

**1. Tasmota.**
- *Firmware Upgrade* → *Upgrade by web server*, adres
  `http://ota.tasmota.com/tasmota32/release/tasmota32-nspanel.bin`. Z partycją safeboot panel
  uruchomi się ponownie dwa razy.
- Po restarcie sprawdź:
  - `Status 2` pokazuje `16.0.0`;
  - w logu jest `NXP: Initializing Driver`, bez wyjątków `BRY:`;
  - `GetDriverVersion` odpowiada;
  - widać wygaszacz, a dotknięcie daje `tele/<topic>/RESULT {"CustomRecv":…}`;
  - w Home Assistant czujnik strony się zmienia, a w Naprawach nie ma zgłoszenia o Tasmocie.

**2. Sterownik Berry.** Uruchom akcję `nspanel_lovelace_ui.update_berry_driver`.
- W konsoli pojawi się `tapp in URL…`, potem Tasmota uruchomi się ponownie.
- `GetDriverVersion` odpowie `11`, a zgłoszenie o sterowniku zniknie.

**3. Firmware ekranu .tft** (tylko gdy jest nowsze). W encji aktualizacji **Firmware ekranu** naciśnij
*Zainstaluj*.
- W konsoli powinny pojawić się kolejno:
  - `FLH: host: …`;
  - `FLH: HTTP Respose is 200 OK…`;
  - postęp `{"Flashing":{"complete":…}}`;
  - na końcu `FLH: Flashing complete`.
- Nie odłączaj zasilania. Po przerwaniu uruchom aktualizację jeszcze raz: sterownik wznawia od
  miejsca, o które poprosi ekran.

**Cofanie zmian:**
- **Tasmota:** *Upgrade by web server* z adresem poprzedniego `.bin`, potem w razie potrzeby
  *Restore configuration*. Jeśli panel się nie uruchamia, wgraj plik `.bin` (factory) starego wydania
  przez port szeregowy (USB-UART, GPIO0 do GND).
- **Sterownik Berry:** `UpdateDriverVersion http://<home-assistant>/…/nsp-lovelace-driver.tapp` z
  pakietu poprzedniego wydania albo wgranie starego `.tapp` w *Manage File System* i restart.
  Sterownik 10 działa z obecną integracją; ostrzega tylko sprawdzanie wersji.
- **Ekran:** `FlashNextion <adres-poprzedniego-.tft>`.

## Co zostało sprawdzone

- Automatycznie (testy w Dockerze): odczyt i zapis .zi (bajt w bajt zgodny z fontami ikon z Nextion
  Editora), wygenerowane fonty ↔ mapowanie, szacunek budżetu flash, walidacja pakietu firmware,
  serwowanie HTTP z Range/Content-Length tak, jak pyta sterownik Berry, encja aktualizacji (wersja ze
  zdarzenia startup, komenda FlashNextion, postęp do zgłoszenia nowej wersji), akcja sterownika Berry oraz
  sam sterownik Berry w interpreterze Berry z Tasmoty (16.0.0, 15.4.0) z symulacją ekranu i serwera HTTP
  (`tests_berry/`: protokół, wgrywanie, wznawianie, błędy).
- Tylko statycznie albo wcale: kompilacja w Nextion Editor, prawdziwy rozmiar .tft, wygląd ikon na
  ekranie, wgrywanie na prawdziwy panel przez Tasmotę albo ESPHome. Indeksy fontów są odczytane z projektów i sprawdzane testem.
