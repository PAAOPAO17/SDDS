"""Crypto price, trend and a simple "is it cheap?" signal for the idle screen, from CoinGecko (free, no key).
GET /api/x/crypto?coin=bitcoin&cur=usd   (answers are cached for 3 minutes; offline it shows the last answer)
The signal is a few plain indicators (position in the 30-day range, RSI-14, distance from the 20-day average), NOT financial advice."""
import json, re, time, urllib.parse, urllib.request
from pathlib import Path

CACHE = Path(__file__).resolve().parent.parent / "cache" / "crypto.json"
LIVE = CACHE.with_name("crypto_live.json")
TTL, LIVE_TTL = 180, 3      # chart + signal: 3 min · live price: shared by every phone, fetched at most once per 3 s
SYM = {"bitcoin": "BTC", "ethereum": "ETH", "solana": "SOL", "binancecoin": "BNB", "ripple": "XRP", "dogecoin": "DOGE"}

def _get(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "PhoneDeck", "Accept": "application/json"}), timeout=10) as r:
        return json.loads(r.read().decode("utf-8"))

def rsi(closes, n=14):
    """Wilder's RSI over daily closes; None if there isn't enough history."""
    if len(closes) <= n: return None
    d = [b - a for a, b in zip(closes, closes[1:])]
    up = sum(max(x, 0) for x in d[:n]) / n; dn = sum(max(-x, 0) for x in d[:n]) / n
    for x in d[n:]:
        up = (up * (n - 1) + max(x, 0)) / n; dn = (dn * (n - 1) + max(-x, 0)) / n
    return 100.0 if dn == 0 else 100 - 100 / (1 + up / dn)

def signal(pos, r, vs):
    """-> (label, reasons). pos = % of the 30-day range (0 = at the low), r = RSI, vs = % above/below the 20-day average."""
    why = []
    if r is not None: why.append(f"RSI {r:.0f}" + (" (oversold)" if r < 30 else " (overbought)" if r > 70 else ""))
    why.append("near 30-day low" if pos < 20 else "near 30-day high" if pos > 85 else f"{pos:.0f}% of 30-day range")
    why.append(f"{vs:+.1f}% vs 20-day avg")
    r = 50 if r is None else r
    if r > 70 or pos > 90: return "hot", why
    if (r < 35 or pos < 15) and vs < 0: return "buy", why
    if r < 45 and pos < 40: return "accumulate", why
    return "wait", why

