"""Kalshi trading fees, from the exchange's fee schedule (effective July 7, 2026)."""
import numpy as np

# Fee = rate x contracts x price x (1 - price), with price in dollars, rounded up
# to the next cent on each order. Orders that fill right away pay the taker rate.
TAKER_FEE_RATE = 0.07
# Resting orders pay the maker rate when they fill, but only in the series below.
# In every other series a resting order is free.
MAKER_FEE_RATE = 0.0175

# The schedule's "Non-Standard Fees" table. A market's series is the part of its
# ticker before the first dash, so KXNFLGAME-25NOV02KCBUF-KC is in KXNFLGAME.
MAKER_FEE_SERIES = frozenset("""
    KXAAAGASM KXATPMATCH KXBALLONDOR KXBTCMAX150 KXCPI KXCPIYOY KXEGGS KXEMMYCACTO
    KXEMMYCACTR KXEMMYCSERIES KXEMMYDACTO KXEMMYDACTR KXEMMYDSERIES KXFED
    KXFEDDECISION KXGDP KXHEISMAN KXINXY KXIPO KXLALIGA KXLLM1 KXMARMAD
    KXMENWORLDCUP KXMLB KXMLBAL KXMLBASGAME KXMLBGAME KXMLBNL KXNASDAQ100Y KXNBA
    KXNBAEAST KXNBAMVP KXNBAROY KXNBAWEST KXNCAAF KXNCAAFACC KXNCAAFB10 KXNCAAFB12
    KXNCAAFGAME KXNCAAFPLAYOFF KXNCAAFSEC KXNFLAFCCHAMP KXNFLAFCEAST KXNFLAFCNORTH
    KXNFLAFCSOUTH KXNFLAFCWEST KXNFLCOTY KXNFLCPOTY KXNFLDPOTY KXNFLDROTY KXNFLGAME
    KXNFLMVP KXNFLNFCCHAMP KXNFLNFCEAST KXNFLNFCNORTH KXNFLNFCSOUTH KXNFLNFCWEST
    KXNFLOPOTY KXNFLOROTY KXNHL KXNHLEAST KXNHLWEST KXPAYROLLS KXPGARYDER
    KXPGASOLHEIM KXPGATOUR KXRATECUTCOUNT KXSB KXSUPERBOWLHEADLINE KXU3 KXUCL
    KXUCLGAME KXWCGAME KXWNBA KXWNBAGAME KXWTAMATCH
""".split())
# Series with no trading fee at all, for takers or makers.
NO_FEE_SERIES = frozenset("""
    KXBTCY KXCITRINI KXDOED KXELECTIRAN KXETHY KXGAMBLINGREPEAL KXGREENLAND
    KXIRANDEMOCRACY KXLAYOFFSYINFO KXPAHLAVIHEAD
""".split())
# Combos: every series whose name starts with this pays double the maker rate and
# the normal taker rate. The schedule exempts "uncorrelated NFL combos", which a
# ticker does not identify, so those are charged like any other combo.
COMBO_SERIES_PREFIX = "KXMVE"
COMBO_MAKER_MULTIPLIER = 2


def fee_dollars(contracts, price_cents, role, ticker):
    """Fee in dollars for each order. Works on single values or whole columns."""
    return fee_at_rate(fee_rate(role, ticker), contracts, price_cents)


def fee_rate(role, ticker):
    """The rate each order pays, which depends on its market's series and on whether it filled right away."""
    series = np.char.partition(np.char.upper(np.asarray(ticker, dtype=str)), "-")[..., 0]
    role = np.asarray(role)
    return np.select(
        [
            np.isin(series, list(NO_FEE_SERIES)),
            role == "taker",
            np.isin(series, list(MAKER_FEE_SERIES)),
            np.char.startswith(series, COMBO_SERIES_PREFIX),
        ],
        [0.0, TAKER_FEE_RATE, MAKER_FEE_RATE, COMBO_MAKER_MULTIPLIER * MAKER_FEE_RATE],
        default=0.0,
    )


def fee_at_rate(rate, contracts, price_cents):
    """Fee in dollars at a given rate, rounded up to the next cent on each order."""
    raw_cents = rate * contracts * price_cents * (100 - price_cents) / 100
    # Rounding to 6 places first stops 175.00000000001 from being rounded up to 176.
    return np.ceil(np.round(raw_cents, 6)) / 100
