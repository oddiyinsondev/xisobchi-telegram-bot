@echo off
rem Runs the bot, the Web App and the admin site, and starts them again after a crash.
rem start-xisobot.vbs runs this without a window. Run it directly to see the messages.
cd /d "%~dp0"
set PYTHONUTF8=1
set GIGAAM_CACHE=%~dp0models
:run
.venv\Scripts\python.exe -m xisobot
rem A crash can give a negative code, which "if errorlevel 1" would miss.
if "%errorlevel%"=="0" exit /b 0
ping -n 11 127.0.0.1 >nul
goto run
