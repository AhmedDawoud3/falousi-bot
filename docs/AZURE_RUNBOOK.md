# Azure runbook (a sketch: verify every flag against `az ... --help` and current Microsoft docs)

Goal: one resource group holding everything: an AI resource, a Function App, a storage account, a Key Vault for secrets, and a cost budget alert. Removable with one delete. Part 1 happens in slice S0, part 2 after Gate G2.

## Ground rules for Claude Code
- Print each command before running it. Work only in `rg-falousi`.
- The owner runs `az login` interactively before you start. Confirm with `az account show` that the right subscription is active and ask if several exist.
- Never echo secrets. Read them from environment variables the owner has set in the shell, or let the owner run the `az keyvault secret set` commands themselves. Do not run `az keyvault secret show/list`, or any `... keys list` command that prints keys.
- Names with global scope (AI resource, storage, Key Vault, Function App) need a unique suffix. Use a short random suffix and record the final names in `docs/DECISIONS.md`.
- Before creating anything that costs money, state the SKU and expected monthly cost and wait for approval.

Region: `swedencentral` for everything. It offers the transcription models, the chat models and Flex Consumption.

## Part 1: AI (slice S0)

### 1. Resource group
```bash
RG=rg-falousi
LOC=swedencentral
az group create -n $RG -l $LOC --tags app=falousi
```

### 2. Cost guard
Create a monthly budget on the resource group for USD 85 (AI cap of 75 plus hosting), with email alerts at 50%, 80% and 100%, using `az rest` against `Microsoft.Consumption/budgets` or the portal; `az consumption budget create` has no notifications option. The consumption API returned empty prices on this subscription, so whether alerts fire is unproven until spend appears. The hard cap in code still applies.

### 3. AI resource and deployments
```bash
AI=ai-falousi-<suffix>
az cognitiveservices account create -n $AI -g $RG -l $LOC --kind AIServices --sku S0 --custom-domain $AI
az cognitiveservices model list -l $LOC -o table        # confirm current versions and SKUs first
az cognitiveservices account deployment create -g $RG -n $AI --deployment-name transcribe \
  --model-name gpt-transcribe --model-version <version> --model-format OpenAI --sku-name GlobalStandard --sku-capacity <n>
az cognitiveservices account deployment create -g $RG -n $AI --deployment-name parse \
  --model-name gpt-6.1-sol --model-version <version> --model-format OpenAI --sku-name DataZoneStandard --sku-capacity <n>
```
MAI-Transcribe-2, the live speech-to-text model, needs no deployment. `transcribe` is a spare in case that preview service changes. The analysis and vision deployments are created in the slices that need them, after a price check. Prefer `DataZoneStandard` (EU) where quota exists, since this is financial data; check with `az cognitiveservices usage list -l $LOC`. Part 1 is done: see `docs/DECISIONS.md` for the real names.

The owner copies the endpoint and key from the portal into `local.settings.json`. Do not run `az cognitiveservices account keys list`.

## Part 2: Hosting (after Gate G2)
Done on 2026-10-31. The real names and the differences from this sketch are in `docs/DECISIONS.md`. In short: create the deployment container and a log workspace inside the group first, `scripts/configure_app.py` replaces steps 9 and 10, and `scripts/set_webhook.py` and `scripts/smoke_test.py` replace the `curl` in steps 11 and 12.

### 4. Preconditions
```bash
az account show -o table
func --version                         # Azure Functions Core Tools v4
az functionapp list-flexconsumption-runtimes -l $LOC --runtime python -o table        # confirm Python 3.12 is listed
```

