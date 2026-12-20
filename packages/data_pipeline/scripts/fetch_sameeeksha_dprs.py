"""Downloads the BEE-SME Detailed Project Reports (DPRs) listed in
../data/sameeeksha_dpr_links.json (scraped from sameeeksha.org's DPR page) into one
folder per cluster. Stdlib-only so it runs with plain `python3`, no uv env needed —
this is a one-off fetch against an external site, not part of the test suite.

Usage:
    python3 fetch_sameeeksha_dprs.py --dest /Volumes/SamsungSSD/ElSem5/BEEData/dprs

Safe to re-run: files already downloaded (non-empty, on disk) are skipped.
"""

import argparse
import csv
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

LINKS_FILE = Path(__file__).resolve().parents[1] / "data" / "sameeeksha_dpr_links.json"
USER_AGENT = "Mozilla/5.0 (compatible; el-sem5-energy-audits-data-fetch/1.0)"


def slugify(name: str) -> str:
    slug = re.sub(r"[^\w\-]+", "_", name.strip())
    return re.sub(r"_+", "_", slug).strip("_")


def download_one(url: str, dest_path: Path, retries: int = 3, timeout: float = 30.0) -> tuple[bool, str]:
    if dest_path.exists() and dest_path.stat().st_size > 0:
        return True, "already present"

    dest_path.parent.mkdir(parents=True, exist_ok=True)
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})

    last_error = ""
    for attempt in range(1, retries + 1):
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                data = response.read()
            tmp_path = dest_path.with_suffix(dest_path.suffix + ".part")
            tmp_path.write_bytes(data)
            tmp_path.rename(dest_path)
            return True, f"downloaded ({len(data)} bytes)"
        except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError) as exc:
            last_error = str(exc)
            if attempt < retries:
                time.sleep(1.5 * attempt)
    return False, last_error


def main() -> None:
    import json

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dest", required=True, type=Path, help="destination folder for DPR PDFs")
    parser.add_argument(
        "--links", type=Path, default=LINKS_FILE, help="path to the scraped link manifest JSON"
    )
    parser.add_argument("--delay", type=float, default=0.4, help="seconds to wait between requests")
    args = parser.parse_args()

    records = json.loads(args.links.read_text())
    args.dest.mkdir(parents=True, exist_ok=True)
    manifest_path = args.dest / "_download_manifest.csv"

    results = []
    for i, record in enumerate(records, start=1):
        cluster_slug = slugify(record["cluster"])
        filename = record["href"].rsplit("/", 1)[-1]
        dest_path = args.dest / cluster_slug / filename

        ok, status = download_one(record["href"], dest_path)
        results.append(
            {
                "cluster": record["cluster"],
                "title": record["text"],
                "url": record["href"],
                "local_path": str(dest_path),
                "ok": ok,
                "status": status,
            }
        )
        outcome = "OK " if ok else "FAIL"
        print(f"[{i}/{len(records)}] {outcome} {record['cluster']} :: {record['text']} :: {status}")
        sys.stdout.flush()
        if status != "already present":
            time.sleep(args.delay)

    with manifest_path.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=["cluster", "title", "url", "local_path", "ok", "status"])
        writer.writeheader()
        writer.writerows(results)

    failures = [r for r in results if not r["ok"]]
    print(f"\n{len(results) - len(failures)}/{len(results)} succeeded. Manifest: {manifest_path}")
    if failures:
        print(f"{len(failures)} failed:")
        for f in failures:
            print(f"  - {f['cluster']} :: {f['title']} :: {f['url']} :: {f['status']}")


if __name__ == "__main__":
    main()
