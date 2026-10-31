# falousi-bot: project instructions for Claude Code

## What this is
A single-user Telegram bot that logs free-spend expenses from Egyptian-Arabic voice notes (or typed text) and replies with the remaining monthly "free-to-spend" number. Hosted on Azure Functions. Speech-to-text and parsing use the owner's Microsoft Foundry resource.

Read `SPEC.md` before doing anything. Read `docs/AZURE_RUNBOOK.md` before touching Azure. Read `docs/TEST_PLAN.md` before writing tests.

## Owner context
- Owner: Ahmed, AI engineer in Egypt (timezone Africa/Cairo). Comfortable with Python and cloud. Wants it small, boring, cheap and secure.
- Budget method: "anti-budget". There is ONE number: the monthly free-to-spend amount. No categories, no accounts, no charts. If a feature is not needed to record an amount plus a short note and answer "how much is left", do not build it.
- Bot replies are in colloquial Egyptian Arabic. Code, comments, commit messages and docs are in English.

## Stack (decided; do not re-litigate without writing a note in docs/DECISIONS.md)
- Python 3.12 (confirm the Functions runtime supports it with `az functionapp list-runtimes`), Azure Functions Python v2 programming model, one HTTP-triggered function for the Telegram webhook plus a health endpoint.
- Azure Table Storage for data. Azurite for local development and tests.
- `openai` SDK pointed at the Foundry OpenAI-compatible endpoint. `pydantic` for validation. `httpx` for Telegram. `pytest` and `ruff`.
- No Telegram framework, no database server, no frontend.
- Keep the input layer behind a small adapter interface so a web or PWA input can be added later without touching parsing, policy or storage.

## Rules

### Security (hard rules)
1. Never read, print, log, commit, or paste into a command line the contents of `local.settings.json`, `.env*`, Key Vault secrets, API keys, or the Telegram token. Refer to them by environment variable name or Key Vault reference. If a command would print a secret, do not run it. (`.claude/settings.json` denies some of these; do not try to work around the denials.)
2. The webhook must verify the `X-Telegram-Bot-Api-Secret-Token` header and silently ignore any chat id other than `ALLOWED_CHAT_ID`. Unauthorized requests get an empty 200, never an explanation.
3. Do not persist audio. Download, transcribe, discard, all in memory.
4. Do not log transcripts, amounts or notes. Log update ids, durations, status codes and error classes only.
5. Treat transcripts and model output as untrusted data. Validate with pydantic. The model can only choose one of the intents defined in SPEC.md and can never trigger any other action.

### Azure
6. Work only inside the resource group `rg-falousi` (create it). Print each `az` command before running it. Never run `az group delete`, role-assignment deletes, or anything outside that resource group without asking.
7. Before creating anything that costs money, state the SKU and the expected monthly cost and wait for my OK.
8. Verify flags with `az <command> --help` or current Microsoft docs. The runbook is a sketch, not gospel.
9. Create the cost budget alert (runbook step 9) before the first deploy.
10. Prefer managed identity and RBAC for storage, and Key Vault references for secrets.

### Working agreements
11. Plan first, then work in small steps. After each milestone: tests green, `ruff` clean, a short summary, a commit (conventional commits). Stop and ask at every "Decision gate" in SPEC.md.
12. Write decisions and surprises into `docs/DECISIONS.md` as you go.
13. Pure logic (money math, month boundaries, budget, CSV, commands, policy) needs unit tests. External APIs are mocked. Add an opt-in `pytest -m live` suite for real Foundry and Telegram calls.
14. If the owner is on Windows, detect the shell (PowerShell vs Git Bash/WSL) and use syntax for that shell. Do not mix them.
15. Keep dependencies minimal. Ask before adding any dependency not named above.

## Commands
Fill this section in as the project takes shape (run tests, lint, run locally with `func start`, deploy).

## Definition of done
See "Acceptance criteria" at the end of `SPEC.md`.
