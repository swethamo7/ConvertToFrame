@echo off
setlocal
title Convert to Frame - install
set "SRC=%~dp0"
set "ADDINS=%APPDATA%\Autodesk\Revit\Addins\2027"

echo.
echo   Convert to Frame - installer
echo   ============================
echo.

rem ---------- 1. checks ----------
if not exist "C:\Program Files\Autodesk\Revit 2027\Revit.exe" (
  echo   Revit 2027 was not found. Please install Revit 2027 first.
  goto fail
)
set "PY="
where py >nul 2>nul
if not errorlevel 1 set "PY=py -3"
if not defined PY (
  where python >nul 2>nul
  if not errorlevel 1 set "PY=python"
)
if defined PY (
  %PY% --version >nul 2>nul
  if errorlevel 1 set "PY="
)
if not defined PY (
  echo   Python 3 was not found.
  echo   Install it from https://www.python.org/downloads/
  echo   and tick "Add python.exe to PATH" during setup, then run this again.
  goto fail
)
echo   Found Revit 2027 and Python.

rem ---------- 2. where to install ----------
set "DEST=%LOCALAPPDATA%\ConvertToFrame"
set /p "DEST=  Install to which folder? (press Enter for %DEST%): "
echo.

rem ---------- 3. copy the files (keep the user's settings if re-installing) ----------
echo   Copying files...
set "EXCL=install.bat"
if exist "%DEST%\settings.json" set "EXCL=%EXCL% settings.json"
robocopy "%SRC%." "%DEST%" /E /NFL /NDL /NJH /NJS /NP /XF %EXCL% >nul
if errorlevel 8 (
  echo   Copying failed. Try running this file as administrator, or choose another folder.
  goto fail
)
powershell -NoProfile -Command "Get-ChildItem -LiteralPath '%DEST%' -Recurse | Unblock-File" >nul 2>nul

rem ---------- 4. Python environment and packages ----------
echo   Setting up Python (this can take a few minutes)...
if not exist "%DEST%\.venv\Scripts\python.exe" %PY% -m venv "%DEST%\.venv"
"%DEST%\.venv\Scripts\python.exe" -m pip install --disable-pip-version-check -q -r "%DEST%\requirements.txt"
if errorlevel 1 (
  echo   Installing the Python packages failed. Check your internet connection and run this again.
  goto fail
)

rem ---------- 5. tell the add-in where its files are ----------
(echo %DEST%)> "%DEST%\addin\root.txt"

rem ---------- 6. register the add-in with Revit ----------
if not exist "%ADDINS%" mkdir "%ADDINS%"
(
echo ^<?xml version="1.0" encoding="utf-8"?^>
echo ^<RevitAddIns^>
echo   ^<AddIn Type="Application"^>
echo     ^<Name^>Convert to Frame^</Name^>
echo     ^<Assembly^>%DEST%\addin\ConvertToFrameAddIn.dll^</Assembly^>
echo     ^<AddInId^>C07B8C9D-AEBF-4C01-A2D3-5E6F7A8B9CAD^</AddInId^>
echo     ^<FullClassName^>ConvertToFrameAddIn.App^</FullClassName^>
echo     ^<VendorId^>CTF^</VendorId^>
echo     ^<VendorDescription^>Convert to Frame^</VendorDescription^>
echo   ^</AddIn^>
echo ^</RevitAddIns^>
)> "%ADDINS%\ConvertToFrame.addin"

echo.
echo   Done! Open Revit 2027 and look for the "Convert to Frame" tab.
echo   Installed in: %DEST%
echo.
pause
exit /b 0

:fail
echo.
echo   Installation did not finish.
pause
exit /b 1