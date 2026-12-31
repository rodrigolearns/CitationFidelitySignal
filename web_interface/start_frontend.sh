#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/frontend"
if [[ ! -x node_modules/.bin/vite ]]; then
    npm ci
fi
exec npm run dev
