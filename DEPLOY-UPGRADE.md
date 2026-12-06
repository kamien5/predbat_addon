# Predbat v9.10.8 Deployment and Upgrade

**Branch**: `cursor/vendor-predbat-v9.10.8-402a`  
**PR**: #6
**Addon**: `1.7.1-kamien5.6`  
**Engine**: Predbat **v9.10.8** (`3ab0b4419390d1d890530b943a14551ae0c093ea`)  
**Status**: Ready for parallel Security + QA review of the **same PR head SHA**. Do not merge until both approve. No live HA/Mac mutation from this document.

This file is the **single source of truth** for the upgrade. Historical notes in `CORRECTIONS-v9.7.0.md` / `SECURITY-REVIEW-v9.7.0.md` do not override it.

---

## Live HA audit (przed upgrade)

Obecna wersja na produkcji (stan przed upgrade do v9.10.8):

| Item | Live value |
|------|------------|
| Installed addon | `1.7.1-kamien5.5` |
| Predbat Core | `v9.7.10` |
| `switch.predbat_auto_update` | `off` |
| `min_soc_on_grid` | `11%` |
| `update.predbat_version` | sees upstream **`v9.10.8`** (lub nowsze) |

Ten PR vendoruje upstream tag **v9.10.8** do hardened fork. Nie mutuje live HA.

---

## CI (PR #6 head)

Sign-off is on the **current head of PR #6**. Exact SHA and Actions run URL: the PR description.

| Check | Required result on the signed SHA |
|-------|-----------------------------------|
| Unit tests | **success** |
| Docker build (amd64) | **success** |
| Docker build (aarch64) | **success** |

`.github/workflows/publish.yml` does **not** run on the PR. It runs only after merge to `main` (see procedure below).

---

## Why v9.10.8

Upstream `springfall2008/batpred` release (stan 2026-12-06): **v9.10.8** (2026-12-04), commit `3ab0b4419390d1d890530b943a14551ae0c093ea`.

v9.7.10 → v9.10.8: 186 commitów (v9.7.11, v9.8.0–v9.8.1, v9.9.0, v9.10.0–v9.10.8). Kluczowe zmiany:
- **Zależności**: usunięto `requests` (aiohttp), `pyjwt` (stdlib), leniwe ładowanie `ruamel.yaml`
- **v9.8.0**: battery rate grids (SoC × temperatura, uczenie krzywych) — **wyłączone** w tej instalacji (`battery_rate_grid_auto: False`)
- **v9.9.0**: PV calibration 28-day window + shrink factors
- **v9.10.0**: LoadML model v11 (retrain), Octopus API domain, Home Assistant restart resilience
- **v9.10.3**: `update.predbat_version` raportuje `auto_update` z switcha
- Szczegóły: `UPGRADE-v9.10.8.md`

Vendored set: **124 files** (+6 vs v9.7.10: `battery_curve.py`, `battery_rate_grid.py`, `car_cancel.py`, `http_sync.py`, `jwt_hs256.py`, `pv_calibration.py`). MANIFEST verified.

**Unchanged fork controls** (nie wzięte z upstream defaults):

- Self-update **OFF** (`launch.py` stubs + vendor `auto_update` default `False`)
- Min SoC **11%** (encja HA `number.min_soc_on_grid`, nie przepisywana)
- FC/PV (zewnętrzna automatyka HA): **wewnątrz** okna `Charging*` Force Charge **ON** mimo wysokiego PV; **poza** oknami `Charging*` wysokie PV **blokuje** Force Charge (falownik → `Self Use`)
- MCP OFF + source-IP middleware (`FORBIDDEN_ENABLED_OPTIONS = ("mcp_enable",)`, ingress `172.30.32.2`)
- **battery_rate_grid_auto: False** (nowe v9.8.0, wyłączone uczenie krzywych — planowanie z literałów `battery_rate_max` / `inverter_limit_charge` / `inverter_limit_discharge`)

---

## Blocker #1 — source pin (resolved: abandon local `build: true`)

Home Assistant Supervisor **cannot** prove a git SHA before a local `build: true`. The image field is `{image}:{addon version}` with `{arch}` substitution; a single `@sha256:` in `config.yaml` cannot cover both amd64 and aarch64.

