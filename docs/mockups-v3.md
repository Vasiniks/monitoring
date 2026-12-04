# agentmon — TUI mockups v3

Plain-text mockups of every screen, decluttered. Colors in the real app follow the harness palette
(claude coral, opencode sky, codex green, muse violet, gemini blue). In the bars, the glyph marks the
series: █ first, ▉ second, ▊ third, ▋ fourth, ▌ fifth (by harness, or by model when one harness is selected).

Changes from v1: small tabs on top; one filter bar (harness, range, device, search); the right side panel holds
live sessions, quotas, alerts, devices and details; the Live tab is gone (live is always in the side panel);
new Devices tab for multi-device sync through a shared folder.

## 01. Dashboard — all harnesses · daily

* All-time tokens is the biggest thing on screen (3-line digits).
* One chart, Daily or Hourly (d). Click a bar to zoom.
* Side panel: live, quotas, alerts, devices.

```
 agentmon     [Dashboard]   Sessions    Accounts    Devices    Models    Projects                                          ● 3 live · synced 1m ago
  [All]  ● Claude   ● OpenCode   ● Codex   ● Muse   ● Gemini       24h   7d  [30d]  90d   all      device: all ▼                         / search
────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────
┌ ALL-TIME TOKENS ─────────────────────────────────────────────────────────────────────────────────────┐ ┌ Live now ─────────────────────────── 3 ─┐
│                                                                                                      │ │ ● claude    payments      2s  macbook   │
│   ▄   ▄   ▄▄▄     ▄▄▄▄▄  ▄▄▄▄                                                                        │ │   Add webhook retry queue               │
│   █   █  █   █       ▄▀  █   █                                                                       │ │ ● opencode  web-app      40s  win-desk  │
│   ▀▀▀▀█  ▄▀▀▀▄      █    █▀▀▀▄        since Mar 2025                                                 │ │   Fix flaky ws reconnect                │
│       █  ▀▄▄▄▀ ██   █    █▄▄▄▀        2,931 sessions · 3 devices                                     │ │ ● claude    identity      3m  macbook   │
│                                                                                                      │ │   Migrate auth to passkeys              │
│   █████████████████████████████████████████████████████████████████████████████▉▉▉▉▉▉▉▉▉▉▉▉▉▊▊▊▊▋▌   │ └─────────────────────────────────────────┘
│                                                                                                      │ ┌ Quotas ────────────────────────── left ─┐
│   █ claude 38.9B     ▉ opencode 6.8B     ▊ muse 1.9B     ▋ codex 0.7B     ▌ gemini 0.4B              │ │ claude alex@ 5h    ━━──────────  18%    │
│                                                                                                      │ │ claude alex@ week  ━━━━━━━─────  59%    │
│   last 30d     9.81B tokens ▲21%        $4,212 est. ▲18%        1,204 sessions ▲12%                  │ │ codex plus 5h      ━━━━━━━━━───  75%    │
└──────────────────────────────────────────────────────────────────────────────────────────────────────┘ └─────────────────────────────────────────┘
┌ Activity · tokens per day ───────────────────────────────────────────────────── click a bar to zoom ─┐ ┌ Alerts ─────────────────────────────────┐
│ [Daily]  Hourly          Nov 28 · 412M   claude 318M · opencode 61M · muse 22M · codex 11M           │ │ QUOTA  claude 5h at 82% on alex@,       │
│  400M ┤                                                                         ▉▉       ▊▊          │ │        resets in 1h 12m                 │
│       │                      ▋▋                      ▉▉                         ▉▉       ▉▉    ▉▉    │ │ SPEND  $142 today, 1.8× daily avg       │
│       │                      ▉▉                      ▉▉          ▋▋ ▉▉          ██       ██    ██    │ └─────────────────────────────────────────┘
│       │ ▋▋                ▉▉ ██          ▉▉ ▉▉       ██          ▉▉ ██ ▊▊       ██ ▉▉    ██    ██    │ ┌ Devices · all-time ────────── OneDrive ─┐
│  200M ┤ ▉▉ ▉▉             ██ ██ ▊▊       ██ ██ ▉▉ ▉▉ ██ ▌▌    ▉▉ ██ ██ ▉▉ ▊▊    ██ ▉▉ ▋▋ ██ ▋▋ ██    │ │ ● macbook     this device               │
│       │ ██ ██       ▉▉ ▉▉ ██ ██ ▉▉ ▉▉ ▊▊ ██ ██ ██ ██ ██ ▉▉ ▉▉ ██ ██ ██ ██ ██ ▋▋ ██ ██ ██ ██ ██ ██    │ │   ━━━━━━━━━━━━━━━━━━━━━━━━━━   31.4B    │
│       │ ██ ██ ▋▋ ▉▉ ██ ██ ██ ██ ██ ██ ██ ██ ██ ██ ██ ██ ██ ██ ██ ██ ██ ██ ██ ██ ██ ██ ██ ██ ██ ██    │ │                                         │
│       │ ██ ██ ██ ██ ██ ██ ██ ██ ██ ██ ██ ██ ██ ██ ██ ██ ██ ██ ██ ██ ██ ██ ██ ██ ██ ██ ██ ██ ██ ██    │ │ ● win-desk    synced 1m ago             │
│     0 ┼───────────────────────────────────────────────────────────────────────────────────────────   │ │   ━━━━━━━━━━━                  13.1B    │
│         Nov 04                                    Nov 18                        ▲          Dec 03    │ │                                         │
└──────────────────────────────────────────────────────────────────────────────────────────────────────┘ │ ● win-laptop  synced 2h ago · asleep    │
┌ Top models ──────────────────────────────────────┐ ┌ Top projects ───────────────────────────────────┐ │   ━━━━                          4.2B    │
│ claude-opus-5-5    ━━━━━━━━━━━━━━━━━━━━━━   4.1B │ │ payments           ━━━━━━━━━━━━━━━━━━━━━   2.4B │ │                                         │
│ muse-spark-1.3     ━━━━━━━━━━━━             2.3B │ │ web-app            ━━━━━━━━━━━━━━━━━       1.9B │ │                                         │
│ claude-sonnet-5-5  ━━━━━━                   1.2B │ │ identity           ━━━━━━━━━━━             1.3B │ │                                         │
│ claude-fable-5-2   ━━━━━                    0.9B │ │ reports            ━━━━━━━━━━              1.1B │ │                                         │
│ qwen3-coder        ━━                       410M │ │ infra              ━━━━━━━                 820M │ │                                         │
└──────────────────────────────────────────────────┘ └─────────────────────────────────────────────────┘ └─────────────────────────────────────────┘
────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────
 1-6 tabs   h harness   t range   d daily/hourly   v device   / search   enter open   ? help   q quit
```

