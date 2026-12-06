# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The fake PC of the model's test suite can be built for every case, and every fake app can be opened.

The cases give the fake apps their data as dicts (teams={"invio_fallisce": True}) that become keyword
arguments of the app classes: a key that no longer matches a parameter would break only when the suite runs
against a real model. Needs PIL (the fake screen draws images), so it runs on Windows and is skipped where PIL
is missing.
"""

import pytest

pytest.importorskip("PIL")
pytest.importorskip("openai")

from tools.llm_bench import decisions, scenarios  # noqa: E402

CASES = [p for p in scenarios.CHECKS + decisions.CHECKS if callable(getattr(p, "desktop", None))]


@pytest.mark.parametrize("case", CASES, ids=[p.id for p in CASES])
def test_the_fake_pc_of_every_case_is_built(case):
    desk = case.desktop()
    if desk is None or not hasattr(desk, "installed"):
        return
    for name, open_app in desk.installed.items():
        open_app("")
