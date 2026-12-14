@echo off
setlocal
cd /d "%~dp0"
chcp 65001 >nul

rem 桌面版：起服务 -> 用 Edge/Chrome 的“应用窗口”打开，隐藏地址栏和标签，像个独立程序
set "URL=http://127.0.0.1:8765/desktop"

rem 已有实例就直接开窗口
netstat -ano | findstr /C:"127.0.0.1:8765" >nul 2>nul
if %errorlevel%==0 goto openwin

where py >nul 2>nul
if %errorlevel%==0 (set "PY=py -3") else (set "PY=python")

echo 正在启动手谈（桌面版），首次要加载引擎，约 5-10 秒……
start "" /b %PY% run.py --no-browser
rem 等服务起来（最多 20 秒）
set /a n=0
:wait
timeout /t 1 >nul
netstat -ano | findstr /C:"127.0.0.1:8765" >nul 2>nul
if %errorlevel%==0 goto openwin
set /a n+=1
if %n% lss 20 goto wait
echo 服务没起来，请双击 start.bat 看报错。
pause
exit /b 1

:openwin
set "EDGE=%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe"
set "CHROME=%ProgramFiles%\Google\Chrome\Application\chrome.exe"
if exist "%EDGE%" (
  start "" "%EDGE%" --app=%URL% --window-size=1440,900
) else if exist "%CHROME%" (
  start "" "%CHROME%" --app=%URL% --window-size=1440,900
) else (
  start "" "%URL%"
)
exit /b 0
