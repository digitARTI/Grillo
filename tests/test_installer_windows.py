# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The installer for all the users on Windows (installatore/grillo.iss, firma_locale.ps1, sistema.ps1).

Two kinds of tests:
- without installing anything (they always run on Windows): the scripts with -ASecco, and their functions
  dot-sourced on folders of the test's own (tmp_path); the task XML checked by the Task Scheduler itself
  (ITaskDefinition.XmlText parses it against its schema; nothing is registered);
- the real install, uninstall and per-user install: they put a root certificate in LocalMachine\\Root, write in
  Program Files and ProgramData and register a system task. They run only with GRILLO_PROVA_INSTALLATORE=1, elevated,
  on a PC where the user said yes, with the installer built by tools/create_installer.py (or the one named by
  GRILLO_INSTALLATORE). They never touch an install already there: they skip instead. At the end nothing is left.
"""

import base64
import ctypes
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

import pytest

if sys.platform != "win32":
    pytest.skip("serve Windows", allow_module_level=True)

import winreg  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
INSTALLER = ROOT / "installatore"
POWERSHELL = str(Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "WindowsPowerShell" / "v1.0"
                 / "powershell.exe")
SUBJECT = "CN=Grillo (firma locale di questo PC)"
APP_ID_KEY = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\{21765D78-E765-48B9-B046-B7F8FE818924}_is1"
TASK = r"\Grillo\Aggiorna"
SY, BA, BU = "S-1-5-18", "S-1-5-32-544", "S-1-5-32-545"
FULL, READ_EXECUTE, INHERIT = 0x1F01FF, 0x1200A9, 0x3
AT_KEY = r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\Accessibility\ATs\grillo"
TEMP_KEY = r"Software\Microsoft\Windows NT\CurrentVersion\AccessibilityTemp"
AT_VALUES = {"ApplicationName": "Grillo", "Description": "Grillo screen reader",
             "Profile": '<HCIModel><Accommodation type="severe vision" /></HCIModel>', "SimpleProfile": "screenreader",
             "ATExe": "grillo_protetto.exe", "StartExe": None, "StartParams": "--secure-desktop",
             "TerminateOnDesktopSwitch": 0}

permission = pytest.mark.skipif(os.environ.get("GRILLO_PROVA_INSTALLATORE") != "1",
                                reason="installs Grillo for all the users: only with GRILLO_PROVA_INSTALLATORE=1 "
                                       "and the user's yes")


def _ps(script: str, timeout: float = 120) -> subprocess.CompletedProcess:
    """A PowerShell script (Windows PowerShell 5.1, as the installer runs it), by -EncodedCommand."""
    encoded = base64.b64encode(("$ErrorActionPreference = 'Stop'\n" + script).encode("utf-16-le")).decode()
    return subprocess.run([POWERSHELL, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                           "-EncodedCommand", encoded], capture_output=True, text=True, timeout=timeout)


def _script(name: str, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run([POWERSHELL, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File",
                           str(INSTALLER / name), *args], capture_output=True, text=True, timeout=120)


def _dot(name: str, data: Path | None, body: str) -> subprocess.CompletedProcess:
    """body after dot-sourcing the script (its functions only), with %PROGRAMDATA% replaced by data."""
    head = f". '{INSTALLER / name}'\n" + (f"$Dati = '{data}'\n" if data else "")
    return _ps(head + body)


def _dacl(path: Path) -> tuple[bool, list[tuple[str, int, int]]]:
    import win32security

    sd = win32security.GetFileSecurity(str(path), win32security.DACL_SECURITY_INFORMATION)
    control, _ = sd.GetSecurityDescriptorControl()
    dacl = sd.GetSecurityDescriptorDacl()
    aces = []
    for i in range(dacl.GetAceCount()):
        (_kind, flags), mask, sid = dacl.GetAce(i)
        aces.append((win32security.ConvertSidToStringSid(sid), mask, flags & 0x0F))
    return bool(control & win32security.SE_DACL_PROTECTED), aces


def _owner(path: Path) -> str:
    import win32security

    sd = win32security.GetFileSecurity(str(path), win32security.OWNER_SECURITY_INFORMATION)
    return win32security.ConvertSidToStringSid(sd.GetSecurityDescriptorOwner())


GRILLO_DACL = (True, [(SY, FULL, INHERIT), (BA, FULL, INHERIT), (BU, READ_EXECUTE, INHERIT)])
UNDER_DACL = (True, [(SY, FULL, INHERIT), (BA, FULL, INHERIT)])


def _elevated() -> bool:
    return bool(ctypes.windll.shell32.IsUserAnAdmin())


def _junction(link: Path, target: Path) -> None:
    subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(target)], check=True, capture_output=True)


# --- without installing anything ------------------------------------------------------------------------------------

def test_firma_locale_dry_run_touches_nothing(tmp_path):
    diary = tmp_path / "diario.log"
    r = _script("firma_locale.ps1", "-Azione", "Firma", "-Cartella", r"C:\Prova\Grillo", "-Diario", str(diary), "-ASecco")
    assert r.returncode == 0, r.stdout + r.stderr
    assert r"would sign: C:\Prova\Grillo\python\grillo_lettore.exe" in r.stdout
    assert SUBJECT in r.stdout and "LocalMachine\\Root" in r.stdout and "CertificatoLocale" in r.stdout
    assert not diary.exists()
    r = _script("firma_locale.ps1", "-Azione", "Togli", "-ASecco")
    assert r.returncode == 0 and "would remove: every root with subject " + SUBJECT in r.stdout


def test_the_scripts_refuse_what_they_do_not_know():
    assert _script("firma_locale.ps1", "-Azione", "Altro").returncode == 2
    assert _script("sistema.ps1", "-Azione", "Prepara", "-Cartella", "relativa", "-ASecco").returncode == 2


def test_the_task_is_valid_for_the_task_scheduler(tmp_path):
    folder = r"C:\Program Files\Gr&llo"  # escaped in the XML
    r = _script("sistema.ps1", "-Azione", "Prepara", "-Cartella", folder, "-ASecco")
    assert r.returncode == 0, r.stdout + r.stderr
    xml = r.stdout.split("--- task ---", 1)[1].split("--- end ---", 1)[0].strip()
    assert xml.startswith('<?xml version="1.0" encoding="UTF-16"?>') and "Gr&amp;llo" in xml
    (tmp_path / "task.xml").write_text(xml, encoding="utf-16")
    # NewTask(0) is only in memory: XmlText parses and checks the XML, nothing is registered.
    r = _ps(f"""
$s = New-Object -ComObject Schedule.Service
$s.Connect()
$d = $s.NewTask(0)
$d.XmlText = [IO.File]::ReadAllText('{tmp_path / 'task.xml'}')
$a = $d.Actions.Item(1)
@{{ user = $d.Principal.UserId; level = $d.Principal.RunLevel; sd = $d.RegistrationInfo.SecurityDescriptor;
   multiple = $d.Settings.MultipleInstances; limit = $d.Settings.ExecutionTimeLimit; triggers = $d.Triggers.Count;
   demand = $d.Settings.AllowDemandStart; path = $a.Path; arguments = $a.Arguments; dir = $a.WorkingDirectory;
   enabled = $d.Settings.Enabled }} | ConvertTo-Json
