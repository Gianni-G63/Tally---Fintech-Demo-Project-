"""Pull a Kalshi-only sample out of the Becker archive in a single pass.

Usage: python extract_kalshi_sample.py <archive.tar.zst> <out_dir> <listing.tsv> [keep_one_in]

The archive (36 GB) is bigger than the free disk space, so it is never fully
extracted. It is read as a stream and only these files are written to disk:
  - every Kalshi file that is not a trade file (markets, lookups), up to OTHER_CAP
  - about 1 in keep_one_in Kalshi trade files (default 10; pass 1 for all), up to TRADE_CAP
Polymarket files and macOS "._" metadata files are skipped.
A full listing of the archive is written along the way. Files already on disk
from an earlier run are left alone, so the script can be rerun to add more.
"""
import os
import sys
import tarfile
import time
import zlib

import zstandard

TRADE_KEEP_ONE_IN = 10
TRADE_CAP = 5 * 1024**3   # bytes of trade files to keep at most
OTHER_CAP = 8 * 1024**3   # bytes of market / other Kalshi files to keep at most
ALWAYS_KEEP_FIRST_TRADES = 3


def safe_target(out_dir, name):
    """Map an archive path to a path inside out_dir, refusing anything that escapes it."""
    parts = [p for p in name.replace("\\", "/").split("/") if p not in ("", ".", "..")]
    target = os.path.abspath(os.path.join(out_dir, *parts))
    if not target.startswith(os.path.abspath(out_dir) + os.sep):
        raise ValueError(f"unsafe path in archive: {name}")
    return target


def main():
    archive, out_dir, listing = sys.argv[1], sys.argv[2], sys.argv[3]
    keep_one_in = int(sys.argv[4]) if len(sys.argv) > 4 else TRADE_KEEP_ONE_IN
    os.makedirs(out_dir, exist_ok=True)

    count = 0
    seen_trades = 0
    kept_trade_bytes = 0
    kept_other_bytes = 0
    kept_files = 0
    start = time.time()

    with open(archive, "rb") as raw, open(listing, "w", encoding="utf-8") as out:
        stream = zstandard.ZstdDecompressor().stream_reader(raw, read_size=4 * 1024**2)
        with tarfile.open(fileobj=stream, mode="r|") as tar:
            for member in tar:
                count += 1
                kind = "f" if member.isfile() else ("d" if member.isdir() else "other")
                out.write(f"{kind}\t{member.size}\t{member.name}\n")
                if count % 5000 == 0:
                    out.flush()
                    print(
                        f"{count} entries | {raw.tell() / 1e9:.1f} GB of archive read | "
                        f"kept {kept_files} files ({(kept_trade_bytes + kept_other_bytes) / 1e9:.2f} GB) | "
                        f"{time.time() - start:.0f}s",
                        flush=True,
                    )

                name = member.name
                base = name.rsplit("/", 1)[-1]
                if not member.isfile() or base.startswith("._"):
                    continue
                if not name.startswith("data/kalshi/"):
                    continue

                is_trade = "/trades/" in name
                if is_trade:
                    seen_trades += 1
                    wanted = (
                        seen_trades <= ALWAYS_KEEP_FIRST_TRADES
                        or zlib.crc32(name.encode()) % keep_one_in == 0
                    )
                    if not wanted or kept_trade_bytes + member.size > TRADE_CAP:
                        continue
                    kept_trade_bytes += member.size
                else:
                    if kept_other_bytes + member.size > OTHER_CAP:
                        continue
                    kept_other_bytes += member.size

                target = safe_target(out_dir, name)
                kept_files += 1
                if os.path.exists(target) and os.path.getsize(target) == member.size:
                    continue
                os.makedirs(os.path.dirname(target), exist_ok=True)
                src = tar.extractfile(member)
                # Write to a temporary name first so a half-written file is never read.
                with open(target + ".part", "wb") as dst:
                    while True:
                        chunk = src.read(1024**2)
                        if not chunk:
                            break
                        dst.write(chunk)
                os.replace(target + ".part", target)

    print(
        f"done: {count} entries listed, {seen_trades} Kalshi trade files seen, "
        f"{kept_files} files kept, trades {kept_trade_bytes / 1e9:.2f} GB, "
        f"other {kept_other_bytes / 1e9:.2f} GB, {time.time() - start:.0f}s"
    )


if __name__ == "__main__":
    main()