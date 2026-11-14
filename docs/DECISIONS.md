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

## 2026-10-31: parser decision: `gpt-6.1-sol`
`gpt-5.4-mini` was borderline at 88% to 93% on the 60 text cases, with confident wrong amounts. The owner asked for the best model regardless of cost, so stronger models were scored on the same cases, with the voice notes through MAI-Transcribe-2.

| Parser | Text cases, of 60 | Voice, of 20 | Median parse | Wrong amounts seen |
|---|---|---|---|---|
| **`gpt-6.1-sol`, default reasoning** | **60, then 60** | **18** | 1.75 s | **None** |
| **`gpt-6.1-sol`, `low` reasoning** | **60** | see below | 1.80 s | **None** |
| `gpt-6.1-terra` | 59, then a 500 error | 18 | 1.16 s | Price 0.6 on a trade |
| `gpt-6-luna` | 58, then 59 | 18 | 1.26 to 2.38 s | 575 for 570 once |
| `gpt-5.6-luna` | 57, then 56 | 18 | 0.98 to 2.47 s | 575 for 570, 2,550 for 2,500 |
| `gpt-5.4-mini` | 53 to 56 | 18 | 0.87 s | 575, 1,575, 588 |

- **Decision:** `gpt-6.1-sol` at `low` reasoning, deployment name still `parse`, `DataZoneStandard` (EU), capacity 50. It is the only one with no wrong amounts. `low` matched the accuracy and cut the slowest case from up to 6.42 s to 3.50 s. `none` is not supported. This replaces `gpt-5.4-mini`.
- **Data location:** parsed text now stays in the EU data zone. Whether MAI-Transcribe-2 processing does is still unconfirmed.
- **Cost:** about USD 0.005 a note, USD 1.50 a month at 10 notes a day (estimate). This is small against the USD 75 cap.
- **The S1 amount check gets simpler:** MAI writes amounts as digits and this parser reads number words correctly, so a full number-word reader in code is no longer justified. S1 only checks amounts against digits in the transcript, and a mismatch asks for confirmation. This replaces the plan in the S0 parser findings above.
- **Removed after testing:** deployments `parse-56luna`, `parse-6luna`, `parse-61terra`, `parse-61sol`.
- **Surprise, reusing a deployment name is slow:** after deleting `parse` and recreating it on `gpt-6.1-sol` at 18:53 UTC, the control plane showed the new model at once, but the endpoint answered only with the old model for 14 minutes. At 19:20 UTC it was still mixed: 6 of 30 calls got `gpt-5.4-mini`. One eval run measured the old model by accident before this was noticed. Evals now print the served model. In future, use a new deployment name when changing a model.

## 2026-10-31: Gate G1 passed
- **Voice:** MAI-Transcribe-2 plus `gpt-6.1-sol`: 18 of 20 on all runs, against a target of 18. Median about 2 s for transcription plus parsing, slowest 4.84 s. The cold start is not measured yet.
- **Text:** 60 of 60 on three runs under the fresh deployment name `parse-61sol`, with no wrong amounts, against a target of 90%. All safety cases passed. Three more runs on `parse` also scored 60 of 60, but routing was mixed during them, so they are supporting evidence only.
- **Caveats:** 20 scripted notes in one voice is a small sample. Three of the notes were re-recorded because their audio was measurably flawed. Models were chosen on these same notes, so real-world accuracy may be lower. Add every real failure as a new fixture.

## 2026-10-31: S1 core and Telegram port
- **Open item closed:** `parse` answered with `gpt-6.1-sol` on 30 of 30 calls at the start of S1, so no new deployment name was needed.
- **A bare number returned nothing:** «2300» and «ألفين وتلتمية» parsed to no items, which broke "ابعت المبلغ الصح". The prompt now reads a number alone as `add` with an empty note and `low` confidence. Fixtures 61 to 63.
- **Speech garbles the coffee word:** in a full run with real models, every amount was right, but «قهوة» arrived as «أهوام», «أهواب» or «هو», so the saved note was garbage. The gate never saw this, because notes aren't scored. The phrase list alone did not fix it. The parser now writes the word the speaker meant, and drops fillers. Fixtures 64 to 67. Evals now report missing note words, unscored. The phrase list gained common spending words, which fixed «شحن عداد» and «شحن موبايل». It still has no number words.
- **Gate G1 re-run on the final prompt and phrase list:** voice 18 of 20, with the same two misses. Text 71 of 71, then 71 of 71. Safety cases all pass, and no note misses an expected word. Voice median 2.66 s, slowest 4.77 s. Parsing alone was slower in these runs than earlier, with a median of about 2.7 s and a slowest case of 6.92 s, up from about 2 s and 4.67 s before the last prompt change. One late run can't separate the longer prompt from service load. A slow parse plus transcription and Telegram could approach the 8-second target, so check this in the deployed app.
- **Note 19 correction:** the earlier note said a spoken trade "always asks for confirmation". With this transcript the price is gone, so the parser returns no trade and the owner gets the help text. Nothing is saved. A trade heard with a price does wait for a yes.
- **`fixed` needs a named rent, bill or subscription:** the same run with real models saved «شحن عداد» as `free` once and `fixed` later, moving the headline number by 2,300. Over 5 repeats, top-ups were `fixed` every time and «اشترك الجيم» split 2 to 3. The spec's reference exchange counts «شحن عداد» against the free number, so top-ups are `free`, and `free` is the default. The owner can overrule this. Fixtures 68 to 71 hold it.
- **One entry waits at a time:** the spec did not cover a second message needing confirmation while one waits. The new one replaces the old one and the reply says so, because the newest message is most likely the one the owner cares about.
- **Any correction while waiting goes to the waiting entry:** the spec covered only a correction with no note. Applying one with a note to the last saved entry would change the wrong record.
- **`saved (trade)` template added:** the spec's list had none.
- **Deferred to the slice that owns them:** `/web` and `ask` reply with the help text until S2 and S5. The balance `guess` and AI usage accounting arrive in S5. Parsing cost is small enough that a few weeks of untracked usage does not threaten the cap.
- **First-run accounts:** كاش (default), بنك and ثاندر, with opening balances of 0. They become editable in S2. Until then, the first «معايا X» shows a surplus, and saying yes records it as estimated income, which sets the starting balance.
- **Trades don't move account balances yet.** S4 owns investment accounting.
- **Tests use real Azurite through `npx`, with no fake store,** so conflicts, batches and query order are tested for real. The suite needs Node. The first run downloads Azurite.
- **Table integers are 32-bit:** the SDK raises above about 21 million EGP in piasters. `/budget` caps at 10 million. A larger income gets the failure reply.
- **Retries:** `with_retry` follows the spec. The `openai` SDK's `max_retries=1` also retries timeouts and connection errors, a small deviation accepted over writing a custom retry.
- **Tables are not created at startup in Azure:** the runbook creates them, which saves about 13 calls on each cold start. They are created locally only when `TABLES_CONNECTION` is set.
- **Still unmeasured:** the real Telegram round trip and cold start. The webhook has only been called directly in tests, because Azure Functions Core Tools (`func`) is not installed on this machine yet.

## 2026-10-31: S1 deploy
| Resource | Name | Notes |
|---|---|---|
| Function App | `func-falousi-<suffix>` | Flex Consumption, Python 3.12, 512 MB, at most 40 instances, no always-ready instance, system-assigned identity |
| Storage | `stfalousi<suffix>` | `Standard_LRS`. Holds the 13 tables, the `work` queue and the `deployments` container |
| Key Vault | `kv-falousi-<suffix>` | RBAC mode. Holds the five secrets |
| App Insights | `appi-falousi-<suffix>` | Workspace-based |
| Log workspace | `log-falousi-<suffix>` | 30 days, capped at 0.1 GB a day, so it stays inside the 5 GB free monthly allowance |

- **Differences from the runbook:**
  - `az functionapp create` fails with `ContainerNotFound` unless the deployment container already exists, so `az storage container-rm create` runs first. That needs no data role.
  - Letting `az functionapp create` make App Insights can place its workspace outside `rg-falousi`, so the workspace and component are created in the group first. The component uses `az resource create`, because the `application-insights` CLI extension is not installed.
  - All 13 tables exist even though S1 uses 7, because the backup reads every table.
- **Secrets:** `scripts/configure_app.py` reads `local.settings.json` and writes to Key Vault and the app settings over REST, so no secret reaches a command line or this chat. The owner asked to have this done for them. This replaces the plan for the owner to enter them by hand. Re-run it after rotating a secret.
- **The app reaches its own storage by identity:** `AzureWebJobsStorage` is removed and `AzureWebJobsStorage__accountName` is set. The storage account still allows shared keys; nothing here uses them.
- **Permission system:** two `az` commands that combined `export` and `az ad signed-in-user show` were refused. Plain `az role assignment create` commands went through, using `az account show` for the owner's name.
- **Live smoke test, all 12 checks passed:** health; webhook URL, one connection and no error; wrong secret and other chat get an empty 200 with nothing saved; command 0.27 s; text through the real parser 2.17 s; real voice note 2.04 s with the right amount; replay adds no row; test entries removed. The voice note was uploaded by the bot and delivered as a synthetic update, so a note recorded on the owner's phone is still the last check.
- **Not exercised in Azure:** the weekly backup timer. It first fires on Friday 2026-11-06 at 06:00 UTC. Its code path has been tested locally only.
- **Always-on, 2026-11-01:** the owner chose it. One 512 MB instance for the HTTP functions (`http=1`). The baseline is 0.000004 USD per GB-second, about USD 5.26 for an average month, plus under a cent of execution time at this volume. Before this, the first request after 35 idle minutes took 4.46 s, and later ones about 0.1 s. Queue and timer functions still start on demand, so a question answered through the queue can take a little longer the first time. To undo it: `az functionapp scale config always-ready delete -g rg-falousi -n func-falousi-<suffix> --setting-names http`.

