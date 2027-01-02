# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The certificates with which the downloads trust a site (grillo/certificates.py), and what is said when they do not."""

import ssl
import sys
from types import SimpleNamespace
from urllib.error import URLError

import pytest

from grillo import certificates, download_voices, model_download, model_files
from grillo.i18n import _

CAUSE = _("The identity of the site could not be verified: the certificates of this computer are missing or out of date, or "
          "something on the network is in the middle.")


@pytest.fixture
def without_any(monkeypatch, tmp_path):
    """A Python that finds no certificates of the system, as some Pythons of the Mac."""
    monkeypatch.setenv("SSL_CERT_FILE", str(tmp_path / "none.pem"))
    monkeypatch.setenv("SSL_CERT_DIR", str(tmp_path / "none"))


@pytest.mark.skipif(sys.platform == "win32", reason="Windows has its own store")
def test_a_python_without_certificates_uses_those_of_certifi(without_any, monkeypatch):
    pytest.importorskip("certifi")
    monkeypatch.setattr(certificates.sys, "platform", "darwin")
    assert ssl.create_default_context().cert_store_stats()["x509_ca"] == 0   # the defect
    context = certificates.context()
    assert context.cert_store_stats()["x509_ca"] > 50
    assert context.verify_mode == ssl.CERT_REQUIRED and context.check_hostname


def test_without_certifi_the_check_stays_on(monkeypatch):
    monkeypatch.setattr(certificates.sys, "platform", "darwin")
    monkeypatch.setitem(sys.modules, "certifi", None)
    context = certificates.context()
    assert context.verify_mode == ssl.CERT_REQUIRED and context.check_hostname


def test_on_windows_only_its_own_store(monkeypatch):
    """A company's certificates are there, and nothing is added to them."""
    own = ssl.create_default_context()   # made before: ssl too asks which system it is on
    monkeypatch.setattr(ssl, "create_default_context", lambda: own)
    monkeypatch.setattr(certificates.sys, "platform", "win32")
    monkeypatch.setitem(sys.modules, "certifi", SimpleNamespace(where=lambda: pytest.fail("not on Windows")))
    assert certificates.context() is own and own.verify_mode == ssl.CERT_REQUIRED


@pytest.mark.parametrize("module, args", [(model_download, ("https://huggingface.co/x", "whisper", 0)),
                                          (download_voices, ("https://huggingface.co/x",))])
def test_both_downloads_use_them(monkeypatch, module, args):
    handlers = []

    def opener(*given):
        handlers.extend(given)
        raise OSError("enough")

    monkeypatch.setattr(module, "build_opener", opener)
    with pytest.raises(OSError, match="enough"):
        module._open(*args)
    https = [h for h in handlers if isinstance(h, certificates.HTTPSHandler)]
    assert len(https) == 1 and https[0]._context.verify_mode == ssl.CERT_REQUIRED


def _refused(*args):
    raise URLError(ssl.SSLCertVerificationError(1, "certificate verify failed: unable to get local issuer certificate"))


def _unplugged(*args):
    raise URLError(OSError(51, "Network is unreachable"))


@pytest.mark.parametrize("open_, certificate", [(_refused, True), (_unplugged, False)])
def test_the_true_cause_is_said(tmp_path, monkeypatch, open_, certificate):
    monkeypatch.setattr(model_files, "GROUPS", {"whisper": model_files.GROUPS["whisper"][:1]})
    with pytest.raises(model_download.DownloadError) as models:
        model_download.download_group("whisper", tmp_path, lambda: False, None, open_)
    with pytest.raises(download_voices.VoiceError) as voice:
        download_voices.download(download_voices.catalog("it")[0], tmp_path, open_=open_)
    for e in (models, voice):
        assert (CAUSE in str(e.value)) is certificate
        assert ("connessione" in str(e.value) or "connection" in str(e.value)) is not certificate


def test_certifi_is_a_declared_dependency_of_the_mac():
    lines = (model_files.Path(__file__).parents[1] / "requirements-mac.txt").read_text(encoding="utf-8").split()
    assert "certifi" in lines
