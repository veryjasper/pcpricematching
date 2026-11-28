@echo off
chcp 65001 >nul
echo ============================================================
echo   一鍵安全設定正式站名、聯絡信箱與網域（site_config.json）
echo ============================================================
echo 目前設定：
python "%~dp0configure_site.py" --show
echo.
set /p PRESET=快選名稱？輸入 matchpn（對號）或 onecharoff（一字之差），自訂請直接按 Enter: 
if not "%PRESET%"=="" (
    set /p CONTACT=請輸入正式更正聯絡信箱（例如 fix@matchpn.tw）: 
    python "%~dp0configure_site.py" --preset "%PRESET%" --contact "%CONTACT%"
) else (
    set /p SNAME=請輸入正式網站名稱（勿含「暫名」或價格字眼）: 
    set /p CONTACT=請輸入正式更正聯絡信箱: 
    set /p BURL=請輸入正式 https:// 網域（例如 https://matchpn.tw）: 
    python "%~dp0configure_site.py" --site-name "%SNAME%" --contact "%CONTACT%" --base-url "%BURL%"
)
pause
