"""Crypto news: headlines and links only (no article text) -> data/news.json"""
import json, re, time, urllib.parse, urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime

D = "data"
MARKET = ["crypto market", "Bitcoin price", "crypto regulation", "crypto exchange hack OR scam", "Sri Lanka cryptocurrency"]
TAGS = [("Regulation", ["sec ", "regulat", "ban", "lawsuit", "court", "law", "central bank", "tax"]),
        ("Security", ["hack", "exploit", "stolen", "breach", "drained"]),
        ("ETF / funds", ["etf", "fund", "institution", "treasury"]),
        ("Warning", ["scam", "fraud", "collapse", "bankrupt", "ponzi", "crash", "delist"])]


def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64) Chrome/124.0",
                                               "Accept": "application/rss+xml, application/xml, */*"})
    with urllib.request.urlopen(req, timeout=25) as r:
        return r.read()


def gnews(q):
    url = "https://news.google.com/rss/search?q=" + urllib.parse.quote(q + " when:7d") + "&hl=en&gl=US&ceid=US:en"
    raw = fetch(url)
    try: root = ET.fromstring(raw)
    except ET.ParseError: root = ET.fromstring(raw.split(b"</rss>")[0] + b"</rss>")
    out = []
    for it in root.iter("item"):
        g = lambda t: (it.find(t).text or "").strip() if it.find(t) is not None else ""
        title, link, src = g("title"), g("link"), "Google News"
        if " - " in title: title, src = title.rsplit(" - ", 1)
        try: dt = parsedate_to_datetime(g("pubDate"))
        except Exception: dt = None
        if title and link: out.append({"title": title, "link": link, "source": src, "date": dt.date().isoformat() if dt else "", "_dt": dt})
    return out


def tag(t):
    low = " " + t.lower() + " "
    return [n for n, ws in TAGS if any(w in low for w in ws)]


def main():
    try: coins = json.load(open(f"{D}/results.json"))["coins"][:15]
    except Exception: coins = []
    cut = datetime.now(timezone.utc) - timedelta(days=7)
    seen, market, by, status = set(), [], {}, []

    def clean(x): return {"title": x["title"], "link": x["link"], "source": x["source"], "date": x["date"], "tags": tag(x["title"])}

    def take(items, limit):
        out = []
        for x in sorted(items, key=lambda x: x["_dt"] or cut, reverse=True):
            if x["link"] in seen or (x["_dt"] and x["_dt"] < cut): continue
            seen.add(x["link"]); out.append(clean(x))
            if len(out) >= limit: break
        return out

    ok = 0
    for q in MARKET:
        try: market += take(gnews(q), 6); ok += 1
        except Exception as e: print(f"{q}: failed ({str(e)[:60]})")
        time.sleep(1)
    for c in coins:
        try:
            hits = [x for x in gnews(f'"{c["name"]}" crypto') if re.search(rf"\b{re.escape(c['name'])}\b|\b{re.escape(c['symbol'])}\b", x["title"], re.I)]
            by[c["id"]] = take(hits, 4)
        except Exception as e: print(f"{c['name']}: failed ({str(e)[:60]})")
        time.sleep(1)
    market.sort(key=lambda x: x["date"], reverse=True)
    out = {"generated": datetime.now(timezone.utc).isoformat(timespec="minutes"), "market": market[:15], "byCoin": {k: v for k, v in by.items() if v}}
    with open(f"{D}/news.json", "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, separators=(",", ":"))
    print(f"News: {ok} of {len(MARKET)} market searches worked, {len(out['market'])} market headlines, coin news for {len(out['byCoin'])} coins")


if __name__ == "__main__":
    try: main()
    except Exception as e: print("News step skipped:", str(e)[:100])
