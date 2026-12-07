# Tally

An independent fee-and-edge audit for event-contract traders on Kalshi and Polymarket (BFIN 4260 prototype). A switch at the top of the page picks the platform; everything below it uses that platform's fees, markets and public data.

## Running the app

Double-click `Run Tally.bat`. A black window opens, and a few seconds later your browser opens the app at http://localhost:8501. Keep the black window open while you use the app; close it to stop the app.

Or, from a terminal in this folder:

```
C:\Users\gentilg1\tally-env\Scripts\python.exe -m streamlit run app.py
```

While the app is running, http://localhost:8501/?tool=audit, `?tool=sentiment` and `?tool=market` open straight on a tool, `?tool=rules` on Rule Lab. With no link ending, the app opens on Home. A script for a five-minute demo is in `DEMO_SCRIPT.md`.

## Layout

- `app.py` - the web app (Streamlit). It opens on **Home** (the landing page, `home_page.py` + `landing.html`), and a switch at the top moves between Home and the three tools (Edge Audit, Reddit Sentiment, Market Information). For the Edge Audit it has the Kalshi / Polymarket switch, upload box, sample-account buttons, the four numbers, then one tab for each part of the audit (profit and loss, win rate by price, trader comparison, leagues and bet types, explanation), and two downloads of the audit (a one-page PDF and a text file).
- `home_page.py`, `landing.html`, `static/landing/` - the Home page: the landing page (what Tally is, the three tools with screenshots, a tab viewer of the Edge Audit, built and planned tools, about, limits, pilot link). It is drawn in a frame inside the app; its buttons press the app's own tool switch, so "Open the app" goes straight to the working tools. The pictures in `static/landing/shots` are screenshots of the app; retake them if the app changes. `.streamlit/config.toml` turns on the static folder.
- `charts.py` - the profit-and-loss chart, the price-band chart, the comparison chart and the league and bet-type chart.
- `report.py` - the four headline numbers, the plain-language summary, the text download and the disclaimer.
- `pdf_report.py` - the one-page PDF download.
- `platforms.py` - everything that differs between the platforms (file columns, fee rules, how markets are grouped, which public data to compare with, the disclaimer). The audit, the comparison, the reports and the PDF read it, so a tool written once works on both platforms.
- `polymarket_markets.py` - sorts Polymarket markets by topic and bet type from their titles, and holds Polymarket's taker fee rates.
- `real_traders.py` - the comparison with real Polymarket wallets: labels each wallet like a trade history, builds the table of groups of similar wallets, and finds the group a history belongs to.
- `reddit_topics.py` - the Reddit topic rules, text clean-up and tone score (used when the Reddit tables are built). `sentiment.py` - the weekly and monthly figures the Reddit page shows, from the count tables. `sentiment_page.py` and `sentiment_charts.py` - the Reddit Sentiment page and its charts.
- `Run Tally.bat` - starts the app and opens it in the browser.
- `.streamlit/config.toml` - the app's colours (blue accent, off-white background) and a setting that hides Streamlit's "Deploy" button. Without it the app shows Streamlit's default red.

- `data/benchmark.csv` - win rate versus price for every price from 1 to 99 cents, for takers and makers, for all markets and for sports only. Built from the Becker Kalshi dataset. The app reads this file, not the raw trades.
- `data/stake_sizes.csv` - how many dollars a public trade puts at stake (the 5th to the 95th percentile), for all markets and for sports only. Built from the same dataset; used to call a history's stakes small, medium or large.
- `data/polymarket_benchmark.csv`, `data/polymarket_stake_sizes.csv`, `data/polymarket_monthly.csv` - the same for Polymarket (for all markets, sports, politics and crypto), plus how much was traded each month. Built from the Becker dataset by `scripts/build_polymarket_benchmark.py`.
- `data/polymarket_traders.csv` - for each group of similar real Polymarket wallets (at least 20 wallets per group), how their returns spread. No wallet address and no single wallet is in it. Built by `scripts/build_polymarket_traders.py`.
- `data/demo_kalshi_*.csv`, `data/demo_polymarket_*.csv` - the four demo traders (copies are in `test_files/`, see "Demo traders" below); the audit offers one of them as its example download.
- `data/sample_beginner.csv`, `data/sample_careful.csv`, `data/polymarket_sample_*.csv` - the earlier sample accounts. They are no longer in the app; the tests still use them as fixed examples.
- `schema.py` - the columns a trade-history file must have, reading an uploaded file, and the check that it is usable.
- `fees.py` - the Kalshi fee formula and the list of series that charge a fee on resting orders.
- `audit.py` - the Edge Audit: the four numbers, the profit and loss, and the split by league and bet type, computed from a trade history.
- `markets.py` - reads the league and the bet type of a market from its ticker.
- `trader_profile.py` - the trader profile (order style, price range, stake size) and the simulated traders a result is compared with.
- `tests/fixtures/summer_trader.csv` - 110 real sports trades from May to August 2025, a fixed upload example for the tests.
- `test_files/demo_*.csv` - the four demo traders as files, for the live demo: upload one in the Edge Audit.
- `tests/` - automated checks. Run with `C:\Users\gentilg1\tally-env\Scripts\python.exe -m pytest .`
- `scripts/` - one-off data preparation scripts (not part of the app).
- `requirements.txt` - packages the app needs. `requirements-dev.txt` adds the data-preparation and test packages.

