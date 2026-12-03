from datetime import timedelta
from fetch import NOW, event, front, keywords, merge, news, rank, section_of, who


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
# merging: cross-platform twins and same-question rewordings fold into one story; Dem vs GOP nominee don't
pm = event("Polymarket", "p1", "world", "Prime Minister of Israel after the next election?", "u", old, [mk("Gadi Eizenkot", .9, 0, 500_000)])
ks = event("Kalshi", "k1", "world", "Prime Minister of Israel after the 2026 election?", "u", old, [mk("Gadi Eisenkot", .9, 0, 90_000)])
dem = event("Polymarket", "d1", "politics", "Democratic Presidential Nominee 2028", "u", old, [mk("Gavin Newsom", .3, 0, 400_000)])
gop = event("Polymarket", "r1", "politics", "Republican Presidential Nominee 2028", "u", old, [mk("JD Vance", .5, 0, 300_000)])
math1 = event("Polymarket", "m1", "tech", "Which math problems will AI labs announce solving in 2026?", "u", old,
              [mk(n, .2, 0, 50_000) for n in ("Riemann Hypothesis", "P vs NP", "Navier-Stokes", "Goldbach")])
math2 = event("Polymarket", "m2", "tech", "Which math problems will be solved by end of 2027?", "u", old,
              [mk(n, .2, 0, 10_000) for n in ("Riemann Hypothesis", "P vs NP", "Navier-Stokes")])
jp = event("Polymarket", "j1", "business", "Japan Core CPI YoY in 2026", "u", old, [mk("Above 3%", .4, 0, 5_000)])
us = event("Kalshi", "c1", "business", "Core CPI YoY in November", "u", old, [mk("Above 3%", .4, 0, 50_000)])
merge([pm, ks, dem, gop, math1, math2, jp, us])
assert jp["story"] == "j1"  # different subject
assert ks["story"] == "p1" and pm["related"] == [ks] and pm["vol"] == 590_000
assert gop["story"] == "r1" and dem["related"] == []
assert math2["story"] == "m1"
assert [e["key"] for e in rank([pm, ks])["stories"]] == ["p1"]
# trader names: Polymarket's placeholder "0xADDRESS-123" falls back to the pseudonym, then a short address
assert who("Po1yamory", "Frozen-Bird", "0xabc") == "Po1yamory"
assert who("0x1a5c09d9a082aaf2a543b1fc7bce36c41dd8a375-1774", "Frozen-Bird", "0x1a5c09d9a082") == "Frozen-Bird"
assert who("0x1a5c09d9a082aaf2a543b1fc7bce36c41dd8a375-1774116788380", "", "0x1a5c09d9a082aaf2") == "0x1a5c…aaf2"
assert who("D7422D98eA0d5b6Dd942a8eEd1d2a61945bFd0", "Serene-Decision", "0xd742") == "Serene-Decision"
print("ok")
