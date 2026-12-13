# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
r"""The system task \Grillo\Aggiorna (grillo/apply_pending.py, grillo/system_task.py) and the administrator's rollback.

Everything in an inbox is untrusted: these tests write there what a user (or an attacker) could write, and check
that only a signed, newer, binary-free update or a catalog voice gets through, read by handle from the inbox in the
requester's own profile, and that SYSTEM never deletes anything there. schtasks is never run: system_task gets a fake
one, and the profile list of HKLM is a dict. The owner of the files is a hook (the tests run elevated over SSH on
Windows, where files belong to Administrators); the final path is the real one.
"""

import hashlib
import json
import os
import sys
import threading
import uuid
import zipfile
from pathlib import Path
from types import SimpleNamespace

import pytest

signing = pytest.importorskip("nacl.signing")

from grillo import aggiorna, apply_pending, download_voices, install_mode, installa_passi, model_urls, system_task  # noqa: E402,I001
from grillo import updater  # noqa: E402

OLD = "1.0"
SID = "S-1-5-21-1111111111-2222222222-3333333333-1001"
OTHER = "S-1-5-21-1111111111-2222222222-3333333333-1002"


@pytest.fixture
def env(tmp_path, monkeypatch):
    """An all-users install of version 1.0 (BASE 3), its state under a fake %PROGRAMDATA%, and two user profiles
    (the one of the tests, SID, and OTHER), each with its own inbox."""
    tmp_path = tmp_path.resolve()
    root = tmp_path / "Programmi" / "Grillo"
    _code(root / "grillo", OLD)
    (root / install_mode.MARKER).write_text("{}", encoding="utf-8")
    local = tmp_path / "Users" / "utente" / "AppData" / "Local"
    monkeypatch.setenv("PROGRAMDATA", str(tmp_path / "ProgramData"))
    monkeypatch.setenv("LOCALAPPDATA", str(local))
    monkeypatch.setattr(install_mode, "ROOT", root)  # system_task.request() finds the state folder from it
    state = install_mode.state_dir(root)
    state.mkdir(parents=True)
    inboxes = {SID: install_mode.inbox_dir(),
               OTHER: tmp_path / "Users" / "altro" / "AppData" / "Local" / "Grillo" / "arrivo"}
    for inbox in inboxes.values():
        inbox.mkdir(parents=True)
    owners = {}  # file name -> owner SID, when it is not the user of the profile

    def owner(fd):
        final = apply_pending._final_path(fd)
        if Path(final).name in owners:
            return owners[Path(final).name]
        return next((sid for sid, inbox in inboxes.items() if final.startswith(str(inbox))), None)
    monkeypatch.setattr(apply_pending, "_owner_sid", owner)
    monkeypatch.setattr(system_task, "user_sid", lambda: SID)
    key = signing.SigningKey.generate()
    return SimpleNamespace(root=root, state=state, inbox=inboxes[SID], inboxes=inboxes, local=local, key=key,
                           keys=(key.verify_key.encode().hex(),), tmp=tmp_path, owners=owners)


def _code(folder: Path, version: str, base: int = 3) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "__init__.py").write_text("", encoding="utf-8")
    (folder / "version.py").write_text(f'VERSION = "{version}"\nBASE = {base}\n', encoding="utf-8")


def _installed(env) -> str:
    return (env.root / "grillo" / "version.py").read_text(encoding="utf-8").split('"')[1]


def _ask(env, request, files: dict[str, bytes] | None = None, sid: str = SID) -> dict:
    folder = env.inboxes[sid]
    for name, data in (files or {}).items():
        (folder / name).write_bytes(data)
    (folder / "richiesta.json").write_text(json.dumps(request), encoding="utf-8")
    return request


def _new(action: str, **fields) -> dict:
    return {"azione": action, "id": str(uuid.uuid4()), **fields}


def _release_files(env, version: str, base: int = 3, extra: dict | None = None, key=None) -> dict[str, bytes]:
    entries = {"grillo/__init__.py": b"", "grillo/version.py": f'VERSION = "{version}"\nBASE = {base}\n'.encode(),
               **(extra or {})}
    z = env.tmp / f"rilascio-{version}.zip"
    with zipfile.ZipFile(z, "w") as f:
        for name, data in entries.items():
            f.writestr(name, data)
    data = z.read_bytes()
    manifest = json.dumps({"versione": version, "base": base, "sha256": hashlib.sha256(data).hexdigest(),
                           "dimensione": len(data), "note": "", "pacchetti_minimi": {}}).encode()
    return {f"grillo-{version}.zip": data, f"grillo-{version}.json": manifest,
            f"grillo-{version}.json.sig": (key or env.key).sign(manifest).signature}


def _release(env, version: str, sid: str = SID, **kwargs) -> dict:
    """What the supervisor puts in the inbox for an update: the request, the zip, the manifest and its signature."""
    return _ask(env, _new("applica", versione=version), _release_files(env, version, **kwargs), sid)


