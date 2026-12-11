"""Command line entry point: ``agentmon [tui|scan|stats|doctor|config]``."""

from __future__ import annotations

import argparse
import re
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
        print("index reset: history whose source files are gone was dropped, and so were Claude days known only "
              "from a stats-cache.json that is gone; days still in a stats-cache.json come back marked ≈")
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


_WAIT_SECONDS = 15


def _ensure_stdio() -> None:
    """pythonw.exe starts with sys.stdout and sys.stderr None. Point them at serve.log
    (append, line buffered), or the null device if that cannot be opened."""
    if sys.stdout is not None and sys.stderr is not None:
        return
    import os
    try:
        log = paths.cache_dir()
        log.mkdir(parents=True, exist_ok=True)
        f = open(log / "serve.log", "a", buffering=1, encoding="utf-8")
    except OSError:
        f = open(os.devnull, "w", encoding="utf-8")
    if sys.stdout is None:
        sys.stdout = f
    if sys.stderr is None:
        sys.stderr = f


def cmd_serve(args) -> int:
    if getattr(args, "install", False) or getattr(args, "uninstall", False):
        from .sync import service
        if args.install:
            return 0 if service.install_service(service.current_spec()) else 1
        service.uninstall_service(service.current_spec())
        return 0
    _ensure_stdio()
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
    stop = threading.Event()
    server_ref: list = []

    def shutdown(*_a) -> None:
        stop.set()
        if server_ref:
            threading.Thread(target=server_ref[0].shutdown, daemon=True).start()

    signal.signal(signal.SIGINT, shutdown)
    signal.signal(signal.SIGTERM, shutdown)
    host = args.host or tailscale_ip()
    if not host and getattr(args, "wait", False):
        print("mntr serve: waiting for Tailscale", file=sys.stderr)
        while not host and not stop.is_set():
            stop.wait(_WAIT_SECONDS)
            if not stop.is_set():
                host = tailscale_ip()
        if stop.is_set():
            return 0
    if not host:
        print("mntr serve: no Tailscale address found; start Tailscale or pass --host", file=sys.stderr)
        return 1
    port = args.port if args.port is not None else cfg.sync_port
    store = Store()
    collectors = build(cfg)
    state: dict[str, dict] = {"live": {}}   # rebound whole, never mutated, so handlers see a complete map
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
    # soon after `stop` is set.
    def puller(stop: threading.Event) -> None:
        from .sync import puller as sync_puller
        sync_puller.pull_loop(stop, store.path, store.device_id)

    workers = [scan_loop, puller]
    threads = [threading.Thread(target=w, args=(stop,), name=getattr(w, "__name__", "worker"), daemon=True)
               for w in workers]

    server_ref.append(server)
    if stop.is_set():
        server.server_close()
        return 0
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
        print("mntr serve: stopped", file=sys.stderr)
    return 0


_OS_NAMES = {"darwin": "macOS", "macos": "macOS", "windows": "Windows", "linux": "Linux"}


def _os_name(v) -> str:
    return _OS_NAMES.get(str(v or "").lower(), str(v or "") or "?")


def _remove_login_service() -> None:
    """`mntr unlink` (no device) calls this after removing link.json and the peer rows."""
    from .sync import service
    try:
        service.uninstall_service(service.current_spec(), quiet=True)   # "not installed" is fine
    except Exception:  # noqa: BLE001 - unlinking must not fail on a service problem
        pass


def _ago(ts) -> str:
    if not ts:
        return "–"
    d = max(0, time.time() - float(ts))
    if d < 60:
        return "now"
    for unit, div in (("d", 86400), ("h", 3600), ("m", 60)):
        if d >= div:
            return f"{int(d // div)}{unit} ago"
    return "now"