## 02. Dashboard, one harness — filtered to Claude · hourly

* Pick a harness in the filter bar (h cycles, a = all).
* With one harness the chart and split are by model.
* Side panel follows the filter.

```
 agentmon     [Dashboard]   Sessions    Accounts    Devices    Models    Projects                                          ● 2 live · synced 1m ago
   All  [● Claude]  ● OpenCode   ● Codex   ● Muse   ● Gemini      [24h]  7d   30d   90d   all      device: all ▼                         / search
────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────
┌ ALL-TIME TOKENS · CLAUDE CODE ───────────────────────────────────────────────────────────────────────┐ ┌ Live now · claude ────────────────── 2 ─┐
│                                                                                                      │ │ ● claude    payments      2s  macbook   │
│   ▄▄▄▄    ▄▄▄      ▄▄▄   ▄▄▄▄                                                                        │ │   alex@ · Add webhook retry queue       │
│       █  █   █    █   █  █   █                                                                       │ │ ● claude    identity      3m  win-desk  │
│    ▀▀▀▄  ▄▀▀▀▄     ▀▀▀█  █▀▀▀▄        since Mar 2025                                                 │ │   work@acme · Migrate auth to passkeys  │
│   ▄▄▄▄▀  ▀▄▄▄▀ ██  ▄▄▄▀  █▄▄▄▀        812 sessions · 3 accounts · 2 devices                          │ └─────────────────────────────────────────┘
│                                                                                                      │ ┌ Claude quotas ─────────────────── left ─┐
│   ████████████████████████████████████████████████████████████▉▉▉▉▉▉▉▉▉▉▉▉▉▉▉▉▉▉▉▉▊▊▊▊▊▊▊▊▊▊▊▊▊▋▋▋   │ │ alex@ 5h           ━━──────────  18%    │
│                                                                                                      │ │ alex@ week         ━━━━━━━─────  59%    │
│   █ opus 24.1B      ▉ sonnet 8.2B      ▊ fable 5.4B      ▋ haiku 1.2B                                │ │ work@acme 5h       ━━━━━━━━────  64%    │
│                                                                                                      │ │ work@acme week     ━━━━━━━━━━━─  88%    │
│   last 24h     412M tokens ▲38%         $138 est. ▲1.8×         31 sessions ▲9                       │ └─────────────────────────────────────────┘
└──────────────────────────────────────────────────────────────────────────────────────────────────────┘ ┌ Alerts ─────────────────────────────────┐
┌ Activity · tokens per hour · stacked by model ───────────────────────────────── click a bar to zoom ─┐ │ QUOTA  5h at 82% on alex@,              │
│  Daily  [Hourly]          today 14:00 · 61M   opus 44M · sonnet 12M · fable 5M                       │ │        resets in 1h 12m                 │
│   60M ┤                                                                   ▊▊                         │ └─────────────────────────────────────────┘
│       │    ▋▋                                                             ▉▉                         │ ┌ Devices · claude all-time ──────────────┐
│       │ ▋▋ ▉▉ ▉▉                                                 ▉▉    ▉▉ ██                         │ │ ● macbook     this device               │
│       │ ▉▉ ▉▉ ▉▉                                                 ██    ▉▉ ██ ▊▊                      │ │   ━━━━━━━━━━━━━━━━━━━━━━━━━━━━ 31.0B    │
│   30M ┤ ██ ██ ██    ▊▊          ▋▋                         ▉▉ ▉▉ ██ ▉▉ ██ ██ ▉▉                      │ │                                         │
│       │ ██ ██ ██    ██ ▉▉    ██ ██                         ▉▉ ▉▉ ██ ██ ██ ██ ██                      │ │ ● win-desk    synced 1m ago             │
│       │ ██ ██ ██    ██ ██ ▉▉ ██ ██ ██                      ██ ██ ██ ██ ██ ██ ██                      │ │   ━━━━━━━                       7.9B    │
│       │ ██ ██ ██    ██ ██ ██ ██ ██ ██                      ██ ██ ██ ██ ██ ██ ██                      │ │                                         │
│     0 ┼─────────────────────────────────────────────────────────────────────────                     │ │                                         │
│         yesterday 16:00         00:00                   08:00             ▲ 14:00                    │ │                                         │
└──────────────────────────────────────────────────────────────────────────────────────────────────────┘ │                                         │
┌ Top models · 24h ────────────────────────────────┐ ┌ Top projects · 24h ─────────────────────────────┐ │                                         │
│ claude-opus-5-5    ━━━━━━━━━━━━━━━━━━━━━━   288M │ │ payments           ━━━━━━━━━━━━━━━━━━━━━   196M │ │                                         │
│ claude-sonnet-5-5  ━━━━━━                    79M │ │ identity           ━━━━━━━━━━━━━           121M │ │                                         │
│ claude-fable-5-2   ━━━                       38M │ │ reports            ━━━━━━                   58M │ │                                         │
│ claude-haiku-5-5   ━                          7M │ │ docs               ━━━━                     37M │ │                                         │
└──────────────────────────────────────────────────┘ └─────────────────────────────────────────────────┘ └─────────────────────────────────────────┘
────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────
 1-6 tabs   h next harness   a all harnesses   t range   d daily/hourly   / search   ? help   q quit
```

