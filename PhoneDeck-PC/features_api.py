"""Drag-and-drop features. Install a dropped file (plugin .py, page .html, package .zip, phone .apk, or a core-file update),
keep a registry (features.json) so features can be switched on/off or removed. Shared by the server and PhoneDeck Studio."""
import ast, json, os, re, shutil, sys, time, zipfile
from pathlib import Path
from paths import ROOT
import sync_api

REG = ROOT / "features.json"
BUILTIN = [{"id": "music", "label": "Music & lyrics", "icon": "🎵", "path": "/music"},
           {"id": "files", "label": "Phone files", "icon": "🗂️", "path": "/files"},
           {"id": "tv", "label": "TV remote", "icon": "📺", "path": "/tv"},
           {"id": "idle", "label": "Idle screen", "icon": "🌙", "path": "/idle"},
           {"id": "audio", "label": "Phone speaker audio", "icon": "🔊", "path": ""}]
CORE = set(sync_api.ASSETS)
SAFE_DIRS = ("pages", "plugins", "ext")

def installed():
    try: return json.loads(REG.read_text(encoding="utf-8"))
    except Exception: return []

def listing():
    on = sync_api.read().get("features", {})
    return {"features": [{**b, "builtin": True, "on": on.get(b["id"], True) is not False} for b in BUILTIN] +
                        [{**i, "builtin": False, "on": on.get(i["id"], True) is not False} for i in installed()]}

def set_enabled(fid, on): sync_api.update({"features": {fid: bool(on)}})

def _slug(s): return re.sub(r"[^a-z0-9_-]+", "-", s.lower()).strip("-") or "feature"

def _backup(p):
    if p.exists():
        bk = ROOT / "backup"; bk.mkdir(exist_ok=True)
        shutil.copy(p, bk / f"{p.name}.{int(time.time())}")

def _write(rel, data):
    dest = ROOT / rel; dest.parent.mkdir(parents=True, exist_ok=True); _backup(dest)
    dest.write_bytes(data if isinstance(data, bytes) else data.encode("utf-8"))

def _register(item):
    reg = [i for i in installed() if i["id"] != item["id"]] + [item]
    REG.write_text(json.dumps(reg, indent=1, ensure_ascii=False), encoding="utf-8")

def _cfg():
    try: return json.loads((ROOT / "buttons.json").read_text(encoding="utf-8"))
    except Exception: return {"columns": 4, "buttons": []}

def _save_cfg(c):
    p = ROOT / "buttons.json"; _backup(p)
    p.write_text(json.dumps(c, indent=2, ensure_ascii=False), encoding="utf-8")

def _button(b):
    c = _cfg(); c["buttons"] = [x for x in c["buttons"] if x.get("id") != b["id"]] + [b]; _save_cfg(c)

def _meta(src):
    out = {"has_run": False}
    try:
        for n in ast.parse(src).body:   # read constants WITHOUT running the file
            if isinstance(n, ast.Assign) and len(n.targets) == 1 and isinstance(n.targets[0], ast.Name) \
               and n.targets[0].id in ("LABEL", "ICON", "COLOR", "PAGE", "ARGS"):
                out[n.targets[0].id] = ast.literal_eval(n.value)
            if isinstance(n, ast.FunctionDef) and n.name == "run": out["has_run"] = True
    except Exception:
        pass
    return out

def _plugin(p):
    src = p.read_text(encoding="utf-8", errors="replace"); m = _meta(src)
    if not m["has_run"]: return f"{p.name}: a plugin needs a  run(args)  function."
    name = _slug(p.stem); fid = "plugin:" + name
    label, page = m.get("LABEL") or name.replace("-", " ").title(), m.get("PAGE", "Plugins")
    _write(f"plugins/{name}.py", src)
    _register({"id": fid, "kind": "plugin", "label": label, "icon": m.get("ICON", "🧩"), "path": "", "files": [f"plugins/{name}.py"]})
    act = {"type": "plugin", "name": name}
    if m.get("ARGS"): act["args"] = m["ARGS"]
    _button({"id": "plugin-" + name, "page": page, "label": label, "icon": m.get("ICON", "🧩"), "color": m.get("COLOR", "#6366f1"), "feature": fid, "action": act})
    return f"Plugin “{label}” installed - a button was added to the “{page}” page."

def _prep_html(html):
    low = html.lower()
    inj = ""
    if 'name="viewport"' not in low and "name='viewport'" not in low:
        inj += '<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">'
    if "/theme.js" not in low: inj += '<script src="/theme.js"></script>'
    if not inj: return html
    return re.sub(r"</head>", inj + "</head>", html, count=1, flags=re.I) if "</head>" in low else inj + html

def _page(p):
    html = p.read_text(encoding="utf-8", errors="replace")
    name = _slug(p.stem); fid = "page:" + name
    g = lambda k: (re.search(r'<meta\s+name=["\']pd:%s["\']\s+content=["\']([^"\']*)' % k, html) or [None, None])[1]
    t = re.search(r"<title>(.*?)</title>", html, re.S | re.I)
    label, icon = g("label") or (t.group(1).strip() if t else name.title()), g("icon") or "🧩"
    _write(f"pages/{name}.html", _prep_html(html))
    _register({"id": fid, "kind": "page", "label": label, "icon": icon, "path": f"/x/{name}", "files": [f"pages/{name}.html"]})
    _button({"id": "page-" + name, "page": g("deck_page") or "Apps", "label": label, "icon": icon, "color": g("color") or "#0ea5e9",
             "feature": fid, "action": {"type": "open", "target": f"/x/{name}"}})
    return f"Page “{label}” installed - a button was added to the deck."

