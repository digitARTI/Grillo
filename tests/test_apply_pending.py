# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
r"""The system task \Grillo\Aggiorna (grillo/apply_pending.py, grillo/system_task.py).

Everything in the inbox is untrusted: these tests write there what a user (or an attacker) could write, and check
that only a signed, newer, binary-free update, a one-step rollback or a catalog voice gets through. schtasks is
never run: system_task gets a fake one.
"""

import hashlib
import json
import os
import sys
import threading
import zipfile
from pathlib import Path
from types import SimpleNamespace

import pytest

signing = pytest.importorskip("nacl.signing")

from grillo import aggiorna, apply_pending, download_voices, install_mode, installa_passi, model_urls, system_task  # noqa: E402,I001
from grillo import updater  # noqa: E402

OLD = "1.0"


@pytest.fixture
def env(tmp_path, monkeypatch):
    """An all-users install of version 1.0 (BASE 3), with its inbox and state under a fake %PROGRAMDATA%."""
    root = tmp_path / "Programmi" / "Grillo"
    _code(root / "grillo", OLD)
    (root / install_mode.MARKER).write_text("{}", encoding="utf-8")
    monkeypatch.setenv("PROGRAMDATA", str(tmp_path / "ProgramData"))
    monkeypatch.setattr(install_mode, "ROOT", root)  # system_task.request() finds the state folder from it
    state, inbox = install_mode.state_dir(root), install_mode.inbox_dir()
    state.mkdir(parents=True)
    inbox.mkdir(parents=True)
    key = signing.SigningKey.generate()
    return SimpleNamespace(root=root, state=state, inbox=inbox, key=key, keys=(key.verify_key.encode().hex(),),
                           tmp=tmp_path)


def _code(folder: Path, version: str, base: int = 3) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "__init__.py").write_text("", encoding="utf-8")
    (folder / "version.py").write_text(f'VERSION = "{version}"\nBASE = {base}\n', encoding="utf-8")


def _installed(env) -> str:
    return (env.root / "grillo" / "version.py").read_text(encoding="utf-8").split('"')[1]


def _release(env, version: str, base: int = 3, extra: dict | None = None, key=None) -> dict[str, Path]:
    """What the supervisor puts in the inbox for an update: the request, the zip, the manifest and its signature."""
    entries = {"grillo/__init__.py": b"", "grillo/version.py": f'VERSION = "{version}"\nBASE = {base}\n'.encode(),
               **(extra or {})}
    z = env.inbox / f"grillo-{version}.zip"
    with zipfile.ZipFile(z, "w") as f:
        for name, data in entries.items():
            f.writestr(name, data)
    data = z.read_bytes()
    manifest = json.dumps({"versione": version, "base": base, "sha256": hashlib.sha256(data).hexdigest(),
                           "dimensione": len(data), "note": "", "pacchetti_minimi": {}}).encode()
    (env.inbox / f"grillo-{version}.json").write_bytes(manifest)
    (env.inbox / f"grillo-{version}.json.sig").write_bytes((key or env.key).sign(manifest).signature)
    _ask(env, {"azione": "applica", "versione": version})
    return {"zip": z, "json": env.inbox / f"grillo-{version}.json"}


def _ask(env, request) -> None:
    (env.inbox / "richiesta.json").write_text(json.dumps(request), encoding="utf-8")


def _run(env, busy: bool = False) -> dict:
    return apply_pending.run(env.root, env.inbox, env.state, env.keys, lambda: busy)


def _assert_untouched(env, outcome: str) -> dict:
    result = json.loads((env.state / "esito.json").read_text(encoding="utf-8"))
    assert result["esito"] == outcome
    assert _installed(env) == OLD and not (env.root / "grillo.vecchia").exists()
    assert list(env.inbox.iterdir()) == [] and list((env.state / "lavoro").iterdir()) == []
    return result


# --- applica ------------------------------------------------------------------------------------------------------

def test_apply_ok(env):
    _release(env, "1.1")
    result = _run(env)
    assert result["esito"] == "applicato" and result["versione"] == "1.1"
    assert json.loads((env.state / "esito.json").read_text(encoding="utf-8")) == result
    assert _installed(env) == "1.1"
    assert (env.root / "grillo.vecchia" / "version.py").read_text(encoding="utf-8").startswith(f'VERSION = "{OLD}"')
    assert list((env.root / "grillo" / "__pycache__").glob("version.*.pyc"))  # Python cannot write them later
    assert list(env.inbox.iterdir()) == [] and list((env.state / "lavoro").iterdir()) == []
    assert not (env.state / "in_prova.json").exists()  # nobody would count the starts: no trial
    assert json.loads((env.state / "stato.json").read_text(encoding="utf-8"))["ultima"] == "1.1"


