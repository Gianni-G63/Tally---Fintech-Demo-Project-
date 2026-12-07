"""List the files inside the Becker archive without extracting anything.

Usage: python list_archive.py <archive.tar.zst> <listing.tsv> [max_entries]

The archive is read as a stream, so nothing is written to disk except the
listing (one line per file: size in bytes, then the path inside the archive).
"""
import sys
import tarfile

import zstandard


def main():
    archive, listing = sys.argv[1], sys.argv[2]
    max_entries = int(sys.argv[3]) if len(sys.argv) > 3 else None

    count = 0
    total = 0
    with open(archive, "rb") as raw, open(listing, "w", encoding="utf-8") as out:
        stream = zstandard.ZstdDecompressor().stream_reader(raw)
        with tarfile.open(fileobj=stream, mode="r|") as tar:
            for member in tar:
                kind = "f" if member.isfile() else ("d" if member.isdir() else "other")
                out.write(f"{kind}\t{member.size}\t{member.name}\n")
                count += 1
                total += member.size
                if count % 2000 == 0:
                    out.flush()
                    print(f"{count} entries, {total / 1e9:.1f} GB so far", flush=True)
                if max_entries and count >= max_entries:
                    break
    print(f"done: {count} entries, {total / 1e9:.2f} GB uncompressed")


if __name__ == "__main__":
    main()