#!/usr/bin/env bash
# Mutation testing for the ub-mode review. mutmut needs Linux, so it runs in Docker (config: [tool.mutmut]).
# Only tracked files go into the container (git archive), never secrets or private/.
# Optional args are mutant name globs, e.g. "falousi.planner*". Writes survivors and their diffs to .coverage-out/mutmut.txt.
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p .coverage-out
ref=$(git stash create)
git archive "${ref:-HEAD}" | MSYS_NO_PATHCONV=1 docker run --rm -i -v falousi-mutmut-cache:/root/.cache python:3.12-bookworm bash -c '
  set -e
  apt-get -qq update >/dev/null && apt-get -qq install -y nodejs npm >/dev/null
  mkdir /work && cd /work && tar -x
  pip -q install --root-user-action=ignore -r requirements-dev.txt mutmut==3.8.1 2>/dev/null
  mutmut run --max-children 4 "$@" > /tmp/run.log 2>&1 || tail -c 3000 /tmp/run.log
  mutmut results
  for m in $(mutmut results | grep -E "survived|no tests" | cut -d: -f1); do mutmut show "$m"; done
' mutate "$@" > .coverage-out/mutmut.txt
wc -l .coverage-out/mutmut.txt
