@echo off
chcp 65001 >nul
echo 正在掃描截圖資料夾並計算 SHA-256 證據保全清冊...
python "%~dp0evidence_manifest.py" "%~dp0..\04_Windows一鍵本機截圖工具_29頁完整版" -o "%~dp0evidence_out"
pause
