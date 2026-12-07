from pathlib import Path

import pandas as pd
import pytest

from audit import run_audit
from report import (
    DISCLAIMER, as_text, benchmark_gap, breakdown_summary, money, profile_summary, share_of_traders, signed_money,
    summary,
)
from schema import read_trades
from trader_profile import compare, describe

DATA = Path(__file__).parent.parent / "data"
# Tally describes the past. These words would turn a description into advice.
ADVICE_WORDS = ["should", "recommend", "consider", "try ", "avoid", "better off", "buy ", "sell "]


@pytest.fixture(scope="module")
def benchmark():
    return pd.read_csv(DATA / "benchmark.csv")


def audit_of(name, benchmark):
    return run_audit(read_trades(DATA / name)[0], benchmark)


@pytest.mark.parametrize("name", ["sample_beginner.csv", "sample_careful.csv"])
def test_summary_gives_no_advice(name, benchmark):
    text = " ".join(paragraph for _, paragraph in summary(audit_of(name, benchmark), benchmark, "sports")).lower()
    assert not [word for word in ADVICE_WORDS if word in text]


def test_summary_states_the_audit_numbers(benchmark):
    paragraphs = dict(summary(audit_of("sample_beginner.csv", benchmark), benchmark, "sports"))
    assert list(paragraphs) == [
        "Profit and loss", "Fees", "How your orders filled", "Longshots", "Results against the price you paid",
    ]
    assert paragraphs["Profit and loss"] == (
        "Your 150 settled trades cost $1,797.44 and paid back $1,238.00, which is a loss of $559.44 before fees. "
        "Fees on those trades were $75.50, so the result after fees is a loss of $634.94."
    )
    assert "$75.50 in fees on $1,797.44 staked, which is 4.20% of your stake" in paragraphs["Fees"]
    assert "134 of your 150 orders (89%)" in paragraphs["How your orders filled"]
    assert "31% of your stake" in paragraphs["Longshots"]
    assert "a gap of -6.1 points" in paragraphs["Results against the price you paid"]


def test_profit_is_worded_as_a_profit(benchmark):
    paragraph = dict(summary(audit_of("sample_careful.csv", benchmark), benchmark, "sports"))["Profit and loss"]
    assert "a profit of $1,086.71 before fees" in paragraph
    assert "the result after fees is a profit of $1,009.77" in paragraph


def test_money_shows_losses_with_a_minus_sign():
    assert [money(1234.5), money(-559.44), money(-0.001)] == ["$1,234.50", "-$559.44", "$0.00"]
    assert [signed_money(1086.71), signed_money(-559.44), signed_money(0)] == ["+$1,086.71", "-$559.44", "$0.00"]


def test_unsettled_trades_are_left_out_of_profit_and_loss(benchmark):
    trades = read_trades(DATA / "sample_beginner.csv")[0]
    trades.loc[trades.index[:10], "result"] = ""
    audit = run_audit(trades, benchmark)
    paragraph = dict(summary(audit, benchmark, "sports"))["Profit and loss"]
    assert paragraph.startswith("Your 140 settled trades cost ")
    assert f"10 of your trades ({money(audit.stake - audit.settled_stake)} staked) are in markets that have not settled" in paragraph


def test_public_data_gaps_match_the_published_study(benchmark):
    # Becker reports takers about 1.1 points below price and makers about 1.1 above.
    assert benchmark_gap(benchmark, "all", "taker") == pytest.approx(-1.11, abs=0.01)
    assert benchmark_gap(benchmark, "all", "maker") == pytest.approx(1.11, abs=0.01)


def test_summary_copes_with_no_settled_trades(benchmark):
    trades = read_trades(DATA / "sample_beginner.csv")[0]
    trades["result"] = ""
    paragraphs = dict(summary(run_audit(trades, benchmark), benchmark, "sports"))
    assert "None of your trades are in markets that have settled" in paragraphs["Results against the price you paid"]
    assert "no profit or loss to show yet" in paragraphs["Profit and loss"]


def test_text_download_has_every_band_and_the_disclaimer(benchmark):
    audit = audit_of("sample_careful.csv", benchmark)
    text = as_text("Sample: careful", audit, summary(audit, benchmark, "sports"))
    for band in ("1-14c", "15-39c", "40-60c", "61-99c"):
        assert f"  {band}: " in text
    assert "fewer than 30 trades: mostly luck" in text
    assert text.rstrip().endswith(DISCLAIMER)


