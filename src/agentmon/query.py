"""Read-side: filters + aggregations the TUI (and `agentmon stats`) render."""

from __future__ import annotations

import json
import os
import platform
import sqlite3
import time
from dataclasses import dataclass, field, replace
from datetime import date, datetime, timedelta

from .store import hour_of

RANGES = ["24h", "7d", "30d", "90d", "all"]
RANGE_SECONDS = {"24h": 86400, "7d": 7 * 86400, "30d": 30 * 86400, "90d": 90 * 86400}
METRICS = ["tokens", "cost", "output", "sessions"]
TOKENS_SQL = "(u.input+u.output+u.cache_read+u.cache_write)"
SESS_SQL = "count(DISTINCT CASE WHEN u.est=0 THEN u.uid END)"      # estimated days are not sessions
LIVE_HOUR = f"CASE WHEN u.est=0 OR {TOKENS_SQL}>0 THEN u.hour END"   # an estimate set to 0 is not a day of use
EST_SQL = f"sum(CASE WHEN u.est=1 THEN {TOKENS_SQL} ELSE 0 END)"    # the tokens that are estimated (from stats files)


@dataclass(frozen=True)
class Filters:
    range: str = "all"
    since: float | None = None
    until: float | None = None
    harnesses: frozenset[str] | None = None
    accounts: frozenset[str] | None = None
    models: frozenset[str] | None = None
    projects: frozenset[str] | None = None
    devices: frozenset[str] | None = None  # "" is this device
    search: str = ""
    metric: str = "tokens"

    @classmethod
    def for_range(cls, r: str, now: float | None = None, **kw) -> "Filters":
        """The filters for the range ``r``, counted back from ``now`` (the time it is, when not given)."""
        since = (time.time() if now is None else now) - RANGE_SECONDS[r] if r in RANGE_SECONDS else None
        return cls(range=r, since=since, until=None, **kw)

    def with_range(self, r: str, now: float | None = None) -> "Filters":
        since = (time.time() if now is None else now) - RANGE_SECONDS[r] if r in RANGE_SECONDS else None
        return replace(self, range=r, since=since, until=None)

    def with_day(self, day_start: float) -> "Filters":
        d = datetime.fromtimestamp(day_start)
        return replace(self, range=f"day {d:%b %d}", since=day_start, until=(d + timedelta(days=1)).timestamp())

    def toggle(self, attr: str, value: str) -> "Filters":
        cur = getattr(self, attr)
        if cur is not None and value in cur:
            nxt = frozenset(cur - {value}) or None
        else:
            nxt = frozenset((cur or frozenset()) | {value})
        return replace(self, **{attr: nxt})

    def only(self, attr: str, value: str | None) -> "Filters":
        cur = getattr(self, attr)
        if value is None or (cur is not None and cur == frozenset({value})):
            return replace(self, **{attr: None})
        return replace(self, **{attr: frozenset({value})})

    @property
    def active_count(self) -> int:
        return sum(
            1 for v in (self.harnesses, self.accounts, self.models, self.projects, self.devices) if v
        ) + (1 if self.search else 0)


def fmt_tokens(n: float | int | None) -> str:
    """A token count as the r6 design writes it: ``1.2K``, ``99.9M``, ``244M``, ``12.5B``."""
    n = float(n or 0)
    for unit, div in (("B", 1e9), ("M", 1e6), ("K", 1e3)):
        if abs(n) >= div:
            v = n / div
            return f"{v:.1f}{unit}" if v < 100 else f"{v:.0f}{unit}"
    return f"{int(n)}"


def fmt_approx(n: float | int | None, estimated: float | int | None = 0) -> str:
    """``fmt_tokens`` of a total, with ``≈`` before it when part of that total is estimated: ``≈12.5B``.
    ``estimated`` is how many of the tokens are (anything above zero marks it)."""
    return ("≈" if estimated and estimated > 0 else "") + fmt_tokens(n)


def fmt_cost(c: float | None) -> str:
    c = float(c or 0)
    if c == 0:
        return "–"
    if c < 0.01:
        return "<$0.01"
    if c < 100:
        return f"${c:,.2f}"
    return f"${c:,.0f}"


def fmt_metric(metric: str, v: float) -> str:
    if metric == "cost":
        return fmt_cost(v)
    if metric == "sessions":
        return f"{int(v):,}"
    return fmt_tokens(v)


