"""Preserve the source weather downloads, lookup and holiday rows."""

import csv
import io
import json
import shutil
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urlencode
from zipfile import ZipFile

import pandas as pd
import requests


WORK = Path("work")
OUT = Path("outputs/NYC_TLC_2024_2025_raw/auxiliary")
API = "https://mesonet.agron.iastate.edu/cgi-bin/request/asos.py"
TLC_AUX = "https://d37ci6vzurychx.cloudfront.net/misc"
STATIONS = ["NYC", "LGA", "JFK", "EWR"]
WEATHER_FIELDS = ["station", "valid", "lon", "lat", "tmpf", "sknt", "vsby",
                  "p01i", "wxcodes", "metar"]
HOLIDAY_URL = "https://www.opm.gov/policy-data-oversight/pay-leave/federal-holidays/"
HOURS = ("2024-01-01 05:00", "2026-01-01 05:00")


def fetch_weather(quarter):
    path = OUT / "weather" / f"ASOS_{quarter}_UTC.csv"
    start = quarter.start_time
    stop = (quarter + 1).start_time
    requested_end = stop + pd.Timedelta(days=int(str(quarter) == "2025Q4"))
    base = [
        *[("station", station) for station in STATIONS],
        *[("data", field) for field in WEATHER_FIELDS[4:]],
        ("year1", start.year), ("month1", start.month), ("day1", start.day),
        ("year2", requested_end.year), ("month2", requested_end.month),
        ("day2", requested_end.day), ("tz", "Etc/UTC"), ("format", "onlycomma"),
        ("latlon", "yes"), ("elev", "no"), ("missing", "M"), ("trace", "T"),
        ("direct", "no"),
    ]
    sizes = []
    for attempt in range(8):
        params = base + [("report_type", value) for value in ((3, 4) if attempt % 2 == 0 else (4, 3))]
        source = f"{API}?{urlencode(params)}"
        try:
            if path.exists():
                body = path.read_bytes()
                note_path = WORK / f"asos_source_{quarter}.txt"
                if note_path.exists():
                    source = note_path.read_text(encoding="utf-8")
            else:
                response = requests.get(source, timeout=(10, 31))
                response.raise_for_status()
                body = response.content
            df = pd.read_csv(io.BytesIO(body), dtype=str, keep_default_na=False)
            if list(df.columns) != WEATHER_FIELDS or set(df.station) != set(STATIONS):
                raise ValueError("Unexpected ASOS export layout")
            expected_start = start.strftime("%Y-%m-%d %H:%M")
            required_stop = (
                pd.Timestamp("2026-01-01 04:00") if str(quarter) == "2025Q4"
                else stop - pd.Timedelta(days=1)
            )
            required_stop = required_stop.strftime("%Y-%m-%d %H:%M")
            for station, group in df.groupby("station"):
                if (group.valid.min() >= (start + pd.Timedelta(days=1)).isoformat(" ")
                        or group.valid.max() < required_stop):
                    raise ValueError(f"{quarter} {station} incomplete {group.valid.min()} to "
                                     f"{group.valid.max()} expected {expected_start}")
            path.write_bytes(body)
            (WORK / f"asos_source_{quarter}.txt").write_text(source, encoding="utf-8")
            result = {"quarter": str(quarter), "rows": len(df), "columns": len(df.columns),
                      "source": source, "file": path.relative_to(OUT.parent.parent).as_posix(),
                      "first_utc": df.valid.min(), "last_utc": df.valid.max()}
            print(f"ASOS {quarter}: {len(df):,} reports", flush=True)
            return result
        except (requests.RequestException, ValueError) as error:
            sizes.append(str(error))
            time.sleep(min(4 + attempt * 2, 15))
    raise RuntimeError(f"{quarter}: {sizes[-1]}")


def write_holidays():
    # Literal transcription of the two federal schedules and the D.C. scope footnote.
    # A single date is not a unique key on the unmodified federal table.
    raw = [
        (2024, "Monday, January 01", "New Year’s Day"),
        (2024, "Monday, January 15", "Birthday of Martin Luther King, Jr."),
        (2024, "Monday, February 19 *", "Washington’s Birthday"),
        (2024, "Monday, May 27", "Memorial Day"),
        (2024, "Wednesday, June 19", "Juneteenth National Independence Day"),
        (2024, "Thursday, July 04", "Independence Day"),
        (2024, "Monday, September 02", "Labor Day"),
        (2024, "Monday, October 14", "Columbus Day"),
        (2024, "Monday, November 11", "Veterans Day"),
        (2024, "Thursday, November 28", "Thanksgiving Day"),
        (2024, "Wednesday, December 25", "Christmas Day"),
        (2025, "Wednesday, January 01", "New Year’s Day"),
        (2025, "Monday, January 20", "Birthday of Martin Luther King, Jr."),
        (2025, "Monday, January 20 *", "Inauguration Day"),
        (2025, "Monday, February 17 **", "Washington’s Birthday"),
        (2025, "Monday, May 26", "Memorial Day"),
        (2025, "Thursday, June 19", "Juneteenth National Independence Day"),
        (2025, "Friday, July 04", "Independence Day"),
        (2025, "Monday, September 01", "Labor Day"),
        (2025, "Monday, October 13", "Columbus Day"),
        (2025, "Tuesday, November 11", "Veterans Day"),
        (2025, "Thursday, November 27", "Thanksgiving Day"),
        (2025, "Thursday, December 25", "Christmas Day"),
    ]
    with (OUT / "federal_holidays_2024_2025.csv").open("w", encoding="utf-8-sig",
                                                       newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["Year", "Date", "Holiday", "Scope"])
        for year, date, holiday in raw:
            scope = "Washington, DC, area" if holiday == "Inauguration Day" else "Federal"
            writer.writerow([year, date, holiday, scope])


def collect():
    (OUT / "weather").mkdir(parents=True, exist_ok=True)
    for name in ("taxi_zone_lookup.csv", "taxi_zones.zip"):
        if (WORK / name).exists():
            shutil.copyfile(WORK / name, OUT / name)
        else:
            response = requests.get(f"{TLC_AUX}/{name}", timeout=(10, 30))
            response.raise_for_status()
            (OUT / name).write_bytes(response.content)
    with ZipFile(OUT / "taxi_zones.zip") as archive:
        if archive.testzip() is not None:
            raise ValueError("Taxi zone boundaries archive is damaged")
    write_holidays()
    quarters = pd.period_range("2024Q1", "2025Q4", freq="Q")
    with ThreadPoolExecutor(max_workers=3) as pool:
        result = list(pool.map(fetch_weather, quarters))
    combined = OUT / "ASOS_2024_2025_window_UTC.csv"
    rows = 0
    with combined.open("w", encoding="utf-8", newline="") as summary:
        writer = csv.writer(summary)
        writer.writerow(WEATHER_FIELDS)
        for item in result:
            with (OUT.parent.parent / item["file"]).open("r", encoding="utf-8", newline="") as f:
                reader = csv.reader(f)
                if next(reader) != WEATHER_FIELDS:
                    raise ValueError("Quarter CSV header does not match")
                for row in reader:
                    if HOURS[0] <= row[1] < HOURS[1]:
                        writer.writerow(row)
                        rows += 1
    (WORK / "raw_asos_verified.json").write_text(json.dumps({
        "files": result, "exact_window_rows": rows, "window_utc": list(HOURS)
    }, indent=2), encoding="utf-8")
    print(f"Exact weather window: {rows:,} reports", flush=True)


if __name__ == "__main__":
    collect()
