from datetime import timedelta
from fetch import NOW, event, front, keywords, news, rank, section_of


def mk(label, price, change, vol):
    return {"label": label, "price": price, "change": change, "vol": vol}


old, fresh = (NOW - timedelta(days=30)).isoformat(), (NOW - timedelta(hours=5)).isoformat()
big = event("Polymarket", "a", "business", "Fed Decision in December?", "u", old, [mk("Hike", .6, .01, 900_000), mk("Cut", .1, -.02, 50_000)])
swing = event("Polymarket", "b", "world", "Will X happen?", "u", fresh, [mk("Yes", .4, .20, 40_000)])
thin = event("Kalshi", "c", "world", "Thin market", "u", old, [mk("Yes", .5, .40, 2_000)])
lists = rank([big, swing, thin])

assert [e["key"] for e in lists["stories"]] == ["a", "b", "c"]
assert [e["key"] for e in lists["movers"]] == ["b"]  # big moved < 3pts, thin is under the volume floor
assert [e["key"] for e in lists["new"]] == ["b"]
assert keywords("Will the Prime Minister of Israel resign by 2027?") == {"prime", "minister", "israel", "resign"}
pool = [{"title": t, "url": "u", "domain": "d", "words": keywords(t)} for t in
        ["Israel election called as coalition collapses", "Prime Minister of Israel faces vote", "Israel wins Eurovision",
         "Spain fires its prime minister", "Serbia votes", "Chile election results", "US election day"]]
hits = [n["title"] for n in news("Prime Minister of Israel after the next election?", pool)]
assert hits[0] == "Prime Minister of Israel faces vote" and "Israel wins Eurovision" not in hits  # 1-word overlap dropped
assert news("Next Prime Minister of Serbia?", pool) == []  # covers too little of the title, so Spain's PM doesn't match

# sections: first match wins, so a foreign election tagged politics + geopolitics is World news
assert section_of({"politics", "geopolitics", "global-elections"}) == "world"
assert section_of({"trump", "fed"}) == "business"
assert section_of({"nfl", "awards"}) == "sports"
assert section_of(category="Elections") == "politics" and section_of({"nvidia"}) is None
assert section_of({"politics", "senate-elections", "world-elections", "trump"}) == "politics"  # US race, not World
assert section_of({"pop-culture", "tech"}) == "culture" and section_of({"ai", "tech", "crypto", "science"}) == "tech"

# front page: at most one story per section, and the lead is the most newsworthy
evs = [big, swing, thin, event("Polymarket", "d", "business", "Other Fed story", "u", old, [mk("Yes", .5, 0, 800_000)])]
idx = {e["key"]: e for e in evs}
page = front({sid: rank([e for e in evs if e["section"] == sid]) for sid in
              ("sports", "crypto", "business", "tech", "world", "politics", "culture")}, idx)
picked = page["lead"] + page["secondary"]
assert page["lead"][0]["key"] == "a" and len({e["section"] for e in picked}) == len(picked)
assert "a" not in [e["key"] for e in page["rails"]["business"]]  # lead isn't repeated in its rail
print("ok")
