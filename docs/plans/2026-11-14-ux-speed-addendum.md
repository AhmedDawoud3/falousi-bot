# Addendum to docs/plans/2026-11-14-ux-speed.md (slices 16–21)

Found by a read-only review of commit b59d87d (the code before the plan run). Same rules as the main plan: CLAUDE.md wins, tests first, one commit per slice, deploy and verify after each slice, no questions to the owner. Do these after slices 1–15.

## Slice 16: Thndr value really reaches Home (extends slice 11)
Facts:
- `web/src/screens/InvestmentsScreen.jsx` hard-codes `account: "thndr"` for trades (~line 57) and valuations (~line 157). `add_valuation` in `webapi.py` defaults to `"thndr"`. If the owner's Thndr account was added in Settings, it got a different RowKey. Its valuations then land on a key that is not that account, so its value shows 0.
- `planner.invested_value` uses valuations only. With trades and no valuation, the value is 0.

Do:
- Investment accounts are chosen, never hard-coded. When there is exactly one investment account, use it silently. When there are several, the Investments screen shows an account picker. The API rejects an `account` that is not an existing account of type `investment`.
- Data repair: write a script that re-points valuations and trades whose `account` is not an existing account. When exactly one investment account exists, re-point to it. It must be idempotent, print counts only, and run against live after the deploy passes.
- Value fallback, in code (`planner`): latest valuation, else the cost of open holdings from trades (labelled "at cost" in the UI), else the account's transaction balance. The UI never shows 0 when trades exist.
- Tests: an owner-made Thndr account with a valuation shows on Home; trades with no valuation show the cost; a bad account is rejected; the repair script is idempotent.

## Slice 17: One budget mode at a time (extends slice 12)
Facts:
- In income mode, Settings still shows the monthly "Free spend" budget input (`SettingsScreen.jsx` ~261).
- Planner shows both "Monthly income split" (~641) and "Unsplit income" (~491).
- `dashboard` computes `on_track` with `self.core.budget(anchor)`, the monthly number, even in income mode. So "Target pace" is drawn from a number that is not the pool. This is part of why the owner didn't understand it.

Do:
- Settings: in income mode, hide the monthly budget input and show the pool start, plus the starting balance from slice 12.
- Planner: show only the split UI for the active mode. Income mode shows "Split each income". Monthly mode shows "Monthly split".
- `dashboard` and `home`: in income mode, pace and on-track use the pool (start date and budget), the same numbers as "Left to spend". One code path in `planner` serves both screens.
- Tests: income mode pace uses the pool budget; the monthly budget never appears in income mode responses.

## Slice 18: Edit everything about an entry, and undo delete
Facts:
- `EditEntrySheet` shows "Split with others" read-only (~line 498).
- `edit_entry` cannot change `shares`, `to_account` or `person`, and `kind` cannot become `transfer`, `to_person` or `from_person`.
- Delete is a soft delete (`core.delete_entry` sets `deleted`), but the web app offers no undo.

