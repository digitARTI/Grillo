# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
#
# What the all-users install sets up outside its folder (design, sections 7 and 8). Only the all-users install
# runs it, elevated, from {app}\installatore (Program Files: only the administrators write there):
#
#   sistema.ps1 -Azione Prepara -Cartella <install folder> [-Collegamento <go-back .lnk>] [-Diario <log>]
#       1. %PROGRAMDATA%\Grillo ready (Cartelle). If the one there is safe (owned by SYSTEM or the administrators,
#          nobody else could ever write in it, no reparse point anywhere) it stays where it is, so its name is never
#          free: its DACL set protected again, everything in it removed but the machine policies, stato made again.
#          The same for a Grillo of theirs where nobody else may replace anything (one made by hand by an IT, where
#          Users may add files): its DACL is set protected first, then it is checked whole.
#          Anything else with that name (a junction too) is renamed to Grillo.<random> (a rename follows nothing); a
#          new folder is made under a random name with its protected DACL already in CreateDirectory, the machine
#          policies of the old one copied into it by content, stato\esiti, stato\lavoro and stato\protetto (the secure desktop copy: its settings and log) made, then it is renamed
#          to Grillo: the rename fails if someone made a Grillo in the meantime (and it is tried again), so no folder
#          of someone else is ever taken for ours. Only then is the old one deleted, if only SYSTEM and the
#          administrators could ever write in it; if the name could not be taken, the old one stays, with the
#          policies, and the log says so. The DACLs are those the system task enforces at every run
#          (grillo/apply_pending.py, secure): Grillo gives SYSTEM and the administrators full control and Users read;
#          everything under it only SYSTEM and the administrators. There is no common inbox: each user's is in his
#          profile. The machine policies (policies.json, criteri.json) are kept only if they are plain files, one
#          name only, owned by SYSTEM or the administrators, that nobody else can change or replace (LeggiCriteri);
#          otherwise the log says «not kept».
#       2. the task \Grillo\Aggiorna registered from aggiorna_attivita.xml, the install folder filled in.
#       3. the go-back shortcut marked «Run as administrator» (the flag of the .lnk header).
#   sistema.ps1 -Azione Togli [-Diario <log>]
#       the uninstall: the task (and its folder \Grillo), and %PROGRAMDATA%\Grillo as above without stato: only the
#       machine policies stay in it, and without them it goes.
#   -ASecco: says what it would do and prints the task as it would register it; touches nothing.
#
# The texts of the log are English and ASCII: the installer copies them into its own log.
[CmdletBinding()]
param(
    [string]$Azione = '',
    [string]$Cartella = '',
    [string]$Collegamento = '',
    [string]$Diario = '',
    [switch]$ASecco
)
$env:PSModulePath = "$PSHOME\Modules"
# Elevated, but with the user's environment: modules only from Windows (above), loaded by their full path.
$ErrorActionPreference = 'Stop'
Import-Module "$PSHOME\Modules\Microsoft.PowerShell.Utility"
Import-Module "$PSHOME\Modules\Microsoft.PowerShell.Management"
Import-Module "$PSHOME\Modules\Microsoft.PowerShell.Security"

# The DACLs of grillo/apply_pending.py (_folder_aces): FA = FILE_ALL_ACCESS, 0x1200a9 = read and execute, OICI =
# inherited by files and folders, P = protected (nothing inherited from ProgramData).
$SddlGrillo = 'D:P(A;OICI;FA;;;SY)(A;OICI;FA;;;BA)(A;OICI;0x1200a9;;;BU)'
$SddlSotto = 'D:P(A;OICI;FA;;;SY)(A;OICI;FA;;;BA)'
$Sotto = @('stato', 'stato\esiti', 'stato\lavoro', 'stato\protetto')
$Attivita = '\Grillo\Aggiorna'
$SidAmmessi = @('S-1-5-18', 'S-1-5-32-544')  # SYSTEM, Administrators
# Rights that let someone add, change or remove what is in a folder: WriteData, AppendData, WriteExtendedAttributes,
# DeleteSubdirectoriesAndFiles, WriteAttributes, Delete, ChangePermissions, TakeOwnership, GENERIC_ALL, GENERIC_WRITE.
$Scrittura = 0x000D0156 -bor 0x10000000 -bor 0x40000000
# Rights that let someone replace an entry of a folder: Delete, WriteDAC, WriteOwner of the folder, DeleteChild, GENERIC_ALL.
$Sostituzione = 0x000D0040 -bor 0x10000000
# The machine policies an IT puts in %PROGRAMDATA%\Grillo (grillo/settings.py: policies.json, criteri.json of 0.1.x).
$Criteri = @('policies.json', 'criteri.json')
$MassimoCriteri = 1MB

