# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
# Build grillo_protetto.exe (asInvoker, uiAccess="false") with MSVC for x64 (Visual Studio 2022 or its Build Tools,
# with the C++ x64 tools).
#   powershell -ExecutionPolicy Bypass -File nativo\protetto\compila.ps1 [-VcVars <path of vcvars64.bat>]
# The result goes to nativo\. /MT: the C runtime is inside the program, no vcruntime140.dll needed.
# -Prova [-Uscita <file>]: the test build (/DGRILLO_PROVA, only the check of step 6, see grillo_protetto.c), by default
# to obj\prova\grillo_protetto_prova.exe. Never shipped: tests/test_secure_launcher_windows.py builds it for itself.
param([string]$VcVars = '', [switch]$Prova, [string]$Uscita = '')
$ErrorActionPreference = 'Stop'
$qui = Split-Path -Parent $MyInvocation.MyCommand.Path
if (-not $VcVars) {
    $vswhere = Join-Path ${env:ProgramFiles(x86)} 'Microsoft Visual Studio\Installer\vswhere.exe'
    if (Test-Path $vswhere) {
        $vs = & $vswhere -latest -products * -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath
        if ($vs) { $VcVars = Join-Path $vs 'VC\Auxiliary\Build\vcvars64.bat' }
    }
    if (-not $VcVars -or -not (Test-Path $VcVars)) {
        $VcVars = Join-Path ${env:ProgramFiles(x86)} 'Microsoft Visual Studio\2022\BuildTools\VC\Auxiliary\Build\vcvars64.bat'
    }
}
if (-not (Test-Path $VcVars)) { throw "vcvars64.bat not found: install the Visual Studio 2022 Build Tools or pass -VcVars" }
# (PowerShell names ignore case: $Prova and $Uscita are the parameters, the names below are other words.)
$lavoro = Join-Path $qui 'obj'
$definizioni = ''
$destinazione = Join-Path $qui '..\grillo_protetto.exe'
if ($Prova) {
    $lavoro = Join-Path $lavoro 'prova'
    $definizioni = '/DGRILLO_PROVA '
    $destinazione = Join-Path $lavoro 'grillo_protetto_prova.exe'
}
if ($Uscita) { $destinazione = $Uscita }
New-Item -ItemType Directory -Force $lavoro | Out-Null
$sorgente = Join-Path $qui 'grillo_protetto.c'
$uscita = [IO.Path]::GetFullPath($destinazione)
$manifest = Join-Path $qui 'protetto.manifest'
# /MANIFESTUAC:NO: the only requestedExecutionLevel is the one in our manifest, not one the linker adds
# /Brepro (compiler and linker): no time stamps in the program, so the same source gives the same bytes
$cl = "cl /nologo /O2 /W4 /WX /MT /Brepro /DUNICODE /D_UNICODE $definizioni/Fo`"$lavoro\\`" /Fe`"$uscita`" `"$sorgente`" " +
      "/link /Brepro /SUBSYSTEM:WINDOWS /MANIFEST:EMBED /MANIFESTUAC:NO /MANIFESTINPUT:`"$manifest`" kernel32.lib advapi32.lib user32.lib"
cmd /c "call `"$VcVars`" >nul && $cl"
if ($LASTEXITCODE -ne 0) { throw "cl: error $LASTEXITCODE" }
"Built: $uscita ($((Get-Item $uscita).Length) bytes)"
