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
CATEGORIE = (("HKEY_LOCAL_MACHINE", r"SOFTWARE\Microsoft\Speech_OneCore\Voices"),
             ("HKEY_LOCAL_MACHINE", r"SOFTWARE\Microsoft\Speech\Voices"),
             ("HKEY_CURRENT_USER", r"SOFTWARE\Microsoft\Speech\Voices"))
# I motori del lettore che usano le voci di Windows, con l'impostazione della loro voce.
FAMIGLIE = {"onecore": "lettore.voce_onecore", "sapi5": "lettore.voce_sapi5", "sapi5_altre": "lettore.voce_sapi5_altre"}
VECCHIA = "lettore.voce_windows"  # fino alla 0.1.9: una voce sola, di qualunque famiglia


def _predefinita() -> tuple[str, str]:
    return ("", _("Default: the first voice in your language"))


def _da_scaricare() -> str:
    return _("(to download)")  # una voce Piper del catalogo che non c'è ancora sul PC


def __getattr__(nome: str):
    """PREDEFINITA e DA_SCARICARE sono testi detti: si fanno quando servono, nella lingua di Grillo."""
    if nome == "PREDEFINITA":
        return _predefinita()
    if nome == "DA_SCARICARE":
        return _da_scaricare()
    raise AttributeError(f"module {__name__!r} has no attribute {nome!r}")


# Le voci di Kokoro (la voce dell'assistente) che Grillo propone, con il nome che si legge: quelle della
# lingua di Grillo le dice voci_kokoro().
VOCI_KOKORO = (("if_sara", "Sara"), ("im_nicola", "Nicola"), ("af_heart", "Heart"), ("am_michael", "Michael"))


def voci_kokoro() -> list[tuple[str, str]]:
    """Le voci Kokoro della lingua di Grillo, come (valore da salvare, come si legge), la predefinita prima."""
    nomi = dict(VOCI_KOKORO)
    return [(v, nomi.get(v, v)) for v in profile().kokoro_voices]


def famiglia(categoria: int, produttore: str = "") -> str:
    """A quale motore appartiene una voce: dalla categoria del registro (indice in CATEGORIE) e dal
    produttore (l'attributo Vendor). Le SAPI5 di Microsoft sono di Windows, le altre personalizzate."""
    if categoria == 0:
        return "onecore"
    return "sapi5" if (produttore or "").strip().casefold() == "microsoft" else "sapi5_altre"


def trova(nomi: list[str], voluta: str) -> int | None:
    """La posizione della voce voluta tra i nomi: quella con il nome uguale, se no la prima che lo
    contiene (voluta può essere un pezzo del nome, come «Elsa»). None se non c'è o non è indicata."""
    voluta = " ".join((voluta or "").split()).casefold()
    if not voluta:
        return None
    piegati = [" ".join(n.split()).casefold() for n in nomi]
    if voluta in piegati:
        return piegati.index(voluta)
    return next((i for i, n in enumerate(piegati) if voluta in n), None)


def scelte(voci: list[dict], attuale: str = "", famiglia: str | None = None) -> list[tuple[str, str]]:
    """Le righe dell'elenco, come (valore da salvare, come si legge): la predefinita, le voci italiane,
    le altre in ordine alfabetico. famiglia: solo le voci di quel motore. Una voce salvata che non c'è
    più resta in fondo, per non perderla."""
    if famiglia is not None:
        voci = [e for e in voci if e.get("famiglia") == famiglia]
    nomi = sorted({e["nome"] for e in voci if e.get("nome")}, key=str.casefold)
    italiane = {e["nome"] for e in voci if is_voice_language(str(e.get("lingua") or "").lower())}  # della lingua
    ordinati = [n for n in nomi if n in italiane] + [n for n in nomi if n not in italiane]
    righe = [_predefinita()] + [(n, n) for n in ordinati]
    if attuale and trova(ordinati, attuale) is None:
        righe.append((attuale, _("{voice} (not found)").format(voice=attuale)))
    return righe


def indice(righe: list[tuple[str, str]], attuale: str) -> int:
    """La riga che corrisponde al valore salvato (che può essere un pezzo del nome)."""
    if not attuale:
        return 0
    trovata = trova([valore for valore, __ in righe[1:]], attuale)
    return 0 if trovata is None else trovata + 1


