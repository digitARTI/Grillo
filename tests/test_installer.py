# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The all-users install of the Inno installer, without installing anything: the files it carries
(installatore/grillo.iss, firma_locale.ps1, sistema.ps1, aggiorna_attivita.xml) checked as text, and the voices copy
of grillo.installa_passi. The real install is in test_installer_windows.py, only with the user's permission.
"""

import hashlib
import re
import shlex
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
INSTALLER = ROOT / "installatore"
ISS = (INSTALLER / "grillo.iss").read_text(encoding="utf-8")
FIRMA = (INSTALLER / "firma_locale.ps1").read_text(encoding="utf-8-sig")
SISTEMA = (INSTALLER / "sistema.ps1").read_text(encoding="utf-8-sig")
TASK = (INSTALLER / "aggiorna_attivita.xml").read_text(encoding="utf-8")
NS = {"t": "http://schemas.microsoft.com/windows/2004/02/mit/task"}

# The names fixed forever (docs/compat-contracts.md): written here on purpose.
SUBJECT = "CN=Grillo (firma locale di questo PC)"
TASK_NAME = "\\Grillo\\Aggiorna"
SID = {"SY": "S-1-5-18", "BA": "S-1-5-32-544", "BU": "S-1-5-32-545", "AU": "S-1-5-11"}
RIGHTS = {"FA": 0x1F01FF}


def _installa_passi():
    return pytest.importorskip("grillo.installa_passi")


def _sddl_aces(sddl: str) -> tuple[bool, list[tuple[str, int, int]]]:
    """(protected, [(SID, mask, flags)]) of a DACL in SDDL, with the few names used here."""
    m = re.fullmatch(r"D:(P?)((?:\([^)]*\))+)", sddl)
    assert m, sddl
    aces = []
    for ace in re.findall(r"\(([^)]*)\)", m.group(2)):
        kind, flags, rights, _o, _io, sid = ace.split(";")
        assert kind == "A"
        flag = (1 if "OI" in flags else 0) | (2 if "CI" in flags else 0)
        mask = RIGHTS[rights] if rights in RIGHTS else int(rights, 16)
        aces.append((SID.get(sid, sid), mask, flag))
    return bool(m.group(1)), aces


def _ps_string(text: str, name: str) -> str:
    m = re.search(rf"^\${name}\s*=\s*'([^']*)'", text, re.M)
    assert m, name
    return m.group(1)


# --- the folders in %PROGRAMDATA%: the same DACLs the system task enforces --------------------------------------------

def test_the_folder_dacls_are_those_of_the_system_task():
    ap = pytest.importorskip("grillo.apply_pending")
    assert _sddl_aces(_ps_string(SISTEMA, "SddlGrillo")) == (True, ap._folder_aces(users=True))
    assert _sddl_aces(_ps_string(SISTEMA, "SddlSotto")) == (True, ap._folder_aces(users=False))


def test_the_folders_made_under_grillo_are_those_of_the_task():
    assert "$Sotto = @('stato', 'stato\\esiti', 'stato\\lavoro', 'stato\\protetto')" in SISTEMA
    assert "arrivo" not in SISTEMA.replace("# ", "")  # the inbox is in each profile: no common one


def test_the_old_folder_is_renamed_never_deleted_by_path_first():
    # The rename does not follow anything; what is deleted afterwards is checked first (owner, DACL, no reparse).
    assert "[IO.Directory]::Move(" in SISTEMA
    assert "ReparsePoint" in SISTEMA
    assert "Remove-Item" not in SISTEMA  # PowerShell 5.1 may follow junctions with -Recurse


# --- the task --------------------------------------------------------------------------------------------------------

def _task() -> ET.Element:
    return ET.fromstring(TASK)


def test_the_task_runs_as_system_without_triggers():
    task = _task()
    assert task.find("t:RegistrationInfo/t:URI", NS).text == TASK_NAME
    principal = task.find("t:Principals/t:Principal", NS)
    assert principal.find("t:UserId", NS).text == SID["SY"]
    assert task.find("t:Triggers", NS) is None or len(task.find("t:Triggers", NS)) == 0
    settings = task.find("t:Settings", NS)
    assert settings.find("t:MultipleInstancesPolicy", NS).text == "IgnoreNew"
    assert settings.find("t:ExecutionTimeLimit", NS).text == "PT15M"
    assert settings.find("t:AllowStartOnDemand", NS).text == "true"
    assert settings.find("t:DisallowStartIfOnBatteries", NS).text == "false"
    assert settings.find("t:StopIfGoingOnBatteries", NS).text == "false"


def test_the_task_can_be_run_but_not_changed_by_the_users():
    sddl = _task().find("t:RegistrationInfo/t:SecurityDescriptor", NS).text
    m = re.fullmatch(r"D:P((?:\([^)]*\))+)", sddl)
    assert m, sddl
    aces = {a.split(";")[5]: a.split(";")[2] for a in re.findall(r"\(([^)]*)\)", m.group(1))}
    assert aces == {"SY": "FA", "BA": "FA", "AU": "FRFX"}


def test_the_task_command_is_the_apply_pending_of_its_own_folder():
    exec_ = _task().find("t:Actions/t:Exec", NS)
    assert exec_.find("t:Command", NS).text == '"@CARTELLA@\\python\\python.exe"'
    assert exec_.find("t:WorkingDirectory", NS).text == "@CARTELLA@"
    words = shlex.split(exec_.find("t:Arguments", NS).text, posix=False)
    assert words[:3] == ["-I", "-m", "grillo.installa_passi"]
    args = _installa_passi().parse_arguments([w.strip('"') for w in words[3:]])
    assert args.apply_pending and str(args.folder) == "@CARTELLA@"


def test_sistema_fills_the_folder_escaped():
    # The install folder goes in the XML escaped (an «&» in a folder name), and the file is UTF-16 for schtasks.
    assert "@CARTELLA@" in SISTEMA and "SecurityElement]::Escape" in SISTEMA
    assert "RegisterTaskDefinition(" in SISTEMA and "schtasks" not in SISTEMA.lower().replace("not schtasks.exe", "")
    assert f"$Attivita = '{TASK_NAME}'" in SISTEMA


# --- the local signature -------------------------------------------------------------------------------------------

def test_the_signature_names_never_change():
    assert _ps_string(FIRMA, "Soggetto") == SUBJECT
    assert _ps_string(FIRMA, "Valore") == "CertificatoLocale"
    assert "'SOFTWARE\\Grillo'" in FIRMA
    assert "'python', 'grillo_lettore.exe'" in FIRMA


def test_the_signature_follows_the_design():
    for needed in ("-Type CodeSigningCert", "-KeyExportPolicy NonExportable", "-KeyLength 3072",
                   "-HashAlgorithm SHA256", "AddYears(20)", "Cert:\\LocalMachine\\My", "-DeleteKey",
                   "'Root', 'LocalMachine'"):
        assert needed in FIRMA, needed
    assert "TimestampServer" not in FIRMA


def test_the_intermediate_copies_go_with_the_roots():
    # New-SelfSignedCertificate leaves a copy in LocalMachine\CA: the install and the uninstall both remove it.
    roots = FIRMA[FIRMA.index("function TogliRadici"):FIRMA.index("function TogliCopie")]
    copies = FIRMA[FIRMA.index("function TogliCopie"):FIRMA.index("function TogliValore")]
    assert re.search(r"^    TogliCopie$", roots, re.M)
    assert "Store 'CA'" in copies and "$c.Subject -eq $Soggetto" in copies and "$ca.Remove($c)" in copies
    assert "TogliRadici ''" in FIRMA[FIRMA.index("function Togli {"):]


@pytest.mark.parametrize("text", [FIRMA, SISTEMA], ids=["firma_locale", "sistema"])
def test_the_scripts_load_modules_only_from_windows(text):
    # Run elevated from the user's environment: no module from a folder the user can write (PSModulePath).
    first = [line for line in text.splitlines() if line.strip() and not line.lstrip().startswith("#")]
    body = first[first.index(next(line for line in first if line.startswith(")"))) + 1]
    assert body.strip() == '$env:PSModulePath = "$PSHOME\\Modules"'
    assert "-ASecco" in text or "$ASecco" in text


# --- grillo.iss ------------------------------------------------------------------------------------------------------

def _setup(name: str) -> str:
    m = re.search(rf"^{name}=(.*)$", ISS, re.M)
    assert m, name
    return m.group(1).strip()


def test_the_installer_asks_nothing_and_allows_allusers_from_the_command_line():
    assert _setup("PrivilegesRequired") == "lowest"
    assert _setup("PrivilegesRequiredOverridesAllowed") == "commandline"
    assert _setup("DefaultDirName") == "{code:DefaultDir}"
    assert "ExpandConstant('{autopf}\\Grillo')" in ISS and "ExpandConstant('{localappdata}\\Grillo')" in ISS


def test_the_go_back_shortcut_runs_go_back_of_its_folder():
    line = next(line for line in ISS.splitlines() if line.startswith('Name: "{group}\\{cm:GoBackShortcut}"'))
    assert 'Filename: "{app}\\python\\python.exe"' in line and "Check: IsAdminInstallMode" in line
    params = re.search(r'Parameters: "((?:[^"]|"")*)"', line).group(1).replace('""', '"')
    words = shlex.split(params, posix=False)
    assert words[:3] == ["-I", "-m", "grillo.installa_passi"]
    args = _installa_passi().parse_arguments([w.strip('"') for w in words[3:]])
    assert args.roll_back and str(args.folder) == "{app}"
    assert re.search(r"^en\.GoBackShortcut=Grillo - previous version$", ISS, re.M)
    assert re.search(r"^it\.GoBackShortcut=Grillo - versione precedente$", ISS, re.M)


def test_every_message_is_in_both_languages():
    names = {lang: set(re.findall(rf"^{lang}\.(\w+)=", ISS, re.M)) for lang in ("en", "it")}
    assert names["en"] == names["it"]
    for new in ("VoiceAskAdmin", "VoiceStaysPerUser", "VoiceInfoAllUsers", "VoiceFinishedAllUsers",
                "GoBackShortcut", "GoBackComment", "AllUsersFolder"):
        assert new in names["en"], new


def test_the_end_of_both_installs_suggests_grillo_as_administrator():
    """Said by the voice at the end, before the key to press, and written in the page of information."""
    tips = {"en": "If you have trouble reading an app, try restarting Grillo as administrator.",
            "it": "Se hai problemi a leggere un programma, prova a riavviare Grillo come amministratore."}
    enter = {"en": "Press Enter to close.", "it": "Premi Invio per chiudere."}
    for lang, tip in tips.items():
        for name in ("VoiceFinished", "VoiceFinishedAllUsers"):
            text = re.search(rf"^{lang}\.{name}=(.*)$", ISS, re.M).group(1)
            assert f"{tip} {enter[lang]}" in text, (lang, name)
        assert tip in (ROOT / "installatore" / f"info-{lang}.txt").read_text(encoding="utf-8-sig")


def test_the_all_users_steps_run_the_scripts_from_the_install():
    for script in ("firma_locale.ps1", "sistema.ps1", "aggiorna_attivita.xml"):
        assert re.search(rf'^Source: "{re.escape(script)}"; DestDir: "{{app}}\\installatore";.*Check: IsAdminInstallMode',
                         ISS, re.M), script
    assert "-Azione Firma" in ISS and "-Azione Prepara" in ISS and "-Azione Togli" in ISS
    assert "all-users.json" in ISS
    assert "RegDeleteKeyIncludingSubkeys(HKLM64, 'Software\\Grillo')" in ISS


def test_the_relaunch_is_elevated_with_allusers():
    # Inno refuses ShellExec of {srcexe} (error 5) and Windows never asked: the installer calls Windows by itself.
    assert "RunAgainAsAdmin('/ALLUSERS /RELAUNCHED=' + Waiting + RelaunchParams(), Code)" in ISS
    assert "ShellExecuteExW@shell32.dll" in ISS and "ShellExec('runas'" not in ISS
    assert "'/ALLUSERS /RELAUNCHED=' + Waiting + RelaunchParams()" in ISS
    assert "HasParam('/CURRENTUSER')" in ISS and "WizardSilent" in ISS
    assert "S-1-5-32-544" in ISS  # the Administrators group, also with a split token


def test_an_elevated_parent_does_not_promise_what_it_will_not_do():
    """Started as administrator, the installer that waits touches no profile: the one it starts must not show the
    desktop and sign-in choices nor say «Then Grillo starts», and Windows asks nothing: the voice announces nothing."""
    setup = ISS[ISS.index("function InitializeSetup()"):ISS.index("function ShouldSkipPage")]
    assert re.search(r"if Elevated then\s+Waiting := 'no'[^;]*?else\s+begin\s+Waiting := 'yes';\s+VoiceAskAdmin\(\);",
                     setup)
    assert re.search(r"if Elevated then\s+Log\(", setup)  # whatever the exit code, which is 0 without the choices
    wizard = ISS[ISS.index("procedure InitializeWizard()"):ISS.index("procedure CurPageChanged")]
    assert "{param:RELAUNCHED|}') <> ''" in wizard  # the voice speaks from the first page either way


# --- the Piper voices of the per-user install ------------------------------------------------------------------------

def _voice(folder: Path, name: str, onnx: bytes, json_: bytes) -> dict:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{name}.onnx").write_bytes(onnx)
    (folder / f"{name}.onnx.json").write_bytes(json_)
    return {"nome": name, "sha256": {"onnx": hashlib.sha256(onnx).hexdigest(), "json": hashlib.sha256(json_).hexdigest()},
            "dimensione": {"onnx": len(onnx), "json": len(json_)}}


@pytest.fixture
def catalog(tmp_path, monkeypatch):
    pytest.importorskip("grillo.apply_pending")  # the opener by handle
    from grillo import model_urls

    old = tmp_path / "old" / "modelli" / "piper"
    voices = [_voice(old, "it_IT-a-medium", b"A" * 100, b'{"a": 1}'),
              _voice(old, "it_IT-b-medium", b"B" * 50, b'{"b": 1}')]
    tampered = _voice(old, "it_IT-c-medium", b"C" * 10, b"{}")
    (old / "it_IT-c-medium.onnx").write_bytes(b"X" * 10)  # same size, other content
    voices.append(tampered)
    voices.append({"nome": "it_IT-d-medium", "sha256": {"onnx": "0" * 64, "json": "0" * 64},
                   "dimensione": {"onnx": 1, "json": 1}})  # not in the old install
    monkeypatch.setattr(model_urls, "ALL_PIPER_VOICES", tuple(voices))
    root = tmp_path / "new"
    (root / "modelli" / "piper").mkdir(parents=True)
    (root / "modelli" / "piper" / "it_IT-b-medium.onnx").write_bytes(b"kept")
    (root / "modelli" / "piper" / "it_IT-b-medium.onnx.json").write_bytes(b"kept")
    return old, root


def test_copy_voices_copies_only_what_the_catalog_says(catalog):
    old, root = catalog
    copied = _installa_passi().copy_voices(old, root)
    piper = root / "modelli" / "piper"
    assert copied == ["it_IT-a-medium"]
    assert (piper / "it_IT-a-medium.onnx").read_bytes() == b"A" * 100
    assert (piper / "it_IT-a-medium.onnx.json").read_bytes() == b'{"a": 1}'
    assert (piper / "it_IT-b-medium.onnx").read_bytes() == b"kept"  # already there: not touched
    assert not list(piper.glob("it_IT-c-medium*"))                    # tampered: nothing of it
    assert sorted(p.name for p in piper.iterdir()) == ["it_IT-a-medium.onnx", "it_IT-a-medium.onnx.json",
                                                       "it_IT-b-medium.onnx", "it_IT-b-medium.onnx.json"]


def test_copy_voices_does_not_follow_links(catalog, tmp_path):
    old, root = catalog
    elsewhere = tmp_path / "elsewhere.onnx"
    elsewhere.write_bytes(b"A" * 100)
    (old / "it_IT-a-medium.onnx").unlink()
    try:
        (old / "it_IT-a-medium.onnx").symlink_to(elsewhere)
    except OSError:
        pytest.skip("no symbolic links here")
    assert _installa_passi().copy_voices(old, root) == []
    assert not (root / "modelli" / "piper" / "it_IT-a-medium.onnx").exists()


def test_copy_voices_without_an_old_folder(tmp_path):
    pytest.importorskip("grillo.apply_pending")
    assert _installa_passi().copy_voices(tmp_path / "missing", tmp_path / "new") == []


@pytest.fixture
def account(tmp_path, monkeypatch):
    """An all-users install in tmp_path/app and the profile of the account in tmp_path/profilo, with what a light
    install downloaded there and the account's own files; the Credential Manager is not touched."""
    from grillo import model_files

    app, local = tmp_path / "app", tmp_path / "profilo" / "Local"
    app.mkdir()
    (app / "all-users.json").write_text("{}", encoding="utf-8")
    monkeypatch.setenv("LOCALAPPDATA", str(local))
    monkeypatch.setenv("APPDATA", str(tmp_path / "profilo" / "Roaming"))
    monkeypatch.setitem(sys.modules, "win32cred", None)   # import fails: the real keys stay
    base = local / "Grillo" / "modelli"
    ours = [base / f.path for f in model_files.GROUPS["kokoro"] + model_files.GROUPS["whisper"][:1]]
    ours += [base / (model_files.GROUPS["decisore"][0].path + ".parte"), base / "richiesta.json",
             base / model_files.WHISPER_DIR / "refs" / "main"]
    others = [base / "kokoro" / "mia-voce.bin", local / "Grillo" / "criteri-macchina.json", base / "appunti.txt"]
    for f in ours + others:
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_bytes(b"x")
    return SimpleNamespace(app=app, base=base, ours=ours, others=others)


