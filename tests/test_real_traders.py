"""Real Polymarket traders: the wallet build follows the same rules as an uploaded history, the groups hold no single wallet, and the app shows the comparison."""
import io
import json
import re
import sys
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd
import pyarrow as pa
import pytest
from streamlit.testing.v1 import AppTest

import real_traders
from audit import run_audit
from platforms import POLYMARKET
from real_traders import GRID, GRID_COLUMNS, MIN_WALLETS, TRAITS, ahead_of, build_groups, compare_real, profile_wallets
from schema import read_trades
from trader_profile import compare, describe

ROOT = Path(__file__).parent.parent
DATA = ROOT / "data"
sys.path.insert(0, str(ROOT / "scripts"))
import build_polymarket_traders as build  # noqa: E402

SMALL, LARGE = 2.73, 12.59
MARKETS = pd.DataFrame({
    "question": ["Chiefs vs. Bills", "Will Bitcoin reach $150,000 in December?", "Will it rain?"],
    "slug": ["nfl-chiefs-vs-bills-2025-11-02", "will-bitcoin-reach-150000-in-december", "rain"],
    "closed": [True, True, True],
    "outcome_prices": [json.dumps(p) for p in (["1", "0"], ["0", "1"], ["0.5", "0.5"])],      # the last is a voided market
    "clob_token_ids": [json.dumps(t) for t in (["A_YES", "A_NO"], ["B_YES", "B_NO"], ["C_YES", "C_NO"])],
})
OUTCOMES = {"A_YES": ("Chiefs", "Bills"), "A_NO": ("Bills", "Chiefs"), "B_YES": ("Yes", "No"), "B_NO": ("No", "Yes")}
SLUGS = {"A": MARKETS["slug"][0], "B": MARKETS["slug"][1]}
TITLES = {"A": MARKETS["question"][0], "B": MARKETS["question"][1]}
WINNERS = {"A": "Chiefs", "B": "No"}
EXCHANGE = build.EXCHANGES[0]
# (maker, taker, maker_asset_id, taker_asset_id, maker_amount, taker_amount), amounts in millionths
FILLS = [
    ("wa", "wb", "0", "A_YES", 40_000_000, 100_000_000),          # wa buys 100 YES at 40c from wb (wb sells: holds NO at 60c)
    ("wa", "wc", "A_YES", "0", 50_000_000, 30_000_000),           # wa sells 50 YES at 60c to wc (wa holds NO at 40c)
    ("wa", "wb", "0", "B_YES", 10_000_000, 80_000_000),           # wa buys 80 Bitcoin YES at 12.5c from wb
    ("wd", "wa", "B_NO", "0", 70_000_000, 50_000_000),            # wd sells 70 Bitcoin NO at 71.43c to wa (wa buys NO)
    ("wa", EXCHANGE, "0", "A_YES", 40_000_000, 100_000_000),      # the exchange's summary event: not a trade
    ("wa", "wb", "0", "C_YES", 10_000_000, 20_000_000),           # a voided market: not settled
]


def batch():
    return pa.table({
        "block_number": pa.array(range(len(FILLS)), pa.int64()),
        "maker": [f[0] for f in FILLS], "taker": [f[1] for f in FILLS],
        "maker_asset_id": [f[2] for f in FILLS], "taker_asset_id": [f[3] for f in FILLS],
        "maker_amount": pa.array([f[4] for f in FILLS], pa.int64()), "taker_amount": pa.array([f[5] for f in FILLS], pa.int64()),
    })


def wallet_totals():
    """What the build adds up for each wallet, keyed by the wallet's name."""
    con = duckdb.connect()
    con.register("tok_df", build.token_table(MARKETS))
    con.execute("CREATE TABLE tok AS SELECT * FROM tok_df")
    build.make_table(con)
    build.add_batch(con, batch(), SMALL, LARGE)
    build.compact(con)
    names = {con.execute("SELECT hash(?)", [name]).fetchone()[0]: name for name in ("wa", "wb", "wc", "wd")}
    totals = con.execute("SELECT * FROM acc_wallet").df()
    totals["wallet"] = totals["w"].map(names)
    return totals.set_index("wallet")


