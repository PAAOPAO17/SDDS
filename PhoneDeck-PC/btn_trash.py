"""Recently deleted buttons: kept for 30 days so they can be restored, then removed for good."""
import json, time
from paths import ROOT, DATA

TR, CFG, DAYS = DATA / "trash_buttons.json", DATA / "buttons.json", 30

def _load():
    try: return json.loads(TR.read_text(encoding="utf-8"))
    except Exception: return []

def _save(L): TR.write_text(json.dumps(L, indent=1, ensure_ascii=False), encoding="utf-8")

def _cfg():
    try: return json.loads(CFG.read_text(encoding="utf-8"))
    except Exception: return {"columns": 4, "buttons": []}

def _drop_icons(gone, keep):
    import media_api
    used = {b.get("img") for b in _cfg()["buttons"]} | {x["b"].get("img") for x in keep}
    for x in gone:
        if x["b"].get("img") and x["b"]["img"] not in used: media_api.clear_icon(x["b"]["img"])

def purge():
    """Forget everything older than 30 days (and its picture). Returns what is left."""
    L = _load(); keep = [x for x in L if time.time() - x["at"] < DAYS * 86400]
    if len(keep) != len(L):
        _save(keep); _drop_icons([x for x in L if x not in keep], keep)
    return keep

def add(buttons):
    if buttons: _save(purge() + [{"b": b, "at": time.time()} for b in buttons])

def sync(old, new):
    """Buttons that were in `old` but not in `new` were deleted."""
    ids = {b.get("id") for b in new}
    add([b for b in old if b.get("id") not in ids])

def listing():
    return [{"id": x["b"].get("id"), "label": x["b"].get("label", ""), "icon": x["b"].get("icon", ""), "color": x["b"].get("color", ""),
             "page": x["b"].get("page", "Main"), "left": max(1, int(DAYS - (time.time() - x["at"]) // 86400))} for x in purge()]

def restore(bid):
    L = purge(); x = next((x for x in L if x["b"].get("id") == bid), None)
    if not x: return False
    cfg = _cfg(); b = dict(x["b"])
    if any(c.get("id") == b.get("id") for c in cfg["buttons"]): b["id"] = f"{b.get('id', 'btn')}{int(time.time()) % 10**5}"
    cfg["buttons"].append(b)
    if CFG.exists(): CFG.with_name("buttons.json.bak").write_bytes(CFG.read_bytes())
    CFG.write_text(json.dumps(cfg, indent=2, ensure_ascii=False), encoding="utf-8")
    _save([y for y in L if y is not x]); return True

def forget(bid):
    L = purge(); gone = [x for x in L if x["b"].get("id") == bid]; keep = [x for x in L if x not in gone]
    _save(keep); _drop_icons(gone, keep)

def migrate_mute():
    """Once: the old Mute key goes to Recently deleted (the volume knob replaces it)."""
    flag = DATA / ".mute_to_knob"
    if flag.exists(): return
    cfg = _cfg(); old = list(cfg["buttons"])
    cfg["buttons"] = [b for b in old if not (b.get("id") == "mute" and (b.get("action") or {}).get("args", {}).get("key") == "volumemute")]
    if len(cfg["buttons"]) != len(old):
        CFG.write_text(json.dumps(cfg, indent=2, ensure_ascii=False), encoding="utf-8"); sync(old, cfg["buttons"])
    flag.write_text("1")

if __name__ == "__main__":   # self-check
    import tempfile, pathlib, sys
    d = pathlib.Path(tempfile.mkdtemp()); TR, CFG = d / "t.json", d / "b.json"
    CFG.write_text(json.dumps({"buttons": [{"id": "a", "label": "A"}, {"id": "b", "label": "B"}]}))
    old = _cfg()["buttons"]; CFG.write_text(json.dumps({"buttons": [{"id": "a", "label": "A"}]})); sync(old, _cfg()["buttons"]); assert [x["id"] for x in listing()] == ["b"]
    assert restore("b") and [b["id"] for b in _cfg()["buttons"]] == ["a", "b"] and not listing()
    add([{"id": "z"}]); L = _load(); L[0]["at"] -= 31 * 86400; _save(L); assert not listing()
    print("ok")
