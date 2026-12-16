# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
r"""The system task \Grillo\Aggiorna (grillo/apply_pending.py, grillo/system_task.py) and the administrator's rollback.

Everything in an inbox is untrusted: these tests write there what a user (or an attacker) could write, and check
that only a signed, newer, binary-free update or a catalog voice gets through, read by handle from the inbox in the
requester's own profile, and that SYSTEM never deletes anything there. schtasks is never run: system_task gets a fake
one; the sessions and their tokens are fakes too (WTSQueryUserToken works for SYSTEM only), and impersonating gives
the folder of the user and marks the thread as his. The owner of the files is a hook (the tests run elevated over SSH
on Windows, where files belong to Administrators); the final path is the real one.
"""

import contextlib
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
    known = install_mode.known_folder   # this process's own known folder is the fake profile (inbox_dir reads it)
    monkeypatch.setattr(install_mode, "known_folder",
                        lambda guid, token=None: local if token is None and guid == install_mode.FOLDERID_LOCAL_APP_DATA
                        else known(guid, token))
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
    as_user = threading.local()  # the SID this thread runs as, None when it is SYSTEM again

    @contextlib.contextmanager
    def impersonating(user):
        as_user.sid = user.sid
        try:
            yield inboxes[user.sid].parent.parent
        finally:
            as_user.sid = None
    monkeypatch.setattr(apply_pending, "impersonating", impersonating)
    key = signing.SigningKey.generate()
    return SimpleNamespace(root=root, state=state, inbox=inboxes[SID], inboxes=inboxes, local=local, key=key,
                           keys=(key.verify_key.encode().hex(),), tmp=tmp_path, owners=owners, as_user=as_user,
                           impersonating=impersonating)


def _users(env) -> list:
    return [apply_pending.User(sid) for sid in env.inboxes]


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
    return apply_pending.run(env.root, _users(env), env.state, env.keys, lambda sid: busy).get(SID)


def _outcomes(env, sid: str = SID) -> list[Path]:
    folder = env.state / "esiti"
    return sorted(folder.glob(f"{sid}.*.json")) if folder.is_dir() else []


def _outcome(env, sid: str = SID) -> dict:
    """The outcome for sid: there is only one file, <SID>.<id>.json (the older ones are deleted)."""
    found = _outcomes(env, sid)
    assert len(found) == 1, found
    data = json.loads(found[0].read_text(encoding="utf-8"))
    assert found[0].name == f"{sid}.{data['id']}.json"
    return data


def _inbox(env) -> dict:
    return {str(p.relative_to(env.inbox)): p.is_dir() or p.read_bytes() for p in sorted(env.inbox.rglob("*"))}


def _assert_untouched(env, outcome: str, result: dict | None = None) -> dict:
    result = result or _outcome(env)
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
    assert _run(env) is None and not _outcomes(env)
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
    served = apply_pending.run(env.root, _users(env), env.state, env.keys, lambda sid: False)
    assert list(served) == [OTHER, SID]
    assert served[OTHER]["esito"] == "rifiutato" and served[SID]["esito"] == "applicato"


def test_at_most_some_requests_per_run(env, monkeypatch, caplog):
    monkeypatch.setattr(apply_pending, "MAX_REQUESTS_PER_RUN", 1)
    _ask(env, _new("voce", nome="it_IT-inventata-medium"), sid=OTHER)
    os.utime(env.inboxes[OTHER] / "richiesta.json", (1, 1))
    _release(env, "1.1")
    with caplog.at_level("INFO", logger="grillo.apply_pending"):
        assert list(apply_pending.run(env.root, _users(env), env.state, env.keys, lambda sid: False)) == [OTHER]
    assert "1 requests wait for the next run" in caplog.text
    assert list(apply_pending.run(env.root, _users(env), env.state, env.keys, lambda sid: False)) == [SID]


# --- read as the user, in its time, one user's trouble is not the others' ------------------------------------------

def test_files_are_opened_as_the_user_and_copied_as_system(env, monkeypatch):
    opened, copied = [], []
    real_open, real_copy = apply_pending._open_handle, apply_pending._copy

    def open_(path):
        opened.append((Path(path).name, getattr(env.as_user, "sid", None)))
        return real_open(path)

    def copy(fd, maximum, into, cancelled):
        copied.append((into.name, getattr(env.as_user, "sid", None)))
        return real_copy(fd, maximum, into, cancelled)
    monkeypatch.setattr(apply_pending, "_open_handle", open_)
    monkeypatch.setattr(apply_pending, "_copy", copy)
    _release(env, "1.1")
    assert _run(env)["esito"] == "applicato"
    assert ("grillo-1.1.zip", SID) in opened and ("richiesta.json", OTHER) in opened  # each as himself
    assert all(sid is not None for _name, sid in opened)
    assert sorted(copied) == sorted((n, None) for n in ("grillo-1.1.zip", "grillo-1.1.json", "grillo-1.1.json.sig"))


def test_a_session_that_does_not_answer_is_abandoned(env, monkeypatch, caplog):
    """An oplock on richiesta.json (or a share that does not answer) holds the opening: that session is given up
    when its time is over, the others are served."""
    monkeypatch.setattr(apply_pending, "READ_TIMEOUT", 0.3)
    held = threading.Event()

    @contextlib.contextmanager
    def impersonating(user):
        if user.sid == OTHER:
            held.wait(10)
        with env.impersonating(user) as local:
            yield local
    monkeypatch.setattr(apply_pending, "impersonating", impersonating)
    _ask(env, _new("voce", nome="it_IT-inventata-medium"), sid=OTHER)
    os.utime(env.inboxes[OTHER] / "richiesta.json", (1, 1))
    _release(env, "1.1")
    try:
        with caplog.at_level("WARNING", logger="grillo.apply_pending"):
            served = apply_pending.run(env.root, _users(env), env.state, env.keys, lambda sid: False)
        assert list(served) == [SID] and served[SID]["esito"] == "applicato"
        assert f"Request of {OTHER}: the files were not read" in caplog.text
    finally:
        held.set()


