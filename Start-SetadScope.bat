@echo off
setlocal
cd /d "%~dp0"

rem Portable mode must not inherit a machine-wide PostgreSQL URL.
set "DATABASE_URL="
set "SETADSCOPE_DB_BACKEND=sqlite"
set "SETADSCOPE_DATA_DIR=%~dp0data"
set "SETADSCOPE_FRONTEND_DIR=%~dp0frontend_dist"
set "PYTHONUTF8=1"

if not exist "%~dp0data" mkdir "%~dp0data"
if not exist "%~dp0runtime\python.exe" (
    echo SetadScope runtime is missing. Please rebuild or re-extract the portable package.
    pause
    exit /b 1
)

echo Starting SetadScope...
echo Data is stored in: "%~dp0data"
echo Keep this window open while using SetadScope.
echo.

start "" powershell -NoProfile -WindowStyle Hidden -Command "$url='http://127.0.0.1:18081/api/health'; $limit=(Get-Date).AddSeconds(60); while((Get-Date) -lt $limit) { try { $r=Invoke-WebRequest -UseBasicParsing -Uri $url -TimeoutSec 2; if($r.StatusCode -eq 200) { Start-Process 'http://127.0.0.1:18081'; exit 0 } } catch {} ; Start-Sleep -Milliseconds 500 }; Start-Process 'http://127.0.0.1:18081'"

"%~dp0runtime\python.exe" -m uvicorn app.main:app --host 127.0.0.1 --port 18081

echo.
echo SetadScope has stopped.
pause