## Where things live outside this folder

These are kept out of OneDrive so thousands of files are not synced.

- Python environment: `C:\Users\gentilg1\tally-env`
- Extracted Kalshi data (about 4 GB): `C:\Users\gentilg1\tally-raw\extracted`

## Rebuilding the benchmark

```
C:\Users\gentilg1\tally-env\Scripts\python.exe -I scripts\extract_kalshi_sample.py "..\data.tar.zst" C:\Users\gentilg1\tally-raw\extracted C:\Users\gentilg1\tally-raw\listing_full.tsv 1
C:\Users\gentilg1\tally-env\Scripts\python.exe -I scripts\build_benchmark.py C:\Users\gentilg1\tally-raw\extracted data\benchmark.csv
C:\Users\gentilg1\tally-env\Scripts\python.exe -I scripts\build_stake_sizes.py C:\Users\gentilg1\tally-raw\extracted data\stake_sizes.csv
```

## Trade-history file (the app's input)

A CSV with one row per filled order. All eight columns must be present.

| Column | Meaning |
|---|---|
| `trade_time` | when the order filled, `YYYY-MM-DD HH:MM:SS` (UTC) |
| `ticker` | Kalshi market ticker |
| `market_title` | plain-language name of the market |
| `side` | the contract bought: `yes` or `no` |
| `price_cents` | price paid per contract, 1 to 99 |
| `contracts` | number of contracts bought |
| `role` | `taker` (filled right away) or `maker` (resting limit order) |
| `result` | how the market settled: `yes` or `no`; left blank if the market has not settled |

## The four audit numbers

1. **Fees** - total fees and fees as a share of the money staked, worked out from Kalshi's fee schedule (the version effective 7 July 2026, saved as `..\kalshi-fee-schedule.pdf`). Taker orders are charged 0.07 x contracts x price x (1 - price), rounded up to the next cent per order. Resting (maker) orders are charged 0.0175 x contracts x price x (1 - price), rounded up the same way, but only in the series the schedule lists (for example NFL, college football and MLB game winners), and at double that rate on combos; in every other series a resting order is free. There is no settlement fee. Three limits: the schedule is applied to every trade whatever its date, so fees on older trades may differ from what was charged at the time; the schedule's formula note describes finer rounding than its own fee table shows, and the table is what the code follows; and every combo (KXMVE) trade pays double the maker rate, including the "uncorrelated NFL combos" the schedule exempts, because a ticker does not show which combos those are.
2. **Taker share** - share of orders that filled right away instead of resting as limit orders.
3. **Longshot share** - share of the stake in contracts priced under 15 cents.
4. **Excess return by price band** - win rate minus price paid, in four bands (1-14c, 15-39c, 40-60c, 61-99c), next to the benchmark for traders in the same role at the same prices. Each band also carries a margin showing how far luck alone could move the number; bands with fewer than 30 settled trades are marked as not enough data.

## Profit and loss

Added on top of the four numbers. For trades in markets that have settled: a winning contract pays one dollar, a losing one pays nothing, so profit before fees is the payout minus the stake, and profit after fees also takes off the fees worked out above. Trades in markets that have not settled are left out. The app shows both figures, the after-fees return on the money staked, a running total over time, and a table of every trade. Gains are shown in green and losses in red, always with a plus or minus sign as well; pointing at the running-total chart shows the result before fees, the fees taken so far and the result after fees at that moment. Two limits: the file has no settlement time, so the running total counts each trade when its order filled, not when the market paid out; and every trade is treated as a buy held to settlement, because the file format has no way to show a position sold early.

## Trader profile and comparison

Also added on top of the four numbers.

**Trader profile.** Three labels read from the trade history, each shown with the number behind it and the same number for the public data:

| Label | Read from | Cut-offs |
|---|---|---|
| Order style | share of orders that filled right away | two thirds or more: fills right away; one third or less: rests and waits; otherwise mixes both |
| Price range | average price paid | under 40 cents: low; 40 to 60: middle; over 60: high |
| Stake size | the middle (median) stake per trade | below the 33rd percentile of public trades: small; above the 67th: large; otherwise medium |

The public data counts every trade from both sides, so it is always split 50/50 between orders that filled right away and resting orders, and its average price is always 50 cents. Public trades are single fills, so they run a little smaller than whole orders.

