# agentmon

**One dashboard for every AI coding agent you run, across every account.**
A fullscreen, colorful, mouse-clickable terminal UI that reads the local logs of
Claude Code, OpenCode, Codex, Muse, Gemini CLI, Qwen Code and Antigravity and
shows sessions, tokens, cost, models, projects, quotas and what's running right now.

![Overview](docs/screenshots/overview.png)

## Install (one line)

**macOS / Linux**

```sh
curl -fsSL https://raw.githubusercontent.com/Vasiniks/monitoring/main/install.sh | sh
```

**Windows (PowerShell)**

```powershell
irm https://raw.githubusercontent.com/Vasiniks/monitoring/main/install.ps1 | iex
```

This installs two commands straight onto your PATH: **`agentmon`** and its short
alias **`mntr`**. They work immediately in the same terminal; no restart or shell
edits needed. The installer sets up [uv](https://docs.astral.sh/uv/) if you don't
have it, and agentmon gets its own Python, so your system Python is untouched.
Re-run the same line to update.

```sh
mntr                # open the dashboard (same as `agentmon`)
mntr stats          # quick summary without the TUI
mntr --demo         # try it on generated sample data
mntr doctor         # which harnesses were found, and where
```

From a checkout: `./install.sh` (or `.\install.ps1`).

## Uninstall (one line)

**macOS / Linux**

```sh
curl -fsSL https://raw.githubusercontent.com/Vasiniks/monitoring/main/uninstall.sh | sh
```

**Windows (PowerShell)**

```powershell
irm https://raw.githubusercontent.com/Vasiniks/monitoring/main/uninstall.ps1 | iex
```

Removes `agentmon` / `mntr`, the index cache and agentmon's config (settings and
account names). The Claude Code, OpenCode, Codex, … logs it reads are never touched,
and uv stays installed.

## What you get

| Tab | |
|---|---|
| **① Overview** | KPI tiles with 14-day sparklines, activity over time stacked by harness (hover for a breakdown, click a bar to zoom into that day), a weekday × hour heatmap, top models / accounts / projects (click any row to filter) |
| **② Sessions** | every session from every harness in one sortable table (click headers), live sessions marked; enter/click opens details: token breakdown, models used, hourly activity, first prompt, the exact **resume command** (press `y` to copy) |
| **③ Accounts** | one card per account: plan, sessions, tokens, cost, 30-day sparkline, last-5-hours load, and **quota meters** with reset times (Codex rate limits, Antigravity per-account quotas). Click to filter, `e` to give it a name |
| **④ Models / ⑤ Projects** | ranked tables with share bars; click a row to filter everything to it |
| **⑥ Live** | sessions that are running right now (Claude Code processes, recently written OpenCode/Codex/Muse sessions) |

The left sidebar filters everything at once: time range (24h / 7d / 30d / 90d / all),
metric (tokens / cost / output / sessions), search, harness, account and model.

| | |
|---|---|
| ![Sessions](docs/screenshots/sessions.png) | ![Accounts](docs/screenshots/accounts.png) |
| ![Session detail](docs/screenshots/detail.png) | ![Models](docs/screenshots/models.png) |

### Keys

`1`–`6` tabs · `t` range · `m` metric · `/` search · `c` clear filters · `r` rescan ·
`e` rename account · `enter` details · `y` copy resume command · `?` help ·
`ctrl+p` palette (themes, screenshot) · `q` quit. Everything is also clickable.

## Supported harnesses

| Harness | Reads | Accounts |
|---|---|---|
| **Claude Code** | `~/.claude/projects/**/*.jsonl` (+ subagents), plus `~/.claude-*` and `$CLAUDE_CONFIG_DIR` dirs | per message, from the account recorded in the transcript, so `/login` switches mid-session are split correctly. Emails and plans come from `.claude.json` |
| **OpenCode** | `~/.local/share/opencode/opencode.db` (read-only) | per provider (anthropic, openrouter, ollama, …); subagent sessions roll into their parent |
| **Codex** | `~/.codex/sessions/**/rollout-*.jsonl` | plan + rate-limit windows from the latest session |
| **Muse** | `~/.local/share/muse/sessions/**/session.jsonl` | per provider |
| **Gemini CLI** | `~/.gemini/tmp/*/chats/session-*.json` | – |
| **Qwen Code** | `~/.qwen/usage_record.jsonl` + chat logs | – |
| **Antigravity** | quota snapshots from Antigravity Tools (`~/.antigravity_tools/accounts`) | one card per Google account; only quota fields are read, never tokens |

Paths are the same on Windows under `%USERPROFILE%`.

## How it works

* A background thread indexes everything into a small SQLite cache
  (`~/Library/Caches/agentmon`, `~/.cache/agentmon`, `%LOCALAPPDATA%\agentmon`).
  The first scan of a large history takes under a minute. After that, only bytes
  appended since the last scan are read, so refreshes (every 10s) take milliseconds.
* Claude Code writes each streamed message several times; usage is de-duplicated on
  `message.id + requestId` across all files, so resumed and forked sessions aren't double-counted.
* **Cost:** OpenCode's own recorded cost is used as-is. Claude Code is shown at **API
  list prices** (subscriptions aren't billed per token, so treat it as "what this would
  have cost"). Codex uses approximate OpenAI list prices. Override any price in the config.
* Nothing leaves your machine. agentmon makes no network calls.

## Linking devices

Link your machines over Tailscale to see all their usage together. Each device runs `mntr serve`.

```sh
mntr link                # on the first device: create a key and print it
mntr link 9pX2kT…        # on each other device: paste the key
mntr devices             # list linked devices (e.g. win-desk, mac-mini)
mntr pull                # pull now (mntr serve also pulls every 30 s)
mntr unlink win-desk     # forget one device; `mntr unlink` removes the key and all pulled data
mntr serve --install     # start mntr serve at login (--uninstall to stop)
```

`mntr link` offers to start `mntr serve` at login. What is shared: session titles, models, project names, branches, token counts and costs,
read-only and only over your tailnet with the key. Prompts, file paths and account emails never leave the device.

## Configuration

`agentmon config` creates and prints the path of `config.toml`:

```toml
refresh_seconds = 10
disabled = ["qwen"]                    # skip harnesses
claude_dirs = ["~/work/.claude"]       # extra Claude config dirs (one per account)

[labels]                               # or press `e` on an account card
"claude:0b1c2d3e-…" = "personal max"

[pricing."my-local-model"]             # USD per million tokens
input = 0.2
output = 0.8
```

## Development

```sh
uv venv && uv pip install -e '.[dev]'
.venv/bin/pytest            # parsers, queries, pricing, TUI smoke test
.venv/bin/agentmon --demo   # UI on synthetic data
```

Layout: `collectors/` (one per harness, incremental and idempotent) → `store.py`
(SQLite index) → `query.py` (filters and aggregations) → `tui/` (Textual app, custom
charts in `charts.py`). Screen mockups live in [`docs/mockups.md`](docs/mockups.md).
