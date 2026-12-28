"""Updates for DECK: which version this is, is there a newer one, and fetching it. Used by the Updates page.
Everything comes over HTTPS from one fixed place (REPO below). Nothing is downloaded or changed until the person presses Update; apply_update.py then swaps the program."""
import hashlib, json, os, re, shutil, subprocess, sys, urllib.request, zipfile
from pathlib import Path
from paths import ROOT, DATA, INSTALL, NEW

REPO = "https://raw.githubusercontent.com/PAAOPAO17/SDDS/main/PC-Setup/"
SETUP = "https://github.com/PAAOPAO17/SDDS/raw/main/PC-Setup/DECK-Setup.exe"
UPD, RESULT = INSTALL / "update", DATA / "update-result.json"
NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)
MAX = 80_000_000

def _local():
    try: return json.loads((ROOT / "version.json").read_text(encoding="utf-8"))
    except Exception: return {}
VERSION = _local().get("version", "1.0.0")

def num(v): return tuple(int(x) for x in v.split("."))
def installed():
    """True for a DECK that came from DECK-Setup.exe. A DECK that runs from its source files is never changed from here."""
    return NEW and (INSTALL / "python" / "pythonw.exe").is_file() and not (ROOT / "git_sync.py").exists()

def _open(rel):
    u = REPO + rel; r = urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "DECK", "Cache-Control": "no-cache"}), timeout=20)
    if r.geturl() != u: r.close(); raise ValueError("The download was sent to another address, so it was stopped.")
    return r

def check():
    """The newest published version: {"version", "new" (is it newer than this one), "notes" (everything since this one), "file", "size", "sha256", "runtime"}."""
    with _open("version.json") as r: d = json.loads(r.read(200_000))
    if not (re.fullmatch(r"\d+\.\d+\.\d+", d["version"]) and re.fullmatch(r"updates/DECK-\d+\.\d+\.\d+\.zip", d["file"]) and re.fullmatch(r"[0-9a-f]{64}", d["sha256"]) and 0 < int(d["size"]) < MAX):
        raise ValueError("The update information could not be read.")
    d["new"] = num(d["version"]) > num(VERSION)
    d["notes"] = [n for h in d.get("history", []) if num(h["version"]) > num(VERSION) for n in h["notes"]] if d["new"] else []
    rt = INSTALL / "python" / "runtime.txt"
    try: have = int(rt.read_text())
    except (OSError, ValueError): have = 1
    d["needs_setup"] = int(d.get("runtime", 1)) > have      # new Python packages: those only come with DECK-Setup.exe
    return d

def _unpack(z, dest):
    for i in z.infolist():
        n = i.filename
        if i.is_dir(): continue
        if not n.startswith("app/") or "\\" in n or ":" in n or ".." in n.split("/"): raise ValueError("The update has a file that does not belong in it.")
        t = dest / n; t.parent.mkdir(parents=True, exist_ok=True)
        with z.open(i) as a, open(t, "wb") as b: shutil.copyfileobj(a, b)

def fetch(d, progress=lambda done: None):
    """Download, check, unpack and try the new version in a folder of its own. The DECK in use is not touched."""
    if not installed(): raise RuntimeError("This DECK runs from its source files, so it is not updated from here.")
    shutil.rmtree(UPD, ignore_errors=True); UPD.mkdir(parents=True, exist_ok=True); part = UPD / "download.zip"; h, n = hashlib.sha256(), 0
    with _open(d["file"]) as r, open(part, "wb") as f:
        while b := r.read(65536):
            n += len(b)
            if n > d["size"]: break
            h.update(b); f.write(b); progress(n / d["size"])
    if n != d["size"] or h.hexdigest() != d["sha256"]: raise ValueError("The download is not complete or not the right file. Try again in a few minutes.")
    new = UPD / "new"
    with zipfile.ZipFile(part) as z:
        if sum(i.file_size for i in z.infolist()) > 4 * MAX: raise ValueError("The update is too big.")
        _unpack(z, new)
    part.unlink()
    if json.loads((new / "app" / "version.json").read_text(encoding="utf-8")).get("version") != d["version"]: raise ValueError("The update has the wrong version number.")
    # does it load at all? (it has its own empty data folder there, so your settings are not involved)
    r = subprocess.run([str(INSTALL / "python" / "pythonw.exe"), str(new / "app" / "apply_update.py"), "--try", str(new)], cwd=new, timeout=120, creationflags=NOWIN,
                       stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if r.returncode:
        shutil.rmtree(UPD, ignore_errors=True); raise RuntimeError("The new version does not start on this PC, so nothing was changed.")

def apply(d):
    """Hand over to apply_update.py, which closes DECK, swaps the program and opens DECK again."""
    s = UPD / "apply_update.py"; shutil.copy(UPD / "new" / "app" / "apply_update.py", s)
    subprocess.Popen([str(INSTALL / "python" / "pythonw.exe"), str(s), str(INSTALL), d["version"], VERSION], cwd=INSTALL, creationflags=NOWIN | getattr(subprocess, "DETACHED_PROCESS", 0),
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

def last_result():
    """What the last update did, told once."""
    try: r = json.loads(RESULT.read_text(encoding="utf-8")); RESULT.unlink(); return r
    except Exception: return None
