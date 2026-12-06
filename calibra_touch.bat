@echo off
rem SPDX-License-Identifier: GPL-3.0-or-later
rem Copyright (C) 2026 digitARTI
rem Calibrate the display's touch. Close Grillo before running it.
cd /d "%~dp0"
set PYTHONIOENCODING=utf-8
chcp 65001 >nul
".venv\Scripts\python.exe" tools\calibrate_touch.py %*
pause
