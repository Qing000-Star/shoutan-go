@echo off
setlocal
cd /d "%~dp0"
chcp 65001 >nul

where py >nul 2>nul
if %errorlevel%==0 (
  set "PY=py -3"
) else (
  where python >nul 2>nul
  if %errorlevel%==0 (
    set "PY=python"
  ) else (
    echo.
    echo 没有找到 Python。请安装 Python 3.8 或更新版本，
    echo 安装时勾选 "Add python.exe to PATH"，然后重新双击本文件。
    echo.
    pause
    exit /b 1
  )
)

echo 正在启动手谈，第一次要加载引擎，约 5-10 秒……
%PY% run.py
echo.
echo 服务已停止。按任意键关闭窗口。
pause >nul
