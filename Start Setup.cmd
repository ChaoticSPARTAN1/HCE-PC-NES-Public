@echo off
setlocal
pushd "%~dp0" || exit /b 1
set "PYROOT=tools-local\nes-python-3.12.16"
if exist "%PYROOT%\python.exe" goto ready
echo Preparing project-local Python for the NES installer...
set "PYARCHIVE=https://github.com/astral-sh/python-build-standalone/releases/download/20261124/cpython-3.12.16%%2B20261124-x86_64-pc-windows-msvc-install_only.tar.gz"
set "PYHASH=8152ff5b6c6c044ddbbaa3531dda59cb9ce5bd6cb670d4c9ac2e3ab91afa8778"
set "STAGE=tools-local\python-%RANDOM%-%RANDOM%-%RANDOM%"
powershell.exe -NoProfile -NonInteractive -Command "$p=Get-Item -LiteralPath 'tools-local' -ErrorAction SilentlyContinue; if($p -and ($p.Attributes -band [IO.FileAttributes]::ReparsePoint)){exit 1}; exit 0"
if errorlevel 1 goto failed
mkdir "%STAGE%" || goto failed
curl.exe --fail --location --silent --show-error --output "%STAGE%\runtime.tar.gz" "%PYARCHIVE%"
if errorlevel 1 goto failed
powershell.exe -NoProfile -NonInteractive -Command "$ErrorActionPreference='Stop'; $s=[IO.File]::OpenRead((Join-Path $env:STAGE 'runtime.tar.gz')); try {$h=[BitConverter]::ToString([Security.Cryptography.SHA256]::Create().ComputeHash($s)).Replace('-',''); if($h -ne $env:PYHASH){throw 'Python download verification failed'}} finally {$s.Dispose()}"
if errorlevel 1 goto failed
tar.exe -xzf "%STAGE%\runtime.tar.gz" -C "%STAGE%"
if errorlevel 1 goto failed
powershell.exe -NoProfile -NonInteractive -Command "$ErrorActionPreference='Stop'; $cache=[IO.Path]::GetFullPath('tools-local'); $stage=[IO.Path]::GetFullPath($env:STAGE); $dest=[IO.Path]::GetFullPath($env:PYROOT); if([IO.Path]::GetDirectoryName($stage) -ne $cache -or [IO.Path]::GetDirectoryName($dest) -ne $cache){throw 'Invalid tool folder'}; [IO.Directory]::Move((Join-Path $stage 'python'),$dest); [IO.File]::Delete((Join-Path $stage 'runtime.tar.gz')); [IO.Directory]::Delete($stage)"
if errorlevel 1 goto failed
:ready
"%PYROOT%\python.exe" -I installer\setup_developer.py %*
set "result=%ERRORLEVEL%"
goto finish
:failed
echo Development runtime preparation failed. See the message above.
set "result=1"
:finish
popd
if not "%result%"=="0" if "%~1"=="" pause
exit /b %result%
