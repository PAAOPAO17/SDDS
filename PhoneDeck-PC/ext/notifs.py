"""PC notifications for the idle screen. GET /api/x/notifs -> {"items":[{k,g,app,title,text}]}.
Reads the Windows notification database (the toasts you get on this PC, the same ones as in the Action Center) - no permission prompt, nothing to turn on."""
import json, os, re, shutil, sqlite3, tempfile, time
import xml.etree.ElementTree as ET
from pathlib import Path

DB = Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft/Windows/Notifications/wpndatabase.db"
MAX_AGE = 20 * 60                      # seconds: older toasts are not "new" any more
SKIP = ("windows.systemtoast", "microsoft.windows.shell", "microsoft.windows.explorer", "windows.immersivecontrolpanel", "securityhealth")
GROUPS = [("discord", "dc", "Discord"), ("whatsapp", "wa", "WhatsApp"), ("telegram", "tg", "Telegram"), ("instagram", "ig", "Instagram"),
          ("messenger", "fb", "Messenger"), ("facebook", "fb", "Facebook"), ("gmail", "gm", "Gmail"), ("outlook", "gm", "Outlook"), ("mail", "gm", "Mail")]

def _app(pid):
    low = pid.lower()
    for k, g, n in GROUPS:
        if k in low: return g, n
    base = re.split(r"[!_]", pid)[0]
    parts = [p for p in base.split(".") if p and not re.fullmatch(r"[0-9A-Za-z]{10,}", p)] or [base]
    return "other", parts[-1][:24]

def _texts(payload):
    if isinstance(payload, bytes): payload = payload.decode("utf-8", "ignore")
    root = ET.fromstring(payload.lstrip("﻿ \r\n\x00"))
    return [(t.text or "").strip() for t in root.iter("text") if (t.text or "").strip() and t.get("placement") != "attribution"]

def read(db=DB, now=None):
    ft = int(((now or time.time()) - MAX_AGE + 11644473600) * 1e7)          # FILETIME of the oldest toast we still show
    tmp = Path(tempfile.mkdtemp())
    try:
        for ext in ("", "-wal", "-shm"):                                    # copy: Windows keeps the original open; -wal holds the newest rows
            if Path(str(db) + ext).exists(): shutil.copy(str(db) + ext, tmp / ("w.db" + ext))
        c = sqlite3.connect(tmp / "w.db")
        rows = c.execute("SELECT n.Id, h.PrimaryId, n.Payload FROM Notification n JOIN NotificationHandler h ON h.RecordId = n.HandlerId "
                         "WHERE n.Type = 'toast' AND n.ArrivalTime >= ? ORDER BY n.ArrivalTime DESC LIMIT 40", (ft,)).fetchall()
        c.close()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    out = []
    for i, pid, payload in rows:
        if any(s in (pid or "").lower() for s in SKIP): continue
        try: t = _texts(payload)
        except Exception: continue
        if not t: continue
        g, app = _app(pid or "")
        out.append({"k": str(i), "g": g, "app": app, "title": t[0][:80], "text": " ".join(t[1:])[:160]})
    return out

def handle(h, method):
    try:
        if os.name != "nt" or not DB.exists(): raise RuntimeError("Windows notification database not found (PC notifications need Windows)")
        h.send(json.dumps({"items": read()}))
    except Exception as e:
        h.send(json.dumps({"error": str(e)}), code=500)

if __name__ == "__main__":   # self-check with a made-up database
    d = Path(tempfile.mkdtemp()); p = d / "wpndatabase.db"; c = sqlite3.connect(p)
    c.executescript("CREATE TABLE NotificationHandler(RecordId INTEGER, PrimaryId TEXT); CREATE TABLE Notification(Id INTEGER, HandlerId INTEGER, Type TEXT, Payload BLOB, ArrivalTime INTEGER);")
    now = time.time(); F = lambda s: int((s + 11644473600) * 1e7)
    c.executemany("INSERT INTO NotificationHandler VALUES(?,?)", [(1, "com.squirrel.Discord.Discord"), (2, "Microsoft.Windows.Explorer"), (3, "Brave.ABCDEFGHIJKLM")])
    x = lambda *t: ("<toast><visual><binding template='ToastGeneric'>" + "".join(f"<text>{a}</text>" for a in t) + "<text placement='attribution'>via</text></binding></visual></toast>").encode()
    c.executemany("INSERT INTO Notification VALUES(?,?,?,?,?)", [(1, 1, "toast", x("alice", "hi &amp; hello"), F(now - 30)), (2, 2, "toast", x("Skip me"), F(now - 10)),
                 (3, 3, "toast", x("Site", "update"), F(now - 60)), (4, 1, "toast", x("old"), F(now - 3 * 3600)), (5, 1, "badge", x("nope"), F(now))])
    c.commit(); c.close()
    r = read(p, now); assert [(i["g"], i["app"], i["title"], i["text"]) for i in r] == [("dc", "Discord", "alice", "hi & hello"), ("other", "Brave", "Site", "update")], r
    print("ok", r)
