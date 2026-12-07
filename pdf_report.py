"""The Edge Audit on one page, as a PDF to keep or print.

The page is drawn piece by piece with fpdf2 (text, boxes and four small charts), so the app needs no browser
and no image library to make it. Like the rest of Tally, it describes past trades only.
"""
import numpy as np
import pandas as pd
from fpdf import FPDF

from audit import MIN_TRADES_PER_BAND, Audit
from charts import GRIDLINE, INK, INK_SECONDARY, MUTED, PUBLIC, YOURS, comparison_bars, result_colour, round_step
from real_traders import RealComparison
from report import (
    ORDER_STYLES, PRICE_RANGES, STAKE_SIZES, headline, match_in_words, money, points, profile_headline,
    share_of_traders, signed_money, signed_percent,
)
from trader_profile import Comparison, Profile

# Everything is measured in points (72 to an inch) from the top left corner of a US Letter page.
PAGE_HEIGHT = 792
MARGIN = 36
WIDTH = 612 - 2 * MARGIN
GAP = 16                                   # between the two columns
COLUMN = (WIDTH - GAP) / 2
LEFT, RIGHT = MARGIN, MARGIN + COLUMN + GAP
# Where each part of the page starts, measured from the top.
TILES_TOP, CHARTS_TOP, PROFILE_TOP, WORDS_TOP = 84, 148, 334, 562
LINE_HEIGHT = 1.25                         # of wrapped text, as a multiple of its size
SMALLEST_TEXT = 5.5                        # text that does not fit is shrunk no further than this
BREAKDOWN_ROWS = 6                         # leagues or bet types listed; any more are added up in the last row
WHITE = "#ffffff"
# The app's see-through colours, mixed with white here because a printed page has no see-through ink.
YOURS_FAINT = "#9fc2ed"
GAIN_TINT, LOSS_TINT = "#f2f7f2", "#fdf5f5"
NOT_SETTLED = "None of these trades are in markets that have settled, so there is {nothing} yet."


class _Page(FPDF):
    """One Letter page, with shorter names for the few things the audit draws."""

    def __init__(self):
        super().__init__(unit="pt", format="letter")
        self.set_auto_page_break(False)    # the audit is one page; nothing may spill onto a second
        self.c_margin = 0
        self.add_page()

    def say(self, x, y, text, size=8.0, colour=INK, bold=False, align="L", fit=None, cover=False) -> float:
        """One line of text sitting on the line y. With fit, it is shrunk and then cut to that width.

        align says what x is: the text's left end (L), its right end (R) or its middle (C). Returns its right end.
        cover puts white behind the text, so a gridline does not run through a number.
        """
        text, style = _plain(text), "B" if bold else ""
        self.set_font("Helvetica", style, size)
        if fit:
            while size > SMALLEST_TEXT and self.get_string_width(text) > fit:
                size -= 0.25
                self.set_font("Helvetica", style, size)
            while len(text) > 4 and self.get_string_width(text) > fit:
                text = text[:-4] + "..."
        width = self.get_string_width(text)
        left = x - (width if align == "R" else width / 2 if align == "C" else 0)
        if cover:
            self.bar(left - 1, y - 0.8 * size, width + 2, size, WHITE)
        self.set_text_color(*_rgb(colour))
        self.text(left, y, text)
        return left + width

    def wrap(self, x, y, width, text, size=8.0, colour=INK, bold_headings=False, measure=False) -> float:
        """Text wrapped to a width, with its top at y. Returns where it ends. measure only works that out."""
        self.set_font("Helvetica", "", size)
        self.set_text_color(*_rgb(colour))
        self.set_xy(x, y)
        return y + self.multi_cell(
            width, size * LINE_HEIGHT, _plain(text), align="L", markdown=bold_headings, new_x="LEFT", new_y="NEXT",
            dry_run=measure, output="HEIGHT",
        )

    def heading(self, x, y, text) -> None:
        self.say(x, y + 9, text, 10, bold=True)

    def pen(self, colour, width=0.75) -> None:
        self.set_draw_color(*_rgb(colour))
        self.set_line_width(width)

    def bar(self, x, y, width, height, colour) -> None:
        self.set_fill_color(*_rgb(colour))
        self.rect(x, y, width, height, style="F")

    def box(self, x, y, width, height) -> None:
        self.pen(GRIDLINE)
        self.rect(x, y, width, height, style="D", round_corners=True, corner_radius=4)

    def dot(self, x, y, fill, edge) -> None:
        self.pen(edge, 1)
        self.set_fill_color(*_rgb(fill))
        self.ellipse(x - 3.5, y - 3.5, 7, 7, style="DF")

    def diamond(self, x, y) -> None:
        self.pen(WHITE, 1)
        self.set_fill_color(*_rgb(PUBLIC))
        self.polygon([(x, y - 4.5), (x + 4.5, y), (x, y + 4.5), (x - 4.5, y)], style="DF")

    def key(self, x, y, mark, colour, text) -> float:
        """One entry of a chart's legend: the mark, then what it stands for. Returns where the next one can start."""
        if mark == "line":
            self.pen(colour, 1.5)
            self.line(x, y - 2.5, x + 10, y - 2.5)
        elif mark == "bar":
            self.bar(x + 2, y - 6, 6, 6, colour)
        elif mark == "diamond":
            self.diamond(x + 5, y - 2.5)
        else:                              # a dot, or a ring when the middle is left white
            self.dot(x + 5, y - 2.5, WHITE if mark == "ring" else colour, colour)
        return self.say(x + 13, y, text, 6.5, INK_SECONDARY) + 8