def test_files_that_do_not_come_in_time_give_tempo_scaduto(env, monkeypatch):
    monkeypatch.setattr(apply_pending, "READ_TIMEOUT", 0.3)
    held, real = threading.Event(), apply_pending._open_handle
    abandoned = len(apply_pending.abandoned)

    def open_(path):
        if Path(path).name.endswith(".zip"):
            held.wait(10)
        return real(path)
    monkeypatch.setattr(apply_pending, "_open_handle", open_)
    _ask(env, _new("voce", nome="it_IT-inventata-medium"), sid=OTHER)
    os.utime(env.inboxes[OTHER] / "richiesta.json", (1, 1))
    request = _release(env, "1.1")
    try:
        served = apply_pending.run(env.root, _users(env), env.state, env.keys, lambda sid: False)
        assert served[SID] == {**_outcome(env), "esito": "tempo_scaduto", "id": request["id"]}
        assert served[OTHER]["esito"] == "rifiutato"
        assert system_task.text(served[SID]) == system_task.text({"esito": "tempo_scaduto"})
    finally:
        held.set()
    thread = apply_pending.abandoned[abandoned]
    thread.join(5)
    assert not thread.is_alive()
    assert list((env.state / "lavoro").iterdir()) == []  # the abandoned thread wrote nothing once awake
    assert _installed(env) == OLD


def test_a_locked_request_does_not_stop_the_others(env, monkeypatch):
    """A lock (LockFileEx) on richiesta.json makes the read fail: that request is refused, the next ones served."""
    _ask(env, _new("voce", nome="it_IT-inventata-medium"), sid=OTHER)
    locked = env.inboxes[OTHER] / "richiesta.json"
    os.utime(locked, (1, 1))
    _release(env, "1.1")
    with contextlib.ExitStack() as stack:
        if sys.platform == "win32":
            import msvcrt

            f = stack.enter_context(open(locked, "rb"))
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, locked.stat().st_size)
            stack.callback(lambda: (f.seek(0), msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, locked.stat().st_size)))
        else:
            real = apply_pending._read

            def read(fd, size):
                if apply_pending._final_path(fd).endswith("richiesta.json") and "altro" in apply_pending._final_path(fd):
                    raise PermissionError(13, "The process cannot access the file because another process has "
                                              "locked a portion of the file")  # ERROR_LOCK_VIOLATION
                return real(fd, size)
            monkeypatch.setattr(apply_pending, "_read", read)
        served = apply_pending.run(env.root, _users(env), env.state, env.keys, lambda sid: False)
    assert list(served) == [SID] and served[SID]["esito"] == "applicato"
    assert not _outcomes(env, OTHER)


def test_an_error_with_one_request_does_not_stop_the_others(env, monkeypatch):
    real = apply_pending._answer

    def answer(root, user, *args):
        if user.sid == OTHER:
            raise RuntimeError("anything")
        return real(root, user, *args)
    monkeypatch.setattr(apply_pending, "_answer", answer)
    _ask(env, _new("voce", nome="it_IT-inventata-medium"), sid=OTHER)
    os.utime(env.inboxes[OTHER] / "richiesta.json", (1, 1))
    _release(env, "1.1")
    served = apply_pending.run(env.root, _users(env), env.state, env.keys, lambda sid: False)
    assert list(served) == [SID] and served[SID]["esito"] == "applicato"


def test_read_problems_refuse(tmp_path, monkeypatch):
    f = tmp_path / "x.bin"
    f.write_bytes(b"12345")
    monkeypatch.setattr(apply_pending, "_owner_sid", lambda fd: SID)
    fd, _st = apply_pending._open_checked(f, SID, 10)
    try:
        assert apply_pending._read_all(fd, 10) == b"12345"
        monkeypatch.setattr(apply_pending, "_read", lambda fd, size: (_ for _ in ()).throw(OSError(33, "locked")))
        with pytest.raises(apply_pending.Refused):
            apply_pending._read_all(fd, 10)
        with pytest.raises(apply_pending.Refused):
            apply_pending._copy(fd, 10, tmp_path / "copia", threading.Event())
    finally:
        os.close(fd)
    with pytest.raises(FileNotFoundError):
        apply_pending._open_checked(tmp_path / "manca", SID, 10)


class _FakeToken:
    def __init__(self, sid):
        self.sid, self.closed = sid, False

    def Close(self):
        self.closed = True