function Scrivi([string]$Testo) {
    $riga = (Get-Date -Format 'yyyy-MM-dd HH:mm:ss') + ' sistema: ' + $Testo
    [Console]::Out.WriteLine($riga)
    if ($Diario -and -not $ASecco) {
        [IO.File]::AppendAllText($Diario, $riga + "`r`n", [Text.Encoding]::ASCII)
    }
}

# %PROGRAMDATA% as Windows knows it, not as the environment says. $Dati exists only for the tests, which dot-source
# this file and set it to a folder of their own.
$Dati = ''
function ProgramData {
    if ($Dati) { return $Dati }
    return [Environment]::GetFolderPath('CommonApplicationData')
}

function Casuale { return [Guid]::NewGuid().ToString('N') }

# The attributes of the entry itself (GetFileAttributesEx does not follow a reparse point); $null if it is not there.
function Attributi([string]$Percorso) {
    try { return [IO.File]::GetAttributes($Percorso) }
    catch [IO.FileNotFoundException] { return $null }
    catch [IO.DirectoryNotFoundException] { return $null }
}

function Proprietario([string]$Percorso) {
    $acl = [IO.Directory]::GetAccessControl($Percorso, 'Owner')
    return $acl.GetOwner([Security.Principal.SecurityIdentifier]).Value
}

# A folder only SYSTEM and the administrators can change: owned by them, and no one else may write in it.
function SoloAmministratori([string]$Percorso) {
    if ($SidAmmessi -notcontains (Proprietario $Percorso)) { return $false }
    $acl = [IO.Directory]::GetAccessControl($Percorso, 'Access')
    foreach ($r in $acl.GetAccessRules($true, $true, [Security.Principal.SecurityIdentifier])) {
        if ($r.AccessControlType -ne 'Allow' -or ($r.PropagationFlags -band 2)) { continue }  # 2 = InheritOnly
        if (([int]$r.FileSystemRights -band $Scrittura) -and $SidAmmessi -notcontains $r.IdentityReference.Value) {
            return $false
        }
    }
    return $true
}

# Nothing in it is a reparse point and every folder is only the administrators': nobody else can have put anything
# there nor change it while it is deleted, so deleting it by path cannot be led somewhere else.
# Anything that cannot be checked (a DACL that denies the administrators, an entry that goes away) is not safe: the
# folder stays where it is, and the new Grillo is made all the same.
function Sicura([string]$Percorso) {
    try {
        $a = Attributi $Percorso
        if ($null -eq $a -or ($a -band [IO.FileAttributes]::ReparsePoint)) { return $false }
        if (-not ($a -band [IO.FileAttributes]::Directory)) { return $true }
        if (-not (SoloAmministratori $Percorso)) { return $false }
        foreach ($e in (New-Object IO.DirectoryInfo($Percorso)).GetFileSystemInfos()) {
            if (-not (Sicura $e.FullName)) { return $false }
        }
        return $true
    } catch {
        Scrivi ('cannot check ' + $Percorso + ': ' + $_.Exception.Message)
        return $false
    }
}

