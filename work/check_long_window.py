import argparse
import io
import json
import re
import struct
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pandas as pd
import pyarrow.parquet as pq
import requests


TLC_URL = "https://www.nyc.gov/site/tlc/about/tlc-trip-record-data.page"
TLC_HOST = "https://d37ci6vzurychx.cloudfront.net"
IEM_URL = "https://mesonet.agron.iastate.edu/cgi-bin/request/asos.py"
NY = "America/New_York"
MONTHS = pd.period_range("2024-01", "2025-12", freq="M")
QUARTERS = pd.period_range("2024Q1", "2025Q4", freq="Q")
STATIONS = ["NYC", "LGA", "JFK", "EWR"]


def check_parquet(month):
    name = f"fhvhv_tripdata_{month}.parquet"
    url = f"{TLC_HOST}/trip-data/{name}"
    try:
        with requests.get(url, headers={"Range": "bytes=-131072"},
                          timeout=(9, 12), stream=True) as r:
            r.raise_for_status()
            if r.status_code != 206:
                raise ValueError(f"Range request status {r.status_code}")
            size = int(r.headers["Content-Range"].split("/")[-1])
            tail = r.content
        n = struct.unpack("<I", tail[-8:-4])[0]
        if n + 8 > len(tail) or tail[-4:] != b"PAR1":
            raise ValueError("Missing footer")
        meta = pq.read_metadata(io.BytesIO(b"PAR1" + tail[-n-8:]))
        cols = meta.schema.names
        return {"month": str(month), "bytes": size, "rows": meta.num_rows, "fields": cols}
    except Exception as e:
        return {"month": str(month), "error": str(e)}


def check_tlc(output_dir):
    try:
        r = requests.get(TLC_URL, timeout=(8, 12))
        r.raise_for_status()
        listed = sorted(set(re.findall(r"fhvhv_tripdata_(202[45]-[01]\d)\.parquet", r.text)))
    except requests.RequestException as e:
        listed = []
        print(f"Catalog not available in this shell: {e}", flush=True)
    print("Listed months:", listed, flush=True)
    with ThreadPoolExecutor(max_workers=6) as pool:
        results = list(pool.map(check_parquet, MONTHS))
    result = {"listed": listed, "files": results}
    (output_dir / "tlc_long_availability.json").write_text(json.dumps(result, indent=2))
    print("Readable footers", sum("rows" in x for x in results), flush=True)
    print("Raw rows from readable footers", sum(x.get("rows", 0) for x in results), flush=True)
    print("File bytes from readable footers", sum(x.get("bytes", 0) for x in results), flush=True)
    print("Footer misses", [x for x in results if "error" in x], flush=True)


def get_weather(output_dir, quarter):
    name = output_dir / f"weather_avail_{quarter}.csv"
    start = quarter.start_time
    end = (quarter + 1).start_time
    lower = start - pd.Timedelta(days=2)
    upper = end + pd.Timedelta(days=2)
    params = {
        "station": STATIONS, "data": ["tmpf", "sknt", "vsby", "p01i", "wxcodes"],
        "year1": lower.year, "month1": lower.month, "day1": lower.day,
        "year2": upper.year, "month2": upper.month, "day2": upper.day,
        "tz": "Etc/UTC", "format": "onlycomma", "latlon": "no", "elev": "no",
        "missing": "M", "trace": "T", "direct": "no", "report_type": 3,
    }
    expected = pd.date_range(start.tz_localize(NY).tz_convert("UTC"),
                             end.tz_localize(NY).tz_convert("UTC"),
                             freq="h", inclusive="left")
    last_error = None
    for attempt in range(3):
        try:
            if name.exists():
                data = name.read_bytes()
            else:
                r = requests.get(IEM_URL, params=params, timeout=(12, 24))
                r.raise_for_status()
                data = r.content
            raw = pd.read_csv(io.BytesIO(data), dtype=str, keep_default_na=False)
            hour = pd.to_datetime(raw.valid, utc=True).dt.floor("h")
            if hour.min() > expected[0] or hour.max() < expected[-1]:
                raise ValueError(f"Source only returned {hour.min()} to {hour.max()}")
            name.write_bytes(data)
            raw = raw.assign(hour=hour)
            raw = raw.loc[raw.hour.isin(expected)]
            results = {}
            for station in STATIONS:
                data = raw.loc[raw.station.eq(station)]
                results[station] = {
                    "observed_hour_count": int(data.hour.nunique()),
                    "temperature_hour_count": int(data.loc[
                        pd.to_numeric(data.tmpf, errors="coerce").notna(), "hour"].nunique()),
                    "precip_amount_or_trace_hour_count": int(data.loc[
                        pd.to_numeric(data.p01i, errors="coerce").notna() |
                        data.p01i.eq("T"), "hour"].nunique()),
                    "first": str(data.hour.min()), "last": str(data.hour.max()),
                }
            result = {"quarter": str(quarter), "hours": len(expected), "stations": results}
            print(result, flush=True)
            return result
        except Exception as e:
            last_error = str(e)
            time.sleep(attempt + 1)
    return {"quarter": str(quarter), "error": last_error}


def check_weather(output_dir):
    with ThreadPoolExecutor(max_workers=2) as pool:
        result = list(pool.map(lambda quarter: get_weather(output_dir, quarter), QUARTERS))
    (output_dir / "weather_long_availability.json").write_text(json.dumps(result, indent=2))
    print("Weather quarters checked", sum("hours" in x for x in result), flush=True)
    print("Weather quarter errors", [x for x in result if "error" in x], flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("study", choices=["tlc", "weather"])
    args = parser.parse_args()
    output_dir = Path("work")
    (check_tlc if args.study == "tlc" else check_weather)(output_dir)
