@echo off
chcp 65001 >nul
echo ============================================================
echo   全站多頁部署打包器 v22（自動同步 P1+P2 截圖 / Schema / Atom）
echo ============================================================
echo [1] 先產出預覽全站包（dist_cloudflare_draft，含 noindex）...
python "%~dp0build_full_site.py" --draft -o "%~dp0dist_cloudflare_draft"
echo.
set /p CONFIRM=確認您已完成本人跨日截圖確認，要自動同步截圖並產出正式部署包 dist_cloudflare 嗎？(輸入 YES 繼續): 
if /i "%CONFIRM%"=="YES" (
    python "%~dp0build_full_site.py" --scan-dir "%~dp0.." --confirm-human -o "%~dp0dist_cloudflare"
    echo 完成！可直接將 %~dp0dist_cloudflare\ 拖入 Cloudflare Pages 上線。
) else (
    echo 已取消正式打包，保留預覽包於 %~dp0dist_cloudflare_draft\。
)
pause