# The rules of an ACL that give someone other than SYSTEM and the administrators one of the rights in $Diritti.
function AltriCon($Acl, [int]$Diritti) {
    foreach ($r in $Acl.GetAccessRules($true, $true, [Security.Principal.SecurityIdentifier])) {
        if ($r.AccessControlType -ne 'Allow' -or ($r.PropagationFlags -band 2)) { continue }  # 2 = InheritOnly
        if (([int]$r.FileSystemRights -band $Diritti) -and $SidAmmessi -notcontains $r.IdentityReference.Value) {
            return $true
        }
    }
    return $false
}

# The number of names of a file (hard links), from fsutil of System32 (GetSystemDirectory, not the environment).
# fsutil prints one line per name. Whatever else it says (an error, a format of another Windows) is either an exit
# code other than 0, which throws, or a count other than 1: in both cases LeggiCriteri says «not kept».
function Collegamenti([string]$Percorso) {
    $fsutil = [IO.Path]::Combine([Environment]::SystemDirectory, 'fsutil.exe')
    $nomi = @(& $fsutil hardlink list $Percorso | Where-Object { $_.Trim() })
    if ($LASTEXITCODE -ne 0) { throw ('fsutil hardlink list: ' + $LASTEXITCODE) }
    return $nomi.Count
}

# The content of a machine policies file of the folder $Da, or $null (and the log says why). Kept only if an IT put
# it there: a plain file, not a reparse point, one name only, owned by SYSTEM or the administrators, that nobody else
# can write; in a folder owned by them where nobody else can replace it. The file is open (nobody else writes or
# deletes it) while it is checked again and read.
function LeggiCriteri([string]$Percorso) {
    $a = Attributi $Percorso
    if ($null -eq $a) { return $null }
    $fs = $null
    try {
        $cartella = [IO.Path]::GetDirectoryName($Percorso)
        $c = Attributi $cartella
        if ($null -eq $c -or ($c -band [IO.FileAttributes]::ReparsePoint)) {
            Scrivi ('not kept: ' + $Percorso + ' (its folder is a link)'); return $null
        }
        $acl = [IO.Directory]::GetAccessControl($cartella)
        if ($SidAmmessi -notcontains $acl.GetOwner([Security.Principal.SecurityIdentifier]).Value -or
                (AltriCon $acl $Sostituzione)) {
            Scrivi ('not kept: ' + $Percorso + ' (someone else could replace it in its folder)'); return $null
        }
        if ($a -band ([IO.FileAttributes]::ReparsePoint -bor [IO.FileAttributes]::Directory)) {
            Scrivi ('not kept: ' + $Percorso + ' (not a plain file)'); return $null
        }
        $fs = New-Object IO.FileStream($Percorso, [IO.FileMode]::Open, [IO.FileAccess]::Read, [IO.FileShare]::Read)
        $a = Attributi $Percorso
        if ($a -band ([IO.FileAttributes]::ReparsePoint -bor [IO.FileAttributes]::Directory)) {
            Scrivi ('not kept: ' + $Percorso + ' (not a plain file)'); return $null
        }
        $sicurezza = $fs.GetAccessControl()
        if ($SidAmmessi -notcontains $sicurezza.GetOwner([Security.Principal.SecurityIdentifier]).Value) {
            Scrivi ('not kept: ' + $Percorso + ' (not owned by SYSTEM or the administrators)'); return $null
        }
        if (AltriCon $sicurezza $Scrittura) {
            Scrivi ('not kept: ' + $Percorso + ' (someone else can change it)'); return $null
        }
        if ((Collegamenti $Percorso) -ne 1) {
            Scrivi ('not kept: ' + $Percorso + ' (more than one name)'); return $null
        }
        if ($fs.Length -gt $MassimoCriteri) {
            Scrivi ('not kept: ' + $Percorso + ' (too big)'); return $null
        }
        $dati = New-Object byte[] ([int]$fs.Length)
        $letti = 0
        while ($letti -lt $dati.Length) {
            $n = $fs.Read($dati, $letti, $dati.Length - $letti)
            if ($n -le 0) { throw 'shorter than it said' }
            $letti += $n
        }
        return ,$dati
    } catch {
        Scrivi ('not kept: ' + $Percorso + ' (cannot check: ' + $_.Exception.Message + ')')
        return $null
    } finally {
        if ($fs) { $fs.Dispose() }
    }
}

