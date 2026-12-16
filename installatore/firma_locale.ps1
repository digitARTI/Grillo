# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
#
# The local signature of grillo_lettore.exe, the launcher of the core with uiAccess (design, section 2). Only the
# all-users install runs it, elevated, from {app}\installatore (Program Files: only the administrators write there):
#
#   firma_locale.ps1 -Azione Firma -Cartella <install folder> [-Diario <log>]
#       1. a self-signed certificate unique to this PC (fixed subject, code signing only, RSA 3072, SHA-256,
#          20 years), its key not exportable, in the machine's store;
#       2. the certificate (without key) in LocalMachine\Root;
#       3. python\grillo_lettore.exe signed (Authenticode, SHA-256, no timestamp);
#       4. the private key and the certificate removed from LocalMachine\My, and checked to be gone;
#       5. the thumbprint in HKLM\SOFTWARE\Grillo, value CertificatoLocale;
#       6. the root of the previous signature removed (every root with this subject but the new one), and the copies
#          Windows leaves in LocalMachine\CA.
#     If the launcher is already validly signed by someone else (a certificate bought one day), nothing is done.
#     If a step fails the key is removed all the same, no root of ours is left, and the exit code is 1: the
#     installer goes on, and Grillo works as before, without uiAccess.
#   firma_locale.ps1 -Azione Togli [-Diario <log>]
#       the uninstall: every root with this subject removed, its copies in LocalMachine\CA, and the value
#       CertificatoLocale.
#   -ASecco: says what it would do, and touches nothing (no store, no registry, no file).
#
# The texts of the log are English and ASCII: the installer copies them into its own log.
[CmdletBinding()]
param(
    [string]$Azione = '',
    [string]$Cartella = '',
    [string]$Diario = '',
    [switch]$ASecco
)
$env:PSModulePath = "$PSHOME\Modules"
# Elevated, but with the user's environment: modules only from Windows (above), loaded by their full path.
$ErrorActionPreference = 'Stop'
Import-Module "$PSHOME\Modules\Microsoft.PowerShell.Utility"
Import-Module "$PSHOME\Modules\Microsoft.PowerShell.Management"
Import-Module "$PSHOME\Modules\Microsoft.PowerShell.Security"
Import-Module "$PSHOME\Modules\PKI"

# Fixed forever (docs/compat-contracts.md).
$Soggetto = 'CN=Grillo (firma locale di questo PC)'
$Chiave = 'SOFTWARE\Grillo'
$Valore = 'CertificatoLocale'

function Scrivi([string]$Testo) {
    $riga = (Get-Date -Format 'yyyy-MM-dd HH:mm:ss') + ' firma_locale: ' + $Testo
    [Console]::Out.WriteLine($riga)
    if ($Diario -and -not $ASecco) {
        [IO.File]::AppendAllText($Diario, $riga + "`r`n", [Text.Encoding]::ASCII)
    }
}

function Lanciatore([string]$Radice) {
    return [IO.Path]::Combine([IO.Path]::GetFullPath($Radice), 'python', 'grillo_lettore.exe')
}

function ChiaveGrillo([bool]$Scrivere) {
    $base = [Microsoft.Win32.RegistryKey]::OpenBaseKey([Microsoft.Win32.RegistryHive]::LocalMachine,
                                                       [Microsoft.Win32.RegistryView]::Registry64)
    if ($Scrivere) { return $base.CreateSubKey($Chiave) }
    return $base.OpenSubKey($Chiave)
}

function Store([string]$Nome) {
    $s = New-Object Security.Cryptography.X509Certificates.X509Store($Nome, 'LocalMachine')
    $s.Open('ReadWrite')
    return $s
}

# Every root of ours but the one to keep (thumbprint, or '' for none), and every copy of ours among the intermediate
# authorities.
function TogliRadici([string]$Tenere) {
    $root = New-Object Security.Cryptography.X509Certificates.X509Store('Root', 'LocalMachine')
    $root.Open('ReadWrite')
    try {
        foreach ($c in @($root.Certificates)) {
            if ($c.Subject -eq $Soggetto -and $c.Thumbprint -ne $Tenere) {
                $root.Remove($c)
                Scrivi ('root removed: ' + $c.Thumbprint)
            }
        }
    } finally { $root.Close() }
    TogliCopie
}

# New-SelfSignedCertificate also leaves a copy of each certificate, without key, in LocalMachine\CA (the intermediate
# authorities). It gives no trust and nothing uses it: none stays, not even that of the root in use. A failure here
# does not undo a good signature.
function TogliCopie {
    try {
        $ca = Store 'CA'
        try {
            foreach ($c in @($ca.Certificates)) {
                if ($c.Subject -eq $Soggetto) {
                    $ca.Remove($c)
                    Scrivi ('intermediate copy removed: ' + $c.Thumbprint)
                }
            }
        } finally { $ca.Close() }
    } catch { Scrivi ('intermediate copies not removed: ' + $_.Exception.Message) }
}

function TogliValore {
    $k = ChiaveGrillo $false
    if ($k) {
        $k.Close()
        $k = ChiaveGrillo $true
        try { $k.DeleteValue($Valore, $false) } finally { $k.Close() }
    }
}

# The name of the machine key container of the certificate (CNG: the Microsoft Software Key Storage Provider, what
# New-SelfSignedCertificate uses for RSA), '' if it cannot be known.
function NomeChiave($Certificato) {
    $rsa = $null
    try {
        $rsa = [Security.Cryptography.X509Certificates.RSACertificateExtensions]::GetRSAPrivateKey($Certificato)
        if ($rsa -is [Security.Cryptography.RSACng]) { return $rsa.Key.KeyName }
        if ($rsa -is [Security.Cryptography.RSACryptoServiceProvider]) { return 'CAPI:' + $rsa.CspKeyContainerInfo.UniqueKeyContainerName }
    } catch {
    } finally {
        if ($rsa) { $rsa.Dispose() }  # no open handle on the key when Remove-Item -DeleteKey deletes it
    }
    return ''
}