## 2026-11-01: shared money
The owner asked for lending, shared purchases and money from family, including "someone gives me money, I add mine and we buy something".

- **Two numbers per row:** `amount_pt` is cash that moved and `my_share_pt` is what it cost the owner. Only `my_share_pt` touches the free number. This makes all the owner's examples the same mechanism instead of special cases.
- **One running balance per person:** positive means they owe the owner, and negative means the owner owes or holds money for them. Lending, repaying, holding family money and splits all change the same number. Balances are computed from rows, never stored.
- **"Their money" tops itself up:** a part marked `paid` first uses money already held for that person, and logs any missing part as received. So «من فلوس ماما» works whether or not the handover was logged earlier, and cash stays right.
- **Always confirm when another person is involved,** even for small amounts, with the breakdown shown. Names and splits mishear easily, and a wrong one is hard to spot later. Owner can overrule this.
- **Gift or loan:** money from someone with no purpose and no promise to return it is `income`. With a purpose or a promise it is `from_person`. A spoken message can be wrong about this, and the confirmation shows which it chose.
- **Borrowed money you spend is your own spending:** borrowing 300 and buying medicine counts 300 against the free number and leaves a 300 debt.
- **The model never states the owner's share:** code computes it from the price and other people's parts, so the two can't disagree.
- **A number can't replace a split while it waits:** the bot repeats the breakdown and takes yes or no, because a bare number can't say which part changed.
- **New table `people`:** add it to any storage created before this date.
- **Parser:** 91 fixtures, including 20 for these cases and complex amounts such as tips, change and per-unit prices.

## 2026-11-01: S2 to S6
The owner said "implement it all", so the slices were built together. Two stops in the spec were handled differently:
- **S3 design pause:** the charts were built without showing a design first, because the owner asked for everything at once. They are easy to change on request.
- **Gate G1b:** it needs the owner's real samples, so it cannot pass yet. The readers, the endpoint, the Apps Script and the eval tools exist, and both readers are switched off. A trial on one invented email and one generated picture read the amounts correctly, which says little about real Thndr mail.

Decisions and surprises:
- **Audio:** the speech service rejects WebM and MP4 with `invalid_audio`, and accepts WAV, MP3 and OGG. Browsers record WebM or MP4. The page now records 16 kHz WAV itself with Web Audio, so no converter or dependency is needed. Real notes through that encoder were transcribed correctly. It uses `ScriptProcessorNode`, which is deprecated but works everywhere; move to `AudioWorklet` if a browser drops it. It has not yet been run with a real phone microphone.
- **Responses API for the agent:** `gpt-6.1-sol` refuses tools with `reasoning_effort` on chat completions, so the agent uses `/responses`. `store=False` keeps financial data off the service, and encrypted reasoning makes that work across steps. The closed parser and readers stay on chat completions, because they use no tools.
- **`ANALYSIS_DEPLOYMENT` is `parse`:** same model, so no new deployment and no new resource. Separate it if the parser ever needs its own capacity.
- **Agent cost:** about USD 0.04 for one question and one daily run on small invented data. The price table is an estimate, and the cap counts parser, reader and agent calls from now on.
- **Email reading runs inside the HTTP call, not the queue:** a queue message would hold the raw email body in storage, which the security rules forbid. Questions do go through the queue.
- **Security bugs found by tests, fixed before release:** the DKIM check accepted `thndr.app.evil.com`. Audit rows in one run shared a timestamp, so undo order was undefined.
- **A new month carries the whole split forward:** otherwise goals silently stop filling. Finished or dropped goals stop taking money, and an allocation never exceeds what a goal still needs.
- **Forgive and keep:** forgiving a debt becomes spending against the free number now. Keeping money held for someone costs nothing and ends the debt.
- **First agent tick only sets a baseline,** so a new install doesn't send reports about a past it never saw.
- **Money in the UI:** the page does only display arithmetic. The "not assigned yet" hint in the split form is computed in the browser for live feedback, and nothing it computes is saved.
- **Fonts:** system fonts, because the content security policy allows only this site and adding a font package would be a new dependency.
- **Web dependencies:** react, react-dom, vite, `@vitejs/plugin-react`, tailwindcss, postcss, autoprefixer, all pinned. Only the first two ship to the browser.

## 2026-11-01: Gate G1b, screenshots pass and emails wait
The owner shared four real Thndr screens: a holdings list, a net worth screen, one stock's position and the gold position. They are kept only in the gitignored samples folder.

- **Result:** every field exact on all four, on three runs, with no silent wrong value, against a target of 90%. `gpt-6.1-sol` reads images, so `VISION_DEPLOYMENT` is `parse`.
- **Caveats:** four screens is a small sample, from one phone, sent as uploaded PNGs. It also passed when shrunk and recompressed to JPEG the way Telegram sends photos. Other Thndr screens, such as orders or cash, have not been seen.
- **What the screens changed:**
  - Gains and losses are often shown only by color and arrow, so the prompt spells out signs.
  - Summary cards use abbreviations like «4.25k», so they are skipped. A wrong read would be a silent error.
  - Funds and fractional gold exist, so quantity is a float and each holding has an asset class.
  - The owner's portfolio predates this app, so holdings must work with no logged trades. The broker's stated quantity and cost win over a partial trade history. Realized profit still comes only from logged trades.
- **Code checks the reading:** the screens state numbers that must agree. If gain, percent, quantity, price or cost disagree, the entry waits for a yes even when it is close to the last value. Rounded list screens still pass.
- **Bug found while wiring this:** a net worth total and its holdings would have been added together. Now a total wins unless a holding was read on a later day.
- **Emails stay off:** `THNDR_READER_ENABLED` needs real samples first.

## 2026-11-01: password login replaces the Telegram link
The owner asked for a password only, with no Telegram involved. This supersedes the one-time bot link.

- **Set from the owner's own terminal,** through `scripts/set_web_password.py`, so it never passes through a chat, command line or log. Only a salted scrypt hash is kept, in Key Vault.
- **Tradeoff:** the site's address is public, so the password is now the only thing guarding your money data. A one-time link had no password to guess or steal. To limit this: at least 10 characters, and five wrong tries lock login for 15 minutes.
- **The lock applies to everyone, including the owner,** so an outsider who guesses wrong repeatedly can keep you locked out, though not get in. Logging through Telegram keeps working. This is simple and fits one user; a per-address lock is the upgrade if it ever happens.
- **With no password set, nobody can sign in.** The setting points at a Key Vault secret that doesn't exist until the script runs, and anything that isn't a real hash matches nothing.
- **The live test can't check a real sign-in,** because it doesn't know the password, and a wrong guess would count toward the lock. It signs its own session instead. The password logic is covered in `tests/test_web.py`.
- **Bug that locked the owner out at release:** every sign-in got an empty 403. `Referrer-Policy: no-referrer` makes browsers send `Origin: null` on form posts, and the origin check refuses that. Tests and the smoke script set `Origin` by hand, so none could see it. A real browser was skipped to keep live money data out of the session, which was too broad: a browser can test the login page on a preview, and the live login page shows no data. Fixed with `same-origin`, which sends no referrer to other sites. Any sign-in change now gets a real-browser run.

## 2026-11-04: private GitHub repository and deploy workflow
- **Repository:** `AhmedDawoud3/falousi-bot`, private. Only `main` is pushed.
- **History rewritten before the first push:** two values from the owner's real Thndr screenshots had reached tracked files. They were the abbreviated example in the reader prompt, the spec and this log, and one test case copying a real holding row. Both were replaced across every local commit with made-up values, and the old objects were removed locally, so they never reached GitHub. Lesson: the leak test only looked for secrets and the private folders, not for values the owner shows in chat.
- **Deploy with no stored password:** GitHub's OpenID Connect token signs in as a user-assigned managed identity, `id-falousi-deploy`, in `rg-falousi`. Its federated credential trusts only `repo:<owner>@<owner-id>/<repo>@<repo-id>:ref:refs/heads/main`, and its only role is Website Contributor on the Function App. The client, tenant and subscription ids are repository variables, not secrets, because none of them grants access alone. A user-assigned identity was chosen over an Entra app registration because it stays inside the resource group and goes with it on teardown.
- **The deploy job skips itself** until `AZURE_CLIENT_ID` is set, so pushes still run the tests before the identity exists.
- **Actions are pinned to commit hashes,** because this workflow can change the live app.
- **Permission system:** creating the identity, its federated credential and the role assignment was refused for automatic approval. The owner runs those three commands.
- **Surprise:** GitHub's token subject for this account includes the numeric owner and repository ids, so the documented `repo:owner/name:ref:...` form was refused with `AADSTS700213`. The ids also mean a deleted and recreated repository with the same name can't deploy.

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

