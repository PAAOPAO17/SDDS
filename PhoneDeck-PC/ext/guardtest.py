"""Temporary: checks the lighter watcher next to the running one."""
import json, os, subprocess as s, threading, time
from paths import DATA
import guard as g
X = DATA / "cache" / "guardtest" / "deck-watch.exe"
def handle(h, method):
    import psutil
    out = {"defender": g.ask_defender(str(X))}
    try:
        p = s.Popen([str(X), "watch", str(os.getpid())], stdin=s.PIPE, stdout=s.PIPE, creationflags=0x08000000); f = X.parent / "fake.txt"; f.write_text("x")
        p.stdin.write(f"S {os.environ['SystemRoot'].lower()}\\\nL {f}\nGO\n".encode()); p.stdin.flush(); ev = []; t0 = time.time()
        threading.Thread(target=lambda: [ev.append((time.time(), json.loads(l))) for l in p.stdout], daemon=True).start(); time.sleep(3)
        q = psutil.Process(p.pid); u = q.cpu_times(); a = u.user + u.system; T0 = {t.id: t.user_time + t.system_time for t in q.threads()}; out["start_s"] = round(a, 2); out["programs"] = [sum(1 for _, e in ev if e.get("first")), len(psutil.pids())]; t1 = time.time(); mine = {}
        for i in range(5):
            c = s.Popen(["cmd.exe", "/c", f"echo {i} & ping -n 2 127.0.0.1"], stdout=s.DEVNULL, stdin=s.DEVNULL, creationflags=0x08000000); mine[c.pid] = time.time(); time.sleep(3)
        py = g.sys.executable.replace("pythonw", "python"); z = s.Popen([py, "-c", f"import time;f=open(r'{f}');time.sleep(4)"], stdin=s.DEVNULL, creationflags=0x08000000); time.sleep(5); L = [round(t - t1, 1) for t, e in ev if e.get("t") == "l" and e["pid"] == z.pid]; out["login_seen"] = len(L)
        out["threads"] = sorted((round((t.user_time + t.system_time - T0.get(t.id, 0)) / (time.time() - t1) * 100, 2), i) for i, t in enumerate(q.threads())); out["n_looks_fresh"] = 0
        import collections; out["names"] = collections.Counter(e["exe"].split("\\")[-1] for t, e in ev if e.get("t") == "p" and not e.get("first") and "windows" not in e["exe"].lower()[:12]).most_common(8)
        time.sleep(1); got = {e["pid"]: (t, e["cmd"]) for t, e in ev if e.get("t") == "p" and not e.get("first")}; u = q.cpu_times(); out["pct"] = round((u.user + u.system - a) / (time.time() - t1) * 100, 2)
        out["seen"] = [[round(got[i][0] - t, 2), got[i][1]] if i in got else None for i, t in mine.items()]; out["new"] = len(got); out["rss"] = q.memory_info().rss >> 20; p.stdin.close(); out["exit"] = p.wait(5); f.unlink()
    except Exception as e: out["error"] = repr(e)
    h.send(json.dumps(out))
