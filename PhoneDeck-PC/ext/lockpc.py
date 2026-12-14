"""Phone <-> lock screen: the phone asks if the PC is locked and unlocks it after fingerprint / face."""
import json
def handle(h, method):
    import pclock
    act = h.path.split("act=")[-1].split("&")[0] if "act=" in h.path else "state"
    if act == "unlock":
        if method != "POST" or h.headers.get("X-PhoneDeck") != "1": return h.send('{"error":"POST with X-PhoneDeck header only"}', code=403)
        pclock.unlock()
    h.send(json.dumps({"locked": pclock.locked()}))