Do:
- `edit_entry` accepts `shares` (the same validation as `add_entry`, with `policy.corrected_fields` for money), `to_account` (for a transfer), `person`, and every kind. Validate at the boundary.
- The edit sheet makes shares editable (add, remove, change a person's part, "they paid"/"I paid") and shows `to_account` and `person` when the kind needs them.
- Delete shows a toast with "Undo" (5 s). Undo calls `POST /entries/{id}/restore`, which clears `deleted` on the whole `group_id`.
- Tests: editing shares updates `my_share` and the people balances; a transfer edit moves balances; restore brings back the whole group.

## Slice 19: Entries list you can scan
Do:
- Group by day, with a sticky day header showing the day's free total (computed by the API, not the UI). Inside a day, sort by time (slice 5).
- Each row shows the time, note, merchant, category chip (or a faint "Uncategorized" chip that opens categorize from slice 6), and amount. Receipt rows show "×N items".
- Remove the "logged on …" text once `time` exists (slice 5). Show it only in the edit sheet as "Saved at …".
- Tests: the API returns day totals that match the sum of the rows (pure planner function).

## Slice 20: Plain words everywhere (the same problem as "Free pool" and "Target pace")
Terms the owner would likely not understand, in both languages in `web/src/lib/i18n.jsx`:
- Planner: "Runway", "Income & runway paths", "Investments -20%", "Base case", "Paydays left", "Monthly burn", "Upfront cost", "After path".
- Investments: "Cost basis", "Unrealized P&L", "Realized P&L", "Holdings & cost basis".
- People: "Forgive (count as spend)" vs "Write off (no spend impact)", "Receivables / People".
- Charts: "Cumulative spend vs target pace", "Monthly cash-flow mix", the "basis" (mine/gross) toggle.
- Home: "Liquid accounts", "Agent insight".

Do:
- Rename each to plain words. Examples: "Runway" to "How long it lasts". "Cost basis" to "What you paid". "Unrealized P&L" to "Gain if you sold today". "Forgive" to "Let it go (counts as my spending)" and "Write off" to "Close it (not my spending)". "Mine/Gross" to "My share / Full amount".
- Add one (i) help to each, with the formula filled with the owner's numbers from the API, the same pattern as slice 12.
- Arabic: plain colloquial Egyptian, matching the style of the existing strings. Record the chosen words in docs/DECISIONS.md.
- No logic changes. The check is the web build, plus a test that every English key has an Arabic key.

## Slice 21: Make the app load fast on a phone (extends slices 1–3)
Facts:
- The web build is one JS file of about 966 KB, uncompressed (`web/dist/assets/index-*.js`, with recharts, motion and cmdk in it).
- The static handler in `webapi.py` (~1370) sends bytes with no `Content-Encoding`.
- The `dashboard` endpoint still reads every transaction and rebuilds net-worth history on every Charts load.
- Every request that writes saves its trace synchronously (blob upload plus a table upsert in `trace.Sink.save`) before the response returns.
- During the review, live requests to `/` took about 5 s several times (this may have been deploys in progress).

Do:
- Code-split with `React.lazy` and `Suspense` (native React, no new package): Charts, Planner, Investments, Traces, Import and Chat load on demand. Home and Entries stay in the main chunk.
- Compress: when the request has `Accept-Encoding: gzip`, gzip static text assets in the static handler (stdlib `gzip`), cached in memory per file, with `Vary: Accept-Encoding`.
- Dashboard cache: keep a per-instance cache of the `dashboard` response keyed by query and a data version. The data version is bumped on any write in the same instance. Reads from another instance stay correct, because it has its own cache and version. Add a `ponytail:` comment naming that limit.
- Trace save: measure it with the slice-1 Server-Timing header. If it adds more than 100 ms to a save, send the finished trace to the existing queue and save it there. Never drop it, and keep the same scrubbing rules.
- Re-measure the 5 s spikes once all deploys are finished. Record the result in docs/DECISIONS.md, with a recommendation only. No paid changes.
- Acceptance: main JS chunk under 350 KB raw; Home first load on a phone-width throttled browser (Fast 3G profile) under 3 s; Charts p50 at least 40% lower than baseline.

## Slice 22: Refunds reduce spending, never count as income
Owner decision (2026-11-14): a refund lowers spending; it is never income.
Facts:
- Kinds today are free, fixed, goal, income, transfer, to_person and from_person.
- The SMS reader (`readers.py` ~76) maps a refund to `direction: "income"`, so `core` saves it as income. In income mode it then shows as "unsplit income" and could be split into the pool.
- The voice/text parser has no refund intent.

Do:
- Add kind `refund` to `TRANSACTION_DEFAULTS` docs, the parser `Item.kind` Literal, `FORM_KINDS` and the web kinds list. Effects, in pure code in `policy`/`planner`:
  - account balance goes up;
  - free spending used in the refund's period goes down by its `my_share`, in its category;
  - never counted as income, never offered for a split, never in the pool's split-in.
- The SMS reader gets a closed boolean `refund` (schema output, validated). A refund SMS becomes kind `refund`. Update the reader prompt and the masked eval cases.
- Parser prompt: "رجّعت الجزمة وأخدت ٢٠٠", "refund 200 from Amazon" and "استرديت ٢٠٠" become kind `refund`. Update the parser eval cases.
- Matching: when a refund names a merchant (slice 8) or note that matches a free entry in the last 60 days, copy that entry's category and set `refund_of` = its RowKey. Otherwise the category stays empty and the enrich job fills it.
- UI: a refund row shows as a positive green amount with the label "Refund". Charts and top items/merchants subtract it.
- Backfill: none automatic. Old refunds stay as income. The bulk categorize screen (slice 6) is unchanged.
- Tests:
  - a refund lowers used and raises remaining in both monthly and income modes;
  - a refund never appears in unsplit income;
  - the account balance goes up;
  - a refund SMS becomes kind refund (reader mocked);
  - a refund copies the matched purchase's category.

## Slice 23: Capture never loses or duplicates an entry
Facts:
- `QuickCapture.jsx` makes a new `shortId()` on every submit. The server deduplicates by that id (`store.claim("web", id)` in `webapi.message`). A retry after a timeout, where the first request actually saved, therefore logs a second entry.
- A failed voice upload throws away the recording.
- A 401 redirects to /login and loses the typed text.

Do:
- Make one id per draft (text or recording). Reuse it on every retry, and make a new one only after a success or when the draft changes.
- When the server sees a repeated id, it returns the original reply and undo token, not an empty reply. Keep them in the `state` row written by the claim, for 10 minutes.
- On a failed voice upload, keep the recording in memory and show "Didn't send. Retry" with the same id. Never persist audio (rule 3): memory only, gone on reload.
- Keep the typed draft in `localStorage` (wrapped in try/catch). Restore it after login and clear it after a successful send. Text only, never audio or images.
- Tests: a repeated id returns the same reply and saves one row (API test). Frontend: the build passes.

## Slice 24: A bank-confirmed amount wins over the receipt lines (amends slice 7)
Owner decision (2026-11-14): when the entry's amount came from a bank SMS (`source == "sms"`, which includes a receipt attached to an SMS entry in `core._read_receipt`), the amount is fixed. Editing lines never changes it. The editor shows "Lines add up to X, the bank charged Y" as a warning. Every other receipt keeps "total follows lines".
- Do: `PATCH /entries/{id}/receipt` leaves `amount_pt` alone for SMS-sourced entries and returns `mismatch_pt`. The UI shows the bank amount as fixed in the receipt editor.
- Tests: an SMS entry's amount is unchanged after a line edit and the mismatch is returned; a non-SMS entry still follows its lines.

## Slice 25: Prices with weights and units (hardens slice 9)
- Store `unit_pt` per unit or per kilo. When a line's qty is not a whole number (for example 1.5), treat it as a weight. Store the price per kilo with `unit: "kg"`; otherwise `unit: "pcs"`. A line with no qty stores its line price as `unit: "each"`.
- When a lookup finds a price in a different unit from the spoken line (for example kg vs pcs), skip it and try the next lookup step.
- Tests: a weight line learns a per-kilo price; a unit mismatch is skipped.

Owner decision (2026-11-14): no instant regex path for typed text. Every typed message still goes to the AI. Slice 4 (save first) is the speed answer there.
