# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Le voci che il lettore può usare, divise per motore:

- onecore: le voci moderne di Windows (Speech_OneCore);
- sapi5: le voci SAPI5 di Microsoft (quelle «Desktop» di Windows);
- sapi5_altre: le SAPI5 personalizzate, installate da altri programmi (Eloquence, Vocalizer, Acapela...),
  anche quelle del solo utente;
- piper: i file in modelli\\piper (più sotto).

Servono a scegliere la voce da un elenco invece di scriverne il nome a mano (lettore.voce_onecore,
lettore.voce_sapi5, lettore.voce_sapi5_altre). Le voci SAPI5 a 32 bit non ci sono: Grillo è a 64 bit
e non le può caricare.

scelte(), indice(), trova(), famiglia() e migra() sono logica pura; elenco() legge il registro di Windows.
"""

from .i18n import _
from .languages import is_voice_language, profile

# Dove Windows elenca le voci: lo stesso ordine con cui le cerca parlato.py.
CATEGORIES = (("HKEY_LOCAL_MACHINE", r"SOFTWARE\Microsoft\Speech_OneCore\Voices"),
             ("HKEY_LOCAL_MACHINE", r"SOFTWARE\Microsoft\Speech\Voices"),
             ("HKEY_CURRENT_USER", r"SOFTWARE\Microsoft\Speech\Voices"))
# I motori del lettore che usano le voci di Windows, con l'impostazione della loro voce.
FAMILIES = {"onecore": "lettore.voce_onecore", "sapi5": "lettore.voce_sapi5", "sapi5_altre": "lettore.voce_sapi5_altre"}
OLD = "lettore.voce_windows"  # fino alla 0.1.9: una voce sola, di qualunque famiglia


def _default() -> tuple[str, str]:
    return ("", _("Default: the first voice in your language"))


def _to_download() -> str:
    return _("(to download)")  # una voce Piper del catalogo che non c'è ancora sul PC


def __getattr__(name: str):
    """PREDEFINITA e DA_SCARICARE sono testi detti: si fanno quando servono, nella lingua di Grillo."""
    if name == "DEFAULT":
        return _default()
    if name == "DA_SCARICARE":
        return _to_download()
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


# Le voci di Kokoro (la voce dell'assistente) che Grillo propone, con il nome che si legge: quelle della
# lingua di Grillo le dice voci_kokoro().
KOKORO_VOICE_CHOICES = (("if_sara", "Sara"), ("im_nicola", "Nicola"), ("af_heart", "Heart"), ("am_michael", "Michael"))


def kokoro_voices() -> list[tuple[str, str]]:
    """Le voci Kokoro della lingua di Grillo, come (valore da salvare, come si legge), la predefinita prima."""
    names = dict(KOKORO_VOICE_CHOICES)
    return [(v, names.get(v, v)) for v in profile().kokoro_voices]


def family(category: int, vendor: str = "") -> str:
    """A quale motore appartiene una voce: dalla categoria del registro (indice in CATEGORIE) e dal
    produttore (l'attributo Vendor). Le SAPI5 di Microsoft sono di Windows, le altre personalizzate."""
    if category == 0:
        return "onecore"
    return "sapi5" if (vendor or "").strip().casefold() == "microsoft" else "sapi5_altre"


def locate(names: list[str], wanted: str) -> int | None:
    """La posizione della voce voluta tra i nomi: quella con il nome uguale, se no la prima che lo
    contiene (voluta può essere un pezzo del nome, come «Elsa»). None se non c'è o non è indicata."""
    wanted = " ".join((wanted or "").split()).casefold()
    if not wanted:
        return None
    folded = [" ".join(n.split()).casefold() for n in names]
    if wanted in folded:
        return folded.index(wanted)
    return next((i for i, n in enumerate(folded) if wanted in n), None)


def choices(voices: list[dict], current: str = "", family: str | None = None) -> list[tuple[str, str]]:
    """Le righe dell'elenco, come (valore da salvare, come si legge): la predefinita, le voci italiane,
    le altre in ordine alfabetico. famiglia: solo le voci di quel motore. Una voce salvata che non c'è
    più resta in fondo, per non perderla."""
    if family is not None:
        voices = [e for e in voices if e.get("famiglia") == family]
    names = sorted({e["nome"] for e in voices if e.get("nome")}, key=str.casefold)
    italian_ones = {e["nome"] for e in voices if is_voice_language(str(e.get("lingua") or "").lower())}  # della lingua
    ordered = [n for n in names if n in italian_ones] + [n for n in names if n not in italian_ones]
    lines = [_default()] + [(n, n) for n in ordered]
    if current and locate(ordered, current) is None:
        lines.append((current, _("{voice} (not found)").format(voice=current)))
    return lines


def index(lines: list[tuple[str, str]], current: str) -> int:
    """La riga che corrisponde al valore salvato (che può essere un pezzo del nome)."""
    if not current:
        return 0
    found_one = locate([value for value, __ in lines[1:]], current)
    return 0 if found_one is None else found_one + 1


def listing() -> list[dict]:
    """Le voci installate, senza doppioni nello stesso motore: [{"nome": ..., "lingua": "410",
    "famiglia": "onecore"}]. Vuoto se non si riesce."""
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
    """Porta le scelte di prima (motore «windows» e una voce sola, lettore.voce_windows) nel motore della
    voce scelta e nella sua impostazione. imp: impostazioni.Impostazioni. Restituisce le chiavi cambiate."""
    old = str(spec.raw_user(OLD) or "").strip()
    engine = str(spec.raw_user("lettore.motore") or "").strip().casefold()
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
        spec.set("lettore.motore", family_name)
        changed_ones.append("lettore.motore")
    spec.forget(OLD)
    return changed_ones


# --- le voci Piper (file in modelli\piper) -------------------------------------------------------

def _labels(all_ones: bool = False) -> dict[str, str]:
    """Le voci del catalogo nella lingua di Grillo (tutte: di tutte le lingue), nome -> come si legge."""
    from .model_urls import PIPER_CATALOG, ALL_PIPER_VOICES

    voices = ALL_PIPER_VOICES if all_ones else PIPER_CATALOG[profile().code]
    return {voice["nome"]: voice["etichetta"] for voice in voices}


def piper_present(folder) -> list[str]:
    """I nomi delle voci Piper che ci sono davvero in una cartella: i file .onnx con la loro configurazione."""
    try:
        return sorted(p.name[:-5] for p in folder.glob("*.onnx") if (folder / (p.name + ".json")).is_file())
    except OSError:
        return []


def piper_choices(present_ones: list[str], current: str = "", empty_one: str | None = None) -> list[tuple[str, str]]:
    """Le righe dell'elenco delle voci Piper, come (nome del file, come si legge): prima tutte quelle del
    catalogo nel loro ordine (quelle che mancano sul PC con «da scaricare»: si scaricano scegliendole, vedi
    download_voices.py), poi quelle messe a mano. vuota, se c'è, è la prima riga e vale «nessuna scelta» (per il
    lettore: la stessa voce dell'assistente). Una voce scelta che non è nel catalogo e manca resta in fondo."""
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
    """Le voci Piper da mettere nel pacchetto: tutte quelle del catalogo, di tutte le lingue, nel loro ordine,
    più quelle scelte nelle impostazioni di chi costruisce il pacchetto (una voce messa a mano)."""
    note = list(_labels(all_ones=True))
    return note + sorted(n for n in set(choices) if n and n not in note)
