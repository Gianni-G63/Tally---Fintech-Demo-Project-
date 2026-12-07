"""Polymarket support: market kinds, fees, the file format, a whole audit, the public data and the platform switch."""
import io
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from pypdf import PdfReader
from streamlit.testing.v1 import AppTest

from audit import run_audit
from pdf_report import as_pdf
from platforms import KALSHI, POLYMARKET
from polymarket_markets import bet_type_of, category_of, fee_from_rate, taker_fee_rate
from report import as_text, breakdown_summary, profile_summary, summary
from schema import find_problems, read_trades
from trader_profile import compare, describe

ROOT = Path(__file__).parent.parent
DATA = ROOT / "data"
HISTORY = """trade_time,ticker,market_title,side,price_cents,contracts,role,result
2025-11-02 18:00:00,nfl-chiefs-vs-bills-2025-11-02,Chiefs vs. Bills,Chiefs,50,100,taker,Chiefs
2025-11-03 12:00:00,will-the-lakers-win-the-2026-nba-finals,Will the Lakers win the 2026 NBA Finals?,No,97.5,200,maker,No
2025-11-04 12:00:00,will-donald-trump-win-the-2024-us-presidential-election,Will Donald Trump win the 2024 US Presidential Election?,Yes,12.5,40,taker,No
2025-11-05 09:30:00,russia-x-ukraine-ceasefire-in-2025,Russia x Ukraine ceasefire in 2025?,Yes,30,100,taker,Yes
2025-11-06 11:15:00,bitcoin-up-or-down-january-25-1115am-1130am-et,Bitcoin Up or Down - January 25 11:15AM-11:30AM ET,Up,51.6,50,taker,Down
2025-11-07 15:00:00,will-bitcoin-reach-150000-in-december,"Will Bitcoin reach $150,000 in December?",No,64.2,80,maker,
"""


def history():
    trades, problems = read_trades(io.StringIO(HISTORY), POLYMARKET)
    assert problems == []
    return trades


@pytest.mark.parametrize("title, slug, category, bet_type, rate", [
    ("Chiefs vs. Bills", "nfl-chiefs-vs-bills", "Sports", "Single games", 0.05),
    ("Will the Lakers win the 2026 NBA Finals?", "", "Sports", "Season and tournament winners", 0.05),
    ("Bitcoin Up or Down - January 25, 11:15AM-11:30AM ET", "", "Crypto - BTC 5 and 15 minute", "Short-term crypto", 0.05),
    ("Will Bitcoin reach $150,000 in December?", "", "Crypto - other", "Other events", 0.01),
    ("Will Donald Trump win the 2024 US Presidential Election?", "", "Politics - elections", "Elections", 0.05),
    ("Russia x Ukraine ceasefire in 2025?", "", "Geopolitics", "Other events", 0.0),
    ("Will Real Betis win La Liga?", "", "Sports", "Season and tournament winners", 0.05),
    ("Will Keith Rabois be appointed as the next Florida senator?", "", "Politics - other", "Other events", 0.01),
])
def test_markets_are_sorted_by_kind_and_each_kind_has_its_fee_rate(title, slug, category, bet_type, rate):
    titles, slugs = pd.Series([title]), pd.Series([slug])
    assert category_of(titles, slugs)[0] == category
    assert bet_type_of(titles, slugs)[0] == bet_type
    assert taker_fee_rate(category_of(titles, slugs))[0] == rate


@pytest.mark.parametrize("price, shares, rate, fee", [
    (50, 100, 0.05, 1.25),       # from Polymarket's own fee table: 100 shares at 50 cents
    (30, 100, 0.05, 1.05),
    (70, 100, 0.05, 1.05),       # the dollar fee is the same at 30 and 70 cents
    (50, 100, 0.01, 0.25),
    (50, 100, 0.0, 0.0),
    (0.1, 1, 0.01, 0.00001),     # the smallest fee, 0.00001 dollars
])
def test_fee_follows_polymarkets_published_formula(price, shares, rate, fee):
    assert fee_from_rate(rate, shares, price) == pytest.approx(fee, abs=1e-9)


def test_a_polymarket_file_may_have_decimal_prices_and_any_outcome_name():
    assert history()["price_cents"].tolist() == [50, 97.5, 12.5, 30, 51.6, 64.2]
    assert history()["side"].tolist()[0] == "chiefs"            # read_trades lower-cases, outcomes are compared as text


