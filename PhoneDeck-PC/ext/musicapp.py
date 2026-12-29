"""Hands out new versions of the DECK Music phone app: /api/x/musicapp/version.json and /api/x/musicapp/DECK-Music.apk.
Only these two files of the folder music-app can be read, and nothing can be changed."""
from pathlib import Path

DIR = Path(__file__).resolve().parent.parent / "music-app"
FILES = {"version.json": "application/json", "DECK-Music.apk": "application/vnd.android.package-archive"}


def handle(h, method):
    name = h.path.split("?")[0].split("/api/x/musicapp", 1)[-1].strip("/")
    f = DIR / name if method == "GET" and name in FILES else None
    if not f or not f.is_file(): return h.send('{"error":"not found"}', code=404)
    h.send(f.read_bytes(), FILES[name])