def history_of(wallet):
    """The same wallet's fills written as an uploaded trade-history file."""
    rows = []
    for number, (maker, taker, maker_asset, taker_asset, maker_amount, taker_amount) in enumerate(FILLS[:4]):
        if wallet not in (maker, taker):
            continue
        maker_buys = maker_asset == "0"
        token = taker_asset if maker_buys else maker_asset
        usdc, tokens = (maker_amount, taker_amount) if maker_buys else (taker_amount, maker_amount)
        usdc, tokens = usdc / 1e6, tokens / 1e6
        market = token[0]
        own, other = OUTCOMES[token]
        # The maker holds the token if it bought it; the taker holds the other outcome. The seller of a token holds the other.
        buys_token = (wallet == maker) == maker_buys
        price = usdc / tokens if buys_token else 1 - usdc / tokens
        rows.append({
            "trade_time": f"2025-11-0{number + 1} 12:00:00", "ticker": SLUGS[market], "market_title": TITLES[market],
            "side": own if buys_token else other, "price_cents": 100 * price, "contracts": tokens,
            "role": "maker" if wallet == maker else "taker", "result": WINNERS[market],
        })
    trades, problems = read_trades(io.StringIO(pd.DataFrame(rows).to_csv(index=False)), POLYMARKET)
    assert problems == []
    return trades


@pytest.mark.parametrize("wallet", ["wa", "wb", "wc", "wd"])
def test_the_wallet_build_gives_each_wallet_the_result_an_uploaded_history_gets(wallet):
    totals = wallet_totals().loc[wallet]
    ledger = run_audit(history_of(wallet), pd.read_csv(DATA / "polymarket_benchmark.csv"), "all", POLYMARKET).ledger
    assert totals["fills"] == len(ledger)
    assert totals["stake"] == pytest.approx(ledger["stake"].sum())
    assert totals["profit"] == pytest.approx(ledger["profit_after_fees"].sum(), abs=1e-4)
    assert totals["fees"] == pytest.approx(ledger["fee"].sum(), abs=1e-4)
    assert totals["taker_fills"] == (ledger["role"] == "taker").sum()
    assert totals["price_sum"] == pytest.approx(ledger["price_cents"].sum())
    assert totals["small_fills"] == (ledger["stake"] < SMALL).sum() and totals["large_fills"] == (ledger["stake"] > LARGE).sum()


def test_the_exchange_summary_event_and_unsettled_markets_are_left_out():
    totals = wallet_totals()
    assert totals.loc["wa", "fills"] == 4          # six fills in the batch, minus the summary event and the voided market
    assert totals["fills"].sum() == 8              # every real settled fill gives two positions
    assert totals.index.notna().all()              # no row for the exchange contract


def test_the_stake_is_counted_in_the_market_it_was_staked_in():
    wa = wallet_totals().loc["wa"]
    assert wa["stake_sports"] == pytest.approx(40 + 20) and wa["stake_crypto"] == pytest.approx(10 + 50)
    assert wa["stake_politics"] == 0 and wa["stake_other"] == 0


def sports_wallet_rows(count, returns, fills=60):
    return pd.DataFrame({
        "order_style": "taker", "price_range": "low", "stake_size": "small", "topic": "sports",
        "fills": fills, "profit": returns, "return_pct": returns,
    })[:count]


def test_wallets_are_labelled_the_way_a_history_is(tmp_path):
    """A wallet and a history made of the same fills get the same three labels."""
    rng = np.random.default_rng(1)
    count = 61                                        # an odd count, so the middle stake is one actual fill
    stake, price = rng.uniform(0.5, 4, count), rng.uniform(5, 35, count)
    taker = np.arange(count) < 55
    ledger = pd.DataFrame({"role": np.where(taker, "taker", "maker"), "price_cents": price, "stake": stake})
    sizes = pd.read_csv(DATA / "polymarket_stake_sizes.csv")
    benchmark = pd.read_csv(DATA / "polymarket_benchmark.csv")
    profile = describe(ledger, benchmark, sizes, "all")
    wallet = pd.DataFrame([{
        "fills": count, "taker_fills": int(taker.sum()), "price_sum": price.sum(), "stake": stake.sum(), "profit": 12.0,
        "fees": 1.0, "small_fills": int((stake < SMALL).sum()), "large_fills": int((stake > LARGE).sum()),
        "stake_sports": stake.sum(), "stake_politics": 0.0, "stake_crypto": 0.0, "stake_other": 0.0,
    }])
    labelled = profile_wallets(wallet).iloc[0]
    assert (labelled["order_style"], labelled["price_range"], labelled["stake_size"]) == (
        profile.order_style, profile.price_range, profile.stake_size) == ("taker", "low", "small")
    assert labelled["topic"] == "sports" and labelled["return_pct"] == pytest.approx(100 * 12 / stake.sum())


