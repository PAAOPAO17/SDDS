"""One source of truth on the PC, shared by the phone UI and PhoneDeck Studio:
settings.json (theme, accent, lyric style, per-song lyric sync) + version stamps so everything live-updates."""
import hashlib, json, urllib.parse
from paths import ROOT, DATA, where

SET = DATA / "settings.json"
DEFAULT = {"theme": "midnight", "accent": None, "themeBefore": "", "accentBefore": None, "artAccent": True, "lyricStyle": "auto", "stageLook": "classic", "lyricOffsets": {}, "lyricLeadDev": {}, "appOff": {}, "lyricLead": 0.1,
           "haptics": True, "listenSync": True, "hapticMs": 14, "audioBoost": 1, "features": {},
           "githubRepo": "", "githubAuto": False, "githubLast": "",
           "wallpaper": "", "wallDim": 45, "wallBlur": 0}
ASSETS = ("index.html", "files.html", "music.html", "idle.html", "tv.html", "edit.html", "theme.js", "palettes.json", "features.json")

def read():
    try: return {**DEFAULT, **json.loads(SET.read_text(encoding="utf-8"))}
    except Exception: return dict(DEFAULT)

def update(patch):
    s = read()
    for k, v in patch.items():
        if k in ("lyricOffsets", "lyricLeadDev", "appOff", "features") and isinstance(v, dict): s[k] = {**s.get(k, {}), **v}
        elif k in DEFAULT: s[k] = v
    SET.write_text(json.dumps(s, indent=1), encoding="utf-8")
    return s

def _stamp(*names):
    h = hashlib.md5()
    for n in names:
        try:
            st = where(n).stat(); h.update(f"{n}{st.st_mtime_ns}{st.st_size}".encode())
        except OSError:
            pass
    return h.hexdigest()[:10]

def _dir(name):
    h, d = hashlib.md5(), where(name)
    if d.is_dir():
        for f in sorted(d.iterdir()):
            try: h.update(f"{f.name}{f.stat().st_mtime_ns}".encode())
            except OSError: pass
    return h.hexdigest()

def enabled(fid): return read().get("features", {}).get(fid, True) is not False

def versions():
    return {"settings": _stamp("settings.json"), "config": _stamp("buttons.json"),
            "widgets": _stamp("widgets.json"), "assets": hashlib.md5((_stamp(*ASSETS) + _dir("pages")).encode()).hexdigest()[:10]}

def handle(h, method):
    p = urllib.parse.urlparse(h.path).path
    try:
        if p == "/api/sync": return h.send(json.dumps(versions()))
        if method == "POST":
            d = json.loads(h.rfile.read(int(h.headers.get("Content-Length", 0))) or b"{}")
            return h.send(json.dumps(update(d)))
        h.send(json.dumps(read()))
    except Exception as e:
        h.send(json.dumps({"error": str(e)}), code=500)