def _run(env, busy: bool = False) -> dict | None:
    return apply_pending.run(env.root, env.inboxes, env.state, env.keys, lambda sid: busy).get(SID)


def _outcome(env, sid: str = SID) -> dict:
    return json.loads((env.state / "esiti" / f"{sid}.json").read_text(encoding="utf-8"))


def _inbox(env) -> dict:
    return {str(p.relative_to(env.inbox)): p.is_dir() or p.read_bytes() for p in sorted(env.inbox.rglob("*"))}


def _assert_untouched(env, outcome: str) -> dict:
    result = _outcome(env)
    assert result["esito"] == outcome
    assert _installed(env) == OLD and not (env.root / "grillo.vecchia").exists()
    assert not (env.state / "lavoro").exists() or list((env.state / "lavoro").iterdir()) == []
    return result


# --- applica ------------------------------------------------------------------------------------------------------

def test_apply_ok(env):
    request = _release(env, "1.1")
    before = _inbox(env)
    result = _run(env)
    assert result["esito"] == "applicato" and result["versione"] == "1.1" and result["id"] == request["id"]
    assert _outcome(env) == result
    assert _installed(env) == "1.1"
    assert (env.root / "grillo.vecchia" / "version.py").read_text(encoding="utf-8").startswith(f'VERSION = "{OLD}"')
    assert list((env.root / "grillo" / "__pycache__").glob("version.*.pyc"))  # Python cannot write them later
    assert list((env.state / "lavoro").iterdir()) == []
    assert not (env.state / "in_prova.json").exists()  # nobody would count the starts: no trial
    assert _inbox(env) == before  # SYSTEM never deletes in the inbox: the user cleans his own files


def test_update_is_extracted_next_to_grillo(env, monkeypatch):
    seen = []
    real = aggiorna.applica

    def applica(root):
        seen.append(((root / "grillo.nuova" / "grillo").is_dir(), (env.state / "nuova").exists()))
        return real(root)
    monkeypatch.setattr(aggiorna, "applica", applica)
    _release(env, "1.1")
    assert _run(env)["esito"] == "applicato" and seen == [(True, False)]
    assert not (env.root / "grillo.nuova").exists()


def test_per_user_extraction_does_not_change(tmp_path):
    assert aggiorna._new_dir(tmp_path) == tmp_path / "aggiornamenti" / "nuova"


def test_apply_rejects_bad_signature(env):
    _release(env, "1.1", key=signing.SigningKey.generate())
    assert _run(env)["esito"] == "rifiutato"
    _assert_untouched(env, "rifiutato")


def test_apply_rejects_changed_zip(env):
    _release(env, "1.1")
    with zipfile.ZipFile(env.inbox / "grillo-1.1.zip", "a") as f:
        f.writestr("grillo/altro.py", b"print('x')")
    assert _run(env)["esito"] == "rifiutato"
    _assert_untouched(env, "rifiutato")


@pytest.mark.parametrize("version", [OLD, "0.9"])
def test_apply_rejects_older_version(env, version):
    _release(env, version)
    assert _run(env)["esito"] == "rifiutato"
    _assert_untouched(env, "rifiutato")


def test_apply_rejects_other_base(env):
    _release(env, "1.1", base=4)
    assert _run(env)["esito"] == "rifiutato"
    _assert_untouched(env, "rifiutato")


@pytest.mark.parametrize("name", ["grillo/x.dll", "grillo/a/b.pyd", "grillo/x.exe", "grillo/run.ps1"])
def test_apply_rejects_binaries(env, name):
    _release(env, "1.1", extra={name: b"MZ"})
    result = _run(env)
    assert result["esito"] == "rifiutato" and result["messaggio"]
    _assert_untouched(env, "rifiutato")


@pytest.mark.parametrize("name", ["grillo/../avvio.py", "/grillo/x.py", "grillo/x.py:flusso", "grillo/CON.py",
                                  "grillo/conout$", "grillo/x.py.", "grillo/a?b.py", "grillo/a\x01.py"])
def test_apply_rejects_bad_names_in_the_zip(env, name):
    _release(env, "1.1", extra={name: b""})
    assert _run(env)["esito"] == "rifiutato"
    _assert_untouched(env, "rifiutato")


def _link(kind: str, target: Path, link: Path) -> None:
    try:
        if kind == "symlink":
            link.symlink_to(target, target_is_directory=target.is_dir())
        elif kind == "hardlink":
            os.link(target, link)
        else:  # a directory junction (Windows) or, elsewhere, a link to a directory
            if sys.platform == "win32":
                import _winapi

                _winapi.CreateJunction(str(target), str(link))
            else:
                link.symlink_to(target, target_is_directory=True)
    except (OSError, NotImplementedError) as e:
        pytest.skip(f"cannot make a {kind} here: {e}")


