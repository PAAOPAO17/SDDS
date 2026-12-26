"""How smooth the phone really is: the music page posts its own frame rate here every few seconds (kept in memory on this PC only, the last 400 lines).
GET = the list, newest last.  POST ?try=1 {"css":"...","look":"..."} = the next reports get this back, so a lighter style can be tried on the phone without touching any file ({} ends it)."""
import json, time
from urllib.parse import urlsplit

def handle(h, method):
    s = h.server
    if not hasattr(s, "perflog"): s.perflog = []
    if not hasattr(s, "perftry"): s.perftry = {}
    if method == "POST":
        n = int(h.headers.get("Content-Length") or 0); o = h.headers.get("Origin") or ""
        if not 0 < n < 8000 or not o.startswith(("http://localhost", "http://127.0.0.1")): return h.send('{"error":"not allowed"}', code=403)
        d = json.loads(h.rfile.read(n))
        if "try=1" in urlsplit(h.path).query: s.perftry = {k: str(d[k])[:4000] for k in ("css", "look", "id") if k in d}; return h.send('{"ok":true}')
        d["at"] = time.strftime("%H:%M:%S"); s.perflog.append(d); del s.perflog[:-400]
        return h.send(json.dumps(s.perftry))
    h.send(json.dumps(s.perflog))
