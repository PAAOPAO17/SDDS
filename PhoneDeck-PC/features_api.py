"""Drag-and-drop features. Install a dropped file (plugin .py, page .html, package .zip, phone .apk, or a core-file update),
keep a registry (features.json) so features can be switched on/off or removed. Shared by the server and PhoneDeck Studio."""
import ast, json, os, re, shutil, sys, time, zipfile
from pathlib import Path
from paths import ROOT, DATA, PHONE, INSTALL, where
import sync_api

REG = DATA / "features.json"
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
        bk = DATA / "backup"; bk.mkdir(exist_ok=True)
        shutil.copy(p, bk / f"{p.name}.{int(time.time())}")

def _dest(rel):
    """Where an updated program file goes: next to the sources, or (packaged .exe) into "code", which the .exe loads in place of its built-in copy."""
    return where("code/" + rel if getattr(sys, "frozen", False) and rel.endswith(".py") and "/" not in rel else rel)

def _write(rel, data):
    dest = _dest(rel); dest.parent.mkdir(parents=True, exist_ok=True); _backup(dest)
    dest.write_bytes(data if isinstance(data, bytes) else data.encode("utf-8"))

def _register(item):
    reg = [i for i in installed() if i["id"] != item["id"]] + [item]
    REG.write_text(json.dumps(reg, indent=1, ensure_ascii=False), encoding="utf-8")

def _cfg():
    try: return json.loads((DATA / "buttons.json").read_text(encoding="utf-8"))
    except Exception: return {"columns": 4, "buttons": []}

def _save_cfg(c):
    p = DATA / "buttons.json"; _backup(p)
    p.write_text(json.dumps(c, indent=2, ensure_ascii=False), encoding="utf-8")

