# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The relative links of the two READMEs and the FAQ (files and anchors) resolve, and the checker notices a broken one."""

import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location("check_readme_links", ROOT / "tools" / "check_readme_links.py")
links = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(links)


def test_readmes_have_no_broken_links():
    assert links.main([]) == 0


def test_faq_answers_have_a_source():
    """Every FAQ answer links at least one file of the repository, and there are at least 8 questions."""
    faq = ROOT / "docs" / "faq.md"
    sections = faq.read_text(encoding="utf-8").split("\n## ")[1:]
    assert len(sections) >= 8
    for section in sections:
        targets = [m.group(1) for m in links.LINK.finditer(section) if m.group(1)]
        local = [t for t in targets if "://" not in t and not t.startswith("mailto:")]
        assert local, section.splitlines()[0]
    assert links.main([str(faq)]) == 0


def test_broken_file_and_anchor_are_reported(tmp_path, capsys):
    (tmp_path / "other.md").write_text("# Real heading\n", encoding="utf-8")
    readme = tmp_path / "README.md"
    readme.write_text(
        "## Try it\n\n[ok](#try-it) [ok](other.md#real-heading)\n"
        "[bad](#missing) [bad](other.md#nope) [bad](nofile.md)\n"
        "```\n[ignored](inside-a-fence.md)\n```\n",
        encoding="utf-8",
    )
    assert links.main([str(readme)]) == 1
    out = capsys.readouterr().out
    assert "missing anchor #missing" in out
    assert "missing anchor other.md#nope" in out
    assert "missing file nofile.md" in out
    assert "inside-a-fence" not in out


def test_slug_matches_github():
    assert links.slug("Se usi già un altro lettore di schermo") == "se-usi-già-un-altro-lettore-di-schermo"
    assert links.slug("Start and commands") == "start-and-commands"