def profile_paragraphs(name, benchmark, segment="sports"):
    ledger = audit_of(name, benchmark).ledger
    profile = describe(ledger, benchmark, pd.read_csv(DATA / "stake_sizes.csv"), segment)
    similar, everyone = (compare(ledger, benchmark, segment, group) for group in ("similar", "everyone"))
    return profile_summary(profile, similar, everyone, segment)


@pytest.mark.parametrize("name", ["sample_beginner.csv", "sample_careful.csv"])
def test_profile_and_comparison_give_no_advice(name, benchmark):
    text = " ".join(paragraph for _, paragraph in profile_paragraphs(name, benchmark)).lower()
    assert not [word for word in ADVICE_WORDS if word in text]


def test_profile_and_comparison_state_their_numbers(benchmark):
    (profile_heading, profile), (compared_heading, compared) = profile_paragraphs("sample_beginner.csv", benchmark)
    assert (profile_heading, compared_heading) == ("Trader profile", "Compared with similar traders")
    assert "mostly fills orders right away, at low prices, with medium-sized stakes" in profile
    assert "89% of your orders filled right away" in profile
    assert "30.8 cents, against 50.0 cents" in profile
    assert "35% of your trades were priced under 15 cents, against 12% there" in profile
    assert "Your middle trade staked $9.19" in profile and "less than $7.74" in profile and "more than $47.94" in profile
    assert "simulated, not real accounts" in compared
    assert "10,000 simulated traders each made your 150 settled trades over again" in compared
    assert "The middle one ended with a loss of $242.94 after fees" in compared
    assert "Your result, a loss of $634.94, was ahead of 10% of them and is inside that range" in compared
    assert "was ahead of fewer than 1% of them and is outside that range" in compared


def test_comparison_wording_copes_with_no_settled_trades(benchmark):
    trades, _ = read_trades(DATA / "sample_beginner.csv")
    ledger = run_audit(trades.assign(result=None), benchmark).ledger
    profile = describe(ledger, benchmark, pd.read_csv(DATA / "stake_sizes.csv"), "sports")
    paragraphs = dict(profile_summary(profile, None, None, "sports"))
    assert "no result to compare yet" in paragraphs["Compared with similar traders"]
    assert "mostly fills orders right away" in paragraphs["Trader profile"]


def test_a_share_of_traders_is_never_rounded_to_none_or_all():
    assert [share_of_traders(pct) for pct in (0, 0.9, 1, 9.8, 99, 99.5, 100)] == [
        "fewer than 1%", "fewer than 1%", "1%", "10%", "99%", "more than 99%", "more than 99%",
    ]


def test_summary_describes_leagues_and_bet_types(benchmark):
    audit = audit_of("sample_beginner.csv", benchmark)
    text = dict(breakdown_summary(audit))["Leagues and bet types"]
    assert not [word for word in ADVICE_WORDS if word in text]
    assert "your stake was spread over 6 leagues. NFL took the largest share, $713.50, which is 40% of your stake." in text
    assert "the results ran from a loss of $303.79 (College football) to a profit of $52.09 (College basketball)" in text
    assert "spread over 3 bet types. Game winners took the largest share, $1,683.76, which is 94% of your stake." in text
    assert "from a loss of $674.21 (Game winners) to a profit of $113.60 (Total points)" in text
    download = as_text("Sample", audit, summary(audit, benchmark, "sports"))
    assert "  NFL: 57 trades, $713.50 staked (40% of stake), $29.91 fees, 57 settled, result -$216.41" in download
    assert "  Total points: 4 trades, $42.05 staked (2% of stake), $1.35 fees, 4 settled, result +$113.60" in download


def test_one_league_and_one_bet_type_read_naturally(benchmark):
    trades, _ = read_trades(DATA.parent / "tests" / "fixtures" / "summer_trader.csv")
    mlb = trades[trades["ticker"].str.startswith("KXMLBGAME")]
    text = dict(breakdown_summary(run_audit(mlb, benchmark)))["Leagues and bet types"]
    assert "By league: all of your stake went into one league, MLB. The 73 settled trades in MLB ended with a loss of $405.24 after fees." in text
    assert "By bet type: all of your stake went into one bet type, Game winners." in text


def test_leagues_wording_copes_with_no_settled_trades(benchmark):
    trades, _ = read_trades(DATA / "sample_beginner.csv")
    audit = run_audit(trades.assign(result=""), benchmark)
    text = breakdown_summary(audit)[0][1]
    assert "NFL took the largest share, $713.50, which is 40% of your stake. By bet type:" in text
    assert "profit" not in text and "loss" not in text
    assert "  NFL: 57 trades, $713.50 staked (40% of stake), $29.91 fees, none settled" in as_text("Sample", audit, [])
