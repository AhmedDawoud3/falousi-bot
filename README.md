# Falousi

A private money app for one person, in Egyptian pounds. Send a voice note like «قهوة بخمسين» or a receipt photo by Telegram or the web app quick capture, and it saves the entry, tracks item prices and merchants, and shows what's left of this month's free money or your irregular-income pool. It also plans purchases against goals, compares income paths, tracks investments and lending, backs up tables as `.json.gz`, and runs an AI coach.

- `SPEC.md`: what it does.
- `docs/DECISIONS.md`: why it's this way, including what was measured.
- `docs/AZURE_RUNBOOK.md`: how Azure was set up.
- `docs/TEARDOWN.md`: how to remove everything.

## Layout
| Path | What it is |
|---|---|
| `function_app.py` | Azure Functions HTTP/timer/queue entry points and lazy wiring delegate. |
| `falousi/domain/`, `falousi/storage/` | Pure domain math/rules (`money`, `dates`, `policy`, `receipts`, `sms_rules`, `prices`, `investments`, `messages`) and Table/Blob storage, audit & export. |
| `falousi/core/`, `falousi/runtime/` | Core workflows (split mixins) plus HTTP retry, lazy model/reader steps, and dependency wiring. |
| `falousi/capture/`, `falousi/llm/` | Closed speech/text/receipt/SMS readers + Jinja2 prompt/refusal/structured runtime. |
| `falousi/categories/`, `falousi/planner/` | Dynamic taxonomy, deterministic rules, LangGraph categorizer, goals, paths, and analytics. |
| `falousi/agent/` | Coach LangGraph agent: code-defined tools, audit, and undo. |
| `falousi/telegram/`, `falousi/api/`, `falousi/trace/` | Telegram Bot client/handlers, Web API route mixins/views, and trace sink/stats. |
| `web/src/` | React + Vite + Tailwind app organized by feature folder. |
| `scripts/` | Evals, deploy helpers, CRAP quality checks, and Gate G1b tools. |

## Run it locally
You need Python 3.12, `uv`, Node and Azure Functions Core Tools.

```bash
uv sync
cp local.settings.json.example local.settings.json   # then fill it in; it stays out of git
cd web && npm ci && npm run build && cd ..
npx azurite --inMemoryPersistence --skipApiVersionCheck &   # tables, plus blobs for traces
func start
```

Generate random secrets with `uv run python -c "import secrets; print(secrets.token_hex(32))"`.

## Test
```bash
uv run pytest             # starts Azurite through npx
uv run pytest -m live     # real Foundry and Telegram, costs cents
uv run ruff check .
```

Print the sample conversation with `PYTHONIOENCODING=utf-8 uv run pytest tests/agent/test_session.py::test_gate_g2_conversation -s`.

## Deploy
Every push to `main` on GitHub runs the tests and, if they pass, deploys (`.github/workflows/deploy.yml`). It signs in to Azure with a short-lived GitHub OIDC token using GitHub Secrets (`AZURE_CLIENT_ID`, `AZURE_TENANT_ID`, `AZURE_SUBSCRIPTION_ID`, `AZURE_RESOURCE_GROUP`, `AZURE_FUNCTIONAPP_NAME`), so no password, key, or live URL is exposed in the repository or public logs. The deploy identity lives in `rg-falousi` and can only change the Function App.

To deploy by hand instead:

```bash
cd web && npm ci && npm run build && cd ..
func azure functionapp publish func-falousi-<suffix> --python
uv run python scripts/smoke_test.py https://<app>.azurewebsites.net
```

After changing a secret or setting, run `scripts/configure_app.py <subscription id>`. It reads `local.settings.json` and prints names only.

## Web password
Run this yourself in a terminal, so the password never enters a chat or a log. Use it to set the password the first time and to change it:

```bash
uv run python scripts/set_web_password.py
```

Only a salted hash is stored, in Key Vault. Changing it logs out every device.

## Turn on the Thndr readers
They stay off until Gate G1b passes on your real samples:

1. Put samples and `labels.jsonl` in `tests/samples/raw/`.
2. Run `scripts/mask_samples.py`, then `scripts/eval_readers.py`.
3. If they pass, set `THNDR_READER_ENABLED=1` and `VISION_DEPLOYMENT=parse` in the app settings.
4. Paste `scripts/thndr_forward.gs` into script.google.com, set `INBOUND_URL` and `INBOUND_SECRET` in Script Properties, and add a time trigger.
