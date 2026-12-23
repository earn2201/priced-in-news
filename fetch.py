"""Pull Polymarket + Kalshi, sort events into news sections, build a front page, attach matching headlines, write data.json."""
import email.utils, gzip, json, math, re, sys, time, urllib.error, urllib.parse, urllib.request
import xml.etree.ElementTree as ET
from xml.sax.saxutils import escape
from datetime import datetime, timedelta, timezone

NOW = datetime.now(timezone.utc)
DAY, WEEK = timedelta(days=1), timedelta(days=7)
SITE = "https://earn2201.github.io/priced-in-news/"  # used for links in the RSS feed
TOP = 10  # per list, per section
MIN_MOVER_VOL = 25_000  # 24h $ volume a market needs before its move counts
MIN_MOVE = 0.03  # ignore moves under 3 points
NEW_WINDOW = timedelta(hours=72)
MIN_NEW_VOL = 10_000
SOON = timedelta(hours=24)  # Kalshi markets closing sooner are daily noise (weather, crypto ranges)
PM_EXCLUDE_TAGS = {"recurring", "up-or-down", "daily"}
KALSHI_EXCLUDE_FREQ = {"fifteen_min", "hourly", "daily", "weekly"}  # Kalshi's version of "recurring"
SECTIONS = [("politics", "Politics"), ("world", "World"), ("business", "Business"), ("tech", "Tech & Science"),
            ("crypto", "Crypto"), ("culture", "Culture"), ("sports", "Sports")]  # menu order
# (section, Polymarket tags, Kalshi categories). First match wins, and Polymarket tags overlap a lot: "trump" lands on
# almost everything and "world-elections" on US races too, so US politics is caught before World.
RULES = [
    ("sports", {"sports", "esports", "nfl", "nba", "mlb", "nhl", "soccer", "football", "basketball", "tennis", "golf"},
     {"Sports"}),
    ("culture", {"pop-culture", "culture", "movies", "music"}, {"Entertainment", "Social", "Mentions"}),
    ("tech", {"tech", "ai", "science", "weather", "climate"}, {"Science and Technology", "Health", "Climate and Weather"}),
    ("crypto", {"crypto"}, {"Crypto"}),
    ("business", {"economy", "finance", "business", "macro-indicators", "fed", "federal-reserve"},
     {"Economics", "Financials", "Companies", "Commodities"}),
    ("politics", {"united-states", "us-presidential-election", "congress", "senate-elections", "midterms", "scotus"}, set()),
    ("world", {"geopolitics", "world", "global-elections", "world-elections"}, {"World"}),
    ("politics", {"politics", "elections", "trump"}, {"Politics", "Elections"}),
]
# Kalshi's Elections/Politics categories mix in foreign races; these words send them to World
FOREIGN = re.compile(r"prime minister|chancellor|parliament|knesset|\b(israel|israeli|france|french|uk|britain|british|"
                     r"germany|german|spain|spanish|canada|canadian|japan|korea|india|brazil|mexico|ukraine|russia|china|"
                     r"iran|serbia|hungary|poland|italy|australia|argentina|colombia|chile|peru|taiwan)\b", re.I)
