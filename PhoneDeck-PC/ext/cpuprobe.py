"""Which programs use the processor (names and numbers only, nothing is changed). GET ?s=8 : the average over that many seconds; % is of the WHOLE processor."""
import json, time, urllib.parse, os

def handle(h, method):
    import psutil
    s = min(20, max(2, float(urllib.parse.parse_qs(urllib.parse.urlparse(h.path).query).get("s", ["8"])[0]))); n = psutil.cpu_count() or 1; root = os.path.dirname(os.path.dirname(os.path.abspath(__file__))).lower()
    def snap():
        r = {}
        for p in psutil.process_iter():
            try: t = p.cpu_times(); r[(p.pid, p.create_time())] = (t.user, t.system, p.name(), p)
            except psutil.Error: pass
        return r
    def io(p):
        try: i = p.io_counters(); return i.read_count + i.write_count + getattr(i, "other_count", 0), i.read_bytes + i.write_bytes
        except Exception: return 0, 0
    def ours(p, name):
        if name.lower() in ("deck.exe", "deck-watch.exe", "adb.exe"): return name
        if name.lower().startswith("python"):
            try: c = " ".join(p.cmdline()).lower()
            except psutil.Error: return None
            return "DECK window" if "studio" in c else "PhoneDeck" if "tray.py" in c or root in c else "python other"
    def th(p):
        try: return {t.id: t.user_time + t.system_time for t in p.threads()}
        except psutil.Error: return {}
    t0 = time.monotonic(); a = snap(); psutil.cpu_times_percent(None); mine = {k: (ours(v[3], v[2]), th(v[3]), io(v[3])) for k, v in a.items() if ours(v[3], v[2])}
    time.sleep(s); b = snap(); d = time.monotonic() - t0; tot = psutil.cpu_times_percent(None); g, new = {}, 0
    for k, (u, y, name, p) in b.items():
        if k in a: c = u + y - a[k][0] - a[k][1]
        else: c = u + y; new += 1
        if p.pid and c > 0: x = g.setdefault(name, [0, 0]); x[0] += c / d / n * 100; x[1] += 1
    out = []
    for k, (label, t1, i1) in mine.items():
        if k not in b: continue
        p = b[k][3]; t2 = th(p); i2 = io(p)
        try: ram, nt = round(p.memory_info().rss / 1048576), p.num_threads()
        except psutil.Error: ram = nt = 0
        busy = sorted((round((v - t1.get(i, 0)) / d * 100, 1) for i, v in t2.items()), reverse=True)[:6]
        out.append({"what": label, "pid": p.pid, "core%": round((b[k][0] + b[k][1] - a[k][0] - a[k][1]) / d * 100, 1), "ramMB": ram, "threads": nt, "busyThreads": busy, "ioPerSec": round((i2[0] - i1[0]) / d), "KBperSec": round((i2[1] - i1[1]) / d / 1024)})
    h.send(json.dumps({"secs": round(d, 1), "cpus": n, "whole": round(100 - tot.idle, 1), "started": new, "top": [[k, round(v[0], 2), v[1]] for k, v in sorted(g.items(), key=lambda q: -q[1][0])[:14]], "ours": out}))
