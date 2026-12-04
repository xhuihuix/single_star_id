@echo off
setlocal EnableExtensions DisableDelayedExpansion
cd /d "%~dp0" || exit /b 1

set "ENV_NAME=star-recognition"
set "PYTHON_EXE="

rem Use conda.bat so activation modifies this command shell.
if defined CONDA_EXE for %%C in ("%CONDA_EXE%") do call :try_conda "%%~dpC..\condabin\conda.bat"
for /f "delims=" %%C in ('where conda.bat 2^>nul') do call :try_conda "%%C"
for %%D in (
    "D:\application\miniconda3"
    "%USERPROFILE%\miniconda3"
    "%USERPROFILE%\anaconda3"
    "%LOCALAPPDATA%\miniconda3"
    "%ProgramData%\miniconda3"
    "%ProgramData%\anaconda3"
) do call :try_conda "%%~D\condabin\conda.bat"

if defined CONDA_PREFIX call :try_python "%CONDA_PREFIX%\python.exe"
call :try_python "%~dp0.venv\Scripts\python.exe"
for /f "delims=" %%P in ('where python.exe 2^>nul') do call :try_python "%%P"

if not defined PYTHON_EXE goto :missing_python
if /i "%~1"=="--check" (
    echo [SingleStarID Web] Ready: "%PYTHON_EXE%"
    exit /b 0
)

"%PYTHON_EXE%" "%~dp0scripts\launch_web.py" %*
set "LAUNCH_EXIT=%ERRORLEVEL%"
if "%LAUNCH_EXIT%"=="0" exit /b 0
echo [SingleStarID Web] Launcher exited with code %LAUNCH_EXIT%.
pause
exit /b %LAUNCH_EXIT%

:missing_python
echo [SingleStarID Web] No Python environment with the Web dependencies was found.
echo     conda activate %ENV_NAME%
echo     python -m pip install -e ".[web,dev]"
if /i not "%~1"=="--check" pause
exit /b 1

:try_conda
if defined PYTHON_EXE exit /b 0
if not exist "%~1" exit /b 1
call "%~1" activate "%ENV_NAME%" >nul 2>nul
if errorlevel 1 exit /b 1
call :try_python "%CONDA_PREFIX%\python.exe"
exit /b %ERRORLEVEL%

:try_python
if defined PYTHON_EXE exit /b 0
if not exist "%~1" exit /b 1
"%~1" -c "import websockets; from importlib.metadata import version; from runpy import run_path; version('python-multipart'); run_path('scripts/launch_web.py')" >nul 2>nul
if errorlevel 1 exit /b 1
set "PYTHON_EXE=%~1"
exit /b 0
