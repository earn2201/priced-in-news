<img src="assets/icon.svg" width="64" height="64" alt="">

# Priced In News

**Live:** https://earn2201.github.io/priced-in-news/

A dashboard that uses prediction-market volume to summarize current events. It shows three lists: top stories, biggest movers and hot new markets. Data comes from Polymarket and Kalshi, and each event links to matching headlines from ~20 public news RSS feeds. Sports are excluded.

## Run locally

```sh
python3 test_fetch.py               # self-check of the ranking logic
python3 fetch.py                    # ~2 min (Kalshi has to be paged in full) → data.json
python3 -m http.server              # open http://localhost:8000
```

No dependencies, standard library only.

## Deploy (free)

1. Push to a public GitHub repo.
2. Settings → Pages → Source: **GitHub Actions**.
3. `.github/workflows/update.yml` rebuilds `data.json` and redeploys every hour (and on every push to `main`).