@pytest.mark.parametrize("kind", ["symlink", "hardlink"])
def test_apply_rejects_symlink_in_inbox(env, kind):
    """A link in the inbox would make SYSTEM read a file chosen by the user: the request is refused."""
    _release(env, "1.1")
    zip_ = env.inbox / "grillo-1.1.zip"
    elsewhere = env.tmp / "altrove.zip"
    os.replace(zip_, elsewhere)
    _link(kind, elsewhere, zip_)
    assert _run(env)["esito"] == "rifiutato"
    _assert_untouched(env, "rifiutato")
    assert elsewhere.read_bytes()


@pytest.mark.parametrize("level", ["arrivo", "Grillo"])
def test_inbox_that_is_a_junction_is_refused(env, level):
    """The profile's arrivo (or a folder above it) made a junction to a folder with the expected names: the final
    path gives it away. No request is read through it, nothing there changes."""
    _release(env, "1.1")
    moved = env.inbox if level == "arrivo" else env.inbox.parent
    outside = env.tmp / "fuori"
    os.replace(moved, outside)
    before = {str(p.relative_to(outside)): p.is_dir() or p.read_bytes() for p in outside.rglob("*")}
    _link("junction", outside, moved)
    assert _run(env) is None and not (env.state / "esiti" / f"{SID}.json").exists()
    assert _installed(env) == OLD
    assert {str(p.relative_to(outside)): p.is_dir() or p.read_bytes() for p in outside.rglob("*")} == before


def test_swap_between_open_and_check_is_refused(env, monkeypatch):
    """What the handle says wins: a final path that is not the expected one refuses."""
    real = apply_pending._final_path
    _release(env, "1.1")
    monkeypatch.setattr(apply_pending, "_final_path",
                        lambda fd: (lambda p: str(env.tmp / "altrove" / Path(p).name) if p.endswith(".zip") else p)(real(fd)))
    assert _run(env)["esito"] == "rifiutato"
    _assert_untouched(env, "rifiutato")
    monkeypatch.setattr(apply_pending, "_final_path", lambda fd: str(env.tmp / "richiesta.json"))
    _release(env, "1.1")
    assert _run(env) is None  # the request itself: nobody's to answer


def test_owner_must_be_the_user_of_the_name(env):
    _release(env, "1.1")
    env.owners["grillo-1.1.zip"] = OTHER  # someone else's zip in my folder
    assert _run(env)["esito"] == "rifiutato"
    _assert_untouched(env, "rifiutato")
    env.owners.clear()
    _release(env, "1.1")
    env.owners["richiesta.json"] = OTHER  # a request in my profile written by someone else: no outcome in my name
    assert _run(env) is None and _outcome(env)["esito"] == "rifiutato"


def test_owner_may_be_the_administrators(env):
    """The supervisor of that user runs elevated: his files belong to the Administrators group."""
    _release(env, "1.1")
    env.owners.update({n: apply_pending.ADMINISTRATORS_SID for n in ("richiesta.json", "grillo-1.1.zip")})
    assert _run(env)["esito"] == "applicato"


def test_system_never_deletes_in_the_inbox_and_ignores_the_rest(env):
    (env.inbox / "spazzatura.bin").write_bytes(b"x" * 100)
    (env.inbox / "cartella").mkdir()
    (env.inbox / "cartella" / "x.txt").write_text("x", encoding="utf-8")
    (env.inbox / "richiesta.json.tmp").write_text("{", encoding="utf-8")
    _release(env, "1.1")
    before = _inbox(env)
    assert _run(env)["esito"] == "applicato"
    assert _inbox(env) == before


def test_a_request_is_served_once(env):
    _release(env, "1.1")
    assert _run(env)["esito"] == "applicato"
    first = _outcome(env)
    assert _run(env) is None and _outcome(env) == first  # the same id: not again
    _release(env, "1.2")
    assert _run(env)["esito"] == "applicato" and _installed(env) == "1.2"


def test_requests_of_several_users_in_order(env):
    _ask(env, _new("voce", nome="it_IT-inventata-medium"), sid=OTHER)
    os.utime(env.inboxes[OTHER] / "richiesta.json", (1, 1))
    _release(env, "1.1")
    served = apply_pending.run(env.root, env.inboxes, env.state, env.keys, lambda sid: False)
    assert list(served) == [OTHER, SID]
    assert served[OTHER]["esito"] == "rifiutato" and served[SID]["esito"] == "applicato"


def test_at_most_some_requests_per_run(env, monkeypatch, caplog):
    monkeypatch.setattr(apply_pending, "MAX_REQUESTS_PER_RUN", 1)
    _ask(env, _new("voce", nome="it_IT-inventata-medium"), sid=OTHER)
    os.utime(env.inboxes[OTHER] / "richiesta.json", (1, 1))
    _release(env, "1.1")
    with caplog.at_level("INFO", logger="grillo.apply_pending"):
        assert list(apply_pending.run(env.root, env.inboxes, env.state, env.keys, lambda sid: False)) == [OTHER]
    assert "1 requests wait for the next run" in caplog.text
    assert list(apply_pending.run(env.root, env.inboxes, env.state, env.keys, lambda sid: False)) == [SID]


