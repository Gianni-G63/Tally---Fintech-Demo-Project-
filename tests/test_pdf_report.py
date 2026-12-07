"""The one-page PDF, read back with pypdf to see what a reader would."""
from io import BytesIO
from pathlib import Path

import pandas as pd
import pytest
from pypdf import PdfReader

from audit import run_audit
from pdf_report import as_pdf
from report import summary
from schema import read_trades
from trader_profile import compare, describe

DATA = Path(__file__).parent.parent / "data"
# Tally describes the past. These words would turn a description into advice.
ADVICE_WORDS = ["should", "recommend ", "consider", "try ", "avoid", "better off", "buy ", "sell "]


@pytest.fixture(scope="module")
def benchmark():
    return pd.read_csv(DATA / "benchmark.csv")


def page_of(trades, benchmark, source="Sample: beginner"):
    """The PDF for these trades, as (its bytes, the words on its pages)."""
    audit = run_audit(trades, benchmark)
    profile = describe(audit.ledger, benchmark, pd.read_csv(DATA / "stake_sizes.csv"), "sports")
    similar = compare(audit.ledger, benchmark, "sports", "similar", traders=500)
    pdf = as_pdf(source, audit, profile, similar, summary(audit, benchmark, "sports"))
    return pdf, [" ".join(page.extract_text().split()) for page in PdfReader(BytesIO(pdf)).pages]


def sample(name):
    return read_trades(DATA / f"sample_{name}.csv")[0]


@pytest.mark.parametrize("name, numbers", [
    ("beginner", ["$75.50", "89%", "31%", "-6.1 pts", "-$559.44", "-$634.94", "-35.3%", "Fills right away", "-$216.41"]),
    ("careful", ["$76.94", "21%", "1%", "+2.5 pts", "+$1,086.71", "+$1,009.77", "+13.5%", "Rests and waits", "+$675.23"]),
])
def test_the_audit_fits_on_one_page_with_its_numbers(name, numbers, benchmark):
    pdf, pages = page_of(sample(name), benchmark)
    assert pdf.startswith(b"%PDF") and len(pages) == 1
    assert not [number for number in numbers if number not in pages[0]]
    for part in ("Tally Edge Audit", "Profit and loss", "Win rate minus price paid, by price band", "Trader profile",
                 "Compared with similar traders", "Leagues and bet types", "Explanation"):
        assert part in pages[0]
    assert "150 orders" in pages[0] and "filled from" in pages[0] and "to 20 Nov 2025" in pages[0]


def test_the_page_ends_with_the_disclaimer_and_gives_no_advice(benchmark):
    page = page_of(sample("beginner"), benchmark)[1][0]
    assert "Describes past trades only. Not advice." in page
    assert page.endswith("are worked out from that dataset and are not real accounts.")
    assert "It is not investment, trading, legal or tax advice" in page
    words = page.lower().replace("does not recommend any trade", "")
    assert not [word for word in ADVICE_WORDS if word in words]


def test_no_settled_trades_still_makes_one_page(benchmark):
    pdf, pages = page_of(sample("beginner").assign(result=""), benchmark)
    assert len(pages) == 1
    assert "there is no profit or loss to show yet" in pages[0]
    assert "there is nothing to chart yet" in pages[0]
    assert "there is no result to compare yet" in pages[0]
    assert pages[0].count("not settled") == 9                  # six leagues and three bet types, still listed
    assert "$75.50" in pages[0] and "n/a" in pages[0]


def test_many_leagues_big_amounts_and_an_odd_file_name_still_fit(benchmark):
    trades = sample("beginner")
    series = ["KXNCAAWBGAME", "KXEUROLEAGUEGAME", "KXMLBWORLD", "KXATPMATCH", "KXPGA", "KXUFCFIGHT", "KXF1RACE",
              "KXIPLGAME", "KXMVESPORTSMULTIGAME", "KXNFLANYTD", "KXFEDDECISION", "KXEPLGAME"]
    for row in range(60):
        trades.loc[row, "ticker"] = series[row % len(series)] + "-" + trades.loc[row, "ticker"].split("-", 1)[1]
    trades["contracts"] *= 400
    trades.loc[60:70, "result"] = ""
    name = "Uploaded file: " + "my trades from the autumn " * 8 + "\u2603.csv"     # too long, and with a snowman in it
    pdf, pages = page_of(trades, benchmark, name)
    assert len(pages) == 1
    assert "12 other leagues" in pages[0]                      # the page lists five leagues and adds up the rest
    assert "Uploaded file: my trades from the autumn" in pages[0]
    assert "11 of your trades are in markets that have not settled and are left out here." in pages[0]


def test_a_single_trade_makes_a_page(benchmark):
    pdf, pages = page_of(sample("careful").iloc[[0]], benchmark)
    assert len(pages) == 1 and "- 1 order, " in pages[0]