KALSHI = "https://api.elections.kalshi.com/trade-api/v2"
GAMMA, DATA = "https://gamma-api.polymarket.com", "https://data-api.polymarket.com/v2"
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
announced officially continue continues happen this""".split())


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


def section_of(tags=frozenset(), category=None):
    # ponytail: unmatched events (~0.5%) are dropped; add tags to SECTIONS if something notable goes missing
    return next((sid for sid, pm_tags, k_cats in RULES if tags & pm_tags or category in k_cats), None)


def event(platform, key, section, title, url, created, markets, **extra):
    markets.sort(key=lambda m: m["vol"], reverse=True)
    return {"platform": platform, "key": key, "section": section, "title": title, "url": url, "created": created,
            "vol": round(sum(m["vol"] for m in markets)), "markets": markets, "news": [], "story": key, "related": [],
            **extra}


def polymarket():
    events = []
    for offset in range(0, 1000, 100):  # top 1000 events by 24h volume, so smaller sections aren't empty
        page = json.loads(get(f"https://gamma-api.polymarket.com/events?active=true&closed=false"
                              f"&order=volume24hr&ascending=false&limit=100&offset={offset}"))
        for e in page:
            tags = {t["slug"] for t in e.get("tags") or []}
            section = section_of(tags)
            if PM_EXCLUDE_TAGS & tags or not section or (section == "sports" and "games" in tags):  # season-long only
                continue
            markets = [{"label": m.get("groupItemTitle") or m["question"],
                        "price": float(json.loads(m["outcomePrices"])[0]),
                        "change": m.get("oneDayPriceChange") or 0,
                        "vol": m.get("volume24hr") or 0,
                        "token": json.loads(m.get("clobTokenIds") or "[null]")[0], "cond": m.get("conditionId")}
                       for m in e.get("markets", [])
                       if m.get("active") and not m.get("closed") and m.get("outcomePrices")]
            if markets:
                events.append(event("Polymarket", "pm:" + e["id"], section, e["title"],
                                    f"https://polymarket.com/event/{e['slug']}", e.get("createdAt"), markets,
                                    slug=e["slug"], comments=e.get("commentCount") or 0, end=e.get("endDate")))
    return events


def kalshi():
    # Kalshi can't sort by volume, so page every open market (~160 pages, ~2 min)
    section = {}
    for s in json.loads(get(f"{KALSHI}/series"))["series"]:
        sid = section_of(category=s.get("category"))
        # sports series marked "annual" are season-long (Super Bowl, Heisman); the rest are single games
        if sid and s.get("frequency") not in KALSHI_EXCLUDE_FREQ and (sid != "sports" or s.get("frequency") == "annual"):
            section[s["ticker"]] = sid
    by_event, created, closes, cursor = {}, {}, {}, ""
    while True:
        page = json.loads(get(f"{KALSHI}/markets?status=open&mve_filter=exclude&limit=1000&cursor={urllib.parse.quote(cursor)}"))
        for m in page["markets"]:
            price, prev = float(m.get("last_price_dollars") or 0), float(m.get("previous_price_dollars") or 0)
            vol = float(m.get("volume_24h_fp") or 0) * price  # ponytail: contracts × last price ≈ $ volume
            if vol < 1000 or m["event_ticker"].split("-")[0] not in section \
                    or ts(m["close_time"]) < NOW + SOON:
                continue
            by_event.setdefault(m["event_ticker"], []).append(
                {"label": m.get("yes_sub_title") or m["title"], "price": price,
                 "change": round(price - prev, 4) if prev else 0, "vol": vol, "title": m["title"]})
            created[m["event_ticker"]] = min(created.get(m["event_ticker"], m["created_time"]), m["created_time"])
            closes[m["event_ticker"]] = min(closes.get(m["event_ticker"], m["close_time"]), m["close_time"])
        cursor = page.get("cursor")
        if not cursor:
            break
    out = []
    for t, ms in by_event.items():
        sid = section[t.split("-")[0]]
        if sid == "politics" and FOREIGN.search(ms[0]["title"]):
            sid = "world"
        out.append(event("Kalshi", "k:" + t, sid, ms[0]["title"], f"https://kalshi.com/markets/{t.split('-')[0].lower()}",
                         created[t], ms, end=closes[t]))
    return out


def labels(e):
    # outcome names (people, teams, games), skipping dates, numbers and yes/no that every "by...?" market shares
    return {m["label"].lower() for m in e["markets"][:10] if not re.search(r"\d|\?", m["label"])} - {"yes", "no", "other"}


def same_story(a, b):
    # ponytail: one title's words must all appear in the other's, or the outcomes overlap. Looser overlap mostly finds
    # siblings ("Japan Core CPI" vs "Core CPI", "Dune: Rotten Tomatoes score" vs "Werwulf: ..."), not the same story.
    wa, wb = keywords(a["title"]), keywords(b["title"])
    return len(wa & wb) >= 2 and (wa <= wb or wb <= wa or len(labels(a) & labels(b)) >= 3)


def merge(events):
    """Fold events asking the same question into one story led by the most-traded; the story's volume is the total."""
    leads = []
    for e in sorted(events, key=lambda e: e["vol"], reverse=True):
        lead = next((l for l in leads if same_story(l, e)), None)
        if lead:
            lead["related"].append(e)
            lead["vol"] += e["vol"]
            e["story"] = lead["key"]
        else:
            leads.append(e)
            e["related"], e["story"] = [], e["key"]


