@echo off
chcp 65001 >nul
echo ============================================================
echo   電腦規格查證紀錄｜一鍵串接（自動讀取 site_config.json 與更正紀錄）
echo ============================================================
echo 提示：切換正式名稱、信箱與自訂網域請直接編輯 01_工程核心\site_config.json
echo.
echo [1] 先以預覽模式（dry-run）檢查截圖與差異（不改寫複核卡）...
python "%~dp0sync_card_and_build.py" --scan-dir "%~dp0.." --out-dir "%~dp0build_out"
echo.
set /p CONFIRM=確認您已親眼核對上述截圖無誤，要正式寫入複核卡並建置 index.html 嗎？(輸入 YES 繼續): 
if /i "%CONFIRM%"=="YES" (
    echo.
    echo [2] 執行正式同步、F10 紅線檢查與靜態部署建置...
    python "%~dp0sync_card_and_build.py" --scan-dir "%~dp0.." --out-dir "%~dp0build_out" --confirm-human
    echo.
    echo 完成！輸出位於 %~dp0build_out\（含 index.html / data.json / 部署標頭檔）
) else (
    echo 已取消正式寫入，僅保留預覽檔 index_DRAFT.html。
)
pause
