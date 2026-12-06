# Predbat v9.7.10 → v9.10.8: Breaking Changes i Upgrade Notes

**Addon**: `1.7.1-kamien5.5` → `1.7.1-kamien5.6`  
**Engine**: Predbat v9.7.10 (`54a8cbb2`) → v9.10.8 (`3ab0b441`)  
**Data**: 2026-12-06

Ten dokument opisuje breaking changes między v9.7.10 a v9.10.8 istotne dla instalacji FoxESS + foxess_modbus + Pstryk + strażników HA + addon kamien5 fork.

---

## Podsumowanie zmian

**Zakres**: 186 commitów między v9.7.10 a v9.10.8 (v9.7.11, v9.8.0, v9.8.1, v9.9.0, v9.10.0–v9.10.8)

**Vendor**: 124 pliki (+6 vs v9.7.10: `battery_curve.py`, `battery_rate_grid.py`, `car_cancel.py`, `http_sync.py`, `jwt_hs256.py`, `pv_calibration.py`)

**Zależności**:
- **Usunięto**: `requests` (zastąpione `aiohttp` w v9.10.2, commit 76a0e0b9), `pyjwt` (MCP używa stdlib od v9.7.11, commit bda5618f)
- **Leniwe ładowanie**: `ruamel.yaml` (v9.10.2, commit 27c2fa47 — ładowane tylko gdy potrzebne, nadal w requirements)
- **Bez zmian**: `pytz`, `pyyaml`, `aiofiles`, `aiohttp`, `aiomqtt`, `Jinja2`, `numpy`, `prometheus-client`, `protobuf`, `pvlib`

---

## Breaking changes istotne dla tej instalacji

### 1. **v9.8.0: Automatyczne uczenie krzywych ładowania/rozładowania baterii** (#6212)

**Zmiana**: Nowa opcja `battery_rate_grid_auto` (domyślnie `True`). Predbat uczy się krzywych ładowania i rozładowania z historii baterii (siatka SoC × temperatura) i używa ich zamiast stałych literałów z `battery_rate_max` / `inverter_limit_charge` / `inverter_limit_discharge`.

**Nasza decyzja**: `battery_rate_grid_auto: False` w `apps.yaml`.

