"""Set or change the web app's password. Run it yourself in a terminal, so the password never enters a chat or a log:

    .venv\\Scripts\\python.exe scripts\\set_web_password.py

Only a scrypt hash is stored, in Key Vault. Changing the password also logs out every signed-in device.
"""

import getpass
import json
import secrets
import shutil
import subprocess
import time

import httpx
from azure.identity import AzureCliCredential
from common import ROOT, load_settings, run
from configure_app import put_secret, vault_token, write_app_settings

from falousi.api.auth import hash_password

MIN_LENGTH = 10


def ask_for_password():
    first = getpass.getpass("New web password: ")
    if len(first) < MIN_LENGTH:
        raise SystemExit(f"Use at least {MIN_LENGTH} characters. Nothing was changed.")
    if first != getpass.getpass("Type it again: "):
        raise SystemExit("They didn't match. Nothing was changed.")
    return first


def remember_session_secret(value):
    """Scripts that check the live app sign their own test sessions with this, so the local copy must match."""
    path = ROOT / "local.settings.json"
    settings = json.loads(path.read_text(encoding="utf-8-sig"))
    settings["Values"]["WEB_SESSION_SECRET"] = value
    path.write_text(json.dumps(settings, indent=2) + "\n", encoding="utf-8")


def main():
    load_settings("AZURE_KEYVAULT_NAME", "AZURE_FUNCTIONAPP_NAME")
    password = ask_for_password()
    credential = AzureCliCredential()
    http = httpx.Client(timeout=60)
    az = shutil.which("az")
    subscription = subprocess.run(
        [az, "account", "show", "--query", "id", "-o", "tsv"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    session_secret = secrets.token_hex(32)

    token = vault_token(credential)
    put_secret(http, token, "web-password-hash", hash_password(password))
    put_secret(http, token, "web-session-secret", session_secret)
    remember_session_secret(session_secret)
    # A changed setting makes the app fetch its Key Vault secrets again right away.
    write_app_settings(
        http, credential, subscription, {"WEB_PASSWORD_SET_AT": str(int(time.time()))}
    )
    print(
        "Done. The new password works within about a minute, and every device has to sign in again."
    )


if __name__ == "__main__":
    run(main)
