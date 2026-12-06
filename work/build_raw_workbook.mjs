import fs from "node:fs/promises";
import { createRequire } from "node:module";
import { pathToFileURL } from "node:url";

const resolveBundle = createRequire(process.env.TLC_ARTIFACT_ANCHOR);
const { SpreadsheetFile, Workbook } = await import(
  pathToFileURL(resolveBundle.resolve("@oai/artifact-tool")).href
);
const data = JSON.parse(await fs.readFile("work/raw_workbook_source.json", "utf8"));
const weatherValues = JSON.parse(await fs.readFile("work/raw_weather_xlsx_values.json", "utf8"));
const target = process.argv[2];
const book = Workbook.create();
const links = {};
const filters = {};
const renders = [];
const font = "Helvetica Neue";
const ink = "#233B50";
const line = "#D5E0E8";
const linkColor = "#255885";

function column(i) {
  let name = "";
  for (; i > 0; i = Math.floor((i - 1) / 26)) {
    name = String.fromCharCode(65 + ((i - 1) % 26)) + name;
  }
  return name;
}

function makeSheet(name, title, widths, preview) {
  const sheet = book.worksheets.add(name);
  sheet.showGridLines = false;
  sheet.getRange("A:A").format.columnWidth = 2.83203125;
  widths.forEach((w, i) => {
    const address = `${column(i + 2)}:${column(i + 2)}`;
    sheet.getRange(address).format.columnWidth = w;
  });
  const last = column(widths.length + 1);
  sheet.getRange("B2").values = [[title]];
  sheet.getRange(`B2:${last}2`).format.font = { name: font, size: 14, color: ink, bold: true };
  sheet.getRange(`B2:${last}2`).format.borders = {
    bottom: { style: "thin", color: line },
  };
  sheet.getRange(`B2:${last}2`).format.rowHeight = 23;
  sheet.getRange("B3").values = [[name]];
  sheet.getRange("B3").format.font = { name: font, size: 10, color: ink };
  renders.push([name, preview]);
  return sheet;
}

function note(sheet, text, row = 5) {
  const cell = sheet.getRange(`B${row}`);
  cell.values = [[text]];
  cell.format.font = { name: font, size: 10, italic: true, color: "#465A6A" };
  cell.format.rowHeight = 14;
}

function writeTable(sheet, header, rows, start = 6, filter = true) {
  const last = column(header.length + 1);
  const end = start + rows.length;
  const head = sheet.getRange(`B${start}:${last}${start}`);
  head.values = [header];
  head.format.fill = "#F2F2F2";
  head.format.font = { name: font, size: 10, bold: true, color: ink };
  head.format.horizontalAlignment = "center";
  head.format.verticalAlignment = "center";
  head.format.rowHeight = 14;
  if (rows.length) {
    for (let i = 0; i < rows.length; i += 1500) {
      const chunk = rows.slice(i, i + 1500);
      sheet.getRangeByIndexes(start + i, 1, chunk.length, header.length).values = chunk;
    }
    const body = sheet.getRange(`B${start + 1}:${last}${end}`);
    body.format.font = { name: font, size: 10, color: "#17232D" };
    body.format.rowHeight = 14;
    if (filter) {
      filters[sheet.name] = `B${start}:${last}${end}`;
      sheet.freezePanes.freezeRows(start);
    }
  }
}

function link(sheet, cell, display, target) {
  const r = sheet.getRange(cell);
  r.values = [[display]];
  r.format.font = { name: font, size: 10, underline: "single", color: linkColor };
  (links[sheet.name] ??= []).push({ cell, target });
}

function numbers(sheet, cells, format = "#,##0") {
  const area = sheet.getRange(cells);
  area.setNumberFormat(format);
  area.format.horizontalAlignment = "right";
}

const directory = makeSheet("数据目录", "纽约网约车研究原始数据", [23, 22, 16, 76, 18], "A1:F15");
const trips = makeSheet("订单月表", "TLC 按月订单文件", [12, 16, 11, 19, 51, 14, 15, 70], "A1:H29");
const preview = makeSheet("订单原值预览", "每个订单文件的前 3 条原始记录",
  [12, 12, 20, 23, 23, 21, 21, 21, 21, 16, 16, 12, 13,
   23, 11, 11, 13, 24, 13, 11, 13, 22, 20, 19, 18, 16, 22], "A1:L15");
const weather = makeSheet("天气原值预览", "四站 ASOS 原始观测预览",
  [10, 22, 12, 12, 11, 11, 11, 11, 25, 103], "A1:K14");
const zone = makeSheet("区域对照", "TLC 出租车区域对照表", [13, 19, 51, 24], "A1:E17");
const holiday = makeSheet("联邦节假日", "美国联邦节假日 2024–2025",
  [12, 29, 46, 24, 15], "A1:F19");
const audit = makeSheet("来源与校验", "辅助数据来源与文件核验", [23, 60, 14, 23, 23, 73, 18],
  "A1:H17");
const dictionary = makeSheet("字段说明", "订单与辅助数据字段说明", [17, 28, 19, 76], "A1:E24");

