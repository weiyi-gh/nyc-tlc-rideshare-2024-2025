"""Download the same official TLC files using bounded and verified Range requests."""

import json
import threading
import time
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait

import requests

from download_raw_tlc import HOST, ROOT, WORK, download_one


BLOCK = 16 * 1024 * 1024
WORKERS = 18
NETWORK = threading.local()


def fetch(item, offset, end):
    if not hasattr(NETWORK, "session"):
        NETWORK.session = requests.Session()
    url = f"{HOST}/trip-data/fhvhv_tripdata_{item['month']}.parquet"
    expected = f"bytes {offset}-{end}/{item['bytes']}"
    for attempt in range(6):
        try:
            with NETWORK.session.get(
                url, headers={"Range": f"bytes={offset}-{end}", "Accept-Encoding": "identity"},
                timeout=(10, 28), stream=True,
            ) as response:
                response.raise_for_status()
                actual = response.headers.get("Content-Range", "")
                if response.status_code != 206 or actual != expected:
                    raise ValueError(f"invalid Content-Range {actual!r} expected {expected!r}")
                payload = response.content
                if len(payload) != end - offset + 1:
                    raise ValueError("byte-range payload has unexpected length")
                return payload
        except (requests.RequestException, ValueError) as error:
            last_error = error
            time.sleep(min(1 + attempt * 2, 9))
    raise RuntimeError(f"{item['month']} bytes {offset}–{end}: {last_error}")


def save_json(path, data):
    temp = path.with_suffix(".json.tmp")
    temp.write_text(json.dumps(data, indent=2), encoding="utf-8")
    temp.replace(path)


def main():
    items = json.loads((WORK / "tlc_long_availability.json").read_text())["files"]
    results = {}
    progress = {}
    work_queue = []
    for item in items:
        month = item["month"]
        path = ROOT / "trips" / month[:4] / f"fhvhv_tripdata_{month}.parquet"
        if path.exists() or (WORK / path.name).exists():
            results[month] = download_one(item)
            continue
        data = WORK / f"raw_{month}_{BLOCK}.ranged"
        index_file = data.with_suffix(".json")
        if data.exists() and index_file.exists():
            received = set(json.loads(index_file.read_text()))
        else:
            with data.open("wb") as f:
                f.truncate(item["bytes"])
            received = set()
        if data.stat().st_size != item["bytes"]:
            raise ValueError(f"Preallocated size differs from source: {data}")
        starts = list(range(0, item["bytes"], BLOCK))
        progress[month] = (path, data, index_file, received, len(starts))
        work_queue.extend((item, x, min(x + BLOCK, item["bytes"]) - 1)
                          for x in starts if x not in received)
    target = WORK / "raw_tlc_verified.json"
    save_json(target, results)
    print(f"{len(results)}/24 monthly files verified before ranged download", flush=True)
    print(f"{len(work_queue)} ranges remaining at {(sum(end-start+1 for _,start,end in work_queue))/1e9:.2f} GB", flush=True)

    errors = []
    transferred = 0
    completed = 0
    started = time.monotonic()
    with ThreadPoolExecutor(max_workers=WORKERS) as pool:
        source = iter(work_queue)
        running = {}

        def enqueue():
            task = next(source, None)
            if task:
                running[pool.submit(fetch, *task)] = task

        for _ in range(WORKERS):
            enqueue()
        while running:
            ready, _ = wait(running, return_when=FIRST_COMPLETED)
            for future in ready:
                item, start, end = running.pop(future)
                month = item["month"]
                try:
                    payload = future.result()
                except Exception as error:
                    print(str(error), flush=True)
                    errors.append((month, start))
                    enqueue()
                    continue
                path, data, index_file, received, required = progress[month]
                with data.open("r+b") as stream:
                    stream.seek(start)
                    stream.write(payload)
                received.add(start)
                save_json(index_file, sorted(received))
                transferred += len(payload)
                completed += 1
                if completed % 32 == 0:
                    elapsed = time.monotonic() - started
                    print(f"{completed}/{len(work_queue)} ranges, {transferred/1e9:.2f} GB,"
                          f" {transferred/elapsed/1e6:.1f} MB/s average", flush=True)
                if len(received) == required:
                    path.parent.mkdir(parents=True, exist_ok=True)
                    data.replace(path)
                    results[month] = download_one(item)
                    save_json(target, results)
                    print(f"Verified {month}, {len(results)}/24", flush=True)
                enqueue()
    if errors or len(results) != 24:
        raise RuntimeError(f"{len(results)}/24 files complete, {len(errors)} ranges need retry")


if __name__ == "__main__":
    main()
