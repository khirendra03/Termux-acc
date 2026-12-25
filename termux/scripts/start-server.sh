#!/usr/bin/env bash
# Termux AI Command Center — Loopback Server Launcher (`127.0.0.1` only by default)

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/../.." && pwd)"
BACKEND_DIR="${REPO_ROOT}/backend"
VENV_PY="${BACKEND_DIR}/.venv/bin/python"
ENV_FILE="${HOME}/.config/termux-cc/.env"

if [ ! -x "${VENV_PY}" ]; then
  echo "ERROR: Backend venv missing. Run: bash termux/setup/bootstrap.sh" >&2
  exit 1
fi

if [ -f "${ENV_FILE}" ]; then
  set -a
  # shellcheck disable=SC1090
  source "${ENV_FILE}"
  set +a
fi

HOST="${TERMUX_CC_HOST:-127.0.0.1}"
PORT="${TERMUX_CC_PORT:-8765}"

echo "==> Starting Termux AI Command Center on http://${HOST}:${PORT} (single worker)"
cd "${BACKEND_DIR}"
exec "${VENV_PY}" cli.py serve --host "${HOST}" --port "${PORT}"
