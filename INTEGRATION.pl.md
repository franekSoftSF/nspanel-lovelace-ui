# NSPanel Lovelace UI – integracja Home Assistant

[English version](INTEGRATION.md)

`custom_components/nspanel_lovelace_ui` to natywna integracja Home Assistant. Zastępuje aplikację AppDaemon
i dodatek (w Home Assistant nazywany teraz „aplikacją”). Działa wewnątrz Home Assistant, więc działa na **każdym typie
instalacji** (OS, Supervised, Container, Core). Nie potrzebuje tokenu dostępu ani drugiego połączenia MQTT.

| | Aplikacja AppDaemon (stara) | Dodatek / aplikacja `mqtt-manager` | Integracja (ta) |
|---|---|---|---|
| Gdzie działa | AppDaemon | osobny kontener (tylko HA OS / Supervised) | w samym Home Assistant |
| Połączenie z HA | wtyczka HASS w AppDaemon | websocket + token | w procesie (`hass`) |
| MQTT | wtyczka MQTT w AppDaemon | własny klient paho | integracja MQTT w HA |
| Konfiguracja | `apps.yaml` | `panels.yaml` + edytor www | `panels.yaml` (ten sam format) |
| Instalacja | HACS (zablokowany od 2026.11) | repozytorium aplikacji | Marketplace (własne repozytorium) albo ręczne kopiowanie |

Protokół panelu się nie zmienia: sterownik Berry w Tasmocie (`CustomSend`/`CustomRecv` przez MQTT) albo komponent
ESPHome z `use_ha_api: true`. Panelu ani firmware nie trzeba zmieniać.

## Wymagania

