"""Logos: (1) never lost: every button image is also kept in logos.json and restored if its file goes missing,
(2) auto app logos: the app's own icon (or a website's icon) becomes the button image, (3) the built-in icon pack in /logos."""
import base64, json, os, re, shutil, tempfile
from pathlib import Path
from paths import ROOT, DATA

STORE, PACK, ICONS = DATA / "logos.json", ROOT / "logos", DATA / "icons"

def _load():
    try: return json.loads(STORE.read_text(encoding="utf-8"))
    except Exception: return {}

def _save(d): STORE.write_text(json.dumps(d), encoding="utf-8")

# ---- (1) never lost
def remember(url):
    """Keep a copy of /icons/<file> inside logos.json (called whenever a button image is saved)."""
    f = ICONS / Path(url).name
    if f.is_file() and f.stat().st_size < 400_000:
        d = _load(); d[url] = base64.b64encode(f.read_bytes()).decode(); _save(d)

def forget(url):
    d = _load()
    if d.pop(url, None) is not None: _save(d)

def repair(images=None):
    """Make every button image exist as a file again (and be remembered). images: {url: base64} brought by a loaded layout.
    Returns (restored, still_missing)."""
    d = _load(); d.update(images or {}); restored, missing = 0, []
    try: btns = json.loads((DATA / "buttons.json").read_text(encoding="utf-8")).get("buttons", [])
    except Exception: return 0, []
    for url in sorted({b["img"] for b in btns if b.get("img", "").startswith("/icons/")}):
        f = ICONS / Path(url).name
        if f.is_file():
            if url not in d: remember(url)
        elif url in d:
            ICONS.mkdir(exist_ok=True); f.write_bytes(base64.b64decode(d[url])); restored += 1
        else: missing.append(url)
    if images: _save(d)
    return restored, missing

def pack(urls):
    """{url: base64} of the images a layout uses, so the layout carries its logos."""
    d = _load(); return {u: d[u] for u in urls if u in d}

# ---- (3) icon pack
def library(): return sorted(p.stem for p in PACK.glob("*.png"))

def apply_pack(name, bid):
    import media_api
    return media_api.save_icon(PACK / f"{name}.png", bid)