""")
    assert r.returncode == 0, r.stdout + r.stderr
    task = json.loads(r.stdout)
    assert task["user"] in ("S-1-5-18", "SYSTEM") and task["level"] == 1  # TASK_RUNLEVEL_HIGHEST
    assert task["sd"] == "D:P(A;;FA;;;SY)(A;;FA;;;BA)(A;;FRFX;;;AU)"
    assert task["multiple"] == 2 and task["limit"] == "PT15M" and task["triggers"] == 0  # 2: IgnoreNew
    assert task["demand"] is True and task["enabled"] is True
    assert task["path"].strip('"') == folder + r"\python\python.exe"
    assert task["arguments"] == f'-I -m grillo.installa_passi --apply-pending --folder "{folder}"'
    assert task["dir"] == folder


def test_the_folders_are_made_new_with_the_task_s_dacls(tmp_path):
    if not _elevated():
        pytest.skip("the folders are owned by the Administrators only for an elevated process")
    data = tmp_path / "ProgramData"
    data.mkdir()
    target = tmp_path / "bersaglio"
    target.mkdir()
    (target / "importante.txt").write_text("x", encoding="utf-8")
    _junction(data / "Grillo", target)  # someone made Grillo a junction before the install
    r = _dot("sistema.ps1", data, "Cartelle")
    assert r.returncode == 0, r.stdout + r.stderr
    grillo = data / "Grillo"
    assert not (os.lstat(grillo).st_file_attributes & 0x400) and grillo.is_dir()
    assert _owner(grillo) in (SY, BA)
    assert _dacl(grillo) == GRILLO_DACL
    for sub in ("stato", r"stato\esiti", r"stato\lavoro", r"stato\protetto"):
        assert _dacl(grillo / sub) == UNDER_DACL, sub
    assert (target / "importante.txt").read_text(encoding="utf-8") == "x"  # the junction was not followed
    left = [p for p in data.iterdir() if p.name.startswith("Grillo.")]
    assert len(left) == 1 and os.lstat(left[0]).st_file_attributes & 0x400  # renamed, left in place
    # The system task accepts what the installer made, as it is.
    ap = pytest.importorskip("grillo.apply_pending")
    assert ap.secure(grillo, grillo / "stato") == []
    # A second install: the Grillo made by the first one is safe, so it stays where it is (its name is never free).
    inode = os.stat(grillo).st_ino
    (grillo / "stato" / "attivita.log").write_text("x", encoding="utf-8")
    r = _dot("sistema.ps1", data, "Cartelle")
    assert r.returncode == 0, r.stdout + r.stderr
    assert "made in place: " in r.stdout and "renamed: " not in r.stdout
    assert os.stat(grillo).st_ino == inode and not (grillo / "stato" / "attivita.log").exists()
    for sub in ("stato", r"stato\esiti", r"stato\lavoro", r"stato\protetto"):
        assert _dacl(grillo / sub) == UNDER_DACL, sub
    assert sorted(p.name for p in data.iterdir() if p.name.startswith("Grillo.")) == [left[0].name]
    assert _dacl(grillo) == GRILLO_DACL


def test_a_folder_someone_else_could_write_is_left_in_place(tmp_path):
    if not _elevated():
        pytest.skip("the folders are owned by the Administrators only for an elevated process")
    data = tmp_path / "ProgramData"
    (data / "Grillo" / "stato").mkdir(parents=True)  # the ACL of tmp_path: this user may write
    r = _dot("sistema.ps1", data, "Cartelle")
    assert r.returncode == 0, r.stdout + r.stderr
    left = [p for p in data.iterdir() if p.name.startswith("Grillo.")]
    assert len(left) == 1 and (left[0] / "stato").is_dir() and "left in place: " in r.stdout
    # One of ours with a junction inside: left as well.
    r = _dot("sistema.ps1", data, f"""
CreaProtetta '{data / 'propria'}' $SddlSotto
cmd /c mklink /J '{data / 'propria' / 'giunzione'}' '{tmp_path}' | Out-Null
[Console]::Out.WriteLine((Sicura '{data / 'propria'}'))
[Console]::Out.WriteLine((Sicura '{data / 'Grillo'}'))
""")
    assert r.returncode == 0, r.stdout + r.stderr
    assert r.stdout.split() == ["False", "True"]


def test_removing_a_task_that_is_not_there_goes_on(tmp_path):
    # In PowerShell 5.1 schtasks.exe writing on stderr threw, and the uninstall stopped before ProgramData.
    name = f"\\GrilloProva{os.getpid()}x\\Aggiorna"
    r = _dot("sistema.ps1", tmp_path, f"$Attivita = '{name}'\nTogliAttivita\n[Console]::Out.WriteLine('ok')")
    assert r.returncode == 0, r.stdout + r.stderr
    assert r.stdout.strip().endswith("ok") and "no task folder" in r.stdout


def test_uninstall_without_a_task_still_removes_programdata(tmp_path):
    if not _elevated():
        pytest.skip("the folders are owned by the Administrators only for an elevated process")
    data = tmp_path / "ProgramData"
    data.mkdir()
    name = f"\\GrilloProva{os.getpid()}y\\Aggiorna"
    r = _dot("sistema.ps1", data, f"Cartelle\n$Attivita = '{name}'\n[Console]::Out.WriteLine('esito ' + (Togli))")
    assert r.returncode == 0, r.stdout + r.stderr
    assert "esito 0" in r.stdout
    assert list(data.iterdir()) == []  # renamed, checked, deleted


def test_an_entry_that_cannot_be_checked_is_left_and_the_install_goes_on(tmp_path):
    if not _elevated():
        pytest.skip("the folders are owned by the Administrators only for an elevated process")
    data = tmp_path / "ProgramData"
    data.mkdir()
    # As if a DACL denied the administrators READ_CONTROL on one entry: its owner cannot be read.
    r = _dot("sistema.ps1", data, f"""
