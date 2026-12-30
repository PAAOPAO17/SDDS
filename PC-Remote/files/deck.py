"""PhoneDeck through PC Remote: the phone opens the deck over Tailscale instead of a USB cable.

PhoneDeck has no login of its own (it only listens on the PC itself), so nothing here reaches it without a session, and a session
only starts with a fingerprint (see /api/auth/verify in server.py). It is kept in a cookie that scripts and other websites can't use.
Buttons with a padlock (shut down, restart, lock...) need a fingerprint from the last few seconds, checked here and not only on the phone."""
import gzip, hashlib, http.client, json, os, secrets, socket, threading, time
from http.cookies import SimpleCookie
from urllib.parse import parse_qs, urlencode, urlsplit

URL = urlsplit(os.environ.get("DECK_URL", "http://host.docker.internal:38765"))
HOST, PORT = URL.hostname, URL.port or 80
SESSION = float(os.environ.get("DECK_HOURS", "12")) * 3600   # one fingerprint opens the deck for this long
FRESH = 30              # seconds a fingerprint counts for padlock buttons
COOKIE = "pcr_deck"
_ver = lambda f: hashlib.sha256(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), f), "rb").read()).hexdigest()[:10]
VER = {f: _ver(f) for f in ("speaker.js", "deck-remote.js")}       # in the address, so the phone can keep them until they change
SHIM = "".join(f'<script src="/{f}?v={v}"></script>' for f, v in VER.items()).encode()
# Runs before the page's own scripts: the pages open here in PhoneDeck's New look (dark), whatever look the PC or the other phone
# uses. Choosing another look in a page's own menu still works as before, and is then kept on this phone too.
LOOK = b"""<style>@view-transition{navigation:auto}::view-transition-group(root){animation-duration:.2s}html{background:#0a0a0b}@media (prefers-reduced-motion:reduce){::view-transition-group(*),::view-transition-old(*),::view-transition-new(*){animation:none!important}}</style><script>(()=>{try{const L=localStorage,M=t=>t==="mono"||t==="monodark",real=window.fetch.bind(window),off=()=>L.mcClassic==="1";
if(!off()&&!M(L.theme)){L.theme="monodark";L.monoShade=L.monoShade||"dark";L.removeItem("accent")}
window.fetch=async(u,o)=>{if(typeof u!=="string"||u.split("?")[0]!=="/api/settings")return real(u,o);
if(o&&o.method==="POST"){try{const t=JSON.parse(o.body).theme;if(t)M(t)?L.removeItem("mcClassic"):L.mcClassic="1"}catch(e){}return real(u,o)}
const r=await real(u,o);if(off()||!r.ok)return r;const s=await r.json();
if(s.theme&&!M(s.theme)){s.themeBefore=s.theme;s.accentBefore=s.accent;s.accent=null;s.theme="monodark"}
return new Response(JSON.stringify(s),{status:200,headers:{"Content-Type":"application/json"}})}}catch(e){}})()</script>"""
# PhoneDeck POSTs that are not a button press (the same list as do_POST in PhoneDeck's server.py)
NOT_PRESS = ("/api/restart", "/api/x/", "/api/files", "/api/music", "/api/settings", "/api/widgets", "/api/tv")
# picture limits for the PC screen: width, JPEG quality, frames per second
QUALITY = {"low": (640, 40, 8), "med": (960, 50, 15), "high": (1600, 65, 30)}

_lock = threading.Lock()
_sessions = {}          # id -> [ends, last fingerprint]


# ---- sessions ----
def _sid(h):
    try: return SimpleCookie(h.headers.get("Cookie", ""))[COOKIE].value
    except Exception: return ""

def unlocked(h):
    with _lock:
        now = time.time()
        for k in [k for k, s in _sessions.items() if s[0] < now]: del _sessions[k]
        return _sid(h) in _sessions

def fresh(h):
    with _lock:
        s = _sessions.get(_sid(h)); return bool(s) and time.time() - s[1] < FRESH

def open_session(h, secure):
    """After a good fingerprint. Returns the cookie header."""
    now = time.time(); sid = secrets.token_urlsafe(32)
    with _lock:
        _sessions.pop(_sid(h), None); _sessions[sid] = [now + SESSION, now]
    return f"{COOKIE}={sid}; Path=/; Max-Age={int(SESSION)}; HttpOnly; SameSite=Strict" + ("; Secure" if secure else "")

def close_session(h):
    with _lock: _sessions.pop(_sid(h), None)
    return f"{COOKIE}=; Path=/; Max-Age=0; HttpOnly; SameSite=Strict"

def close_all():
    with _lock: _sessions.clear()


# ---- talking to PhoneDeck ----
def _fetch(path, timeout=3):
    c = http.client.HTTPConnection(HOST, PORT, timeout=timeout)
    try:
        c.request("GET", path, headers={"Host": f"localhost:{PORT}"}); r = c.getresponse()
        return r.status, r.read()
    finally: c.close()

