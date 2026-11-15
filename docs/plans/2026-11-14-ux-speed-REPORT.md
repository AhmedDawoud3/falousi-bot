# UX & Speed Delivery Report (Slices 1–25)

**Repository:** `D:\Project\falousi-bot`
**Scope:** Step 0 live backup + main plan [`2026-11-14-ux-speed.md`](2026-11-14-ux-speed.md) (Slice 15, then Slices 1–14) + addendum [`2026-11-14-ux-speed-addendum.md`](2026-11-14-ux-speed-addendum.md) (Slices 16–25)
**Head commit covered:** `bf9c8b8` (`main`, before this report commit)
**Live Function App:** `func-falousi-<suffix>` in `rg-falousi` (storage `stfalousi<suffix>`, App Insights `appi-falousi-<suffix>`)

---

## 1. Step 0 Live Backup (Before Any Deploy)

- **Script:** `scripts/backup_live.py` (`da46534`, `chore(scripts): one-shot live backup to private/`).
- **Backup file path:** `private/backups/live-20261114T174218Z.json` (gitignored; contents not opened or printed).
- **Recorded counts:** `76` rows total across live tables at capture time (`2026-11-14T17:42:18Z`).

---

## 2. Backup Root Cause, Fix & Verification Status

### Why the weekly backup had failed / never arrived
1. **Provisioning timing:** `func-falousi-<suffix>` was created on Friday `2026-11-13` after the `06:00` UTC cron (`0 0 6 * * 5`), so the weekly timer had not fired on the new app yet.
2. **Serialization crash:** `export.dump` raised `TypeError: Object of type TablesEntityDatetime is not JSON serializable` on Azurite/Table Storage timestamps and EDM properties (`EntityProperty`, `datetime`, `bytes`, `UUID`).
3. **Silent failure:** `weekly_backup` logged `log.error` and swallowed exceptions without notifying the owner in Telegram.
4. **Restore blockers & missing flow:** `Core.__init__` and `GET` routes seeded `accounts` and `state:config`, preventing empty-storage detection during restore; `/backup` and interactive Telegram/web restore did not exist.

### How it was fixed (Slice 15 — `3cb2d39`, `d86e019`)
- Implemented gzipped v2 backup envelopes in `falousi/export.py` handling `EntityProperty(Edm.Int64)`, `datetime`, `bytes`, and `UUID`, plus per-table SHA-256 verification and a non-secret allowlist for exported settings (`APP_VERSION` injected in `.github/workflows/deploy.yml`).
- Added on-demand `/backup` command and weekly Telegram document delivery + owner failure notification in `falousi/telegram.py` and `function_app.py`.
- Started `function_app` with `seed=False`, overlaid starter accounts until `state:config` exists so pre-config fixtures work cleanly, and ignored transient `pending-restore` / `msg-*` claim markers in `Core.is_empty_for_restore()` while keeping `export.is_empty()` strict.
- Wired restore verification and web backup/restore API/UI (`falousi/webapi.py`, `scripts/restore.py`, `SettingsScreen.jsx`, `HomeScreen.jsx`).
- **Owner live checks still required** (agent cannot invoke Telegram `/backup`): send `/backup` in Telegram, verify Friday `06:00` UTC cron delivery, and run a local Azurite restore drill using `private/backups/live-20261114T174218Z.json`.

---

## 3. Slice-by-Slice Summary (All 25 Slices)

Execution order followed the run specification: Step 0 -> Slice 15 -> Slices 1–14 -> Slices 16–25. Every slice followed tests-first on its own branch, fast-forward merged to `main`, deployed via GitHub Actions, and passed live verification (`/api/health` 200, `scripts/smoke_test.py`, and App Insights 15m exceptions check showing zero new app exceptions). Zero slices were left blocked or reverted on `main`.

