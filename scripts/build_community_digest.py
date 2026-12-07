"""Builds the digest the written Reddit reports are drawn from: what each community's most-read posts and most-liked comments said.

Usage:  python build_community_digest.py <raw reddit folder> <output data folder>

Writes into the data folder:
  sentiment_digest_posts.csv     the highest-scored posts of each week and community (and of each month for the
                                 prediction-market communities, period = "month"): title, topics, score, comments, tone, post id
  sentiment_digest_comments.csv  the highest-scored comments of each week and community (and month), as a short quote, with the
                                 title of the post it answers, its topics, tone, comment id and post id

Items are found, cleaned and given topics exactly as in build_sentiment.py, which this reuses. Comments are the sample
fetch_reddit.py kept (up to 300 a day per community). Usernames are never read into these tables.
"""
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from build_sentiment import load_posts, read_kind, tone_and_topics    # noqa: E402
from reddit_topics import PREDICTION_SUBS    # noqa: E402

POSTS_PER_GROUP = 12
COMMENTS_PER_GROUP = 8
QUOTE_CHARS = 280
MIN_QUOTE_CHARS = 40
PARENT_CHARS = 110


def short(text: str, limit: int) -> str:
    text = " ".join(str(text).split())
    if len(text) <= limit:
        return text
    cut = text[:limit].rsplit(" ", 1)[0].rstrip(",;:- ")
    return cut + "…"


def top_of(frame: pd.DataFrame, period: str, count: int) -> pd.DataFrame:
    return frame.sort_values([period, "subreddit", "score"], ascending=[True, True, False]).groupby([period, "subreddit"]).head(count)


def main() -> None:
    raw, out = Path(sys.argv[1]), Path(sys.argv[2])
    posts = tone_and_topics(load_posts(raw).drop(columns=["text"], errors="ignore"), "words")
    print(f"{len(posts):,} posts scored", flush=True)
    titles = dict(zip(posts["id"], posts["title_clean"]))
    inherited = dict(zip(posts["id"], posts["topics"]))

    comments = read_kind(raw, "comments")
    comments = comments[~comments["bot"].fillna(False).astype(bool) & comments["distinguished"].isna()].copy()
    comments["week"] = pd.to_datetime(comments["created_utc"], unit="s").dt.to_period("W-SUN").dt.start_time
    comments["month"] = pd.to_datetime(comments["created_utc"], unit="s").dt.to_period("M").dt.start_time
    # Only the best-liked of each week and community are cleaned and scored, to keep the build quick.
    candidates = {
        "week": top_of(comments, "week", COMMENTS_PER_GROUP * 6),
        "month": top_of(comments[comments["subreddit"].isin(PREDICTION_SUBS)], "month", COMMENTS_PER_GROUP * 6),
    }

    post_parts, comment_parts = [], []
    for period, frame in (("week", posts), ("month", posts[posts["subreddit"].isin(PREDICTION_SUBS)])):
        top = top_of(frame, period, POSTS_PER_GROUP)
        post_parts.append(pd.DataFrame({
            "period": period, "start": top[period], "subreddit": top["subreddit"], "title": top["title_clean"], "score": top["score"],
            "comments": top["num_comments"], "tone": top["tone"].round(3), "topics": top["topics"].map(lambda t: "; ".join(sorted(t))),
            "post_id": top["id"],
        }))
        scored = tone_and_topics(candidates[period], "body", inherited)
        scored = scored[scored["text"].str.len() >= MIN_QUOTE_CHARS]
        top = top_of(scored, period, COMMENTS_PER_GROUP)
        post_ids = top["link_id"].fillna("").astype(str).str[3:]
        comment_parts.append(pd.DataFrame({
            "period": period, "start": top[period], "subreddit": top["subreddit"], "quote": top["text"].map(lambda t: short(t, QUOTE_CHARS)),
            "score": top["score"], "tone": top["tone"].round(3), "topics": top["topics"].map(lambda t: "; ".join(sorted(t))),
            "parent_title": post_ids.map(lambda p: short(titles.get(p, ""), PARENT_CHARS)), "post_id": post_ids, "comment_id": top["id"],
        }))
    for name, parts in (("posts", post_parts), ("comments", comment_parts)):
        table = pd.concat(parts, ignore_index=True).sort_values(["period", "start", "subreddit", "score"], ascending=[True, True, True, False])
        table.to_csv(out / f"sentiment_digest_{name}.csv", index=False, date_format="%Y-%m-%d")
        print(f"sentiment_digest_{name}.csv: {len(table):,} rows", flush=True)


if __name__ == "__main__":
    main()
