@echo off
REM Builds MHWModManager (folder mode) and zips it, with 7-Zip embedded.
REM Requires: Python, and 7-Zip installed (its 7z.exe/7z.dll are copied into the build).

set SEVENZIP=%ProgramFiles%\7-Zip
if not exist "%SEVENZIP%\7z.exe" (
    echo 7-Zip not found in "%SEVENZIP%". Install it from https://7-zip.org first.
    exit /b 1
)

pip install pyinstaller py7zr rarfile || exit /b 1

REM Clean previous builds so nothing stale is reused
if exist build rmdir /s /q build
if exist dist rmdir /s /q dist
if exist MHWModManager.spec del MHWModManager.spec

pyinstaller --onedir --noconsole --name MHWModManager --collect-all py7zr ^
  --add-binary "%SEVENZIP%\7z.exe;7zip" ^
  --add-binary "%SEVENZIP%\7z.dll;7zip" ^
  --add-data "%SEVENZIP%\License.txt;7zip" ^
  modmanager.py || exit /b 1

powershell -NoProfile -Command "Compress-Archive -Path 'dist\MHWModManager' -DestinationPath 'dist\MHWModManager.zip' -Force" || exit /b 1

echo.
echo Done: dist\MHWModManager.zip
