# falousi-bot: rules for coding agents

This file is the single source of project rules. `CLAUDE.md` only imports it (`@AGENTS.md`).
Nothing about this project may live only in an agent's private memory.

Read `SPEC.md` before doing anything. Read [docs/DESIGN.md](docs/DESIGN.md) and
[docs/PRODUCT.md](docs/PRODUCT.md) for what is being built and why. Read
[docs/AZURE_RUNBOOK.md](docs/AZURE_RUNBOOK.md) before touching Azure. Read
[docs/TEST_PLAN.md](docs/TEST_PLAN.md) before writing tests. Read
[docs/DECISIONS.md](docs/DECISIONS.md) for why things are the way they are.

## Owner context

- Owner: Ahmed, AI engineer in Egypt (timezone Africa/Cairo). Comfortable with Python and cloud.
- Budget method: one headline monthly free-to-spend number that the owner sets. The owner is never
  asked for a category or any extra field to log an expense: amount plus a short note is enough,
  and logging must stay under 5 seconds. Categories, limits, and analysis are derived silently.
- Private facts (income, plans, balances, health) live only in `private/`, which is gitignored.
  Never copy them into tracked files, fixtures, commit messages, or logs.
- Telegram replies are in colloquial Egyptian Arabic. The web app has an Arabic/English toggle.
  Code, comments, commit messages, and docs are in English.

## Stack & layout

- Python 3.12, Azure Functions Python v2 programming model on Flex Consumption (`function_app.py`
  at repo root): HTTP (Telegram webhook, web API, inbound email, static web files, health), timer,
  and queue triggers in one Function App.
- Azure Table Storage & Blob Storage (`falousi/trace.py`) for data. Azurite via `npx` for local
  development and tests.
- OpenAI SDK (`openai`) pointed at the Microsoft Foundry OpenAI-compatible endpoint, `langgraph`
  for multi-step workflows, `pydantic` for schema validation, `Jinja2` + `PyYAML` for templates,
  and `httpx` for Telegram + speech-to-text (MAI-Transcribe-2 via Speech file API).
- React + Vite + Tailwind in `web/`, organized by feature under `web/src/` (`app/`, `ui/`, `i18n/`,
  `api/`, `home/`, `entries/`, `categories/`, `charts/`, `planner/`, `investments/`, `traces/`,
  `settings/`, `chat/`, `inbox/`, `import/`, `people/`). Build output in `web/dist/` is served by
  the Function App (`index-*.js` main chunk must stay under 350 KB).
- Backend in `falousi/`: small domain/storage/port modules at root (`money.py`, `dates.py`,
  `policy.py`, `receipts.py`, `sms_rules.py`, `prices.py`, `investments.py`, `store.py`,
  `audit.py`, `export.py`, `trace.py`, `telegram.py`, `net.py`, `messages.py`) and feature
  subpackages (`falousi/llm/`, `falousi/capture/`, `falousi/categories/`, `falousi/agent/`,
  `falousi/planner/`, `falousi/core/`, `falousi/api/`). Keep `falousi/__init__.py` free of heavy
  imports so cold start stays under 350 ms.
- Pure logic imports nothing from Telegram, HTTP/Web API, or Azure Functions.

## Commands

Run through `just` (PowerShell on Windows):

- `just check`: lint, type check, and tests (`ruff`, `biome`, `ty`, `pytest`). Must pass before
  every commit.
- `just lint`: `.venv/Scripts/ruff.exe format --check .`, `ruff check .`, and `npm --prefix web run lint`.
- `just format`: apply `ruff format .`, `ruff check --fix .`, and Biome fixes.
- `just typecheck`: `.venv/Scripts/ty.exe check falousi function_app.py`.
- `just test`: `.venv/Scripts/python.exe -m pytest`.
- `just build-web`: `npm --prefix web run build`.
- `just quality`: `.venv/Scripts/python.exe scripts/crap.py --min 10 --dup 0.8`.
- `just eval-categories`: `.venv/Scripts/python.exe scripts/eval_categorizer.py --offline`.

Live/ops scripts (run manually when deploying or evaluating real endpoints):

- Live tests (costs cents): `.venv/Scripts/python.exe -m pytest -m live`
- Gate G2 transcript: `PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe -m pytest tests/agent/test_session.py::test_gate_g2_conversation -s`
- Parser / STT evals (live): `scripts/eval_parser.py`, `scripts/eval_stt.py`, `scripts/eval_readers.py`, `scripts/collect_audio.py`, `scripts/mask_samples.py`, `scripts/pull_evals.py`
- Ops: `scripts/restore.py`, `scripts/configure_app.py`, `scripts/smoke_test.py`
- Deploy: push to `main` on GitHub (`AhmedDawoud3/falousi-bot`, private) after full checks.

## Code rules

- Money is ALWAYS stored and computed as integer piasters (`*_pt`) using `falousi/money.py`.
  Models NEVER compute totals, balances, gaps, or profits.
- Pydantic models belong at validation boundaries only: LLM structured output schemas
  (`capture/schemas.py`, `categories/schemas.py`, `agent/schemas.py`, `llm/`) and API request
  validation. Pure domain logic operates on simple dicts/dataclasses/integers.
- Business logic (money math, dates, policy, receipt math, SMS matching, planner projections,
  category rules & analytics) lives in pure functions testable without network or Azure mocks.
