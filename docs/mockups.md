# agentmon — screen mockups

Fullscreen terminal UI. Everything is clickable (tabs, filter chips, table
headers, rows, chart bars, account cards); everything also has a key.
Colors are per harness and used consistently everywhere:

| harness      | color          |
|--------------|----------------|
| Claude Code  | coral `#D97757` |
| OpenCode     | sky `#5AB0F6`   |
| Codex        | green `#10A37F` |
| Muse         | violet `#A78BFA` |
| Gemini CLI   | blue `#4285F4`  |
| Qwen Code    | indigo `#7C6CF2` |
| Antigravity  | teal `#2BC4A0`  |

---

## 1. Overview (tab 1)

```
 agentmon  ● 3 live   scanned 4s ago   range 30d   metric tokens            ⟳ r
 ─────────────────────────────────────────────────────────────────────────────
  Overview   Sessions   Accounts   Models   Projects   Live
 ┌ Filters ─────────┐┌───────────┐┌───────────┐┌───────────┐┌───────────┐
 │ Range            ││ SESSIONS  ││ TOKENS    ││ EST. COST ││ LIVE NOW  │
 │ (•)24h ( )7d     ││   1,204   ││  9.81 B   ││ $4,212    ││    3      │
 │ ( )30d ( )90d    ││ ▁▂▃▅▇█▆▅  ││ ▁▁▂▃▆█▇▅  ││ ▁▂▂▄▆█▇▆  ││ claude 2  │
 │ ( )all          │└───────────┘└───────────┘└───────────┘└───────────┘
 │                  │┌ Daily tokens · stacked by harness ────── hover: Nov 28 ┐
 │ Metric           ││ 412M ┤                         ▆                      │
 │ [tokens] cost    ││      │               ▃        ██ ▇                    │
 │ sessions         ││      │      ▂  ▅    ██  ▆    ███ █  ▄                 │
 │                  ││      │ ▃ ▅ ██ ▇█▇  ███▆▃██▅ ▆████ █▆ █▅               │
 │ Harness          ││    0 ┼──────────────────────────────────────────────  │
 │ [x] ● claude     ││       Nov 03            Nov 18                Dec 03  │
 │ [x] ● opencode   │└─────────────────────────────────────────────────────────┘
 │ [x] ● codex      │┌ When you work (hour × day) ──┐┌ Top models ────────────┐
 │ [x] ● muse       ││    0  3  6  9 12 15 18 21    ││ opus-5-5   ██████ 4.1B │
 │ [ ] ● qwen       ││ Mon ░░░░░░▒▒▓▓██▓▓▒▒▒▒▓▓▒░  ││ muse-spark ████   2.3B │
 │                  ││ Tue ░░░░░░▒▓▓███▓▓▓▒▒▓▓▓▒░  ││ fable-5-2  ██     0.9B │
 │ Account          ││ ...                           ││ big-pickle ▌      0.1B │
 │ [x] alex@… (max) │└───────────────────────────────┘└────────────────────────┘
 │ [x] claude·7f3a… │┌ Accounts ─────────────────────────────────────────────┐
 │ [x] opencode·meta││ ● alex@…    claude  max   ████████████  6.2B  $2,931 │
 │                  ││ ● claude·b21c claude      ███           1.1B  $611   │
 │ Search           ││ ● meta        opencode    ██████        2.3B  $53    │
 │ [ /  ____      ] │└───────────────────────────────────────────────────────┘
 └──────────────────┘
  q quit  r refresh  / search  1-6 tabs  m metric  t range  ? help
```

* Clicking a bar in the daily chart narrows the range to that day.
* Clicking a model / account row adds it as a filter (click again to clear).
* KPI sparklines always show the last 14 days so trends are visible at a glance.

## 2. Sessions (tab 2)

```
  Overview  [Sessions]  Accounts   Models   Projects   Live
 ┌ Filters ─────────┐┌ 1,204 sessions · sorted by last active ▼ ─────────────────────────┐
 │ …same panel…     ││   harness   account     title                    project   model       last  tokens   cost │
 │                  ││ ● claude    alex@…      Add webhook retry queue  payments   opus-5-5   2m    3.1M   $4.10│
 │                  ││ ● opencode  meta        Fix flaky ws reconnect   web-app   muse-spark 14m   812k   $0.21│
 │                  ││   claude    claude·b21c Refactor PDF export…     reports   fable-5-2  3h    22.4M  $61.3│
 │                  ││   codex     codex       Calendar ICS export      sched     gpt-5      5d    1.2M   –    │
 │                  ││   …                                                                                    │
 │                  │└────────────────────────────────────────────────────────────────────────────────────────┘
 └──────────────────┘
```

