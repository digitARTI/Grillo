# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
#
# The Windows voices for the installer's first question (design, «La prima domanda: la voce»). The installer is
# 32-bit and Grillo is 64-bit: this helper, started with the 64-bit PowerShell, lists the voices Grillo can use and
# lets them speak. The installer talks to it through files in a folder of its own:
#
#   voci.ps1 -Cartella <folder> -Padre <PID of the installer> [-Muto]
#       1. writes <folder>\voci.txt (UTF-8 with BOM, CRLF), one line per voice: family<TAB>name<TAB>language, in the
#          order and with the rules of grillo/voices.py (listing, family): family onecore, sapi5 or sapi5_other,
#          language the first hex id of the voice (410), lower case. A SAPI5 voice that is only in the 32-bit registry
#          (Grillo cannot use it) has family solo32. The last line is «fine». The file is written aside and renamed:
#          whoever sees voci.txt sees it whole.
#       2. then looks at <folder>\comando.txt every 50 ms. The installer writes it aside and renames it; the helper
#          takes it (renames it to a name of its own, reads it as UTF-8, deletes it), so the same command can be sent
#          twice. One line:
#            parla<TAB>n<TAB>text   silences what is being said and says text with the voice of line n of voci.txt
#                                   (1 = the first line); a text may contain tabs. A line that is not a voice, or
#                                   a solo32 one, says nothing.
#            esci                   ends (exit code 0).
#          Anything else is ignored. It ends also when the process Padre is no longer there.
#       -Muto: only for the tests. Volume zero and the speech goes to memory, not to the speakers (in the session of
#          the services, where the tests run, there are none); each sentence is added to <folder>\detto.txt
#          (UTF-8, one line) when its speech stream starts.
#   Exit code 2: wrong parameters, or not the 64-bit PowerShell.
#
# The messages are English and ASCII, on the error output: the installer does not show them.
[CmdletBinding()]
param(
    [string]$Cartella = '',
    [int]$Padre = 0,
    [switch]$Muto
)
$env:PSModulePath = "$PSHOME\Modules"
# With the user's environment: modules only from Windows (above), loaded by their full path.
$ErrorActionPreference = 'Stop'
Import-Module "$PSHOME\Modules\Microsoft.PowerShell.Utility"
Import-Module "$PSHOME\Modules\Microsoft.PowerShell.Management"

# grillo/voices.py CATEGORIES, in the same order: the index is the category of voices.family.
$Categorie = @(@('HKEY_LOCAL_MACHINE', 'SOFTWARE\Microsoft\Speech_OneCore\Voices'),
               @('HKEY_LOCAL_MACHINE', 'SOFTWARE\Microsoft\Speech\Voices'),
               @('HKEY_CURRENT_USER', 'SOFTWARE\Microsoft\Speech\Voices'))
$Asincrona, $Interrompi, $NonXml = 1, 2, 16  # SpeechVoiceSpeakFlags
$Utf8 = New-Object Text.UTF8Encoding($false)

function Scrivi([string]$Testo) { [Console]::Error.WriteLine('voci: ' + $Testo) }

function Radice([string]$Nome, [Microsoft.Win32.RegistryView]$Vista) {
    $alveare = if ($Nome -eq 'HKEY_CURRENT_USER') { 'CurrentUser' } else { 'LocalMachine' }
    return [Microsoft.Win32.RegistryKey]::OpenBaseKey($alveare, $Vista)
}

# voices._attribute: an attribute of the voice, '' if it is not there.
function Attributo($Voce, [string]$Nome) {
    $a = $Voce.OpenSubKey('Attributes')
    if (-not $a) { return '' }
    try { return [string]$a.GetValue($Nome) } finally { $a.Dispose() }
}

# voices.family
function Famiglia([int]$Categoria, [string]$Venditore) {
    if ($Categoria -eq 0) { return 'onecore' }
    if ($Venditore.Trim().ToLowerInvariant() -eq 'microsoft') { return 'sapi5' }
    return 'sapi5_other'
}

