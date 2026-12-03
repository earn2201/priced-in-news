<p align="center">
  <img src="assets/icon.svg" width="72" height="72" alt="">
</p>

<h1 align="center">Priced In News</h1>

<p align="center">
  <b>The news, ranked by what prediction-market money says is happening.</b><br>
  <a href="https://earn2201.github.io/priced-in-news/"><b>Read it live →</b></a>
</p>

<p align="center">
  <a href="https://earn2201.github.io/priced-in-news/"><img src="assets/screenshot.png" alt="Priced In News front page" width="800"></a>
</p>

## What is this?

People bet real money on what will happen next on prediction markets like [Polymarket](https://polymarket.com) and [Kalshi](https://kalshi.com). So where the money is moving is a good signal for which stories matter right now and which way they're heading.

Priced In News turns that signal into a newspaper:

- **Front page:** the most newsworthy story of the day as the lead, four more top stories (one per section), a ticker of the biggest price swings, and the newest markets people are piling into.
- **Sections:** Politics, World, Business, Tech & Science, Crypto, Culture and Sports. Each section page lists its top stories, biggest movers and new markets.
- **Coverage:** each story links to matching headlines from major outlets (BBC, NYT, NPR, the Guardian, Al Jazeera, Axios and more), plus a one-click search for more coverage.
- **Story pages:** every outcome, a week of price history, matching headlines, the same question on the other platform (and how far apart the odds are), and the biggest positions.
- **Bets & Traders:** the day's biggest bets, Polymarket's top traders and the most-discussed markets.
- **Resolved:** last week's settled markets next to what the odds said seven days earlier.
- **Coming Up:** the most-traded markets closing in the next two weeks, like Fed decisions and inflation reports.
- **Resources:** a beginner's guide, the main platforms, data tools and reading. There's also an [RSS feed](https://earn2201.github.io/priced-in-news/feed.xml).

It updates every hour, costs nothing to run, and has no ads, accounts or tracking.

## How stories are ranked

| | |
|---|---|
| **Top stories** | Events with the most money traded in the last 24 hours. |
| **Biggest movers** | The largest 24-hour swings in odds, weighted by volume, so a big move in a busy market beats a wild swing in a thin one. Moves under 3 points, or on markets with under $25k traded, are ignored. |
| **New markets** | Opened in the last 72 hours and already drawing at least $10k. |
| **Same story, several markets** | Markets asking the same question, often one on each platform, are merged into one story. Its volume is the total, and the others are listed under it. |
| **The lead** | Volume, boosted by how far the odds moved today and by whether the press is covering it. |

To keep the page about news, not noise, it leaves out repeating markets ("Bitcoin up or down today?", daily weather) and single sports games. Sports shows season-long markets only: champions, awards, playoff races.

## How it works

```
GitHub Actions, every hour
  └─ fetch.py ─┬─ Polymarket API ─┐
               ├─ Kalshi API ─────┼─ sort into sections → rank → match headlines → data.json
               └─ ~20 news feeds ─┘   (+ Polymarket trades, holders, comments, leaderboard)
  └─ deploy to GitHub Pages

index.html: one static page that reads data.json; fetch.py also writes feed.xml
```

- No server, database or API keys: the market APIs and news feeds are all public.
- No dependencies: Python's standard library on the back end and plain JavaScript on the page.
- **Sections** come from the platforms' own tags (Polymarket) and categories (Kalshi).
- **Headlines** are matched to stories locally, by the uncommon words they share with the market's question.

## Run it yourself

```sh
git clone https://github.com/earn2201/priced-in-news.git && cd priced-in-news
python3 test_fetch.py      # quick self-check
python3 fetch.py           # ~1–2 min → data.json
python3 -m http.server     # open http://localhost:8000
```

To host your own copy for free, fork the repo, then go to **Settings → Pages → Source** and pick **GitHub Actions**. The included workflow rebuilds and redeploys every hour.

## Limits

- Odds are crowd bets, not facts or forecasts from experts. Thin markets can be noisy.
- Headline matching is keyword-based, so some stories have no matched headlines. Every story still has a "More coverage" search link.
- Kalshi reports volume in contracts, not dollars, so its dollar figures are estimates (contracts × price).
- Charts, positions, bets, traders and resolved markets are Polymarket-only. Kalshi doesn't publish who trades.

## Credits

Market data from [Polymarket](https://polymarket.com) and [Kalshi](https://kalshi.com). Headlines and links belong to their publishers. Nothing here is financial advice.
