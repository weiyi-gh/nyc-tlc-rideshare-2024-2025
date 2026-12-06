$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $true
$root = 'outputs/NYC_TLC_2024_2025_raw'
$target = "$root/纽约网约车原始数据_2024-2025.xlsx"
if (-not $env:TLC_SPREADSHEET_TOOLS -or -not $env:TLC_CODEX_NODE_ROOT) {
    throw 'Set TLC_SPREADSHEET_TOOLS and TLC_CODEX_NODE_ROOT as described in the source README.'
}
$skill = $env:TLC_SPREADSHEET_TOOLS
$runtime = $env:TLC_CODEX_NODE_ROOT
$env:TLC_ARTIFACT_ANCHOR = "$runtime/workbook-entry.js"

python -X utf8 work/prepare_raw_workbook.py
& "$runtime/bin/node.exe" --max-old-space-size=6144 work/build_raw_workbook.mjs work/raw_workbook_final_base.xlsx
python -X utf8 work/finalize_raw_workbook.py work/raw_workbook_final_base.xlsx $target

$roles = @(
    '--print-output','数据目录','--print-output','订单月表',
    '--print-input','订单原值预览','--print-input','天气原值预览',
    '--print-input','区域对照','--print-input','联邦节假日',
    '--print-support','来源与校验','--print-support','字段说明'
)
$checks = @(
    '--title','数据目录!B2:F2','--title','订单月表!B2:I2',
    '--title','订单原值预览!B2:AB2','--title','天气原值预览!B2:K2',
    '--title','区域对照!B2:E2','--title','联邦节假日!B2:F2',
    '--title','来源与校验!B2:H2','--title','字段说明!B2:E2',
    '--gutter','数据目录!A','--gutter','订单月表!A','--gutter','订单原值预览!A',
    '--gutter','天气原值预览!A','--gutter','区域对照!A','--gutter','联邦节假日!A',
    '--gutter','来源与校验!A','--gutter','字段说明!A',
    '--neutral-header','数据目录!B6:F6','--neutral-header','订单月表!B6:I6',
    '--neutral-header','订单原值预览!B6:AB6','--neutral-header','天气原值预览!B6:K6',
    '--neutral-header','区域对照!B6:E6','--neutral-header','联邦节假日!B6:F6',
    '--neutral-header','来源与校验!B6:H6','--neutral-header','字段说明!B6:E6'
)
$formatter = "import os,runpy,sys; p=sys.argv.pop(1); sys.argv[0]=p; os.fchmod=getattr(os,'fchmod',lambda *_:None); runpy.run_path(p,run_name='__main__')"
foreach ($pass in 1,2) {
    python -X utf8 -c $formatter "$skill/set_default_font.py" $target --middle @roles
}
python -X utf8 "$skill/check_style.py" $target --middle @roles @checks |
    Set-Content work/raw_workbook_final_style.json -Encoding utf8
python -X utf8 "$skill/check_formulas.py" $target --direct-link '数据目录!D7:D8' --subtotal '订单月表!C31' --subtotal '订单月表!E31'
python -X utf8 "$skill/check_worksheet_order.py" $target
python -X utf8 work/finalize_raw_workbook.py --check $target
