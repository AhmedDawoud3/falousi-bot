# SPEC: falousi-bot

## 1. Goal
Make logging a free expense take under 5 seconds: the owner sends a Telegram voice note like «قهوة بخمسين», and the bot replies right away with what it saved and how much of the month's free-to-spend number is left.

Why it exists: existing expense apps either demand too many fields (category, account, date) or cannot export data. The owner follows an "anti-budget": fixed items and savings are automated, and only ONE number is tracked, the free-to-spend amount. So the app records an amount plus a short note, nothing else.

### Non-goals (do not build)
Categories, multiple users, multiple accounts or currencies, charts, receipts or photos, bank sync, a web UI, recurring expenses, notifications other than the replies and alerts below.

## 2. How it feels (reference exchanges)
Bot replies are Egyptian Arabic. Amounts use Latin digits with thousands separators.

```
Owner (voice): «قهوة بخمسين»
Bot: تمام. 50 ج على «قهوة».
     فاضل 3,240 ج من 8,000 ج.

Owner (voice): «سندوتش بخمستاشر وميه بخمسة»
Bot: سجلت 2:
     • 15 ج: سندوتش
     • 5 ج: ميه
     فاضل 3,220 ج من 8,000 ج.

Owner (voice): «لا غلط، خمسة وسبعين»          (correction of the last entry)
Bot: عدّلت لـ 75 ج على «ميه». فاضل 3,150 ج.

Owner (voice): «ألفين وميتين شحن عداد»      (>= confirm threshold)
Bot: سمعت 2,200 ج على «شحن عداد». صح؟ قول «أيوه» أو ابعت المبلغ الصح.
Owner: أيوه
Bot: تمام. 2,200 ج على «شحن عداد». فاضل 950 ج من 8,000 ج.
```

## 3. Data model (Azure Table Storage)
Single user and low volume, so one partition is fine.

Table `expenses`: PartitionKey `e`. RowKey `{inverted_epoch_ms:013d}-{short_id}` where `inverted_epoch_ms = 10**13 - created_epoch_ms`, so newest rows sort first.
Properties: `id` (short id), `created_utc` (ISO), `date` (`YYYY-MM-DD`, Cairo local date after applying `date_offset_days`), `amount_pt` (integer piasters, 1 EGP = 100; never store floats), `note` (<= 80 chars), `raw_text` (transcript or typed text), `source` (`voice`|`text`), `update_id` (int), `deleted` (bool, soft delete).

Table `state`: PartitionKey `s`.
- RowKey `config`: `monthly_budget_pt`, `last_update_id`, `alerts_sent_month` (`YYYY-MM`), `alert80_sent` (bool), `alert100_sent` (bool).
- RowKey `pending`: JSON of an awaiting-confirmation entry (items, raw_text, source, date_offset_days) plus `expires_at` (10 minutes).
- RowKey `usage-YYYY-MM-DD`: `voice_count`, `voice_seconds`.

Month sums: query rows with `date >= first_of_month and date < first_of_next_month and deleted eq false`. "Last" means newest created, not newest `date`.

## 4. Parser contract
One chat-completion call with a JSON schema (structured output). The system prompt lives in `prompts/parse_system.md`.

```json
{
  "intent": "add | correct_last | undo | remaining | unknown",
  "items": [ { "amount": 50.0, "note": "قهوة" } ],
  "date_offset_days": 0,
  "confidence": "high | medium | low",
  "clarification": null
}
```
- `amount` is EGP, positive, up to 2 decimals. `date_offset_days` is an integer from -7 to 0 (0 today, -1 yesterday, -2 the day before). The model never computes calendar dates; code does.
- `items` is empty for `undo`, `remaining`, `unknown`, and when no amount was said.
- Validate with pydantic. Anything invalid becomes `unknown` and asks the owner to repeat.
- The prompt must teach Egyptian number words (see the dictionary in the prompt file). The fixtures in `tests/fixtures/phrases.jsonl` are the regression suite for it.