| Slice | Name | Status | Commit Hash(es) | Tests Added / Updated | Deploy Result |
|---|---|---|---|---|---|
| Step 0 | Live safety backup script | `done` | `da46534` | Verified locally writing `private/backups/live-20261114T174218Z.json` (76 rows) | Pre-deploy safety snapshot |
| Slice 15 | Weekly backup that arrives, verifies and restores | `done` | `3cb2d39`, `d86e019` | `tests/test_backup.py`, `tests/test_export.py`, `tests/test_session.py`, `tests/test_web.py` | CI `43625031365` green; health 200 (`0.46s`); smoke pass; 0 app exceptions |
| Slice 1 | Measure speed (no behavior change) | `done` | `bfa5b0f` | `tests/test_web.py` | CI `43626920796` green; established local Azurite + App Insights baselines |
| Slice 2 | Fewer reads | `done` | `518f602` | `tests/test_web.py` | CI `43629028509` green; health 200 (`0.44s`); smoke pass; 0 app exceptions |
| Slice 3 | Cold start (lazy heavy imports) | `done` | `bc3cf63` | `tests/test_cold_start.py` | CI `43630228430` green; health 200 (`0.57s`); smoke pass; 0 app exceptions |
| Slice 4 | Save first, think later | `done` | `1daa50e` | `tests/test_async_enrich.py` | CI `43631487244` green (`1m33s` test + `1m35s` deploy); health 200 (`0.43s`); smoke pass; 0 app exceptions |
| Slice 5 | Entry time | `done` | `b3bc7cd` | `tests/test_entry_time.py`, `tests/fixtures/phrases.jsonl` | CI `43632784114` green (`1m46s` + `1m21s`); health 200 (`0.67s`); smoke pass; 0 app exceptions |
| Slice 6 | Categorize (auto, per entry, bulk) | `done` | `2ea7065` | `tests/test_auto_categorize.py` | CI `43634171256` green (`1m27s` + `1m42s`); health 200 (`0.50s`); smoke pass; 0 app exceptions |
| Slice 7 | Receipt editor | `done` | `d689836` | `tests/test_receipt_editor.py` | CI `43635579475` green (`1m42s` + `1m39s`); health 200 (`0.44s`); smoke pass; 0 app exceptions |
| Slice 8 | Merchants (memory and silent matching) | `done` | `76a3c91` | `tests/test_merchants.py`, `tests/test_backup.py` | Empty `merchants` table created in `stfalousi<suffix>`; CI `43637190010` green (`2m13s` + `2m4s`); health 200 (`0.49s`); smoke pass; 0 app exceptions |
| Slice 9 | Spoken purchases as receipts + price database | `done` | `0a192b5` | `tests/test_spoken_receipts.py`, `tests/test_backup.py`, `tests/fixtures/phrases.jsonl` | Empty `prices` table created in `stfalousi<suffix>`; CI `43638830808` green (`1m51s` + `1m25s`); health 200 (`0.46s`); smoke pass; 0 app exceptions; `scripts/backfill_prices.py` ran twice idempotently (`rows: 4`, `prices: 12`, `merchants: 3`) |
| Slice 10 | Top notes by item, by merchant, and drill-down | `done` | `a2a4830` | `tests/test_top_items_merchants.py` | CI `43639977377` green (`1m49s` + `1m42s`); health 200 (`0.50s`); smoke pass; 0 app exceptions |
| Slice 11 | Investments are not liquid | `done` | `8076b9c` | `tests/test_home_investments.py` | CI `43641023466` green (`1m32s` + `1m20s`); health 200 (`0.62s`); smoke pass; 0 app exceptions |
| Slice 12 | Pool when empty, plain names, readable pace chart | `done` | `1e2cc6a` | `tests/test_pool_setup_pace.py` | CI `43642056171` green (`2m07s` + `1m39s`); health 200 (`0.46s`); smoke pass (`0.38s` / `3.01s` / `4.39s`); 0 app exceptions |
| Slice 13 | Save feedback and a clearer quick capture | `done` | `b145d33` | `tests/test_save_feedback.py` | CI `43643599291` green (`1m37s` + `1m35s`); health 200 (`0.41s`); smoke pass (`0.75s` / `6.04s` / `6.35s`); 0 app exceptions |
| Slice 14 | Telegram parity, docs & pending `getFile` retry | `done` | `9ac884a`, `a67badf` | `tests/test_telegram_parity.py` | CI `43644582132` & `43646148331` green (`1m37s` + `1m29s`); health 200 (`0.52s`); smoke pass (`0.37s` / `3.01s` / `4.97s`); 0 app exceptions |
| Addendum | Copy addendum plan into repo | `done` | `6bd8f37` | `docs/plans/2026-11-14-ux-speed-addendum.md` | Tracked on `main` |
| Slice 16 | Dynamic investment account & open holdings cost fallback | `done` | `1b2340c` | `tests/test_home_investments.py` | CI `43647501192` green (`1m32s` + `1m45s`); health 200 (`0.52s`); smoke pass (`0.44s` / `2.53s` / `2.81s`); 0 app exceptions; `scripts/repair_investments.py` idempotent (`0` repointed) |
| Slice 17 | One budget mode at a time & unified pool pace | `done` | `a8ee084` | `tests/test_pool_setup_pace.py` | CI `43648677694` green (`1m34s` + `1m44s`); health 200 (`0.46s`); smoke pass (`0.40s` / `2.30s` / `4.27s`); 0 app exceptions |
| Slice 18 | Edit shares, transfers, person flows & delete undo | `done` | `417d162` | `tests/test_web.py` | CI `43649767886` green (`1m57s` + `1m34s`); health 200 (`0.46s`); smoke pass (`0.69s` / `5.39s` / `4.86s`); 0 app exceptions |
| Slice 19 | Scannable day-grouped ledger with sticky totals | `done` | `0d74a1f` | `tests/test_entry_time.py` | CI `43650724149` green (`1m16s` + `1m45s`); health 200 (`0.44s`); smoke pass (`0.61s` / `4.65s` / `4.49s`); 0 app exceptions |
| Slice 20 | Plain words & formula popovers across all screens | `done` | `85e631d` | `tests/test_plain_language.py` | CI `43652285226` green (`1m38s` + `1m41s`); health 200 (`0.43s`); smoke pass (`0.75s` / `5.08s` / `5.57s`); 0 app exceptions |
| Slice 21 | Code-split UI, gzip static assets, cached dashboard & trace offload | `done` | `de8594c`, `84cded9` | `tests/test_perf_slice21.py` | CI `43654304216` green (`1m38s` + `1m43s`); health 200 (`0.47s`); smoke pass (`0.43s` / `3.28s` / `4.20s`); 0 app exceptions |
| Slice 22 | Track refunds lowering spend & raising balance | `done` | `d8f0c1d` | `tests/test_refunds.py`, `tests/fixtures/phrases.jsonl` | CI `43656025517` green (`1m58s` + `1m42s`); health 200 (`0.453s`); 28 smoke pass (`0.59s` / `5.65s` / `4.15s`); 0 app exceptions |
| Slice 23 | Preserve capture idempotency, text draft & voice retry | `done` | `059fbfa` | `tests/test_capture_idempotency.py`, `tests/test_thndr.py`, `tests/test_web.py` | CI `43657191077` green (`1m54s` + `1m36s`); health 200 (`0.437s`); 28 smoke pass (`0.51s` / `5.07s` / `4.80s`); 0 app exceptions |
| Slice 24 | Keep SMS bank total fixed & warn on line mismatch | `done` | `f0c468c` | `tests/test_receipt_editor.py` | CI `43657815893` green (`1m27s` + `1m44s`); health 200 (`0.588s`); 28 smoke pass (`0.39s` / `2.22s` / `5.11s`); 0 app exceptions |
| Slice 25 | Track `kg`/`pcs`/`each` units & skip mismatched price lookups | `done` | `bf9c8b8` | `tests/test_price_units.py` | CI `43659231685` green (`2m0s` + `1m39s`); health 200 (`0.473s`); 28 smoke pass (`0.42s` / `2.33s` / `4.62s`); 0 app exceptions |

