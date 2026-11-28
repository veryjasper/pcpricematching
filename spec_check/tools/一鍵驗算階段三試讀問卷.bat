@echo off
chcp 65001 >nul
echo ============================================================
echo   階段三（12/20）試讀問卷去重驗算與 F4 決策閘門報告
echo ============================================================
set /p CSV_FILE=請拖曳或輸入試讀回覆 CSV 路徑（直接按 Enter 改用範本檔）: 
if "%CSV_FILE%"=="" set CSV_FILE=%~dp0stage3_pilot_responses_TEMPLATE.csv
python "%~dp0stage3_gate_eval.py" "%CSV_FILE%" -o "%~dp0stage3_gate_report.md" --export-json "%~dp0stage3_gate_report.json"
echo.
echo 完成！報告位於 %~dp0stage3_gate_report.md 與 stage3_gate_report.json
pause