def as_pdf(
    source: str, audit: Audit, profile: Profile, similar: Comparison | None, paragraphs: list[tuple[str, str]],
    real: RealComparison | None = None,
) -> bytes:
    """The audit on one page. similar is the comparison with traders like this one, real the one with real wallets
    (a sentence under it); paragraphs is report.summary."""
    page = _Page()
    page.set_title("Tally Edge Audit")
    _header(page, source, audit)
    _four_numbers(page, audit)
    _profit_and_loss(page, audit)
    _price_bands(page, audit)
    below = _comparison(page, similar, _trader_profile(page, profile) + 8)
    if real is not None:
        below = _real_wallets(page, real, below + 5, audit.platform.name)
    _breakdowns(page, audit)
    _in_words(page, paragraphs, max(WORDS_TOP, below + 10), audit.platform.disclaimer)
    return bytes(page.output())


def _header(page: _Page, source: str, audit: Audit) -> None:
    after = page.say(LEFT, 56, "Tally", 20, bold=True)
    page.say(after + 6, 56, "Edge Audit", 20, INK_SECONDARY)
    page.say(LEFT + WIDTH, 56, "Describes past trades only. Not advice.", 8, MUTED, align="R")
    first, last = audit.ledger["trade_time"].min(), audit.ledger["trade_time"].max()
    page.say(
        LEFT, 70, f"{source} - {audit.orders} order{'' if audit.orders == 1 else 's'}, {money(audit.stake)} staked, "
        f"filled from {_day(first)} to {_day(last)}", 8.5, INK_SECONDARY, fit=WIDTH,
    )
    page.pen(GRIDLINE)
    page.line(LEFT, 77, LEFT + WIDTH, 77)


def _four_numbers(page: _Page, audit: Audit) -> None:
    width = (WIDTH - 3 * 8) / 4
    for number, (label, value, note) in enumerate(headline(audit)):
        x = LEFT + number * (width + 8)
        page.box(x, TILES_TOP, width, 52)
        page.say(x + 8, TILES_TOP + 13, label, 7.5, INK_SECONDARY)
        page.say(x + 8, TILES_TOP + 32, value, 16, bold=True)
        page.say(x + 8, TILES_TOP + 44, note, 7, MUTED, fit=width - 16)