class _FakeWinreg:
    """The keys of ProfileList, as a dict: {SID: (ProfileImagePath, kind)}."""
    HKEY_LOCAL_MACHINE, REG_SZ, REG_EXPAND_SZ = "HKLM", 1, 2

    def __init__(self, entries):
        self.entries = entries

    def OpenKey(self, key, name):
        import contextlib

        return contextlib.nullcontext(name)

    def QueryInfoKey(self, key):
        return (len(self.entries), 0, 0)

    def EnumKey(self, key, i):
        return list(self.entries)[i]

    def QueryValueEx(self, key, name):
        assert name == "ProfileImagePath"
        if self.entries[key] is None:
            raise FileNotFoundError(key)
        return self.entries[key]

    def ExpandEnvironmentStrings(self, value):
        return value.replace("%SystemDrive%", "C:")


def test_profiles_from_the_profile_list(monkeypatch):
    fake = _FakeWinreg({
        SID: ("C:\\Users\\utente", 1),
        OTHER: ("%SystemDrive%\\Users\\altro", 2),
        "S-1-5-18": ("C:\\Windows\\system32\\config\\systemprofile", 2),  # SYSTEM: not a user
        "S-1-5-21-1-2-3-500.bak": ("C:\\Users\\vecchio", 1),
        "S-1-5-21-1-2-3-1003": ("Users\\relativo", 1),
        "S-1-5-21-1-2-3-1004": None,
    })
    monkeypatch.setitem(sys.modules, "winreg", fake)
    found = apply_pending.profiles()
    assert set(found) == {SID, OTHER}
    assert str(found[SID]).replace("/", "\\").endswith("Users\\utente\\AppData\\Local\\Grillo\\arrivo")
    assert str(found[OTHER]).replace("/", "\\").startswith("C:\\Users\\altro")


def test_a_file_too_big_is_refused(env, monkeypatch):
    monkeypatch.setattr(apply_pending, "MAX_MANIFEST", 10)
    _release(env, "1.1")
    assert _run(env)["esito"] == "rifiutato"
    _assert_untouched(env, "rifiutato")


@pytest.mark.parametrize("request_", [
    {"azione": "applica", "id": str(uuid.uuid4())},
    {"azione": "applica", "id": str(uuid.uuid4()), "versione": 1.1},
    {"azione": "applica", "id": str(uuid.uuid4()), "versione": "../1.1"},
    {"azione": "applica", "id": str(uuid.uuid4()), "versione": "1.1", "altro": 1},
    {"azione": "applica", "versione": "1.1"},
    {"azione": "applica", "id": "1234", "versione": "1.1"},
    {"azione": "torna_indietro", "id": str(uuid.uuid4())},  # only an administrator goes back
    {"azione": "voce", "id": str(uuid.uuid4()), "nome": "..\\it_IT-paola-medium"},
    {"azione": "voce", "id": str(uuid.uuid4()), "nome": "it_IT-paola-medium", "sha256": "0" * 64},
    {"azione": "formatta", "id": str(uuid.uuid4())},
    ["applica"],
    "applica",
])
def test_request_is_validated_strictly(env, request_):
    _ask(env, request_)
    assert _run(env)["esito"] == "rifiutato"
    _assert_untouched(env, "rifiutato")


def test_request_too_big_or_not_json(env):
    (env.inbox / "richiesta.json").write_text('{"azione": "applica"' + " " * 10000 + "}", encoding="utf-8")
    assert _run(env) is None  # over the limit: not even read
    (env.inbox / "richiesta.json").write_bytes(b"\xff{")
    assert _run(env)["esito"] == "rifiutato"


def test_apply_waits_when_running_elsewhere(env):
    _release(env, "1.1")
    asked = []
    result = apply_pending.run(env.root, env.inboxes, env.state, env.keys, lambda sid: asked.append(sid) or True)[SID]
    assert result["esito"] == "occupato" and asked == [SID]
    _assert_untouched(env, "occupato")


def test_interrupted_swap_is_repaired(env):
    os.replace(env.root / "grillo", env.root / "grillo.vecchia")
    assert _run(env) is None and _installed(env) == OLD and not (env.root / "grillo.vecchia").exists()


# --- the administrator's rollback ---------------------------------------------------------------------------------

@pytest.fixture
def admin(env, monkeypatch):
    monkeypatch.setattr(apply_pending, "this_install", lambda root: root == env.root)
    monkeypatch.setattr(apply_pending, "is_elevated", lambda: True)
    monkeypatch.setenv("GRILLO_LANGUAGE", "it")  # rollback_as_admin may set English: restored after the test


def test_rollback_one_step_only(env, admin, monkeypatch):
    _release(env, "1.1")
    assert _run(env)["esito"] == "applicato"
    _release(env, "1.2")
    assert _run(env)["esito"] == "applicato"
    assert apply_pending.rollback_as_admin(env.root) == 0 and _installed(env) == "1.1"
    assert "1.2" in aggiorna.discarded(env.root)
    assert apply_pending.rollback_as_admin(env.root) == 1 and _installed(env) == "1.1"  # never to 1.0
    _release(env, "1.2")
    assert _run(env)["esito"] == "rifiutato" and _installed(env) == "1.1"  # the discarded one does not come back


