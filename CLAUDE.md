# falousi-bot: project instructions for Claude Code

## What this is
A single-user personal finance web app in EGP, with Telegram as one input port. It logs money from Egyptian-Arabic voice notes, typed text, forms, screenshots and Thndr emails, plans purchases against set-aside goals, compares income paths, and runs an AI agent that analyzes and coaches. Hosted on Azure Functions. Speech-to-text, parsing and analysis use a Microsoft Foundry resource inside `rg-falousi`.

Read `SPEC.md` before doing anything. Read `docs/AZURE_RUNBOOK.md` before touching Azure. Read `docs/TEST_PLAN.md` before writing tests. Read `docs/DECISIONS.md` for why things are the way they are.

## Owner context
- Owner: Ahmed, AI engineer in Egypt (timezone Africa/Cairo). Comfortable with Python and cloud.
- Budget method: one headline monthly free-to-spend number that the owner sets. The owner is never asked for a category or any extra field to log an expense: amount plus a short note is enough, and logging must stay under 5 seconds. Categories, limits and analysis are derived silently.
- Private facts (income, plans, balances, health) live only in `private/`, which is gitignored. Never copy them into tracked files, fixtures, commit messages or logs.
- Telegram replies are in colloquial Egyptian Arabic. The web app has an Arabic/English toggle. Code, comments, commit messages and docs are in English.

## Stack (decided; do not re-litigate without writing a note in docs/DECISIONS.md)
- Python 3.12, Azure Functions Python v2 programming model on Flex Consumption: HTTP (Telegram webhook, web API, inbound email, static web files, health), timer and queue triggers in one Function App.
- Azure Table Storage for data. Azurite for local development and tests.
- `openai` SDK pointed at the Foundry OpenAI-compatible endpoint, for parsing and for the agent's plain tool loop. `pydantic` for validation. `httpx` for Telegram and for speech-to-text (MAI-Transcribe-2 through the Speech file API). `pytest` and `ruff`.
- `azure-functions`, `azure-data-tables`, `azure-identity`, `tzdata` (Windows has no timezone database without it).
- React + Vite + Tailwind in `web/`, with hand-drawn SVG charts. The build output is served by the Function App.
- No Telegram framework, no agent framework, no database server.
- The core (parsing, policy, money math, storage, planner) imports nothing from Telegram or the web layer. Each input is a thin port.

## Rules

### Security (hard rules)
1. Never read, print, log, commit, or paste into a command line the contents of `local.settings.json`, `.env*`, Key Vault secrets, API keys, or the Telegram token. Refer to them by environment variable name or Key Vault reference. If a command would print a secret, do not run it. Scripts may load `local.settings.json` at runtime but must never print values. (`.claude/settings.json` denies some of these; do not try to work around the denials.)
2. The webhook must verify the `X-Telegram-Bot-Api-Secret-Token` header and silently ignore any chat id other than `ALLOWED_CHAT_ID`. Unauthorized requests get an empty 200, never an explanation. Web API requests need a valid session cookie; writes also need a matching `Origin`. The inbound email endpoint needs its own secret header.
3. Do not persist audio or screenshots. Receive, process, discard, all in memory. Raw email bodies and attachments are discarded after parsing too. The one exception is the owner's trace store (`falousi/trace.py`: the `traces` table and blob container), which keeps them, by the owner's choice (docs/DECISIONS.md, 2026-11-04).
4. Do not log transcripts, amounts, notes or any financial value. Log message ids, durations, status codes and error classes only. Set `httpx` and Azure SDK loggers to WARNING, because `httpx` puts the bot token in logged URLs. Never log an exception message from an HTTP call, only its class. Traces are not logs: the trace store keeps full content, but never a secret (known secret values scrubbed, allowlisted headers only, no login body) and never an outsider's content.
5. Model boundaries:
   - The voice/text parser, screenshot reader, SMS reader, email reader, and the two-step categorizer / tree-tidy calls (`categorize_entry`, `categorize_receipt_lines`, `fit_category`, `tidy_categories`) are closed: no tools, schema output only, validated with pydantic. Invalid parser/reader output becomes `unknown`; invalid categorizer/tidy output becomes empty.
   - The agent acts only through code-defined tools with validated arguments. It has no network or URL tool. It never receives raw emails or screenshots, only validated fields. Its write tools are full access to records, but every change goes to an audit log it cannot touch, with undo per run. It may only propose changes to the free-to-spend number and the monthly split.
   - The owner's own requests, from any channel (web chat, capture bar, Telegram text or voice), go to the chat, which may log, edit and delete entries, merge categories, keep notes and create proposals. Code makes it ask first when a change may not be what the owner meant (`tools.Guard`), and each reply that changed entries offers one-tap undo. External content (emails, SMS, screenshots, imports) only ever reaches a model as validated fields, never as a request.
   - Code does all money math. A model never computes a total, balance, gap or profit.
   - Model text is rendered as plain text, never as HTML or Markdown that can run or fetch anything.

