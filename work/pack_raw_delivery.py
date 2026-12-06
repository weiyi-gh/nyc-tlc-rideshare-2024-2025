"""Validate the raw package and produce verified data and source archives."""

import argparse
import ast
import csv
import hashlib
import itertools
import json
import struct
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZIP_STORED, ZipFile

import pyarrow.parquet as pq

from finalize_raw_workbook import check as check_workbook


WORK = Path("work")
OUTPUT = Path("outputs")
ROOT = OUTPUT / "NYC_TLC_2024_2025_raw"
BOOK = "纽约网约车原始数据_2024-2025.xlsx"
DEPS = (
    "pandas==3.0.2\npyarrow==24.0.0\nrequests==2.33.1\ntzdata==2026.1\n"
    "lxml==6.0.3\nopenpyxl==3.1.5\n"
)
SOURCE_FILES = [
    "check_long_window.py",
    "download_raw_tlc.py",
    "download_raw_tlc_ranges.py",
    "collect_raw_aux.py",
    "prepare_raw_workbook.py",
    "build_raw_workbook.mjs",
    "finalize_raw_workbook.py",
    "finish_raw_package.ps1",
    "pack_raw_delivery.py",
]
SOURCE_README = """# 纽约网约车 2024–2025 原始数据提取源码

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
"""