def test_rollback_needs_an_administrator(env, admin, monkeypatch):
    _release(env, "1.1")
    _run(env)
    monkeypatch.setattr(apply_pending, "is_elevated", lambda: False)
    assert apply_pending.rollback_as_admin(env.root) == 3 and _installed(env) == "1.1"
    monkeypatch.setattr(apply_pending, "this_install", lambda root: False)
    assert apply_pending.rollback_as_admin(env.root) == 2


def test_rollback_repairs_an_interrupted_swap(env, admin):
    os.replace(env.root / "grillo", env.root / "grillo.vecchia")
    assert apply_pending.rollback_as_admin(env.root) == 1 and _installed(env) == OLD


# --- voce -------------------------------------------------------------------------------------------------------------

@pytest.fixture
def voice(monkeypatch):
    onnx, json_ = b"modello" * 100, b'{"x": 1}'
    entry = {"nome": "it_IT-prova-medium", "etichetta": "Prova", "repo": "rhasspy/piper-voices",
             "onnx": "x/it_IT-prova-medium.onnx", "json": "x/it_IT-prova-medium.onnx.json",
             "sha256": {"onnx": hashlib.sha256(onnx).hexdigest(), "json": hashlib.sha256(json_).hexdigest()},
             "dimensione": {"onnx": len(onnx), "json": len(json_)}}
    monkeypatch.setattr(model_urls, "ALL_PIPER_VOICES", model_urls.ALL_PIPER_VOICES + (entry,))
    return entry, onnx, json_


def test_voice_hash_from_catalog_not_inbox(env, voice):
    entry, onnx, json_ = voice
    piper = env.root / "modelli" / "piper"
    name = entry["nome"]
    # Files the user made up (of the right size): refused, the catalog decides.
    _ask(env, _new("voce", nome=name), {name + ".onnx": b"altro!!" * 100, name + ".onnx.json": json_})
    assert _run(env)["esito"] == "rifiutato" and not piper.exists()
    _ask(env, _new("voce", nome=name), {name + ".onnx": onnx, name + ".onnx.json": json_})
    assert _run(env) == {**_outcome(env), "esito": "voce_installata"}
    assert (piper / (name + ".onnx")).read_bytes() == onnx
    assert (piper / (name + ".onnx.json")).read_bytes() == json_
    assert sorted(p.name for p in piper.iterdir()) == [name + ".onnx", name + ".onnx.json"]


def test_voice_part_file_does_not_stay(env, voice, monkeypatch):
    entry, onnx, json_ = voice
    name = entry["nome"]
    piper = env.root / "modelli" / "piper"
    (piper / (name + ".onnx") / "dentro").mkdir(parents=True)  # in the way: the rename fails
    _ask(env, _new("voce", nome=name), {name + ".onnx": onnx, name + ".onnx.json": json_})
    assert _run(env)["esito"] == "errore"
    assert [p.name for p in piper.iterdir()] == [name + ".onnx"]  # no .parte left


def test_voice_not_in_catalog_is_refused(env):
    _ask(env, _new("voce", nome="it_IT-inventata-medium"), {"it_IT-inventata-medium.onnx": b"x",
                                                            "it_IT-inventata-medium.onnx.json": b"{}"})
    assert _run(env)["esito"] == "rifiutato"
    assert not (env.root / "modelli").exists()


def test_kokoro_hash_from_installed_list(env):
    model, voices = b"kokoro" * 50, b"voci" * 20
    files = {model_urls.KOKORO_MODEL: model, model_urls.KOKORO_VOICES: voices}
    _ask(env, _new("voce", nome="kokoro"), files)
    assert _run(env)["esito"] == "rifiutato"  # no modelli.sha256 in the install: nothing to check against
    (env.root / "modelli.sha256").write_text(
        "".join(f"{hashlib.sha256(d).hexdigest()}  kokoro/{n}\n" for n, d in files.items()), encoding="utf-8")
    _ask(env, _new("voce", nome="kokoro"), {**files, model_urls.KOKORO_VOICES: b"cambiata"})
    assert _run(env)["esito"] == "rifiutato" and not (env.root / "modelli" / "kokoro").exists()
    _ask(env, _new("voce", nome="kokoro"), files)
    assert _run(env)["esito"] == "voce_installata"
    assert (env.root / "modelli" / "kokoro" / model_urls.KOKORO_MODEL).read_bytes() == model


# --- the real "running elsewhere", the protected folders ----------------------------------------------------------

class _Process:
    def __init__(self, pid, exe, name, user="PC\\altro"):
        self.pid, self.info = pid, {"exe": exe, "name": name, "username": user}


