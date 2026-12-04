@echo off
setlocal
cd /d "%~dp0"

set "ENV_NAME=star-recognition"
where conda >nul 2>nul
if %ERRORLEVEL%==0 (
    call conda activate %ENV_NAME% >nul 2>nul
)

python scripts\launch_web.py %*
if errorlevel 1 (
    echo.
    echo [SingleStarID Web] 启动失败，请确认已安装 web 依赖: pip install -e ".[web,dev]"
    pause
)
