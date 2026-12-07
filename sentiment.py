"""Reddit tone: weekly figures for each topic, read from the tables scripts/build_sentiment.py writes.

The tables hold counts only: for each week, subreddit, topic and kind (post or comment) how many items there were, how
many had a positive and how many a negative tone, and the sum of the tone scores. Everything here adds those counts up.

Net tone is the share of positive items minus the share of negative items, in percentage points (-100 to +100). Its
luck range is how far chance alone could move it, treating each item as an independent draw; comments in one thread are
alike, so the true range is wider.
"""
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

from reddit_topics import PREDICTION_SUBS, TOPIC_NAMES


DATA = Path(__file__).parent / "data"
# A week of a topic with fewer items than this is left blank: the tone of a handful of posts says little.
MIN_ITEMS = 20
COUNTS = ["items", "scored", "m_pos", "m_neg"]       # what is added up when weeks or communities are combined
ALL_ITEMS = "All items"           # the topic that stands for every item in sentiment_communities.csv
NINETY_PERCENT = 1.645           # standard errors either side that cover 90% of the draws
KINDS = {"Posts and comments": ["post", "comment"], "Posts only": ["post"], "Comments only": ["comment"]}
# Larger communities have the topics below; a prediction-market community is about all of them.
SUB_LABELS = {sub: f"r/{sub}" for sub in ["politics", "Conservative", "wallstreetbets", "Economics", "Bitcoin", "nfl", "CFB",
                                          "nba", "baseball", "sportsbook", "sportsbetting", "Kalshi", "Polymarket", "PredictionMarkets"]}


@dataclass(frozen=True)
class Window:
    """A stretch of weeks with full coverage, for the large communities."""
    name: str
    span: str
    first: date
    after_last: date


WINDOWS = {
    # Whole weeks only (Monday to Sunday), so no week is shown with part of its days missing.
    "election": Window("2024 US election", "July to December 2024", date(2024, 7, 1), date(2024, 12, 30)),
    "nfl": Window("2025 NFL season", "August 2025 to February 2026", date(2025, 8, 4), date(2026, 2, 23)),
}
MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"]


def monday_on_or_after(day: date) -> date:
    return day + timedelta(days=-day.weekday() % 7)