def test_clean_data_removes_the_downloads_of_the_account(account):
    passi = _installa_passi()
    passi.remove_user_data(account.app)
    assert [f for f in account.ours if f.exists()] == []
    assert all(f.exists() for f in account.others)   # only the names Grillo downloads
    assert not (account.base / "whisper").exists() and not (account.base / "decisore").exists()  # emptied, gone
    assert (account.base / "kokoro").is_dir()


def test_clean_data_leaves_a_per_user_install_to_the_uninstaller(account):
    passi = _installa_passi()
    (account.app / "all-users.json").unlink()
    passi.remove_user_data(account.app)
    assert all(f.exists() for f in account.ours + account.others)


def test_clean_data_never_follows_a_link(account, tmp_path):
    passi = _installa_passi()
    elsewhere = tmp_path / "altrove"
    elsewhere.mkdir()
    (elsewhere / "kokoro-v1.0.onnx").write_bytes(b"x")
    (elsewhere / "richiesta.json").write_bytes(b"x")
    kokoro = account.base / "kokoro"
    for f in kokoro.iterdir():
        f.unlink()
    kokoro.rmdir()
    try:
        kokoro.symlink_to(elsewhere, target_is_directory=True)
    except OSError:
        pytest.skip("this account cannot make symbolic links")
    passi.remove_user_data(account.app)
    assert sorted(p.name for p in elsewhere.iterdir()) == ["kokoro-v1.0.onnx", "richiesta.json"]
    assert kokoro.is_symlink()


