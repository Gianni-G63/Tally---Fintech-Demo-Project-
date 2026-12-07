"""Downloads public Reddit posts and comments from the Arctic Shift archive into raw files outside OneDrive.

Usage:  python fetch_reddit.py <output folder> [posts|comments|both] [sub ...]

What is fetched (see WINDOWS and SUBS below):
  - posts: every post (title and text) in the chosen months, by paging through time 100 at a time;
  - comments: for busy subs, a sample of up to 100 comments from three spread-out slots every day;
    for the small prediction-market subs, every comment.
No usernames or other account details are asked for, so none are saved. One file per sub and month
(`<kind>/<sub>/<YYYY-MM>.parquet`); a month that already has its file is skipped, so the script can be
stopped and started again.
"""
import hashlib
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pandas as pd
import requests

API = "https://arctic-shift.photon-reddit.com/api/"
# Each window is (first day, day after the last day). The big subs get the two windows; the small
# prediction-market subs get everything from Aug 2025 to the end of Nov 2026.
ELECTION = (date(2024, 7, 1), date(2025, 1, 1))
NFL_SEASON = (date(2025, 8, 1), date(2026, 3, 1))
RECENT = (date(2025, 8, 1), date(2026, 12, 1))
SUBS = {
    "politics": [ELECTION, NFL_SEASON], "Conservative": [ELECTION, NFL_SEASON],
    "nfl": [ELECTION, NFL_SEASON], "sportsbook": [ELECTION, NFL_SEASON], "sportsbetting": [ELECTION, NFL_SEASON],
    "wallstreetbets": [ELECTION, NFL_SEASON], "nba": [ELECTION, NFL_SEASON], "CFB": [ELECTION, NFL_SEASON],
    "baseball": [ELECTION, NFL_SEASON], "Economics": [ELECTION, NFL_SEASON], "Bitcoin": [ELECTION, NFL_SEASON],
    "Kalshi": [RECENT], "polymarket": [RECENT], "PredictionMarkets": [RECENT],
}
SMALL = {"Kalshi", "polymarket", "PredictionMarkets"}        # every comment is fetched, not a sample
POST_FIELDS = "id,created_utc,subreddit,score,num_comments,title,selftext,distinguished,author"
# `distinguished` and `author` are used only to flag moderator and bot items, which the scoring leaves out. The author
# name itself is never written to a file (see `flag_bots`).
COMMENT_FIELDS = "id,created_utc,subreddit,score,body,link_id,distinguished,author"
BOT_NAME = re.compile(r"bot$|moderator", re.I)
SLOT_HOURS = (0, 8, 16)         # each day's three comment slots start somewhere inside these 8-hour blocks
WORKERS = 10


def get(kind: str, **params) -> list[dict]:
    """One search call, retried with a pause when the archive is busy or times out."""
    for attempt in range(12):
        try:
            response = requests.get(API + f"{kind}/search", params=params, timeout=120)
            if response.status_code == 200 and response.json().get("data") is not None:
                return response.json()["data"]
            if response.status_code == 400:           # a bad request will not get better
                raise RuntimeError(f"bad request {kind} {params}: {response.text}")
            wait = 5 * (attempt + 1)
        except requests.RequestException:
            wait = 5 * (attempt + 1)
        time.sleep(min(wait, 60))
    raise RuntimeError(f"gave up on {kind} {params}")


def flag_bots(rows: list[dict]) -> list[dict]:
    """Replaces each author name with a yes/no flag for bots and moderators, so no username reaches a file."""
    for row in rows:
        row["bot"] = bool(BOT_NAME.search(row.pop("author", None) or "")) or row.get("distinguished") in ("moderator", "admin")
    return rows


def epoch(day: date) -> int:
    return int(datetime(day.year, day.month, day.day, tzinfo=timezone.utc).timestamp())


def page_through(kind: str, sub: str, start: int, end: int, fields: str) -> list[dict]:
    """Every item between two times, oldest first. The next page starts one second early and drops repeats."""
    rows, seen, cursor = [], set(), start
    while cursor < end:
        page = get(kind, subreddit=sub, after=cursor, before=end, limit=100, sort="asc", fields=fields)
        new = [row for row in page if row["id"] not in seen]
        rows += new
        seen.update(row["id"] for row in new)
        if len(page) < 100:
            break
        newest = page[-1]["created_utc"]
        cursor = newest - 1 if new else newest + 1       # a full page of repeats means 100+ items in one second
    return rows


def slot_start(sub: str, day: date, slot: int) -> int:
    """A reproducible 'random' start for a comment slot, so a re-run asks for the same slots."""
    digest = hashlib.sha256(f"{sub}|{day}|{slot}".encode()).digest()
    return epoch(day) + SLOT_HOURS[slot] * 3600 + int.from_bytes(digest[:4], "big") % (8 * 3600 - 3 * 3600)


def sample_comments(sub: str, day: date) -> list[dict]:
    rows = {}
    for slot in range(len(SLOT_HOURS)):
        start = slot_start(sub, day, slot)
        # Up to 100 comments from a three-hour slot (the first 100 after its start on a busy sub).
        for row in get("comments", subreddit=sub, after=start, before=start + 3 * 3600, limit=100, sort="asc", fields=COMMENT_FIELDS):
            rows[row["id"]] = row
    return list(rows.values())


def months(first: date, after_last: date) -> list[tuple[date, date]]:
    out, month = [], first.replace(day=1)
    while month < after_last:
        following = (month + timedelta(days=32)).replace(day=1)
        out.append((max(month, first), min(following, after_last)))
        month = following
    return out


def fetch_month(job: tuple[str, str, date, date, Path]) -> str:
    kind, sub, first, after_last, folder = job
    target = folder / kind / sub / f"{first:%Y-%m}.parquet"
    if target.exists():
        return f"skip {kind} {sub} {first:%Y-%m}"
    started = time.time()
    if kind == "posts":
        rows = page_through("posts", sub, epoch(first), epoch(after_last), POST_FIELDS)
    elif sub in SMALL:
        rows = page_through("comments", sub, epoch(first), epoch(after_last), COMMENT_FIELDS)
    else:
        rows = [row for day in range((after_last - first).days) for row in sample_comments(sub, first + timedelta(days=day))]
    target.parent.mkdir(parents=True, exist_ok=True)
    frame = pd.DataFrame(flag_bots(rows))
    frame.to_parquet(target.with_suffix(".tmp"))
    target.with_suffix(".tmp").replace(target)
    return f"done {kind} {sub} {first:%Y-%m}: {len(frame):,} rows in {time.time() - started:.0f}s"


def main() -> None:
    folder = Path(sys.argv[1])
    kinds = {"posts": ["posts"], "comments": ["comments"], "both": ["posts", "comments"]}[sys.argv[2] if len(sys.argv) > 2 else "both"]
    chosen = sys.argv[3:] or list(SUBS)
    jobs = [
        (kind, sub, first, after_last, folder)
        for kind in kinds for sub in chosen for window in SUBS[sub] for first, after_last in months(*window)
    ]
    print(f"{len(jobs)} month-jobs", flush=True)
    with ThreadPoolExecutor(WORKERS) as pool:
        for future in as_completed([pool.submit(fetch_month, job) for job in jobs]):
            print(future.result(), flush=True)


if __name__ == "__main__":
    main()


