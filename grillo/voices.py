# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The voices the reader can use, divided by engine:

- onecore: the modern Windows voices (Speech_OneCore);
- sapi5: Microsoft's SAPI5 voices (the Windows "Desktop" ones);
- sapi5_other: custom SAPI5 voices, installed by other programs (Eloquence, Vocalizer, Acapela...),
  also those of the user only;
- piper: the files in modelli\\piper (further below).

They serve to choose the voice from a list instead of typing its name by hand (reader.voice_onecore,
reader.voice_sapi5, reader.voice_sapi5_other). 32-bit SAPI5 voices are not there: Grillo is 64-bit
and cannot load them.

choices(), index(), locate(), family() and migrate() are pure logic; listing() reads the Windows registry.
"""

from .i18n import _
from .languages import is_voice_language, profile

# Where Windows lists the voices: the same order in which speech.py looks for them.
CATEGORIES = (("HKEY_LOCAL_MACHINE", r"SOFTWARE\Microsoft\Speech_OneCore\Voices"),
             ("HKEY_LOCAL_MACHINE", r"SOFTWARE\Microsoft\Speech\Voices"),
             ("HKEY_CURRENT_USER", r"SOFTWARE\Microsoft\Speech\Voices"))
# The reader engines that use Windows voices, with the setting of their voice.
FAMILIES = {"onecore": "reader.voice_onecore", "sapi5": "reader.voice_sapi5", "sapi5_other": "reader.voice_sapi5_other"}
OLD = "lettore.voce_windows"  # up to 0.1.9: a single voice, of any family


def _default() -> tuple[str, str]:
    return ("", _("Default: the first voice in your language"))


def _to_download() -> str:
    return _("(to download)")  # a catalog Piper voice that is not yet on the PC


def __getattr__(name: str):
    """DEFAULT and TO_DOWNLOAD are spoken texts: they are made when needed, in Grillo's language."""
    if name == "DEFAULT":
        return _default()
    if name == "DA_SCARICARE":
        return _to_download()
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


# The Kokoro voices (the assistant's voice) that Grillo offers, with the name shown: those of
# Grillo's language are given by kokoro_voices().
KOKORO_VOICE_CHOICES = (("if_sara", "Sara"), ("im_nicola", "Nicola"), ("af_heart", "Heart"), ("am_michael", "Michael"))


def kokoro_voices() -> list[tuple[str, str]]:
    """The Kokoro voices of Grillo's language, as (value to save, how it reads), the default first."""
    names = dict(KOKORO_VOICE_CHOICES)
    return [(v, names.get(v, v)) for v in profile().kokoro_voices]


def family(category: int, vendor: str = "") -> str:
    """Which engine a voice belongs to: from the registry category (index in CATEGORIES) and from the
    vendor (the Vendor attribute). Microsoft's SAPI5 ones are Windows', the others custom."""
    if category == 0:
        return "onecore"
    return "sapi5" if (vendor or "").strip().casefold() == "microsoft" else "sapi5_other"


def locate(names: list[str], wanted: str) -> int | None:
    """The position of the wanted voice among the names: the one with the same name, otherwise the first that
    contains it (wanted can be a piece of the name, like "Elsa"). None if it is not there or not given."""
    wanted = " ".join((wanted or "").split()).casefold()
    if not wanted:
        return None
    folded = [" ".join(n.split()).casefold() for n in names]
    if wanted in folded:
        return folded.index(wanted)
    return next((i for i, n in enumerate(folded) if wanted in n), None)


def choices(voices: list[dict], current: str = "", family: str | None = None) -> list[tuple[str, str]]:
    """The rows of the list, as (value to save, how it reads): the default, the Italian voices,
    the others in alphabetical order. family: only the voices of that engine. A saved voice that is no
    longer there stays at the bottom, so as not to lose it."""
    if family is not None:
        voices = [e for e in voices if e.get("famiglia") == family]
    names = sorted({e["nome"] for e in voices if e.get("nome")}, key=str.casefold)
    italian_ones = {e["nome"] for e in voices if is_voice_language(str(e.get("lingua") or "").lower())}  # of the language
    ordered = [n for n in names if n in italian_ones] + [n for n in names if n not in italian_ones]
    lines = [_default()] + [(n, n) for n in ordered]
    if current and locate(ordered, current) is None:
        lines.append((current, _("{voice} (not found)").format(voice=current)))
    return lines


def index(lines: list[tuple[str, str]], current: str) -> int:
    """The row that matches the saved value (which can be a piece of the name)."""
    if not current:
        return 0
    found_one = locate([value for value, __ in lines[1:]], current)
    return 0 if found_one is None else found_one + 1