**Compared with similar traders.** The Kalshi public data has no user IDs, so there are no real accounts to compare with (Polymarket's has wallets: see "Real Polymarket traders"). Tally simulates 10,000 traders instead (always the same 10,000 for the same file) and shows where the history's profit after fees falls among them, in two ways:

- *Traders like you* - each simulated trader makes the history's settled trades over again: same order type, price, size and fees. Each trade wins as often as public trades of that order type at that price did. Everything except the outcomes is the same, so where the history sits comes down to which markets were picked and to luck.
- *All traders* - each simulated trader puts the same stakes into the same markets, but the order type and price of every trade are drawn from all the public trades, and fees are worked out for whatever is drawn. This shows the history against the market as a whole.

Limits: these are simulated traders, not real people; each simulated trade is decided on its own, so a trader who took several positions in one game looks slightly less risky than they were; and like profit and loss, only settled trades count.

## Leagues and bet types

Also added on top of the four numbers. Every trade is put in one league and one bet type, read from the series at the start of its ticker (the text before the first dash), with the rules in `markets.py`:

- **League** - NFL, college football, college basketball, women's college basketball, college baseball, NBA, WNBA, EuroLeague basketball, MLB, World Baseball Classic, NHL, soccer, tennis, golf, UFC and boxing, motor racing, cricket, esports, chess, pickleball, padel, cycling, marathon running, UFL, "Mixed sports" (combos across sports) and "Other markets" (anything else, including markets about what an announcer says or who plays the halftime show).
- **Bet type** - game winners (series ending in GAME, MATCH, FIGHT or RACE), point spreads (SPREAD), total points (TOTAL), player props (touchdowns, yards, points and the like), combos (series starting KXMVE) and "Other bets" (season-long winners and anything else).

For each league or bet type the app shows the number of trades, the stake and its share of the whole, the fees, the profit or loss after fees on settled trades (a bar chart, green for a gain and red for a loss, and a table), and the win rate minus price with its luck range. The public data column is the same benchmark as everywhere else in the app: all traders in the same role at the same prices, not that league alone. The league rules were checked against all 5,563 series in the public data. A league's code has to start the series (after `KX` and a lead-in such as `MVE` for combos or `ESPY` for awards), because the same letters turn up by accident elsewhere: NFL in `ARGINFLATION`, NBA in `COINBASE`. Limits: a series that names only a team or a school, such as who a team's next coach will be, names no league and lands in "Other markets"; a series that starts with a league's code but is about something off the field (the cover of a video game) is still counted in that league; soccer and tennis are one group each, whatever the league or tour; a series Kalshi adds later is only recognised if it follows the same naming; and most groups hold fewer than 30 settled trades, where the result is mostly luck. The benchmark's own list of sports markets (`scripts/build_benchmark.py`) is older and looser; the two disagree on about a quarter of one percent of sports volume.

## The tabs

The four numbers stay at the top of the audit. Below them, each part has its own tab: **Profit and loss**, **Win rate by price**, **Trader comparison** (the trader profile, the comparison with simulated traders and, on Polymarket, with real wallets), **Leagues and bet types**, **Risk and streaks**, **Price vs close** and **Explanation** (everything in words). The two download buttons (one-page PDF and text file) sit below the tabs.

## Risk and streaks

`risk.py` reads the trade ledger (settled trades only, in the order they filled, profit after fees) and reports the deepest slump (dollars below the previous high, with its dates and whether the total got back), the three deepest slumps, the longest losing and winning streaks, the best and worst day, the share of trades that made a profit, the average win and loss, the profit factor (dollars won per dollar lost) and the typical swing of a trade's return. The history starts at zero, so a first run of losses is already a slump. To separate skill from the luck of the order, the same trades are shuffled into random order 2,000 times (fixed seed, fewer shuffles for very long histories) and the 5th, 50th and 95th percentile of the deepest slump and the longest losing streak are shown next to the real ones. No range is shown below 10 settled trades. The chart is the "underwater" curve: how far below its highest point the running total sat after each trade. The paragraph is also in the Explanation tab and the text download; the one-page PDF does not have it.

## Price vs close

`closing.py` asks whether the market's price moved toward the side you bought after you bought it (closing line value, as professional bettors call it). For each trade the move is the closing price of the side bought minus the price paid, in cents. Because prices drift for reasons unrelated to skill (a 95 cent price cannot rise far; a resting order tends to be filled just before the price moves against it), every move is also set against the public data: the average move of all trades of the same role (taker or maker) at the same whole-cent price. The difference is the "move beyond the public data", shown overall, by price band, by order type and by league or topic, with a 95% luck range (its standard error), and in dollars (contracts times the excess move, before fees).

**What "closing price" means here.** The public data has no event start times, so the close is the volume-weighted price of the last hour of trading before the market's result was nearly settled, where "nearly settled" means the last trade at a price between 6 and 94 cents (on Polymarket the hour is 1,700 blocks, about 2.1 seconds each). For a market that trades while the event is played (a game, a vote count) this is not the pre-game line, so a move can come from play on the field. The tab says so. Trades made after that moment are left out, as are trades in markets with no closing price (not settled, under 100 dollars traded, a combo market, or not in the public data) and markets that traded fewer than 3 times in the closing hour; the tab counts each kind.

**Files.** `data\kalshi_closing.parquet` (260,000 settled markets, built by `scripts\build_kalshi_closing.py` in about 5 minutes from the extracted Kalshi data) and `data\kalshi_closing_benchmark.csv`; `data\polymarket_closing.parquet` and `data\polymarket_closing_benchmark.csv` (built by `scripts\build_polymarket_closing.py`: step `fills` streams the whole archive once into a private folder outside the project, keeping only a hash of the outcome token, block, price and size of each real fill, no address; step `tables` writes the two files). Polymarket's closing prices cover markets that settled cleanly to one of two outcomes. The app reads only the rows for the markets in the history, so the large parquet files stay on disk.

## Rebuilding the closing prices

```
C:\Users\gentilg1\tally-env\Scripts\python.exe -I scripts\build_kalshi_closing.py C:\Users\gentilg1\tally-raw\extracted <scratch dir>
C:\Users\gentilg1\tally-env\Scripts\python.exe -I scripts\build_polymarket_closing.py fills ..\data.tar.zst C:\Users\gentilg1\tally-raw\polymarket C:\Users\gentilg1\tally-raw\polymarket_closing
C:\Users\gentilg1\tally-env\Scripts\python.exe -I scripts\build_polymarket_closing.py tables C:\Users\gentilg1\tally-raw\polymarket C:\Users\gentilg1\tally-raw\polymarket_closing <scratch dir>
```

(then copy the four files into `data`; each script writes its outputs wherever the last argument says.)

Every comparison with the public data uses sports markets only. The data files also hold the figures for all Kalshi markets, and an earlier version of the app let the user pick between the two, but sports is most of the public data and the two give nearly the same figures (takers: -1.09 points for sports, -1.11 for all markets), so the choice was removed.

## The one-page PDF

"Download this audit (one-page PDF)" gives the audit on a single US Letter page to keep or print: the four numbers, the profit and loss with its running total, the win rate by price band, the trader profile, the comparison with simulated traders, the leagues and bet types, and the main points in words, with the disclaimer at the foot. The page is drawn directly with fpdf2 (text, boxes and four small charts), so it needs no browser and no image library. Limits: it shows the "Traders like you" comparison only, plus one sentence on the real-wallet comparison on Polymarket; it lists up to six leagues and six bet types, and when there are more it lists the five with the most money staked and adds the rest up in one row ("12 other leagues"); text that would not fit is made smaller, down to 5.5 points, to keep everything on one page; and a file name with letters outside the Western European alphabet shows a question mark in their place. The text download still has every paragraph and every number.

## Polymarket

Polymarket is built on a blockchain, and its public data differs from Kalshi's in ways that matter here.

- **Public data.** The Becker archive holds about 405 million Polymarket trade records (March 2023 to January 2026) plus all 408,863 markets. Every transaction also carries one extra "summary" record whose counterparty is the exchange contract; counting it would double the volume, so it is dropped. That leaves 239 million real fills, about 16 billion dollars of volume (sports 5.3, politics 4.8, crypto 3.5, other 2.5 billion). The older "legacy" trades (an automated market maker, before the order book) are left out. Each fill is one resting order (the maker) filled by one taker, and gives two opposite positions; each is counted once by role and price, the same way as the Kalshi benchmark. The benchmark is for all markets and for sports, politics and crypto.
- **Takers lose less than on Kalshi.** Across all Polymarket markets, taker positions won 0.29 points less often than their price implied (Kalshi sports: about 1.1). In sports it is 0.50 points; in politics 0.33.
- **No category in the data.** `polymarket_markets.py` sorts markets by keywords in their title and slug (sports, election politics, other politics, geopolitics, short Bitcoin markets, other crypto, economics, finance, tech, culture, weather, mentions, other). It is a guess: a market can be put in the wrong group, and so can pay the wrong fee rate.
- **Fees.** Polymarket's published schedule (docs.polymarket.com/trading/fees): fee = shares x rate x price x (1 - price), paid by takers only, never by makers, rounded to 5 decimal places. The rate is 0.05 for sports, election politics, finance, tech, combos, short Bitcoin markets and other markets, 0.01 for other crypto, other politics, economics, culture, weather and mentions, and 0 for geopolitics. Tally applies today's schedule to every trade. The `fee` column in the public data does not match the schedule and is almost always zero (most trades were fee-free), so it is not used. The result: fees Tally shows for older trades can be higher than what was charged.
- **File format.** The same eight columns as Kalshi, with `ticker` holding the market's slug, `side` and `result` holding outcome names (Yes, No, a team or a candidate) instead of yes or no, and `price_cents` allowed to have decimals (0.1 to 99.9) because Polymarket prices are not whole cents. A price is matched to the public data at its nearest whole cent.
- **Privacy.** The public data identifies traders by wallet address. Tally never stores or shows an address, and the project folder never holds one row per wallet. The benchmark build reads the taker field only to recognise the exchange contract; the real-trader build (below) turns each address into a 64-bit hash on the spot, keeps one row per hash in a private folder outside the project, and publishes only group tables. There is no box for a wallet address in the app.
- **Sample accounts.** Five demo accounts in `data/polymarket_sample_*.csv`, built by `scripts/build_polymarket_sample_accounts.py` from real fills in the sample files. Each is picked by trading style only (topic, order type, price range, stake size, period), by a fixed hash across the whole market and at most three fills from one market, so no wallet or person is behind one and wallet addresses are never read into them; the results are never looked at, so how each ends up (ahead or behind) is what the fills did. The styles: `sports_bettor` (120 trades, Sep 2025 to Jan 2026), `politics_bettor` (100, around the 2024 US election), `crypto_scalper` (150, 15-minute Bitcoin markets in January 2026), `longshot_hunter` (130, cheap outcomes, mostly taker) and `patient_maker` (130, resting orders). The longshot hunter ends far ahead in dollars although it wins less often than its prices implied: a few long-odds wins pay a lot, which is luck, not a method.
- **Real traders.** See "Real Polymarket traders" below.
- **Rebuild.** `scripts/extract_polymarket_sample.py` pulls the markets, the blocks and a sample of the trade files out of the archive (the full trade files do not fit on disk); `scripts/build_polymarket_benchmark.py` then streams every trade file once (about 8 minutes) and writes the tables.

## Real Polymarket traders

Unlike Kalshi, Polymarket's public trades name the wallet on each side, so a Polymarket audit can be compared with real traders as well as simulated ones. It is a section of the Trader comparison tab ("Compared with real Polymarket traders"), in the Explanation, the text download and one sentence of the PDF. It is only on the Polymarket side.

**How the table is built** (`scripts/build_polymarket_traders.py`, about 11 minutes for step 1). Step 1 streams every trade file once and adds up, for every wallet, its settled fills with the same rules as an uploaded history: each fill is a position held to settlement on the taker's or maker's side, the taker pays Polymarket's fee for the kind of market (today's schedule on every trade, as for any uploaded file) and the maker pays nothing, and only markets that settled cleanly to one of two outcomes count. 1.93 million wallets had at least one settled fill (456 million positions). A test checks the totals against the audit of the same fills written as a trade-history file. Step 2 leaves out wallets with fewer than 30 settled fills (1.08 million) and more than 10,000 (4,229: market makers and bots, which from about 3,000 fills on stop behaving like traders who take a side), labels the other 842 thousand wallets, and writes the table.

