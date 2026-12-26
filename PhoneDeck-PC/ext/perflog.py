"""How smooth the phone really is: the music page posts its own frame rate here every few seconds (kept in memory on this PC only, the last 400 lines).  GET = the list, newest last."""
import json, time

def handle(h, method):
    s = h.server
    if not hasattr(s, "perflog"): s.perflog = []
    if method == "POST":
        n = int(h.headers.get("Content-Length") or 0); o = h.headers.get("Origin") or ""
        if not 0 < n < 4000 or not o.startswith(("http://localhost", "http://127.0.0.1")): return h.send('{"error":"not allowed"}', code=403)
        d = json.loads(h.rfile.read(n)); d["at"] = time.strftime("%H:%M:%S"); s.perflog.append(d); del s.perflog[:-400]
        return h.send('{"ok":true}')
    h.send(json.dumps(s.perflog))
