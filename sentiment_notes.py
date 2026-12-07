"""Plain-language notes and downloadable reports for the Reddit Sentiment tool.

Everything here is worked out from the same tables the charts use, for the week, window or months the user chose, so
the notes and reports change when the date boxes or the slider do. Functions return text (markdown bullets or a plain
text report); nothing here draws anything.
"""
import pandas as pd

import sentiment
from reddit_topics import PREDICTION_SUBS
from sentiment import ALL_ITEMS, COUNTS, MIN_ITEMS, SUB_LABELS

NOT_A_TOPIC = {ALL_ITEMS, "Prediction markets"}       # the second is every item about the markets themselves, in every community there
TITLE_CHARS = 110
REPORT_FOOTER = (
    "How this report was made: each section is a summary of what a community wrote in the period, drawn from its best-read "
    "posts and a sample of its best-liked comments; the mood words come from a language model that read a random sample of "
    "the items. It describes what people said and how positive or negative the wording was, not who the writers expect to "
    "win, and it is not advice or a forecast. Tone levels differ by community and topic, so compare a community with itself "
    "over time. Tally is a class prototype, is not affiliated with Reddit, and keeps no usernames. Data: Arctic Shift."
)


def label(sub: str) -> str:
    return SUB_LABELS.get(sub, sub)


def pts(value: float) -> str:
    """A tone in whole points with its sign, and a plain 0 rather than -0."""
    return "0" if round(value) == 0 else f"{round(value):+d}"


def tone_words(points: float) -> str:
    """How good or bad a net tone is, in words. The model reads Reddit as negative more often than positive, so even
    -10 is an ordinary level for many communities; the words are for the size of the number, not a verdict."""
    if points >= 20:
        return "clearly positive"
    if points >= 5:
        return "mildly positive"
    if points > -5:
        return "about even"
    if points > -20:
        return "mildly negative"
    return "clearly negative"


def tone_phrase(net: float, margin: float, enough: bool, scored: int) -> str:
    if not enough:
        return f"too few scored items for a tone ({scored})"
    return f"{tone_words(net)} ({pts(net)} points, luck range {margin:.0f})"


def shorten(title: str) -> str:
    title = " ".join(str(title).split())
    return title if len(title) <= TITLE_CHARS else title[: TITLE_CHARS - 1].rstrip() + "…"


def change_words(now: int, before: int) -> str:
    """'up 40% on the week before', or an empty string when the change is small or the base too thin to mean much."""
    if before < 20 or now < 20:
        return ""
    change = 100 * (now - before) / before
    if abs(change) < 25:
        return ""
    return f"{'up' if change > 0 else 'down'} {abs(change):.0f}% on the week before"


def link(post_id: str) -> str:
    return f"https://www.reddit.com/comments/{post_id}"


def comma_and(items: list[str]) -> str:
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]


# ---------- a week of the large communities (Topics this week) ----------

def community_week(weekly: pd.DataFrame, totals: pd.DataFrame, week: pd.Timestamp, sub: str, kinds: list[str]) -> dict:
    """What one community wrote in one week: its size, its topics (most posts first) and the tone of everything it wrote."""
    rows = sentiment.ranking(weekly, totals, week, [sub], kinds)
    rows = rows[rows["posts"] > 0].reset_index(drop=True) if len(rows) else rows
    this_week = sentiment.pick(totals[totals["week"] == week], [sub], ["post", "comment"])
    return {
        "sub": sub, "rows": rows, "everything": sentiment.everything_in_week(totals, week, [sub], kinds),
        "posts": int(this_week.loc[this_week["kind"] == "post", "items"].sum()),
        "comments": int(this_week.loc[this_week["kind"] == "comment", "items"].sum()),
    }


def ordered_communities(weekly: pd.DataFrame, totals: pd.DataFrame, week: pd.Timestamp, subs: list[str], kinds: list[str]) -> list[dict]:
    found = [community_week(weekly, totals, week, sub, kinds) for sub in subs]
    return sorted((c for c in found if c["posts"] + c["comments"] > 0), key=lambda c: -(c["posts"] + c["comments"]))


def top_posts_of(posts: pd.DataFrame | None, period: str, when: pd.Timestamp, sub: str, count: int) -> pd.DataFrame:
    if posts is None or posts.empty:
        return pd.DataFrame()
    rows = posts[(posts[period] == when) & (posts["subreddit"] == sub)]
    return rows.sort_values("score", ascending=False).head(count)