# The voices of a category of the registry, in one view: @{nome; lingua; venditore; id} (id: the SAPI token id).
function VociDi([string]$Nome, [string]$Percorso, [Microsoft.Win32.RegistryView]$Vista) {
    $base = Radice $Nome $Vista
    $chiave = $base.OpenSubKey($Percorso + '\Tokens')
    if (-not $chiave) { return }
    try {
        foreach ($sotto in $chiave.GetSubKeyNames()) {
            try {
                $voce = $chiave.OpenSubKey($sotto)
                if (-not $voce) { continue }
                try {
                    @{ nome = ([string]$voce.GetValue('')).Trim()
                       lingua = (Attributo $voce 'Language').Split(';')[0].Trim().ToLowerInvariant()
                       venditore = Attributo $voce 'Vendor'
                       id = $Nome + '\' + $Percorso + '\Tokens\' + $sotto }
                } finally { $voce.Dispose() }
            } catch { continue }  # voices.listing skips a voice it cannot read
        }
    } finally { $chiave.Dispose() }
}

# voices.listing, plus the voices only in the 32-bit registry: @{famiglia; nome; lingua; id}, in order.
function Elenco {
    $viste = New-Object 'Collections.Generic.HashSet[string]'
    $nomi = New-Object 'Collections.Generic.HashSet[string]'
    $elenco = New-Object Collections.ArrayList
    for ($n = 0; $n -lt $Categorie.Count; $n++) {
        foreach ($v in @(VociDi $Categorie[$n][0] $Categorie[$n][1] 'Registry64')) {
            $famiglia = Famiglia $n $v.venditore
            if ($v.nome -and $viste.Add($famiglia + [char]9 + $v.nome)) {
                [void]$nomi.Add($v.nome)
                [void]$elenco.Add(@{ famiglia = $famiglia; nome = $v.nome; lingua = $v.lingua; id = $v.id })
            }
        }
    }
    # HKEY_CURRENT_USER\SOFTWARE is the same in the two views, OneCore has its 64-bit voices: only the SAPI5 ones of
    # the machine can be 32-bit only.
    foreach ($v in @(VociDi $Categorie[1][0] $Categorie[1][1] 'Registry32')) {
        if ($v.nome -and $nomi.Add($v.nome)) {
            [void]$elenco.Add(@{ famiglia = 'solo32'; nome = $v.nome; lingua = $v.lingua; id = '' })
        }
    }
    return ,$elenco
}

# voci.txt written aside and renamed: whoever sees it sees it whole.
function ScriviElenco($Elenco) {
    $righe = @($Elenco | ForEach-Object { $_.famiglia + [char]9 + $_.nome + [char]9 + $_.lingua }) + @('fine')
    $fine = [IO.Path]::Combine($Cartella, 'voci.txt')
    $accanto = [IO.Path]::Combine($Cartella, 'voci.tmp')
    [IO.File]::WriteAllText($accanto, (($righe -join "`r`n") + "`r`n"), (New-Object Text.UTF8Encoding($true)))
    if ([IO.File]::Exists($fine)) { [IO.File]::Delete($fine) }
    [IO.File]::Move($accanto, $fine)
}

# The SAPI token of a voice, by its id: from the enumeration of its category, as speech.py _choose opens them
# (SpObjectTokenCategory.SetId: the only way to the OneCore voices).
$Gettoni = @{}
function Gettone([string]$Id) {
    $categoria = $Id.Substring(0, $Id.LastIndexOf('\Tokens\'))
    if (-not $Gettoni.ContainsKey($categoria)) {
        $Gettoni[$categoria] = @{}
        $c = New-Object -ComObject SAPI.SpObjectTokenCategory
        $c.SetId($categoria, $false)
        foreach ($t in $c.EnumerateTokens()) { $Gettoni[$categoria][$t.Id.ToLowerInvariant()] = $t }
    }
    return $Gettoni[$categoria][$Id.ToLowerInvariant()]
}

# The command of comando.txt, taken so that it is read only once; $null if there is none (or it is still being
# written: the rename fails, and it is taken at the next look).
function Prendi {
    $comando = [IO.Path]::Combine($Cartella, 'comando.txt')
    $preso = [IO.Path]::Combine($Cartella, 'comando.preso')
    if (-not [IO.File]::Exists($comando)) { return $null }
    try {
        if ([IO.File]::Exists($preso)) { [IO.File]::Delete($preso) }
        [IO.File]::Move($comando, $preso)
    } catch { return $null }
    try { return ([IO.File]::ReadAllText($preso, $Utf8)).TrimStart([char]0xFEFF).TrimEnd("`r", "`n") }
    finally { [IO.File]::Delete($preso) }
}

# Silences what is being said and says the text with the voice of that line of voci.txt. The SAPI stream number,
# 0 if it says nothing.
function Parla($Voce, $Elenco, [string]$Riga, [string]$Testo) {
    [void]$Voce.Speak('', $Asincrona -bor $Interrompi)
    $n = 0
    if (-not [int]::TryParse($Riga, [ref]$n) -or $n -lt 1 -or $n -gt $Elenco.Count -or -not $Elenco[$n - 1].id) {
        Scrivi ('no voice on line ' + $Riga); return 0
    }
    $gettone = Gettone $Elenco[$n - 1].id
    if (-not $gettone) { Scrivi ('voice not found: ' + $Elenco[$n - 1].id); return 0 }
    $Voce.Voice = $gettone
    if ($Muto) { $Voce.AudioOutputStream = New-Object -ComObject SAPI.SpMemoryStream }
    return $Voce.Speak($Testo, $Asincrona -bor $Interrompi -bor $NonXml)
}

if (-not [Environment]::Is64BitProcess) { Scrivi 'needs the 64-bit PowerShell'; exit 2 }
if (-not $Cartella -or -not [IO.Path]::IsPathRooted($Cartella) -or -not [IO.Directory]::Exists($Cartella) -or
        $Padre -le 0) {
    Scrivi 'usage: voci.ps1 -Cartella <existing absolute folder> -Padre <PID> [-Muto]'; exit 2
}
try { $installatore = [Diagnostics.Process]::GetProcessById($Padre) } catch { exit 0 }  # already gone: nobody to talk to

$elenco = Elenco
ScriviElenco $elenco
$voce = New-Object -ComObject SAPI.SpVoice
if ($Muto) { $voce.Volume = 0 }
# -Muto: @(stream number, text, stopwatch) of the sentence whose stream has not started yet
$attesa = $null
$Rinuncia = 5000  # ms: a stream not started by then never will (the voice failed); it is not waited for any more
while (-not $installatore.HasExited) {
    # Whatever fails in a turn (a COM error, a file in use) is said and the next turn goes on: the helper ends only
    # with esci or with its parent.
    try {
        $comando = Prendi
        if ($null -ne $comando) {
            $campi = $comando.Split([char[]]@([char]9), 3)
            if ($campi[0] -eq 'esci') { [void]$voce.Speak('', $Asincrona -bor $Interrompi); exit 0 }
            if ($campi[0] -eq 'parla' -and $campi.Count -eq 3) {
                $attesa = $null
                try {
                    $flusso = Parla $voce $elenco $campi[1] $campi[2]
                    if ($Muto -and $flusso) { $attesa = @($flusso, $campi[2], [Diagnostics.Stopwatch]::StartNew()) }
                } catch { Scrivi ('cannot speak: ' + $_.Exception.Message) }
            } else { Scrivi ('unknown command: ' + $campi[0]) }
        }
        if ($attesa) {
            # The stream starts when SAPI makes it the current one (its StartStream event).
            if ($voce.Status.CurrentStreamNumber -ge $attesa[0]) {
                $testo = $attesa[1]
                $attesa = $null
                [IO.File]::AppendAllText([IO.Path]::Combine($Cartella, 'detto.txt'), $testo + "`r`n", $Utf8)
            } elseif ($attesa[2].ElapsedMilliseconds -gt $Rinuncia) {
                Scrivi ('the speech did not start: ' + $attesa[1]); $attesa = $null
            }
        }
    } catch { Scrivi ('error: ' + $_.Exception.Message) }
    [Threading.Thread]::Sleep($(if ($attesa) { 5 } else { 50 }))
}
[void]$voce.Speak('', $Asincrona -bor $Interrompi)