def test_clean_data_flag_passes_the_folder(monkeypatch, tmp_path):
    passi = _installa_passi()
    seen = []
    monkeypatch.setattr(passi, "remove_user_data", lambda root=None: seen.append(root))
    monkeypatch.setattr(sys, "argv", ["installa_passi", "--clean-data", "--folder", str(tmp_path)])
    passi.main()
    assert seen == [tmp_path]


def test_copy_voices_flag():
    args = _installa_passi().parse_arguments(["--copy-voices", "C:\\old\\modelli\\piper", "--folder", "C:\\Grillo"])
    assert args.copy_voices == Path("C:\\old\\modelli\\piper") and args.folder == Path("C:\\Grillo")


def test_the_elevated_installer_does_not_touch_the_profile():
    # For all the users the installer is elevated: whatever it deleted or wrote in the user's profile, a junction
    # there (and an object manager link) could lead elsewhere. The installer that asked Windows does it, as the user.
    profile = [line for line in ISS.splitlines()
               if line.startswith(("Name:", "Type:")) and re.search(r"\{user(startup|desktop|programs|appdata)\}", line)]
    assert len(profile) == 3
    for line in profile:
        assert "Check: not IsAdminInstallMode" in line, line
    assert "{tmp}" not in ISS.split("function RunScript", 1)[1].split("end;", 1)[0].replace("not in {tmp}", "")
    code = ISS.split("procedure CurUninstallStepChanged", 1)[1]
    assert code.index("if IsAdminInstallMode then") < code.index("WantsDataRemoved()")  # no --clean-data elevated
    assert "MakeUserShortcuts(AllUsersDir(), Code - 100)" in ISS and "function GetCustomSetupExitCode" in ISS