def shape(coin, cur, prices):
    """prices = CoinGecko market_chart 'prices' (hourly, ~90 days): [[ms, price], ...]"""
    p = [x[1] for x in prices]; t = [x[0] for x in prices]
    if len(p) < 48: raise ValueError("Not enough price history")
    now, day = t[-1], 86_400_000
    ago = lambda d: next((p[i] for i in range(len(t) - 1, -1, -1) if t[i] <= now - d * day), p[0])
    last30 = [p[i] for i in range(len(t)) if t[i] >= now - 30 * day] or p
    daily = {}
    for ts, v in prices: daily[int(ts // day)] = v           # last price of each UTC day
    closes = [daily[k] for k in sorted(daily)]
    price, lo, hi = p[-1], min(last30), max(last30)
    pos = 0.0 if hi == lo else (price - lo) / (hi - lo) * 100
    sma = sum(closes[-20:]) / len(closes[-20:]); vs = (price / sma - 1) * 100
    r = rsi(closes); sig, why = signal(pos, r, vs)
    step = lambda arr, n: [round(x, 6) for x in arr[::max(1, len(arr) // n)][-n:]]
    s7 = [p[i] for i in range(len(t)) if t[i] >= now - 7 * day]
    return {"coin": coin, "cur": cur, "price": price, "ch24": (price / ago(1) - 1) * 100, "ch7": (price / ago(7) - 1) * 100, "ch30": (price / ago(30) - 1) * 100,
            "hi30": hi, "lo30": lo, "hi90": max(p), "lo90": min(p), "pos": pos, "rsi": r, "sma20": sma, "vs": vs, "signal": sig, "why": why,
            "spark7": step(s7, 56), "spark30": step(last30, 60), "at": int(time.time())}

def live_price(coin, cur):
    """Real-time spot price: Coinbase (updates every second, no key); CoinGecko's lighter price call if Coinbase doesn't have the pair."""
    if coin in SYM:
        try: return float(_get(f"https://api.coinbase.com/v2/prices/{SYM[coin]}-{cur.upper()}/spot")["data"]["amount"]), "coinbase"
        except Exception: pass
    return float(_get(f"https://api.coingecko.com/api/v3/simple/price?ids={coin}&vs_currencies={cur}")[coin][cur]), "coingecko"

def live(coin, cur):
    key = f"{coin}|{cur}"
    try: cache = json.loads(LIVE.read_text(encoding="utf-8"))
    except Exception: cache = {}
    hit = cache.get(key)
    if hit and time.time() - hit["at"] < LIVE_TTL: return hit
    try:
        price, src = live_price(coin, cur)
        cache[key] = hit = {"price": price, "src": src, "at": time.time()}
        LIVE.parent.mkdir(exist_ok=True); LIVE.write_text(json.dumps(cache), encoding="utf-8")
        return hit
    except Exception:
        if hit and time.time() - hit["at"] < 120: return hit      # brief hiccup: the widget shows the age
        raise

def fetch(coin, cur):
    u = f"https://api.coingecko.com/api/v3/coins/{coin}/market_chart?vs_currency={cur}&days=90"
    return shape(coin, cur, _get(u)["prices"])

def handle(h, method):
    q = urllib.parse.parse_qs(urllib.parse.urlparse(h.path).query)
    coin = re.sub(r"[^a-z0-9-]", "", q.get("coin", ["bitcoin"])[0].lower())[:30] or "bitcoin"
    cur = re.sub(r"[^a-z]", "", q.get("cur", ["usd"])[0].lower())[:4] or "usd"
    if q.get("live"):
        try: return h.send(json.dumps(live(coin, cur)))
        except Exception as e: return h.send(json.dumps({"error": str(e)[:120]}), code=500)
    key = f"{coin}|{cur}"
    try: cache = json.loads(CACHE.read_text(encoding="utf-8"))
    except Exception: cache = {}
    hit = cache.get(key)
    if hit and time.time() - hit["at"] < TTL: return h.send(json.dumps(hit["d"]))
    try:
        d = fetch(coin, cur)
        cache[key] = {"at": time.time(), "d": d}; CACHE.parent.mkdir(exist_ok=True); CACHE.write_text(json.dumps(cache), encoding="utf-8")
        h.send(json.dumps(d))
    except Exception as e:
        if hit: return h.send(json.dumps(hit["d"]))      # offline / rate limited: show the last answer
        h.send(json.dumps({"error": str(e)[:120]}), code=500)

if __name__ == "__main__":   # self-check on made-up prices (no network)
    import math
    H = 3_600_000; t0 = 1_700_000_000_000
    def series(f): return [[t0 + i * H, f(i)] for i in range(90 * 24)]
    down = shape("bitcoin", "usd", series(lambda i: 100_000 - i * 12 + math.sin(i) * 20))   # steady fall -> cheap
    up = shape("bitcoin", "usd", series(lambda i: 50_000 + i * 12 + math.sin(i) * 20))      # steady climb -> hot
    flat = shape("bitcoin", "usd", series(lambda i: 70_000 + math.sin(i / 40) * 500))
    assert down["signal"] in ("buy", "accumulate") and down["rsi"] < 35 and down["pos"] < 5, down
    assert up["signal"] == "hot" and up["rsi"] > 70, up
    assert flat["signal"] in ("wait", "accumulate", "buy", "hot") and len(flat["spark7"]) == 56 and len(flat["spark30"]) == 60
    assert abs(rsi([1, 2, 3] + [4] * 20) - 100) < 1e-6 or rsi([1, 2, 3] + [4] * 20) > 50
    # live price: Coinbase first, CoinGecko fallback, 3 s cache shared by all phones, stale-but-recent answer on a hiccup
    import tempfile
    LIVE = Path(tempfile.mkdtemp()) / "l.json"; calls = []
    def fake(u):
        calls.append(u)
        if "coinbase" in u: return {"data": {"amount": "87123.45"}}
        return {"bitcoin": {"usd": 87000}}
    _get = fake
    a = live("bitcoin", "usd"); b = live("bitcoin", "usd")
    assert a["price"] == 87123.45 and a["src"] == "coinbase" and len(calls) == 1 and b["at"] == a["at"], (a, calls)
    _get = lambda u: (_ for _ in ()).throw(OSError("no")) if "coinbase" in u else {"dogecoin": {"php": 9.5}}
    assert live("dogecoin", "php")["src"] == "coingecko"
    print("ok", down["signal"], round(down["rsi"]), up["signal"], round(up["rsi"]), flat["signal"])