def cmd_link(args) -> int:
    from .sync import LinkConfig, puller

    link = LinkConfig.load()
    if not args.key:
        if not link.key:
            link.key = LinkConfig.new_key()
            link.save()
        print("Linked. On each other device, run:")
        print(f"  mntr link {link.key}")
        if sys.stdin.isatty():
            try:
                ans = input("Start mntr in the background at login? [Y/n] ")
            except EOFError:
                ans = "n"
            if ans.strip().lower() in ("", "y", "yes"):
                from .sync import service
                try:
                    service.install_service(service.current_spec())
                except OSError as e:
                    print(f"mntr: could not set up start at login: {e.strerror or e}")
        else:
            print("To start mntr in the background at login, run `mntr serve --install`.")
        return 0
    key = args.key.strip()
    if not re.fullmatch(r"[A-Za-z0-9_-]{8,128}", key):
        print("mntr link: that does not look like a link key", file=sys.stderr)
        return 1
    link.key = key
    link.ignored = []          # linking again is explicit: previously unlinked devices may return
    link.save()
    store = Store()
    found = puller.discover(link, key, store=store)
    link.save()
    if not found:
        from .sync.tailscale import tailscale_self_user
        if tailscale_self_user() is None:
            print("Could not tell which Tailscale user this device belongs to, so no other device was contacted. "
                  "Is Tailscale running?")
        else:
            print("No other devices found on your tailnet yet. Run `mntr serve` there and try again.")
        return 0
    rows = sum(puller.pull_all(store, link, key).values())
    names = ", ".join(f"{d['name']} ({_os_name(d['os'])})" for d in found)
    n = len(found)
    print(f"Found {n} device{'s' if n != 1 else ''} on your tailnet: {names}. Pulled {rows:,} rows.")
    return 0


def _peer_name(store: Store, link, pid: str) -> str:
    r = store.conn.execute("SELECT name FROM devices WHERE id=?", (pid,)).fetchone()
    return (link.peers.get(pid, {}).get("name") if isinstance(link.peers.get(pid), dict) else None) or (r[0] if r else None) or pid


def cmd_pull(args) -> int:
    from .sync import LinkConfig, puller

    link = LinkConfig.load()
    if not link.key:
        print("Not linked. Run `mntr link` first.", file=sys.stderr)
        return 1
    store = Store()
    out = puller.pull_all(store, link, link.key)
    if not out:
        print("No linked devices yet.")
    for pid, n in out.items():
        r = store.conn.execute("SELECT state FROM devices WHERE id=?", (pid,)).fetchone()
        st = r[0] if r else None
        what = st if st in ("unreachable", "asleep") else f"{n:,} rows"
        print(f"  {_peer_name(store, link, pid):16} {what}")
    return 0


def cmd_unlink(args) -> int:
    from .sync import LinkConfig, link_path

    link = LinkConfig.load()
    store = Store()
    if args.device:
        want = args.device.lower()
        ids = {r[0]: (r[1] or "") for r in store.conn.execute("SELECT id, name FROM devices")}
        for pid, info in link.peers.items():
            nm = info.get("name") if isinstance(info, dict) else ""
            ids[pid] = ids.get(pid) or (nm if isinstance(nm, str) else "")
        hit = [pid for pid, name in ids.items() if isinstance(pid, str) and want in (pid.lower(), str(name).lower())]
        if len(hit) != 1:
            print(f"mntr unlink: no single linked device matches {args.device!r}", file=sys.stderr)
            return 1
        try:
            store.forget_device(hit[0])
        except ValueError:
            print(f"mntr unlink: {args.device!r} cannot be unlinked", file=sys.stderr)
            return 1
        link.peers.pop(hit[0], None)
        if hit[0] not in link.ignored:
            link.ignored.append(hit[0])      # discovery must not bring it back
        link.save()
        print(f"Unlinked {ids[hit[0]] or hit[0]}.")
        return 0
    try:
        ans = input("Remove the key and the data pulled from other devices? [y/N] ")
    except EOFError:
        ans = ""
    if ans.strip().lower() not in ("y", "yes"):
        print("Nothing removed.")
        return 0
    for (pid,) in store.conn.execute("SELECT id FROM devices").fetchall():
        try:
            store.forget_device(pid)
        except ValueError:
            pass
    try:
        link_path().unlink()
    except FileNotFoundError:
        pass
    _remove_login_service()
    print("Unlinked. The key and the data pulled from other devices are gone.")
    return 0


