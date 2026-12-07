# 纽约网约车订单研究 2024–2025

## A 组试跑样本

**[下载 A 组统一订单样本（ZIP，约 26 MB）](https://github.com/weiyi-gh/nyc-tlc-rideshare-2024-2025/releases/download/a-sample-pilot-v1/nyc-tlc-a-sample-pilot-v1.zip)**

供组员处理和分析使用。覆盖 2024—2025 年共 24 个月，含 483,060 条抽中订单，其中 474,716 条通过 A 组初筛。解压后先看 `README.md`，逐单样本在 `trip_sample.parquet` 中。[查看 A 组发布说明](https://github.com/weiyi-gh/nyc-tlc-rideshare-2024-2025/releases/tag/a-sample-pilot-v1)

## D 组天气与节假日

基于 A 组统一样本和 C 组时空表。交付 483,060 条逐单天气与节假日匹配记录、月度匹配率、等待时间比较、图表和复现代码。[查看 D 组报告](D_weather_calendar/README.md) · [下载 D 组完整 ZIP](https://github.com/weiyi-gh/nyc-tlc-rideshare-2024-2025/releases/download/d-weather-calendar-v1/D_weather_calendar_v1.zip)

## 原始数据

研究窗口为纽约当地时间 2024 年 1 月至 2025 年 12 月。
原始数据覆盖 TLC 的 24 个月度订单表，共 483,060,132 条记录，以及四站的 81,409 条 ASOS 天气观测、出租车分区和联邦节假日日历。

数据分包见 [原始数据发布页](https://github.com/weiyi-gh/nyc-tlc-rideshare-2024-2025/releases/tag/data-2024-2025)。订单按季度提供，每包三个月。下载所需文件后解压到同一位置，保留共同的顶层目录即可使用 Excel 目录中的文件链接。

### 原始数据清单

| 发布文件 | 内容 | 大小 |
| --- | --- | ---: |
| tlc-trips-2024-q1.zip | 2024 年第 1 季度订单 | 1.44 GB |
| tlc-trips-2024-q2.zip | 2024 年第 2 季度订单 | 1.46 GB |
| tlc-trips-2024-q3.zip | 2024 年第 3 季度订单 | 1.40 GB |
| tlc-trips-2024-q4.zip | 2024 年第 4 季度订单 | 1.47 GB |
| tlc-trips-2025-q1.zip | 2025 年第 1 季度订单 | 1.45 GB |
| tlc-trips-2025-q2.zip | 2025 年第 2 季度订单 | 1.50 GB |
| tlc-trips-2025-q3.zip | 2025 年第 3 季度订单 | 1.45 GB |
| tlc-trips-2025-q4.zip | 2025 年第 4 季度订单 | 1.56 GB |
| asos-weather-2024-2025.zip | ASOS 天气原始观测 | 4.47 MB |
| tlc-taxi-zones.zip | TLC 区域对照与边界 | 1.03 MB |
| us-federal-holidays-2024-2025.zip | 联邦节假日日历 | 0.00 MB |
| data-catalog-and-dictionary.zip | Excel 数据目录与字段说明 | 0.06 MB |
| data-extraction-source.zip | 数据提取源码和说明 | 0.03 MB |

文件记录数和来源可在数据目录中查看。[文件校验值](SHA256SUMS.txt) 及 [机器可读清单](data-manifest.csv) 对应原始数据发布页的附件。

## 提取与复现

本仓库收录原始数据提取、目录生成、校验和打包源码。运行方法见[提取与复现说明](REPRODUCE.md)。

- [纽约 TLC 订单与分区来源](https://www.nyc.gov/site/tlc/about/tlc-trip-record-data.page)
- [IEM ASOS 历史气象观测](https://mesonet.agron.iastate.edu/request/download.phtml?network=NY_ASOS)
- [OPM 联邦节假日](https://www.opm.gov/policy-data-oversight/pay-leave/federal-holidays/)