def test_running_elsewhere_counts_unreadable_python(env, monkeypatch):
    import psutil

    inside = str(env.root / "python" / "pythonw.exe")
    cases = [
        ([_Process(1, inside, "pythonw.exe")], True),
        ([_Process(1, inside, "pythonw.exe", user="PC\\chiede")], False),  # the one who asks, in any session
        ([_Process(1, str(env.tmp / "altro" / "python.exe"), "python.exe")], False),
        ([_Process(1, None, "python.exe")], True),  # access denied: busy rather than overwrite
        ([_Process(1, None, "grillo_lettore.exe")], True),
        ([_Process(1, None, "notepad.exe")], False),
        ([_Process(os.getpid(), inside, "python.exe")], False),
    ]
    for processes, expected in cases:
        monkeypatch.setattr(psutil, "process_iter", lambda attrs=None, p=processes: iter(p))
        assert apply_pending.grillo_running_elsewhere(env.root, "pc\\CHIEDE") is expected, processes[0].info


def test_protected_folders(env, monkeypatch):
    owner = {"value": apply_pending.SYSTEM_SID}
    monkeypatch.setattr(apply_pending, "_path_owner_sid", lambda path: owner["value"])
    assert apply_pending.protected_folder(env.state)
    owner["value"] = apply_pending.ADMINISTRATORS_SID
    assert apply_pending.protected_folder(env.state)
    owner["value"] = SID
    assert not apply_pending.protected_folder(env.state)
    owner["value"] = apply_pending.SYSTEM_SID
    _link("junction", env.state, env.tmp / "finta")
    assert not apply_pending.protected_folder(env.tmp / "finta")
    assert not apply_pending.protected_folder(env.tmp / "manca")


def test_main_refuses_another_folder(env, tmp_path, monkeypatch):
    monkeypatch.setenv("GRILLO_LANGUAGE", "it")  # main() sets English for itself: restored after the test
    assert apply_pending.main(tmp_path) == 2  # not the folder of the code that runs


def test_main_refuses_unprotected_state(env, monkeypatch):
    monkeypatch.setenv("GRILLO_LANGUAGE", "it")
    monkeypatch.setattr(apply_pending, "this_install", lambda root: True)
    monkeypatch.setattr(apply_pending, "program_data", lambda: env.tmp / "ProgramData")
    monkeypatch.setattr(apply_pending, "_path_owner_sid", lambda path: SID)  # made by a user
    _release(env, "1.1")
    assert apply_pending.main(env.root) == 3
    assert _installed(env) == OLD and not (env.state / "attivita.log").exists() and not (env.state / "esiti").exists()


def test_sid_names():
    ok = ["S-1-5-21-1-2-3-1001", "S-1-12-1-1234567890-1234567890-1234567890-1234567890", SID]
    bad = ["S-1-5-18", "S-1-5-32-544", "S-1-5-21-1-2-3", "S-1-5-21-1-2-3-4-5", "s-1-5-21-1-2-3-4",
           "S-1-5-21-1-2-3-12345678901", "S-1-5-21-1-2-3-4\n", "..\\S-1-5-21-1-2-3-4"]
    assert all(apply_pending.SID_RE.fullmatch(s) for s in ok)
    assert not any(apply_pending.SID_RE.fullmatch(s) for s in bad)


def test_installa_passi_options():
    args = installa_passi.parse_arguments(["--apply-pending", "--folder", "C:\\Programmi\\Grillo"])
    assert args.apply_pending and args.folder == Path("C:\\Programmi\\Grillo") and not args.stop
    assert installa_passi.parse_arguments(["--go-back", "--folder", "C:\\G"]).roll_back


# --- system_task.request --------------------------------------------------------------------------------------------

def _fake_schtasks(env, monkeypatch, busy=lambda sid: False, delay=0.0):
    started = []

    def run(command, **kwargs):
        started.append(command)
        serve = lambda: apply_pending.run(env.root, env.inboxes, env.state, env.keys, busy)  # noqa: E731
        threading.Timer(delay, serve).start() if delay else serve()
        return SimpleNamespace(returncode=0, stdout="", stderr="")
    monkeypatch.setattr(system_task.subprocess, "run", run)
    return started


def test_request_runs_the_task_and_returns_the_outcome(env, monkeypatch):
    downloads = env.tmp / "scarico"
    downloads.mkdir()
    for name, data in _release_files(env, "1.1").items():
        (downloads / name).write_bytes(data)
    started = _fake_schtasks(env, monkeypatch, delay=0.2)
    result = system_task.request({"azione": "applica", "versione": "1.1"}, sorted(downloads.iterdir()), timeout=10)
    assert started == [["schtasks", "/run", "/tn", r"\Grillo\Aggiorna"]]
    assert result["esito"] == "applicato" and _installed(env) == "1.1" and apply_pending.ID_RE.fullmatch(result["id"])
    assert list(env.inbox.rglob("*")) == []  # the user cleaned his own files


def test_request_does_not_take_someone_elses_outcome(env, monkeypatch):
    monkeypatch.setattr(system_task.subprocess, "run", lambda *a, **k: SimpleNamespace(returncode=0, stdout="", stderr=""))
    (env.state / "esiti").mkdir()
    (env.state / "esiti" / f"{SID}.json").write_text(json.dumps({"esito": "applicato", "id": str(uuid.uuid4())}))
    assert system_task.request({"azione": "voce", "nome": "kokoro"}, [], timeout=0.5) == {"esito": "tempo_scaduto"}
    assert (env.inbox / "richiesta.json").exists()  # the task may still serve it


