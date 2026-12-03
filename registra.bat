@echo off
rem SPDX-License-Identifier: GPL-3.0-or-later
rem Copyright (C) 2026 digitARTI
rem Registra la finestra in primo piano per il banco di prova (dopo 5 secondi).
rem   registra.bat [secondi] [nome]
cd /d "%~dp0"
set PYTHONIOENCODING=utf-8
chcp 65001 >nul
".venv\Scripts\python.exe" tools\registra_schermata.py %*
pause