# After the removal the container must be gone too. A CAPI container, or one whose name is unknown, counts as gone
# only if the certificate store says so (above): it is written in the log.
function ChiaveEsiste([string]$Nome) {
    if (-not $Nome -or $Nome.StartsWith('CAPI:')) { Scrivi ('key container not checked: ' + $Nome); return $false }
    return [Security.Cryptography.CngKey]::Exists($Nome, [Security.Cryptography.CngProvider]::MicrosoftSoftwareKeyStorageProvider,
                                                  [Security.Cryptography.CngKeyOpenOptions]::MachineKey)
}

function Firma {
    $exe = Lanciatore $Cartella
    if ($ASecco) {
        Scrivi ('would sign: ' + $exe)
        Scrivi ('certificate: ' + $Soggetto + ', code signing, RSA 3072, SHA-256, 20 years, key not exportable, in Cert:\LocalMachine\My')
        Scrivi 'would add it to: LocalMachine\Root'
        Scrivi 'would remove: the key and the certificate from Cert:\LocalMachine\My'
        Scrivi ('would write: HKLM\' + $Chiave + ' ' + $Valore + ' (64-bit view)')
        Scrivi ('would remove: every other root with subject ' + $Soggetto)
        return 0
    }
    if (-not [IO.File]::Exists($exe)) { Scrivi ('missing: ' + $exe); TogliRadici ''; TogliValore; return 1 }
    $prima = Get-AuthenticodeSignature -FilePath $exe
    if ($prima.Status -eq 'Valid' -and $prima.SignerCertificate.Subject -ne $Soggetto) {
        Scrivi ('already signed by ' + $prima.SignerCertificate.Subject + ': no local certificate')
        TogliRadici ''
        TogliValore
        return 0
    }
    $c = $null
    $contenitore = ''
    $firmato = $false
    try {
        $c = New-SelfSignedCertificate -Type CodeSigningCert -Subject $Soggetto -CertStoreLocation Cert:\LocalMachine\My `
            -KeyExportPolicy NonExportable -KeyAlgorithm RSA -KeyLength 3072 -HashAlgorithm SHA256 `
            -NotAfter (Get-Date).AddYears(20)
        # The name now: after Set-AuthenticodeSignature the certificate's key reads with an empty name.
        $contenitore = NomeChiave $c
        Scrivi ('certificate made: ' + $c.Thumbprint)
        $root = Store 'Root'
        try { $root.Add((New-Object Security.Cryptography.X509Certificates.X509Certificate2(, $c.RawData))) }
        finally { $root.Close() }
        Scrivi 'certificate added to LocalMachine\Root'
        $s = Set-AuthenticodeSignature -FilePath $exe -Certificate $c -HashAlgorithm SHA256
        if ($s.Status -ne 'Valid') { throw ('signature status: ' + $s.Status) }
        $firmato = $true
        Scrivi ('signed: ' + $exe)
    } catch {
        Scrivi ('FAILED: ' + $_.Exception.Message)
    } finally {
        if ($c) {
            if (-not $contenitore) { $contenitore = NomeChiave $c }
            Remove-Item -LiteralPath ('Cert:\LocalMachine\My\' + $c.Thumbprint) -DeleteKey -ErrorAction SilentlyContinue
            if (Test-Path -LiteralPath ('Cert:\LocalMachine\My\' + $c.Thumbprint)) {
                Scrivi 'FAILED: the private key is still in LocalMachine\My'
                $firmato = $false
            } elseif (ChiaveEsiste $contenitore) {
                Scrivi ('FAILED: the key container ' + $contenitore + ' is still there')
                $firmato = $false
            } else {
                Scrivi ('private key (' + $contenitore + ') and certificate removed from LocalMachine\My')
            }
        }
    }
    if (-not $firmato) {
        TogliRadici ''  # an unsigned launcher: no root of ours has a reason to stay
        TogliValore
        return 1
    }
    $verifica = Get-AuthenticodeSignature -FilePath $exe
    if ($verifica.Status -ne 'Valid') {
        Scrivi ('FAILED: the signature is ' + $verifica.Status)
        TogliRadici ''
        TogliValore
        return 1
    }
    $k = ChiaveGrillo $true
    try { $k.SetValue($Valore, $c.Thumbprint, [Microsoft.Win32.RegistryValueKind]::String) } finally { $k.Close() }
    Scrivi ('thumbprint written: HKLM\' + $Chiave + ' ' + $Valore)
    TogliRadici $c.Thumbprint
    return 0
}

function Togli {
    if ($ASecco) {
        Scrivi ('would remove: every root with subject ' + $Soggetto)
        Scrivi ('would remove: HKLM\' + $Chiave + ' ' + $Valore)
        return 0
    }
    TogliRadici ''
    TogliValore
    return 0
}

# Dot-sourced (the tests, on folders of their own): the functions only.
if ($MyInvocation.InvocationName -eq '.') { return }

try {
    if ($Azione -notin @('Firma', 'Togli')) { Scrivi 'FAILED: -Azione is Firma or Togli'; exit 2 }
    if ($Azione -eq 'Firma') {
        if (-not $Cartella -or -not [IO.Path]::IsPathRooted($Cartella)) { Scrivi 'FAILED: -Cartella needs a full path'; exit 2 }
        exit (Firma)
    }
    exit (Togli)
} catch {
    Scrivi ('FAILED: ' + $_.Exception.Message)
    exit 1
}