def test_only_program_files_grillo_for_all_users():
    code = ISS.split("function AllUsersInProgramFiles", 1)[1].split("\nend;", 1)[0]
    assert ("IsAdminInstallMode and (CompareText(RemoveBackslashUnlessRoot(ExpandConstant('{app}')), "
            "ExpandConstant('{commonpf64}\\Grillo')) = 0)") in code
    prepare = ISS.split("function PrepareToInstall", 1)[1].split("\nend;", 1)[0]
    assert "if IsAdminInstallMode and not AllUsersInProgramFiles() then" in prepare


def test_the_signature_checks_the_key_container_is_gone():
    assert "[Security.Cryptography.CngKey]::Exists(" in FIRMA and "MachineKey" in FIRMA
    # The name is read before the signature, and the key object closed before the key is deleted.
    assert FIRMA.index("$contenitore = NomeChiave $c") < FIRMA.index("Set-AuthenticodeSignature -FilePath $exe")
    assert "$rsa.Dispose()" in FIRMA.split("function NomeChiave", 1)[1].split("\n}\n", 1)[0]


def test_a_shortcut_that_cannot_be_made_does_not_stop_the_start():
    code = ISS.split("procedure MakeUserShortcuts", 1)[1].split("\nend;", 1)[0]
    assert code.count("CreateShellLink(") == 2 and code.count("try") == 2 and code.count("except") == 2


