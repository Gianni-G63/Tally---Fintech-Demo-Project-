"""Pull a Polymarket sample out of the Becker archive in a single pass.

Usage: python extract_polymarket_sample.py <archive.tar.zst> <out_dir> [keep_one_in]

Like extract_kalshi_sample.py, the archive is read as a stream and never fully extracted (the Polymarket trade files
alone are 45 GB). Written to disk: every Polymarket market file, every legacy trade file, every block file (they give each trade its time), and about 1 in keep_one_in
of the trade files (default 40). macOS "._" files are skipped. Files already on disk are left alone.
"""
import os
import sys
import tarfile
import time
import zlib

import zstandard

TRADE_KEEP_ONE_IN = 40
TRADE_CAP = 3 * 1024**3       # bytes of trade files to keep at most
WANTED = ("data/polymarket/markets/", "data/polymarket/legacy_trades/", "data/polymarket/blocks/")


def safe_target(out_dir, name):
    """Map an archive path to a path inside out_dir, refusing anything that escapes it."""
    parts = [p for p in name.replace("\\", "/").split("/") if p not in ("", ".", "..")]
    target = os.path.abspath(os.path.join(out_dir, *parts))
    if not target.startswith(os.path.abspath(out_dir) + os.sep):
        raise ValueError(f"unsafe path in archive: {name}")
    return target


def main():
    archive, out_dir = sys.argv[1], sys.argv[2]
    keep_one_in = int(sys.argv[3]) if len(sys.argv) > 3 else TRADE_KEEP_ONE_IN
    os.makedirs(out_dir, exist_ok=True)
    count = kept_files = kept_trade_bytes = kept_other_bytes = 0
    start = time.time()
    with open(archive, "rb") as raw:
        stream = zstandard.ZstdDecompressor().stream_reader(raw, read_size=4 * 1024**2)
        with tarfile.open(fileobj=stream, mode="r|") as tar:
            for member in tar:
                count += 1
                if count % 5000 == 0:
                    print(f"{count} entries | {raw.tell() / 1e9:.1f} GB read | kept {kept_files} files "
                          f"({(kept_trade_bytes + kept_other_bytes) / 1e9:.2f} GB) | {time.time() - start:.0f}s", flush=True)
                name = member.name
                if not member.isfile() or name.rsplit("/", 1)[-1].startswith("._") or "polymarket" not in name:
                    continue
                is_trade = name.startswith("data/polymarket/trades/")
                if is_trade:
                    if zlib.crc32(name.encode()) % keep_one_in != 0 or kept_trade_bytes + member.size > TRADE_CAP:
                        continue
                    kept_trade_bytes += member.size
                elif name.startswith(WANTED):
                    kept_other_bytes += member.size
                else:
                    continue
                target = safe_target(out_dir, name)
                kept_files += 1
                if os.path.exists(target) and os.path.getsize(target) == member.size:
                    continue
                os.makedirs(os.path.dirname(target), exist_ok=True)
                src = tar.extractfile(member)
                with open(target + ".part", "wb") as dst:
                    while True:
                        chunk = src.read(1024**2)
                        if not chunk:
                            break
                        dst.write(chunk)
                os.replace(target + ".part", target)
    print(f"done: {count} entries, {kept_files} files kept, trades {kept_trade_bytes / 1e9:.2f} GB, "
          f"other {kept_other_bytes / 1e9:.2f} GB, {time.time() - start:.0f}s")


if __name__ == "__main__":
    main()