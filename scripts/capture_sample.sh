#!/usr/bin/env bash
set -uo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
OUT_FILE="${REPO_ROOT}/docs/sample-output.txt"

mkdir -p "${REPO_ROOT}/docs"

if command -v netdiag >/dev/null 2>&1; then
  NETDIAG_BIN="netdiag"
elif [[ -x "${REPO_ROOT}/.venv/bin/netdiag" ]]; then
  NETDIAG_BIN="${REPO_ROOT}/.venv/bin/netdiag"
else
  echo "Error: netdiag executable not found. Activate your virtualenv or install netdiag." >&2
  exit 1
fi

COLUMNS="${COLUMNS:-100}" "${NETDIAG_BIN}" --verbose > "${OUT_FILE}" 2>&1 || true
echo "Saved sample output to ${OUT_FILE}"
