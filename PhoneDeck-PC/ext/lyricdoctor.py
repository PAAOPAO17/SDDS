"""Lyric doctor: the PC listens to the song and says what is wrong with its lyrics. The phone only shows the result."""
import json

def handle(h, method):
    import listen_sync, music_api
    act = h.path.split("act=")[-1].split("&")[0] if "act=" in h.path else "status"
    if act == "run":
        if method != "POST" or h.headers.get("X-PhoneDeck") != "1": return h.send('{"error":"POST with X-PhoneDeck header only"}', code=403)
        music_api.doctor()
    m = music_api.S.get("meta") or {}
    h.send(json.dumps({**listen_sync.ST["diag"], "song": (m.get("title", "") + " - " + m.get("artist", "")) if m else ""}))
