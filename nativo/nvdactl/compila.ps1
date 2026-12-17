# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
# Build grillo_nvdactl.exe with MinGW (MSYS2: gcc and widl from the mingw-w64-x86_64-tools package).
#   powershell -ExecutionPolicy Bypass -File nativo\nvdactl\compila.ps1 [-Msys C:\msys64]
# The result goes to nativo\grillo_nvdactl.exe.
param([string]$Msys = 'C:\msys64')
$ErrorActionPreference = 'Stop'
$qui = Split-Path -Parent $MyInvocation.MyCommand.Path
$bin = Join-Path $Msys 'mingw64\bin'
$env:PATH = "$bin;$env:PATH"
$lavoro = Join-Path $qui 'obj'
New-Item -ItemType Directory -Force $lavoro | Out-Null
# widl does not know the [callback] attribute: from the working copy the only line of
# onSsmlMarkReached is removed, which Grillo never calls. It is the last function of its interface,
# so the numbers of the others do not change. The original IDL stays intact.
Get-Content (Join-Path $qui 'nvdaController.idl') | Where-Object { $_ -notmatch '^\s*\[callback\]' } |
    Set-Content -Encoding ascii (Join-Path $lavoro 'servizio.idl')
Push-Location $lavoro
try {
    & (Join-Path $bin 'widl.exe') -m64 -s -h --prefix-all=nvdaController_ -I (Join-Path $Msys 'mingw64\include') -o servizio servizio.idl
    if ($LASTEXITCODE -ne 0) { throw "widl: error $LASTEXITCODE" }
    $uscita = Join-Path $qui '..\grillo_nvdactl.exe'
    & (Join-Path $bin 'gcc.exe') -O2 -Wall -static -mwindows '-Wl,--no-insert-timestamp' -I . -o $uscita (Join-Path $qui 'nvdactl.c') servizio_s.c -lrpcrt4 -ladvapi32 -luser32
    if ($LASTEXITCODE -ne 0) { throw "gcc: error $LASTEXITCODE" }
    "Built: $((Resolve-Path $uscita).Path) ($((Get-Item $uscita).Length) bytes)"
} finally { Pop-Location }