*Notes:* During Slices 5, 9, 10, and 20, App Insights 15m queries showed occasional worker-recycle / client-close `ConnectionAbortedException` events (`operation_Name` empty or non-app) with zero application exceptions. In Slice 14, CI run `43646148331` (`a67badf`) fixed a live `scripts/smoke_test.py` `KeyError` when Telegram `getFile` briefly returned HTTP 200 without `file_path` right after voice upload. In Slice 21, commit `84cded9` ordered `cd web && npm ci && npm run build` ahead of `pytest` in `.github/workflows/deploy.yml` so `tests/test_perf_slice21.py` verifies built static assets during CI.

---

## 4. Speed Before vs. After

### Local Benchmark (`func start` + Azurite, 120 rows across 90 days)
Measured using `scripts/measure.py` against an isolated detached worktree with a throwaway runtime `WEB_PASSWORD_HASH` env var (`local.settings.json` untouched). Baseline used 5 runs/endpoint at Slice 1 (`bfa5b0f`); final measurement used 10 runs/endpoint at Slice 25 (`bf9c8b8`):

| Metric | Before (Slice 1 `bfa5b0f`) | After (Slice 25 `bf9c8b8`) | Change |
|---|---:|---:|---|
| `GET /api/home` Wall p50 / p95 | `226.3 ms` / `235.9 ms` | `111.9 ms` / `180.6 ms` | **-50.6%** Wall p50 (and eliminated separate `planner` call on Home) |
| `GET /api/dashboard` Wall p50 / p95 | `115.6 ms` / `135.3 ms` | `5.5 ms` / `94.2 ms` | **-95.2%** Wall p50 (`0.1 ms` Srv p50, `0` cached / `4` cold reads) |
| `GET /api/planner` Wall p50 / p95 | `129.8 ms` / `148.2 ms` | `100.5 ms` / `122.4 ms` | **-22.6%** Wall p50 (`7 -> 6` reads) |
| `GET /api/entries` Wall p50 / p95 | `27.0 ms` / `27.4 ms` | `26.6 ms` / `34.5 ms` | Steady (`2` reads) |
| `python -X importtime -c "import function_app"` | `2,252 ms` (`1,253` module lines) | `~307.2 ms` (`316` module lines) | **-86.4%** cold import time; `/api/health` avoids heavy deps |
| Main JS chunk (`index-*.js`) & `GET /` | `1,001,028 B` raw (pre-Slice 21) | `351,866 B` raw; `GET /` `510 B` gzip (`1,044 B` decoded) | **-64.9%** main bundle raw bytes + lazy screen splits & `Vary: Accept-Encoding` |

