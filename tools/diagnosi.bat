@echo off
rem SPDX-License-Identifier: GPL-3.0-or-later
rem Copyright (C) 2026 digitARTI
rem Diagnosi delle applicazioni che Grillo non legge: vedi tools\diagnosi_app.py.
rem Usa il Python del progetto, se c'e', altrimenti quello di Grillo installato,
rem altrimenti quello della VM di prova.
set "PY=%~dp0..\.venv\Scripts\python.exe"
if not exist "%PY%" set "PY=%LOCALAPPDATA%\Grillo\python\python.exe"
rem Sulla VM di prova (environment/): il Python delle prove, accanto a C:\Grillo-prove\codice.
if not exist "%PY%" set "PY=C:\Grillo-prove\venv\Scripts\python.exe"
if not exist "%PY%" (
  echo Non trovo il Python di Grillo: installa Grillo e riprova.
  pause
  exit /b 1
)
"%PY%" -E -s "%~dp0diagnosi_app.py" %*
pause
