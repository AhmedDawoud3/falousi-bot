# Decisions and surprises

Claude Code: append an entry whenever you make a choice that is not obvious from SPEC.md, hit something unexpected, or deviate from the runbook. One short entry each: date, decision, reason. Keep private facts out of this file; they belong in `private/`.

## Known tradeoffs
- Telegram sees voice notes, screenshots and weekly backups, and its cloud chats are not end-to-end encrypted. Accepted for lowest capture friction and an off-Azure backup.
- A full-write agent can corrupt records. Audit and undo limit the damage but do not prevent it. Owner's choice over the recommended propose-only option.
- Agent-logged repeating items can double-count with ones the owner logs. Accepted; visible as `source` `agent`.
- Model-invented categories fragment labels. Accepted; the model sees existing labels and a merge job cleans up.
- CSV is not sanitized against spreadsheet formulas. Only the owner's input and validated reader output reach it, and escaping would alter the data.
- A crash after a claim row loses that message; the owner resends. Chosen over any chance of a double save.

## 2026-10-31: scope rewrite after design review
The original spec was a small Telegram logger with one number and no frontend. The owner reversed that in a design review. Everything below supersedes the old text.

- **Product:** web app is the main product, Telegram a port. Single user, EGP only.
- **Delivery:** one release, built in slices so voice logging works early. Owner chose "everything in one go"; Gates G1, G1b and G2 stay as stops.
- **Categories and limits:** one headline free number, plus model-invented categories with optional limits. A separate closed `kind` field decides what counts against the free number, because free-form labels are too unstable to control the main number.
- **Full finance tracking:** accounts with a default, income, transfers, investments. Non-investment accounts are summed for «معايا X» unless one is named.
- **Unlogged money:** code computes the gap; one flagged entry; the model's guess is a visible suggestion only.
- **Agent:** free-roaming with full write access, amending hard rule 5. Guards added: no network tool, no raw emails or screenshots, step limit, audit with undo per run, daily change list, budget and split are proposal-only, chat questions are read-only. Email makes outsiders able to send data in, so raw external content must never reach a write-capable model.
- **Coach:** active, at most 3 messages a day, never criticizes goal money or spending within the free number. This reconciles "active coach" with the owner's wish not to feel guilty.
- **Planner:** added because the actual goal is "when can I buy this without guilt". Goals with money set aside, paths side by side, monthly split including investment deposits. No stock picks.
- **Agent framework:** plain `openai` tool loop, no LangGraph. Measured on Windows: 17 packages versus 43, imports about 1.5 s versus 2.7 s. The agent needs no pauses, branching or checkpoints, and no official Table Storage checkpointer is known.
- **Storage:** stays Table Storage. Serverless SQL resumes too slowly for the 5-second goal, and at this volume aggregating in Python is fine.
- **Frontend:** React + Vite + Tailwind, owner's choice over a no-build option. Accepts a build step and an npm tree to secure.
- **Login:** one-time bot link. A `GET` cannot consume the token, because Telegram and scanners fetch links for previews.
- **Dedupe:** claim row per message id instead of `last_update_id`. Telegram's next `update_id` is random after a week with no updates, so `<=` could silently drop every message forever. `max_connections=1` makes delivery sequential.
- **Pending collision:** a new expense saves separately, pending keeps waiting with a reminder, and expiry is announced on the next reply.
- **Missing amount:** template only, no pending row. `clarification` removed from the schema, so no model-written text reaches replies from the parser.
- **G1 pass definition:** intent, amounts and date, stricter than the old "amounts only".
- **Smaller calls:** `/export` with no argument means the current month. `/last` shows date and amount. Spending above 100,000 becomes `unknown`. A note-only correction is not supported. Pending keeps its computed date. Form entries skip confirmation. Screenshots with no earlier value count as a big change.
- **Samples:** owner's real samples are read only by scripts; Claude Code sees masked copies and pass or fail. Enforced by a deny rule.
- **Secrets in scripts:** scripts load `local.settings.json` at runtime and never print values. `httpx` logging is silenced because it puts the bot token in URLs.
- **README bug fixed:** the old PowerShell secret generator produced 16 characters from `Get-Random -Count 48` over 16 values, about 44 bits and not cryptographic. Replaced with `secrets.token_hex`.

## 2026-10-31: Azure
- **No transcription deployment existed** on any account, and `eastus`/`westus` cannot host one. The project creates its own AI resource in `rg-falousi`, region `swedencentral`, which also has the chat models and Flex Consumption. This means own key, teardown with the group, and budget coverage.
- **Credit:** monthly AI spend is bounded by a configurable cap. `AI_MONTHLY_CAP_USD` is one setting, so it can change without code.
- **Budget alert scope:** resource group, not subscription, because the subscription holds other projects. The consumption API returned empty prices on this subscription (173 usage rows for October, no costs), and the Cost Management query returned 429, so budget support on this offer is unverified. A hard cap in code does not depend on it.
- **Data zone:** prefer `DataZoneStandard` (EU) where offered, about 10% more, since this is financial data. Surprise: this subscription has 0 `DataZoneStandard` quota for `gpt-5.4-mini`, and the transcription models are `GlobalStandard` only here, so everything in S0 runs on `GlobalStandard` and may be processed outside the EU. Accepted for now. Re-check quota for the analysis deployment in S5.
- **Always-on:** decided after measuring the real cold start.