def test_apply_rejects_bad_signature(env):
    _release(env, "1.1", key=signing.SigningKey.generate())
    assert _run(env)["esito"] == "rifiutato"
    _assert_untouched(env, "rifiutato")


def test_apply_rejects_changed_zip(env):
    files = _release(env, "1.1")
    with zipfile.ZipFile(files["zip"], "a") as f:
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
    """A link in the inbox would make SYSTEM read (or write) a file chosen by the user: the whole request goes."""
    files = _release(env, "1.1")
    elsewhere = env.tmp / "altrove.zip"
    os.replace(files["zip"], elsewhere)
    _link(kind, elsewhere, files["zip"])
    result = _run(env)
    assert result["esito"] == "rifiutato"
    _assert_untouched(env, "rifiutato")
    assert elsewhere.read_bytes()  # the target is still there: the clean-up did not follow the link


@pytest.mark.parametrize("kind", ["directory", "junction"])
def test_apply_rejects_folders_in_inbox(env, kind):
    _release(env, "1.1")
    outside = env.tmp / "fuori"
    outside.mkdir()
    (outside / "tienimi.txt").write_text("x", encoding="utf-8")
    if kind == "directory":
        (env.inbox / "cartella").mkdir()
    else:
        _link(kind, outside, env.inbox / "cartella")
    assert _run(env)["esito"] == "rifiutato"
    _assert_untouched(env, "rifiutato")
    assert (outside / "tienimi.txt").exists()


def test_full_folder_in_inbox_is_not_walked(env):
    """SYSTEM never walks into a folder of the inbox (it could become a junction meanwhile): it stays, the rest goes."""
    _release(env, "1.1")
    (env.inbox / "cartella").mkdir()
    (env.inbox / "cartella" / "x.txt").write_text("x", encoding="utf-8")
    assert _run(env)["esito"] == "rifiutato" and _installed(env) == OLD
    assert [p.name for p in env.inbox.iterdir()] == ["cartella"] and (env.inbox / "cartella" / "x.txt").exists()


def test_inbox_that_is_a_link_is_refused(env):
    _release(env, "1.1")
    real = env.tmp / "vera"
    os.replace(env.inbox, real)
    _link("junction", real, env.inbox)
    result = apply_pending.run(env.root, env.inbox, env.state, env.keys, lambda: False)
    assert result["esito"] == "rifiutato" and _installed(env) == OLD
    assert len(list(real.iterdir())) == 4  # nothing deleted through the link


def test_work_folder_is_emptied_without_following_links(env):
    outside = env.tmp / "fuori"
    outside.mkdir()
    (outside / "tienimi.txt").write_text("x", encoding="utf-8")
    work = env.state / "lavoro"
    work.mkdir()
    (work / "vecchio.zip").write_bytes(b"x")
    _link("junction", outside, work / "dentro")
    _release(env, "1.1")
    assert _run(env)["esito"] == "applicato"
    assert (outside / "tienimi.txt").exists() and list(work.iterdir()) == []


def test_work_folder_that_is_a_link_is_replaced(env):
    outside = env.tmp / "fuori"
    outside.mkdir()
    (outside / "tienimi.txt").write_text("x", encoding="utf-8")
    _link("junction", outside, env.state / "lavoro")
    _release(env, "1.1")
    assert _run(env)["esito"] == "applicato"
    assert (outside / "tienimi.txt").exists() and len(list(outside.iterdir())) == 1
    assert not apply_pending._is_link(env.state / "lavoro")


def test_inbox_too_big_or_too_many_files(env, monkeypatch):
    _release(env, "1.1")
    with monkeypatch.context() as m:
        m.setattr(apply_pending, "MAX_INBOX_BYTES", 100)
        assert _run(env)["esito"] == "rifiutato"
    _assert_untouched(env, "rifiutato")
    _release(env, "1.1")
    for i in range(apply_pending.MAX_INBOX_FILES):
        (env.inbox / f"riempi{i}").write_bytes(b"")
    assert _run(env)["esito"] == "rifiutato"
    _assert_untouched(env, "rifiutato")


def test_extra_file_in_inbox_is_refused(env):
    _release(env, "1.1")
    (env.inbox / "grillo-1.1.sha256").write_text("x", encoding="utf-8")
    assert _run(env)["esito"] == "rifiutato"
    _assert_untouched(env, "rifiutato")


