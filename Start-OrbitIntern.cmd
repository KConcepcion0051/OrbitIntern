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
echo When startup completes, open http://127.0.0.1:%ORBITINTERN_PORT% in your browser.
echo Keep this window open while testing. Press Ctrl+C to stop.
".venv\Scripts\python.exe" -m uvicorn src.main:app --host 127.0.0.1 --port "%ORBITINTERN_PORT%" --no-access-log
if errorlevel 1 goto failed
popd
exit /b 0

:missing_python
echo Python 3.11 or newer is required. Install Python 3.13, then reopen this launcher.
:failed
echo.
echo OrbitIntern could not start. See the error above and the testing guide.
pause
exit /b 1
