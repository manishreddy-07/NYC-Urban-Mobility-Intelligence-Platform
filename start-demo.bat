@echo off
cd /d "%~dp0"
where py >nul 2>&1
if not errorlevel 1 (
  echo Open http://127.0.0.1:8080/ in your browser. Press Ctrl+C to stop.
  py -m http.server 8080 --bind 127.0.0.1 --directory web/dist
) else (
  where python >nul 2>&1
  if errorlevel 1 (
    echo Install Python 3 first from https://www.python.org/downloads/
    pause
    exit /b 1
  )
  echo Open http://127.0.0.1:8080/ in your browser. Press Ctrl+C to stop.
  python -m http.server 8080 --bind 127.0.0.1 --directory web/dist
)
pause
