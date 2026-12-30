"""How long the file browser's answers take, on this PC. Reads only. Prints times and counts, never names.
python drive_times.py [first photo to take for the "new pictures" test]"""
import json, sys, time, urllib.request
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import quote
A = "http://127.0.0.1:38765/api/x/drive?act="
def get(u, enc=False):
    t = time.perf_counter()
    try:
        with urllib.request.urlopen(A + u, timeout=90) as r: b = r.read()
    except urllib.error.HTTPError as e: b = b""; e.read()
    return time.perf_counter() - t, b
def show(name, u, n=5):
    ts = []
    for _ in range(n): t, b = get(u); ts.append(t * 1000)
    try: k = len(json.loads(b)["items"])
    except Exception: k = "-"
    print(f"{name:22} first {ts[0]:6.0f} ms   then {sorted(ts[1:])[len(ts[1:]) // 2] if n > 1 else 0:6.0f} ms   {k} items   {len(b) // 1024} KB")
    return b
show("top folder", "list&path="); show("Download", "list&path=Download"); show("DCIM/Camera", "list&path=DCIM/Camera"); show("Screenshots", "list&path=Pictures/Screenshots")
ph = json.loads(show("all photos", "media&kind=photo", 4))["items"]; show("all videos", "media&kind=video", 4); show("search 'img'", "find&path=&q=img", 3); show("search 'zzqq' (none)", "find&path=&q=zzqq", 2)
for n, u in (("top folder", "list&path="), ("Download", "list&path=Download"), ("all photos", "media&kind=photo"), ("all videos", "media&kind=video")): show(n + ", shown", u + "&was=1", 4)      # what the page puts on the screen first
at = int(sys.argv[1]) if len(sys.argv) > 1 else 2000
def pics(name, l):
    us = [f"thumb&path={quote(i['n'])}&m={i['t']}-{i['s']}" for i in l]; t = time.perf_counter()
    with ThreadPoolExecutor(6) as ex: r = list(ex.map(get, us))
    el = time.perf_counter() - t; ts = sorted(x[0] * 1000 for x in r)
    print(f"{name:22} {len(l)} pictures in {el * 1000:6.0f} ms, one takes {ts[len(ts) // 2]:5.0f} ms (slowest {ts[-1]:5.0f}), {sum(1 for x in r if x[1])} ok, {sum(len(x[1]) for x in r) // 1024} KB")
pics("30 new photos", ph[at:at + 30]); pics("the same again", ph[at:at + 30])
