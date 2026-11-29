"""Push secrets to Key Vault and settings to the Function App. Prints names only, never values.

Reads local.settings.json and signs in through the Azure CLI. It talks REST, so no secret reaches a command line.
Safe to run again after rotating a secret. Usage: python scripts/configure_app.py <subscription id>
"""

import os
import sys

import httpx
from azure.identity import AzureCliCredential
from common import load_settings, run


def _require_env(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        raise SystemExit(f"Missing required setting: {name}")
    return value


def resource_group() -> str:
    return os.environ.get("AZURE_RESOURCE_GROUP", "").strip() or "rg-falousi"


def vault_name() -> str:
    return _require_env("AZURE_KEYVAULT_NAME")


def function_app_name() -> str:
    return _require_env("AZURE_FUNCTIONAPP_NAME")


def storage_account() -> str:
    account = os.environ.get("AZURE_STORAGE_ACCOUNT", "").strip()
    if account:
        return account
    url = os.environ.get("TABLES_ACCOUNT_URL", "").strip()
    if url.startswith("https://") and ".table." in url:
        return url.removeprefix("https://").split(".table.", 1)[0]
    raise SystemExit("Missing required setting: AZURE_STORAGE_ACCOUNT")


SECRETS = {
    "telegram-bot-token": "TELEGRAM_BOT_TOKEN",
    "telegram-webhook-secret": "TELEGRAM_WEBHOOK_SECRET",
    "web-session-secret": "WEB_SESSION_SECRET",
    "inbound-email-secret": "INBOUND_EMAIL_SECRET",
    "foundry-api-key": "FOUNDRY_API_KEY",
}
OPTIONAL_SECRETS = {
    "inbound-sms-secret": "INBOUND_SMS_SECRET",
    "clerk-secret-key": "CLERK_SECRET_KEY",
}
OPTIONAL_COPIED = (
    "TELEGRAM_BOT_USERNAME",
    "SUPER_ADMIN_EMAIL",
    "CLERK_PUBLISHABLE_KEY",
    "CLERK_JWT_KEY",
)
COPIED = (
    "ALLOWED_CHAT_ID",
    "FOUNDRY_BASE_URL",
    "PARSE_DEPLOYMENT",
    "MONTHLY_FREE_BUDGET_DEFAULT",
    "CONFIRM_AMOUNT_THRESHOLD",
    "MAX_VOICE_SECONDS",
    "DAILY_VOICE_LIMIT",
    "AI_MONTHLY_CAP_USD",
    "AGENT_MAX_STEPS",
    "AGENT_EVERY_N_ENTRIES",
    "AGENT_MAX_MESSAGES_PER_DAY",
    "TIMEZONE",
)


def app_settings():
    vault = vault_name()
    storage = storage_account()
    fn = function_app_name()
    settings = {name: os.environ[name] for name in COPIED}
    for secret, name in SECRETS.items():
        settings[name] = (
            f"@Microsoft.KeyVault(SecretUri=https://{vault}.vault.azure.net/secrets/{secret}/)"
        )
    for secret, name in OPTIONAL_SECRETS.items():
        if os.environ.get(name):
            settings[name] = (
                f"@Microsoft.KeyVault(SecretUri=https://{vault}.vault.azure.net/secrets/{secret}/)"
            )
    for name in OPTIONAL_COPIED:
        if os.environ.get(name):
            settings[name] = os.environ[name]
    settings["TABLES_ACCOUNT_URL"] = f"https://{storage}.table.core.windows.net"
    settings["AzureWebJobsStorage__accountName"] = storage
    settings["WEB_BASE_URL"] = f"https://{fn}.azurewebsites.net"
    settings["ANALYSIS_DEPLOYMENT"] = os.environ["PARSE_DEPLOYMENT"]
    if os.environ.get("AGENT_REASONING_EFFORT"):
        settings["AGENT_REASONING_EFFORT"] = os.environ[
            "AGENT_REASONING_EFFORT"
        ]  # "off" for Kimi, DeepSeek
    settings["VISION_DEPLOYMENT"] = os.environ[
        "PARSE_DEPLOYMENT"
    ]  # screenshots passed Gate G1b; emails have not
    return settings


def vault_token(credential):
    return credential.get_token("https://vault.azure.net/.default").token


def put_secret(http, token, name, value):
    vault = vault_name()
    response = http.put(
        f"https://{vault}.vault.azure.net/secrets/{name}",
        params={"api-version": "7.4"},
        headers={"Authorization": f"Bearer {token}"},
        json={"value": value},
    )
    response.raise_for_status()


def write_app_settings(http, credential, subscription, settings):
    """Merge into the app's current settings. The app reaches its own storage through its managed identity."""
    rg = resource_group()
    fn = function_app_name()
    site = (
        f"https://management.azure.com/subscriptions/{subscription}/resourceGroups/{rg}"
        f"/providers/Microsoft.Web/sites/{fn}/config/appsettings"
    )
    headers = {
        "Authorization": f"Bearer {credential.get_token('https://management.azure.com/.default').token}"
    }
    params = {"api-version": "2023-12-01"}
    current = http.post(f"{site}/list", params=params, headers=headers)
    current.raise_for_status()
    merged = current.json()["properties"] | settings
    merged.setdefault("AGENT_REASONING_EFFORT", "medium")
    merged.pop("AzureWebJobsStorage", None)
    http.put(site, params=params, headers=headers, json={"properties": merged}).raise_for_status()
    return merged


def main():
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    load_settings(
        "AZURE_KEYVAULT_NAME",
        "AZURE_FUNCTIONAPP_NAME",
        "AZURE_STORAGE_ACCOUNT",
        *SECRETS.values(),
        *COPIED,
    )
    credential = AzureCliCredential()
    http = httpx.Client(timeout=60)
    token = vault_token(credential)
    for secret, name in SECRETS.items():
        put_secret(http, token, secret, os.environ[name])
        print(f"vault: {secret} stored")
    for secret, name in OPTIONAL_SECRETS.items():
        if os.environ.get(name):
            put_secret(http, token, secret, os.environ[name])
            print(f"vault: {secret} stored")
    merged = write_app_settings(http, credential, sys.argv[1], app_settings())
    print(f"app settings written: {', '.join(sorted(merged))}")


if __name__ == "__main__":
    run(main)