### Resources created 2026-10-31
| Resource | Name | Notes |
|---|---|---|
| Resource group | `rg-falousi` | `swedencentral` |
| Budget | `falousi-monthly` | USD 85 a month on the group, emails at 50%, 80%, 100% to the Azure sign-in address. Created through `az rest`, because `az consumption budget create` has no notifications. Accepted by the API; whether alerts fire is unproven until spend appears, since cost data on this subscription has been empty. |
| AI resource | `ai-falousi-<suffix>` | AIServices S0, no standing fee |
| Deployment | `transcribe` | `gpt-transcribe` 2026-07-28, GlobalStandard, capacity 10 (the full quota) |
| Deployment | `transcribe-mini` | `gpt-4o-mini-transcribe` 2025-12-15, GlobalStandard, capacity 50 |
| Deployment | `parse` | `gpt-5.4-mini` 2026-03-17, GlobalStandard, capacity 100 |

`FOUNDRY_BASE_URL` is `https://<ai-resource>.openai.azure.com/openai/v1/`, per the Microsoft v1 API docs, with no API version parameter. Chat with structured output works on this route.

Surprise: audio does not. `/openai/v1/audio/transcriptions` answers `DeploymentNotFound` for both transcription deployments, using the same key and names that succeed on `/openai/deployments/{name}/audio/transcriptions?api-version=2024-10-21`. So `falousi/transcribe.py` uses `AzureOpenAI` on the deployments route, with the host taken from `FOUNDRY_BASE_URL`, and chat keeps using v1. Re-check this if Microsoft adds audio to v1.

## 2026-10-31: S0 parser findings
- **`gpt-5.4-mini` confidently gets one number pair wrong:** «خمسميت وسبعين» returns 575, not 570, and «ألف وخمسميت وسبعين» returns 1,575, with `high` confidence. Other hundreds-plus-tens amounts are usually right, but results vary by run: «تمنميت وتلاتين» returned 930 instead of 830 in one of three runs, and accuracy on the 56 fixtures ranged from 91% to 96%. That meets the 90% target with little margin. Three prompt rewrites, including the exact phrase with its sum, did not fix it, so those lines were removed. Fixtures 6, 49, 50, 51 and 55 keep it visible.
- **Fix planned for S1:** code compares each amount with the number words and digits in the transcript. A mismatch drops confidence to `low`, so the owner confirms it. If there is one number in the transcript, the confirmation shows the code's value. This also catches any invented amount, and it follows the rule that code handles money. A model that computes a legitimate total from quantity and unit price also ends up confirmed, which is acceptable.
- **Reasoning effort:** `low` gave the same accuracy as the default and was slower (median 1.44 s versus about 1.25 s), so the parser uses the default.
- **Income versus spending:** the prompt needs an explicit receiving verb for `income`; «أربعميت جنيه هدية» was read as income without that rule.

## 2026-10-31: S0 voice findings (provisional, some recordings were bad)
- **First run:** `gpt-transcribe` 14/20 with the hint, 12/20 without. `gpt-4o-mini-transcribe` 6/20 with the hint, 2/20 without. The gate is 18/20.
- **`gpt-4o-mini-transcribe` is out:** without the hint it answered in German, Russian, Hebrew and Chinese despite `language="ar"`, and with the hint it sometimes returned the hint text as the transcript. The price difference is irrelevant at this volume.
- **Keep the hint on `gpt-transcribe`:** it fixed notes 2 and 10. It did not plant the extra word in note 8, since the same words came back without it.
- **Egyptian qaf:** «قبضت», spoken «أبضت», is heard as «هبط» or «هبطت». Expect `income` to be misread until this is handled.
- **For S1:** an empty transcript must give the failure message without calling the parser.

## 2026-10-31: Gate G1 result, after re-recording notes 8, 16 and 20
Audio measurements backed the re-recording: notes 16 and 20 were about 10 dB quieter than the rest, and note 8 was twice as long as similar phrases. Notes 4, 11 and 19 had no measurable flaw and were kept. First takes are in `tests/audio/first-take/`.

| Setup | Voice notes right, of 20 |
|---|---|
| `gpt-transcribe` with hint | 17, then 17 |
| `gpt-transcribe` without hint | 16, then 15 |
| Azure AI Speech `ar-EG` | 11 |

