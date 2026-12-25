#!/usr/bin/env bash
# Termux AI Command Center — Safe Non-Root Bootstrap Script
# Target: Termux (F-Droid / GitHub build, ARM64) or standard Linux host.

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/../.." && pwd)"
BACKEND_DIR="${REPO_ROOT}/backend"
VENV_DIR="${BACKEND_DIR}/.venv"
TUR_INDEX="https://termux-user-repository.github.io/pypi/"

echo "==> Termux AI Command Center Bootstrap"
echo "    Repo root: ${REPO_ROOT}"

IS_TERMUX=0
if [ -d "/data/data/com.termux" ] || [ -n "${TERMUX_VERSION:-}" ]; then
  IS_TERMUX=1
  echo "    Environment: Termux detected (${TERMUX_VERSION:-unknown})"
else
  echo "    Environment: Standard Linux host"
fi

if ! command -v python3 >/dev/null 2>&1; then
  echo "ERROR: python3 is required. On Termux run: pkg install python" >&2
  exit 1
fi

PY_VER="$(python3 -c 'import sys; print(f"{sys.version_info.major}.{sys.version_info.minor}")')"
echo "    Python version: ${PY_VER} ($(uname -m))"

if [ "${IS_TERMUX}" -eq 1 ]; then
  echo "==> Checking Termux native packages (avoids on-device Rust compilation)"
  if command -v pkg >/dev/null 2>&1; then
    pkg install -y python git openssh libffi openssl python-cryptography || true
  fi
  echo "==> Creating venv with --system-site-packages to reuse Termux python-cryptography"
  if [ ! -d "${VENV_DIR}" ]; then
    python3 -m venv --system-site-packages "${VENV_DIR}"
  fi
  echo "==> Installing Python dependencies with TUR binary wheel index fallback"
  "${VENV_DIR}/bin/pip" install --upgrade pip
  "${VENV_DIR}/bin/pip" install \
    --extra-index-url "${TUR_INDEX}" \
    -r "${BACKEND_DIR}/requirements.txt"
else
  echo "==> Creating isolated venv"
  if [ ! -d "${VENV_DIR}" ]; then
    python3 -m venv "${VENV_DIR}"
  fi
  "${VENV_DIR}/bin/pip" install --upgrade pip
  "${VENV_DIR}/bin/pip" install -r "${BACKEND_DIR}/requirements.txt"
fi

# Create private config/data directories with restrictive permissions
mkdir -p "${HOME}/.config/termux-cc" "${HOME}/.local/share/termux-cc/backups" "${HOME}/projects"
chmod 700 "${HOME}/.config/termux-cc" "${HOME}/.local/share/termux-cc" "${HOME}/.local/share/termux-cc/backups"

if [ ! -f "${HOME}/.config/termux-cc/.env" ]; then
  cp "${REPO_ROOT}/.env.example" "${HOME}/.config/termux-cc/.env"
  chmod 600 "${HOME}/.config/termux-cc/.env"
  echo "    Created ~/.config/termux-cc/.env (mode 0600)"
fi

echo "==> Running SQLite migration & integrity check"
PYTHONPATH="${BACKEND_DIR}" "${VENV_DIR}/bin/python" "${BACKEND_DIR}/cli.py" check-db

echo "==> Bootstrap complete."
echo "    Start server: bash termux/scripts/start-server.sh"
echo "    Pair client:  bash termux/scripts/pair.sh"
