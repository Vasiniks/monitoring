"""Command line entry point: ``agentmon [tui|scan|stats|doctor|config]``."""

from __future__ import annotations

import argparse
import sys
import time

from . import __version__, config, paths
from .collectors import HARNESS_LABELS, build, live_sessions, scan_all
from .store import Store


def _fmt_tokens(n: float) -> str:
    n = float(n or 0)
    for unit, div in (("B", 1e9), ("M", 1e6), ("k", 1e3)):
        if abs(n) >= div:
            return f"{n / div:.1f}{unit}"
    return f"{int(n)}"


def cmd_scan(args) -> int:
    cfg = config.load()
    store = Store()
    if args.reset:
        store.reset()
    last = [0.0]

    def progress(msg: str) -> None:
        if time.time() - last[0] > 0.25:
            last[0] = time.time()
            sys.stderr.write(f"\r\033[K  {msg}")
            sys.stderr.flush()

    report = scan_all(store, build(cfg), progress)
    sys.stderr.write("\r\033[K")
    print(f"scanned {', '.join(report['harnesses']) or 'nothing'} in {report['seconds']}s "
          f"({report['touched']} sessions updated)")
    for h, err in report["errors"].items():
        print(f"  ! {h}: {err}")
        if args.verbose:
            print(report["tracebacks"][h])
    return 1 if report["errors"] and not report["touched"] else 0


def cmd_stats(args) -> int:
    from .query import Filters, Query

    cfg = config.load()
    store = Store()
    if not args.no_scan:
        scan_all(store, build(cfg))
    q = Query(store.reader(), cfg.labels)
    f = Filters.for_range(args.range)
    k = q.kpis(f)
    print(f"agentmon {__version__} · range {args.range}")
    print(f"  sessions {k['sessions']:,}   tokens {_fmt_tokens(k['tokens'])}   est. cost ${k['cost']:,.2f}")
    print()
    print(f"  {'account':38} {'harness':12} {'sessions':>9} {'tokens':>9} {'cost':>11}")
    for a in q.accounts(f):
        if not a["sessions"] and not a["tokens"]:
            continue  # quota-only accounts (Antigravity, idle Codex) live on the Accounts tab
        print(f"  {a['label'][:38]:38} {a['harness']:12} {a['sessions']:>9,} {_fmt_tokens(a['tokens']):>9} "
              f"{'$' + format(a['cost'], ',.2f'):>11}")
    print()
    print(f"  {'model':38} {'sessions':>9} {'tokens':>9} {'cost':>11}")
    for m in q.top(f, "model", limit=12):
        print(f"  {m['key'][:38]:38} {m['sessions']:>9,} {_fmt_tokens(m['tokens']):>9} {'$' + format(m['cost'], ',.2f'):>11}")
    return 0


def cmd_doctor(args) -> int:
    cfg = config.load()
    print(f"agentmon {__version__}")
    print(f"  index   {paths.pretty_path(Store().path)}")
    print(f"  config  {paths.pretty_path(cfg.config_path)}")
    print()
    for c in build(cfg):
        try:
            ok = c.available()
        except OSError:
            ok = False
        where = ""
        if hasattr(c, "dirs"):
            where = ", ".join(paths.pretty_path(d) for d in c.dirs)
        elif hasattr(c, "dbs"):
            where = ", ".join(paths.pretty_path(d) for d in c.dbs)
        elif hasattr(c, "home"):
            where = paths.pretty_path(c.home)
        print(f"  {'✔' if ok else '·'} {HARNESS_LABELS.get(c.harness, c.harness):12} {where}")
    return 0


def cmd_config(args) -> int:
    path = config.write_default()
    print(path)
    return 0


def cmd_tui(args) -> int:
    from .tui.app import AgentMon

    AgentMon(demo=args.demo).run()
    return 0


