# SPEC: falousi-bot

## 1. Goal
Answer two questions with almost no effort: "how much can I still spend freely this month?" and "when can I buy this without guilt?"

Logging must take under 5 seconds: the owner sends a voice note like «قهوة بخمسين», by Telegram or in the web app, and gets the saved item and the remaining free-to-spend number back right away. Everything richer (categories, dashboards, plans, coaching) is derived without asking the owner for extra fields.

The web app is the main product. Telegram is one port into the same core.

### Non-goals (do not build)
Open public sign-ups without an invitation, currencies other than EGP, bank sync, stock picks or trade timing, market price feeds, storing audio or images for non-admin users, an agent with internet access.

## 2. How it feels (reference exchanges)
Telegram replies are Egyptian Arabic. Amounts use Latin digits with thousands separators.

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
Owner (voice): «قهوة بخمسين»                 (new expense while waiting)
Bot: تمام. 50 ج على «قهوة».
     فاضل 3,100 ج من 8,000 ج.
     لسه مستني تأكيد 2,200 ج على «شحن عداد».
Owner: أيوه
Bot: تمام. 2,200 ج على «شحن عداد». فاضل 900 ج من 8,000 ج.

Owner (voice): «معايا دلوقتي تلات تلاف»      (balance check)
Bot: المفروض معاك 3,500 ج، وإنت قلت 3,000 ج. يعني 500 ج مش متسجلين. أسجلهم؟ قول «أيوه» أو «لأ».
     ممكن يكون: مصاريف أكل وقهوة.
