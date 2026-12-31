@echo off
rem Windows: double-click this file. Needs Python 3.11+ and, the first time, Node 22+.
cd /d "%~dp0"
py -3 -c "import sys; sys.exit(sys.version_info < (3, 11))" || (echo Python 3.11 ya naya install karein: https://www.python.org/downloads/ & pause & exit /b 1)
if exist .env for /f "usebackq eol=# tokens=1,* delims==" %%a in (".env") do if not "%%b"=="" set "%%a=%%b"
if not exist backend\.venv echo [1/3] Python setup ho raha hai...
if not exist backend\.venv py -3 -m venv backend\.venv || (pause & exit /b 1)
fc /b backend\requirements.txt backend\.venv\installed.txt >nul 2>&1
if errorlevel 1 (
  echo [2/3] Packages install ho rahe hain. 5 se 10 minute lag sakte hain, window band na karein...
  backend\.venv\Scripts\python -m pip install --disable-pip-version-check -r backend\requirements.txt || (pause & exit /b 1)
  copy /y backend\requirements.txt backend\.venv\installed.txt >nul
)
if not exist frontend\dist\index.html (
  where npm >nul 2>&1 || (echo Node.js 22 ya naya install karein: https://nodejs.org/ & pause & exit /b 1)
  echo [3/3] Screens ban rahi hain...
  pushd frontend
  call npm ci --no-audit --no-fund || (popd & pause & exit /b 1)
  call npm run build || (popd & pause & exit /b 1)
  popd
)
echo TradeMind AI: http://localhost:8000   (band karne ke liye Ctrl+C)
cd backend
.venv\Scripts\python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --log-level warning --no-server-header
pause
