#!/bin/sh
# agentmon uninstaller for macOS / Linux
#
#   curl -fsSL https://raw.githubusercontent.com/Vasiniks/monitoring/main/uninstall.sh | sh
#
# Removes the `agentmon` and `mntr` commands, agentmon's index cache and its
# config (settings, account names). It never touches the Claude Code, OpenCode,
# Codex, … data it reads, and leaves uv installed.
set -eu

say()  { printf '\033[38;2;255;122;89m◆\033[0m %b\n' "$*"; }

# 1) commands
if ! command -v uv >/dev/null 2>&1; then
  for d in "$HOME/.local/bin" "$HOME/.cargo/bin"; do
    [ -x "$d/uv" ] && PATH="$d:$PATH" && break
  done
fi
# stop the start-at-login service first, while the command still exists
if command -v mntr >/dev/null 2>&1; then
  mntr serve --uninstall >/dev/null 2>&1 || true
elif command -v agentmon >/dev/null 2>&1; then
  agentmon serve --uninstall >/dev/null 2>&1 || true
fi
if command -v uv >/dev/null 2>&1 && uv tool list 2>/dev/null | grep -q '^agentmon '; then
  uv tool uninstall agentmon >/dev/null 2>&1
  say "removed the agentmon and mntr commands"
else
  say "agentmon commands were not installed"
fi

# 2) data agentmon created
wipe() {
  [ -d "$1" ] || return 0
  case "$1" in
    */agentmon) rm -rf "$1" ;;
    *)  # a custom AGENTMON_*_DIR: only remove our own files
      rm -f "$1/index.sqlite" "$1/index.sqlite-wal" "$1/index.sqlite-shm" "$1/config.toml" "$1/labels.json"
      rmdir "$1" 2>/dev/null || true ;;
  esac
  say "removed $1"
}
if [ "$(uname -s)" = Darwin ]; then
  wipe "${AGENTMON_CACHE_DIR:-$HOME/Library/Caches/agentmon}"
else
  wipe "${AGENTMON_CACHE_DIR:-${XDG_CACHE_HOME:-$HOME/.cache}/agentmon}"
fi
wipe "${AGENTMON_CONFIG_DIR:-${XDG_CONFIG_HOME:-$HOME/.config}/agentmon}"

say "agentmon is uninstalled. Your agents' own logs were not touched."
