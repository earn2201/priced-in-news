from datetime import timedelta
from fetch import NOW, event, keywords, news, rank


def mk(label, price, change, vol):
    return {"label": label, "price": price, "change": change, "vol": vol}


old, fresh = (NOW - timedelta(days=30)).isoformat(), (NOW - timedelta(hours=5)).isoformat()
big = event("Polymarket", "a", "Fed Decision in December?", "u", old, [mk("Hike", .6, .01, 900_000), mk("Cut", .1, -.02, 50_000)])
swing = event("Polymarket", "b", "Will X happen?", "u", fresh, [mk("Yes", .4, .20, 40_000)])
thin = event("Kalshi", "c", "Thin market", "u", old, [mk("Yes", .5, .40, 2_000)])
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
print("ok")
