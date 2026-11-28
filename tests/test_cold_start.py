"""Tests verifying heavy modules stay lazy on cold import and /api/health."""

import subprocess
import sys


def _probe(code: str) -> list[str]:
    proc = subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    return [line.strip() for line in proc.stdout.splitlines() if line.strip()]


def test_importing_function_app_skips_heavy_modules():
    loaded = _probe(
        "import sys, function_app; "
        "heavy = ('openai', 'httpx', 'azure.data.tables', 'falousi.api', 'falousi.webapi', 'falousi.core', "
        "'falousi.agent', 'falousi.capture.parser', 'falousi.capture.readers', "
        "'falousi.llm.translate', 'falousi.storage.export'); "
        "print('\\n'.join(m for m in heavy if m in sys.modules))"
    )
    assert loaded == []


def test_health_endpoint_stays_lightweight():
    out = _probe(
        "import sys, azure.functions as func, function_app; "
        "res = function_app.health.build().get_user_function()(func.HttpRequest('GET', '/api/health', body=b'')); "
        "assert res.get_body() == b'ok'; "
        "heavy = ('openai', 'httpx', 'azure.data.tables', 'falousi.api', 'falousi.webapi', 'falousi.core', 'falousi.agent'); "
        "print('\\n'.join(m for m in heavy if m in sys.modules))"
    )
    assert out == []


def test_build_deps_defers_openai_and_model_modules():
    out = _probe(
        "import os, sys; "
        "from types import SimpleNamespace; "
        "os.environ.update({"
        "'FOUNDRY_BASE_URL': 'https://example.invalid/openai/v1/', "
        "'FOUNDRY_API_KEY': 'test-key', "
        "'PARSE_DEPLOYMENT': 'gpt-test', "
        "'ANALYSIS_DEPLOYMENT': 'gpt-analysis', "
        "'VISION_DEPLOYMENT': 'gpt-vision', "
        "'ALLOWED_CHAT_ID': '1', "
        "'TELEGRAM_BOT_TOKEN': '123:abc', "
        "'TELEGRAM_WEBHOOK_SECRET': 'sec'"
        "}); "
        "import falousi.storage.store, falousi.trace; "
        "dummy = SimpleNamespace(get=lambda *a, **k: None, rows=lambda *a, **k: [], create_tables=lambda: None, "
        "bust_cache=lambda *a, **k: None); "
        "falousi.storage.store.connect = lambda: dummy; "
        "falousi.trace.connect = lambda: SimpleNamespace(create=lambda: None); "
        "import function_app; "
        "function_app.build(SimpleNamespace(event_hooks={'request': [], 'response': []}, timeout=None)); "
        "deferred = ('openai', 'falousi.capture.parser', 'falousi.capture.readers', "
        "'falousi.llm.translate', 'falousi.capture.transcribe', 'falousi.storage.export'); "
        "print('\\n'.join(m for m in deferred if m in sys.modules))"
    )
    assert out == []


def test_deps_is_cached(monkeypatch):
    import function_app

    calls = 0
    sentinel = object()

    def fake_build(http):
        nonlocal calls
        calls += 1
        return sentinel

    function_app.deps.cache_clear()
    monkeypatch.setattr(function_app, "build", fake_build)
    try:
        assert function_app.deps() is sentinel
        assert function_app.deps() is sentinel
        assert calls == 1
    finally:
        function_app.deps.cache_clear()
