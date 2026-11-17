@echo off
REM Windows entry for the same standalone CraftMaster lifecycle.
where py >nul 2>nul
if not errorlevel 1 goto use_py
where python >nul 2>nul
if not errorlevel 1 goto use_python
echo [CRAFTMASTER] Python 3 required during Setup. 1>&2
exit /b 1
:use_py
py -3 "%~dp0Cinter" %*
exit /b %ERRORLEVEL%
:use_python
python "%~dp0Cinter" %*
exit /b %ERRORLEVEL%