def _profit_and_loss(page: _Page, audit: Audit) -> None:
    x, y = LEFT, CHARTS_TOP
    page.heading(x, y, "Profit and loss")
    if audit.settled_orders == 0:
        page.wrap(x, y + 16, COLUMN, NOT_SETTLED.format(nothing="no profit or loss to show"), colour=INK_SECONDARY)
        return
    page.say(
        x, y + 19, f"On the {_settled(audit.settled_orders)}: {money(audit.settled_stake)} staked, "
        f"{money(audit.payout)} paid back, {money(audit.settled_fees)} in fees.", 7, MUTED, fit=COLUMN,
    )
    figures = [
        ("Before fees", audit.profit_before_fees, signed_money(audit.profit_before_fees)),
        ("After fees", audit.profit_after_fees, signed_money(audit.profit_after_fees)),
        ("Return on stake, after fees", audit.profit_after_fees, f"{100 * audit.profit_after_fees / audit.settled_stake:+.1f}%"),
    ]
    for number, (label, amount, value) in enumerate(figures):
        page.say(x + number * COLUMN / 3, y + 32, label, 6.5, INK_SECONDARY)
        page.say(x + number * COLUMN / 3, y + 46, value, 12, result_colour(amount), bold=True, fit=COLUMN / 3 - 6)
    after = page.key(x, y + 61, "line", YOURS, "Running total after fees")
    page.key(after, y + 61, "line", MUTED, "Before fees")
    _running_total(page, audit.ledger, x + 34, y + 68, COLUMN - 34, 86)


def _running_total(page: _Page, ledger: pd.DataFrame, left: float, top: float, width: float, height: float) -> None:
    """The running profit or loss on settled trades as two stepped lines, starting from zero."""
    settled = ledger[ledger["outcome"] != "not settled"]
    before = np.concatenate([[0], settled["profit_before_fees"].cumsum()])
    after = np.concatenate([[0], settled["profit_after_fees"].cumsum()])
    seconds = (settled["trade_time"] - settled["trade_time"].iloc[0]).dt.total_seconds().to_numpy()
    if seconds[-1] == 0:                   # every trade at the same moment: space them evenly instead
        seconds = np.arange(1.0, len(seconds) + 1)
    across = _scale(0, seconds[-1], left, left + width)
    low, high = min(0, before.min(), after.min()), max(0, before.max(), after.max())
    pad = 0.08 * ((high - low) or 1)
    low, high = low - pad if low < 0 else 0, high + pad if high > 0 else 0
    up = _scale(low, high, top + height, top)

    # A faint green wash above zero and a faint red one below it, as in the app.
    page.bar(left, top, width, up(0) - top, GAIN_TINT)
    page.bar(left, up(0), width, top + height - up(0), LOSS_TINT)
    ticks = _ticks(low, high)
    for tick in ticks:
        page.pen(MUTED if tick == 0 else GRIDLINE, 0.5)
        page.line(left, up(tick), left + width, up(tick))
        page.say(left - 4, up(tick) + 2.2, _dollars(tick, ticks), 6.5, MUTED, align="R")
    for totals, colour, thickness in [(before, MUTED, 1), (after, YOURS, 1.5)]:
        steps = [(left, up(0))]
        for moment, earlier, total in zip(seconds, totals[:-1], totals[1:]):
            steps += [(across(moment), up(earlier)), (across(moment), up(total))]
        page.pen(colour, thickness)
        page.polyline(steps)
    days = settled["trade_time"]
    page.say(left, top + height + 10, _day(days.iloc[0]), 6.5, MUTED)
    page.say(left + width, top + height + 10, _day(days.iloc[-1]), 6.5, MUTED, align="R")


