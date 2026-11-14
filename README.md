# Falousi

A private money app for one person, in Egyptian pounds. Send a voice note like «قهوة بخمسين» or a receipt photo by Telegram or the web app quick capture, and it saves the entry, tracks item prices and merchants, and shows what's left of this month's free money or your irregular-income pool. It also plans purchases against goals, compares income paths, tracks investments and lending, backs up tables as `.json.gz`, and runs an AI coach.

- `SPEC.md`: what it does.
- `docs/DECISIONS.md`: why it's this way, including what was measured.
- `docs/AZURE_RUNBOOK.md`: how Azure was set up.
- `docs/TEARDOWN.md`: how to remove everything.

## Layout
| Path | What it is |
|---|---|
| `function_app.py` | Azure Functions entry points. Only wiring. |
| `falousi/core.py`, `policy.py`, `money.py`, `dates.py` | The rules: what happens to a message. |
| `falousi/parser.py`, `readers.py` | Closed model calls: no tools, schema output only. |
| `falousi/planner.py`, `investments.py` | Goals, paths, dashboards, profit and loss. Pure math. |
| `falousi/agent.py` | The coach: code-defined tools, audit and undo. |
| `falousi/telegram.py`, `webapi.py` | The two ports. |
| `web/` | The React app. |
| `scripts/` | Evals, deploy helpers and Gate G1b tools. |

## Run it locally
You need Python 3.12, `uv`, Node and Azure Functions Core Tools.

```bash
uv venv --python 3.12 .venv && uv pip install -p .venv -r requirements-dev.txt
cp local.settings.json.example local.settings.json   # then fill it in; it stays out of git
cd web && npm ci && npm run build && cd ..
npx azurite --inMemoryPersistence --skipApiVersionCheck &   # tables, plus blobs for traces
func start
```

Generate random secrets with `python -c "import secrets; print(secrets.token_hex(32))"`.

## Test
```bash
.venv/Scripts/python.exe -m pytest           # starts Azurite through npx
.venv/Scripts/python.exe -m pytest -m live   # real Foundry and Telegram, costs cents
.venv/Scripts/python.exe -m ruff check .
```

Print the sample conversation with `PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe -m pytest tests/test_session.py::test_gate_g2_conversation -s`.

## Deploy
Every push to `main` on GitHub runs the tests and, if they pass, deploys (`.github/workflows/deploy.yml`). It signs in to Azure with a short-lived GitHub token, so no password or key is stored in GitHub. The deploy identity lives in `rg-falousi` and can only change the Function App.

To deploy by hand instead:

```bash
cd web && npm ci && npm run build && cd ..
func azure functionapp publish func-falousi-<suffix> --python
.venv/Scripts/python.exe scripts/smoke_test.py https://<app>.azurewebsites.net
```

After changing a secret or setting, run `scripts/configure_app.py <subscription id>`. It reads `local.settings.json` and prints names only.

## Web password
Run this yourself in a terminal, so the password never enters a chat or a log. Use it to set the password the first time and to change it:

```bash
.venv\\Scripts\\python.exe scripts\\set_web_password.py
```

Only a salted hash is stored, in Key Vault. Changing it logs out every device.

## Turn on the Thndr readers
They stay off until Gate G1b passes on your real samples:

1. Put samples and `labels.jsonl` in `tests/samples/raw/`.
2. Run `scripts/mask_samples.py`, then `scripts/eval_readers.py`.
3. If they pass, set `THNDR_READER_ENABLED=1` and `VISION_DEPLOYMENT=parse` in the app settings.
4. Paste `scripts/thndr_forward.gs` into script.google.com, set `INBOUND_URL` and `INBOUND_SECRET` in Script Properties, and add a time trigger.
