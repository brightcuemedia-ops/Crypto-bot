"""Crypto dashboard: downloads prices (CoinGecko, Alternative.me) and analyses them -> data/results.json
Optional free CoinGecko Demo key: set it as the secret COINGECKO_KEY (faster and more reliable)."""
import csv, json, math, os, re, time, urllib.error, urllib.request
from collections import defaultdict
from datetime import datetime, timezone

API = "https://api.coingecko.com/api/v3"
KEY = os.environ.get("COINGECKO_KEY", "").strip()
D, N = "data", 40
PACE = 2.5 if KEY else 9
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124.0 Safari/537.36"
STABLE = {"usdt", "usdc", "dai", "usde", "fdusd", "tusd", "usds", "pyusd", "usd1", "busd", "usdd", "susds", "usdtb",
          "usdy", "gusd", "frax", "lusd", "usdp", "eurc", "susde", "usdg", "rlusd", "bfusd", "usdf", "usd0"}
SKIP = re.compile(r"wrapped|staked|bridged|restaked|liquid staking|\bweth\b|\bwbtc\b", re.I)
HS, BT = (1, 5, 7, 14, 20, 30, 90, 365), (1, 5, 7, 14, 20, 30)


def get(url, tries=5):
    h = {"User-Agent": UA, "accept": "application/json"}
    if KEY and "coingecko" in url: h["x-cg-demo-api-key"] = KEY
    for i in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=h), timeout=40) as r:
                return json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            if e.code in (429, 500, 502, 503, 504) and i < tries - 1:
                time.sleep(20 * (i + 1)); continue
            raise
        except Exception:
            if i < tries - 1: time.sleep(5); continue
            raise


def day(ts): return datetime.fromtimestamp(ts / 1000, timezone.utc).date().isoformat()


def load_prices():
    out = defaultdict(dict)
    try:
        with open(f"{D}/prices.csv", newline="", encoding="utf-8") as f:
            for r in csv.DictReader(f):
                out[r["coin"]][r["date"]] = (float(r["close"]), float(r["volume"] or 0))
    except Exception: pass
    return out