### Live Production App Insights (`appi-falousi-<suffix>`, 24h windows)

| Operation | Slice 1 Baseline (`bfa5b0f`) | Slice 25 Final (`bf9c8b8`) |
|---|---|---|
| `web` `200` | mixed `web` `p50 65.0 ms` / `p95 2,143.5 ms` (`n=20`) | `n=44`: `p50 68.7 ms` / `p95 167.1 ms` / `max 177.1 ms` |
| `web` `401` (incl. cold-start probes) | included in `web` above | `n=8`: `p50 17.1 ms` / `p95 1,692.1 ms` |
| `health` `200` | `n=6`: `p50 8.2 ms` / `p95 1,497.3 ms` | `n=12`: `p50 102.1 ms` / `p95 266.9 ms` |
| `telegram_webhook` `200` | `n=7`: `p50 1,598.4 ms` / `p95 4,702.1 ms` | `n=28`: `p50 1,310.6 ms` / `p95 5,012.9 ms` |
| `answer_question` | `n=2`: `p50 772.5 ms` / `p95 9,153.0 ms` | `n=8`: `p50 1,410.5 ms` / `p95 24,701.4 ms` |

Warm live `web 200` p95 improved from `2,143.5 ms` to `167.1 ms` across the 24h window. Consumption-plan cold-start spikes (`~1.4–1.7 s` on first `401`, up to `~3.0 s` seen earlier in Slice 3) remain platform worker spin-up overhead.