@pytest.mark.parametrize("request_", [
    {"azione": "applica"},
    {"azione": "applica", "versione": 1.1},
    {"azione": "applica", "versione": "../1.1"},
    {"azione": "applica", "versione": "1.1", "altro": 1},
    {"azione": "torna_indietro", "versione": "1.0"},
    {"azione": "voce", "nome": "..\\it_IT-paola-medium"},
    {"azione": "voce", "nome": "it_IT-paola-medium", "sha256": "0" * 64},
    {"azione": "formatta"},
    ["applica"],
    "applica",
])
def test_request_is_validated_strictly(env, request_):
    _ask(env, request_)
    assert _run(env)["esito"] == "rifiutato"
    _assert_untouched(env, "rifiutato")


def test_request_too_big_or_not_json(env):
    (env.inbox / "richiesta.json").write_text('{"azione": "torna_indietro"' + " " * 10000 + "}", encoding="utf-8")
    assert _run(env)["esito"] == "rifiutato"
    (env.inbox / "richiesta.json").write_bytes(b"\xff{")
    assert _run(env)["esito"] == "rifiutato"
    assert _run(env)["esito"] == "rifiutato"  # no request at all


def test_apply_waits_when_running_elsewhere(env):
    _release(env, "1.1")
    assert _run(env, busy=True) == {**_assert_untouched(env, "occupato"), "esito": "occupato"}


# --- torna_indietro ---------------------------------------------------------------------------------------------

def test_rollback_one_step_only(env):
    _release(env, "1.1")
    assert _run(env)["esito"] == "applicato"
    _release(env, "1.2")
    assert _run(env)["esito"] == "applicato"
    _ask(env, {"azione": "torna_indietro"})
    assert _run(env, busy=True)["esito"] == "occupato" and _installed(env) == "1.2"
    _ask(env, {"azione": "torna_indietro"})
    result = _run(env)
    assert result["esito"] == "tornato_indietro" and _installed(env) == "1.1"
    assert "1.2" in aggiorna.discarded(env.root)
    _ask(env, {"azione": "torna_indietro"})
    assert _run(env)["esito"] == "niente" and _installed(env) == "1.1"  # never to 1.0
    _release(env, "1.2")
    assert _run(env)["esito"] == "rifiutato" and _installed(env) == "1.1"  # the discarded one does not come back


def test_rollback_without_old_version(env):
    _ask(env, {"azione": "torna_indietro"})
    assert _run(env)["esito"] == "niente"
    _assert_untouched(env, "niente")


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


def _voice_request(env, name, files: dict[str, bytes]) -> None:
    for file_name, data in files.items():
        (env.inbox / file_name).write_bytes(data)
    _ask(env, {"azione": "voce", "nome": name})


def test_voice_hash_from_catalog_not_inbox(env, voice):
    entry, onnx, json_ = voice
    piper = env.root / "modelli" / "piper"
    # Files the user made up, with their own "hash" next to them: refused, the catalog decides.
    _voice_request(env, entry["nome"], {entry["nome"] + ".onnx": b"altro" * 140, entry["nome"] + ".onnx.json": json_})
    assert _run(env)["esito"] == "rifiutato" and not piper.exists()
    _voice_request(env, entry["nome"], {entry["nome"] + ".onnx": onnx, entry["nome"] + ".onnx.json": json_,
                                        entry["nome"] + ".sha256": b"x"})
    assert _run(env)["esito"] == "rifiutato" and not piper.exists()
    _voice_request(env, entry["nome"], {entry["nome"] + ".onnx": onnx, entry["nome"] + ".onnx.json": json_})
    assert _run(env) == {**json.loads((env.state / "esito.json").read_text(encoding="utf-8")), "esito": "voce_installata"}
    assert (piper / (entry["nome"] + ".onnx")).read_bytes() == onnx
    assert (piper / (entry["nome"] + ".onnx.json")).read_bytes() == json_
    assert sorted(p.name for p in piper.iterdir()) == [entry["nome"] + ".onnx", entry["nome"] + ".onnx.json"]
    assert list(env.inbox.iterdir()) == []


def test_voice_not_in_catalog_is_refused(env):
    _voice_request(env, "it_IT-inventata-medium", {"it_IT-inventata-medium.onnx": b"x",
                                                   "it_IT-inventata-medium.onnx.json": b"{}"})
    assert _run(env)["esito"] == "rifiutato"
    assert not (env.root / "modelli").exists()