## 03. Sessions — details open in the side panel

* Every session from every harness and device.
* Enter opens details on the right; esc closes.
* y copies the resume command.

```
 agentmon      Dashboard   [Sessions]   Accounts    Devices    Models    Projects                                          ● 3 live · synced 1m ago
  [All]  ● Claude   ● OpenCode   ● Codex   ● Muse   ● Gemini       24h   7d  [30d]  90d   all      device: all ▼                         / search
────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────
┌ 1,204 sessions ───────────────────────────────────────────────────────────────── newest first · s sort ─┐ ┌ Session ─────────────────────── esc ─┐
│     harness  account    title                    project   model          device     last tokens   cost │ │ Add webhook retry queue              │
│ › ● claude   alex@      Add webhook retry queue  payments  opus-5-5       macbook    live   3.1M  $4.10 │ │ ● claude · alex@example.com (Max)    │
│   ● opencode meta       Fix flaky ws reconnect   web-app   muse-spark-1.3 win-desk   live   812k  $0.21 │ │ payments · main · macbook            │
│   ● claude   work@acme  Migrate auth to passkeys identity  sonnet-5-5     win-desk   live   1.4M  $0.96 │ │ started 13:52 · 1h 12m · live        │
│   ● claude   b21c       Refactor PDF export      reports   fable-5-2      macbook      1h  22.4M $61.30 │ │                                      │
│   ● codex    plus       Calendar ICS export      sched     gpt-5.5        macbook      3h   1.2M  $1.84 │ │ TOKENS                          3.1M │
│   ● muse     meta       Summarize incident 412   infra     muse-spark-1.3 macbook      5h   640k      – │ │ cache read   ━━━━━━━━━━━━━─  2.84M   │
│   ● gemini   gemini     Translate onboarding co… web-app   gemini-3-pro   win-laptop   9h   220k      – │ │ cache write  ━─────────────   186k   │
│   ● opencode openrouter Bump deps, fix types     api       deepseek-v4.1  win-desk     1d   1.9M  $0.33 │ │ input        ──────────────  12.4k   │
│   ● claude   alex@      Add rate limiter to API  web-app   sonnet-5-5     win-desk     1d   5.3M $12.80 │ │ output       ──────────────  58.1k   │
│   ● opencode openrouter E2E tests for checkout   api       qwen3-coder    macbook      1d   4.3M  $1.28 │ │ est. cost $4.10 at list prices       │
│   ● opencode openrouter Fix N+1 in reports       reports   qwen3-coder    win-desk     2d   0.1M  $0.04 │ │                                      │
│   ● opencode openrouter Draft 2.4 changelog      docs      qwen3-coder    win-laptop   2d   2.1M  $0.63 │ │ ACTIVITY ▁▂▅▇█▆▅▃▅▆▇█▆▃▂▃▅▆▇▅▃       │
│   ● opencode openrouter Port cron jobs to queue  reports   qwen3-coder    win-laptop   3d   7.5M  $2.26 │ │                                      │
│   ● codex    plus       Investigate memory leak  web-app   gpt-5.5        macbook      4d   7.7M  $2.32 │ │ FIRST PROMPT                         │
│   ● claude   work@acme  Add dark mode toggle     reports   sonnet-5-5     macbook      5d   8.3M $20.00 │ │ stripe webhooks drop events under    │
│   ● codex    plus       Speed up CI cache        web-app   gpt-5.5        macbook      6d   7.0M  $2.10 │ │ load; add a retry queue with         │
│   ● claude   b21c       Clean up feature flags   identity  fable-5-2      win-laptop   1w   7.0M $16.85 │ │ exponential backoff…                 │
│   ● opencode openrouter Add CSV export           reports   qwen3-coder    win-laptop   1w   6.5M  $1.94 │ │                                      │
│   ● opencode meta       Fix timezone bug         api       muse-spark-1.3 win-laptop   2w   6.6M  $1.97 │ │ RESUME                               │
│   ● claude   alex@      Upgrade to Node 24       payments  sonnet-5-5     macbook      2w   7.9M $18.98 │ │ claude --resume 5e1f20aa-…           │
│   ● claude   alex@      Add OpenAPI schema       identity  sonnet-5-5     win-laptop   3w   4.5M $10.69 │ │ y copy · p project · a account       │
│   ● claude   work@acme  Rewrite search indexer   identity  sonnet-5-5     win-laptop   3w   5.6M $13.54 │ │                                      │
│   ● opencode openrouter Tune Postgres indexes    api       qwen3-coder    win-desk     4w   7.5M  $2.25 │ │                                      │
│   ● opencode openrouter Add audit log            api       qwen3-coder    macbook      4w   5.3M  $1.58 │ │                                      │
└─────────────────────────────────────────────────────────────────────────────────────────────────────────┘ └──────────────────────────────────────┘
────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────
 ↑↓ move   enter details   y copy resume   s sort   h harness   v device   / search   esc close panel   q quit
```