**Labels.** The same three as a history (order style by share of fills as taker, price range by average price, stake size by the public stake lines; `trader_profile.py` has the cut-offs), plus a topic: sports, politics, crypto or other kinds of markets if one holds at least half of the wallet's stake, otherwise mixed. A wallet's stake size is read without storing its median: more than half its fills under the public "small" line is small, more than half over the "large" line is large. The history is labelled the same way from its settled trades.

**Matching.** The table has a row for every group of at least 20 wallets that share all four labels (133 of the 135 possible groups qualify), for the three labels order style, price range and topic, for the two labels order style and price range, for order style alone, and for everyone. A history is matched with the most specific group that exists, and the app says when the match is looser than all four labels. Each group holds how many wallets it has, the share that made a profit after fees, the middle wallet's number of settled fills and the return at 21 points of the spread (the 1st, 5th, 10th ... 95th, 99th percentile).

**The measure.** Profit after fees as a percentage of the money staked, not dollars, so a large account and a small one can be compared. "Ahead of X%" is the share of wallets in the group with a lower return, read between the kept points.

**Limits.** A wallet is not always one person (a firm, a bot or a person with several wallets can look like one). A trader who sells before settlement is counted as two opposite bets held to the end: their profit comes out right, but the money staked is counted on both sides, so their return looks smaller than if the position were counted once; a history made only of held positions is therefore flattered a little. The data holds single fills, not whole orders (one market order that meets several resting orders is several fills). Fees are today's schedule on every trade, although most Polymarket trades were fee-free, so every return is lower than what was really made, for wallets and history alike. Positions created or closed outside the exchange (splitting and merging shares) are not seen. The topic and the fee rate come from the market's title and can be wrong. The caps (30 and 10,000 fills) are judgement calls. Past returns do not say how a trader will do next. Nothing in it recommends a trade.

