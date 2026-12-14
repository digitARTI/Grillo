# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
# Build grillo_lettore.exe (uiAccess="true") and grillo_lettore_prova.exe (uiAccess="false", for the tests only)
# with MSVC for x64 (Visual Studio 2022 or its Build Tools, with the C++ x64 tools).
#   powershell -ExecutionPolicy Bypass -File nativo\lettore\compila.ps1 [-VcVars <path of vcvars64.bat>]
# The results go to nativo\. /MT: the C runtime is inside the program, no vcruntime140.dll needed.
param([string]$VcVars = '')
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
$lavoro = Join-Path $qui 'obj'
New-Item -ItemType Directory -Force $lavoro | Out-Null
$sorgente = Join-Path $qui 'grillo_lettore.c'
foreach ($p in @(@('grillo_lettore.exe', 'uiaccess.manifest'), @('grillo_lettore_prova.exe', 'prova.manifest'))) {
    $uscita = [IO.Path]::GetFullPath((Join-Path $qui "..\$($p[0])"))
    $manifest = Join-Path $qui $p[1]
    # /MANIFESTUAC:NO: the only requestedExecutionLevel is the one in our manifest, not one the linker adds
    # /Brepro (compiler and linker): no time stamps in the program, so the same source gives the same bytes
    $cl = "cl /nologo /O2 /W4 /WX /MT /Brepro /DUNICODE /D_UNICODE /Fo`"$lavoro\\`" /Fe`"$uscita`" `"$sorgente`" " +
          "/link /Brepro /SUBSYSTEM:WINDOWS /MANIFEST:EMBED /MANIFESTUAC:NO /MANIFESTINPUT:`"$manifest`" kernel32.lib"
    cmd /c "call `"$VcVars`" >nul && $cl"
    if ($LASTEXITCODE -ne 0) { throw "cl: error $LASTEXITCODE" }
    "Built: $uscita ($((Get-Item $uscita).Length) bytes)"
}