def test_sessions_are_the_active_ones(monkeypatch):
    """WTSEnumerateSessions and WTSQueryUserToken (SYSTEM only) replaced: the users of the active sessions, each
    once, with an impersonation token; SYSTEM, services and sessions without a user left out."""
    tokens = {1: _FakeToken(SID), 2: _FakeToken(OTHER), 3: _FakeToken(SID), 5: _FakeToken("S-1-5-18")}
    duplicated = []
    win32ts = SimpleNamespace(
        WTS_CURRENT_SERVER_HANDLE=0, WTSActive=0,
        WTSEnumerateSessions=lambda server: [{"SessionId": i, "State": state} for i, state in
                                             ((0, 4), (1, 0), (2, 0), (3, 0), (4, 0), (5, 0), (6, 1))],
        WTSQueryUserToken=lambda i: tokens[i] if i in tokens else (_ for _ in ()).throw(OSError("no user")))
    win32security = SimpleNamespace(
        TokenUser=1, SecurityImpersonation=2, TokenImpersonation=2, TOKEN_QUERY=8, TOKEN_IMPERSONATE=4,
        TOKEN_DUPLICATE=2, GetTokenInformation=lambda token, kind: (token.sid, 0),
        ConvertSidToStringSid=lambda sid: sid,
        DuplicateTokenEx=lambda token, level, access, kind: duplicated.append((token.sid, level, access, kind))
        or f"impersonation of {token.sid}")
    monkeypatch.setitem(sys.modules, "win32ts", win32ts)
    monkeypatch.setitem(sys.modules, "win32security", win32security)
    users = apply_pending.sessions()
    assert [(u.sid, u.token) for u in users] == [(SID, f"impersonation of {SID}"), (OTHER, f"impersonation of {OTHER}")]
    assert duplicated == [(SID, 2, 14, 2), (OTHER, 2, 14, 2)]
    assert all(t.closed for t in tokens.values())  # the primary tokens are not kept


def test_main_serves_the_sessions(env, monkeypatch):
    monkeypatch.setenv("GRILLO_LANGUAGE", "it")
    monkeypatch.setattr(apply_pending, "this_install", lambda root: True)
    monkeypatch.setattr(apply_pending, "program_data", lambda: env.tmp / "ProgramData")
    monkeypatch.setattr(apply_pending, "_path_owner_sid", lambda path: apply_pending.SYSTEM_SID)
    users = [apply_pending.User(sid, _FakeToken(sid)) for sid in env.inboxes]
    monkeypatch.setattr(apply_pending, "sessions", lambda: users)
    monkeypatch.setattr(apply_pending, "grillo_running_elsewhere", lambda root, asking: False)
    monkeypatch.setattr(aggiorna, "KEYS", env.keys)
    ended = []
    monkeypatch.setattr(apply_pending, "_exit", ended.append)  # the real one is os._exit
    _release(env, "1.1")
    apply_pending.main(env.root)
    assert ended == [0] and _installed(env) == "1.1" and _outcome(env)["esito"] == "applicato"
    assert all(u.token.closed for u in users)  # the duplicated tokens are closed


def test_the_copy_has_more_time_than_the_opening(env, monkeypatch):
    """Opening: READ_TIMEOUT. Copying: READ_TIMEOUT plus COPY_SECONDS_PER_10MB for every 10 MB (Kokoro is 340 MB)."""
    given, real = [], apply_pending._timed
    monkeypatch.setattr(apply_pending, "_timed", lambda work, sid, seconds=None:
                        given.append(seconds) or real(work, sid, seconds))
    files = _release_files(env, "1.1")
    _release(env, "1.1")
    assert _run(env)["esito"] == "applicato"
    size = sum(len(d) for d in files.values())
    assert given[-2] is None  # the opening (and before it every richiesta.json): READ_TIMEOUT
    assert given[-1] == pytest.approx(apply_pending.READ_TIMEOUT + size / (10 << 20))
    kokoro = 340 << 20
    assert apply_pending.READ_TIMEOUT + apply_pending.COPY_SECONDS_PER_10MB * kokoro / (10 << 20) == 64.0


# --- the task's own folders: protected DACL; what a user made there stops the task, untouched ---------------------

OUTCOME_ID = "0b6f2c4e-8d1a-4b3c-9e7f-1a2b3c4d5e6f"


def _tree(env) -> Path:
    grillo = env.tmp / "ProgramData" / "Grillo"
    (env.state / "esiti").mkdir()
    (env.state / "esiti" / f"{SID}.{OUTCOME_ID}.json").write_text("{}", encoding="utf-8")
    (env.state / "lavoro").mkdir()
    (env.state / "stato.json").write_text("{}", encoding="utf-8")
    return grillo


def _contents(folder: Path) -> dict:
    return {str(p.relative_to(folder)): p.is_dir() or p.read_bytes() for p in sorted(folder.rglob("*"))}


def test_secure_protects_from_the_top(env, monkeypatch):
    grillo = _tree(env)
    monkeypatch.setattr(apply_pending, "_path_owner_sid", lambda path: apply_pending.SYSTEM_SID)
    dacls = []
    monkeypatch.setattr(apply_pending, "set_dacl", lambda path, aces, directory:
                        dacls.append((str(Path(path).relative_to(grillo)), aces, directory)))
    assert apply_pending.secure(grillo, env.state) == []
    S, A, U = apply_pending.SYSTEM_SID, apply_pending.ADMINISTRATORS_SID, apply_pending.USERS_SID
    full = [(S, apply_pending.FULL, 3), (A, apply_pending.FULL, 3)]
    by_path = {path: (aces, directory) for path, aces, directory in dacls}
    assert by_path["."] == (full + [(U, apply_pending.READ_EXECUTE, 3)], True)  # Users only on Grillo itself
    for folder in ("stato", os.path.join("stato", "esiti"), os.path.join("stato", "lavoro")):
        assert by_path[folder] == (full, True), folder
    assert by_path[os.path.join("stato", "esiti", f"{SID}.{OUTCOME_ID}.json")] == \
        ([(S, apply_pending.FULL, 0), (A, apply_pending.FULL, 0), (SID, apply_pending.READ, 0)], False)
    order = [path for path, _aces, _d in dacls]
    assert order.index(".") < order.index("stato") < order.index(os.path.join("stato", "esiti"))


