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
