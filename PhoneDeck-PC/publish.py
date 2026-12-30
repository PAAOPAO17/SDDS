"""Send a new version of DECK to everyone who installed it (only on the PC where DECK is made).
build() puts together the program folder that people get, from this folder: no settings, keys, wallpapers, backups or logs, no GitHub push, and none of this PC's own programs on the deck.
publish() packs it as PC-Setup/updates/DECK-<version>.zip in the repository, with version.json that every DECK looks at."""
import ast, getpass, hashlib, json, os, re, shutil, subprocess, tempfile, time, zipfile
from pathlib import Path
from paths import ROOT

OWNER = {"git_sync", "git_tab", "publish", "selftest"}      # never leave this PC as part of DECK
START = ("tray", "studio", "server", "phone_setup", "apply_update", "updates_tab", "make_icon")
WEB = ("palettes.json", "index.html", "idle.html", "files.html", "music.html", "tv.html", "edit.html", "theme.js", "icon.ico", "version.json")
EXTRA = ("deck-watch.exe", "deckfast.dll")      # helper programs: taken along when they are here, not missed when they are not
FOLDERS = ("fonts", "logos", "youtube-music-upnext")
HELPERS = {"crashinfo.py", "perflog.py", "studiocheck.py", "studiomotion.py", "studioshot.py", "studiotime.py", "usbcheck.py"}      # for testing
DROP = {"chrome", "notepad", "pkg-voicemod", "pkg-rgbsync", "page-music-cinematic-fast"}      # buttons a new deck does not start with
NOFEAT = {"page:music-cinematic-fast"}
RUNTIME = 1      # raise this when DECK needs a new Python package: people then get asked to run the new DECK-Setup.exe
TEXT = (".py", ".html", ".js", ".json", ".txt", ".css")

def modules(src):
    """Every .py of the program that is used, found by following the imports, so a new file is never forgotten."""
    todo, seen = list(START) + [m for d in ("ext", "plugins") for p in (src / d).glob("*.py") if p.name not in HELPERS for m in _imports(p, src)], set()
    while todo:
        m = todo.pop()
        if m in seen or m in OWNER: continue
        seen.add(m); todo += _imports(src / (m + ".py"), src)
    return sorted(seen)

def _imports(p, src):
    out = set()
    for n in ast.walk(ast.parse(p.read_bytes(), p.name)):
        if isinstance(n, ast.Import): out |= {a.name.split(".")[0] for a in n.names}
        elif isinstance(n, ast.ImportFrom) and n.module and not n.level: out.add(n.module.split(".")[0])
        elif isinstance(n, ast.Call) and getattr(n.func, "id", "") == "__import__" and n.args and isinstance(n.args[0], ast.Constant): out.add(str(n.args[0].value))
    return {m for m in out if (src / (m + ".py")).is_file()}

