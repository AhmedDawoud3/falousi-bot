# falousi-bot Engineering Log

Append newest entries at the bottom. Each entry records what changed, why, and how it was proved.

- 2026-11-28: Refactored repository architecture, tooling (`just`, `ty`, `biome`, `ruff` line-length 100), Jinja2 YAML prompts, unified LLM factory/refusal/cost layer, and LangGraph agent/categorizer workflows on branch `refactor/architecture-and-ai`.
  - Proof (`98aac85`): `ruff format --check .` (`176` files), `ruff check .`, `biome check src` (`91` files, `0` diagnostics), `ty check falousi function_app.py`, `npm --prefix web run build` (`dist/assets/index-CvJgwR74.js` `343.72 kB`), `scripts/eval_categorizer.py --offline` (`25/25`, `100.0%`), `pytest --cov` (`852 passed, 5 deselected`), and `scripts/crap.py --min 10 --dup 0.8` report run.