def test_kokoro_hash_from_installed_list(env):
    model, voices = b"kokoro" * 50, b"voci" * 20
    files = {model_urls.KOKORO_MODEL: model, model_urls.KOKORO_VOICES: voices}
    _voice_request(env, "kokoro", files)
    assert _run(env)["esito"] == "rifiutato"  # no modelli.sha256 in the install: nothing to check against
    (env.root / "modelli.sha256").write_text(
        "".join(f"{hashlib.sha256(d).hexdigest()}  kokoro/{n}\n" for n, d in files.items()), encoding="utf-8")
    _voice_request(env, "kokoro", {**files, model_urls.KOKORO_VOICES: b"cambiata"})
    assert _run(env)["esito"] == "rifiutato" and not (env.root / "modelli" / "kokoro").exists()
    _voice_request(env, "kokoro", files)
    assert _run(env)["esito"] == "voce_installata"
    assert (env.root / "modelli" / "kokoro" / model_urls.KOKORO_MODEL).read_bytes() == model


# --- the real "running elsewhere" ---------------------------------------------------------------------------------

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


# --- system_task.request --------------------------------------------------------------------------------------------

def test_request_runs_the_task_and_returns_the_outcome(env, monkeypatch, tmp_path):
    downloads = tmp_path / "scarico"
    downloads.mkdir()
    files = _release(env, "1.1")
    names = [p.name for p in env.inbox.iterdir() if p.name != "richiesta.json"]
    for name in names:
        os.replace(env.inbox / name, downloads / name)
    (env.inbox / "richiesta.json").unlink()
    started = []

    def fake_schtasks(command, **kwargs):
        started.append(command)
        threading.Timer(0.2, lambda: apply_pending.run(env.root, env.inbox, env.state, env.keys, lambda: False)).start()
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    monkeypatch.setattr(system_task.subprocess, "run", fake_schtasks)
    result = system_task.request({"azione": "applica", "versione": "1.1"}, [downloads / n for n in names], timeout=10)
    assert started == [["schtasks", "/run", "/tn", r"\Grillo\Aggiorna"]]
    assert result["esito"] == "applicato" and _installed(env) == "1.1" and result["id"]
    assert files


def test_request_timeout_is_an_outcome(env, monkeypatch):
    monkeypatch.setattr(system_task.subprocess, "run", lambda *a, **k: SimpleNamespace(returncode=0, stdout="", stderr=""))
    (env.state / "esito.json").write_text(json.dumps({"esito": "applicato", "id": "vecchio"}), encoding="utf-8")
    assert system_task.request({"azione": "torna_indietro"}, [], timeout=0.5) == {"esito": "tempo_scaduto"}


def test_request_when_the_task_does_not_start(env, monkeypatch):
    monkeypatch.setattr(system_task.subprocess, "run", lambda *a, **k: SimpleNamespace(returncode=1, stdout="", stderr="x"))
    assert system_task.request({"azione": "torna_indietro"}, [], timeout=5)["esito"] == "errore"
    monkeypatch.setattr(system_task.subprocess, "run", lambda *a, **k: (_ for _ in ()).throw(FileNotFoundError()))
    assert system_task.request({"azione": "torna_indietro"}, [], timeout=5)["esito"] == "errore"


def test_main_refuses_another_folder(env, tmp_path, monkeypatch):
    monkeypatch.setenv("GRILLO_LANGUAGE", "it")  # main() sets English for itself: restored after the test
    assert apply_pending.main(tmp_path) == 2  # not the folder of the code that runs


def test_installa_passi_option():
    args = installa_passi.parse_arguments(["--apply-pending", "--folder", "C:\\Programmi\\Grillo"])
    assert args.apply_pending and args.folder == Path("C:\\Programmi\\Grillo") and not args.stop


# --- the user's side: updater.py and download_voices.py in the all-users install ---------------------------------

@pytest.fixture
def task(env, monkeypatch):
    """schtasks replaced by the task itself, run at once (as SYSTEM would)."""
    monkeypatch.setenv("LOCALAPPDATA", str(env.tmp / "Local"))
    state = {"busy": False, "started": 0}

    def fake_schtasks(command, **kwargs):
        assert command == ["schtasks", "/run", "/tn", system_task.TASK]
        state["started"] += 1
        apply_pending.run(env.root, env.inbox, env.state, env.keys, lambda: state["busy"])
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    monkeypatch.setattr(system_task.subprocess, "run", fake_schtasks)
    monkeypatch.setattr(updater, "RESTART_WAIT", 0)
    monkeypatch.delenv("GRILLO_OUTCOME", raising=False)
    return state


def _updater(env, monkeypatch, version="1.1"):
    """An Updater on the all-users install, with a release of version that it "downloads"."""
    files = _release(env, version)
    data = {p.name: p.read_bytes() for p in env.inbox.iterdir()}
    for p in list(env.inbox.iterdir()):
        p.unlink()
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
    u = updater.Updater(said.append, lambda: False, lambda: relaunched.append(os.environ.get("GRILLO_OUTCOME")),
                        threading.Event(), lambda: True, env.root, version=OLD, base=3, mode=lambda: "ask")
    assert files
    return u, said, relaunched