CreaProtetta '{data / 'Grillo'}' $SddlGrillo
CreaProtetta '{data / 'Grillo' / 'negata'}' $SddlSotto
function Proprietario([string]$Percorso) {{
    if ($Percorso -like '*negata') {{ throw [UnauthorizedAccessException]'Access to the path is denied.' }}
    return [IO.Directory]::GetAccessControl($Percorso, 'Owner').GetOwner([Security.Principal.SecurityIdentifier]).Value
}}
Cartelle
""")
    assert r.returncode == 0, r.stdout + r.stderr
    assert "cannot check " in r.stdout and "left in place: " in r.stdout
    left = [p for p in data.iterdir() if p.name.startswith("Grillo.")]
    assert len(left) == 1 and (left[0] / "negata").is_dir()
    assert _dacl(data / "Grillo") == GRILLO_DACL and not (data / "Grillo" / "negata").exists()


POLICIES = b'{"locked": {"assistant.enabled": false}}\n'
CRITERI = b'{"bloccate": {}}\n'


def test_the_machine_policies_are_kept_by_the_install_and_the_uninstall(tmp_path):
    if not _elevated():
        pytest.skip("the folders are owned by the Administrators only for an elevated process")
    data = tmp_path / "ProgramData"
    data.mkdir()
    r = _dot("sistema.ps1", data, "Cartelle")
    assert r.returncode == 0, r.stdout + r.stderr
    grillo = data / "Grillo"
    (grillo / "policies.json").write_bytes(POLICIES)  # what an IT puts there, elevated
    (grillo / "criteri.json").write_bytes(CRITERI)
    (grillo / "stato" / "attivita.log").write_text("x", encoding="utf-8")
    # A new install: the folder is made new, with the policies copied by content.
    r = _dot("sistema.ps1", data, "Cartelle")
    assert r.returncode == 0, r.stdout + r.stderr
    assert "kept: policies.json" in r.stdout and "kept: criteri.json" in r.stdout
    assert (grillo / "policies.json").read_bytes() == POLICIES and (grillo / "criteri.json").read_bytes() == CRITERI
    assert not (grillo / "stato" / "attivita.log").exists() and _dacl(grillo) == GRILLO_DACL
    # Inherited from Grillo. Windows Server 2022 can list the same inherited entries twice: identical entries grant
    # nothing more, so what counts is that the file is not protected and its entries are exactly these three.
    protected, aces = _dacl(grillo / "policies.json")
    assert not protected and set(aces) == {(SY, FULL, 0), (BA, FULL, 0), (BU, READ_EXECUTE, 0)}
    assert [p.name for p in data.iterdir()] == ["Grillo"]  # the old one deleted
    # The uninstall: everything goes but the policies, alone in a Grillo made new.
    name = f"\\GrilloProva{os.getpid()}z\\Aggiorna"
    r = _dot("sistema.ps1", data, f"$Attivita = '{name}'\n[Console]::Out.WriteLine('esito ' + (Togli))")
    assert r.returncode == 0, r.stdout + r.stderr
    assert "esito 0" in r.stdout and "kept with the machine policies only: " in r.stdout
    assert sorted(p.name for p in grillo.iterdir()) == ["criteri.json", "policies.json"]
    assert (grillo / "policies.json").read_bytes() == POLICIES and _dacl(grillo) == GRILLO_DACL
    assert [p.name for p in data.iterdir()] == ["Grillo"]
    # Uninstalled again with no policies: nothing is left.
    (grillo / "policies.json").unlink()
    (grillo / "criteri.json").unlink()
    r = _dot("sistema.ps1", data, f"$Attivita = '{name}'\n[Console]::Out.WriteLine('esito ' + (Togli))")
    assert r.returncode == 0 and "esito 0" in r.stdout, r.stdout + r.stderr
    assert list(data.iterdir()) == []


def test_policies_not_owned_by_the_administrators_are_not_copied(tmp_path):
    if not _elevated():
        pytest.skip("the folders are owned by the Administrators only for an elevated process")
    data = tmp_path / "ProgramData"
    data.mkdir()
    r = _dot("sistema.ps1", data, "Cartelle")
    assert r.returncode == 0, r.stdout + r.stderr
    grillo = data / "Grillo"
    (grillo / "policies.json").write_bytes(POLICIES)
    user = subprocess.run(["whoami"], capture_output=True, text=True, check=True).stdout.strip()
    subprocess.run(["icacls", str(grillo / "policies.json"), "/setowner", user], check=True, capture_output=True)
    assert _owner(grillo / "policies.json") not in (SY, BA)
    # A second name for a file of the administrators: not copied either.
    (grillo / "zz.json").write_bytes(CRITERI)  # after criteri.json in the listing
    os.link(grillo / "zz.json", grillo / "criteri.json")
    r = _dot("sistema.ps1", data, "Cartelle")
    assert r.returncode == 0, r.stdout + r.stderr
    assert "not kept: " in r.stdout and "(not owned by SYSTEM or the administrators)" in r.stdout
    assert "(more than one name)" in r.stdout and "made in place: " in r.stdout
    assert not (grillo / "policies.json").exists() and not (grillo / "criteri.json").exists()
    assert (grillo / "stato").is_dir() and _dacl(grillo) == GRILLO_DACL
    # Not deleted: moved aside, to a Grillo.<random> the log names.
    aside = [p for p in data.iterdir() if p.name.startswith("Grillo.")]
    assert len(aside) == 1 and sorted(p.name for p in aside[0].iterdir()) == ["criteri.json", "policies.json"]
    assert "not kept, moved to: " in r.stdout and (aside[0] / "policies.json").read_bytes() == POLICIES


def _grillo_with_policies(data: Path, sddl: str) -> Path:
    """An old Grillo made by an IT with that DACL, with a policies file of the Administrators."""
    r = _dot("sistema.ps1", data, f"CreaProtetta '{data / 'Grillo'}' '{sddl}'")
    assert r.returncode == 0, r.stdout + r.stderr
    (data / "Grillo" / "policies.json").write_bytes(POLICIES)
    assert _owner(data / "Grillo" / "policies.json") in (SY, BA)
    return data / "Grillo"


# Grillo made by hand in ProgramData: it inherits «Users: create files and folders» (here explicit, and protected).
USERS_CREATE = "D:P(A;OICI;FA;;;SY)(A;OICI;FA;;;BA)(A;;0x6;;;BU)(A;OICI;0x1200a9;;;BU)"


def test_a_grillo_made_by_hand_by_an_it_is_cleaned_in_place(tmp_path):
    if not _elevated():
        pytest.skip("the folders are owned by the Administrators only for an elevated process")
    data = tmp_path / "ProgramData"
    data.mkdir()
    grillo = _grillo_with_policies(data, USERS_CREATE)
    (grillo / "appunti.txt").write_text("x", encoding="utf-8")
    inode = os.stat(grillo).st_ino
    r = _dot("sistema.ps1", data, "Cartelle")
    assert r.returncode == 0, r.stdout + r.stderr
    # Users could add files there but not replace the administrators' one: protected first, then cleaned in place.
    assert "made in place: " in r.stdout and "renamed: " not in r.stdout and "kept: policies.json" in r.stdout
    assert os.stat(grillo).st_ino == inode and _dacl(grillo) == GRILLO_DACL
    assert sorted(p.name for p in grillo.iterdir()) == ["policies.json", "stato"]
    assert (grillo / "policies.json").read_bytes() == POLICIES
    assert [p.name for p in data.iterdir()] == ["Grillo"]


def test_what_cannot_be_cleaned_in_place_is_made_new(tmp_path):
    if not _elevated():
        pytest.skip("the folders are owned by the Administrators only for an elevated process")
    data = tmp_path / "ProgramData"
    data.mkdir()
    grillo = _grillo_with_policies(data, "D:P(A;OICI;FA;;;SY)(A;OICI;FA;;;BA)(A;OICI;0x1200a9;;;BU)")
    stuck = grillo / "bloccato.txt"
    stuck.write_text("x", encoding="utf-8")
    os.chmod(stuck, 0o444)  # read-only: File.Delete refuses it
    r = _dot("sistema.ps1", data, "Cartelle")
    assert r.returncode == 0, r.stdout + r.stderr
    assert "cannot clean " in r.stdout and "renamed: " in r.stdout and "made: " in r.stdout
    assert sorted(p.name for p in grillo.iterdir()) == ["policies.json", "stato"]
    assert (grillo / "policies.json").read_bytes() == POLICIES and _dacl(grillo) == GRILLO_DACL
    left = [p for p in data.iterdir() if p.name.startswith("Grillo.")]
    assert len(left) == 1 and (left[0] / "bloccato.txt").exists()  # it could not be deleted: left, and said


def test_policies_behind_a_junction_are_not_copied(tmp_path):
    if not _elevated():
        pytest.skip("the folders are owned by the Administrators only for an elevated process")
    data = tmp_path / "ProgramData"
    data.mkdir()
    elsewhere = _grillo_with_policies(tmp_path / "altrove", "D:P(A;OICI;FA;;;SY)(A;OICI;FA;;;BA)")
    _junction(data / "Grillo", elsewhere)
    r = _dot("sistema.ps1", data, "Cartelle")
    assert r.returncode == 0, r.stdout + r.stderr
    assert "(its folder is a link)" in r.stdout
    assert not (data / "Grillo" / "policies.json").exists() and (data / "Grillo" / "stato").is_dir()
    assert (elsewhere / "policies.json").read_bytes() == POLICIES  # not followed, not touched


def test_policies_others_can_change_are_not_kept(tmp_path):
    if not _elevated():
        pytest.skip("the folders are owned by the Administrators only for an elevated process")
    data = tmp_path / "ProgramData"
    data.mkdir()
    grillo = _grillo_with_policies(data, "D:P(A;OICI;FA;;;SY)(A;OICI;FA;;;BA)(A;OICI;0x1200a9;;;BU)")
    subprocess.run(["icacls", str(grillo / "policies.json"), "/grant", "*S-1-5-32-545:(M)"], check=True,
                   capture_output=True)
    r = _dot("sistema.ps1", data, "Cartelle")
    assert r.returncode == 0, r.stdout + r.stderr
    assert "made in place: " in r.stdout and "(someone else can change it)" in r.stdout
    assert not (grillo / "policies.json").exists() and "not kept, moved to: " in r.stdout


def test_the_policies_stay_when_grillo_cannot_be_made(tmp_path):
    if not _elevated():
        pytest.skip("the folders are owned by the Administrators only for an elevated process")
    data = tmp_path / "ProgramData"
    data.mkdir()
    grillo = _grillo_with_policies(data, "D:P(A;OICI;FA;;;SY)(A;OICI;FA;;;BA)(A;OICI;0x1200a9;;;BU)")
    # Not safe as a whole (a folder in it belongs to a user): it is renamed, and the policies copied.
    (grillo / "di-un-utente").mkdir()
    user = subprocess.run(["whoami"], capture_output=True, text=True, check=True).stdout.strip()
    subprocess.run(["icacls", str(grillo / "di-un-utente"), "/setowner", user], check=True, capture_output=True)
    # A standard user who takes the name Grillo every time it is free: the last rename always fails.
    r = _dot("sistema.ps1", data, """