**Uzasadnienie**:
- Chcemy planowanie wyłącznie z **literałów** `battery_rate_max` (5300 W), `inverter_limit_charge` (5100 W), `inverter_limit_discharge` (5300 W) — wartości zmierzone dla baterii BYD HVM 8,2 kWh.
- Nie chcemy dynamicznej korekty krzywych na podstawie historii (np. taperowanie przy wysokim/niskim SoC, wpływ temperatury). Mamy deterministyczne reguły.
- Upstream issue: uczenie krzywych na instalacjach multi-inverter lub EMS (jedna sensor `battery_power` dla całego site) było wadliwe do v9.8.1 (#6226, #6227) — naprawione w v9.8.1, ale i tak wyłączamy.

**Weryfikacja**: Sensory `binary_sensor.predbat_battery_charge_rate_grid` i `binary_sensor.predbat_battery_discharge_rate_grid` będą `off` (uczenie wyłączone, planowanie z literałów).

**Web UI**: Zakładka **Curves** (Charts → Curves) będzie pokazywać status „learning disabled" i brak danych uczenia.

---

### 2. **v9.10.3: `update.predbat_version` raportuje `auto_update` z switcha** (#6411)

**Zmiana**: Encja `update.predbat_version` raportuje atrybut `auto_update` z wartości `switch.predbat_auto_update` (zamiast zawsze `true`). Home Assistant oferuje przycisk **Skip** gdy `auto_update: false`.

**Nasza konfiguracja**: `switch.predbat_auto_update=off` (hardening fork, automat wyłączony).

**Upgrade action**: Po wdrożeniu sprawdzić:
```bash
# Z CLI HA:
ha supervisor api -X GET -d '{"endpoint": "/addons/fc83ef65_predbat/info"}' | jq '.data.version, .data.auto_update'
# Oczekiwany output:
# "1.7.1-kamien5.6"
# false
```

Lub w Developer Tools → States:
- `update.predbat_version` → Attributes → `auto_update: false`
- `switch.predbat_auto_update` → State: `off`

Jeśli `auto_update: true` lub switch `on`, Supervisor może próbować automatycznej aktualizacji (niezgodne z hardening). **STOP** i zgłosić anomalię.

---

### 3. **v9.10.0: LoadML model v11 — jednorazowy retrain** (#6289)

**Zmiana**: Format modelu LoadML zmieniony z v10 na v11 (normalizacja wejść bounded, aby spike w stawce nie zawalił prognozy). Stare modele v≤10 są odrzucane i retrain z saved history.

**Wpływ na tę instalację**: LoadML jest używany (`load_forecast_method` nie jest ustawiony na `none`).

**Upgrade behavior**:
- Przy pierwszym starcie po upgrade: stary model zostanie odrzucony, retrain z historii (trwa kilka minut).
- Podczas retrainu Predbat planuje z historycznej prognozy obciążenia (bez ML).
- Po retrainie: model v11, identyczne prognozy jak po retrainie v10.

**Sprawdzenie**: W logach po upgrade szukać:
```
LoadML: retrained model (version 11)
```

Sensor `sensor.predbat_load_forecast_method` powinien pokazać `ML` gdy retrain się skończy.

---

### 4. **v9.10.0: Octopus API domain zmieniony** (#5799)

**Wpływ**: Nieistotny — ta instalacja **nie używa** Octopus (taryfa Pstryk przez `metric_octopus_import`/`metric_octopus_export` z sensorów HA `koszt_importu_pln_kwh` / `cena_eksportu_pln_kwh`).

Dla kompletności: upstream zmienił `api.octopus.energy` → `api.oegb-kraken.energy`. Predbat przepisuje stare URLe i loguje `Warn:`. Jeśli kiedykolwiek dodamy Octopus URL do `apps.yaml`, używać `api.oegb-kraken.energy`.

---

### 5. **v9.10.0: Nowy switch `car_charging_cancel_for_export`** (#5900, domyślnie `off`)

**Zmiana**: Planner może anulować slot ładowania auta żeby energia poszła na eksport (np. w saving session). Opcja za switchem `switch.predbat_car_charging_cancel_for_export`, **domyślnie `off`**.

**Nasza konfiguracja**: `num_cars: 0` (Predbat nie planuje auta), więc switch nie ma zastosowania. Pozostawiamy domyślny `off`.

---

### 6. **v9.10.6: `car_charging_plan_enable`** (#6457, domyślnie `True`)

**Zmiana**: Nowa opcja `car_charging_plan_enable` (bool) — włącza/wyłącza planowanie auta przez Predbat.

**Nasza konfiguracja**: `num_cars: 0`, więc opcja nieistotna. Nie dodajemy do `apps.yaml` (domyślna `True`, ale i tak num_cars=0).

---

### 7. **v9.9.0: PV calibration z 28-dniowym oknem i shrink factors** (#6231)

**Zmiana**: Kalibracja PV przepisana: 28-dniowe okno evidencji (zamiast 7 dni z history), faktory korekcyjne z self-limiting (shrink) żeby nie przeciągać prognoz po seriach pochmurnych dni.

**Wpływ**: Forecast.Solar bezpośrednio z Predbata (`forecast_solar` w `apps.yaml`). Nowe opcje:
- `pv_calibration_history_days: 28` (domyślnie, nie ustawiamy jawnie)
- `pv_calibration_scan_days: 2` (domyślnie)
- `pv_calibration_half_life: 3.5` (domyślnie, waga starszych dni)
- `pv_calibration_shrink: 0.20` / `pv_calibration_shrink_slot: 0.20` (domyślnie, pull-back toward 1)

**Nasza decyzja**: Zostawiamy domyślne wartości (nie dodajemy do `apps.yaml`). Nowa strona **PVCalibration** w Web UI (Charts → PVCalibration) zastępuje starą PVAccuracy.

**Sprawdzenie**: Po upgrade otworzyć PVCalibration page i sprawdzić czy evidencja się zbiera (status table, day factors, slot shape).

---

### 8. **v9.7.11: Opcjonalny web login** (#6104)

**Zmiana**: Nowe opcje `web_username` / `web_password` w `apps.yaml` — login HTTP basic auth dla stron ustawień w Web UI.

**Nasza decyzja**: **Nie używamy** web loginu. Web UI dostępny tylko przez ingress (Supervisor reverse proxy, uwierzytelniony user HA). Port 5052 **nie** jest wystawiony publicznie (bez `ports:` w `config.yaml`).

---

### 9. **Bezpieczeństwo: upstream issue #6353 (XSS w Web UI)** (stan 2026-12-06)

**Status**: Issue https://github.com/springfall2008/batpred/issues/6353 (stored XSS przez parametry `/charts`, `/entity`, `/browse`; brak CSP; `/charts` i `/entity` niezabezpieczone loginem) pozostaje **OPEN** w upstream v9.10.8.

**Nasza mitigacja w PR #6**:
1. **Port 5052 nie jest wystawiony** poza ingress (brak `ports:` in `config.yaml`).
2. **Ingress tylko LAN + Tailscale** (bez publicznego expose).
3. **Middleware w `launch.py`** (commit 2 w PR #6):
   - **Query validation dla `/charts`**: `chart=` param musi być z allowlist {Battery, Power, Cost, Rates, InDay, PV, PV7, PVCalibration, PVAccuracy, Savings, BatteryDegradation, MarginalCosts, Curves, LoadML, LoadMLPower}. Każdy inny chart lub brak parametru → HTTP 400.
   - **Query validation dla `/entity`**: `entity_id` musi match `^[a-z0-9_]+\.[a-z0-9_]+$`, `entity_attribute` (optional) musi match `^[A-Za-z0-9_]{1,64}$`. Invalid → HTTP 400.
   - **Security headers** (wszystkie responses): `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer`, `X-Frame-Options: SAMEORIGIN`, `Content-Security-Policy: object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'self'`.
4. **Nie łata plików vendor** (vendor pozostaje v9.10.8 upstream bez zmian).

**Post-deploy verification**:
- Access `/charts?chart=Battery` → 200 (valid chart)
- Access `/charts?chart=<script>alert(1)</script>` → 400 (invalid chart)
- Access `/entity?entity_id=sensor.battery_soc` → 200 (valid entity)
- Access `/entity?entity_id=<script>` → 400 (invalid entity_id)
- Inspect response headers: `X-Content-Type-Options`, `X-Frame-Options`, `CSP`.

**Zalecenie** (bez zmian):
- **Nie otwierać linków do UI Predbata z obcych źródeł** (np. z maili, Slack, itp.).

---

### 10. **Zmiany w usługach discharge_* (eksport z baterii)**

**Sprawdzenie**: W `apps.yaml` wszystkie usługi discharge (v9.10.8 bez zmian vs v9.7.10):
```yaml
discharge_start_service:
  service: select.select_option
  entity_id: select.work_mode
  option: "Self Use"
discharge_stop_service:
  service: select.select_option
  entity_id: select.work_mode
  option: "Self Use"
discharge_freeze_service:
  service: select.select_option
  entity_id: select.work_mode
  option: "Self Use"
```

**Znaczenie**: Eksport tylko nadwyżek PV, **brak wymuszonej sprzedaży z magazynu**.

v9.10.1 dodał (#6332): w automatic mode (`rate_high_threshold: 0`) planner oferuje eksport także po **najtańszej** stawce eksportu (wcześniej: pomijał najtańszą). U nas eksport z baterii i tak mapowany na `Self Use`, więc planner może zaplanować eksport, ale fizycznie bateria nie będzie wymuszona do rozładowania — falownik zostanie w `Self Use`.

**Test po upgrade**: Sprawdzić plan Predbata w oknie najtańszej stawki eksportu (np. nocnej taryfy). Jeśli plan pokazuje "Export" ale fizycznie falownik w `Self Use` — OK (zamierzone zachowanie). Jeśli falownik **wymusił** rozładowanie baterii (nie tylko nadwyżki PV) — anomalia, zgłosić Security.

---

## Zlecenie Tomasza vs nasza implementacja: odstępstwo 5 kW / 10%

**Zlecenie** (cytat): „min 10%, maks. 5 kW"

**Nasza implementacja**:
- **Min SoC**: `11%` (encja `number.min_soc_on_grid` w falowniku, pilnowana automatyką HA) — **NIE 10%**.
- **Cap 5 kW ładowania z sieci**: **NIE IMPLEMENTUJEMY**. Piotr usunął cap 5 kW w decyzji 2026-11-07 (commit `t429s1509` lub podobny, zweryfikować w historii repo). Pozostają marginesy **14 kW całego domu / 23 A na fazę** (strażnik HA przepisuje `input_number.predbat_charge_rate_request` do faktycznych limitów przyłącza/sprzętu).

**Uzasadnienie**:
- Min SoC 11% (nie 10%): historyczna wartość z konfiguracji live HA, sprawdzona przez Piotra. FoxESS Mira-HV25 akceptuje range 10–100%, ale konserwatywnie zostawiamy 11%.
- Cap 5 kW: Piotr usunął ten limit 2026-11-07. Fizyczne limity przyłącza/sprzętu (14 kW / 23 A) są w strażniku HA. Predbat **planuje** bez ograniczenia 5 kW, strażnik **wykonuje** z limitem 14 kW.

**Opisujemy to wprost w PR** jako świadome odstępstwo od treści zlecenia.

---

## Checklist po upgrade na live HA

Po wykonaniu procedury z `DEPLOY-UPGRADE.md`:

1. **Addon version**: `ha supervisor api -X GET -d '{"endpoint": "/addons/fc83ef65_predbat/info"}' | jq '.data.version'` → `"1.7.1-kamien5.6"`
2. **Predbat Core**: sensor `sensor.predbat_version` → `v9.10.8`
3. **auto_update off**: `update.predbat_version` attributes → `auto_update: false`, `switch.predbat_auto_update` → `off`
4. **battery_rate_grid_auto**: sensory `binary_sensor.predbat_battery_charge_rate_grid` i `binary_sensor.predbat_battery_discharge_rate_grid` → `off`
5. **LoadML retrain**: logi → `LoadML: retrained model (version 11)`, sensor `sensor.predbat_load_forecast_method` → `ML`
6. **PV calibration**: Web UI → Charts → PVCalibration → status table pokazuje evidencję (28 days history scan)
7. **discharge usługi**: sprawdzić plan Predbata w oknie eksportu → falownik w `Self Use` (nie wymuszona sprzedaż z baterii)
8. **Min SoC**: `number.min_soc_on_grid` → `11%` (bez zmian)
9. **Charge rate request proxy**: sensor `input_number.predbat_charge_rate_request` przepisywany przez strażnika HA → max 14000 W (bez cap 5 kW)

---

## Referencje

### Release notes upstream:
- v9.7.11: https://github.com/springfall2008/batpred/releases/tag/v9.7.11
- v9.8.0: https://github.com/springfall2008/batpred/releases/tag/v9.8.0
- v9.8.1: https://github.com/springfall2008/batpred/releases/tag/v9.8.1
- v9.9.0: https://github.com/springfall2008/batpred/releases/tag/v9.9.0
- v9.10.0: https://github.com/springfall2008/batpred/releases/tag/v9.10.0
- v9.10.1: https://github.com/springfall2008/batpred/releases/tag/v9.10.1
- v9.10.2: https://github.com/springfall2008/batpred/releases/tag/v9.10.2
- v9.10.3: https://github.com/springfall2008/batpred/releases/tag/v9.10.3
- v9.10.4: https://github.com/springfall2008/batpred/releases/tag/v9.10.4
- v9.10.5: https://github.com/springfall2008/batpred/releases/tag/v9.10.5
- v9.10.6: https://github.com/springfall2008/batpred/releases/tag/v9.10.6
- v9.10.7: https://github.com/springfall2008/batpred/releases/tag/v9.10.7
- v9.10.8: https://github.com/springfall2008/batpred/releases/tag/v9.10.8

### Kluczowe commity:
- #6212 (v9.8.0): battery rate grids (SoC × temperature learning)
- 76a0e0b9 (v9.10.2): requests → aiohttp
- bda5618f (v9.7.11): PyJWT → stdlib for MCP
- 27c2fa47 (v9.10.2): lazy load ruamel.yaml
- #6411 (v9.10.3): update entity auto_update from switch
- #6289 (v9.10.0): LoadML model v11
- #6231 (v9.9.0): PV calibration 28-day window
- #6332 (v9.10.1): automatic mode plans cheapest export rate

---

**Koniec dokumentu**