**B4 closed (Piotr, 2026-11-13 17:00 CET, `t429s1509`)**: switching from Supervisor local build to the public image `ghcr.io/kamien5/predbat-addon/{arch}` is **accepted**.

**Chosen path** (works with Supervisor, no extra HA credentials, `hassio_api: false`):

1. CI `ci.yml` keeps **cache-only** multi-arch builds on every PR (prove Dockerfile).
2. `config.yaml` sets `image: ghcr.io/kamien5/predbat-addon/{arch}` — Supervisor **pulls**, it does not rebuild from git.
3. Merge PR #6 to **`main` first**. Supervisor reads `config.yaml` from the default branch.
4. `.github/workflows/publish.yml` on `main` pushes **immutable** version tags. `workflow_dispatch` requires `expected_sha` (40-char hex) and asserts `github.sha == expected_sha`. Tag `kamien5-v*` is the other trigger. GHCR login happens **before** the tag probe. The probe is **fail-closed**: only a clean missing-manifest response allows publish; auth/network/401/403/5xx/rate-limit abort.
5. Each image is labelled `org.opencontainers.image.revision=<merge commit SHA on main>`.
6. Before W51, verify those labels and digests **from the operator box against GHCR**. Do **not** commit a digest fill-in to `IMAGE-DIGESTS.md` before deploy (that would move HEAD after review). Optional post-deploy documentation only.

The GHCR package must be **public** (Supervisor has no registry login).

Local `build: true` is **not** used for this upgrade.

---

## Backup policy (Piotr, 31.10 — standing)

Before **any** mutation on live HA:

- **Only** a **full, unencrypted** Supervisor backup (`protected: false`).
- **No** password, **no** encryption key.
- Verify: backup info (`type=full`, `protected=false`, size > 0, `content.homeassistant=true`) before the addon update.
- Do not reuse an old backup as the pre-mutation copy.

---

## Fresh one-shot grants (do not reuse W32 / W33 / old W41)

Ledger is fail-closed. These hashes are **consumed or invalid** and must not be sent:

