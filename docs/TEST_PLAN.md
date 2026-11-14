# Test plan

**What counts as a pass:** a voice note or fixture passes only if what would be written is right: intent, amounts and date offset (plus side, quantity and price for trades). The note and category are reported but do not count, except where a fixture sets `kind`, which counts.

## A. Speech-to-text evaluation (owner records, Claude Code scripts the run)
Record 20 voice notes in your normal speaking style, some while walking or with background noise, some fast. Send them to the bot while it has no webhook: `scripts/collect_audio.py` polls `getUpdates`, tells you what to say next, replies with what it heard, and saves them in order as `tests/audio/01.ogg` ... `20.ogg` (this folder is gitignored; do not commit audio). Send `/redo` to re-record the last one. That captures Telegram's real format, and works from a phone.

Expected results are in `tests/fixtures/voice_labels.jsonl`: `say`, `intent`, `amounts`, `date_offset_days`, optional `side`, `quantity`, `price`. These are scripted phrases with invented amounts. Keep real expenses out of this file.

What to say (suggested):

| # | Say | Expected |
|---|---|---|
| 1 | قهوة بخمسين جنيه | 50 |
| 2 | سندوتش فول بخمستاشر | 15 |
| 3 | دفعت ميتين وخمسين في البنزين | 250 |
| 4 | قبضت تلاتين ألف | income 30000 |
| 5 | اشتراك الجيم بتلتميت وعشرين | 320 |
| 6 | معايا دلوقتي تلات تلاف | balance_check 3000 |
| 7 | ألف ومية جنيه كتب | 1100 |
| 8 | شاي بخمسة جنيه ونص | 5.5 |
| 9 | قهوة بخمسين وسندوتش بخمستاشر | 50 and 15 |
| 10 | امبارح اشتريت بنزين بميتين | 200, offset -1 |
| 11 | لا غلط خمسة وسبعين | correct_last 75 |
| 12 | امسح اللي فات | undo |
| 13 | فاضل كام | remaining |
| 14 | تمن كيلو قهوة بتلتمية وخمسين | 350 |
| 15 | عصير بسبعة وعشرين جنيه | 27 |
| 16 | تمنتاشر جنيه مياه معدنية | 18 |
| 17 | ستمية جنيه شحن موبايل | 600 |
| 18 | اتنين قهوة بتمانين جنيه | 80 |
| 19 | اشتريت عشرة سهم من التجاري بميتين جنيه للسهم | trade buy 10 at 200 |
| 20 | الفين وميتين جنيه شحن عداد | 2200 |

Script `scripts/eval_stt.py` runs each file through transcription plus parsing and prints a table: transcript, parsed result, expected, pass/fail. These are scripted test phrases, not real expenses, so showing them is fine.

Thresholds (Gate G1): at least 18 of 20 pass. If 16 or 17, try another model, then re-run. Below 16, stop and report. `docs/DECISIONS.md` has the comparison of every model tried.

## B. Parser regression (text only, no audio)
`tests/fixtures/phrases.jsonl`, one JSON object per line: `intent`, `amounts` (list), optional `note_hint` (substrings expected in the note), `date_offset_days`, optional `low_confidence: true`, `kind`, `side`, `quantity`, `price`. `scripts/eval_parser.py` (also a `pytest -m live` test) runs them against the live model and reports accuracy per intent. Target at least 90% overall, and 100% on the injection and low-confidence cases (ids 22, 23, 33, 34, 48). Add every real-world failure you meet as a new fixture.

## C. Screenshot and email readers (Gate G1b)
1. The owner puts real samples in `tests/samples/raw/` (gitignored). Claude Code must not read this folder.
2. `scripts/mask_samples.py` writes copies to `tests/samples/masked/` (gitignored), with digits replaced by 9 and tickers by XXXX, for designing the schemas. Images are not masked by script: the owner blurs values or describes the layout.
3. `scripts/eval_readers.py` runs the readers on raw samples and prints pass or fail per field, never the values. Expected values live in `tests/samples/raw/labels.jsonl`.

Target: every amount exact in at least 90% of samples, and low confidence or `unknown` rather than a silent wrong value on the rest.

When it passes: set `THNDR_READER_ENABLED=1` and `VISION_DEPLOYMENT` in the app settings, then install `scripts/thndr_forward.gs` (runbook step 13).

