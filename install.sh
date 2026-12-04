#!/bin/sh
# agentmon installer for macOS / Linux
#
#   curl -fsSL https://raw.githubusercontent.com/Vasiniks/monitoring/main/install.sh | sh
#
# Installs uv (if missing) and then agentmon as an isolated tool with its own
# Python, so it doesn't touch your system Python. Re-run to update.
#
# Env overrides: AGENTMON_REPO, AGENTMON_REF (branch/tag), AGENTMON_SRC (any
# path/URL uv understands, e.g. a local checkout).
set -eu

REPO="${AGENTMON_REPO:-https://github.com/Vasiniks/monitoring}"
REF="${AGENTMON_REF:-main}"

say()  { printf '\033[38;2;255;122;89m◆\033[0m %b\n' "$*"; }
warn() { printf '\033[33m!\033[0m %s\n' "$*" >&2; }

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

# 2) agentmon
say "installing agentmon from $SRC"
uv tool install --force --quiet --python 3.12 --from "$SRC" agentmon
uv tool update-shell >/dev/null 2>&1 || true

BIN_DIR=$(uv tool dir --bin 2>/dev/null || echo "$HOME/.local/bin")
if command -v agentmon >/dev/null 2>&1 || [ -x "$BIN_DIR/agentmon" ]; then
  echo
  "$BIN_DIR/agentmon" doctor 2>/dev/null || true
  echo
  say "done. Run \033[1magentmon\033[0m (open a new terminal if the command isn't found)."
  printf '  agentmon          open the dashboard\n  agentmon stats    quick summary in the terminal\n  agentmon --demo   try it on sample data\n'
else
  warn "installed, but $BIN_DIR is not on your PATH yet — open a new terminal."
fi