# The machine policies of the folder $Da copied by content into the new folder $A, where they take its protected DACL.
# How many were copied.
function CopiaCriteri([string]$Da, [string]$A) {
    $copiati = 0
    foreach ($nome in $Criteri) {
        $dati = LeggiCriteri ([IO.Path]::Combine($Da, $nome))
        if ($null -eq $dati) { continue }
        $out = New-Object IO.FileStream([IO.Path]::Combine($A, $nome), [IO.FileMode]::CreateNew, [IO.FileAccess]::Write,
                                        [IO.FileShare]::None)
        try { $out.Write($dati, 0, $dati.Length) } finally { $out.Dispose() }
        Scrivi ('kept: ' + $nome)
        $copiati++
    }
    return $copiati
}

function Elimina([string]$Percorso) {
    if (Sicura $Percorso) {
        try {
            [IO.Directory]::Delete($Percorso, $true)
            Scrivi ('deleted: ' + $Percorso)
            return
        } catch {
            Scrivi ('cannot delete ' + $Percorso + ': ' + $_.Exception.Message)
        }
    }
    Scrivi ('left in place: ' + $Percorso + ' (not made by Grillo alone, or not deletable). An administrator can remove it.')
}

# $Azione tried again for about 2 seconds (an antivirus or an indexer may hold the folder for a moment); every
# failure is in the log, the last one is thrown.
function Riprova([string]$Cosa, [scriptblock]$Azione) {
    for ($i = 1; ; $i++) {
        try { & $Azione; return } catch {
            if ($i -ge 5) { throw }
            Scrivi ($Cosa + ' failed (' + $_.Exception.Message + '): once more')
            Start-Sleep -Milliseconds 400
        }
    }
}

# The rename of what was there. A function of its own so that the tests can make it fail.
function SpostaVecchia([string]$Da, [string]$A, [bool]$Cartella) {
    if ($Cartella) { [IO.Directory]::Move($Da, $A) } else { [IO.File]::Move($Da, $A) }
}

# Whatever has that name goes away with a rename (never followed): the new name, $null if there was nothing.
function Rinomina([string]$Percorso) {
    $a = Attributi $Percorso
    if ($null -eq $a) { return $null }
    $via = $Percorso + '.' + (Casuale)
    $cartella = [bool]($a -band [IO.FileAttributes]::Directory)
    Riprova ('rename of ' + $Percorso) { SpostaVecchia $Percorso $via $cartella }
    Scrivi ('renamed: ' + $Percorso + ' -> ' + $via)
    return $via
}

function CreaProtetta([string]$Percorso, [string]$Sddl) {
    $ds = New-Object Security.AccessControl.DirectorySecurity
    $ds.SetSecurityDescriptorSddlForm($Sddl)
    [void][IO.Directory]::CreateDirectory($Percorso, $ds)  # the DACL is in the CreateDirectory call itself
    if ($SidAmmessi -notcontains (Proprietario $Percorso)) { throw ('not ours: ' + $Percorso) }
}

# The last step of a new Grillo: its name. A function of its own so that the tests can make it fail.
function Sposta([string]$Da, [string]$A) { [IO.Directory]::Move($Da, $A) }