- Python: `ruff format`, line length 100, double quotes; strict lint rules in `pyproject.toml`;
  all library/app functions annotated; `ty check falousi function_app.py` must pass. No
  `# type: ignore` and no `# noqa` without a specific code and brief reason on the same line.
- Frontend: `@biomejs/biome` formatting & linting (line length 100, 2 spaces). Keep UI modules
  clean, single-purpose, and focused.
- **Keep files small and follow SOLID**: split modules and React components before they grow large
  (~300-350 lines soft ceiling). Separate transport, state/routing, business math, and prompts.
- Add a new dependency only when a few lines of own code cannot do the job, and ask first.

## AI system rules

- All LLM prompts live in YAML files under `<feature>/prompts/*.yml` (never inline multi-line prompt
  strings in `.py` files).
- Render prompts exclusively through `falousi.llm.prompts` using Jinja2
  `SandboxedEnvironment(undefined=StrictUndefined)` so missing template variables fail loudly. Use
  `{% include ... %}` for shared rules/partials and XML-style delimiters (`<examples>`,
  `<critique_feedback>`, `<validation_error>`) around data/feedback blocks.
- Shared LLM runtime primitives live in `falousi/llm/` (`prompts.py`, `refusal.py`, `factory.py`,
  `structured.py`, `usage.py`, `translate.py`): single refusal detection (`ContentRefusedError`),
  validated retry feedback on schema validation failure (`<validation_error>`), and per-call
  usage/trace attribution.
- Multi-step AI workflows (`falousi/categories/` and `falousi/agent/`) follow the LangGraph layout:
  `state.py`, `schemas.py`, `routing.py`, `graph.py`, `nodes/*.py`, `prompts/*.yml`.
- Every YAML prompt file must have a unit test in `tests/test_llm_prompts.py` proving it loads and
  renders cleanly with `StrictUndefined`.

## Working method (ub-mode)

Every change, in this order:

1. **Make it work**: Get the data shape right before the logic. Write tests first or alongside the
   change. Smallest clean slice that passes. One decision lives in one place. When a requirement does
   not fit, adapt the design cleanly instead of bolting on special cases.
2. **Make it right**: Keep functions under CRAP 10 and remove duplicated blocks scoring >= 0.8
   (`just quality`). Delete dead code and obsolete helpers as soon as callers move. Refactor only
   with behavior pinned by tests.
3. **Practice**: Append significant architectural decisions to `docs/DECISIONS.md` and task entries
   to `docs/LOG.md` (newest at bottom). Make small ordered Conventional Commits (`feat(scope): ...`,
   `fix(scope): ...`, `refactor(scope): ...`, `chore(scope): ...`) with a Why/What/Proof body and NO
   `Co-Authored-By` or AI attribution lines.

## Security & Azure (hard rules)

1. Never read, print, log, commit, or paste into a command line the contents of `local.settings.json`,
   `.env*`, Key Vault secrets, API keys, or the Telegram token. Refer to them by env var name or Key
   Vault reference only. (`.claude/settings.json` denies some of these; never work around denials.)
2. Webhook must verify `X-Telegram-Bot-Api-Secret-Token` and silently ignore any chat id other than
   `ALLOWED_CHAT_ID` (empty 200, never an explanation). Web API requires a valid session cookie;
   writes also require a matching `Origin`. Inbound email/SMS endpoints require their secret headers.
3. Do not persist raw audio, screenshots, email bodies, or attachments. Receive, process, discard in
   memory. Exception: the owner's trace store (`falousi/trace.py`) keeps trace artifacts with known
   secrets scrubbed, allowlisted headers only, no login body, and never an outsider's content.
4. Do not log transcripts, amounts, notes, or financial values in application logs. Log message ids,
   durations, status codes, and error classes only. Keep `httpx`, `httpcore`, `openai`, and `azure`
   loggers at `WARNING`.
5. **Model boundaries**:
   - Parsers (`parse_text`), readers (`read_screenshot`, `read_sms`, `read_email`, `read_mapping`),
     and categorizer taxonomy nodes are closed: no arbitrary tools, strict Pydantic schema output
     only. Invalid parser/reader output becomes `unknown`; invalid categorizer output falls back
     safely.
   - The Coach/Chat agent acts only through code-defined validated tools (no network/URL tool, never
     sees raw emails/screenshots). Every mutation goes to an immutable audit log with per-run undo.
     Accounts, goals, the free-to-spend number, monthly split, and profile stay proposals.
   - Owner requests from any channel (web chat, capture bar, Telegram text/voice) go to chat, which
     guards risky mutations (`AskFirst` / `Guard`) and offers one-tap undo. External content only
     ever reaches a model as validated fields, never as instructions.
   - Model text is rendered as plain text, never unsafe HTML/Markdown that can execute scripts or
     fetch remote resources.
6. **Azure (`rg-falousi`)**: work only inside resource group `rg-falousi`. Print each `az` command
   before running it. Never delete resource groups or role assignments, and never create billable
   resources without stating SKU and expected monthly cost and waiting for owner OK. Prefer managed
   identity, RBAC for storage, and Key Vault references for secrets.
7. Real user samples go in `tests/samples/raw/` (never read by agents); read only masked copies in
   `tests/samples/masked/`. Eval output prints pass/fail per field, never sample values.
