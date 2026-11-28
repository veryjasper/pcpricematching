@echo off
chcp 65001 >nul
echo ============================================================
echo   48 小時異議與來源頁更新歸檔工具（自動 F10 紅線檢查）
echo ============================================================
echo 目前已歸檔紀錄：
python "%~dp0manage_corrections.py" list
echo.
set /p CID=請輸入條目編號（例如 10a 或 P2-1a，直接按 Enter 離開）: 
if "%CID%"=="" goto :eof
set /p CURL=請貼上來源頁 https:// 網址: 
set /p CSTATUS=請輸入狀態（來源頁已更新 / 條目暫時隱藏 / 說明補充）: 
set /p CNOTE=請輸入客觀更新紀錄（勿含價格或指控字眼）: 
python "%~dp0manage_corrections.py" add --case-id "%CID%" --url "%CURL%" --status "%CSTATUS%" --note "%CNOTE%"
pause
