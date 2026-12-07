# Tally: five-minute demo script

Start with `Run Tally.bat` (double-click). The app opens at http://localhost:8501 on the **Home** page, which is the whole pitch on one page. Click **Open the app** to go into the working tools; the **Home** button in the switch at the top brings you back.

Say throughout: Tally *describes past trading*. It never recommends a trade.

## 1. The pitch (30 seconds)
On the Home page, scroll slowly past the hero and the three tool cards while you say:
"Prediction-market traders on Kalshi and Polymarket can't easily see what their own trading costs them or how they compare with others. Tally is three tools: an audit of your own history, a read on what Reddit is saying, and a look at where the money trades." Then click **Open the app**.

## 2. Edge Audit, Kalshi (1 min 30 s)
- You land on **Edge Audit**, platform **Kalshi**. Drag `test_files\demo_kalshi_sports_maker.csv` into the upload box (or click Browse files and pick it). Say it is a simulated professional: real public trades, picked to look like one.
- Point at the four numbers: fees ($2,381.94), 31% filled right away, 2% of the stake in longshots, win rate minus price -0.2 pts.
- **Profit and loss** tab: +$10,450.57 after fees (+6.2% on the stake). Hover the chart and the trade table to show the losses: the worst trade lost $2,500 and the best won about $10,000, and the account wins only about 55% of its trades.
- **Trader comparison** tab: "rests and waits / middle prices / large stakes"; ahead of 77% of 10,000 simulated traders. Say these are simulated, because Kalshi's data has no trader IDs.
- Optional: choose **Pro trader: fall football and basketball** (+$5,862.70, about half taker orders, so fees are higher at $2,898.54).

## 3. Edge Audit, Polymarket (1 min)
- Switch to **Polymarket**, choose **Pro trader: 2024 election** in the menu, open **Trader comparison**.
- Scroll to **Compared with real Polymarket traders**: +14.1% return after fees, ahead of 98% of the real wallets with a similar profile; the middle real wallet is at -0.1%.
- Say: no wallet address is ever stored or shown, only group figures of 20 or more.
- Show the **one-page PDF** download button.

## 4. Reddit Sentiment (1 min)
- Switch the tool to **Reddit Sentiment**. The time window is four boxes (start month and year, end month and year), set to July to December 2024; drag the week slider to Nov 4, 2024, marked ★ **Election Day**: tone for President and elections is -25, Bitcoin and crypto +4. Change the boxes to August 2025 to February 2026 to show the NFL season, where the kickoff, the playoffs and the Super Bowl weeks are starred.
- Say: bars show tone, the lines are the luck range; compare a topic with itself, not with other topics.
- Quick look at **Prediction-market communities**: r/Kalshi activity peaks in Feb-Mar 2026.
- Be honest about accuracy: the language model matched a 150-item hand check 77% of the time (See "How it works").

## 5. Market Information (45 seconds)
- Switch to **Market Information**. **Trading over time**: Kalshi grew to about $2 billion a month in late 2025.
- **Prices and results**: takers lose about a cent per contract before fees; makers gain.

## 5b. Rule Lab (45 seconds, optional)
- Switch to **Rule Lab**, pick the example **Longshots right after a market opens**, press **Test this rule**: it lost about 60% of the money staked.
- Open **Where it worked**, and say that a result is only believable if it holds in every slice and in both halves of the period.

## 5c. Joint Markets and the wrong-file check (1 minute, optional)
- In **Edge Audit**, choose **Joint Markets**. Drag `demo_joint_kalshi.csv` into the Kalshi box and `demo_joint_polymarket.csv` into the Polymarket box (a matched pair: one sports trader on both platforms).
- **Scorecard** shows the whole history in words; **Platform comparison** puts Kalshi and Polymarket side by side (fees are charged by each platform's own schedule); **Topics** shows where the money was made or lost across both. Open **Same events**: 30 games were traded on both platforms, 23 on the same side and 7 on opposite sides; the table shows the price paid on each platform for the same team. Say a price gap can come from the game moving between the two trades.
- Wrong-file check: drop the Polymarket file into the Kalshi box (or in the **Kalshi** section): a red error says it belongs to the other platform.

## 6. Close (15 seconds)
"Everything is descriptive, built on public data (Becker's Kalshi and Polymarket datasets and Reddit's Arctic Shift archive), and runs on this laptop. Next steps: live data, more platforms, and a landing page."

## If something goes wrong
- App will not open: close the black window, double-click `Run Tally.bat` again.
- Page looks stuck: refresh the browser (F5); upload the file again.
- The four demo files are in `test_files` (two Kalshi, two Polymarket) plus the joint pair `demo_joint_kalshi.csv` and `demo_joint_polymarket.csv`; Polymarket ones need the platform switch on Polymarket first.


