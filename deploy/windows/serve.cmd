@echo off
rem FundANA web server launcher (native Windows).
rem Used by the "FundANA-Web" scheduled task; double-click also works.
setlocal
set "ROOT=%~dp0..\.."
pushd "%ROOT%" || exit /b 1
set "PY=%ROOT%\.venv\Scripts\python.exe"
if not exist "%PY%" set "PY=python"
if not defined FUNDANA_HOST set "FUNDANA_HOST=0.0.0.0"
if not defined FUNDANA_PORT set "FUNDANA_PORT=8091"
if not exist "var\logs" mkdir "var\logs"
echo [%DATE% %TIME%] serve start host=%FUNDANA_HOST% port=%FUNDANA_PORT%>>"var\logs\web.log"
"%PY%" -X utf8 -m fundana serve --host %FUNDANA_HOST% --port %FUNDANA_PORT% >>"var\logs\web.log" 2>&1
echo [%DATE% %TIME%] serve exit rc=%ERRORLEVEL%>>"var\logs\web.log"
popd
exit /b 0
