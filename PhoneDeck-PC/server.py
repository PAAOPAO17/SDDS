"""PhoneDeck: PC-side server. Phone shows the UI over USB (adb reverse)."""
import mimetypes, re, sys, atexit, hashlib, importlib.util, json, os, subprocess, threading, time, webbrowser, urllib.request
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from pathlib import Path
import files_api, music_api, widgets_api, tv_api, audio_api, sync_api, features_api, btn_trash

from paths import ROOT, DATA, PHONE, INSTALL
try: import git_sync       # only on the PC where DECK is made
except ImportError: git_sync = None
PORT = int(os.environ.get("PHONEDECK_PORT", "38765"))   # was 8765; change here or set PHONEDECK_PORT
ADB = os.environ.get("ADB") or next((str(p) for p in (INSTALL / "platform-tools" / "adb.exe", ROOT / "platform-tools" / "adb.exe") if p.exists()), "adb")
NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)

def adb(*a):
    try:
        return subprocess.run([ADB, *a], capture_output=True, text=True,
                              timeout=10, creationflags=NOWIN).stdout
    except Exception:
        return ""

def adb_ask(q, serial=""):
    """One question to the adb that is already running, on its own port, so no program has to be started for it. None when it does not answer: then adb.exe is used as before."""
    import socket
    def take(s, n):
        b = b""
        while len(b) < n:
            x = s.recv(n - len(b))
            if not x: raise OSError("closed")
            b += x
        return b
    try:
        with socket.create_connection(("127.0.0.1", int(os.environ.get("ANDROID_ADB_SERVER_PORT") or 5037)), 2) as s:
            s.settimeout(8)
            for m in ([f"host:tport:serial:{serial}"] if serial else []) + [q]:
                b = m.encode(); s.sendall(b"%04x" % len(b) + b)
                if take(s, 4) != b"OKAY": return None
                if m.startswith("host:tport"): take(s, 8)
                elif "forward:" in m and take(s, 4) != b"OKAY": return None      # making or removing a link is confirmed once more
            return "" if q.startswith(("reverse:forward", "reverse:killforward")) else take(s, int(take(s, 4), 16)).decode("utf-8", "replace")
    except (OSError, ValueError): return None

def only():
    """The serial number of the phone, when there is exactly one."""
    one = [l.split("\t")[0] for l in (devices() or "").splitlines() if l.endswith("\tdevice")]
    return one[0] if len(one) == 1 else ""

def devices():
    """The list of phones, or None when adb gave no answer at all (a very busy PC): that says nothing about the phone."""
    r = adb_ask("host:devices")
    if r is None: r = adb("devices"); r = r if "List of devices" in r else None
    return r

def adbe(*a):
    """Like adb() but also returns what adb complained about (for the link log)."""
    try:
        r = subprocess.run([ADB, *a], capture_output=True, text=True, timeout=10, creationflags=NOWIN)
        return (r.stdout + r.stderr).strip()
    except Exception as e:
        return f"{type(e).__name__}: {e}"

def note(msg):
    """One line in phonedeck-link.log (last 150 kept): what the phone link did, so a boot that went wrong can be read afterwards."""
    try:
        f = DATA / "phonedeck-link.log"
        old = f.read_text(encoding="utf-8").splitlines()[-150:] if f.exists() else []
        f.write_text("\n".join(old + [time.strftime("%Y-%m-%d %H:%M:%S  ") + msg]) + "\n", encoding="utf-8")
    except Exception: pass

PHONE_SEEN = [0.0]      # when the phone itself (its WebView / browser / audio stream, all say "Android") last asked this server for anything

def load_cfg():
    return json.loads((DATA / "buttons.json").read_text(encoding="utf-8"))

def run_action(act):
    t = act.get("type")
    if t == "launch":
        os.startfile(act["target"]) if os.name == "nt" else subprocess.Popen(["xdg-open", act["target"]])
    elif t == "url":
        webbrowser.open(act["target"])
    elif t == "cmd":
        subprocess.Popen(act["target"], shell=True)
    elif t == "hotkey":
        import pyautogui
        pyautogui.hotkey(*act["keys"])
    elif t == "plugin":  # loaded fresh on every press = edit a plugin, no restart
        p = DATA / "plugins" / f"{act['name']}.py"
        spec = importlib.util.spec_from_file_location(act["name"], p)
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        m.run(act.get("args", {}))

