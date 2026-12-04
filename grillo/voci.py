# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Le voci di Windows che il lettore può usare: quelle moderne (OneCore) e le SAPI5 a 64 bit, comprese
quelle installate da altri programmi e quelle del solo utente.

Servono a scegliere la voce da un elenco invece di scriverne il nome a mano (impostazione
lettore.voce_windows). Le voci SAPI5 a 32 bit non ci sono: Grillo è a 64 bit e non le può caricare.

scelte(), indice() e trova() sono logica pura; elenco() legge il registro di Windows.
"""

PREDEFINITA = ("", "Predefinita: la prima voce italiana")
ITALIANO = "410"
# Dove Windows elenca le voci: lo stesso ordine con cui le cerca parlato.py.
CATEGORIE = (("HKEY_LOCAL_MACHINE", r"SOFTWARE\Microsoft\Speech_OneCore\Voices"),
             ("HKEY_LOCAL_MACHINE", r"SOFTWARE\Microsoft\Speech\Voices"),
             ("HKEY_CURRENT_USER", r"SOFTWARE\Microsoft\Speech\Voices"))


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


def scelte(voci: list[dict], attuale: str = "") -> list[tuple[str, str]]:
    """Le righe dell'elenco, come (valore da salvare, come si legge): la predefinita, le voci italiane,
    le altre in ordine alfabetico. Una voce salvata che non c'è più resta in fondo, per non perderla."""
    nomi = sorted({e["nome"] for e in voci if e.get("nome")}, key=str.casefold)
    italiane = {e["nome"] for e in voci if str(e.get("lingua") or "").lower() == ITALIANO}
    ordinati = [n for n in nomi if n in italiane] + [n for n in nomi if n not in italiane]
    righe = [PREDEFINITA] + [(n, n) for n in ordinati]
    if attuale and trova(ordinati, attuale) is None:
        righe.append((attuale, f"{attuale} (non trovata)"))
    return righe


def indice(righe: list[tuple[str, str]], attuale: str) -> int:
    """La riga che corrisponde al valore salvato (che può essere un pezzo del nome)."""
    if not attuale:
        return 0
    trovata = trova([valore for valore, _ in righe[1:]], attuale)
    return 0 if trovata is None else trovata + 1


def elenco() -> list[dict]:
    """Le voci installate, senza doppioni: [{"nome": ..., "lingua": "410"}]. Vuoto se non si riesce."""
    import winreg

    viste, out = set(), []
    for radice, percorso in CATEGORIE:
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
                        try:
                            with winreg.OpenKey(voce, "Attributes") as attributi:
                                lingua = str(winreg.QueryValueEx(attributi, "Language")[0] or "")
                        except OSError:
                            lingua = ""
                except OSError:
                    continue
                if nome and nome not in viste:
                    viste.add(nome)
                    out.append({"nome": nome, "lingua": lingua.split(";")[0].strip().lower()})
    return out


# --- le voci Piper (file in modelli\piper) -------------------------------------------------------

def _etichette() -> dict[str, str]:
    from .url_modelli import VOCI_PIPER

    return {voce["nome"]: voce["etichetta"] for voce in VOCI_PIPER}


def piper_presenti(cartella) -> list[str]:
    """I nomi delle voci Piper che ci sono davvero in una cartella: i file .onnx con la loro configurazione."""
    try:
        return sorted(p.name[:-5] for p in cartella.glob("*.onnx") if (cartella / (p.name + ".json")).is_file())
    except OSError:
        return []


def scelte_piper(presenti: list[str], attuale: str = "", vuota: str | None = None) -> list[tuple[str, str]]:
    """Le righe dell'elenco delle voci Piper, come (nome del file, come si legge): prima quelle del
    pacchetto nel loro ordine, poi quelle messe a mano. vuota, se c'è, è la prima riga e vale «nessuna
    scelta» (per il lettore: la stessa voce dell'assistente). Una voce scelta che manca resta in fondo."""
    etichette = _etichette()
    note = [n for n in etichette if n in presenti]
    righe = [("", vuota)] if vuota is not None else []
    righe += [(n, etichette[n]) for n in note] + [(n, n) for n in sorted(set(presenti) - set(note), key=str.casefold)]
    if attuale and attuale not in presenti:
        righe.append((attuale, f"{etichette.get(attuale, attuale)} (non installata)"))
    return righe


def indice_piper(righe: list[tuple[str, str]], attuale: str) -> int:
    return next((i for i, (valore, _) in enumerate(righe) if valore == attuale), 0)


def piper_del_pacchetto(scelte) -> list[str]:
    """Le voci Piper da mettere nel pacchetto: tutte quelle del catalogo, nel loro ordine, più quelle
    scelte nelle impostazioni di chi costruisce il pacchetto (una voce messa a mano)."""
    note = list(_etichette())
    return note + sorted(n for n in set(scelte) if n and n not in note)
