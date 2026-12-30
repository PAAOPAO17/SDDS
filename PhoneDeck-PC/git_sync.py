"""Keeps your GitHub repo up to date: after you add or change features or DECK itself is updated, mirror the files into your local clone, commit and push.
Only feature/layout files and the files DECK's own program is made of are ever copied: pairing keys, caches and settings never leave this PC."""
import hashlib, os, re, shutil, subprocess, threading, time
from pathlib import Path
from paths import ROOT, where
import features_api, sync_api

NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)
FILES = ("index.html", "files.html", "music.html", "idle.html", "tv.html", "edit.html", "theme.js", "palettes.json", "buttons.json", "features.json")
DIRS = ("pages", "plugins", "ext", "icons")
START, END = "<!-- FEATURES:START -->", "<!-- FEATURES:END -->"
_lock = threading.Lock()

def guess():
    for p in (ROOT, ROOT.parent):
        if (p / ".git").exists(): return str(p)
    return ""

def _git(repo, *a):
    r = subprocess.run(["git", "-C", str(repo), *a], capture_output=True, text=True, timeout=180, creationflags=NOWIN,
                       env={**os.environ, "GIT_TERMINAL_PROMPT": "0"})
    return r.returncode, (r.stdout + r.stderr).strip()

_prog = {"at": None, "files": []}
def _program():
    """The files the program itself is made of (publish.py finds them by following its imports). Worked out again only when a .py was added, removed or changed."""
    at = sorted((p.name, p.stat().st_mtime_ns) for d in (ROOT, ROOT / "ext", ROOT / "plugins") if d.is_dir() for p in d.glob("*.py"))
    if at != _prog["at"]:
        try:
            import publish
            out = [m + ".py" for m in set(publish.modules(ROOT)) | publish.OWNER] + list(publish.WEB) + list(getattr(publish, "EXTRA", ()))
            out += [p.relative_to(ROOT).as_posix() for f in publish.FOLDERS if (ROOT / f).is_dir() for p in (ROOT / f).rglob("*") if p.is_file() and "__pycache__" not in p.parts]
            _prog.update(at=at, files=[f for f in out if (ROOT / f).is_file()])
        except Exception: pass      # a .py that is being written right now: the list from before is used
    return _prog["files"]

def _paths():
    out = [f for f in FILES if where(f).is_file()]
    if where("index.html") == ROOT / "index.html": out = list(dict.fromkeys(out + _program()))
    for d in DIRS:
        if where(d).is_dir():
            out += [d + "/" + p.relative_to(where(d)).as_posix() for p in where(d).rglob("*") if p.is_file() and "__pycache__" not in p.parts]
    return sorted(out)

def _phone_files():
    """Source of the phone app kept inside the PhoneDeck folder (phone-app/): it is pushed to the repo too, so one folder updates everything.
    Walked with pruning: an Android Studio project here has huge build / .gradle / .idea folders that must never be scanned."""
    base, out = ROOT / "phone-app", []
    for d, dirs, files in os.walk(base):
        dirs[:] = [x for x in dirs if x not in {"build", ".gradle", ".idea", "__pycache__", ".git", "captures", ".cxx"}]
        out += [Path(d) / f for f in files if f.endswith((".java", ".kt", ".xml", ".gradle", ".properties", ".pro", ".png", ".webp", ".txt", ".md", ".json"))]
    return out

def phone_dest(repo):
    hit = next(repo.rglob("DeckActivity.java"), None)       # wherever the repo keeps the app (PhoneDeck-Phone/, phone-app/ ...)
    return hit.parents[7] if hit and len(hit.parents) > 7 else repo / "PhoneDeck-Phone"

def _mirror_phone(repo):
    dest = phone_dest(repo)
    for src in _phone_files():
        dst = dest / src.relative_to(ROOT / "phone-app")
        dst.parent.mkdir(parents=True, exist_ok=True)
        if not dst.exists() or dst.read_bytes() != src.read_bytes(): shutil.copy2(src, dst)

