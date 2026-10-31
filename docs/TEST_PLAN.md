# Test plan

## A. Speech-to-text evaluation (owner records, Claude Code scripts the run)
Record 20 voice notes in Telegram or any recorder, in your normal speaking style, some while walking or with background noise, some fast. Save them as `tests/audio/01.ogg` ... `20.ogg` (this folder is gitignored; do not commit audio) and fill `tests/audio/labels.csv` with `file,expected_amount,expected_note_hint`.

What to say (suggested; mix in your own habits):

| # | Say | Expected |
|---|---|---|
| 1 | قهوة بخمسين جنيه | 50 |
| 2 | سندوتش فول بخمستاشر | 15 |
| 3 | دفعت ميتين وخمسين في البنزين | 250 |
| 4 | تاكسي تلاتين جنيه | 30 |
| 5 | اشتراك الجيم بتلتميت وعشرين | 320 |
| 6 | غدا بره بخمسميت وسبعين | 570 |
| 7 | ألف ومية جنيه كتب | 1100 |
| 8 | شاي بخمسة جنيه ونص | 5.5 |
| 9 | قهوة بخمسين وسندوتش بخمستاشر | 50 and 15 |
| 10 | امبارح اشتريت بنزين بميتين | 200, offset -1 |
| 11 | لا غلط خمسة وسبعين | correct_last 75 |
| 12 | امسح اللي فات | undo |
| 13 | فاضل كام | remaining |
| 14 | بيتزا بتلتمية وخمسين | 350 |
| 15 | عصير بسبعة وعشرين جنيه | 27 |
| 16 | تمنتاشر جنيه مياه معدنية | 18 |
| 17 | ستمية جنيه شحن موبايل | 600 |
| 18 | اتنين قهوة بتمانين جنيه | 80 |
| 19 | خمسة وتلاتين جنيه فطار | 35 |
| 20 | الفين وميتين جنيه شحن عداد | 2200 |

Script `scripts/eval_stt.py` runs each file through download-free transcription plus parsing and prints a table: transcript, parsed amounts, expected, pass/fail. Run it twice: with and without the transcription `prompt` hint.

Thresholds (Gate G1): amounts exactly right in >= 18 of 20. If 16 or 17, try the prompt hint, another model deployment, or Azure AI Speech `ar-EG`, then re-run. Below 16, stop and report.

## B. Parser regression (text only, no audio)
`tests/fixtures/phrases.jsonl`, one JSON object per line: `intent`, `amounts` (list), optional `note_hint` (substrings expected in the note), `date_offset_days`, optional `low_confidence: true`. `scripts/eval_parser.py` (also a `pytest -m live` test) runs them against the live model and reports accuracy per intent. Target >= 90% overall, and 100% on the injection and low-confidence cases (ids 22, 23, 33, 34). Add every real-world failure you meet as a new fixture.

## C. Unit tests (no network)
- Money: piaster conversion, rounding, formatting (`1,234`, `5.5`, whole numbers drop decimals).
- Budget: used and remaining for a month; entries dated in the previous month do not count; negative remaining.
- Month boundaries in Cairo: 23:30 UTC on the last day of a month is already the next day in Cairo in summer and in winter; `date_offset_days` across month starts; DST changeover days.
- Policy: threshold confirm, low confidence confirm, confirmation words, number-replaces-amount, expiry after 10 minutes, cancel.
- Commands: `/budget`, `/undo` twice in a row, `/last`, `/export` BOM and column order.
- Alerts: 80% and 100% fire once per month and reset next month.
- Security: wrong secret header, wrong chat id, replayed `update_id`, voice longer than the limit, daily limit reached.

## D. End-to-end checklist (after deploy)
1. `getWebhookInfo` shows the URL and no error.
2. Real voice note, correct reply, new row in Table Storage.
3. Same update replayed (use the stored `update_id`) does not create a second row.
4. Message from another chat id: no reply, no row.
5. `/export` opens in Excel with correct Arabic.
6. Logs contain no transcripts or amounts.
7. Budget alert exists on the subscription.
