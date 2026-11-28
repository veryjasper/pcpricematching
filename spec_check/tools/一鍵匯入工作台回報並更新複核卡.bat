@echo off
chcp 65001 >nul
echo ============================================================
echo   互動工作台回報安全匯入複核卡（F5 規則 1＋F10 紅線防護）
echo ============================================================
set /p PHASE=匯入哪個階段？輸入 1（階段一筆電桌機）或 2（階段二3C六品類）[預設 1]: 
if "%PHASE%"=="2" (
    set CARD_PATH=%~dp0同名不同機_階段二3C先導複核卡_20261125.md
) else (
    set CARD_PATH=%~dp0同名不同機_複核卡_階段一_20261125預填版.md
)
set /p RJSON=請拖曳工作台匯出的 JSON 備份檔路徑（若要改貼一行文字請直接按 Enter）: 
if not "%RJSON%"=="" (
    echo [1] 預覽變更（dry-run）...
    python "%~dp0apply_workbench_report.py" --card "%CARD_PATH%" --report-json "%RJSON%"
    set /p CONFIRM=確認由本人親眼核對並寫入複核卡？(輸入 YES 繼續): 
    if /i "%CONFIRM%"=="YES" (
        python "%~dp0apply_workbench_report.py" --card "%CARD_PATH%" --report-json "%RJSON%" --confirm-human
    )
) else (
    set /p RTEXT=請貼上工作台複製的一行回報文字: 
    echo [1] 預覽變更（dry-run）...
    python "%~dp0apply_workbench_report.py" --card "%CARD_PATH%" --report-text "%RTEXT%"
    set /p CONFIRM=確認由本人親眼核對並寫入複核卡？(輸入 YES 繼續): 
    if /i "%CONFIRM%"=="YES" (
        python "%~dp0apply_workbench_report.py" --card "%CARD_PATH%" --report-text "%RTEXT%" --confirm-human
    )
)
pause
