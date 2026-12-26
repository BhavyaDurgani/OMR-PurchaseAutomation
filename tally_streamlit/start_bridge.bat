@echo off
set TALLY_BRIDGE_TOKEN=OmrTally@2026
title TallyPrime + PDF DMS Bridge Server
cd /d "%~dp0\.."

echo ============================================================
echo  Starting TallyBridge on http://127.0.0.1:9001
echo  Keep this window open while colleagues use Streamlit Cloud.
echo ============================================================

start "TallyBridge Server" cmd /k "python tally_bridge\bridge_server.py"

where cloudflared >nul 2>nul
if %ERRORLEVEL% EQU 0 (
    echo Starting Cloudflare Tunnel to http://127.0.0.1:9001 ...
    echo Copy the https://...trycloudflare.com URL into Streamlit Sidebar -> Tally Bridge URL.
    cloudflared tunnel --url http://127.0.0.1:9001
) else (
    echo.
    echo [INFO] cloudflared not found in PATH.
    echo Install it with: winget install --id Cloudflare.cloudflared
    echo Then run: cloudflared tunnel --url http://127.0.0.1:9001
    pause
)