def test_started_elevated_by_others_the_per_user_options_are_hidden():
    code = ISS.split("function ShouldSkipPage", 1)[1].split("\nend;", 1)[0]
    assert "(PageID = wpSelectTasks) and not ForWhoInstalls()" in code
    tasks = [line for line in ISS.split("\n[Tasks]\n", 1)[1].split("\n[", 1)[0].splitlines() if line.startswith("Name:")]
    assert len(tasks) == 5 and all(re.search(r"Check: (FirstInstall and )?ForWhoInstalls$", line) for line in tasks)


def test_the_all_users_uninstall_says_the_data_stays():
    assert "en.VoiceDataStays=Personal data of each user stays in their folders." in ISS
    assert "it.VoiceDataStays=I dati personali di ogni utente restano nelle loro cartelle." in ISS
    voce = (INSTALLER / "voce.iss").read_text(encoding="utf-8")
    code = voce.split("procedure VoiceRemoved", 1)[1].split("\nend;", 1)[0]
    assert "IsAdminInstallMode" in code and "CustomMessage('VoiceDataStays')" in code


def _registry_lines() -> list[dict[str, str]]:
    section = ISS.split("\n[Registry]\n", 1)[1].split("\n[", 1)[0]
    lines = [line for line in section.splitlines() if line and not line.startswith(";")]
    return [dict(re.findall(r'(\w+): ("(?:[^"]|"")*"|[^;]*?)(?:;|$)', line)) for line in lines]


AT_KEY = '"SOFTWARE\\Microsoft\\Windows NT\\CurrentVersion\\Accessibility\\ATs\\grillo"'
AT_VALUES = {  # the names fixed forever (docs/compat-contracts.md): written here on purpose
    "ApplicationName": ("string", "Grillo"),
    "Description": ("string", "{cm:ATDescription}"),
    "Profile": ("string", '<HCIModel><Accommodation type="severe vision" /></HCIModel>'),
    "SimpleProfile": ("string", "screenreader"),
    "ATExe": ("string", "grillo_protetto.exe"),
    "StartExe": ("string", "{app}\\python\\grillo_protetto.exe"),
    "StartParams": ("string", "--secure-desktop"),
    "TerminateOnDesktopSwitch": ("dword", "0"),
}


def test_the_at_key_only_for_all_users():
    lines = [line for line in _registry_lines() if "ATs" in line.get("Subkey", "")]
    assert len(lines) == len(AT_VALUES)
    assert all(line["Root"] == "HKLM64" and line["Subkey"] == AT_KEY for line in lines)
    # Only for all the users in Program Files\Grillo: a folder the users can write (/DIR=C:\Grillo) would hand
    # SYSTEM to whoever replaces python312.dll. PrepareToInstall already refuses it; this is the second lock.
    assert all(line["Check"] == "AllUsersInProgramFiles" for line in lines)
    assert "uninsdeletekey" in lines[0]["Flags"]
    got = {line["ValueName"].strip('"'): (line["ValueType"], line["ValueData"][1:-1].replace('""', '"')) for line in lines}
    assert got == AT_VALUES
    assert not [line for line in _registry_lines() if line not in lines]  # nothing for the user


def test_the_at_starts_the_secure_launcher_of_its_folder():
    assert AT_VALUES["StartExe"][1] == "{app}\\python\\" + AT_VALUES["ATExe"][1]
    package = (ROOT / "tools" / "create_package.py").read_text(encoding="utf-8")
    assert 'shutil.copy2(ROOT / "nativo" / "grillo_protetto.exe", out / "python" / "grillo_protetto.exe")' in package


def test_the_protected_folder_has_the_task_dacls():
    sotto = re.search(r"^\$Sotto = @\(([^)]*)\)", SISTEMA, re.M).group(1)
    assert "'stato\\protetto'" in sotto
    assert 'FOLDER = "protetto"' in (ROOT / "grillo" / "secure_settings.py").read_text(encoding="utf-8")


def test_the_uninstall_removes_the_temp_value():
    code = ISS.split("procedure CurUninstallStepChanged", 1)[1].split("\nend;", 1)[0]
    branch = code.split("    if IsAdminInstallMode then\n    begin\n", 1)[1]   # the all-users branch, the last one
    assert re.search(r"RegDeleteValue\(HKCU,\s*'Software\\Microsoft\\Windows NT\\CurrentVersion\\AccessibilityTemp',\s*'grillo'\)", branch)


class _FakeProcess:
    def __init__(self, pid, exe):
        self.pid, self.info, self.terminated = pid, {"exe": str(exe)}, False

    def terminate(self):
        self.terminated = True

    def kill(self):
        pass