Owner: أيوه
Bot: تمام. 500 ج «مش متسجل». فاضل 400 ج من 8,000 ج.
```

## 3. Data model (Azure Table Storage)
Single user and low volume. Small tables, one partition each, aggregation in Python.

`RowKey` for time-ordered tables: `{inverted_epoch_ms:013d}-{short_id}` where `inverted_epoch_ms = 10**13 - created_epoch_ms`, so newest rows sort first. Items from one message use `created_epoch_ms + index`, so "last" is the last item said.

`receipt` JSON v2 stores editable receipt headers (`v`, `merchant`, `store_type`, `time`, `payment`, `source`, `mismatch`), per-line items (`id`, `name`, `original`, `item_key`, `qty`, `unit`, `unit_pt`, computed `pt`, `category`, `category_id`, `category_source`, `price_source`), extras (`vat_pt`, `service_pt`, `delivery_pt`, `discount_pt`), computed `total_pt`, and `stated_total_pt`. Spoken purchases or manual splits with a merchant or itemized lines save as v2 receipts (`source`: `"text"`/`"voice"`/`"manual"`, allowing partial splits when `total_pt < stated_total_pt` so the remainder flows to the entry's fallback category, and `estimated=true` when the total was inferred from unit prices without an explicit stated total).

| Table | Key | Properties |
|---|---|---|
| `transactions` (PK `t`) | time-ordered | `id`, `created_utc`, `date` (Cairo `YYYY-MM-DD`), `time` (Cairo `HH:MM`, `""` on older rows), `amount_pt` (integer piasters, never floats), `kind`, `category`, `category_id` (`cat_<8hex>`), `category_source` (`"owner"`, `"ai"`, `"rule"`, `""`), `category_confidence` (float), `category_reason`, `category_rule_id`, `category_needs_review` (bool), `category_ai_original_id`, `merchant` (canonical merchant display name), `merchant_key` (`policy.merchant_key`), `note` (<= 80 chars), `raw_text`, `source` (`voice`, `text`, `form`, `screenshot`, `email`, `agent`, `reconcile`, `sms`, `import`), `import_id` (batch of an import; see section 12), `channel` (`telegram`, `web`, `system`), `account`, `to_account` (transfers), `goal_id`, `refund_of` (optional matched `free` transaction `RowKey` within 60 days for `refund` rows), `estimated` (bool), `guess` (AI suggestion for estimated entries), `message_id`, `agent_run_id`, `deleted` (soft delete) |
| `merchants` (PK `m`) | `merchant_key` | `name` (canonical), `aliases` (JSON list of normalized keys heard), `store_type`, `category` (most common), `category_counts` (JSON), `count`, `last_date`, `seen_ids` |
| `prices` (PK `px`) | `item_key\|merchant_key\|unit` | `item`, `item_key`, `unit` (`kg`/`pcs`/`each`), `merchant`, `merchant_key` (`_` when unknown), `unit_pt`, `median_pt`, `count`, `last_date`, `source` (`printed`/`owner`), `history` (JSON map of up to 30 real samples) |
| `people` (PK `pe`) | normalized name | `name`. Balances are never stored; code sums them from `shares`. |
| `accounts` (PK `a`) | slug | `name`, `type` (`cash`, `bank`, `wallet`, `investment`), `is_default`, `opening_balance_pt`, `opened_date`, `archived` |
| `trades` (PK `tr`) | time-ordered | `ticker`, `side` (`buy`, `sell`), `quantity`, `price_pt`, `fees_pt`, `trade_date`, `source`, `source_ref`, `deleted` |
| `valuations` (PK `v`) | time-ordered | `account`, `ticker` (optional), `quantity` (optional), `value_pt`, `as_of`, `source` |
| `goals` (PK `g`) | id | `name`, `price_pt`, `priority`, `status` (`active`, `bought`, `dropped`), `bought_txn_id` |
| `plans` (PK `pl`) | `YYYY-MM` | `free_pt`, `goal_allocations` (JSON of goal id to piasters), `invest_pt`, `safety_pt`, `income_pt` |
| `paths` (PK `p`) | id | `name`, `income_end_date` (optional), `monthly_cost_pt`, `upfront_cost_pt`, `months`, `notes` |
| `categories` (PK `c`) | `cat_<8hex>` (or legacy normalized label) | `parent_id`, `name_en`, `name_ar`, `canonical`, `canonical_en`, `parent`, `name`, `pinned` (bool), `description`, `limit_pt` (optional) |
| `catrules` (PK `cr`) | `rule_<id>` | `name`, `match_type` (`merchant`/`keyword`/`merchant_amount`/`regex`), `pattern`, `scope` (`exact`/`subtree`), `target_category_id`, `priority`, `min_amount_pt`, `max_amount_pt`, `kind_filter`, `enabled` (bool), `hits` |
| `agent_runs` (PK `r`) | time-ordered | `trigger`, `status`, `steps`, `usd`, `summary` |
| `audit` (PK `au`) | time-ordered | `run_id`, `table`, `row`, `action`, `before`, `after`, `undone` |
| `proposals` (PK `pr`) | time-ordered | `run_id`, `type`, `payload`, `reason`, `status` (`open`, `approved`, `rejected`) |
| `agent_notes` (PK `n`) | id | `text`, `updated_utc` |
| `allocations` (PK `al`) | income entry's `RowKey` | applied split of one income (income mode): `income_id`, `income_pt`, `income_date`, `date` (applied, Cairo), `free_pt`, `fixed_pt`, `invest_pt`, `safety_pt`, `goals` (JSON of goal id to piasters), `unassigned_pt`, `source` (`ai`, `manual`), `created_utc`, `voided` (JSON of the split it replaced, when the income changed after an earlier split) |
| `state` (PK `s`) | see below | |

`state` rows:
- `config`: `budget_mode` (`monthly` default, or `income`), `pool_start` (Cairo date income mode began), `pool_opening_pt` (one-off starting balance on the pool), `pool_base_pt`, `pool_alert80`, `pool_alert100` (income-mode alert round), `monthly_budget_pt`, `monthly_income_pt`, `alerts_sent_month` (`YYYY-MM`), `alert80_sent`, `alert100_sent`, `limit_alerts` (JSON), `profile` (owner-written text), `agent_settings` (JSON).
- `pending`: awaiting-confirmation entry (items, raw_text, source, computed `date`, kind) plus `expires_at` (10 minutes).
- `msg-{channel}-{id}`: claim row for dedupe (section 14).
- `login-{token_hash}`: one-time login token with expiry.
- `usage-YYYY-MM-DD`: `voice_count`, `voice_seconds`.
- `ai-usage-YYYY-MM`: `usd`, token counts by deployment.

Account balance = `opening_balance_pt` + income − spending ± transfers ± money moved with people, for non-deleted rows.

**Shared money.** Each transaction also has `my_share_pt`, `shares` (JSON list of `{person, pt}`) and `group_id`:
- `amount_pt` is cash that moved. `my_share_pt` is what it really cost the owner, and it is what counts against the free number. A row with no `my_share_pt` is all the owner's.
- In `shares`, positive `pt` means that person owes the owner more; negative means the owner owes or holds more for them. A person's balance is the sum.
- `kind` also has `to_person` (cash out) and `from_person` (cash in), which never count as spending or income.
- When someone else paid, `amount_pt` is 0, `my_share_pt` is the owner's part, and the share is negative.
- A forgiven loan or kept money becomes a settling row with `amount_pt` 0.
- Rows from one message that involves people share a `group_id`, so undo removes them together.

## 4. Closed parsers
All three are single model calls with a JSON schema, no tools, validated with pydantic. Anything invalid becomes `unknown`.

### Voice and text parser
System prompt: `prompts/parse_system.md`. The prompt receives the current category labels, active goal names and account names as data.

```json
{
  "intent": "add | income | transfer | person | balance_check | trade | correct_last | undo | remaining | ask | unknown",
  "items": [ { "amount": 50.0, "note": "قهوة", "kind": "free", "category": "قهوة", "goal": null, "person": null, "paid_by": null, "others": [], "merchant": null, "lines": [] } ],
  "account": null,
  "to_account": null,
  "trade": null,
  "time": null,
  "date_offset_days": 0,
  "confidence": "high | medium | low"
}
```
- `amount` is EGP, positive, up to 2 decimals, or `null` when `lines` supplies item quantities/names so code estimates from `prices`. `date_offset_days` is an integer from -7 to 0, and `time` is optional `HH:MM` (Cairo 24-hour time) when spoken or written explicitly. The model never computes calendar dates or totals; code does.
- `merchant` names a store or vendor when mentioned; code matches or resolves ambiguous entries against `merchants` (reusing aliases and store type). `lines` holds spoken or receipt items (`{name, qty, amount}`) so code computes or looks up unit prices in `prices`.
- `kind` is closed: `free`, `fixed`, `goal`, `refund`, `income`, `transfer`. `free` counts positively against the free-to-spend number and `refund` subtracts from it while raising the account balance without counting as income; refunds match non-deleted `free` rows from the same merchant or note in the last 60 days to record `refund_of` and copy their category. `fixed` needs a named rent, bill or subscription; anything else, including top-ups such as «شحن عداد», is `free`. `category` is a free-form label invented by the model, which should reuse an existing label when one fits.
- `trade` is `{side, ticker, quantity, price}` for spoken trades.
- `others` lists other people's parts of a purchase as `{person, amount, paid}`. `amount` on the item stays the whole price. `paid` is true when their part already came from them; code then logs any part not yet received as a `from_person` row. The owner's share is never in the schema: code computes it.
- `paid_by` names someone who paid when the owner handed over nothing; the item's `amount` is then only the owner's part.
- `person` names who the money moved with on `to_person` and `from_person` items. One message can hold several steps, in order.
- `items` is empty for `undo`, `remaining`, `ask`, `unknown`, `trade`, and when no amount was said.
- A message that is only a number is `add`, with one item, an empty note and `low` confidence, because it is usually the answer to "صح؟".
- The prompt must teach Egyptian number words and the difference between a quantity and an amount («تمن كيلو», «ربع كيلو»). `tests/fixtures/phrases.jsonl` is the regression suite.

### Two-step categorizer and tree tidy
- **Deterministic overrides first:** For automatic categorization (`Core.enrich_entry`, `POST /api/entries/categorize`), `Core.suggest_category` checks only explicit owner-set merchant rules (`policy.resolve_explicit_merchant_rule`: `rule_mode == "fixed"` or a matching `amount_rule`, never passive `auto` merchant rows) and exact owner lessons matching the normalized note and kind (`lessons`). Habit and past-note shortcuts are not used as hard overrides.
- **Step 1 (blind proposal) -> Step 2 (tree fit):** `categorize_entry` (and `categorize_receipt_lines` for uncategorized receipt lines) names the best Arabic category path without seeing the owner's category tree, receiving only word-matching owner examples plus entry/line context. `fit_category` then takes the proposed label and the stored category tree with usage counts `[(path, entries)]` and returns an existing path, a new child under a fitting parent, or a clean new top-level path; code validates and normalizes the output (`Core._fit_and_clean_category`). Receipt line enrichment deduplicates Step 2 per unique proposed label and persists new paths even when the category tree starts empty.
- **Entry points:** `ParseResult` still carries parse-time `category` for chat/voice saves. The two-step engine runs for uncategorized enrichment (`Core.enrich_entry`), bulk uncategorized month runs (`POST /api/entries/categorize`), and explicit on-demand re-categorization (`POST /api/entries/:id/categorize` and bulk AI `POST /api/entries/bulk` with `action: "categorize"` and `"category"` omitted). Explicit on-demand requests pass `force_ai=True` to bypass merchant/lesson shortcuts and stale examples so the two-step model always runs fresh (still honoring `AI_MONTHLY_CAP_USD`).
- **AI tree tidy:** `POST /api/categories/tidy` (`tidy_categories` / `Core.tidy_proposals`) runs one closed model call over the category tree and entry counts, returning validated preview-only move/merge/rename proposals (`{from, to, reason}`) without modifying storage until the owner applies an item.

### Screenshot reader
Input: one image, from Telegram or web. Output: `doc_type` (`holdings`, `balance`, `receipt`, `trade`, `unknown`), `confidence`, a stated `balance` total, and per holding: `ticker`, `asset_class`, `value`, signed `profit_loss` and `profit_loss_percent`, `quantity`, `average_cost`, `purchase_value`, `last_price`. Abbreviated figures such as «4.25k» and cut-off rows are skipped. The schema was fixed at Gate G1b against real Thndr screens.

### Thndr email reader
Input: one email body and attachments, after the checks in section 10. Output: trades and statement balances as typed fields, and `confidence`. The exact schema, and how attachments are read, is fixed at Gate G1b.

### Bank SMS & iOS Shortcut pipeline
Input: SMS or app notification via `POST /api/inbound/sms` (authenticated by `X-Sms-Secret` matching `INBOUND_SMS_SECRET`; mismatches return empty `200` and log an outsider trace). A `$0` pre-filter (`policy.looks_like_money_sms`) rejects non-money texts, OTPs, and declined alerts with zero AI calls and calls `trace.drop()` so non-money SMS leaves zero trace or storage rows; AI `not_money` classifications also call `trace.drop()`.
- `SmsResult` extends `kind`, `direction`, `refund`, `amount`, `merchant`, `account`, `to_account`, `category`, `day/month/year`, `balance`, `confidence` with `currency`, `payee`, `time`, `reference`, `card_last4`, and `kind_hint`. Non-EGP alerts create persistent `sms_confirm` proposals in Inbox.
- **Merchant & payee memory (`merchants`):** `policy.merchant_key` strips payment processor prefixes (`FAWRY*`, `PAYMOB*`, `GEIDEA*`, `MPGS*`, `INSTAPAY*`, `POS `); optional `match_merchant_alias` links transliterated/Latin descriptors to existing Arabic merchants and stores aliases for subsequent `$0` deterministic hits. Merchants support `rule_mode` (`auto`, `fixed`, `variable`, `mixed`) and price-keyed `amount_rules` (±2 EGP tolerance) configurable via `GET/PATCH /api/merchants*` or directly on entry save (`mixed` keeps only the fallback category + default kind for unallocated remainder without overriding notes or itemized lines).
- **Bidirectional matching & reimbursements:** Entries and inbound bank SMS match across both arrival orders within ±48h and `max(10 EGP, 10%)`; high-confidence pairs auto-merge onto one row keeping exact bank decimals, user notes/category/items, and 1-tap Audit undo, while uncertain pairs create `sms_match` Inbox proposals. Outbound expenses (`free`/`fixed`) paired with inbound transfers within ±72h and ±2 EGP suppress Income Mode auto-splits and create `sms_reimburse` proposals (plus manual `GET/POST /api/entries/:id/reimburse`) linking both rows to net 0 cost and 0 person balance.
- **Bank snapshot & notifications:** Parsed bank balances persist only in `state/bank_snapshot` (never altering account balances), surfacing a read-only estimated-cash vs bank footnote in Home; single-account ATM cash withdrawals update the snapshot (`balance_only`) with no spend logged. `sms_notify` (`all` | `confirm` | `off`) in Settings controls Telegram pushes and inline `prop_yes`/`prop_no` proposal buttons.

## 5. Policy (code, not model)
All amount limits apply to spending items; a spending amount above 100,000 is `unknown`.

- `add` with confidence high or medium and every amount below `CONFIRM_AMOUNT_THRESHOLD`: save immediately and echo what was saved.
- `add` with confidence low or any amount >= `CONFIRM_AMOUNT_THRESHOLD`: do not save. Store `pending` and ask. The whole message waits, including any smaller items in it.
- Missing amount: no pending row. Reply with the no-amount template; the owner says it again in full.
- Form entries in the web app are typed, so they save without confirmation.
- `income`, `transfer`: same confidence and threshold rules as `add`.
- `trade` by voice or text: always ask to confirm, because spoken trades are the least reliable input.
- Anything involving another person (`to_person`, `from_person`, `others`, `paid_by`): always ask to confirm with the full breakdown, because names and splits are easy to mishear. Other people's parts cannot exceed the price; if they do, nothing waits and the bot asks to say it again.
- When the transcript contains digits, every parsed amount must match one of them, allowing for a following «ونص» or «وربع». A mismatch drops confidence to `low`, so the owner confirms it.

Confirmation flow, while a `pending` row exists:
- Normalize the message (strip punctuation and diacritics, unify alef and final ha/ta marbuta forms) and compare it to the word lists before any model call. Confirm: «أيوه», «ايوه», «اه», «صح», «تمام», «ok». Cancel: «لا», «لأ».
- A message that parses to one amount with no note as `add`, or to one amount as `correct_last`, replaces the pending amount (and the note, if a correction gives one) and saves. It never edits the last saved entry. This works only when pending has one spending, income or transfer item; otherwise the bot asks its question again.
- Anything else is handled normally and independently. The pending entry keeps waiting until confirmed, cancelled or expired, and the reply adds a reminder line.
- One entry waits at a time. A new message that itself needs confirmation replaces the waiting one, and the reply says which one was cancelled.
- After `expires_at`, the next reply starts with a line saying it was not saved.
- The entry's `date` is computed when first received and stored, so confirming after midnight does not move it.

Other intents:
- `correct_last`: needs exactly one item with an amount. Changes the amount (and the note if given) of the newest non-deleted transaction; low confidence asks to repeat. If none exists, reply that there is nothing to correct. Correcting a date or only a note goes through undo and re-add, or the web table.
- `undo`: soft-delete the newest non-deleted transaction, and every row sharing its `group_id`.
- `remaining`: reply with the month summary.
- `ask`: answered by the agent's read-only tool set (section 11).
- `unknown`, and unsupported message types: reply with the short help text.
- Voice notes longer than `MAX_VOICE_SECONDS` are rejected before any API call. More than `DAILY_VOICE_LIMIT` voice notes per day get a text-only reply.

Balance check (`balance_check`):
- Code computes `expected` from accounts: the named account if one was said, otherwise the sum of non-investment accounts. `gap = expected - stated`.
- Gap zero: reply that it matches.
- Gap positive: ask to confirm, then save one transaction: `kind` `free`, `source` `reconcile`, `estimated` true, dated today, note «مش متسجل». The model may fill `guess` (likely spending, shown as a suggestion only). It is never split across days or categories.
- Gap negative: ask to confirm, then save an estimated `income` entry for the surplus.

Screenshots:
- Save directly if every value is within 20% of the last known value for that item.
- Ask to confirm when a value moves more than 20% or has no earlier value.
- Ask to confirm when the numbers on the screen disagree: gain against percent, quantity times price against value, value minus gain against purchase value, quantity times average cost against purchase value. This catches a misread digit or sign.
- A partial screen updates only what it shows. A stated total and its holdings are never added together.

## 6. Commands
`/start` and `/help` (short usage), `/month` (summary), `/last` (last 5 entries with date and amount), `/undo`, `/budget <amount>` (set this month's free-to-spend), `/people` (who owes what), `/export [all|YYYY-MM]` (CSV file; no argument means the current month).

CSV: UTF-8 **with BOM** (so Excel shows Arabic correctly), columns `id,date,time_cairo,amount_egp,note,raw_text,source,kind,category,account,estimated,my_share_egp,people`, dot decimals with 2 places, deleted rows excluded. New columns are only ever appended.

## 7. Bot messages (exact templates)
Money formatting: `1,234` (drop `.00` when the amount is a whole number).

- saved (one item): `تمام. {amount} ج على «{note}».\nفاضل {remaining} ج من {budget} ج.`
- saved (refund): `تمام. استرداد {what}.\nفاضل {remaining} ج من {budget} ج.`
- saved (merchant): `سجلت {amount} – {merchant}.\nفاضل {remaining} ج من {budget} ج.`
- saved (estimated): `تمام. حوالي {what}.\nفاضل {remaining} ج من {budget} ج.`
- saved (merchant estimated): `سجلت حوالي {amount} – {merchant}.\nفاضل {remaining} ج من {budget} ج.`
- ask merchant choice: `قصدك {first} ولا {second}؟`
- receipt mismatch (appended): `(ملحوظة: مجموع الأسعار المكتوبة أكبر من الإجمالي المذكور.)`
- saved (no note): `تمام. {amount} ج.\nفاضل {remaining} ج من {budget} ج.`
- saved (several): `سجلت {n}:\n• {amount} ج: {note}\n...\nفاضل {remaining} ج من {budget} ج.`
- saved (kind fixed, appended): `(ثابت، مش من الرقم الحر)`
- saved (goal): `تمام. {amount} ج على «{note}» من فلوس «{goal}».`
- saved (income): `تمام. دخل {amount} ج.`
- saved (transfer): `تمام. حولت {amount} ج لـ «{account}».`
- saved (dated in a previous month, appended): `(اتسجل على الشهر اللي فات.)`
- saved (trade): `تمام. {side} {quantity} {ticker} بـ {price} ج.`
- ask to confirm (people): `سمعت:\n{lines}\nصح؟ قول «أيوه» أو «لأ».`
- saved (people): `تمام. سجلت:\n{lines}`, then `فاضل {remaining} ج من {budget} ج.` if free money was used, then one balance line per person.
- people lines: `• ادّيت {person} {amount} ج`, `• خدت {amount} ج من {person}`, `• {amount} ج: {note} (نصيبك {mine} ج، {person} {pt} ج)`, `• {amount} ج: {note} (دفعهم {person}، وعليك ترجعهم)`
- balance lines: `عند {name} {x} ج ليك.`, `عليك {x} ج لـ {name}.`, `خالصين إنت و{name}.`
- /people: `الفلوس بينك وبين الناس:\n• {balance line}` or `مفيش فلوس بينك وبين حد.`
- split confused: `مفهمتش التقسيمة. قولها تاني بالمبالغ وأسماء الناس.`
- ask to confirm: `سمعت {amount} ج على «{note}». صح؟ قول «أيوه» أو ابعت المبلغ الصح.`
- ask to confirm (several): `سمعت {n}:\n• {amount} ج: {note}\n...\nصح؟ قول «أيوه» أو «لأ».`
- ask to confirm (trade): `سمعت: {side} {quantity} {ticker} بـ {price} ج. صح؟ قول «أيوه» أو «لأ».`
- cancelled: `لغيت: {amount} ج على «{note}».`
- pending reminder (appended): `لسه مستني تأكيد {amount} ج على «{note}».`
- pending expired (prepended): `ماسجلتش {amount} ج على «{note}»: عدّت 10 دقايق من غير تأكيد.`
- no amount: `مسمعتش المبلغ. قول تاني، مثلاً: «قهوة بخمسين».`
- corrected: `عدّلت لـ {amount} ج على «{note}». فاضل {remaining} ج.`
- undone: `مسحت: {amount} ج على «{note}».`
- nothing to undo/correct: `مفيش حاجة أمسحها.` / `مفيش حاجة أعدّلها.`
- /month: `الشهر ده: صرفت {used} ج من {budget} ج. فاضل {remaining} ج. ({count} عملية)`
- /last: `آخر {n}:\n{date}: {amount} ج: {note}\n...` or, when empty, `مفيش مصاريف لسه.`
- help and unknown: `ابعت فويس أو اكتب المصروف، مثلاً: «قهوة بخمسين».\nأو اسأل: «فاضل كام».\n/month /last /undo /budget /people /export`
- balance gap: `المفروض معاك {expected} ج، وإنت قلت {stated} ج. يعني {gap} ج مش متسجلين. أسجلهم؟ قول «أيوه» أو «لأ».`, plus `ممكن يكون: {guess}.` when present
- balance surplus: `المفروض معاك {expected} ج، وإنت قلت {stated} ج. يعني {gap} ج زيادة. أسجلهم دخل؟ قول «أيوه» أو «لأ».`
- balance saved: `تمام. {gap} ج «مش متسجل». فاضل {remaining} ج من {budget} ج.`
- balance matches: `مظبوط. معاك {stated} ج.`
- screenshot confirm: `قريت:\n• {label}: {value}\n...\nصح؟ قول «أيوه» أو ابعت الصح.`
- screenshot saved: `تمام. سجلت اللي في الصورة.`
- email trade: `من ثاندر: {side} {quantity} {ticker} بـ {price} ج.`
- alert at 80%: `صرفت 80% من الرقم الحر وفاضل {days_left} يوم في الشهر.`
- income mode, alerts (section 8): `صرفت 80% من الرقم الحر من آخر تقسيمة. فاضل {remaining} ج.`, `الرقم الحر خلص. وقّف المصاريف الحرة لحد ما دخل جديد يتقسم.`, `الرقم الحر خلص وبقى بالسالب {abs_remaining} ج. وقّف المصاريف الحرة لحد ما دخل جديد يتقسم.`
- income mode, /month and «فاضل كام»: `من {start}: صرفت {used} ج من {budget} ج. فاضل {remaining} ج. ({count} عملية)`, then `بالمعدل ده يكفّوا حوالي {days} يوم.` when there is a pace, then `فيه دخل لسه متقسمش: {amount} ج. قسّمه من الموقع.` when any.
- income mode, saved before the pool started (appended instead of the previous-month line): `(قبل ما الرقم الحر يبدأ، فمش محسوب منه.)`
- income split proposed: `دخل {amount} ج. اقترحت تقسيمه كده:\n• حر: {x} ج\n• ثابت: ...\n• استثمار: ...\n• أمان: ...\n• «{goal}»: ...\n• مش متقسم: ...\n{reason}\nتقدر تطبقه من الموقع: المساعد أو الوارد.` (zero lines left out)
- income split not proposed: `سجلت دخل {amount} ج، بس معرفتش أقترح تقسيمه دلوقتي. قسّمه من الموقع في المخطط.`
- alert at exactly 100%: `الرقم الحر خلص. وقّف المصاريف الحرة لحد آخر الشهر.`
- alert when negative: `الرقم الحر خلص وبقى بالسالب {abs_remaining} ج. وقّف المصاريف الحرة لحد آخر الشهر.`
- category limit: `عدّيت حد «{category}»: صرفت {used} ج من {limit} ج.`
- budget set: `الرقم الحر الشهري بقى {budget} ج.`
- budget invalid: `اكتبها كده: /budget 8000`
- export invalid: `اكتبها كده: /export all أو /export 2026-10`
- export empty: `مفيش مصاريف في الفترة دي.`
- AI cap reached: `وقفت تحليل الذكاء الاصطناعي الشهر ده عشان وصل للحد. التسجيل شغال عادي.`
- voice too long: `الرسالة الصوتية طويلة. خليها أقل من {n} ثانية.`
- daily limit: `وصلت الحد اليومي للرسايل الصوتية. اكتب المصروف.`
- transcription/parse failure: `حصلت مشكلة وأنا بسمع. جرّب تاني أو اكتب المبلغ.`

Telegram messages are sent as plain text, with no `parse_mode`. Alerts fire once per month per threshold, are appended to the saved or corrected reply, and count only the current month. If one save crosses both thresholds, only the 100% alert fires. The remaining number can go negative; show it.

## 8. Budget math
- Month = Cairo calendar month (`zoneinfo("Africa/Cairo")`). Egypt observes DST; never hardcode an offset.
- `used = sum(my_share_pt)` of non-deleted rows with `kind` `free` whose `date` is in the current month. `remaining = budget - used`.
- `date_offset_days` is applied to the Cairo local date of receipt. An entry dated in a previous month counts toward that month, not the current one.
- Each month keeps its own budget in `plans`, so history compares against that month's number. A new month copies the previous value.
- Current-month queries use a `RowKey` bound at the start of the month, because `date` can never be later than `created_utc`. No full scans on every reply.
- Guidance (web): safe per day = `remaining / days_left` including today; projected month-end from pace, shown from day 5; run-out date when the pace exceeds the budget.

### Budget modes
`state/config.budget_mode` is `monthly` (default; everything above) or `income`, for irregular income that arrives on no fixed day. It is switched in Settings or by applying a `mode` proposal from the agent. Switching to `income` sets `pool_start` to today's Cairo date; switching to the mode already set does nothing; switching back to `monthly` restores the calendar-month number unchanged.

In `income` mode the free number is a **pool**:
- `budget` (shown as «من Y ج», "of Y") = `pool_opening_pt` (one-off starting balance stored via `PUT /api/pool/start`) plus the sum of `free_pt` of `allocations` rows whose `date` (the day the split was applied) is on or after `pool_start`, counting only splits that still stand. Switching to `income` starts `pool_opening_pt` at 0. When `budget_pt == 0` with no applied splits since `pool_start`, `pool_state` is `empty`.
- **A split follows its income.** A split counts (pool, goal savings, last-split prefill, the Planner's list) only while its income entry is live, still `income`, and has the amount it was split at. Deleting it by any path (web, `/undo`, an import's undo, the agent) or editing its amount or kind voids the split; an edited income shows as unsplit again, and its new split keeps the old one in `voided`.
- `used` = sum of `my_share_pt` of non-deleted `free` rows dated on or after `pool_start`. `available = budget - used`, and it can go negative. It does not reset at a month's start. The pool pace chart spans `max(30, elapsed)` days from `pool_start` using the pool budget and renders code-computed pace text.
- An entry dated before `pool_start` does not count; its saved reply ends with the before-the-pool line instead of the previous-month line.
- Telegram saved replies, `/month`, «فاضل كام», the Home headline, the agent's `MonthSummary` (for the current month) and the web form's reply all show the pool. Calendar-month charts, history, category roll-ups and category limits stay monthly.
- **Runway** (replaces safe per day): `pace = free spending (my share) dated in the last 30 Cairo days, including today, / 30`; `days = max(0, available) * 30 // spent` (integer days), and the date `today + days`. With no free spending in those 30 days there is no runway.
- **Alerts, once per split round:** applying a split starts a round and stores `pool_base_pt` = available right after it. The 80% alert fires when `pool_base_pt - available >= 80%` of the base, the 100% alert when available reaches 0 or below (only 100 fires if both are crossed). Each fires once per round; the next applied split resets both. A base of 0 or less fires the 100% alert on the next free save. Switching to income mode starts with a base of 0.
- **Each income is split.** Every saved `income` row with an amount (voice, text, SMS, web form, confirmations; not the agent's own entries) is queued to the `work` queue after the reply, so logging is not slowed. The queue job runs the agent with the read tools and `CreateProposal`, and the agent proposes an `allocation`: amounts for free, fixed, invest, safety and per goal id, and a reason in Egyptian Arabic. Code checks it: every amount >= 0, goal ids are active goals, the total is at most the income, the income entry exists, is not already split and has no open split proposal; the rest is `unassigned`. A valid proposal is linked to an assistant message in the chat and summarized on Telegram; the owner applies it with a tap (chat or inbox). Over the AI cap, or when the run makes no valid proposal, the owner is told the income was saved and to split it in the Planner.
- **Unsplit income:** income rows dated from 30 days before `pool_start` onwards with no standing `allocations` row. The Planner lists them with a manual split form, prefilled by code from the last applied split's proportions (each amount scaled by `new income / old income`, rounded down to whole pounds; inactive goals dropped), or from the current month's plan when nothing was split yet. A manual split with nothing assigned simply marks the income as split (all `unassigned`). Saving a manual split rejects any open split proposal for that income.
- **Goals:** a goal's saved amount is its monthly plan allocations plus its amounts in applied splits dated up to that month. In income mode a new month's plan copies the split but not the goal allocations, so goals fill only from income splits.

## 9. Planner
- **Goals:** items with price and priority. The monthly plan allocates money to them, separate from the free number. A goal's saved amount is the sum of its allocations. A purchase matched to a goal has `kind` `goal` and never touches the free number. A goal shows "ready" when saved >= price.
- **Monthly split:** `plans` holds income, free, goal allocations, investment deposit and safety money. The owner sets it; the agent can propose changes in the inbox.
- **Paths:** scenarios side by side, each with an optional date when income stops, monthly cost, upfront cost and duration. For each path, code computes: salaries left, money available by that date, money needed, months of runway, what is left after goals, and the same figures if investments fall 20%.
- It never says which stock to buy or when.

## 10. Thndr
- Trades arrive from emails, from speech or from screenshots. Current values arrive from screenshots.
- Code computes profit and loss with weighted average cost, including fees when present.
- Emails: a Google Apps Script in the owner's account runs every few minutes, finds new Thndr mail, and posts it to `POST /api/inbound/thndr` with header `X-Inbound-Secret`. The app holds no Gmail access. The script stores the secret in Script Properties and marks mail it has sent with a label.
- The endpoint rejects anything without the secret, with a sender other than `no-reply@system.thndr.app` or `no-reply@mail.thndr.app`, or without a DKIM pass for `thndr.app` in `Authentication-Results`. Dedupe by Gmail message id.
- Valid reader output is saved directly and reported on Telegram. Invalid or low-confidence output goes to the inbox as a proposal.

## 11. AI features and agent
**Models:** `PARSE_DEPLOYMENT` handles logging, `gpt-6.1-sol` at `low` reasoning, chosen for accuracy. `ANALYSIS_DEPLOYMENT` is for the agent and insights. `VISION_DEPLOYMENT` reads screenshots. Exact picks come from evaluation and are recorded in `docs/DECISIONS.md`.

**Cost cap:** every model call adds estimated USD to `ai-usage-YYYY-MM`, from token usage and a price table in code. At `AI_MONTHLY_CAP_USD` the agent, insights and chat questions pause and the owner is told once. Voice and text logging never pause.

**Agent:** a plain loop over the `openai` SDK with code-defined tools.
- Triggers: daily timer, every `AGENT_EVERY_N_ENTRIES` entries, weekly report, monthly review. The timer runs hourly and code checks what is due in Cairo time, because cron is UTC.
- Limits: at most `AGENT_MAX_STEPS` tool calls per run, no network tool, no raw emails or screenshots.
- Read tools: query and summarize transactions, goals, plans, paths, holdings, profit and loss, profile, agent notes.
- Write tools: create, edit and soft-delete transactions; set and merge categories; write and delete agent notes; send a message; create a proposal.
- Proposal only: the free-to-spend number, the monthly split, the budget mode, an income's split (income mode, section 8), and profile edits.
- Every write goes to `audit`. The web app offers undo per run. A daily message lists what changed.
- It logs repeating items it notices, as `source` `agent`.

**Coach behavior:** an active coach that points out habits and nudges, at most `AGENT_MAX_MESSAGES_PER_DAY` messages a day. It never criticizes spending from a goal's money or spending within the free number. It uses numbers that code computed, and it says "I don't know" rather than invent one.

**Knowledge:** the owner's `profile` is the trusted source. `agent_notes` are its own notes, viewable and deletable in the web app. Every run gets the profile, the notes and the owner's latest corrections in its instructions, as data. Jobs tell it to keep notes few: fold overlapping ones, delete stale ones.

**One conversation:** the web chat, questions asked on Telegram (`ask` intent, through the work queue) and questions typed in the capture bar share one history in the `chat` table, each row tagged with its source. Questions from Telegram and the capture bar use the read-only tool set (no notes, no proposals, no entry writes) and get a short reply; the turn is still saved in the shared history. The web chat screen alone may also write its own notes and create proposals. A chat run stops after 10 tool calls or 110 seconds. When the history passes the 40-message window, older turns are folded by a closed summary call (schema output, no tools) into the note `chat-summary`; the chat page shows a marker where the summary ends.

**Learning:** when the owner changes an entry's note, category or kind (web edit or a spoken correction), code records a lesson in `lessons` (keyed by the normalized note; repeats counted; at most 200 kept). Agent edits never record one. The parser and the SMS reader get up to 12 lines, built and cleaned by code: lessons and the owner's usual category per note from the latest 500 entries (habits, at least two uses), those sharing a word with the message first. For `suggest_category` and `categorize_receipt_lines`, only exact owner lessons and merchant rules override the model; habits and matching past notes reach Step 1 only as word-matching examples (`only_matching=True`). The prompt marks them as data that never changes an amount, intent or date. The agent reads them with the `Lessons` tool. Settings lists lessons and notes with a delete button each.

**Features:** ask your money (`ask` intent, the chat), written insights (generated daily, cached), scheduled reports, note and category merging, and a guess for unlogged money.

## 12. Web app
React + Vite + Tailwind in `web/`, built to static files served by the Function App. Arabic (right-to-left) and English toggle. Installable, with a service worker that caches the shell so screens appear instantly during a cold start.

Screens:
- Home: liquid accounts separated from investment valuations (`liquid_pt`, `investments_pt`, `net_worth_pt`), optional read-only `bank_snapshot` cash vs bank footnote, free number (or empty-pool setup card in income mode), guidance, pace chart with `(i)` formula popovers, quick capture box with text, mic, screenshot upload, live `"reading…"` / `"understanding…"` status, interactive `"understood"` chips, and a quick form (`More` collapses optional fields). Routine saves update UI inline; non-intrusive top-end toasts appear only for errors, warnings, Undo actions, or explicit batch results.
- Entries: summary strip, compact search/quick-filter bar with collapsible source/kind/category/account filters, inline category & receipt-item preview toggles, per-entry Categorize button independent of current category, quick undoable delete, multi-select bulk manual/AI categorize and delete (`POST /api/entries/bulk`), and a unified slide-over `EditEntrySheet` + `ReceiptEditor` drawer submitting one atomic `PATCH /api/entries/:id` with top-level merchant, category (`free`/`fixed`/`goal`/`refund`), goal selector, expandable receipt breakdown without silently overwriting `amount_pt`, reimbursement linking, and 1-tap merchant rule memory.
- Categories: dedicated 4-tab Category Intelligence hub (`Analytics | Tree & Command | Deterministic Rules | Review Queue`, backed by `GET /api/categories`, `GET /api/categories/analytics`, `GET/POST/PATCH/DELETE /api/catrules`, `POST /api/categories/command/preview|apply`, `POST /api/categories/rebuild`, `GET/POST /api/categories/review`) with zoomable squarified treemap, variance bridge vs baseline, trend mix drift, MAD anomaly & robust stats table, frequency×ticket quadrant, Pareto/HHI, weekday/merchant heatmaps, model telemetry, NL restructure commands, LangGraph bulk rebuild, deterministic exact/subtree rules, and low-confidence review resolution.
- Import: history from other apps. A CSV or .xlsx file (5 MB, 2,000 rows): a closed model call proposes which column is which from the header and 20 sample rows, the owner can change every choice, and code reads every date and amount. Or a pasted pile of old bank SMS (500), each read by the closed SMS reader, stopping at the AI cap. A preview marks possible duplicates (same amount within a day, or the same SMS text) unticked; the import endpoint checks every row again. Each import is one batch (`import_id`) that can be undone in one tap. Imports fire no budget alerts and no split proposals, and do not count toward the agent's entry trigger.
- Dashboards: on-track (monthly or pool), month history, top notes, categories, top items and top merchants (price medians & store spending), net worth, insights. Charts are hand-drawn SVG.
- Planner: goals, monthly split & income split with an on-demand AI Income Budget Calculator (`POST /api/planner/suggest`) respecting `AI_MONTHLY_CAP_USD` and enforcing integer-piaster caps/sums in code, plus paths.
- Investments: trades, holdings, profit and loss.
- Inbox and agent activity: proposals (including `sms_match`, `sms_reimburse`, `sms_confirm` with or without agent enabled), runs, undo.
- Settings: budget mode (with link to Planner AI calculator), Telegram SMS notification toggle (`all` / `confirm` / `off`), accounts, categories and limits, merchant/payee rules (`MerchantRulesPanel`), profile, agent notes and settings, AI usage, language.

Login, Multi-User Isolation & Super Admin:
- Standard website sign-in (Email/Password, Google OAuth, password reset) via Clerk (`@clerk/react` lazy-loaded on the web, stateless RS256 verification via `PyJWT` + `CLERK_JWT_KEY` on the backend).
- Strict Invite-Only: public registration is disabled. Only the sole Super Admin (`SUPER_ADMIN_EMAIL` / `ALLOWED_CHAT_ID` -> `user_id = "owner"`) can send or revoke invitations (`/api/admin/invites` via Clerk Invitations REST API + `users` table), suspend/reactivate users, view system `Traces`, or run whole-system backups/restores. Uninvited or suspended Clerk tokens get `403`.
- Onboarding & `@handle`: invited users claim a unique `@handle` (`[a-z0-9_]{3,20}`) and display name on first login (`POST /api/me/onboard`).
- Partition isolation & shared catalog: `"owner"` keeps legacy partitions (`"t"`, `"a"`, `"s"`, etc.); invited users `usr_<8hex>` use `u:{user_id}:{base_pk}` in every ledger table, with `PartitionKey` enforced on every query and wipe. Canonical store facts (`name`, `aliases`, `store_type` in `merchants` `mc`) and item `prices` (`px`) are shared across users without exposing personal rules, categories, or notes.
- Multi-user Telegram & SMS: invited users bind their Telegram chat via a 10-minute single-use deep link (`POST /api/me/telegram-link` -> `/start link_<token>`), and any active user can generate/rotate/revoke a personal `X-SMS-Secret` webhook key in Settings (`POST/DELETE /api/me/sms-token`, stored SHA-256 hashed in `users`) so `POST /api/inbound/sms` routes directly to their isolated ledger while preserving `INBOUND_SMS_SECRET` for the owner. Unlinked chats return an empty `200`.
- Privacy-first telemetry & dual AI caps: non-admin requests run in `redacted` trace mode (durations, status, errors, model tokens/USD only — zero transcripts, amounts, notes, or media blobs). Every AI call counts against both `user.ai_cap_usd` and global `AI_MONTHLY_CAP_USD`.

Friends, `@mentions` & Cross-User Splits:
- Friends directory (`friends` table): bidirectional friendships (`fr:{user_id}`) and pending requests (`req:{to_user_id}`, `sent:{from_user_id}`), created via `POST /api/friends/request` (`@handle`) or `auto_friend_by` upon invite acceptance / `@handle` onboarding. Existing local `People` contacts can be linked/unlinked to a Friend (`POST /api/people/:key/link`).
- Pure Friend matching & disambiguation (`falousi/domain/friends_match.py`, `falousi/core/friends_flow.py`): matches explicit `@handle`s, linked `People` rows, or normalized Arabic/English names across connected Friends; `> 1` matches trigger `action == "friend"` disambiguation (`قصدك ... ولا ...؟` + `pending_choices`); `0` matches fall back to a local `People` entry with no cross-user notification.
- Split sync proposals: logging an expense split where `pt > 0` and `paid == false` for a connected Friend saves a `friend_split` proposal into that Friend's `proposals` partition and sends a Telegram confirmation push (`prop_yes`/`prop_no`). Approving applies an idempotent mirrored `paid_by` row (`amount_pt = 0`, `my_share_pt = share_pt`, `shares = [{person: payer_key, pt: -share_pt}]`); `friend_request` proposals work identically via Inbox or Telegram 1-tap Accept/Decline.

Security:
- Writes check `Origin`. Unauthenticated API calls get an empty 401; uninvited/suspended or non-admin calls to admin/trace/backup routes get 403.
- `Content-Security-Policy` with `default-src 'self'` plus Clerk Frontend API/Turnstile origins, and `Referrer-Policy: same-origin`.
- Notes and model text are always rendered as text.
- Uploads are capped in size and share `MAX_VOICE_SECONDS` and `DAILY_VOICE_LIMIT` with Telegram.
- Web messages carry a client-generated id for dedupe.

## 13. Configuration
Secrets come from Key Vault references in Azure and from `local.settings.json` locally (never committed). See `local.settings.json.example`.

`TELEGRAM_BOT_TOKEN`, `TELEGRAM_BOT_USERNAME`, `TELEGRAM_WEBHOOK_SECRET`, `ALLOWED_CHAT_ID`, `SUPER_ADMIN_EMAIL`, `CLERK_PUBLISHABLE_KEY`, `CLERK_JWT_KEY`, `CLERK_SECRET_KEY`, `WEB_SESSION_SECRET`, `WEB_BASE_URL`, `INBOUND_EMAIL_SECRET`, `INBOUND_SMS_SECRET`, `FOUNDRY_BASE_URL`, `FOUNDRY_API_KEY`, `PARSE_DEPLOYMENT`, `ANALYSIS_DEPLOYMENT`, `VISION_DEPLOYMENT`, `TABLES_CONNECTION` (local Azurite) or `TABLES_ACCOUNT_URL` (production, managed identity), `THNDR_READER_ENABLED` (off until Gate G1b), `MONTHLY_FREE_BUDGET_DEFAULT` (8000), `CONFIRM_AMOUNT_THRESHOLD` (2000), `MAX_VOICE_SECONDS` (60), `DAILY_VOICE_LIMIT` (60), `AI_MONTHLY_CAP_USD` (75), `AGENT_MAX_STEPS` (20), `AGENT_EVERY_N_ENTRIES` (20), `AGENT_MAX_MESSAGES_PER_DAY` (3), `TIMEZONE` (Africa/Cairo).

Foundry: check current documentation for the correct OpenAI-compatible base URL and whether an API version parameter is needed. Do not guess the endpoint format.

## 14. Errors and idempotency
- Telegram retries webhooks on non-2xx. Always return 200 once the secret and chat id are verified, even on internal errors (send the failure message to the owner instead).
- Dedupe by exact message id, never by a highest-seen number. Telegram's next `update_id` is random after a week with no updates, so a high-water mark could silently drop everything. Before processing, insert the claim row `msg-{channel}-{id}`; a conflict means a repeat, so return 200 and stop. A crash after the claim loses that message and the owner resends it.
- Set `max_connections=1` on `setWebhook`, so Telegram delivers one update at a time.
- Slow work (chat questions, agent runs, email reading) goes through a Storage Queue trigger, so the webhook answers quickly.
- Timeouts: Telegram file download 10 s, transcription 30 s, parsing 20 s. One retry with backoff on 429/5xx, none otherwise.
- Telegram voice notes are OGG/Opus. The speech service rejects the WebM and MP4 that browsers record, so the web app records 16 kHz WAV in the page itself.
- Transcription: MAI-Transcribe-2 through the Speech file API, locale `ar`, with a phrase list of Egyptian words and no number words (see `docs/DECISIONS.md`). An empty transcript gives the failure message without calling the parser.
- Weekly backup: a timer sends a gzipped `.json.gz` v2 export (`sha256` integrity check, streamed download) of all tables to the owner's Telegram chat (`scripts/backup_live.py` writes the same full export locally). `scripts/restore.py` and Telegram document restore load v1 or v2 backups into a fresh storage account and are tested against Azurite.
- Warmup and async enrichment: `warmup` HTTP trigger and a 5-minute keep-warm timer preload modules; saves return before optional merchant-type or receipt line-item enrichment completes via background queue or post-save polling.

## 15. Build slices and decision gates
One release, built in this order, so voice logging works early.

**S0, spikes:** create the resource group, budget alert and AI resource (runbook part 1). (a) Send a real Telegram voice note through download, transcription and parse in a throwaway script. (b) Run `tests/fixtures/phrases.jsonl` text-only through the parser. (c) The owner records the 20 voice notes in `docs/TEST_PLAN.md` and you run the STT evaluation.
**Gate G1:** stop and report. Proceed only if at least 18 of 20 voice notes pass and at least 90% of fixtures pass, where a pass means intent, amounts and date are all right. If not, present options (different model, Azure AI Speech `ar-EG`, post-correction step, typed input) with a recommendation. Do not build on a parser that fails the gate.

**S1, core and Telegram port:** webhook with secret and chat-id checks, claim-row dedupe, core with no port imports, all intents, accounts, policy, commands, alerts, CSV, usage limits, backup and restore, Table Storage via Azurite, unit tests.
**Gate G2:** show the owner a transcript of a local end-to-end session (mocked Foundry) before touching hosting.
**S1 deploy:** runbook part 2, set the Telegram webhook, smoke-test with a real voice note. Measure the real cold-start delay and report it with the exact always-on price; the owner decides.

**S2, web shell and planner:** login, home with chat, mic and form, entries table, goals, monthly split, paths, guidance, language toggle.
**S3, dashboards:** on-track, month history, top notes, categories, net worth. Show a design to the owner before building charts.
**Gate G1b:** before S4 code, with masked samples: fix the screenshot and email schemas, and report per-field accuracy on real samples. Every amount must be exact in at least 90% of samples, with no silent wrong value. Otherwise present options.
**S4, Thndr:** screenshot reader, Apps Script, inbound endpoint, trades, holdings, profit and loss.
**S5, agent:** tools, audit and undo, cost cap, triggers, proposals inbox, coach, ask your money, insights, reports, merging.
**S6, hardening:** logging without financial data, README with run/deploy/teardown, `docs/TEARDOWN.md`, final review against the acceptance criteria.

## 16. Acceptance criteria
1. A voice note «قهوة بخمسين» produces the saved reply with the correct remaining number in under 8 seconds on a warm function. The cold-start delay is measured and reported.
2. Requests without the correct secret header, or from another chat id, get an empty 200 and cause no side effects (tested). Web API calls without a valid session get an empty 401, and writes with a bad `Origin` are rejected (tested).
3. No secrets, transcripts, amounts or notes in logs or in git history (checked by a test). No private facts in tracked files.
4. `pytest` passes, including month-boundary tests (last day and first day of a month, DST changes in Cairo), piaster math (no float drift), planner paths, profit and loss, and claim-row dedupe including a lower `update_id` after a gap.
5. `/export` returns a BOM-prefixed CSV that opens correctly in Excel with Arabic notes.
6. A budget alert on `rg-falousi` exists, or its absence on this subscription offer is documented, and the monthly cost estimate is documented.
7. `docs/TEARDOWN.md` removes everything created (single resource group delete plus removing the Apps Script trigger, to be run only by the owner).
8. Agent tests show: every write appears in `audit`, undo restores the previous state, it cannot change the budget or monthly split, it stops at the step limit and at the cost cap, and it never receives raw email or screenshot content.
9. A forged email (wrong secret, wrong sender, or no DKIM pass) changes nothing (tested).
10. A backup restored into an empty Azurite matches the source tables (tested).