### 5. Storage account, tables and queue
```bash
ST=stfalousi<suffix>
az storage account create -n $ST -g $RG -l $LOC --sku Standard_LRS \
  --allow-blob-public-access false --min-tls-version TLS1_2
# the owner needs "Storage Table Data Contributor" and "Storage Queue Data Contributor" on the account
for t in transactions accounts trades valuations goals plans paths categories people agentruns audit proposals agentnotes state shares; do
  az storage table create --account-name $ST --name $t --auth-mode login
done
az storage queue create --account-name $ST --name work --auth-mode login
# traces: an index table and a private blob container (docs/DECISIONS.md, 2026-11-04). container-rm needs no data role.
az storage table create --account-name $ST --name traces --auth-mode login
az storage table create --account-name $ST --name evalcases --auth-mode login
# the web chat's conversation (docs/DECISIONS.md, 2026-11-05)
az storage table create --account-name $ST --name chat --auth-mode login
# applied income splits, income budget mode (docs/DECISIONS.md, 2026-11-05)
az storage table create --account-name $ST --name allocations --auth-mode login
# lessons from the owner's corrections, fed to the readers (docs/DECISIONS.md, 2026-11-05)
az storage table create --account-name $ST --name lessons --auth-mode login
# deterministic categorization rules v2 (docs/DECISIONS.md, 2026-11-28)
az storage table create --account-name $ST --name catrules --auth-mode login
# multi-user accounts and bidirectional friends graph (docs/DECISIONS.md, 2026-11-29)
az storage table create --account-name $ST --name users --auth-mode login
az storage table create --account-name $ST --name friends --auth-mode login
# unified memory rules for note/merchant/category/kind recall (auto-created on first use if absent; docs/DECISIONS.md, 2026-12-21)
az storage table create --account-name $ST --name memories --auth-mode login
az storage container-rm create --storage-account $ST -g $RG --name traces --public-access off
```
Table names cannot contain underscores, so map `agent_runs` to `agentruns`, and so on, in code.

### 6. Key Vault (RBAC mode)
```bash
KV=kv-falousi-<suffix>
az keyvault create -n $KV -g $RG -l $LOC --enable-rbac-authorization true
# give the OWNER permission to write secrets (scope = the vault id)
az role assignment create --assignee <owner object id> --role "Key Vault Secrets Officer" --scope <vault id>
```

### 7. Function App
Flex Consumption, Python 3.12, Linux. The owner chose one always-ready instance after the cold start was measured: `az functionapp scale config always-ready set -g $RG -n $FN --settings http=1`.
```bash
FN=func-falousi-<suffix>
az functionapp create -g $RG -n $FN --storage-account $ST \
  --flexconsumption-location $LOC --runtime python --runtime-version 3.12
# Flex Consumption has its own deployment-storage and identity requirements: follow the current docs.
az functionapp identity assign -g $RG -n $FN       # system-assigned managed identity
```

### 8. RBAC for the Function App's identity
```bash
PRINCIPAL=$(az functionapp identity show -g $RG -n $FN --query principalId -o tsv)
az role assignment create --assignee $PRINCIPAL --role "Storage Table Data Contributor" --scope <storage id>
az role assignment create --assignee $PRINCIPAL --role "Storage Queue Data Contributor" --scope <storage id>
az role assignment create --assignee $PRINCIPAL --role "Key Vault Secrets User" --scope <vault id>
# traces write blobs: Flex deployment already gives the identity Blob Data Owner and Contributor (checked 2026-11-04)
```
Role assignments can take a few minutes to propagate. If the app gets 403s right after this step, wait and retry before changing anything.

### 9. Secrets
The owner sets five values in Key Vault: `telegram-bot-token`, `telegram-webhook-secret`, `web-session-secret`, `inbound-email-secret`, `foundry-api-key`. Generate random ones with `python -c "import secrets; print(secrets.token_hex(32))"`. Use `az keyvault secret set --vault-name $KV --name <name> --value "$VAR"` from a variable, never a literal.