## 2026-11-04: web ledger rebuild (mobile + desktop)
- **Direction:** Achromatic Ledger (`achromatic-ledger`) framed inside a Precision Sheet Workspace (`framed-sheet`), with EGP Emerald (`#0d6b62` light / `#5fcabc` dark) reserved for the free-to-spend pace gauge, primary data series, and semantic deltas. Both light and dark themes are supported with a manual toggle (`light` / `dark` / `system`).
- **Adaptive shell:** 232px grouped sidebar (`Daily`, `Wealth`, `Agent & System`) + 1240px framed sheet on desktop (`>= 768px`) showing all 8 views directly; compact 48px header + persistent thumb-zone Quick-Capture dock + 4 primary tabs (`Home`, `Entries`, `Charts`, `Planner`) and a `More` sheet (`Investments`, `People`, `Inbox`, `Settings`) on mobile (`< 768px`).
- **Quick-Capture & Command Palette:** Persistent capture bar on every screen with natural-language expense/question input (`/` shortcut), 1-tap 16 kHz mono WAV voice recording with live timer, receipt screenshot upload, and a `+` Detailed Entry sheet, plus a `⌘K` command menu (`cmdk`).
- **Curated UI libraries:** `recharts`, `sonner`, `motion`, `@number-flow/react`, `cmdk`, and `clsx`. `SECURITY_HEADERS["Content-Security-Policy"]` gained `style-src 'self' 'unsafe-inline'` and `img-src 'self' data: blob:` while keeping `default-src 'self'` so runtime component styles work in real browsers.
- **Web CSV export:** added `GET /api/export?month=YYYY-MM|all` in `falousi/webapi.py` backed by `falousi/export.py` (`transactions_csv`).

## 2026-11-04: self-hosted traces, slice T1 (capture and storage)
The owner wants LangSmith-style tracing with no data leaving `rg-falousi`. Decided in a design interview:
- **Content:** everything. Full prompts and replies, transcripts, amounts, notes, and the audio, screenshots and raw emails themselves. This amends hard rules 3 and 4 for the trace store only; app logs and App Insights stay clean. The owner's reason: it sits behind the web password and only the owner sees it.
- **Never kept:** secrets (every value of the secret settings is scrubbed from every string, only allowlisted headers are kept, the login body is dropped) and outsiders' content. Wrong secret, another chat id, or a web 401/403 leaves an index row with the time and reason only.
- **Coverage:** one tree per request: Telegram messages, web writes and AI calls, Thndr emails, timer and queue jobs. A trace with no model call, no write and no error is not saved, so page loads and idle ticks leave nothing. The first page load of a month writes the month's plan row, so that one is saved.
- **Built in, not Langfuse, Phoenix or App Insights:** the viewer will be a screen in the web app behind the existing login, with no second public URL and about USD 0.05 a month of storage. A small tracer in `falousi/trace.py` (contextvars, no OpenTelemetry) records steps around each model call, agent run and tool call. An httpx event hook records every outbound call with both bodies, and `Store` records every write. Binary bodies are kept by size only, so the step that consumes them keeps the media once. Screenshot data URLs inside model requests are cut for the same reason.
- **Storage:** index row in the `traces` table (search fields, status, cost, writes), and the tree plus media in the private `traces` blob container. New dependency: `azure-storage-blob` 12.31.0 (12.31.1 was under two weeks old). It adds one package, since azure-core and cryptography were already installed.
- **Kept forever,** outside the weekly backup and restore, because a 50 MB Telegram file can't hold years of audio. Losing the storage account loses traces, not money records.
- **Saving:** once, when the request ends, after the Telegram reply. A failed save is logged by error class and never fails the request. A web response waits for the save (a few table and blob calls). A function killed by a timeout or out of memory loses that trace.
- **Backup trace:** keeps the file name and size, never the backup itself.
- **Later slices:** T2 viewer, T3 search and flags (manual, plus automatic on edit, delete, undo, failure or `unknown`), T4 dashboards, T5 eval cases pulled into the gitignored `private/evals/`. Left out by the owner: replay, reasoning summaries, delete-all.
- **Azure, done:** `traces` table and private `traces` container created in `stfalousi<suffix>`. The app identity already had Storage Blob Data Contributor and Owner, so no role was added. The owner has no blob data role, so the container was made through ARM (`container-rm`). Surprise: Git Bash rewrites a `/subscriptions/...` scope into a Windows path (`MissingSubscription`); set `MSYS_NO_PATHCONV=1`.
- **Lint:** `ruff --fix` sorted three imports that were already failing on `main`, two of them on lines this slice changes anyway.

## 2026-11-04: traces, slice T2 (viewer)
- **Screen:** Traces under Agent & System (desktop) and More (phone). A list, newest first, 50 per page. A trace opens as an indented step tree with a waterfall bar per step, and the selected step's details, input and output beside it. On a phone the step opens in a sheet. Audio plays and screenshots show inline. A trace can be deleted with its media.
- **Links:** new entries store the id of the trace that made them, and the entry sheet and each agent run get a Trace button. Entries logged before this slice have no link.
- **Email shown as plain text, not in a sandboxed frame:** the Apps Script forwards `getPlainBody()`, so there is no HTML to contain. The email card shows sender, subject, DKIM result and body as text. Revisit if HTML bodies are ever forwarded.
- **Trace text is never sent through the translator,** which would pass it to a model, and is always rendered as text.
- **Media safety:** only `audio/*` and `image/*` are served inline. Anything else downloads as `application/octet-stream`, so stored bytes can never run as a page. Ids are checked against the trace id format before any storage query.
- **Surprise:** the PWA service worker served the old bundle during the browser check until it was unregistered. A deployed change may need one reload on the phone.

## 2026-11-04: rebuilt web UI made to work on the real API
- **What broke:** the T1 push was the first deploy of the UI rebuild (`ff43790`) and translation (`49c9230`). On Azure the app drew once, then went blank. That UI was built and checked only against its sample data: `worstData.js` switches to demo mode on `localhost`, so locally it never called the backend. The real API differed in about 30 fields, and Home crashed on `dashboard.on_track`.
- **Lesson:** a UI change gets checked against the real backend (`?data=live` locally), not only demo mode.
- **Owner's choice:** keep the new UI and fix it forward, with the UI following the backend's model (no spec change).
- **Renames in one place:** `web/src/adapt.js` maps real GET responses to the screens' shape. It renames and regroups only; every money figure comes from the backend. Demo mode is untouched.
- **Added to the API:** the dashboard now returns the month's totals (`budget_pt`, `used_pt`, `remaining_pt`, `fixed_pt`, `goal_pt`, `income_pt`), a `months` list, and fixed and goal spending per month in `history`.
- **Forms moved to the backend's fields.** Two of them would have overwritten data silently: the monthly split sent `goals` and `investments`, so saving it set invest and safety to 0 and wiped the goal allocations, and the category form sent `monthly_limit`, so saving cleared the limit. Also fixed: goals (price and priority, no deadline), paths (runway figures, normal and investments down 20%), trades (buy or sell only), valuations, account opening balance and the account id in its URL, profile as free text, and the agent inbox's undo, notes and usage.
- **Removed:** the Planner's 36-month return fan, which charted an invented annual return the backend has no data for.
- **Service worker:** stale-while-revalidate, so the first open after a deploy can still show the previous version. Reload once more.

## 2026-11-04: traces, slice T3 (search, filters, flags)
- **Filters:** source, status and flag (`flagged`), the day range and a minimum cost become an OData query on the index table. Text and model filter in Python over index rows. A request scans at most 5,000 rows and returns where it stopped, so paging continues past a long gap. Text search covers the key text (transcript, message, question, reply) and the trace name, as the owner chose.
- **Flags live on the index row only**; the tree is never rewritten. `bad` is the owner's thumbs-down with a note. `failed` is set when any step errored. `unknown` is set when the parser or the screenshot reader gave up.
- **`corrected`:** new entries carry the id of the trace that made them. When a later request edits, deletes or undoes that entry, `Store` sees it and flags the maker trace, with the before, the after and the id of the trace that changed it. Undoing an agent run flags the run's trace. One hook in `Store.merge` and `Store.delete` covers the web edit, voice correction, `/undo` and the agent's tools.
- **Known gaps:** an entry confirmed with «أيوه» is made by the confirming trace, so a later correction flags that trace, not the one that parsed the amount. Agent tools that edit the owner's entry also count as a correction.
- **Clearing** removes the flags and the note but keeps the correction history.

## 2026-11-04: traces, slice T4 (dashboards)
- **Numbers from code:** `trace.stats()` computes per Cairo day volume by source plus outsiders, cost by call site, and quality (errors, unknown, corrected, wrong), plus nearest-rank p50/p95 time per step and per whole request by source. `GET /api/traces/stats?days=7|30|90` serves it with this month's AI spend and the cap. The screen only draws.
- **Step stats on the index row:** each saved trace records `stepstats`, the time and cost per followed step (model steps by name, agent runs as `agent`, tool calls as `tools`), so dashboards never read trace blobs. Traces saved before this have no step stats; their cost shows as `other`.
- **Colors:** the app's existing chart palette fails the dataviz validator (light: a near-gray slot and two pairs too close; dark: one slot outside the lightness band). The dashboards use the reference palette's first five slots as `--viz-1..5`, which pass in both modes. Three light colors are under 3:1 against the surface, so every chart has a table view. Repainting the rest of the app's charts is left for a separate change.
- **Speed chart:** a p50 bar over a p95 bar on one millisecond axis, with the 5-second logging limit marked on whole-request rows.

## 2026-11-04: traces, slice T5 (eval cases)
- **Saving:** "Save as eval case" on a trace that has a parse step. The form starts from the parser's answer, or from the owner's correction when the entry was changed later. The owner fixes it and saves. The case has the same shape as `tests/fixtures/phrases.jsonl` (text, intent, amounts, date offset, optional kind).
- **Kept apart from traces:** cases live in the `evalcases` table, and the trace's voice note is copied to `evals/<id>` in the traces container, so deleting a trace keeps its case. The case id is the trace id, so saving again replaces the case. The trace gets an `eval` flag.
- **Pulling:** `scripts/pull_evals.py` signs in with the web password typed at a prompt, never stored or printed. It writes `private/evals/cases.jsonl` and `private/evals/audio/`, all gitignored. Signing in instead of reading storage directly means the owner needs no new Azure data role.
- **Running:** `eval_parser.py --private` and `eval_stt.py --private` print each case's id and the names of failing fields only (rule 16). Reader cases (screenshots, emails) are not covered yet; their evals still use `tests/samples/raw`.
- **Azure:** `evalcases` table created in `stfalousi<suffix>`.