def test_stopping_grillo_spares_the_uninstaller_that_asked_for_it(tmp_path, monkeypatch):
    """The uninstaller runs from the Grillo folder (unins000.exe) and asks to stop Grillo: closing it too made it
    end with 15 (psutil's SIGTERM) although everything was removed. Only python\\ and nativo\\ are Grillo."""
    passi = _installa_passi()
    root = tmp_path / "Grillo"
    (root / "grillo").mkdir(parents=True)
    (root / "grillo" / "installa.py").write_text("")
    (root / "python").mkdir()
    for name in ("pythonw.exe", "python.exe"):
        (root / "python" / name).write_text("")
    (root / "nativo").mkdir()
    (root / "nativo" / "grillo_lettore.exe").write_text("")
    (root / "unins000.exe").write_text("")
    grillo = _FakeProcess(11, root / "python" / "pythonw.exe")
    reader = _FakeProcess(12, root / "nativo" / "grillo_lettore.exe")
    uninstaller = _FakeProcess(13, root / "unins000.exe")
    elsewhere = _FakeProcess(14, tmp_path / "other.exe")
    procs = [grillo, reader, uninstaller, elsewhere]
    monkeypatch.setattr(passi.psutil, "process_iter", lambda attrs=None: iter(procs))
    monkeypatch.setattr(passi.psutil, "wait_procs", lambda found, timeout=None: (found, []))
    assert passi.stop_running(root) == 2
    assert grillo.terminated and reader.terminated
    assert not uninstaller.terminated and not elsewhere.terminated


# --- the light installer: the voice first, then what to add (design 2026-12-15) -------------------------------------

SCELTA = (INSTALLER / "scelta_voce.iss").read_text(encoding="utf-8") if (INSTALLER / "scelta_voce.iss").exists() else ""
VOCE = (INSTALLER / "voce.iss").read_text(encoding="utf-8")
BOXES = ("assistente", "assistente\\piper", "assistente\\kokoro")


def _tasks() -> dict[str, dict[str, str]]:
    section = ISS.split("\n[Tasks]\n", 1)[1].split("\n[", 1)[0]
    lines = [line for line in section.splitlines() if line.startswith("Name:")]
    parsed = [dict(re.findall(r'(\w+): ("(?:[^"]|"")*"|[^;]*?)(?:;|$)', line)) for line in lines]
    return {p["Name"].strip('"'): {k: v.strip().strip('"') for k, v in p.items()} for p in parsed}


def _code(text: str, head: str) -> str:
    """The body of a [Code] routine, from its head to its «end;» at the start of a line."""
    return text.split(head, 1)[1].split("\nend;", 1)[0]


def test_the_three_boxes():
    tasks = _tasks()
    assert list(tasks)[:2] == ["avvio", "desktop"]  # the old names never change, and stay first
    assert list(tasks)[2:] == list(BOXES)
    for name in BOXES:
        flags = tasks[name].get("Flags", "").split()
        assert "unchecked" in flags, name
        assert tasks[name]["Check"] == "FirstInstall and ForWhoInstalls", name
    assert "dontinheritcheck" not in tasks["assistente"].get("Flags", "")
    assert "checkablealone" in tasks["assistente"]["Flags"].split()  # the assistant without any of its voices
    for name in BOXES[1:]:
        assert "dontinheritcheck" in tasks[name]["Flags"].split(), name  # the assistant alone downloads no voice
    assert "function FirstInstall(): Boolean;" in ISS


def test_the_models_are_never_deleted_by_a_reinstall():
    section = ISS.split("\n[InstallDelete]\n", 1)[1].split("\n[", 1)[0]
    assert not [line for line in section.splitlines() if "modelli" in line.lower() and not line.startswith(";")]
    assert "modelli" not in ISS.split("\n[UninstallDelete]\n", 1)[1].split("\n[", 1)[0].replace("{app}", "")


def test_moving_to_all_users_keeps_the_assistant_s_models():
    code = _code(ISS, "procedure RemovePerUserInstall(Dir: String);")
    kept = set(re.findall(r"CompareText\(Find\.Name, '(\w+)'\) <> 0", code))
    assert kept == {"whisper", "classificatore", "decisore", "kokoro"}


def test_the_exit_code_carries_the_boxes():
    setup = _code(ISS, "function InitializeSetup(): Boolean;")
    assert "(Code >= 100) and (Code <= 131)" in setup
    exit_code = _code(ISS, "function GetCustomSetupExitCode(): Integer;")
    added = dict(re.findall(r"WizardIsTaskSelected\('([^']+)'\) then\s+Result := Result \+ (\d+);", exit_code))
    assert added == {"avvio": "1", "desktop": "2", "assistente": "4", "assistente\\piper": "8",
                     "assistente\\kokoro": "16"}
    assert 100 + sum(int(v) for v in added.values()) == 131
    # The installer that waits reads them back with the same values, and only after a first install.
    for bit in ("4", "8", "16"):
        assert f"((Code - 100) and {bit}) <> 0" in setup, bit


def test_the_elevated_copy_learns_it_is_a_first_install_from_its_parent():
    relaunch = _code(ISS, "function RelaunchParams(): String;")
    assert "(Pos('/FIRST', U) = 1)" in relaunch and "' /FIRST=yes'" in relaunch
    first = _code(ISS, "function DetectFirstInstall(): Boolean;")
    admin, user = first.split("else", 1)
    assert "{param:FIRST|no}" in admin and "Relaunched()" in admin
    assert "HKCU" not in admin and "PerUserInstalled" not in admin  # elevated: nothing of the profile is read
    assert "PerUserInstalled()" in user and "RegKeyExists(HKCU, UninstallKey)" in user
    assert "AllUsersDir() = ''" in user and "RegKeyExists(HKLM64, UninstallKey)" in user


def _megabytes(message: str) -> int:
    return int(re.search(r"(\d+) MB", message).group(1))


