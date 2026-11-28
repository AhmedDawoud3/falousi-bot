"""The password script: only a hash leaves the machine, and every device is logged out."""

import json
from types import SimpleNamespace

import pytest
import set_web_password as script

from falousi.api.auth import password_matches

PASSWORD = "a-long-test-password"


@pytest.fixture
def world(monkeypatch, tmp_path):
    (tmp_path / "local.settings.json").write_text(
        json.dumps({"Values": {"WEB_SESSION_SECRET": "old", "OTHER": "kept"}}), encoding="utf-8-sig"
    )
    stored, settings = {}, {}
    answers = [PASSWORD, PASSWORD]
    monkeypatch.setattr(script, "ROOT", tmp_path)
    monkeypatch.setattr(script, "load_settings", lambda *names: None)
    monkeypatch.setattr(script, "AzureCliCredential", lambda: None)
    monkeypatch.setattr(script, "vault_token", lambda credential: "token")
    monkeypatch.setattr(
        script, "put_secret", lambda http, token, name, value: stored.__setitem__(name, value)
    )
    monkeypatch.setattr(
        script,
        "write_app_settings",
        lambda http, credential, subscription, values: settings.update(values),
    )
    monkeypatch.setattr(
        script.subprocess, "run", lambda *args, **kwargs: SimpleNamespace(stdout="subscription\n")
    )
    monkeypatch.setattr(script.shutil, "which", lambda name: name)
    monkeypatch.setattr(script.getpass, "getpass", lambda prompt: answers.pop(0))
    return SimpleNamespace(
        stored=stored, settings=settings, answers=answers, path=tmp_path / "local.settings.json"
    )


def test_only_a_hash_is_stored_and_sessions_end(world, capsys):
    script.main()
    assert password_matches(PASSWORD, world.stored["web-password-hash"])
    assert PASSWORD not in json.dumps(world.stored)
    assert world.stored["web-session-secret"] != "old"
    assert "WEB_PASSWORD_SET_AT" in world.settings
    assert PASSWORD not in capsys.readouterr().out


def test_the_local_copy_of_the_session_secret_follows_and_nothing_else_changes(world):
    script.main()
    values = json.loads(world.path.read_text(encoding="utf-8"))["Values"]
    assert values == {"WEB_SESSION_SECRET": world.stored["web-session-secret"], "OTHER": "kept"}


@pytest.mark.parametrize("answers", [["short", "short"], [PASSWORD, "different-password"]])
def test_a_bad_password_changes_nothing(world, answers):
    world.answers[:] = answers
    with pytest.raises(SystemExit):
        script.main()
    assert not world.stored
    assert not world.settings
    assert "old" in world.path.read_text(encoding="utf-8-sig")