# A Grillo that is Sicura (owned by SYSTEM or the administrators, nobody else could ever write in it, no reparse point
# anywhere; its DACL already set protected again by Cartelle) is kept where it is: the name never becomes free, so
# nobody can take it. Everything in it goes (Elimina: no reparse point is followed) but the machine policies that pass
# LeggiCriteri; those that do not are moved to a Grillo.<random> left there (the log names it). stato is made again
# (install); at the uninstall the folder itself goes too if nothing is left in it.
# False if it could not be cleaned (something stayed): then it is made new.
function TieniAlSuoPosto([string]$g, [bool]$Stato) {
    $tenuti = @()
    $scarti = $null
    foreach ($e in (New-Object IO.DirectoryInfo($g)).GetFileSystemInfos()) {
        $cartella = [bool]($e.Attributes -band [IO.FileAttributes]::Directory)
        if (-not $cartella -and $Criteri -contains $e.Name.ToLowerInvariant()) {
            if ($null -ne (LeggiCriteri $e.FullName)) {
                Scrivi ('kept: ' + $e.Name)
                $tenuti += $e.Name
                continue
            }
            # Policies that do not count are not deleted: an administrator may want to see them, or put them back.
            try {
                if (-not $scarti) {
                    $scarti = [IO.Path]::Combine((ProgramData), 'Grillo.' + (Casuale))
                    CreaProtetta $scarti $SddlSotto
                }
                [IO.File]::Move($e.FullName, [IO.Path]::Combine($scarti, $e.Name))
                Scrivi ('not kept, moved to: ' + [IO.Path]::Combine($scarti, $e.Name) + ' (left there; an administrator can remove it)')
            } catch { Scrivi ('cannot move ' + $e.FullName + ': ' + $_.Exception.Message) }
            continue
        }
        if ($cartella) { Elimina $e.FullName }
        else {
            try { [IO.File]::Delete($e.FullName); Scrivi ('deleted: ' + $e.FullName) }
            catch { Scrivi ('cannot delete ' + $e.FullName + ': ' + $_.Exception.Message) }
        }
    }
    $resto = @((New-Object IO.DirectoryInfo($g)).GetFileSystemInfos() | Where-Object { $tenuti -notcontains $_.Name })
    if ($resto.Count) { return $false }
    if ($Stato) {
        foreach ($s in $Sotto) { CreaProtetta ([IO.Path]::Combine($g, $s)) $SddlSotto }
        Scrivi ('made in place: ' + $g)
    } elseif ($tenuti.Count) {
        Scrivi ('kept with the machine policies only: ' + $g)
    } else {
        Riprova ('delete of ' + $g) { [IO.Directory]::Delete($g, $false) }
        Scrivi ('deleted: ' + $g)
    }
    return $true
}

