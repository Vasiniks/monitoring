# agentmon

**One dashboard for every AI coding agent you run, across every account and device.**
A fullscreen, colorful, mouse-clickable terminal UI that reads the local logs of
Claude Code, OpenCode, Codex, Muse, Gemini CLI, Qwen Code and Antigravity and
shows sessions, tokens, cost, models, projects, quotas and what's running right now.

![Dashboard](docs/screenshots/dashboard.png)

All screenshots show `mntr --demo`: the data is made up.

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
| **1 dashboard** | the all-time total in big digits, a ring with each harness's share, a year of activity as a calendar (arrow keys pick a day, enter opens its sessions), the top models' tokens per day or per hour, and a side panel with the live sessions, the quotas and the linked devices |
| **2 sessions** | every session from every harness, grouped by device (this one first), newest first, live ones marked. Enter opens the details: device, account, tokens, models, activity and the exact **resume command** (`y` copies it). `/` searches |
| **3 devices** | this device and the linked ones: each one's share as a ring, its state, last pull and tokens, its accounts as one bar, tokens per day stacked by device, and what the last pulls brought. Enter filters to a device, `p` pulls now |
| **4 accounts** | a card per device with the accounts used on it: tokens, share, **quota meters** and tokens per day by account. Under the cards every account across its devices. Enter filters to an account, `e` gives it a name |
| **5 models** | models ranked by tokens, with their share, the devices they ran on and cost at list prices, and a chart each for the top five to one scale. Enter filters to a model |
| **6 projects** | projects sized by their tokens, with the last week's trend, their split by harness and the devices they were worked on. Enter filters to a project |

A quota belongs to the account, so it counts every device signed in to it, linked or not. Its bar
has two tones: the brighter part is what one device used (an estimate), the rest was used elsewhere.
On a device's card that is the card's device; in the table it is this device, or the one `v` picked.
With no other device linked a bar has one tone. A bar turns yellow from 75% used and red from 90%.

The top bar filters everything at once: harness, metric (tokens / cost / output / sessions)
and time range (24h / 7d / 30d / 90d / all). With other devices linked it starts with the devices:
the one in scope is lit (`v` moves on, a click picks one). A search or a picked row shows up as a
chip next to it; `c` clears them all.

Each live session is a fish in its harness colour, swimming in the empty part of the screen.
It grows with the session's tokens and swims faster while the session works.

| | |
|---|---|
| ![Sessions](docs/screenshots/sessions.png) | ![Devices](docs/screenshots/devices.png) |
| ![Accounts](docs/screenshots/accounts.png) | ![Models](docs/screenshots/models.png) |

### Keys

| Key | |
|---|---|
| `1`–`6` | switch tab |
| `tab` / `shift+tab` | next / previous tab |
| `h` / `H` | next / previous harness |
| `a` | all harnesses |
| `t` / `T` | next / previous time range |
| `m` | metric |
| `d` | model charts: daily / hourly |
| `v` | cycle the device: all devices, then each one |
| `/` | search sessions (enter keeps the search, esc drops it) |
| `c` | clear filters |
| `←` `→` | dashboard: move the calendar's day a week back or forward |
| `↑` `↓` or `k` `j` | dashboard: a day back or forward · other tabs: select a row |
| `enter` | dashboard: that day's sessions · sessions: details · other tabs: filter to the row |
| `y` | sessions: copy the resume command |
| `e` | accounts: rename the account (enter saves, esc cancels) |
| `p` | pull from linked devices now |
| `r` | replay the opening |
| `R` | rescan |
| `M` | motion: full / still |
| `?` | help |
| `esc` | back, one step at a time: details, the picked day, filters, then quit |
| `q` | quit |

Tabs, filters, days, rows and devices are also clickable.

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

* A background thread indexes everything into a small SQLite file
  (`~/Library/Caches/agentmon`, `~/.cache/agentmon`, `%LOCALAPPDATA%\agentmon`).
  The first scan of a large history takes under a minute. After that, only bytes
  appended since the last scan are read, so refreshes (every 10s) take milliseconds.
* **Claude tokens are counted the way Claude Code's own stats count them:** every transcript
  line adds its usage, and a reply is written as several lines that repeat it. That is 2-3x the
  tokens actually processed, mostly cache reads. Cost and request counts are counted once per
  reply (de-duplicated on `message.id + requestId` across all files). Each line is read once, so
  a rescan or a restart never counts it twice.
* Claude Code deletes old transcripts. The index keeps its rows when a transcript goes. Days
  whose transcripts are already gone are imported from Claude Code's `stats-cache.json` as
  estimates (what its stats count minus what mntr read itself). They are kept in the totals and
  marked: every total that includes them starts with `≈` (the big number has a small `≈` over
  it), and the dashboard says how much of the all-time total is estimated. On the calendar a day
  that is mostly imported is drawn as two thin bars (an outline where the terminal lacks the
  finer block characters), and its line says how much of it was imported. An imported day has
  no hours, so the hourly charts spread it evenly over its day, dimmed. Imported days are a
  per-day total; they are put on the account that recorded the most that day.