function Sposta([string]$Da, [string]$A) { throw [IO.IOException]'Cannot create a file when that file already exists.' }
try { Cartelle } catch { [Console]::Out.WriteLine('failed: ' + $_.Exception.Message) }
""")
    assert r.returncode == 0, r.stdout + r.stderr
    assert "failed: cannot make " in r.stdout and "left in place: " in r.stdout and "kept: policies.json" in r.stdout
    left = [p for p in data.iterdir() if p.name.startswith("Grillo.") and (p / "policies.json").exists()]
    assert len(left) == 1 and (left[0] / "policies.json").read_bytes() == POLICIES


def test_a_rename_that_fails_for_a_moment_is_tried_again(tmp_path):
    if not _elevated():
        pytest.skip("the folders are owned by the Administrators only for an elevated process")
    data = tmp_path / "ProgramData"
    (data / "Grillo").mkdir(parents=True)  # the ACL of tmp_path: this user may write, so it is renamed
    r = _dot("sistema.ps1", data, """
$script:volte = 0
function SpostaVecchia([string]$Da, [string]$A, [bool]$Cartella) {
    $script:volte++
    if ($script:volte -le 2) { throw [IO.IOException]'held by an antivirus' }
    [IO.Directory]::Move($Da, $A)
}
Cartelle
""")
    assert r.returncode == 0, r.stdout + r.stderr
    assert r.stdout.count("failed (held by an antivirus): once more") == 2
    assert "renamed: " in r.stdout and "made: " in r.stdout and _dacl(data / "Grillo") == GRILLO_DACL


def test_the_go_back_shortcut_is_marked_run_as_administrator(tmp_path):
    link = tmp_path / "Grillo - versione precedente.lnk"
    r = _dot("sistema.ps1", None, f"""