_seen = {"ok": False, "good": 0.0, "shut": 0, "on": False}
def _watch():
    """Asks PhoneDeck every 3 seconds. Slow is not closed: on a busy PC (a virus scan) an answer can take many seconds."""
    while True:
        try:
            if _fetch("/api/sync", 10)[0] == 200: _seen.update(ok=True, good=time.monotonic(), shut=0)
        except (ConnectionError, socket.gaierror): _seen["shut"] += 1            # nobody is listening there
        except Exception: pass
        if _seen["shut"] > 1 or time.monotonic() - _seen["good"] > 60: _seen["ok"] = False
        time.sleep(3)

def alive():
    """Is PhoneDeck running on the PC?"""
    with _lock: first, _seen["on"] = not _seen["on"], True
    if first:
        try: _seen["ok"] = _fetch("/api/sync", 2)[0] == 200; _seen["good"] = time.monotonic()
        except Exception: pass
        threading.Thread(target=_watch, daemon=True).start()
    return _seen["ok"]

_lk = {"t": 0.0, "v": None}
def lock_state(now=False):
    """PhoneDeck's own lock screen on the PC: True, False, or None when this PhoneDeck has none."""
    if now or time.monotonic() - _lk["t"] > 2 or not _lk["t"]:
        try:
            st, raw = _fetch("/api/x/lockpc?act=state", 2); v = json.loads(raw).get("locked") if st == 200 else None
            _lk["v"] = v if isinstance(v, bool) else None
        except TimeoutError: pass                 # slow: what it said last still counts
        except Exception: _lk["v"] = None
        _lk["t"] = time.monotonic()
    return _lk["v"]

def lock():
    """Press PhoneDeck's own Lock PC button. True once the lock screen is really up."""
    cfg = json.loads(_fetch("/api/config")[1])
    b = next((b for b in cfg.get("buttons", []) if (b.get("action") or {}).get("type") == "plugin" and b["action"].get("name") == "lockpc"), None)
    if not b: return False
    c = http.client.HTTPConnection(HOST, PORT, timeout=8)
    try:
        c.request("POST", "/api/press", json.dumps({"id": b["id"]}), {"Host": f"localhost:{PORT}", "Content-Type": "application/json"})
        if c.getresponse().status != 200: return False
    finally: c.close()
    for _ in range(12):
        if lock_state(True): return True
        time.sleep(0.25)
    return False

def _is_locked_button(raw):
    bid = json.loads(raw).get("id")
    cfg = json.loads(_fetch("/api/config")[1])
    return any(b.get("id") == bid and b.get("lock") for b in cfg.get("buttons", []))

def _own_page(h, origin):
    """Another website open on the phone must not press buttons."""
    o = h.headers.get("Origin")
    return (not o or o == origin) and h.headers.get("Sec-Fetch-Site", "same-origin") in ("same-origin", "none")

def _limit_quality(h, path):
    """PC screen page: the quality picked on the phone, so it also works on mobile data."""
    try: name = SimpleCookie(h.headers.get("Cookie", ""))["pcr_q"].value
    except Exception: name = "med"
    w, q, fps = QUALITY.get(name, QUALITY["med"])
    u = urlsplit(path); a = {k: v[0] for k, v in parse_qs(u.query).items()}
    for k, top in (("w", w), ("q", q), ("fps", fps)):
        try: a[k] = min(int(a.get(k, top)), top)
        except ValueError: a[k] = top
    return u.path + "?" + urlencode(a)

