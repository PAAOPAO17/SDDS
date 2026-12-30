"""Test everything: every core page/API and EVERY installed feature (found by reading features.json, so a feature added tomorrow is tested too).
A feature can add its own check: define  selftest() -> ("ok"|"warn"|"fail", "message")  in its ext/<name>.py or plugins/<name>.py.
Only reads: it never presses deck buttons or changes data."""
import importlib.util, json, os, py_compile, threading, time, urllib.request
from paths import ROOT, DATA
from pathlib import Path
import sync_api, diagnose

PORT = diagnose.PORT
BASE = f"http://127.0.0.1:{PORT}"
CORE = [("Deck sync", "/api/sync", "json", None), ("Settings", "/api/settings", "json", None), ("Widgets", "/api/widgets", "json", None), ("PC stats", "/api/stats", "json", None),
        ("Feature list", "/api/features", "json", None), ("Music: now playing", "/api/music/now", "music", "music"), ("Music: players seen", "/api/music/debug", "json", "music"),
        ("Page: deck", "/", "page", None), ("Page: idle screen", "/idle", "page", "idle"), ("Page: music", "/music", "page", "music"), ("Page: files", "/files", "page", "files"),
        ("Page: TV remote", "/tv", "page", "tv"), ("theme.js", "/theme.js", "page", None)]

def _get(path, t=8):
    s = time.time()
    try:
        r = urllib.request.urlopen(BASE + path, timeout=t); return r.status, r.read(), int((time.time() - s) * 1000)
    except urllib.error.HTTPError as e: return e.code, e.read(), int((time.time() - s) * 1000)
    except Exception as e: return 0, str(e).encode(), 0

def _line(st, name, msg=""):
    tag = {"ok": "OK  ", "warn": "WARN", "fail": "FAIL"}[st]
    return f"{tag}  {name}" + (f" - {msg}" if msg else "") + ("  <-- PROBLEM" if st == "fail" else "")

def _music(body):
    try: d = json.loads(body)
    except Exception: return "fail", "answer was not JSON"
    if d.get("error"): return "fail", str(d["error"])[:160]
    if not d.get("title") and not d.get("playing") and not d.get("id"): return "warn", "no music player is playing right now (play a song in Spotify/Apple Music/YouTube Music, then test again)"
    return "ok", f"{d.get('title', '?')} - {d.get('artist', '')}"

def core():
    out = []
    for name, path, kind, feat in CORE:
        if feat and not sync_api.enabled(feat): out.append(_line("warn", name, "switched off in Settings")); continue
        code, body, ms = _get(path)
        if code != 200 and kind != "music": out.append(_line("fail", name, f"HTTP {code} {body[:100].decode('utf-8', 'replace')}")); continue
        if kind == "music":
            st, msg = _music(body) if code == 200 else ("fail", f"HTTP {code} {body[:120].decode('utf-8', 'replace')}")
            out.append(_line(st, name, msg)); continue
        if kind == "json":
            try:
                d = json.loads(body)
                if isinstance(d, dict) and d.get("error"): out.append(_line("fail", name, str(d["error"])[:140])); continue
                if path == "/api/music/debug":
                    s = d.get("sessions", [])
                    out.append(_line("ok" if any(x.get("accepted") for x in s) else "warn", name, "; ".join(f"{x['app']} ({x['state']}, {'used' if x['accepted'] else 'ignored - not a music player'})" for x in s) or "Windows reports no media player at all")); continue
            except Exception: out.append(_line("fail", name, "answer was not JSON")); continue
        out.append(_line("ok", name, f"{ms} ms"))
    return out

def _module(f):
    spec = importlib.util.spec_from_file_location("st_" + f.stem, f); m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m); return m

def _limit(fn, secs=20):
    box = []
    t = threading.Thread(target=lambda: box.append(fn()), daemon=True); t.start(); t.join(secs)
    if not box: raise TimeoutError(f"no answer in {secs} s")
    return box[0]

def features():
    out = []
    reg = [i for i in diagnose_reg()]
    if not reg: return [_line("warn", "Installed features", "none installed")]
    for it in reg:
        fid, label = it.get("id", "?"), it.get("label") or it.get("id", "?")
        if not sync_api.enabled(fid): out.append(_line("warn", label, "switched off in Settings")); continue
        probs, notes, st = [], [], "ok"
        for rel in it.get("files", []):
            p = DATA / rel
            if not p.exists(): probs.append(f"file missing: {rel}"); continue
            if p.suffix == ".py":
                try: py_compile.compile(str(p), doraise=True)
                except Exception as e: probs.append(f"{rel} has an error: {str(e)[:120]}"); continue
                try:
                    m = _module(p)
                    if not (hasattr(m, "handle") or hasattr(m, "run")): probs.append(f"{rel} has no handle()/run()")
                    elif hasattr(m, "selftest"):
                        r = _limit(m.selftest); s2, msg = (r if isinstance(r, tuple) else ("ok", str(r or "")))
                        if s2 == "fail": probs.append(msg)
                        elif s2 == "warn": st = "warn"; notes.append(msg)
                        elif msg: notes.append(msg)
                except Exception as e: probs.append(f"{rel} cannot start: {type(e).__name__}: {str(e)[:120]}")
        if it.get("path", "").startswith("/x/"):
            code, body, ms = _get(it["path"])
            if code != 200: probs.append(f"page {it['path']} gives HTTP {code}")
            else: notes.append(f"page {ms} ms")
        if probs: out.append(_line("fail", label, "; ".join(probs)))
        else: out.append(_line(st, label, "; ".join(notes)))
    return out

def diagnose_reg():
    try: return json.loads((DATA / "features.json").read_text(encoding="utf-8"))
    except Exception: return []

def buttons():
    try: cfg = json.loads((DATA / "buttons.json").read_text(encoding="utf-8"))
    except Exception as e: return [_line("fail", "Deck buttons", f"buttons.json unreadable: {e}")]
    bad = []
    for b in cfg.get("buttons", []):
        a = b.get("action") or {}
        if a.get("type") == "plugin" and not (DATA / "plugins" / f"{a.get('name', '')}.py").exists(): bad.append(f"{b.get('label', b.get('id'))}: plugin '{a.get('name')}' is missing")
        if b.get("feature", "").startswith("pkg:") and not any(i["id"] == b["feature"] for i in diagnose_reg()): bad.append(f"{b.get('label', b.get('id'))}: its feature is not installed")
    return [_line("fail", "Deck buttons", "; ".join(bad))] if bad else [_line("ok", "Deck buttons", f"{len(cfg.get('buttons', []))} buttons, all point to something that exists")]

def run():
    code, _, _ = _get("/api/sync")
    if code != 200: return "TEST ALL FEATURES\n\n" + _line("fail", "PhoneDeck server", f"not answering on port {PORT} - start PhoneDeck first") + "\n"
    L = ["TEST ALL FEATURES", "", "-- Core --"] + core() + ["", "-- Features (every installed one, new ones are included automatically) --"] + features() + ["", "-- Deck --"] + buttons()
    bad, warn = sum(l.startswith("FAIL") for l in L), sum(l.startswith("WARN") for l in L)
    L += ["", f"RESULT: {sum(l[:4] in ('OK  ', 'WARN', 'FAIL') for l in L)} checks, {bad} failed, {warn} need a look." + (" Send me this text." if bad or warn else " Everything works.")]
    return "\n".join(L) + "\n"

if __name__ == "__main__": print(run())
