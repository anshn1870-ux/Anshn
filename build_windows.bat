@echo off
REM Builds CueScribe on Windows. Needs Python 3.12 from python.org (tick "Add to PATH").
REM Optional: Inno Setup 6 (jrsoftware.org) to also make CueScribe-Setup.exe.
setlocal
cd /d "%~dp0"
where py >nul 2>nul && (set PY=py -3.12) || (set PY=python)
%PY% --version || (echo Please install Python 3.12 from https://www.python.org/downloads/ & pause & exit /b 1)
%PY% -m venv .venv || goto :err
call .venv\Scripts\activate.bat
python -m pip install --upgrade pip
pip install -r requirements.txt pyinstaller || goto :err
pushd packaging
pyinstaller --noconfirm --distpath ..\dist --workpath ..\build cuescribe.spec || goto :err
set ISCC="%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe"
if exist %ISCC% (%ISCC% windows-installer.iss) else (echo Inno Setup not found - skipping installer, portable app is in dist\CueScribe)
popd
echo.
echo Done. Installer: dist\CueScribe-Setup-*.exe   Portable app: dist\CueScribe\CueScribe.exe
pause
exit /b 0
:err
echo Build failed.
pause
exit /b 1