def restart():
    """Start a fresh copy (it waits for this one to exit), then quit. Used after an update."""
    if getattr(sys, "frozen", False): cmd = [sys.executable, "--after", str(os.getpid())]
    else: cmd = [sys.executable.replace("python.exe", "pythonw.exe"), str(ROOT / "tray.py"), "--after", str(os.getpid())]
    subprocess.Popen(cmd, cwd=ROOT, creationflags=NOWIN | getattr(subprocess, "DETACHED_PROCESS", 0))
    time.sleep(0.4); os._exit(0)

_GIF, _GIFL = {}, threading.Lock()
def small_gif(f):
    """A big GIF (over 1.5 MB) for the idle screen as a much smaller animated picture of at most 480 px, made once in the background and kept in cache/gifs.
    Returns its path, or None while it is not ready (the original is sent then). The original file is never changed."""
    try: st = f.stat()
    except OSError: return None
    if f.suffix.lower() != ".gif" or st.st_size < 1_500_000: return None
    out = DATA / "cache" / "gifs" / f"{f.stem}-{st.st_mtime_ns}-{st.st_size}.webp"
    if out.is_file(): return out
    with _GIFL:
        if out.name in _GIF: return None      # being made, or it did not work: keep using the original
        _GIF[out.name] = 1
    def make():
        try:
            from PIL import Image, ImageSequence
            out.parent.mkdir(parents=True, exist_ok=True)
            im, fr, du = Image.open(f), [], []
            for x in ImageSequence.Iterator(im):
                du.append(max(20, int(x.info.get("duration") or 100))); y = x.convert("RGBA"); y.thumbnail((480, 480)); fr.append(y)
                time.sleep(.01)
            tmp = out.with_suffix(".part"); fr[0].save(tmp, "WEBP", save_all=True, append_images=fr[1:], duration=du, loop=0, quality=72, method=2)
            if tmp.stat().st_size < st.st_size: os.replace(tmp, out)
            else: tmp.unlink()
        except Exception: pass
    threading.Thread(target=make, daemon=True).start()
    return None

