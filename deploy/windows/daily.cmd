@echo off
rem FundANA daily pipeline launcher (native Windows).
rem Used by the "FundANA-Daily" scheduled task; double-click also works.
setlocal
set "ROOT=%~dp0..\.."
pushd "%ROOT%" || exit /b 1
set "PY=%ROOT%\.venv\Scripts\python.exe"
if not exist "%PY%" set "PY=python"
if not exist "var\logs" mkdir "var\logs"
echo [%DATE% %TIME%] daily start>>"var\logs\daily.log"
"%PY%" -X utf8 -m fundana daily --quiet >>"var\logs\daily.log" 2>&1
set "RC=%ERRORLEVEL%"
echo [%DATE% %TIME%] daily end rc=%RC%>>"var\logs\daily.log"
popd
exit /b %RC%
