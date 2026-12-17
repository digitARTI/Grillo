@echo off
rem SPDX-License-Identifier: GPL-3.0-or-later
rem Copyright (C) 2026 digitARTI
rem Diagnosis of the applications Grillo does not read: see tools\diagnose_app.py.
rem Uses the Python of the installation it is in, otherwise the project's, otherwise the installed Grillo's,
rem otherwise the test VM's.
set "PY=%~dp0..\python\python.exe"
if not exist "%PY%" set "PY=%~dp0..\.venv\Scripts\python.exe"
if not exist "%PY%" set "PY=%LOCALAPPDATA%\Grillo\python\python.exe"
rem On the test VM (environment/): the tests' Python, next to C:\Grillo-prove\codice.
if not exist "%PY%" set "PY=C:\Grillo-prove\venv\Scripts\python.exe"
if not exist "%PY%" (
  echo Cannot find Grillo's Python: install Grillo and try again.
  pause
  exit /b 1
)
"%PY%" -E -s "%~dp0diagnose_app.py" %*
pause
