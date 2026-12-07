"""Match C's order table to ASOS reports and US federal holidays."""

import argparse
import io
import json
from pathlib import Path
from zipfile import ZipFile

import numpy as np
import pandas as pd
import shapefile
from pyproj import CRS, Transformer
from shapely.geometry import shape


HERE = Path(__file__).resolve().parent
INPUTS = HERE.parent / "outputs"
MONTHS = pd.period_range("2024-01", "2025-12", freq="M").astype(str)
STATIONS = ("EWR", "JFK", "LGA", "NYC")
NEW_YORK = "America/New_York"
MAX_LAG = pd.Timedelta(minutes=60)
KEY = ["sample_id", "sample_version"]
C_COLUMNS = KEY + [
    "is_a_candidate", "both_nyc5", "c_main_scope", "PULocationID",
    "pickup_local_date", "year_month", "weekday", "period",
    "request_datetime", "pickup_datetime", "request_utc", "pickup_utc",
    "request_timezone_uncertain", "pickup_timezone_uncertain",
    "wait_valid", "wait_minutes", "wait_invalid_reason",
]
NUMERIC_WEATHER = {
    "tmpf": "temperature_f",
    "sknt": "wind_speed_knots",
    "vsby": "visibility_miles",
}


def read_orders(a_path, c_path):
    a = pd.read_parquet(a_path, columns=KEY + ["is_a_candidate"])
    c = pd.read_parquet(c_path, columns=C_COLUMNS)
    for order_table in (a, c):
        if order_table[KEY].isna().any().any() or not order_table["sample_id"].is_unique:
            raise ValueError("A and C must each have unique, complete order keys.")
    check_columns = ["sample_version", "is_a_candidate"]
    pd.testing.assert_frame_equal(
        c.set_index("sample_id")[check_columns].sort_index(),
        a.set_index("sample_id")[check_columns].sort_index(),
        check_dtype=False,
    )
    if c["sample_version"].nunique() != 1:
        raise ValueError("Expected one sample version per run.")
    np.testing.assert_array_equal(c["c_main_scope"], c["is_a_candidate"] & c["both_nyc5"])

    for side in ("request", "pickup"):
        wall = c[f"{side}_datetime"]
        utc = wall.dt.tz_localize(NEW_YORK, ambiguous="NaT", nonexistent="NaT").dt.tz_convert("UTC")
        c[f"{side}_utc"] = c[f"{side}_utc"].dt.as_unit("us")
        pd.testing.assert_series_equal(utc.dt.as_unit("us"), c[f"{side}_utc"], check_names=False)
        np.testing.assert_array_equal(c[f"{side}_timezone_uncertain"], wall.notna() & utc.isna())
    pickup = c["pickup_datetime"].dt
    for field, expected in (
        ("pickup_local_date", pickup.strftime("%Y-%m-%d")),
        ("year_month", pickup.strftime("%Y-%m")),
        ("weekday", pickup.day_of_week),
    ):
        pd.testing.assert_series_equal(c[field], expected, check_names=False, check_dtype=False)
    wait = (c["pickup_utc"] - c["request_utc"]).dt.total_seconds() / 60
    valid = wait.between(0, 120)
    np.testing.assert_array_equal(c["wait_valid"], valid)
    np.testing.assert_allclose(c["wait_minutes"], wait.where(valid), rtol=0, atol=1e-10)
    return c.drop(columns=["request_datetime", "pickup_datetime", "pickup_utc"])