def week_headline(weekly: pd.DataFrame, totals: pd.DataFrame, week: pd.Timestamp, subs: list[str], kinds: list[str]) -> str:
    """One sentence on the most important topics of the week across the chosen communities ('' if nothing was written)."""
    overall = sentiment.ranking(weekly, totals, week, subs, kinds)
    overall = overall[overall["posts"] > 0]
    if overall.empty:
        return ""
    lead = []
    for r in overall.head(3).itertuples():
        more = change_words(r.posts, r.posts_before)
        lead.append(f"{r.topic} ({r.posts:,} posts" + (f", {more}" if more else "") + ")")
    return f"**Most important topics this week, across the chosen communities:** {comma_and(lead)}."


def week_table(community_posts: pd.DataFrame | None, week: pd.Timestamp, communities: list[dict]) -> pd.DataFrame:
    """One row per community, busiest first: its posts, main topics, overall tone and biggest post. For showing as a table."""
    rows = []
    for c in communities:
        found, every = c["rows"], c["everything"]
        busy = found[100 * found["posts"] / max(c["posts"], 1) >= 1] if len(found) else found
        if len(busy) and c["posts"]:
            topics = "; ".join(f"{r.topic} ({100 * r.posts / c['posts']:.0f}%)" for r in busy.head(3).itertuples())
            more = change_words(int(found.iloc[0]["posts"]), int(found.iloc[0]["posts_before"]))
            if more:
                topics += f"; {found.iloc[0]['topic']} posts {more}"
        else:
            topics = "Little that fits a tracked topic"
        tone = "-" if every is None else tone_phrase(every["net_tone"], every["margin"], bool(every["enough"]), int(every["scored"]))
        best = top_posts_of(community_posts, "week", week, c["sub"], 1)
        post = f"“{shorten(best.iloc[0]['title'])}” ({int(best.iloc[0]['score']):,} points)" if len(best) else "-"
        rows.append({
            "Community": label(c["sub"]), "Posts": f"{c['posts']:,}", "Items written": f"{c['posts'] + c['comments']:,}",
            "Main topics (share of its posts)": topics, "Overall wording": tone, "Biggest post": post,
        })
    return pd.DataFrame(rows).set_index("Community") if rows else pd.DataFrame()


# ---------- the prediction-market communities, by month ----------

def in_months(table: pd.DataFrame, start: pd.Timestamp, end: pd.Timestamp) -> pd.DataFrame:
    return table[(table["month"] >= start) & (table["month"] <= end)]


def month_name(month: pd.Timestamp) -> str:
    return f"{month:%B %Y}"


def span_text(start: pd.Timestamp, end: pd.Timestamp) -> str:
    return month_name(start) if start == end else f"{month_name(start)} to {month_name(end)}"


def topic_tone_table(communities: pd.DataFrame, sub: str, start: pd.Timestamp, end: pd.Timestamp) -> pd.DataFrame:
    """For one community over the months: each topic's items, items scored and net tone, with the luck range."""
    rows = in_months(communities[(communities["subreddit"] == sub) & ~communities["topic"].isin(NOT_A_TOPIC)], start, end)
    if rows.empty:
        return pd.DataFrame()
    return sentiment.add_tone(rows.groupby("topic")[COUNTS].sum().reset_index())


def community_totals(communities: pd.DataFrame, sub: str, start: pd.Timestamp, end: pd.Timestamp) -> pd.Series | None:
    rows = in_months(communities[(communities["subreddit"] == sub) & (communities["topic"] == ALL_ITEMS)], start, end)
    if rows.empty:
        return None
    return sentiment.add_tone(rows[COUNTS].sum().to_frame().T.astype(float)).iloc[0]


def pm_subs(monthly: pd.DataFrame, start: pd.Timestamp, end: pd.Timestamp) -> list[str]:
    rows = in_months(monthly, start, end)
    return [sub for sub in SUB_LABELS if sub in PREDICTION_SUBS and rows.loc[rows["subreddit"] == sub, ["posts", "comments"]].to_numpy().sum() > 0]