def test_the_megabytes_of_the_boxes_are_those_of_the_catalog():
    model_files = pytest.importorskip("grillo.model_files")
    download_voices = pytest.importorskip("grillo.download_voices")
    from grillo.languages import profile

    assistant = sum(model_files.size(group) for group in ("whisper", "decisore", "classificatore")) / 1e6
    expected = {"TaskAssistant": assistant, "TaskKokoro": model_files.size("kokoro") / 1e6}
    for lang in ("en", "it"):
        voice = download_voices.from_catalog(profile(lang).piper_voice)
        expected["TaskPiper"] = sum(voice["dimensione"].values()) / 1e6
        for name, size in expected.items():
            message = re.search(rf"^{lang}\.{name}=(.*)$", ISS, re.M).group(1)
            assert abs(_megabytes(message) - size) <= 5, (lang, name, size)


def test_the_choices_file_is_the_one_grillo_reads():
    first_run = pytest.importorskip("grillo.first_run")
    code = _code(SCELTA, "procedure WriteChoices(")
    assert "ExpandConstant('{localappdata}\\Grillo\\" + first_run.CHOICES + "')" in code
    keys = re.findall(r'\\?"(\w+)\\?": ', code) or re.findall(r'"(\w+)": ', code)
    assert keys == ["versione", "assistente", "piper", "kokoro", "motore", "voce"]
    assert '"versione": ' + str(first_run.VERSION) in code
    escape = _code(SCELTA, "function JsonText(S: String): String;")
    assert "'\\\\'" in escape and "'\\\"'" in escape  # the backslash and the quote are escaped


def test_the_choices_are_written_only_by_the_copy_that_is_not_elevated():
    post = _code(ISS, "procedure CurStepChanged(CurStep: TSetupStep);")
    assert re.search(r"if \(not IsAdminInstallMode\) and FirstInstall\(\) and[^;]*WriteChoices\(", post, re.S)
    # When silent and nothing was asked, nothing is written: the account's settings stay as they are.
    assert "not WizardSilent" in post
    setup = _code(ISS, "function InitializeSetup(): Boolean;")
    assert setup.count("WriteChoices(") == 1 and "if FirstInstall() then" in setup
    assert "WriteChoices" not in _code(ISS, "function GetCustomSetupExitCode(): Integer;")


def test_the_voice_window_only_at_a_first_install_not_silent_not_elevated():
    setup = _code(ISS, "function InitializeSetup(): Boolean;")
    head = setup.split("if IsAdminInstallMode or WizardSilent", 1)[0]  # before anything else, also /CURRENTUSER
    assert re.search(r"if FirstInstall\(\) and not WizardSilent and not IsAdminInstallMode and not IsAdmin then",
                     head)
    assert "AskTheVoice()" in head and head.index("DetectFirstInstall()") < head.index("AskTheVoice()")
    # Before the voice announces Windows' question and before the question itself; the codes and the choices after.
    ask = setup.index("RunAgainAsAdmin(")
    assert setup.index("AskTheVoice()") < setup.index("VoiceAskAdmin()") < ask
    assert ask < setup.index("(Code >= 100) and (Code <= 131)") < setup.index("WriteChoices(")


def test_the_files_taken_during_the_setup_come_before_the_package():
    """With SolidCompression, ExtractTemporaryFile decompresses everything before the file: voci.ps1 after the package
    kept the voice window 15 s in silence. What [Code] extracts is first, and the package starts a new solid block."""
    section = ISS.split("\n[Files]\n", 1)[1].split("\n[", 1)[0]
    lines = [line for line in section.splitlines() if line.startswith("Source:")]
    taken = [line for line in lines if "dontcopy" in line]
    extracted = set(re.findall(r"ExtractTemporaryFile\('([^']+)'\)", ISS + SCELTA + VOCE))
    assert extracted == {"voci.ps1"}
    assert {re.search(r'Source: "([^"]+)"', line).group(1) for line in taken} == extracted
    assert lines[:len(taken)] == taken
    package = lines[len(taken)]
    assert package.startswith('Source: "{#Source}\\*"') and "solidbreak" in package.split("Flags:", 1)[1].split(";")[0]


def test_the_voices_helper_is_carried_and_never_waited_for_long():
    assert re.search(r'^Source: "voci\.ps1"; Flags: dontcopy$', ISS, re.M)
    assert '#include "scelta_voce.iss"' in ISS
    assert ISS.index('#include "voce.iss"') < ISS.index('#include "scelta_voce.iss"')
    start = _code(SCELTA, "function StartHelper(): Boolean;")
    assert "{sysnative}\\WindowsPowerShell\\v1.0\\powershell.exe" in start  # 64-bit, like Grillo
    assert "ewNoWait" in start and "ewWaitUntilTerminated" not in start
    assert "-ExecutionPolicy Bypass" in start and "-Padre ' + IntToStr(GetCurrentProcessId())" in start
    assert "HelperTimeout = 5000;" in SCELTA
    # Commands are written aside and renamed, as voci.ps1 wants.
    send = _code(SCELTA, "procedure HelperSend(Command: String);")
    assert "comando.tmp" in send and "RenameFile(" in send