## 5. Policy (code, not model)
- `add` with confidence high or medium, every amount in (0, 100000], and every amount below `CONFIRM_AMOUNT_THRESHOLD`: save immediately and echo what was saved.
- `add` with confidence low, a missing amount, or any amount >= `CONFIRM_AMOUNT_THRESHOLD`: do not save. Store a `pending` row and ask. A confirmation word («أيوه», «ايوه», «اه», «صح», «تمام», «ok») saves it. A number replaces the amount and saves. «لا» or «لأ» cancels it. It expires after 10 minutes.
- Missing amount: ask the owner to repeat with an example.
- `correct_last`: change the amount (and the note if given) of the newest non-deleted expense. If none, reply that there is nothing to correct.
- `undo`: soft-delete the newest non-deleted expense.
- `remaining`: reply with the month summary.
- `unknown`: reply with the short help text.
- Voice notes longer than `MAX_VOICE_SECONDS` are rejected before any API call. More than `DAILY_VOICE_LIMIT` voice notes per day get a text-only reply. Both exist to cap Foundry cost.

## 6. Commands
`/start` and `/help` (short usage), `/month` (summary), `/last` (last 5 entries with numbers), `/undo`, `/budget <amount>` (set monthly free-to-spend, stored in `config`), `/export [all|YYYY-MM]` (CSV file).

CSV: UTF-8 **with BOM** (so Excel shows Arabic correctly), columns `id,date,time_cairo,amount_egp,note,raw_text,source`, dot decimals with 2 places, deleted rows excluded. The column order is a contract: the owner's separate dashboard will import `date,amount_egp,note` from it.

## 7. Bot messages (exact templates)
Money formatting: `1,234` (drop `.00` when the amount is a whole number).

- saved (one item): `تمام. {amount} ج على «{note}».\nفاضل {remaining} ج من {budget} ج.`
- saved (several): `سجلت {n}:\n• {amount} ج: {note}\n...\nفاضل {remaining} ج من {budget} ج.`
- ask to confirm: `سمعت {amount} ج على «{note}». صح؟ قول «أيوه» أو ابعت المبلغ الصح.`
- no amount: `مسمعتش المبلغ. قول تاني، مثلاً: «قهوة بخمسين».`
- corrected: `عدّلت لـ {amount} ج على «{note}». فاضل {remaining} ج.`
- undone: `مسحت: {amount} ج على «{note}».`
- nothing to undo/correct: `مفيش حاجة أمسحها.` / `مفيش حاجة أعدّلها.`
- /month: `الشهر ده: صرفت {used} ج من {budget} ج. فاضل {remaining} ج. ({count} عملية)`
- alert at 80%: `صرفت 80% من الرقم الحر وفاضل {days_left} يوم في الشهر.`
- alert at 100% or negative: `الرقم الحر خلص وبقى بالسالب {abs_remaining} ج. وقّف المصاريف الحرة لحد آخر الشهر.`
- budget set: `الرقم الحر الشهري بقى {budget} ج.`
- voice too long: `الرسالة الصوتية طويلة. خليها أقل من {n} ثانية.`
- daily limit: `وصلت الحد اليومي للرسايل الصوتية. اكتب المصروف.`
- transcription/parse failure: `حصلت مشكلة وأنا بسمع. جرّب تاني أو اكتب المبلغ.`

Alerts fire once per month per threshold (tracked in `config`) and are appended to the saved reply. The remaining number can go negative; show it.

## 8. Budget math
- Month = Cairo calendar month (`zoneinfo("Africa/Cairo")`). Egypt observes DST; never hardcode an offset.
- `used = sum(amount_pt)` of non-deleted rows whose `date` is in the current month. `remaining = budget - used`.
- Everything the owner free-spends counts, including sadaqah and food outside. Fixed and automated items are not logged here.
- `date_offset_days` is applied to the Cairo local date of receipt. An entry dated in a previous month counts toward that month, not the current one.