def fmt_ago(ts: float | None, now: float | None = None) -> str:
    if not ts:
        return "–"
    d = (now or time.time()) - ts
    if d < 0:
        d = 0
    if d < 60:
        return f"{int(d)}s"
    if d < 3600:
        return f"{int(d // 60)}m"
    if d < 86400:
        return f"{int(d // 3600)}h"
    if d < 86400 * 60:
        return f"{int(d // 86400)}d"
    return datetime.fromtimestamp(ts).strftime("%b %d")


def fmt_duration(sec: float | None) -> str:
    if not sec or sec < 0:
        return "–"
    sec = int(sec)
    if sec < 60:
        return f"{sec}s"
    if sec < 3600:
        return f"{sec // 60}m"
    h, m = divmod(sec // 60, 60)
    if h < 48:
        return f"{h}h {m:02d}m"
    return f"{h // 24}d {h % 24}h"


def short_project(p: str | None) -> str:
    if not p:
        return "–"
    p = p.rstrip("/\\")
    if not p:
        return "/"
    return os.path.basename(p) or p


@dataclass
class Query:
    conn: sqlite3.Connection
    labels: dict[str, str] = field(default_factory=dict)

    # ---- helpers ----------------------------------------------------------
    def _usage_where(self, f: Filters, alias: str = "u") -> tuple[str, list]:
        c: list[str] = []
        p: list = []
        if f.since:
            c.append(f"{alias}.hour >= ?")
            p.append(hour_of(f.since))
        if f.until:
            c.append(f"{alias}.hour < ?")
            p.append(f.until)
        for attr, col in (("harnesses", "harness"), ("accounts", "account"), ("models", "model"),
                          ("devices", "device")):
            vals = getattr(f, attr)
            if vals is not None:
                c.append(f"{alias}.{col} IN ({','.join('?' * len(vals))})")
                p += sorted(vals)
        if f.projects is not None or f.search:
            sc, sp = self._session_where(f, "s2", include_harness=False)
            c.append(f"EXISTS(SELECT 1 FROM sessions s2 WHERE s2.uid={alias}.uid AND {sc})")
            p += sp
        return (" AND ".join(c) or "1"), p

    def _session_where(self, f: Filters, alias: str = "s", include_harness: bool = True) -> tuple[str, list]:
        c: list[str] = []
        p: list = []
        if include_harness and f.harnesses is not None:
            c.append(f"{alias}.harness IN ({','.join('?' * len(f.harnesses))})")
            p += sorted(f.harnesses)
        if f.projects is not None:
            c.append(f"{alias}.project IN ({','.join('?' * len(f.projects))})")
            p += sorted(f.projects)
        if f.devices is not None:
            c.append(f"{alias}.device IN ({','.join('?' * len(f.devices))})")
            p += sorted(f.devices)
        if f.search:                        # the title as it is listed, the project, the model, the branch, the id
            like = f"%{f.search}%"
            c.append(
                f"(coalesce(nullif({alias}.title,''), {alias}.first_prompt, {alias}.sid) LIKE ? "
                f"OR {alias}.project LIKE ? OR {alias}.model LIKE ? OR {alias}.sid LIKE ? OR {alias}.branch LIKE ?)"
            )
            p += [like] * 5
        return (" AND ".join(c) or "1"), p

    def label(self, key: str | None, email: str | None = None, plan: str | None = None) -> str:
        if not key:
            return "unknown"
        if key in self.labels:
            return self.labels[key]
        harness, _, acct = key.partition(":")
        if email:
            return email
        if harness == "claude":
            return "unknown account" if acct == "unknown" else f"account {acct[:8]}"
        if acct in ("default", "unknown"):
            return harness
        return acct

    # ---- overview ---------------------------------------------------------
    def kpis(self, f: Filters) -> dict:
        w, p = self._usage_where(f)
        r = self.conn.execute(
            f"SELECT {SESS_SQL} n, sum({TOKENS_SQL}) t, sum(u.cost) c, sum(u.output) o, "
            f"sum(u.requests) q, {EST_SQL} e FROM usage u WHERE {w}",
            p,
        ).fetchone()
        return {
            "sessions": r["n"] or 0, "tokens": r["t"] or 0, "cost": r["c"] or 0.0,
            "output": r["o"] or 0, "requests": r["q"] or 0, "estimated": r["e"] or 0,
        }

    def hourly(self, f: Filters) -> list[sqlite3.Row]:
        """(hour, harness, uid, tokens, cost, output) rows — every chart is built from these."""
        w, p = self._usage_where(f)
        return self.conn.execute(
            f"SELECT u.hour, u.harness, u.uid, sum({TOKENS_SQL}) tokens, sum(u.cost) cost, sum(u.output) output "
            f"FROM usage u WHERE {w} GROUP BY u.hour, u.harness, u.uid ORDER BY u.hour",
            p,
        ).fetchall()

    def top(self, f: Filters, dim: str, limit: int = 10, metric: str | None = None) -> list[dict]:
        metric = metric or f.metric
        w, p = self._usage_where(f)
        if dim == "project":
            key = "s.project"
            frm = "usage u JOIN sessions s ON s.uid=u.uid"
        else:
            key = {"model": "u.model", "account": "u.account", "harness": "u.harness"}[dim]
            frm = "usage u"
        order = {"tokens": "t", "cost": "c", "output": "o", "sessions": "n"}.get(metric, "t")
        rows = self.conn.execute(
            f"SELECT {key} k, {SESS_SQL} n, sum({TOKENS_SQL}) t, sum(u.cost) c, sum(u.output) o, "
            f"max({LIVE_HOUR}) last, group_concat(DISTINCT u.harness) hs "
            f"FROM {frm} WHERE {w} GROUP BY {key} ORDER BY {order} DESC LIMIT ?",
            p + [limit],
        ).fetchall()
        rows = [r for r in rows if (r["t"] or 0) > 0 or (r["c"] or 0) > 0 or metric == "sessions"]
        return [
            {
                "key": r["k"] or "unknown", "sessions": r["n"], "tokens": r["t"] or 0, "cost": r["c"] or 0.0,
                "output": r["o"] or 0, "last": r["last"], "harness": (r["hs"] or "").split(",")[0],
                "harnesses": (r["hs"] or "").split(","),
            }
            for r in rows
        ]

    def distinct(self, col: str) -> list[str]:
        if col == "project":
            return [r[0] for r in self.conn.execute(
                "SELECT project FROM sessions WHERE project IS NOT NULL GROUP BY project ORDER BY max(updated) DESC"
            )]
        return [r[0] for r in self.conn.execute(f"SELECT DISTINCT {col} FROM usage ORDER BY {col}")]

    # ---- sessions ---------------------------------------------------------
    SORTS = {
        "updated": "s.updated", "started": "s.started", "tokens": "tokens", "cost": "s.cost",
        "harness": "s.harness", "account": "s.account", "title": "title", "project": "s.project",
        "model": "s.model", "requests": "s.requests", "duration": "(s.updated - s.started)",
    }

    def _sessions_where(self, f: Filters) -> tuple[str, list]:
        """The sessions ``f`` lets through: those with usage it matches, and those with none that it would."""
        uw, up = self._usage_where(f, "u")
        sw, sp = self._session_where(f, "s")
        nousage = ["NOT EXISTS(SELECT 1 FROM usage u0 WHERE u0.uid=s.uid)"]
        np: list = []
        if f.since:
            nousage.append("s.updated >= ?")
            np.append(f.since)
        if f.until:
            nousage.append("s.updated < ?")
            np.append(f.until)
        if f.models is not None:
            nousage.append("0")
        if f.accounts is not None:
            nousage.append(f"s.account IN ({','.join('?' * len(f.accounts))})")
            np += sorted(f.accounts)
        where = (f"({sw}) AND (EXISTS(SELECT 1 FROM usage u WHERE u.uid=s.uid AND {uw}) "
                 f"OR ({' AND '.join(nousage)}))")
        return where, sp + up + np

    def sessions(self, f: Filters, sort: str = "updated", desc: bool = True, limit: int = 3000) -> list[dict]:
        where, params = self._sessions_where(f)
        order = self.SORTS.get(sort, "s.updated")
        rows = self.conn.execute(
            f"SELECT s.*, (s.input+s.output+s.cache_read+s.cache_write) tokens, "
            f"coalesce(nullif(s.title,''), s.first_prompt, s.sid) title FROM sessions s "
            f"WHERE {where} ORDER BY {order} {'DESC' if desc else 'ASC'} NULLS LAST LIMIT ?",
            params + [limit],
        ).fetchall()
        return [dict(r) for r in rows]

    def session_count(self, f: Filters) -> int:
        """How many sessions ``sessions(f)`` would list with no limit."""
        where, params = self._sessions_where(f)
        return int(self.conn.execute(f"SELECT count(*) FROM sessions s WHERE {where}", params).fetchone()[0])

    def session(self, uid: str) -> dict | None:
        r = self.conn.execute(
            "SELECT s.*, (s.input+s.output+s.cache_read+s.cache_write) tokens FROM sessions s WHERE uid=?", (uid,)
        ).fetchone()
        if r is None:
            return None
        d = dict(r)
        d["models"] = [dict(x) for x in self.conn.execute(
            f"SELECT u.model, sum({TOKENS_SQL}) tokens, sum(u.cost) cost, sum(u.requests) requests, "
            f"sum(u.output) output FROM usage u WHERE uid=? GROUP BY u.model ORDER BY tokens DESC",
            (uid,),
        )]
        d["accounts"] = [x[0] for x in self.conn.execute(
            "SELECT DISTINCT account FROM usage WHERE uid=?", (uid,)
        )]
        d["timeline"] = [(x[0], x[1]) for x in self.conn.execute(
            f"SELECT u.hour, sum({TOKENS_SQL}) FROM usage u WHERE uid=? GROUP BY u.hour ORDER BY u.hour", (uid,)
        )]
        try:
            d["extra"] = json.loads(d.get("extra") or "{}")
        except ValueError:
            d["extra"] = {}
        return d

    # ---- accounts ---------------------------------------------------------
    def accounts(self, f: Filters, now: float | None = None) -> list[dict]:
        meta = {r["key"]: dict(r) for r in self.conn.execute("SELECT * FROM accounts")}
        f_no_acct = replace(f, accounts=None)
        w, p = self._usage_where(f_no_acct)
        stats = {
            r["account"]: dict(r)
            for r in self.conn.execute(
                f"SELECT u.account, {SESS_SQL} n, sum({TOKENS_SQL}) t, sum(u.cost) c, "
                f"sum(u.output) o, {EST_SQL} e FROM usage u WHERE {w} GROUP BY u.account",
                p,
            )
        }
        now = time.time() if now is None else now
        last = {
            r[0]: r[1] for r in self.conn.execute(
                "SELECT account, max(updated) FROM sessions GROUP BY account"
            )
        }
        cutoff30 = hour_of(now - 30 * 86400)
        daily: dict[str, list[float]] = {}
        for r in self.conn.execute(
            f"SELECT u.account, u.hour, sum({TOKENS_SQL}) t FROM usage u WHERE u.hour >= ? GROUP BY 1,2",
            (cutoff30,),
        ):
            idx = int((r["hour"] - cutoff30) // 86400)
            arr = daily.setdefault(r["account"], [0.0] * 31)
            if 0 <= idx < 31:
                arr[idx] += r["t"] or 0
        five = {
            r[0]: r[1] for r in self.conn.execute(
                f"SELECT u.account, sum({TOKENS_SQL}) FROM usage u WHERE u.hour >= ? GROUP BY 1",
                (hour_of(now - 5 * 3600),),
            )
        }
        keys = set(meta) | set(stats)
        out = []
        for k in keys:
            m = meta.get(k, {})
            s = stats.get(k, {})
            if f.harnesses is not None and k.split(":", 1)[0] not in f.harnesses:
                continue
            quota = None
            if m.get("quota"):
                try:
                    quota = json.loads(m["quota"])
                except ValueError:
                    quota = None
                if not isinstance(quota, dict):
                    quota = None
            out.append({
                "key": k,
                "harness": k.split(":", 1)[0],
                "label": self.label(k, m.get("email"), m.get("plan")),
                "email": m.get("email"),
                "plan": m.get("plan"),
                "org": m.get("org"),
                "sessions": s.get("n") or 0,
                "tokens": s.get("t") or 0,
                "cost": s.get("c") or 0.0,
                "output": s.get("o") or 0,
                "estimated": s.get("e") or 0,
                "last": last.get(k) or (quota or {}).get("last_used"),
                "daily": daily.get(k, [0.0] * 31),
                "last5h": five.get(k) or 0,
                "quota": quota,
                "selected": f.accounts is None or k in f.accounts,
            })
        out.sort(key=lambda a: (-(a["tokens"] or 0), -(a["last"] or 0), a["label"]))
        return out

    def account_totals(self, f: Filters) -> dict[str, int]:
        """All-time tokens per account key; ignores the range and the account filter, respects the others."""
        w, p = self._usage_where(replace(f, since=None, until=None, accounts=None))
        return {r[0]: int(r[1] or 0) for r in self.conn.execute(
            f"SELECT u.account, sum({TOKENS_SQL}) FROM usage u WHERE {w} GROUP BY u.account", p)}

    def account_estimated(self, f: Filters) -> dict[str, int]:
        """All-time estimated tokens per account key (the ``account_totals`` of the estimated rows only)."""
        w, p = self._usage_where(replace(f, since=None, until=None, accounts=None))
        return {r[0]: int(r[1] or 0) for r in self.conn.execute(
            f"SELECT u.account, {EST_SQL} FROM usage u WHERE {w} AND u.est=1 GROUP BY u.account", p) if r[1]}

    def estimated_days(self, f: Filters, days: int, now: float | None = None) -> dict[date, int]:
        """Estimated tokens per local calendar day over the last ``days`` days; days with none are left out.
        Like ``daily``, the range is ignored and the other filters are kept."""
        today = datetime.fromtimestamp(now if now is not None else time.time()).date()
        lo = datetime.combine(today - timedelta(days=days - 1), datetime.min.time()).timestamp() - 3600
        w, p = self._usage_where(replace(f, since=None, until=None))
        out: dict[date, int] = {}
        for h, t in self.conn.execute(
                f"SELECT u.hour, {EST_SQL} FROM usage u WHERE {w} AND u.est=1 AND u.hour >= ? GROUP BY u.hour",
                p + [hour_of(lo)]):
            if t:
                d = datetime.fromtimestamp(h).date()
                out[d] = out.get(d, 0) + int(t)
        return out

    # ---- r6 views ---------------------------------------------------------
    def alltime(self, f: Filters) -> dict:
        """All-time token totals; ignores the range, respects the other filters."""
        w, p = self._usage_where(replace(f, since=None, until=None))
        rows = self.conn.execute(
            f"SELECT u.harness h, sum({TOKENS_SQL}) t, min({LIVE_HOUR}) first, {EST_SQL} e FROM usage u WHERE {w} "
            "GROUP BY u.harness", p
        ).fetchall()
        by = {r["h"]: r["t"] or 0 for r in rows}
        firsts = [r["first"] for r in rows if r["first"] is not None]
        return {"tokens": sum(by.values()), "by_harness": by, "first": float(min(firsts)) if firsts else None,
                "estimated": sum(int(r["e"] or 0) for r in rows)}

    def _bucketed(self, f: Filters, lo: float, hi: float, step: str) -> tuple:
        """metric value per (key, bin start) for hours in [lo, hi); the range is ignored."""
        w, p = self._usage_where(replace(f, since=None, until=None))
        w += " AND u.hour >= ? AND u.hour < ?"
        p = p + [lo, hi]
        metric = f.metric
        if metric == "sessions":
            sql = f"SELECT DISTINCT u.hour h, u.uid k FROM usage u WHERE {w} AND u.est=0"
        else:
            col = {"cost": "sum(u.cost)", "output": "sum(u.output)"}.get(metric, f"sum({TOKENS_SQL})")
            sql = f"SELECT u.hour h, {col} v FROM usage u WHERE {w} GROUP BY u.hour"
        return metric, self.conn.execute(sql, p).fetchall()

    def daily(self, f: Filters, days: int, now: float | None = None) -> list[tuple[date, int]]:
        """Metric per local calendar day, oldest first, exactly ``days`` items, the last one today."""
        today = datetime.fromtimestamp(now if now is not None else time.time()).date()
        first = today - timedelta(days=days - 1)
        lo = datetime.combine(first, datetime.min.time()).timestamp() - 3600
        hi = datetime.combine(today + timedelta(days=1), datetime.min.time()).timestamp() + 3600
        metric, rows = self._bucketed(f, hour_of(lo), hi, "day")
        acc: dict[date, float] = {}
        seen: dict[date, set] = {}
        for r in rows:
            d = datetime.fromtimestamp(r["h"]).date()
            if metric == "sessions":
                seen.setdefault(d, set()).add(r["k"])
            else:
                acc[d] = acc.get(d, 0) + (r["v"] or 0)
        out = []
        for i in range(days):
            d = first + timedelta(days=i)
            v = len(seen.get(d, ())) if metric == "sessions" else acc.get(d, 0)
            out.append((d, v if metric == "cost" else int(v)))
        return out

    def _bins(self, f: Filters, view: str, now: float) -> list[float]:
        today = datetime.fromtimestamp(now).date()
        midnight = lambda d: datetime.combine(d, datetime.min.time()).timestamp()  # noqa: E731
        end_ts = f.until if f.until else now
        if view == "hourly" or f.range == "24h":
            n_cap = 45 * 24
            end = hour_of(end_ts - 1) if f.until else hour_of(now)
            if f.range in RANGE_SECONDS and not f.until:
                start = end - (RANGE_SECONDS[f.range] // 3600 - 1) * 3600
            elif f.since:
                start = hour_of(f.since)
            else:
                start = hour_of(self.alltime(replace(f, harnesses=f.harnesses))["first"] or now)
            start = max(start, end - (n_cap - 1) * 3600)
            return [float(h) for h in range(int(start), int(end) + 1, 3600)]
        last = datetime.fromtimestamp(end_ts - 1).date() if f.until else today
        if f.range in RANGE_SECONDS and not f.until:
            first = last - timedelta(days=RANGE_SECONDS[f.range] // 86400 - 1)
        elif f.since:
            first = datetime.fromtimestamp(f.since).date()
        else:
            t0 = self.alltime(f)["first"]
            first = datetime.fromtimestamp(t0).date() if t0 else last
        return [midnight(first + timedelta(days=i)) for i in range((last - first).days + 1)]

    def model_series(self, f: Filters, view: str, now: float | None = None) -> dict:
        """Per-model series over the range, one bin per local day ("daily") or hour ("hourly").

        A row's ``estimated`` is how many of its ``tokens`` are estimated (days imported from a stats
        file), and with the tokens metric ``est_series`` is the estimated part of each bin (``None``
        for a model with none). An estimated day is one row at local noon and has no hours of its
        own: in hourly bins it is spread evenly over the hours of its day that the bins cover, so it
        is that day's level and never a spike at noon. The sum of the series stays the row's value.
        """
        now = now if now is not None else time.time()
        bins = self._bins(f, view, now)
        hourly = view == "hourly" or f.range == "24h"
        if not bins:
            return {"bins": [], "rows": []}
        metric = f.metric
        w, p = self._usage_where(replace(f, since=None, until=None))
        w += " AND u.hour >= ? AND u.hour < ?"
        hi = bins[-1] + (3600 if hourly else 90000)
        p = p + [hour_of(bins[0]) - (0 if hourly else 3600), hi]
        index: dict = {}
        day_slots: dict[date, list[int]] = {}       # hourly: the bins of each local day
        if hourly:
            slot = lambda h: int((h - bins[0]) // 3600)  # noqa: E731
        else:
            for i, b in enumerate(bins):
                index[datetime.fromtimestamp(b).date()] = i
            slot = lambda h: index.get(datetime.fromtimestamp(h).date(), -1)  # noqa: E731
        rows = self.conn.execute(
            f"SELECT u.model m, u.harness hs, u.hour h, u.uid uid, {TOKENS_SQL} t, u.cost c, u.output o, u.est est "
            f"FROM usage u WHERE {w}", p
        ).fetchall()
        acc: dict[str, dict] = {}
        for r in rows:
            i = slot(r["h"])
            if not 0 <= i < len(bins) or (metric == "sessions" and r["est"]):
                continue
            a = acc.setdefault(r["m"], {"series": [0.0] * len(bins), "tokens": 0, "sets": [set() for _ in bins]
                                        if metric == "sessions" else None, "hs": {}, "cost": 0.0, "est": 0, "es": None})
            a["tokens"] += r["t"] or 0
            a["cost"] += r["c"] or 0
            a["hs"][r["hs"]] = a["hs"].get(r["hs"], 0) + (r["t"] or 0)
            if metric == "sessions":
                a["sets"][i].add(r["uid"])
                continue
            v = (r["c"] if metric == "cost" else r["o"] if metric == "output" else r["t"]) or 0
            if not (r["est"] and r["t"]):
                a["series"][i] += v
                continue
            a["est"] += r["t"]
            over = [i]
            if hourly:                              # no hour is known: the day's hours share it
                if not day_slots:
                    for k, b in enumerate(bins):
                        day_slots.setdefault(datetime.fromtimestamp(b).date(), []).append(k)
                over = day_slots.get(datetime.fromtimestamp(r["h"]).date()) or over
            if metric == "tokens" and a["es"] is None:
                a["es"] = [0.0] * len(bins)
            each, left = divmod(int(v), len(over)) if metric == "tokens" else (v / len(over), 0)
            for j, k in enumerate(over):            # whole tokens: the bins add up to the row exactly
                part = each + (1 if j < left else 0)
                a["series"][k] += part
                if metric == "tokens":
                    a["es"][k] += part
        out = []
        for m, a in acc.items():
            if metric == "sessions":
                a["series"] = [float(len(s)) for s in a["sets"]]
                total = float(len(set().union(*a["sets"])))
            else:
                total = float(sum(a["series"]))
            out.append({"model": m, "harness": max(a["hs"], key=a["hs"].get), "tokens": a["tokens"], "cost": a["cost"],
                        "value": total, "peak": max(a["series"]), "series": a["series"],
                        "estimated": a["est"], "est_series": a["es"]})
        out.sort(key=lambda r: (-r["value"], -r["tokens"], r["model"]))
        grand = sum(r["value"] for r in out) or 1.0
        for r in out:
            r["share"] = r["value"] / grand
        return {"bins": bins, "rows": out}

    def project_split(self, f: Filters, now: float | None = None) -> dict[str, dict]:
        """Per project: ``by_harness``, its tokens in the range by harness, and ``trend``, its tokens per
        local day over the last 14 days, the oldest first. The trend ignores the range."""
        out: dict[str, dict] = {}
        frm = "usage u JOIN sessions s ON s.uid=u.uid"
        w, p = self._usage_where(f)
        for r in self.conn.execute(
                f"SELECT s.project, u.harness, sum({TOKENS_SQL}) FROM {frm} WHERE {w} GROUP BY 1,2", p):
            if r[2]:
                out.setdefault(r[0] or "unknown", {"by_harness": {}, "trend": [0.0] * 14})["by_harness"][r[1]] = r[2]
        today = datetime.fromtimestamp(now if now is not None else time.time()).date()
        lo = datetime.combine(today - timedelta(days=13), datetime.min.time()).timestamp()
        w, p = self._usage_where(replace(f, since=None, until=None))
        for r in self.conn.execute(
                f"SELECT s.project, u.hour, sum({TOKENS_SQL}) FROM {frm} WHERE {w} AND u.hour >= ? GROUP BY 1,2",
                p + [hour_of(lo) - 3600]):
            i = 13 - (today - datetime.fromtimestamp(r[1]).date()).days
            if 0 <= i < 14 and (r[0] or "unknown") in out:
                out[r[0] or "unknown"]["trend"][i] += r[2] or 0
        return out

    def devices(self, f: Filters, this_name: str | None = None, this_os: str | None = None,
                now: float | None = None) -> list[dict]:
        """This device first, then every row of the devices table. ``tokens`` follows the range."""
        fd = replace(f, devices=None)
        w, p = self._usage_where(fd)
        rows = self.conn.execute(
            f"SELECT u.device, sum({TOKENS_SQL}), {EST_SQL} FROM usage u WHERE {w} GROUP BY u.device", p).fetchall()
        tot = {r[0]: r[1] or 0 for r in rows}
        est = {r[0]: int(r[2] or 0) for r in rows}
        now = time.time() if now is None else now
        today = datetime.fromtimestamp(now).date()
        wd, pd = self._usage_where(replace(fd, since=None, until=None))
        per_day: dict[str, list[float]] = {}
        lo = datetime.combine(today - timedelta(days=29), datetime.min.time()).timestamp()
        for r in self.conn.execute(
            f"SELECT u.device, u.hour, sum({TOKENS_SQL}) FROM usage u WHERE {wd} AND u.hour >= ? GROUP BY 1,2",
            pd + [hour_of(lo) - 3600],
        ):
            i = 29 - (today - datetime.fromtimestamp(r[1]).date()).days
            if 0 <= i < 30:
                per_day.setdefault(r[0], [0.0] * 30)[i] += r[2] or 0
        os_name = {"Darwin": "macOS", "Windows": "Windows", "Linux": "Linux"}.get(platform.system(), platform.system())
        out = [{"id": "", "name": this_name or platform.node() or "this device", "os": this_os or os_name,
                "state": "this device", "last_pull": None, "tokens": tot.get("", 0), "estimated": est.get("", 0),
                "daily": per_day.get("", [0.0] * 30)}]
        for r in self.conn.execute("SELECT * FROM devices WHERE id != '' ORDER BY name, id"):
            out.append({"id": r["id"], "name": r["name"] or r["id"], "os": r["os"] or "", "state": r["state"] or "",
                        "last_pull": r["last_pull"], "tokens": tot.get(r["id"], 0), "estimated": est.get(r["id"], 0),
                        "daily": per_day.get(r["id"], [0.0] * 30)})
        return out

    # ---- live -------------------------------------------------------------
    def live(self, live: dict[str, dict], now: float | None = None) -> list[dict]:
        out = []
        now = time.time() if now is None else now
        for uid, info in live.items():
            s = self.session(uid)
            if s is None:
                s = {"uid": uid, "harness": info.get("harness"), "title": info.get("name"),
                     "project": info.get("cwd"), "updated": None, "tokens": 0, "timeline": [], "models": []}
            recent = sum(t for h, t in s.get("timeline", []) if h >= hour_of(now - 3600))
            out.append({**s, **{"live": info, "recent": recent}})
        out.sort(key=lambda x: -(x.get("updated") or 0))
        return out

    def last_scan(self) -> float | None:
        r = self.conn.execute("SELECT value FROM meta WHERE key='last_scan'").fetchone()
        return float(r[0]) if r else None


# ---- r7: device x account ---------------------------------------------------
@dataclass(frozen=True)
class MatrixRow:
    """Tokens one device used on one account. ``device_id`` is "" for this machine, as in the usage rows."""

    device_id: str
    device_name: str
    is_self: bool
    harness: str
    account: str
    tokens: int
    estimated: int = 0      # how many of ``tokens`` are estimated (days imported from a stats file)


def _query(store) -> Query:
    return store if isinstance(store, Query) else Query(store.conn)


def _self_ids(store) -> tuple[str, ...]:
    own = getattr(store, "device_id", None)
    return ("", own) if own else ("",)


def _range_filters(store, start, end, harness, filters):
    base = filters or Filters(range="all")
    f = replace(base, since=start, until=end, devices=None,
                harnesses=frozenset({harness}) if harness else base.harnesses)
    return _query(store), f


def _cube(store, start, end, harness, filters, device=None):
    """Tokens per (device, harness, account, hour) for hours in [start, end), and how many of them are
    estimated: the one query behind the matrix and the daily split."""
    q, f = _range_filters(store, start, end, harness, filters)
    if device is not None:
        f = replace(f, devices=frozenset({device}))
    w, p = q._usage_where(f)
    return q, q.conn.execute(
        f"SELECT u.device, u.harness, u.account, u.hour, sum({TOKENS_SQL}), {EST_SQL} FROM usage u WHERE {w} "
        "GROUP BY 1,2,3,4", p).fetchall()


def _matrix(q: Query, cube: list, this_name: str | None) -> list[MatrixRow]:
    tot: dict[tuple, int] = {}
    est: dict[tuple, int] = {}
    for dev, h, acct, _hour, t, e in cube:
        if t:
            tot[(dev, h, acct)] = tot.get((dev, h, acct), 0) + int(t)
            est[(dev, h, acct)] = est.get((dev, h, acct), 0) + int(e or 0)
    names = {r[0]: r[1] for r in q.conn.execute("SELECT id, name FROM devices")}
    me = this_name or platform.node() or "this device"
    out = [MatrixRow(d, me if d == "" else (names.get(d) or d), d == "", h, a, t, est[(d, h, a)])
           for (d, h, a), t in tot.items() if t > 0]
    out.sort(key=lambda m: (not m.is_self, m.device_name, m.device_id, -m.tokens, m.account))
    return out


def _daily(cube: list, by: str) -> dict[date, dict[str, int]]:
    if by not in ("device", "account"):
        raise ValueError("by must be 'device' or 'account'")
    i = 0 if by == "device" else 2
    out: dict[date, dict[str, int]] = {}
    for row in cube:
        if row[4]:
            day = out.setdefault(datetime.fromtimestamp(row[3]).date(), {})
            day[row[i]] = day.get(row[i], 0) + int(row[4])
    return dict(sorted(out.items()))


def device_account_matrix(store, start: float | None, end: float | None, *, harness: str | None = None,
                          filters: Filters | None = None, this_name: str | None = None) -> list[MatrixRow]:
    """Tokens per (device, account) for hours in [start, end). This machine's rows come first, then the
    other devices by name; within a device the biggest account first. ``filters`` adds the view's other
    filters (its range and devices are replaced)."""
    q, cube = _cube(store, start, end, harness, filters)
    return _matrix(q, cube, this_name)


def device_daily(store, start: float | None, end: float | None, *, by: str = "device",
                 device: str | None = None, filters: Filters | None = None) -> dict[date, dict[str, int]]:
    """Tokens per local calendar day and per ``by`` ("device": the device id, "" for this machine, or
    "account": the account key), for hours in [start, end). ``device`` keeps one device's rows only."""
    return _daily(_cube(store, start, end, None, filters, device)[1], by)


def quota_split(store, account: str, window_start: float, window_end: float, device_id: str) -> tuple[int, int]:
    """(tokens ``device_id`` used on ``account`` in the window, tokens every device used there).
    A quota counts every device signed in to the account, so the rest is "elsewhere"."""
    conn = _query(store).conn
    here = "" if device_id in _self_ids(store) else device_id
    r = conn.execute(
        f"SELECT sum(CASE WHEN u.device=? THEN {TOKENS_SQL} ELSE 0 END), sum({TOKENS_SQL}) FROM usage u "
        "WHERE u.account=? AND u.hour >= ? AND u.hour < ?",
        (here, account, hour_of(window_start), window_end)).fetchone()
    return int(r[0] or 0), int(r[1] or 0)
