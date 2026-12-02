"""Pull Polymarket + Kalshi, rank top stories / movers / new markets, attach matching news headlines, write data.json."""
import gzip, json, math, re, sys, time, urllib.error, urllib.parse, urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone

NOW = datetime.now(timezone.utc)
TOP = 15
MIN_MOVER_VOL = 25_000  # 24h $ volume a market needs before its move counts
MIN_MOVE = 0.03  # ignore moves under 3 points
NEW_WINDOW = timedelta(hours=72)
MIN_NEW_VOL = 10_000
SOON = timedelta(hours=24)  # Kalshi markets closing sooner are daily noise (weather, crypto ranges)
PM_EXCLUDE_TAGS = {"sports", "esports", "recurring", "up-or-down", "daily"}
KALSHI_EXCLUDE = {"Sports"}
KALSHI_EXCLUDE_FREQ = {"fifteen_min", "hourly", "daily", "weekly"}  # Kalshi's version of "recurring"
KALSHI = "https://api.elections.kalshi.com/trade-api/v2"
FEEDS = [
    "https://feeds.bbci.co.uk/news/world/rss.xml", "https://feeds.bbci.co.uk/news/business/rss.xml",
    "https://feeds.bbci.co.uk/news/technology/rss.xml", "https://feeds.npr.org/1001/rss.xml",
    "https://www.aljazeera.com/xml/rss/all.xml", "https://www.theguardian.com/world/rss",
    "https://www.theguardian.com/us-news/rss", "https://www.theguardian.com/business/rss",
    "https://rss.nytimes.com/services/xml/rss/nyt/World.xml", "https://rss.nytimes.com/services/xml/rss/nyt/Politics.xml",
    "https://rss.nytimes.com/services/xml/rss/nyt/Business.xml", "https://www.cnbc.com/id/100003114/device/rss/rss.html",
    "https://rss.politico.com/politics-news.xml", "https://feeds.washingtonpost.com/rss/world",
    "https://techcrunch.com/feed/", "https://www.coindesk.com/arc/outboundfeeds/rss/", "https://www.france24.com/en/rss",
    "https://www.cbsnews.com/latest/rss/main", "https://abcnews.go.com/abcnews/topstories",
    "https://feeds.skynews.com/feeds/rss/world.xml", "https://www.axios.com/feeds/feed.rss",
    "https://www.timesofisrael.com/feed/",
]
STOP = set("""will the and for who what which when how are next before after end than more less with from into its has
have does been being out price prices year week through during his her their say said get another announce
announced officially continue continues happen""".split())