def test_a_polymarket_file_is_checked_with_polymarkets_rules():
    frame = pd.read_csv(io.StringIO(HISTORY), keep_default_na=False)
    assert find_problems(frame, POLYMARKET) == []
    assert any("whole number" in problem for problem in find_problems(frame, KALSHI))      # Kalshi still wants whole cents
    bad = frame.assign(price_cents=[50, 100, 12.5, 30, 51.6, 64.2], side=["Chiefs", "", "No", "Yes", "Up", "No"])
    assert [problem.split(" (")[0] for problem in find_problems(bad, POLYMARKET)] == [
        "side is blank", "price_cents must be a number from 0.1 to 99.9",
    ]


def test_the_audit_charges_takers_polymarkets_fee_and_makers_nothing():
    audit = run_audit(history(), pd.read_csv(DATA / "polymarket_benchmark.csv"), "all", POLYMARKET)
    ledger = audit.ledger.set_index("ticker")
    assert ledger.loc["nfl-chiefs-vs-bills-2025-11-02", "fee"] == pytest.approx(1.25)           # 100 shares at 50c, 5%
    assert ledger.loc["will-the-lakers-win-the-2026-nba-finals", "fee"] == 0                    # a resting order
    assert ledger.loc["russia-x-ukraine-ceasefire-in-2025", "fee"] == 0                         # geopolitics is fee-free
    assert ledger.loc["will-donald-trump-win-the-2024-us-presidential-election", "fee"] == pytest.approx(0.05 * 40 * 0.125 * 0.875)
    assert audit.orders == 6 and audit.settled_orders == 5
    assert ledger.loc["will-bitcoin-reach-150000-in-december", "outcome"] == "not settled"
    won = ledger["outcome"].to_dict()
    assert won["nfl-chiefs-vs-bills-2025-11-02"] == "won" and won["bitcoin-up-or-down-january-25-1115am-1130am-et"] == "lost"
    assert set(audit.by_league["group"]) == {"Sports", "Politics - elections", "Geopolitics", "Crypto - BTC 5 and 15 minute", "Crypto - other"}
    assert audit.platform is POLYMARKET


def test_everything_downstream_works_on_polymarket_and_the_pdf_is_one_page():
    benchmark, sizes = pd.read_csv(DATA / "polymarket_benchmark.csv"), pd.read_csv(DATA / "polymarket_stake_sizes.csv")
    audit = run_audit(history(), benchmark, "all", POLYMARKET)
    profile = describe(audit.ledger, benchmark, sizes, "all")
    similar = compare(audit.ledger, benchmark, "all", "similar", traders=300, platform=POLYMARKET)
    everyone = compare(audit.ledger, benchmark, "all", "everyone", traders=300, platform=POLYMARKET)
    assert similar is not None and everyone is not None and np.isfinite(similar.ahead_of_pct)
    words = summary(audit, benchmark, "all")
    assert "the public Polymarket data for all markets" in " ".join(text for _, text in words)
    paragraphs = words + profile_summary(profile, similar, everyone, "all", POLYMARKET) + breakdown_summary(audit)
    assert paragraphs[-1][0] == "Topics and bet types" and "By topic:" in paragraphs[-1][1]
    text = as_text("Test file", audit, paragraphs)
    assert "BY TOPIC" in text and "not affiliated with Polymarket" in text
    reader = PdfReader(io.BytesIO(as_pdf("Test file", audit, profile, similar, words)))
    assert len(reader.pages) == 1
    page = " ".join(reader.pages[0].extract_text().split())
    assert "Topics and bet types" in page and "not affiliated with Polymarket" in page


def test_the_public_polymarket_benchmark_is_complete_and_sensible():
    benchmark = pd.read_csv(DATA / "polymarket_benchmark.csv")
    assert set(benchmark["segment"]) == {"all", "sports", "politics", "crypto"}
    everything = benchmark[benchmark["segment"] == "all"]
    for role in ("taker", "maker"):
        assert everything.loc[everything["role"] == role, "price"].tolist() == list(range(1, 100))
    assert everything["trades"].sum() > 1e8
    # Each fill is one taker position and the opposite maker position, so on average the two gaps cancel.
    gap = (everything["excess_return_pp"] * everything["trades"]).groupby(everything["role"]).sum() / everything.groupby("role")["trades"].sum()
    assert gap["taker"] == pytest.approx(-gap["maker"], abs=0.01)
    middle = everything[(everything["price"] == 50) & (everything["role"] == "taker")].iloc[0]
    assert 0.45 < middle["win_rate"] < 0.55