def _mine():
    """What would give away whose PC this is: the user name, the home folder and the address used for Git."""
    w = {getpass.getuser(), Path.home().name}
    try: w.add(subprocess.run(["git", "config", "--global", "user.email"], capture_output=True, text=True, timeout=20, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout.strip())
    except Exception: pass
    w |= {x.split("@")[0] for x in w}
    return [re.escape(x) for x in w if len(x) > 3 and x.lower() not in {"root", "user", "users", "admin", "administrator", "owner", "home", "public", "paaopao17"}]

def personal(folder):
    bad = re.compile("|".join([r"C:\\+Users\\+(?!x\\|Public)[A-Za-z]\w*", r"[\w.]+@gmail\.com", r"192\.168\.(?!1\.50\b)\d+\.\d+", r"-----BEGIN [A-Z ]*PRIVATE"] + [rf"(?<![A-Za-z]){x}(?![A-Za-z])" for x in _mine()]), re.I)
    return [f"{p.relative_to(folder).as_posix()}: {m.group()[:60]}" for p in sorted(folder.rglob("*")) if p.suffix in TEXT for m in bad.finditer(p.read_text(encoding="utf-8", errors="replace"))]

def build(app, version, src=ROOT):
    """Fill the folder app with the program people get."""
    import git_sync as g
    names = g.private(); app = Path(app); src = Path(src); d = app / "defaults"; app.mkdir(parents=True)
    for m in modules(src): shutil.copy(src / (m + ".py"), app)
    for n in WEB:
        if n != "version.json": shutil.copy(src / n, app)
    for n in EXTRA:
        if (src / n).is_file(): shutil.copyfile(src / n, app / n)
    for n in FOLDERS: shutil.copytree(src / n, app / n)
    for n in ("ext", "pages", "plugins"): shutil.copytree(src / n, d / n, ignore=lambda _, f: [x for x in f if g.hidden(x, names) or x in HELPERS or x == "__pycache__" or x.endswith((".bak", ".part", ".tmp"))])
    (app / "version.json").write_text(json.dumps({"version": version, "runtime": RUNTIME}), encoding="utf-8")
    feats = [f for f in json.loads((src / "features.json").read_text(encoding="utf-8")) if f["id"] not in NOFEAT and not g.hidden(f, names)]; known = {f["id"] for f in feats}; keep = []
    for b in json.loads((src / "buttons.json").read_text(encoding="utf-8"))["buttons"]:
        a = b["action"]
        if g.hidden(b, names) or b["id"] in DROP or a["type"] in ("launch", "cmd") or re.search(r"[A-Za-z]:\\", json.dumps(a).replace("\\\\", "\\")) or (b.get("feature") and b["feature"] not in known): continue
        b = {k: b[k] for k in ("id", "page", "label", "icon", "color", "action", "feature", "lock", "img") if k in b}
        if not (b.get("img") or "").startswith("/icons/pkg") or not (src / b["img"][1:]).is_file(): b.pop("img", None)
        keep.append(b)
    (d / "icons").mkdir()
    for b in keep:
        if b.get("img"): shutil.copy(src / b["img"][1:], d / b["img"][1:])
    (app / "buttons.default.json").write_text(json.dumps({"columns": 4, "buttons": keep}, ensure_ascii=False, indent=1), encoding="utf-8")
    (d / "features.json").write_text(json.dumps(feats, ensure_ascii=False, indent=1), encoding="utf-8")
    for p in app.rglob("*.py"): compile(p.read_bytes(), p.name, "exec")      # a typing mistake stops here, not on other people's PCs
    hits = personal(app)
    if hits: raise RuntimeError("Not published, because something personal is in these files:\n" + "\n".join(hits[:8]))
    if any(g.hidden(p.relative_to(app).as_posix(), names) or p.suffix in TEXT and g.hidden(p.read_text(encoding="utf-8", errors="replace"), names) for p in app.rglob("*") if p.is_file()): raise RuntimeError("Not published: a private app would be in it.")
    left = [m for m in OWNER if (app / (m + ".py")).exists()]
    if left: raise RuntimeError("Not published: " + ", ".join(left) + " belongs to this PC only.")
    return app

def _sums(files): return {n: hashlib.md5(b).hexdigest() for n, b in files if not n.endswith(("version.json",))}

def _repo():
    import sync_api
    r = Path(sync_api.read().get("githubRepo") or "")
    if not str(r) or not (r / ".git").exists(): raise RuntimeError("Choose your repository folder above first.")
    return r

def _pull(repo):
    import git_sync as g
    c, o = g._git(repo, "pull", "--rebase", "--autostash")
    if c: g._git(repo, "rebase", "--abort"); raise RuntimeError("Couldn't get the newest state from GitHub: " + o[-200:])

def _latest(repo):
    try: return json.loads((repo / "PC-Setup" / "version.json").read_text(encoding="utf-8"))
    except Exception: return {}

def nextv(v):
    a, b, _ = (int(x) for x in v.split(".")); return f"{a}.{b + 1}.0"

def plan():
    """What people would get: {"version", "changes", "new"}. Nothing is written or sent."""
    import git_sync as g
    with g._lock:
        repo = _repo(); _pull(repo); last = _latest(repo); v = nextv(last.get("version", "1.0.0"))
        with tempfile.TemporaryDirectory() as t:
            app = build(Path(t) / "app", v); now = _sums((p.relative_to(app).as_posix(), p.read_bytes()) for p in app.rglob("*") if p.is_file()); feats = {f["id"]: f["label"] for f in json.loads((app / "defaults" / "features.json").read_text(encoding="utf-8"))}
        old, had = {}, {}
        z = repo / "PC-Setup" / last.get("file", "-")
        if z.is_file():
            with zipfile.ZipFile(z) as f: old = _sums((n[4:], f.read(n)) for n in f.namelist()); had = {x["id"] for x in json.loads(f.read("app/defaults/features.json"))}
    return {"version": v, "changes": sorted(n.removeprefix("defaults/") for n in now.keys() | old.keys() if now.get(n) != old.get(n)), "new": [l for i, l in feats.items() if i not in had] if had else []}

def _source(repo):
    """The program's own source files go to PhoneDeck-PC/ in the repository too (GitHub auto only sends pages, features and buttons)."""
    d = repo / "PhoneDeck-PC"
    for n in [m + ".py" for m in set(modules(ROOT)) | OWNER if (ROOT / (m + ".py")).is_file()] + [w for w in WEB + EXTRA if (ROOT / w).is_file()]:
        if not (d / n).is_file() or (d / n).read_bytes() != (ROOT / n).read_bytes(): shutil.copy2(ROOT / n, d / n)
    for f in FOLDERS: shutil.copytree(ROOT / f, d / f, dirs_exist_ok=True)

def pack(app, folder, version, notes):
    """Write updates/DECK-<version>.zip and version.json into folder (PC-Setup)."""
    up = Path(folder) / "updates"; up.mkdir(parents=True, exist_ok=True); z = up / f"DECK-{version}.zip"
    with zipfile.ZipFile(z, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as f:
        for p in sorted(Path(app).rglob("*")):
            if p.is_file() and "__pycache__" not in p.parts: f.write(p, "app/" + p.relative_to(app).as_posix())
    b = z.read_bytes(); last = _latest(Path(folder).parent); notes = [n.strip().lstrip("•-* ").strip()[:200] for n in notes if n.strip()]
    hist = [{"version": version, "date": time.strftime("%Y-%m-%d"), "notes": notes}] + [h for h in last.get("history", []) if h["version"] != version]
    (Path(folder) / "version.json").write_text(json.dumps({"version": version, "file": "updates/" + z.name, "size": len(b), "sha256": hashlib.sha256(b).hexdigest(), "runtime": RUNTIME, "history": hist[:20]}, indent=1, ensure_ascii=False), encoding="utf-8")
    for p in sorted(up.glob("DECK-*.zip"), key=lambda p: tuple(int(x) for x in p.stem[5:].split(".")))[:-2]: p.unlink()      # the one before stays, for a PC that asked just before this one came out

def publish(version, notes):
    """Build, commit and push. Returns a line that says how it went."""
    import git_sync as g
    if not re.fullmatch(r"\d+\.\d+\.\d+", version): raise RuntimeError("The version has to look like 1.2.0.")
    with g._lock:
        repo = _repo(); _pull(repo); last = _latest(repo).get("version", "1.0.0")
        if tuple(map(int, version.split("."))) <= tuple(map(int, last.split("."))): raise RuntimeError(f"Version {last} is already published. Use a higher number.")
        vf = ROOT / "version.json"; before = vf.read_bytes() if vf.exists() else None
        with tempfile.TemporaryDirectory() as t:
            app = build(Path(t) / "app", version); vf.write_text(json.dumps({"version": version, "runtime": RUNTIME}), encoding="utf-8")
            try:
                _source(repo); pack(app, repo / "PC-Setup", version, notes)
                for n in range(6):      # GitHub auto runs in the background program and can be using Git at this very moment
                    g._git(repo, "add", "-A"); c, o = g._git(repo, "commit", "-m", f"DECK {version}")
                    if not c or not g._git(repo, "status", "--porcelain")[1].strip(): break
                    time.sleep(3)
                else: raise RuntimeError("Commit failed: " + o[-200:])
            except Exception:
                if before is None: vf.unlink(missing_ok=True)
                else: vf.write_bytes(before)
                raise
        c, o = g._git(repo, "push", "-u", "origin", "HEAD")
        if c: return f"DECK {version} is ready but could not be sent: {o[-160:]}\nIt goes out with the next push (press Push now when the internet is back)."
        return f"DECK {version} is published. Everyone sees it on their Updates page within a few minutes."
