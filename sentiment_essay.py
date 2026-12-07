"""The written Reddit reports: what each community was talking about, in the week or months chosen, as prose.

A report opens with a synopsis (one or two paragraphs), then gives each community its own section (each month, for the
prediction-market communities), and ends every section with the links to the posts and comments it draws on.

The prose itself is data/sentiment_narratives.json: one short write-up for every community and week or month, written
from that community's best-read posts, best-liked comments, topics and measured mood (see scripts/build_narratives.py).
This module chooses the write-ups for the week, months and communities the user picked and joins them, so the report
changes with those choices. The only numbers it adds are the overall mood in words and a few counts in the synopsis.
"""
import json
from functools import lru_cache

import pandas as pd

import sentiment
import sentiment_notes as notes
from sentiment_notes import REPORT_FOOTER, comma_and, label, shorten, tone_words

NARRATIVES_FILE = sentiment.DATA / "sentiment_narratives.json"
LEAD_COMMUNITIES = 4          # how many communities' headlines go into the first synopsis paragraph


@lru_cache(maxsize=1)
def read_narratives() -> dict[str, dict]:
    """The write-ups by key ("week|2024-11-04|politics" or "month|2026-01-01|Kalshi"); empty if the file is missing."""
    if not NARRATIVES_FILE.exists():
        return {}
    return {item["key"]: item for item in json.loads(NARRATIVES_FILE.read_text(encoding="utf-8"))}


def key_of(period: str, start: pd.Timestamp, sub: str) -> str:
    return f"{period}|{start:%Y-%m-%d}|{sub}"


def day_text(day: pd.Timestamp) -> str:
    return f"{day:%B} {day.day}, {day.year}"


def quoted(text: str) -> str:
    return f"“{text}”"


def count_of(n, noun: str) -> str:
    return f"{int(n):,} {noun}" + ("" if int(n) == 1 else "s")


def slice_table(table: pd.DataFrame, period: str, first: pd.Timestamp, last: pd.Timestamp, sub: str) -> pd.DataFrame:
    """The digest rows of one community between two dates."""
    if table.empty:
        return table
    return table[(table["period"] == period) & table["start"].between(first, last) & (table["subreddit"] == sub)]


def heading(name: str) -> list[str]:
    return ["", "=" * 70, name, "=" * 70]


def link_lines(ids: list[str], posts: pd.DataFrame, comments: pd.DataFrame) -> list[str]:
    """The links under a section, for the posts and comments its write-up names (ids that are not in the digest are skipped)."""
    by_post = {row.post_id: row for row in posts.itertuples()}
    by_comment = {row.comment_id: row for row in comments.itertuples()}
    lines = []
    for id_ in dict.fromkeys(ids):
        if id_ in by_post:
            post = by_post[id_]
            lines.append(f"{quoted(shorten(post.title))} ({count_of(post.comments, 'comment')}, {int(post.score):,} points). https://www.reddit.com/comments/{post.post_id}")
        elif id_ in by_comment:
            comment = by_comment[id_]
            where = f"https://www.reddit.com/comments/{comment.post_id}/_/{comment.comment_id}/" if comment.post_id else f"https://www.reddit.com/api/info?id=t1_{comment.comment_id}"
            lines.append(f"Comment: {quoted(shorten(comment.quote))} ({int(comment.score):,} points). {where}")
    if not lines:
        return []
    return ["", "Links to the posts and comments discussed above:"] + [f"  {n}. {line}" for n, line in enumerate(lines, 1)]


def write_up(item: dict | None, posts: pd.DataFrame, comments: pd.DataFrame) -> list[str]:
    """One write-up as paragraphs, then its links."""
    if item is None:
        return ["No written summary is available for this community in this period."]
    lines = []
    for paragraph in item["narrative"].split("\n\n"):
        lines += [paragraph.strip(), ""]
    return lines[:-1] + link_lines(item["sources"], posts, comments)


# ---------- one week of the large communities ----------

def mood_sentence(totals: pd.DataFrame, week: pd.Timestamp, subs: list[str], kinds: list[str]) -> str:
    """One sentence on how positive or negative the communities' wording was overall, and whether it moved since the week before."""
    now = sentiment.everything_in_week(totals, week, subs, kinds)
    if now is None or not now["enough"]:
        return ""
    text = f"Taken together, the wording across these communities was {tone_words(now['net_tone'])}"
    before = sentiment.everything_in_week(totals, week - pd.Timedelta(days=7), subs, kinds)
    if before is not None and before["enough"]:
        gap = now["net_tone"] - before["net_tone"]
        if abs(gap) >= 5 and abs(gap) > now["margin"] + before["margin"]:
            text += f", {'warmer' if gap > 0 else 'cooler'} than the week before"
    return text + "."


def week_synopsis(communities: list[dict], week: pd.Timestamp, events: list[sentiment.Event], mood: str) -> list[str]:
    names = [label(c["sub"]) for c in communities]
    items = [read_narratives().get(key_of("week", week, c["sub"])) for c in communities]
    headlines = [item["headline"] for item in items if item]
    intro = f"This report covers the week of {day_text(week)} in {comma_and(names)}."
    if events:
        intro += " It was an important week: " + "; ".join(f"{e.name} ({e.day:%b} {e.day.day}, {e.day.year}), part of the {e.context}" for e in events) + "."
    first = " ".join([intro] + headlines[:LEAD_COMMUNITIES])
    second = " ".join(headlines[LEAD_COMMUNITIES:] + [mood]).strip()
    return [first] + ([second] if second else [])