# ---- (2) auto app logos
def _lnk_target(p):
    import subprocess
    r = subprocess.run(["powershell", "-NoProfile", "-Command", f"(New-Object -ComObject WScript.Shell).CreateShortcut('{p}').TargetPath"],
                       capture_output=True, text=True, timeout=15, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    return r.stdout.strip()

def find_exe(target):
    """App name or path (as typed on the button) -> an .exe or .lnk on disk, or None."""
    t = (target or "").strip().strip('"')
    if not t: return None
    if Path(t).exists(): return t
    name = t if t.lower().endswith((".exe", ".lnk")) else t + ".exe"
    w = shutil.which(name)
    if w: return w
    try:
        import winreg
        for hive in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
            try:
                with winreg.OpenKey(hive, rf"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\{name}") as k:
                    return winreg.QueryValue(k, None).strip('"')
            except OSError: pass
    except ImportError: return None
    stem = re.sub(r"\.(exe|lnk)$", "", t, flags=re.I).lower()
    for base in (os.environ.get("ProgramData", ""), os.environ.get("APPDATA", "")):          # Start menu shortcuts: exact name first, then "contains"
        hits = list((Path(base) / "Microsoft/Windows/Start Menu/Programs").rglob("*.lnk")) if base else []
        for p in sorted(hits, key=lambda p: (p.stem.lower() != stem, len(p.stem))):
            if stem in p.stem.lower(): return str(p)
    return None

def _icon_of(path, size=256):
    """The largest icon Windows has for an .exe/.lnk, as a PIL RGBA image (None if it cannot be read)."""
    import ctypes
    from ctypes import wintypes as wt
    from PIL import Image
    if path.lower().endswith(".lnk"):
        path = _lnk_target(path) or path
    u, g = ctypes.windll.user32, ctypes.windll.gdi32
    hi, ids = (wt.HICON * 1)(), (wt.UINT * 1)()
    if u.PrivateExtractIconsW(path, 0, size, size, hi, ids, 1, 0) < 1 or not hi[0]: return None
    class ICONINFO(ctypes.Structure): _fields_ = [("f", wt.BOOL), ("x", wt.DWORD), ("y", wt.DWORD), ("m", wt.HBITMAP), ("c", wt.HBITMAP)]
    class BIH(ctypes.Structure): _fields_ = [("s", wt.DWORD), ("w", wt.LONG), ("h", wt.LONG), ("p", wt.WORD), ("b", wt.WORD), ("co", wt.DWORD), ("si", wt.DWORD), ("a", wt.LONG), ("b2", wt.LONG), ("u", wt.DWORD), ("i", wt.DWORD)]
    class BMP(ctypes.Structure): _fields_ = [("t", wt.LONG), ("w", wt.LONG), ("h", wt.LONG), ("wb", wt.LONG), ("p", wt.WORD), ("b", wt.WORD), ("bits", ctypes.c_void_p)]
    ii = ICONINFO(); u.GetIconInfo(hi[0], ctypes.byref(ii))
    bm = BMP(); g.GetObjectW(ii.c, ctypes.sizeof(bm), ctypes.byref(bm)); w, h = bm.w, bm.h
    hdr = BIH(ctypes.sizeof(BIH), w, -h, 1, 32, 0)
    buf = ctypes.create_string_buffer(w * h * 4); dc = u.GetDC(0)
    g.GetDIBits(dc, ii.c, 0, h, buf, ctypes.byref(hdr), 0)
    im = Image.frombuffer("RGBA", (w, h), buf.raw, "raw", "BGRA", 0, 1).copy()
    if im.getchannel("A").getextrema()[1] == 0:                          # old icons keep their shape in the mask bitmap instead of an alpha channel
        mb = ctypes.create_string_buffer(w * h * 4); g.GetDIBits(dc, ii.m, 0, h, mb, ctypes.byref(hdr), 0)
        mask = Image.frombuffer("RGBA", (w, h), mb.raw, "raw", "BGRA", 0, 1).convert("L").point(lambda v: 0 if v > 127 else 255)
        im.putalpha(mask)
    u.ReleaseDC(0, dc); g.DeleteObject(ii.c); g.DeleteObject(ii.m); u.DestroyIcon(hi[0])
    return im

def _favicon(url):
    import urllib.request
    host = re.sub(r"^\w+://", "", url).split("/")[0]
    data = urllib.request.urlopen(urllib.request.Request(f"https://www.google.com/s2/favicons?domain={host}&sz=128", headers={"User-Agent": "PhoneDeck/1.0"}), timeout=8).read()
    from PIL import Image; import io
    return Image.open(io.BytesIO(data)).convert("RGBA")

def auto(b):
    """Give button b its app's own logo. Returns (url, message); url is None when nothing was found."""
    import media_api
    a, t = b.get("action", {}), b.get("action", {}).get("target", "")
    im = None
    try:
        if a.get("type") == "url": im = _favicon(t)
        elif a.get("type") in ("launch", "open"):
            exe = find_exe(t)
            if not exe: return None, f"Could not find \"{t}\" on this PC (type its full path to the .exe)."
            im = _icon_of(exe)
        else: return None, "Auto logo works for launch and website buttons."
    except Exception as e: return None, f"Could not read the logo ({type(e).__name__}: {e})."
    if im is None: return None, "That app has no icon to use."
    if im.width < 200: im = im.resize((256, 256), __import__("PIL.Image", fromlist=["x"]).LANCZOS)
    fd, tmp = tempfile.mkstemp(suffix=".png"); os.close(fd)
    try:
        im.save(tmp); media_api.clear_icon(b.get("img")); return media_api.save_icon(tmp, b["id"]), "ok"
    finally: os.unlink(tmp)

def auto_all(cfg, only_missing=True):
    """Auto logo for every button that has none (or all). Mutates cfg; returns (done, skipped_messages)."""
    done, notes = 0, []
    for b in cfg.get("buttons", []):
        if only_missing and b.get("img"): continue
        if b.get("action", {}).get("type") not in ("launch", "open", "url") or not b.get("action", {}).get("target"): continue
        url, msg = auto(b)
        if url: b["img"] = url; done += 1
        else: notes.append(f"{b.get('label')}: {msg}")
    return done, notes