## 04. Accounts — one card per account

* Quota bars show what is left and when it resets.
* Enter filters everything to that account; e renames it.
* Side panel: the next resets.

```
 agentmon      Dashboard    Sessions   [Accounts]   Devices    Models    Projects                                          ● 3 live · synced 1m ago
  [All]  ● Claude   ● OpenCode   ● Codex   ● Muse   ● Gemini       24h   7d  [30d]  90d   all      device: all ▼                         / search
────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────
┌ ● Claude Code · Max ──────────────────── 2s ago ─┐ ┌ ● Claude Code · Team ─────────────────── 3m ago ─┐ ┌ Next resets ─────────── soonest first ─┐
│ alex@example.com                                 │ │ work@acme.example                                │ │ 1h 12m   claude alex@ 5h          18%  │
│ 38.2B all-time · 6.2B 30d · 41 sessions · $2,931 │ │ 4.1B all-time · 640M 30d · 9 sessions · $288     │ │ 2h 05m   claude work@acme 5h      64%  │
│ 30d ▃▄▃▃▃▅▃▂▃▃▄▄▃▄▄▆▄▄▅▆▆▇█▆▅██▇█▇               │ │ 30d ▃▃▃▃▂▂▃▃▂▂▃▂▄▂▃▃▃▄▄▄▅▅▅▄▃▄▄▅▄▄               │ │ 3h 40m   codex plus 5h            75%  │
│ 5h         ━━━───────────────   18%  1h 12m      │ │ 5h         ━━━━━━━━━━━━──────   64%  2h 05m      │ │ Mon      claude alex@ week        59%  │
│ week       ━━━━━━━━━━━───────   59%  Mon         │ │ week       ━━━━━━━━━━━━━━━━──   88%  Tue         │ │ Tue      claude work@acme week    88%  │
└──────────────────────────────────────────────────┘ └──────────────────────────────────────────────────┘ │ Dec 07   antigravity a…@ week     71%  │
┌ ● Claude Code · Pro ──────────────────── 9d ago ─┐ ┌ ● opencode · meta ───────────────────── 40s ago ─┐ │ Dec 08   codex plus week          92%  │
│ claude·b21c  (e to name it)                      │ │ provider: meta                                   │ └────────────────────────────────────────┘
│ 2.9B all-time · 1.1B 30d · 12 sessions · $611    │ │ 5.9B all-time · 2.3B 30d · 1,154 sessions · $53  │ ┌ Share of tokens · 30d ─────────────────┐
│ 30d ▆▆▇▆▅▆▄▅▆▆▄▄▅▅▃▄▃▃▃▃▃▂▄▄▄▁▃▃▁▂               │ │ 30d ▃▄▅▃▄▅▂▄▂▅▅▃▄▅▆▄▅▆▅█▇█▇█▆▇▇▇▆█               │ │ ████████████████████▉▉▉▉▉▉▉▉▊▊▊▊▋▋▋▌   │
│                                                  │ │                                                  │ │ █ alex@ 56%   ▉ meta 21%   ▊ b21c 10%  │
│                                                  │ │                                                  │ │ ▋ work@acme 7%   ▌ other 6%            │
└──────────────────────────────────────────────────┘ └──────────────────────────────────────────────────┘ │                                        │
┌ ● opencode · openrouter ──────────────── 1d ago ─┐ ┌ ● Codex · Plus ───────────────────────── 3h ago ─┐ │                                        │
│ provider: openrouter                             │ │ ChatGPT account                                  │ │                                        │
│ 0.9B all-time · 310M 30d · 86 sessions · $41     │ │ 0.7B all-time · 117M 30d · 27 sessions · $27     │ │                                        │
│ 30d ▁▂▃▂▃▁▂▂▂▂▂▃▄▂▃▃▃▂▃▃▃▄▃▃▃▅▄▅▃▅               │ │ 30d ▁▂▁▂▂▁▂▂▁▂▃▂▂▂▂▂▂▂▃▃▃▃▃▃▃▄▃▃▃▄               │ │                                        │
│                                                  │ │ 5h         ━━━━━━━━━━━━━━────   75%  3h 40m      │ │                                        │
│                                                  │ │ week       ━━━━━━━━━━━━━━━━━─   92%  Dec 08      │ │                                        │
└──────────────────────────────────────────────────┘ └──────────────────────────────────────────────────┘ │                                        │
┌ ● antigravity · Starter ───────────────── quota ─┐ ┌ ● gemini ─────────────────────────────── 9h ago ─┐ │                                        │
│ a…@example.com                                   │ │ Gemini CLI                                       │ │                                        │
│ quota only, no usage logs                        │ │ 0.4B all-time · 103M 30d · 20 sessions           │ │                                        │
│ Gemini     ━━━━━━━━━━━━━━━━━━  100%  Dec 07      │ │ 30d ▁▁▁▁▁▁▁▂▁▂▁▁▂▂▂▂▂▂▂▂▂▂▃▂▂▃▃▃▃▃               │ │                                        │
│ Claude+GPT ━━━━━━━━━━━━━─────   71%  Dec 07      │ │                                                  │ │                                        │
│                                                  │ │                                                  │ │                                        │
└──────────────────────────────────────────────────┘ └──────────────────────────────────────────────────┘ └────────────────────────────────────────┘
────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────
 ←→↑↓ move   enter filter to account   e rename   h harness   / search   ? help   q quit
```

