# 同学 E · 平台差异与拥堵收费

在相似路线和时段比较 Uber 与 Lyft 的基础车费、司机报酬和报酬占比，并用 2024、2025 年各自的 **2 月 1–28 日**对照不含小费的估算支出和司机报酬。全年收费表覆盖纽约当地时间 2024 年 1 月至 2025 年 12 月。[实验手册 E 部分](../纽约网约车实验手册（小组执行版）.docx)

[表 1 · 未收拥堵费的平台对比](表1_未收拥堵费_平台对比.csv) · [表 2 · MTA 收费订单的 2 月同期对比](表2_MTA拥堵收费_2月同期对比.csv) · [拥堵收费图](cbd_fee_comparison.png)

## 1. 从哪里拿数据

| 输入文件 | 从中读取什么 |
| --- | --- |
| [A 的 `trip_sample.parquet`](../A_nyc-tlc-a-sample-pilot-v1/trip_sample.parquet) | 全组订单编号 `sample_id`、样本版本、平台代码、纽约当地上车时间、下车时间和服务类型标记。`HV0003` 对应 Uber，`HV0005` 对应 Lyft。 |
| [B 的 `trip_fares.parquet`](../B_1.0/trip_fares.parquet) | 基础车费 `base_passenger_fare`、司机报酬 `driver_pay`、报酬占比 `pay_ratio`、不含小费的估算支出 `total_without_tip` 和 B 的有效标记。 |
| [B 随交付提供的 `trip_sample.parquet`](../B_1.0/trip_sample.parquet) | B 的费用源表。用原始 `congestion_surcharge`、`cbd_congestion_fee` 做收费统计，并用 `tolls`、`bcf`、`sales_tax`、`airport_fee` 等分项核对账单。此文件与 A 样本的 SHA-256 完全相同。 |
| [C 的完整 ZIP](../C_时段、区域与订单效率（已完成）.zip) | 脚本读取包内的 `trip_geo_time_b_checked.parquet`，取上车区、下车区、路线、年月、时段、里程、载客时长和五区范围标记。 |
| TLC 官方资料 | 核对平台代码、基础车费和司机报酬字段，并区分纽约州拥堵附加费和 2025 年 1 月 5 日起实施的 MTA 拥堵费。[订单字段字典](https://www.nyc.gov/assets/tlc/downloads/pdf/data_dictionary_trip_records_hvfhs.pdf) · [TLC 新收费公告](https://www.nyc.gov/assets/tlc/downloads/pdf/industry-notices/industry_notice_24_10_english.pdf) |

输入沿用作业根目录当前结构。A 和 B 使用已解压的文件夹，C 保持为 ZIP，脚本直接读包内的逐单表。

## 2. 从 A、B、C 的交付开始

把 `e_platform_cbd.py` 放到含 A、B 和 C 交付的目录，与 `A_nyc-tlc-a-sample-pilot-v1`、`B_1.0` 和 C 的 ZIP 同级。在这个目录打开 PowerShell，准备 Python 3.13 环境。第一步会创建 `E_平台差异与拥堵收费` 文件夹，后面的结果也放在这里。 [下载或打开处理脚本](e_platform_cbd.py)

```powershell
py -3.13 -m venv .venv-e
$ePython = ".\.venv-e\Scripts\python.exe"
& $ePython -m pip install "pandas==3.0.3" "pyarrow==26.0.1" "numpy==2.5.5" "scipy==1.18.1" "matplotlib==3.11.2"
```

在同一个 PowerShell 窗口按下面的顺序运行。每一步生成一个文件，可以看完当前结果再做下一步。

### 1. 平台比较总表

```powershell
& $ePython .\e_platform_cbd.py platform-total
```

`read_orders()` 关联 A、B、C 并校验订单键，`write_platform_total()` 按上下车区、年月和时段找两家都有足够订单的组，输出平台分布、订单数、组内均值差和控制里程、时长后的差值。打开 `platform_route_comparison.csv`，筛 `row_type = coverage`，可核对每家至少 10 单时进入比较的是 19 组、675 单。

### 2. 表 1：未收拥堵费的平台对比

```powershell
& $ePython .\e_platform_cbd.py platform-table
```

`write_platform_reading_table()` 从 A、B、C 的订单中取未收两项拥堵费的记录，再按两档门槛逐组比较车费和报酬。打开 `表1_未收拥堵费_平台对比.csv`，一行就是一个组。表里有 278 组，其中 19 组标记为主比较。

### 3. 平台差异图

```powershell
& $ePython .\e_platform_cbd.py platform-chart
```

`plot_platform()` 读取第 1 步总表中控制里程和载客时长的汇总结果，生成 `platform_route_comparison.png`。图上的三个指标分别是基础车费、司机报酬、报酬占基础车费的比例。

### 4. 拥堵费和同期账单总表

```powershell
& $ePython .\e_platform_cbd.py fees-total
```

`write_fees_total()` 用 A、B、C 的逐单数据按年统计两项拥堵费，再比较 2024、2025 年各自的 2 月 1–28 日。打开 `cbd_fee_check.csv`，用 `annual_fee` 查年度收费记录，用 `feb_comparison` 和 `feb_charged_comparison` 查两种同期对照结果。

### 5. 表 2：MTA 收费订单的 2 月同期对照

```powershell
& $ePython .\e_platform_cbd.py fees-table
```

`write_charged_reading_table()` 从第 4 步总表提取 2025 年收取 MTA 拥堵费的订单及其 2024 年同期对照。打开 `表2_MTA拥堵收费_2月同期对比.csv`，首行是加权汇总，下面 1,754 行可以逐组核对两年的订单数、乘客账单和司机报酬。

### 6. 拥堵收费图

```powershell
& $ePython .\e_platform_cbd.py fees-chart
```

`plot_charged_fees()` 读取第 4 步总表的收费订单同期汇总，生成 `cbd_fee_comparison.png`。图里的乘客支出差 **3.60 美元**、其中 MTA 收费 **1.50 美元**、司机报酬差 **0.20 美元**都可以在表 2 首行核对。

## 3. 计算方法和核对口径

### 核对和关联 A、B、C

1. `read_orders()` 检查每张逐单表的 `sample_id` 唯一、无空值，订单键与 A 完全一致。全组版本为 `pilot_v1_0p1pct`。B 费用表无版本列，因此核对 B 随包源表与 A 的哈希，再验证订单键和共有字段。关联前后均为 **483,060 条**。
2. 用纽约当地上车时间限定 2024–2025 年，保留 Uber、Lyft，要求 `shared_match_flag = N`、`access_a_ride_flag = N`、下车时间有值，且上下车分区都在纽约五区。复核 A 的候选标记与 C 的五区标记后，得到 **450,011 条**五区主样本。
3. 对照 B、C 的上下车代码、里程、载客时长和 B 有效标记。用源字段核对 `pay_ratio = driver_pay ÷ base_passenger_fare`，并重算 B 的不含小费支出。

不含小费支出按**基础车费 + 过路费 + Black Car Fund 收费 + 销售税 + 纽约州拥堵附加费 + 机场费 + MTA 拥堵费**核对。2024 年源文件未设 MTA 拥堵费字段，原列保留为空，核对合计时政策前该项按 0 计。已设字段的实际缺失保留为空，必要分项缺失时合计也留空。

### 步骤 1｜识别平台和查看订单分布

`platform_distribution()` 按平台统计订单量、里程分布、路线分布和时段分布。路线由一对**有方向的上下车分区代码**确定。时段使用 C 表按纽约当地上车时间已生成的 `period`。

| 时段值 | 对应范围 |
| --- | --- |
| `peak` | 周一至周五 07:00–09:59、16:00–18:59 |
| `offpeak` | 周一至周五 10:00–15:59 |
| `other` | 其余时间，含周末 |

### 步骤 2｜找出两家平台都能比较的组

`comparison_base()` 以 **上车区 × 下车区 × 年月 × 时段**分组。先按每家至少 **10 单**筛选主分析组，再以每家至少 **5 单**复核。门槛逐平台检查，例如 Uber 有 20 单、Lyft 有 4 单的组仍保留在分布统计中。

先记录五区底表里满足门槛的组数、路线数及各平台订单数。金额比较另按手册 B 的口径要求基础车费在 **1–500 美元**、司机报酬**大于 0 且至多 500 美元**，并要求比较指标、里程和载客时长有值。筛完后按同一门槛再次检查两家样本量，记录实际进入比较的组数和订单数。

### 步骤 3｜比较同类订单

- `group_differences()` 在每个入选组内对两家分别求均值，用 **Uber 均值减 Lyft 均值**。比较基础车费、司机报酬和逐单报酬占比，逐组区间用 Welch 95% 置信区间。金额差以美元计，报酬占比差以百分点计。
- `overall_differences()` 在同一批订单上跑两种汇总模型。`route_month_period` 用路线、年月和时段的组固定效应，让比较发生在各组内部。`plus_miles_and_duration` 再加入行程里程和载客时长，因为即使上下车分区一样，两笔订单也可能开得远近不同、耗时不同。汇总的 95% 区间按路线 × 年月 × 时段组聚类计算。
- 以 `76 → 76`、`2024-02`、`other` 为例，Uber 的 19 单基础车费合计 196.87 美元，Lyft 的 14 单合计 143.86 美元。两家逐单均值之差为 `196.87 ÷ 19 − 143.86 ÷ 14 ≈ +0.0859` 美元。这个数可在 `group_difference` 中查到。全部可比组控制里程和时长后的估计则在 `overall_difference` 中。

### 步骤 4｜统计两项拥堵费和两年同期账单

- `fee_and_february()` 先在五区主样本里按上车年份统计 `congestion_surcharge` 和 `cbd_congestion_fee`。`positive_fee_n` 是该费用大于 0 的订单数。收费记录占比以**该收费项有金额记录的订单数**为分母，记录为 0 的订单也进入分母。2024 年 MTA 字段未设，收费记录占比留空。
- 同期比较只取**两年各自的 2 月 1–28 日**。核对金额条件与 B 的不含小费合计后，保留两年都有订单的同一**有方向路线 × C 时段**。每组分别算各年的不含小费支出均值和司机报酬均值，差值方向为 **2025 年减 2024 年**。
- 汇总两年差异时，每组用两年中较小的订单数作为权重。例如 `76 → 76`、`other` 组在 2024 年有 33 单，2025 年有 32 单，权重就是 **32**。这样，两年综合均值使用同一组权重，订单较多的一年在该组里不会获得更高的权重。
- 另用同一方法查看实际有 MTA 拥堵费记录的订单。2025 年只保留 `cbd_congestion_fee > 0` 的订单，2024 年使用同一上下车分区和时段的可用订单作对照。计算两年账单和司机报酬差，再从账单差中扣除 2025 年实际列示的 MTA 分项，查看其他账单分项合计变化了多少。

### 生成和核对交付文件

先检查关联前后行数、版本和主键，再对照两档门槛下的分组数和平台订单数。最后核对年度收费的分母、2 月同期窗口、组权重及图上的估计值。CSV 采用 UTF-8 BOM 编码。用 Excel 看总表可按 `row_type` 筛选，简表可直接按中文列名筛选。`year_month` 或「年月」导入时可设为文本，以保留 `2024-02` 这类格式。

## 4. 每个交付文件怎么看

### 先读两张简表

**表 1｜未收拥堵费的订单，Uber 和 Lyft 相差多少。** 纽约州拥堵附加费要求为 0。2025 年同时要求 MTA 拥堵费为 0，2024 年按该收费尚未实施处理。这里按账单是否收取拥堵费识别订单，实际道路拥堵程度需要车速或轨迹数据。

每行是一组「上车区 ID × 下车区 ID × 年月 × 时段」。「门槛」标明「主比较（各至少10单）」或「仅复核（各至少5单）」，同一个组只出现一次。先看 Uber 与 Lyft 各有多少单，再看两家的平均基础车费、平均司机报酬和 **Uber 减 Lyft** 的差值。例如筛选 `76 → 76`、`2024-02`、「其他」，可看到 **19 单 Uber、14 单 Lyft**，组内车费差 **+0.0859 美元**，司机报酬差 **+1.4244 美元**。控制里程和时长后的汇总结果见第 5 节和脚本运行输出。 [打开表 1](表1_未收拥堵费_平台对比.csv)

**表 2｜有 MTA 收费的订单，两年同期账单相差多少。** 两年均取 2 月 1–28 日。2025 年只纳入确实记录了 MTA 拥堵费的订单，2024 年取相同上下车区和时段的可用订单。第一行是「总体（共同组加权）」，往下每行是一个共同路线时段组。

每行列出两年的订单数、不含小费的乘客支出均值和司机报酬均值。差值统一用 **2025 年减 2024 年**。「其中 MTA 收费」是账单中的一项。「汇总权重」取该组两年订单数较小的一个，总体行显示各组权重之和。两张简表金额使用未圆整的均值算差，显示到四位小数。 [打开表 2](表2_MTA拥堵收费_2月同期对比.csv)

### `platform_route_comparison.csv`

用于回答「有多少订单能比较」「在相似路线和时段内，两家基础车费和司机报酬差多少」。各行共用 `sample_version`，先按 `row_type` 找到需要的记录。空白单元格表示该行类型不使用此字段。

| `row_type` | 字段与读法 |
| --- | --- |
| `platform_profile` | `platform` 为平台，`orders_n` 为订单数，`share` 为该平台占五区主样本的比例。`routes_n` 为有方向路线数。`miles_p25`、`miles_median`、`miles_p75` 是里程的第 25、50、75 百分位，单位为英里。`miles_missing_n` 是里程缺失数。 |
| `period_distribution` | 用 `platform`、`period`、`orders_n` 看每家在各时段的订单数。`share` 在此处以该平台五区订单总数为分母。 |
| `route_distribution` | `PULocationID`、`DOLocationID` 是起点、终点的 TLC 分区代码。`orders_n` 为该平台在该路线的订单数，`share` 是其占该平台五区订单的比例。 |
| `coverage` | `minimum_per_platform` 是每家平台的最低订单数。`strata_n`、`routes_n` 是五区底表满足门槛的组数和路线数。`valid_strata_n`、`valid_routes_n` 是核对金额和字段后实际保留的组数和路线数。`uber_scope_n`、`lyft_scope_n` 为初次达到门槛的订单数，`uber_valid_n`、`lyft_valid_n` 为实际进入比较的订单数。 |
| `stratum_coverage` | 逐组查看 `PULocationID`、`DOLocationID`、`year_month`、`period` 与两家筛选前后的订单数。`included` 为真表示金额和字段核对后，该组仍满足每家平台的门槛。 |
| `group_difference` | `metric` 为基础车费 `base_passenger_fare`、司机报酬 `driver_pay` 或报酬占比 `pay_ratio_pct`。`uber_mean`、`lyft_mean` 是组内均值，`uber_minus_lyft` 为两者之差。`unit` 给出美元或百分点，`ci95_low`、`ci95_high` 为区间下限和上限。`method` 记录区间算法。 |
| `overall_difference` | 看所有符合该门槛的组的汇总差值、区间、平台样本数、路线数和组数。`method = route_month_period` 只控制组别，`method = plus_miles_and_duration` 还控制里程和载客时长。 |

快速定位主结果时筛选 `row_type = overall_difference`、`minimum_per_platform = 10`、`method = plus_miles_and_duration`。这三行对应平台图每个指标的 10 单结果。 [打开平台结果表](platform_route_comparison.csv)

### `cbd_fee_check.csv`

用于回答「两项拥堵费各有多少收费记录」「两年同期可比路线时段的账单和司机报酬差多少」。各行共用 `sample_version`。在有收费比例的行中，例如 `0.3330` 表示约 **33.30%**。

| `row_type` | 字段与读法 |
| --- | --- |
| `annual_fee` | `year` 是上车年份，`fee` 是费用字段，`orders_n` 是该年五区订单数。`field_available_n` 为源表设有该列的订单数，`observed_n` 为实际有记录的订单数，`structural_absence_n` 为源表未设字段的订单数，`missing_with_field_n` 为源表设字段但缺值的订单数。`positive_fee_n` 为正额收费记录数，`positive_share_of_observed` 为其占有值订单的比例。`mean_fee_per_observed_order_usd` 是有值订单每单平均费用，含零值。`positive_fee_amounts_usd` 列出样本中实际出现的正额金额，以竖线分隔。 |
| `feb_route_period` | `PULocationID`、`DOLocationID`、`period` 定位共同组。`n_2024`、`n_2025` 是该组各年订单数，`pair_weight` 为两者较小值。`total_without_tip_mean_2024` 和 `total_without_tip_mean_2025` 为该组各年不含小费支出均值，`total_without_tip_diff_usd` 为 2025 年减 2024 年。`driver_pay_mean_2024`、`driver_pay_mean_2025` 和 `driver_pay_diff_usd` 用同样方式记录司机报酬。 |
| `feb_comparison` | `scope_n_2024`、`scope_n_2025` 为两个日期窗口的五区订单数，`eligible_n_2024`、`eligible_n_2025` 是核对金额和账单字段后各年可用的订单数。`strata_n`、`routes_n` 为两年共有的组数和路线数，`n_2024`、`n_2025` 为这些组内各年保留的总订单数。账单和报酬的均值与差值采用共同组权重汇总。 |
| `feb_charged_route_period` | 查看 2025 年有 MTA 收费记录的订单在同路线、同时段的两年差值。`cbd_fee_mean_2025_usd` 是 2025 年该组平均 MTA 收费，`bill_diff_excluding_cbd_usd` 是总账单同期差减去这项收费。其他字段与 `feb_route_period` 同义。 |
| `feb_charged_comparison` | 汇总所有有 MTA 收费记录的可比组。`eligible_n_2025` 是匹配前金额合格且有正额 MTA 收费记录的订单数，`n_2025` 是在 2024 年找到同路线同时段可用订单后保留的订单数。两项额外账单字段按相同组权重汇总。 |

向 A 汇报全年收费率时读 `annual_fee`，汇报两个 2 月的整体同期差异时读 `feb_comparison`，只看 2025 年实际列有 MTA 费用的行程时读 `feb_charged_comparison`。需要核对某条路线时，分别筛选 `feb_route_period` 或 `feb_charged_route_period`。 [打开收费结果表](cbd_fee_check.csv)

### 代码和图

| 文件 | 用途 |
| --- | --- |
| [`e_platform_cbd.py`](e_platform_cbd.py) | 第 2 节命令使用的脚本。每个命令对应一项交付，包含输入校验、订单关联、统计和绘图。 |
| [`platform_route_comparison.png`](platform_route_comparison.png) | 用于报告或 PPT。三个面板依次展示基础车费、司机报酬和报酬占比。两行分别对应每家至少 10 单和至少 5 单，圆点是控制里程与载客时长后的估计，线段是 95% 区间，竖虚线是 0。 |
| [`cbd_fee_comparison.png`](cbd_fee_comparison.png) | 对应表 2 首行。在同一美元刻度上显示乘客账单的同期差、其中 MTA 收费金额，以及司机报酬的同期差。 |

## 5. 数据汇总与结论

### 在相似路线和时段比较 Uber 与 Lyft 的车费和报酬

按相同上下车区、年月和时段分组，并控制里程和载客时长。下表是 **Uber 减 Lyft** 的每单金额差，车费指基础车费。

| 比较范围 | 可比订单 | 基础车费差 | 司机报酬差 |
| --- | ---: | ---: | ---: |
| 主比较，每家至少 10 单 | 19 组，675 单 | +0.27 美元 | +0.18 美元 |
| 复核，每家至少 5 单 | 287 组，4,912 单 | +0.40 美元 | +0.29 美元 |
| 只看未收拥堵费的订单，每家至少 5 单 | 278 组，4,810 单 | +0.25 美元 | +0.26 美元 |

**结论。** 在这些可比订单中，Uber 的基础车费和司机报酬每单都略高，差距大致是几角钱。10 单主比较只覆盖 3 条路线，对哪家更高的判断仍有不确定性。5 单复核覆盖 80 条路线，两项金额差的方向更明确。只看未收拥堵费的订单，复核结果方向相同。 [平台比较总表](platform_route_comparison.csv) · [表 1](表1_未收拥堵费_平台对比.csv)

### 整理拥堵收费在乘客账单中的变化

以 2025 年实际收取 MTA 拥堵费的订单为对象，和 2024 年同上下车区、同时段的订单比较。两年都取 **2 月 1–28 日**，共有 **1,754 个可比组**。以下为按共同组加权的每单金额。

| 每单金额 | 2024 年同期 | 2025 年有 MTA 收费的订单 | 变化 |
| --- | ---: | ---: | ---: |
| 乘客支出估算，不含小费 | 31.71 美元 | 35.31 美元 | **多 3.60 美元** |
| 司机报酬 | 17.87 美元 | 18.07 美元 | **多 0.20 美元** |

**结论。** 新收费实施后，这批收费订单的乘客账单变贵，司机每单报酬只小幅变动。账单上**由乘客承担的 MTA 新收费是 1.50 美元**，其余账单分项合计比上年同期多约 2.10 美元。把范围扩大到所有可比路线时，乘客每单支出多 1.66 美元，司机报酬约少 0.01 美元，基本持平。两个对照都显示，乘客支出的增加远大于司机报酬的变动。3.60 美元反映两年同期账单各项金额的合计变化。 [表 2](表2_MTA拥堵收费_2月同期对比.csv) · [收费比较图](cbd_fee_comparison.png) · [TLC 新收费公告](https://www.nyc.gov/assets/tlc/downloads/pdf/industry-notices/industry_notice_24_10_english.pdf)
