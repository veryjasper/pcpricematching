@echo off
chcp 65001 >nul
echo ============================================================
echo   雙階段複核卡網址併發存活監測 v23（P1+P2 共 44 頁＋退化警報）
echo ============================================================
set PREV_ARG=
if exist "%~dp0health_out\url_health_report.json" (
    set PREV_ARG=--prev "%~dp0health_out\url_health_report.json"
)
python "%~dp0url_health_check.py" "%~dp0同名不同機_複核卡_階段一_20261125預填版.md" "%~dp0同名不同機_階段二3C先導複核卡_20261125.md" %PREV_ARG% -o "%~dp0health_out"
echo.
echo 完成！報告位於 %~dp0health_out\url_health_report.md
pause
