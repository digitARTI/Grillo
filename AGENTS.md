# For coding agents

Grillo is a screen reader with a voice assistant: Python 3.12, Windows first, a preview on macOS. The people who use it
do not see the screen. Read [CONTRIBUTING.md](CONTRIBUTING.md) before changing anything: accessibility rules, languages,
how to test. This file holds only what is easy to get wrong.

## Where things are

- `grillo/reader.py` is the reader, `grillo/events.py` what it asks Windows, `grillo/speech.py` the voice,
  `grillo/mac/` the Mac side, `grillo/app_modules/` the differences of single programs.
- `grillo/main.py` is the assistant, `grillo/tools.py` what it can do, `grillo/settings.py` the schema of all settings.
- `docs/` is for people ([development](docs/development.md), [releasing](docs/releasing.md)); `docs/it/` is its Italian
  version: a change to one goes to the other.
- `docs/compat-contracts.md` lists the names and formats that cannot change, because installed copies depend on them.

## Rules

- A text a person hears or reads is in English inside `_()`, with its Italian in `grillo/locale`. Logs are plain
  English and never hold what is on the screen, said or typed: use `private_log.said()`.
- Nothing slow on the reader's thread: every key waits for it. A question to another program may never be answered.
- An `except Exception` around a question to a program calls `unexpected.note()`, or logs.
- An update replaces only `grillo\`. A file needed outside it, in `nativo/` or in the libraries, needs a higher `BASE`
  (`grillo/version.py`; the next is 6, never 5).
- Do not weaken a confirmation of the assistant, the checks on the updates or those of the secure desktop.

## Before saying it is done

- `pytest -q tests`, `ruff check` and `tools/i18n.py check`. The `*_windows.py` tests are skipped elsewhere: a run on a
  Mac does not cover them. Say on which systems you ran them.
- There is no CI, and the workflows are turned off on purpose: do not turn them on.
- `tools/bench_*.py` and `tools/check_review.py` take the keyboard of whoever is at the computer.
- Never commit keys, `.env`, logs or recordings.
