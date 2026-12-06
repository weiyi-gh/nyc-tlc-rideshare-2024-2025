"""Insert native Excel links and validate the saved, artifact-authored workbook."""

import argparse
import csv
import datetime as dt
import json
from pathlib import Path
from posixpath import basename, dirname, normpath
from zipfile import ZIP_DEFLATED, ZipFile

from lxml import etree
from openpyxl import load_workbook


SS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
PR = "http://schemas.openxmlformats.org/package/2006/relationships"
WORK = Path("work")


def xml(tag, namespace=SS, **attrs):
    return etree.Element(f"{{{namespace}}}{tag}", **attrs)


def insert_before(element, value, first_later_tag_names):
    for index, child in enumerate(element):
        if etree.QName(child.tag).localname in first_later_tag_names:
            element.insert(index, value)
            return
    element.append(value)


def attach_native_features(source, destination, features):
    with ZipFile(source) as package:
        workbook = etree.fromstring(package.read("xl/workbook.xml"))
        workbook_rels = etree.fromstring(package.read("xl/_rels/workbook.xml.rels"))
        targets = {node.get("Id"): node.get("Target") for node in workbook_rels}
        parts = set(package.namelist())
        edits = {}
        for sheet in workbook.findall(f".//{{{SS}}}sheet"):
            name = sheet.get("name")
            path = targets[sheet.get(f"{{{R}}}id")]
            path = path.lstrip("/") if path.startswith("/") else normpath("xl/" + path)
            node = etree.fromstring(package.read(path))
            if name in features["filters"]:
                filter_node = xml("autoFilter", ref=features["filters"][name])
                insert_before(node, filter_node, {
                    "sortState", "dataConsolidate", "customSheetViews", "mergeCells",
                    "phoneticPr", "conditionalFormatting", "dataValidations", "hyperlinks",
                    "printOptions", "pageMargins", "pageSetup", "headerFooter",
                    "drawing", "tableParts", "extLst",
                })
            entries = features["links"].get(name, [])
            if entries:
                relationships_path = f"{dirname(path)}/_rels/{basename(path)}.rels"
                relationships = (
                    etree.fromstring(package.read(relationships_path)) if relationships_path in parts
                    else etree.Element(f"{{{PR}}}Relationships", nsmap={None: PR})
                )
                hyperlinks = xml("hyperlinks")
                used = {rel.get("Id") for rel in relationships}
                for index, entry in enumerate(entries, 1):
                    ident = f"rIdDataLink{index}"
                    if ident in used:
                        raise ValueError(f"Relationship ID collision: {ident}")
                    rel = xml("Relationship", PR, Id=ident, Type=f"{R}/hyperlink",
                              Target=entry["target"], TargetMode="External")
                    relationships.append(rel)
                    link = xml("hyperlink", ref=entry["cell"])
                    link.set(f"{{{R}}}id", ident)
                    hyperlinks.append(link)
                insert_before(node, hyperlinks, {
                    "printOptions", "pageMargins", "pageSetup", "headerFooter", "rowBreaks",
                    "colBreaks", "customProperties", "cellWatches", "ignoredErrors",
                    "smartTags", "drawing", "legacyDrawing", "legacyDrawingHF", "picture",
                    "oleObjects", "controls", "webPublishItems", "tableParts", "extLst",
                })
                edits[relationships_path] = etree.tostring(relationships, encoding="utf-8")
            edits[path] = etree.tostring(node, encoding="utf-8")
        with ZipFile(destination, "w", ZIP_DEFLATED, allowZip64=True) as output:
            for name in sorted(parts | edits.keys()):
                output.writestr(name, edits[name] if name in edits else package.read(name))


def check(target):
    meta = json.loads((WORK / "raw_workbook_source.json").read_text(encoding="utf-8"))
    book = load_workbook(target, read_only=True, data_only=True)
    try:
        manifest = list(book["订单月表"].iter_rows(min_row=7, max_row=30, min_col=2, max_col=9,
                                                    values_only=True))
        assert len(manifest) == 24 and sum(row[1] for row in manifest) == 483060132
        assert all(row[5] == "已下载" and len(row[7]) == 64 for row in manifest)
        assert all((target.parent / row[4]).is_file() for row in manifest)
        assert book["数据目录"]["D7"].value == 483060132
        assert book["数据目录"]["D8"].value == meta["weather_count"]
        assert book["数据目录"]["D9"].value == 265
        assert book["数据目录"]["D11"].value == 23
        assert book["订单原值预览"]["G7"].value is None or isinstance(
            book["订单原值预览"]["G7"].value, dt.datetime)
        weather_preview = book["天气原值预览"]
        preview_count = sum(1 for (station,) in weather_preview.iter_rows(
            min_row=7, max_row=6 + meta["weather_preview_count"],
            min_col=2, max_col=2, values_only=True) if station in {"NYC", "LGA", "JFK", "EWR"})
        assert preview_count == meta["weather_preview_count"]
        assert isinstance(weather_preview["C7"].value, dt.datetime)
        assert isinstance(book["联邦节假日"]["F7"].value, dt.datetime)
    finally:
        book.close()
    with (target.parent / "auxiliary/ASOS_2024_2025_window_UTC.csv").open(
        encoding="utf-8", newline=""
    ) as stream:
        reader = csv.reader(stream)
        assert next(reader) == meta["weather_fields"]
        actual_count = sum(1 for _ in reader)
    assert actual_count == meta["weather_count"]
    with ZipFile(target) as z:
        assert z.testzip() is None
        rel_parts = [p for p in z.namelist() if p.startswith("xl/worksheets/_rels/")]
        total_links = 0
        for part in rel_parts:
            for rel in etree.fromstring(z.read(part)):
                if rel.get("Type") == f"{R}/hyperlink":
                    total_links += 1
        assert total_links >= 70
    print(f"Verified workbook, 24 monthly files, {actual_count:,} weather rows and {total_links} links.")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("source", type=Path)
    ap.add_argument("destination", type=Path, nargs="?")
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()
    if args.check:
        check(args.source)
    else:
        features = json.loads((WORK / "raw_workbook_links.json").read_text())
        attach_native_features(args.source, args.destination, features)