def first_per_story(events):
    seen = set()
    return [e for e in events if not (e["story"] in seen or seen.add(e["story"]))]


def rank(events, n=TOP):
    stories = sorted((e for e in events if e["story"] == e["key"]), key=lambda e: e["vol"], reverse=True)[:n]
    movers = []
    for e in events:  # best-scoring market per event, so one event can't flood the list
        hot = [m for m in e["markets"] if m["vol"] >= MIN_MOVER_VOL and abs(m["change"]) >= MIN_MOVE]
        if hot:
            m = max(hot, key=lambda m: abs(m["change"]) * math.log10(m["vol"]))
            movers.append({**e, "markets": [m], "score": abs(m["change"]) * math.log10(m["vol"])})
    movers = first_per_story(sorted(movers, key=lambda e: e["score"], reverse=True))[:n]
    new = first_per_story(sorted((e for e in events if e["created"] and ts(e["created"]) > NOW - NEW_WINDOW
                                  and e["vol"] >= MIN_NEW_VOL), key=lambda e: e["vol"], reverse=True))[:n]
    return {"stories": stories, "movers": movers, "new": new}


def newsworthy(e):
    # ponytail: hand-tuned; volume, boosted by today's biggest real move and by having press coverage
    move = max((abs(m["change"]) for m in e["markets"] if m["vol"] >= MIN_MOVER_VOL), default=0)
    return e["vol"] * (1 + 5 * move) * (1.5 if e["news"] else 1)


def front(sections, idx):
    """Front page from every section but Sports: lead, up to 4 secondaries (one per section), ticker, new, rails."""
    news_sections = [sid for sid, *_ in SECTIONS if sid != "sports"]
    candidates = {e["key"] for sid in news_sections for e in sections[sid]["stories"] + sections[sid]["movers"]}
    ranked = sorted((idx[k] for k in candidates), key=newsworthy, reverse=True)
    picks, used = [], set()
    for e in ranked:
        if e["section"] not in used:
            picks.append(e)
            used.add(e["section"])
        if len(picks) == 5:
            break
    taken = {e["story"] for e in picks}
    return {"lead": picks[:1], "secondary": picks[1:],
            "ticker": sorted((e for sid in news_sections for e in sections[sid]["movers"]),
                             key=lambda e: e["score"], reverse=True)[:8],
            "new": sorted((e for sid in news_sections for e in sections[sid]["new"]),
                          key=lambda e: e["vol"], reverse=True)[:6],
            "rails": {sid: [e for e in sections[sid]["stories"] if e["story"] not in taken][:3] for sid in news_sections}}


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
    return [{k: h[k] for k in ("title", "url", "domain")} for _, h in hits[:6]]


def top3(e):
    # front-runners among the 5 most-traded outcomes (the most-traded alone are often long shots)
    return sorted(e["markets"][:5], key=lambda m: m["price"], reverse=True)[:3]


