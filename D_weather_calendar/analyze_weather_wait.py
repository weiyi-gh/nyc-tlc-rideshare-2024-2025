"""Compare waiting for orders with different precipitation and holiday status."""

import argparse
from pathlib import Path

import matplotlib
import numpy as np
import pandas as pd

matplotlib.use("Agg")
from matplotlib import font_manager, pyplot as plt


HERE = Path(__file__).resolve().parent
CONTROLS = ["PULocationID", "weekday", "period", "year_month"]
FIELDS = CONTROLS + [
    "pickup_local_date", "wait_minutes", "c_main_scope", "wait_valid",
    "weather_matched", "precip_status", "holiday_calendar_valid", "is_federal_holiday",
]


def waiting_summary(trips):
    wait = trips["wait_minutes"].to_numpy()
    weights = trips["weight"].to_numpy()
    order = np.argsort(wait, kind="stable")
    cumulative = np.cumsum(weights[order])
    quantiles = wait[order[np.searchsorted(cumulative, cumulative[-1] * np.array([0.5, 0.9]))]]
    return {
        "orders_n": len(trips),
        "pickup_dates_n": trips["pickup_local_date"].nunique(),
        "weight_sum": weights.sum(),
        "effective_orders_n": weights.sum() ** 2 / np.square(weights).sum(),
        "median_wait_minutes": quantiles[0],
        "p90_wait_minutes": quantiles[1],
        "share_wait_at_least_10min": np.average(wait >= 10, weights=weights),
    }


def overlap_sample(trips):
    counts = trips.groupby(CONTROLS, observed=True, sort=False)["exposed"].agg(
        stratum_n="size", exposed_n="sum",
    )
    counts["comparison_n"] = counts["stratum_n"] - counts["exposed_n"]
    overlap = counts.loc[counts["exposed_n"].gt(0) & counts["comparison_n"].gt(0)]
    if overlap.empty:
        raise ValueError("No strata include both groups.")
    included = trips.join(overlap, on=CONTROLS, how="inner", validate="many_to_one")
    other_count = np.where(included["exposed"], included["comparison_n"], included["exposed_n"])
    included["weight"] = other_count / included["stratum_n"]
    balanced = included.groupby([*CONTROLS, "exposed"], observed=True)["weight"].sum().unstack("exposed")
    np.testing.assert_allclose(balanced[True], balanced[False], rtol=1e-12, atol=1e-12)
    return included, len(overlap), len(counts)


def compare(name, data, exposed, labels):
    trips = data[[*CONTROLS, "pickup_local_date", "wait_minutes"]].copy()
    trips["exposed"] = exposed.astype(bool)
    trips["weight"] = 1.0
    if trips.isna().any().any() or set(trips["exposed"]) != {False, True}:
        raise ValueError(f"{name}: both groups must have well-defined waits and controls.")
    included, shared_strata, total_strata = overlap_sample(trips)
    group_counts = trips["exposed"].value_counts()
    rows = []
    for method, sample, strata in (
        ("unadjusted", trips, total_strata),
        ("overlap_weighted", included, shared_strata),
    ):
        for exposed_value, label in zip((False, True), labels):
            group = sample.loc[sample["exposed"].eq(exposed_value)]
            metrics = waiting_summary(group)
            rows.append({
                "comparison": name,
                "method": method,
                "group": label,
                "is_exposed": exposed_value,
                "strata_n": strata,
                "retained_share_of_group": len(group) / group_counts.loc[exposed_value],
                **metrics,
            })
    return rows


def summarize(data):
    valid_wait = data.loc[data["c_main_scope"] & data["wait_valid"]]
    observed = valid_wait.loc[valid_wait["weather_matched"]]
    primary = observed.loc[observed["precip_status"].isin(["measurable", "zero"])]
    sensitivity = observed.loc[observed["precip_status"].isin(["measurable", "trace", "zero"])]
    holiday = valid_wait.loc[valid_wait["holiday_calendar_valid"]]
    return pd.DataFrame([
        *compare("measurable_precip", primary, primary["precip_status"].eq("measurable"), ("zero", "measurable")),
        *compare("precip_including_trace", sensitivity, sensitivity["precip_status"].ne("zero"), ("zero", "measurable_or_trace")),
        *compare("federal_holiday", holiday, holiday["is_federal_holiday"], ("nonholiday", "federal_holiday")),
    ])


def has_chinese_font():
    for name in ("Microsoft YaHei", "Noto Sans CJK SC", "PingFang SC", "SimHei"):
        try:
            font_manager.findfont(name, fallback_to_default=False)
        except ValueError:
            continue
        plt.rcParams["font.family"] = name
        return True
    return False


