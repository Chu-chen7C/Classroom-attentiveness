@echo off
chcp 65001 >nul
title Classroom Attention - Demo Browser
rem ============================================================
rem  Launch Edge with DirectShow video capture instead of Media Foundation.
rem  Reason: Media Foundation capture is broken on this machine, so Chrome /
rem  Edge / embedded browsers cannot open the physical camera by default.
rem ============================================================

set "EDGE=C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
set "PROFILE=%TEMP%\edge_attention_demo"
set "URL=http://localhost:5188/monitor"

if not exist "%EDGE%" (
    echo Edge not found: %EDGE%
    pause
    exit /b 1
)

echo Opening %URL%
echo Profile: %PROFILE%
"%EDGE%" --user-data-dir="%PROFILE%" --no-first-run --no-default-browser-check --disable-sync ^
 --disable-features=MediaFoundationVideoCapture --new-window "%URL%"
