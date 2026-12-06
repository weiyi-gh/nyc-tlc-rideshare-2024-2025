# 纽约网约车 2024–2025 原始数据提取源码

本次在 Python 3.12 运行。进入解压后的目录执行下列命令。
原始表写入 outputs/NYC_TLC_2024_2025_raw。

    python -m pip install -r requirements.txt
    python work/download_raw_tlc_ranges.py
    python work/collect_raw_aux.py

work/tlc_long_availability.json 记录 24 个官方月表的文件大小、行数和字段。
可运行 python work/check_long_window.py tlc 重新核对该清单。
常规整文件传输备选命令为 python work/download_raw_tlc.py。
分段下载显示已核验的月份。中断后再次运行会继续读取尚未保存的段。
collect_raw_aux.py 下载四站 ASOS 原始 CSV，复制或下载 TLC 区域文件，并按 OPM 官网表格摘录节假日。
辅助天气合表根据纽约当地两年整段的 UTC 边界提取，列值与源报文一致。

## 生成 Excel 目录和最终压缩包

重建 Excel 目录需要包含 @oai/artifact-tool 的 Codex 工作区运行环境。
TLC_CODEX_NODE_ROOT 指向工作区依赖查询返回的 node 根目录。
TLC_SPREADSHEET_TOOLS 指向该环境电子表格工具的 container_tools 目录。
设置好两个环境变量后，在 PowerShell 7 运行下列命令。原始 Parquet 和 CSV 的提取可以单独执行。

    ./work/finish_raw_package.ps1
    python work/pack_raw_delivery.py

prepare_raw_workbook.py 从原件准备目录、字段与原值预览。
build_raw_workbook.mjs 生成工作簿。
finalize_raw_workbook.py 写入可点击的原生链接，并核对保存后的工作簿。
pack_raw_delivery.py 按记录数、文件大小、字段和 SHA-256 核对数据，重新读取压缩包验证成员。

源数据入口

- [NYC TLC 逐月订单与分区数据](https://www.nyc.gov/site/tlc/about/tlc-trip-record-data.page)
- [Iowa Environmental Mesonet ASOS 观测档案](https://mesonet.agron.iastate.edu/request/download.phtml?network=NY_ASOS)
- [美国 OPM 联邦节假日](https://www.opm.gov/policy-data-oversight/pay-leave/federal-holidays/)
