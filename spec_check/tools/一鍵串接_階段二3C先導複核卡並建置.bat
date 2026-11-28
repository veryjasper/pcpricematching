@echo off
chcp 65001 >nul
echo ============================================================
echo   階段二 3C 先導（12 頁）｜一鍵串接：驗算截圖 -> 同步複核卡 -> 建置
echo ============================================================
echo.
echo [1] 先以預覽模式（dry-run）檢查階段二 P2-* 截圖...
python "%~dp0sync_card_and_build.py" --scan-dir "%~dp0.." --card "%~dp0同名不同機_階段二3C先導複核卡_20261125.md" --out-dir "%~dp0build_out_phase2"
echo.
set /p CONFIRM=確認您已親眼核對上述階段二截圖無誤，要正式寫入複核卡並建置嗎？(輸入 YES 繼續): 
if /i "%CONFIRM%"=="YES" (
    python "%~dp0sync_card_and_build.py" --scan-dir "%~dp0.." --card "%~dp0同名不同機_階段二3C先導複核卡_20261125.md" --out-dir "%~dp0build_out_phase2" --confirm-human
    echo 完成！輸出位於 %~dp0build_out_phase2\
) else (
    echo 已取消正式寫入，僅保留預覽檔 index_DRAFT.html。
)
pause