def _price_bands(page: _Page, audit: Audit) -> None:
    """Win rate minus price in each band with its luck range, next to the public data (charts.band_chart)."""
    x, y = RIGHT, CHARTS_TOP
    page.heading(x, y, "Win rate minus price paid, by price band")
    if audit.overall["trades"] == 0:
        page.wrap(x, y + 16, COLUMN, NOT_SETTLED.format(nothing="nothing to chart"), colour=INK_SECONDARY)
        return
    page.say(
        x, y + 19, "Points, before fees. The line through a dot is its luck range. Public data: same role, same prices.",
        7, MUTED, fit=COLUMN,
    )
    bands = audit.by_band.reset_index(drop=True)
    traded = bands[bands["trades"] > 0]
    after = page.key(x, y + 32, "dot", YOURS, "Your trades")
    if not traded["enough_data"].all():
        after = page.key(after, y + 32, "ring", YOURS, f"Under {MIN_TRADES_PER_BAND} trades (mostly luck)")
    page.key(after, y + 32, "diamond", PUBLIC, "Public data")

    left, top, width, height = x + 26, y + 40, COLUMN - 26, 104
    low = min(0, (traded["excess_return_pp"] - traded["margin_pp"]).min(), traded["benchmark_pp"].min())
    high = max(0, (traded["excess_return_pp"] + traded["margin_pp"]).max(), traded["benchmark_pp"].max())
    pad = 0.08 * ((high - low) or 1)
    up = _scale(low - pad, high + pad, top + height, top)
    ticks = _ticks(low - pad, high + pad)
    for tick in ticks:
        page.pen(MUTED if tick == 0 else GRIDLINE, 0.5)
        page.line(left, up(tick), left + width, up(tick))
        page.say(left - 4, up(tick) + 2.2, "0" if tick == 0 else f"{tick:+.{0 if ticks[1] - ticks[0] >= 1 else 1}f}", 6.5, MUTED, align="R")

    slot = (width - 8) / len(bands)        # the bands start a little in from the axis, clear of its numbers
    for row in bands.itertuples():
        middle = left + 8 + (row.Index + 0.5) * slot
        page.say(middle, top + height + 10, str(row.band), 7, INK_SECONDARY, align="C")
        trades = f"{row.trades} trade{'' if row.trades == 1 else 's'}" if row.trades else "no trades"
        page.say(middle, top + height + 18, trades, 6.5, MUTED, align="C")
        if row.trades == 0:
            continue
        # Your dot sits left of the middle with its number on its left; the public data sits right, its number below.
        mine, public = middle - 6, middle + 12
        page.pen(YOURS if row.enough_data else YOURS_FAINT, 1.25)
        page.line(mine, up(row.excess_return_pp - row.margin_pp), mine, up(row.excess_return_pp + row.margin_pp))
        for end in (row.excess_return_pp - row.margin_pp, row.excess_return_pp + row.margin_pp):
            page.line(mine - 2.5, up(end), mine + 2.5, up(end))
        page.dot(mine, up(row.excess_return_pp), YOURS if row.enough_data else WHITE, WHITE if row.enough_data else YOURS)
        page.say(mine - 6, up(row.excess_return_pp) + 2.3, points(row.excess_return_pp), 6.5, align="R", cover=True)
        if pd.notna(row.benchmark_pp):
            page.diamond(public, up(row.benchmark_pp))
            page.say(public, up(row.benchmark_pp) + 12, points(row.benchmark_pp), 6.5, INK_SECONDARY, align="C", cover=True)


def _trader_profile(page: _Page, profile: Profile) -> float:
    """The three labels of the trader profile and the sentence that sums them up. Returns where it ends."""
    x, y = LEFT, PROFILE_TOP
    page.heading(x, y, "Trader profile")
    traits = [
        ("Order style", ORDER_STYLES[profile.order_style][0], f"{profile.taker_pct:.0f}% filled right away"),
        ("Price range", PRICE_RANGES[profile.price_range][0], f"average price {profile.avg_price_cents:.1f} cents"),
        ("Stake size", STAKE_SIZES[profile.stake_size][0], f"middle stake {money(profile.median_stake)}"),
    ]
    width = (COLUMN - 2 * 6) / 3
    for number, (label, value, note) in enumerate(traits):
        left = x + number * (width + 6)
        page.box(left, y + 15, width, 39)
        page.say(left + 6, y + 26, label, 6.5, INK_SECONDARY)
        page.say(left + 6, y + 38, value, 9, bold=True, fit=width - 12)
        page.say(left + 6, y + 48, note, 6.5, MUTED, fit=width - 12)
    return page.wrap(x, y + 60, COLUMN, profile_headline(profile), 7.5)