def sha_file(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def csv_rows(file, expected_header):
    with file.open(encoding="utf-8-sig", newline="") as f:
        reader = csv.reader(f)
        if next(reader) != expected_header:
            raise ValueError(f"CSV columns differ in {file.name}")
        yield from reader


def validate_auxiliary():
    aux = ROOT / "auxiliary"
    weather = json.loads((WORK / "raw_asos_verified.json").read_text(encoding="utf-8"))
    assert len(weather["files"]) == 8
    header = ["station", "valid", "lon", "lat", "tmpf", "sknt", "vsby", "p01i", "wxcodes", "metar"]
    first, last = weather["window_utc"]
    station_month = set()
    for quarter in weather["files"]:
        rows = sum(1 for _ in csv_rows(OUTPUT / quarter["file"], header))
        assert rows == quarter["rows"]
    expected_rows = (
        row
        for quarter in weather["files"]
        for row in csv_rows(OUTPUT / quarter["file"], header)
        if first <= row[1] < last
    )
    actual_rows = csv_rows(aux / "ASOS_2024_2025_window_UTC.csv", header)
    actual_count = 0
    for source, extracted in itertools.zip_longest(expected_rows, actual_rows):
        if source != extracted:
            raise ValueError("Merged weather values differ from UTC-filtered original reports")
        station_month.add((source[0], source[1][:7]))
        actual_count += 1
    assert actual_count == weather["exact_window_rows"] == 81409
    assert len(station_month) == 100  # Jan 2026 UTC appears at the New York cutoff.
    zones = dict(
        (row[0], row[1:]) for row in csv_rows(
            aux / "taxi_zone_lookup.csv", ["LocationID", "Borough", "Zone", "service_zone"])
    )
    assert len(zones) == 265
    with ZipFile(aux / "taxi_zones.zip") as source:
        assert source.testzip() is None
        header = source.read("taxi_zones/taxi_zones.dbf")[:32]
        assert struct.unpack_from("<I", header, 4)[0] == 263
    holidays = list(csv_rows(aux / "federal_holidays_2024_2025.csv",
                             ["Year", "Date", "Holiday", "Scope"]))
    assert len(holidays) == 23
    assert sum(row[3] == "Federal" for row in holidays) == 22
    assert [row[2] for row in holidays if row[3] == "Washington, DC, area"] == [
        "Inauguration Day"]
    print("Auxiliary tables checked against source records and boundaries", flush=True)


def validate_trips():
    original = json.loads((WORK / "tlc_long_availability.json").read_text())["files"]
    verified = json.loads((WORK / "raw_tlc_verified.json").read_text(encoding="utf-8"))
    assert len(verified) == len(original) == 24
    total_rows = 0
    digest_baseline = {}
    for item in original:
        month = item["month"]
        info = verified[month]
        path = OUTPUT / info["path"]
        assert path.stat().st_size == item["bytes"] == info["bytes"]
        f = pq.ParquetFile(path)
        assert f.schema.names == item["fields"] == info["fields"]
        assert f.metadata.num_rows == item["rows"] == info["rows"]
        for group in {0, f.metadata.num_row_groups - 1}:
            assert next(f.iter_batches(batch_size=3, row_groups=[group])).num_rows == 3
        total_rows += item["rows"]
        digest_baseline[path.relative_to(ROOT).as_posix()] = info["sha256"]
    assert total_rows == 483060132
    print(f"Order tables checked: 24 files, {total_rows:,} rows", flush=True)
    return digest_baseline


def pack_data():
    baseline = validate_trips()
    validate_auxiliary()
    check_workbook(ROOT / BOOK)
    members = sorted(path for path in ROOT.rglob("*") if path.is_file())
    if len(members) != 37 or any(path.is_symlink() for path in members):
        raise ValueError("Unexpected files in data package")
    entry_prefix = ROOT.name + "/"
    checksums = {}
    for f in members:
        rel = f.relative_to(ROOT).as_posix()
        checksums[entry_prefix + rel] = baseline[rel] if rel in baseline else sha_file(f)
    checksum_text = "".join(
        f"{value}  {name[len(entry_prefix):]}\n" for name, value in sorted(checksums.items())
    ).encode("utf-8")
    checksum_name = entry_prefix + "SHA256SUMS.txt"
    temp = WORK / "nyc_raw_data_archive.zip.part"
    destination = OUTPUT / "NYC_TLC_2024-2025_原始数据表.zip"
    with ZipFile(temp, "w", allowZip64=True) as archive:
        for f in members:
            rel = f.relative_to(ROOT).as_posix()
            archive.write(f, entry_prefix + rel,
                          compress_type=ZIP_DEFLATED if f.suffix.lower() == ".csv" else ZIP_STORED)
        archive.writestr(checksum_name, checksum_text, compress_type=ZIP_DEFLATED)
    print("Data ZIP created; rereading every member for verification", flush=True)
    with ZipFile(temp) as archive:
        assert archive.read(checksum_name) == checksum_text
        assert sorted(archive.namelist()) == sorted([*checksums, checksum_name])
        for f in members:
            name = entry_prefix + f.relative_to(ROOT).as_posix()
            assert archive.getinfo(name).file_size == f.stat().st_size
            # Reading to EOF also asks zipfile to verify the archive entry CRC.
            with archive.open(name) as member:
                assert hashlib.file_digest(member, "sha256").hexdigest() == checksums[name], name
    temp.replace(destination)
    print(f"Data ZIP verified: {destination.name}, {destination.stat().st_size:,} bytes",
          flush=True)


def pack_code():
    files = {f"work/{name}": (WORK / name).read_bytes() for name in SOURCE_FILES}
    for name, data in files.items():
        if name.endswith(".py"):
            ast.parse(data, filename=name)
    files["work/tlc_long_availability.json"] = (WORK / "tlc_long_availability.json").read_bytes()
    files["requirements.txt"] = DEPS.encode("utf-8")
    files["README.md"] = SOURCE_README.encode("utf-8")
    target = OUTPUT / "NYC_TLC_2024-2025_提取源码.zip"
    with ZipFile(target, "w", compression=ZIP_DEFLATED) as archive:
        for name, data in sorted(files.items()):
            archive.writestr(name, data)
    with ZipFile(target) as archive:
        assert archive.testzip() is None
        assert set(archive.namelist()) == set(files)
        for name in files:
            assert archive.read(name) == files[name]
    print(f"Source ZIP verified: {target.name}, {len(SOURCE_FILES)} source files", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--code-only", action="store_true")
    args = parser.parse_args()
    if not args.code_only:
        pack_data()
    pack_code()