## 9. Configuration
Secrets come from Key Vault references in Azure and from `local.settings.json` locally (never committed). See `local.settings.json.example`.

`TELEGRAM_BOT_TOKEN`, `TELEGRAM_WEBHOOK_SECRET`, `ALLOWED_CHAT_ID`, `FOUNDRY_BASE_URL`, `FOUNDRY_API_KEY`, `TRANSCRIBE_DEPLOYMENT`, `PARSE_DEPLOYMENT`, `TABLES_CONNECTION` (local Azurite) or `TABLES_ACCOUNT_URL` (production, managed identity), `MONTHLY_FREE_BUDGET_DEFAULT` (8000), `CONFIRM_AMOUNT_THRESHOLD` (2000), `MAX_VOICE_SECONDS` (60), `DAILY_VOICE_LIMIT` (60), `TIMEZONE` (Africa/Cairo).

Foundry: the owner will supply the endpoint, key and deployment names. Check current Foundry documentation for the correct OpenAI-compatible base URL and whether an API version parameter is needed. Do not guess the endpoint format. If no transcription deployment exists, stop and report; the fallback is Azure AI Speech with `ar-EG`.

## 10. Errors and idempotency
- Telegram retries webhooks on non-2xx. Always return 200 once the secret and chat id are verified, even on internal errors (send the failure message to the owner instead).
- Ignore updates with `update_id <= config.last_update_id`; update it after processing. Single user and sequential processing make this enough; note the race in DECISIONS.md.
- Timeouts: Telegram file download 10 s, transcription 30 s, parsing 20 s. One retry with backoff on 429/5xx, none otherwise.
- Telegram voice notes are OGG/Opus. Test the real format early. If Foundry rejects it, convert in-process (PyAV, `pip install av`, bundles FFmpeg libraries) rather than depending on a system ffmpeg.
- Transcription: pass `language="ar"` and a short `prompt` with Egyptian vocabulary and number words (the same dictionary as the parser prompt) to improve accuracy. Compare with and without in Milestone 0.

## 11. Milestones and decision gates
**M0, spikes (do these first, no Azure):**
(a) Send a real Telegram voice note through download, transcription and parse in a throwaway script. (b) Run `tests/fixtures/phrases.jsonl` text-only through the parser. (c) The owner records the 20 voice notes in `docs/TEST_PLAN.md` and you run the STT evaluation.
**Gate G1:** stop and report. Proceed only if amounts are exactly right in >= 18 of 20 voice notes and >= 90% of fixtures. If not, present options (different model, Azure AI Speech `ar-EG`, post-correction step, typed input) with a recommendation. Do not build on a parser that fails the gate.

**M1, local core:** webhook handler with secret and chat-id checks, dedupe, adapter interface, add flow, Table Storage via Azurite, unit tests.
**M2, full behavior:** commands, correction, undo, confirmation policy, alerts, CSV export, usage limits.
**Gate G2:** show the owner a transcript of a local end-to-end session (mocked Foundry) before touching Azure.
**M3, Azure:** follow `docs/AZURE_RUNBOOK.md`, deploy, set the Telegram webhook, smoke-test with a real voice note.
**M4, hardening:** logging without PII, README with run/deploy/teardown, `docs/TEARDOWN.md`, final review against the acceptance criteria.

## 12. Acceptance criteria
1. A voice note «قهوة بخمسين» produces the saved reply with the correct remaining number in under 8 seconds on a warm function.
2. Requests without the correct secret header, or from another chat id, get an empty 200 and cause no side effects (tested).
3. No secrets, transcripts, amounts or notes in logs or in git history (checked by grep in CI step or a test).
4. `pytest` passes, including month-boundary tests (last day and first day of a month, DST changes in Cairo) and piaster math (no float drift).
5. `/export` returns a BOM-prefixed CSV that opens correctly in Excel with Arabic notes.
6. A budget alert on the Azure subscription exists and the monthly cost estimate is documented.
7. `docs/TEARDOWN.md` removes everything created (single resource group delete, to be run only by the owner).
