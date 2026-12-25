#!/usr/bin/env bash
# Generate a short-lived one-time pairing code for Android or Web clients.

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/../.." && pwd)"
BACKEND_DIR="${REPO_ROOT}/backend"
VENV_PY="${BACKEND_DIR}/.venv/bin/python"

if [ ! -x "${VENV_PY}" ]; then
  echo "ERROR: Backend venv missing. Run: bash termux/setup/bootstrap.sh" >&2
  exit 1
fi

PYTHONPATH="${BACKEND_DIR}" exec "${VENV_PY}" "${BACKEND_DIR}/cli.py" pair