$w = New-Object -ComObject WScript.Shell
$l = $w.CreateShortcut('{link}')
$l.TargetPath = '{sys.executable}'
$l.Arguments = '-I -m grillo.installa_passi --go-back --folder "C:\\Grillo"'
$l.Save()
SegnaAmministratore '{link}'
""")
    assert r.returncode == 0, r.stdout + r.stderr
    data = link.read_bytes()
    assert data[0] == 0x4C and data[0x15] & 0x20  # SLDF_RUNAS_USER
    flags = int.from_bytes(data[0x14:0x18], "little")
    assert flags & 0x2000


# --- the real install (with the user's yes) --------------------------------------------------------------------------

def _installer() -> Path:
    named = os.environ.get("GRILLO_INSTALLATORE")
    if named:
        return Path(named)
    found = sorted((ROOT / "dist" / "installatore").glob("Grillo-Setup-*.exe"), key=lambda p: p.stat().st_mtime)
    if not found:
        pytest.skip("no installer: build it with tools/create_installer.py or name it in GRILLO_INSTALLATORE")
    return found[-1]


def _key(hive, path: str, view: int = winreg.KEY_WOW64_64KEY):
    try:
        return winreg.OpenKey(hive, path, 0, winreg.KEY_READ | view)
    except OSError:
        return None


def _value(hive, path: str, name: str) -> str | None:
    key = _key(hive, path)
    if key is None:
        return None
    try:
        return winreg.QueryValueEx(key, name)[0]
    except OSError:
        return None
    finally:
        key.Close()


def _program_data() -> Path:
    return Path(os.environ["ProgramData"])


def _common_programs() -> Path:
    return _program_data() / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Grillo"


def _task_exists() -> bool:
    return subprocess.run(["schtasks", "/Query", "/TN", TASK], capture_output=True).returncode == 0


def _our_roots(store: str = "Root") -> list[str]:
    r = _ps(f"@(Get-ChildItem Cert:\\LocalMachine\\{store} | Where-Object {{ $_.Subject -eq '{SUBJECT}' }} | "
            "ForEach-Object { $_.Thumbprint }) -join ','")
    return [t for t in r.stdout.strip().split(",") if t]


def _wait_gone(paths: list[Path], seconds: float = 600) -> None:
    """The Inno uninstaller goes on from a copy of itself in TEMP: wait for what it removes."""
    end = time.monotonic() + seconds
    while time.monotonic() < end and (any(p.exists() for p in paths) or _key(winreg.HKEY_LOCAL_MACHINE, APP_ID_KEY)):
        time.sleep(2)


def _run(args: list[str], timeout: float = 1800) -> int:
    return subprocess.run(args, timeout=timeout).returncode


def _uninstall(uninstaller: Path, log: Path, wait: list[Path]) -> tuple[int, str]:
    """Silent uninstall, waited for, and its log. The exit code of unins000.exe says nothing: the copy of itself
    in TEMP that does the work ends the first one (on elitedesk with 15, also when all went well). What counts is
    the log and what is left on the disk; the code goes in the error messages."""
    code = _run([str(uninstaller), "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", f"/LOG={log}"])
    _wait_gone(wait)
    end = time.monotonic() + 120
    while time.monotonic() < end and "Uninstallation process succeeded" not in _text(log):
        time.sleep(1)
    return code, _text(log)


def _text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


@pytest.fixture(scope="module")
def all_users(tmp_path_factory):
    """Grillo installed for all the users, silent, from this elevated process. Never over an existing one."""
    if not _elevated():
        pytest.skip("needs an elevated process")
    if _key(winreg.HKEY_LOCAL_MACHINE, APP_ID_KEY) or (_program_data() / "Grillo").exists() or _our_roots():
        pytest.skip("Grillo is already installed for all the users here: not touched")
    exe = _installer()
    log = tmp_path_factory.mktemp("installatore") / "install.log"
    desktop = Path(os.environ["USERPROFILE"]) / "Desktop" / "Grillo.lnk"
    had_desktop = desktop.exists()
    code = _run([str(exe), "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/ALLUSERS", f"/LOG={log}"])
    app = Path(_value(winreg.HKEY_LOCAL_MACHINE, APP_ID_KEY, "InstallLocation") or r"C:\Program Files\Grillo")
    yield {"code": code, "app": Path(str(app).rstrip("\\")), "log": log, "had_desktop": had_desktop}
    uninstaller = Path(str(app).rstrip("\\")) / "unins000.exe"
    if uninstaller.exists():  # the uninstall test did not run, or failed: clean up all the same
        _uninstall(uninstaller, log.with_name("uninstall-cleanup.log"), [uninstaller, uninstaller.parent])


@permission
def test_silent_install_all_users(all_users):
    app = all_users["app"]
    assert all_users["code"] == 0, all_users["log"].read_text(encoding="utf-8", errors="replace")[-4000:]
    assert app == Path(os.environ["ProgramW6432"]) / "Grillo"
    for name in (r"grillo\installa.py", r"python\python.exe", r"python\grillo_lettore.exe", "all-users.json",
                 r"installatore\firma_locale.ps1", r"installatore\sistema.ps1", r"installatore\aggiorna_attivita.xml",
                 r"installatore\installazione.log"):
        assert (app / name).is_file(), name
    # The local signature: valid, with the root in LocalMachine\Root, no key left anywhere.
    thumbprint = _value(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Grillo", "CertificatoLocale")
    assert thumbprint, (app / r"installatore\installazione.log").read_text(encoding="ascii", errors="replace")
    r = _ps(f"""
$s = Get-AuthenticodeSignature -FilePath '{app / 'python' / 'grillo_lettore.exe'}'
$my = @(Get-ChildItem Cert:\\LocalMachine\\My | Where-Object {{ $_.Subject -eq '{SUBJECT}' -or $_.Thumbprint -eq '{thumbprint}' }})
$root = Get-Item 'Cert:\\LocalMachine\\Root\\{thumbprint}'
@{{ status = [string]$s.Status; signer = $s.SignerCertificate.Thumbprint; my = $my.Count;
   key = $root.HasPrivateKey; eku = @($root.EnhancedKeyUsageList | ForEach-Object {{ $_.ObjectId }}) -join ',' }} | ConvertTo-Json
""")
    assert r.returncode == 0, r.stderr
    sig = json.loads(r.stdout)
    assert sig == {"status": "Valid", "signer": thumbprint, "my": 0, "key": False, "eku": "1.3.6.1.5.5.7.3.3"}
    assert _our_roots() == [thumbprint]
    assert _our_roots("CA") == []  # the copy New-SelfSignedCertificate leaves among the intermediate authorities
    log = (app / r"installatore\installazione.log").read_text(encoding="ascii", errors="replace")
    container = re.search(r"private key \(([^)]+)\) and certificate removed", log).group(1)
    r = _ps(f"[Security.Cryptography.CngKey]::Exists('{container}', "
            "[Security.Cryptography.CngProvider]::MicrosoftSoftwareKeyStorageProvider, "
            "[Security.Cryptography.CngKeyOpenOptions]::MachineKey)")
    assert r.stdout.strip() == "False", (container, r.stdout, r.stderr)
    # The task.
    r = _ps("""
$s = New-Object -ComObject Schedule.Service
$s.Connect()
$t = $s.GetFolder('\\Grillo').GetTask('Aggiorna')
$d = $t.Definition
@{ user = $d.Principal.UserId; multiple = $d.Settings.MultipleInstances; limit = $d.Settings.ExecutionTimeLimit;
   triggers = $d.Triggers.Count; sd = $t.GetSecurityDescriptor(4); path = $d.Actions.Item(1).Path;
   arguments = $d.Actions.Item(1).Arguments } | ConvertTo-Json
