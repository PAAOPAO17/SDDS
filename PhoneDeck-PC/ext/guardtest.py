"""Temporary: what Guard costs over 25 seconds. Removes itself and the test folder."""
import json, shutil, time
from pathlib import Path
from paths import DATA
import guard as g
def handle(h, method):
    import psutil, threading
    G = g.G; me = psutil.Process(); q = psutil.Process(G.proc.pid); T = lambda: ({t.id: t.user_time + t.system_time for t in me.threads()}, {t.id: t.user_time + t.system_time for t in q.threads()})
    gid = {t.native_id: t.name for t in threading.enumerate() if "guard" in t.name.lower()}
    a, x = T(); n0 = len(G.used); t0 = time.time(); time.sleep(25); b, y = T(); dt = time.time() - t0
    d = {i: round((y[i] - x.get(i, 0)) / dt * 100, 2) for i in y}
    shutil.rmtree(DATA / "cache" / "guardtest", ignore_errors=True); Path(__file__).unlink(missing_ok=True)
    h.send(json.dumps({"watcher_pct": round(sum(d.values()), 2), "by_thread": sorted(d.values(), reverse=True)[:4], "guard_pct": {n: round((b.get(i, 0) - a.get(i, 0)) / dt * 100, 2) for i, n in gid.items()}, "looks": len(G.used) - n0, "mb": q.memory_info().rss >> 20, "trusted": len(G.told), "good": len(G.S["good"]), "age": round(time.time() - q.create_time())}))