def plot_comparisons(summary, path):
    chinese = has_chinese_font()
    plt.rcParams.update({"axes.unicode_minus": False, "font.size": 10})
    if chinese:
        title = "降水、联邦节假日与纽约网约车等待时间"
        subtitle = "组间差值为有可测降水减零降水、联邦节假日减非节假日"
        compare_labels = ("可测降水", "联邦节假日")
        method_labels = ("未调整", "调整后")
        metric_labels = ("等待中位数（分钟）", "等待第 90 百分位（分钟）", "等待至少 10 分钟（百分点）")
        note = "调整后按上车区、星期、时段和年月分层加权，仅使用两组均有订单的分层。数据为 A 组统一样本。"
    else:
        title = "Precipitation, federal holidays and ride wait times in NYC"
        subtitle = "Differences are measurable precipitation minus zero, and federal holidays minus other days"
        compare_labels = ("Measurable precipitation", "Federal holidays")
        method_labels = ("Unadjusted", "Adjusted")
        metric_labels = ("Median (min)", "90th percentile (min)", "Wait ≥10 min (pp)")
        note = "Adjusted estimates balance pickup zone, weekday, time period and month on common support. A group sample."

    fig, axes = plt.subplots(2, 3, figsize=(12.4, 6.0))
    fig.subplots_adjust(left=0.17, right=0.97, bottom=0.14, top=0.74, wspace=0.25, hspace=0.88)
    fig.text(0.05, 0.94, title, fontsize=20, weight="bold", color="#173049")
    fig.text(0.05, 0.875, subtitle, fontsize=11, color="#43556A")
    fig.text(0.05, 0.04, note, fontsize=10, color="#43556A")
    measures = ["median_wait_minutes", "p90_wait_minutes", "share_wait_at_least_10min"]
    methods = ["unadjusted", "overlap_weighted"]
    comparisons = ["measurable_precip", "federal_holiday"]
    index = pd.MultiIndex.from_product([comparisons, methods], names=["comparison", "method"])
    shown = summary.loc[summary["comparison"].isin(comparisons)]
    values = shown.pivot(index=["comparison", "method"], columns="is_exposed", values=measures)
    differences = (values.xs(True, axis=1, level="is_exposed") -
                   values.xs(False, axis=1, level="is_exposed")).reindex(index)
    differences[measures[-1]] *= 100
    for row, comparison in enumerate(comparisons):
        fig.text(0.17, 0.813 if row == 0 else 0.414, compare_labels[row], fontsize=12, weight="bold", color="#173049")
        for col, measure in enumerate(measures):
            ax = axes[row, col]
            changes = differences.loc[comparison, measure].to_numpy()
            column_values = differences[measure]
            limit = max(column_values.abs().max(), 0.05)
            ax.set_xlim(min(-0.16 * limit, column_values.min() - 0.32 * limit),
                        max(0.16 * limit, column_values.max() + 0.32 * limit))
            positions = [1, 0]
            ax.barh(positions, changes, color=["#8CA8BF", "#166F72"], height=0.41, zorder=3)
            ax.axvline(0, color="#788797", linewidth=1, zorder=2)
            ax.set_yticks(positions, labels=method_labels if col == 0 else ["", ""])
            ax.set_xticks([])
            ax.tick_params(axis="both", length=0)
            ax.set_title(metric_labels[col], fontsize=10, loc="left", pad=8)
            ax.spines[:].set_visible(False)
            for y, change in zip(positions, changes):
                offset = 4 if change >= 0 else -4
                ax.annotate(
                    f"{change:+.2f}", (change, y), xytext=(offset, 0),
                    textcoords="offset points", ha="left" if offset > 0 else "right", va="center",
                    fontsize=10, color="#173049",
                )
    fig.savefig(path, dpi=180, facecolor="white")
    plt.close(fig)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=HERE / "trip_weather_calendar.parquet")
    parser.add_argument("--out", type=Path, default=HERE)
    args = parser.parse_args()
    data = pd.read_parquet(args.input, columns=FIELDS)
    summary = summarize(data)
    args.out.mkdir(parents=True, exist_ok=True)
    summary.to_csv(args.out / "weather_wait_summary.csv", index=False, encoding="utf-8-sig")
    plot_comparisons(summary, args.out / "weather_wait_comparison.png")
    print(summary.to_string(index=False))


if __name__ == "__main__":
    main()
