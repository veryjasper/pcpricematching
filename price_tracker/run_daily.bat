@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"

set LIVE_FLAG=
if /I "%~1"=="--live" set LIVE_FLAG=--live

echo [1/2] 執行中文賣場 CSV 轉換 (嚴格排除 P 幣) 與每日一條龍追蹤...
python channel_csv_importer.py -i laptops_template.csv -o daily_run\imported_laptops.json
if errorlevel 1 goto :err

python run_daily_local.py -i daily_run\imported_laptops.json --work-dir daily_run %LIVE_FLAG%
if errorlevel 1 goto :err

echo [2/2] 執行完成！自動開啟一頁總控台 (index_live.html)...
if exist "daily_run\latest\index_live.html" (
  start "" "daily_run\latest\index_live.html"
) else if exist "daily_run\latest\pilot_dashboard_live.html" (
  start "" "daily_run\latest\pilot_dashboard_live.html"
) else (
  start "" "index.html"
)
echo 提示：如需即時連網查價，請以命令列執行 run_daily.bat --live
pause
exit /b 0

:err
echo [錯誤] 執行中斷，請檢查上方錯誤訊息。
pause
exit /b 1