### Azure
6. Work only inside the resource group `rg-falousi` (create it). Print each `az` command before running it. Never run `az group delete`, role-assignment deletes, or anything outside that resource group without asking.
7. Before creating anything that costs money, state the SKU and the expected monthly cost and wait for my OK.
8. Verify flags with `az <command> --help` or current Microsoft docs. The runbook is a sketch, not gospel.
9. Create the cost budget alert before creating the AI resource.
10. Prefer managed identity and RBAC for storage, and Key Vault references for secrets.

### Working agreements
11. Plan first, then work in small steps. After each slice: tests green, `ruff` clean, a short summary, a commit (conventional commits) on a branch for that slice. Stop and ask at every "Decision gate" in SPEC.md.
12. Write decisions and surprises into `docs/DECISIONS.md` as you go.
13. Pure logic (money math, month boundaries, budget, planner, profit and loss, CSV, commands, policy) needs unit tests. External APIs are mocked. Add an opt-in `pytest -m live` suite for real Foundry and Telegram calls.
14. If the owner is on Windows, detect the shell (PowerShell vs Git Bash/WSL) and use syntax for that shell. Do not mix them.
15. Keep dependencies minimal. Ask before adding any dependency not named above.
16. Real samples go in `tests/samples/raw/`, which you must not read. Read only masked copies from `tests/samples/masked/`. Eval output shows pass or fail per field, never the values.

## Commands
Run from the repo root in Git Bash. Add to this section as the project takes shape (run locally with `func start`, deploy).
- Set up: `uv venv --python 3.12 .venv && uv pip install -p .venv -r requirements-dev.txt`
- Tests: `.venv/Scripts/python.exe -m pytest` (needs Node: starts Azurite through `npx`, and the first run downloads it)
- Live tests (costs cents): `.venv/Scripts/python.exe -m pytest -m live`
- Gate G2 transcript: `PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe -m pytest tests/test_session.py::test_gate_g2_conversation -s`
- Lint: `.venv/Scripts/python.exe -m ruff check .`
- Restore a backup into empty storage: `.venv/Scripts/python.exe scripts/restore.py <backup.json>`
- Build the web app: `cd web && npm ci && npm run build`
- Deploy: push to `main` on GitHub (`AhmedDawoud3/falousi-bot`, private). The workflow tests, builds and deploys.
- Deploy by hand, after building the web app: `func azure functionapp publish func-falousi-<suffix> --python`
- Gate G1b tools: `scripts/mask_samples.py`, `scripts/eval_readers.py`
- Push secrets and settings after changing them: `.venv/Scripts/python.exe scripts/configure_app.py <subscription id>`
- Check the live app (messages the owner's chat): `.venv/Scripts/python.exe scripts/smoke_test.py https://<app>.azurewebsites.net`
- Parser eval (live, costs cents): `.venv/Scripts/python.exe scripts/eval_parser.py`
- Collect test voice notes (live): `.venv/Scripts/python.exe scripts/collect_audio.py`
- Gate G1 voice eval (live, costs cents): `.venv/Scripts/python.exe scripts/eval_stt.py`
- Pull eval cases saved from traces (asks for the web password): `.venv/Scripts/python.exe scripts/pull_evals.py https://<app>.azurewebsites.net`
- Run them (live, pass/fail per field only): `.venv/Scripts/python.exe scripts/eval_parser.py --private` and `scripts/eval_stt.py --private`

## Definition of done
See "Acceptance criteria" at the end of `SPEC.md`.
