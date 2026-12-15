# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Element identities (grillo/mac/ax.py): two elements never share a number, even when their hash is equal."""

import sys

import pytest

if sys.platform != "darwin":
    pytest.skip("solo su macOS", allow_module_level=True)
pytest.importorskip("ApplicationServices")

from grillo.mac import ax  # noqa: E402


class Fake:
    """An element whose hash always collides: only __eq__ tells two apart."""

    def __init__(self, name):
        self.name = name

    def __hash__(self):
        return 7

    def __eq__(self, other):
        return isinstance(other, Fake) and other.name == self.name


@pytest.fixture(autouse=True)
def _fresh_registries(monkeypatch):
    monkeypatch.setattr(ax, "_identities", ax.collections.OrderedDict())
    monkeypatch.setattr(ax, "_windows", {})
    monkeypatch.setattr(ax, "_numbers", {})


def test_two_elements_with_the_same_hash_have_two_numbers():
    assert ax.identity(Fake("a")) != ax.identity(Fake("b"))


def test_the_same_element_keeps_its_number():
    assert ax.identity(Fake("a")) == ax.identity(Fake("a"))


def test_the_oldest_numbers_are_forgotten(monkeypatch):
    monkeypatch.setattr(ax, "IDENTITIES_MAX", 5)
    for i in range(20):
        ax.identity(Fake(str(i)))
    assert len(ax._identities) == 5


def test_two_windows_with_the_same_hash_are_two_windows():
    assert ax.number(1, Fake("a")) != ax.number(1, Fake("b"))
    assert ax.number(1, Fake("a")) == ax.number(1, Fake("a"))