* The index keeps its history across upgrades (the old file is copied to `index.sqlite.v4.bak`
  before the upgrade to version 5). An older build opening a newer index rebuilds it from the
  transcripts still on disk, so after a downgrade use that copy to get the history back.
* **Cost:** OpenCode's own recorded cost is used as-is. Claude Code is shown at **API
  list prices** (subscriptions aren't billed per token, so treat it as "what this would
  have cost"). Codex uses approximate OpenAI list prices. Override any price in the config.
* Nothing leaves your machine unless you link devices (below). Without a link, agentmon makes no network calls.

## Linking devices

Link your machines over Tailscale to see all their usage together. Each device runs `mntr serve`.

```sh
mntr link                # on the first device: create a key and print it
mntr link 9pX2kT…        # on each other device: paste the key
mntr devices             # list linked devices (e.g. win-desk, mac-mini)
mntr pull                # pull now (mntr serve also pulls every 30 s)
mntr unlink win-desk     # forget one device; `mntr unlink` removes the key and all pulled data
mntr serve --install     # start mntr serve at login (--uninstall to stop)
mntr serve --wait        # wait for Tailscale to come up instead of exiting
```

`mntr link` offers to start `mntr serve` at login. What is shared: session titles, models, project names, branches, token counts and costs,
read-only and only over your tailnet with the key. Prompts, file paths and account emails never leave the device.

In the dashboard, the Devices tab (`3`) lists the linked devices, `v` filters by device and `p` pulls now.
While it is open the dashboard pulls every 30 s too, unless this device's `mntr serve` is running and does it already.

**Check it on your own devices** (say `mac-mini` and `win-desk`, both signed in to the same Tailscale account):

1. On `mac-mini`: run `mntr link`, answer yes to start at login (or run `mntr serve` in a second terminal), and copy the key it prints.
2. On `win-desk`: run `mntr link 9pX2kT…` with that key. It should say it found a device and how many rows it pulled.
3. On either one: `mntr devices` lists both, each with its tokens.
4. Open `mntr` and press `3`: both devices are listed, and `p` pulls again.
5. To undo it: `mntr unlink` on each device, then `mntr serve --uninstall`.

## Configuration

`agentmon config` creates and prints the path of `config.toml`:

```toml
refresh_seconds = 10
disabled = ["qwen"]                    # skip harnesses
claude_dirs = ["~/work/.claude"]       # extra Claude config dirs (one per account)

glyphs = "auto"                        # drawing characters, see below
motion = "full"                        # "still" freezes the water
device_name = "mac-mini"               # what linked devices call this one (default: its Tailscale host name)
sync_port = 47100                      # the port `mntr serve` listens on

[labels]                               # or press `e` on an account card
"claude:0b1c2d3e-…" = "personal max"

[pricing."my-local-model"]             # USD per million tokens
input = 0.2
output = 0.8
```

**`glyphs`** picks the characters the ring, the activity squares and the fish are drawn with.
`"auto"` uses the finest set your terminal is known to draw; if you see boxes or question marks,
name a coarser one: `"octant"`, `"sextant"`, `"quadrant"` or `"half"` (finest to coarsest).
`python3 scripts/glyphcheck.py` prints them all so you can see which ones your terminal shows.

**`motion = "still"`** shows everything at once: nothing draws itself in, no number rolls, and the
water settles and then stays as it is. Everything else works the same. `M` switches between full and
still until mntr closes.

Environment variables:

| Variable | |
|---|---|
| `AGENTMON_GLYPHS` | a glyph set, as above. Used while `glyphs` is `"auto"` |
| `AGENTMON_MOTION` | `still` does the same as `motion = "still"` |
| `AGENTMON_HERO` | how the big number is drawn: `blocks` or `lines` |
| `AGENTMON_CONFIG_DIR` | where `config.toml` and the account names live |
| `AGENTMON_CACHE_DIR` | where the index cache lives |

```sh
AGENTMON_GLYPHS=quadrant AGENTMON_MOTION=still mntr
```

## Development

```sh
uv venv && uv pip install -e '.[dev]'
.venv/bin/pytest            # parsers, queries, pricing, TUI smoke test
.venv/bin/agentmon --demo   # UI on synthetic data
```

Layout: `collectors/` (one per harness, incremental and idempotent) → `store.py`
(SQLite index) → `query.py` (filters and aggregations) → `tui/` (a Textual app with one
`Canvas`; `views/` draws each tab into a buffer of cells, `state.py` handles keys and clicks,
`water/` is the aquarium). `sync/` links devices over Tailscale.
