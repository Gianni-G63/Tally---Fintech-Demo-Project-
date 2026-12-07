"""Builds the two tables of top posts per community that the Reddit Sentiment reports read.

Usage:  python build_community_posts.py <raw reddit folder> <output data folder>

Writes into the data folder:
  sentiment_community_posts.csv          the five highest-scored posts of each week and community, whatever their topic
  sentiment_community_posts_monthly.csv  the five highest-scored posts of each calendar month, prediction-market communities only

Posts are found, cleaned and given topics exactly as in build_sentiment.py, which this reuses. Titles only; no usernames.
"""
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from build_sentiment import load_posts, tone_and_topics    # noqa: E402
from reddit_topics import PREDICTION_SUBS    # noqa: E402

PER_GROUP = 5


def top_posts(posts: pd.DataFrame, period: str) -> pd.DataFrame:
    top = posts.sort_values([period, "subreddit", "score"], ascending=[True, True, False]).groupby([period, "subreddit"]).head(PER_GROUP)
    return pd.DataFrame({
        period: top[period], "subreddit": top["subreddit"], "title": top["title_clean"], "score": top["score"],
        "comments": top["num_comments"], "tone": top["tone"].round(3), "topics": top["topics"].map(lambda t: "; ".join(sorted(t))),
        "post_id": top["id"],
    })


def main() -> None:
    raw, out = Path(sys.argv[1]), Path(sys.argv[2])
    posts = tone_and_topics(load_posts(raw).drop(columns=["text"], errors="ignore"), "words")
    print(f"{len(posts):,} posts scored", flush=True)
    for name, period, frame in (
        ("community_posts", "week", posts), ("community_posts_monthly", "month", posts[posts["subreddit"].isin(PREDICTION_SUBS)]),
    ):
        table = top_posts(frame, period)
        table.to_csv(out / f"sentiment_{name}.csv", index=False, date_format="%Y-%m-%d")
        print(f"sentiment_{name}.csv: {len(table):,} rows", flush=True)


if __name__ == "__main__":
    main()