def test_request_when_the_task_does_not_start(env, monkeypatch):
    monkeypatch.setattr(system_task.subprocess, "run", lambda *a, **k: SimpleNamespace(returncode=1, stdout="", stderr="x"))
    assert system_task.request({"azione": "voce", "nome": "kokoro"}, [], timeout=5)["esito"] == "errore"
    monkeypatch.setattr(system_task.subprocess, "run", lambda *a, **k: (_ for _ in ()).throw(FileNotFoundError()))
    assert system_task.request({"azione": "voce", "nome": "kokoro"}, [], timeout=5)["esito"] == "errore"
    assert not (env.inbox / "richiesta.json").exists()


def test_request_refuses_an_inbox_that_is_a_link(env, monkeypatch):
    outside = env.tmp / "documenti"
    outside.mkdir()
    (outside / "tesi.docx").write_bytes(b"importante")
    env.inbox.rmdir()
    _link("junction", outside, env.inbox)
    monkeypatch.setattr(system_task.subprocess, "run", lambda *a, **k: pytest.fail("schtasks started"))
    assert system_task.request({"azione": "voce", "nome": "kokoro"}, [], timeout=5)["esito"] == "errore"
    assert (outside / "tesi.docx").read_bytes() == b"importante"


# --- the user's side: updater.py, download_voices.py and tts in the all-users install -------------------------------

@pytest.fixture
def task(env, monkeypatch):
    """schtasks replaced by the task itself, run at once (as SYSTEM would)."""
    state = {"busy": False}
    _fake_schtasks(env, monkeypatch, busy=lambda sid: state["busy"])
    monkeypatch.setattr(updater, "RESTART_WAIT", 0)
    monkeypatch.delenv("GRILLO_OUTCOME", raising=False)
    return state


def _updater(env, monkeypatch, version="1.1", busy=lambda: False):
    """An Updater on the all-users install, with a release of version that it "downloads"."""
    data = _release_files(env, version)
    manifest = json.loads(data[f"grillo-{version}.json"])
    available = aggiorna.Available(version, "", 3, {}, "https://github.com/x.zip", manifest["sha256"],
                                   manifest["dimensione"], data[f"grillo-{version}.json"],
                                   data[f"grillo-{version}.json.sig"])

    def check(*_a, **_k):
        aggiorna.last_outcome = "ok"
        return available

    def download(d, folder, source=None, progress=None):
        folder.mkdir(parents=True, exist_ok=True)
        (folder / f"grillo-{version}.zip").write_bytes(data[f"grillo-{version}.zip"])
        return folder / f"grillo-{version}.zip"

    monkeypatch.setattr(aggiorna, "check", check)
    monkeypatch.setattr(aggiorna, "download", download)
    said, relaunched = [], []
    u = updater.Updater(said.append, busy, lambda: relaunched.append(os.environ.get("GRILLO_OUTCOME")),
                        threading.Event(), lambda: True, env.root, version=OLD, base=3, mode=lambda: "ask")
    return u, said, relaunched


def test_updater_all_users_applies_with_the_task(env, monkeypatch, task):
    u, said, relaunched = _updater(env, monkeypatch)
    u.request()
    assert _installed(env) == "1.1"
    assert relaunched == [_outcome(env)["id"]]  # avvio.py says the outcome with this id
    assert not (env.local / "Grillo" / "aggiornamenti" / "scarico").exists()
    assert not (env.root / "aggiornamenti").exists()  # nothing written in the install folder by the user
    assert said[-1] == "Mi riavvio per aggiornarmi, torno tra pochi secondi."


def test_updater_all_users_busy_elsewhere_keeps_the_download(env, monkeypatch, task):
    task["busy"] = True
    u, said, relaunched = _updater(env, monkeypatch)
    u.request()
    assert _installed(env) == OLD and relaunched == []
    assert said[-1] == system_task.text({"esito": "occupato"})
    assert (env.local / "Grillo" / "aggiornamenti" / "scarico" / "pronto.json").exists()
    task["busy"] = False
    u.request()  # already downloaded: only the task and the restart remain
    assert _installed(env) == "1.1" and len(relaunched) == 1


def test_updater_all_users_no_next_start_promise(env, monkeypatch, task):
    u, said, relaunched = _updater(env, monkeypatch, busy=lambda: True)
    u.request()
    assert said[-1] == "L'aggiornamento è pronto. Quando l'assistente ha finito, premi di nuovo Grillo più U."
    assert relaunched == [] and _installed(env) == OLD


