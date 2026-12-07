"""Scores a random sample of the Reddit items with a language model and writes the tone tables the app uses.

Usage:  python build_model_tone.py <raw reddit folder> <scratch folder> <output data folder>

The word-list tone (build_sentiment.py) is cheap but only matched a hand reading about half the time. A language model trained
on social-media text (cardiffnlp/twitter-roberta-base-sentiment-latest) matched it three times in four, but is slow on a laptop
(about 17 items a second), so it scores a random sample: SAMPLE_SHARE of every large community's items and a bigger share of the
small prediction-market communities. Every item is as likely to be drawn as any other in its community, so the sampled shares
stand for the whole.

Stage 1 picks the sample (topics as in build_sentiment.py) and saves it in the scratch folder. Stage 2 scores it in chunks, saved
as it goes, so the script can be stopped and started again. Stage 3 writes into the data folder:
  sentiment_model_weekly.csv       week, subreddit, topic, kind: items (scored), positive, negative
  sentiment_model_totals.csv       the same for every scored item whatever its topic
  sentiment_model_communities.csv  by month, for the prediction-market communities ("All items" is every scored item)
"""
import sys
from pathlib import Path

import pandas as pd

sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parent.parent)]
from build_sentiment import ALL_ITEMS, load_posts, read_kind, tone_and_topics     # noqa: E402
from reddit_topics import PREDICTION_SUBS                                          # noqa: E402

MODEL = "cardiffnlp/twitter-roberta-base-sentiment-latest"
SAMPLE_SHARE = {"large": 0.05, "prediction": 0.20}
SEED = 2026
MAX_TOKENS = 128
BATCH = 32
CHUNK = 4000                 # items scored between saves
TEXT_CHARS = 600


def select(raw: Path, scratch: Path) -> pd.DataFrame:
    target = scratch / "selected.parquet"
    if target.exists():
        return pd.read_parquet(target)
    posts = tone_and_topics(load_posts(raw).drop(columns=["text"], errors="ignore"), "words")
    inherited = dict(zip(posts["id"], posts["topics"]))
    comments = read_kind(raw, "comments")
    comments = tone_and_topics(comments[~comments["bot"].fillna(False).astype(bool)], "body", inherited)
    parts = []
    for items, kind in ((posts, "post"), (comments, "comment")):
        for sub, rows in items.groupby("subreddit"):
            share = SAMPLE_SHARE["prediction" if sub in PREDICTION_SUBS else "large"]
            parts.append(rows.sample(frac=share, random_state=SEED).assign(kind=kind))
    chosen = pd.concat(parts, ignore_index=True)
    chosen["topics"] = chosen["topics"].map(sorted)
    chosen["text"] = chosen["text"].str[:TEXT_CHARS]
    chosen = chosen[["id", "kind", "subreddit", "week", "month", "topics", "text"]].reset_index(drop=True)
    scratch.mkdir(parents=True, exist_ok=True)
    chosen.to_parquet(target)
    return chosen


def score(chosen: pd.DataFrame, scratch: Path) -> pd.DataFrame:
    import torch
    from transformers import AutoModelForSequenceClassification, AutoTokenizer

    torch.set_num_threads(12)
    tokenizer = AutoTokenizer.from_pretrained(MODEL)
    model = AutoModelForSequenceClassification.from_pretrained(MODEL).eval()
    labels = {index: name.lower() for index, name in model.config.id2label.items()}
    order = chosen["text"].str.len().sort_values(kind="stable").index          # similar lengths batch together
    for start in range(0, len(order), CHUNK):
        part = scratch / f"scores_{start // CHUNK:04d}.parquet"
        if part.exists():
            continue
        rows = chosen.loc[order[start:start + CHUNK], ["id", "kind", "text"]]
        found = []
        with torch.inference_mode():
            for i in range(0, len(rows), BATCH):
                batch = tokenizer(list(rows["text"].iloc[i:i + BATCH]), truncation=True, max_length=MAX_TOKENS, padding=True, return_tensors="pt")
                found += model(**batch).logits.argmax(1).tolist()
        pd.DataFrame({"id": rows["id"].to_numpy(), "kind": rows["kind"].to_numpy(), "label": [labels[i] for i in found]}).to_parquet(part)
        print(f"scored {min(start + CHUNK, len(order)):,} of {len(order):,}", flush=True)
    done = pd.concat([pd.read_parquet(file) for file in sorted(scratch.glob("scores_*.parquet"))], ignore_index=True)
    return chosen.merge(done, on=["id", "kind"], validate="1:1")


def aggregate(items: pd.DataFrame, period: str) -> tuple[pd.DataFrame, pd.DataFrame]:
    items = items.assign(positive=(items["label"] == "positive").astype(int), negative=(items["label"] == "negative").astype(int))
    counts = dict(items=("label", "size"), positive=("positive", "sum"), negative=("negative", "sum"))
    totals = items.groupby([period, "subreddit", "kind"]).agg(**counts).reset_index()
    exploded = items.explode("topics").dropna(subset=["topics"]).rename(columns={"topics": "topic"})
    return exploded.groupby([period, "subreddit", "topic", "kind"]).agg(**counts).reset_index(), totals


def main() -> None:
    raw, scratch, out = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
    scratch.mkdir(parents=True, exist_ok=True)
    chosen = select(raw, scratch)
    print(f"{len(chosen):,} items chosen", flush=True)
    scored = score(chosen, scratch)
    by_topic, totals = aggregate(scored, "week")
    month_topic, month_totals = aggregate(scored[scored["subreddit"].isin(PREDICTION_SUBS)], "month")
    communities = pd.concat([month_topic, month_totals.assign(topic=ALL_ITEMS)], ignore_index=True)
    for name, table in [("weekly", by_topic), ("totals", totals), ("communities", communities)]:
        table.sort_values(list(table.columns[:3])).to_csv(out / f"sentiment_model_{name}.csv", index=False, date_format="%Y-%m-%d")
        print(f"sentiment_model_{name}.csv: {len(table):,} rows", flush=True)


if __name__ == "__main__":
    main()