@pytest.mark.parametrize("kind", ["owner", "hardlink", "junction"])
def test_an_entry_a_user_made_stops_the_task_and_stays(env, monkeypatch, kind, caplog):
    """Something a user made in the task's folders is never removed (by path he could choose what SYSTEM deletes):
    the task stops with 3, the log names it, its content stays as it is."""
    grillo = _tree(env)
    target = env.tmp / "di_sistema.txt"
    target.write_text("importante", encoding="utf-8")
    if kind == "owner":
        (env.state / "dell_utente").mkdir()
        (env.state / "dell_utente" / "x.txt").write_text("x", encoding="utf-8")
        strange = env.state / "dell_utente"
    elif kind == "hardlink":
        strange = env.state / "attivita.log"  # a system file under a name of the task
        _link("hardlink", target, strange)
    else:
        strange = env.state / "lavoro" / "nuova"
        _link("junction", env.tmp / "Users", strange)
    monkeypatch.setattr(apply_pending, "_path_owner_sid",
                        lambda path: SID if Path(path).name == "dell_utente" else apply_pending.SYSTEM_SID)
    monkeypatch.setattr(apply_pending, "set_dacl", lambda *a, **k: None)
    monkeypatch.setattr(apply_pending, "this_install", lambda root: True)
    monkeypatch.setattr(apply_pending, "program_data", lambda: env.tmp / "ProgramData")
    monkeypatch.setattr(apply_pending, "sessions", lambda: pytest.fail("nothing is served"))
    monkeypatch.setenv("GRILLO_LANGUAGE", "it")
    _release(env, "1.1")
    before = _contents(grillo)
    assert apply_pending.secure(grillo, env.state) == [strange]
    with caplog.at_level("ERROR", logger="grillo.apply_pending"):
        assert apply_pending.main(env.root) == 3
    if kind == "hardlink":  # the log itself is the strange entry: not even opened
        assert caplog.text == ""
    else:
        assert f"{strange} was not made by the Grillo task" in caplog.text
    assert _contents(grillo) == before
    assert target.read_text(encoding="utf-8") == "importante" and _installed(env) == OLD
    with monkeypatch.context() as m:
        m.setattr(apply_pending, "is_elevated", lambda: True)
        assert apply_pending.rollback_as_admin(env.root) == 5  # the administrator's command: the same
    assert _contents(grillo) == before


def test_secure_refuses_folders_that_are_not_ours(env, monkeypatch):
    grillo = _tree(env)
    monkeypatch.setattr(apply_pending, "_path_owner_sid",
                        lambda path: SID if Path(path).name == "stato" else apply_pending.SYSTEM_SID)
    monkeypatch.setattr(apply_pending, "set_dacl", lambda *a: pytest.fail("nothing is changed"))
    assert apply_pending.secure(grillo, env.state) is None


def test_outcomes_are_new_files_for_their_user_only(env, monkeypatch):
    dacls = []
    monkeypatch.setattr(apply_pending, "set_dacl", lambda path, aces, directory: dacls.append((Path(path).name, aces)))
    first = _release(env, "1.1")
    _run(env)
    assert dacls == [(f"{SID}.{first['id']}.json", apply_pending._outcome_aces(SID))]
    other = _ask(env, _new("voce", nome="it_IT-inventata-medium"), sid=OTHER)
    _run(env)
    second = _release(env, "1.2")
    deleted = []
    real = apply_pending.delete_own
    monkeypatch.setattr(apply_pending, "delete_own", lambda path: deleted.append(path.name) or real(path))
    _run(env)
    assert deleted == [f"{SID}.{first['id']}.json"]  # the older outcome of that user only, by handle
    assert [p.name for p in _outcomes(env)] == [f"{SID}.{second['id']}.json"]
    assert [p.name for p in _outcomes(env, OTHER)] == [f"{OTHER}.{other['id']}.json"]


@pytest.mark.skipif(sys.platform != "win32", reason="handles: Windows")
def test_delete_own_does_not_follow_a_link(env):
    import _winapi

    inside = env.tmp / "dentro"
    inside.mkdir()
    (inside / "x.txt").write_text("x", encoding="utf-8")
    link = env.tmp / "giunzione"
    _winapi.CreateJunction(str(inside), str(link))
    apply_pending.delete_own(link)
    assert not os.path.lexists(link) and (inside / "x.txt").read_text(encoding="utf-8") == "x"
    f = env.tmp / "esito.json"
    f.write_text("{}", encoding="utf-8")
    apply_pending.delete_own(f)
    apply_pending.delete_own(f)  # not there any more: ignored
    assert not f.exists()