- **Below the gate of 18.** The same three notes miss on both best runs:
  - Note 4, «قبضت» heard as «هبط»: no amount is produced.
  - Note 19, the spoken trade, heard as nonsense: the result varies, and one run produced a trade with a wrong price.
  - Note 11, «خمسة وسبعين» heard as «خمسة وأربعين»: a wrong amount, on clean audio, which the planned S1 check cannot catch because the wrong number is in the transcript. The reply shows the amount, so it is visible.
- **`ar-EG` hears numbers better than words:** it returned digits and got note 11 right, but mangled most words and mixed in English. Too weak alone. Possibly useful as a second opinion on amounts.
- **Latency:** about 2 to 3.5 s for transcription plus parsing when not rate-limited.
- **Rate limit, probably:** `transcribe` has capacity 10, and repeated eval runs slowed sharply. One user won't reach this, but eval runs need time.

## 2026-10-31: speech-to-text decision: MAI-Transcribe-2
The owner asked for the best model regardless of cost. All were scored on the same 20 notes, where a pass means intent, amounts and date are right.

| Model | Notes right, of 20 | Median transcription | Comment |
|---|---|---|---|
| **MAI-Transcribe-2, word phrase list** | **18, then 18** | **0.57 s** | Chosen |
| MAI-Transcribe-2, words and number words | 18 | 0.56 s | Number words risk wrong amounts |
| MAI-Transcribe-2, no phrase list | 17, then 17 | 0.59 s | |
| `gpt-transcribe`, hint | 17, then 17 | about 1 s | Spare deployment |
| `gpt-transcribe`, no hint | 16, then 15 | about 2.3 s, rate-limited | |
| `whisper`, hint | 13 | 0.90 s | Wrong amounts on notes 10, 17, 20 |
| `gpt-audio-1.5` | 13 | 2.19 s | Erratic: empty replies, JSON, English, invented words |
| Azure AI Speech `ar-EG` | 11 | 1.07 s | Good digits, poor words |
| `gpt-4o-transcribe`, hint | 10 | 0.47 s | Without the hint, 3: answered in other languages |
| `gpt-4o-mini-transcribe`, hint | 6 | 0.59 s | Echoed the hint as a transcript |

Not scored: `gpt-4o-transcribe-diarize` (nonsense on note 11, and it rejects prompts), and the streaming and realtime models (`gpt-live-transcribe`, `gpt-realtime-*`, `MAI-Transcribe-2-Streaming`), since this app sends finished files. LLM Speech mode returned `InvalidModel` on this resource.

- **Why MAI:** the highest score, identical across runs, the fastest useful option, and it fixed the dangerous miss (note 11, 75). It writes amounts as digits, which removes most number-word risk.
- **Phrase list has no number words:** one trial list with them turned «تلاتين ألف» into «تلتمية ألف», which is 300,000. A test keeps number words out.
- **API:** `POST https://{resource}.cognitiveservices.azure.com/speechtotext/transcriptions:transcribe?api-version=2025-10-15`, using the same key. It needs no deployment, and the code derives the host from `FOUNDRY_BASE_URL`, so `TRANSCRIBE_DEPLOYMENT` is gone. This replaces the `AzureOpenAI` route noted above.
- **Price:** USD 0.54 per hour of audio, about USD 0.27 a month at 30 minutes.
- **Risks:** it is a preview service, so it can change. `gpt-transcribe` stays deployed as a spare. Whether processing stays in the EU is not confirmed.
- **Remaining misses:** note 4, «قبضت تلاتين ألف» heard as «أبضت تلثين حرف», saves nothing. Note 19, the spoken trade, loses the price, so spoken trades always ask for confirmation.
- **Removed after testing:** deployments `transcribe-mini`, `transcribe-4o`, `transcribe-diarize`, `whisper`, `listen`, `transcribe-mai`. The final gate run happened after this removal.

### Prices checked 2026-10-31, Azure retail API, `swedencentral`, USD
| Item | Price |
|---|---|
| `gpt-transcribe` global / data zone | 0.27 / 0.297 per hour of audio |
| `gpt-5.4-mini` global | 0.75 input, 4.50 output per 1M tokens |
| `gpt-5.6-luna` short context, global | 0.20 input, 1.20 output per 1M tokens |
| `gpt-6.1-sol` short context, global | 2.00 input, 10.00 output per 1M tokens |
| `gpt-6.1-sol` long context, global | 4.00 input, 15.00 output per 1M tokens |
| Flex on-demand execution | 0.000026 per GB-second, free tier first |
| Flex always-ready baseline | 0.000004 per GB-second: about 5.18 a month at 512 MB, 20.74 at 2 GB |

Rough monthly estimate at expected volume: voice and parsing under 1, agent and analysis on `gpt-6.1-sol` 20 to 25, hosting under 1.