class H(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"          # the phone keeps its connection open: polls no longer set up a new USB connection and a new thread each time
    timeout = 60                           # an idle connection is closed after a minute
    disable_nagle_algorithm = True
    def log_message(self, *a): pass
    def setup(self):
        super().setup(); self._done = self._len = False
    def parse_request(self):
        self._done = self._len = False
        ok = super().parse_request()
        if ok and self.command != "GET": self.close_connection = True      # a feature may leave part of a request body unread, so never reuse a connection after a POST
        ua = self.headers.get("User-Agent") or ""
        if ok and ("; wv)" in ua or "Dalvik" in ua): PHONE_SEEN[0] = time.time()      # the PhoneDeck app only: Master Control passes on the other phone's browser name, which must not count
        return ok
    def send_header(self, k, v):
        if k.lower() == "content-length": self._len = True
        super().send_header(k, v)
    def end_headers(self):
        """A reply without a length (audio stream, phone files, older add-ons) ends when the connection closes, as before."""
        if not self._len: self.close_connection = True; self.connection.settimeout(None)
        if self.close_connection: super().send_header("Connection", "close")
        self._done = True
        super().end_headers()
    def send(self, body, ctype="application/json", code=200, cache="no-store"):
        if self._done: self.close_connection = True; return      # a feature failed after it had already answered: a second reply would be taken for the answer to the next request
        b = body.encode() if isinstance(body, str) else body
        tag = None
        if cache != "no-store" and code == 200:
            tag = '"' + hashlib.md5(b).hexdigest()[:16] + '"'
            if self.headers.get("If-None-Match") == tag: code, b = 304, b""
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        if code == 304: self._len = True      # a "not changed" reply never has a body
        else: self.send_header("Content-Length", str(len(b)))
        self.send_header("Cache-Control", cache)
        if tag: self.send_header("ETag", tag)
        self.end_headers()
        if b: self.wfile.write(b)
    GUARD = (("/api/music", "music"), ("/music", "music"), ("/api/files", "files"), ("/files", "files"),
             ("/api/tv", "tv"), ("/tv", "tv"), ("/api/audio", "audio"))

    def blocked(self):
        """A feature switched off in Settings stops answering (menus hide it too)."""
        path = self.path.split("?")[0]
        fid = next((f for pre, f in self.GUARD if path == pre or path.startswith(pre + "/")), None)
        off = False
        if fid is not None:
            off = not sync_api.enabled(fid)
        elif path.startswith(("/x/", "/api/x/")):
            parts = path.split("/")
            n = (parts[2] if path.startswith("/x/") else parts[3] if len(parts) > 3 else "").split(".")[0]
            off = not (sync_api.enabled("page:" + n) and sync_api.enabled("pkg:" + n))
        if off:
            self.send(json.dumps({"error": "This feature is turned off"}), code=403)
        return off

    def serve_img(self):
        """/icons/<file> (button images), /wallpaper/<file> and /gifs/<file> (the GIF idle widget)"""
        d, _, n = self.path.split("?")[0][1:].partition("/")
        f = DATA / {"icons": "icons", "wallpaper": "wallpapers", "gifs": "gifs"}[d] / n
        if not re.fullmatch(r"[A-Za-z0-9_.-]+\.(png|jpg|jpeg|webp|gif)", n) or not f.is_file():
            return self.send('{"error":"not found"}', code=404)
        if d == "gifs" and (s := small_gif(f)): return self.send(s.read_bytes(), "image/webp", cache="no-cache")
        # a button picture gets a new name (with its time) whenever it changes, so the phone may keep it; others are checked each time
        self.send(f.read_bytes(), mimetypes.guess_type(n)[0] or "image/png", cache="public, max-age=2592000" if re.search(r"_\d{9,}\.", n) else "no-cache")

    def serve_x(self):
        name = self.path.split("?")[0][3:]
        if re.fullmatch(r"[a-z0-9_-]+", name): f, ct = DATA / "pages" / f"{name}.html", "text/html; charset=utf-8"
        elif re.fullmatch(r"[A-Za-z0-9_.-]+\.(png|jpg|jpeg|gif|svg|webp|css|js|json|mp3|wav|ogg)", name):
            f, ct = DATA / "pages" / name, mimetypes.guess_type(name)[0] or "application/octet-stream"
        else: f = ct = None
        if not f or not f.exists(): return self.send('{"error":"not found"}', code=404)
        self.send(f.read_bytes(), ct, cache="no-cache")

    def call_ext(self, method):
        """/api/x/<name>  ->  ext/<name>.py  handle(h, method)   (re-read on every call, so edits apply instantly)"""
        parts = self.path.split("?")[0].split("/")
        name = re.sub(r"[^a-z0-9_-]", "", parts[3] if len(parts) > 3 else "")
        f = DATA / "ext" / f"{name}.py"
        if not name or not f.exists(): return self.send('{"error":"no such feature"}', code=404)
        try:
            spec = importlib.util.spec_from_file_location("ext_" + name, f)
            m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
            m.handle(self, method)
        except Exception as e:
            self.send(json.dumps({"error": str(e)}), code=500)

    def theme_js(self):
        """theme.js with the shared palettes.json injected, so PC and phone always use the same colours."""
        t = (ROOT / "theme.js").read_text(encoding="utf-8")
        try:
            pal = json.dumps(json.loads((ROOT / "palettes.json").read_text(encoding="utf-8")))
            t = re.sub(r"/\*PAL\*/.*?/\*PAL\*/", lambda m: "/*PAL*/" + pal + "/*PAL*/", t, count=1, flags=re.S)
        except Exception:
            pass
        return t

    def do_GET(self):
        if self.blocked(): return
        if self.path == "/api/features":
            return self.send(json.dumps(features_api.listing()))
        if self.path == "/api/gifs":      # names of the pictures in the gifs folder (the GIF idle widget picks from these)
            d = DATA / "gifs"; return self.send(json.dumps(sorted(p.name for p in d.iterdir() if p.is_file() and re.fullmatch(r"[A-Za-z0-9_.-]+\.(gif|webp|png|jpe?g)", p.name)) if d.is_dir() else []))
        if self.path.startswith(("/icons/", "/wallpaper/", "/gifs/")):
            return self.serve_img()
        if self.path.startswith("/fonts/"):      # theme fonts for the lyric looks (the phone has no newspaper / chalk / typewriter faces)
            f = ROOT / "fonts" / self.path.split("?")[0][7:]
            if not re.fullmatch(r"[a-z0-9-]+\.woff2", f.name) or not f.is_file(): return self.send('{"error":"not found"}', code=404)
            return self.send(f.read_bytes(), "font/woff2", cache="public, max-age=2592000")
        if self.path.startswith("/x/"):
            return self.serve_x()
        if self.path.startswith("/api/x/"):
            return self.call_ext("GET")
        if self.path.startswith("/api/files"):
            return files_api.handle(self, "GET")
        if self.path.startswith("/api/music"):
            return music_api.handle(self, "GET")
        if self.path == "/music":
            return self.send((ROOT / "music.html").read_bytes(), "text/html; charset=utf-8", cache="no-cache")
        if self.path.startswith(("/api/stats", "/api/widgets")):
            return widgets_api.handle(self, "GET")
        if self.path.startswith("/api/tv"):
            return tv_api.handle(self, "GET")
        if self.path.startswith("/api/audio"):
            return audio_api.handle(self, "GET")
        if self.path in ("/idle", "/edit", "/tv"):
            return self.send((ROOT / (self.path[1:] + ".html")).read_bytes(), "text/html; charset=utf-8", cache="no-cache")
        if self.path.startswith(("/api/settings", "/api/sync")):
            return sync_api.handle(self, "GET")
        if self.path == "/theme.js":
            return self.send(self.theme_js(), "application/javascript", cache="no-cache")
        if self.path == "/files":
            return self.send((ROOT / "files.html").read_bytes(), "text/html; charset=utf-8", cache="no-cache")
        if self.path == "/api/version":
            import updater; return self.send(json.dumps({"version": updater.VERSION}))
        if self.path == "/api/ping":
            self.send('{"ok":true}')
        elif self.path == "/api/config":
            self.send(json.dumps(load_cfg()))
        else:
            self.send((ROOT / "index.html").read_bytes(), "text/html; charset=utf-8", cache="no-cache")
    def do_POST(self):
        if self.blocked(): return
        if self.path == "/api/restart":
            self.send('{"ok":true}'); return threading.Thread(target=restart, daemon=True).start()
        if self.path.startswith("/api/x/"):
            return self.call_ext("POST")
        if self.path.startswith("/api/files"):
            return files_api.handle(self, "POST")
        if self.path.startswith("/api/music"):
            return music_api.handle(self, "POST")
        if self.path.startswith("/api/settings"):
            return sync_api.handle(self, "POST")
        if self.path.startswith("/api/widgets"):
            return widgets_api.handle(self, "POST")
        if self.path.startswith("/api/tv"):
            return tv_api.handle(self, "POST")
        n = int(self.headers.get("Content-Length", 0))
        bid = json.loads(self.rfile.read(n)).get("id")
        for b in load_cfg()["buttons"]:
            if b["id"] == bid:
                try:
                    run_action(b["action"]); return self.send('{"ok":true}')
                except Exception as e:
                    return self.send(json.dumps({"ok": False, "error": str(e)}), code=500)
        self.send('{"ok":false}', code=404)

PKG = "com.phonedeck.app"
APK = next((p for d in (PHONE, ROOT, INSTALL) for n in ("PhoneDeckapp.apk", "PhoneDeck-Phone.apk", "phonedeck.apk") if (p := d / n).exists()), PHONE / "PhoneDeck-Phone.apk")

def tunnel_ok():
    """Is the phone's way to this PC there? None when adb gives no answer (a very busy PC): then a link that works must not be touched."""
    s = only(); r = adb_ask("reverse:list-forward", s) if s else None
    if r is None:
        r = adbe("reverse", "--list")
        if "TimeoutExpired" in r: return None
    return f"tcp:{PORT}" in r

def tunnel():
    """Makes the way to this PC (again). Asked from the running adb first, which is quick also when the PC is busy. -> what adb complained about"""
    s = only()
    return "" if s and adb_ask(f"reverse:forward:tcp:{PORT};tcp:{PORT}", s) is not None else adbe("reverse", f"tcp:{PORT}", f"tcp:{PORT}")

def phone_up(): return "\tdevice" in (devices() or "")

def app_missing():
    """True only when the phone itself says that the PhoneDeck app is not on it. No answer in time (a very busy PC) is not a no."""
    for _ in range(2):
        r = adb("shell", f"pm list packages {PKG}; echo pd-end")
        if PKG in r: return False
        if "pd-end" in r and "rror" not in r and "xception" not in r: return True
    return False

def restart_adb(wait=20):
    """Restart adb and wait for the phone to come back. This finds a phone that adb lost while the cable stayed in ("adb reconnect" does the opposite: this phone vanishes from adb until a re-plug or an adb restart)."""
    adb("kill-server"); time.sleep(1); adb("start-server")
    end = time.time() + wait
    while time.time() < end:
        if phone_up(): return True
        time.sleep(1)
    return False

def not_ready():
    """Why the deck can not be opened yet on a phone that has just been switched on ("" = it can). Android refuses to open apps until the first unlock after a start."""
    if adb("shell", "getprop", "sys.boot_completed").strip() != "1": return "still starting up"
    if adb("shell", "getprop", "sys.user.0.ce_available").strip() == "false": return "waiting for the first unlock"
    return ""

def launch_phone(fresh=False):
    """Tunnel, wake, install the PhoneDeck app if needed, then open it (browser as fallback). fresh: drop the old tunnel first (one left over from a dead session can look fine in the list and carry nothing)."""
    adb("start-server")
    for _ in range(6):                      # right after the PC boots adb can need a few seconds before the tunnel sticks
        if fresh:
            s = only(); fresh = False       # once: a busy PC must not take away the link that was just made
            if not s or adb_ask(f"reverse:killforward:tcp:{PORT}", s) is None: adb("reverse", "--remove", f"tcp:{PORT}")
        r = tunnel()
        if tunnel_ok(): break
        note("tunnel not up yet: " + r[:120])
        if "no devices" in r: return        # the phone is gone: the watcher looks for it
        time.sleep(1)
    adb("shell", "input", "keyevent", "224")  # wake
    gone = app_missing()
    if gone and APK.exists():
        adb("install", "-r", str(APK)); gone = app_missing()
    if not gone:
        r = adbe("shell", "am", "start", "-S", "-n", f"{PKG}/.DeckActivity", "--es", "url", f"http://localhost:{PORT}")   # -S: restart the app, so it never keeps a black page it loaded before the tunnel was up
    else:                                   # the browser is only for a phone that really has no PhoneDeck app
        note("the PhoneDeck app is not on the phone: opening the browser")
        r = adbe("shell", "am", "start", "-a", "android.intent.action.VIEW", "-d", f"http://localhost:{PORT}")
    if "rror" in r: note("opening the app: " + r[:160])

HEAL_WAIT, TICK = (10, 20, 35, 45, 60), 3      # seconds to wait for the phone to show up after each (re)opening; seconds between checks
LOST_WAIT = (10, 20, 40, 60)             # no usable phone in adb: seconds before each adb restart (the last one repeats)

def heal(n):
    """The deck was opened on the phone but the phone never asked us for anything: the tunnel looks fine on this side and is dead on the phone (what only unplugging used to fix).
    Try 1: fresh tunnel + reopen. After that: restart adb first."""
    note(f"the phone did not reach the PC (try {n}): " + ("new tunnel, reopen" if n == 1 else "restart adb"))
    try: urllib.request.urlopen(f"http://127.0.0.1:{PORT}/api/ping", timeout=3).read()
    except Exception as e: note("   the PC server itself did not answer: " + str(e)[:100])
    if n > 1 and not restart_adb(): return      # still gone: the watcher keeps looking
    launch_phone(fresh=True)

def usb_seen():
    """What Windows itself sees of the phone on USB, for the link log: nothing here means the cable, the port or the phone, not adb."""
    if os.name != "nt": return "?"
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", "(Get-PnpDevice -PresentOnly | Where-Object { $_.InstanceId -like 'USB\\*' -and ($_.Class -in 'WPD','AndroidUsbDeviceClass' -or $_.InstanceId -match 'VID_0E8D' -or $_.FriendlyName -match 'ADB|Android|Infinix|MTP') }).FriendlyName -join ', '"],
                           capture_output=True, text=True, timeout=30, creationflags=NOWIN)
        return r.stdout.strip()[:120] or "nothing"
    except Exception as e: return type(e).__name__

