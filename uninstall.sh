#!/usr/bin/env bash
set -euo pipefail

CODEX_HOME_DIR="${CODEX_HOME:-"$HOME/.codex"}"
CONFIG_FILE="${CODEX_CONFIG:-"$CODEX_HOME_DIR/config.toml"}"
TARGET_SCRIPT="$CODEX_HOME_DIR/codex-ping.py"
LEGACY_TARGET_SCRIPT="$CODEX_HOME_DIR/codex-notify.py"
LEGACY_SCRIPT="$CODEX_HOME_DIR/notify-applewatch.sh"
notify_line="notify = [\"$TARGET_SCRIPT\"]"
legacy_target_notify_line="notify = [\"$LEGACY_TARGET_SCRIPT\"]"
legacy_notify_line="notify = [\"$LEGACY_SCRIPT\"]"

if [[ -f "$CONFIG_FILE" ]]; then
  timestamp="$(date '+%Y%m%d%H%M%S')"
  cp -p "$CONFIG_FILE" "$CONFIG_FILE.bak.$timestamp"
  tmp_file="$(mktemp)"
  awk -v installed="$notify_line" -v legacy_target="$legacy_target_notify_line" -v legacy="$legacy_notify_line" '
    $0 == installed { next }
    $0 == legacy_target { next }
    $0 == legacy { next }
    { print }
  ' "$CONFIG_FILE" > "$tmp_file"
  cat "$tmp_file" > "$CONFIG_FILE"
  rm -f "$tmp_file"
  printf 'Removed installed notify hook from: %s\n' "$CONFIG_FILE"
fi

if [[ -f "$TARGET_SCRIPT" ]]; then
  rm -f "$TARGET_SCRIPT"
  printf 'Removed: %s\n' "$TARGET_SCRIPT"
fi

if [[ -f "$LEGACY_TARGET_SCRIPT" ]]; then
  rm -f "$LEGACY_TARGET_SCRIPT"
  printf 'Removed: %s\n' "$LEGACY_TARGET_SCRIPT"
fi

if [[ -f "$LEGACY_SCRIPT" ]]; then
  rm -f "$LEGACY_SCRIPT"
  printf 'Removed: %s\n' "$LEGACY_SCRIPT"
fi

printf 'Provider config left in place: %s/codex-ping.env\n' "$CODEX_HOME_DIR"
