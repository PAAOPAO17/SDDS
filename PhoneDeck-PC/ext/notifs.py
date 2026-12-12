"""Phone notifications for the idle screen. GET /api/x/notifs -> {"items":[{k,pkg,app,title,text}]}.
Reads the phone's notification shade over USB with `adb shell dumpsys notification` - no phone app update, no extra permission."""
import json, os, re, subprocess

ADB = os.environ.get("ADB", "adb")
NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)
SKIP = {"android", "com.android.systemui", "com.phonedeck.app", "com.android.providers.downloads"}
NAMES = {"com.instagram.android": "Instagram", "com.google.android.gm": "Gmail", "com.facebook.orca": "Messenger",
         "com.facebook.katana": "Facebook", "com.whatsapp": "WhatsApp", "org.telegram.messenger": "Telegram",
         "com.discord": "Discord", "com.google.android.apps.messaging": "Messages", "com.samsung.android.messaging": "Messages",
         "com.android.mms": "Messages", "com.twitter.android": "X", "com.zhiliaoapp.musically": "TikTok", "com.snapchat.android": "Snapchat"}

def _val(s):
    s = s.strip()
    m = re.fullmatch(r"[\w.$]+ \((.*)\)", s, re.S)   # Android 12+: "String (hello)"
    s = m.group(1) if m else s
    return "" if s == "null" else s

def parse(txt):
    txt = re.split(r"\n\s*(?:Snoozed notifications|Notification ranking|Archived notifications)", txt)[0]   # same entries are repeated below
    out, seen = [], set()
    for blk in re.split(r"^\s*NotificationRecord\(", txt, flags=re.M)[1:]:
        pkg = re.search(r"pkg=(\S+)", blk)
        if not pkg or pkg.group(1) in SKIP: continue
        fl = re.search(r"flags=0x([0-9a-fA-F]+)", blk)
        if fl and int(fl.group(1), 16) & 0x242: continue            # ongoing, foreground service, group summary
        key = (re.search(r"key=(\S+?):", blk) or pkg).group(1)
        if key in seen: continue
        seen.add(key)
        f = {n: _val(v.split("\n")[0]) for n, v in re.findall(r"^\s*android\.(title|text|bigText|conversationTitle)=(.*)$", blk, flags=re.M)}
        title = f.get("conversationTitle") or f.get("title", "")
        text = f.get("bigText") or f.get("text", "")
        if not (title or text): continue
        p = pkg.group(1)
        out.append({"k": key, "pkg": p, "app": NAMES.get(p, p.split(".")[-1].capitalize()), "title": title[:80], "text": text[:160]})
    return out

def handle(h, method):
    try:
        r = subprocess.run([ADB, "shell", "dumpsys", "notification", "--noredact"], capture_output=True, timeout=10, creationflags=NOWIN)
        if r.returncode: raise RuntimeError((r.stderr or r.stdout).decode("utf-8", "replace").strip()[:200] or "adb failed")
        h.send(json.dumps({"items": parse(r.stdout.decode("utf-8", "replace").replace("\r", ""))}))
    except Exception as e:
        h.send(json.dumps({"error": str(e)}), code=500)

if __name__ == "__main__":   # self-check
    t = """  Notification List:
    NotificationRecord(0x1: pkg=com.instagram.android user=UserHandle{0} id=1 tag=null importance=3 key=0|com.instagram.android|1|null|10215: Notification(channel=d pri=0 flags=0x18 category=msg))
      extras={
        android.title=String (alice)
        android.text=SpannableString (hey there)
      }
    NotificationRecord(0x2: pkg=com.google.android.gm user=UserHandle{0} id=2 tag=x importance=3 key=0|com.google.android.gm|2|x|1: Notification(channel=m pri=0 flags=0x200 category=email))
      extras={
        android.title=String (3 new)
      }
    NotificationRecord(0x3: pkg=com.google.android.gm user=UserHandle{0} id=3 tag=x importance=3 key=0|com.google.android.gm|3|x|1: Notification(channel=m pri=0 flags=0x10 category=email))
      extras={
        android.title=String (Boss)
        android.text=String (Report?)
      }
    NotificationRecord(0x4: pkg=com.phonedeck.app user=UserHandle{0} id=4 key=k: Notification(flags=0x62))
      extras={
        android.title=String (PhoneDeck)
      }
  Snoozed notifications:
    NotificationRecord(0x5: pkg=com.facebook.orca key=z: Notification(flags=0x10))
      extras={
        android.title=String (dup)
      }
"""
    r = parse(t); assert [(x["app"], x["title"], x["text"]) for x in r] == [("Instagram", "alice", "hey there"), ("Gmail", "Boss", "Report?")], r
    print("ok", r)