def read_weather(path):
    columns = ["station", "valid", "lon", "lat", "p01i", *NUMERIC_WEATHER]
    weather = pd.read_csv(path, usecols=columns, dtype={"p01i": "string", **dict.fromkeys(NUMERIC_WEATHER, "string")})
    weather = weather.loc[weather["station"].isin(STATIONS)].copy()
    stations = weather[["station", "lon", "lat"]].drop_duplicates().sort_values("station")
    if tuple(stations["station"]) != STATIONS or stations[["lon", "lat"]].isna().any().any():
        raise ValueError("Expected one coordinate pair for each of the four ASOS stations.")
    weather["valid"] = pd.to_datetime(weather["valid"], format="%Y-%m-%d %H:%M", utc=True).dt.as_unit("us")
    weather["p01i"] = weather["p01i"].str.strip().fillna("M").replace("", "M")
    amount = pd.to_numeric(weather["p01i"].where(~weather["p01i"].isin(["M", "T"])), errors="raise")
    if weather["valid"].isna().any() or amount.lt(0).any():
        raise ValueError("Invalid ASOS time or precipitation amount.")
    weather["precip_inches"] = amount.astype("float64")
    weather["precip_status"] = np.select(
        [weather["p01i"].eq("M"), weather["p01i"].eq("T"), amount.gt(0).fillna(False)],
        ["missing", "trace", "measurable"],
        default="zero",
    )
    for source in NUMERIC_WEATHER:
        weather[source] = pd.to_numeric(weather[source].replace("M", pd.NA), errors="raise").astype("float64")
    source_count = len(weather)
    weather = weather.drop(columns=["lon", "lat"]).drop_duplicates()
    if weather.duplicated(["station", "valid"]).any():
        raise ValueError("Conflicting ASOS values for the same station and UTC time.")
    weather = weather.rename(columns={
        "station": "weather_station", "valid": "weather_observed_utc",
        "p01i": "p01i_raw", **NUMERIC_WEATHER,
    }).sort_values(["weather_observed_utc", "weather_station"])
    return weather, stations, source_count


def map_zones(path, stations):
    with ZipFile(path) as archive:
        base = next(name[:-4] for name in archive.namelist() if name.endswith("/taxi_zones.shp"))
        projection = CRS.from_wkt(archive.read(base + ".prj").decode("utf-8"))
        files = {ext: io.BytesIO(archive.read(f"{base}.{ext}")) for ext in ("shp", "shx", "dbf")}
        zones = shapefile.Reader(**files, encoding="utf-8")
        transform = Transformer.from_crs("EPSG:4326", projection, always_xy=True)
        sx, sy = transform.transform(stations["lon"].to_numpy(), stations["lat"].to_numpy())
        to_km = projection.axis_info[0].unit_conversion_factor / 1000
        assignment = []
        for zone in zones.iterShapeRecords():
            centroid = shape(zone.shape.__geo_interface__).centroid
            distances = np.hypot(sx - centroid.x, sy - centroid.y) * to_km
            nearest = int(np.argmin(distances))
            station = stations.iloc[nearest]
            assignment.append({
                "PULocationID": zone.record["LocationID"],
                "zone": zone.record["zone"],
                "borough": zone.record["borough"],
                "weather_station": station["station"],
                "station_distance_km": distances[nearest],
                "station_lon": station["lon"],
                "station_lat": station["lat"],
            })
    lookup = pd.DataFrame(assignment).sort_values("PULocationID")
    if not lookup["PULocationID"].is_unique or not np.isfinite(lookup["station_distance_km"]).all():
        raise ValueError("Taxi-zone geometry must give one valid station assignment per zone.")
    return lookup


def read_holidays(path):
    raw = pd.read_csv(path).query("Scope == 'Federal'").copy()
    clean = raw["Date"].str.replace(r"\s*[*†‡]+\s*$", "", regex=True).str.strip()
    days = pd.to_datetime(clean + " " + raw["Year"].astype(str), format="%A, %B %d %Y")
    if not days.is_unique or raw["Holiday"].isna().any():
        raise ValueError("Federal holiday dates must be unique and named.")
    return pd.Series(raw["Holiday"].to_numpy(), index=days.dt.strftime("%Y-%m-%d"), name="holiday_name")


