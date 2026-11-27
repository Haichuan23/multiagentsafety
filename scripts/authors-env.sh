#!/bin/bash
# Client environment for the authors' code (authors/): autogen pinned to the last release before
# the paper (0.7.5), other requirements as listed in authors/requirements.txt. Login-node safe:
# installs packages only. The vLLM servers keep running from the main env ($BASE/env).
set -euo pipefail
BASE=/n/lab_storage/ydu_lab/alaprevo/multiagentsafety
ENV=$BASE/env_authors
[ -x "$ENV/bin/python" ] || "$BASE/env/bin/python" -m venv "$ENV"
PIP_CACHE_DIR=$BASE/pip_cache "$ENV/bin/pip" install -q -r "$(dirname "$0")/authors-requirements.txt"
"$ENV/bin/pip" freeze > "$BASE/env_authors.freeze.txt"
echo "ok: $ENV ($("$ENV/bin/python" --version))"
