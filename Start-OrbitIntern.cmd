@echo off
setlocal
pushd "%~dp0" || goto failed

if exist ".venv\Scripts\python.exe" goto dependencies
echo Creating a local Python environment...
if defined ORBITINTERN_PYTHON goto configured_python
py -3 -c "import sys; sys.exit(not (sys.version_info >= (3, 11)))" >nul 2>&1
if not errorlevel 1 goto py_launcher
python -c "import sys; sys.exit(not (sys.version_info >= (3, 11)))" >nul 2>&1
if errorlevel 1 goto missing_python
python -m venv .venv || goto failed
goto dependencies

:py_launcher
py -3 -m venv .venv || goto failed
goto dependencies

:configured_python
"%ORBITINTERN_PYTHON%" -c "import sys; sys.exit(not (sys.version_info >= (3, 11)))" || goto missing_python
"%ORBITINTERN_PYTHON%" -m venv .venv || goto failed

:dependencies
if exist ".venv\orbitintern-runtime.txt" (
    fc /b "requirements.runtime.txt" ".venv\orbitintern-runtime.txt" >nul 2>&1
    if not errorlevel 1 goto run
)
echo Installing OrbitIntern dependencies. Internet access is needed on first run.
".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -r requirements.runtime.txt || goto failed
copy /y "requirements.runtime.txt" ".venv\orbitintern-runtime.txt" >nul || goto failed

:run
if not defined ORBITINTERN_PORT set "ORBITINTERN_PORT=8000"
echo.
echo OrbitIntern will open in your browser at http://127.0.0.1:%ORBITINTERN_PORT% when it is ready.
echo Keep this window open while you use it. Press Ctrl+C or close this window to stop.
rem Open the browser once the server answers (set ORBITINTERN_NO_BROWSER=1 to skip).
if not defined ORBITINTERN_NO_BROWSER start "" /b powershell -NoProfile -WindowStyle Hidden -Command "$u='http://127.0.0.1:%ORBITINTERN_PORT%'; for($i=0; $i -lt 90; $i++){ try { Invoke-WebRequest -UseBasicParsing ($u + '/api/health') -TimeoutSec 2 | Out-Null; Start-Process $u; break } catch { Start-Sleep -Seconds 1 } }"
".venv\Scripts\python.exe" -m uvicorn src.main:app --host 127.0.0.1 --port "%ORBITINTERN_PORT%" --no-access-log
if errorlevel 1 goto failed
popd
exit /b 0

:missing_python
echo Python 3.11 or newer is required and was not found.
where winget >nul 2>&1
if errorlevel 1 goto python_manual
choice /c YN /m "Install Python 3.13 for your Windows account now using winget"
if errorlevel 2 goto python_manual
winget install -e --id Python.Python.3.13 --scope user --accept-package-agreements --accept-source-agreements
if errorlevel 1 goto python_manual
echo.
echo Python is installed. Close this window, then double-click Start-OrbitIntern.cmd again.
pause
exit /b 0

:python_manual
echo Install Python 3.13 from https://www.python.org/downloads/ and tick "Add python.exe to PATH",
echo then double-click Start-OrbitIntern.cmd again.
:failed
echo.
echo OrbitIntern could not start. See the error above and the testing guide.
pause
exit /b 1
