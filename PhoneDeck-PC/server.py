"""PhoneDeck: PC-side server. Phone shows the UI over USB (adb reverse)."""
import mimetypes, re, sys, atexit, hashlib, importlib.util, json, os, subprocess, threading, time, webbrowser
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from pathlib import Path
import files_api, music_api, widgets_api, tv_api, audio_api, sync_api, features_api, git_sync

from paths import ROOT
PORT = int(os.environ.get("PHONEDECK_PORT", "38765"))   # was 8765; change here or set PHONEDECK_PORT
ADB = os.environ.get("ADB", "adb")
NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)

def adb(*a):
    try:
        return subprocess.run([ADB, *a], capture_output=True, text=True,
                              timeout=10, creationflags=NOWIN).stdout
    except Exception:
        return ""

def load_cfg():
    return json.loads((ROOT / "buttons.json").read_text(encoding="utf-8"))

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
        p = ROOT / "plugins" / f"{act['name']}.py"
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

class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def send(self, body, ctype="application/json", code=200):
        b = body.encode() if isinstance(body, str) else body
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(b)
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
        """/icons/<file> (button images) and /wallpaper/<file>"""
        d, _, n = self.path.split("?")[0][1:].partition("/")
        f = ROOT / {"icons": "icons", "wallpaper": "wallpapers"}[d] / n
        if not re.fullmatch(r"[A-Za-z0-9_.-]+\.(png|jpg|jpeg|webp|gif)", n) or not f.is_file():
            return self.send('{"error":"not found"}', code=404)
        self.send(f.read_bytes(), mimetypes.guess_type(n)[0] or "image/png")

    def serve_x(self):
        name = self.path.split("?")[0][3:]
        if re.fullmatch(r"[a-z0-9_-]+", name): f, ct = ROOT / "pages" / f"{name}.html", "text/html; charset=utf-8"
        elif re.fullmatch(r"[A-Za-z0-9_.-]+\.(png|jpg|jpeg|gif|svg|webp|css|js|json|mp3|wav|ogg)", name):
            f, ct = ROOT / "pages" / name, mimetypes.guess_type(name)[0] or "application/octet-stream"
        else: f = ct = None
        if not f or not f.exists(): return self.send('{"error":"not found"}', code=404)
        self.send(f.read_bytes(), ct)

    def call_ext(self, method):
        """/api/x/<name>  ->  ext/<name>.py  handle(h, method)   (re-read on every call, so edits apply instantly)"""
        parts = self.path.split("?")[0].split("/")
        name = re.sub(r"[^a-z0-9_-]", "", parts[3] if len(parts) > 3 else "")
        f = ROOT / "ext" / f"{name}.py"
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
        if self.path.startswith(("/icons/", "/wallpaper/")):
            return self.serve_img()
        if self.path.startswith("/x/"):
            return self.serve_x()
        if self.path.startswith("/api/x/"):
            return self.call_ext("GET")
        if self.path.startswith("/api/files"):
            return files_api.handle(self, "GET")
        if self.path.startswith("/api/music"):
            return music_api.handle(self, "GET")
        if self.path == "/music":
            return self.send((ROOT / "music.html").read_bytes(), "text/html; charset=utf-8")
        if self.path.startswith(("/api/stats", "/api/widgets")):
            return widgets_api.handle(self, "GET")
        if self.path.startswith("/api/tv"):
            return tv_api.handle(self, "GET")
        if self.path.startswith("/api/audio"):
            return audio_api.handle(self, "GET")
        if self.path in ("/idle", "/edit", "/tv"):
            return self.send((ROOT / (self.path[1:] + ".html")).read_bytes(), "text/html; charset=utf-8")
        if self.path.startswith(("/api/settings", "/api/sync")):
            return sync_api.handle(self, "GET")
        if self.path == "/theme.js":
            return self.send(self.theme_js(), "application/javascript")
        if self.path == "/files":
            return self.send((ROOT / "files.html").read_bytes(), "text/html; charset=utf-8")
        if self.path == "/api/config":
            self.send(json.dumps(load_cfg()))
        else:
            self.send((ROOT / "index.html").read_bytes(), "text/html; charset=utf-8")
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
APK = next((p for p in (ROOT / "PhoneDeckapp.apk", ROOT / "PhoneDeck-Phone.apk", ROOT / "phonedeck.apk") if p.exists()), ROOT / "PhoneDeck-Phone.apk")

def launch_phone():
    """Tunnel, wake, install the PhoneDeck app if needed, then open it (browser as fallback)."""
    adb("reverse", f"tcp:{PORT}", f"tcp:{PORT}")
    adb("shell", "input", "keyevent", "224")  # wake
    has = lambda: PKG in adb("shell", "pm", "list", "packages", PKG)
    if not has() and APK.exists():
        adb("install", "-r", str(APK))
    if has():
        adb("shell", "am", "start", "-n", f"{PKG}/.DeckActivity", "--es", "url", f"http://localhost:{PORT}")
    else:
        adb("shell", "am", "start", "-a", "android.intent.action.VIEW", "-d", f"http://localhost:{PORT}")

def watcher():
    """Whenever the phone appears on USB: set it up and open the deck."""
    seen = False
    while True:
        up = "	device" in adb("devices")
        if up and not seen:
            launch_phone()
        seen = up
        time.sleep(4)

def sleep_phone():
    adb("shell", "input", "keyevent", "223")

def start(block=True):
    ThreadingHTTPServer.allow_reuse_address = False      # on Windows reuse lets a 2nd copy bind the same port (duplicate tray icons)
    srv = ThreadingHTTPServer(("127.0.0.1", PORT), H)    # raises OSError if PhoneDeck is already running
    threading.Thread(target=watcher, daemon=True).start()
    git_sync.start()
    if block: srv.serve_forever()
    else: threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv

if __name__ == "__main__":
    start()
