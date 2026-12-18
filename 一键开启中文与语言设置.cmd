@echo off
chcp 65001 >nul
title Antigravity i18n Patcher
cd /d "%~dp0"

where python >nul 2>&1
if %errorlevel%==0 goto run_python

where py >nul 2>&1
if %errorlevel%==0 goto run_py

echo [ERROR] Python 3 not found on PATH.
goto done

:run_python
python "%~dp0patch_antigravity_i18n.py" install
goto done

:run_py
py -3 "%~dp0patch_antigravity_i18n.py" install
goto done

:done
echo.
pause