def week_report(weekly: pd.DataFrame, totals: pd.DataFrame, week: pd.Timestamp, subs: list[str], kinds_name: str, kinds: list[str],
                events: list[sentiment.Event], communities: list[dict] | None = None,
                digest: tuple[pd.DataFrame, pd.DataFrame] | None = None) -> str:
    """The report of one week: a synopsis, then a write-up for each community with the links it draws on."""
    posts_table, comments_table = digest if digest is not None else sentiment.read_digest()
    end = week + pd.Timedelta(days=6)
    communities = communities if communities is not None else notes.ordered_communities(weekly, totals, week, subs, kinds)
    lines = [
        "TALLY - WHAT REDDIT WAS TALKING ABOUT",
        f"Week: Monday {week:%B} {week.day}, {week.year} to Sunday {end:%B} {end.day}, {end.year}",
        f"Communities: {', '.join(label(s) for s in subs)}",
        "", "SYNOPSIS",
    ]
    if not communities:
        return "\n".join(lines + ["", "Nothing was written in the chosen communities this week.", "", "-" * 70, REPORT_FOOTER])
    for paragraph in week_synopsis(communities, week, events, mood_sentence(totals, week, [c["sub"] for c in communities], kinds)):
        lines += ["", paragraph]
    lines += ["", "THE COMMUNITIES IN DETAIL"]
    for c in communities:
        sub = c["sub"]
        lines += heading(label(sub))
        lines += write_up(read_narratives().get(key_of("week", week, sub)), slice_table(posts_table, "week", week, week, sub), slice_table(comments_table, "week", week, week, sub))
    lines += ["", "-" * 70, REPORT_FOOTER]
    return "\n".join(lines)


# ---------- the prediction-market communities, over months ----------

def pm_synopsis(kind: str, monthly: pd.DataFrame, communities: pd.DataFrame, start: pd.Timestamp, end: pd.Timestamp,
                events: list[sentiment.Event]) -> list[str]:
    rows = notes.in_months(monthly, start, end).assign(total=lambda d: d["posts"] + d["comments"])
    subs = notes.pm_subs(monthly, start, end)
    span = notes.month_name(start) if start == end else f"{notes.month_name(start)} to {notes.month_name(end)}"
    intro = f"This report covers {span} in {comma_and([label(s) for s in subs])}."
    if events:
        intro += " Moments that mattered in these months: " + "; ".join(f"{e.name} ({e.day:%b} {e.day.day}, {e.day.year})" for e in events) + "."
    headlines = []
    for sub in subs:
        mine = rows[rows["subreddit"] == sub]
        busiest = mine.loc[mine["total"].idxmax(), "month"]            # the month each community wrote most, which says the most
        item = read_narratives().get(key_of("month", busiest, sub))
        if item:
            headlines.append(item["headline"])
    first = " ".join([intro] + headlines)
    by_month = rows.groupby("month")["total"].sum()
    extra = []
    if kind == "activity":
        if len(by_month) > 1:
            extra.append(f"Taken together the communities were busiest in {notes.month_name(by_month.idxmax())}, and activity {'grew' if by_month.iloc[-1] > by_month.iloc[0] else 'shrank'} between {notes.month_name(by_month.index[0])} and {notes.month_name(by_month.index[-1])}.")
        biggest = rows.groupby("subreddit")["total"].sum().idxmax()
        extra.append(f"{label(biggest)} wrote most of it.")
    else:
        pieces = []
        for sub in subs:
            every = notes.community_totals(communities, sub, start, end)
            if every is not None and every["enough"]:
                pieces.append(f"{label(sub)} {tone_words(every['net_tone'])}")
        if pieces:
            extra.append("On the whole, the wording in " + comma_and(pieces) + ", and tone levels differ by community, so compare each community with itself over time.")
    return [first] + ([" ".join(extra)] if extra else [])


def pm_report(kind: str, monthly: pd.DataFrame, communities: pd.DataFrame, start: pd.Timestamp, end: pd.Timestamp,
              events: list[sentiment.Event], digest: tuple[pd.DataFrame, pd.DataFrame] | None = None) -> str:
    """The report on the prediction-market communities over the months chosen: kind is 'activity' or 'tone', which decides
    what the closing paragraph of the synopsis adds."""
    posts_table, comments_table = digest if digest is not None else sentiment.read_digest()
    subs = notes.pm_subs(monthly, start, end)
    lines = [
        "TALLY - WHAT THE PREDICTION-MARKET COMMUNITIES WERE TALKING ABOUT",
        f"Months: {notes.span_text(start, end)}", f"Communities: {', '.join(label(s) for s in subs)}",
        "", "SYNOPSIS",
    ]
    for paragraph in pm_synopsis(kind, monthly, communities, start, end, events):
        lines += ["", paragraph]
    lines += ["", "THE COMMUNITIES IN DETAIL"]
    for sub in subs:
        lines += heading(label(sub))
        for month in notes.in_months(monthly[monthly["subreddit"] == sub], start, end).sort_values("month")["month"]:
            lines += ["", f"{notes.month_name(month)}:"]
            lines += write_up(read_narratives().get(key_of("month", month, sub)), slice_table(posts_table, "month", month, month, sub), slice_table(comments_table, "month", month, month, sub))
    lines += ["", "-" * 70, REPORT_FOOTER]
    return "\n".join(lines)