## 05. Devices — new · shared-folder sync

* Each device writes one file to a synced folder.
* Every device shows all devices; filter with v.
* No server, no transcripts leave the machine.

```
 agentmon      Dashboard    Sessions    Accounts   [Devices]   Models    Projects                                          ● 3 live · synced 1m ago
  [All]  ● Claude   ● OpenCode   ● Codex   ● Muse   ● Gemini       24h   7d  [30d]  90d   all      device: all ▼                         / search
────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────
┌ 3 devices ────────────────────────────────────────────────── click a row to filter everything to it ─┐ ┌ Add a device ───────────────────────────┐
│   device       os          status                   sessions  all-time   harnesses                   │ │ 1  install, one line:                   │
│ ● macbook      macOS 15    this device · now           1,912     31.4B   claude opencode codex +2    │ │    mac/linux  curl …/install.sh | sh    │
│ ● win-desk     Windows 11  synced 1m ago                 806     13.1B   claude opencode codex       │ │    windows    irm …/install.ps1 | iex   │
│ ● win-laptop   Windows 11  synced 2h ago · asleep        213      4.2B   claude gemini               │ │                                         │
└──────────────────────────────────────────────────────────────────────────────────────────────────────┘ │ 2  point it at the same folder:         │
┌ Tokens by device · 30d ──────────────────────────────────────────────────────────────────────────────┐ │    agentmon sync --folder PATH          │
│ macbook     ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━   7.1B          │ │                                         │
│ win-desk    ━━━━━━━━━━━━━━━━━━━━━━                                                     2.2B          │ │ 3  it appears here within               │
│ win-laptop  ━━━━━                                                                      0.5B          │ │    a minute or two                      │
└──────────────────────────────────────────────────────────────────────────────────────────────────────┘ └─────────────────────────────────────────┘
┌ How sync works ──────────────────────────────────────────────────────────────────────────────────────┐ ┌ This device ────────────────────────────┐
│ Each device writes one small file to the sync folder:  ~/OneDrive/agentmon/<device>.db               │ │ name     macbook  (r to rename)         │
│ It holds usage counts, models, accounts, projects and session titles. No transcripts, no logins.     │ │ folder   ~/OneDrive/agentmon            │
│ Every device reads every file, so any machine shows all of them. Delay = your sync service.          │ │ wrote    12s ago · 1.8 MB               │
│ Live sessions on other devices show up when their file syncs (usually under a minute).               │ │ read     3 files · 4.1 MB total         │
└──────────────────────────────────────────────────────────────────────────────────────────────────────┘ └─────────────────────────────────────────┘
────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────
 ↑↓ move   enter filter to device   r rename this device   f change folder   / search   ? help   q quit
```