def test_the_public_polymarket_stake_sizes_rise_with_the_percentile():
    sizes = pd.read_csv(DATA / "polymarket_stake_sizes.csv")
    assert set(sizes["segment"]) == {"all", "sports", "politics", "crypto"}
    for _, part in sizes.groupby("segment"):
        assert part["percentile"].tolist() == sorted(part["percentile"])
        assert part["stake_dollars"].is_monotonic_increasing and part["stake_dollars"].iloc[0] > 0


def open_app():
    app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=60).run()
    app.segmented_control(key="tool").set_value("Edge Audit").run()
    assert not app.exception
    return app


def test_the_platform_switch_changes_the_page_and_clears_a_sample():
    app = open_app()
    assert app.segmented_control(key="platform").options == ["Kalshi", "Polymarket", "Joint Markets"]
    app.file_uploader[0].upload("c.csv", (DATA / "sample_careful.csv").read_bytes(), "text/csv").run()
    assert len(app.metric) >= 4
    app.segmented_control(key="platform").set_value("Polymarket").run()
    assert not app.exception
    assert len(app.metric) == 0                                            # the Kalshi sample is not carried over
    assert len(app.selectbox) == 0
    assert "not affiliated with Polymarket" in app.caption[-1].value
    app.segmented_control(key="platform").set_value("Kalshi").run()
    assert not app.exception and "not affiliated with Kalshi" in app.caption[-1].value

SAMPLES = {
    "sports_bettor": ("sports", {"Sports"}, 120),
    "politics_bettor": ("politics", {"Politics - elections", "Politics - other"}, 100),
    "crypto_scalper": ("crypto", {"Crypto - BTC 5 and 15 minute"}, 150),
    "longshot_hunter": ("longshot", None, 130),
    "patient_maker": ("maker", None, 130),
}


@pytest.mark.parametrize("name, button, topics, orders", [(name, *values) for name, values in SAMPLES.items()])
def test_each_polymarket_sample_account_is_valid_and_audits_in_the_app(name, button, topics, orders):
    trades, problems = read_trades(DATA / f"polymarket_sample_{name}.csv", POLYMARKET)
    assert problems == [] and len(trades) == orders
    assert "0x" not in " ".join(trades["ticker"]) + " ".join(trades["market_title"])              # no wallet address
    audit = run_audit(trades, pd.read_csv(DATA / "polymarket_benchmark.csv"), "all", POLYMARKET)
    assert audit.settled_orders == orders                                                         # every sample trade settled
    if topics:
        assert set(audit.by_league["group"]) <= topics
    app = open_app()
    app.segmented_control(key="platform").set_value("Polymarket").run()
    app.file_uploader[0].upload("p.csv", (DATA / f"polymarket_sample_{name}.csv").read_bytes(), "text/csv").run()
    assert not app.exception
    assert [m.label for m in app.metric[:4]] == ["Fees paid", "Filled right away", "Stake in longshots", "Win rate minus price"]
    assert [button.label for button in app.download_button[-2:]] == [
        "Download this audit (one-page PDF)", "Download this audit (text file)",
    ]


def test_the_sample_accounts_differ_in_style_as_described():
    benchmark = pd.read_csv(DATA / "polymarket_benchmark.csv")
    audits = {name: run_audit(read_trades(DATA / f"polymarket_sample_{name}.csv", POLYMARKET)[0], benchmark, "all", POLYMARKET)
              for name in SAMPLES}
    assert audits["crypto_scalper"].taker_pct_of_orders > 90 and audits["patient_maker"].taker_pct_of_orders < 25
    assert audits["longshot_hunter"].longshot_pct_of_stake > 40 and audits["patient_maker"].longshot_pct_of_stake < 5
    assert audits["patient_maker"].fees < audits["patient_maker"].stake * 0.005             # resting orders pay nothing
    assert audits["crypto_scalper"].fees_pct_of_stake > 1                                   # short Bitcoin markets pay 5%
