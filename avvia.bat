@echo off
rem SPDX-License-Identifier: GPL-3.0-or-later
rem Copyright (C) 2026 digitARTI
rem Avvia Grillo con l'ambiente Python del progetto.
cd /d "%~dp0"
set PYTHONIOENCODING=utf-8
chcp 65001 >nul
if not exist ".venv\Scripts\python.exe" (
    echo Manca l'ambiente Python di Grillo. Crealo come scritto nel README e riprova.
    pause
    exit /b 1
)
".venv\Scripts\python.exe" -m grillo
if errorlevel 1 (
    echo Grillo si e' fermato con un errore. Il dettaglio e' nella cartella logs.
    pause
)
