# D 组｜天气、节假日与纽约网约车等待时间

2024 年 1 月至 2025 年 12 月的五区网约车样本中，有可测降水的订单等待更久。按上车区、星期、时段和年月调整后，等待中位数相差 **0.48 分钟**，第 90 百分位相差 **1.22 分钟**，等待至少 10 分钟的比例相差 **2.80 个百分点**。

## 数据和匹配

- 使用 A 组 `pilot_v1_0p1pct` 样本及 C 组 `c-geo-time-v1` 的 `trip_geo_time_b_checked.parquet`。逐单交付保留全部 483,060 条，A、C、D 的主键和样本版本逐单一致。等待比较使用 C 的主分析口径，即 A 初筛通过、上下车都在纽约五区的 450,011 条订单。按 C 的有效标记筛出 445,557 条有效等待记录。 [A 组试跑样本](https://github.com/weiyi-gh/nyc-tlc-rideshare-2024-2025/releases/tag/a-sample-pilot-v1) · [C 组发布](https://github.com/weiyi-gh/nyc-tlc-rideshare-2024-2025/releases/tag/c-geo-time-v1)
- 在出租车分区边界的原投影坐标系内，按各上车区面积质心到气象站的直线距离选择最近的 NYC、LGA、JFK 或 EWR。用 C 组请求 UTC 时间取该站此前最近、相差至多 60 分钟的一条观测，包含同一时刻。每单使用一条观测，同小时报告不累加。保留请求和上车时间的夏令时不确定标记。请求 UTC 不确定的订单保留为未匹配。 [TLC 分区及订单资料](https://www.nyc.gov/site/tlc/about/tlc-trip-record-data.page) · [IEM ASOS 数据说明](https://mesonet.agron.iastate.edu/request/download.phtml?network=NY_ASOS)
- `p01i` 单位为英寸，代表测站最近计量时段的降水。保留 `M`（缺失）、`T`（微量）、数值零及正值。主比较用正值对比数值零，敏感性分析把微量归入降水。节假日表仅保留 `Scope=Federal`，清理日期脚注后按纽约当地上车日期匹配，共 22 个唯一日期。 [OPM 联邦节假日日历](https://www.opm.gov/policy-data-oversight/pay-leave/federal-holidays/)

## 匹配覆盖与验收

五区主分析样本中，449,106 条匹配天气，占 99.80%。449,097 条降水记录可用，占主样本 99.80%，占已匹配订单 99.998%。905 条未匹配，其中 138 条请求时间有夏令时歧义，767 条的最近站在过去 60 分钟内没有观测。已匹配订单的时间差中位数为 27.6 分钟，最大为 60 分钟。月度匹配率为 98.55%–100%，最低月份为 2025 年 2 月。代码重新核算了 C 组逐单 UTC 和等待有效标记，并用独立的时间索引检查了每个可匹配订单选中的观测。

## 等待时间比较

| 组间比较 | 方法 | 对照组订单 | 比较组订单 | 等待中位数差（分钟） | P90 差（分钟） | 等待至少 10 分钟比例差（百分点） |
|---|---|---:|---:|---:|---:|---:|
| 可测降水减零降水 | 未调整 | 386,473 | 31,820 | +0.48 | +1.25 | +2.83 |
| 可测降水减零降水 | 分层加权 | 116,009 | 30,015 | +0.48 | +1.22 | +2.80 |
| 可测或微量降水减零降水 | 分层加权 | 171,697 | 54,876 | +0.35 | +0.88 | +1.95 |
| 联邦节假日减非节假日 | 未调整 | 433,795 | 11,762 | +0.27 | +1.00 | +2.33 |
| 联邦节假日减非节假日 | 分层加权 | 23,115 | 10,627 | +0.30 | +0.92 | +2.12 |

各层由上车区、星期、C 组时段和纽约当地上车年月共同确定。调整时保留两组均有订单的分层。每笔订单权重为该层对方组订单数除以两组合计订单数，使两组各层的加权总数相同。中位数与 P90 取累计权重首次达到 50% 和 90% 的等待值，长等待比例为等待至少 10 分钟的加权占比。

可测降水比较保留 16,914 个分层，零降水与可测降水订单分别保留 30.02% 和 94.33%。调整后，零降水与可测降水组的等待中位数分别为 3.92 和 4.40 分钟，P90 为 7.93 和 9.15 分钟，长等待比例为 4.84% 和 7.63%。上表差值由原精度计算。微量降水纳入后，三项差值仍为正。

节假日比较纳入所有等待有效且日历有效的订单。调整后保留 6,025 个分层，非节假日与节假日订单分别保留 5.33% 和 90.35%。分层加权结果对应两组有可比订单的范围。降水与节假日的差值反映样本内关联，供需、特殊活动、路况和站点观测误差仍可能影响比较。

## 交付与复现

| 文件 | 用途 |
|---|---|
| `trip_weather_calendar.parquet` | A、B 合并用逐单表，以 `sample_id` 和 `sample_version` 一对一左关联 |
| [weather_match_monthly.csv](weather_match_monthly.csv) | 五区主样本的 24 个月和总体匹配率、降水有效率、分类计数与时间差 |
| [weather_wait_summary.csv](weather_wait_summary.csv) | 三组比较的样本量、分层数、组内保留率、加权后有效样本量及等待指标 |
| [weather_wait_comparison.png](weather_wait_comparison.png) | 可用于报告与汇报的等待对照图 |
| [zone_station_lookup.csv](zone_station_lookup.csv) 和 [verification.json](verification.json) | 上车区到最近站的映射及逐单验收结果 |

完整 ZIP 包含逐单表、代码、报告、汇总表和图。[下载 D 组完整 ZIP](https://github.com/weiyi-gh/nyc-tlc-rideshare-2024-2025/releases/download/d-weather-calendar-v1/D_weather_calendar_v1.zip)

逐单表中的 `weather_station` 是分区分配的最近站，是否实际匹配看 `weather_matched`。用 `weather_match_status` 追查未匹配原因，用 `precip_status` 保留 `zero`、`trace`、`measurable`、`missing`、`unmatched` 五种状态。基础模型需要天气可用样本时，可用 `weather_matched`。含降水变量的模型再按 `precip_record_valid` 或对应降水口径限定样本，并在同一批订单上比较加入天气前后的结果。降水二值列在观测缺失和未匹配时为空。联邦节假日字段为 `is_federal_holiday`、`holiday_name`、`holiday_calendar_valid`。

从仓库根目录运行。主要依赖已在 [requirements.txt](requirements.txt) 中列出，本次使用 Python 3.14。输入文件默认位于仓库的 `outputs/a-sample-pilot-v1`、`outputs/c-geo-time-v1` 和 `outputs/NYC_TLC_2024_2025_raw/auxiliary`，也可通过脚本参数指定。

```powershell
python -m pip install -r D_weather_calendar/requirements.txt
python D_weather_calendar/build_weather_calendar.py
python D_weather_calendar/analyze_weather_wait.py
```

## 汇报要点

1. 先说明按上车区选最近站，再按请求 UTC 向前匹配至多 60 分钟。五区样本匹配率为 99.80%。
2. 用对照图讲可测降水。调整后中位数多约半分钟，P90 多 1.22 分钟，较长等待的差异更明显。
3. 节假日另作比较。调整后 P90 多约 0.92 分钟，结果对应具备可比订单的分层。
