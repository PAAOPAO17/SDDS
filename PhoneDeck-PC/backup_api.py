"""Move PhoneDeck to another PC (or keep a safety copy): Backup = one zip of everything that is yours (buttons, layouts, icons, wallpapers, settings,
installed features); Restore = drop that zip on Studio. Also imports from an old PhoneDeck folder.
Command line:  python backup_api.py backup | restore <zip> | import <old folder>"""
import json, shutil, sys, time, zipfile
from pathlib import Path
from paths import ROOT, DATA, BACKUPS

SKIP = {"cache", "backup", "locked", "phonedeck.log", "phonedeck-link.log", "scrcpy", "buttons.json.bak"}     # rebuilt or temporary
MARK = "phonedeck-backup.json"

def backup(dest=None):
    BACKUPS.mkdir(parents=True, exist_ok=True)
    dest = Path(dest) if dest else BACKUPS / time.strftime("PhoneDeck-backup-%Y%m%d-%H%M%S.zip")
    with zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr(MARK, json.dumps({"made": time.strftime("%Y-%m-%d %H:%M:%S"), "from": "PhoneDeck"}))
        for p in sorted(DATA.rglob("*")):
            rel = p.relative_to(DATA)
            if p.is_file() and rel.parts[0] not in SKIP and "__pycache__" not in rel.parts: z.write(p, "data/" + rel.as_posix())
    return dest

def is_backup(p):
    try:
        with zipfile.ZipFile(p) as z: return MARK in z.namelist()
    except Exception: return False

def restore(p):
    """Put a backup back. The current data is saved first, so a mistake can be undone."""
    before = backup(BACKUPS / time.strftime("before-restore-%Y%m%d-%H%M%S.zip"))
    n = 0
    with zipfile.ZipFile(p) as z:
        for name in z.namelist():
            if not name.startswith("data/") or name.endswith("/") or ".." in name: continue
            rel = name[5:]
            if rel.split("/")[0] in SKIP: continue
            out = DATA / rel; out.parent.mkdir(parents=True, exist_ok=True); out.write_bytes(z.read(name)); n += 1
    return n, before

def import_folder(old):
    """Copy your data from an old PhoneDeck folder (the old flat layout, or a new one) into this install."""
    from paths import DATA_NAMES
    old = Path(old)
    src = old / "data" if (old / "data").is_dir() else old
    n = 0
    for name in sorted(DATA_NAMES - SKIP):
        s = src / name
        if not s.exists(): continue
        d = DATA / name
        if s.is_dir(): shutil.copytree(s, d, dirs_exist_ok=True)
        else: shutil.copy2(s, d)
        n += 1
    return n

if __name__ == "__main__":
    a = sys.argv[1:] or ["backup"]
    if a[0] == "backup": print("Saved:", backup())
    elif a[0] == "restore": print("Restored %d files; the old data was saved as %s" % restore(a[1]))
    elif a[0] == "import": print("Imported", import_folder(a[1]), "items from", a[1])