def _comparison(page: _Page, similar: Comparison | None, y: float) -> float:
    """Where the simulated traders like this one ended up, with a line at the history's own result. Returns where it ends."""
    x = LEFT
    page.heading(x, y, "Compared with similar traders")
    if similar is None:
        return page.wrap(x, y + 16, COLUMN, NOT_SETTLED.format(nothing="no result to compare"), colour=INK_SECONDARY)
    below = page.wrap(
        x, y + 13, COLUMN, f"{similar.traders:,} simulated traders (not real accounts) each made your "
        f"{_settled(similar.trades)} over again, winning as often as public trades of the same order type and price did.",
        7, MUTED,
    )
    figures = [
        ("Your result, after fees", signed_money(similar.yours), result_colour(similar.yours)),
        ("The middle simulated trader", signed_money(similar.typical), result_colour(similar.typical)),
        ("You finished ahead of", f"{share_of_traders(similar.ahead_of_pct)} of them", INK),
    ]
    for number, (label, value, colour) in enumerate(figures):
        page.say(x + number * COLUMN / 3, below + 10, label, 6.5, INK_SECONDARY)
        page.say(x + number * COLUMN / 3, below + 22, value, 10, colour, bold=True, fit=COLUMN / 3 - 6)

    top, height = below + 40, 38
    edges, share = comparison_bars(similar)
    across = _scale(edges[0], edges[-1], x, x + COLUMN)
    for start, end, pct in zip(edges[:-1], edges[1:], share):
        tall = height * pct / share.max()
        page.bar(across(start) + 0.4, top + height - tall, across(end) - across(start) - 0.8, tall, PUBLIC)
    page.pen(MUTED, 0.5)
    page.line(x, top + height, x + COLUMN, top + height)
    ticks = _ticks(edges[0], edges[-1])
    page.set_font("Helvetica", "", 6.5)
    for tick in ticks:                     # a number near either end is pulled inwards, so it stays inside the column
        half = page.get_string_width(_dollars(tick, ticks)) / 2
        page.say(min(max(across(tick), x + half), x + COLUMN - half), top + height + 9, _dollars(tick, ticks), 6.5, MUTED, align="C")
    # Your result: a line through the bars with its amount above, pulled inwards near either edge.
    yours = across(similar.yours)
    page.pen(YOURS, 1.5)
    page.line(yours, top - 3, yours, top + height)
    place = (yours - x) / COLUMN
    page.say(yours, top - 6, f"You: {signed_money(similar.yours)}", 7, bold=True, align="L" if place < 0.2 else "R" if place > 0.8 else "C")
    after = page.key(x, top + height + 21, "bar", PUBLIC, "Simulated traders: the share that ended in each range")
    page.key(after, top + height + 21, "line", YOURS, "You")
    return top + height + 23


def _real_wallets(page: _Page, real: RealComparison, y: float, platform: str) -> float:
    """One sentence on where the history sits among real wallets that trade like it. Returns where it ends."""
    return page.wrap(
        LEFT, y, COLUMN,
        f"**Real wallets.** {real.wallets:,} real {platform} wallets trade like this ({match_in_words(real.matched)}). Their "
        f"middle wallet returned {signed_percent(real.typical)} after fees on the money staked; this history returned "
        f"{signed_percent(real.yours)}, ahead of {share_of_traders(real.ahead_of_pct)} of them.",
        7, bold_headings=True,
    )


def _breakdowns(page: _Page, audit: Audit) -> None:
    """Leagues, then bet types: a short table each, with a bar for the profit or loss after fees."""
    x, y = RIGHT, PROFILE_TOP
    groupings = audit.platform.groupings
    page.heading(x, y, f"{groupings[0][2].capitalize()} and bet types")
    page.say(x, y + 19, "Profit or loss after fees on settled trades. The largest stake comes first.", 7, MUTED, fit=COLUMN)
    y += 32
    for (heading, _, others), table in zip(groupings, [audit.by_league, audit.by_bet_type]):
        rows = _fold(table, others)
        for text, right in [("Trades", 118), ("Staked", 166), ("Result after fees", COLUMN)]:
            page.say(x + right, y, text, 6.5, MUTED, align="R")
        page.say(x, y, heading, 6.5, MUTED)
        page.pen(GRIDLINE, 0.5)
        page.line(x, y + 3, x + COLUMN, y + 3)
        results = rows["profit_after_fees"].fillna(0)
        across = _scale(min(0, results.min()), max(0, results.max()), x + 174, x + 216)
        for row, result in zip(rows.itertuples(), results):
            y += 11.5
            page.say(x, y, row.group, 7.5, fit=92)
            page.say(x + 118, y, f"{row.orders:,}", 7.5, INK_SECONDARY, align="R")
            page.say(x + 166, y, money(row.stake), 7.5, INK_SECONDARY, align="R", fit=44)
            if row.trades == 0:
                page.say(x + COLUMN, y, "not settled", 7.5, MUTED, align="R")
                continue
            # The bar runs left or right from zero and the amount carries its sign, so colour is never the only cue.
            if round(result, 2) != 0:
                page.bar(min(across(0), across(result)), y - 6, abs(across(result) - across(0)), 6, result_colour(result))
            page.say(x + COLUMN, y, signed_money(result), 7.5, align="R", fit=42)
        if audit.settled_orders:
            page.pen(MUTED, 0.5)
            page.line(across(0), y - 11.5 * (len(rows) - 1) - 8, across(0), y + 2)
        y += 20
    page.say(
        x, y - 4, f"With fewer than {MIN_TRADES_PER_BAND} settled trades, a group's result says more about luck than about the group.",
        6.5, MUTED, fit=COLUMN,
    )


