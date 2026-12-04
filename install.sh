#!/bin/sh
# agentmon installer for macOS / Linux
#
#   curl -fsSL https://raw.githubusercontent.com/Vasiniks/monitoring/main/install.sh | sh
#
# Installs uv (if missing), then agentmon as an isolated tool with its own
# Python, and puts the `agentmon` and `mntr` commands in a directory that is
# already on your PATH, so they work right away in the same terminal.
# Re-run to update. Uninstall: uv tool uninstall agentmon
#
# Env overrides: AGENTMON_REPO, AGENTMON_REF (branch/tag), AGENTMON_SRC (any
# path/URL uv understands, e.g. a local checkout), UV_TOOL_BIN_DIR.
set -eu

REPO="${AGENTMON_REPO:-https://github.com/Vasiniks/monitoring}"
REF="${AGENTMON_REF:-main}"
ORIG_PATH="$PATH"   # the PATH of the terminal that ran us

say()  { printf '\033[38;2;255;122;89m◆\033[0m %b\n' "$*"; }
warn() { printf '\033[33m!\033[0m %b\n' "$*" >&2; }
on_path() { case ":$ORIG_PATH:" in *":$1:"*|*":$1/:"*) return 0 ;; esac; return 1; }

# Installing from a checkout? (./install.sh)
SRC="${AGENTMON_SRC:-}"
if [ -z "$SRC" ]; then
  case "$0" in
    */install.sh|install.sh)
      DIR=$(cd "$(dirname "$0")" 2>/dev/null && pwd || true)
      if [ -n "$DIR" ] && [ -f "$DIR/pyproject.toml" ] && grep -q '^name = "agentmon"' "$DIR/pyproject.toml"; then
        SRC="$DIR"
      fi
      ;;
  esac
fi
[ -n "$SRC" ] || SRC="$REPO/archive/refs/heads/$REF.tar.gz"

# 1) uv
if ! command -v uv >/dev/null 2>&1; then
  for d in "$HOME/.local/bin" "$HOME/.cargo/bin"; do
    [ -x "$d/uv" ] && PATH="$d:$PATH" && break
  done
fi
if ! command -v uv >/dev/null 2>&1; then
  say "installing uv (fast Python package manager from astral.sh)…"
  if command -v curl >/dev/null 2>&1; then
    curl -LsSf https://astral.sh/uv/install.sh | sh >/dev/null
  else
    wget -qO- https://astral.sh/uv/install.sh | sh >/dev/null
  fi
  PATH="$HOME/.local/bin:$HOME/.cargo/bin:$PATH"
fi

# 2) where the commands go: the first user-writable directory already on PATH
BIN_DIR="${UV_TOOL_BIN_DIR:-}"
if [ -z "$BIN_DIR" ]; then
  for d in "$HOME/.local/bin" "$HOME/bin" "$HOME/.bin" /opt/homebrew/bin /usr/local/bin /home/linuxbrew/.linuxbrew/bin; do
    on_path "$d" || continue
    mkdir -p "$d" 2>/dev/null || continue
    [ -w "$d" ] || continue
    BIN_DIR="$d"
    break
  done
fi
[ -n "$BIN_DIR" ] || BIN_DIR="$HOME/.local/bin"
mkdir -p "$BIN_DIR"
export UV_TOOL_BIN_DIR="$BIN_DIR"

# 3) agentmon
say "installing agentmon from $SRC"
uv tool install --force --quiet --python 3.12 --from "$SRC" agentmon

echo
"$BIN_DIR/agentmon" doctor 2>/dev/null || true
echo
if on_path "$BIN_DIR"; then
  say "done. \033[1magentmon\033[0m and \033[1mmntr\033[0m are on your PATH ($BIN_DIR):"
else
  # nothing writable on PATH: add BIN_DIR to the shell profile for new terminals
  uv tool update-shell >/dev/null 2>&1 || true
  say "done. Commands are in $BIN_DIR, added to your shell profile for new terminals."
  warn "for this terminal, run:  export PATH=\"$BIN_DIR:\$PATH\""
fi
printf '  mntr            open the dashboard (same as agentmon)\n  mntr stats      quick summary in the terminal\n  mntr --demo     try it on sample data\n'