def normal_priority():
    """Started by a scheduled task, Windows runs PhoneDeck below normal, so a virus scan could keep the deck waiting for seconds. Programs started from here (adb) get the same."""
    try:
        import ctypes; k = ctypes.windll.kernel32; k.GetCurrentProcess.restype = ctypes.c_void_p; p = ctypes.c_void_p(k.GetCurrentProcess())
        if k.GetPriorityClass(p) in (0x4000, 0x40): k.SetPriorityClass(p, 0x20)
    except Exception: pass

def watcher():
    """Keeps the phone linked: opens the deck when the phone appears (also after a PC restart), re-opens the tunnel if it is lost, and restarts adb when it has lost the phone, so unplugging is never needed for that."""
    seen, last, pend = False, 0, None      # pend: [when the deck was last opened, tries] until the phone has really asked us for something
    gone, tries = time.time(), 0           # since when adb has no usable phone (or the last adb restart), and how many restarts so far
    mute = 0                               # since when adb gives no answer
    hold, why = 0, ""                      # since when a phone that has just been switched on is not ready yet, and why
    while True:
        try:
            out = devices(); now = time.time()
            if out is None:                # no answer: the PC is busy. The deck stays as it is; after a minute adb counts as stuck
                mute = mute or now
                if now - mute < 60: time.sleep(TICK); continue
                out = ""
            else: mute = 0
            up = "\tdevice" in out
            if up:
                if tries: note(f"adb sees the phone again (after {tries} restart(s))")
                gone, tries = 0, 0
                if seen and tunnel_ok() is False:         # the phone changed its USB mode or was re-plugged between two checks: put the link back at once, the open page then continues by itself
                    tunnel()
                    if tunnel_ok(): note("phone tunnel lost: put back"); last = now; pend = [now, 0]
                    else: seen = False
                elif not seen:
                    w = not_ready()
                    if w: hold = hold or now
                    if w and (w != "still starting up" or now - hold < 180):
                        if w != why: note("phone found, " + w); why = w
                        pend = None
                    elif now - last > 6:         # a short gap: never loops if something keeps failing
                        note("phone connected: opening the deck")
                        last = now; hold, why = 0, ""; launch_phone(); pend = [time.time(), 0]; seen = True
                elif pend:
                    if PHONE_SEEN[0] >= last: note("the phone reached the PC"); pend = None
                    elif pend[1] < len(HEAL_WAIT) and now - pend[0] > HEAL_WAIT[pend[1]]:
                        last = now; n = pend[1] + 1; heal(n); pend = [time.time(), n]
            else:
                seen, pend, hold, why = False, None, 0, ""
                gone = gone or now
                if "\tunauthorized" in out: gone = now      # the phone is asking to allow this PC: a restart would only close that question
                elif now - gone > LOST_WAIT[min(tries, len(LOST_WAIT) - 1)]:
                    tries += 1
                    usb = usb_seen(); busy = "TimeoutExpired" in usb      # a very busy PC: the phone needs longer to come back, and restarts close together would keep it away
                    if tries <= 4: note(f"adb has no phone (Windows sees on USB: {usb}): restarting adb (try {tries})")
                    restart_adb(40 if busy else 8); gone = time.time() + (90 if busy else 0)
        except Exception as e: note("watcher: " + f"{type(e).__name__}: {e}"[:140])      # it must never stop
        time.sleep(TICK)

def sleep_phone():
    adb("shell", "input", "keyevent", "223")

def start(block=True):
    ThreadingHTTPServer.allow_reuse_address = False      # on Windows reuse lets a 2nd copy bind the same port (duplicate tray icons)
    srv = ThreadingHTTPServer(("127.0.0.1", PORT), H)    # raises OSError if PhoneDeck is already running
    normal_priority()
    threading.Thread(target=watcher, daemon=True).start()
    try: btn_trash.migrate_mute()
    except Exception: pass
    if git_sync: git_sync.start()
    try: import guard; guard.start()        # watches the PC for signs of malware (reads only)
    except Exception as e: note("guard: " + str(e)[:140])
    try: import logos_api; logos_api.repair()       # a button picture whose file went missing is restored from logos.json
    except Exception: pass
    if block: srv.serve_forever()
    else: threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv

if __name__ == "__main__":
    start()
