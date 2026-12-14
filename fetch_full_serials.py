#!/usr/bin/env python3
"""
Download the full FAA Remote ID serial list for offline lookups.

The FAA serialNumbers API returns at most 25 serials per DOC, so a database
built from it holds only the first 25 serials of each declaration. This
script downloads remote-id.sqlite from the faa-remote-id-serials project,
which is rebuilt daily from the FAA DOC listing with every serial and range
on every DOC (about 9 million serials; 91 MB download, 565 MB on disk).

lookup_serial() checks it automatically after a local miss when it sits next
to drone_serial_lookup.py, before any API call, so lookups keep working with
no network in the field.

Usage:
    python3 fetch_full_serials.py                  # writes ./remote-id.sqlite
    python3 fetch_full_serials.py --dest /path/remote-id.sqlite

Source: https://github.com/Mattbusel/faa-remote-id-serials
(compilation CC BY 4.0; the FAA source data is public domain)
"""

import argparse
import gzip
import hashlib
import json
import os
import shutil
import sqlite3
import sys
import tempfile
import urllib.request
from pathlib import Path

BASE_URL = "https://github.com/Mattbusel/faa-remote-id-serials/releases/latest/download/"
FILE_NAME = "remote-id.sqlite.gz"
DEFAULT_DEST = Path(__file__).parent / "remote-id.sqlite"
USER_AGENT = "faa-rid-lookup (+https://github.com/jlrjr/faa-rid-lookup)"


def _open(url: str):
    return urllib.request.urlopen(
        urllib.request.Request(url, headers={"User-Agent": USER_AGENT}), timeout=120
    )


def fetch(dest: Path) -> dict:
    """Download, verify against the manifest's sha256, and install atomically."""
    with _open(BASE_URL + "manifest.json") as resp:
        manifest = json.load(resp)
    expected = manifest["files"][FILE_NAME]["sha256"]

    dest = dest.resolve()
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
        gz_path = Path(tmp) / FILE_NAME
        digest = hashlib.sha256()
        with _open(BASE_URL + FILE_NAME) as resp, open(gz_path, "wb") as out:
            while True:
                chunk = resp.read(1 << 20)
                if not chunk:
                    break
                digest.update(chunk)
                out.write(chunk)
        if digest.hexdigest() != expected:
            raise RuntimeError(
                f"sha256 mismatch for {FILE_NAME}: got {digest.hexdigest()}, "
                f"manifest says {expected}"
            )

        db_path = Path(tmp) / "remote-id.sqlite"
        with gzip.open(gz_path, "rb") as src, open(db_path, "wb") as out:
            shutil.copyfileobj(src, out, 1 << 20)

        conn = sqlite3.connect(db_path)
        try:
            counts = {
                "docs": conn.execute("SELECT COUNT(*) FROM docs").fetchone()[0],
                "serials": conn.execute("SELECT COUNT(*) FROM serials").fetchone()[0],
                "serial_ranges": conn.execute("SELECT COUNT(*) FROM serial_ranges").fetchone()[0],
            }
        finally:
            conn.close()
        os.replace(db_path, dest)

    counts["generated_utc"] = manifest.get("generated_utc")
    return counts


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--dest", default=str(DEFAULT_DEST),
                        help=f"where to write the database (default: {DEFAULT_DEST})")
    args = parser.parse_args()
    try:
        counts = fetch(Path(args.dest))
    except Exception as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1
    print(f"Wrote {args.dest}: {counts['docs']} DOCs, {counts['serials']:,} serials, "
          f"{counts['serial_ranges']} ranges (built {counts['generated_utc']})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