@pytest.mark.parametrize("stakes, topic", [
    ((60, 20, 10, 10), "sports"), ((10, 60, 20, 10), "politics"), ((0, 0, 100, 0), "crypto"), ((10, 10, 10, 70), "other"),
    ((40, 40, 10, 10), "mixed"), ((30, 30, 20, 20), "mixed"),
])
def test_a_wallets_topic_is_the_kind_of_market_holding_half_its_stake(stakes, topic):
    frame = pd.DataFrame([dict(zip(["stake_sports", "stake_politics", "stake_crypto", "stake_other"], stakes))])
    assert real_traders.topic_of(frame).iloc[0] == topic


def test_groups_hold_at_least_the_minimum_number_of_wallets_and_say_what_they_cover():
    rng = np.random.default_rng(7)
    big = sports_wallet_rows(100, rng.normal(0, 30, 100))
    small = big.assign(price_range="high", topic="crypto")[: MIN_WALLETS - 1]        # one wallet too few for a group of its own
    groups = build_groups(pd.concat([big, small], ignore_index=True))
    assert (groups["wallets"] >= MIN_WALLETS).all()
    top = groups[(groups[TRAITS] == ["taker", "low", "small", "sports"]).all(axis=1)]
    assert len(top) == 1 and top["wallets"].iloc[0] == 100
    assert not ((groups["price_range"] == "high") & (groups["stake_size"] == "small") & (groups["topic"] == "crypto")).any()
    # the small group still counts in the wider groups
    wide = groups[(groups[TRAITS] == ["taker", "any", "any", "any"]).all(axis=1)].iloc[0]
    assert wide["wallets"] == 100 + MIN_WALLETS - 1
    assert groups[GRID_COLUMNS].apply(lambda row: row.is_monotonic_increasing, axis=1).all()
    assert groups["profitable_pct"].between(0, 100).all()


def test_ahead_of_reads_a_share_off_the_kept_points():
    quantiles = np.linspace(-50, 50, len(GRID))              # a return of 0 is the middle one
    assert ahead_of(0, quantiles) == pytest.approx(50)
    assert ahead_of(-1000, quantiles) < 1 and ahead_of(1000, quantiles) > 99          # never none of them or all of them
    flat = np.array([-100.0] * 8 + list(np.linspace(-50, 50, len(GRID) - 8)))
    assert ahead_of(-100.0, flat) == pytest.approx(np.mean(GRID[:8]))                 # in the middle of a stretch of equal returns


def ledger_for(returns_pct, kind="Sports", stake=10.0):
    """A history of settled taker trades whose combined profit after fees is returns_pct of the stake."""
    return pd.DataFrame({
        "league": kind, "role": "taker", "price_cents": 20.0, "stake": stake, "outcome": "won",
        "profit_after_fees": stake * returns_pct / 100,
    }, index=range(40))


def _with(order_style, price_range, stake_size):
    profile = describe(pd.DataFrame({"role": ["taker"] * 5, "price_cents": [20.0] * 5, "stake": [1.0] * 5}),
                       pd.read_csv(DATA / "polymarket_benchmark.csv"), pd.read_csv(DATA / "polymarket_stake_sizes.csv"), "all")
    profile.order_style, profile.price_range, profile.stake_size = order_style, price_range, stake_size
    return profile


def test_a_history_is_matched_with_the_most_specific_group_that_has_enough_wallets():
    rng = np.random.default_rng(3)
    wallets = pd.concat([
        sports_wallet_rows(60, rng.normal(-5, 20, 60)),
        sports_wallet_rows(60, rng.normal(5, 20, 60)).assign(stake_size="medium"),
        sports_wallet_rows(60, rng.normal(0, 20, 60)).assign(order_style="maker", price_range="high"),
    ], ignore_index=True)
    groups = build_groups(wallets)
    ledger = ledger_for(0)
    exact = compare_real(ledger, _with("taker", "low", "small"), groups)
    assert exact.wallets == 60 and list(exact.matched) == TRAITS
    wider = compare_real(ledger, _with("taker", "low", "large"), groups)           # nobody large, so stake size is dropped
    assert wider.wallets == 120 and list(wider.matched) == ["order_style", "price_range", "topic"]
    odd = compare_real(ledger, _with("mixed", "middle", "small"), groups)          # nobody mixed: everyone
    assert odd.wallets == 180 and odd.matched == {} and odd.level == "all wallets"


