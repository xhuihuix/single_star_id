@echo off
rem ============================================================================
rem SingleStarID GUI one-click launcher for Windows.
rem Automatically locates the `star-recognition` conda environment or another
rem Python interpreter with PySide6 and pyqtgraph installed.
rem
rem Optional:
rem   set SINGLE_STAR_ID_PYTHON=C:\path\to\python.exe
rem   launch_gui.bat --check
rem ============================================================================
setlocal EnableExtensions
chcp 65001 >nul 2>&1

set "SCRIPT_DIR=%~dp0"
cd /d "%SCRIPT_DIR%"

set "PYTHON_EXE="

if defined SINGLE_STAR_ID_PYTHON call :try_python "%SINGLE_STAR_ID_PYTHON%"
if defined VIRTUAL_ENV call :try_python "%VIRTUAL_ENV%\Scripts\python.exe"
if defined CONDA_PREFIX call :try_python "%CONDA_PREFIX%\python.exe"

call :try_python "%SCRIPT_DIR%.venv\Scripts\python.exe"
call :try_python "%SCRIPT_DIR%venv\Scripts\python.exe"

rem Known conda environment for this project: star-recognition
call :try_python "D:\application\miniconda3\envs\star-recognition\python.exe"
call :try_python "%USERPROFILE%\miniconda3\envs\star-recognition\python.exe"
call :try_python "%USERPROFILE%\anaconda3\envs\star-recognition\python.exe"
call :try_python "%USERPROFILE%\.conda\envs\star-recognition\python.exe"

rem Backward-compatible environment name
call :try_python "D:\application\miniconda3\envs\day-star-flow\python.exe"
call :try_python "%USERPROFILE%\miniconda3\envs\day-star-flow\python.exe"
call :try_python "%USERPROFILE%\anaconda3\envs\day-star-flow\python.exe"
call :try_python "%USERPROFILE%\.conda\envs\day-star-flow\python.exe"

for %%P in (python python3 py) do call :try_python "%%~$PATH:P"

if not defined PYTHON_EXE (
    echo.
    echo [SingleStarID] 未找到包含 PySide6 和 pyqtgraph 的 Python 解释器。
    echo [SingleStarID] 请先在 conda 环境 star-recognition 中安装依赖：
    echo     conda activate star-recognition
    echo     pip install -e ".[gui,dev]"
    echo.
    pause
    exit /b 1
)

echo [SingleStarID] Using Python: %PYTHON_EXE%

if /i "%~1"=="--check" (
    echo [SingleStarID] Environment check passed.
    exit /b 0
)

echo [SingleStarID] Starting GUI...
set "PYTHONPATH=%SCRIPT_DIR%src;%PYTHONPATH%"
"%PYTHON_EXE%" "%SCRIPT_DIR%scripts\launch_gui.py" %*

set "EXIT_CODE=%ERRORLEVEL%"
if not "%EXIT_CODE%"=="0" (
    echo.
    echo [SingleStarID] GUI exited with code %EXIT_CODE%.
    pause
)
exit /b %EXIT_CODE%

:try_python
if defined PYTHON_EXE exit /b 0
if "%~1"=="" exit /b 0
if not exist "%~1" exit /b 0
"%~1" -c "import PySide6, pyqtgraph" >nul 2>&1
if errorlevel 1 exit /b 0
set "PYTHON_EXE=%~1"
exit /b 0
