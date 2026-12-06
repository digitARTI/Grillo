# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Microfoni e uscite audio: quali mostrare nelle impostazioni e quale aprire.

Windows mostra ogni periferica una volta per ogni API audio (MME, DirectSound, WASAPI, WDM-KS), con
nomi un po' diversi: MME li taglia a 31 caratteri, WDM-KS ne ha di suoi. Elencarle tutte dava a chi
ha molte periferiche liste lunghissime, con lo stesso microfono tre o quattro volte; e il nome di
un microfono presente in più API non si apriva («Multiple input devices found», provato su Reborn
il 6/12/2026).

Versione base (API «auto»): una sola API, WASAPI (nomi interi, una riga per periferica vera), o MME
se WASAPI manca; senza gli alias di sistema («Microsoft Sound Mapper», «Driver primario…») e, per i
microfoni, senza gli ingressi che registrano le casse («Missaggio stereo»).
Versione avanzata: l'API la sceglie l'utente, e si vede tutto quello che quell'API ha.

Si salva il nome della periferica (o un numero, come prima): resolve() lo cerca prima nell'API
scelta, poi nelle altre, così valgono anche i nomi salvati dalle versioni di prima.
"""

import logging
import re
from dataclasses import dataclass

log = logging.getLogger("grillo.audio")

INPUT, OUTPUT = "input", "output"

# La scelta salvata -> il nome dell'API in PortAudio. L'ordine è quello in cui si cerca un nome.
APIS = {"wasapi": "Windows WASAPI", "mme": "MME", "directsound": "Windows DirectSound", "wdmks": "Windows WDM-KS"}
API_CHOICES = ("auto", *APIS)
AUTO_ORDER = ("wasapi", "mme", "directsound")  # WDM-KS mai da sola: apre solo alla frequenza della periferica

# Gli alias di sistema: non sono una periferica, sono «quella predefinita», che c'è già come prima riga.
_ALIAS = re.compile(r"^(microsoft sound mapper|driver primario|primary sound|primärer soundtreiber|"
                    r"pilote de capture audio principal|pilote audio principal|controlador primario)", re.I)
# Gli ingressi che registrano quello che esce dalle casse: non sono microfoni.
_LOOPBACK = re.compile(r"stereo ?mix|missaggio stereo|mezcla estéreo|mixage stéréo|stereomix|what u hear|"
                       r"wave out mix|loopback", re.I)


@dataclass(frozen=True)
class Device:
    index: int     # il numero di PortAudio: vale solo finché non cambiano le periferiche
    name: str
    api: str       # la scelta («wasapi», «mme»…), «» se è un'API che Grillo non conosce
    channels: int  # del verso chiesto (ingresso o uscita)
    rate: int      # la frequenza della periferica


def _query():
    import sounddevice as sd

    return sd.query_devices(), sd.query_hostapis()


def _api_key(name: str) -> str:
    return next((k for k, v in APIS.items() if v == name), "")


def _all(kind: str, query=None) -> list[Device]:
    devices, apis = (query or _query)()
    field = "max_input_channels" if kind == INPUT else "max_output_channels"
    return [Device(i, d["name"], _api_key(apis[d["hostapi"]]["name"]), int(d[field]), int(d["default_samplerate"]))
            for i, d in enumerate(devices) if d[field] > 0]


def auto_api(kind: str, query=None) -> str:
    """L'API della versione base: la prima di AUTO_ORDER che ha periferiche di quel verso."""
    present = {d.api for d in _all(kind, query)}
    return next((a for a in AUTO_ORDER if a in present), "")


def listing(kind: str, api: str = "auto", query=None) -> list[Device]:
    """Le periferiche da mostrare, in ordine di nome. api «auto»: la versione base, pulita;
    un'API scelta: tutto quello che ha, alias e ingressi delle casse compresi."""
    everything = _all(kind, query)
    basic = api not in APIS
    if basic:
        api = auto_api(kind, query)
    found = [d for d in everything if d.api == api]
    if basic:
        found = [d for d in found if not _ALIAS.match(d.name) and not (kind == INPUT and _LOOPBACK.search(d.name))]
    seen, unique = set(), []
    for d in sorted(found, key=lambda d: d.name.casefold()):
        if d.name not in seen:  # due righe con lo stesso nome nella stessa API: la seconda non si sceglierebbe
            seen.add(d.name)
            unique.append(d)
    return unique


def resolve(kind: str, saved: str, api: str = "auto", query=None) -> int | None:
    """Il numero di PortAudio della periferica salvata. None: quella predefinita di Windows (anche
    quando la periferica salvata non c'è più: meglio un microfono che nessuno)."""
    saved = (saved or "").strip()
    chosen = api if api in APIS else ""
    if not saved:
        if chosen:  # la predefinita, ma dell'API scelta
            try:
                __, apis = (query or _query)()
                info = next(a for a in apis if a["name"] == APIS[chosen])
                index = info["default_input_device" if kind == INPUT else "default_output_device"]
                return index if index >= 0 else None
            except Exception:
                return None
        return None
    if saved.isdigit():
        return int(saved)  # come prima: il numero scritto a mano
    everything = _all(kind, query)
    first = chosen or auto_api(kind, query)
    folded = saved.casefold()

    def same(d: Device) -> bool:
        return d.name == saved

    def cut(d: Device) -> bool:  # MME taglia i nomi a 31 caratteri: «Cuffia auricolare con microfono (2- …»
        n = d.name.casefold()
        return len(n) >= 8 and (folded.startswith(n) or n.startswith(folded))

    # Prima l'API scelta (anche con il nome tagliato), poi le altre: così il nome salvato da una
    # versione di prima si apre nell'API che la lista mostra, e la lista lo trova selezionato.
    for group in ([d for d in everything if d.api == first], [d for d in everything if d.api != first]):
        for match in (same, cut):
            if found := next((d for d in group if match(d)), None):
                return found.index
    log.warning("Audio device '%s' not found: using the Windows default", saved)
    return None


def is_wasapi(index: int | None, query=None) -> bool:
    if index is None:
        return False
    try:
        devices, apis = (query or _query)()
        return apis[devices[index]["hostapi"]]["name"] == APIS["wasapi"]
    except Exception:
        return False


def extra_settings(index: int | None):
    """WASAPI condiviso apre solo alla frequenza della periferica: con auto_convert la converte
    Windows (16 kHz per Whisper, 48 kHz per la voce). Provato su Reborn il 6/12/2026."""
    if not is_wasapi(index):
        return None
    import sounddevice as sd

    return sd.WasapiSettings(auto_convert=True)


def input_channels(index: int | None, query=None) -> int:
    """1, tranne con WDM-KS: un microfono stereo aperto a un canale si apre ma non manda niente
    (provato su Reborn il 6/12/2026). Lì i suoi canali, fino a 2; chi registra tiene il primo."""
    try:
        devices, apis = (query or _query)()
        d = devices[index]
        if apis[d["hostapi"]]["name"] == APIS["wdmks"]:
            return max(1, min(2, int(d["max_input_channels"])))
    except Exception:
        pass
    return 1


def device_rate(index: int | None, query=None) -> int:
    try:
        devices, __ = (query or _query)()
        return int(devices[index]["default_samplerate"]) if index is not None else 0
    except Exception:
        return 0