def activity_table(monthly: pd.DataFrame, communities: pd.DataFrame, start: pd.Timestamp, end: pd.Timestamp) -> pd.DataFrame:
    """One row per prediction-market community: how much it wrote in the months chosen, when, and about what."""
    rows = in_months(monthly, start, end).assign(total=lambda d: d["posts"] + d["comments"])
    out = []
    for sub in pm_subs(monthly, start, end):
        mine = rows[rows["subreddit"] == sub].sort_values("month")
        busiest = mine.loc[mine["total"].idxmax()]
        first, last = int(mine.iloc[0]["total"]), int(mine.iloc[-1]["total"])
        trend = "-"
        if len(mine) > 1 and first >= 50 and abs(last - first) >= 0.25 * first:
            trend = f"{first:,} ({mine.iloc[0]['month']:%b %Y}) to {last:,} ({mine.iloc[-1]['month']:%b %Y})"
        every, topics = community_totals(communities, sub, start, end), topic_tone_table(communities, sub, start, end)
        about = "-"
        if every is not None and len(topics):
            top = topics.assign(share=100 * topics["items"] / max(every["items"], 1)).sort_values("items", ascending=False).head(3)
            about = "; ".join(f"{r.topic} ({r.share:.0f}%)" for r in top.itertuples() if r.items > 0) or "-"
        out.append({
            "Community": label(sub), "Posts": f"{int(mine['posts'].sum()):,}", "Comments": f"{int(mine['comments'].sum()):,}",
            "Items a month": f"{mine['total'].sum() / len(mine):,.0f}", "Busiest month": f"{month_name(busiest['month'])} ({int(busiest['total']):,})",
            "First to last month": trend, "Talked about most (share of its items)": about,
        })
    return pd.DataFrame(out).set_index("Community") if out else pd.DataFrame()


def activity_headline(monthly: pd.DataFrame, start: pd.Timestamp, end: pd.Timestamp) -> str:
    rows = in_months(monthly, start, end).assign(total=lambda d: d["posts"] + d["comments"])
    subs = pm_subs(monthly, start, end)
    everyone = int(rows["total"].sum())
    if not subs or not everyone:
        return ""
    shares = comma_and([f"{label(s)} {100 * rows.loc[rows['subreddit'] == s, 'total'].sum() / everyone:.0f}%" for s in subs])
    return f"**Across the three communities, {span_text(start, end)}:** {everyone:,} posts and comments. Share of the writing: {shares}."


def tone_table(monthly: pd.DataFrame, communities: pd.DataFrame, start: pd.Timestamp, end: pd.Timestamp) -> pd.DataFrame:
    """One row per prediction-market community: its overall tone, how it moved, and its warmest and coolest topics."""
    out = []
    for sub in pm_subs(monthly, start, end):
        every = community_totals(communities, sub, start, end)
        if every is None:
            continue
        mine = in_months(monthly[(monthly["subreddit"] == sub) & monthly["enough"]], start, end).sort_values("month")
        moved = "-"
        if len(mine) >= 2:
            a, b = mine.iloc[0], mine.iloc[-1]
            moved = f"{pts(a['net_tone'])} ({a['month']:%b %Y}) to {pts(b['net_tone'])} ({b['month']:%b %Y})"
        topics = topic_tone_table(communities, sub, start, end)
        shown = topics[topics["enough"]] if len(topics) else topics
        warm = cool = note = "-"
        if len(shown) >= 2:
            w, c = shown.loc[shown["net_tone"].idxmax()], shown.loc[shown["net_tone"].idxmin()]
            warm = f"{w['topic']} ({pts(w['net_tone'])}, {tone_words(w['net_tone'])})"
            cool = f"{c['topic']} ({pts(c['net_tone'])}, {tone_words(c['net_tone'])})"
            note = "Luck ranges overlap: gap may be chance" if w["net_tone"] - w["margin"] <= c["net_tone"] + c["margin"] else "Gap wider than chance"
        elif len(topics):
            note = "No topic had enough scored items"
        out.append({
            "Community": label(sub), "Overall wording": tone_phrase(every["net_tone"], every["margin"], bool(every["enough"]), int(every["scored"])),
            "First to last month": moved, "Warmest topic": warm, "Coolest topic": cool, "Is the gap real?": note,
        })
    return pd.DataFrame(out).set_index("Community") if out else pd.DataFrame()


