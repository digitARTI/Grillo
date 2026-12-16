# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The assistant's models downloaded into a modelli folder: resume, checks, room, hosts. No network: the files are
small fake ones, served by a function in place of the real one, which honours Range like Hugging Face."""

import hashlib
import io
import urllib.error
import urllib.request

import pytest

from grillo import model_download as M, model_files
from grillo.model_files import ModelFile

HF = "https://huggingface.co/x/resolve/abc/"
GH = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/"


def fake_file(path: str, content: bytes, url: str = HF) -> ModelFile:
    return ModelFile(path, path, url + path.rsplit("/", 1)[-1], len(content), hashlib.sha256(content).hexdigest())


ONE, TWO = b"primo modello " * 20000, b"secondo " * 3000  # ONE takes more than one block
WHISPER = model_files.WHISPER_DIR
REVISION = model_files.WHISPER_REVISION


@pytest.fixture
def groups(monkeypatch):
    """Small groups with the real layout: {url: content} of what the fake server has."""
    g = {
        "decisore": (fake_file("decisore/m/config.json", ONE), fake_file("decisore/m/onnx/model.onnx", TWO)),
        "whisper": (fake_file(f"{WHISPER}/snapshots/{REVISION}/model.bin", ONE),),
        "kokoro": (fake_file("kokoro/voices-v1.0.bin", TWO, GH),),
    }
    monkeypatch.setattr(model_files, "GROUPS", g)
    content = {g["decisore"][0].url: ONE, g["decisore"][1].url: TWO, g["whisper"][0].url: ONE, g["kokoro"][0].url: TWO}
    return content


class Response:
    """What urllib answers: status, headers, read(); drop_after: the connection drops after that many bytes."""

    def __init__(self, data: bytes, status: int, headers: dict, drop_after: int | None):
        self.body, self.status, self.headers, self.drop_after = io.BytesIO(data), status, headers, drop_after

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.body.close()

    def read(self, n=-1):
        if self.drop_after is not None:
            if self.body.tell() >= self.drop_after:
                raise ConnectionResetError("connection reset")
            n = min(n, self.drop_after - self.body.tell())
        return self.body.read(n)


def server(content: dict, *, ranges=True, wrong_start=False, drop_after=None, swap=None, cut=None):
    """A fake open_: Range honoured (206) unless ranges is False (200, the whole file), with Content-Length.
    wrong_start: the 206 starts one byte before what was asked. drop_after: the connection drops after that many bytes
    of the answer (an exception). cut: the answer ends cleanly after that many bytes, though its headers promised the
    whole file (what http.client does when the other side closes). swap: {url: bytes} served instead (a web page)."""
    asked = []

    def open_(url, group, start):
        asked.append((url, start))
        data = (swap or {}).get(url, content[url])
        begin = (start - 1 if wrong_start else start) if start and ranges else 0
        body = data[begin:]
        headers = {"Content-Length": str(len(body))}
        if begin:
            headers["Content-Range"] = f"bytes {begin}-{len(data) - 1}/{len(data)}"
        return Response(body[:cut], 206 if begin else 200, headers, drop_after)
    open_.asked = asked
    return open_


def stop_after(n: int):
    """stopped(): False n times, then True."""
    answers = iter([False] * n)
    return lambda: next(answers, True)


def never(*_):
    raise AssertionError("no download expected")


def test_a_group_is_downloaded_whole_and_checked(tmp_path, groups):
    steps = []
    assert M.download_group("decisore", tmp_path, lambda: False, steps.append, server(groups))
    assert (tmp_path / "decisore/m/config.json").read_bytes() == ONE
    assert (tmp_path / "decisore/m/onnx/model.onnx").read_bytes() == TWO
    assert not list(tmp_path.rglob("*.parte"))
    assert steps == sorted(steps) and steps[-1] == len(ONE) + len(TWO)


def test_files_already_there_are_not_downloaded_again(tmp_path, groups):
    (tmp_path / "decisore/m").mkdir(parents=True)
    (tmp_path / "decisore/m/config.json").write_bytes(ONE)
    open_, steps = server(groups), []
    assert M.download_group("decisore", tmp_path, lambda: False, steps.append, open_)
    assert [u for u, _ in open_.asked] == [model_files.GROUPS["decisore"][1].url]
    assert steps[0] == len(ONE) and steps[-1] == len(ONE) + len(TWO) and steps == sorted(steps)
    assert M.download_group("decisore", tmp_path, lambda: False, None, never)


def test_it_goes_on_from_where_it_stopped(tmp_path, groups):
    assert M.download_group("whisper", tmp_path, stop_after(1), None, server(groups)) is False  # after one block
    piece = next(tmp_path.rglob("*.parte")).stat().st_size
    assert 0 < piece < len(ONE)
    open_ = server(groups)
    assert M.download_group("whisper", tmp_path, lambda: False, None, open_)
    assert open_.asked == [(model_files.GROUPS["whisper"][0].url, piece)]
    assert (tmp_path / model_files.GROUPS["whisper"][0].path).read_bytes() == ONE


def test_a_server_without_range_starts_again(tmp_path, groups):
    final = tmp_path / model_files.GROUPS["whisper"][0].path
    final.parent.mkdir(parents=True)
    final.with_name(final.name + ".parte").write_bytes(ONE[:1000])
    steps = []
    assert M.download_group("whisper", tmp_path, lambda: False, steps.append, server(groups, ranges=False))
    assert final.read_bytes() == ONE and steps == sorted(steps) and steps[-1] == len(ONE)


def test_a_range_that_does_not_start_where_asked_starts_again_from_zero(tmp_path, groups):
    final = tmp_path / model_files.GROUPS["whisper"][0].path
    final.parent.mkdir(parents=True)
    final.with_name(final.name + ".parte").write_bytes(ONE[:1000])
    open_ = server(groups, wrong_start=True)
    assert M.download_group("whisper", tmp_path, lambda: False, None, open_)
    assert [start for _, start in open_.asked] == [1000, 0] and final.read_bytes() == ONE


@pytest.mark.parametrize("page", [b"<html>Not found</html>", ONE + b"<html></html>"])
def test_a_web_page_instead_of_the_file_leaves_nothing(tmp_path, groups, page):
    url = model_files.GROUPS["whisper"][0].url
    with pytest.raises(M.DownloadError, match="non supera il controllo"):
        M.download_group("whisper", tmp_path, lambda: False, None, server(groups, swap={url: page}))
    assert [p for p in tmp_path.rglob("*") if p.is_file()] == []


@pytest.mark.parametrize("length", [True, False])
def test_a_web_page_instead_of_a_resumed_file_keeps_the_piece(tmp_path, groups, length):
    """A 200 to a request with Range whose length is not the file's (or unknown): nothing of the page is written, the
    piece stays for the next try, and the file is not put in place."""
    final = tmp_path / model_files.GROUPS["whisper"][0].path
    final.parent.mkdir(parents=True)
    part = final.with_name(final.name + ".parte")
    part.write_bytes(ONE[:1000])
    page = b"<html>Sign in to the network</html>"

    def open_(url, group, start):
        return Response(page, 200, {"Content-Length": str(len(page))} if length else {}, None)

    with pytest.raises(M.DownloadError, match="connessione"):
        M.download_group("whisper", tmp_path, lambda: False, None, open_)
    assert part.read_bytes() == ONE[:1000] and not final.exists()
    open_ = server(groups)
    assert M.download_group("whisper", tmp_path, lambda: False, None, open_)
    assert open_.asked == [(model_files.GROUPS["whisper"][0].url, 1000)] and final.read_bytes() == ONE


def test_a_piece_that_is_wrong_at_the_end_is_thrown_away_and_the_next_try_is_clean(tmp_path, groups):
    final = tmp_path / model_files.GROUPS["whisper"][0].path
    final.parent.mkdir(parents=True)
    part = final.with_name(final.name + ".parte")
    part.write_bytes(b"x" * 1000)
    with pytest.raises(M.DownloadError, match="non supera il controllo"):
        M.download_group("whisper", tmp_path, lambda: False, None, server(groups))
    assert not part.exists() and not final.exists()
    assert M.download_group("whisper", tmp_path, lambda: False, None, server(groups))
    assert final.read_bytes() == ONE


def test_a_piece_too_long_is_thrown_away(tmp_path, groups):
    final = tmp_path / model_files.GROUPS["whisper"][0].path
    final.parent.mkdir(parents=True)
    final.with_name(final.name + ".parte").write_bytes(ONE)  # as long as the file: never renamed, not trusted
    open_ = server(groups)
    assert M.download_group("whisper", tmp_path, lambda: False, None, open_)
    assert open_.asked[0][1] == 0 and final.read_bytes() == ONE


def test_a_connection_that_drops_keeps_the_piece(tmp_path, groups):
    with pytest.raises(M.DownloadError, match="connessione"):
        M.download_group("whisper", tmp_path, lambda: False, None, server(groups, drop_after=len(ONE) // 2))
    part = next(tmp_path.rglob("*.parte"))
    assert part.read_bytes() == ONE[:part.stat().st_size] and part.stat().st_size > 0
    open_ = server(groups)
    assert M.download_group("whisper", tmp_path, lambda: False, None, open_)
    assert open_.asked[0][1] > 0 and (tmp_path / model_files.GROUPS["whisper"][0].path).read_bytes() == ONE


@pytest.mark.parametrize("resumed", [False, True])
def test_an_answer_that_ends_before_what_it_promised_keeps_the_piece(tmp_path, groups, resumed):
    final = tmp_path / model_files.GROUPS["whisper"][0].path
    part = final.with_name(final.name + ".parte")
    if resumed:  # the 206 promises up to the end of the file (Content-Range)
        final.parent.mkdir(parents=True)
        part.write_bytes(ONE[:1000])
    with pytest.raises(M.DownloadError, match="connessione"):
        M.download_group("whisper", tmp_path, lambda: False, None, server(groups, cut=len(ONE) // 2))
    piece = (1000 if resumed else 0) + len(ONE) // 2
    assert part.read_bytes() == ONE[:piece]
    open_ = server(groups)
    assert M.download_group("whisper", tmp_path, lambda: False, None, open_)
    assert open_.asked == [(model_files.GROUPS["whisper"][0].url, piece)] and final.read_bytes() == ONE


def test_an_error_from_the_server_is_said_as_such(tmp_path, groups):
    def open_(url, *_):
        raise urllib.error.HTTPError(url, 404, "Not Found", {}, None)
    with pytest.raises(M.DownloadError, match="errore 404"):
        M.download_group("decisore", tmp_path, lambda: False, None, open_)


def test_a_disk_that_refuses_is_said_as_such(tmp_path, groups, monkeypatch):
    def replace(*_):
        raise PermissionError(13, "Access is denied")
    monkeypatch.setattr(M.os, "replace", replace)
    with pytest.raises(M.DownloadError, match="disco") as e:
        M.download_group("decisore", tmp_path, lambda: False, None, server(groups))
    assert not isinstance(e.value, M.NoRoom)


def test_no_network_is_said_well(tmp_path, groups):
    def open_(*_):
        raise urllib.request.URLError("no network")
    with pytest.raises(M.DownloadError, match="connessione"):
        M.download_group("decisore", tmp_path, lambda: False, None, open_)


def test_stopping_keeps_the_piece(tmp_path, groups):
    assert M.download_group("decisore", tmp_path, stop_after(1), None, server(groups)) is False
    assert not (tmp_path / "decisore/m/config.json").exists()
    assert list(tmp_path.rglob("*.parte"))


def test_stopping_at_the_last_block_puts_the_file_in_place(tmp_path, groups):
    blocks = -(-len(ONE) // M.BLOCK)
    assert M.download_group("decisore", tmp_path, stop_after(blocks), None, server(groups)) is False
    assert (tmp_path / "decisore/m/config.json").read_bytes() == ONE and not list(tmp_path.rglob("*.parte"))


def test_no_room_is_said_before_downloading(tmp_path, groups, monkeypatch):
    usage = type("Usage", (), {"free": len(ONE) + len(TWO) + M.SPARE - 1})
    monkeypatch.setattr(M.shutil, "disk_usage", lambda _: usage)
    with pytest.raises(M.NoRoom, match="spazio"):
        M.download_group("decisore", tmp_path, lambda: False, None, never)
    usage.free += 1
    assert M.download_group("decisore", tmp_path, lambda: False, None, server(groups))


def test_no_room_counts_the_piece_already_there(tmp_path, groups, monkeypatch):
    final = tmp_path / model_files.GROUPS["whisper"][0].path
    final.parent.mkdir(parents=True)
    final.with_name(final.name + ".parte").write_bytes(ONE[:1000])
    usage = type("Usage", (), {"free": len(ONE) - 1000 + M.SPARE})
    monkeypatch.setattr(M.shutil, "disk_usage", lambda _: usage)
    assert M.download_group("whisper", tmp_path, lambda: False, None, server(groups))


def test_a_full_disk_is_no_room(tmp_path, groups, monkeypatch):
    import errno

    def full(*_):
        raise OSError(errno.ENOSPC, "No space left on device")
    monkeypatch.setattr(M, "open", full, raising=False)  # the .parte cannot be written
    with pytest.raises(M.NoRoom):
        M.download_group("decisore", tmp_path, lambda: False, None, server(groups))


def test_whisper_writes_its_ref_last(tmp_path, groups):
    ref = tmp_path / WHISPER / "refs" / "main"
    seen = []

    def open_(url, group, start):
        seen.append(ref.exists())
        return server(groups)(url, group, start)
    assert M.download_group("whisper", tmp_path, lambda: False, None, open_)
    assert seen == [False] and ref.read_bytes() == REVISION.encode()


def test_whisper_writes_its_ref_also_when_the_files_were_there(tmp_path, groups):
    final = tmp_path / model_files.GROUPS["whisper"][0].path
    final.parent.mkdir(parents=True)
    final.write_bytes(ONE)
    assert M.download_group("whisper", tmp_path, lambda: False, None, never)
    assert (tmp_path / WHISPER / "refs" / "main").read_bytes() == REVISION.encode()


def test_a_stopped_whisper_has_no_ref(tmp_path, groups):
    assert M.download_group("whisper", tmp_path, stop_after(1), None, server(groups)) is False
    assert not (tmp_path / WHISPER / "refs").exists()


# --- hosts -------------------------------------------------------------------------------------------------

def test_hosts():
    hf = "https://huggingface.co/Systran/faster-whisper-small/resolve/abc/model.bin"
    for group in ("whisper", "decisore", "classificatore", "kokoro"):
        assert M._allowed(hf, group) and M._allowed("https://cas-bridge.xethub.hf.co/x", group)
        assert not M._allowed("http://huggingface.co/x", group)
        assert not M._allowed("https://huggingface.co.esempio.it/x", group)
        assert not M._allowed("https://esempio.it/huggingface.co", group)
    gh = model_files.GROUPS["kokoro"][0].url
    assert gh.startswith("https://github.com/") and M._allowed(gh, "kokoro")
    assert M._allowed("https://release-assets.githubusercontent.com/x", "kokoro")
    assert not M._allowed(gh, "whisper") and not M._allowed("https://objects.githubusercontent.com/x", "decisore")
    assert not M._allowed("http://github.com/x", "kokoro")


def test_every_catalog_url_is_allowed_for_its_group():
    for group, files in model_files.GROUPS.items():
        assert all(M._allowed(f.url, group) for f in files), group


def test_a_redirect_outside_the_allowed_hosts_stops():
    req = urllib.request.Request("https://huggingface.co/x")
    with pytest.raises(M.DownloadError, match="consentit"):
        M._AllowedOnly("whisper").redirect_request(req, None, 302, "", {}, "https://github.com/x")
    with pytest.raises(M.DownloadError):
        M._AllowedOnly("kokoro").redirect_request(req, None, 302, "", {}, "http://github.com/x")
    with pytest.raises(M.DownloadError):
        M._AllowedOnly("decisore").redirect_request(req, None, 302, "", {}, "https://esempio.it/x")
    assert M._AllowedOnly("kokoro").redirect_request(req, None, 302, "", {}, "https://objects.githubusercontent.com/x")
    assert M._AllowedOnly("whisper").redirect_request(req, None, 307, "", {},
                                                      "https://huggingface.co/api/resolve-cache/x")


def test_a_file_from_a_host_not_allowed_is_never_asked(tmp_path, monkeypatch):
    monkeypatch.setattr(model_files, "GROUPS", {"decisore": (fake_file("decisore/x", ONE, GH),)})
    with pytest.raises(M.DownloadError, match="consentit"):
        M.download_group("decisore", tmp_path, lambda: False, None, never)


def test_the_real_open_checks_where_it_ended(monkeypatch):
    class Final:
        closed = False

        def geturl(self):
            return "https://esempio.it/model.bin"

        def close(self):
            self.closed = True

    class Opener:
        def open(self, request, timeout):
            assert request.get_header("Range") == "bytes=10-"
            self.answer = Final()
            return self.answer
    opener = Opener()
    monkeypatch.setattr(M, "build_opener", lambda *_: opener)
    with pytest.raises(M.DownloadError, match="consentit"):
        M._open("https://huggingface.co/x", "whisper", 10)
    assert opener.answer.closed