def listing() -> list[dict]:
    """The installed voices, without duplicates in the same engine: [{"nome": ..., "lingua": "410",
    "famiglia": "onecore"}]. Empty if it cannot be done."""
    import winreg

    views, out = set(), []
    for n, (root, path) in enumerate(CATEGORIES):
        try:
            key = winreg.OpenKey(getattr(winreg, root), path + r"\Tokens")
        except OSError:
            continue
        with key:
            for i in range(winreg.QueryInfoKey(key)[0]):
                try:
                    registry_key_name = winreg.EnumKey(key, i)
                    with winreg.OpenKey(key, registry_key_name) as voice:
                        name = str(winreg.QueryValueEx(voice, "")[0] or "").strip()
                        language = _attribute(winreg, voice, "Language")
                        vendor = _attribute(winreg, voice, "Vendor")
                except OSError:
                    continue
                family_name = family(n, vendor)
                if name and (family_name, name) not in views:
                    views.add((family_name, name))
                    out.append({"nome": name, "lingua": language.split(";")[0].strip().lower(), "famiglia": family_name})
    return out


def _attribute(winreg, voice, name: str) -> str:
    try:
        with winreg.OpenKey(voice, "Attributes") as attributes:
            return str(winreg.QueryValueEx(attributes, name)[0] or "")
    except OSError:
        return ""


def migrate(spec, installed: list[dict]) -> list[str]:
    """Carries the earlier choices (the "windows" engine and a single voice, lettore.voce_windows) to the engine of the
    chosen voice and its setting. imp: settings.Settings. Returns the keys that changed."""
    old = str(spec.raw_user(OLD) or "").strip()
    engine = str(spec.raw_user("reader.engine") or "").strip().casefold()
    if not old:
        if OLD in spec.user_keys():
            spec.forget(OLD)
        return []
    names = [e["nome"] for e in installed]
    found_one = locate(names, old)
    family_name = installed[found_one].get("famiglia", "onecore") if found_one is not None else "onecore"
    changed_ones = []
    key = FAMILIES[family_name]
    if not spec.raw_user(key):
        spec.set(key, old)
        changed_ones.append(key)
    if engine in ("windows", "sapi", "onecore", "sapi5"):
        spec.set("reader.engine", family_name)
        changed_ones.append("reader.engine")
    spec.forget(OLD)
    return changed_ones


# --- the Piper voices (files in modelli\piper) -------------------------------------------------------

def _labels(all_ones: bool = False) -> dict[str, str]:
    """The catalog voices in Grillo's language (all of them: of all languages), name -> how it reads."""
    from .model_urls import PIPER_CATALOG, ALL_PIPER_VOICES

    voices = ALL_PIPER_VOICES if all_ones else PIPER_CATALOG[profile().code]
    return {voice["nome"]: voice["etichetta"] for voice in voices}


def piper_present(folder) -> list[str]:
    """The names of the Piper voices that are really in a folder: the .onnx files with their configuration."""
    try:
        return sorted(p.name[:-5] for p in folder.glob("*.onnx") if (folder / (p.name + ".json")).is_file())
    except OSError:
        return []


def piper_choices(present_ones: list[str], current: str = "", empty_one: str | None = None) -> list[tuple[str, str]]:
    """The rows of the Piper voice list, as (file name, how it reads): first all those of the
    catalog in their order (those missing on the PC with "to download": they are downloaded by choosing them, see
    download_voices.py), then those added by hand. empty, if present, is the first row and means "no choice" (for the
    reader: the same voice as the assistant). A chosen voice that is not in the catalog and is missing stays at the bottom."""
    labels = _labels()
    lines = [("", empty_one)] if empty_one is not None else []
    lines += [(n, e if n in present_ones else f"{e} {_to_download()}") for n, e in labels.items()]
    lines += [(n, n) for n in sorted(set(present_ones) - set(labels), key=str.casefold)]
    if current and current not in present_ones and current not in labels:
        lines.append((current, _("{voice} (not installed)").format(voice=current)))
    return lines


def piper_index(lines: list[tuple[str, str]], current: str) -> int:
    return next((i for i, (value, __) in enumerate(lines) if value == current), 0)


def package_piper(choices) -> list[str]:
    """The Piper voices to put in the package: all those of the catalog, of all languages, in their order,
    plus those chosen in the settings of whoever builds the package (a voice added by hand)."""
    note = list(_labels(all_ones=True))
    return note + sorted(n for n in set(choices) if n and n not in note)