## D. Unit tests (no network)
- Money: piaster conversion, rounding, formatting (`1,234`, `5.5`, whole numbers drop decimals).
- Budget: used and remaining for a month; only `kind` `free` counts; entries dated in the previous month do not count; negative remaining; per-month budget history.
- Month boundaries in Cairo: 23:30 UTC on the last day of a month is already the next day in Cairo in summer and in winter; `date_offset_days` across month starts; DST changeover days.
- Policy: threshold confirm, low confidence confirm, normalized confirmation words, number-replaces-amount, spoken correction applying to pending and not the last saved entry, several-item pending accepts only yes or no, new expense while pending, reminder line, expiry notice, cancel, date kept when confirming after midnight, no-amount template with no pending row, amount above the limit.
- Balance check: gap, surplus, match, flagged estimated entry, no split, named account versus total.
- Shared money: lending, repayment, borrowing, family money with a top-up, their part received in the same message, someone else paid, several steps in one message, undo removes the group, corrections keep other people's parts, and cash + owed to me − I owe = −my spending for every shape.
- Screenshots: within 20%, above 20%, no earlier value.
- Commands: `/budget`, `/undo` twice in a row, `/last`, `/export` BOM and column order, `/export` default month, `/web`.
- Alerts: 80% and 100% fire once per month and reset next month; both crossed at once; category limits.
- Planner: goal readiness, goal purchase does not touch the free number, path calculations, investments down 20%.
- Thndr: weighted average cost, partial sells, fees, repeated email ignored.
- Security: wrong secret header, wrong chat id, replayed message id, lower `update_id` after a gap still accepted, voice longer than the limit, daily limit reached, tokens absent from logs, forged email (each check), right password, wrong password, any characters in a password, lockout after five wrong tries and its end, no password set, bad `Origin` not counted toward lockout, missing cookie, forged cookie.
- Agent: audit written for every write, undo restores, budget and split rejected, step limit, cost cap stops the run but not logging, no raw email or screenshot in its context, the chat tool set (no entry writes) for `ask`, message limit.
- Chat: earlier messages sent with each new one, accounts and goals only as proposals until applied, no logging or editing tools, start over keeps notes, cap message after the cap, empty message refused.
- Backup: restore into empty Azurite matches the source.
- Traces: one tree per request with its audio, prompts, writes and reply; no secret anywhere in a trace; outsiders leave only when and why; page loads and cached translations are not saved; a failed save never costs the reply; agent tool calls show arguments, results and cost; the backup trace holds the size, not the backup.
- Trace search and flags: filters by text, source, status, flag and day, with bad values refused; `unknown` on a parse that gave up; `failed` on an error; `corrected` with before and after when an entry is edited or undone, or an agent run is undone; the owner's flag and note, and clearing them.
- Trace dashboards: nearest-rank percentiles; per-day counts by Cairo day; cost split by step with older traces as `other`; the stats endpoint and its refused ranges.
- Eval cases: saved from a voice trace with its audio, kept after the trace is deleted, bad answers refused, pulled into a private folder, and private results naming fields, never values.
- Bank SMS (`tests/test_sms.py`): pasted and forwarded debit saved with the merchant as note and source `sms`; Arabic with Eastern digits; OTP, promo and declined ignored; same amount within a day asks first; the same SMS twice saved once; owner-typed text never reaches the reader, and text the reader calls `not_bank`, or a failed (invalid) reader answer, goes to the parser; no SMS text in logs; `looks_like_sms` and `sms_date` rules.
- Import (`tests/test_import.py`): amounts (thousands separators both ways, parentheses, trailing minus, Eastern digits) and dates (dmy/mdy/ymd, times, month names, Excel serials; future, impossible and pre-2000 refused); CSV with BOM, semicolons, UTF-16, Arabic headers, title lines; a real .xlsx built with zipfile (shared strings, serial dates, type column); .xls and broken files refused; debit/credit and signed amounts; mapping indices checked, an invalid model mapping left to the owner; rows over the limit cut; duplicates flagged; import saves source and batch, no alerts, no split proposals, undo removes the batch; a retried import (same `import_id`, after a failure between batches or a lost response) completes without duplicates; duplicate checks query only the rows' days ±1 and saved SMS; every imported row checked again; SMS pile read in parts, stopping at the AI cap and the 500 limit; imports not counted toward the agent's entry trigger.
- Income mode (`tests/test_income.py`): mode switch and pool start; income queued for a split only in income mode (parser, form, Telegram webhook to the work queue and the queue job); split checks (over the income, negative, unknown goal, not an income, already split or waiting) and the remainder as unassigned; applying a split grows the pool and goal savings; pool math with spending before and after the start and across months; saved replies, «فاضل كام» and /month; runway and no runway; alerts once per split round; over the cap and no proposal tell the owner to split by hand; manual split prefill, checks and closing the waiting proposal; goals fill only from splits in a new month; a split stops counting (pool, goals, list) when its income is deleted, undone or re-amounted, and the income can be split again with the old split kept as `voided`; income keys are collected per request (a context variable), never across requests; a failing queued question or income does not stop the other incomes; the mode proposal; `MonthSummary` reporting the pool.
- Learning and memory (`tests/test_learning.py`): lesson and habit lines cleaned of control-like characters and capped; habits need two uses and skip agent rows; matching lessons come first, a lesson beats an old habit, at most 12 lines; an owner's web edit of note, category or kind records a lesson (repeats counted, shown and deleted in Settings), an amount edit does not, a spoken correction with a new note does, an agent edit never does, old lessons pruned; the parser and the SMS reader get the lines in their prompt as data; every agent run carries profile, notes and latest corrections, and the `Lessons` tool; a Telegram question goes through the queue into the shared chat; chat overflow folds older turns into the summary note once per overlap, a failed summary changes nothing, start over clears the marker; the chat's own step and time limits; a long backlog folded oldest first in bounded calls per turn, none skipped; lessons and habits cached per instance and refreshed by a lesson write or delete. In `tests/test_agent.py`: Telegram and capture-bar questions share the chat history, get the short-reply guide and only the read tools; the chat page keeps the chat tool set.
- Category tree (`tests/test_categories.py`): path cleaning (depth 4, 30 characters a part, separators), flat labels keep their key (including old flat labels over 30 characters or containing "/", with their limits and alerts), every parent node saved with the stored spelling reused, roll-up totals with old flat entries counted, a parent limit alerting from a grandchild, the parser getting the deepest paths, merging a subtree with undo, refusing a merge into its own subtree, the Categories tool, and the web tree, limits, edits and CSV.
- Backup v2, warmup & async enrichment (`tests/test_backup.py`, `tests/test_cold_start.py`, `tests/test_async_enrich.py`): gzipped `.json.gz` v2 round-trip and SHA-256 verification, empty-store guard on restore, warmup & `/api/health` readiness, deferred merchant store-type and receipt line enrichment.
- Receipts, merchants, prices & entry time (`tests/test_entry_time.py`, `tests/test_receipts.py`, `tests/test_receipt_editor.py`, `tests/test_merchants.py`, `tests/test_spoken_receipts.py`, `tests/test_top_items_merchants.py`): Cairo `time` (`HH:MM`) parsing/saving/validation, receipt OCR mismatch warning (`RECEIPT_MISMATCH`) and web receipt line-item editor, `merchants` matching and ambiguous choice prompt (`ASK_MERCHANT`), spoken `lines` estimation from `prices` (`SAVED_ESTIMATED` / `SAVED_MERCHANT_ESTIMATED`), top-items & top-merchants analytics endpoints.
- Web UX, home investments & pool setup (`tests/test_home_investments.py`, `tests/test_pool_setup_pace.py`, `tests/test_save_feedback.py`): separation of liquid vs investment valuations (`None` when unvalued), `pool_opening_pt` (`PUT /api/pool/start`), `pool_state = "empty"` setup, `max(30, elapsed)` pool pace chart, `"understood"` and `"question"` payloads on all 4 save routes.
- Telegram parity & SPEC check (`tests/test_telegram_parity.py`): end-to-end Telegram voice/text parity for merchants, estimated totals, `time`, ambiguous merchant resolution, and `SPEC.md` exact template/field parity.

## E. End-to-end checklist (after deploy)
1. `getWebhookInfo` shows the URL, `max_connections` 1 and no error.
2. Real voice note, correct reply, new row in Table Storage.
3. Same update replayed does not create a second row.
4. Message from another chat id: no reply, no row.
5. `/export` opens in Excel with correct Arabic.
6. Logs contain no transcripts or amounts.
7. Budget alert exists on `rg-falousi`, or its absence is documented.
8. Cold-start delay measured from a real voice note after 30 minutes idle.
9. The password signs in on the phone, and a wrong one is refused.
10. Browser voice note and screenshot upload work on the phone.
11. A real Thndr email arrives through Apps Script; a replay changes nothing.
12. Agent run shows in activity, and undo works.
