@echo off
chcp 65001 >nul
setlocal EnableExtensions
cd /d "%~dp0"
title NIGHTMCQQBotBridge Dev
set "PYTHONUTF8=1"
set "PYTHONIOENCODING=utf-8"

rem 开发模式：
rem   dev.bat        仅后端热重载（uvicorn --reload），WebUI 使用已构建的 web\dist
rem   dev.bat web    同时启动前端 Vite 开发服务器（需要 Node.js 或 bun），访问 http://127.0.0.1:5173

set "VENV=.venv"
set "PY=%VENV%\Scripts\python.exe"
set "PORTABLE="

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
  echo [NIGHTMCQQBotBridge] 未找到可用的 Python 3.11 / 3.12，请先安装 Python 并加入 PATH（或使用自带运行时的绿色便携版）。
  pause
  exit /b 1
)

if not defined PORTABLE if not exist "%VENV%\.deps_ok" (
  echo [NIGHTMCQQBotBridge] 正在安装 Python 依赖 ...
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
      uv pip install --python "%PY%" -r requirements.txt
      if not errorlevel 1 set "DEPS_FAILED="
    )
  )
  if defined DEPS_FAILED (
    echo [NIGHTMCQQBotBridge] 依赖安装失败。
    pause
    exit /b 1
  )
  echo ok> "%VENV%\.deps_ok"
)

"%PY%" -c "from app.config import ConfigStore; from app.paths import CONFIG_FILE; c=ConfigStore(CONFIG_FILE); print('http://%s:%s' %% (c.get('server','host',default='127.0.0.1'), c.get('server','port',default=18765)))" > "%TEMP%\nightmcqqbotbridge_url.txt" 2>nul
set "WEBURL=http://127.0.0.1:18765"
set /p WEBURL=<"%TEMP%\nightmcqqbotbridge_url.txt"
if "%WEBURL%"=="" set "WEBURL=http://127.0.0.1:18765"

if /i "%~1"=="web" (
  echo [NIGHTMCQQBotBridge] 正在启动前端 Vite 开发服务器 ...
  where bun >nul 2>nul
  if not errorlevel 1 (
    start "NIGHTMCQQBotBridge Vite Dev" cmd /k "cd /d "%~dp0web" && bun run dev"
  ) else (
    where npm >nul 2>nul
    if not errorlevel 1 (
      start "NIGHTMCQQBotBridge Vite Dev" cmd /k "cd /d "%~dp0web" && npm run dev"
    ) else (
      echo [NIGHTMCQQBotBridge] 未找到 bun 或 npm，跳过前端开发服务器（继续使用 web\dist 构建产物）。
    )
  )
  if not defined QQB_NO_BROWSER start "" /b "%PY%" -c "import time, webbrowser; time.sleep(4); webbrowser.open('http://127.0.0.1:5173')"
) else (
  if not defined QQB_NO_BROWSER start "" /b "%PY%" -c "import time, webbrowser; time.sleep(3); webbrowser.open(r'%WEBURL%')"
)

echo [NIGHTMCQQBotBridge] 开发模式启动（代码变更自动重载）：%WEBURL%
"%PY%" -m app.run --reload
if errorlevel 1 (
  echo [NIGHTMCQQBotBridge] 服务异常退出，请查看上方错误信息。
  pause
)
endlocal