def test_cancelling_after_the_voice_leaves_no_file_and_no_process():
    """Cancelling the setup after choosing the voice (in the voice window, or later in the wizard) leaves no choices
    file and no helper running. The live check on a PC is the release's."""
    # The choices file has one writer, WriteChoices, called only after an install that ended well.
    code = [line for line in (SCELTA + VOCE + ISS).splitlines() if not line.lstrip().startswith(("//", ";"))]
    named = [line for line in code if "scelte-installazione.json" in line]
    assert len(named) == 1 and named[0].strip() in _code(SCELTA, "procedure WriteChoices(")
    assert len(re.findall(r"\bWriteChoices\(", SCELTA)) == 1 and "WriteChoices" not in VOCE  # its definition only
    calls = [m.start() for m in re.finditer(r"\bWriteChoices\(", ISS)]
    assert len(calls) == 2
    setup = _code(ISS, "function InitializeSetup(): Boolean;")
    after_elevated = setup.split("(Code >= 100) and (Code <= 131)", 1)[1]
    assert "WriteChoices(" in after_elevated   # Inno gives 100-131 only when the elevated install ended well
    # Cancelled in the voice window: the setup ends before anything else, the choices only in memory.
    asked = setup.split("if not AskTheVoice() then", 1)[1]
    assert re.match(r"\s*begin\s*Result := False;\s*Exit;\s*end;", asked)
    post = _code(ISS, "procedure CurStepChanged(CurStep: TSetupStep);")
    assert post.index("if CurStep = ssPostInstall then") < post.index("WriteChoices(")   # after the files are copied
    # The helper: stopped after the window, whatever the answer; again when the setup ends however it ends; it ends by
    # itself when the installer is gone; and it lives in {tmp}, which Inno empties.
    ask = _code(SCELTA, "function AskTheVoice(): Boolean;")
    assert ask.rstrip().endswith("HelperStop();") and "except" in ask
    assert "HelperStop();" in _code(ISS, "procedure DeinitializeSetup();")
    assert "HelperSend('esci');" in _code(SCELTA, "procedure HelperStop();")
    assert "ExpandConstant('{tmp}\\voci')" in _code(SCELTA, "function StartHelper(): Boolean;")
    voci = (INSTALLER / "voci.ps1").read_text(encoding="utf-8-sig")
    assert "while (-not $installatore.HasExited)" in voci and "if ($campi[0] -eq 'esci')" in voci


def test_the_voice_window_lists_only_the_voices_grillo_can_use():
    rows = _code(SCELTA, "procedure ReadVoices(var Notes: String);")
    assert "'solo32'" in rows and "'fine'" in rows
    families = pytest.importorskip("grillo.voices").FAMILIES
    for family in families:
        assert f"'{family}'" in SCELTA, family


def test_every_box_is_said_when_the_arrows_reach_it():
    start = _code(VOCE, "procedure VoiceStart();")
    assert "WizardForm.TasksList.OnClick := @VoiceCheckBoxMoved;" in start
    assert "WizardForm.TasksList.OnKeyUp := @VoiceCheckBoxKey;" in start  # the list moves on keys without a click
    key = _code(VOCE, "procedure VoiceCheckBoxKey(")
    assert all(f"(Key = {vk})" in key for vk in (33, 34, 35, 36, 38, 40))
    said = _code(VOCE, "function CheckBoxSentence(Index: Integer): String;")
    assert "ItemCaption[Index]" in said and "State[Index]" in said
    assert "wpSelectTasks" in VOCE and "AllCheckBoxes()" in VOCE


def test_a_box_that_changes_another_says_it_too():
    """Checking a voice checks the assistant too: the person must hear it (D2 of the live tests)."""
    start = _code(VOCE, "procedure VoiceStart();")
    assert "WizardForm.TasksList.OnClickCheck := @VoiceCheckBoxChanged;" in start
    changed = _code(VOCE, "procedure VoiceCheckBoxChanged(Sender: TObject);")
    assert "BoxesSaid[" in changed and "CheckBoxSentence(I)" in changed and "<> BoxesSaid[I]" in changed
    assert "RememberBoxes()" in changed
    page = VOCE.split("wpSelectTasks:", 1)[1].split("wpReady:", 1)[0]
    assert "RememberBoxes()" in page and "AllCheckBoxes()" in page
    assert "BoxesSaid[I] := CheckBoxSentence(I)" in _code(VOCE, "procedure RememberBoxes();")


def test_the_version_is_said_without_its_dots():
    """SAPI gets the sentence as it is: a voice said «zero febbraio» for the 0.2 of 0.2.19."""
    page = _code(VOCE, "procedure VoicePage(Page: Integer; Version: String);")
    assert "[SpokenVersion(Version)]" in page and "[Version]" not in page
    assert re.search(r"^en\.VoicePoint=point$", ISS, re.M) and re.search(r"^it\.VoicePoint=punto$", ISS, re.M)


def test_the_new_messages_are_in_both_languages():
    names = {lang: set(re.findall(rf"^{lang}\.(\w+)=", ISS, re.M)) for lang in ("en", "it")}
    for new in ("TaskAssistant", "TaskPiper", "TaskKokoro", "VoiceQuestion", "VoiceTry", "VoiceSample",
                "VoiceHelp", "VoiceNoneInLanguage", "VoiceOnly32Bit", "VoiceFamilyOnecore", "VoiceFamilySapi5",
                "VoiceFamilyOther", "VoiceBox"):
        assert new in names["en"] and new in names["it"], new
    for lang in ("en", "it"):  # it says there is none and that one can go on: no directions elsewhere
        none = re.search(rf"^{lang}\.VoiceNoneInLanguage=(.*)$", ISS, re.M).group(1)
        assert "Windows" not in none and none.count(".") == 1, none
    used = set(re.findall(r"CustomMessage\('(\w+)'\)", SCELTA + VOCE + ISS))
    assert used <= names["en"], used - names["en"]