@pytest.mark.skipif(sys.platform != "win32", reason="DACLs and owners: Windows")
def test_real_dacl_and_a_folder_of_someone_else_left_alone(env, monkeypatch):
    import psutil
    import win32security

    monkeypatch.undo()
    grillo = _tree(env)
    S, A, U = apply_pending.SYSTEM_SID, apply_pending.ADMINISTRATORS_SID, apply_pending.USERS_SID

    def aces(path):
        sd = win32security.GetNamedSecurityInfo(str(path), win32security.SE_FILE_OBJECT,
                                                win32security.DACL_SECURITY_INFORMATION)
        dacl = sd.GetSecurityDescriptorDacl()
        found = []
        for i in range(dacl.GetAceCount()):
            (_kind, flags), mask, sid = dacl.GetAce(i)
            found.append((win32security.ConvertSidToStringSid(sid), mask, flags))
        return sd.GetSecurityDescriptorControl()[0] & win32security.SE_DACL_PROTECTED, sorted(found)
    assert apply_pending.secure(grillo, env.state) == []
    full = [(S, apply_pending.FULL, 3), (A, apply_pending.FULL, 3)]
    assert aces(grillo) == (win32security.SE_DACL_PROTECTED, sorted(full + [(U, apply_pending.READ_EXECUTE, 3)]))
    for folder in (env.state, env.state / "lavoro", env.state / "esiti"):
        assert aces(folder) == (win32security.SE_DACL_PROTECTED, sorted(full))
    assert aces(env.state / "esiti" / f"{SID}.{OUTCOME_ID}.json") == (win32security.SE_DACL_PROTECTED, sorted(
        [(S, apply_pending.FULL, 0), (A, apply_pending.FULL, 0), (SID, apply_pending.READ, 0)]))
    # A folder of a user (its owner: the user of this session, not the Administrators): it stops everything, intact.
    (env.state / "dell_utente").mkdir()
    (env.state / "dell_utente" / "x.txt").write_text("x", encoding="utf-8")
    me = win32security.LookupAccountName(None, psutil.Process().username())[0]
    win32security.SetNamedSecurityInfo(str(env.state / "dell_utente"), win32security.SE_FILE_OBJECT,
                                       win32security.OWNER_SECURITY_INFORMATION, me, None, None, None)
    assert apply_pending.secure(grillo, env.state) == [env.state / "dell_utente"]
    assert (env.state / "dell_utente" / "x.txt").read_text(encoding="utf-8") == "x"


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
    result = _run(env)
    assert result["esito"] == "rifiutato"
    _assert_untouched(env, "rifiutato", result)
    good_id = isinstance(request_, dict) and apply_pending.ID_RE.fullmatch(str(request_.get("id")))
    assert len(_outcomes(env)) == (1 if good_id else 0)  # without a good id nobody waits: no file


def test_request_too_big_or_not_json(env):
    (env.inbox / "richiesta.json").write_text('{"azione": "applica"' + " " * 10000 + "}", encoding="utf-8")
    assert _run(env) is None  # over the limit: not even read
    (env.inbox / "richiesta.json").write_bytes(b"\xff{")
    assert _run(env)["esito"] == "rifiutato"


# --- impostazioni_protette ------------------------------------------------------------------------------------------

def test_secure_copy_written_for_its_user_only(env):
    from grillo import secure_settings

    request = _ask(env, _new("impostazioni_protette"),
                   {"protetto.json": json.dumps({"reader.volume": 10, "reader.voice_sapi5": "C:\\x.dll",
                                                 "dictionary": "x"}).encode()})
    before = _inbox(env)
    result = _run(env)
    assert result["esito"] == "impostazioni_copiate" and result["id"] == request["id"]
    copy = json.loads((env.state / "protetto" / f"{SID}.json").read_text(encoding="utf-8"))
    assert set(copy) == set(secure_settings.KEYS)
    assert copy["reader.volume"] == 40 and copy["reader.voice_sapi5"] == ""
    assert copy["general.language"] == "en"
    assert not (env.state / "protetto" / f"{OTHER}.json").exists()
    assert [p.name for p in (env.state / "protetto").iterdir()] == [f"{SID}.json"]   # no part file left
    assert list((env.state / "lavoro").iterdir()) == []
    assert _inbox(env) == before


@pytest.mark.skipif(sys.platform != "win32", reason="DACLs: Windows")
def test_secure_copy_file_is_readable_by_system_and_administrators_only(env):
    import win32security

    work = env.state / "lavoro"
    work.mkdir()
    (work / "protetto.json").write_bytes(b"{}")
    apply_pending._secure_copy(env.root, work, SID)
    sd = win32security.GetNamedSecurityInfo(str(env.state / "protetto" / f"{SID}.json"), win32security.SE_FILE_OBJECT,
                                            win32security.DACL_SECURITY_INFORMATION)
    dacl = sd.GetSecurityDescriptorDacl()
    found = sorted(win32security.ConvertSidToStringSid(dacl.GetAce(i)[2]) for i in range(dacl.GetAceCount()))
    assert sd.GetSecurityDescriptorControl()[0] & win32security.SE_DACL_PROTECTED
    assert found == sorted([apply_pending.SYSTEM_SID, apply_pending.ADMINISTRATORS_SID])   # no Users, no user SID


def test_secure_copy_replaces_the_old_one_and_ignores_running_elsewhere(env):
    _ask(env, _new("impostazioni_protette"), {"protetto.json": json.dumps({"reader.volume": 60}).encode()})
    assert _run(env, busy=True)["esito"] == "impostazioni_copiate"
    _ask(env, _new("impostazioni_protette"), {"protetto.json": json.dumps({"reader.volume": 70}).encode()})
    assert _run(env, busy=True)["esito"] == "impostazioni_copiate"
    copy = json.loads((env.state / "protetto" / f"{SID}.json").read_text(encoding="utf-8"))
    assert copy["reader.volume"] == 70


def test_secure_copy_checks_piper_against_the_catalog(env, monkeypatch):
    from grillo import secure_settings

    seen = []
    monkeypatch.setattr(secure_settings, "piper_matches_catalog", lambda root, name: seen.append(name) or False)
    _ask(env, _new("impostazioni_protette"), {"protetto.json": b"{}"})
    assert _run(env)["esito"] == "impostazioni_copiate"
    copy = json.loads((env.state / "protetto" / f"{SID}.json").read_text(encoding="utf-8"))
    assert seen and copy["reader.voice_piper"] == "" and copy["reader.engine"] == "sapi5"