""")
    assert r.returncode == 0, r.stderr
    task = json.loads(r.stdout)
    assert task["user"] in ("S-1-5-18", "SYSTEM") and task["multiple"] == 2 and task["limit"] == "PT15M"
    assert task["triggers"] == 0
    # Windows gives the descriptor back normalized (FRFX as 0x1200a9, without P, with a read ACE of its own for
    # SYSTEM): what counts is that Authenticated Users read and run, and only SYSTEM and Administrators write.
    aces = re.findall(r"\(A;[^;]*;([^;]*);;;([^)]*)\)", task["sd"])
    assert ("FRFX", "AU") in aces or ("0x1200a9", "AU") in aces, task["sd"]
    assert {who for rights, who in aces if rights not in ("FR", "FRFX", "0x1200a9")} <= {"SY", "BA"}, task["sd"]
    assert task["path"].strip('"') == str(app / "python" / "python.exe")
    assert task["arguments"] == f'-I -m grillo.installa_passi --apply-pending --folder "{app}"'
    # The folders, with the DACLs the task enforces.
    grillo = _program_data() / "Grillo"
    assert _owner(grillo) in (SY, BA) and _dacl(grillo) == GRILLO_DACL
    for sub in ("stato", r"stato\esiti", r"stato\lavoro", r"stato\protetto"):
        assert _dacl(grillo / sub) == UNDER_DACL, sub
    assert not (grillo / "arrivo").exists()
    # Windows is told that Grillo reads the secure desktop: the launcher of this install, the names fixed forever.
    assert {name: _value(winreg.HKEY_LOCAL_MACHINE, AT_KEY, name) for name in AT_VALUES} == {
        **AT_VALUES, "StartExe": str(app / "python" / "grillo_protetto.exe")}
    assert (app / "python" / "grillo_protetto.exe").is_file()
    # The shortcuts: common, the go-back one run as administrator; nothing for this account when silent.
    links = _common_programs()
    assert (links / "Grillo.lnk").is_file()
    back = next(p for p in links.glob("Grillo - *.lnk"))
    assert back.read_bytes()[0x15] & 0x20
    assert (Path(os.environ["USERPROFILE"]) / "Desktop" / "Grillo.lnk").exists() == all_users["had_desktop"]
    # The task runs, as SYSTEM, with nothing to do.
    assert subprocess.run(["schtasks", "/Run", "/TN", TASK], capture_output=True).returncode == 0
    end = time.monotonic() + 120
    while time.monotonic() < end and not (grillo / "stato" / "attivita.log").exists():
        time.sleep(1)
    assert (grillo / "stato" / "attivita.log").exists()


@permission
def test_silent_uninstall_all_users_cleans_everything(all_users):
    app = all_users["app"]
    # The value Windows leaves for whoever asked for Grillo at the prompt: written here, so its removal is checked.
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, TEMP_KEY, 0, winreg.KEY_SET_VALUE | winreg.KEY_WOW64_64KEY) as key:
        winreg.SetValueEx(key, "grillo", 0, winreg.REG_DWORD, 3)
    assert _value(winreg.HKEY_CURRENT_USER, TEMP_KEY, "grillo") == 3
    code, log = _uninstall(app / "unins000.exe", all_users["log"].with_name("uninstall.log"),
                           [app / "unins000.exe", app])
    assert "Uninstallation process succeeded" in log, (code, log[-4000:])
    assert "sistema.ps1 -Azione Togli: 0" in log and "firma_locale.ps1 -Azione Togli: 0" in log, (code, log[-4000:])
    assert not app.exists(), code
    assert _key(winreg.HKEY_LOCAL_MACHINE, APP_ID_KEY) is None
    assert _key(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Grillo") is None
    assert _key(winreg.HKEY_LOCAL_MACHINE, AT_KEY) is None
    assert _value(winreg.HKEY_CURRENT_USER, TEMP_KEY, "grillo") is None
    assert _our_roots() == []
    assert _our_roots("CA") == []
    assert not _task_exists()
    assert not (_program_data() / "Grillo").exists()
    assert not [p for p in _program_data().iterdir() if p.name.startswith("Grillo.")]
    assert not _common_programs().exists()


@permission
def test_silent_install_stays_per_user(tmp_path):
    folder = Path(os.environ["LOCALAPPDATA"]) / "Grillo"
    if folder.exists() or _key(winreg.HKEY_CURRENT_USER, APP_ID_KEY):
        pytest.skip("Grillo is already installed for this user here: not touched")
    if _key(winreg.HKEY_LOCAL_MACHINE, APP_ID_KEY):
        pytest.skip("Grillo is installed for all the users here")
    roots = _our_roots()
    code = _run([str(_installer()), "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", f"/LOG={tmp_path / 'log.txt'}"])
    try:
        assert code == 0
        assert (folder / "grillo" / "installa.py").is_file() and not (folder / "all-users.json").exists()
        assert not (folder / "installatore").exists()
        assert _key(winreg.HKEY_CURRENT_USER, APP_ID_KEY) is not None
        assert _key(winreg.HKEY_LOCAL_MACHINE, APP_ID_KEY) is None
        assert _key(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Grillo") is None
        assert not _task_exists() and not (_program_data() / "Grillo").exists()
        assert _our_roots() == roots
        assert not any(Path(os.environ["APPDATA"], r"Microsoft\Windows\Start Menu\Programs\Grillo").glob("Grillo - *"))
    finally:
        uninstaller = folder / "unins000.exe"
        if uninstaller.exists():
            _uninstall(uninstaller, tmp_path / "uninstall.log", [uninstaller])
    assert not (folder / "grillo").exists()


# --- the light installer: a first per-user install, silent (design 2026-12-15) ------------------------------------
# They install for this account only, in %LOCALAPPDATA%\Grillo, and uninstall at the end: with
# GRILLO_PROVA_PER_UTENTE=1 (or GRILLO_PROVA_INSTALLATORE=1), never over a Grillo already there. Any installer built by
# tools/create_installer.py does (or a small one with a stand-in package: only the installer's own steps count here).

per_user = pytest.mark.skipif("1" not in (os.environ.get("GRILLO_PROVA_PER_UTENTE"), os.environ.get("GRILLO_PROVA_INSTALLATORE")),
                              reason="installs Grillo for this user: only with GRILLO_PROVA_PER_UTENTE=1")
OFF = {"versione": 1, "assistente": False, "piper": False, "kokoro": False, "motore": "", "voce": ""}


def _per_user_dir() -> Path:
    return Path(os.environ["LOCALAPPDATA"]) / "Grillo"


@pytest.fixture
def first_install(tmp_path):
    """install(*parameters) -> (exit code, log text): the installer, silent, for this user. Uninstalled at the end."""
    folder = _per_user_dir()
    if folder.exists() or _key(winreg.HKEY_CURRENT_USER, APP_ID_KEY) or _key(winreg.HKEY_LOCAL_MACHINE, APP_ID_KEY):
        pytest.skip("Grillo is already here for this user or for all the users: not touched")
    exe = _installer()
    runs = []

    def install(*parameters: str) -> tuple[int, str]:
        log = tmp_path / f"install-{len(runs)}.log"
        runs.append(log)
        code = _run([str(exe), "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", f"/LOG={log}", *parameters])
        return code, _text(log)

    try:
        yield install
    finally:
        uninstaller = folder / "unins000.exe"
        if uninstaller.exists():
            _uninstall(uninstaller, tmp_path / "uninstall.log", [uninstaller])
        if folder.exists():  # what the tests put there (the models, the choices file)
            import shutil

            shutil.rmtree(folder, ignore_errors=True)
    assert not folder.exists() and _key(winreg.HKEY_CURRENT_USER, APP_ID_KEY) is None


def _choices() -> dict | None:
    file = _per_user_dir() / "scelte-installazione.json"
    if not file.exists():
        return None
    data = json.loads(file.read_text(encoding="utf-8-sig"))
    first_run = pytest.importorskip("grillo.first_run")
    assert first_run._read(file) == data  # exactly what Grillo accepts at its first start
    return data


@per_user
def test_silent_first_install_writes_no_request(first_install):
    code, log = first_install()
    assert code == 0, log[-4000:]
    assert "First install: 1" in log
    # Nothing asked: no choices for Grillo (the assistant stays off, its default) and no model anywhere.
    assert _choices() is None
    assert not (_per_user_dir() / "modelli").exists()
    assert (_per_user_dir() / "grillo" / "installa.py").is_file()


@per_user
def test_silent_with_mergetasks_writes_the_request(first_install):
    code, log = first_install('/MERGETASKS=assistente,assistente\\kokoro')
    assert code == 0, log[-4000:]
    assert _choices() == {**OFF, "assistente": True, "kokoro": True}
    assert not (_per_user_dir() / "modelli").exists()  # the installer downloads nothing: Grillo does, at its start


@per_user
def test_a_voice_box_turns_the_assistant_on(first_install):
    code, log = first_install('/MERGETASKS=assistente\\piper')
    assert code == 0, log[-4000:]
    assert _choices() == {**OFF, "assistente": True, "piper": True}


@per_user
def test_an_upgrade_keeps_models_and_choices(first_install):
    code, log = first_install("/MERGETASKS=assistente")
    assert code == 0, log[-4000:]
    choices = _per_user_dir() / "scelte-installazione.json"
    written = choices.read_bytes()  # Grillo has not started yet: the file of the first install is still there
    assert _choices() == {**OFF, "assistente": True}
    models = _per_user_dir() / "modelli"
    kept = [models / "whisper" / "model.bin", models / "kokoro" / "kokoro.onnx", models / "piper" / "voce.onnx"]
    for file in kept:
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(b"x")
    # An update (Grillo+U runs the installer silent too): the boxes are not there, nothing is written for Grillo.
    code, log = first_install('/MERGETASKS=assistente,assistente\\kokoro')
    assert code == 0, log[-4000:]
    assert "First install: 0" in log
    assert choices.read_bytes() == written  # neither rewritten with the new boxes nor removed
    assert all(file.read_bytes() == b"x" for file in kept)


def _messages(lang: str) -> dict[str, str]:
    iss = (INSTALLER / "grillo.iss").read_text(encoding="utf-8")
    return dict(re.findall(rf"^{lang}\.(\w+)=(.*)$", iss, re.M))


@per_user
def test_every_box_is_said(first_install, tmp_path):
    voice_log = tmp_path / "voce.log"
    code, log = first_install(f"/VOICELOG={voice_log}")
    assert code == 0, log[-4000:]
    said = voice_log.read_text(encoding="mbcs", errors="replace")  # SaveStringToFile: the ANSI code page
    lang = "it" if "Opzioni" in said else "en"
    m = _messages(lang)
    boxes = [("TaskStartup", True), ("TaskDesktop", True), ("TaskAssistant", False), ("TaskPiper", False),
             ("TaskKokoro", False)]
    for name, on in boxes:
        sentence = m["VoiceBox"].replace("%1", m[name].replace("&", "")).replace(
            "%2", m["VoiceChecked" if on else "VoiceNotChecked"])
        assert sentence in said, (sentence, said)
    for megabytes in ("760 MB", "63 MB", "354 MB"):
        assert megabytes in said
    assert m["VoiceOptions"].split("%1")[0] + "5" in said  # «Options, 5 check boxes.»


# --- scelta_voce.iss inside a small installer of the test's own, that installs nothing --------------------------------

def _iscc() -> str | None:
    sys.path.insert(0, str(ROOT / "tools"))
    try:
        from create_installer import find_iscc
    finally:
        sys.path.pop(0)
    found = find_iscc()
    if found:
        return found
    tools = Path(r"C:\Tools\InnoSetup\ISCC.exe")
    return str(tools) if tools.is_file() else None


def _pascal(text: str) -> str:
    return "'" + text.replace("'", "''") + "'"


# The installer's [Code] routines, called from InitializeSetup, which then ends the setup: nothing is installed.
PROBE = """
[Setup]
AppName=Grillo probe
AppVersion=1
DefaultDirName={localappdata}\\GrilloProbe
PrivilegesRequired=lowest
Uninstallable=no
OutputDir=@OUT@
OutputBaseFilename=probe
ShowLanguageDialog=no

