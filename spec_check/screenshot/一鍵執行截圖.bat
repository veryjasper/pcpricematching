@echo off
chcp 65001 >nul
echo 啟動 29 頁一鍵本機截圖工具...
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0capture_screenshots.ps1"
pause