def test_updater_all_users_applies_with_the_task(env, monkeypatch, task):
    u, said, relaunched = _updater(env, monkeypatch)
    u.request()
    assert task["started"] == 1 and _installed(env) == "1.1"
    outcome = json.loads((env.state / "esito.json").read_text(encoding="utf-8"))
    assert relaunched == [outcome["id"]]  # avvio.py says the outcome with this id
    assert not (env.tmp / "Local" / "Grillo" / "aggiornamenti" / "scarico").exists()
    assert not (env.root / "aggiornamenti").exists()  # nothing written in the install folder by the user
    assert said[-1] == "Mi riavvio per aggiornarmi, torno tra pochi secondi."


def test_updater_all_users_busy_elsewhere_keeps_the_download(env, monkeypatch, task):
    task["busy"] = True
    u, said, relaunched = _updater(env, monkeypatch)
    u.request()
    assert _installed(env) == OLD and relaunched == []
    assert said[-1] == system_task.text({"esito": "occupato"})
    assert (env.tmp / "Local" / "Grillo" / "aggiornamenti" / "scarico" / "pronto.json").exists()
    task["busy"] = False
    u.request()  # already downloaded: only the task and the restart remain
    assert _installed(env) == "1.1" and len(relaunched) == 1


def test_updater_all_users_back_with_the_task(env, monkeypatch, task):
    u, said, relaunched = _updater(env, monkeypatch)
    u.request()
    u.back()
    assert _installed(env) == OLD and len(relaunched) == 2
    assert said[-1] == "Torno alla versione precedente. Mi riavvio, torno tra pochi secondi."
    u.back()
    assert said[-1] == "Non c'è una versione precedente a cui tornare." and len(relaunched) == 2


def test_voice_download_all_users_goes_through_the_task(env, monkeypatch, task, voice):
    entry, onnx, json_ = voice
    piper = env.root / "modelli" / "piper"
    monkeypatch.setattr(download_voices, "folder", lambda: piper)
    file = {download_voices.url(entry, "onnx"): onnx, download_voices.url(entry, "json"): json_}

    def open_(address):
        import io
        return io.BytesIO(file[address])

    download_voices.download(entry, open_=open_)
    assert (piper / (entry["nome"] + ".onnx")).read_bytes() == onnx and task["started"] == 1
    assert list((env.tmp / "Local" / "Grillo" / "voci_da_installare").iterdir()) == []
    (piper / (entry["nome"] + ".onnx")).unlink()
    monkeypatch.setitem(entry, "sha256", {**entry["sha256"], "json": "0" * 64})  # the installed catalog disagrees
    monkeypatch.setitem(file, download_voices.url(entry, "json"), json_)

    def open_wrong(address):
        import io
        return io.BytesIO(file[address])
    with pytest.raises(download_voices.VoiceError):
        download_voices.download(entry, open_=open_wrong)
    assert not (piper / (entry["nome"] + ".onnx")).exists()


@pytest.mark.skipif(sys.platform != "win32", reason="owners of files: Windows")
def test_requester_is_the_owner_of_the_request(env):
    import psutil
    import win32security

    _ask(env, {"azione": "torna_indietro"})
    # An elevated administrator (as over SSH) creates files owned by the Administrators group, a user by himself.
    name, domain, _kind = win32security.LookupAccountSid(None, win32security.CreateWellKnownSid(
        win32security.WinBuiltinAdministratorsSid, None))
    assert apply_pending.requester(env.inbox).casefold() in {psutil.Process().username().casefold(),
                                                             f"{domain}\\{name}".casefold()}
    assert apply_pending.grillo_running_elsewhere(env.root, apply_pending.requester(env.inbox)) is False


def test_locked_folder_is_not_a_refusal(env, monkeypatch, task):
    """A folder held for a moment (antivirus): the download is kept, the user can ask again."""
    def locked(root):
        raise aggiorna.ErroreAggiornamento("locked")
    u, said, relaunched = _updater(env, monkeypatch)
    with monkeypatch.context() as m:
        m.setattr(aggiorna, "applica", locked)
        u.request()
    assert json.loads((env.state / "esito.json").read_text(encoding="utf-8"))["esito"] == "non_applicato"
    assert said[-1] == "locked" and relaunched == [] and _installed(env) == OLD
    u.request()
    assert _installed(env) == "1.1" and len(relaunched) == 1
