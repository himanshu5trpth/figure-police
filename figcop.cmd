@echo off
setlocal
set "SCRIPT_DIR=%~dp0"
python "%SCRIPT_DIR%figure-police\scripts\figcop.py" %*
exit /b %ERRORLEVEL%
