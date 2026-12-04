# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
# Compila grillo_nvdactl.exe con MinGW (MSYS2: gcc e widl del pacchetto mingw-w64-x86_64-tools).
#   powershell -ExecutionPolicy Bypass -File nativo\nvdactl\compila.ps1 [-Msys C:\msys64]
# Il risultato va in nativo\grillo_nvdactl.exe.
param([string]$Msys = 'C:\msys64')
$ErrorActionPreference = 'Stop'
$qui = Split-Path -Parent $MyInvocation.MyCommand.Path
$bin = Join-Path $Msys 'mingw64\bin'
$env:PATH = "$bin;$env:PATH"
$lavoro = Join-Path $qui 'obj'
New-Item -ItemType Directory -Force $lavoro | Out-Null
# widl non conosce l'attributo [callback]: dalla copia di lavoro si toglie la sola riga di
# onSsmlMarkReached, che Grillo non chiama mai. È l'ultima funzione della sua interfaccia,
# quindi i numeri delle altre non cambiano. L'IDL originale resta intatto.
Get-Content (Join-Path $qui 'nvdaController.idl') | Where-Object { $_ -notmatch '^\s*\[callback\]' } |
    Set-Content -Encoding ascii (Join-Path $lavoro 'servizio.idl')
Push-Location $lavoro
try {
    & (Join-Path $bin 'widl.exe') -m64 -s -h --prefix-all=nvdaController_ -I (Join-Path $Msys 'mingw64\include') -o servizio servizio.idl
    if ($LASTEXITCODE -ne 0) { throw "widl: errore $LASTEXITCODE" }
    $uscita = Join-Path $qui '..\grillo_nvdactl.exe'
    & (Join-Path $bin 'gcc.exe') -O2 -Wall -static -mwindows -I . -o $uscita (Join-Path $qui 'nvdactl.c') servizio_s.c -lrpcrt4 -ladvapi32 -luser32
    if ($LASTEXITCODE -ne 0) { throw "gcc: errore $LASTEXITCODE" }
    "Compilato: $((Resolve-Path $uscita).Path) ($((Get-Item $uscita).Length) byte)"
} finally { Pop-Location }