# %PROGRAMDATA%\Grillo ready for the install ($Stato) or, at the uninstall (not $Stato), with only the machine
# policies left (or gone, without them). A Grillo that is Sicura stays where it is (TieniAlSuoPosto). Anything else
# is renamed (never followed); the policies an IT put there are copied by content into a new protected folder,
# which then takes the name. The old folders are deleted (if safe) only after that: if the name cannot be taken (a
# standard user can make a Grillo in ProgramData, again and again), they stay where they are with the policies, and
# the log says so. The policies are never deleted before a checked copy of them is in place.
function Cartelle([bool]$Stato = $true) {
    $g = [IO.Path]::Combine((ProgramData), 'Grillo')
    $a = Attributi $g
    if ($null -ne $a -and ($a -band [IO.FileAttributes]::Directory) -and -not ($a -band [IO.FileAttributes]::ReparsePoint)) {
        # Owned by SYSTEM or the administrators, and nobody else may replace what is in it (a Grillo made by hand in
        # ProgramData, where Users may only add files, is one): its DACL is set protected first, then it is checked
        # whole, and only if that passes is it cleaned where it is.
        $nostra = $false
        try {
            $acl = [IO.Directory]::GetAccessControl($g)
            $nostra = ($SidAmmessi -contains $acl.GetOwner([Security.Principal.SecurityIdentifier]).Value) -and
                      -not (AltriCon $acl $Sostituzione)
        } catch { Scrivi ('cannot check ' + $g + ': ' + $_.Exception.Message) }
        if ($nostra) {
            try {
                $ds = New-Object Security.AccessControl.DirectorySecurity
                $ds.SetSecurityDescriptorSddlForm($SddlGrillo)
                [IO.Directory]::SetAccessControl($g, $ds)
            } catch {
                Scrivi ('cannot protect ' + $g + ' (' + $_.Exception.Message + '): it is made new')
                $nostra = $false
            }
        }
        if ($nostra) {
            if (Sicura $g) {
                if (TieniAlSuoPosto $g $Stato) { return }
                Scrivi ('cannot clean ' + $g + ' in place: it is made new')
            }
        }
    }
    $vecchie = @()
    $fatto = $false
    try {
        for ($i = 0; $i -lt 5; $i++) {
            $via = Rinomina $g
            if ($via) { $vecchie += $via }
            $nuova = [IO.Path]::Combine((ProgramData), 'Grillo.' + (Casuale))
            CreaProtetta $nuova $SddlGrillo
            $copiati = 0
            if ($vecchie.Count) { $copiati = CopiaCriteri $vecchie[0] $nuova }  # the first: the one that was there
            if (-not $Stato -and $copiati -eq 0) { Elimina $nuova; $fatto = $true; return }
            if ($Stato) { foreach ($s in $Sotto) { CreaProtetta ([IO.Path]::Combine($nuova, $s)) $SddlSotto } }
            try {
                Sposta $nuova $g  # fails if a Grillo is there again
                $fatto = $true
                if ($Stato) { Scrivi ('made: ' + $g) } else { Scrivi ('kept with the machine policies only: ' + $g) }
                return
            } catch {  # an IOException, wrapped by PowerShell when it comes from a method
                Scrivi ('someone made ' + $g + ' again: once more (' + $_.Exception.Message + ')')
                Elimina $nuova
            }
        }
        throw ('cannot make ' + $g)
    } finally {
        foreach ($v in $vecchie) {
            if ($fatto) { Elimina $v }
            else { Scrivi ('left in place: ' + $v + ' (' + $g + ' could not be made: what was in it, the machine policies too, is there)') }
        }
    }
}