def _fold(table: pd.DataFrame, others: str) -> pd.DataFrame:
    """A league or bet-type table short enough for the page: past the first rows, the rest are added up in one."""
    columns = ["group", "orders", "stake", "trades", "profit_after_fees"]
    if len(table) <= BREAKDOWN_ROWS:
        return table[columns]
    rest = table.iloc[BREAKDOWN_ROWS - 1:]
    total = {"group": f"{len(rest)} other {others}"} | {column: rest[column].sum() for column in columns[1:]}
    return pd.concat([table.iloc[:BREAKDOWN_ROWS - 1][columns], pd.DataFrame([total])], ignore_index=True)


def _in_words(page: _Page, paragraphs: list[tuple[str, str]], y: float, disclaimer: str) -> None:
    """The explanation, in the largest text that fits above the disclaimer at the foot of the page."""
    page.heading(LEFT, y, "Explanation")
    foot = PAGE_HEIGHT - MARGIN - (page.wrap(LEFT, 0, WIDTH, disclaimer, 6.5, measure=True))
    texts = [f"**{heading}.** {paragraph}" for heading, paragraph in paragraphs]
    top, size = y + 15, 7.5
    while size > SMALLEST_TEXT and sum(page.wrap(LEFT, 0, WIDTH, text, size, bold_headings=True, measure=True) + 2.5 for text in texts) > foot - 8 - top:
        size -= 0.25
    for text in texts:
        top = page.wrap(LEFT, top, WIDTH, text, size, bold_headings=True) + 2.5
    page.pen(GRIDLINE)
    page.line(LEFT, foot - 5, LEFT + WIDTH, foot - 5)
    page.wrap(LEFT, foot, WIDTH, disclaimer, 6.5, MUTED)


def _scale(low: float, high: float, start: float, end: float):
    """Turns a value between low and high into a place between start and end on the page."""
    span = (high - low) or 1
    return lambda value: start + (value - low) / span * (end - start)


def _ticks(low: float, high: float, about: int = 4) -> np.ndarray:
    """Round numbers between low and high for an axis, about this many of them."""
    step = round_step((high - low) / about)
    return np.arange(np.ceil(low / step), np.floor(high / step) + 1) * step


def _dollars(amount: float, ticks: np.ndarray) -> str:
    """A dollar amount on an axis: whole dollars unless the ticks are less than a dollar apart."""
    cents = len(ticks) > 1 and ticks[1] - ticks[0] < 1
    return f"{'-' if amount < 0 else ''}${abs(amount):,.{2 if cents else 0}f}"


def _settled(trades: int) -> str:
    return f"{trades} settled trade{'' if trades == 1 else 's'}"


def _day(moment: pd.Timestamp) -> str:
    return f"{moment.day} {moment:%b %Y}"


def _rgb(colour: str) -> tuple[int, int, int]:
    return tuple(int(colour[place:place + 2], 16) for place in (1, 3, 5))


def _plain(text: str) -> str:
    """The PDF's built-in font only has Western European letters; anything else becomes a question mark."""
    return str(text).encode("latin-1", "replace").decode("latin-1")