def get(url, tries=6):
    req = urllib.request.Request(url, headers={"Accept-Encoding": "gzip", "User-Agent": "priced-in-news/0.1"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            body = r.read()
            return gzip.decompress(body) if r.headers.get("Content-Encoding") == "gzip" else body
    except urllib.error.HTTPError as e:
        if tries <= 1 or (e.code != 429 and e.code < 500):
            raise
        time.sleep(int(e.headers.get("Retry-After") or 0) or 2 ** (7 - tries))  # 2, 4, 8, 16, 32s
        return get(url, tries - 1)


def ts(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def event(platform, key, title, url, created, markets):
    markets.sort(key=lambda m: m["vol"], reverse=True)
    return {"platform": platform, "key": key, "title": title, "url": url, "created": created,
            "vol": round(sum(m["vol"] for m in markets)), "markets": markets, "news": []}


def polymarket():
    events = []
    for offset in range(0, 500, 100):  # top 500 events by 24h volume; anything below is too quiet to show
        page = json.loads(get(f"https://gamma-api.polymarket.com/events?active=true&closed=false"
                              f"&order=volume24hr&ascending=false&limit=100&offset={offset}"))
        for e in page:
            if PM_EXCLUDE_TAGS & {t["slug"] for t in e.get("tags") or []}:
                continue
            markets = [{"label": m.get("groupItemTitle") or m["question"],
                        "price": float(json.loads(m["outcomePrices"])[0]),
                        "change": m.get("oneDayPriceChange") or 0,
                        "vol": m.get("volume24hr") or 0}
                       for m in e.get("markets", [])
                       if m.get("active") and not m.get("closed") and m.get("outcomePrices")]
            if markets:
                events.append(event("Polymarket", "pm:" + e["id"], e["title"],
                                    f"https://polymarket.com/event/{e['slug']}", e.get("createdAt"), markets))
    return events


def kalshi():
    # Kalshi can't sort by volume, so page every open market (~160 pages, ~2 min)
    skip = {s["ticker"] for s in json.loads(get(f"{KALSHI}/series"))["series"]
            if s.get("category") in KALSHI_EXCLUDE or s.get("frequency") in KALSHI_EXCLUDE_FREQ}
    by_event, created, cursor = {}, {}, ""
    while True:
        page = json.loads(get(f"{KALSHI}/markets?status=open&mve_filter=exclude&limit=1000&cursor={urllib.parse.quote(cursor)}"))
        for m in page["markets"]:
            price, prev = float(m.get("last_price_dollars") or 0), float(m.get("previous_price_dollars") or 0)
            vol = float(m.get("volume_24h_fp") or 0) * price  # ponytail: contracts × last price ≈ $ volume
            if vol < 1000 or m["event_ticker"].split("-")[0] in skip \
                    or ts(m["close_time"]) < NOW + SOON:
                continue
            by_event.setdefault(m["event_ticker"], []).append(
                {"label": m.get("yes_sub_title") or m["title"], "price": price,
                 "change": round(price - prev, 4) if prev else 0, "vol": vol, "title": m["title"]})
            created[m["event_ticker"]] = min(created.get(m["event_ticker"], m["created_time"]), m["created_time"])
        cursor = page.get("cursor")
        if not cursor:
            break
    return [event("Kalshi", "k:" + t, ms[0]["title"], f"https://kalshi.com/markets/{t.split('-')[0].lower()}",
                  created[t], ms) for t, ms in by_event.items()]


def rank(events):
    stories = sorted(events, key=lambda e: e["vol"], reverse=True)[:TOP]
    movers = []
    for e in events:  # best-scoring market per event, so one event can't flood the list
        hot = [m for m in e["markets"] if m["vol"] >= MIN_MOVER_VOL and abs(m["change"]) >= MIN_MOVE]
        if hot:
            m = max(hot, key=lambda m: abs(m["change"]) * math.log10(m["vol"]))
            movers.append({**e, "markets": [m], "score": abs(m["change"]) * math.log10(m["vol"])})
    movers = sorted(movers, key=lambda e: e["score"], reverse=True)[:TOP]
    new = sorted((e for e in events if e["created"] and ts(e["created"]) > NOW - NEW_WINDOW and e["vol"] >= MIN_NEW_VOL),
                 key=lambda e: e["vol"], reverse=True)[:TOP]
    return {"stories": stories, "movers": movers, "new": new}


def keywords(title):
    words = (w.lower() for w in re.findall(r"[A-Za-z]+", title))
    return {w[:-1] if len(w) > 4 and w.endswith("s") else w for w in words if len(w) > 2 and w not in STOP}


def headlines():
    pool, seen = [], set()
    for url in FEEDS:
        try:
            items = ET.fromstring(get(url)).iter("item")
        except (OSError, ET.ParseError):  # one dead feed shouldn't sink the run
            continue
        for it in items:
            title, link = (it.findtext("title") or "").strip(), (it.findtext("link") or "").strip()
            if link.startswith(("http://", "https://")) and title.lower() not in seen:
                seen.add(title.lower())
                pool.append({"title": title, "url": link, "domain": urllib.parse.urlparse(link).netloc.removeprefix("www."),
                             "words": keywords(title)})  # descriptions add too many loose matches
    return pool


def news(title, pool):
    # ponytail: rare-word-weighted overlap against ~700 feed headlines; swap in a search API if matches feel thin
    keys = keywords(title)
    if len(keys) < 2:
        return []
    idf = {w: math.log(len(pool) / (1 + sum(w in h["words"] for h in pool))) for w in keys}
    total = sum(idf.values())
    # a match must cover most of the title's rare words, so "Prime Minister of Serbia" doesn't pull in Spain's PM
    hits = [(sum(idf[w] for w in keys & h["words"]), h) for h in pool if len(keys & h["words"]) >= 2]
    hits = [(score, h) for score, h in hits if score >= 0.65 * total]
    hits.sort(key=lambda s: s[0], reverse=True)
    return [{k: h[k] for k in ("title", "url", "domain")} for _, h in hits[:4]]


def main():
    events = polymarket() + kalshi()
    lists = rank(events)
    shown = {e["key"]: e for lst in lists.values() for e in lst}
    pool = headlines()
    for key, e in shown.items():
        if key.startswith("k:"):  # Kalshi market listing has no event title; fetch it only for what we show
            e["title"] = json.loads(get(f"{KALSHI}/events/{key[2:]}"))["event"]["title"]
        e["news"] = news(e["title"], pool)
        print(f"{len(e['news'])} news  {e['title'][:70]}", file=sys.stderr)
    for lst in lists.values():
        for e in lst:
            e.update(title=shown[e["key"]]["title"], news=shown[e["key"]]["news"])
            for m in e["markets"]:
                m.pop("title", None)
            e["markets"] = e["markets"][:3]
    with open("data.json", "w") as f:
        json.dump({"updated": NOW.isoformat(timespec="seconds"), **lists}, f)


if __name__ == "__main__":
    main()