### 10. App settings (Key Vault references for secrets)
```bash
az functionapp config appsettings set -g $RG -n $FN --settings \
  TELEGRAM_BOT_TOKEN="@Microsoft.KeyVault(SecretUri=https://$KV.vault.azure.net/secrets/telegram-bot-token/)" \
  TELEGRAM_WEBHOOK_SECRET="@Microsoft.KeyVault(SecretUri=https://$KV.vault.azure.net/secrets/telegram-webhook-secret/)" \
  WEB_SESSION_SECRET="@Microsoft.KeyVault(SecretUri=https://$KV.vault.azure.net/secrets/web-session-secret/)" \
  INBOUND_EMAIL_SECRET="@Microsoft.KeyVault(SecretUri=https://$KV.vault.azure.net/secrets/inbound-email-secret/)" \
  FOUNDRY_API_KEY="@Microsoft.KeyVault(SecretUri=https://$KV.vault.azure.net/secrets/foundry-api-key/)" \
  TABLES_ACCOUNT_URL="https://$ST.table.core.windows.net" WEB_BASE_URL="https://$FN.azurewebsites.net" \
  ALLOWED_CHAT_ID=<owner chat id> FOUNDRY_BASE_URL=<verified> PARSE_DEPLOYMENT=parse \
  ANALYSIS_DEPLOYMENT=<picked> VISION_DEPLOYMENT=<picked> \
  MONTHLY_FREE_BUDGET_DEFAULT=8000 CONFIRM_AMOUNT_THRESHOLD=2000 MAX_VOICE_SECONDS=60 DAILY_VOICE_LIMIT=60 \
  AI_MONTHLY_CAP_USD=75 AGENT_MAX_STEPS=20 AGENT_EVERY_N_ENTRIES=20 AGENT_MAX_MESSAGES_PER_DAY=3 TIMEZONE=Africa/Cairo
```
Confirm in the portal or with `az functionapp config appsettings list` that Key Vault references show as resolved (without printing the values). Set an Application Insights daily cap if App Insights is enabled.

### 11. Deploy and webhook
Build the web app first, then publish. Keep `.funcignore` excluding `tests/`, `private/`, `local.settings.json`, `node_modules/` and `web/src/`.
```bash
func azure functionapp publish $FN
```
Set the Telegram webhook with the secret token, only the `message` update type, and one connection at a time. Do this with the token read from the environment, never typed into the command in clear text in a transcript:
```bash
curl -s "https://api.telegram.org/bot${TELEGRAM_BOT_TOKEN}/setWebhook" \
  -d "url=https://${FN}.azurewebsites.net/api/telegram" \
  -d "secret_token=${TELEGRAM_WEBHOOK_SECRET}" \
  -d "max_connections=1" \
  -d 'allowed_updates=["message"]'
```
(The owner may prefer to run this one themselves so the token never enters the session.) Verify with `getWebhookInfo` and check `last_error_message` is empty.

### 12. Smoke test
Owner sends a real voice note. Check Function logs for status codes (no content). Test: wrong secret header (expect empty 200 and no writes), other chat id (same). Then measure the cold start after 30 minutes idle and report it with the exact always-on price.

### 13. Apps Script (slice S4, owner runs it)
The owner pastes `scripts/thndr_forward.gs` into script.google.com in their own Google account, sets `INBOUND_URL` and `INBOUND_SECRET` in Script Properties, adds a time trigger, and authorizes it once.

## Reinstall from a backup

To rebuild the app into fresh infrastructure from a `falousi-backup-*.json.gz` (or legacy `.json`) file:
1. Provision the resource group, storage account, empty tables (`PARTITIONS`), Key Vault, and Function App (steps 1–8 above), then deploy the code (`git push origin main` or `func azure functionapp publish $FN`).
2. Re-enter the five secrets in Key Vault (`telegram-bot-token`, `telegram-webhook-secret`, `web-session-secret`, `inbound-email-secret`, `foundry-api-key`) and `web-password-hash` / `WEB_PASSWORD_HASH`, by name only without logging values.
3. Review the non-secret `settings` shown after uploading the backup (deployment names, `ALLOWED_CHAT_ID`, `WEB_BASE_URL`, `FOUNDRY_BASE_URL`, feature flags, agent limits) and set them via `scripts/configure_app.py`.
4. Set the Telegram webhook (`scripts/set_webhook.py` or step 11 above) and verify `getWebhookInfo`.
5. Restore into the empty storage:
   - Either open the web app (Home shows **Restore from backup** when empty) and upload the `.json.gz` or `.json` file,
   - Or send `falousi-backup-*.json.gz` to the Telegram bot from `ALLOWED_CHAT_ID` and tap confirm (storage must be empty),
   - Or locally into Azurite: `python scripts/restore.py path/to/falousi-backup-YYYY-MM-DD.json.gz`.
6. Verify health and routes with `.venv/Scripts/python.exe scripts/smoke_test.py https://$FN.azurewebsites.net`.

## Teardown (write this into docs/TEARDOWN.md; only the owner runs it)
Delete the Telegram webhook (`deleteWebhook`), remove the Apps Script trigger, then `az group delete -n rg-falousi`. That removes the AI resource, so its key dies with it.