def test_secure_copy_request_is_validated_strictly(env):
    _ask(env, _new("impostazioni_protette", nome="x"), {"protetto.json": b"{}"})
    assert _run(env)["esito"] == "rifiutato"
    assert not (env.state / "protetto").exists()
    _ask(env, _new("impostazioni_protette"), {"protetto.json": b"{" + b" " * 16383 + b"}"})
    assert (env.inbox / "protetto.json").stat().st_size == 16385
    assert _run(env)["esito"] == "rifiutato"
    assert not (env.state / "protetto").exists()
    _ask(env, _new("impostazioni_protette"), {"protetto.json": b"\xff{ not json"})
    assert _run(env)["esito"] == "impostazioni_copiate"
    copy = json.loads((env.state / "protetto" / f"{SID}.json").read_text(encoding="utf-8"))
    assert copy["reader.volume"] == 100 and copy["reader.secure_desktop"] is True


def test_apply_waits_when_running_elsewhere(env):
    _release(env, "1.1")
    asked = []
    result = apply_pending.run(env.root, _users(env), env.state, env.keys, lambda sid: asked.append(sid) or True)[SID]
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
    monkeypatch.setattr(apply_pending, "program_data", lambda: env.tmp / "ProgramData")
    monkeypatch.setattr(apply_pending, "_path_owner_sid", lambda path: apply_pending.SYSTEM_SID)
    busy = {"value": False, "asking": []}
    monkeypatch.setattr(apply_pending, "grillo_running_elsewhere",
                        lambda root, asking: busy["asking"].append(asking) or busy["value"])
    monkeypatch.setattr(apply_pending, "_parent_user", lambda: "PC\\utente")
    return busy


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


def test_rollback_waits_when_grillo_is_open_for_someone_else(env, admin):
    _release(env, "1.1")
    _run(env)
    admin["value"] = True
    assert apply_pending.rollback_as_admin(env.root) == 4 and _installed(env) == "1.1"
    assert admin["asking"] == ["PC\\utente"]  # who asked (the parent of the elevated process) is not "elsewhere"
    admin["value"] = False
    assert apply_pending.rollback_as_admin(env.root) == 0 and _installed(env) == OLD


def test_rollback_publishes_the_discarded_versions_for_the_users(env, admin, monkeypatch):
    """The users cannot read stato.json (the task's alone): the rollback publishes scartate.json, readable by Users,
    a new file put in place within a time limit; aggiorna.discarded() reads it when stato.json cannot be read."""
    dacls = []
    real = apply_pending.set_dacl
    monkeypatch.setattr(apply_pending, "set_dacl", lambda path, aces, directory:
                        dacls.append((Path(path).name, aces)) or real(path, aces, directory))
    _release(env, "1.1")
    _run(env)
    assert apply_pending.rollback_as_admin(env.root) == 0
    assert json.loads((env.state / "scartate.json").read_text(encoding="utf-8")) == ["1.1"]
    published = [aces for name, aces in dacls if name.startswith("scartate.")]
    assert published == [[(apply_pending.SYSTEM_SID, apply_pending.FULL, 0),
                          (apply_pending.ADMINISTRATORS_SID, apply_pending.FULL, 0),
                          (apply_pending.USERS_SID, apply_pending.READ, 0)]]
    assert not list(env.state.glob("scartate.*.tmp"))
    with monkeypatch.context() as m:  # as a user: stato.json cannot be read
        real_read = aggiorna._read
        m.setattr(aggiorna, "_read", lambda path, default: default if Path(path).name == "stato.json"
                  else real_read(path, default))
        assert aggiorna.discarded(env.root) == ["1.1"]


def test_rollback_needs_safe_folders(env, admin, monkeypatch):
    _release(env, "1.1")
    _run(env)
    monkeypatch.setattr(apply_pending, "_path_owner_sid", lambda path: SID)  # stato made by a user
    assert apply_pending.rollback_as_admin(env.root) == 5 and _installed(env) == "1.1"


@pytest.mark.parametrize("error, code, result", [
    (0, 0, "ok"), (0, 1, "niente"), (0, 4, "occupato"), (0, 5, "errore"), (0, 3, "errore"),
    (1223, None, "annullato"), (5, None, "errore"),
])
def test_rollback_elevated_runs_go_back_as_administrator(env, monkeypatch, error, code, result):
    started = []
    monkeypatch.setattr(system_task, "_runas", lambda file, parameters, directory, wait:
                        started.append((parameters, directory)) or (error, code))
    assert system_task.rollback_elevated(env.root) == result
    assert started == [(f'-I -m grillo.installa_passi --go-back --folder "{env.root}"', str(env.root))]


def test_updater_says_busy_after_the_rollback(env, monkeypatch, task):
    (env.root / "grillo.vecchia").mkdir()
    monkeypatch.setattr(system_task, "rollback_elevated", lambda root: "occupato")
    u, said, relaunched = _updater(env, monkeypatch)
    u.back()
    assert said[-1] == system_task.text({"esito": "occupato"}) and relaunched == []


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
        ([_Process(1, None, "grillo_protetto.exe")], True),  # a secure copy reading a prompt, as SYSTEM
        ([_Process(1, None, "notepad.exe")], False),
        ([_Process(os.getpid(), inside, "python.exe")], False),
    ]
    for processes, expected in cases:
        monkeypatch.setattr(psutil, "process_iter", lambda attrs=None, p=processes: iter(p))
        assert apply_pending.grillo_running_elsewhere(env.root, "pc\\CHIEDE") is expected, processes[0].info