def download():
    prices = load_prices()
    mk = get(f"{API}/coins/markets?vs_currency=usd&order=market_cap_desc&per_page=80&page=1&sparkline=false")
    keep = []
    for c in mk:
        if c["symbol"].lower() in STABLE or SKIP.search(c["name"]): continue
        keep.append(c)
        if len(keep) == N: break
    ok = bad = 0
    for c in keep:
        try:
            j = get(f"{API}/coins/{c['id']}/market_chart?vs_currency=usd&days=365")
            prices[c["id"]] = {day(p[0]): (p[1], v[1]) for p, v in zip(j["prices"], j["total_volumes"])}
            ok += 1
        except Exception as e:
            bad += 1; print(f"  {c['id']}: failed ({str(e)[:60]})")
        time.sleep(PACE)
    extra = {}
    for name, fn in (("global", lambda: get(f"{API}/global")["data"]),
                     ("fx", lambda: get(f"{API}/simple/price?ids=bitcoin&vs_currencies=usd,lkr")["bitcoin"]),
                     ("fng", lambda: get("https://api.alternative.me/fng/?limit=90")["data"])):
        try: extra[name] = fn()
        except Exception as e: print(f"  {name}: failed ({str(e)[:60]})")
        time.sleep(PACE)
    os.makedirs(D, exist_ok=True)
    with open(f"{D}/prices.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f); w.writerow(["coin", "date", "close", "volume"])
        for cid, rows in prices.items():
            for d in sorted(rows): w.writerow([cid, d, rows[d][0], rows[d][1]])
    print(f"Downloaded history for {ok} coins ({bad} failed, old data kept for those)")
    return keep, prices, extra


def sma(a, n): return sum(a[-n:]) / n


def rsi(a, n=14):
    g = l = 0
    for i in range(len(a) - n, len(a)):
        d = a[i] - a[i - 1]; g += max(d, 0); l += max(-d, 0)
    return 50 if g + l == 0 else 100 if l == 0 else 100 - 100 / (1 + g / l)


def sg(x, y): return (x > y) - (x < y)


def trend(a):
    if len(a) < 51: return 0, "Not enough data", []
    r = rsi(a)
    pts = [(sg(a[-1], sma(a, 20)), "price above 20-day average", "price below 20-day average"),
           (sg(sma(a, 20), sma(a, 50)), "20-day average above 50-day average", "20-day average below 50-day average"),
           (sg(a[-1], a[-8]), "up over the last 7 days", "down over the last 7 days"),
           (1 if r > 52 else -1 if r < 48 else 0, "RSI above 50 (buyers stronger)", "RSI below 50 (sellers stronger)")]
    sc = sum(p[0] for p in pts)
    return sc, "Rising" if sc >= 2 else "Declining" if sc <= -2 else "Sideways", [p[1] if p[0] > 0 else p[2] for p in pts if p[0]]


def params(a):
    lr = [max(-.35, min(.35, math.log(a[i] / a[i - 1]))) for i in range(1, len(a)) if a[i - 1] > 0 and a[i] > 0]
    rec = lr[-20:]
    rms = lambda v: math.sqrt(sum(x * x for x in v) / max(1, len(v)))
    return max(.003, .5 * rms(lr[-120:]) + .5 * rms(rec)), max(-.004, min(.004, .15 * sum(rec) / max(1, len(rec))))


def band(last, mu, sig, h):
    m, s = mu * h, sig * math.sqrt(h); z = 1.2816 * s
    return last * math.exp(m - z), last * math.exp(m), last * math.exp(m + z), 50 * (1 + math.erf(m / (s * math.sqrt(2))))


def fmt(v): return round(v, 6 if v < 1 else 4 if v < 100 else 2)


def forecast(a):
    sig, mu = params(a)
    return {str(h): [fmt(x) for x in band(a[-1], mu, sig, h)[:3]] + [round(band(a[-1], mu, sig, h)[3])] for h in HS}


def accuracy(a):
    st = {h: [0, 0, 0, 0, 0] for h in BT}
    for t in range(60, len(a) - 1):
        sig, mu = params(a[max(0, t - 120):t + 1])
        for h in BT:
            if t + h >= len(a): continue
            lo, mid, hi, p = band(a[t], mu, sig, h); s = st[h]; s[0] += 1; s[3] += lo <= a[t + h] <= hi
            if a[t + h] != a[t]:
                s[2] += 1; s[4] += a[t + h] > a[t]; s[1] += (p >= 50) == (a[t + h] > a[t])
    return {str(h): [round(100 * s[1] / s[2]), round(100 * s[3] / s[0]), s[0], round(100 * s[4] / s[2])]
            for h, s in st.items() if s[2] >= 30}


def risk(a, rank):
    lr = [math.log(a[i] / a[i - 1]) for i in range(max(1, len(a) - 60), len(a)) if a[i - 1] > 0 and a[i] > 0]
    m = sum(lr) / len(lr); vol = 100 * math.sqrt(sum((x - m) ** 2 for x in lr) / max(1, len(lr) - 1))
    w = [a[i + 30] / a[i] - 1 for i in range(len(a) - 30)]
    worst = round(100 * min(w), 1) if w else 0
    p20 = round(100 * sum(x <= -.20 for x in w) / len(w)) if w else 0
    peak, dd = a[0], 0
    for x in a: peak = max(peak, x); dd = min(dd, x / peak - 1)
    level = "High" if vol > 5 or p20 >= 25 or rank > 25 else "Low" if vol < 2.5 and p20 < 8 else "Medium"
    return round(vol, 2), worst, p20, round(100 * dd), level


def analyse(keep, prices, extra):
    dates = {cid: sorted(r) for cid, r in prices.items()}
    ret = {}
    for cid, ds in dates.items():
        a = [prices[cid][d][0] for d in ds]
        ret[cid] = {ds[i]: math.log(a[i] / a[i - 1]) for i in range(1, len(a)) if a[i - 1] > 0 and a[i] > 0}
    btc = ret.get("bitcoin", {})
    res, stats = [], defaultdict(lambda: [0, 0.0, 0, 0])
    for c in keep:
        cid = c["id"]; ds = dates.get(cid, [])
        if len(ds) < 60: continue
        a = [prices[cid][d][0] for d in ds]; a = [x for x in a if x > 0]
        if abs(a[-1] - 1) < .03 and max(a[-90:]) < 1.05 and min(a[-90:]) > .95: continue   # looks like a stablecoin
        sc, label, why = trend(a)
        vol, worst, p20, dd, level = risk(a, c.get("market_cap_rank") or 99)
        common = [d for d in sorted(ret[cid]) if d in btc][-90:]
        beta = corr = None
        if len(common) > 30:
            x = [btc[d] for d in common]; y = [ret[cid][d] for d in common]
            mx, my = sum(x) / len(x), sum(y) / len(y)
            cov = sum((p - mx) * (q - my) for p, q in zip(x, y)); vx = sum((p - mx) ** 2 for p in x); vy = sum((q - my) ** 2 for q in y)
            if vx > 0 and vy > 0: beta, corr = round(cov / vx, 2), round(cov / math.sqrt(vx * vy), 2)
        r = lambda n: round(100 * (a[-1] / a[-1 - n] - 1), 2) if len(a) > n else None
        res.append({"id": cid, "symbol": c["symbol"].upper(), "name": c["name"], "rank": c.get("market_cap_rank"),
                    "price": fmt(a[-1]), "mcap": c.get("market_cap"), "vol24": c.get("total_volume"),
                    **{f"ret{k}": r(k) for k in (1, 5, 7, 14, 20, 30, 90, 365)},
                    "ago": {str(k): fmt(a[-1 - k]) for k in (1, 5, 7, 14, 20, 30, 90, 365) if len(a) > k},
                    "sma20": fmt(sma(a, 20)), "sma50": fmt(sma(a, 50)), "rsi": round(rsi(a)), "vol": vol, "worst30": worst,
                    "pFall20": p20, "maxdd": dd, "beta": beta, "corr": corr, "risk": level, "trend": label, "score": sc,
                    "why": why, "hi": fmt(max(a)), "lo": fmt(min(a)), "forecast": forecast(a), "acc": accuracy(a),
                    "spark": [fmt(x) for x in a[-90:]], "sparkEnd": ds[-1]})
        for t in range(60, len(a) - 7):
            lab = trend(a[:t + 1])[1]; f = a[t + 7] / a[t] - 1
            for k in (lab, "All"):
                s = stats[k]; s[0] += 1; s[1] += f; s[2] += f > 0; s[3] += f < 0
    bt = {k: {"n": s[0], "avgFwd7": round(100 * s[1] / s[0], 2), "pctUp": round(100 * s[2] / max(1, s[2] + s[3]))} for k, s in stats.items() if s[0]}
    g = extra.get("global") or {}
    fng = extra.get("fng") or []
    fx = extra.get("fx") or {}
    v7 = sorted(x["ret7"] for x in res if x["ret7"] is not None); v30 = sorted(x["ret30"] for x in res if x["ret30"] is not None)
    return {"generated": datetime.now(timezone.utc).isoformat(timespec="minutes"),
            "usdLkr": round(fx["lkr"] / fx["usd"], 2) if fx.get("lkr") and fx.get("usd") else None,
            "global": {"mcap": (g.get("total_market_cap") or {}).get("usd"), "btcDom": (g.get("market_cap_percentage") or {}).get("btc"),
                       "mcapChange24h": g.get("market_cap_change_percentage_24h_usd")},
            "fng": {"value": int(fng[0]["value"]), "label": fng[0]["value_classification"],
                    "avg30": round(sum(int(x["value"]) for x in fng[:30]) / len(fng[:30])),
                    "history": [int(x["value"]) for x in fng[:90]][::-1]} if fng else None,
            "market": {"median7": v7[len(v7) // 2] if v7 else None, "median30": v30[len(v30) // 2] if v30 else None,
                       "up7": round(100 * sum(x > 0 for x in v7) / len(v7)) if v7 else None},
            "backtest": bt, "coins": res}


def main():
    keep, prices, extra = download()
    out = analyse(keep, prices, extra)
    with open(f"{D}/results.json", "w", encoding="utf-8") as f:
        json.dump(out, f, separators=(",", ":"))
    c = defaultdict(int)
    for x in out["coins"]: c[x["trend"]] += 1
    print(f"Analysed {len(out['coins'])} coins: {dict(c)}")
    print("Backtest (7 days after each signal):", out["backtest"])


if __name__ == "__main__":
    main()