def test_locked_folder_is_not_a_refusal(env, monkeypatch, task):
    """A folder held for a moment (antivirus): the download is kept, the user can ask again."""
    def locked(root):
        raise aggiorna.ErroreAggiornamento("locked")
    u, said, relaunched = _updater(env, monkeypatch)
    with monkeypatch.context() as m:
        m.setattr(aggiorna, "applica", locked)
        u.request()
    assert _outcome(env)["esito"] == "non_applicato" and "Grillo più U" in said[-1]
    assert relaunched == [] and _installed(env) == OLD
    u.request()
    assert _installed(env) == "1.1" and len(relaunched) == 1


@pytest.mark.parametrize("result, phrase, restarts", [
    ("ok", "Torno alla versione precedente. Mi riavvio, torno tra pochi secondi.", 1),
    ("annullato", "Per tornare alla versione precedente serve un amministratore.", 0),
    ("niente", "Non c'è una versione precedente a cui tornare.", 0),
])
def test_updater_all_users_back_as_administrator(env, monkeypatch, task, result, phrase, restarts):
    (env.root / "grillo.vecchia").mkdir()
    asked = []
    monkeypatch.setattr(system_task, "rollback_elevated", lambda root: asked.append(root) or result)
    monkeypatch.setattr(system_task, "request", lambda *a, **k: pytest.fail("the task never goes back"))
    u, said, relaunched = _updater(env, monkeypatch)
    u.back()
    assert asked == [env.root] and said[-1] == phrase and len(relaunched) == restarts
    assert said[0] == "Serve la conferma di un amministratore: si apre la finestra di Windows."  # before the prompt


def test_updater_all_users_back_without_old_version(env, monkeypatch, task):
    monkeypatch.setattr(system_task, "rollback_elevated", lambda root: pytest.fail("no UAC prompt for nothing"))
    u, said, relaunched = _updater(env, monkeypatch)
    u.back()
    assert said[-1] == "Non c'è una versione precedente a cui tornare."


def test_voice_download_all_users_goes_through_the_task(env, monkeypatch, task, voice):
    import io

    entry, onnx, json_ = voice
    piper = env.root / "modelli" / "piper"
    monkeypatch.setattr(download_voices, "folder", lambda: piper)
    file = {download_voices.url(entry, "onnx"): onnx, download_voices.url(entry, "json"): json_}
    download_voices.download(entry, open_=lambda address: io.BytesIO(file[address]))
    assert (piper / (entry["nome"] + ".onnx")).read_bytes() == onnx
    assert list((env.local / "Grillo" / "voci_da_installare").iterdir()) == []
    (piper / (entry["nome"] + ".onnx")).unlink()
    monkeypatch.setitem(entry, "sha256", {**entry["sha256"], "json": "0" * 64})  # the installed catalog disagrees
    with pytest.raises(download_voices.VoiceError):
        download_voices.download(entry, open_=lambda address: io.BytesIO(file[address]))
    assert not (piper / (entry["nome"] + ".onnx")).exists()


def test_kokoro_all_users_goes_through_the_task(env, monkeypatch, task):
    files = {model_urls.KOKORO_MODEL: b"kokoro" * 50, model_urls.KOKORO_VOICES: b"voci" * 20}
    (env.root / "modelli.sha256").write_text(
        "".join(f"{hashlib.sha256(d).hexdigest()}  kokoro/{n}\n" for n, d in files.items()), encoding="utf-8")
    fetched = []

    def fetch(url, path):
        fetched.append(url)
        Path(path).write_bytes(files[Path(path).name])
    download_voices.install_kokoro(fetch)
    assert (env.root / "modelli" / "kokoro" / model_urls.KOKORO_VOICES).read_bytes() == files[model_urls.KOKORO_VOICES]
    assert len(fetched) == 2 and list((env.local / "Grillo" / "voci_da_installare").iterdir()) == []
    files[model_urls.KOKORO_MODEL] = b"altro"
    with pytest.raises(download_voices.VoiceError):
        download_voices.install_kokoro(fetch)


# --- Windows: the real handle checks ---------------------------------------------------------------------------------

@pytest.mark.skipif(sys.platform != "win32", reason="handles, owners and SIDs: Windows")
def test_real_owner_final_path_and_program_data(env, monkeypatch):
    import psutil
    import win32security

    monkeypatch.undo()
    f = env.tmp / "prova.bin"
    f.write_bytes(b"x")
    fd = apply_pending._open_handle(f)
    try:
        assert apply_pending._same_path(apply_pending._final_path(fd), str(f))
        owner = apply_pending._owner_sid(fd)
    finally:
        os.close(fd)
    me = win32security.ConvertSidToStringSid(win32security.LookupAccountName(None, psutil.Process().username())[0])
    assert owner in {me, apply_pending.ADMINISTRATORS_SID}  # elevated (as over SSH): the Administrators group
    assert system_task.user_sid() == me
    assert apply_pending._same_path(str(apply_pending.program_data()), os.environ["PROGRAMDATA"])
    assert apply_pending.account_name(me).casefold() == psutil.Process().username().casefold()
    inbox = apply_pending.profiles()[me]
    assert apply_pending._same_path(str(inbox), os.path.join(os.environ["USERPROFILE"], "AppData", "Local", "Grillo",
                                                             "arrivo"))