function TestoAttivita([string]$Radice) {
    $modello = [IO.File]::ReadAllText([IO.Path]::Combine($PSScriptRoot, 'aggiorna_attivita.xml'), [Text.Encoding]::UTF8)
    $radice = [Security.SecurityElement]::Escape([IO.Path]::GetFullPath($Radice).TrimEnd('\'))
    return '<?xml version="1.0" encoding="UTF-16"?>' + "`r`n" + $modello.Replace('@CARTELLA@', $radice)
}

# The Task Scheduler through its COM API, not schtasks.exe: in Windows PowerShell 5.1 a native command that writes on
# stderr, with $ErrorActionPreference = 'Stop', throws, and a missing task would stop the uninstall halfway.
function Pianificatore {
    $s = New-Object -ComObject Schedule.Service
    $s.Connect()
    return $s
}

# (folder, name) of $Attivita: '\Grillo', 'Aggiorna'.
function PartiAttivita {
    $i = $Attivita.LastIndexOf('\')
    $cartella = $Attivita.Substring(0, $i)
    if (-not $cartella) { $cartella = '\' }
    return @($cartella, $Attivita.Substring($i + 1))
}

function Registra([string]$Radice) {
    $servizio = Pianificatore
    $parti = PartiAttivita
    $definizione = $servizio.NewTask(0)
    $definizione.XmlText = TestoAttivita $Radice  # checked against the Task Scheduler's schema here
    try { $cartella = $servizio.GetFolder($parti[0]) }
    catch { $cartella = $servizio.GetFolder('\').CreateFolder($parti[0].TrimStart('\')) }
    # 6 = TASK_CREATE_OR_UPDATE, 5 = TASK_LOGON_SERVICE_ACCOUNT; the security descriptor of the XML, given explicitly.
    [void]$cartella.RegisterTaskDefinition($parti[1], $definizione, 6, 'SYSTEM', $null, 5,
                                           $definizione.RegistrationInfo.SecurityDescriptor)
    Scrivi ('task registered: ' + $Attivita)
}

function TogliAttivita {
    $servizio = Pianificatore
    $parti = PartiAttivita
    try { $cartella = $servizio.GetFolder($parti[0]) }
    catch { Scrivi ('no task folder ' + $parti[0]); return }
    try { $cartella.DeleteTask($parti[1], 0); Scrivi ('task removed: ' + $Attivita) }
    catch { Scrivi ('no task removed: ' + $_.Exception.Message) }
    try {
        if ($parti[0] -ne '\' -and $cartella.GetTasks(1).Count -eq 0 -and $cartella.GetFolders(0).Count -eq 0) {
            $servizio.GetFolder('\').DeleteFolder($parti[0].TrimStart('\'), 0)
            Scrivi ('task folder ' + $parti[0] + ' removed')
        }
    } catch {
        Scrivi ('task folder ' + $parti[0] + ' not removed: ' + $_.Exception.Message)
    }
}

# The «Run as administrator» check box of a shortcut: SLDF_RUNAS_USER (0x2000) in LinkFlags, at offset 0x14.
function SegnaAmministratore([string]$Lnk) {
    $b = [IO.File]::ReadAllBytes($Lnk)
    if ($b.Length -lt 0x4C -or $b[0] -ne 0x4C) { throw ('not a shortcut: ' + $Lnk) }
    $b[0x15] = $b[0x15] -bor 0x20
    [IO.File]::WriteAllBytes($Lnk, $b)
    Scrivi ('runs as administrator: ' + $Lnk)
}

function Prepara {
    if ($ASecco) {
        Scrivi ('would make: ' + [IO.Path]::Combine((ProgramData), 'Grillo') + ' ' + $SddlGrillo)
        foreach ($s in $Sotto) { Scrivi ('would make: ' + [IO.Path]::Combine((ProgramData), 'Grillo', $s) + ' ' + $SddlSotto) }
        Scrivi ('would register: ' + $Attivita)
        if ($Collegamento) { Scrivi ('would mark as administrator: ' + $Collegamento) }
        [Console]::Out.WriteLine('--- task ---')
        [Console]::Out.WriteLine((TestoAttivita $Cartella))
        [Console]::Out.WriteLine('--- end ---')
        return 0
    }
    $esito = 0
    try { Cartelle } catch { Scrivi ('FAILED: ' + $_.Exception.Message); $esito = 1 }
    try { Registra $Cartella } catch { Scrivi ('FAILED: ' + $_.Exception.Message); $esito = 1 }
    if ($Collegamento) {
        try { SegnaAmministratore $Collegamento } catch { Scrivi ('FAILED: ' + $_.Exception.Message); $esito = 1 }
    }
    return $esito
}

function Togli {
    $g = [IO.Path]::Combine((ProgramData), 'Grillo')
    if ($ASecco) {
        Scrivi ('would remove: the task ' + $Attivita)
        Scrivi ('would rename and delete: ' + $g + ' (but the machine policies, kept in a Grillo made new)')
        return 0
    }
    $esito = 0
    try { TogliAttivita } catch { Scrivi ('FAILED: ' + $_.Exception.Message); $esito = 1 }
    # Everything goes but the machine policies of an IT, which stay alone in a Grillo made new (Cartelle).
    try { Cartelle $false } catch { Scrivi ('FAILED: ' + $_.Exception.Message); $esito = 1 }
    return $esito
}

# Dot-sourced (the tests, on folders of their own): the functions only.
if ($MyInvocation.InvocationName -eq '.') { return }

try {
    if ($Azione -notin @('Prepara', 'Togli')) { Scrivi 'FAILED: -Azione is Prepara or Togli'; exit 2 }
    if ($Azione -eq 'Prepara') {
        if (-not $Cartella -or -not [IO.Path]::IsPathRooted($Cartella)) { Scrivi 'FAILED: -Cartella needs a full path'; exit 2 }
        exit (Prepara)
    }
    exit (Togli)
} catch {
    Scrivi ('FAILED: ' + $_.Exception.Message)
    exit 1
}
