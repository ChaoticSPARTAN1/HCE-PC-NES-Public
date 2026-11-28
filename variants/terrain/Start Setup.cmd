@echo off
if not exist "%~dp0..\..\setup-sources.json" goto standalone
call "%~dp0..\..\Start Setup.cmd" %*
exit /b %ERRORLEVEL%
:standalone
setlocal
pushd "%~dp0" || exit /b 1
where py.exe >nul 2>nul
if errorlevel 1 goto use_python
py.exe -3 -I installer\launch.py %*
set "setup_result=%ERRORLEVEL%"
goto finish
:use_python
where python.exe >nul 2>nul
if errorlevel 1 goto missing_python
python.exe -I installer\launch.py %*
set "setup_result=%ERRORLEVEL%"
goto finish
:missing_python
echo Python 3 with Tkinter is required. Install Python from python.org, then retry.
set "setup_result=1"
:finish
popd
if not "%setup_result%"=="0" if "%~1"=="" pause
exit /b %setup_result%