def proxy(h, method, origin):
    path = h.path; p = path.split("?")[0]
    if not unlocked(h):
        return h.out(401, b'{"error":"locked"}', extra={"X-PCR-Locked": "1"})
    body, length = None, 0
    if method == "POST":
        if not _own_page(h, origin): return h.out(403)
        length = int(h.headers.get("Content-Length") or 0)
        press = not p.startswith(NOT_PRESS)
        if press:
            if length > 2_000_000: return h.out(413)
            body = h.rfile.read(length)
            try:
                if _is_locked_button(body) and not fresh(h): return h.out(403, b'{"error":"fingerprint"}')
            except OSError: return h.out(502)
            except (ValueError, AttributeError): return h.out(400)
        elif p.startswith("/api/x/lockpc") and "act=unlock" in path and not fresh(h):
            return h.out(403, b'{"error":"fingerprint"}')
    stream = p == "/api/x/monitor" and "act=stream" in path
    if stream: path = _limit_quality(h, path)
    if p in ("/tv", "/idle", "/edit", "/files", "/music"): path = p     # PhoneDeck only knows these without "?full"; the page reads that part itself

    head = {"Host": f"localhost:{PORT}"}
    for k, v in h.headers.items():
        if k.lower() in ("content-type", "accept", "accept-language", "range", "if-range", "user-agent", "sec-fetch-site") or k.lower().startswith("x-phonedeck"): head[k] = v
    if h.headers.get("Origin"): head["Origin"] = f"http://localhost:{PORT}"
    if method == "POST": head["Content-Length"] = str(length)
    c = http.client.HTTPConnection(HOST, PORT, timeout=4)
    sent = False
    try:
        c.connect(); c.sock.settimeout(900 if method == "POST" else 60)   # installing an app on a phone takes minutes
        c.putrequest(method, path, skip_host=True, skip_accept_encoding=True)
        for k, v in head.items(): c.putheader(k, v)
        c.endheaders()
        if body is not None: c.send(body)
        else:
            if length: h.connection.settimeout(120)      # an upload whose phone went away
            while length > 0:
                part = h.rfile.read(min(length, 65536))
                if not part: return
                try: c.send(part); length -= len(part)
                except ConnectionError: h.close_connection = True; break          # PhoneDeck said no before it had everything: pass its answer on
        sock = c.sock            # kept: http.client lets go of it once the answer starts
        r = c.getresponse()
        ctype = r.getheader("Content-Type") or "application/octet-stream"
        if stream and ctype.startswith("multipart/") and r.status == 200: sent = True; return _newest_frames(h, sock, r)
        text = ctype.startswith("text/") or "javascript" in ctype or "json" in ctype
        if text and r.status != 206 and not (r.getheader("Content-Disposition") or "").startswith("attachment"):     # a download goes through as it is
            data = r.read()
            if ctype.startswith("text/html"): data = _with_shim(data)
            extra = {"Vary": "Accept-Encoding"}
            if "javascript" in ctype and r.status == 200 and method == "GET":       # asked for again each time, sent only when it changed
                tag = 'W/"' + hashlib.sha256(data).hexdigest()[:16] + '"'; extra.update({"ETag": tag, "Cache-Control": "private, no-cache"})
                if h.headers.get("If-None-Match") == tag: sent = True; return h.out(304, b"", ctype, extra)
            if len(data) > 1400 and "gzip" in h.headers.get("Accept-Encoding", ""):   # the pages are large: a third of the size on mobile data
                data = gzip.compress(data, 5); extra["Content-Encoding"] = "gzip"
            sent = True; return h.out(r.status, data, ctype, extra)
        sent = True
        h.send_response(r.status); h.send_header("Content-Type", ctype); h.send_header("Cache-Control", "private, max-age=604800" if p.startswith("/fonts/") and r.status == 200 else "private, max-age=3600" if p.startswith("/icons/") and r.status == 200 else r.getheader("Cache-Control") or "no-store")
        for k in ("Content-Length", "Content-Range", "Accept-Ranges", "Content-Disposition", "ETag", "X-Content-Type-Options"):
            if r.getheader(k): h.send_header(k, r.getheader(k))
        h.end_headers()
        sound = p == "/api/audio/stream"
        if sound: h.connection.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        while not sound or unlocked(h):     # the PC's sound stops when the app is locked
            part = r.read1(65536)
            if not part: break
            h.wfile.write(part)
    except (OSError, http.client.HTTPException):
        h.close_connection = True
        if not sent: h.out(502, b'{"error":"PhoneDeck is not running on the PC"}')
    finally: c.close()

def _with_shim(data):
    i = data.find(b"<script")
    if i >= 0: data = data[:i] + LOOK + data[i:]
    i = data.rfind(b"</body>")
    return data[:i] + SHIM + data[i:] if i >= 0 else data + SHIM

def _newest_frames(h, sock, r):
    """Live picture: a slow connection skips frames instead of falling further and further behind."""
    box, ready = {"f": None, "end": False}, threading.Condition()
    def reader():
        try:
            while True:
                size = None
                line = r.readline(500)
                if not line: break
                while line.strip():
                    if line.lower().startswith(b"content-length:"): size = int(line.split(b":")[1])
                    line = r.readline(500)
                if size is None: continue          # the blank line after a picture
                if size > 20_000_000: break
                data = r.read(size)
                if len(data) < size: break
                with ready: box["f"] = data; ready.notify()
        except (OSError, ValueError, AttributeError, http.client.HTTPException): pass
        with ready: box["end"] = True; ready.notify()
    h.connection.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
    h.connection.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, 65536)
    h.send_response(200); h.send_header("Content-Type", "multipart/x-mixed-replace; boundary=f"); h.send_header("Cache-Control", "no-store"); h.end_headers()
    threading.Thread(target=reader, daemon=True).start()
    try:
        while unlocked(h):
            with ready:
                ready.wait_for(lambda: box["f"] is not None or box["end"], 5)
                f, box["f"] = box["f"], None
                if f is None and box["end"]: break
            if f is None: continue
            h.wfile.write(b"--f\r\nContent-Type: image/jpeg\r\nContent-Length: %d\r\n\r\n" % len(f) + f + b"\r\n"); h.wfile.flush()
    except OSError: pass
    finally:
        try: sock.shutdown(socket.SHUT_RDWR)   # stops the reader, and PhoneDeck stops taking pictures
        except OSError: pass
