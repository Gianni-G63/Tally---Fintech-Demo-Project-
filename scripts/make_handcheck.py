"""Draws the random items for the hand check of the Reddit tone, and later joins the hand labels to Tally's labels.

Usage:
  python make_handcheck.py sample <raw reddit folder> <scratch folder>        writes items.csv WITHOUT Tally's labels, for reading blind
  python make_handcheck.py finish <scratch folder> <data folder>              scores labelled.csv (id, kind, subreddit, text, by_hand) with the model and the word list

The draw: 25 posts and 25 comments, picked at random (fixed seed) from every scored item. For the hand labels, read each
text and write positive, negative or neutral in labels.csv without looking at Tally's score. `finish` writes
data/sentiment_handcheck.csv. Usernames ("u/name") are blanked in the text kept for the app.
"""
import re
import sys
from pathlib import Path

import pandas as pd

sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parent.parent)]
from build_sentiment import load_posts, read_kind               # noqa: E402
from reddit_topics import label_of, score_frame                 # noqa: E402

SEED = 7
PER_KIND = 25
TEXT_CHARS = 400


def scored(frame: pd.DataFrame, column: str, kind: str) -> pd.DataFrame:
    frame = score_frame(frame, column)
    return frame[["id", "subreddit", "text", "tone"]].assign(kind=kind)


def sample(raw: Path, scratch: Path) -> None:
    posts = load_posts(raw)
    comments = read_kind(raw, "comments")
    comments = comments[~comments["bot"].fillna(False).astype(bool)]
    parts = [scored(posts.drop(columns=["text"], errors="ignore"), "words", "post"), scored(comments, "body", "comment")]
    drawn = pd.concat([part.sample(PER_KIND, random_state=SEED) for part in parts], ignore_index=True)
    drawn["text"] = drawn["text"].str.replace(r"\bu/\w+", "u/[user]", regex=True).str[:TEXT_CHARS]
    scratch.mkdir(parents=True, exist_ok=True)
    drawn.to_csv(scratch / "items_with_scores.csv", index=False)
    drawn[["id", "kind", "subreddit", "text"]].to_csv(scratch / "items.csv", index=False)
    print(f"{len(drawn)} items written to {scratch}")


def finish(scratch: Path, data: Path) -> None:
    """Scores the hand-labelled items (labelled.csv: id, kind, subreddit, text, by_hand) with both scorers and writes the check."""
    import torch
    from transformers import AutoModelForSequenceClassification, AutoTokenizer
    from build_model_tone import MAX_TOKENS, MODEL
    from reddit_topics import tone_of

    table = pd.read_csv(scratch / "labelled.csv")
    assert table["by_hand"].isin(["positive", "negative", "neutral"]).all()
    tokenizer = AutoTokenizer.from_pretrained(MODEL)
    model = AutoModelForSequenceClassification.from_pretrained(MODEL).eval()
    found = []
    with torch.inference_mode():
        for i in range(0, len(table), 16):
            batch = tokenizer(list(table["text"].iloc[i:i + 16]), truncation=True, max_length=MAX_TOKENS, padding=True, return_tensors="pt")
            found += model(**batch).logits.argmax(1).tolist()
    table["tally"] = [model.config.id2label[i].lower() for i in found]                  # the language model, used in the app
    table["vader"] = [label_of(tone_of(text, sub)) for text, sub in zip(table["text"], table["subreddit"])]
    table["text"] = table["text"].str[:200]
    table[["kind", "subreddit", "text", "tally", "vader", "by_hand"]].to_csv(data / "sentiment_handcheck.csv", index=False)
    for scorer in ("tally", "vader"):
        clear = table[table["by_hand"] != "neutral"]
        wrong = ((clear[scorer] != "neutral") & (clear[scorer] != clear["by_hand"])).sum()
        print(f"{scorer}: agrees {100 * (table[scorer] == table['by_hand']).mean():.0f}% of {len(table)}, opposite sign on {wrong} of {len(clear)}")

if __name__ == "__main__":
    {"sample": sample, "finish": finish}[sys.argv[1]](Path(sys.argv[2]), Path(sys.argv[3]))
