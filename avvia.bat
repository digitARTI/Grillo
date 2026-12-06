@echo off
rem SPDX-License-Identifier: GPL-3.0-or-later
rem Copyright (C) 2026 digitARTI
rem Start Grillo with the project's Python environment.
cd /d "%~dp0"
set PYTHONIOENCODING=utf-8
chcp 65001 >nul
if not exist ".venv\Scripts\python.exe" (
    echo Grillo's Python environment is missing. Create it as described in the README and try again.
    pause
    exit /b 1
)
".venv\Scripts\python.exe" -m avvio
if errorlevel 1 (
    echo Grillo stopped with an error. The details are in the logs folder.
    pause
)
