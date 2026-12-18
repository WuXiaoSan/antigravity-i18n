@echo off
chcp 65001 >nul
title Antigravity Desktop Official i18n Enabler
cd /d "%~dp0"

py -3 -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 8) else 1)" >nul 2>&1
if %errorlevel%==0 goto run_py

python -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 8) else 1)" >nul 2>&1
if %errorlevel%==0 goto run_python

echo [ERROR] Python 3.8+ not found. Please install Python 3 from https://www.python.org/downloads/
goto done

:run_py
py -3 "%~dp0patch_antigravity_i18n.py" install --lang en
goto done

:run_python
python "%~dp0patch_antigravity_i18n.py" install --lang en
goto done

:done
echo.
pause
