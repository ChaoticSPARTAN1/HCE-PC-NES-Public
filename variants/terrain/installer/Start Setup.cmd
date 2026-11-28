@echo off
if not exist "%~dp0..\..\..\setup-sources.json" goto standalone
call "%~dp0..\..\..\Start Setup.cmd" %*
exit /b %ERRORLEVEL%
:standalone
cd /d "%~dp0.."
python -I "%~dp0launch.py"