- Home Assistant **2026.10 lub nowszy** (sprawdzone z 2026.12.0: testy przez `pytest-homeassistant` 2026.12.0, edytor w Home Assistant 2026.12.0).
- Tasmota **15.4 lub nowsza** (build `tasmota32-nspanel.bin` albo `tasmota32.bin`; 15.4.0.1 sprawdzona na
  panelu, 16.0.0 na podstawie changeloga) ze sterownikiem Berry z tego wydania – patrz
  [HMI/FIRMWARE.pl.md](HMI/FIRMWARE.pl.md#5-aktualizacje-tasmoty).
- Firmware Tasmota: skonfigurowana [integracja MQTT](https://www.home-assistant.io/integrations/mqtt/) (ten sam broker
  co panele). Firmware ESPHome: integracja ESPHome z komponentem NSPanel.
- Panelem może sterować tylko jeden backend: **zatrzymaj aplikację AppDaemon i dodatek/aplikację**, zanim włączysz integrację.

## Instalacja

Na Home Assistant 2026.11 i nowszym nie da się zainstalować HACS. Zastąpił go wbudowany **Marketplace**
(Ustawienia → Marketplace), który czyta ten sam plik `hacs.json`. Wybierz jedną z dróg:

### A) Marketplace (własne repozytorium)

1. Ustawienia → Marketplace → połącz z GitHubem (wymagane dla własnych repozytoriów).
2. **Dodaj z linku** → `franekSoftSF/nspanel-lovelace-ui` (repozytorium musi być publiczne; zawiera `hacs.json`).
3. Zainstaluj *NSPanel Lovelace UI* i zrestartuj Home Assistant, jeśli pojawi się taka prośba.

Jeśli używałeś wersji AppDaemon z HACS: po migracji do Marketplace aplikacje AppDaemon nadal działają, ale nie
dostają już aktualizacji. Przejdź na tę integrację krok po kroku: [MIGRATION.pl.md](MIGRATION.pl.md).

### B) Ręczne kopiowanie (działa zawsze, bez połączenia z GitHubem)

1. Skopiuj `custom_components/nspanel_lovelace_ui` do `<config>/custom_components/nspanel_lovelace_ui`
   (Samba / SSH / File editor / `scp`). W instalacji Container `<config>` to folder zamontowany jako `/config`.
2. Zrestartuj Home Assistant.

Aktualizacja: skopiuj folder ponownie i zrestartuj.

## Konfiguracja

1. Utwórz `<config>/nspanel_lovelace_ui/panels.yaml` w tym samym formacie co dla dodatku
   ([przykład](examples/panels.yaml)). Klucze serwera i haseł MQTT oraz
   `home_assistant_*` są ignorowane, bo integracja używa połączeń samego Home Assistant.
2. Ustawienia → Urządzenia i usługi → Dodaj integrację → **NSPanel Lovelace UI**.
3. *Plik konfiguracji*: `nspanel_lovelace_ui/panels.yaml` (ścieżka względem folderu konfiguracji).

### Import istniejącej konfiguracji

W tym samym oknie podaj *Importuj z*:

- AppDaemon: np. `appdaemon/apps/apps.yaml`. Wpisy z `module: nspanel-lovelace-ui` albo
  `class: NsPanelLovelaceUIManager` zostaną przekonwertowane tym samym konwerterem co w edytorze dodatku
  (`timezone` → `timeZone`, pogoda wygaszacza → jawne encje itd.). Pozostałe aplikacje są pomijane.
- Dodatek: `/addon_configs/<slug>/panels.yaml` leży poza folderem konfiguracji HA, więc najpierw skopiuj go do folderu konfiguracji.

Import zapisuje plik konfiguracji i **nigdy nie nadpisuje** istniejącego. Ostrzeżenia pojawiają się jako
powiadomienie – przejrzyj je.

### Zmiana konfiguracji

Użyj **edytora kart** (niżej) albo edytuj `panels.yaml` i wywołaj akcję `nspanel_lovelace_ui.reload`
(albo przeładuj integrację). Inny plik: menu integracji → *Skonfiguruj ponownie*.

## Edytor kart

Menu boczne → **NSPanel** (tylko administratorzy). Edytor pracuje bezpośrednio na pliku, który czyta
integracja (`nspanel_lovelace_ui/panels.yaml` albo plik wybrany przy konfiguracji) – otwiera się też,
gdy plik jest błędny, żeby można go było w nim poprawić.

![Edytor kart: karta encji](images/editor/cards.png)

- **Panele i sekcje:** karty, ukryte karty, wygaszacz, ustawienia panelu, opcje globalne i cały plik jako
  YAML. Formularze dla każdego typu karty, który integracja potrafi pokazać: encje, siatka, kod QR,
  przepływ energii, odtwarzacz, termostat, alarm, odblokowanie (PIN), wykres słupkowy i wykres liniowy.
- **Karty:** dodawanie (wybór typu), duplikowanie, usuwanie (z potwierdzeniem), zmiana kolejności
  przeciąganiem albo strzałkami (klawiatura: Alt+↑ / Alt+↓). Encje karty tak samo; pola encji podpowiadają
  encje z Home Assistant.
- **Ikony:** każde pole ikony pokazuje ikonę, którą pokaże panel. Kliknięcie otwiera galerię ikon z
  czcionki panelu (MDI 7.4.47): wyszukiwanie po nazwie i aliasie (działają też polskie słowa, np.
  *lampa*), sugestie dla encji, ostatnio używane, kategorie MDI; strzałki i Enter, na telefonie na cały
  ekran. Nazwę nadal można wpisać – pod polem pojawiają się podpowiedzi z podglądem. Puste pole pokazuje
  **ikonę domyślną** (przerywana ramka, „Domyślna: …”), którą integracja dobiera według domeny, stanu i
  klasy urządzenia; *Użyj domyślnej* czyści pole. Nazwa, której nie ma w czcionce, daje ostrzeżenie
  (panel pokazałby `alert-circle-outline`).
- **Karta QR – Wi-Fi:** przełącz *Zawartość kodu* między *Tekst / URL* a *Wi-Fi*. Dla Wi-Fi podaj nazwę
  sieci, zabezpieczenia (WPA/WPA2/WPA3, WEP albo brak), hasło i *Sieć ukryta*; edytor tworzy
  standardowy kod `WIFI:T:WPA;S:…;P:…;;` (ze znakami `\ ; , : "` poprzedzonymi `\`) i pokazuje go obok
  formularza, więc można go zeskanować telefonem przed zapisem. Karta z gotowym kodem `WIFI:` proponuje
  *Edytuj jako pola Wi-Fi* (import z AppDaemon zamienia go sam). Patrz *Kod QR Wi-Fi* niżej.
- **Walidacja w trakcie pisania**, według tych samych reguł, których integracja używa przy wczytywaniu
  pliku: błędy pojawiają się przy polu (i na liście *Problemy* z odnośnikiem do pola) i blokują zapis;
  encja, której nie ma w Home Assistant albo jest innego typu, to tylko ostrzeżenie.
- **Zapisz** (Ctrl+S): ponownie sprawdzane na serwerze, zapis atomowy; poprzedni plik zostaje jako
  `panels.yaml.bak` i w `.nspanel-backups/` (ostatnie 5). Jeśli plik zmienił się na dysku po wczytaniu go
  przez edytor, wybierasz: nadpisać albo wczytać plik i porzucić swoje zmiany. Komentarze z pliku nie
  są zachowywane (edytor uprzedza, gdy plik je ma).
- **Przeładuj panele:** przeładowuje integrację z zapisanym plikiem, bez restartu Home Assistant. Przy
  niezapisanych zmianach najpierw pyta (zapisz i przeładuj / przeładuj bez zapisu); wyjście ze strony z
  niezapisanymi zmianami też wymaga potwierdzenia.
- **Cofnij / ponów** (Ctrl+Z / Ctrl+Y), **wczytaj z pliku**.
- Po angielsku i po polsku (według języka Home Assistant), motyw jasny i ciemny, układ na telefon.

### Kreator kart

**Dodaj kartę → Z urządzenia / skryptów** tworzy gotowe karty z tego, co jest w Home Assistant:

| Wzorzec | Karta |
|---|---|
| Skrypty | siatka wybranych skryptów; skrypt z wymaganymi polami jest wywoływany jako akcja z tymi polami w `data` (wpisujesz je) |
| Odkurzacz | siatka z odkurzaczem i przyciskami akcji, które obsługuje (`supported_features`): Start/Pauza, Stop, do bazy, miejscowo, zlokalizuj |
| Światła w obszarze | lista świateł obszaru |
| Rolety | lista rolet obszaru albo wybranych |
| Klimatyzacja, odtwarzacz, alarm | karta termostatu, odtwarzacza albo alarmu dla każdej wybranej encji |

Przyciski akcji to zwykłe elementy `service.<domena>.<akcja>` ze stałym `data`. Start i Pauza zajmują
jedno miejsce: `state_not: cleaning` i `state: cleaning` odkurzacza (jako `status`) pokazują ten, który ma
sens, na przykład:

```yaml
- entity: service.vacuum.start
  name: Start
  icon: mdi:play
  status: vacuum.living_room
  state_not: cleaning
  data: {entity_id: vacuum.living_room}
- entity: service.vacuum.pause
  name: Pauza
  icon: mdi:pause
  status: vacuum.living_room
  state: cleaning
  data: {entity_id: vacuum.living_room}
```

Więcej elementów, niż mieści strona (siatka 8, US pionowy 9; lista 4, US pionowy 6), kreator dzieli na
kilka kolejnych kart, więc strzałki prowadzą od jednej do następnej. Nazwy są w języku edytora (krótkie
po angielsku i po polsku, w innych językach nazwy akcji z Home Assistant), najwyżej 30 znaków. Kreator
tylko dodaje karty do edytora: nic nie tworzy w Home Assistant (żadnych skryptów ani pomocników), Cofnij
usuwa dodane karty, a zapisują się dopiero po **Zapisz**.

### Podgląd

Pod formularzem karty i wygaszacza. Home Assistant wylicza kartę tym samym kodem, który wysyła ją do
panelu, więc podgląd pokazuje to, co panel pokazałby teraz, razem z niezapisanymi zmianami:

- szablony jako ich wyniki (nigdy `{{ … }}`), stany, ikony, kolory i ukryte elementy jak na panelu;
- położenie elementów stron ekranu dla wybranego modelu (EU, US poziomy, US pionowy): siatka 3×2 albo
  4×2 według liczby widocznych elementów, wiersze encji z ich przyciskami, strzałki nawigacji (bez nich
  na ukrytej karcie i przy jednej karcie), kod QR na swoim miejscu, wygaszacz z godziną, datą, ikonami
  statusu i układem alternatywnym;
- pozostałe karty (termostat, media, wykres, alarm, moc, odblokowanie) jako prosta lista, też z wynikami;
- szablon, który nie działa albo daje kolor lub ikonę, których panel nie użyje, jest oznaczony przy swoim
  polu; panel użyje tam wartości domyślnej, podgląd też;
- hasło Wi-Fi nigdy nie trafia do przeglądarki (kod przychodzi jako obraz, wiersz jako kropki).

Podgląd działa na żywo: zmienia się razem z edytorem i przy każdej zmianie encji, którą pokazuje, w
Home Assistant – encji karty, encji `status` i encji odczytanych przez szablony (także wszystkich stanów
domeny, `states.light`). Szablony z czasem (`now()`) i wygaszacz zmieniają się co minutę. Najwyżej dwie
aktualizacje na sekundę, wygrywa najnowszy stan. Po utracie połączenia z Home Assistant podgląd o tym
mówi i wznawia się sam.

![Podgląd karty w edytorze](images/editor/preview.png)

### Edytor szablonów

Przycisk **{ }** przy nazwie, ikonie, kolorze lub innym polu, które przyjmuje szablon, otwiera edytor
szablonu z trzema rodzajami wartości:

- **Wartość** – stały tekst, ikona (`mdi:…`) albo kolor (próbnik albo `[r, g, b]`);
- **Szablon HA** – szablon Home Assistant (Jinja). Home Assistant sprawdza go i wylicza podczas pisania,
  tak jak dla panelu: wynik (przy ikonach ikona, przy kolorach próbka koloru), błąd składni albo
  wyliczania, wynik, którego panel nie użyje (to nie kolor, ikony nie ma w foncie panelu), używane encje
  i to, czy zależy od czasu;
- **Z encji** – stan albo atrybut encji, z opcjonalną **wartością domyślną** na czas, gdy encja nie ma
  wartości (`unknown`, `unavailable`, brak atrybutu).

Każdy rodzaj zapisuje się jak dotąd: jako wartość albo zwykły szablon (`ha:{{ … }}`), więc `panels.yaml`
ma ten sam format i działa bez edytora. *Z encji* zapisuje na przykład
`ha:{{ states('sensor.example') if has_value('sensor.example') else "brak" }}` i rozpoznaje to ponownie.
Przy włączonej [symulacji](#symulacja) wyniki używają symulowanych stanów.

### Symulacja

**Symulacja** nad podglądem pokazuje kartę przy innych stanach, bez ruszania Home Assistant: stany są
tylko w podglądzie, nic się nie uruchamia (także skrypty) ani nie zmienia i nic nie zapisuje się w pliku.
Przydaje się dla karty, która zmienia się przy stanie trudnym do wywołania (odkurzacz w trakcie
sprzątania, wyzwolony alarm, działający skrypt).

- Lista zawiera encje karty i jej encje `status`, encje odczytane przez szablony, identyfikatory encji
  wpisane w szablony (także w gałęzi, która się nie wykonała), które istnieją w Home Assistant, oraz
  encje dodane przez Ciebie. Jest wyszukiwana od nowa po każdej zmianie karty.
- Stany do wyboru według domeny: on/off (script, automation, switch, light, input_boolean,
  binary_sensor, …), opcje selecta, tryby HVAC klimatyzacji, standardowe stany rolety, odtwarzacza,
  timera, zamka, odkurzacza, alarmu, osoby i pogody, *teraz* dla scen i przycisków (ostatnie użycie);
  suwak dla number i input_number. Zawsze także `unknown`, `unavailable` i własna wartość.
- Atrybuty można zmienić jako JSON (na przykład `brightness` światła).
- **Wyniki szablonów** pokazują wynik każdego szablonu karty, przy kolorach z próbką koloru.
- Encje, których nie symulujesz, dalej działają na żywo.

## Kod QR Wi-Fi

W edytorze kart (przykładowe dane):

![Pola Wi-Fi karty QR](images/editor/wifi-qr.png)

W `panels.yaml`:

```yaml
- type: cardQR
  title: Wi-Fi dla gości
  wifi:
    ssid: Goscie                 # wymagane, najwyżej 32 bajty
    security: WPA                # WPA (WPA/WPA2/WPA3), WEP albo nopass
    passwordSecret: wifi_goscie  # zalecane: z <config>/secrets.yaml
    # password: jawny tekst (8-63 znaki dla WPA) albo szablon "ha: {{ … }}"
    # passwordEntity: input_text.wifi_goscie
    hidden: false
    show: ssid                   # ssid | ssid_password | none: wiersze obok kodu
```

- Używaj jednego źródła hasła. Przy `passwordSecret` albo `passwordEntity` hasło nie trafia do
  `panels.yaml`: integracja czyta je przy wczytywaniu z `secrets.yaml` (obok `panels.yaml` albo w folderze
  konfiguracji Home Assistant) albo ze stanu encji.
- Każdy przy panelu może zeskanować kod, więc panel zawsze pokazuje hasło w kodzie. `show: ssid_password`
  pokazuje je też jako tekst.
- Gdy karta nie ma `entities`, panel pokazuje obok kodu nazwę sieci (a przy `ssid_password` także hasło).
- Panel mieści najwyżej 80 bajtów kodu: przy 32-znakowej nazwie sieci zostaje około 30 znaków na hasło.
- Integracja nie zapisuje hasła w logach: komunikaty debug i diagnostyka je ukrywają. Log debug samego
  MQTT w Home Assistant (`homeassistant.components.mqtt`) wypisuje każdą wiadomość, razem z kodem.

## Wykresy

```yaml
- type: cardChart          # słupki; cardLChart: linia
  title: Moc
  entity: sensor.moc_domu
  hours: 24                # pokazywany okres (1-744 h)
  bars: 12                 # cardChart: 2-48 słupków; cardLChart: points (2-200, domyślnie 48)
  aggregate: mean          # mean | max | min | last | change (przyrost licznika energii)
  color: [255, 152, 0]
  yAxisLabel: W            # domyślnie: jednostka encji
```

- Dane pochodzą z **rejestratora (recorder)** Home Assistant, więc encja musi być zapisywana w historii.
- Wykres rysuje się po otwarciu jego strony, nie przy każdej zmianie stanu.
- Ograniczenia firmware ekranu:
  - Panel pokazuje wartości osi Y z jednym miejscem po przecinku.
  - Słupki nie mogą być ujemne (zaczynają się od 0).
  - Najwyższy słupek musi być mały, więc większe wartości są dzielone przez 10, 100, … a opis osi Y
    pokazuje mnożnik (np. `W ×100`: 16 na osi = 1600 W).
  - Polecenie wykresu słupkowego ma najwyżej 275 znaków. Jeśli słupki się nie mieszczą, najstarsze są pomijane.
- To pierwsza wersja wykresów w tym forku: oryginalny projekt miał tylko niedokończony szkic
  (`cardChart` ze stałymi wartościami). Sprawdź je na swoim panelu i zgłoś, co wygląda źle.

## Encje i powiadomienia

Każdy panel to urządzenie z encjami:

| Encja | Co robi |
|---|---|
| **Powiadomienie** (`notify`) | `notify.send_message`: na wygaszaczu tekst zastępuje pogodę do dotknięcia; na karcie otwiera stronę powiadomienia |
| **Obudź ekran** (`button`) | jak dotknięcie wygaszacza |
| **Ekran wybudzony** (`switch`) | włączony: widać kartę; wyłączony: wygaszacz. Wyłączenie gasi ekran (jasność 0) do dotknięcia |
| **Gest na wygaszaczu** (`event`) | przesunięcia palcem po wygaszaczu: `swipe_up`, `swipe_down`, `swipe_left`, `swipe_right` (wyzwalacz: typ zdarzenia encji); ekran się nie budzi |
| **Strona** (`sensor`) | `screensaver` albo tytuł karty na ekranie (atrybuty `card_type`, `card_key`) |
| **Karta** (`select`) | pokazuje kartę, np. kamerę po dzwonku; przycisk wstecz wraca do poprzedniej karty |
| **Firmware ekranu** (`update`) | aktualizacja firmware ekranu z postępem |

Więcej opcji daje akcja `nspanel_lovelace_ui.notify`:

```yaml
action: nspanel_lovelace_ui.notify
data:
  panel: nspanel-1        # opcjonalnie, puste = wszystkie panele
  title: Pranie
  message: Pralka skończyła
  mode: popup             # auto | screensaver | popup | clear (zamyka powiadomienie na wygaszaczu)
  timeout: 60             # po ilu sekundach znika (strona i tekst na wygaszaczu); 0 = do zamknięcia
  buzzer: true            # Tasmota: Buzzer 2,2,2
```

Usypianie i budzenie ekranu w automatyzacjach, np. ekran gaśnie po uzbrojeniu alarmu:

```yaml
triggers:
  - trigger: state
    entity_id: alarm_control_panel.satel_wszystkie
    to: armed_away
actions:
  - action: nspanel_lovelace_ui.sleep_screen
    data:
      panel: nspanel-1    # opcjonalnie, puste = wszystkie panele
      brightness: 0       # jasność wygaszacza podczas uśpienia; 0 = ekran wyłączony
```

- `nspanel_lovelace_ui.sleep_screen` pokazuje wygaszacz z tą jasnością. Zostaje tak, dopóki ktoś nie
  dotknie panelu (dotknięcie budzi go jak zwykle) albo nie zostanie wywołana
  `nspanel_lovelace_ui.wake_screen`; potem znowu obowiązują zwykłe ustawienia jasności.
- `nspanel_lovelace_ui.wake_screen` działa jak dotknięcie wygaszacza, także przy `doubleTapToUnlock`.
- Przełącznik **Ekran wybudzony** robi to samo, a jego stan może wyzwalać automatyzacje.

Diagnostyka do zgłoszenia błędu: Ustawienia → Urządzenia i usługi → NSPanel Lovelace UI → ⋮ → *Pobierz diagnostykę*.

## Różnice względem dodatku

- Edytor kart jest w menu bocznym Home Assistant (*Edytor kart* wyżej), a nie w dodatku.
- Jeden wpis integracji steruje wszystkimi panelami (`single_config_entry`).
- Domyślna `timeZone` to strefa czasowa Home Assistant zamiast `Europe/Berlin`.

## Rozwój

```bash
docker build -t nspanel-ha-tests -f tests_ha/Dockerfile .
docker run --rm -v "$PWD:/work" nspanel-ha-tests
```

Testy korzystają z `pytest-homeassistant` (pakiet testowy samego Home Assistant, wersja zgodna z Home Assistant; Python 3.14). Home Assistant nie działa na Windows, więc
uruchamiaj je w Dockerze (albo w WSL / Linux / macOS z venv Pythona 3.14: `pip install -r requirements_test.txt && pytest`).
Sterownik Berry dla Tasmoty ma własne testy w interpreterze Berry z Tasmoty: patrz [tests_berry/README.md](tests_berry/README.md).

### Opcje wygaszacza (firmware 55)

| Opcja (poziom panelu) | Domyślnie | Znaczenie |
|---|---|---|
| `weatherIcons` | `color` | `color`: kolorowe obrazki pogody (Meteocons) przy firmware 55+ i domyślnym czarnym tle wygaszacza; `font`: zawsze jednokolorowe ikony MDI |
| `weatherPictureBase` | 26 (EU), 24 (US) | ID pierwszego obrazka pogody, jeśli zaimportowano je w innym miejscu (HMI/BUILD-55.md) |
| `timeTemplate` | – | szablon wyświetlany zamiast godziny, np. `"{{ states('sensor.nspanel_temp') }}°"` (`°` wymaga firmware 55) |
| `largeIconFontId` | 8 (US pionowy: 7) | indeks fontu ikon 64 px dla `font: large-icon` |

Ikony prognozy mają teraz warunki i kolor swojego dnia, częściowe zachmurzenie w nocy pokazuje
księżyc, a siatka przełącza się między 3×2 i 4×2 według liczby *widocznych* elementów.

## Firmware ekranu

Integracja może serwować z Home Assistant firmware ekranu (.tft) i sterownik Berry dla Tasmoty oraz
wgrywać go encją aktualizacji **Firmware ekranu** każdego panelu. Budowa firmware z fontami ikon MDI 7,
wydanie i instalacja pakietu: [HMI/FIRMWARE.pl.md](HMI/FIRMWARE.pl.md).

## Historia zmian

### 5.2.16
- Edytor kart: [kreator kart](#kreator-kart) w **Dodaj kartę → Z urządzenia / skryptów** – skrypty (także z
  wymaganymi polami), odkurzacz z przyciskami według obsługiwanych funkcji (Start/Pauza w jednym
  miejscu), światła obszaru, rolety, karty klimatyzacji, odtwarzacza i alarmu; podział na kilka kart, gdy
  strona jest pełna. Dodaje tylko zwykłą konfigurację; nic nie tworzy w Home Assistant.

### 5.2.15
- Edytor kart: [edytor szablonów](#edytor-szablonów) dla nazw, ikon, kolorów i innych pól z szablonem –
  wartość, szablon HA albo stan encji z wartością domyślną, sprawdzane i wyliczane przez Home Assistant
  podczas pisania (wynik, błędy, używane encje, próbki ikon i kolorów). Zapisuje zwykłe wartości i
  szablony; format YAML się nie zmienia.

### 5.2.14
- Edytor kart: [symulacja](#symulacja) stanów w podglądzie – encje karty, jej szablonów i dodane ręcznie,
  stany proponowane według domeny, atrybuty, wyniki szablonów z próbkami kolorów. Nic w Home Assistant
  się nie uruchamia ani nie zmienia.

### 5.2.13
- Edytor kart: [podgląd](#podgląd) działa na żywo – śledzi encje używane przez kartę i jej szablony oraz
  zegar (najwyżej dwie aktualizacje na sekundę), mówi o utracie połączenia i wznawia się sam.

### 5.2.12
- Edytor kart: [podgląd](#podgląd) wylicza Home Assistant tak jak dla panelu – wyniki szablonów zamiast
  ich kodu, położenie elementów stron ekranu dla EU, US poziomego i US pionowego, ukryte elementy,
  strzałki, ukryte karty, karta QR (także z szablonem) i wygaszacz; błędy szablonów i wyniki, których
  panel nie użyje, są pokazane przy swoim polu.
- Testy: komunikaty wysyłane do panelu są zapisane dla wszystkich typów kart i modeli (zmiana kodu
  panelu, która je zmienia, nie przejdzie testów).

### 5.2.11
- Edytor kart:
  - podgląd pokazuje ikonę każdej encji w kolorze, którego używa panel (`color` jako lista, `#rrggbb`,
    `rgb()`, zależnie od stanu albo szablon; bez niego domyślny kolor stanu), i od razu reaguje na zmiany;
  - kod QR w podglądzie nie jest już ucięty;
  - pole hasła Wi-Fi wygląda jak pozostałe pola;
  - ostrzeżenie, gdy kod jest dłuższy niż 80 bajtów, które panel potrafi pokazać.
- Hasło Wi-Fi:
  - liczby bez cudzysłowu w `secrets.yaml` są używane tak, jak je zapisano (`01234567` zmieniało się w
    `342391`, więc kod na panelu miał złe hasło). W `panels.yaml` taka wartość wymaga cudzysłowu; edytor
    o tym ostrzega;
  - puste `password` obok `passwordEntity` także na panelu oznacza hasło z encji.
- Szablon w `color` bez `ha:` przechodzi sprawdzanie konfiguracji.

### 5.2.10
- **Tasmota:** integracja odczytuje wersję Tasmoty (`Status 2`) i sterownika Berry (`GetDriverVersion`):
  widać je w diagnostyce, a zgłoszenie w Naprawach pojawia się przy przestarzałym sterowniku albo
  Tasmocie starszej niż 15.4. Tasmota 16.0.0 sprawdzona na podstawie changeloga; procedura testu w
  HMI/FIRMWARE.pl.md.
- Sterownik Berry 11:
  - kilka zdarzeń wysłanych przez ekran w ciągu 100 ms trafia do Home Assistant w kolejności wysłania
    (były odwrócone);
  - wpis „Flashing complete” w logu pokazuje czas (przekazywał go jako poziom logu);
  - test pilnuje, żeby `.tapp` zawierał aktualny `autoexec.be`.
- **Testy sterownika Berry** w interpreterze Berry samej Tasmoty (16.0.0 i 15.4.0), z symulacją ekranu,
  serwera HTTP i Tasmoty: protokół, wgrywanie ze wznowieniem i błędami, aktualizacja sterownika
  (`tests_berry/`, CI).

### 5.2.9
- **Home Assistant 2026.12:** sprawdzone z 2026.12.0. Testy przeszły na pakiet testowy samego Home
  Assistant `pytest-homeassistant` (`pytest-homeassistant-custom-component` nie jest już rozwijany).
  Edytor używa tła panelu z motywu (`--ha-panel-background`).
- Poprawki ze zgłoszeń upstream:
  - szablony przeniesione z AppDaemon działają bez `ha:` (`name`, `icon`, `color`, `value`, `qrCode`
    z `{{ }}` albo `{% %}`; #1477, #1318);
  - szablon ikony zwracający `mdi:…` pokazuje ikonę (#1463, #1415);
  - wiersze media_player na kartach encji i siatki można nacisnąć (odtwarzaj/pauza; #1289);
  - inne domeny pokazują stan zamiast „unsupported” (#688);
  - własny `sleepTimeout` karty jest wysyłany przy jej otwarciu (działał tylko po restarcie);
  - wiersz termostatu na karcie encji uwzględnia `temp_unit` (zawsze pokazywał °C).
- Drobne funkcje ze zgłoszeń upstream:
  - `timeout` akcji `nspanel_lovelace_ui.notify` zamyka też tekst na wygaszaczu (#699);
  - opcja `hideDetails` karty `cardThermo` (#977);
  - encja zdarzeń **Gest na wygaszaczu**: przesunięcia palcem po wygaszaczu do automatyzacji (#943);
  - `defaultCard` może być szablonem (#1490).

### 5.2.8
- **Każda karta i każde okno sprawdzone z kodem ekranu**, pole po polu (testy dla każdego widoku).
  Poprawione:
  - suwak prędkości wentylatora (wołał nieistniejącą akcję; teraz `fan.set_percentage`);
  - zamknięcie okna na karcie innej niż pierwsza wracało do pierwszej karty;
  - okno timera: nie wywraca się dla niedostępnego timera, nie gubi godzin (1:30:00 to 90:00), przy
    pauzie ma Anuluj i Zakończ, bez dodatkowych wątków (odliczanie co sekundę, gdy okno jest otwarte);
  - karta odtwarzacza: losowa kolejność (`shuffle_set`), przyciski wł./wył. i losowania dla właściwych
    odtwarzaczy; brak odtwarzacza nie zatrzymuje karty; `~` w tytułach;
  - karta alarmu: nieaktualne przyciski uzbrajania znikają po uzbrojeniu; przycisk otwartych czujników
    pokazuje ich listę;
  - karta termostatu: przejście z trybu z dwiema nastawami na jedną nie zostawia obu suwaków;
  - karta energii: element ukryty filtrem stanu nie przesuwa pozostałych;
  - karta PIN: kod porównywany jako tekst („0123” to nie „123”);
  - rolety bez ustawiania pozycji nie dostają suwaka; puste przyciski trybów i listy z `?` albo `~` nie
    wybierają złej opcji; długie listy są przycinane do tego, co mieści ekran.
- **Wykresy:** `cardChart` (słupki) i `cardLChart` (linia) z historii rejestratora, z opisami czasu,
  skalowaniem wymaganym przez ekran i formularzami w edytorze kart; patrz *Wykresy*.
- Akcje **`sleep_screen`** (wygaszacz z daną jasnością, 0 = ekran wyłączony, do dotknięcia albo
  wybudzenia) i **`wake_screen`** oraz przełącznik **Ekran wybudzony** dla każdego panelu – do
  automatyzacji, np. uzbrojony alarm gasi ekrany.

### 5.2.7
- **Brak kodu QR na panelu** (Wi-Fi z domyślnym `show: ssid` albo `cardQR` z jedną encją): firmware
  ekranu rysuje kod tylko bez wierszy albo z dwoma wierszami, więc integracja dodaje teraz pusty drugi
  wiersz. Wysyłane są tylko dwa pierwsze wiersze (karta ma dwa miejsca).
- Kody dłuższe niż 80 bajtów, które mieści panel, dają ostrzeżenie w edytorze i w logu.

### 5.2.6
- **Edytor kart – wybór ikon:** galeria ikon panelu (wyszukiwanie po nazwie i aliasie, polskie słowa,
  sugestie dla encji, ostatnio używane, kategorie, klawiatura, układ na telefon), podgląd przy każdym
  polu ikony, **ikona domyślna** encji przy pustym polu, podpowiedzi z podglądem przy wpisywaniu.
  Zastępuje nieczytelny obrazek obok nazwy.
- Nieznane nazwy ikon (których nie ma w czcionce panelu) dają ostrzeżenie przy polu zamiast cichego
  `alert-circle-outline` na panelu.
- **Kody QR Wi-Fi:** `cardQR` z `wifi:` (SSID, zabezpieczenia, hasło jako tekst, szablon, z encji albo z
  `secrets.yaml`, sieć ukryta, wiersze z siecią na panelu); walidacja długości SSID i hasła; podgląd do
  zeskanowania w edytorze; rozpoznawanie gotowego kodu `WIFI:` (edytor i import). Hasła Wi-Fi są
  ukryte w logu debug i w diagnostyce. Nowe wymaganie `segno` (podgląd).

### 5.2.5
- **Edytor kart** w menu bocznym (administratorzy): formularze dla każdego typu karty, walidacja na
  żywo przy polu, Zapisz (atomowo, kopie zapasowe, wykrywanie konfliktu) i Przeładuj panele; patrz
  *Edytor kart*.
- Jeden schemat dla wczytywania i edycji (`backend/config_schema.py`): integracja i edytor stosują te
  same reguły; timeFormat/dateFormat/locale na najwyższym poziomie działa teraz też dla paneli.

### 5.2.4
- **Obudź ekran** działa jak dotknięcie wygaszacza (panel pokazuje swoją kartę z normalną jasnością);
  wysyłane wcześniej polecenie HMI `wake` nie rozjaśniało prawdziwego panelu.

### 5.2.3
- Encje każdego panelu: **Powiadomienie** (`notify.send_message`), przycisk **Obudź ekran**, czujnik
  **Strona**, wybór **Karta**; akcja `nspanel_lovelace_ui.notify` (tekst na wygaszaczu albo strona
  powiadomienia, czas, buzzer, zamknięcie); pobieranie diagnostyki.

### 5.2.2
Poprawki z migracji prawdziwego panelu (HMI 53 z 2023, AppDaemon z HACS) na firmware 55:
- Ekrany, które nie proszą o zawartość wygaszacza (starsze wydania HMI 53), dostają ją zaraz po
  zmianie strony, jak w AppDaemon – pogoda nie jest już pusta przed aktualizacją firmware.
- Okienko aktualizacji ekranu, którego nie widać (przykrył je inny backend), nie blokuje już panelu:
  następne dotknięcie je zamyka.
- Import: panel bez kart dostaje przykładową kartę zamiast błędu; brakujący `timeZone` bierze strefę
  czasową Home Assistant; kreator znajduje plik aplikacji AppDaemon także w podfolderach `appdaemon/apps`;
  zniknęła podpowiedź dotycząca tylko dodatku.
- Ikona integracji (Home Assistant 2026.3+ czyta ją z `brand/`); README: zdalna aktualizacja.
- Repozytorium zawiera teraz tylko integrację: usunięto aplikację AppDaemon, dodatek, ioBroker, IP-Symcon,
  Node-RED, dokumentację mkdocs i ich workflowy (zostają w historii git i w oryginalnym projekcie).
  Przykładowa konfiguracja: [examples/panels.yaml](examples/panels.yaml).

### 5.2.1
- Pakiet firmware ekranu jest pobierany automatycznie z wydania GitHub o numerze integracji, gdy go nie ma
  albo jest starszy (sprawdzany SHA-256, potem przeładowanie). Akcja `nspanel_lovelace_ui.download_firmware`,
  wyłączenie: `firmware_download: false` w `panels.yaml`. Błąd pobierania widać w Naprawach.

### 5.2.0
- Pogoda: każdy dzień prognozy ma własną ikonę i kolor (wcześniej kolor bieżącej pogody), warianty
  nocne, kolory jak w Home Assistant, poprawiony kolor `windy-variant`, ikona dla `exceptional`.
- Kolorowe obrazki pogody (Meteocons) z firmware 55 (`weatherIcons`), `timeTemplate` zamiast zegara
  (upstream #1405), układ siatki według widocznych elementów (upstream #1190).
- Postęp i błędy aktualizacji ekranu w encji aktualizacji (raportuje je sterownik Berry 10, upstream #995).
- Ikony: Material Design Icons 7.4.47 (7447 ikon, działają aliasy przemianowanych ikon). Nowe ikony
  wymagają firmware ekranu 55, zobacz HMI/FIRMWARE.pl.md.
- Encja aktualizacji „Firmware ekranu” dla każdego panelu i akcja `nspanel_lovelace_ui.update_berry_driver`:
  .tft i sterownik Berry są serwowane lokalnie przez Home Assistant z `<config>/nspanel_lovelace_ui/firmware/`.
- Nowy font siatki `font: large-icon` (font ikon 64 px z firmware 55, `largeIconFontId`, domyślnie 8).
- Opcjonalne `firmware_base_url` w panels.yaml (adres po zwykłym HTTP, z którego panele pobierają pliki).
- Migracja: `nspanel-firmware.zip` wrzucony do `<config>/nspanel_lovelace_ui/` jest sprawdzany i rozpakowywany
  przy przeładowaniu; import `apps.yaml` rozwiązuje `!secret`, kreator sam znajduje `appdaemon/apps/apps.yaml` i
  wyłącza zaimportowane aplikacje AppDaemon (`disable: true`, kopia `apps.yaml.nspanel-backup`).
  Instrukcja przejścia z wersji AppDaemon/HACS: [MIGRATION.pl.md](MIGRATION.pl.md).

### 5.1.0
- Zduplikowane klucze w `panels.yaml` nie zatrzymują już integracji. Używana jest ostatnia wartość (jak w AppDaemon),
  a ostrzeżenie z numerem linii pojawia się w Ustawienia → Naprawy (upstream #1480).
- Panele są budzone tylko przez zmiany stanu encji użytych w `panels.yaml` (plus `sun.sun`). Szablony nadal śledzą
  wszystkie encje, których używają (upstream #1465).
- `defaultCard` może być szablonem zwracającym klucz karty (albo `navigate.<klucz>`), np.
  `defaultCard: "{{ 'noc' if is_state('input_boolean.noc', 'on') else 'dom' }}"` (upstream #1490).
- `cardThermo` z `hideDetails: true` nie ma przycisku szczegółów (presety, kierunek, wentylator; upstream #977).
- `navItem1` / `navItem2` z polem `entity` zastępują lewy / prawy przycisk nawigacji na każdej karcie, także ukrytej,
  np. `navItem1: {entity: navigate.home}` zamiast strzałki w górę (upstream #1470, zachowanie z AppDaemon).
- Wyładowanie integracji w trakcie startu panelu nie zostawia już jego wątku na 5 sekund.
