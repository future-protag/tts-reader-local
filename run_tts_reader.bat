@echo off
setlocal
cd /d "%~dp0"

:: Locate Python (AI Stack shared venv -> local .venv -> py launcher)
if exist "D:\Python\venvs\tts\Scripts\python.exe" (
    set "PY=D:\Python\venvs\tts\Scripts\python.exe"
) else if exist "%~dp0.venv\Scripts\python.exe" (
    set "PY=%~dp0.venv\Scripts\python.exe"
) else (
    set "PY=py"
)

set "EXTRA_ARGS="
if /i "%~1"=="--allow-duplicate" goto :elevate

:: Check if TTS Reader is already running (e.g. started by AI Tray) BEFORE UAC
"%PY%" -c "import ctypes,sys; h=ctypes.windll.kernel32.OpenMutexW(0x100000,False,'Local\\AIStack_TTSReader_Mutex'); ctypes.windll.kernel32.CloseHandle(h) if h else None; sys.exit(1 if h else 0)"
if %errorlevel% neq 0 (
    echo ========================================================
    echo   [!] TTS Reader is already running
    echo       ^(likely started automatically by AI Tray^).
    echo ========================================================
    set /p "CHOICE=  Start another copy anyway? [y/N]: "
    if /i not "%CHOICE%"=="y" if /i not "%CHOICE%"=="yes" (
        echo   Exiting.
        timeout /t 2 >nul
        exit /b 0
    )
    set "EXTRA_ARGS=--allow-duplicate"
)

:elevate
:: Request Administrator privileges (optional for hotkeys over elevated windows)
net session >nul 2>&1
if %errorlevel% neq 0 (
    echo Requesting Administrator privileges...
    powershell -Command "Start-Process '%~f0' -ArgumentList '%EXTRA_ARGS%' -Verb RunAs"
    exit /b
)

if exist "D:\AI\hf-cache" set "HF_HOME=D:\AI\hf-cache"
"%PY%" tts_reader.py %* %EXTRA_ARGS%
pause
