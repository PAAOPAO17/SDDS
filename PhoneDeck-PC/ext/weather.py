"""Outside weather for the idle screen, from Open-Meteo (free, no key). GET /api/x/weather?city=Manila&units=c
Blank city = the city your internet connection is in (looked up once from your IP address). Answers are cached for 10 minutes."""
import json, time, urllib.parse, urllib.request
from pathlib import Path

CACHE = Path(__file__).resolve().parent.parent / "cache" / "weather.json"
TTL = 600

def _get(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "PhoneDeck"}), timeout=8) as r:
        return json.loads(r.read().decode("utf-8"))

def _where(city):
    if city:
        r = (_get("https://geocoding-api.open-meteo.com/v1/search?count=1&name=" + urllib.parse.quote(city)).get("results") or [None])[0]
        if not r: raise ValueError(f"City not found: {city}")
        return r["latitude"], r["longitude"], r["name"]
    r = _get("http://ip-api.com/json/?fields=status,city,lat,lon")
    if r.get("status") != "success": raise ValueError("Could not find your city. Type one in the widget options.")
    return r["lat"], r["lon"], r["city"]

def shape(j, name, units):
    c, d = j["current"], j["daily"]
    days = [{"d": d["time"][i], "code": d["weather_code"][i], "hi": round(d["temperature_2m_max"][i]), "lo": round(d["temperature_2m_min"][i])} for i in range(1, min(4, len(d["time"])))]
    return {"city": name, "units": units, "t": round(c["temperature_2m"]), "feels": round(c["apparent_temperature"]), "hum": round(c["relative_humidity_2m"]),
            "wind": round(c["wind_speed_10m"]), "code": c["weather_code"], "day": bool(c["is_day"]), "hi": round(d["temperature_2m_max"][0]), "lo": round(d["temperature_2m_min"][0]),
            "rain": (d.get("precipitation_probability_max") or [None])[0], "rise": d["sunrise"][0][11:16], "set": d["sunset"][0][11:16], "days": days}

def fetch(city, units):
    lat, lon, name = _where(city)
    u = ("https://api.open-meteo.com/v1/forecast?latitude=%s&longitude=%s&timezone=auto&forecast_days=4&temperature_unit=%s"
         "&current=temperature_2m,apparent_temperature,relative_humidity_2m,weather_code,is_day,wind_speed_10m"
         "&daily=weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max,sunrise,sunset") % (lat, lon, "fahrenheit" if units == "f" else "celsius")
    return shape(_get(u), name, units)

def handle(h, method):
    q = urllib.parse.parse_qs(urllib.parse.urlparse(h.path).query)
    city, units = (q.get("city", [""])[0].strip()[:60]), ("f" if q.get("units", ["c"])[0] == "f" else "c")
    key = f"{city.lower()}|{units}"
    try: cache = json.loads(CACHE.read_text(encoding="utf-8"))
    except Exception: cache = {}
    hit = cache.get(key)
    if hit and time.time() - hit["at"] < TTL: return h.send(json.dumps(hit["d"]))
    try:
        d = fetch(city, units)
        cache[key] = {"at": time.time(), "d": d}; CACHE.parent.mkdir(exist_ok=True); CACHE.write_text(json.dumps(cache), encoding="utf-8")
        h.send(json.dumps(d))
    except Exception as e:
        if hit: return h.send(json.dumps(hit["d"]))   # offline: show the last answer
        h.send(json.dumps({"error": str(e)[:120]}), code=500)

if __name__ == "__main__":   # self-check with a sample answer (no network)
    j = {"current": {"temperature_2m": 31.4, "apparent_temperature": 36.2, "relative_humidity_2m": 70, "weather_code": 2, "is_day": 1, "wind_speed_10m": 9.5},
         "daily": {"time": ["2026-12-12", "2026-12-13", "2026-12-14"], "weather_code": [2, 61, 3], "temperature_2m_max": [33.1, 31, 32], "temperature_2m_min": [25.2, 24, 25],
                   "precipitation_probability_max": [20, 80, 10], "sunrise": ["2026-12-12T06:12"], "sunset": ["2026-12-12T17:31"]}}
    s = shape(j, "Manila", "c"); assert s["t"] == 31 and s["rise"] == "06:12" and s["days"][0]["code"] == 61 and len(s["days"]) == 2, s
    print("ok", s)