* Click a column header to sort (click again to reverse).
* Click / Enter on a row opens the session detail.

## 3. Session detail (modal)

```
 ┌ Add webhook retry queue ───────────────────────────────────────── esc close ┐
 │ ● claude   account alex@… (max)   model claude-opus-5-5 (+ haiku-5-5)       │
 │ project  ~/code/payments                 branch main                         │
 │ started  Dec 03 19:25   last active 2m ago   duration 1h 12m   msgs 214     │
 │                                                                              │
 │ Tokens                                                                       │
 │   input        ▏                          12.4k                              │
 │   output       ███                       318.2k                              │
 │   cache read   ████████████████████████   41.0M                              │
 │   cache write  ████                         2.9M                             │
 │   est. cost    $34.12  (API list prices)                                     │
 │                                                                              │
 │ Activity (tokens / hour)   ▁▁▃▅█▇▅▃▂▂▅▆▇█▅▂                                  │
 │                                                                              │
 │ First prompt                                                                 │
 │   stripe webhooks drop events under load, add a retry queue with backoff…   │
 │                                                                              │
 │ Resume   claude --resume 5e1f20aa-…            [ copy ]  [ filter to this ]  │
 │ File     ~/.claude/projects/-Users-…/5e1f20aa-….jsonl                        │
 └──────────────────────────────────────────────────────────────────────────────┘
```

## 4. Accounts (tab 3)

```
  Overview   Sessions  [Accounts]  Models   Projects   Live
 ┌──────────────────────────────┐┌──────────────────────────────┐┌──────────────────────────────┐
 │▌claude  alex@… · Max         ││▌claude  claude·b21c…         ││▌opencode  meta               │
 │ sessions 41   last 2m ago    ││ sessions 12   last 9d ago    ││ sessions 1,154  last 14m     │
 │ tokens 6.2B   est $2,931     ││ tokens 1.1B   est $611       ││ tokens 2.3B   cost $53.30    │
 │ 30d ▁▂▃▅▇█▆▅▃▂▅▆▇█▅▂▁▂▃▅▇█▆▅ ││ 30d ▅▇█▆▁▁▁▁▁▁▁▁▁▁▁▁▁▁▁▁▁▁▁▁ ││ 30d ▂▃▅▇█▆▅▃▂▅▆▇█▅▂▁▂▃▅▇█▆▅▃ ││
 │ last 5h  ███████░░░  41.2M   ││ last 5h  ░░░░░░░░░░  0       ││ last 5h  ██░░░░░░░░  3.9M    │
 └──────────────────────────────┘└──────────────────────────────┘└──────────────────────────────┘
 ┌──────────────────────────────┐┌──────────────────────────────┐
 │▌antigravity  a…@example.com  ││▌codex  ChatGPT plus           │
 │ tier  Starter                ││ 30d window  █░░░░░░░░░  5%    │
 │ Gemini weekly ██████████ 100%││ resets in 12d 4h              │
 │ Claude+GPT    ███████░░░  71%││                               │
 │ resets in 3d 2h              ││                               │
 └──────────────────────────────┘└──────────────────────────────┘
   click a card → filter everything to that account     e  rename account
```

## 5. Models / Projects (tabs 4–5)

```
 ┌ Models ──────────────────────────────────────────────────────────────────────┐
 │ model                   harness    sessions   tokens               est. cost │
 │ claude-opus-5-5         claude          38    ████████████ 4.1B    $1,640    │
 │ muse-spark-1.3-contrib  opencode     1,141    ███████      2.3B       $38    │
 │ claude-fable-5-2        claude           9    ███          0.9B      $410    │
 └──────────────────────────────────────────────────────────────────────────────┘
```

## 6. Live (tab 6)

```
 ┌ Live · refreshes every 5s ───────────────────────────────────────────────────┐
 │ ● claude    payments     "Add webhook retry queue"        pid 24485  2s ago │
 │             last 10 min  ▁▃▅█▇  1.2M tokens   opus-5-5                       │
 │ ● opencode  web-app      "Fix flaky ws reconnect"                    40s ago │
 │             last 10 min  ▁▁▂▅▃  210k tokens   muse-spark-1.3                 │
 └──────────────────────────────────────────────────────────────────────────────┘
```
