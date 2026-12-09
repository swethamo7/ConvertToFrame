@echo off
setlocal
title Convert to Frame - uninstall
set "DEST=%~dp0"
set "DEST=%DEST:~0,-1%"

echo.
echo   This removes Convert to Frame from Revit and deletes:
echo   %DEST%
echo   (your drawings in data\input are deleted too - copy them somewhere first if you need them)
echo.
set /p "OK=  Type YES to continue: "
if /i not "%OK%"=="YES" (
  echo   Cancelled.
  pause
  exit /b 0
)

del "%APPDATA%\Autodesk\Revit\Addins\2027\ConvertToFrame.addin" >nul 2>nul
echo   Removed from Revit. Deleting the files...
cd /d "%TEMP%"
(goto) 2>nul & rmdir /s /q "%DEST%"