"""Create typed workbook input records from the raw data package."""

import argparse
import csv
import datetime as dt
import hashlib
import json
import math
from pathlib import Path
from zipfile import ZipFile

import pyarrow.parquet as pq


WORK = Path("work")
ROOT = Path("outputs/NYC_TLC_2024_2025_raw")
TLC = "https://d37ci6vzurychx.cloudfront.net"
DICT = "https://www.nyc.gov/assets/tlc/downloads/pdf/data_dictionary_trip_records_hvfhs.pdf"
OPM = "https://www.opm.gov/policy-data-oversight/pay-leave/federal-holidays/"
IEM = "https://mesonet.agron.iastate.edu/request/download.phtml?network=NY_ASOS"
EPOCH = dt.datetime(1899, 12, 30)


def serial(value):
    return (value - EPOCH).total_seconds() / 86400


def read_csv(path):
    with path.open(encoding="utf-8-sig", newline="") as f:
        reader = csv.reader(f)
        return next(reader), list(reader)


def preview_cell(value):
    if isinstance(value, dt.datetime):
        return serial(value)
    if isinstance(value, float) and not math.isfinite(value):
        return None
    return value


def number_or_original(value):
    try:
        number = float(value)
    except ValueError:
        return value or None
    return number if math.isfinite(number) else value


def digest(file):
    with file.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--draft", action="store_true")
    args = parser.parse_args()
    inventory = json.loads((WORK / "tlc_long_availability.json").read_text())["files"]
    verified = json.loads((WORK / "raw_tlc_verified.json").read_text(encoding="utf-8"))
    weather_info = json.loads((WORK / "raw_asos_verified.json").read_text(encoding="utf-8"))
    weather_rows = weather_info["exact_window_rows"]
    if not args.draft and len(verified) != 24:
        raise ValueError(f"Only {len(verified)} verified TLC files found")
    order_fields = inventory[-1]["fields"]
    trip_rows = []
    previews = []
    authorities = []
    for item in inventory:
        month = item["month"]
        name = f"fhvhv_tripdata_{month}.parquet"
        rel = Path("trips") / month[:4] / name
        trip_rows.append([month, item["rows"], len(item["fields"]), item["bytes"],
                          rel.as_posix(), verified.get(month, {}).get("sha256"),
                          "已下载" if month in verified else "待下载",
                          f"{TLC}/trip-data/{name}"])
        if month not in verified:
            continue
        raw = pq.ParquetFile(ROOT / rel)
        batch = next(raw.iter_batches(batch_size=3))
        previews.extend(
            [month, i, *[preview_cell(row.get(field)) for field in order_fields]]
            for i, row in enumerate(batch.to_pylist(), 1)
        )
    auxiliary = ROOT / "auxiliary"
    weather_path = auxiliary / "ASOS_2024_2025_window_UTC.csv"
    weather_header, observed = read_csv(weather_path)
    assert len(observed) == weather_rows and len(weather_header) == 10
    typed_weather = [
        [row[0], serial(dt.datetime.fromisoformat(row[1])),
         *[number_or_original(v) for v in row[2:8]], row[8] or None, row[9] or None]
        for row in observed
    ]
    preview_by_month = {}
    weather_preview = []
    for raw, values in zip(observed, typed_weather):
        key = (raw[0], raw[1][:7])
        count = preview_by_month.get(key, 0)
        if count < 3:
            weather_preview.append(values)
            preview_by_month[key] = count + 1
    (WORK / "raw_weather_xlsx_values.json").write_text(
        json.dumps(weather_preview, ensure_ascii=False, allow_nan=False), encoding="utf-8")
    zone_header, source_zones = read_csv(auxiliary / "taxi_zone_lookup.csv")
    assert len(source_zones) == 265
    zones = [[int(row[0]), *[value or None for value in row[1:]]] for row in source_zones]
    holiday_header, holidays = read_csv(auxiliary / "federal_holidays_2024_2025.csv")
    assert len(holidays) == 23
    holiday_records = [
        [int(year), date, name, scope,
         serial(dt.datetime.strptime(date.split(", ", 1)[1].rstrip(" *")
                                     + f" {year}", "%B %d %Y"))]
        for year, date, name, scope in holidays
    ]
    with ZipFile(auxiliary / "taxi_zones.zip") as archive:
        if archive.testzip() is not None:
            raise ValueError("Zone geometry archive failed CRC verification")
    for item in weather_info["files"]:
        path = ROOT.parent / item["file"]
        authorities.append([f"ASOS {item['quarter']}", str(path.relative_to(ROOT).as_posix()),
                            item["rows"], item["first_utc"], item["last_utc"], digest(path),
                            item["source"]])
    authorities.extend([
        ["ASOS 窗口内合表", str(weather_path.relative_to(ROOT).as_posix()), weather_rows,
         min(x[1] for x in observed), max(x[1] for x in observed), digest(weather_path), IEM],
        ["TLC 区域对照", "auxiliary/taxi_zone_lookup.csv", len(zones), None, None,
         digest(auxiliary / "taxi_zone_lookup.csv"), f"{TLC}/misc/taxi_zone_lookup.csv"],
        ["TLC 区域边界", "auxiliary/taxi_zones.zip", 263, None, None,
         digest(auxiliary / "taxi_zones.zip"), f"{TLC}/misc/taxi_zones.zip"],
        ["OPM 节假日", "auxiliary/federal_holidays_2024_2025.csv", len(holidays), None, None,
         digest(auxiliary / "federal_holidays_2024_2025.csv"), OPM],
    ])
    inputs = {
        "verified_count": len(verified), "weather_count": weather_rows,
        "weather_preview_count": len(weather_preview),
        "trips": trip_rows, "zones": [zone_header, *zones],
        "holidays": [[*holiday_header, "日期（ISO）"], *holiday_records],
        "weather_fields": weather_header, "previews": [[
            "source_month", "source_row", *order_fields], *previews],
        "aux": authorities, "field_dictionary": DICT, "weather_docs": IEM,
        "holiday_source": OPM,
    }
    (WORK / "raw_workbook_source.json").write_text(
        json.dumps(inputs, ensure_ascii=False, allow_nan=False), encoding="utf-8")
    print(f"Workbook input: {len(verified)} verified monthly Parquets and {weather_rows} weather records")


if __name__ == "__main__":
    main()