def slim(e, idx):
    # movers are copies holding one market, so title/news come from the original event
    o = idx[e["key"]]
    return {"key": o["key"], "section": o["section"], "platform": o["platform"], "title": o["title"], "url": o["url"],
            "created": o["created"], "end": o.get("end"), "vol": o["vol"], "news": o["news"],
            "markets": [{k: m[k] for k in ("label", "price", "change", "vol")} for m in top3(e)],
            "related": [{"platform": r["platform"], "title": r["title"], "url": r["url"], "label": top3(r)[0]["label"],
                         "price": top3(r)[0]["price"]} for r in o["related"]]}


def kalshi_title(e):
    # Kalshi's market listing has no event title; fetch it only for events we show
    if e["key"].startswith("k:") and not e.get("titled"):
        e["title"], e["titled"] = json.loads(get(f"{KALSHI}/events/{e['key'][2:]}"))["event"]["title"], True


def who(name, pseudonym, wallet):
    # users without a username show up as their wallet address ("0xADDRESS-123"); use the pseudonym or a short address
    return name if name and not re.fullmatch(r"(0x)?[0-9a-fA-F]{30,}(-\d+)?", name) else pseudonym or wallet[:6] + "…" + wallet[-4:]


def details(e, idx):
    """The story page: every outcome, all headlines and merged markets, plus a week's chart and the biggest positions."""
    d = {**slim(e, idx), "markets": [{k: m[k] for k in ("label", "price", "change", "vol")}
                                     for m in sorted(e["markets"][:10], key=lambda m: m["price"], reverse=True)[:8]],
         "comments": e.get("comments"), "chart": [], "holders": []}
    m = top3(e)[0]
    if m.get("token"):  # Polymarket only; Kalshi has no public holder data
        try:
            hist = json.loads(get(f"{DATA}/prices-history?token_id={m['token']}&interval=1w&bucketSeconds=10800"))["data"]
            d["chart"], d["chart_label"] = [round(p["price"], 3) for p in hist], m["label"]
            tokens = json.loads(get(f"{DATA}/holders?condition={m['cond']}&limit=5"))["data"]
            d["holders"] = sorted(({"who": who(h["name"], h["pseudonym"], h["proxy_wallet"]), "wallet": h["proxy_wallet"],
                                    "side": "No" if h["outcome_index"] else "Yes",
                                    "value": round(h["amount"] * (1 - m["price"] if h["outcome_index"] else m["price"]))}
                                   for t in tokens for h in t["holders"]), key=lambda h: h["value"], reverse=True)[:6]
        except (OSError, ValueError, KeyError) as err:  # extras; never sink the run
            print("details", e["key"], err, file=sys.stderr)
    return d


def discussed(events):
    """Polymarket events with the most comments in the last 24 hours, among the 40 most-commented overall."""
    out = []
    for e in sorted((e for e in events if e.get("comments")), key=lambda e: e["comments"], reverse=True)[:40]:
        cs = json.loads(get(f"{GAMMA}/comments?parent_entity_type=Event&parent_entity_id={e['key'][3:]}"
                            f"&limit=100&order=createdAt&ascending=false"))
        e["today"] = sum(ts(c["createdAt"]) > NOW - DAY for c in cs)  # ponytail: caps at 100, shown as "100+"
        out.append(e)
    return sorted(out, key=lambda e: (e["today"], e["comments"]), reverse=True)[:10]


def bets(by_slug):
    """The biggest Polymarket trades of the last 24 hours on events in our sections."""
    trades, cursor = [], ""
    for _ in range(5):  # 500 trades of $10k+ cover roughly 16 hours
        page = json.loads(get(f"{DATA}/trades?limit=500&filterType=CASH&filterAmount=10000" +
                              (f"&cursor={cursor}" if cursor else "")))
        trades += page["data"]
        cursor = page["pagination"].get("next_cursor")
        if not cursor or trades[-1]["timestamp"] < (NOW - DAY).timestamp():
            break
    out = [{"key": e["key"], "market": t["title"], "side": t["side"], "outcome": t["outcome"], "price": t["price"],
            "cash": round(t["size"] * t["price"]), "who": who(t["name"], t["pseudonym"], t["proxy_wallet"]),
            "wallet": t["proxy_wallet"], "time": datetime.fromtimestamp(t["timestamp"], timezone.utc).isoformat()}
           for t in trades if (e := by_slug.get(t["event_slug"])) and t["timestamp"] >= (NOW - DAY).timestamp()
           and .05 <= t["price"] <= .95]  # 98¢ trades on near-certain outcomes are parking cash, not a view
    return sorted(out, key=lambda b: b["cash"], reverse=True)[:15]


