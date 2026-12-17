@echo off
title Building The Curator
cd /d "%~dp0"
echo.
echo  Building The Curator. This takes a minute or two the first time.
echo.
set PY=
where py >nul 2>nul && set PY=py -3
if not defined PY (where python >nul 2>nul && set PY=python)
if not defined PY (
  echo  Python wasn't found on this PC. Install it from python.org, then run this again.
  pause & exit /b 1
)

echo  1/3  Installing the build tools (pywebview, PyInstaller)...
%PY% -m pip install --upgrade --quiet pywebview pyinstaller
if errorlevel 1 (
  echo  Installing failed. Check your internet connection and run this again.
  pause & exit /b 1
)
%PY% -c "import webview" >nul 2>nul || echo  Note: the window library didn't load, so the app will open in an Edge app window instead.

echo  2/3  Building The Curator.exe...
%PY% -m PyInstaller --noconfirm --clean --windowed --name "The Curator" --icon "%~dp0curator.ico" --distpath "%~dp0." --workpath "%TEMP%\curator-build" --specpath "%TEMP%\curator-build" ^
  "%~dp0launcher.py"
if not exist "%~dp0The Curator\The Curator.exe" (
  echo  The build didn't finish. Scroll up for the error.
  pause & exit /b 1
)

echo  3/3  Adding The Curator to the Start menu and the desktop...
powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "$s=New-Object -ComObject WScript.Shell; $exe='%~dp0The Curator\The Curator.exe';" ^
  "foreach($dir in @([Environment]::GetFolderPath('Programs'),[Environment]::GetFolderPath('Desktop'))){$o=Join-Path $dir 'Curator.lnk'; if(Test-Path $o){Remove-Item $o}};" ^
  "foreach($dir in @([Environment]::GetFolderPath('Programs'),[Environment]::GetFolderPath('Desktop'))){" ^
  "$l=$s.CreateShortcut((Join-Path $dir 'The Curator.lnk')); $l.TargetPath=$exe; $l.WorkingDirectory=(Split-Path $exe);" ^
  "$l.IconLocation=$exe+',0'; $l.Description='Music taste curator'; $l.Save()}"

echo.
echo  Done. The Curator is in your Start menu and on your desktop.
echo  Starting it now...
start "" "%~dp0The Curator\The Curator.exe"
timeout /t 4 >nul