def cmd_devices(args) -> int:
    import platform

    from .sync import LinkConfig
    from .sync.tailscale import tailscale_hostname

    cfg = config.load()
    link = LinkConfig.load()
    store = Store()
    tok = {d: t for d, t in store.conn.execute(
        "SELECT device, sum(input+output+cache_read+cache_write) FROM usage GROUP BY device")}
    rows = [(cfg.device_name or tailscale_hostname() or platform.node().split(".")[0],
             _os_name(platform.system()), "this device", "–", tok.get("", 0))]
    known = {r["id"]: r for r in store.conn.execute("SELECT * FROM devices")}
    for pid in dict.fromkeys([*link.peers, *known]):
        if pid in link.ignored:
            continue
        r = known.get(pid)
        info = link.peers.get(pid) if isinstance(link.peers.get(pid), dict) else {}
        last = r["last_pull"] if r else None
        st = (r["state"] if r else None) or ""
        if st == "asleep":
            state = "asleep"
        elif st == "synced" and last and time.time() - last <= 600:
            state = "synced"
        else:
            state = "unreachable"
        rows.append(((r["name"] if r and r["name"] else info.get("name")) or pid,
                     _os_name((r["os"] if r and r["os"] else info.get("os"))), state, _ago(last), tok.get(pid, 0)))
    print(f"{'device':11} {'system':9} {'state':16} {'last pull':11} tokens")
    for name, osn, state, last, t in rows:
        print(f"{name[:11]:11} {osn[:9]:9} {state:16} {last:11} {_fmt_tokens(t or 0)}")
    if not link.peers:
        print("\nnot linked · run mntr link to add devices")
    return 0


def safe_streams() -> None:
    """Let stdout and stderr write what the console's encoding lacks as ``?`` instead of raising.

    A Windows console on cp1252 has no ``✔``: ``mntr doctor`` ended in a UnicodeEncodeError there.
    A stream that can encode it is left as it is.
    """
    for stream in (sys.stdout, sys.stderr):
        encoding = getattr(stream, "encoding", None)
        if not encoding or not hasattr(stream, "reconfigure"):
            continue
        try:
            "✔".encode(encoding)
        except (UnicodeEncodeError, LookupError):
            try:
                stream.reconfigure(errors="replace")
            except (ValueError, OSError):
                pass


def main(argv: list[str] | None = None) -> int:
    safe_streams()
    p = argparse.ArgumentParser(prog="agentmon", description="Monitor AI coding harnesses across accounts.")
    p.add_argument("--version", action="version", version=f"agentmon {__version__}")
    p.add_argument("--demo", action="store_true", help="run the TUI on generated demo data")
    sub = p.add_subparsers(dest="cmd")
    s = sub.add_parser("scan", help="update the index and exit")
    s.add_argument("--reset", action="store_true", help="rebuild the index from scratch: this drops history whose transcripts are gone, "
                   "and Claude days known only from a stats-cache.json that is gone (days still in a stats-cache.json "
                   "are imported again, marked ≈)")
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
    s.add_argument("--wait", action="store_true", help="wait for Tailscale to come up instead of exiting")
    s.add_argument("--install", action="store_true", help="start mntr serve at login")
    s.add_argument("--uninstall", action="store_true", help="stop starting mntr serve at login")
    s.set_defaults(func=cmd_serve)
    s = sub.add_parser("link", help="create a link key and print it, or pass a key to link to another device")
    s.add_argument("key", nargs="?", default=None)
    s.set_defaults(func=cmd_link)
    s = sub.add_parser("unlink", help="forget one device, or remove the key and all pulled data")
    s.add_argument("device", nargs="?", default=None)
    s.set_defaults(func=cmd_unlink)
    sub.add_parser("pull", help="pull from linked devices now").set_defaults(func=cmd_pull)
    sub.add_parser("devices", help="list this device and the linked ones").set_defaults(func=cmd_devices)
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
