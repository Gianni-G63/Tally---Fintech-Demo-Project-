"""Tells a Kalshi trade history from a Polymarket one, so a file put in the wrong place is caught.

Both platforms use the same eight columns, so the columns cannot tell them apart. The market IDs can: a Kalshi ticker is
uppercase with dashes (KXNFLGAME-25NOV09ATLIND-IND), a Polymarket slug is lowercase words with dashes
(will-the-panthers-win-super-bowl-2026). Three outcomes follow:

  - wrong file: the IDs clearly belong to the other platform (or to both); the upload is refused
  - warning: the IDs do not clearly say which platform it is, or the other signs point the other way; the upload goes on
  - fine
"""
from dataclasses import dataclass, field

import pandas as pd

from platforms import KALSHI, POLYMARKET, Platform
from schema import find_problems, load_csv, prepare

# Share of a file's market IDs that must look like one platform for the file to count as that platform's.
CLEAR_SHARE = 0.8
# A file with at least this share of the other platform's IDs is not a file for this one.
OTHER_SHARE = 0.2
KALSHI_SERIES = r"(?i)^kx[a-z0-9]*(?:-|$)"
KALSHI_UPPER = r"^[A-Z0-9]+(?:-[A-Z0-9.]+)+$"
POLYMARKET_ID = r"^[a-z0-9.]+(?:-[a-z0-9.]+)+$"


@dataclass
class Upload:
    trades: pd.DataFrame | None = None      # the checked trades; None when the file cannot be audited
    wrong_file: str | None = None           # why the file belongs to another platform (shown as an error); None if it does not
    problems: list[str] = field(default_factory=list)   # what is wrong with the rows or columns
    warnings: list[str] = field(default_factory=list)   # worth knowing, but the audit goes ahead


def id_shares(tickers: pd.Series) -> dict[str, float]:
    """The share of market IDs that look like a Kalshi ticker and the share that look like a Polymarket slug."""
    ids = tickers.astype(str).str.strip()
    ids = ids[ids != ""]
    if ids.empty:
        return {KALSHI.key: 0.0, POLYMARKET.key: 0.0}
    kalshi = ids.str.contains(KALSHI_SERIES) | ids.str.match(KALSHI_UPPER)
    polymarket = ids.str.match(POLYMARKET_ID) & ~kalshi
    return {KALSHI.key: float(kalshi.mean()), POLYMARKET.key: float(polymarket.mean())}


def other_platform(platform: Platform) -> Platform:
    return POLYMARKET if platform is KALSHI else KALSHI


def wrong_file_message(platform: Platform, section: str = "section") -> str:
    """The error shown when a file belongs to the other platform. `section` is "section" (a tab) or "box" (Joint Markets)."""
    other = other_platform(platform)
    where = (
        f"Please put the correct file data into the right market drop-down menu: choose {other.name} for this file."
        if section == "section" else f"Please put it in the {other.name} box."
    )
    return (
        f"Error: This file type is not supported for this {section}. It looks like a {other.name} trade history, but this is "
        f"the {platform.name} {section}. {where}"
    )


def mixed_file_message(platform: Platform, section: str = "section") -> str:
    where = "drop-down menu" if section == "section" else "box"
    return (
        f"Error: This file type is not supported for this {section}. It mixes Kalshi and Polymarket market IDs, and a trade "
        f"history must come from one platform. Please split it into one file for Kalshi and one for Polymarket, then put "
        f"each into its own {where}."
    )


def check_platform(trades: pd.DataFrame, platform: Platform, section: str = "section") -> tuple[str | None, list[str]]:
    """(error, warnings) for a file chosen as `platform`'s. The error is None when the file may go ahead."""
    if "ticker" not in trades.columns or trades.empty:
        return None, []                                  # nothing to go on; the usual checks report what is missing
    shares = id_shares(trades["ticker"])
    own, other = shares[platform.key], shares[other_platform(platform).key]
    if other >= OTHER_SHARE and own >= OTHER_SHARE:
        return mixed_file_message(platform, section), []
    if other >= CLEAR_SHARE or (other >= OTHER_SHARE and own < OTHER_SHARE):
        return wrong_file_message(platform, section), []
    warnings = []
    if own < CLEAR_SHARE:
        warnings.append(
            f"Warning: the market IDs in this file do not clearly look like {platform.name}'s "
            f"({_id_example(platform)}). Tally will read it as a {platform.name} file, but if the numbers look strange, "
            f"check that it came from {platform.name}."
        )
    elif platform is POLYMARKET and _looks_like_kalshi_numbers(trades):
        warnings.append(
            "Warning: every side is yes or no and every price is a whole number, as in a Kalshi file. If this file came from "
            "Kalshi, it belongs in the Kalshi section."
        )
    return None, warnings


def _id_example(platform: Platform) -> str:
    return "tickers like KXNFLGAME-25NOV09ATLIND-IND" if platform is KALSHI else "slugs like will-the-panthers-win-super-bowl-2026"


def _looks_like_kalshi_numbers(trades: pd.DataFrame) -> bool:
    if not {"side", "price_cents"} <= set(trades.columns):
        return False
    prices = pd.to_numeric(trades["price_cents"], errors="coerce")
    return bool(trades["side"].isin({"yes", "no"}).all() and prices.notna().all() and (prices % 1 == 0).all())


def read_upload(file, platform: Platform, section: str = "section") -> Upload:
    """Read an uploaded file for a platform: refuse it if it is the other platform's, then check its rows."""
    trades = load_csv(file)
    if trades is None:
        return Upload(problems=["The file could not be read as a CSV."])
    wrong, warnings = check_platform(trades, platform, section)
    if wrong:
        return Upload(wrong_file=wrong)
    problems = find_problems(trades, platform)
    if problems:
        return Upload(problems=problems)
    return Upload(trades=prepare(trades, platform), warnings=warnings)
