@echo off
chcp 65001 >nul
setlocal EnableExtensions
cd /d "%~dp0"
title NIGHTMCQQBotBridge
set "PYTHONUTF8=1"
set "PYTHONIOENCODING=utf-8"

set "VENV=.venv"
set "PY=%VENV%\Scripts\python.exe"
set "PORTABLE="

rem 绿色便携版：如果自带 runtime\python（已打包 Python 运行时与全部依赖），直接使用它，无需安装 Python
if exist "runtime\python\python.exe" (
  set "PY=runtime\python\python.exe"
  set "PORTABLE=1"
)

if not defined PORTABLE if not exist "%PY%" (
  echo [NIGHTMCQQBotBridge] 未找到虚拟环境，正在创建 .venv ...
  where py >nul 2>nul
  if not errorlevel 1 (
    py -3.12 -m venv "%VENV%" 2>nul || py -3 -m venv "%VENV%"
  )
  if not exist "%PY%" (
    where python >nul 2>nul
    if not errorlevel 1 python -m venv "%VENV%" 2>nul
  )
  if not exist "%PY%" (
    where uv >nul 2>nul
    if not errorlevel 1 uv venv --python 3.12 "%VENV%"
  )
)

if not exist "%PY%" (
  echo.
  echo [NIGHTMCQQBotBridge] 未找到可用的 Python 3.11 / 3.12。
  echo   请先安装 Python 3.12（勾选 "Add python.exe to PATH"），或使用自带运行时的绿色便携版。
  echo.
  pause
  exit /b 1
)

if not defined PORTABLE if not exist "%VENV%\.deps_ok" (
  echo [NIGHTMCQQBotBridge] 首次启动：正在安装 Python 依赖，可能需要几分钟 ...
  set "DEPS_FAILED=1"
  "%PY%" -m ensurepip --upgrade >nul 2>nul
  "%PY%" -m pip --version >nul 2>nul
  if not errorlevel 1 (
    "%PY%" -m pip install --upgrade pip >nul 2>nul
    "%PY%" -m pip install -r requirements.txt
    if not errorlevel 1 set "DEPS_FAILED="
  )
  if defined DEPS_FAILED (
    where uv >nul 2>nul
    if not errorlevel 1 (
      echo [NIGHTMCQQBotBridge] 尝试使用 uv 安装依赖 ...
      uv pip install --python "%PY%" -r requirements.txt
      if not errorlevel 1 set "DEPS_FAILED="
    )
  )
  if defined DEPS_FAILED (
    echo.
    echo [NIGHTMCQQBotBridge] 依赖安装失败，请检查网络连接后重试（可手动执行：.venv\Scripts\python.exe -m pip install -r requirements.txt）。
    pause
    exit /b 1
  )
  echo ok> "%VENV%\.deps_ok"
)

rem 读取配置中的 WebUI 监听地址（首次会自动生成默认 data\config.json）
"%PY%" -c "from app.config import ConfigStore; from app.paths import CONFIG_FILE; c=ConfigStore(CONFIG_FILE); print('http://%s:%s' %% (c.get('server','host',default='127.0.0.1'), c.get('server','port',default=18765)))" > "%TEMP%\nightmcqqbotbridge_url.txt" 2>nul
set "WEBURL=http://127.0.0.1:18765"
set /p WEBURL=<"%TEMP%\nightmcqqbotbridge_url.txt"
if "%WEBURL%"=="" set "WEBURL=http://127.0.0.1:18765"

if not defined QQB_NO_BROWSER (
  echo [NIGHTMCQQBotBridge] 启动后会自动打开浏览器：%WEBURL%
  start "" /b "%PY%" -c "import time, webbrowser; time.sleep(3); webbrowser.open(r'%WEBURL%')"
)

echo [NIGHTMCQQBotBridge] 正在启动服务，关闭本窗口即可停止服务 ...
echo [NIGHTMCQQBotBridge] WebUI：%WEBURL%
"%PY%" -m app.run
if errorlevel 1 (
  echo.
  echo [NIGHTMCQQBotBridge] 服务异常退出，请查看上方错误信息或 logs\app.log。
  pause
)
endlocal
