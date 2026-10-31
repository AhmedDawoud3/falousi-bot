# falousi-bot: how to start

A Telegram bot that logs your free-spend expenses from Egyptian-Arabic voice notes and tells you how much of the month's free number is left. Built with Claude Code, hosted on Azure Functions, using your Foundry resource for speech-to-text and parsing.

Plan for one weekend. Read `SPEC.md` first (10 minutes), then follow the steps below.

## 1. Install
- Python 3.12, Git, Node.js (for Azurite: `npm i -g azurite`), [Azure Functions Core Tools v4](https://learn.microsoft.com/azure/azure-functions/functions-run-local), [Azure CLI](https://learn.microsoft.com/cli/azure/install-azure-cli), and Claude Code.
- `az login` in the same terminal you will start Claude Code from (Claude Code cannot do the browser login for you). Check with `az account show`.

## 2. Create the bot
1. In Telegram, talk to **@BotFather**: `/newbot`, pick a name and a username, copy the token.
2. Get your chat id: send `/start` to **@userinfobot** (this avoids putting your bot token in a URL).
3. Choose a long random string for the webhook secret (`openssl rand -hex 32`, or PowerShell: `-join ((48..57)+(97..102) | Get-Random -Count 48 | % {[char]$_})`).

## 3. Foundry details you need to have ready
- The OpenAI-compatible base URL of your Foundry resource and an API key.
- The deployment name of a **transcription** model (Whisper or gpt-4o-transcribe) and of a **chat** model that supports JSON-schema structured output. If you have no transcription deployment, tell Claude Code; the fallback is Azure AI Speech with `ar-EG`.

## 4. Fill in your secrets locally
Copy `local.settings.json.example` to `local.settings.json` and fill in the values yourself. This file is gitignored and Claude Code is configured not to read it. Do not paste keys into the chat.

## 5. Check Claude Code's guardrails
Copy this folder to your machine, open a terminal in it, run `claude`, then type `/permissions` and confirm the deny rules from `.claude/settings.json` are listed (reading `local.settings.json`, deleting the resource group, printing keys). If they are not, fix that before going on.

## 6. Kickoff prompt (paste this)
```
Read CLAUDE.md, SPEC.md, docs/AZURE_RUNBOOK.md and docs/TEST_PLAN.md.
Then:
1. Summarize your plan for Milestone 0 in at most 10 lines.
2. List anything in the spec you think is wrong, risky or missing.
3. Wait for my OK before running any command.
Do not touch Azure until Milestone 3. Stop at every Decision gate.
```

## 7. What you do during the build
- Record the 20 test voice notes (see `docs/TEST_PLAN.md`) before Gate G1.
- Decide when Claude Code asks about hosting plan and cost (runbook step 4).
- Run the last two steps of the Azure runbook yourself if you prefer to keep the bot token out of the session (secret set, `setWebhook`).
- Check the monthly budget alert exists before the first deploy.

## Files
- `CLAUDE.md`: standing instructions for Claude Code (stack, security and Azure rules).
- `SPEC.md`: what to build, exact bot messages, milestones, acceptance criteria.
- `prompts/parse_system.md`: the parser prompt and the Egyptian number dictionary.
- `docs/AZURE_RUNBOOK.md`: the `az` steps. `docs/TEST_PLAN.md`: STT and parser evaluation.
- `tests/fixtures/phrases.jsonl`: 34 spoken-phrase regression cases.
- `.claude/settings.json`: permission rules. `local.settings.json.example`: environment variables.