[Languages]
Name: "en"; MessagesFile: "compiler:Default.isl"
Name: "it"; MessagesFile: "compiler:Languages\\Italian.isl"

[CustomMessages]
@MESSAGES@

[Files]
Source: "@INSTALLER@\\voci.ps1"; Flags: dontcopy

[Code]
#include "@INSTALLER@\\voce.iss"
#include "@INSTALLER@\\scelta_voce.iss"

procedure Rows(Target: String);
var
  Form: TSetupForm;
  Notes: String;
  Lines: TArrayOfString;
  I: Integer;
begin
  Form := CreateCustomForm(400, 300, False, False);
  VoiceList := TNewListBox.Create(Form);
  VoiceList.Parent := Form;
  ReadVoices(Notes);
  SetArrayLength(Lines, VoiceList.Items.Count + 1);
  Lines[0] := Notes;
  for I := 0 to VoiceList.Items.Count - 1 do
    Lines[I + 1] := IntToStr(VoiceRows[I]) + #9 + VoiceList.Items[I];
  SaveStringsToUTF8File(Target, Lines, False);
  Form.Free();
end;

function InitializeSetup(): Boolean;
var
  Started: Boolean;
begin
  Result := False;
  if ExpandConstant('{param:FAKE|}') <> '' then
  begin
    LoadStringsFromFile(ExpandConstant('{param:FAKE}'), HelperLines);
    Rows(ExpandConstant('{param:OUT}'));
  end
  else if ExpandConstant('{param:HELPER|}') <> '' then
  begin
    Started := StartHelper();
    SaveStringToFile(ExpandConstant('{param:HELPER}'), IntToStr(Ord(Started)) + ' ' + HelperFolder, False);
    if Started then
      Rows(ExpandConstant('{param:OUT}'));
    HelperStop();
  end
  else
  begin
    ChosenEngine := @ENGINE@;
    ChosenVoice := @VOICE@;
    WriteChoices(True, False, True);
  end;
end;
"""
ODD_VOICE = 'Voce "di prova" \\ già ✓'


@pytest.fixture(scope="module")
def probe(tmp_path_factory):
    iscc = _iscc()
    if not iscc:
        pytest.skip("no Inno Setup (ISCC.exe)")
    out = tmp_path_factory.mktemp("probe")
    iss = (INSTALLER / "grillo.iss").read_text(encoding="utf-8")
    messages = iss.split("\n[CustomMessages]\n", 1)[1].split("\n[", 1)[0]
    text = (PROBE.replace("@OUT@", str(out)).replace("@INSTALLER@", str(INSTALLER)).replace("@MESSAGES@", messages)
            .replace("@ENGINE@", _pascal("sapi5_other")).replace("@VOICE@", _pascal(ODD_VOICE)))
    (out / "probe.iss").write_text(text, encoding="utf-8-sig")
    r = subprocess.run([iscc, "/Q", str(out / "probe.iss")], capture_output=True, text=True, timeout=300)
    assert r.returncode == 0, r.stdout + r.stderr
    return out / "probe.exe"


# The pages of a whole silent setup that only copies a file to its own temporary folder: nothing stays on the PC.
PAGES = """
[Setup]
AppName=Grillo pages
AppVersion=1
DefaultDirName={tmp}\\pages
PrivilegesRequired=lowest
Uninstallable=no
CreateAppDir=yes
OutputDir=@OUT@
OutputBaseFilename=pages
ShowLanguageDialog=no