def test_running_elsewhere_ignores_exe_without_a_path(env, monkeypatch):
    """psutil gives "Registry" and "MemCompression" as exe of two SYSTEM processes: joined to the current folder (the
    install, for the system task and the go-back shortcut) they would look like Grillo, and every update would wait."""
    import psutil

    processes = [_Process(116, "Registry", "Registry", user="NT AUTHORITY\\SYSTEM"),
                 _Process(1580, "MemCompression", "MemCompression", user="NT AUTHORITY\\SYSTEM")]
    monkeypatch.setattr(psutil, "process_iter", lambda attrs=None: iter(processes))
    monkeypatch.chdir(env.root)
    assert not apply_pending.grillo_running_elsewhere(env.root, "pc\\chiede")
    processes.append(_Process(7, "pythonw.exe", "pythonw.exe"))  # no path, but one of Grillo's names: busy
    assert apply_pending.grillo_running_elsewhere(env.root, "pc\\chiede")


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
        serve = lambda: apply_pending.run(env.root, _users(env), env.state, env.keys, busy)  # noqa: E731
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


def _ignoring_first(env, monkeypatch, later=SimpleNamespace(returncode=0, stdout="", stderr="")):
    """schtasks while the task already runs (IgnoreNew): the first /run says yes and starts nothing."""
    started = _fake_schtasks(env, monkeypatch)
    serve = system_task.subprocess.run

    def run(command, **kwargs):
        if not started:
            started.append(command)
            return SimpleNamespace(returncode=0, stdout="", stderr="")
        serve(command, **kwargs)
        return later
    monkeypatch.setattr(system_task.subprocess, "run", run)
    monkeypatch.setattr(system_task, "RUN_AGAIN", 0.3)
    return started


def test_request_asks_again_when_the_task_was_already_running(env, monkeypatch):
    started = _ignoring_first(env, monkeypatch)
    result = system_task.request({"azione": "voce", "nome": "kokoro"}, [], timeout=10)
    assert result["esito"] == "rifiutato" and len(started) == 2


def test_a_failed_second_ask_does_not_end_the_wait(env, monkeypatch):
    started = _ignoring_first(env, monkeypatch, later=SimpleNamespace(returncode=1, stdout="", stderr="x"))
    result = system_task.request({"azione": "voce", "nome": "kokoro"}, [], timeout=10)
    assert result["esito"] == "rifiutato" and len(started) == 2


def test_a_request_already_served_is_not_served_by_a_second_run(env, monkeypatch):
    (env.inbox / "richiesta.json").write_text(json.dumps({"azione": "voce", "nome": "kokoro", "id": str(uuid.uuid4())}),
                                              encoding="utf-8")
    assert len(apply_pending.run(env.root, _users(env), env.state, env.keys, lambda sid: False)) == 1
    assert apply_pending.run(env.root, _users(env), env.state, env.keys, lambda sid: False) == {}


def test_request_does_not_take_someone_elses_outcome(env, monkeypatch):
    monkeypatch.setattr(system_task.subprocess, "run", lambda *a, **k: SimpleNamespace(returncode=0, stdout="", stderr=""))
    (env.state / "esiti").mkdir()
    other = str(uuid.uuid4())
    (env.state / "esiti" / f"{SID}.{other}.json").write_text(json.dumps({"esito": "applicato", "id": other}))
    assert system_task.request({"azione": "voce", "nome": "kokoro"}, [], timeout=0.5) == {"esito": "tempo_scaduto"}
    assert (env.inbox / "richiesta.json").exists()  # the task may still serve it


def test_request_when_the_task_does_not_start(env, monkeypatch):
    monkeypatch.setattr(system_task.subprocess, "run", lambda *a, **k: SimpleNamespace(returncode=1, stdout="", stderr="x"))
    assert system_task.request({"azione": "voce", "nome": "kokoro"}, [], timeout=5)["esito"] == "errore"
    monkeypatch.setattr(system_task.subprocess, "run", lambda *a, **k: (_ for _ in ()).throw(FileNotFoundError()))
    assert system_task.request({"azione": "voce", "nome": "kokoro"}, [], timeout=5)["esito"] == "errore"
    assert not (env.inbox / "richiesta.json").exists()


