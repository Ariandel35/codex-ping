#!/bin/zsh
set -u

CODEX_HOME_DIR="${CODEX_HOME:-${HOME}/.codex}"
SCRIPT_DIR="$(cd -- "$(dirname -- "$0")" && pwd -P)"

if [[ -x "${SCRIPT_DIR}/codex-ping.py" ]]; then
  exec "${SCRIPT_DIR}/codex-ping.py" "$@"
fi

if [[ -x "${CODEX_HOME_DIR}/codex-ping.py" ]]; then
  exec "${CODEX_HOME_DIR}/codex-ping.py" "$@"
fi

if [[ -x "${CODEX_HOME_DIR}/codex-notify.py" ]]; then
  exec "${CODEX_HOME_DIR}/codex-notify.py" "$@"
fi

if command -v python3 >/dev/null 2>&1 && [[ -f "${SCRIPT_DIR}/codex-ping.py" ]]; then
  exec python3 "${SCRIPT_DIR}/codex-ping.py" "$@"
fi

print -u2 "codex-ping: codex-ping.py was not found"
exit 0