[Languages]
Name: "en"; MessagesFile: "compiler:Default.isl"
Name: "it"; MessagesFile: "compiler:Languages\\Italian.isl"

[CustomMessages]
@MESSAGES@

[Files]
Source: "@INSTALLER@\\voci.ps1"; DestDir: "{app}"

[Code]
#include "@INSTALLER@\\voce.iss"

procedure InitializeWizard();
begin
  VoiceStart();
end;

procedure CurPageChanged(CurPageID: Integer);
begin
  VoicePage(CurPageID, '0.2.10');
end;

// With this function, as in grillo.iss, Inno shows the Preparing page.
function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  Result := '';
end;
"""


def test_each_page_is_said_once(tmp_path):
    """Inno tells twice in a row that the Preparing page came: it was said twice."""
    iscc = _iscc()
    if not iscc:
        pytest.skip("no Inno Setup (ISCC.exe)")
    iss = (INSTALLER / "grillo.iss").read_text(encoding="utf-8")
    messages = iss.split("\n[CustomMessages]\n", 1)[1].split("\n[", 1)[0]
    (tmp_path / "pages.iss").write_text(PAGES.replace("@OUT@", str(tmp_path)).replace("@INSTALLER@", str(INSTALLER))
                                        .replace("@MESSAGES@", messages), encoding="utf-8-sig")
    r = subprocess.run([iscc, "/Q", str(tmp_path / "pages.iss")], capture_output=True, text=True, timeout=300)
    assert r.returncode == 0, r.stdout + r.stderr
    voice_log = tmp_path / "voce.log"
    r = subprocess.run([str(tmp_path / "pages.exe"), "/VERYSILENT", "/SUPPRESSMSGBOXES", "/LANG=en",
                        f"/VOICELOG={voice_log}"], timeout=120)
    assert r.returncode == 0
    said = voice_log.read_text(encoding="mbcs", errors="replace").splitlines()
    m = _messages("en")
    for name in ("VoicePreparing", "VoiceInstalling"):
        assert said.count(m[name]) == 1, (name, said)
    start = m["VoiceStart"].replace("%1", "zero point 2 point 10")
    assert [line for line in said if line.startswith(start)], said


def _probe(exe: Path, *parameters: str) -> None:
    subprocess.run([str(exe), "/SILENT", "/SUPPRESSMSGBOXES", "/LANG=en", *parameters], timeout=120)


def _voices_helpers() -> list[str]:
    r = _ps("@(Get-CimInstance Win32_Process -Filter \"Name='powershell.exe'\" | Where-Object { $_.CommandLine -like "
            "'*\\voci\\*' -and $_.CommandLine -like '*voci.ps1*' } | ForEach-Object { $_.ProcessId }) -join ','")
    return [p for p in r.stdout.strip().split(",") if p]


def test_the_installer_lists_the_voices_through_the_helper(probe, tmp_path):
    before = _voices_helpers()
    started, rows = tmp_path / "started.txt", tmp_path / "rows.txt"
    begin = time.monotonic()
    _probe(probe, f"/HELPER={started}", f"/OUT={rows}", f"/VOICELOG={tmp_path / 'voce.log'}")
    assert time.monotonic() - begin < 30
    flag, folder = started.read_text(encoding="ascii").split(" ", 1)
    assert flag == "1"  # the 32-bit installer started the 64-bit helper and had its list in time
    lines = rows.read_text(encoding="utf-8-sig").splitlines()
    voices = lines[1:]
    assert voices, lines
    listing = [line.split("\t") for line in (Path(folder) / "voci.txt").read_text(encoding="utf-8-sig").splitlines()
               if line != "fine"] if Path(folder).exists() else None
    for row in voices:
        number, label = row.split("\t", 1)
        if listing:
            family, name, _language = listing[int(number) - 1]
            assert family != "solo32" and label.startswith(name + " ("), (row, listing)
    # The helper ends with the setup (esci, or its parent gone).
    end = time.monotonic() + 10
    while time.monotonic() < end and set(_voices_helpers()) - set(before):
        time.sleep(0.2)
    assert not set(_voices_helpers()) - set(before)


def test_the_voices_of_the_language_come_first_and_the_32_bit_ones_are_named(probe, tmp_path):
    fake = tmp_path / "voci.txt"
    fake.write_bytes("onecore\tMicrosoft Elsa - Italian (Italy)\t410\r\nsolo32\tOld Voice\t409\r\n"
                     "sapi5_other\tEloquence\tTab\tName\t409\r\nsapi5\tMicrosoft Zira Desktop\t409\r\nfine\r\n"
                     .encode("utf-8-sig"))  # as voci.ps1 writes it
    rows = tmp_path / "rows.txt"
    _probe(probe, f"/FAKE={fake}", f"/OUT={rows}")
    lines = rows.read_text(encoding="utf-8-sig").splitlines()
    m = _messages("en")
    assert lines[0] == m["VoiceOnly32Bit"].replace("%1", "Old Voice")  # English voices are there: no other note
    numbers = [line.split("\t", 1)[0] for line in lines[1:]]
    assert numbers == ["3", "4", "1"]  # the lines of voci.txt, English first, the 32-bit one left out
    assert lines[2] == "4\tMicrosoft Zira Desktop (SAPI5)"
    assert lines[1] == "3\tEloquence\tTab\tName (SAPI5, another program)"  # a name with tabs stays whole
    assert lines[3].startswith("1\tMicrosoft Elsa - Italian (Italy) (Windows, ")  # with its language
    # No voice in the installer's language: it is said.
    fake.write_bytes("onecore\tMicrosoft Elsa - Italian (Italy)\t410\r\nfine\r\n".encode("utf-8-sig"))
    _probe(probe, f"/FAKE={fake}", f"/OUT={rows}")
    assert rows.read_text(encoding="utf-8-sig").splitlines()[0] == m["VoiceNoneInLanguage"]


@per_user
def test_the_choices_file_carries_any_voice_name(probe, tmp_path):
    folder = _per_user_dir()
    if folder.exists():
        pytest.skip("there is a Grillo folder for this user: not touched")
    try:
        _probe(probe)
        file = folder / "scelte-installazione.json"
        data = json.loads(file.read_text(encoding="utf-8-sig"))
        assert data == {**OFF, "assistente": True, "kokoro": True, "motore": "sapi5_other", "voce": ODD_VOICE}
        # Grillo takes the file; a name with a backslash or a quote is then refused as a voice, by first_run.
        first_run = pytest.importorskip("grillo.first_run")
        assert first_run._read(file) == data
    finally:
        import shutil

        shutil.rmtree(folder, ignore_errors=True)
