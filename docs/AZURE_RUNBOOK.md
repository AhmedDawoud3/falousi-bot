# Azure runbook (a sketch: verify every flag against `az ... --help` and current Microsoft docs)

Goal: one resource group, a Function App, a storage account for Table Storage, a Key Vault for three secrets, a cost budget alert. Cheap and removable with one delete.

## Ground rules for Claude Code
- Print each command before running it. Work only in `rg-falousi`.
- The owner runs `az login` interactively before you start. Confirm with `az account show` that the right subscription is active and ask if several exist.
- Never echo secrets. Read them from environment variables the owner has set in the shell, or let the owner run the `az keyvault secret set` commands themselves. Do not run `az keyvault secret show/list`, or any `... keys list` command that prints keys.
- Names with global scope (storage, Key Vault, Function App) need a unique suffix. Use a short random suffix and record the final names in `docs/DECISIONS.md`.
- Before step 4, state the hosting plan, its pricing model and the expected monthly cost, and wait for approval.

## 0. Preconditions
```bash
az account show -o table
az extension list -o table            # install extensions only if a command asks for one
func --version                         # Azure Functions Core Tools v4
```
Find the region of the owner's Foundry resource and use the same region for the Function App if the plan is available there:
```bash
az cognitiveservices account list -o table
az functionapp list-runtimes --os linux -o table        # confirm Python 3.12 is listed
```

## 1. Resource group
```bash
RG=rg-falousi
LOC=<region of the Foundry resource, or the nearest supported region>
az group create -n $RG -l $LOC --tags app=falousi
```

## 2. Storage account and tables
```bash
ST=stfalousi<suffix>
az storage account create -n $ST -g $RG -l $LOC --sku Standard_LRS \
  --allow-blob-public-access false --min-tls-version TLS1_2
# create tables with identity-based auth (the owner needs "Storage Table Data Contributor" on the account)
az storage table create --account-name $ST --name expenses --auth-mode login
az storage table create --account-name $ST --name state --auth-mode login
```

## 3. Key Vault (RBAC mode)
```bash
KV=kv-falousi-<suffix>
az keyvault create -n $KV -g $RG -l $LOC --enable-rbac-authorization true
# give the OWNER permission to write secrets (scope = the vault id)
az role assignment create --assignee <owner object id> --role "Key Vault Secrets Officer" --scope <vault id>
```

## 4. Function App (hosting plan: ask first)
Prefer the Flex Consumption plan if it is available in the region (Microsoft's current recommendation for new apps; verify). Otherwise a Consumption plan. Python 3.12, Linux.
```bash
FN=func-falousi-<suffix>
az functionapp create -g $RG -n $FN --storage-account $ST \
  --flexconsumption-location $LOC --runtime python --runtime-version 3.12
# Flex Consumption has its own deployment-storage and identity requirements: follow the current docs.
az functionapp identity assign -g $RG -n $FN       # system-assigned managed identity
```

## 5. RBAC for the Function App's identity
```bash
PRINCIPAL=$(az functionapp identity show -g $RG -n $FN --query principalId -o tsv)
az role assignment create --assignee $PRINCIPAL --role "Storage Table Data Contributor" --scope <storage id>
az role assignment create --assignee $PRINCIPAL --role "Key Vault Secrets User" --scope <vault id>
```
Role assignments can take a few minutes to propagate. If the app gets 403s right after this step, wait and retry before changing anything.

## 6. Secrets
The owner sets three values in Key Vault: `telegram-bot-token`, `telegram-webhook-secret` (a long random string; generate it with `openssl rand -hex 32` or PowerShell), `foundry-api-key`. Use `az keyvault secret set --vault-name $KV --name <name> --value "$VAR"` from a variable, never a literal.

## 7. App settings (Key Vault references for secrets)
```bash
az functionapp config appsettings set -g $RG -n $FN --settings \
  TELEGRAM_BOT_TOKEN="@Microsoft.KeyVault(SecretUri=https://$KV.vault.azure.net/secrets/telegram-bot-token/)" \
  TELEGRAM_WEBHOOK_SECRET="@Microsoft.KeyVault(SecretUri=https://$KV.vault.azure.net/secrets/telegram-webhook-secret/)" \
  FOUNDRY_API_KEY="@Microsoft.KeyVault(SecretUri=https://$KV.vault.azure.net/secrets/foundry-api-key/)" \
  TABLES_ACCOUNT_URL="https://$ST.table.core.windows.net" \
  ALLOWED_CHAT_ID=<owner chat id> FOUNDRY_BASE_URL=<from owner> TRANSCRIBE_DEPLOYMENT=<from owner> PARSE_DEPLOYMENT=<from owner> \
  MONTHLY_FREE_BUDGET_DEFAULT=8000 CONFIRM_AMOUNT_THRESHOLD=2000 MAX_VOICE_SECONDS=60 DAILY_VOICE_LIMIT=60 TIMEZONE=Africa/Cairo
```
Confirm in the portal or with `az functionapp config appsettings list` that Key Vault references show as resolved (without printing the values).

## 8. Deploy and webhook
```bash
func azure functionapp publish $FN
```
Set the Telegram webhook with the secret token and only the `message` update type. Do this with the token read from the environment, never typed into the command in clear text in a transcript:
```bash
curl -s "https://api.telegram.org/bot${TELEGRAM_BOT_TOKEN}/setWebhook" \
  -d "url=https://${FN}.azurewebsites.net/api/telegram" \
  -d "secret_token=${TELEGRAM_WEBHOOK_SECRET}" \
  -d 'allowed_updates=["message"]'
```
(The owner may prefer to run this one themselves so the token never enters the session.) Verify with `getWebhookInfo` and check `last_error_message` is empty.

## 9. Cost guard (before first deploy)
Create a monthly budget with email alerts at 50%, 80% and 100% of a small amount the owner chooses (suggest the equivalent of USD 5), either with `az consumption budget create` (verify syntax) or in the portal. Also set an Application Insights daily cap if App Insights is enabled.

## 10. Smoke test
Owner sends a real voice note. Check Function logs for status codes (no content). Test: wrong secret header (expect empty 200 and no writes), other chat id (same).

## Teardown (write this into docs/TEARDOWN.md; only the owner runs it)
Delete the Telegram webhook (`deleteWebhook`), then `az group delete -n rg-falousi`. Rotate or revoke the Foundry key if it was shared anywhere else.