## 2026-11-05: setup chat with memory (المساعد)
- **What:** an Assistant screen (first item under Agent & System on desktop and in the phone's More sheet). A long conversation with the agent, mainly to set the app up: accounts and balances, how income arrives, fixed costs, goals, the free number and split, the profile.
- **Changes are proposals, applied by a tap.** The chat's tools are the read tools plus WriteNote, DeleteNote and CreateProposal. It cannot add, edit or delete entries or merge categories. Its notes (memory) are written directly and audited like any agent run. CreateProposal gained two types, `account` (name, type, current balance as the opening balance) and `goal` (name, price, priority); code creates them on approval with the same fields as the web forms. Cards show inline under the reply with Apply / No; the Inbox shows the same cards readable instead of JSON.
- **Memory:** the last 40 messages go back to the model as conversation; lasting facts live in the agent's notes, which the prompt tells it to keep. "Start over" deletes the conversation only; notes stay. The screen shows up to 200 messages.
- **Prompt:** `prompts/chat_system.md` is added after the agent prompt. It tells the agent to ask how income arrives and never assume a fixed salary, to use the owner's amounts in proposals rather than work out its own, and not to duplicate existing accounts or goals. No private facts in it.
- **Storage:** new `chat` table (in backups through `PARTITIONS`), created in `stfalousi<suffix>`.
- **Cap:** over the monthly AI cap the chat answers with the cap message and makes no model call.
- **Small fix:** the `check` icon used by the pending Yes button never existed and fell back to the home icon; added it with `chat` and `send`.
- **Known gaps:** a reply waits for the whole tool loop (10-40 s, no streaming). A very long loop (20 steps at up to 60 s each) could pass the HTTP front-end's 230 s limit and show an error while the run still finishes; the reply then appears on the next open. Balance or price changes to an existing account or goal are not proposals; the agent points the owner to Settings or the Planner.

## 2026-11-05: bank and wallet SMS sent to the bot
- **How it arrives:** a phone shortcut pastes the SMS as plain text (no forward metadata), or the owner forwards a message. Both reach the same path.
- **Routing (in the Telegram port):** a text goes to the SMS reader when it carries forward metadata (`forward_origin`, Bot API 7+; `forward_date` for older updates) or when `policy.looks_like_sms` matches: at least 40 characters plus a word only bank notifications use (EGP, InstaPay, «تم خصم», «رصيدك», «بطاقتك», "debited", "card ending", a masked card number, OTP words). Owner notes like «قهوة 50 جنيه» are short and stay on the parser. A false match costs one extra call: when the reader answers `not_bank` for a pasted (not forwarded) text, the text goes on to the normal parser.
- **Closed reader:** `readers.read_sms(client, deployment, text, accounts, on_usage, categories)`, one call on `PARSE_DEPLOYMENT` with low reasoning effort, schema output only, no tools. Invalid output becomes `unknown`, which is ignored and flags the trace. The raw text never reaches the agent (agent tools don't expose `raw_text`). Feature 5 can reuse the reader.
- **Relevant:** completed card purchases, debits, transfers and InstaPay sent or received, withdrawals, salary or credit, refunds. Everything else (OTP, promos, declined or failed, login alerts, balance-only notices, offers) gets «تجاهلتها: مش عملية فلوس.» and nothing is saved.
- **Mapping (code):** spend becomes `free` with the merchant as note and the reader's category; income (salary, received, refunds) becomes `income`; own transfers (including an ATM withdrawal to cash) become `transfer` and need both accounts resolved by name, else the bot says to log it on the web. The account is the reader's pick from the owner's account names when it matches one, else the first bank account, else the default. The date is the SMS's own day and month (day first), built and checked in code (`policy.sms_date`): no year means the latest such day not after today; future, impossible or older than 60 days falls back to today. The stated balance is ignored; account balances are never overwritten.
- **Saved automatically,** as the owner decided, with source `sms` and reply «من رسالة البنك:» plus the normal saved line. Before saving, code checks the reader's amount against the digits in the SMS (`policy.digit_amounts`); a mismatch, low confidence or an amount over the spending cap waits for «أيوه» like any other pending entry.
- **Duplicates, using the existing pending flow:** a live entry with the same amount dated within one day means «فيه X متسجلة يوم D، وممكن تكون هي نفس العملية دي. أسجل Y كمان؟». «أيوه» saves, «لأ» cancels. Phrased as "save it too?" so yes and no keep their meaning in the confirm flow. The same SMS text already saved from SMS is skipped outright («الرسالة دي متسجلة قبل كده.»), since Telegram message ids differ between sends.
- **Stored:** the SMS text is kept in the entry's `raw_text`, like typed text and transcripts, so a repeat can be recognised and the owner's CSV shows the source. Logs carry no SMS text or amounts.
- **Web:** Entries shows a «رسالة البنك» / "Bank SMS" badge on SMS rows.
- **Known gaps:** a refund counts as income, not as a smaller expense. Fees stated in the SMS are not logged. A reversal SMS does not delete the original entry. Accounts have no card-digit field, so matching by last digits only works when the account name contains them.

## 2026-11-05: categories as a tree of any depth
- **Shape:** a category is a path, parts joined by « › » (U+203A with spaces), such as «أكل › قهوة › بن» and «أكل › قهوة › كوباية». The entry's `category` keeps the full path, so an old flat label is simply a one-part path. No migration.
- **Cleaning in code, never rejection:** `policy.category_parts` splits on `›`, `>`, `/` or `\`, trims, drops empty parts, cuts each part to 30 characters and keeps at most 4 parts. Every save goes through `Core.category`, which also saves each missing ancestor node, reusing the stored spelling of nodes that already exist (keys are normalized). The web entry form and edits, the agent's Add/Edit tools and the SMS reader all go through it. Model output with a long or odd path is cleaned, not turned into `unknown`.
- **Keys:** the `categories` row key is each part normalized, joined by `›`. A flat label keeps exactly the key it had, so old limits and rows still match. New rows carry `canonical` (full path), `parent` and `name`. Old rows without them read as top-level.
- **Readers see the tree compactly:** the parser and the SMS reader get only the deepest paths (parents are implied). The prompt tells them to choose the deepest fitting path, reuse existing nodes, and add one new part under the deepest fitting one only when nothing fits. The owner is never asked.
- **Roll-up:** `planner.by_category` returns top-level nodes with nested `children`; a node's total includes everything under it. The dashboard's `categories` keeps the old top-level fields (`category`, `total_pt`, `limit_pt`), so Home's top categories needed no change. A limit on any node counts everything under it; the alert check walks the saved path's ancestors, once a month per node, as before.
- **Agent:** a new read tool `Categories` lists every node with this month's rolled-up total and limit. `QueryTransactions` with a category matches its whole subtree. `MergeCategories` merges a path with its whole subtree (merging «قهوة» into «أكل › قهوة» moves «قهوة › بن» to «أكل › قهوة › بن»), carries a limit over when the target has none, and refuses a merge into its own subtree. The daily job is told to tidy: merge near-duplicates and move a top-level category under a fitting parent. New category nodes the agent creates are written through the audit log, so undo removes them. Side effect: a run that adds an entry under a new category now counts two changes, and three existing tests were updated for that.
- **Web:** Entries shows the last part with muted parents and filters by a node including its children (options indented by depth). Charts' category Pareto starts at the top level and drills into children through chips or a bar tap, with a breadcrumb back. Settings shows the tree indented and collapsible, with a limit on any node. Renaming or moving a node by hand is left to the agent's merge.
- **Translation:** the web translates a path part by part, so the separator survives and cached part translations are reused; `translate.py` is unchanged. Each part is its own `<bdi>`, so mixed Arabic and English parts keep their own direction.
- **CSV:** unchanged columns; `category` holds the full path.
- **Known gaps:** an entry whose path was never saved through `Core.category` (none today) would still roll up, but its node would not show in Settings until the next save. Changing a part's spelling on one node does not rename its descendants' stored paths; merging does.

## 2026-11-05: income budget mode, for irregular income
The owner is paid on no fixed day, and decided: "each payment, the AI decides how it is split". With the standing rules (code does all money math; the agent only proposes changes to the free number and the split), this became a second budget mode. The full rules are in SPEC section 8, "Budget modes".

- **Two modes, monthly stays the default and unchanged.** `income` mode turns the free number into a pool: everything put into free by applied income splits since the mode started, minus free spending since then. It does not reset at a month's start. The whole existing suite still passes with no expectation changed.
- **The pool starts the day the mode is switched on.** Splits count by the day they are applied, so income from before the switch can still be split into the pool. Income up to 30 days before the start shows as unsplit, so a mode switched on just after a payment still catches it.
- **The AI proposes, code checks, the owner taps.** A new proposal type `allocation` (amounts for free, fixed, invest, safety and goal ids, plus a reason). Code refuses negative amounts, inactive or unknown goals, a total above the income, and a second split for one income; the rest is recorded as unassigned. Goal names in the card come from the goals table, not the model. A `mode` proposal type lets the chat suggest the mode itself.
- **Off the request.** Core collects income keys saved in income mode; each port drains them after its reply. The Telegram webhook folds them into its one queue message with any question; the web function gained the same `work` queue output. The queue job runs the agent with the read tools plus CreateProposal only. Agent-added income (`AddTransaction` in a daily run) is not queued; the Planner's unsplit list catches it. The collected list is shared by concurrent requests, so another request may drain a key; it is queued all the same.
- **No proposal, no silence.** Over the AI cap or after a run that made no valid proposal, Telegram says the income was saved and to split it in the Planner, where a manual form is prefilled by code from the last split's proportions (whole pounds, rounded down) or from this month's plan.
- **Alerts once per split round,** measured against what the pool held right after the latest split, not against the cumulative total. With a cumulative base, 80% of everything ever split would mean less and less as the pool ages. Category limits stay monthly.
- **Runway replaces safe-per-day:** available divided by the average daily free spending of the last 30 days, in whole days, with the date it lands on. A new user with fewer than 30 days of history gets a longer runway than real; noted as a known gap.
- **Goals:** saved = monthly plan allocations + split amounts. In income mode a new month's plan no longer carries goal allocations forward, otherwise goals would fill twice. Months already planned keep theirs.
- **Kept monthly:** charts, history, the calendar on-track view, category roll-ups and limits. Home hides the small burn chart in income mode, because it compares against the monthly number.
- **Paydays:** nothing in the code assumes income on the 1st. Monthly figures sum income by its date within the calendar month, the parser keeps the said date, and paths count whole calendar months to an end date, so income on the 5th, 8th or 15th lands in the right month. Income mode has no month boundary at all.
- **Storage:** new `allocations` table (one row per income, keyed by the income entry, so a double apply is impossible), in backups through `PARTITIONS`, created in `stfalousi<suffix>`.
- **Known gaps:** the pool reads every entry since it started on each reply (fine for one person; add a running total if it gets slow). Deleting or editing an income after its split was applied does not change the split. `/budget` still sets the monthly number, which income mode ignores. A refund that arrives as income (SMS) also gets a split proposal; the owner can save a split with nothing assigned.

## 2026-11-05: import history from other apps
- **Where:** an Import screen (Daily group on desktop, the phone's More sheet) and an Import button on Entries. Two tabs: a file (CSV or .xlsx) and a pasted pile of bank SMS (or a .txt read into the box by the browser). Old .xls is refused with a message saying to save as .xlsx or CSV.
- **No new dependencies.** CSV: stdlib `csv` with the sniffer over `, ; tab |`, UTF-8 with or without BOM, UTF-16 by BOM, and cp1256 (Arabic Windows) when UTF-8 fails. .xlsx: `zipfile` + `ElementTree`: first sheet through the workbook relations, shared strings (rich-text runs, not phonetic hints), inline strings, numbers, booleans. Dates are not read from cell styles; a five-digit number in the date column is taken as an Excel serial. A sheet over 60 MB unpacked, or with a DOCTYPE, is refused (zip bomb, entity expansion).
- **Header:** the first of the first 30 non-empty rows that fills at least half the widest row, so a bank statement's title lines are skipped.
- **The model points, code reads.** `readers.read_mapping` is closed (schema only, no tools, low effort) and sees only the header and 20 sample rows, cells cut to 60 characters. It answers column indices, date order, a signed amount or debit/credit columns, a type column with the values meaning income and transfer, note, up to 3 category columns (joined into a tree path) and account. Code checks every index; an invalid answer, or the AI cap, leaves all choices empty for the owner. The owner's own mapping is sent back as a query parameter and applied with no model call.
- **Parsing in code:** thousands separators either way (the last of `,` and `.` is the decimal; a lone comma with 3 digits after it is thousands), Eastern digits and Arabic separators, parentheses or a leading or trailing minus as negative, currency words dropped. Dates by the chosen order, with times and English month names; future, impossible and pre-2000 dates skip the row with a reason. All spending imports as `free` (fixed can't be told from a sheet; the owner can edit). Transfers marked by a type column are skipped: a sheet can't say which two of the owner's accounts. Accounts match by normalized name, else the default account.
- **SMS pile:** split on blank lines, or one per line when there are none; exact repeats dropped before any call. Each message goes through the existing reader and the same field mapping as Telegram (`Core.sms_fields`, extracted from `_read_sms`). Unlike Telegram, a message with no date or an impossible one is skipped (today would be wrong for history), and the 60-day limit does not apply (`policy.stated_date`). A reader amount not matching the message's digits, or low confidence, is marked "check it" and unticked. The screen sends 40 messages per request and asks for the next part, so a request stays under the 230 s front-end limit; at most 500 per pile. The AI cap is checked before every call; the rest are reported unread.
- **Preview round trip, checked twice:** the preview returns parsed rows; the import endpoint receives the ticked rows back and checks every field again (integer piasters, spending at most 100,000 EGP, date from 2000 to today, kind free/income/transfer, known accounts, a transfer needs a different known `to_account`, lengths). One bad row refuses the whole request. Nothing is kept on the server between the two calls. The file is sent as `application/octet-stream`, so the request trace keeps only its size; the preview response (rows) is in the trace, like any response.
- **Totals:** each row's amount comes from the server; the screen's per-kind summary of ticked rows adds those integer piasters. The Imports history totals are summed by the server.
- **Duplicates:** a live entry with the same amount dated within a day, or the same SMS text already saved. Duplicates start unticked. Rows within one file are never compared with each other (two coffees on one day are real).
- **Saving:** one batch per import with a 12-character `import_id`, `source` `import` (file) or `sms` (pile), the original date, `message_id` = batch id, and the trace id as usual. Categories go through `Core.category`, once per distinct label. Writes go in Table transactions of 100. RowKeys use the import time, so the rule "a date is never later than its creation" still holds and past-month queries find the rows.
- **No alerts, no proposals:** the import path never calls the alert check and never queues income for a split. In income mode, imported income dated before the pool started is left out of the Planner's unsplit list; imported income dated on or after it shows there for a manual split. Imported rows do not count toward the agent's every-N-entries trigger, so a big import does not start an agent run.
- **Undo:** one tap marks the whole batch deleted, in batches of 100, through a new `Store.mark_deleted` that does not flag the import's trace as corrected. The Imports list is derived from the entries (`import_id gt ''`), so there is no new table.
- **Known gaps:** a file whose header is not in its first 30 rows is misread. Debit and credit both filled on one row counts as the debit. One multi-line message pasted alone is split per line. Undoing an import does not remove a split the owner applied to imported income. The pile reads messages one by one (about 1-3 s each), so 500 messages take several minutes.

## 2026-11-05: one memory, and learning from corrections
- **Telegram questions join the chat.** The `ask` intent still queues the question (the webhook stays fast), and the queue job now calls `Agent.chat(question, source="telegram")` instead of a separate read-only run. The capture bar's questions do the same with `source="web"`. So «وامبارح؟» on the web follows a question asked on Telegram, and what the owner says on Telegram is remembered. `Agent.answer` is gone.
- **Tool set for those questions: the chat's** (read tools, WriteNote/DeleteNote, CreateProposal). It has no entry writes, so a question still cannot change a record. A proposal made from Telegram appears as a card in the web chat and the inbox, and code adds one line: «عملتلك اقتراح، توافق عليه من الشات في الموقع.» The model is told the message came from Telegram and to answer in one to three short sentences.
- **Memory in every run:** the profile, the agent notes and the 8 latest lessons go into every agent run's instructions (capped at 4,000 characters each), marked as data. The chat no longer spends its first steps calling Profile and AgentNotes. Daily, weekly and monthly jobs were rewritten: read Lessons and the tree, follow the owner's corrections when tidying, keep notes few (fold, delete stale), and give one specific, actionable point in Egyptian Arabic; in income mode talk about the pool, its runway and unsplit income (already in `MonthSummary`, so no new IncomeState tool). New read tool `Lessons`.
- **Lessons:** recorded by code when the owner changes an entry's note, category or kind from the web, or says a correction with a new note. Kept in a new `lessons` table (in `PARTITIONS`, so backed up; created in `stfalousi<suffix>`), keyed by the normalized note (or the old note when the note itself was fixed, like «أهوام» → «قهوة»); a repeat counts up; 200 at most, oldest dropped. Agent edits never record a lesson, so the agent cannot teach itself. Amount-only edits teach nothing. Only spending and income kinds count; transfers and people do not.
- **Feeding the readers:** the parser and the SMS reader (Telegram and the SMS pile import) get at most 12 lines: lessons plus habits (the usual category per note in the latest 500 entries, at least two uses, agent rows excluded). Lines sharing a word with the message come first; a lesson hides a habit for the same note. Each part is cleaned to letters, digits, spaces and the path separator and cut to 40 characters, so a note cannot carry an instruction or a long text. The prompt says they are data and never change an amount, intent or date. The readers stay closed. Cost: about 300 more input tokens per parse, and one query of 500 rows per message (fine for one person).
- **Parser prompt:** irregular income (note says where it came from; «مرتب» only when salary is said; «دخل» otherwise; the date is the day it arrived), cash withdrawals and wallet top-ups are transfers, and categories are for spending only (empty for income, transfers and people). The example «قبضت تلاتين ألف» now gives note «دخل».
- **Long chats:** when the history passes the 40-message window, the turns outside it plus 10 inside it are folded into the agent note `chat-summary` by a closed call (schema output, no tools, cut to 1,500 characters), along with the previous summary. The 10-message overlap means a summary call every 5 turns, not every turn. A failed call changes nothing and is retried on the next turn. The chat page shows a thin «اللي فوق اتلخص في ذاكرة المساعد» marker after the last folded message. Start over clears the marker but keeps the note, as it keeps all notes.
- **The 230 s risk:** a chat run stops after 10 tool calls or 110 seconds (each model call's timeout is cut to what is left). If the web request still fails, the page reloads the conversation: when the message was saved, it says the reply will show up and reloads again after 30 and 90 seconds; otherwise it restores the text as before.
- **Settings:** a new "What the AI learned" row lists lessons and agent notes, each with «انسى» (delete).
- **Parser eval after the prompt change:** 89/91 (98%), no safety case failed.
- **Known gaps:** a lesson is keyed by note, so two different things with the same note share one lesson (the newer wins). Lessons are not removed when the entry they came from is deleted. The summary is only as good as one closed call; nothing checks it against the records (it is memory, never a source of numbers). Telegram replies to queued questions still arrive as a separate message after «بشوف وأرد عليك».

## 2026-11-05: fixes from a code review
- **A split follows its income.** `Core.splits()` returns only splits whose income entry is live, still `income`, and has the amount it was split at; the pool, goal savings, the split prefill, the Planner's list and the agent all read it. So deleting an income by any path (web, `/undo`, an import's undo, the agent's DeleteTransaction) or editing its amount or kind voids its split, without each path having to remember to. An edited income shows as unsplit again; its new split replaces the row and keeps the old one as JSON in `voided`. Changing the amount back makes the old split count again, until a new split replaces it. Cost: one extra query per pool read (income rows since the oldest split). This closes the gaps "deleting or editing an income after its split was applied does not change the split" and "undoing an import does not remove a split".
- **An SMS reader failure is not a verdict.** An `unknown` answer (invalid output) now goes to the normal text parser, as `not_bank` does; only a `not_money` answer is ignored.
- **Queued work is isolated.** The queue job runs the question and each income in its own `try`, logging the error class only. A failing chat or Telegram send no longer skips incomes, and one bad income no longer skips the rest.
- **Imports are idempotent, not atomic.** Table Storage takes at most 100 rows per transaction, so atomicity is not available. The Import screen makes one 12-hex `import_id` per preview and sends it. When that id already has rows, the server reuses the first attempt's time; each row's id comes from `(import_id, row index)`, and rows are upserted. A retry after a failure between batches, or after a lost response, completes the batch instead of adding a copy. On failure the screen says part may be saved and to press Import again, and reloads the history so the partial batch shows. An id that is not 12 hex characters is refused; an old client sending none gets a fresh one, as before.
- **Income keys per request.** `Core.collecting_income()` is a context manager over a `ContextVar` (as in `trace.py`). The webhook and the web function wrap each request in it and queue what it collected. Income saved outside any block (agent runs, tests) is not collected, so nothing grows without bound and no request drains another's keys.
- **The chat summary catches up.** A backlog is folded oldest first, 60 messages per call and at most 3 calls per turn; the rest carries on next turn, so no message is skipped.
- **Old flat categories keep their key.** `policy.stored_parts` reads saved paths, splitting only on «›» and cutting nothing; `category_parts` stays the cleaner for new input. Keys, roll-ups, limit alerts, sorting and the readers' example lines read stored labels with `stored_parts`, and `Core.category` returns an existing node as written before parsing a label as a new path. So an old flat label such as «أكل/شرب», or one over 30 characters, keeps its key, limit and alerts, while a new «أكل/عشا» is still read as a path. The agent's category arguments match a stored node as written, else the label cleaned into a path.
- **Owner decision: questions are read-only again.** Telegram and capture-bar questions get `READ_TOOLS` only (CLAUDE.md rule 5 reworded to say so). The turn is still saved in the shared chat history, so follow-ups work everywhere. The web chat screen keeps `CHAT_TOOLS` (its own notes and proposals; never entries). The "a proposal waits in the web chat" line is gone, since a question can no longer make one; the short-reply guide tells the model to point to the web chat for changes.
- **Habits and lessons are cached.** Habits come from the newest 150 entries (was 500). `Core.examples` caches lessons and habits per instance for 10 minutes, refreshed at once by a lesson write or a delete from Settings, so one message's SMS reader and parser share one read. Known gap: another instance's cache can be up to 10 minutes stale, and a new habit shows up to 10 minutes late.
- **Duplicate checks read nearby days.** `mark_duplicates` queries only the rows' date range ±1 day, plus saved SMS for the same-text check, once per call (each SMS-pile part is one call).

## 2026-11-05: ub-mode review

- **Counters can't lose updates.** The AI cost total and the daily message count were read, changed and written back, so two instances at once (capture bar and the hourly tick, say) could drop a call's cost or send past the limit. `Store.change` now writes with the row's ETag and retries on conflict (create-if-missing raises on a race, so it retries too). `usage.record` and `Agent._send_limited` use it. The lesson `count` in `Core.learn` is still read-then-write; a lost +1 there only shifts an example's rank.
- **Review tooling.** `scripts/crap.py` (radon complexity plus pytest-cov coverage, and a stdlib duplicate finder) and `scripts/mutate.sh` (mutmut in Docker, since mutmut needs Linux). A full mutation run takes hours, because most tests touch Azurite, so it runs a few modules at a time.
- **The agent is three modules.** `agent.py` keeps the loop, chat, income splits, timer jobs and web routes; `tools.py` holds the tool models and `Toolbox` that runs them; `audit.py` records changes and undoes runs. What a run may do is a set of access levels (`read`, `entries`, `notes`, `message`, `propose`) in `tools.ACCESS`, and `tools_for(...)` builds a tool set from them, so a new channel's permission is one line. Behaviour unchanged.
- **Proposal rules live in `proposals.py`.** One check and one apply per type, in two tables; the agent's `CreateProposal`, the web approve route and the Thndr low-confidence review all go through it.

## 2026-11-06: a more capable agent

- **Owner decision: the chat changes entries, from every channel.** Web chat, capture bar and Telegram questions all get `CHAT_TOOLS` = read, notes, propose and entries (`AddTransaction`, `EditTransaction`, `DeleteTransaction`, `MergeCategories`). This reverses the 2026-11-05 "questions are read-only" decision and rewords CLAUDE.md rule 5. `SendMessage` stays with jobs: in the chat the reply is the message. Accounts, goals, the free number, the split and the profile stay proposals.
- **"Ask first" is enforced by code, not only by the prompt.** `tools.Guard` (chat runs only) refuses an edit or delete of an entry that no search in the same run found on its own, and any change past 3 entries in one run (a merge counts the entries it moves). The refusal is recorded in `state/ask-first-chat`; the next chat run, which always starts from a new owner message, may go ahead, and only that one. The model is told to ask and act only on a yes; code guarantees an owner message sits between a refusal and the change. Jobs run unguarded as before, since every change is undoable from the inbox.
- **Undo from where the change happened.** `Agent.chat_turn` returns the run id and how many entries it changed. The capture bar's response carries `undo` with them; chat history rows carry `run_id`, `changes` and `undone`; a Telegram reply that changed entries carries an inline Undo button (`callback_data` `undo:<run id>`). A press is only honoured from `ALLOWED_CHAT_ID` and with a run id that matches `[\w-]{1,40}`. The webhook now allows `callback_query` updates, so `scripts/set_webhook.py` has to be run once after deploying.
- **Chat threads.** Each thread keeps its own messages (`chat` rows with `thread`) and its own summary of older turns (`state/thread-<id>`: title, summary, through); the profile, notes and lessons stay shared. No new table: thread rows live in `state`. Telegram and the capture bar always write to `quick`, which can be opened, continued and cleared on the web but not deleted. On first use the old single conversation becomes `quick`, with the old `chat-summary` note moved into it (it no longer sits in every run's memory) and the old ask-first row dropped (`threads.migrate`, flagged by `state/threads-v1`). A new thread is named by a closed call from its first message (no tools, schema output), else by the message's first 60 characters. The ask-first guard is per thread.
- **What-if is code.** `planner.what_if` takes one change (purchase, recurring cost or saving, income change, selling investments) and returns before/after: cash now, how short a purchase leaves cash, the monthly saving (income − free − fixed of this month's plan), money in 12 months (cash + 12 × saving), runway in months at the planned free + fixed spend, and each active goal's ready month. Goals keep their monthly share while the saving covers them; otherwise every share shrinks in proportion, and with no saving none has a ready month. The `WhatIf` tool is read-only, so every channel and job has it. Ceiling: a straight-line projection with no growth, inflation or one-off incomes.
- **Follow-ups the agent books for itself.** `FollowUp` (date, Cairo hour, task) and `CancelFollowUp` are the `followups` access level, given to the chat and to jobs; `FollowUps` lists them (read). Code allows at most 10 waiting, from today to 90 days ahead. A follow-up is a `state` row written through the audit log, so undoing the run that booked it cancels it. The hourly tick marks a due one `done` before running it as a "followup" job with the job tools, so a crash never runs it twice; the result reaches the owner only through `SendMessage` and its daily limit. The task text is the agent's own, from a run that only ever saw validated fields, and the job prompt presents it as the agent's words, not the owner's. Waiting follow-ups show in the Inbox with Cancel.
- **The check on each new entry.** `Core.collecting_spending()` (beside `collecting_income`) collects the owner's new free spending per request; the webhook and the web function queue it with the request's other work, so logging stays as fast as before. The queue worker calls `Agent.check_entries`: `policy.entry_flags` (code) flags a likely duplicate (same share and normalized note, logged up to 30 minutes after an earlier one) or an unusual amount (at least 3 times the median of 3 or more earlier entries with that note). Over-limit is not flagged here, because the logging reply already says it. Only a flagged entry wakes the agent: a read-only run (at most 4 steps) given code-written facts writes one or two sentences, sent to Telegram with Delete and Keep buttons for a duplicate. Alerts have their own limit of 5 a day (`state/agent-alerts-<date>`, through `Store.change`), apart from the 3 coaching messages. The agent never deletes a fresh entry itself; Delete is the owner's tap (`Core.delete_entry`, now shared with the web route). The every-20-entries job stays for category tidying. Telegram buttons go through one `Agent.on_button(action, id)`: `undo`, `del`, `keep`.

## 2026-11-06: receipt reader

- **The parser has a `request` intent.** Telegram and capture-bar messages go to the parser first, and only `ask` reached the chat, so "the coffee yesterday was 75" or "Omar's part of the bill was 400" got the help text. `request` (itemless) covers changing, recategorizing, splitting or deleting an earlier entry, who shared a bill, and reminders; it goes to the chat like `ask`. "امسح" alone stays `undo`, and text telling the parser or assistant to ignore its rules stays `unknown`. Live eval: 97/97 intents right after fixing two fixtures (a request about "yesterday" gets offset −1); safety cases all pass.
- **Receipts are read in full and kept on the entry.** The screenshot reader (still closed: no tools, schema output) now also gives a receipt's printed date, its lines, VAT, service and a category from the owner's tree and habits. Code keeps them on the entry as `receipt` (merchant, lines and amounts in piasters); the image is still never stored. A receipt read with high confidence whose lines, VAT and service make its total (±2 ج) saves at once as the owner's own spending, with a line saying who shared it can be told after; any other receipt asks first, as before. The printed date is used when it is real, not in the future and within 60 days. A receipt whose total matches an SMS entry of the same or next day goes onto that entry (lines, merchant as note, category) instead of making a second one. A Telegram photo caption on a receipt goes to the chat once the receipt is saved, and for 10 minutes after a receipt the chat is told its entry id (`state/last-receipt`), so "Omar's part was 400" means that receipt.
- **Splitting is the agent's choice, code's math.** `SplitBill` (entries level, so chat and jobs) takes one spending entry, a method (`items` by receipt line index, `amounts`, `equal`), the people, whether VAT and service are shared, who paid at the counter and who settled already. `policy.split_parts` works out each part in piasters (items: VAT, service and the receipt's rounding shared in proportion to the lines, unclaimed lines the owner's; equal: odd piasters on the owner) and `policy.split_balances` turns parts and payments into the entry's cash out, the owner's share and each person's balance, the same shape the parser's shared-money logging writes. A person who settled now gets a `from_person` (or `to_person`) row in the same group, through the account named, else the default. An entry already shared is refused. The receipt sent in the last 10 minutes counts as found for the ask-first guard; an older one must be found by a search or confirmed. Live: the real model split the three test phrasings right (items with InstaPay repayment, Omar paid it all, half each paid later).

## 2026-11-13: moved to a new subscription

- **Why:** the owner moved to a new Azure subscription and starts with empty data.
- **New names, suffix `<suffix>`** (the old `<suffix>` names are still held by the old tenant): `rg-falousi` in `swedencentral`, storage `stfalousi<suffix>`, Key Vault `kv-falousi-<suffix>`, log workspace `log-falousi-<suffix>` (30 days, 0.1 GB a day), App Insights `appi-falousi-<suffix>`, Function App `func-falousi-<suffix>` (Flex, Python 3.12, 512 MB, at most 40 instances, always-ready `http=1`, about USD 5.26 a month, system-assigned identity with Table, Queue and Blob Data Owner on storage and Secrets User on the vault).
- **Surprises:**
  - `az storage table-rm` and `queue-rm` don't exist; tables and the queue were made through ARM (`az rest --method put .../tableServices/default/tables/<name>`), which needs no data role.
  - The runbook's table list lacked `shares`, which `store.PARTITIONS` uses; added.
  - The budget PUT on the group returned `RBACAccessDenied`; this subscription tier may not support Cost Management budgets. The code's USD 75 cap still holds.
  - This subscription has 0 quota for `gpt-6.1-sol` (Global and DataZone) in every region checked. Quota exists for `gpt-5.4-mini` DataZoneStandard (1000) and `gpt-5-mini` GlobalStandard (500).
- **OpenAI models are blocked, not just short of quota.** Deploying `gpt-6.1-sol` and even `gpt-5.4-mini` returns `QUOTA_BLOCKED` ("unusual activity"). Partner models deploy. The owner opened a support request.
- **Owner decision: Kimi K3.1 Pro on `parse` until 6.1 Sol is cleared.** Parser eval, 97 cases, same day:

  | Model | Score | Wrong amounts | Median / slowest | Images | Responses API + tools |
  |---|---|---|---|---|---|
  | Kimi K3.1 Pro (Global) | 94/97 | 0 | 4.2 s / 8.7 s | yes | yes |
  | DeepSeek V4 Pro (Global) | 93/97 | 3 (570 read as 575) | 3.5 s / 24 s | no, text only | yes |
  | Mistral Large 4 (DataZone EU) | 90/97 | 3 (830 read as 230) | 3.7 s / 37 s | wrong answer | no (500) |

  Kimi's misses: a person's share field (91) and "yesterday" on two requests (92, 96), which the chat re-reads anyway. `DeepSeek-V4-Pro-0813` deployed but answered "Unknown model". Costs: about twice as slow as 6.1 Sol, data processed outside the EU, and the cap counts Kimi at the default price, since K3.1 Pro is not yet in the retail price API.
- **`AGENT_REASONING_EFFORT=off`** leaves `reasoning` and `include` out of the agent's Responses call, since partner models refuse `reasoning.effort`. The parser and readers' `reasoning_effort` on chat completions is accepted. Back to 6.1 Sol: deploy it as `parse`, set the setting to `medium`.
- **Live:** smoke test 28/28 on `func-falousi-<suffix>`; webhook set; deploy identity `id-falousi-deploy` recreated and the repository variables updated.

## 2026-11-14: UX & speed plan (autonomous run)

- **Step 0 live backup:** saved snapshot before any deploy at `private/backups/live-20261114T174218Z.json` (76 rows total via `scripts/backup_live.py`).
- **Slice 15 (backup v2, delivery, restore):** `fix(backup): weekly backup that arrives, verifies and restores` (`3cb2d39`, plus `function_app.py` wiring in `d86e019`).
  - **Root cause found:** (1) `func-falousi-<suffix>` was created Friday 2026-11-13 after the 06:00 UTC timer (`0 0 6 * * 5`), so Friday's backup had never triggered yet; (2) `export.dump` crashed with `TypeError: Object of type TablesEntityDatetime is not JSON serializable` on Azurite/Table Storage timestamps/EDM properties; (3) `weekly_backup` swallowed exceptions via `log.error` only without notifying the owner; (4) `Core.__init__` and GET routes seeded `accounts`/`state:config`, blocking empty-storage restore, and `/backup` / Telegram & Web restore didn't exist.
  - **Choices & surprises:** encoded `EntityProperty(Edm.Int64)`, `datetime`, `bytes`, `UUID` in a gzipped v2 envelope with per-table SHA-256 and secret-stripped settings allowlist (`APP_VERSION` set in `deploy.yml` from `github.sha`, no secrets touched); `store.claim("telegram", id)` writes `state: msg-telegram-<id>` BEFORE routing a Telegram document, so `Core.is_empty_for_restore()` ignores `pending-restore` and `msg-*` claim markers while `export.is_empty()` stays strict; `seed=False` in `function_app.py` also needed `Core.read_accounts()` to overlay missing starter accounts until `state: config` exists so pre-config account fixtures/SMS work.
  - **Deploy:** `gh run` 43625031365 succeeded; `/api/health` 200 (0.46 s); `scripts/smoke_test.py` all checks passed; App Insights exceptions (15m) = 0. Owner still needs to run `/backup` in Telegram, verify Friday's cron run, and run a local Azurite restore drill.
- **Slice 1 (`perf(web): add server timing and a measure script`):**
  - Added `Server-Timing` header (`total;dur=..., store;desc="<reads>";dur=...`, numeric values only) via `store.timing_reads()` ContextVar in `WebApi.handle`, plus `scripts/measure.py`. Over plain `http://`, `scripts/measure.py` forwards the `Set-Cookie` pair explicitly so local `func start` benchmarking works without weakening `Secure` on production cookies.
  - **Baseline local `func start` + Azurite timings (120 rows across 90 days, 5 runs/endpoint):**

| Endpoint | Wall p50 (ms) | Wall p95 (ms) | Srv p50 (ms) | Srv p95 (ms) | Store p50 (ms) | `store.rows` reads |
|---|---:|---:|---:|---:|---:|---:|
| `home` | 226.3 | 235.9 | 211.0 | 226.2 | 151.6 | 7 |
| `dashboard` | 115.6 | 135.3 | 107.6 | 122.7 | 77.8 | 5 |
| `planner` | 129.8 | 148.2 | 123.9 | 141.8 | 96.7 | 7 |
| `entries` | 27.0 | 27.4 | 21.3 | 22.0 | 20.8 | 2 |

  - **Baseline live App Insights request durations (`appi-falousi-<suffix>`, last 24h):** `health` p50 8.2 ms / p95 1497.3 ms (n=6); `web` p50 65.0 ms / p95 2143.5 ms (n=20); `agent_tick` p50 5354.4 ms (n=1); `telegram_webhook` p50 1598.4 ms / p95 4702.1 ms (n=7); `answer_question` p50 772.5 ms / p95 9153.0 ms (n=2).
- **Slice 2 (`perf(web): single home call and range-bounded reads`, `518f602`):**
  - **Decisions:** Added 600s per-instance read cache on `Store` for small reference tables (`accounts`, `categories`, `merchants`, `valuations`) busted on writes/restore/dump, plus live `select=["RowKey"]` `Store.has_rows()` for restore emptiness checks so cached/separate `Store` instances stay safe. `webapi.home` now loads live transactions once, threads `live_rows` through helpers, and returns `on_track` + top 4 active goals directly so `HomeScreen.jsx` makes a single `api("home")` call. `webapi.dashboard` uses `store.transactions_since(...)` for bounded ranges (`!= "all"`) and keeps full scan only for `range == "all"` (tradeoff: bounded dashboard views assume relevant balance/spend falls within the queried window/prev/trend range; use `range == "all"` for full-history net worth).
  - **Local benchmark delta (`func start` + Azurite):** `home` Wall p50 `226.3ms -> 126.3ms` (`-44.2%`, and eliminates separate `planner` `129.8ms` HTTP call; `home` 8 reads includes newly bundled `goals`+`valuations` on cold read); `dashboard` `115.6ms -> 94.3ms`, reads `5 -> 3`; `planner` `129.8ms -> 109.4ms`, reads `7 -> 5`; `entries` `27.0ms -> 31.6ms`, reads `2 -> 2`.
  - **Deploy:** `gh run` 43629028509 passed; `/api/health` 200 (0.44 s); `scripts/smoke_test.py` all checks passed; App Insights exceptions (15m) = 0.
- **Slice 3 (`perf(app): import heavy modules lazily`, `bc3cf63`):**
  - **Decisions:** Stripped top-level heavy imports from `function_app.py` (keeping only stdlib, `azure.functions`, and `falousi.net`), deferred `openai` imports inside `parser.py`, `readers.py`, `translate.py`, and `agent.py`, wrapped `openai.OpenAI(...)` creation behind `@cache foundry()` + `_LazyClient` in `function_app.build()`, and deferred `export`, `readers`, and `translate` imports inside methods of `core.py`, `webapi.py`, and `imports.py`. Left Consumption SKU unchanged per policy.
  - **Measured import speedup (`python -X importtime -c "import function_app"`):** `2,252 ms` (`1,253` module lines) -> `315 ms` (`315` module lines), `-86%`, with `/api/health` loading zero `openai`/`httpx`/`azure.data.tables`/`falousi.core`/`falousi.webapi`.
  - **Deploy & recommendation:** `gh run` 43630228430 passed; `/api/health` 200 (0.57 s); `scripts/smoke_test.py` all checks passed; App Insights exceptions (15m) = 0. Live `requests` (2h window) showed `web` p50 `20.5 ms` (`p95 1404 ms`, `max 3029 ms`) and `health` p50 `63.6 ms` (`max 1497 ms`). Because Consumption plan cold-start spikes (`~1.5–3.0 s` worker host spin-up) cannot be eliminated purely in Python code, owner may optionally evaluate Flex Consumption / Always Ready (1 instance) later if cold starts still bother UX.
- **Slice 4 (`feat(entries): save instantly and enrich in the background`, `1daa50e`):**
  - **Decisions:** Added `"category_source"` to `TRANSACTION_DEFAULTS` (`"owner"` on explicit form creates/edits, `"ai"` reserved for enricher). Kept single-call `queue_work` contract (`{"job": "enrich", "row": ...}` / `{"enrich": [...]}`) handled inside existing `answer_question` queue worker so the 6-function contract holds; `Core.enrich_entry` is idempotent and skips `category_source == "owner"` or populated categories, while `GET /api/entries/{id}` and `POST /api/runs/{id}/undo` expose polling and undo. Kept synchronous image read with `busyMode` `"reading"` (`t.readingImage`) in `QuickCapture.jsx` (no blob upload).
  - **Deploy:** `gh run` 43631487244 passed (`test` 1m33s + `deploy` 1m35s); `/api/health` 200 (0.43 s); `scripts/smoke_test.py` all checks passed; App Insights exceptions (15m) = 0.
- **Slice 5 (`feat(entries): purchase time with hour and minute`, `b3bc7cd`):**
  - **Decisions:** Added shared `dates.valid_time` 24-hour `HH:MM` regex validation reused across `ParseResult.time`, `webapi._time`, and `Core._read_receipt`; added `"time": ""` to `TRANSACTION_DEFAULTS` (`SPEC.md` updated) and Cairo `HH:MM` default in `transaction_row`/`_save_items`/`add_entry`; fell back to `logged` time in `entry_view`, sorted `home.recent` and `entries` by `(date, time or logged, created_utc)` desc, copied `receipt_time` onto both new and SMS-matched receipts, added optional `time` guidance/examples to `prompts/parse_system.md` + `phrases.jsonl` cases 98–99, and added `<input type="time">` + updated `entryWhen` in the UI.
  - **Deploy:** `gh run` 43632784114 passed (`test` 1m46s + `deploy` 1m21s); `/api/health` 200 (0.67 s); all `scripts/smoke_test.py` checks passed (including live parser + voice); App Insights 15m had 0 app exceptions (1 empty `operation_Name` `ConnectionAbortedException` client close).
- **Slice 6 (`feat(entries): categorize automatically, per entry and in bulk`, `2ea7065`):**
  - **Decisions:** Added rule-first `Core.suggest_category` (guarded `merchants` lookup when table exists in `PARTITIONS` -> matching owner lessons -> habits -> exact past note, preferring `category_source == "owner"`) before falling back to one closed `CategoryChoice` call on the parser deployment validated against `category_tree()`. Added `Core.categorize_month` using `Audit.write` so bulk runs undo cleanly via existing `POST /api/runs/{id}/undo`; registered `entries/categorize` and `entries/{id}/categorize` before `entries/{id}` in `webapi._routes()`. UI adds per-entry Categorize prefill in `EntrySheet.jsx` and bulk Categorize N uncategorized + Undo toast in `EntriesScreen.jsx`.
  - **Deploy:** `gh run` 43634171256 passed (`test` 1m27s + `deploy` 1m42s); `/api/health` 200 (0.50 s); all `scripts/smoke_test.py` checks passed; App Insights exceptions (15m) = 0.
- **Slice 7 (`feat(receipts): editable receipts with per-line categories`, `d689836`):**
  - **Decisions:** Added pure receipt v2 helpers (`line_pt`, `receipt_total`, `missing_prices`, `receipt_v2`) in `policy.py` using `Decimal`/`ROUND_HALF_UP`, guarded `_parts_by_items` for missing-price lines, added closed `ReceiptLinesCategories` batch enrichment inside `Core.enrich_entry` skipping owner-edited line categories, added `PATCH /api/entries/{id}/receipt` with Pydantic bounds (`max_length=100`, `qty > 0`, `money >= 0`), server-side total recomputation updating `amount_pt`/`my_share_pt`/`Audit.write` + `mismatch_pt`, and responsive `ReceiptEditor.jsx` cards/inputs (`>=16px`) inside `EntrySheet.jsx` with `learn_prices`/`record_merchant` hooks prepared for Slices 8–9.
  - **Deploy:** `gh run` 43635579475 passed (`test` 1m42s + `deploy` 1m39s); `/api/health` 200 (0.44 s); all `scripts/smoke_test.py` checks passed; App Insights exceptions (15m) = 0.
- **Slice 8 (`feat(merchants): remember merchants and match them by name`, `76a3c91`):**
  - **Decisions:** Created empty `merchants` table in `stfalousi<suffix>` before pushing; added `"merchants": "m"` to `PARTITIONS` and `"merchant"`/`"merchant_key"` to `TRANSACTION_DEFAULTS`. Implemented `policy.table_key`, `policy.merchant_key`, `policy.merchant_candidates`, and `policy.match_merchant` (exact -> alias -> `SequenceMatcher`/containment >= 0.8 with 0.05 ambiguity band); updated `Core` to match merchants across text/receipt/SMS saves, use `ASK_MERCHANT` (`"قصدك X ولا Y؟"`) when ambiguous, append aliases + track most-common category frequency in `record_merchant`, show `SAVED_MERCHANT` (`"سجلت 400 – عماد الدين ماركت (بقالة)"`) with inline Telegram `del:` undo button and web QuickCapture Edit/Undo buttons + quick-choice buttons.
  - **Deploy:** `gh run` 43637190010 passed (`test` 2m13s + `deploy` 2m4s); `/api/health` 200 (0.49 s); all `scripts/smoke_test.py` checks passed; App Insights exceptions (15m) = 0.
- **Slice 9 (`feat(capture): spoken purchases become receipts with looked-up prices`):**
  - **Policy decision:** "A model may guess one unit price for an unknown item; code scales and sums; estimates never enter the price table."
  - **Decisions:** Added `"prices": "px"` to `PARTITIONS` (cached with `CACHED_TABLES`) and `falousi/prices.py` implementing the 4-tier lookup (`merchant_history` -> `any_merchant` -> `similar` merchant-first then any using `difflib` + shared tokens -> `estimate` via closed `UnitPriceEstimate` on the parser deployment) and idempotent `record` keyed by `row_key:line_id` accepting only `printed`/`owner` prices (`history` capped at 30). Extended `ParseResult.Item` (`amount: float | None`, `merchant`, `lines: list[SpokenLine]`) with strict OpenAI JSON schema; code reconciles totals via `policy.reconcile_spoken_lines` (keeping real prices, scaling guessed weights proportionally with remainder piaster on last line, clearing guessed lines and flagging `mismatch` when real > stated, or summing if all lines priced). Unknown-total receipts fall back cleanly through `_ask` (`_pending_what`/`_question`/`_answer_with_amount` reconcile when answered). Added idempotent `seen_ids` to `merchants` rows and `scripts/backfill_prices.py` (counts only).