## 06. Models — Projects tab uses the same layout

* Ranked table with share bars; enter filters to a model.
* Side panel: the selected model by account.
* Projects: same table, by project.

```
 agentmon      Dashboard    Sessions    Accounts    Devices   [Models]   Projects                                          ● 3 live · synced 1m ago
  [All]  ● Claude   ● OpenCode   ● Codex   ● Muse   ● Gemini       24h   7d  [30d]  90d   all      device: all ▼                         / search
────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────
┌ 12 models ────────────────────────────────────────────────────────── click a row to filter · s sort ─┐ ┌ claude-opus-5-5 ────────────────────────┐
│    model               harness     sessions   tokens   share                                    cost │ │ ● claude · 198 sessions · 3 accounts    │
│ › claude-opus-5-5     claude           198     4.1B   ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━  $1,640 │ │                                         │
│   muse-spark-1.3      opencode       1,141     2.3B   ━━━━━━━━━━━━━━━━━━━━━                      $38 │ │ TOKENS · 30D                    4.1B    │
│   claude-sonnet-5-5   claude           293     1.2B   ━━━━━━━━━━━                               $139 │ │ ▁▂▃▅▇█▆▅▃▂▅▆▇█▅▂▁▂▃▅▇█▆▅▃▂▅▆▇           │
│   claude-fable-5-2    claude           178     900M   ━━━━━━━━                                  $410 │ │                                         │
│   qwen3-coder         opencode         103     410M   ━━━━                                     $8.82 │ │ est. cost        $1,640 (list price)    │
│   deepseek-v4.1       opencode          93     105M   ━                                        $5.92 │ │ cache hit        94%                    │
│   gpt-5.5             codex             27     117M   ━                                       $26.66 │ │                                         │
│   gemini-3-pro        gemini            20      70M   ━                                            – │ │ BY ACCOUNT                              │
│   claude-haiku-5-5    claude           151      50M   ━                                        $1.01 │ │ alex@          ━━━━━━━━━━━━━━  82%      │
│   gpt-5.4-mini        codex             26      31M   ━                                        $7.30 │ │ work@acme      ━━              12%      │
│                                                                                                      │ │ b21c           ━                6%      │
│   2 more with no usage in this range · Projects tab: same table, one row per project                 │ │                                         │
└──────────────────────────────────────────────────────────────────────────────────────────────────────┘ └─────────────────────────────────────────┘
────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────
 ↑↓ move   enter filter to model   s sort   h harness   / search   ? help   q quit
```

