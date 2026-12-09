@echo off
setlocal
set "ROOT=%~dp0"
set "OUT=%ROOT%dist\ConvertToFrame_v1"
set "BUILD=%ROOT%revit_addin\ConvertToFrameAddIn\bin\Release\net10.0-windows"

if not exist "%BUILD%\ConvertToFrameAddIn.dll" (
  echo Release build not found in:
  echo   %BUILD%
  echo In Visual Studio choose "Release" at the top, then Build - Build Solution.
  pause
  exit /b 1
)

if exist "%OUT%" rmdir /s /q "%OUT%"
mkdir "%OUT%\addin" "%OUT%\python" "%OUT%\icons" "%OUT%\data\input" "%OUT%\data\output" 

copy "%BUILD%\*.dll"        "%OUT%\addin\"  >nul
copy "%BUILD%\*.deps.json"  "%OUT%\addin\"  >nul
copy "%ROOT%python\*.py"    "%OUT%\python\" >nul
copy "%ROOT%icons\*_32.png" "%OUT%\icons\"  >nul
copy "%ROOT%icons\*_16.png" "%OUT%\icons\"  >nul
copy "%ROOT%requirements.txt"               "%OUT%\" >nul
copy "%ROOT%installer\install.bat"          "%OUT%\" >nul
copy "%ROOT%installer\uninstall.bat"        "%OUT%\" >nul
copy "%ROOT%installer\README.txt"           "%OUT%\" >nul
copy "%ROOT%installer\settings_default.json" "%OUT%\settings.json" >nul
copy "%ROOT%data\input\test_plan_02_gf.dxf" "%OUT%\data\input\sample_gf.dxf" >nul
copy "%ROOT%data\input\test_plan_02_ff.dxf" "%OUT%\data\input\sample_ff.dxf" >nul

if exist "%ROOT%dist\ConvertToFrame_v1.zip" del "%ROOT%dist\ConvertToFrame_v1.zip"
powershell -NoProfile -Command "Compress-Archive -Path '%OUT%\*' -DestinationPath '%ROOT%dist\ConvertToFrame_v1.zip'"

echo.
echo Package ready: %OUT%
echo Zip ready:     %ROOT%dist\ConvertToFrame_v1.zip
pause