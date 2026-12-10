@echo off
REM ============================================================================
REM ADAVIS Zenon SCADA Ingestion Connector - Windows Service Installer (NSSM)
REM ============================================================================
REM Run this script as Administrator on the SCADA PC (ACG-PC)

set SERVICE_NAME=AdavisZenonConnector
set SCRIPT_DIR=%~dp0..
set PYTHON_EXE=python.exe
set MAIN_SCRIPT=%SCRIPT_DIR%\main.py
set LOG_DIR=%SCRIPT_DIR%\logs

echo [*] Installing %SERVICE_NAME% as a background Windows Service...

REM Verify NSSM is in path or current directory
where nssm >nul 2>nul
if %ERRORLEVEL% neq 0 (
    echo [ERROR] NSSM (Non-Sucking Service Manager) not found in PATH.
    echo Please download NSSM from https://nssm.cc/ and place it in System32 or alongside this script.
    pause
    exit /b 1
)

REM Stop and remove existing service if present
nssm stop %SERVICE_NAME% >nul 2>nul
nssm remove %SERVICE_NAME% confirm >nul 2>nul

REM Install new service
nssm install %SERVICE_NAME% "%PYTHON_EXE%" "%MAIN_SCRIPT%"
nssm set %SERVICE_NAME% AppDirectory "%SCRIPT_DIR%"
nssm set %SERVICE_NAME% Description "ADAVIS Real-Time Zenon SCADA Ingestion Connector"
nssm set %SERVICE_NAME% Start SERVICE_AUTO_START

REM Configure Standard Output and Error Logs
if not exist "%LOG_DIR%" mkdir "%LOG_DIR%"
nssm set %SERVICE_NAME% AppStdout "%LOG_DIR%\windows_service_stdout.log"
nssm set %SERVICE_NAME% AppStderr "%LOG_DIR%\windows_service_stderr.log"

REM Configure Auto-Restart on Crash
nssm set %SERVICE_NAME% AppExit Default Restart
nssm set %SERVICE_NAME% AppRestartDelay 5000

REM Start Service
nssm start %SERVICE_NAME%

echo [*] %SERVICE_NAME% successfully installed and started!
echo [*] View live logs at: %LOG_DIR%\windows_service_stdout.log
pause
