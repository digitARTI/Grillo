# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The languages Grillo speaks and writes: English (the source strings) and Italian.

Messages are written in English inside _() or ngettext(); the Italian text comes from the gettext
catalog in grillo/locale/it/LC_MESSAGES/grillo.mo (made from grillo.po by tools/i18n.py compile).
Log messages stay in plain English and do not go through _().

The language is decided on first use and then kept until restart:

1. the GRILLO_LANGUAGE environment variable (en or it), for development and tests;
2. the general.language setting, when it is en or it;
3. otherwise ("auto") the Windows display language: Italian if it is Italian, English for any other.

Only the standard library at run time: Babel is needed only by tools/i18n.py.
"""

import gettext
import logging
import os
import sys
import threading
from pathlib import Path

log = logging.getLogger("grillo.i18n")

LANGUAGES = ("en", "it")
DOMAIN = "grillo"
LOCALE_DIR = Path(__file__).resolve().parent / "locale"
_ITALIAN = 0x10  # primary language id of Italian in a Windows LANGID (Italy, Switzerland, ...)

_lock = threading.Lock()
_local = threading.local()  # .deciding: this thread is inside _decide() (reading the settings)
_language: str | None = None
_translations: gettext.NullTranslations | None = None


def _ui_language() -> int:
    """GetUserDefaultUILanguage(): the LANGID of the Windows display language. Fails off Windows."""
    import ctypes

    return ctypes.windll.kernel32.GetUserDefaultUILanguage()


def windows_language() -> str:
    """"it" if the Windows display language is Italian (any country), otherwise "en"; "en" off Windows."""
    try:
        langid = int(_ui_language())
    except Exception:
        return "en"
    return "it" if langid & 0x3FF == _ITALIAN else "en"


def mac_language() -> str:
    """"it" if the first language of the Mac (System Settings, Language and region) is Italian, otherwise "en".
    Read from the user's global preferences, without starting anything: i18n is imported at every start."""
    import plistlib

    try:
        prefs = plistlib.loads((Path.home() / "Library/Preferences/.GlobalPreferences.plist").read_bytes())
        first = (prefs.get("AppleLanguages") or [prefs.get("AppleLocale") or ""])[0]
    except Exception:
        return "en"
    return "it" if str(first).lower().startswith("it") else "en"


def system_language() -> str:
    """The display language of the system: Windows's, or the Mac's."""
    return mac_language() if sys.platform == "darwin" else windows_language()


def _env_language() -> str | None:
    env = os.environ.get("GRILLO_LANGUAGE", "").strip().lower()
    if env in LANGUAGES:
        return env
    if env:
        log.warning("GRILLO_LANGUAGE=%r is not a supported language, ignored", env)
    return None


def _decide() -> tuple[str, bool]:
    """(language, final). Not final when the settings could not be read yet (for example while
    grillo.settings itself is still being imported): the next call decides again."""
    env = _env_language()
    if env:
        return env, True
    try:
        from grillo.settings import SETTINGS  # lazy: settings will use _() itself

        choice = SETTINGS.value("general.language")
    except Exception:
        return system_language(), False
    if choice in LANGUAGES:
        return choice, True
    return system_language(), True


def _load(code: str) -> gettext.NullTranslations:
    if code == "en":
        return gettext.NullTranslations()  # the English source strings as they are
    try:
        return gettext.translation(DOMAIN, str(LOCALE_DIR), languages=[code])
    except OSError:
        log.warning("Catalog for %s not found in %s: using English", code, LOCALE_DIR)
        return gettext.NullTranslations()


def _resolve() -> tuple[str, gettext.NullTranslations]:
    """(language, catalog), deciding the language on first use.

    A _() reached while this thread is deciding (the import of grillo.settings, or value(),
    calling _() in turn) must not wait for the lock this thread holds, nor decide again: it gets
    the environment or Windows language, not memorized."""
    global _language, _translations
    if _translations is not None:
        return _language, _translations
    if getattr(_local, "deciding", False):
        code = _env_language() or system_language()
        return code, _load(code)
    with _lock:
        if _translations is not None:
            return _language, _translations
        _local.deciding = True
        try:
            code, final = _decide()
        finally:
            _local.deciding = False
        translations = _load(code)
        if final:
            _language, _translations = code, translations
            log.info("Language: %s", code)
        return code, translations


def current_language() -> str:
    """"en" or "it": the language Grillo uses, decided on first use."""
    if _language is not None:
        return _language
    return _resolve()[0]


def set_language(code: str) -> None:
    """Switch language now. Only for tests and benches: Grillo itself changes it at restart."""
    global _language, _translations
    if code not in LANGUAGES:
        raise ValueError(f"unsupported language: {code!r}")
    with _lock:
        _language, _translations = code, _load(code)


def _reset() -> None:
    """Forget the language: the next call decides it again (for tests)."""
    global _language, _translations
    with _lock:
        _language, _translations = None, None


def _(text: str) -> str:
    """The message in the active language. With English it is `text` itself."""
    return _resolve()[1].gettext(text)


def pgettext(context: str, text: str) -> str:
    """`text` in the active language, as the catalog has it for that context: the same English words
    can need different words in another language (a menu item that is "checked" is «spuntata» in
    Italian, a check box that is «selezionata»). With English it is `text` itself."""
    return _resolve()[1].pgettext(context, text)


def N_(text: str) -> str:
    """Marks `text` as a message without translating it (gettext's "noop"): for texts written where the
    language may not be decided yet, such as the settings schema built while grillo.settings is
    imported. Translate them with _() where they are shown or spoken."""
    return text


def ngettext(singular: str, plural: str, n: int) -> str:
    """The singular or plural form for n, in the active language."""
    return _resolve()[1].ngettext(singular, plural, n)


def _catalog_check_messages() -> tuple[str, str]:
    """Messages that tests/test_i18n.py looks up in the Italian catalog. Never called: written here
    so that tools/i18n.py extract finds them and update keeps them in grillo.po."""
    return _("Grillo is ready"), ngettext("{n} item", "{n} items", 2)