def test_the_history_is_placed_among_the_wallets_by_its_return_on_stake():
    rng = np.random.default_rng(5)
    groups = build_groups(sports_wallet_rows(200, rng.normal(0, 25, 200)))
    ledger = ledger_for(0).assign(profit_after_fees=0.0)
    ledger.loc[0, "profit_after_fees"] = 40.0                                       # 40 profit on 400 staked: +10%
    result = compare_real(ledger, _with("taker", "low", "small"), groups)
    assert result.yours == pytest.approx(10.0)
    assert 55 < result.ahead_of_pct < 75 and result.low < result.typical < result.high
    assert result.trades == 40 and 0 < result.profitable_pct < 100


def test_nothing_settled_gives_no_comparison():
    groups = build_groups(sports_wallet_rows(100, np.zeros(100)))
    assert compare_real(ledger_for(0).assign(outcome="not settled"), _with("taker", "low", "small"), groups) is None


def test_a_history_in_crypto_is_matched_on_crypto_not_sports():
    rng = np.random.default_rng(9)
    wallets = pd.concat([sports_wallet_rows(50, rng.normal(0, 10, 50)), sports_wallet_rows(50, rng.normal(0, 10, 50)).assign(topic="crypto")])
    result = compare_real(ledger_for(0, kind="Crypto - other"), _with("taker", "low", "small"), build_groups(wallets))
    assert result.matched["topic"] == "crypto"


# The table that ships with the app.
TRADERS = DATA / "polymarket_traders.csv"


@pytest.mark.skipif(not TRADERS.exists(), reason="the real-trader table has not been built")
def test_the_shipped_table_holds_groups_only_and_no_single_wallet():
    table = pd.read_csv(TRADERS)
    assert list(table.columns) == TRAITS + ["wallets", "profitable_pct", "median_fills"] + GRID_COLUMNS
    assert (table["wallets"] >= MIN_WALLETS).all()
    assert table.duplicated(TRAITS).sum() == 0
    assert "0x" not in TRADERS.read_text().lower()                       # no wallet address, nor anything like one
    assert (table[GRID_COLUMNS].diff(axis=1).iloc[:, 1:] >= 0).all().all()
    everyone = table[(table[TRAITS] == "any").all(axis=1)]
    assert len(everyone) == 1 and everyone["wallets"].iloc[0] >= 1000


ADVICE_WORDS = ["should", "recommend", "consider", "try ", "avoid", "better off", "buy ", "sell "]


def real_comparison(kind="Sports", profile=("taker", "low", "small")):
    rng = np.random.default_rng(11)
    wallets = sports_wallet_rows(80, rng.normal(-4, 20, 80))
    return compare_real(ledger_for(10, kind), _with(*profile), build_groups(wallets))


def test_the_comparison_with_real_traders_is_put_in_words_without_advice():
    from report import profile_summary, signed_percent
    real = real_comparison()
    paragraphs = dict(profile_summary(_with("taker", "low", "small"), None, None, "all", POLYMARKET, real))
    text = paragraphs["Compared with real traders"]
    assert f"{real.wallets} wallets" in text and signed_percent(real.yours) in text and signed_percent(real.typical) in text
    assert "mostly fills orders right away, at low prices, with small stakes, mostly in sports markets" in text
    assert "not always one person" in text and "looser" not in text
    assert not [word for word in ADVICE_WORDS if word in text.lower()]
    wider = real_comparison(profile=("taker", "low", "large"))
    assert wider.matched and "looser" not in wider.level
    loose = compare_real(ledger_for(0), _with("mixed", "high", "large"), build_groups(sports_wallet_rows(80, np.zeros(80))))
    assert "the match is looser: all wallets" in dict(
        profile_summary(_with("mixed", "high", "large"), None, None, "all", POLYMARKET, loose))["Compared with real traders"]


def test_kalshi_has_no_real_traders_and_its_wording_is_unchanged():
    from platforms import KALSHI
    from report import profile_summary
    assert KALSHI.traders_file is None and POLYMARKET.traders_file == "polymarket_traders.csv"
    titles = [title for title, _ in profile_summary(_with("taker", "low", "small"), None, None, "sports", KALSHI)]
    assert titles == ["Trader profile", "Compared with similar traders"]


def test_the_chart_shows_the_wallets_range_and_the_history_s_return():
    from charts import real_traders_chart
    real = real_comparison()
    figure = real_traders_chart(real)
    bars = [trace for trace in figure.data if trace.type == "bar"]
    assert [trace.name for trace in bars] == ["Nine in ten wallets", "The middle half of wallets"]
    assert bars[0].base[0] == pytest.approx(real.low) and bars[0].x[0] == pytest.approx(real.high - real.low)
    assert figure.layout.shapes[0].x0 == pytest.approx(real.yours)
    low, high = figure.layout.xaxis.range
    assert low < min(real.low, real.yours) and high > max(real.high, real.yours)
    far = real_comparison("Sports"); far.yours = 900.0                         # a result far outside the wallets is still on the chart
    assert real_traders_chart(far).layout.xaxis.range[1] > 900

