#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/.."
if [[ -x .venv/bin/python && -z "${VIRTUAL_ENV:-}" ]]; then
    source .venv/bin/activate
fi
if ! python3 -c 'import fastapi, uvicorn, neo4j, dotenv' 2>/dev/null; then
    echo "Install the local API first from the repository root with python3 -m pip install -e '.[web]'." >&2
    exit 1
fi
exec python3 -m web_interface.backend.main