def traders():
    """Polymarket's profit leaderboard for the day, week and month."""
    return {period: [{"who": who(r["user_name"], "", r["user_id"]), "wallet": r["user_id"], "pnl": round(r["pnl"]),
                      "vol": round(r["volume"])}
                     for r in json.loads(get(f"{DATA}/leaderboard?timePeriod={period}&orderBy=PNL&limit=10"))["data"]]
            for period in ("day", "week", "month")}


def resolved():
    """The biggest Polymarket events settled in the last week, with the odds 7 days before they closed."""
    out = []
    for offset in range(0, 500, 100):
        page = json.loads(get(f"{GAMMA}/events?closed=true&order=volume&ascending=false&limit=100&offset={offset}"
                              f"&end_date_min={(NOW - 2 * WEEK).strftime('%Y-%m-%dT%H:%M:%SZ')}"))
        for e in page:
            tags = {t["slug"] for t in e.get("tags") or []}
            section = section_of(tags)
            try:
                closed = ts(e["closedTime"].replace(" ", "T"))
            except (KeyError, AttributeError, ValueError):
                continue
            if PM_EXCLUDE_TAGS & tags or not section or (section == "sports" and "games" in tags) or closed < NOW - WEEK:
                continue
            ms = [m for m in e.get("markets", []) if m.get("outcomePrices") and m.get("clobTokenIds")
                  and json.loads(m["outcomePrices"])[0] in ("0", "1")]  # skips 50-50 and unsettled markets
            if not ms:
                continue
            # the outcome that won, or for "by...?" events where nothing happened, the most-traded market
            m = next((m for m in ms if json.loads(m["outcomePrices"])[0] == "1"),
                     max(ms, key=lambda m: m.get("volumeNum") or 0))
            start = int((closed - WEEK).timestamp())

            def before(m):  # last price on record 7 days before the close
                hist = json.loads(get(f"{DATA}/prices-history?token_id={json.loads(m['clobTokenIds'])[0]}&asOf={start}"))["data"]
                return hist[0]["price"] if hist else None

            p = before(m)
            if p is None:
                continue
            yes = json.loads(m["outcomePrices"])[0] == "1"
            race = yes and len(ms) > 1 and e.get("negRisk")  # one winner among many, not a ladder of "by" dates
            if race:  # did the winner lead the 5 most-traded outcomes a week out?
                rivals = [before(r) for r in sorted(ms, key=lambda r: r.get("volumeNum") or 0, reverse=True)[:5] if r is not m]
                called = p >= max((r for r in rivals if r is not None), default=0)
            else:  # yes/no: was it on the right side of 50%?
                called = (p >= .5) == yes
            out.append({"title": e["title"], "url": f"https://polymarket.com/event/{e['slug']}", "section": section,
                        "label": m.get("groupItemTitle") or m["question"], "yes": yes, "before": round(p, 3),
                        "called": called, "race": bool(race), "closed": closed.isoformat(),
                        "vol": round(e.get("volume") or 0)})
            if len(out) == 15:
                return out
    return out


