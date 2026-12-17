# Contributing to Grillo

Thank you. Grillo is made to be used without sight, so rule number one applies to every change: **everything must
work with the keyboard alone and must say aloud what happens.**

## Accessibility rules

- Every window has a name, a control that gets focus at once and a logical Tab order.
- Every control has an accessible name (`setAccessibleName`) and, if needed, a description.
- A state that changes (an error, the end of a task, a long wait) is said with Grillo's voice. Never only with a
  color or with a window that disappears by itself.
- Messages are short and made to be spoken.
- Errors are said in plain language, in the user's language, with what can be done. No exception names or technical
  paths in the spoken message; the details go to the log.
- A risky action asks for a spoken confirmation.

## Languages

Grillo speaks English and Italian ([grillo/i18n.py](grillo/i18n.py)); the language is chosen at start (see
[docs/configuration.md](docs/configuration.md#language)).

- Code, comments and commit messages are in English.
- Every message for the user is written in English and goes through `_()`, `ngettext()` (with a number) or
  `pgettext()` (when the same English word needs different translations), all from `grillo.i18n`. A text defined
  when a module is loaded, before the language is decided (labels of the settings schema, tables), is marked with
  `N_()` and translated with `_()` where it is used.
- Log messages are plain English and do not go through `_()`.
- What changes with the language besides the messages (speech recognition, voices, braille table, the grammar of
  the spoken commands) is in [grillo/languages](grillo/languages/__init__.py), one module per language.
- The translations live in `grillo/locale`: `grillo.pot` (the English messages) and
  `it/LC_MESSAGES/grillo.po` with its compiled `grillo.mo`. They are managed with `tools/i18n.py` (it needs Babel,
  from `requirements-dev.txt`):

  ```
  python tools/i18n.py update     extract the messages from the code and bring grillo.po in line with them
  python tools/i18n.py compile    grillo.po -> grillo.mo (the .mo files are committed)
  python tools/i18n.py check      fails if a .mo is stale, or a message is missing, untranslated or fuzzy
  ```

  The usual round: wrap the English text in `_()`, run `update`, translate the new entries in `grillo.po` (remove any
  «fuzzy» flag after checking it), run `compile`, and commit `.po` and `.mo` together.

Guard tests keep this in place:

- `tests/test_no_untranslated.py`: no Italian text left in `grillo/` outside the catalog, log messages in English,
  message ids in English. A literal that looks Italian but is not a message (an internal key, a 0.1.x name kept
  for compatibility) goes in `tests/untranslated_allowlist.txt` with its reason; an English msgid that only looks
  Italian goes in `tests/msgid_allowlist.txt`.
- `tests/test_i18n.py`: the language choice, the placeholders of every translation match the English ones, the
  `.mo` is compiled from the `.po`.
- `tests/test_string_lookups.py`: every name that `grillo/` looks up by a string (`globals()`, `getattr`, the
  command and rotor tables) exists.
- `tests/test_languages.py`: the per-language data, with the Italian data exactly as before.

In tests, `tests/conftest.py` sets `GRILLO_LANGUAGE=it` for every test. A test that takes the `language` fixture
runs twice, in Italian and in English: compare with `_("English msgid")`, which gives the right text in both, and add
an Italian sentence written out in full only under `language == "it"`, as an anchor.

## How to test

Python 3.12 is needed. On Windows, from Grillo's folder, the first time:

```
py -3.12 -m venv .venv
.venv\Scripts\python -m pip install -r requirements-windows.lock -r requirements-dev.txt
```

Use `requirements-windows.lock`, with the exact versions, and not `requirements.txt`: `tools\create_package.py` refuses
other versions. Then, at every change:

```
.venv\Scripts\python -m pytest -q tests
.venv\Scripts\python -m ruff check
.venv\Scripts\python tools\i18n.py check
```

All three must pass. The tests also run `tools\check_settings.py`, `check_updates.py`, `check_startup.py`,
`check_windows.py` and `check_unified.py` (`tests/test_check_scripts.py`): run one by itself to read its steps. A step that
needs a model or a desktop session this PC does not have is listed as «not tried».

`ruff` looks only for real mistakes (names that do not exist, unused imports: the rules are in `pyproject.toml`), and
the tests run it too when it is installed (`tests/test_lint.py`).

The tests also run on macOS, where the `*_windows.py` files are skipped:

```
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements-mac.txt -r requirements-dev.txt
.venv/bin/python -m pytest -q tests
```

There is no CI: whoever proposes a change runs the tests, and says in the pull request on which systems. A security
problem is not reported in public: see [SECURITY.md](SECURITY.md).

The tests use neither the keyboard nor the network. `tools\bench_*.py` and `tools\check_review.py`, instead, take the
keyboard: do not run them while you work (see [docs/development.md](docs/development.md)).

## How to propose a change

1. Open an issue to describe the problem or the idea.
2. Make one small change at a time, with its test if possible.
3. In the commit message, in English, write what changes and why.

With the GPL-3.0-or-later license, every contribution is distributed under the same license.