## 07. Terminal support — how each terminal draws the graphics

* Blocks number by default; lines number in macOS Terminal.app.
* Basic character set for the old Windows console.
* Check any terminal with scripts/glyphcheck.py.

```
┌ Big number · blocks · default ─────────────────┐ ┌ Big number · lines · macOS Terminal.app ───────┐ ┌ Basic set · old Windows console ───────────┐
│                                                │ │                                                │ │ bars    ██████████████░░░░░░░░  64%        │
│   ▄   ▄   ▄▄▄     ▄▄▄▄▄  ▄▄▄▄                  │ │   ╻ ╻ ┏━┓   ╺━┓ ┳━┓                            │ │ trend    ░░▒▒▓▓█▓▓▒░░▒▓█                   │
│   █   █  █   █       ▄▀  █   █                 │ │   ┗━┫ ┣━┫     ┃ ┣━┫                            │ │ box     ┌─┬─┐ └─┴─┘ ├─┼─┤                  │
│   ▀▀▀▀█  ▄▀▀▀▄      █    █▀▀▀▄                 │ │     ╹ ┗━┛ •   ╹ ┻━┛                            │ │ marks   ● ■ ▲ ▼ ↑ ↓ · …                    │
│       █  ▀▄▄▄▀ ██   █    █▄▄▄▀                 │ │                                                │ │                                            │
│                                                │ │                                                │ │ Only characters that every Windows         │
│ Solid wherever the terminal draws blocks       │ │ Terminal.app's fonts leave gaps between block  │ │ console font has.                          │
│ itself, or its font's blocks fill the cell.    │ │ rows; line characters always join.             │ │                                            │
│                                                │ │                                                │ │                                            │
└────────────────────────────────────────────────┘ └────────────────────────────────────────────────┘ └────────────────────────────────────────────┘
┌ Terminals ───────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────┐
│ terminal                               draws blocks itself  number   glyphs    how it was checked                                                │
│ ● cmux (Ghostty)                       yes                  blocks   unicode   fonts checked; Ghostty draws block and box characters itself      │
│ ● macOS Terminal.app                   no, gaps             lines    unicode   screenshot here: blocks striped, line characters join             │
│ ● iTerm2 · WezTerm · kitty · Alacritty yes                  blocks   unicode   expected from their docs, not run here                            │
│ ● VS Code terminal                     yes                  blocks   unicode   expected from its docs, not run here                              │
│ ● Windows Terminal                     yes                  blocks   unicode   font checked (Cascadia Mono); confirm with glyphcheck on win-desk │
│ ● Windows console (conhost)            no, font fills       blocks   basic     font checked (WGL4 set); confirm with glyphcheck --basic          │
│ ● Linux: GNOME Terminal · Konsole      yes                  blocks   unicode   expected from their docs, not run here                            │
└──────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────┘
┌ Rules ───────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────┐
│ Only characters every checked font has: ▀ ▄ █, box lines, ● ■ ▲ ▼ ↑ ↓ · …  (the mockups no longer use ◆ ○ ⟳ ▾ ▶).                                │
│ Picked automatically: TERM_PROGRAM=Apple_Terminal → lines number.  Windows console without Windows Terminal → basic set.                         │
│ Override in config.toml: big_number = "blocks" | "lines", glyphs = "unicode" | "basic"   (or AGENTMON_GLYPHS=basic).                             │
│ Check any terminal yourself:  python3 scripts/glyphcheck.py   (add --basic for the Windows console set).                                         │
└──────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────┘
```
