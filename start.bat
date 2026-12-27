@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"
if "%PORT%"=="" set PORT=8000

where uv >nul 2>nul
if errorlevel 1 (
  echo 没有找到 uv。请先安装：https://docs.astral.sh/uv/
  pause
  exit /b 1
)

where npm >nul 2>nul
if errorlevel 1 (
  if exist frontend\dist\index.html (
    echo 没有找到 Node.js，使用上次构建好的页面。
    goto serve
  )
  echo 没有找到 Node.js，无法构建页面。请先安装 Node.js 20 以上。
  pause
  exit /b 1
)

pushd frontend
if not exist node_modules (
  echo 第一次启动，安装前端依赖……
  call npm install || goto fail_front
)
echo 构建页面……
call npm run build || goto fail_front
popd

:serve
echo.
echo 启动中，浏览器会自动打开 http://127.0.0.1:%PORT% 。关闭这个窗口即停止。
echo 同一时间只能开一个：数据库只允许一个程序打开。
echo.
if not "%NO_BROWSER%"=="1" (
  start "" /b powershell -NoProfile -Command "for($i=0;$i -lt 120;$i++){try{Invoke-WebRequest -UseBasicParsing http://127.0.0.1:%PORT%/api/health | Out-Null; Start-Process http://127.0.0.1:%PORT%; break}catch{Start-Sleep -Milliseconds 500}}"
)
uv run uvicorn backend.api.main:app --host 127.0.0.1 --port %PORT%
goto :eof

:fail_front
popd
echo 页面构建失败，见上面的报错。
pause
exit /b 1
