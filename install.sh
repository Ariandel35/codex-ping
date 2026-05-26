#!/usr/bin/env bash
set -euo pipefail

CODEX_HOME_DIR="${CODEX_HOME:-"$HOME/.codex"}"
CONFIG_FILE="${CODEX_CONFIG:-"$CODEX_HOME_DIR/config.toml"}"
TARGET_SCRIPT="$CODEX_HOME_DIR/codex-ping.py"
LEGACY_TARGET_SCRIPT="$CODEX_HOME_DIR/codex-notify.py"
LEGACY_WRAPPER="$CODEX_HOME_DIR/notify-applewatch.sh"
ENV_FILE="$CODEX_HOME_DIR/codex-ping.env"
LEGACY_NOTIFY_ENV_FILE="$CODEX_HOME_DIR/codex-notify.env"
LEGACY_ENV_FILE="$CODEX_HOME_DIR/applewatch-notify.env"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SOURCE_SCRIPT="$SCRIPT_DIR/scripts/codex-ping.py"
SOURCE_WRAPPER="$SCRIPT_DIR/scripts/notify-applewatch.sh"
EXAMPLE_ENV="$SCRIPT_DIR/examples/codex-ping.env.example"

if [[ ! -f "$SOURCE_SCRIPT" ]]; then
  printf 'Missing source script: %s\n' "$SOURCE_SCRIPT" >&2
  exit 1
fi

mkdir -p "$CODEX_HOME_DIR"

install -m 700 "$SOURCE_SCRIPT" "$TARGET_SCRIPT"
install -m 700 "$SOURCE_WRAPPER" "$LEGACY_WRAPPER"

if [[ ! -f "$ENV_FILE" ]]; then
  if [[ -f "$LEGACY_NOTIFY_ENV_FILE" ]]; then
    install -m 600 "$LEGACY_NOTIFY_ENV_FILE" "$ENV_FILE"
    printf 'Migrated existing provider config to: %s\n' "$ENV_FILE"
  elif [[ -f "$LEGACY_ENV_FILE" ]]; then
    install -m 600 "$LEGACY_ENV_FILE" "$ENV_FILE"
    printf 'Migrated existing credential file to: %s\n' "$ENV_FILE"
  else
    install -m 600 "$EXAMPLE_ENV" "$ENV_FILE"
    printf 'Created provider template: %s\n' "$ENV_FILE"
    printf 'Edit it and configure at least one provider before relying on notifications.\n'
  fi
else
  chmod 600 "$ENV_FILE"
  printf 'Kept existing provider config: %s\n' "$ENV_FILE"
fi

notify_line="notify = [\"$TARGET_SCRIPT\"]"
timestamp="$(date '+%Y%m%d%H%M%S')"

if [[ -f "$CONFIG_FILE" ]]; then
  cp -p "$CONFIG_FILE" "$CONFIG_FILE.bak.$timestamp"
  tmp_file="$(mktemp)"
  awk -v replacement="$notify_line" '
    BEGIN { replaced = 0 }
    /^notify[[:space:]]*=/ {
      if (replaced == 0) {
        print replacement
        replaced = 1
      }
      next
    }
    { print }
    END {
      if (replaced == 0) {
        print ""
        print replacement
      }
    }
  ' "$CONFIG_FILE" > "$tmp_file"
  cat "$tmp_file" > "$CONFIG_FILE"
  rm -f "$tmp_file"
  printf 'Updated Codex notify hook in: %s\n' "$CONFIG_FILE"
else
  printf '%s\n' "$notify_line" > "$CONFIG_FILE"
  chmod 600 "$CONFIG_FILE"
  printf 'Created Codex config: %s\n' "$CONFIG_FILE"
fi

printf '\nInstalled Codex Ping.\n'
printf 'Test with:\n'
printf '  CODEX_NOTIFY_MESSAGE="Codex mobile notification test" %q --test\n' "$TARGET_SCRIPT"
