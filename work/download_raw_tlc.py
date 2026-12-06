"""Download the 24 pinned official monthly Parquets with resumable partial files."""

import argparse
import hashlib
import json
import re
import shutil
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import pyarrow.parquet as pq
import requests


HOST = "https://d37ci6vzurychx.cloudfront.net"
WORK = Path("work")
ROOT = Path("outputs/NYC_TLC_2024_2025_raw")


def validate(path, item):
    if path.stat().st_size != item["bytes"]:
        raise ValueError("Byte count differs from the official file header")
    meta = pq.ParquetFile(path)
    if meta.metadata.num_rows != item["rows"] or meta.schema.names != item["fields"]:
        raise ValueError("Parquet schema or row count differs from the source")


def download_one(item):
    month = item["month"]
    name = f"fhvhv_tripdata_{month}.parquet"
    url = f"{HOST}/trip-data/{name}"
    path = ROOT / "trips" / month[:4] / name
    partial = WORK / f"raw_{name}.part"
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists() and (WORK / name).exists():
        validate(WORK / name, item)
        shutil.copyfile(WORK / name, path)
    if not path.exists():
        last_error = None
        with requests.Session() as session:
            for attempt in range(10):
                try:
                    offset = partial.stat().st_size if partial.exists() else 0
                    if offset > item["bytes"]:
                        raise ValueError("Local partial file is longer than source")
                    if offset < item["bytes"]:
                        headers = {"Accept-Encoding": "identity"}
                        if offset:
                            headers["Range"] = f"bytes={offset}-"
                        with session.get(url, headers=headers, stream=True,
                                         timeout=(12, 23)) as response:
                            response.raise_for_status()
                            if offset:
                                expected = rf"bytes {offset}-\d+/{item['bytes']}"
                                if (response.status_code != 206
                                        or not re.fullmatch(expected, response.headers.get(
                                            "Content-Range", ""))):
                                    raise ValueError("Server did not honor the resume range")
                            elif response.status_code != 200:
                                raise ValueError(f"Unexpected status {response.status_code}")
                            with partial.open("ab") as target:
                                for chunk in response.iter_content(512 * 1024):
                                    target.write(chunk)
                    validate(partial, item)
                    partial.replace(path)
                    break
                except (requests.RequestException, OSError, ValueError) as error:
                    last_error = str(error)
                    time.sleep(min(2 + attempt, 10))
            else:
                raise RuntimeError(f"{month}: {last_error}")
    validate(path, item)
    with path.open("rb") as source:
        digest = hashlib.file_digest(source, "sha256").hexdigest()
    return {**item, "url": url, "path": path.relative_to(ROOT.parent).as_posix(),
            "sha256": digest}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=12)
    args = parser.parse_args()
    items = json.loads((WORK / "tlc_long_availability.json").read_text())["files"]
    if len(items) != 24 or any("rows" not in item for item in items):
        raise ValueError("The source inventory must include 24 verified monthly files")
    target = WORK / "raw_tlc_verified.json"
    results = {}
    failed = []
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        pending = {pool.submit(download_one, item): item["month"] for item in items}
        for task in as_completed(pending):
            month = pending[task]
            try:
                results[month] = task.result()
            except Exception as error:
                failed.append(month)
                print(f"Download error: {month} {error}", flush=True)
            else:
                print(f"Verified {month}, {len(results)}/{len(items)}", flush=True)
                target.write_text(json.dumps(results, indent=2), encoding="utf-8")
    if failed:
        raise RuntimeError(f"Files needing retry: {', '.join(sorted(failed))}")


if __name__ == "__main__":
    main()
