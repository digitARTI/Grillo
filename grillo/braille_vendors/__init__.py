# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""I driver delle barre braille con il protocollo del produttore. SPERIMENTALI: portati da NVDA senza una
barra vera per provarli. Si accendono con l'impostazione «braille.manufacturer_drivers» e scrivono tutto in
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

MODULES = ("handytech", "eurobraille", "baum", "brailliant")


def driver() -> list:
    """I moduli che si caricano: uno rotto non ferma gli altri."""
    out = []
    for name in MODULES:
        try:
            out.append(importlib.import_module(f"{__name__}.{name}"))
        except Exception:
            log.exception("Driver %s non caricato", name)
    return out


# Chip USB-seriale generici: Help Tech li usa, ma stanno anche in tante altre schede (Arduino, ESP32, anche la
# scheda di Grillo), che aprire la porta e mandarle i comandi di una barra farebbe ripartire. Non si cercano da
# soli: le barre su questi chip vanno scelte a mano (non ancora possibile).
GENERIC = {("seriale", 0x0403, 0x6001)}


def for_device(found_item, app_modules: list) -> list:
    """I moduli che riconoscono questo dispositivo: dal nome Bluetooth (NOMI_BLUETOOTH, i prefissi di NVDA) per
    una porta Bluetooth, da VID, PID e tipo per l'USB. I chip generici mai."""
    if getattr(found_item, "bluetooth", False):
        name = found_item.name or ""
        return [m for m in app_modules if name and any(name.startswith(p) for p in getattr(m, "BLUETOOTH_NAMES", ()))]
    key = (found_item.kind, found_item.vid, found_item.pid)
    if key in GENERIC:
        return []
    return [m for m in app_modules if key in set(getattr(m, "DEVICES", ()))]