def match_trips(c, weather, zones, holidays):
    output = c.copy()
    zones = zones.set_index("PULocationID")
    output["weather_station"] = output["PULocationID"].map(zones["weather_station"])
    output["station_distance_km"] = output["PULocationID"].map(zones["station_distance_km"])

    eligible = output["request_utc"].notna() & output["weather_station"].notna()
    left = output.loc[eligible, ["request_utc", "weather_station"]].sort_values("request_utc")
    matched = pd.merge_asof(
        left, weather, left_on="request_utc", right_on="weather_observed_utc",
        by="weather_station", direction="backward", tolerance=MAX_LAG,
        allow_exact_matches=True,
    )
    matched.index = left.index
    output = output.join(matched.drop(columns=["request_utc", "weather_station"]), validate="one_to_one")
    output["weather_matched"] = output["weather_observed_utc"].notna()
    output["weather_lag_minutes"] = (output["request_utc"] - output["weather_observed_utc"]).dt.total_seconds() / 60
    output["weather_match_status"] = np.select(
        [output["weather_matched"], output["request_timezone_uncertain"],
         output["request_utc"].isna(), output["weather_station"].isna()],
        ["matched", "request_timezone_uncertain", "request_time_missing", "no_zone_geometry"],
        default="no_report_last_60min",
    )
    output["precip_status"] = output["precip_status"].fillna("unmatched")
    known = output["precip_status"].isin(["zero", "trace", "measurable"])
    output["precip_record_valid"] = known
    output["is_measurable_precip"] = output["precip_status"].eq("measurable").astype("boolean").where(known)
    output["is_any_precip"] = output["precip_status"].isin(["trace", "measurable"]).astype("boolean").where(known)
    output["holiday_name"] = output["pickup_local_date"].map(holidays)
    output["holiday_calendar_valid"] = output["year_month"].isin(MONTHS) & output["pickup_local_date"].notna()
    output["is_federal_holiday"] = output["holiday_name"].notna().astype("boolean").where(output["holiday_calendar_valid"])
    return output


def check_matches(c, output, weather, holidays):
    pd.testing.assert_frame_equal(c[KEY], output[KEY])
    matched = output["weather_matched"]
    if not output.loc[matched, "weather_lag_minutes"].between(0, 60).all():
        raise ValueError("Matched report is in the future or exceeds 60 minutes.")
    if output.loc[~matched, "weather_lag_minutes"].notna().any():
        raise ValueError("Unmatched order has an observation lag.")
    if output.loc[output["request_timezone_uncertain"], "weather_matched"].any():
        raise ValueError("Order with ambiguous request time was matched.")
    for station in STATIONS:
        reports = weather.loc[weather["weather_station"].eq(station)].reset_index(drop=True)
        trips = output.loc[output["weather_station"].eq(station) & output["request_utc"].notna()]
        observed_us = reports["weather_observed_utc"].astype("int64").to_numpy()
        request_us = trips["request_utc"].astype("int64").to_numpy()
        indices = np.searchsorted(observed_us, request_us, side="right") - 1
        lag = request_us - observed_us[indices.clip(min=0)]
        valid = (indices >= 0) & (lag <= MAX_LAG / pd.Timedelta(microseconds=1))
        np.testing.assert_array_equal(trips["weather_matched"], valid)
        np.testing.assert_array_equal(trips.loc[valid, "weather_observed_utc"].astype("int64"), observed_us[indices[valid]])
        np.testing.assert_array_equal(trips.loc[valid, "p01i_raw"], reports.iloc[indices[valid]]["p01i_raw"])
    marked = output["is_federal_holiday"].fillna(False)
    pd.testing.assert_series_equal(
        output.loc[marked, "holiday_name"],
        output.loc[marked, "pickup_local_date"].map(holidays),
        check_names=False,
    )
    np.testing.assert_array_equal(marked, output["pickup_local_date"].isin(holidays.index))


