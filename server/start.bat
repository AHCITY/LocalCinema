@echo off
setlocal
cd /d "%~dp0"
title LocalCinema Server
echo.
echo   LOCALCINEMA
echo   Starting your home cinema...
rem Environment arguments avoid Windows trailing-backslash quote parsing bugs.
if not "%~1"=="" set "MEDIA_DIR=%~1"
if not "%~2"=="" set "PORT=%~2"
python -u server.py
if errorlevel 1 (
  echo.
  echo   Server stopped with an error. See the reason above.
  echo   Python 3 must be installed. Check the media folder and port.
  pause
)
endlocal
