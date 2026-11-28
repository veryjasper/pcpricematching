@echo off
chcp 65001 >nul
echo ============================================================
echo   正式上線前零失誤總檢（Preflight Gate v23）
echo ============================================================
set DIST_ARG=
if exist "%~dp0dist_cloudflare\deploy_manifest_sha256.json" (
    set DIST_ARG=--dist-dir "%~dp0dist_cloudflare"
)
python "%~dp0preflight_launch_check.py" --scan-dir "%~dp0.." %DIST_ARG%
echo.
pause
