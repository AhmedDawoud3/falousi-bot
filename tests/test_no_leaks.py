"""No secrets, transcripts or amounts in logs or git (SPEC acceptance 3)."""

import json
import logging
import re
import subprocess
from pathlib import Path
from types import SimpleNamespace

import azure.functions as func
import pytest
from helpers import NOW, Bot, add

import function_app
from falousi import webapi

ROOT_FILES_NEVER_TRACKED = re.compile(
    r"^(local\.settings\.json|\.env.*|private/.*|tests/audio/.*|tests/samples/.*)$"
)
TOKEN_SHAPE = re.compile(r"\b\d{8,12}:[A-Za-z0-9_-]{30,}\b")
AZURITE_PUBLIC_KEY = (
    "Eby8vdM02xNOcqFlqUwJPLlmEtlCDXJ1OUzFT50uSRZ6IFsuFq2UVErCz4I6tq/K1SZFPTOtr/KBHBeksoGMGw=="
)
LONG_KEY_SHAPE = re.compile(r"[A-Za-z0-9+/]{80,}={0,2}")


def git(*args):
    return subprocess.run(
        ["git", *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=True,
    ).stdout


def test_private_files_were_never_committed():
    names = set(git("log", "--all", "--name-only", "--format=").splitlines())
    assert not [name for name in names if ROOT_FILES_NEVER_TRACKED.match(name)]


def test_no_token_or_key_shapes_anywhere_in_git_history():
    # Lockfiles hold long public package URLs and integrity hashes, which look like keys.
    history = git(
        "log",
        "--all",
        "-p",
        "--format=",
        "--",
        ".",
        ":(exclude)web/package-lock.json",
        ":(exclude)uv.lock",
        ":(exclude)tests/test_no_leaks.py",
    )
    assert not TOKEN_SHAPE.search(history)
    assert not [key for key in LONG_KEY_SHAPE.findall(history) if key != AZURITE_PUBLIC_KEY]


def test_no_live_azure_suffixes_or_private_project_names_in_git_history():
    history = git(
        "log",
        "--all",
        "-p",
        "--format=",
        "--",
        ".",
        ":(exclude)web/package-lock.json",
        ":(exclude)uv.lock",
        ":(exclude)tests/test_no_leaks.py",
    )
    messages = git("log", "--all", "--format=%B")
    assert not re.search(r"\b(?:func|ai|kv|appi|log)-falousi-(?!example\b)[a-z0-9]{4}\b", history)
    assert not re.search(r"\bstfalousi(?!example\b)[a-z0-9]{4}\b", history)
    assert "14457" + "36810" not in history
    assert "AADSTS" + "5000224" not in history
    assert "715-" + "123420" not in history
    private_terms = re.compile(
        r"(?:" + "|".join(["visual-ouder", "wizlly", "gocare"]) + r")",
        re.IGNORECASE,
    )
    assert not private_terms.search(history)
    assert not private_terms.search(messages)
    assert not re.search(r"(?im)^[ \t]*co-authored-by:", messages)


def test_the_deploy_package_leaves_out_private_paths():
    ignored = Path(".funcignore").read_text(encoding="utf-8").split()
    for path in ("local.settings.json", "private", "tests", "scripts"):
        assert path in ignored


def test_web_failures_log_only_the_error_class(monkeypatch, caplog):
    def explode():
        raise RuntimeError("قهوة 50 secret-token-value")

    monkeypatch.setattr(function_app, "deps", explode)
    request = func.HttpRequest(
        "GET", "/api/home", headers={}, body=b"", route_params={"path": "api/home"}
    )
    assert (
        function_app.web.build()
        .get_user_function()(request, SimpleNamespace(set=lambda _: None))
        .status_code
        == 500
    )
    assert "RuntimeError" in caplog.text
    assert "secret-token-value" not in caplog.text
    assert "قهوة" not in caplog.text


@pytest.mark.parametrize("name", ["weekly_backup", "agent_tick"])
def test_timers_log_only_the_error_class(monkeypatch, caplog, name):
    def explode():
        raise RuntimeError("secret-token-value")

    monkeypatch.setattr(function_app, "deps", explode)
    getattr(function_app, name).build().get_user_function()(None)
    assert "RuntimeError" in caplog.text
    assert "secret-token-value" not in caplog.text


def test_a_password_never_reaches_the_logs_or_storage(store, caplog):
    caplog.set_level(logging.DEBUG)
    api = webapi.WebApi(
        Bot(store).core,
        "s",
        "https://x",
        None,
    )
    headers = {"origin": "https://x", "authorization": "Bearer secret-jwt-value-here"}
    api.handle("POST", "/login", {}, headers, b"password=wrong-password-here", NOW)
    api.handle("GET", "/api/home", {}, headers, b"", NOW)
    assert "password-here" not in caplog.text
    assert "secret-jwt-value-here" not in caplog.text
    assert "password-here" not in json.dumps(
        [dict(row) for row in store.rows("state")], default=str
    )


def test_logging_an_entry_writes_no_amount_or_words(store, caplog):
    caplog.set_level(logging.DEBUG, logger="falousi")
    bot = Bot(store)
    bot.say("قهوة بخمسين", add(5012, "قهوة سرية"))
    bot.say("أيوه")
    api = webapi.WebApi(bot.core, "s", "https://x", None)
    api.handle("GET", "/api/home", {}, {}, b"", NOW)
    logged = "\n".join(
        record.getMessage() for record in caplog.records if record.name.startswith("falousi")
    )
    assert "قهوة" not in logged
    assert "5,012" not in logged
    assert "5012" not in logged