def elenco() -> list[dict]:
    """Le voci installate, senza doppioni nello stesso motore: [{"nome": ..., "lingua": "410",
    "famiglia": "onecore"}]. Vuoto se non si riesce."""
    import winreg

    viste, out = set(), []
    for n, (radice, percorso) in enumerate(CATEGORIE):
        try:
            chiave = winreg.OpenKey(getattr(winreg, radice), percorso + r"\Tokens")
        except OSError:
            continue
        with chiave:
            for i in range(winreg.QueryInfoKey(chiave)[0]):
                try:
                    nome_chiave = winreg.EnumKey(chiave, i)
                    with winreg.OpenKey(chiave, nome_chiave) as voce:
                        nome = str(winreg.QueryValueEx(voce, "")[0] or "").strip()
                        lingua = _attributo(winreg, voce, "Language")
                        produttore = _attributo(winreg, voce, "Vendor")
                except OSError:
                    continue
                fam = famiglia(n, produttore)
                if nome and (fam, nome) not in viste:
                    viste.add((fam, nome))
                    out.append({"nome": nome, "lingua": lingua.split(";")[0].strip().lower(), "famiglia": fam})
    return out


def _attributo(winreg, voce, nome: str) -> str:
    try:
        with winreg.OpenKey(voce, "Attributes") as attributi:
            return str(winreg.QueryValueEx(attributi, nome)[0] or "")
    except OSError:
        return ""


def migra(imp, installate: list[dict]) -> list[str]:
    """Porta le scelte di prima (motore «windows» e una voce sola, lettore.voce_windows) nel motore della
    voce scelta e nella sua impostazione. imp: impostazioni.Impostazioni. Restituisce le chiavi cambiate."""
    vecchia = str(imp.utente_grezzo(VECCHIA) or "").strip()
    motore = str(imp.utente_grezzo("lettore.motore") or "").strip().casefold()
    if not vecchia:
        if VECCHIA in imp.chiavi_utente():
            imp.dimentica(VECCHIA)
        return []
    nomi = [e["nome"] for e in installate]
    trovata = trova(nomi, vecchia)
    fam = installate[trovata].get("famiglia", "onecore") if trovata is not None else "onecore"
    cambiate = []
    chiave = FAMIGLIE[fam]
    if not imp.utente_grezzo(chiave):
        imp.imposta(chiave, vecchia)
        cambiate.append(chiave)
    if motore in ("windows", "sapi", "onecore", "sapi5"):
        imp.imposta("lettore.motore", fam)
        cambiate.append("lettore.motore")
    imp.dimentica(VECCHIA)
    return cambiate


# --- le voci Piper (file in modelli\piper) -------------------------------------------------------

def _etichette(tutte: bool = False) -> dict[str, str]:
    """Le voci del catalogo nella lingua di Grillo (tutte: di tutte le lingue), nome -> come si legge."""
    from .url_modelli import CATALOGO_PIPER, TUTTE_LE_VOCI_PIPER

    voci = TUTTE_LE_VOCI_PIPER if tutte else CATALOGO_PIPER[profile().code]
    return {voce["nome"]: voce["etichetta"] for voce in voci}


def piper_presenti(cartella) -> list[str]:
    """I nomi delle voci Piper che ci sono davvero in una cartella: i file .onnx con la loro configurazione."""
    try:
        return sorted(p.name[:-5] for p in cartella.glob("*.onnx") if (cartella / (p.name + ".json")).is_file())
    except OSError:
        return []


def scelte_piper(presenti: list[str], attuale: str = "", vuota: str | None = None) -> list[tuple[str, str]]:
    """Le righe dell'elenco delle voci Piper, come (nome del file, come si legge): prima tutte quelle del
    catalogo nel loro ordine (quelle che mancano sul PC con «da scaricare»: si scaricano scegliendole, vedi
    scarica_voci.py), poi quelle messe a mano. vuota, se c'è, è la prima riga e vale «nessuna scelta» (per il
    lettore: la stessa voce dell'assistente). Una voce scelta che non è nel catalogo e manca resta in fondo."""
    etichette = _etichette()
    righe = [("", vuota)] if vuota is not None else []
    righe += [(n, e if n in presenti else f"{e} {_da_scaricare()}") for n, e in etichette.items()]
    righe += [(n, n) for n in sorted(set(presenti) - set(etichette), key=str.casefold)]
    if attuale and attuale not in presenti and attuale not in etichette:
        righe.append((attuale, _("{voice} (not installed)").format(voice=attuale)))
    return righe


def indice_piper(righe: list[tuple[str, str]], attuale: str) -> int:
    return next((i for i, (valore, __) in enumerate(righe) if valore == attuale), 0)


def piper_del_pacchetto(scelte) -> list[str]:
    """Le voci Piper da mettere nel pacchetto: tutte quelle del catalogo, di tutte le lingue, nel loro ordine,
    più quelle scelte nelle impostazioni di chi costruisce il pacchetto (una voce messa a mano)."""
    note = list(_etichette(tutte=True))
    return note + sorted(n for n in set(scelte) if n and n not in note)