def make_window(start_year: int, start_month: int, end_year: int, end_month: int) -> Window | None:
    """The window from the first week that starts in the first month to the last week that starts in the last month.

    None if the last month comes before the first. Weeks are Monday to Sunday, as in the tables.
    """
    if (end_year, end_month) < (start_year, start_month):
        return None
    first = monday_on_or_after(date(start_year, start_month, 1))
    after_last = monday_on_or_after(date(end_year + end_month // 12, end_month % 12 + 1, 1))
    name = f"{MONTHS[start_month - 1]} {start_year} to {MONTHS[end_month - 1]} {end_year}"
    return Window(name, name, first, after_last)


def coverage() -> list[tuple[pd.Timestamp, pd.Timestamp]]:
    """The runs of whole weeks the large communities were read for, as (first week, last week). The tables also hold a
    part-week at the end of each run, which is never shown."""
    return [(pd.Timestamp(w.first), pd.Timestamp(w.after_last) - pd.Timedelta(days=7)) for w in WINDOWS.values()]

@dataclass(frozen=True)
class Event:
    """A moment that made a week or month matter to the topics Reddit was talking about."""
    day: date
    name: str
    context: str


EVENTS = [
    Event(date(2024, 7, 15), "Republican National Convention begins", "2024 US election"),
    Event(date(2024, 7, 21), "Biden ends his campaign", "2024 US election"),
    Event(date(2024, 8, 19), "Democratic National Convention begins", "2024 US election"),
    Event(date(2024, 9, 10), "Harris-Trump debate", "2024 US election"),
    Event(date(2024, 11, 5), "Election Day", "2024 US election"),
    Event(date(2025, 9, 4), "NFL season kicks off", "2025 NFL season"),
    Event(date(2026, 1, 4), "NFL regular season ends", "2025 NFL season"),
    Event(date(2026, 1, 10), "NFL playoffs begin", "2025 NFL season"),
    Event(date(2026, 2, 8), "Super Bowl LX", "2025 NFL season"),
    Event(date(2026, 6, 11), "FIFA World Cup begins", "2026 World Cup"),
    Event(date(2026, 7, 19), "FIFA World Cup final", "2026 World Cup"),
    Event(date(2026, 11, 3), "US midterm elections", "2026 US midterms"),
]


def events_in(window: Window) -> list[Event]:
    """The events whose week falls in the window."""
    return [e for e in EVENTS if window.first <= e.day - timedelta(days=e.day.weekday()) < window.after_last]


def event_weeks(window: Window) -> dict[pd.Timestamp, list[Event]]:
    """For each week of the window with an event in it (the week starts on a Monday), the events."""
    weeks: dict[pd.Timestamp, list[Event]] = {}
    for event in events_in(window):
        weeks.setdefault(pd.Timestamp(event.day - timedelta(days=event.day.weekday())), []).append(event)
    return weeks

# The prediction-market communities are small, so they are read in full from August 2025, up to the last whole week.
PM_WINDOW = Window("Prediction-market communities", "August 2025 to November 2026", date(2025, 8, 4), date(2026, 11, 30))
COMMUNITIES = ["Kalshi", "Polymarket", "PredictionMarkets"]


def add_scored(table: pd.DataFrame, model: pd.DataFrame | None, keys: list[str]) -> pd.DataFrame:
    """Adds the columns the tone is worked out from: `scored` items and how many the model called positive and negative.

    `items` stays the number of items written (word-list build, every item). The model scores a random sample (see
    scripts/build_model_tone.py), so its counts are matched on `keys`. Without a model table, the word-list counts stand in.
    """
    table = table.copy()
    if model is None:
        table["scored"], table["m_pos"], table["m_neg"] = table["items"], table["positive"], table["negative"]
        return table
    sample = model.rename(columns={"items": "scored", "positive": "m_pos", "negative": "m_neg"})
    table = table.merge(sample[keys + ["scored", "m_pos", "m_neg"]], on=keys, how="left")
    table[["scored", "m_pos", "m_neg"]] = table[["scored", "m_pos", "m_neg"]].fillna(0).astype(int)
    return table


def read_tables(folder: Path = DATA) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """The weekly, totals, top-posts and prediction-market-community tables, with their weeks and months as dates."""

    def read(name: str, date: str, optional: bool = False) -> pd.DataFrame | None:
        path = folder / name
        return pd.read_csv(path, parse_dates=[date]) if path.exists() or not optional else None

    weekly, totals = read("sentiment_weekly.csv", "week"), read("sentiment_totals.csv", "week")
    top, communities = read("sentiment_top_posts.csv", "week"), read("sentiment_communities.csv", "month")
    model = {name: read(f"sentiment_model_{name}.csv", date, optional=True)
             for name, date in (("weekly", "week"), ("totals", "week"), ("communities", "month"))}
    return (
        add_scored(weekly, model["weekly"], ["week", "subreddit", "topic", "kind"]),
        add_scored(totals, model["totals"], ["week", "subreddit", "kind"]),
        top,
        add_scored(communities, model["communities"], ["month", "subreddit", "topic", "kind"]),
    )

def read_community_posts(folder: Path = DATA) -> tuple[pd.DataFrame | None, pd.DataFrame | None]:
    """The top posts of each week and community, and of each month for the prediction-market communities (None if not built)."""
    def read(name: str, period: str) -> pd.DataFrame | None:
        path = folder / name
        return pd.read_csv(path, parse_dates=[period]) if path.exists() else None

    return read("sentiment_community_posts.csv", "week"), read("sentiment_community_posts_monthly.csv", "month")


def read_digest(folder: Path = DATA) -> tuple[pd.DataFrame, pd.DataFrame]:
    """The best-read posts and best-liked comments of each week and community (each month for the prediction-market ones),
    which the written reports quote. Empty tables if scripts/build_community_digest.py has not been run."""
    def read(name: str) -> pd.DataFrame:
        path = folder / name
        return pd.read_csv(path, parse_dates=["start"], keep_default_na=False) if path.exists() else pd.DataFrame(
            columns=["period", "start", "subreddit", "score", "tone", "topics", "post_id"])

    return read("sentiment_digest_posts.csv"), read("sentiment_digest_comments.csv")


def subs_in(table: pd.DataFrame, window: Window, prediction_markets: bool = True) -> list[str]:
    """The communities with items in the window, in the order SUB_LABELS lists them. The prediction-market communities
    can be left out (the market-information page sets Reddit beside Polymarket sports and politics, not beside them)."""
    found = set(in_window(table, window)["subreddit"])
    if not prediction_markets:
        found -= PREDICTION_SUBS
    return [sub for sub in SUB_LABELS if sub in found]


def in_window(table: pd.DataFrame, window: Window) -> pd.DataFrame:
    """The rows of the weeks inside the window that were read in full: the large communities in the WINDOWS, the
    prediction-market communities from PM_WINDOW. The part-weeks at the ends of the data are left out."""
    def inside(spans) -> pd.Series:
        mask = pd.Series(False, index=table.index)
        for span in spans:
            mask |= (table["week"] >= pd.Timestamp(span.first)) & (table["week"] < pd.Timestamp(span.after_last))
        return mask

    whole = inside([PM_WINDOW]).where(table["subreddit"].isin(PREDICTION_SUBS), inside(WINDOWS.values()))
    return table[whole & (table["week"] >= pd.Timestamp(window.first)) & (table["week"] < pd.Timestamp(window.after_last))]

def topics_in(weekly: pd.DataFrame) -> list[str]:
    """The topics that appear in the table, in the order the rules list them."""
    return [topic for topic in TOPIC_NAMES if topic in set(weekly["topic"])]


def net_tone(items, positive, negative):
    """Share positive minus share negative, in points. Works on numbers and on columns."""
    return 100 * (np.asarray(positive) - np.asarray(negative)) / np.maximum(np.asarray(items), 1)


def tone_margin(items, positive, negative):
    """How far chance alone could move the net tone (90% of the time), in points."""
    n = np.maximum(np.asarray(items, dtype=float), 1)
    mean = (np.asarray(positive) - np.asarray(negative)) / n
    variance = np.maximum((np.asarray(positive) + np.asarray(negative)) / n - mean ** 2, 0)
    return 100 * NINETY_PERCENT * np.sqrt(variance / n)


def add_tone(table: pd.DataFrame) -> pd.DataFrame:
    """Adds net tone, its luck range, the positive and negative shares and whether there are enough items to show them."""
    table = table.copy()
    table["net_tone"] = net_tone(table["scored"], table["m_pos"], table["m_neg"])
    table["margin"] = tone_margin(table["scored"], table["m_pos"], table["m_neg"])
    table["positive_pct"] = 100 * table["m_pos"] / table["scored"].clip(lower=1)
    table["negative_pct"] = 100 * table["m_neg"] / table["scored"].clip(lower=1)
    table["enough"] = table["scored"] >= MIN_ITEMS
    return table


def pick(table: pd.DataFrame, subs: list[str], kinds: list[str]) -> pd.DataFrame:
    return table[table["subreddit"].isin(subs) & table["kind"].isin(kinds)]


def weekly_series(weekly: pd.DataFrame, totals: pd.DataFrame, topic: str, subs: list[str], kinds: list[str],
                  window: Window) -> pd.DataFrame:
    """One row per week of the window: posts on the topic, and the tone of its items next to the tone of every item."""
    weeks = pd.DataFrame({"week": pd.date_range(
        pd.Timestamp(window.first).to_period("W-SUN").start_time, pd.Timestamp(window.after_last) - pd.Timedelta(days=1), freq="W-MON",
    )})
    on_topic = pick(in_window(weekly[weekly["topic"] == topic], window), subs, kinds)
    topic_rows = on_topic.groupby("week")[COUNTS].sum()
    everything = pick(in_window(totals, window), subs, kinds).groupby("week")[COUNTS].sum()
    posts = pick(in_window(weekly[weekly["topic"] == topic], window), subs, ["post"]).groupby("week")["items"].sum()
    table = weeks.merge(add_tone(topic_rows.reset_index()) if len(topic_rows) else _empty(), on="week", how="left")
    table = table.merge(
        add_tone(everything.reset_index()).rename(columns=lambda c: c if c == "week" else f"all_{c}") if len(everything)
        else _empty("all_"), on="week", how="left",
    )
    table["posts"] = table["week"].map(posts).fillna(0).astype(int)
    table["items"] = table["items"].fillna(0).astype(int)
    table["scored"] = table["scored"].fillna(0).astype(int)
    return table[table["week"].isin(set(everything.index) | set(topic_rows.index))].reset_index(drop=True)


def _empty(prefix: str = "") -> pd.DataFrame:
    columns = ["week", "items", "scored", "m_pos", "m_neg", "net_tone", "margin", "positive_pct", "negative_pct", "enough"]
    return pd.DataFrame({c if c == "week" else prefix + c: [] for c in columns})


def ranking(weekly: pd.DataFrame, totals: pd.DataFrame, week: pd.Timestamp, subs: list[str], kinds: list[str]) -> pd.DataFrame:
    """The topics of one week, most posts first: posts, posts the week before, and the tone of the items about each."""
    before = week - pd.Timedelta(days=7)
    this_week, last_week = (pick(weekly[weekly["week"] == w], subs, ["post"]).groupby("topic")["items"].sum() for w in (week, before))
    all_posts = pick(totals[totals["week"] == week], subs, ["post"])["items"].sum()
    tone = add_tone(pick(weekly[weekly["week"] == week], subs, kinds).groupby("topic")[COUNTS].sum().reset_index())
    rows = pd.DataFrame({"topic": topics_in(weekly)})
    rows["posts"] = rows["topic"].map(this_week).fillna(0).astype(int)
    rows["posts_before"] = rows["topic"].map(last_week).fillna(0).astype(int)
    rows["posts_per_1000"] = 1000 * rows["posts"] / max(all_posts, 1)
    rows = rows.merge(tone, on="topic", how="left")
    rows["items"] = rows["items"].fillna(0).astype(int)
    rows["scored"] = rows["scored"].fillna(0).astype(int)
    rows["enough"] = rows["enough"].fillna(False).astype(bool)
    return rows[(rows["posts"] > 0) | (rows["items"] > 0)].sort_values(["posts", "scored"], ascending=False).reset_index(drop=True)


def everything_in_week(totals: pd.DataFrame, week: pd.Timestamp, subs: list[str], kinds: list[str]) -> pd.Series | None:
    """The tone of every item of the week in the chosen communities, whatever its topic, or None if there is none."""
    rows = pick(totals[totals["week"] == week], subs, kinds)
    if rows.empty:
        return None
    return add_tone(rows[COUNTS].sum().to_frame().T.astype(float)).iloc[0]


def monthly_by_community(communities: pd.DataFrame) -> pd.DataFrame:
    """For each prediction-market community and month: posts, comments and the tone of everything written."""
    everything = communities[communities["topic"] == ALL_ITEMS]
    wide = everything.pivot_table(index=["month", "subreddit"], columns="kind", values="items", aggfunc="sum", fill_value=0)
    wide = wide.rename(columns={"post": "posts", "comment": "comments"}).reindex(columns=["posts", "comments"], fill_value=0).reset_index()
    tone = everything.groupby(["month", "subreddit"])[COUNTS].sum().reset_index()
    return wide.merge(add_tone(tone), on=["month", "subreddit"])


def topic_shares(communities: pd.DataFrame) -> pd.DataFrame:
    """For each month, the share (%) of what the prediction-market communities wrote that was about each topic."""
    base = communities[communities["topic"] == ALL_ITEMS].groupby("month")["items"].sum()
    rows = communities[~communities["topic"].isin([ALL_ITEMS, "Prediction markets"])]
    shares = rows.groupby(["month", "topic"])["items"].sum().unstack(fill_value=0)
    return (100 * shares.div(base, axis=0)).reindex(columns=[t for t in TOPIC_NAMES if t in shares.columns])

# The Polymarket segment (data/polymarket_monthly.csv) that each topic is set beside. The segment is every market of that kind,
# not only the topic: sports volume is all sports, not only the NFL.
TOPIC_SEGMENT = {
    "NFL": "sports", "College football": "sports", "NBA": "sports", "MLB": "sports", "Sports betting": "sports",
    "President and elections": "politics", "Congress": "politics", "Bitcoin and crypto": "crypto",
}
MIN_OVERLAY_MONTHS = 3


def polymarket_overlay(weekly: pd.DataFrame, topic: str, subs: list[str], window: Window, monthly: pd.DataFrame) -> pd.DataFrame | None:
    """Reddit posts on a topic and Polymarket trading in its segment, by month, each as a weekly average and as an index.

    A month counts when a week of the window starts in it and Polymarket's data covers it. The index is
    100 at the average of the months shown, so two series of different size can share one axis. None if there is no segment
    for the topic or fewer than MIN_OVERLAY_MONTHS months overlap.
    """
    segment = TOPIC_SEGMENT.get(topic)
    if segment is None:
        return None
    posts = pick(in_window(weekly[weekly["topic"] == topic], window), subs, ["post"]).groupby("week")["items"].sum()
    if posts.empty:
        return None
    reddit = posts.groupby(posts.index.to_period("M")).mean()                   # average posts a week, by the month a week starts in
    first_week, last_week = posts.index.min(), posts.index.max()
    volume = monthly[monthly["segment"] == segment].assign(month=lambda d: pd.PeriodIndex(d["month"], freq="M")).set_index("month")["volume_usd"]
    days = pd.Series({month: month.days_in_month for month in volume.index})
    table = pd.DataFrame({"reddit_posts_per_week": reddit, "polymarket_usd_per_week": 7 * volume / days}).dropna()
    # Keep the months from the window's first week to its last.
    table = table[(table.index.start_time >= first_week.to_period("M").start_time) & (table.index.start_time <= last_week.to_period("M").start_time)]
    if len(table) < MIN_OVERLAY_MONTHS:
        return None
    table["reddit_index"] = 100 * table["reddit_posts_per_week"] / table["reddit_posts_per_week"].mean()
    table["polymarket_index"] = 100 * table["polymarket_usd_per_week"] / table["polymarket_usd_per_week"].mean()
    table.index = table.index.to_timestamp()
    return table.rename_axis("month").reset_index()


def _pts(value: float) -> str:
    """A tone in whole points with its sign, and a plain 0 rather than -0."""
    return "0" if round(value) == 0 else f"{round(value):+d}"


def week_in_words(rows: pd.DataFrame, everything: pd.Series | None, week: pd.Timestamp) -> str:
    """A plain-language read of the topics table of one week."""
    if rows.empty:
        return ""
    lead = rows.iloc[0]
    text = f"In the week starting {week:%B} {week.day}, {week.year}, the topic with the most posts was **{lead['topic']}** ({lead['posts']:,} posts)."
    shown = rows[rows["enough"]]
    if len(shown) >= 2:
        warm, cool = shown.loc[shown["net_tone"].idxmax()], shown.loc[shown["net_tone"].idxmin()]
        text += (
            f" Among topics with enough items to score, the wording was warmest on **{warm['topic']}** ({_pts(warm['net_tone'])} points, "
            f"luck range {warm['margin']:.0f}) and coolest on **{cool['topic']}** ({_pts(cool['net_tone'])}, luck range {cool['margin']:.0f})."
        )
        if warm["net_tone"] - warm["margin"] <= cool["net_tone"] + cool["margin"]:
            text += " Their luck ranges overlap, so the gap may be chance."
        else:
            text += " That gap is wider than chance alone would usually make it, but topics differ in tone as a rule, so it says little about the week."
    if everything is not None:
        text += f" Everything written that week had a net tone of {_pts(everything['net_tone'])}."
    return text


def topic_in_words(series: pd.DataFrame, topic: str) -> str:
    """A plain-language read of one topic over the weeks of a window."""
    if series["posts"].sum() == 0:
        return ""
    busiest = series.loc[series["posts"].idxmax()]
    text = f"**{topic}** drew the most posts in the week starting {busiest['week']:%B} {busiest['week'].day} ({busiest['posts']:,} posts)."
    shown = series[series["enough"].fillna(False).astype(bool)]
    if len(shown) >= 2:
        warm, cool = shown.loc[shown["net_tone"].idxmax()], shown.loc[shown["net_tone"].idxmin()]
        text += (
            f" Its wording was warmest in the week of {warm['week']:%B} {warm['week'].day} ({_pts(warm['net_tone'])} points) and coolest in the week "
            f"of {cool['week']:%B} {cool['week'].day} ({_pts(cool['net_tone'])})."
        )
        text += (
            " The two luck bands overlap, so that swing may be chance." if warm["net_tone"] - warm["margin"] <= cool["net_tone"] + cool["margin"]
            else " The two luck bands do not overlap, so the swing is larger than chance alone would usually make it."
        )
    return text