def _logo(bid, icon, data=None):
    """The button's picture. `data` = a logo image shipped with the feature; otherwise the emoji icon is drawn into a transparent PNG (Windows emoji font).
    Goes through media_api.save_icon (plain background removed, trimmed, 256 px) like any picture dropped on a button. None = keep the emoji as text."""
    import tempfile, media_api
    tmp = None
    try:
        if data is None:
            from PIL import Image, ImageDraw, ImageFont
            if not icon or icon == "🧩" or not any(ord(ch) > 0x2000 for ch in icon): return None
            f = next((ImageFont.truetype(n, 160) for n in ("seguiemj.ttf", "Apple Color Emoji.ttc", "NotoColorEmoji.ttf") if _has_font(n)), None)
            if not f: return None
            im = Image.new("RGBA", (256, 256), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
            d.text((128, 128), icon, font=f, embedded_color=True, anchor="mm")
            if not im.getbbox(): return None
            data = _png(im)
        fd, tmp = tempfile.mkstemp(suffix=".png"); os.close(fd); Path(tmp).write_bytes(data)
        return media_api.save_icon(tmp, bid)
    except Exception: return None      # a missing logo must never fail an install
    finally:
        if tmp:
            try: os.unlink(tmp)
            except OSError: pass

def _has_font(n):
    from PIL import ImageFont
    try: ImageFont.truetype(n, 20); return True
    except Exception: return False

def _png(im):
    import io; b = io.BytesIO(); im.save(b, "PNG"); return b.getvalue()

def _button(b, keep=False):
    old = next((x for x in _cfg()["buttons"] if x.get("id") == b["id"]), None)
    if keep and old:              # updating: the button stays exactly as you arranged it ...
        if b.get("lock") and "lock" not in old:     # ... except the fingerprint lock, added once to buttons installed before it existed
            done = DATA / "cache" / "lockfix.json"
            try: ids = json.loads(done.read_text(encoding="utf-8"))
            except Exception: ids = []
            if b["id"] not in ids:
                c = _cfg()
                for x in c["buttons"]:
                    if x.get("id") == b["id"]: x["lock"] = True
                _save_cfg(c); done.parent.mkdir(exist_ok=True); done.write_text(json.dumps(ids + [b["id"]]), encoding="utf-8")
        return
    if "img" not in b:
        img = _logo(b["id"], b.get("icon"), b.pop("_logo", None))
        if img: b["img"] = img
    b.pop("_logo", None)
    if old and old.get("img") and old["img"] != b.get("img"):    # re-installing: the old logo file is replaced, not left behind
        import media_api; media_api.clear_icon(old["img"])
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

def _zip(p, quiet=False):
    with zipfile.ZipFile(p) as z:
        mf = next((n for n in z.namelist() if n.endswith("feature.json")), None)
        if not mf and any(n.endswith("tray.py") for n in z.namelist()): return _app_update(z)
        if not mf and any(n.startswith("phone-app/") for n in z.namelist()): return _phone_update(z)
        if not mf: return f"{p.name}: a feature package needs a feature.json."
        man, base = json.loads(z.read(mf)), mf[:-len("feature.json")]
        name = _slug(man.get("name") or p.stem); fid = "pkg:" + name; files = []
        for key, folder, ext in (("page", "pages", ".html"), ("plugin", "plugins", ".py"), ("api", "ext", ".py")):
            if man.get(key):
                data = z.read(base + man[key])
                if key == "page": data = _prep_html(data.decode("utf-8", "replace"))
                _write(f"{folder}/{name}{ext}", data); files.append(f"{folder}/{name}{ext}")
        logo = z.read(base + man["logo"]) if man.get("logo") and (base + man["logo"]) in z.namelist() else None
        for a in man.get("assets", []):   # images etc. next to the page, served as /x/<file>
            fn = os.path.basename(a); _write(f"pages/{fn}", z.read(base + a)); files.append(f"pages/{fn}")
    label, icon = man.get("label") or name.title(), man.get("icon", "🧩")
    _register({"id": fid, "kind": "package", "label": label, "icon": icon, "path": f"/x/{name}" if man.get("page") else "", "files": files})
    c, tgt = _cfg(), None
    if man.get("replaces"): tgt = next((x for x in c["buttons"] if x.get("id") == man["replaces"]), None)
    if tgt:      # the deck already has this button (e.g. the built-in Lock PC): lock that one instead of adding a twin
        c["buttons"] = [x for x in c["buttons"] if x.get("id") != "pkg-" + name]
        if man.get("lock"): tgt.setdefault("lock", True)
        if man.get("plugin"): tgt["action"] = {"type": "plugin", "name": name}       # the built-in button now runs this feature
        _save_cfg(c); return f"“{tgt.get('label', label)}” is already on the deck: it now asks for fingerprint / face."
    if man.get("page") or man.get("plugin"):
        act = {"type": "open", "target": f"/x/{name}"} if man.get("page") else {"type": "plugin", "name": name}
        _button({"id": "pkg-" + name, "page": man.get("deck_page", "Apps"), "label": label, "icon": icon,
                 "color": man.get("color", "#0ea5e9"), "feature": fid, "action": act, "_logo": logo, **({"lock": True} if man.get("lock") else {})}, keep=quiet)
    return f"Feature “{label}” installed ({len(files)} file(s)) - it is on the deck now."

def _phone_update(z):
    """A zip with phone-app/... files = source of the phone app: kept in the PhoneDeck folder (phone-app/) and pushed to the repo with everything else."""
    try: import git_sync
    except ImportError: return "The phone app source cannot be changed in this version of DECK."
    n = 0
    for name in z.namelist():
        if name.startswith("phone-app/") and not name.endswith("/") and ".." not in name:
            dst = ROOT / name; data = z.read(name)
            if not dst.exists() or dst.read_bytes() != data: dst.parent.mkdir(parents=True, exist_ok=True); dst.write_bytes(data); n += 1
    if not n: return "Phone app files were already up to date."
    return f"Phone app: {n} file(s) saved. " + git_sync.sync("Phone app update") + " When the build finishes, install the new APK on the phone."

KEEP = {"layouts", "logos.json", "buttons.json", "settings.json", "widgets.json", "features.json", "icons", "wallpapers", "cache", "tv", "backup", "locked", "plugins", "dist", "build", "phonedeck.log", ".git", "__pycache__"}
NOTE = " Restart PhoneDeck to apply the Python changes (DECK does it for you)."

def _core_py(p):
    _write(p.name, p.read_bytes()); return f"Updated {p.name}." + NOTE

OBSOLETE = ("START PhoneDeck.bat", "PhoneDeck Studio.bat", "Diagnose PhoneDeck.bat", "Run as administrator.bat", "Run as normal user.bat", "install.bat", "build_exe.bat", "PhoneDeck.lnk")

def _app_update(z):
    """A whole PhoneDeck-PC.zip dropped on Studio: overwrite the program files, never your own data."""
    names = [n for n in z.namelist() if not n.endswith("/")]; base = next(n for n in names if n.endswith("tray.py"))[:-len("tray.py")]
    n = py = nf = 0
    par = base.rstrip("/").rpartition("/")[0]; par = par + "/" if par else ""     # PhoneDeck-Setup.zip: app/ for the program, features/ next to it
    for name in names:
        rel = name[len(base):] if name.startswith(base) else None
        fz = rel[len("features/"):] if rel and rel.startswith("features/") else name[len(par) + len("features/"):] if base != par and name.startswith(par + "features/") else None
        if fz and fz.endswith(".zip"):      # features packed inside: installed (or updated) too, buttons left as you arranged them
            import tempfile
            fd, tmp = tempfile.mkstemp(suffix=".zip"); os.close(fd)
            try:
                Path(tmp).write_bytes(z.read(name)); r = _zip(Path(tmp), quiet=True); nf += r.startswith("Feature")
            except Exception: pass
            finally: os.unlink(tmp)
            continue
        if not rel or ".." in rel or rel.split("/")[0] in KEEP or rel.endswith((".bak", ".pyc", ".exe", ".apk")) or rel.startswith("."): continue
        if _dest(rel).is_file() and _dest(rel).read_bytes() == z.read(name): continue
        _write(rel, z.read(name)); n += 1; py += rel.endswith(".py")
    if base + "PhoneDeck.bat" in names:      # the many launcher files were merged into PhoneDeck.bat: remove the old ones
        for old in OBSOLETE:
            try: (ROOT / old).unlink(); n += 1
            except OSError: pass
    return f"PhoneDeck updated: {n} file(s) changed" + (f", {nf} feature(s) installed or updated" if nf else "") + ", your layout, settings and pictures untouched." + (NOTE if py else " The phone reloads by itself.")

def _restore(p):
    import backup_api; n, before = backup_api.restore(p)
    return f"Backup restored ({n} files); your previous data was saved as {before.name}. Restart PhoneDeck to apply the Python changes (DECK does it for you)."

def _core(p):
    _write(p.name, p.read_bytes()); return f"Updated {p.name}." + (NOTE if p.suffix == ".py" else " The phone reloads by itself (old version saved in /backup).")

def _layout(p):
    c = json.loads(p.read_text(encoding="utf-8"))
    if not isinstance(c.get("buttons"), list): return f"{p.name}: no buttons list found."
    _save_cfg(c); return f"Deck layout replaced ({len(c['buttons'])} buttons)."

def _apk(p):
    import files_api as F
    dest = PHONE / "PhoneDeck-Phone.apk"; _backup(dest); shutil.copy(p, dest)
    if "\tdevice" not in F.adb("devices"): return "Phone app saved - it installs when the phone is plugged in."
    out = F.adb("install", "-r", "-d", str(dest), timeout=600)
    if "Success" not in out: return "Phone app saved, but installing failed: " + out.strip()[:160]
    F.adb("shell", "am", "start", "-n", "com.phonedeck.app/.DeckActivity", "--es", "url", f"http://localhost:{os.environ.get('PHONEDECK_PORT', '38765')}")
    return "Phone app updated on the phone and reopened."

def install(path):
    p = Path(path); ext = p.suffix.lower()
    try:
        if ext == ".zip":
            import backup_api
            return _restore(p) if backup_api.is_backup(p) else _zip(p)
        if ext == ".apk": return _apk(p)
        if ext == ".py": return _core_py(p) if (ROOT / p.name).is_file() else _plugin(p)
        if p.name in CORE: return _core(p)
        if ext == ".html": return _page(p)
        if p.name == "buttons.json": return _layout(p)
        return f"{p.name}: not a feature file (use .py, .html, .zip or .apk)."
    except Exception as e:
        return f"{p.name}: failed ({e})"

def install_all(folder):
    """First run on a new PC: install every feature zip found in the features folder."""
    done = []
    for z in sorted(Path(folder).glob("*.zip")):
        try: done.append(_zip(z))
        except Exception as e: done.append(f"{z.name}: failed ({e})")
    return done

def remove(fid):
    item = next((i for i in installed() if i["id"] == fid), None)
    if not item: return "That feature is built in. Turn it off instead."
    for rel in item.get("files", []):
        if rel.split("/")[0] in SAFE_DIRS and ".." not in rel:
            try: where(rel).unlink()
            except OSError: pass
    import media_api
    for b in _cfg()["buttons"]:
        if b.get("feature") == fid: media_api.clear_icon(b.get("img"))     # the logo goes with the button
    c = _cfg(); c["buttons"] = [b for b in c["buttons"] if b.get("feature") != fid]; _save_cfg(c)
    REG.write_text(json.dumps([i for i in installed() if i["id"] != fid], indent=1, ensure_ascii=False), encoding="utf-8")
    return f"Removed “{item['label']}”."