def upcoming(events):
    """The most-traded events set to close in the next two weeks, soonest first."""
    soon = [e for e in events if e.get("end") and NOW < ts(e["end"]) <= NOW + 2 * WEEK and e["vol"] >= MIN_NEW_VOL
            and "this week" not in e["title"].lower()]  # Kalshi's weekly series aren't marked weekly
    return sorted(sorted(soon, key=lambda e: e["vol"], reverse=True)[:30], key=lambda e: e["end"])


def feed(page):
    """RSS for the front page's lead, top stories and biggest movers."""
    items = []
    for e in page["lead"] + page["secondary"] + page["ticker"]:
        m = top3(e)[0]
        move = f", {m['change'] * 100:+.1f} points in 24 hours" if m["change"] else ""
        items.append(f"<item><title>{escape(e['title'])}</title><link>{SITE}#/story/{urllib.parse.quote(e['key'])}</link>"
                     f"<guid isPermaLink=\"false\">{escape(e['key'])}-{NOW:%Y%m%d}</guid>"
                     f"<description>{escape(m['label'])} at {round(m['price'] * 100)}%{move}.</description></item>")
    return (f'<?xml version="1.0" encoding="utf-8"?><rss version="2.0"><channel><title>Priced In News</title>'
            f"<link>{SITE}</link><description>The news, ranked by what prediction-market money says is happening."
            f"</description><lastBuildDate>{email.utils.format_datetime(NOW)}</lastBuildDate>{''.join(items)}"
            f"</channel></rss>")


def optional(f, *args):
    """An extra page's data, or nothing if its API breaks; one dead endpoint shouldn't freeze the whole site."""
    try:
        return f(*args)
    except (OSError, ValueError, KeyError) as err:
        print(f.__name__, "failed:", err, file=sys.stderr)
        return []


def main():
    pm, ks = polymarket(), kalshi()
    events = pm + ks
    idx = {e["key"]: e for e in events}
    # rank twice: a wide first pass picks candidates, then twins merge and the lists are cut to TOP
    wide = {sid: rank([e for e in events if e["section"] == sid], 2 * TOP) for sid, *_ in SECTIONS}
    pool = headlines()
    sections = {}
    for sid, lists in wide.items():
        shown = [idx[k] for k in {e["key"] for lst in lists.values() for e in lst}]
        for e in shown:
            kalshi_title(e)
        merge(shown)
        sections[sid] = rank(shown)
        for e in shown:
            e["news"] = news(e["title"], pool)
            if e["related"]:
                print(f"{sid:8} merged  {e['title'][:50]}  <=  " + " | ".join(r["title"][:40] for r in e["related"]),
                      file=sys.stderr)
    page = front(sections, idx)
    talk, big, soon = optional(discussed, pm), optional(bets, {e["slug"]: e for e in pm}), upcoming(events)
    keys = ({e["key"] for lists in sections.values() for lst in lists.values() for e in lst}
            | {e["key"] for e in talk + soon} | {b["key"] for b in big})
    for k in keys:
        kalshi_title(idx[k])
        idx[k]["news"] = news(idx[k]["title"], pool)
    out = {"updated": NOW.isoformat(timespec="seconds"),
           "sections": [{"id": sid, "name": name} for sid, name, *_ in SECTIONS],
           "front": {k: ({sid: [slim(e, idx) for e in v] for sid, v in lst.items()} if k == "rails"
                         else [slim(e, idx) for e in lst]) for k, lst in page.items()},
           "pages": {sid: {k: [slim(e, idx) for e in lst] for k, lst in lists.items()} for sid, lists in sections.items()},
           "details": {k: details(idx[k], idx) for k in keys},
           "discussed": [{**slim(e, idx), "today": e["today"], "comments": e["comments"]} for e in talk],
           "bets": big, "traders": optional(traders) or {"day": [], "week": [], "month": []}, "resolved": optional(resolved), "upcoming": [slim(e, idx) for e in soon]}
    with open("data.json", "w") as f:
        json.dump(out, f)
    with open("feed.xml", "w") as f:
        f.write(feed(page))


if __name__ == "__main__":
    main()