**Rebuild.**

```
C:\Users\gentilg1\tally-env\Scripts\python.exe -I scripts\build_polymarket_traders.py wallets "..\data.tar.zst" C:\Users\gentilg1\tally-raw\polymarket data C:\Users\gentilg1\tally-raw\polymarket_wallets
C:\Users\gentilg1\tally-env\Scripts\python.exe -I scripts\build_polymarket_traders.py groups data C:\Users\gentilg1\tally-raw\polymarket_wallets
```

`C:\Users\gentilg1\tally-raw\polymarket_wallets\polymarket_wallets.parquet` (one row per wallet hash, 122 MB) stays outside OneDrive and outside the project; step 2 can be re-run from it in seconds if a cut-off changes.

## Reddit Sentiment

A second tool, chosen with the switch under the title ("Edge Audit" / "Reddit Sentiment"; a link ending in `?tool=sentiment` opens on it). It shows what Reddit's sports, politics, money and prediction-market communities talked about and how positive or negative their wording was. It describes past conversation only.

**Pages.** Above the tabs: the time window (four boxes, like a date of birth: start month and year, end month and year; Reddit was read for July to December 2024 and August 2025 to February 2026, and the week slider starts at the first week of the start month; weeks with an important event, such as Election Day or the Super Bowl, are starred, listed under the boxes and shaded on the one-topic chart), the communities to read, and whether to score posts, comments or both. Tabs: *Topics this week* (every topic of a chosen week, by number of posts, with its net tone and luck range), *One topic over time* (posts a week and net tone with a luck band, next to the tone of everything written, plus the week's top posts), *Prediction-market communities* (r/Kalshi, r/Polymarket, r/PredictionMarkets by month: activity, tone, what they write about) and *How it works*. The communities box includes r/Kalshi, r/Polymarket and r/PredictionMarkets for August 2025 on. Under the topics chart are brief notes on what each community talked about that week and a button for a detailed text report of the week; the prediction-market tab has its own month boxes, notes under both charts (no luck-range lines on the tone chart) and a detailed report button under each. All of it follows the slider and the boxes. The reports read `data/sentiment_community_posts*.csv` (top posts per community, built by `scripts/build_community_posts.py` from the raw Reddit files). The Market Information "Next to Reddit" tab uses the same four boxes.

**Data.** `scripts/fetch_reddit.py` downloads from the Arctic Shift archive (free, no key) into `C:\Users\gentilg1\tally-raw\reddit` (outside OneDrive). Large communities (r/politics, r/Conservative, r/nfl, r/nba, r/CFB, r/baseball, r/sportsbook, r/sportsbetting, r/wallstreetbets, r/Economics, r/Bitcoin): every post in the two windows, and a sample of up to 100 comments from each of three spread-out slots a day. The three prediction-market communities: every post and comment from August 2025 to November 2026. Author names are used only to flag bots and moderators and are never written to a file. `scripts/build_sentiment.py` scores everything and writes four count tables into `data/` (`sentiment_weekly.csv`, `sentiment_totals.csv`, `sentiment_top_posts.csv`, `sentiment_communities.csv`); `build_model_tone.py` then adds three model tables (`sentiment_model_*.csv`); the app reads only those.

**Topics** (`reddit_topics.py`). Ten: NFL, College football, NBA, MLB, President and elections, Congress, Economy and markets, Bitcoin and crypto, Prediction markets, Sports betting. An item gets a topic from keywords (matched as whole words), from the community it is in (everything in r/nfl is NFL, everything in r/sportsbook is Sports betting) and, for a comment, from the post it replies under. Sports topics are looked for only in sports communities and the other topics only elsewhere. Words that are also everyday words (Giants, Jets, Cardinals, Panthers) are left out.

**Tone.** A language model (`cardiffnlp/twitter-roberta-base-sentiment-latest`, run on the laptop's CPU with `torch` and `transformers`) calls each scored item positive, negative or neutral. It runs about 17 items a second, so `scripts/build_model_tone.py` scores a random sample: 5% of every large community's items and 20% of the prediction-market communities' (135,363 items, about 3.5 hours; it saves as it goes and can be restarted). **Net tone** = share positive minus share negative, in points, from the sample; the luck range is the 90% sampling range treating items as independent (comments in a thread are alike, so the true range is wider). A topic-week with fewer than 20 scored items is blank. Post counts and topic shares are of every item (word-rule build); only tone comes from the sample. Bot, moderator, removed and deleted items are left out; link posts are scored on their title. The first version used the VADER word list (still built by `build_sentiment.py`, and used as a fallback if the model tables are missing).

**Other parts of the page.** Plain-language paragraphs under the weekly table and the timeline; CSV downloads of the weekly table and of a topic's weekly numbers; for topics with a Polymarket segment (sports, politics, crypto), a chart of Reddit posts next to Polymarket trading in that whole segment, each as an index, from `data/polymarket_monthly.csv` (Polymarket data ends January 2026).
**Limits.** Tone measures the wording, not who the writer thinks will win. Levels differ by community and topic (Reddit politics is much more negative than sports talk), so compare a topic with itself over time. Comments are a sample, so only posts are counted as volume, and small topics have too few scored items to show a tone in many weeks. Keyword topics misplace some posts. Sarcasm fools a word list: `data/sentiment_handcheck.csv` holds a 150-item check made by `scripts/make_handcheck.py`, labelled blind by the AI assistant (so a sanity check, not a study). The language model matched the hand reading on 77% and had the opposite sign on 1 of 82 clearly positive or negative items; the VADER word list matched 57% with 19 opposite. `scripts/handcheck_for_a_second_reader.csv` is a blank copy of 50 items for a second person to label. Reddit users are not the market. Nothing here recommends a trade.

**Rebuild.**

```
C:\Users\gentilg1\tally-env\Scripts\python.exe -I scripts\fetch_reddit.py C:\Users\gentilg1\tally-raw\reddit both
C:\Users\gentilg1\tally-env\Scripts\python.exe -I scripts\build_sentiment.py C:\Users\gentilg1\tally-raw\reddit data
C:\Users\gentilg1\tally-env\Scripts\python.exe -I scripts\build_model_tone.py C:\Users\gentilg1\tally-raw\reddit C:\Users\gentilg1\tally-scratch\model data
```

The download takes a few hours and can be stopped and started again (finished months are skipped). The build takes a few minutes.

## Market Information

A third tool ("Market Information" in the switch under the title; `?tool=market` opens on it). It describes past trading on Kalshi or Polymarket for a kind of market (all, sports; on Polymarket also politics and crypto), in plain words and charts, with no advice. Code: `market_info.py` (table functions), `market_info_charts.py`, `market_info_page.py`; no new downloads, it reads tables already in `data/`.

**Tabs.** *Trading over time* (dollars and trades by month and year, from `kalshi_monthly.csv` / `polymarket_monthly.csv`; the last month of each is partial), *Prices and results* (win rate minus price in cents per contract, by price band, for takers before and after the fee at the platform's top rate - 7% Kalshi, 5% Polymarket - and for makers, from the benchmark tables), *Who trades* (trade sizes from the stake-size tables; for Polymarket only, the mix of real wallets by order style, price range, stake size and topic with the share that made a profit after fees, from `polymarket_traders.csv`, groups of 20 or more, never an address), *Next to Reddit* (Reddit posts on a sports, politics or crypto topic beside trading in that kind of market, as indexes; Kalshi has only sports because its monthly file splits only sports/other) and *How it works*. The communities box includes r/Kalshi, r/Polymarket and r/PredictionMarkets for August 2025 on. Under the topics chart are brief notes on what each community talked about that week and a button for a detailed text report of the week; the prediction-market tab has its own month boxes, notes under both charts (no luck-range lines on the tone chart) and a detailed report button under each. All of it follows the slider and the boxes. The reports read `data/sentiment_community_posts*.csv` (top posts per community, built by `scripts/build_community_posts.py` from the raw Reddit files). The Market Information "Next to Reddit" tab uses the same four boxes.

**New data file.** `data/kalshi_monthly.csv`, from `scripts/build_kalshi_monthly.py` (about a minute):

```
cd scripts
C:\Users\gentilg1\tally-env\Scripts\python.exe build_kalshi_monthly.py C:\Users\gentilg1\tally-raw\extracted ..\data
```

Kalshi's public data stops on November 25, 2025, so November 2025 is partial. Kalshi's data has no trader IDs, so it has no trader mix.

## Rule Lab

The fourth tool (`?tool=rules`, optional `&example=1..4` to open with an example already tested). The user describes a rule (entry
point in a market's life, side, price range, kind of market, dates, market size, fee) and `rule_lab.py` replays it over every settled
Kalshi market in the public data: a flat $100 on each matching market, held to settlement, after Kalshi's fee. It reports profit,
a luck test (the market assumed fair, normal approximation), the two halves of the period, slump and streak figures (`risk.py`),
and cuts by market size, price, league and year. A "fill" test drops markets where the entry hour traded fewer contracts than the
stake buys (without it, 1-cent prices dominate). The page counts the rules tried and says how likely a lucky one becomes.
Platform switch at the top (?platform=polymarket). Polymarket entry points use block numbers turned into times (1,700 blocks = 1 hour); the first-listed outcome plays the part of Yes; fees are the Polymarket taker schedule (makers pay nothing). The short text under each chart is written from the rule's own result (ule_lab_words.py), so it changes with the rule. Data: `data\rulelab_kalshi.parquet` (284,264 markets) from
`scripts\build_rule_lab.py <extracted_dir> <data_dir>` (about 5 minutes) and `data\rulelab_polymarket.parquet` (215,007 markets) from `scripts\build_rule_lab_polymarket.py <polymarket_dir> <private fills dir> <data_dir>` (needs the private fills of `build_polymarket_closing.py fills`; about 15 minutes). Page: `rule_lab_page.py`, chart `rule_lab_charts.py`,
tests `tests\test_rule_lab.py`.

## Joint Markets and the wrong-file check

The Edge Audit's platform switch has a third choice, **Joint Markets**: two upload boxes (one Kalshi CSV, one Polymarket CSV; either can be left empty) and an audit of both histories together. `joint.py` audits each file on its own platform's terms (its fees, its public data) and stacks the two ledgers, so every joint total is the sum of the two single-platform audits (tested). Its tabs are Scorecard, Platform comparison, Profit and loss (combined and per-platform running totals), Win rate by price, Topics (Kalshi sports by league, everything else by title keywords, folded into Sports / Politics / Crypto / Economy and finance / Other), Risk and streaks (`risk.py` on the combined ledger), Same events and Explanation, plus a text download (no PDF yet). Files: `joint.py` (engine), `joint_events.py` (same-event matching), `joint_report.py` (scorecard and wording), `joint_charts.py`, `joint_page.py`, `audit_widgets.py` (the number boxes, tables and risk tab that the Edge Audit and Joint Markets share), tests `test_joint.py`, `test_joint_events.py`, `test_joint_app.py`.

Same events: a Kalshi game-winner ticker (`KXMLBGAME-25MAY12STLPHI-PHI`) and a Polymarket game slug (`mlb-stl-phi-2025-05-12`) match on league, date and the two team codes, and the team each trade backed is read from the ticker suffix and the "A vs. B" title, so the page can say same side or opposite sides and which platform charged less for the same outcome. Other yes/no markets match only when the titles share at least 3 words and 60% of their words, and are labelled "Possible match". Limits: team abbreviations must agree between the platforms, only two-way game winners are matched by game, and the four single-platform demo files share no event. The joint demo pair below does.

`detect.py` tells the platforms apart by the market IDs (both use the same eight columns): a Kalshi ticker is uppercase with dashes, a Polymarket slug is lowercase words with dashes. A file whose IDs are the other platform's (or a mix of both) is refused with a red message ("Error: This file type is not supported for this section ... put the correct file data into the right market drop-down menu"; in Joint Markets it names the box instead). IDs that do not clearly look like either, or a Polymarket file with only yes/no sides and whole-cent prices, give a yellow warning and the audit goes ahead. Tests: `tests/test_detect.py`.

Joint demo pair: `test_files/demo_joint_kalshi.csv` (186 trades) and `test_files/demo_joint_polymarket.csv` (170 trades), built by `scripts/build_joint_accounts.py <kalshi extracted> <polymarket extracted> <out dir>`. Real public fills from 1 Sep to 22 Nov 2025 for one sports trader on both platforms: 30 games (NFL, NBA, NHL, MLB, college football and basketball) are traded on both, 23 on the same side and 7 on opposite sides, with the two first positions in each game taken within 3 hours of each other; the rest of each file is sports trading in games the other file does not have. As with the other pro demos the picks tilt slightly toward winners (EDGE 0.12), so results are not blind; this pair ends behind after fees on both platforms (about -$4,000 each), which is what the fills gave. No wallet address is read or written. The Polymarket side only has the public sample of trades (1 in 40 files), so some games have few fills.

## Demo traders

Four simulated professional traders, two per platform, as CSV files in `test_files/` (the upload-box demo; there is no demo menu any more): `demo_kalshi_sports_maker` (320 trades, May to Nov 2025), `demo_kalshi_fall_specialist` (260, Aug to Nov 2025), `demo_polymarket_election_pro` (280, Aug to Nov 2024) and `demo_polymarket_sports_pro` (300, Sep 2025 to Jan 2026). Built by `scripts/build_pro_accounts.py` (run it with the Kalshi extract, the Polymarket extract and `data` as the three folders).

They are real public trades (prices, sizes, times and market results are what happened; no wallet address is read), picked to look like a professional's: stakes mostly $40 to $3,000 (Polymarket up to $5,000), mostly middle and high prices with a few longshots, at most three fills in one market, and a mix of resting and buy-button orders. **They are not picked blind to the results.** Winning fills are weighted slightly heavier when picking (the `edge` of each account in the script), so each account beats the prices it paid by a few points, as skill would, yet still loses 40 to 45% of its trades. That weighting is the simulation; the app says the accounts are simulated. Results after fees: sports maker +$10,451 (+6.2% of stake), fall specialist +$5,863 (+4.0%), election pro +$23,120 (+14.1%), Polymarket sports pro +$15,742 (+14.0%). The edges were set per account so every account ends ahead after fees; the same weighting with a different seed would give different dollar results.

The earlier sample accounts (`sample_beginner`, `sample_careful`, `polymarket_sample_*`) and the eight upload files are no longer offered in the app. `scripts/build_sample_accounts.py` and `scripts/build_polymarket_sample_accounts.py` still rebuild them.
## Benchmark columns

| Column | Meaning |
|---|---|
| `segment` | `all` markets or `sports` only (classified by ticker prefix) |
| `role` | `taker` (crossed the spread) or `maker` (resting order) |
| `price` | price paid for the position, in cents |
| `trades`, `contracts`, `markets` | how much data is behind the row |
| `win_rate` | share of trades at this price that won |
| `excess_return_pp` | win rate minus price, in percentage points, before fees |
| `return_on_cost_pct` | the same gap as a percentage of the price paid |
| `excess_return_pp_by_contract` | the gap weighted by contracts instead of by trade |

## Data source

Jonathan Becker, "The Microstructure of Wealth Transfer in Prediction Markets" (jbecker.dev). Kalshi trades from July 2021 to 25 Nov 2025.

Fees: Kalshi, "Fee Schedule", last updated and effective 7 July 2026.

## Tools used

Claude Code (Anthropic), Python, pandas, NumPy, DuckDB, PyArrow, Streamlit, Plotly, fpdf2 (and pypdf in the tests), a RoBERTa sentiment model (cardiffnlp, via torch and transformers) and VADER (vaderSentiment) for Reddit tone, and the Arctic Shift archive for Reddit posts and comments.




