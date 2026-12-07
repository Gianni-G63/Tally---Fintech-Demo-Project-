"""Builds the Reddit tone tables the app reads, from the raw Reddit files that fetch_reddit.py wrote.

Usage:  python build_sentiment.py <raw reddit folder> <output data folder>

Writes into the data folder:
  sentiment_weekly.csv       one row per week, subreddit, topic and kind (post or comment): items, positive, negative, tone sum
  sentiment_totals.csv       the same counts for every scored item of the week, subreddit and kind, whatever its topic
  sentiment_top_posts.csv    the three highest-scored posts of each week and topic (title, subreddit, score, tone, post id)
  sentiment_communities.csv  the same by calendar month, for the prediction-market communities only; the topic "All items"
                             holds every scored item whatever its topic
No usernames are in the raw files or in these tables.
"""
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from reddit_topics import ALL_SUBS, PREDICTION_SUBS, TONE_CUTOFF, TOPIC_NAMES, clean, is_text, score_frame, topics_of    # noqa: E402

TOP_POSTS = 3
SELFTEXT_CHARS = 600         # the start of a post's text is scored with its title
TITLE_CHARS = 220
ALL_ITEMS = "All items"


def read_kind(raw: Path, kind: str) -> pd.DataFrame:
    files = sorted((raw / kind).glob("*/*.parquet"))
    frames = [pd.read_parquet(file) for file in files]
    frames = [frame for frame in frames if len(frame)]
    items = pd.concat(frames, ignore_index=True).drop_duplicates("id")
    unknown = set(items["subreddit"]) - ALL_SUBS
    assert not unknown, f"communities spelled differently from reddit_topics.ALL_SUBS: {unknown}"
    return items


def period_of(created_utc: pd.Series, period: str) -> pd.Series:
    """The first day of each item's week (a Monday) or month, in UTC."""
    return pd.to_datetime(created_utc, unit="s").dt.to_period(period).dt.start_time


def load_posts(raw: Path) -> pd.DataFrame:
    posts = read_kind(raw, "posts")
    posts = posts[~posts["bot"].fillna(False).astype(bool)].copy()
    title = posts["title"].fillna("").map(clean)
    text = posts["selftext"].fillna("").map(clean).str[:SELFTEXT_CHARS]
    text = text.where(text.map(is_text), "")                    # a removed post keeps its title and drops the "[removed]"
    posts["words"] = (title + ". " + text).str.strip(". ")
    posts["title_clean"] = title.str[:TITLE_CHARS]
    return posts[posts["title_clean"].map(is_text)].copy()


def tone_and_topics(frame: pd.DataFrame, text_column: str, inherited: dict | None = None) -> pd.DataFrame:
    """Scores each item and finds its topics (from its own words and sub, and from the post it replies under)."""
    frame = score_frame(frame, text_column)
    topics = [topics_of(text, sub) for text, sub in zip(frame["text"], frame["subreddit"])]
    if inherited is not None:
        topics = [own | inherited.get(link[3:], set()) for own, link in zip(topics, frame["link_id"].fillna("").astype(str))]
    frame["topics"] = topics
    frame["week"] = period_of(frame["created_utc"], "W-SUN")
    frame["month"] = period_of(frame["created_utc"], "M")
    return frame


def aggregate(items: pd.DataFrame, kind: str, period: str) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Counts by period, subreddit, topic and kind, and the same counts for all items whatever their topic."""
    items = items.assign(
        kind=kind, positive=(items["tone"] >= TONE_CUTOFF).astype(int), negative=(items["tone"] <= -TONE_CUTOFF).astype(int),
    )
    counts = dict(items=("tone", "size"), positive=("positive", "sum"), negative=("negative", "sum"), tone_sum=("tone", "sum"))
    totals = items.groupby([period, "subreddit", "kind"]).agg(**counts).reset_index()
    exploded = items.explode("topics").dropna(subset=["topics"]).rename(columns={"topics": "topic"})
    by_topic = exploded.groupby([period, "subreddit", "topic", "kind"]).agg(**counts).reset_index()
    return by_topic, totals


def main() -> None:
    raw, out = Path(sys.argv[1]), Path(sys.argv[2])
    posts = tone_and_topics(load_posts(raw).drop(columns=["text"], errors="ignore"), "words")
    print(f"{len(posts):,} posts scored", flush=True)
    inherited = dict(zip(posts["id"], posts["topics"]))

    comments = read_kind(raw, "comments")
    comments = comments[~comments["bot"].fillna(False).astype(bool)]
    comments = tone_and_topics(comments, "body", inherited)
    print(f"{len(comments):,} comments scored", flush=True)

    post_weekly, post_totals = aggregate(posts, "post", "week")
    comment_weekly, comment_totals = aggregate(comments, "comment", "week")
    weekly = pd.concat([post_weekly, comment_weekly], ignore_index=True)
    totals = pd.concat([post_totals, comment_totals], ignore_index=True)

    # The prediction-market communities are small and read in full, so they are also counted by calendar month.
    pm = [(items[items["subreddit"].isin(PREDICTION_SUBS)], kind) for items, kind in ((posts, "post"), (comments, "comment"))]
    month_parts = [aggregate(items, kind, "month") for items, kind in pm if len(items)]
    communities = pd.concat(
        [by_topic for by_topic, _ in month_parts] + [total.assign(topic=ALL_ITEMS) for _, total in month_parts], ignore_index=True,
    ) if month_parts else pd.DataFrame(columns=["month", "subreddit", "topic", "kind", "items", "positive", "negative", "tone_sum"])

    top = posts.explode("topics").dropna(subset=["topics"]).rename(columns={"topics": "topic"})
    top = (
        top.sort_values(["week", "topic", "score"], ascending=[True, True, False]).groupby(["week", "topic"]).head(TOP_POSTS)
    )
    top = pd.DataFrame({
        "week": top["week"], "topic": top["topic"], "subreddit": top["subreddit"], "title": top["title_clean"],
        "score": top["score"], "comments": top["num_comments"], "tone": top["tone"].round(3), "post_id": top["id"],
    })

    assert set(weekly["topic"]) <= set(TOPIC_NAMES)
    out.mkdir(parents=True, exist_ok=True)
    for name, table in [("weekly", weekly), ("totals", totals), ("top_posts", top), ("communities", communities)]:
        if "tone_sum" in table:
            table["tone_sum"] = table["tone_sum"].round(3)
        table.sort_values(list(table.columns[:3])).to_csv(out / f"sentiment_{name}.csv", index=False, date_format="%Y-%m-%d")
        print(f"sentiment_{name}.csv: {len(table):,} rows", flush=True)


if __name__ == "__main__":
    main()