note(directory, "研究窗口为纽约当地时间 2024-01-01 至 2025-12-31。");
writeTable(directory, ["资料", "覆盖范围", "记录或要素数", "工作表和文件位置", "来源"], [
  ["逐单网约车订单", "24 个自然月", null, "订单月表可逐月打开完整 Parquet。订单原值预览展示文件的前 3 条。", null],
  ["逐条天气观测", "四站，纽约当地两年", null, "完整 CSV 可点右侧下载。工作簿内另附预览和季度存档位置。", null],
  ["出租车分区对照", "静态参考表", null, "区域对照含地点编码、行政区、分区和服务区。", null],
  ["出租车分区边界", "静态参考表", 263, "辅助目录保留官方 ZIP，其中包含地理边界。", null],
  ["联邦节假日", "2024 与 2025 年", null, "附地区范围。华盛顿特区周边的就职日与纽约节假日口径不同。", null],
], 6, false);
directory.getRange("D7:D9").formulas = [
  ["='订单月表'!C31"], ["='来源与校验'!D15"],
  ["=COUNTA('区域对照'!B7:B271)"],
];
directory.getRange("D11").formulas = [["=COUNTA('联邦节假日'!B7:B29)"]];
numbers(directory, "D7:D11");
link(directory, "F7", "TLC 官网", "https://www.nyc.gov/site/tlc/about/tlc-trip-record-data.page");
link(directory, "F8", "完整天气 CSV", "auxiliary/ASOS_2024_2025_window_UTC.csv");
link(directory, "F9", "官方区域 CSV", "https://d37ci6vzurychx.cloudfront.net/misc/taxi_zone_lookup.csv");
link(directory, "F10", "官方区域 ZIP", "https://d37ci6vzurychx.cloudfront.net/misc/taxi_zones.zip");
link(directory, "F11", "OPM 日历", data.holiday_source);
note(directory, "订单文件保留官方原样。天气合表仅提取窗口内记录，原始值和缺失标记照录。", 13);

note(trips, "行数来自官方 Parquet 文件元数据。2025 年文件增列 cbd_congestion_fee。");
writeTable(trips, ["月份", "原始记录数", "原始列数", "文件字节数", "包内文件", "本地状态", "官方来源", "SHA-256"],
  data.trips.map(([month, rows, cols, bytes, file, digest, status]) =>
    [month, rows, cols, bytes, file, status, "官方下载", digest]));
for (let i = 0; i < data.trips.length; i++) {
  const row = 7 + i;
  const [, , , , rel, , status, url] = data.trips[i];
  if (status === "已下载") link(trips, `F${row}`, rel, rel);
  link(trips, `H${row}`, "官方下载", url);
}
trips.getRange("B31").values = [["两年合计"]];
trips.getRange("C31").formulas = [["=SUM(C7:C30)"]];
trips.getRange("E31").formulas = [["=SUM(E7:E30)"]];
trips.getRange("B31:E31").format.font = { name: font, size: 10, bold: true, color: ink };
trips.getRange("B31:E31").format.rowHeight = 14;
trips.getRange("B31:E31").format.borders = { top: { style: "thin", color: line } };
numbers(trips, "C7:E31");

note(preview, "source_row 从 1 开始。2024 年文件未设 cbd_congestion_fee，预览对应位置留空。");
writeTable(preview, data.previews[0], data.previews.slice(1));
const lastPreview = 5 + data.previews.length;
if (lastPreview >= 7) {
  numbers(preview, `G7:J${lastPreview}`, "yyyy-mm-dd hh:mm:ss");
  numbers(preview, `O7:V${lastPreview}`, "#,##0.00");
  numbers(preview, `AB7:AB${lastPreview}`, "#,##0.00");
}

note(weather, "按 UTC 的站点与月份各展示最早 3 条。M 表示来源缺失，T 表示微量降水。");
writeTable(weather, data.weather_fields, weatherValues);
const weatherEnd = 6 + weatherValues.length;
numbers(weather, `C7:C${weatherEnd}`, "yyyy-mm-dd hh:mm");
numbers(weather, `D7:E${weatherEnd}`, "0.0000");
numbers(weather, `F7:I${weatherEnd}`, "0.00");
link(weather, `B${weatherEnd + 2}`, "打开完整天气 CSV",
  "auxiliary/ASOS_2024_2025_window_UTC.csv");

note(zone, "LocationID 可分别关联订单的 PULocationID 和 DOLocationID。");
writeTable(zone, data.zones[0], data.zones.slice(1));
numbers(zone, "B7:B271", "0");

note(holiday, "Date 和 Holiday 按 OPM 表照录。日期（ISO）供按日匹配。");
writeTable(holiday, data.holidays[0], data.holidays.slice(1));
numbers(holiday, "F7:F29", "yyyy-mm-dd");

note(audit, "季度天气 CSV 保留返回内容，末季的 UTC 边界缓冲留在原始季度文件中。");
writeTable(audit, ["资料", "包内文件", "记录或要素数", "起始记录（UTC）", "最后记录（UTC）",
                  "SHA-256", "官方来源"],
  data.aux.map(entry => [...entry.slice(0, 6), "来源"]));