def monthly_coverage(output):
    scoped = output.loc[output["c_main_scope"]]
    rows = []
    groups = [("all", scoped), *scoped.groupby("year_month")]
    if set(scoped["year_month"]) != set(MONTHS):
        raise ValueError("The C main-scope orders do not cover all study months.")
    for month, trips in groups:
        matched = int(trips["weather_matched"].sum())
        known = int(trips["precip_record_valid"].sum())
        status = trips["precip_status"].value_counts()
        unmatched = trips["weather_match_status"].value_counts()
        rows.append({
            "year_month": month,
            "orders_n": len(trips),
            "wait_valid_n": int(trips["wait_valid"].sum()),
            "weather_matched_n": matched,
            "weather_match_rate": matched / len(trips),
            "precip_record_valid_n": known,
            "precip_record_valid_rate_all": known / len(trips),
            "precip_record_valid_rate_matched": known / matched if matched else np.nan,
            "precip_zero_n": status.get("zero", 0),
            "precip_trace_n": status.get("trace", 0),
            "precip_measurable_n": status.get("measurable", 0),
            "precip_missing_n": status.get("missing", 0),
            "request_timezone_uncertain_n": unmatched.get("request_timezone_uncertain", 0),
            "request_time_missing_n": unmatched.get("request_time_missing", 0),
            "no_zone_geometry_n": unmatched.get("no_zone_geometry", 0),
            "no_report_last_60min_n": unmatched.get("no_report_last_60min", 0),
            "holiday_orders_n": int(trips["is_federal_holiday"].sum()),
            "weather_lag_p50_minutes": trips["weather_lag_minutes"].median(),
            "weather_lag_max_minutes": trips["weather_lag_minutes"].max(),
        })
    return pd.DataFrame(rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--a", type=Path, default=INPUTS / "a-sample-pilot-v1/trip_sample.parquet")
    parser.add_argument("--c", type=Path, default=INPUTS / "c-geo-time-v1/trip_geo_time_b_checked.parquet")
    parser.add_argument("--aux", type=Path, default=INPUTS / "NYC_TLC_2024_2025_raw/auxiliary")
    parser.add_argument("--out", type=Path, default=HERE)
    args = parser.parse_args()
    c = read_orders(args.a, args.c)
    weather, stations, source_count = read_weather(args.aux / "ASOS_2024_2025_window_UTC.csv")
    zones = map_zones(args.aux / "taxi_zones.zip", stations)
    holidays = read_holidays(args.aux / "federal_holidays_2024_2025.csv")
    output = match_trips(c, weather, zones, holidays)
    check_matches(c, output, weather, holidays)
    coverage = monthly_coverage(output)

    args.out.mkdir(parents=True, exist_ok=True)
    output.to_parquet(args.out / "trip_weather_calendar.parquet", index=False)
    coverage.to_csv(args.out / "weather_match_monthly.csv", index=False, encoding="utf-8-sig")
    zones.to_csv(args.out / "zone_station_lookup.csv", index=False, encoding="utf-8-sig")
    saved = pd.read_parquet(args.out / "trip_weather_calendar.parquet", columns=KEY + ["weather_matched"])
    pd.testing.assert_frame_equal(saved, output[saved.columns])
    audit = {
        "sample_version": str(output["sample_version"].iloc[0]),
        "orders_a_c_d": len(output),
        "unique_sample_ids": int(output["sample_id"].nunique()),
        "c_scope_orders": int(output["c_main_scope"].sum()),
        "c_scope_wait_valid_orders": int((output["c_main_scope"] & output["wait_valid"]).sum()),
        "c_utc_and_wait_recalculated": True,
        "months_in_coverage": len(coverage) - 1,
        "weather_source_rows": source_count,
        "weather_distinct_station_time_rows": len(weather),
        "zone_count": len(zones),
        "unique_federal_holiday_dates": len(holidays),
        "all_orders_weather_matched": int(output["weather_matched"].sum()),
        "max_lag_minutes": float(output["weather_lag_minutes"].max()),
        "latest_eligible_reports_independently_checked": True,
    }
    (args.out / "verification.json").write_text(json.dumps(audit, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(audit, indent=2))


if __name__ == "__main__":
    main()
