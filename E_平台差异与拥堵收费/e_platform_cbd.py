"""在含 A、B、C 交付的作业目录运行。每个子命令生成一项 E 的交付。"""
from argparse import ArgumentParser
from hashlib import file_digest
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager
import numpy as np
import pandas as pd
from scipy.stats import t


OUTPUT_DIR = "E_平台差异与拥堵收费"
VERSION = "pilot_v1_0p1pct"
KEY = ["sample_id", "sample_version"]
C_MEMBER = "trip_geo_time_b_checked.parquet"
PLATFORMS = {"HV0003": "Uber", "HV0005": "Lyft"}
PERIOD_LABELS = {"peak": "高峰", "offpeak": "平峰", "other": "其他"}
ZONES = ["PULocationID", "DOLocationID"]
ROUTE_TIME = [*ZONES, "year_month", "period"]
FEE_FIELDS = ["congestion_surcharge", "cbd_congestion_fee"]
OTHER_CHARGES = ["tolls", "bcf", "sales_tax", "airport_fee"]
METRICS = {
    "base_passenger_fare": ("基础车费", "美元"),
    "driver_pay": ("司机报酬", "美元"),
    "pay_ratio_pct": ("司机报酬占基础车费比例", "百分点"),
}


def digest(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def read_orders(root):
    a_path = root / "A_nyc-tlc-a-sample-pilot-v1" / "trip_sample.parquet"
    b_path = root / "B_1.0" / "trip_fares.parquet"
    b_source = b_path.with_name("trip_sample.parquet")
    c_path = root / "C_时段、区域与订单效率（已完成）.zip"
    for path in (a_path, b_path, b_source, c_path):
        if not path.is_file():
            raise FileNotFoundError(f"找不到输入 {path.relative_to(root)}。请在含 A、B、C 交付的目录运行。")

    a = pd.read_parquet(a_path, columns=KEY + [
        "hvfhs_license_num", "pickup_datetime", "dropoff_datetime",
        "shared_match_flag", "access_a_ride_flag", "is_a_candidate",
    ])
    b = pd.read_parquet(b_path)
    if digest(b_source) != digest(a_path):
        raise ValueError("B 随包提供的订单源表与当前 A 样本不同，请核对交付版本。")
    fees = pd.read_parquet(
        b_source, columns=KEY + FEE_FIELDS + OTHER_CHARGES + ["cbd_field_in_source"]
    )
    with ZipFile(c_path) as archive:
        c = pd.read_parquet(BytesIO(archive.read(C_MEMBER)), columns=KEY + ZONES + [
            "route", "year_month", "period", "trip_miles", "trip_time",
            "both_nyc5", "c_main_scope", "b_valid_flag",
        ])

    for name, source in [("A", a), ("B", b), ("B 的费用源表", fees), ("C", c)]:
        ids = pd.Index(source["sample_id"])
        if ids.hasnans or not ids.is_unique or len(ids) != len(a) or not ids.sort_values().equals(
            pd.Index(a["sample_id"]).sort_values()
        ):
            raise ValueError(f"{name} 的行数或订单键与 A 不一致。")
        if "sample_version" in source and not source["sample_version"].eq(VERSION).all():
            raise ValueError(f"{name} 的样本版本与 {VERSION} 不一致。")

    b_fields = ["sample_id", *ZONES, "trip_miles", "trip_time", "base_passenger_fare",
                "driver_pay", "tips", "pay_ratio", "total_without_tip", "valid_flag"]
    orders = a.merge(c, on=KEY, validate="one_to_one")
    orders = orders.merge(b[b_fields], on="sample_id", validate="one_to_one", suffixes=("", "_b"))
    orders = orders.merge(fees, on=KEY, validate="one_to_one")
    if len(orders) != len(a) or not orders["sample_id"].is_unique:
        raise ValueError("关联后行数或订单键发生变化。")
    for column in [*ZONES, "trip_miles", "trip_time"]:
        if not orders[column].equals(orders.pop(column + "_b")):
            raise ValueError(f"B 与 C 的 {column} 不一致。")
    if not orders["valid_flag"].equals(orders["b_valid_flag"]):
        raise ValueError("B 的有效标记与 C 的交接标记不一致。")

    pickup = orders["pickup_datetime"]
    in_window = pickup.ge("2024-01-01") & pickup.lt("2026-01-01")
    candidate = (
        in_window & orders["hvfhs_license_num"].isin(PLATFORMS)
        & orders["shared_match_flag"].eq("N") & orders["access_a_ride_flag"].eq("N")
    )
    if not candidate.equals(orders["is_a_candidate"]):
        raise ValueError("A 候选标记与手册规则不一致。")
    scope = candidate & orders["both_nyc5"] & orders["dropoff_datetime"].notna()
    if not scope.equals(orders["c_main_scope"]) or pickup.dt.to_period("M").nunique() != 24:
        raise ValueError("五区完成订单标记或月份覆盖与统一研究口径不一致。")
    if not pickup.dt.strftime("%Y-%m").equals(orders["year_month"]):
        raise ValueError("C 的年月与纽约当地上车时间不一致。")
    expected_route = orders[ZONES[0]].astype(str) + "-" + orders[ZONES[1]].astype(str)
    if not expected_route.equals(orders["route"]):
        raise ValueError("C 的路线与有方向的上下车分区不一致。")

    # 两项拥堵费原值来自 B 随包提供的费用源表。用临时分项计算核验 B 的不含小费合计。
    new_fee = orders["cbd_congestion_fee"]
    new_field_exists = orders["cbd_field_in_source"]
    if new_fee[~new_field_exists].notna().any() or not new_field_exists.equals(pickup.dt.year.eq(2025)):
        raise ValueError("CBD 字段可用性与本批数据的源表年份不一致。")
    recomputed = (
        orders[["base_passenger_fare", *OTHER_CHARGES, "congestion_surcharge"]].sum(axis=1, skipna=False)
        + new_fee.where(new_field_exists, 0)
    )
    expected_ratio = orders["driver_pay"] / orders["base_passenger_fare"].where(orders["base_passenger_fare"].gt(0))
    if not np.isclose(recomputed, orders["total_without_tip"], equal_nan=True, rtol=0, atol=1e-8).all():
        raise ValueError("B 的不含小费合计未通过费用分项重算核对。")
    if not np.isclose(expected_ratio, orders["pay_ratio"], equal_nan=True, rtol=0, atol=1e-8).all():
        raise ValueError("B 的报酬占比未通过重算核对。")

    study = orders.loc[scope].copy()
    study["platform"] = study["hvfhs_license_num"].map(PLATFORMS)
    study["pay_ratio_pct"] = study["pay_ratio"] * 100
    study["trip_minutes"] = study["trip_time"] / 60
    # 手册 B 的主分析金额口径只用于涉及金额的比较。E 的覆盖表先按五区底表计数。
    study["money_valid"] = (
        study["base_passenger_fare"].between(1, 500)
        & study["driver_pay"].gt(0) & study["driver_pay"].le(500)
    )
    return study, len(orders)


def platform_distribution(study):
    """步骤 1：分平台检查订单、里程、路线和时段。"""
    groups = study.groupby("platform", observed=True)
    summaries = []
    for platform, sample in groups:
        q = sample["trip_miles"].quantile([.25, .5, .75])
        summaries.append({
            "row_type": "platform_profile", "platform": platform, "orders_n": len(sample),
            "share": len(sample) / len(study), "routes_n": sample["route"].nunique(),
            "miles_p25": q.loc[.25], "miles_median": q.loc[.5], "miles_p75": q.loc[.75],
            "miles_missing_n": sample["trip_miles"].isna().sum(),
        })
    period = study.groupby(["platform", "period"], as_index=False).size().rename(columns={"size": "orders_n"})
    route = study.groupby(["platform", *ZONES], as_index=False).size().rename(columns={"size": "orders_n"})
    for frame, row_type in [(period, "period_distribution"), (route, "route_distribution")]:
        frame["row_type"] = row_type
        frame["share"] = frame["orders_n"] / frame["platform"].map(groups.size())
    return pd.DataFrame(summaries), period, route


def comparison_base(study, minimum):
    """步骤 2：按 C 的起终点、年月和时段，先核门槛，再核各指标的分析样本。"""
    counts = study.groupby([*ROUTE_TIME, "platform"]).size().unstack(fill_value=0)[["Uber", "Lyft"]]
    covered = counts.loc[counts.min(axis=1).ge(minimum)]
    complete = study["money_valid"] & study[[*METRICS, "trip_miles", "trip_minutes"]].notna().all(axis=1)
    valid_counts = (
        study.loc[complete].groupby([*ROUTE_TIME, "platform"]).size().unstack(fill_value=0)
        .reindex(index=covered.index, columns=["Uber", "Lyft"], fill_value=0)[["Uber", "Lyft"]]
    )
    selected = valid_counts.loc[valid_counts.min(axis=1).ge(minimum)]
    ledger = covered.rename(columns={"Uber": "uber_scope_n", "Lyft": "lyft_scope_n"}).join(
        valid_counts.rename(columns={"Uber": "uber_valid_n", "Lyft": "lyft_valid_n"})
    ).reset_index()
    ledger["row_type"] = "stratum_coverage"
    ledger["minimum_per_platform"] = minimum
    ledger["included"] = pd.MultiIndex.from_frame(ledger[ROUTE_TIME]).isin(selected.index)

    route_count = lambda index: index.droplevel(["year_month", "period"]).nunique()
    summary = {
        "row_type": "coverage", "minimum_per_platform": minimum,
        "strata_n": len(covered), "routes_n": route_count(covered.index),
        "uber_scope_n": int(covered["Uber"].sum()), "lyft_scope_n": int(covered["Lyft"].sum()),
        "valid_strata_n": len(selected), "valid_routes_n": route_count(selected.index),
        "uber_valid_n": int(selected["Uber"].sum()), "lyft_valid_n": int(selected["Lyft"].sum()),
    }
    use = study.merge(selected.index.to_frame(index=False), on=ROUTE_TIME, validate="many_to_one")
    return summary, ledger, use.loc[use["sample_id"].isin(study.loc[complete, "sample_id"])].copy()


def group_differences(orders, minimum):
    """组内均值差和 Welch 95% 区间。差值方向为 Uber 减 Lyft。"""
    rows = []
    for group, sample in orders.groupby(ROUTE_TIME, sort=True):
        uber = sample.loc[sample["platform"].eq("Uber")]
        lyft = sample.loc[sample["platform"].eq("Lyft")]
        for metric, (_, unit) in METRICS.items():
            u, l = uber[metric], lyft[metric]
            u_var, l_var = u.var() / len(u), l.var() / len(l)
            variance = u_var + l_var
            if variance:
                df = variance**2 / (u_var**2 / (len(u) - 1) + l_var**2 / (len(l) - 1))
                half_width = t.ppf(.975, df) * np.sqrt(variance)
            else:
                half_width = 0.0
            gap = u.mean() - l.mean()
            rows.append(dict(zip(ROUTE_TIME, group)) | {
                "row_type": "group_difference", "minimum_per_platform": minimum,
                "metric": metric, "unit": unit, "uber_valid_n": len(u), "lyft_valid_n": len(l),
                "uber_mean": u.mean(), "lyft_mean": l.mean(), "uber_minus_lyft": gap,
                "ci95_low": gap - half_width, "ci95_high": gap + half_width,
                "method": "Welch 95% CI",
            })
    return rows


def overall_differences(orders, minimum):
    """步骤 3：对同一批订单做组固定效应对照，再加入里程和载客时长。"""
    rows = []
    if orders.empty:
        return rows
    columns = ["uber", "trip_miles", "trip_minutes", *METRICS]
    work = orders.assign(uber=orders["platform"].eq("Uber").astype(float))
    strata = work.groupby(ROUTE_TIME, sort=False)
    groups = strata.ngroup().to_numpy(dtype=int)
    g = strata.ngroups
    within = work[columns] - strata[columns].transform("mean")
    counts = work["platform"].value_counts()
    for model, predictors in [
        ("route_month_period", ["uber"]),
        ("plus_miles_and_duration", ["uber", "trip_miles", "trip_minutes"]),
    ]:
        x = within[predictors].to_numpy(dtype=float)
        if np.linalg.matrix_rank(x) != x.shape[1]:
            raise ValueError("平台模型的组内解释变量不满秩，无法按手册完成该调整。")
        bread = np.linalg.inv(x.T @ x)
        for metric, (_, unit) in METRICS.items():
            y = within[metric].to_numpy(dtype=float)
            coefficient = bread @ (x.T @ y)
            residual = y - x @ coefficient
            low, high = np.nan, np.nan
            if g > 1:
                scores = np.zeros((g, x.shape[1]))
                np.add.at(scores, groups, x * residual[:, None])
                correction = (g / (g - 1)) * ((len(x) - 1) / (len(x) - g - x.shape[1]))
                covariance = correction * bread @ (scores.T @ scores) @ bread
                radius = t.ppf(.975, g - 1) * np.sqrt(max(0, covariance[0, 0]))
                low, high = coefficient[0] - radius, coefficient[0] + radius
            rows.append({
                "row_type": "overall_difference", "minimum_per_platform": minimum,
                "strata_n": g, "routes_n": work["route"].nunique(), "metric": metric,
                "unit": unit, "uber_valid_n": int(counts["Uber"]), "lyft_valid_n": int(counts["Lyft"]),
                "uber_minus_lyft": coefficient[0], "ci95_low": low, "ci95_high": high,
                "method": model,
            })
    return rows


def fee_and_february(study):
    """步骤 4：全年度收费记录和两年 2 月 1–28 日的共同路线时段。"""
    annual = []
    for year, year_data in study.groupby(study["pickup_datetime"].dt.year):
        for fee in FEE_FIELDS:
            source_has_field = (
                year_data["cbd_field_in_source"] if fee == "cbd_congestion_fee"
                else pd.Series(True, index=year_data.index)
            )
            observed = year_data[fee].where(source_has_field).dropna()
            annual.append({
                "row_type": "annual_fee", "year": year, "fee": fee, "orders_n": len(year_data),
                "field_available_n": int(source_has_field.sum()), "observed_n": len(observed),
                "structural_absence_n": int((~source_has_field).sum()),
                "missing_with_field_n": int(source_has_field.sum()) - len(observed),
                "positive_fee_n": int(observed.gt(0).sum()),
                "positive_share_of_observed": observed.gt(0).mean(),
                "mean_fee_per_observed_order_usd": observed.mean(),
                "positive_fee_amounts_usd": "|".join(f"{val:.2f}" for val in sorted(observed[observed.gt(0)].unique())),
            })

    pickup = study["pickup_datetime"]
    feb = study.loc[pickup.dt.month.eq(2) & pickup.dt.day.between(1, 28)].copy()
    feb["year"] = feb["pickup_datetime"].dt.year
    comparison, pairs = compare_february(feb)
    charged_comparison, charged_pairs = compare_february(feb, charged_only=True)
    return pd.DataFrame(annual), comparison, pairs, charged_comparison, charged_pairs


def compare_february(feb, *, charged_only=False):
    """按相同上下车分区和时段对照两年均值。收费对照的 2025 年仅使用正额 CBD 记录。"""
    valid = feb["money_valid"] & feb["total_without_tip"].notna()
    row_prefix = "feb_charged" if charged_only else "feb"
    in_2025 = feb["year"].eq(2025)
    if charged_only:
        valid &= ~in_2025 | feb["cbd_congestion_fee"].gt(0)
    feb_measures = ["total_without_tip", "driver_pay"]
    strata = [*ZONES, "period"]
    tab = feb.loc[valid].groupby([*strata, "year"]).agg(
        n=("sample_id", "size"),
        **{name: (name, "mean") for name in feb_measures},
    )
    pairs = tab.unstack("year").dropna(subset=[("n", 2024), ("n", 2025)])
    weights = pairs["n"].min(axis=1)
    pair_rows = pairs.index.to_frame(index=False)
    pair_rows["row_type"] = f"{row_prefix}_route_period"
    pair_rows["n_2024"] = pairs["n", 2024].to_numpy()
    pair_rows["n_2025"] = pairs["n", 2025].to_numpy()
    pair_rows["pair_weight"] = weights.to_numpy()

    feb_summary = {
        "row_type": f"{row_prefix}_comparison", "strata_n": len(pairs),
        "routes_n": pairs.index.droplevel("period").nunique(),
        "scope_n_2024": int(feb["year"].eq(2024).sum()), "scope_n_2025": int(feb["year"].eq(2025).sum()),
        "eligible_n_2024": int((feb["year"].eq(2024) & valid).sum()),
        "eligible_n_2025": int((feb["year"].eq(2025) & valid).sum()),
        "n_2024": int(pair_rows["n_2024"].sum()), "n_2025": int(pair_rows["n_2025"].sum()),
    }
    for name in feb_measures:
        avg_2024, avg_2025 = pairs[name, 2024], pairs[name, 2025]
        pair_rows[f"{name}_mean_2024"] = avg_2024.to_numpy()
        pair_rows[f"{name}_mean_2025"] = avg_2025.to_numpy()
        pair_rows[f"{name}_diff_usd"] = (avg_2025 - avg_2024).to_numpy()
        for year, avg in [(2024, avg_2024), (2025, avg_2025)]:
            feb_summary[f"{name}_mean_{year}"] = np.average(avg, weights=weights)
        feb_summary[f"{name}_diff_usd"] = np.average(avg_2025 - avg_2024, weights=weights)

    if charged_only:
        fee_mean_2025 = (
            feb.loc[valid & in_2025].groupby(strata)["cbd_congestion_fee"].mean().reindex(pairs.index)
        )
        pair_rows["cbd_fee_mean_2025_usd"] = fee_mean_2025.to_numpy()
        pair_rows["bill_diff_excluding_cbd_usd"] = (
            pair_rows["total_without_tip_diff_usd"] - pair_rows["cbd_fee_mean_2025_usd"]
        )
        feb_summary["cbd_fee_mean_2025_usd"] = np.average(fee_mean_2025, weights=weights)
        feb_summary["bill_diff_excluding_cbd_usd"] = (
            feb_summary["total_without_tip_diff_usd"] - feb_summary["cbd_fee_mean_2025_usd"]
        )
    return feb_summary, pair_rows


def write_platform_reading_table(study, output):
    """表 1 使用未记录任一拥堵费的订单，每个达到门槛的组只写一行。"""
    no_cbd_fee = ~study["cbd_field_in_source"] | study["cbd_congestion_fee"].eq(0)
    no_fee = study.loc[study["congestion_surcharge"].eq(0) & no_cbd_fee]
    print(f"表 1 未收拥堵费的五区订单 {len(no_fee):,} 单。", flush=True)

    selected_by_minimum = {}
    for minimum in (10, 5):
        coverage, _, orders = comparison_base(no_fee, minimum)
        selected_by_minimum[minimum] = orders
        print(
            f"每平台至少 {minimum} 单，进入比较 {coverage['valid_strata_n']:,} 组、"
            f"{coverage['valid_routes_n']:,} 条路线，Uber {coverage['uber_valid_n']:,} 单、"
            f"Lyft {coverage['lyft_valid_n']:,} 单。",
            flush=True,
        )
        for row in overall_differences(orders, minimum):
            if row["method"] == "plus_miles_and_duration":
                label, unit = METRICS[row["metric"]]
                print(
                    f"  控制里程和载客时长后的{label}差 {row['uber_minus_lyft']:+.2f} {unit}，"
                    f"95% 区间 [{row['ci95_low']:+.2f}, {row['ci95_high']:+.2f}]。",
                    flush=True,
                )

    stats = selected_by_minimum[5].groupby([*ROUTE_TIME, "platform"]).agg(
        n=("sample_id", "size"), fare=("base_passenger_fare", "mean"), pay=("driver_pay", "mean"),
    ).unstack("platform").reindex(columns=pd.MultiIndex.from_product(
        [["n", "fare", "pay"], ["Uber", "Lyft"]], names=[None, "platform"]
    ))
    main_groups = pd.MultiIndex.from_frame(selected_by_minimum[10][ROUTE_TIME].drop_duplicates())
    frame = stats.index.to_frame(index=False).rename(columns=dict(zip(ROUTE_TIME, ["上车区ID", "下车区ID", "年月", "时段"])))
    frame["时段"] = frame["时段"].map(PERIOD_LABELS)
    frame["门槛"] = np.where(stats.index.isin(main_groups), "主比较（各至少10单）", "仅复核（各至少5单）")
    frame["Uber订单数"] = stats["n", "Uber"].to_numpy()
    frame["Lyft订单数"] = stats["n", "Lyft"].to_numpy()
    for measure, title in [("fare", "基础车费"), ("pay", "司机报酬")]:
        uber, lyft = stats[measure, "Uber"], stats[measure, "Lyft"]
        frame[f"Uber{title}（美元）"] = uber.to_numpy()
        frame[f"Lyft{title}（美元）"] = lyft.to_numpy()
        frame[f"{title}差：Uber减Lyft（美元）"] = (uber - lyft).to_numpy()
    frame = frame.sort_values(["门槛", "年月", "上车区ID", "下车区ID", "时段"])
    frame.to_csv(output, index=False, encoding="utf-8-sig", float_format="%.4f")


def write_charged_reading_table(summary, pairs, output):
    """表 2 首行给两年加权结果，其余每行对应一个共同路线时段。"""
    columns = {
        "PULocationID": "上车区ID",
        "DOLocationID": "下车区ID",
        "period": "时段",
        "n_2024": "2024订单数",
        "n_2025": "2025收费订单数",
        "pair_weight": "汇总权重",
        "total_without_tip_mean_2024": "2024乘客支出（美元）",
        "total_without_tip_mean_2025": "2025乘客支出（美元）",
        "total_without_tip_diff_usd": "乘客支出差：2025减2024（美元）",
        "cbd_fee_mean_2025_usd": "其中MTA收费（美元）",
        "driver_pay_mean_2024": "2024司机报酬（美元）",
        "driver_pay_mean_2025": "2025司机报酬（美元）",
        "driver_pay_diff_usd": "司机报酬差：2025减2024（美元）",
    }
    detail = pairs[list(columns)].copy()
    detail["period"] = detail["period"].map(PERIOD_LABELS)
    first = summary | {"period": "总体（共同组加权）", "pair_weight": int(pairs["pair_weight"].sum())}
    frame = pd.concat([pd.DataFrame([first]), detail], ignore_index=True).reindex(columns=list(columns))
    for column in [*ZONES, "n_2024", "n_2025", "pair_weight"]:
        frame[column] = frame[column].astype("Int64")
    frame.rename(columns=columns).to_csv(
        output, index=False, encoding="utf-8-sig", float_format="%.4f"
    )


def write_table(frame, output):
    frame.insert(0, "sample_version", VERSION)
    for column in frame.columns:
        if column.endswith("_n") or column in [*ZONES, "year", "minimum_per_platform", "pair_weight",
                                              "scope_n_2024", "scope_n_2025", "eligible_n_2024", "eligible_n_2025",
                                              "n_2024", "n_2025"]:
            frame[column] = frame[column].astype("Int64")
    frame.to_csv(output, index=False, encoding="utf-8-sig", float_format="%.10g")


def configure_plot_font():
    chinese = ["Microsoft YaHei", "Noto Sans CJK SC", "SimHei", "PingFang SC"]
    available = {font.name for font in font_manager.fontManager.ttflist}
    font = next((name for name in chinese if name in available), None)
    if font is None:
        raise RuntimeError("请安装微软雅黑、思源黑体或黑体后重新生成中文图。")
    plt.rcParams.update({"font.family": font, "axes.unicode_minus": False, "font.size": 11})


def plot_platform(overall, output):
    colors = {10: "#005b70", 5: "#b96221"}
    configure_plot_font()
    fig, axes = plt.subplots(1, 3, figsize=(12, 4.35))
    fig.patch.set_facecolor("#f3f7f8")
    fig.text(.07, .91, "可比订单中的 Uber 与 Lyft 差异", fontsize=22, weight="bold", color="#162c39")
    fig.text(.07, .82, "同起终点、年月和时段，已控制里程与载客时长", color="#334c58")
    fig.text(.07, .11, "横轴为 Uber 减 Lyft，线段为按分组聚类的 95% 区间。", color="#334c58")
    fig.text(.07, .055, "样本为 2024–2025 年纽约五区，差异对应通过门槛的组。", color="#334c58")
    adjusted = [row for row in overall if row["method"] == "plus_miles_and_duration"]
    for ax, (metric, (label, unit)) in zip(axes, METRICS.items()):
        ax.set_facecolor("#f3f7f8")
        ax.axvline(0, linewidth=1, color="#6b8593", linestyle="--", zorder=1)
        ax.set_title(label, loc="left", fontsize=13, pad=12, color="#162c39")
        ax.set_xlabel(unit, color="#334c58", labelpad=6)
        ax.set_ylim(-.5, 1.5)
        ax.set_yticks([1, 0], ["每家 ≥10 单", "每家 ≥5 单"] if ax is axes[0] else ["", ""])
        ax.tick_params(axis="y", length=0, pad=7)
        ax.spines[["top", "right", "left"]].set_visible(False)
        ax.spines["bottom"].set_color("#9ab0b9")
        for row in adjusted:
            if row["metric"] != metric:
                continue
            cutoff = row["minimum_per_platform"]
            y = int(cutoff == 10)
            point, low, high = (row[k] for k in ["uber_minus_lyft", "ci95_low", "ci95_high"])
            color = colors[cutoff]
            ax.errorbar(
                point, y, xerr=[[max(0, point - low)], [max(0, high - point)]],
                marker="o", color=color, capsize=5, elinewidth=2.4, zorder=3,
            )
            ax.annotate(f"{point:+.2f}", (point, y), xytext=(0, 11), textcoords="offset points",
                        ha="center", color=color, fontsize=10)
        ax.margins(x=.17)
    fig.subplots_adjust(left=.155, right=.965, bottom=.30, top=.65, wspace=.36)
    fig.savefig(output, dpi=180, facecolor=fig.get_facecolor())
    plt.close(fig)


def plot_charged_fees(summary, output):
    configure_plot_font()
    labels = ["乘客估算支出差", "其中 MTA 收费", "司机报酬差"]
    values = [summary["total_without_tip_diff_usd"], summary["cbd_fee_mean_2025_usd"], summary["driver_pay_diff_usd"]]
    colors = ["#005b70", "#5a8597", "#b96221"]
    fig, ax = plt.subplots(figsize=(10.1, 5))
    fig.patch.set_facecolor("#f3f7f8")
    ax.set_facecolor("#f3f7f8")
    fig.text(.07, .91, "有 MTA 收费的订单，乘客和司机各变化多少", fontsize=19, weight="bold", color="#162c39")
    fig.text(.07, .83, "2025 年收费订单与 2024 年同路线、同时段对照", color="#334c58")
    fig.text(
        .07, .09,
        f"两年均取 2 月 1–28 日。按 {summary['strata_n']:,} 个共同路线时段组加权，乘客支出不含小费。",
        color="#334c58",
    )
    ax.barh([2, 1, 0], values, height=.52, color=colors)
    ax.axvline(0, color="#9ab0b9", linewidth=1)
    ax.set_axisbelow(True)
    ax.xaxis.grid(True, color="#d5e0e4", linewidth=.7)
    ax.set_yticks([2, 1, 0], labels)
    ax.tick_params(axis="y", length=0, pad=9, labelcolor="#162c39")
    ax.tick_params(axis="x", colors="#334c58")
    ax.set_xlabel("每单变化（美元，2025 年减 2024 年）", labelpad=7, color="#334c58")
    ax.spines[["top", "right", "left"]].set_visible(False)
    ax.spines["bottom"].set_color("#9ab0b9")
    ax.margins(x=.20)
    for y, value, color in zip([2, 1, 0], values, colors):
        ax.annotate(
            f"{value:+.2f}", (value, y), xytext=(7 if value >= 0 else -7, 0),
            textcoords="offset points", va="center", ha="left" if value >= 0 else "right",
            weight="bold", color=color,
        )
    fig.subplots_adjust(left=.24, right=.95, bottom=.23, top=.74)
    fig.savefig(output, dpi=180, facecolor=fig.get_facecolor())
    plt.close(fig)


def write_platform_total(study, output):
    overview, period, route = platform_distribution(study)
    coverages, ledgers, selected = [], [], {}
    for minimum in (10, 5):
        coverage, ledger, orders = comparison_base(study, minimum)
        coverages.append(coverage)
        ledgers.append(ledger)
        selected[minimum] = orders
        print(
            f"每家至少 {minimum} 单，金额核对后保留 {coverage['valid_strata_n']:,} 组，"
            f"Uber {coverage['uber_valid_n']:,} 单、Lyft {coverage['lyft_valid_n']:,} 单。",
            flush=True,
        )

    within, overall = [], []
    for minimum, orders in selected.items():
        within.extend(group_differences(orders, minimum))
        overall.extend(overall_differences(orders, minimum))
    platform = pd.concat(
        [overview, period, pd.DataFrame(coverages), pd.DataFrame(overall),
         *ledgers, pd.DataFrame(within), route],
        ignore_index=True,
    )
    write_table(platform, output)


def write_fees_total(study, output):
    annual, feb, pairs, charged_feb, charged_pairs = fee_and_february(study)
    fees = pd.concat([annual, pd.DataFrame([feb]), pairs, pd.DataFrame([charged_feb]), charged_pairs], ignore_index=True)
    write_table(fees, output)


def read_result_groups(path, input_step):
    if not path.is_file():
        raise FileNotFoundError(f"缺少 {path.name}，请先运行 {input_step}。")
    result = pd.read_csv(path, low_memory=False).convert_dtypes()
    if result.empty or not result["sample_version"].eq(VERSION).fillna(False).all():
        raise ValueError(f"{path.name} 的记录或样本版本有误，请重新运行 {input_step}。")
    return result.groupby("row_type", sort=False)


def main():
    filenames = {
        "platform-total": "platform_route_comparison.csv",
        "platform-table": "表1_未收拥堵费_平台对比.csv",
        "platform-chart": "platform_route_comparison.png",
        "fees-total": "cbd_fee_check.csv",
        "fees-table": "表2_MTA拥堵收费_2月同期对比.csv",
        "fees-chart": "cbd_fee_comparison.png",
    }
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("step", choices=filenames, help="每次选择一项，运行顺序见 README.md。")
    step = parser.parse_args().step
    root = Path.cwd()
    delivery = root / OUTPUT_DIR
    delivery.mkdir(exist_ok=True)
    output = delivery / filenames[step]
    platform_path = delivery / filenames["platform-total"]
    fees_path = delivery / filenames["fees-total"]
    study_writers = {
        "platform-total": write_platform_total,
        "platform-table": write_platform_reading_table,
        "fees-total": write_fees_total,
    }

    try:
        if step in study_writers:
            study, joined_n = read_orders(root)
            print(f"版本 {VERSION}，关联 {joined_n:,} 条，五区主样本 {len(study):,} 条。", flush=True)
            study_writers[step](study, output)
        elif step == "platform-chart":
            platform = read_result_groups(platform_path, "platform-total")
            plot_platform(platform.get_group("overall_difference").to_dict("records"), output)
        else:
            fees = read_result_groups(fees_path, "fees-total")
            charged, = fees.get_group("feb_charged_comparison").to_dict("records")
            if step == "fees-table":
                write_charged_reading_table(charged, fees.get_group("feb_charged_route_period"), output)
            else:
                plot_charged_fees(charged, output)
    except (FileNotFoundError, ValueError) as exc:
        parser.exit(1, f"{exc}\n")
    print(f"已生成 {output.relative_to(root)}", flush=True)


if __name__ == "__main__":
    main()
