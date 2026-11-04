# Teardown

This removes everything Falousi created. Only the owner runs it, and it can't be undone. Take the latest backup file from your Telegram chat first if you want to keep your data.

1. **Stop Telegram calling the app.** With your token in a variable, not typed into the command:
   ```bash
   curl -s "https://api.telegram.org/bot${TELEGRAM_BOT_TOKEN}/deleteWebhook"
   ```
2. **Stop the mail forwarder,** if you installed it. Go to script.google.com, open the project, and delete its time trigger.
3. **Delete everything in Azure.** This removes the Function App, storage, Key Vault, logs and the AI resource, so the AI key dies with it:
   ```bash
   az group delete -n rg-falousi
   ```
4. **Optional:** Key Vault names stay reserved for 90 days after deletion. To free the name sooner:
   ```bash
   az keyvault purge -n kv-falousi-<suffix>
   ```

The budget alert and the GitHub deploy identity live in the resource group, so they go with it. Delete the GitHub repository yourself if you want it gone too. The Telegram bot itself stays until you delete it through BotFather.
