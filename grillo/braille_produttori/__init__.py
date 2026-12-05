# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""I driver delle barre braille con il protocollo del produttore. SPERIMENTALI: portati da NVDA senza una
barra vera per provarli. Si accendono con l'impostazione «braille.produttori» e scrivono tutto in
logs/braille.log.

Ogni modulo ha:
- NOME: la famiglia, per il diario;
- DISPOSITIVI: elenco di (tipo, vid, pid), tipo «hid» o «seriale», come in NVDA (registerAutomaticDetection);
- Driver(trovato, su_gesto, su_persa, lampeggia): una braille_io.DriverBarra. Solleva un'eccezione se il
  dispositivo non risponde come una barra di quella famiglia.

I gesti usano i nomi comuni di braille_hid.NOMI dove il tasto fa la stessa cosa (avanti, indietro,
bilanciere_su e _giu, joystick_*, punto1-8, spazio) e i tasti di instradamento come celle; gli altri tasti
hanno il nome del produttore, e finiscono nel diario come «senza comando».
"""

import importlib
import logging

log = logging.getLogger("grillo.barra")

MODULI = ("handytech", "eurobraille", "baum", "brailliant")


def driver() -> list:
    """I moduli che si caricano: uno rotto non ferma gli altri."""
    out = []
    for nome in MODULI:
        try:
            out.append(importlib.import_module(f"{__name__}.{nome}"))
        except Exception:
            log.exception("Driver %s non caricato", nome)
    return out


# Chip USB-seriale generici: Help Tech li usa, ma stanno anche in tante altre schede (Arduino, ESP32, anche la
# scheda di Grillo), che aprire la porta e mandarle i comandi di una barra farebbe ripartire. Non si cercano da
# soli: le barre su questi chip vanno scelte a mano (non ancora possibile).
GENERICI = {("seriale", 0x0403, 0x6001)}


def per(trovato, moduli: list) -> list:
    """I moduli che riconoscono questo dispositivo: dal nome Bluetooth (NOMI_BLUETOOTH, i prefissi di NVDA) per
    una porta Bluetooth, da VID, PID e tipo per l'USB. I chip generici mai."""
    if getattr(trovato, "bluetooth", False):
        nome = trovato.nome or ""
        return [m for m in moduli if nome and any(nome.startswith(p) for p in getattr(m, "NOMI_BLUETOOTH", ()))]
    chiave = (trovato.tipo, trovato.vid, trovato.pid)
    if chiave in GENERICI:
        return []
    return [m for m in moduli if chiave in set(getattr(m, "DISPOSITIVI", ()))]
