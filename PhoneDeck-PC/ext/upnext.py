"""The real "Up next" of YouTube Music, sent by the small browser extension in PhoneDeck's folder youtube-music-upnext.
POST (from the extension) = the song before and after  ·  GET = what is known now  ·  GET ?art=<id> = that song's cover (fetched by the PC, so the phone needs no internet)."""
import hashlib, json, re, threading, time, urllib.parse, urllib.request

HOSTS = ("googleusercontent.com", "ytimg.com", "ggpht.com")
ID = re.compile(r"[A-Za-z0-9_-]{6,20}")

def _box(h):      # this file is read again on every call, so what is known lives on the running server
    s = h.server
    if not hasattr(s, "upnext"): s.upnext = {"d": None, "at": 0.0, "url": {}, "art": {}, "lock": threading.Lock()}
    return s.upnext

def good_url(u):
    p = urllib.parse.urlparse(u or "")
    return p.scheme == "https" and any((p.hostname or "") == x or (p.hostname or "").endswith("." + x) for x in HOSTS)

def _art(b, i):
    if i in b["art"]: return b["art"][i]
    u = b["url"].get(i)
    if not u: return b""
    with b["lock"]:
        if i in b["art"]: return b["art"][i]
        try:
            with urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0"}), timeout=6) as r:
                x = r.read(3_000_000) if (r.headers.get("Content-Type") or "").startswith("image/") else b""
        except Exception: return b""
        if x:
            b["art"][i] = x
            while len(b["art"]) > 24: b["art"].pop(next(iter(b["art"])))
        return x

def _song(x):
    if not isinstance(x, dict) or not ID.fullmatch(str(x.get("id"))): return None
    u = str(x.get("i") or "")
    return {"id": x["id"], "t": str(x.get("t") or "")[:200], "a": str(x.get("a") or "")[:200], "i": re.sub(r"=w\d+-h\d+", "=w544-h544", u) if good_url(u) else ""}      # the list only has small covers; the same address gives a sharp one

def key(title, artist):      # the same key music_api gives the song that is playing
    import music_api as M
    return hashlib.md5(f"{M.clean_artist(artist)}|{M.clean_title(title)}".lower().encode()).hexdigest()[:12]

def handle(h, method):
    b = _box(h)
    if method == "POST":
        n = int(h.headers.get("Content-Length") or 0)
        if not (h.headers.get("Origin") or "").startswith("chrome-extension://") or not 0 < n < 30000:      # not from a web page
            return h.send('{"error":"not allowed"}', code=403)
        d = json.loads(h.rfile.read(n))
        P, N = _song(d.get("prev")), [s for s in map(_song, (d.get("next") or [])[:2]) if s]
        C = _song(d.get("cur")); S = [s for s in [C, P, *N] if s and s["i"]]; now = key(str(d.get("t") or ""), str(d.get("a") or ""))
        b["keys"] = {**{key(s["t"], s["a"]): s["id"] for s in reversed(S)}, **({now: C["id"]} if C and C["i"] else {})}      # which cover belongs to which song: music_api shows it for the song that is playing
        b["url"] = {**dict(list(b["url"].items())[-20:]), **{s["id"]: s["i"] for s in S}}
        out = lambda s: s and {"id": s["id"], "t": s["t"], "a": s["a"], "img": bool(s["i"])}
        b["d"] = {"key": now, "prev": out(P), "next": [out(s) for s in N]}; b["at"] = time.time()
        threading.Thread(target=lambda: [_art(b, s["id"]) for s in S], daemon=True).start()      # ready before the phone asks
        return h.send('{"ok":true}')
    q = urllib.parse.parse_qs(urllib.parse.urlparse(h.path).query)
    if "art" in q:
        x = _art(b, q["art"][0]) if ID.fullmatch(q["art"][0]) else b""
        return h.send(x, "image/png" if x[:4] == b"\x89PNG" else "image/webp" if x[8:12] == b"WEBP" else "image/jpeg", cache="private, max-age=86400") if x else h.send('{"error":"no picture"}', code=404)
    fresh = b["d"] and time.time() - b["at"] < 45
    h.send(json.dumps(b["d"] if fresh else {"key": ""}))