def cmd_serve(args) -> int:
    import platform
    import signal
    import threading

    from .sync import LinkConfig
    from .sync.server import live_payload, make_server
    from .sync.tailscale import tailscale_hostname, tailscale_ip

    cfg = config.load()
    key = LinkConfig.load().key
    if not key:
        print("mntr serve: no link key yet; run `mntr link` first", file=sys.stderr)
        return 1
    host = args.host or tailscale_ip()
    if not host:
        print("mntr serve: no Tailscale address found; start Tailscale or pass --host", file=sys.stderr)
        return 1
    port = args.port if args.port is not None else cfg.sync_port
    store = Store()
    collectors = build(cfg)
    state: dict[str, dict] = {"live": {}}   # rebound whole, never mutated, so handlers see a complete map
    stop = threading.Event()
    name = cfg.device_name or tailscale_hostname() or platform.node().split(".")[0]
    try:
        server = make_server(store.path, key, host, port, lambda: live_payload(state["live"]),
                             store=store, name=name)
    except OSError as e:
        print(f"mntr serve: cannot listen on {host}:{port}: {e.strerror or e}", file=sys.stderr)
        return 1

    def scan_loop(stop: threading.Event) -> None:
        while not stop.is_set():
            try:
                scan_all(store, collectors)
                state["live"] = live_sessions(collectors)
            except Exception as e:  # noqa: BLE001 - keep serving whatever happens
                print(f"mntr serve: scan failed: {type(e).__name__}", file=sys.stderr)
            stop.wait(cfg.refresh_seconds)

    # Background workers: each is called as worker(stop) in its own thread and must return
    # soon after `stop` is set. Task 16 appends the 30 s peer puller here.
    workers = [scan_loop]
    threads = [threading.Thread(target=w, args=(stop,), name=getattr(w, "__name__", "worker"), daemon=True)
               for w in workers]

    def shutdown(*_a) -> None:
        stop.set()
        threading.Thread(target=server.shutdown, daemon=True).start()

    signal.signal(signal.SIGINT, shutdown)
    signal.signal(signal.SIGTERM, shutdown)
    for t in threads:
        t.start()
    print(f"mntr serve: listening on {host}:{server.server_address[1]}", file=sys.stderr)
    try:
        server.serve_forever()
    finally:
        stop.set()
        server.server_close()
        for t in threads:
            t.join(timeout=5)
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="agentmon", description="Monitor AI coding harnesses across accounts.")
    p.add_argument("--version", action="version", version=f"agentmon {__version__}")
    p.add_argument("--demo", action="store_true", help="run the TUI on generated demo data")
    sub = p.add_subparsers(dest="cmd")
    s = sub.add_parser("scan", help="update the index and exit")
    s.add_argument("--reset", action="store_true", help="rebuild the index from scratch")
    s.add_argument("-v", "--verbose", action="store_true")
    s.set_defaults(func=cmd_scan)
    s = sub.add_parser("stats", help="print a summary without the TUI")
    s.add_argument("--range", default="30d", choices=["24h", "7d", "30d", "90d", "all"])
    s.add_argument("--no-scan", action="store_true")
    s.set_defaults(func=cmd_stats)
    sub.add_parser("doctor", help="show which harnesses were found and where").set_defaults(func=cmd_doctor)
    sub.add_parser("config", help="create config.toml and print its path").set_defaults(func=cmd_config)
    s = sub.add_parser("serve", help="serve this device's usage read-only to peers on the tailnet")
    s.add_argument("--port", type=int, default=None, help="port (default: sync_port, 47100)")
    s.add_argument("--host", default=None, help="address to bind (default: this device's Tailscale IPv4)")
    s.set_defaults(func=cmd_serve)
    sub.add_parser("tui", help="open the dashboard (default)").set_defaults(func=cmd_tui)
    args = p.parse_args(argv)
    if not getattr(args, "func", None):
        args.func = cmd_tui
    try:
        return args.func(args) or 0
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