| Label | Status | canon_sha256 | Why consumed/invalid |
|-------|--------|--------------|----------------------|
| **W32** | consumed | `cfd9c6444d014ef59d8fe04ef6d5f2ff6465d8aa00ede59cf09c46337bc2b154` | `/store/reload` without `timeout` |
| **W33** | consumed | `a411a7ed3d39ae9782b4231d6ea555af1dc0d2b83f51ad35084884a7969d0a01` | addon update without `data` |
| old **W41** | invalid / do not issue | `20d0c320501867a3c844be5e3cbd567fa1b9f743e84840e50d4b103726978412` | payload `{"data":{"version":"1.7.1-kamien5.5"},...}` — Supervisor `SCHEMA_UPDATE` accepts only `backup` and `background`; HTTP 400 would burn a one-shot grant |
| **W40-PB5** | consumed (PR #5) | `32e0b905acda79ce0561a3c30334eacf3466aa02b605ab0cd93f4e509b256df4` | one-time grant, used in PR #5 deploy |
| **W41-PB5** | consumed (PR #5) | `c93f100b55152cf300a2dc4473fecea2a2cad32e38da6c37d3f7be84f79b7074` | one-time grant, used in PR #5 deploy |

Canonicalisation: `sha256(json.dumps(msg, sort_keys=True, ensure_ascii=True, separators=(",", ":")).encode("utf-8"))`.

**Active grants for PR #6** (hardcoded, Security-approved):

| Label | Purpose | canon_sha256 | Exact message |
|-------|---------|--------------|----------------|
| **P6-BKP** | Backup before update (name: `pre-predbat-9108-2026-12-06`, compressed, timeout 1800) | `78ccfd8ecfd4153ab7779fc1ca19def9b2bccbbc155869140e80b58c6877c3b1` | `{"data":{"compressed":true,"name":"pre-predbat-9108-2026-12-06"},"endpoint":"/backups/new/full","method":"post","timeout":1800,"type":"supervisor/api"}` |
| **W50** | Store reload (timeout 121) | `b9a5ce157cd04cbe08d0c32f031146464eb93a25805e01608700f393bfa44f57` | `{"endpoint":"/store/reload","method":"post","timeout":121,"type":"supervisor/api"}` |
| **W51** | Addon update; Supervisor schema `{backup, background}` only (timeout 1801) | `7428df00579bc5f5e2236fd67c8276100dbcb30c8a85f96fe2e4b8b8e7f28eee` | `{"data":{"backup":false},"endpoint":"/addons/fc83ef65_predbat/update","method":"post","timeout":1801,"type":"supervisor/api"}` |

P6-BKP / W50 / W51 require **new FAL entries** on the Mac helper (native approval). After use, entries appear in `falownik_once_used.log` and helper returns to baseline. Do not reset ledgers.

---

## Security + QA checklist (same current PR head SHA)

Both reviewers sign the **same** git SHA of this PR head (finalny SHA po wszystkich commitach, podany w PR description).

### Security

- [ ] `predbat/VENDOR.txt` is `v9.10.8` / `3ab0b4419390d1d890530b943a14551ae0c093ea` / 124 files
- [ ] `cd predbat/vendor && sha256sum --strict -c --quiet ../MANIFEST.sha256`
- [ ] `apps.yaml` has no `mcp_enable: true` and no `auto_update: true`; **ma** `battery_rate_grid_auto: False`
- [ ] `launch.py` still stubs download helpers; MCP fail-closed; ingress IP allowlist
- [ ] `config.yaml`: `image: ghcr.io/kamien5/predbat-addon/{arch}`, `hassio_api: false`, no `build: true`, version `1.7.1-kamien5.6`
- [ ] `build.yaml` base images still digest-pinned
- [ ] `publish.yml`: `expected_sha` required on `workflow_dispatch`; `github.sha == expected_sha`; ref == main; GHCR login **before** tag probe; tag probe fail-closed; permissions only `contents: read` + `packages: write` (no `id-token` / `attestations`)
- [ ] P6-BKP hash `78ccfd8e…`, W50 hash `b9a5ce15…`, W51 hash `7428df00…` match helper FAL entries (new grants for PR #6). W32 / W33 / old W41 / W40-PB5 / W41-PB5 consumed, not issued
- [ ] GHCR package public; version tag not overwritten
- [ ] No merge, no live HA, no Mac helper install from this PR alone (merge is a **later** human step after both TAK)
- [ ] Upstream issue #6353 (XSS in Web UI) NADAL OTWARTY — mitigacja: brak `ports:`, tylko ingress, zalecenie nie otwierać linków z obcych źródeł (patrz `UPGRADE-v9.10.8.md`)

### QA

- [ ] GitHub Actions on **this** SHA: Unit tests, Docker build (amd64), Docker build (aarch64) all **success**
- [ ] Local: `python3 -m unittest discover -s tests -v` — wszystkie testy zielone (pełny zestaw jak w CI)
- [ ] Addon version string `1.7.1-kamien5.6`
- [ ] After a future install (not now): Core reports v9.10.8; `switch.predbat_auto_update=off`; `min_soc_on_grid=11%`; `battery_rate_grid_auto: False` (logi + sensory); FC/PV: **inside** `Charging*` Force Charge stays on despite high PV; **outside** `Charging*` high PV blocks Force Charge (inverter → `Self Use`) — external HA
- [ ] Backup taken immediately before any mutation is full + unencrypted
- [ ] Checklist z `UPGRADE-v9.10.8.md` po upgrade (LoadML retrain, PV calibration, auto_update, discharge usługi)

---

## Upgrade procedure (after both TAK — humans only)

Supervisor reads `config.yaml` from default branch **`main`**. Do not publish GHCR or send P6-BKP/W50/W51 from the PR branch.

```
T−2:  Piotr or Marcin merge PR #6 into main
      (only after Security TAK and QA TAK on the same PR head SHA).

T−1:  Record the merge commit SHA on main.
      Optional git tag: kamien5-v6 (addon 1.7.1-kamien5.6, engine v9.10.8).
      
      **B3 tree check (mandatory before publish):**
      Tree(merge commit) == tree(SHA approved in review)
      Compute: git rev-parse <merge_sha>^{tree}
      Compare to tree hash of the PR head SHA approved in Security + QA review.
      If mismatch, STOP — do not publish. Report actual tree hash to Security.
      
      Backup stays only in HA /backup (never copied off HA), deleted after
      successful deploy + 24-48h observation. Name removed from
      UNENCRYPTED_FULL_BACKUP_NAMES after use.

T0:   On main, run .github/workflows/publish.yml
      — workflow_dispatch with expected_sha=<merge commit SHA>
        (github.sha must equal that SHA), or
      — push tag kamien5-v6 pointing at that merge commit.

T1:   From the operator box, inspect GHCR (not HAOS docker inspect):
        ghcr.io/kamien5/predbat-addon/amd64:1.7.1-kamien5.6
        ghcr.io/kamien5/predbat-addon/aarch64:1.7.1-kamien5.6
      Require org.opencontainers.image.revision == <merge SHA>
      and org.opencontainers.image.version == 1.7.1-kamien5.6.
      Record digests locally. Do not commit IMAGE-DIGESTS.md before deploy.

T2:   BEFORE P6-BKP — pre-deploy ledger check on the Mac (read-only grep):
        L=~/.devops-bot/falownik_once_used.log
        grep -E '78ccfd8e|b9a5ce15|7428df00' "$L"   # must print nothing (PR #6 grants still fresh)
        grep -E '32e0b905' "$L"                      # must match (W40-PB5 consumed)
        grep -E 'c93f100b' "$L"                      # must match (W41-PB5 consumed)
        falownik_once_used.log must contain 32e0b905 AND c93f100b
        AND must NOT contain 78ccfd8e OR b9a5ce15 OR 7428df00.
        If any check fails, STOP — do not send P6-BKP.
      
      P6-BKP backup grant (name: pre-predbat-9108-2026-12-06; compressed; timeout 1800)
      78ccfd8ecfd4153ab7779fc1ca19def9b2bccbbc155869140e80b58c6877c3b1
      
      After P6-BKP sent:
        GET /backups, check name=pre-predbat-9108-2026-12-06, protected=false, type=full.
        Verify backup has slug (not null) and status success.
        If backup has no slug or is not success, STOP — do not send W50/W51.

T3:   W50 store reload (timeout 121)
      b9a5ce157cd04cbe08d0c32f031146464eb93a25805e01608700f393bfa44f57

T4:   Pre-check W51 (hard STOP if it fails):
      GET /store/addons/fc83ef65_predbat
      (or GET /addons/fc83ef65_predbat/info)
      must show version_latest == "1.7.1-kamien5.6"
      AND GHCR image published from the SHA that passed B3 tree-check.
      If not, STOP — do not send W51.

T5:   W51 addon update (backup:false; Supervisor pulls GHCR; timeout 1801)
      7428df00579bc5f5e2236fd67c8276100dbcb30c8a85f96fe2e4b8b8e7f28eee

T6:   Post-update via Supervisor API and HA entities only
      (no HAOS debug SSH, no docker inspect on the appliance):
      GET /addons/fc83ef65_predbat/info
      GET /addons/fc83ef65_predbat/logs  (must show v9.10.8)
      HA: Core v9.10.8, switch.predbat_auto_update=off, min_soc_on_grid=11%

T7:   Verify Mac helper ledger:
      P6-BKP (78ccfd8e...), W50 (b9a5ce15...), W51 (7428df00...) in falownik_once_used.log
      Helper returns to baseline (no pending grants).

T8:   2–4h observation
```

Rollback: restore the **same** full unencrypted backup taken at T2 (P6-BKP).

---

## Out of scope (this iteration)

- 5 kW cap removal (external HA package)
- 14 kW / 23 A guardian (external HA)
- Merging PR #6 **now** (allowed only after both TAK, as T−2 above)
- Live HA or Mac helper changes from this agent

---

## References

- Upstream: [batpred v9.10.8](https://github.com/springfall2008/batpred/releases/tag/v9.10.8)
- Previous: `kamien5-v5` (addon `1.7.1-kamien5.5`, engine v9.7.10)
- After merge to `main`: record **merge commit SHA**; optional tag `kamien5-v6` for addon `1.7.1-kamien5.6`
- GHCR decision: Piotr 2026-11-13 17:00 CET, `t429s1509`

**Document status**: ACTIVE — single source of truth for this upgrade.  
**Updated**: 2026-12-06
