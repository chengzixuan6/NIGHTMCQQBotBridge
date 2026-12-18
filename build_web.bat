@echo off
chcp 65001 >nul
setlocal EnableExtensions
cd /d "%~dp0\web"
title NIGHTMCQQBotBridge Web Build

where bun >nul 2>nul
if not errorlevel 1 (
  echo [NIGHTMCQQBotBridge] 使用 bun 安装依赖并构建 WebUI ...
  call bun install
  if errorlevel 1 goto :fail
  call bun run build
  if errorlevel 1 goto :fail
  goto :done
)

where npm >nul 2>nul
if not errorlevel 1 (
  echo [NIGHTMCQQBotBridge] 使用 npm 安装依赖并构建 WebUI ...
  call npm install
  if errorlevel 1 goto :fail
  call npm run build
  if errorlevel 1 goto :fail
  goto :done
)

echo [NIGHTMCQQBotBridge] 未找到 bun 或 npm。请安装 Node.js 18+ 后重试（仅重新构建前端时需要；运行时不需要 Node.js）。
pause
exit /b 1

:fail
echo [NIGHTMCQQBotBridge] 前端构建失败，请查看上方输出。
pause
exit /b 1

:done
echo [NIGHTMCQQBotBridge] WebUI 已构建到 web\dist，重新启动服务后生效。
pause
endlocal