for (let i = 0; i < data.aux.length; i++) {
  link(audit, `C${7+i}`, data.aux[i][1], data.aux[i][1]);
  link(audit, `H${7+i}`, "来源", data.aux[i][6]);
}
numbers(audit, `D7:D${6 + data.aux.length}`);

const fields = [
  ["订单", "hvfhs_license_num", "文本", "高频网约车平台牌照。HV0003 是 Uber，HV0005 是 Lyft。"],
  ["订单", "dispatching_base_num", "文本", "实际派出订单的 TLC 基地牌照。"],
  ["订单", "originating_base_num", "文本", "最初接收乘客请求的基地牌照。"],
  ["订单", "request_datetime", "纽约当地时间", "乘客请求上车的时间。"],
  ["订单", "on_scene_datetime", "纽约当地时间", "司机到达上车地点的时间。官方字典标注适用于无障碍车辆。"],
  ["订单", "pickup_datetime", "纽约当地时间", "上车时间。"],
  ["订单", "dropoff_datetime", "纽约当地时间", "下车时间。"],
  ["订单", "PULocationID", "分区编号", "上车分区。"],
  ["订单", "DOLocationID", "分区编号", "下车分区。"],
  ["订单", "trip_miles", "英里", "载客里程。"],
  ["订单", "trip_time", "秒", "载客时长。"],
  ["订单", "base_passenger_fare", "美元", "路桥费、税费、小费之前的乘客基础车费。"],
  ["订单", "tolls", "美元", "订单路桥费。"],
  ["订单", "bcf", "美元", "Black Car Fund 收费。"],
  ["订单", "sales_tax", "美元", "纽约州销售税。"],
  ["订单", "congestion_surcharge", "美元", "纽约州拥堵附加费。"],
  ["订单", "airport_fee", "美元", "适用的机场费用。"],
  ["订单", "tips", "美元", "收到的乘客小费。"],
  ["订单", "driver_pay", "美元", "平台报送的司机报酬，不含小费和路桥费。"],
  ["订单", "shared_request_flag", "Y/N", "是否同意拼车。"],
  ["订单", "shared_match_flag", "Y/N", "是否实际与另约乘客共享车辆。"],
  ["订单", "access_a_ride_flag", "Y/N", "是否属于 MTA Access-A-Ride 行程。"],
  ["订单", "wav_request_flag", "Y/N", "是否请求无障碍车辆。"],
  ["订单", "wav_match_flag", "Y/N", "行程是否使用无障碍车辆。"],
  ["订单", "cbd_congestion_fee", "美元", "2025 年新增的曼哈顿拥堵区逐单收费字段。"],
  ["天气", "station", "站点代码", "NYC 中央公园、LGA 拉瓜迪亚、JFK 肯尼迪、EWR 纽瓦克。"],
  ["天气", "valid", "UTC", "观测报文时间。"],
  ["天气", "lon", "度", "站点经度。"],
  ["天气", "lat", "度", "站点纬度。"],
  ["天气", "tmpf", "华氏度", "空气温度。"],
  ["天气", "sknt", "节", "风速。"],
  ["天气", "vsby", "英里", "能见度。"],
  ["天气", "p01i", "英寸", "自上一小时降水重置起的报告降水。T 表示微量，M 表示缺失。"],
  ["天气", "wxcodes", "文本", "当前天气报码。"],
  ["天气", "metar", "文本", "来源返回的原始 METAR 报文。"],
  ["区域", "LocationID", "分区编号", "TLC 发布的区域编码。"],
  ["区域", "Borough", "文本", "行政区。"],
  ["区域", "Zone", "文本", "区域名称。"],
  ["区域", "service_zone", "文本", "服务区域分类。"],
];
note(dictionary, "字段名与原始记录一致。工作簿的日期格式仅用于显示。");
writeTable(dictionary, ["表", "字段", "单位或类型", "含义"], fields);
link(dictionary, "B47", "TLC 订单字段字典", data.field_dictionary);
link(dictionary, "C47", "IEM 天气字段说明", data.weather_docs);

await fs.writeFile("work/raw_workbook_links.json", JSON.stringify({ links, filters }, null, 2));
book.recalculate();
const check = await book.inspect({
  kind: "table", range: "数据目录!B6:F11", include: "values,formulas",
  tableMaxRows: 7, tableMaxCols: 5, maxChars: 3400,
});
console.log(check.ndjson);
const errors = await book.inspect({
  kind: "match", searchTerm: "#REF!|#DIV/0!|#VALUE!|#NAME\\?|#N/A|#NUM!|#NULL!|#SPILL!|#CALC!",
  options: { useRegex: true, maxResults: 30 },
  summary: "Excel formula error scan",
});
console.log(errors.ndjson);
for (const [i, [name, range]] of renders.entries()) {
  const blob = await book.render({ sheetName: name, range, format: "png", scale: 1 });
  await fs.writeFile(`work/raw_workbook_preview_${i + 1}.png`,
    new Uint8Array(await blob.arrayBuffer()));
}
const excel = await SpreadsheetFile.exportXlsx(book);
await excel.save(target);