def _fingerprint():
    h = hashlib.md5()
    for src in _phone_files():
        try: st = src.stat(); h.update(f"{src.name}{st.st_mtime_ns}{st.st_size}".encode())
        except OSError: pass
    for rel in _paths():
        try: st = where(rel).stat(); h.update(f"{rel}{st.st_mtime_ns}{st.st_size}".encode())
        except OSError: pass
    return h.hexdigest()

def _mirror(dest):
    if dest.resolve() == ROOT.resolve(): return          # running straight from the clone
    for rel in _paths():
        src, dst = where(rel), dest / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        if not dst.exists() or dst.read_bytes() != src.read_bytes(): shutil.copy2(src, dst)
    for d in DIRS:                                        # a removed feature disappears from the repo too
        base = dest / d
        if base.is_dir():
            for p in list(base.rglob("*")):
                if p.is_file() and "__pycache__" not in p.parts and not where(p.relative_to(dest).as_posix()).exists(): p.unlink()

def _readme(repo):
    rows = "\n".join(f"| {f.get('icon', '')} | {f['label']} | {'Built-in' if f['builtin'] else f.get('kind', '')} | {'On' if f['on'] else 'Off'} |"
                     for f in features_api.listing()["features"])
    block = f"{START}\n## Features\n\n| | Feature | Type | Status |\n|---|---|---|---|\n{rows}\n{END}"
    p = repo / "README.md"
    old = p.read_text(encoding="utf-8") if p.exists() else "# PhoneDeck\n"
    new = re.sub(re.escape(START) + ".*?" + re.escape(END), lambda m: block, old, flags=re.S) if START in old else old.rstrip() + "\n\n" + block + "\n"
    if new != old: p.write_text(new, encoding="utf-8")

def _status(msg):
    try: sync_api.update({"githubLast": f"{time.strftime('%H:%M')}  {msg}"})
    except Exception: pass
    return msg

def sync(note=""):
    """Copy, commit and push. Returns a short human-readable result."""
    with _lock:
        repo = Path(sync_api.read().get("githubRepo") or "")
        if not (repo / ".git").exists(): return _status("Choose your local repo folder (the one that contains .git).")
        try:
            _mirror(repo / "PhoneDeck-PC" if (repo / "PhoneDeck-PC").is_dir() else repo)
            _mirror_phone(repo)
            _readme(repo)
            _git(repo, "add", "-A")
            _, out = _git(repo, "status", "--porcelain")
            if not out.strip(): return _status("Up to date.")
            lines = out.splitlines()
            msg = note or "PhoneDeck: update " + ", ".join(l[3:].strip().split("/")[-1] for l in lines[:4]) + ("…" if len(lines) > 4 else "")
            code, o = _git(repo, "commit", "-m", msg)
            if code: return _status("Commit failed: " + o[-160:])
            code, o = _git(repo, "push", "-u", "origin", "HEAD")
            if code:   # GitHub has newer commits: rebase on top of them, then try again
                c2, _ = _git(repo, "pull", "--rebase", "--autostash")
                if c2:
                    _git(repo, "rebase", "--abort")
                    return _status("GitHub has newer changes that conflict. Pull them in Git, then push again.")
                code, o = _git(repo, "push", "-u", "origin", "HEAD")
                if code: return _status("Push failed: " + o[-200:])
            return _status("Pushed: " + msg)
        except FileNotFoundError:
            return _status("Git is not installed (https://git-scm.com).")
        except Exception as e:
            return _status(f"Failed: {e}")

def start():
    """Background watcher (runs inside the tray app): when something changed and stayed quiet for 15 s, push once."""
    def loop():
        last = None
        while True:
            time.sleep(45)
            try:
                s = sync_api.read()
                if not (s.get("githubAuto") and s.get("githubRepo")): last = None; continue
                fp = _fingerprint()
                if fp != last:
                    time.sleep(15)
                    if _fingerprint() == fp: sync(); last = fp
            except Exception:
                pass
    threading.Thread(target=loop, daemon=True).start()