def _zip(p):
    with zipfile.ZipFile(p) as z:
        mf = next((n for n in z.namelist() if n.endswith("feature.json")), None)
        if not mf and any(n.endswith("tray.py") for n in z.namelist()): return _app_update(z)
        if not mf: return f"{p.name}: a feature package needs a feature.json."
        man, base = json.loads(z.read(mf)), mf[:-len("feature.json")]
        name = _slug(man.get("name") or p.stem); fid = "pkg:" + name; files = []
        for key, folder, ext in (("page", "pages", ".html"), ("plugin", "plugins", ".py"), ("api", "ext", ".py")):
            if man.get(key):
                data = z.read(base + man[key])
                if key == "page": data = _prep_html(data.decode("utf-8", "replace"))
                _write(f"{folder}/{name}{ext}", data); files.append(f"{folder}/{name}{ext}")
        for a in man.get("assets", []):   # images etc. next to the page, served as /x/<file>
            fn = os.path.basename(a); _write(f"pages/{fn}", z.read(base + a)); files.append(f"pages/{fn}")
    label, icon = man.get("label") or name.title(), man.get("icon", "🧩")
    _register({"id": fid, "kind": "package", "label": label, "icon": icon, "path": f"/x/{name}" if man.get("page") else "", "files": files})
    if man.get("page") or man.get("plugin"):
        act = {"type": "open", "target": f"/x/{name}"} if man.get("page") else {"type": "plugin", "name": name}
        _button({"id": "pkg-" + name, "page": man.get("deck_page", "Apps"), "label": label, "icon": icon,
                 "color": man.get("color", "#0ea5e9"), "feature": fid, "action": act})
    return f"Feature “{label}” installed ({len(files)} file(s)) - it is on the deck now."

KEEP = {"buttons.json", "settings.json", "widgets.json", "features.json", "icons", "wallpapers", "cache", "tv", "backup", "plugins", "dist", "build", "phonedeck.log", ".git", "__pycache__"}
NOTE = " Restart PhoneDeck to apply the Python changes (Studio offers a Restart button)." + (
    "\nThis is the .exe build, which cannot load updated .py files: close PhoneDeck and run install.bat once to switch to the restart-only version." if getattr(sys, "frozen", False) else "")

def _core_py(p):
    _write(p.name, p.read_bytes()); return f"Updated {p.name}." + NOTE

def _app_update(z):
    """A whole PhoneDeck-PC.zip dropped on Studio: overwrite the program files, never your own data."""
    names = [n for n in z.namelist() if not n.endswith("/")]; base = next(n for n in names if n.endswith("tray.py"))[:-len("tray.py")]
    n = py = 0
    for name in names:
        rel = name[len(base):] if name.startswith(base) else None
        if not rel or ".." in rel or rel.split("/")[0] in KEEP or rel.endswith((".bak", ".pyc", ".exe", ".apk")) or rel.startswith("."): continue
        if (ROOT / rel).is_file() and (ROOT / rel).read_bytes() == z.read(name): continue
        _write(rel, z.read(name)); n += 1; py += rel.endswith(".py")
    return f"PhoneDeck updated: {n} file(s) changed, your layout, settings and pictures untouched." + (NOTE if py else " The phone reloads by itself.")

def _core(p):
    _write(p.name, p.read_bytes()); return f"Updated {p.name}. The phone reloads by itself (old version saved in /backup)."

def _layout(p):
    c = json.loads(p.read_text(encoding="utf-8"))
    if not isinstance(c.get("buttons"), list): return f"{p.name}: no buttons list found."
    _save_cfg(c); return f"Deck layout replaced ({len(c['buttons'])} buttons)."

def _apk(p):
    import files_api as F
    dest = ROOT / "PhoneDeck-Phone.apk"; _backup(dest); shutil.copy(p, dest)
    if "\tdevice" not in F.adb("devices"): return "Phone app saved - it installs when the phone is plugged in."
    out = F.adb("install", "-r", "-d", str(dest), timeout=600)
    if "Success" not in out: return "Phone app saved, but installing failed: " + out.strip()[:160]
    F.adb("shell", "am", "start", "-n", "com.phonedeck.app/.DeckActivity", "--es", "url", f"http://localhost:{os.environ.get('PHONEDECK_PORT', '38765')}")
    return "Phone app updated on the phone and reopened."

def install(path):
    p = Path(path); ext = p.suffix.lower()
    try:
        if ext == ".zip": return _zip(p)
        if ext == ".apk": return _apk(p)
        if ext == ".py": return _core_py(p) if (ROOT / p.name).is_file() else _plugin(p)
        if p.name in CORE: return _core(p)
        if ext == ".html": return _page(p)
        if p.name == "buttons.json": return _layout(p)
        return f"{p.name}: not a feature file (use .py, .html, .zip or .apk)."
    except Exception as e:
        return f"{p.name}: failed ({e})"

def remove(fid):
    item = next((i for i in installed() if i["id"] == fid), None)
    if not item: return "That feature is built in. Turn it off instead."
    for rel in item.get("files", []):
        if rel.split("/")[0] in SAFE_DIRS and ".." not in rel:
            try: (ROOT / rel).unlink()
            except OSError: pass
    c = _cfg(); c["buttons"] = [b for b in c["buttons"] if b.get("feature") != fid]; _save_cfg(c)
    REG.write_text(json.dumps([i for i in installed() if i["id"] != fid], indent=1, ensure_ascii=False), encoding="utf-8")
    return f"Removed “{item['label']}”."
