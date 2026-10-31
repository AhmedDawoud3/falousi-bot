# falousi-bot: how to start

A personal finance web app with a Telegram port. It logs your money from Egyptian-Arabic voice notes, plans purchases with money set aside, tracks Thndr, and runs an AI coach. Built with Claude Code, hosted on Azure Functions, using a Foundry resource for speech-to-text, parsing and analysis.

Expect several weekends. Read `SPEC.md` first, then follow the steps below.

## 1. Install
- Python 3.12 (`uv python install 3.12`), Git, Node.js, [Azure Functions Core Tools v4](https://learn.microsoft.com/azure/azure-functions/functions-run-local) and Azurite (`npm i -g azure-functions-core-tools@4 azurite`), [Azure CLI](https://learn.microsoft.com/cli/azure/install-azure-cli), and Claude Code.
- `az login` in the same terminal you will start Claude Code from (Claude Code cannot do the browser login for you). Check with `az account show`.

## 2. Create the bot
1. In Telegram, talk to **@BotFather**: `/newbot`, pick a name and a username, copy the token.
2. Get your chat id: send `/start` to **@userinfobot** (this avoids putting your bot token in a URL).
3. Generate each random secret (webhook, web session, inbound email) with `python -c "import secrets; print(secrets.token_hex(32))"`.
4. Turn on Telegram two-step verification. Your Telegram account is the key to the web app login.

## 3. Foundry details
No existing Foundry account could host a transcription model, so the project creates its own AI resource in `rg-falousi` (runbook part 1). After that, copy its endpoint and key from the portal into your local settings.

## 4. Fill in your secrets locally
Copy `local.settings.json.example` to `local.settings.json` and fill in the values yourself. This file is gitignored and Claude Code is configured not to read it. Scripts load it at runtime and never print values. Do not paste keys into the chat.

## 5. Check Claude Code's guardrails
Open a terminal in this folder, run `claude`, then type `/permissions` and confirm the deny rules from `.claude/settings.json` are listed (reading `local.settings.json` and raw samples, deleting the resource group, printing keys). If they are not, fix that before going on.

## 6. What you do during the build
- Record the 20 test voice notes (see `docs/TEST_PLAN.md`) before Gate G1.
- Approve each Azure cost when Claude Code quotes it.
- Run the secret-setting steps of the runbook yourself if you prefer to keep them out of the session (secret set, `setWebhook`).
- Put real Thndr emails and screenshots in `tests/samples/raw/` before Gate G1b.
- Paste the Apps Script into your Google account in slice S4.

## Files
- `CLAUDE.md`: standing instructions for Claude Code (stack, security and Azure rules).
- `SPEC.md`: what to build, exact bot messages, slices, gates, acceptance criteria.
- `prompts/parse_system.md`: the parser prompt and the Egyptian number dictionary.
- `docs/AZURE_RUNBOOK.md`: the `az` steps. `docs/TEST_PLAN.md`: evaluations and tests. `docs/DECISIONS.md`: why things are this way.
- `tests/fixtures/phrases.jsonl`: spoken-phrase regression cases.
- `.claude/settings.json`: permission rules. `local.settings.json.example`: environment variables.
- `private/` (gitignored): your personal numbers and money plan. Never commit it.
