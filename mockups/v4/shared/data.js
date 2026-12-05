/* agentmon v4 mockups: shared demo data. Made up. Classic script, sets window.AGENTMON_DEMO.
   Deterministic (seeded), so every mockup shows the same numbers. Do not edit from a mockup;
   extend a copy inside your own folder if you need more. */
(function () {
  function mulberry32(a) {
    return function () {
      a |= 0; a = (a + 0x6D2B79F5) | 0;
      let t = Math.imul(a ^ (a >>> 15), 1 | a);
      t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
      return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
    };
  }
  const rng = mulberry32(42);
  const DAY = 86400000;
  const NOW = new Date('2026-12-04T14:55:00');          // demo "now" (local time)
  const START = new Date('2025-03-11T00:00:00');
  const today = new Date(NOW.getFullYear(), NOW.getMonth(), NOW.getDate());

  const harnesses = [
    { id: 'claude',   name: 'Claude Code', color: '#E8875F', allTime: 38.9e9, since: '2025-03-11' },
    { id: 'opencode', name: 'OpenCode',    color: '#5AB0F6', allTime: 6.8e9,  since: '2025-07-02' },
    { id: 'muse',     name: 'Muse',        color: '#B392FF', allTime: 1.9e9,  since: '2026-05-18' },
    { id: 'codex',    name: 'Codex',       color: '#19C39B', allTime: 0.7e9,  since: '2025-09-15' },
    { id: 'gemini',   name: 'Gemini CLI',  color: '#4C8DF6', allTime: 0.4e9,  since: '2025-06-20' },
  ];
  const models = [
    { id: 'claude-opus-5-5',   harness: 'claude',   allTime: 24.1e9, perM: 0.62 },
    { id: 'claude-sonnet-5-5', harness: 'claude',   allTime: 8.2e9,  perM: 0.30 },
    { id: 'claude-fable-5-2',  harness: 'claude',   allTime: 5.4e9,  perM: 0.95 },
    { id: 'claude-haiku-5-5',  harness: 'claude',   allTime: 1.2e9,  perM: 0.08 },
    { id: 'kimi-k3',           harness: 'opencode', allTime: 3.0e9,  perM: 0.12 },
    { id: 'qwen3-coder',       harness: 'opencode', allTime: 2.4e9,  perM: 0.06 },
    { id: 'glm-5',             harness: 'opencode', allTime: 1.4e9,  perM: 0.10 },
    { id: 'muse-spark-1.3',    harness: 'muse',     allTime: 1.9e9,  perM: 0.20 },
    { id: 'gpt-5.5-codex',     harness: 'codex',    allTime: 0.7e9,  perM: 0.35 },
    { id: 'gemini-3-pro',      harness: 'gemini',   allTime: 0.4e9,  perM: 0.25 },
  ];
  models.forEach(m => { m.cost = m.allTime / 1e6 * m.perM; });
  const accounts = [
    { id: 'alex',      label: 'alex@ (personal)', harness: 'claude',   plan: 'Max',  allTime: 22.6e9 },
    { id: 'work',      label: 'work@acme',        harness: 'claude',   plan: 'Team', allTime: 16.3e9 },
    { id: 'oc-zen',    label: 'opencode zen',     harness: 'opencode', plan: 'API',  allTime: 6.8e9 },
    { id: 'muse-dev',  label: 'muse dev',         harness: 'muse',     plan: 'Pro',  allTime: 1.9e9 },
    { id: 'codex-plus',label: 'codex plus',       harness: 'codex',    plan: 'Plus', allTime: 0.7e9 },
    { id: 'gem-free',  label: 'gemini free',      harness: 'gemini',   plan: 'Free', allTime: 0.4e9 },
  ];
  const devices = [
    { id: 'macbook',    os: 'macOS',      allTime: 31.4e9, status: 'this device', online: true,  syncedMinAgo: 0 },
    { id: 'win-desk',   os: 'Windows 11', allTime: 13.1e9, status: 'synced 1m ago', online: true,  syncedMinAgo: 1 },
    { id: 'win-laptop', os: 'Windows 11', allTime: 4.2e9,  status: 'asleep · synced 2h ago', online: false, syncedMinAgo: 128 },
  ];
  const sync = { service: 'OneDrive', folder: 'OneDrive/agentmon', intervalMin: 2 };
  const projects = [
    ['payments', 11.2e9], ['web-app', 9.6e9], ['identity', 7.1e9], ['reports', 5.3e9], ['infra', 4.4e9],
    ['docs-site', 3.0e9], ['mobile', 2.6e9], ['ml-eval', 2.2e9], ['cli-tools', 1.8e9], ['other', 1.5e9],
  ].map(([id, allTime]) => ({ id, allTime }));

  // Daily tokens per harness, START..today. Growth trend, weekly rhythm, noise, a few spikes.
  const days = [];
  for (let d = new Date(START); d <= today; d = new Date(d.getTime() + DAY)) days.push(new Date(d));
  const raw = {};
  harnesses.forEach(h => {
    const since = new Date(h.since + 'T00:00:00');
    raw[h.id] = days.map((d, i) => {
      if (d < since) return 0;
      const trend = 0.25 + Math.pow(i / days.length, 1.6) * 1.6;
      const wd = d.getDay(); const week = (wd === 0 || wd === 6) ? 0.35 : 1;
      const spike = rng() < 0.04 ? 1.8 + rng() : 1;
      const holiday = (d.getMonth() === 11 && d.getDate() > 22) || (d.getMonth() === 7 && d.getDate() < 12) ? 0.3 : 1;
      return trend * week * spike * holiday * (0.6 + rng() * 0.8);
    });
  });
  // today is partial (14:55 of 24h)
  harnesses.forEach(h => { const a = raw[h.id]; a[a.length - 1] *= 0.55; });
  const daily = days.map((d, i) => {
    const by = {};
    harnesses.forEach(h => {
      const sum = raw[h.id].reduce((s, v) => s + v, 0);
      by[h.id] = Math.round(raw[h.id][i] / sum * h.allTime);
    });
    return { date: d.toISOString().slice(0, 10), byHarness: by, total: Object.values(by).reduce((s, v) => s + v, 0) };
  });

  // Hourly tokens per harness for the last 7 days (168 entries, oldest first, current hour partial).
  const profile = [0.05,0.03,0.02,0.01,0.01,0.01,0.02,0.05,0.25,0.7,1,0.95,0.6,0.75,1,0.95,0.85,0.7,0.45,0.35,0.45,0.55,0.4,0.15];
  const hourly = [];
  for (let k = 6; k >= 0; k--) {
    const day = daily[daily.length - 1 - k];
    const p = profile.map(v => v * (0.6 + rng() * 0.8));
    const lastHour = k === 0 ? NOW.getHours() : 23;
    const ps = p.slice(0, lastHour + 1).reduce((s, v) => s + v, 0);
    for (let hr = 0; hr <= lastHour; hr++) {
      const by = {};
      harnesses.forEach(h => { by[h.id] = Math.round(day.byHarness[h.id] * p[hr] / ps * (k === 0 && hr === lastHour ? 0.9 : 1)); });
      hourly.push({ ts: day.date + 'T' + String(hr).padStart(2, '0') + ':00', byHarness: by, total: Object.values(by).reduce((s, v) => s + v, 0) });
    }
  }

  const titles = ['Add webhook retry queue', 'Fix flaky ws reconnect', 'Migrate auth to passkeys', 'Speed up CSV export',
    'Refactor ledger service', 'Write e2e tests for checkout', 'Bump deps and fix types', 'Investigate p99 latency',
    'Add dark mode to settings', 'Port deploy script to Windows', 'Explain rate limiter', 'Draft RFC for audit log',
    'Clean up feature flags', 'Fix timezone bug in reports', 'Add pagination to /orders', 'Profile memory leak in worker'];
  const devIds = ['macbook', 'macbook', 'macbook', 'win-desk', 'win-desk', 'win-laptop'];
  const sessions = [];
  for (let i = 0; i < 48; i++) {
    const r = rng();
    const h = r < 0.72 ? 'claude' : r < 0.86 ? 'opencode' : r < 0.93 ? 'muse' : r < 0.97 ? 'codex' : 'gemini';
    const ms = models.filter(m => m.harness === h);
    const m = ms[Math.floor(rng() * ms.length)];
    const acc = accounts.filter(a => a.harness === h);
    const live = i < 3;
    const startMinAgo = live ? [2, 14, 41][i] : 30 + i * 47 + Math.floor(rng() * 40);
    const tokens = Math.round((live ? 2e6 : 1e6) + rng() * (h === 'claude' ? 40e6 : 12e6));
    sessions.push({
      id: 's' + (9000 - i), harness: h, model: m.id, account: acc[Math.floor(rng() * acc.length)].label,
      device: i === 0 ? 'macbook' : i === 1 ? 'win-desk' : devIds[Math.floor(rng() * devIds.length)],
      project: projects[Math.floor(Math.pow(rng(), 1.5) * 9)].id, title: titles[i % titles.length],
      startedMinAgo: startMinAgo, durationMin: live ? startMinAgo : 3 + Math.floor(rng() * 90),
      tokens, cost: +(tokens / 1e6 * m.perM).toFixed(2), toolCalls: Math.floor(tokens / 1e6 * (4 + rng() * 6)),
      status: live ? 'live' : 'done', lastActivitySecAgo: live ? [2, 40, 180][i] : null,
    });
  }

  const quotas = [
    { harness: 'claude', account: 'alex@',     window: '5h',   usedPct: 18, resetsIn: '3h 41m' },
    { harness: 'claude', account: 'alex@',     window: 'week', usedPct: 59, resetsIn: 'Mon 09:00' },
    { harness: 'claude', account: 'work@acme', window: '5h',   usedPct: 82, resetsIn: '1h 12m' },
    { harness: 'claude', account: 'work@acme', window: 'week', usedPct: 88, resetsIn: 'Mon 09:00' },
    { harness: 'codex',  account: 'codex plus',window: '5h',   usedPct: 75, resetsIn: '2h 03m' },
    { harness: 'gemini', account: 'gemini free',window: 'day', usedPct: 22, resetsIn: '9h 05m' },
  ];
  const alerts = [
    { kind: 'QUOTA', text: 'claude 5h at 82% on work@acme, resets in 1h 12m' },
    { kind: 'SPEND', text: '$142 today, 1.8x the daily average' },
    { kind: 'SYNC',  text: 'win-laptop last synced 2h ago (asleep)' },
  ];

  const sumRange = (n, off = 0) => daily.slice(daily.length - n - off, daily.length - off).reduce((s, d) => s + d.total, 0);
  const allTimeCost = models.reduce((s, m) => s + m.cost, 0);
  const summary = {
    allTimeTokens: harnesses.reduce((s, h) => s + h.allTime, 0), allTimeCost, sessionsAllTime: 2931, since: '2025-03-11',
    last24h: hourly.slice(-24).reduce((s, h) => s + h.total, 0), last7d: sumRange(7), last30d: sumRange(30), prev30d: sumRange(30, 30),
    costToday: 142.18, tokensPerMinNow: 318000, liveSessions: 3,
  };

  // Live feed for animations: call next() for a plausible event from one of the live sessions.
  const tools = ['Read', 'Edit', 'Bash', 'Grep', 'Write', 'Glob', 'WebFetch', 'Task', 'TodoWrite'];
  const files = ['src/queue/retry.ts', 'src/ws/client.ts', 'auth/passkeys.py', 'tests/e2e/checkout.spec.ts', 'README.md', 'infra/deploy.ps1', 'pkg/ledger/ledger.go'];
  const liveRng = mulberry32(7);
  function nextEvent() {
    const s = sessions[Math.floor(liveRng() * 3)];
    const kind = liveRng() < 0.7 ? 'tool' : 'tokens';
    const tool = tools[Math.floor(liveRng() * tools.length)];
    const file = files[Math.floor(liveRng() * files.length)];
    const tok = Math.round(2000 + liveRng() * 60000);
    return { session: s.id, harness: s.harness, project: s.project, device: s.device, kind, tool, file, tokens: tok,
      text: kind === 'tool' ? `${tool} ${tool === 'Bash' ? 'npm test' : file}` : `+${fmtTokens(tok)} tokens` };
  }

  function fmtTokens(n) {
    const a = Math.abs(n);
    if (a >= 1e9) return (n / 1e9).toFixed(a >= 100e9 ? 0 : 1) + 'B';
    if (a >= 1e6) return (n / 1e6).toFixed(a >= 100e6 ? 0 : 1) + 'M';
    if (a >= 1e3) return (n / 1e3).toFixed(a >= 100e3 ? 0 : 1) + 'K';
    return String(Math.round(n));
  }
  function fmtCost(n) { return '$' + (n >= 1000 ? Math.round(n).toLocaleString('en-US') : n.toFixed(2)); }

  window.AGENTMON_DEMO = { NOW, harnesses, models, accounts, devices, sync, projects, daily, hourly, sessions, quotas, alerts,
    summary, nextEvent, fmtTokens, fmtCost, rng: mulberry32 };
})();
