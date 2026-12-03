@echo off
rem SPDX-License-Identifier: GPL-3.0-or-later
rem Copyright (C) 2026 digitARTI
rem Mostra sul display tutti gli stati di Grillo. Chiudi Grillo prima di lanciarla.
cd /d "%~dp0"
set PYTHONIOENCODING=utf-8
chcp 65001 >nul
".venv\Scripts\python.exe" tools\demo_display.py %*
pause