---

## 5. Default Decisions Applied

1. **Arabic copy (Slice 12):** Kept colloquial Egyptian Arabic labels using proper logical UTF-8 order for RTL rendering: `"Left to spend"` -> `"فاضل تصرفه"`, `"Even-spend line"` -> `"خط الصرف بالتساوي"`, `"Starting balance"` -> `"الرصيد اللي بادئ بيه"`.
2. **No Azure SKU/scale changes or new paid resources:** Left `func-falousi-<suffix>` on its existing Consumption configuration (`alwaysReady http=1`); created only empty tables (`merchants` before Slice 8, `prices` before Slice 9) in existing storage account `stfalousi<suffix>`.
3. **Synchronous image reads:** Kept synchronous receipt/screenshot upload handling with `"reading"` UI feedback (`t.readingImage`), avoiding Blob upload plumbing for capture images.
4. **Zero new dependencies:** Used Python stdlib (`difflib`, `gzip`, `hashlib`, `json`, `decimal`) and built-in Vite code-splitting (`React.lazy`); added no pip or npm packages.
5. **App settings & secrets untouched:** Did not run `scripts/configure_app.py`, read or edit `local.settings.json`, or alter secrets; added only non-secret `APP_VERSION: ${{ github.sha }}` in `.github/workflows/deploy.yml`.
6. **Paid live model evals skipped:** Did not run `pytest -m live` (`tests/test_live.py`, 5 deselected cases) or `scripts/eval_*.py` (`eval_parser.py`, `eval_readers.py`, `eval_stt.py`).
7. **Money math strictly in code:** Model calls never compute totals or learn unconfirmed estimated prices (`unit`/`unit_pt` estimates are excluded from `prices` storage; bank-confirmed SMS receipts keep the bank charge fixed in `policy` / `WebApi.patch_receipt`).
8. **Capture & ledger resilience defaults (Slices 16–25):**
   - Dynamic investment resolution (`Core.investment_accounts`) instead of hardcoded `"thndr"`; cost-basis fallback labeled `"at cost"` / `"بالتكلفة"`.
   - Captured `web` capture deduplication cache in `state: msg-web-{id}` (10-minute TTL, trimmed if `> 48 KB`), `localStorage` text-only draft (`falousi.captureDraft`), and memory-only voice retry.
   - Unit-keyed prices (`<item_key>|<merchant_key>|<unit>` for `kg`/`pcs`/`each`), treating fractional `qty` as `kg`, integer `qty` as `pcs`, missing `qty` as `each`, and keeping legacy untyped rows compatible with `each`/`pcs` only.

---

## 6. Owner's To-Do List

1. **Verify live Telegram backup & restore:**
   - Send `/backup` in your Telegram chat and confirm you receive the verified gzipped v2 backup file.
   - After Friday `06:00` UTC, confirm the automated `weekly_backup` arrives as well.
   - Optionally run a local Azurite restore drill with `scripts/restore.py` using `private/backups/live-20261114T174218Z.json`.
2. **Optional paid live evals (skipped to avoid AI spend):**
   - Run `.venv\Scripts\python.exe -m pytest -m live` (`5` tests in `tests/test_live.py`).
   - Optionally run `scripts/eval_parser.py`, `scripts/eval_readers.py`, and `scripts/eval_stt.py` after verifying prompts/fixtures.
3. **Optional cold-start evaluation:**
   - Warm `web 200` p95 is `167.1 ms`, while rare cold-start probes (`web 401`) still show `~1.4–1.7 s` worker spin-up. Keep the current plan unless cold starts noticeably affect daily phone usage (per policy, no SKU/Always Ready changes were applied).
4. **Spot-check new phone UX on live site:**
   - Reload twice in browser if the PWA caches an older service worker bundle, then verify `/refund` entries, SMS receipt mismatch warning (`Lines add up to X, the bank charged Y`), and voice retry on simulated offline/timeout.
