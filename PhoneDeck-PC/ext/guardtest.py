"""Temporary: what Guard costs over 25 seconds. Removes itself."""
import json, time
from pathlib import Path
import guard as g
def handle(h, method):
    import psutil
    G = g.G; me = psutil.Process(); q = psutil.Process(G.proc.pid); T = lambda: ({t.id: t.user_time + t.system_time for t in me.threads()}, sum(q.cpu_times()[:2]))
    import threading; gid = {t.native_id: t.name for t in threading.enumerate() if "guard" in t.name.lower()}
    a, x = T(); n0 = len(G.used); t0 = time.time(); time.sleep(25); b, y = T(); dt = time.time() - t0
    Path(__file__).unlink(missing_ok=True)
    h.send(json.dumps({"watcher_pct": round((y - x) / dt * 100, 2), "guard_pct": {n: round((b.get(i, 0) - a.get(i, 0)) / dt * 100, 2) for i, n in gid.items()}, "looks": len(G.used) - n0, "each_ms": [round(c * 1000) for _, c in list(G.used)[-25:]], "rss": q.memory_info().rss >> 20, "all_threads": sorted(((round((b[i] - a.get(i, 0)) / dt * 100, 1)) for i in b), reverse=True)[:4]}))