NAMES = ["sports_bettor", "politics_bettor", "crypto_scalper", "longshot_hunter", "patient_maker"]
BUTTONS = dict(zip(NAMES, ["sports", "politics", "crypto", "longshot", "maker"]))


def open_polymarket_sample(name):
    app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=60).run()
    app.segmented_control(key="tool").set_value("Edge Audit").run()
    app.segmented_control(key="platform").set_value("Polymarket").run()
    app.file_uploader[0].upload("p.csv", (DATA / f"polymarket_sample_{name}.csv").read_bytes(), "text/csv").run()
    assert not app.exception
    return app


@pytest.mark.skipif(not TRADERS.exists(), reason="the real-trader table has not been built")
@pytest.mark.parametrize("name", NAMES)
def test_each_polymarket_sample_is_compared_with_real_wallets_in_the_app(name):
    app = open_polymarket_sample(name)
    traders = app.tabs[2]
    assert [m.value for m in traders.markdown if m.value.startswith("####")] == [
        "#### Trader profile", "#### Compared with similar traders", "#### Compared with real Polymarket traders",
    ]
    tile = re.compile(r'<div style="[^"]*">(.*?)</div><div style="[^"]*color:(#\w+)">(.*?)</div>')
    tiles = [tile.fullmatch(m.value).groups() for m in traders.markdown if tile.fullmatch(m.value)]
    labels = [label for label, _, _ in tiles]
    assert labels[-3:] == ["Your return, after fees", "The middle real wallet", "You finished ahead of"]
    assert re.fullmatch(r"[+-]?\d+\.\d%", tiles[-3][2]) and re.fullmatch(r"[+-]?\d+\.\d%", tiles[-2][2])
    assert any("real wallets that trade like you" in caption.value for caption in traders.caption)
    assert any("not always one person" in caption.value for caption in traders.caption)
    explained = dict(re.findall(r"\*\*(.*?)\.\*\* (.*)", "\n".join(m.value for m in app.tabs[6].markdown)))
    assert "real wallets" in explained["Compared with real traders"]
    assert [button.label for button in app.download_button[-2:]] == [
        "Download this audit (one-page PDF)", "Download this audit (text file)",
    ]


@pytest.mark.skipif(not TRADERS.exists(), reason="the real-trader table has not been built")
def test_kalshi_pages_have_no_real_trader_section():
    app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=60).run()
    app.segmented_control(key="tool").set_value("Edge Audit").run()
    app.file_uploader[0].upload("b.csv", (DATA / "sample_beginner.csv").read_bytes(), "text/csv").run()
    assert not app.exception
    assert not [m for m in app.markdown if "real" in m.value.lower() and m.value.startswith("####")]
    assert "Compared with real traders" not in " ".join(m.value for m in app.tabs[6].markdown)


@pytest.mark.skipif(not TRADERS.exists(), reason="the real-trader table has not been built")
@pytest.mark.parametrize("name", NAMES)
def test_the_pdf_and_the_text_file_carry_the_real_wallet_comparison_on_one_page(name):
    from pypdf import PdfReader
    from pdf_report import as_pdf
    from report import as_text, breakdown_summary, profile_summary, summary
    benchmark, sizes = pd.read_csv(DATA / "polymarket_benchmark.csv"), pd.read_csv(DATA / "polymarket_stake_sizes.csv")
    trades, _ = read_trades(DATA / f"polymarket_sample_{name}.csv", POLYMARKET)
    audit = run_audit(trades, benchmark, "all", POLYMARKET)
    real = real_traders.compare_with_wallets(audit.ledger, benchmark, sizes, "all", pd.read_csv(TRADERS))
    profile = describe(audit.ledger, benchmark, sizes, "all")
    similar = compare(audit.ledger, benchmark, "all", "similar", traders=300, platform=POLYMARKET)
    words = summary(audit, benchmark, "all")
    reader = PdfReader(io.BytesIO(as_pdf(name, audit, profile, similar, words, real)))
    assert len(reader.pages) == 1
    page = " ".join(reader.pages[0].extract_text().split())
    assert "Real wallets." in page and f"{real.wallets:,} real Polymarket wallets" in page
    paragraphs = words + profile_summary(profile, similar, similar, "all", POLYMARKET, real) + breakdown_summary(audit)
    assert "COMPARED WITH REAL TRADERS" in as_text(name, audit, paragraphs)