def test_two_requests_of_the_same_session_wait_for_each_other(env, monkeypatch):
    """One richiesta.json per user: the second request waits for the first (the mutex Local\\GrilloRichiesta),
    otherwise it would replace it and the first would never get its outcome."""
    _fake_schtasks(env, monkeypatch, delay=0.3)
    results = []

    def ask():
        results.append(system_task.request({"azione": "voce", "nome": "kokoro"}, [], timeout=4))
    threads = [threading.Thread(target=ask) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(20)
    assert [r["esito"] for r in results] == ["rifiutato", "rifiutato"]  # no modelli.sha256: each its own answer
    assert results[0]["id"] != results[1]["id"]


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


def _import_tts():
    """grillo.tts, imported in a thread of its own: sounddevice starts PortAudio, which sets the COM mode of the thread
    that imports it (on Windows), and the UI Automation tests that follow need the main thread untouched."""
    found = {}

    def target():
        try:
            import grillo.tts

            found["tts"] = grillo.tts
        except ImportError as e:
            found["error"] = e
    thread = threading.Thread(target=target)
    thread.start()
    thread.join()
    if "error" in found:
        pytest.skip(f"could not import grillo.tts: {found['error']}")
    return found["tts"]


def test_kokoro_all_users_never_goes_through_the_task(env, monkeypatch):
    """All-users install on Windows: Kokoro is neither asked of the system task nor downloaded into Program Files (the
    supervisor downloads it into the user's data, when asked); the user's copy is the one loaded."""
    tts = _import_tts()
    import dataclasses

    from grillo import model_files
    from grillo.config import CONFIG

    loaded = []
    monkeypatch.setitem(sys.modules, "kokoro_onnx", SimpleNamespace(Kokoro=lambda *files: loaded.append(files)))
    monkeypatch.setattr(model_files, "downloaded_on_request", lambda: True)
    monkeypatch.setattr(system_task, "request", lambda *a, **k: pytest.fail("Kokoro does not go through the task"))
    monkeypatch.setattr(tts.urllib.request, "urlretrieve", lambda *a: pytest.fail("never downloaded here"))
    monkeypatch.setattr(tts, "CONFIG", dataclasses.replace(CONFIG, models_dir=env.root / "modelli"))
    monkeypatch.setattr(tts.Speaker, "_kokoro_audio", lambda self, text: None)
    monkeypatch.setattr(tts.Speaker, "_kokoro_worker", lambda self: None)
    voice = object.__new__(tts.Speaker)
    voice._kokoro = None
    voice._load_kokoro()
    assert voice._kokoro is None and loaded == []  # the reader's voice, or Piper, speaks
    assert not (env.root / "modelli" / "kokoro").exists()
    mine = install_mode.data_dir() / "modelli"
    for f in model_files.GROUPS["kokoro"]:
        (mine / f.path).parent.mkdir(parents=True, exist_ok=True)
        with open(mine / f.path, "wb") as out:
            out.truncate(f.size)
    voice._load_kokoro()
    assert loaded == [(str(mine / "kokoro" / model_urls.KOKORO_MODEL), str(mine / "kokoro" / model_urls.KOKORO_VOICES))]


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


@pytest.mark.skipif(sys.platform != "win32", reason="impersonation: Windows")
def test_real_impersonation_with_the_token_of_this_process(env, monkeypatch):
    """WTSQueryUserToken works for SYSTEM only: the token of this process, duplicated as the task does, is enough to
    check that the thread runs as the user inside the block and as itself after, and the folder of his token."""
    import psutil
    import win32api
    import win32security

    monkeypatch.undo()
    primary = win32security.OpenProcessToken(win32api.GetCurrentProcess(), win32security.TOKEN_QUERY
                                             | win32security.TOKEN_DUPLICATE | win32security.TOKEN_IMPERSONATE)
    token = win32security.DuplicateTokenEx(
        primary, win32security.SecurityImpersonation,
        win32security.TOKEN_QUERY | win32security.TOKEN_IMPERSONATE | win32security.TOKEN_DUPLICATE,
        win32security.TokenImpersonation)
    me = system_task.user_sid()

    def thread_token():
        try:
            return win32security.OpenThreadToken(win32api.GetCurrentThread(), win32security.TOKEN_QUERY, True)
        except win32security.error:
            return None
    with apply_pending.impersonating(apply_pending.User(me, token)) as local:
        assert thread_token() is not None
        assert apply_pending._same_path(str(local), os.environ["LOCALAPPDATA"])
    assert thread_token() is None  # SYSTEM (here: this process) again before anything is written
    assert psutil.Process().username()


# --- nothing but opening files while the thread is the user ---------------------------------------------------------

def test_while_impersonating_nothing_is_logged_or_imported(env, monkeypatch, caplog):
    """The user can map C: elsewhere for his own logon session: a traceback reads the sources again and an import loads
    code, both through that map while the thread is him. What went wrong is logged after RevertToSelf."""
    import builtins
    import logging

    wrong, real_import = [], builtins.__import__

    def acting() -> bool:
        return getattr(env.as_user, "sid", None) is not None

    class Watch(logging.Handler):
        def emit(self, record):
            if acting():
                wrong.append(f"logged: {record.getMessage()}")
            if record.exc_info:
                wrong.append("a traceback")

    def spy(name, *args, **kw):
        if acting() and name and name not in sys.modules:
            wrong.append(f"imported: {name}")
        return real_import(name, *args, **kw)

    def broken(fd):
        raise OSError("this volume has no DOS name")

    (env.inbox / "richiesta.json").write_text("{}", encoding="utf-8")
    monkeypatch.setattr(apply_pending, "_final_path", broken)
    monkeypatch.setattr(builtins, "__import__", spy)
    watch = Watch()
    apply_pending.log.addHandler(watch)
    try:
        with caplog.at_level("WARNING", logger="grillo.apply_pending"):
            with pytest.raises(apply_pending.Refused):
                apply_pending._read_request(apply_pending.User(SID), threading.Event())
            with pytest.raises(apply_pending.Refused):
                apply_pending._open_all(apply_pending.User(SID), {"richiesta.json": 4096}, threading.Event())
    finally:
        apply_pending.log.removeHandler(watch)
    assert wrong == []
    assert caplog.text.count("richiesta.json cannot be checked (OSError)") == 2


def test_the_modules_used_as_the_user_are_loaded_while_still_system():
    import inspect

    body = inspect.getsource(apply_pending.impersonating)
    assert body.index("_load_before()") < body.index("ImpersonateLoggedOnUser(user")
    apply_pending._load_before()
