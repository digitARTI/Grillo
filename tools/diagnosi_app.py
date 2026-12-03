# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Diagnosi sul PC di prova: che cosa riceve il lettore da un'applicazione che «non si legge».

    tools\\diagnosi.bat                      (doppio clic; trova da solo il Python di Grillo)
    python tools\\diagnosi_app.py [--secondi 120] [--testi] [--grillo CARTELLA]

Si lancia con Grillo aperto, come durante il test. Al primo segnale acustico si passa da
un'applicazione all'altra (desktop, WhatsApp, Sonarpad): su ognuna si preme qualche Tab o
freccia e si resta finché non suonano due bip. Tre bip: finito.

Per ogni finestra nuova scrive: processo, permessi, finestre figlie, l'elemento con il focus
(con gli errori che il lettore di solito non registra), i suoi contenitori, l'albero degli
elementi e che cosa troverebbe Grillo+B; lo fa due volte, a distanza di qualche secondo, per
vedere se l'applicazione espone il contenuto in ritardo. Intanto registra gli eventi di
Windows (quelli che Grillo ascolta), quelli del focus di UI Automation (che non ascolta) e gli
annunci, dicendo quali il lettore butterebbe via.

I testi dello schermo sono mascherati (resta solo la lunghezza): con --testi si vedono, e
allora conviene usare chat e documenti di prova. La tastiera non viene registrata.

Attenzione: anche questo script interroga le applicazioni con UI Automation, e alcune
(quelle basate su Chromium) accendono l'accessibilità proprio quando qualcuno le interroga.
"""

import argparse
import ctypes
import datetime as dt
import os
import sys
import tempfile
import threading
import time
import traceback
from collections import Counter
from ctypes import wintypes
from pathlib import Path

ATTESA_PRIMA = 1.0    # secondi dopo il cambio di finestra: la prima lettura
ATTESA_SECONDA = 5.0  # secondi tra la prima e la seconda lettura
MASSIMO_ALBERO = 500  # elementi dell'albero scritti al massimo
TEMPO_ALBERO = 15.0   # secondi al massimo per percorrere l'albero
FRAMEWORK = 30024     # proprietà UIA «FrameworkId»: Win32, WPF, XAML, Chrome...


# --- parti senza Windows (si provano ovunque) ---------------------------------------------

def maschera(testo, testi: bool) -> str:
    """Un testo letto dallo schermo: com'è con --testi, se no solo quanto è lungo."""
    testo = " ".join(str(testo or "").split())
    if not testo:
        return ""
    if testi:
        return testo[:200]
    return f"<{len(testo)} caratteri>"


def copia_mascherata(d: dict, testi: bool) -> dict:
    """La descrizione di un elemento con nome, valore e aiuto mascherati: serve a far dire a
    lettore.frase la stessa frase che direbbe Grillo, senza i contenuti."""
    out = dict(d)
    for chiave in ("nome", "valore", "aiuto"):
        if out.get(chiave):
            out[chiave] = maschera(out[chiave], testi)
    return out


def dette_da_grillo_b(elementi: list[dict], contenitori: set, nome_di) -> list[dict]:
    """Gli elementi che Grillo+B pronuncerebbe (vedi lettore.leggi_finestra)."""
    return [d for d in elementi if nome_di(d) and d.get("tipo") not in contenitori]


def esito_annuncio(pid: int, pid_davanti: int) -> str:
    """La stessa regola di lettore._annuncio."""
    if pid and pid != pid_davanti:
        return f"SCARTATO da Grillo (processo {pid}, in primo piano c'è {pid_davanti})"
    return "accettato da Grillo"


# --- Windows ------------------------------------------------------------------------------

class Diario:
    def __init__(self, percorso: Path):
        self.percorso = percorso
        self._f = open(percorso, "w", encoding="utf-8")
        self._blocco = threading.Lock()  # scrivono anche i thread degli eventi
        self._inizio = time.perf_counter()

    def __call__(self, testo: str = "") -> None:
        with self._blocco:
            self._f.write(f"{time.perf_counter() - self._inizio:7.2f}  {testo}\n")
            self._f.flush()  # se lo script si blocca su un'app che non risponde, il resto c'è


def prova(diario, cosa: str, funzione) -> None:
    """Un pezzo di diagnosi che fallisce si annota e non ferma il resto."""
    try:
        funzione()
    except Exception:
        diario(f"ERRORE in «{cosa}»: " + traceback.format_exc(limit=4).strip().replace("\n", " | "))


class Windows:
    """Le poche chiamate a Windows che servono, con i tipi dichiarati (a 64 bit servono)."""

    def __init__(self):
        self.user32 = ctypes.WinDLL("user32", use_last_error=True)
        self.kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        self.advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
        self.user32.GetForegroundWindow.restype = wintypes.HWND
        self.user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
        self.user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
        self.user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
        self.user32.IsWindowVisible.argtypes = [wintypes.HWND]
        self.kernel32.OpenProcess.restype = ctypes.c_void_p
        self.kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        self.kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
        self.kernel32.GetCurrentProcess.restype = ctypes.c_void_p
        self.kernel32.QueryFullProcessImageNameW.argtypes = [ctypes.c_void_p, wintypes.DWORD, wintypes.LPWSTR,
                                                             ctypes.POINTER(wintypes.DWORD)]
        self.advapi32.OpenProcessToken.argtypes = [ctypes.c_void_p, wintypes.DWORD,
                                                   ctypes.POINTER(ctypes.c_void_p)]
        self.advapi32.GetTokenInformation.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p,
                                                      wintypes.DWORD, ctypes.POINTER(wintypes.DWORD)]

    def davanti(self) -> int:
        return self.user32.GetForegroundWindow() or 0

    def pid(self, hwnd: int) -> int:
        n = wintypes.DWORD()
        self.user32.GetWindowThreadProcessId(hwnd, ctypes.byref(n))
        return n.value

    def titolo(self, hwnd: int) -> str:
        buf = ctypes.create_unicode_buffer(512)
        self.user32.GetWindowTextW(hwnd, buf, 512)
        return buf.value

    def classe(self, hwnd: int) -> str:
        buf = ctypes.create_unicode_buffer(256)
        self.user32.GetClassNameW(hwnd, buf, 256)
        return buf.value

    def programma(self, pid: int) -> str:
        h = self.kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return f"? (errore {ctypes.get_last_error()})"
        try:
            buf, n = ctypes.create_unicode_buffer(1024), wintypes.DWORD(1024)
            if self.kernel32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(n)):
                return os.path.basename(buf.value)
            return "?"
        finally:
            self.kernel32.CloseHandle(h)

    def elevato(self, pid: int | None = None) -> str:
        """Se un processo gira come amministratore (pid None: questo script)."""
        h = self.kernel32.GetCurrentProcess() if pid is None else self.kernel32.OpenProcess(0x1000, False, pid)
        if not h:
            return f"non verificabile (errore {ctypes.get_last_error()})"
        token = ctypes.c_void_p()
        try:
            if not self.advapi32.OpenProcessToken(h, 0x0008, ctypes.byref(token)):  # TOKEN_QUERY
                return f"non verificabile (errore {ctypes.get_last_error()}): forse è amministratore"
            valore, n = wintypes.DWORD(), wintypes.DWORD()
            if not self.advapi32.GetTokenInformation(token, 20, ctypes.byref(valore), 4, ctypes.byref(n)):
                return f"non verificabile (errore {ctypes.get_last_error()})"
            return "SÌ, amministratore" if valore.value else "no"
        finally:
            if token:
                self.kernel32.CloseHandle(token)
            if pid is not None:
                self.kernel32.CloseHandle(h)

    def figlie(self, hwnd: int) -> list[int]:
        trovate: list[int] = []
        tipo = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

        def una(figlia, _):
            trovate.append(figlia)
            return len(trovate) < 200

        self.user32.EnumChildWindows.argtypes = [wintypes.HWND, tipo, wintypes.LPARAM]
        self.user32.EnumChildWindows(hwnd, tipo(una), 0)
        return trovate

    def lettore_dichiarato(self) -> bool:
        acceso = wintypes.BOOL()
        self.user32.SystemParametersInfoW(0x0046, 0, ctypes.byref(acceso), 0)  # SPI_GETSCREENREADER
        return bool(acceso.value)


_EVENTI = {0x0003: "finestra in primo piano", 0x0004: "inizio barra dei menu", 0x0006: "apertura menu",
           0x0010: "apertura finestra di dialogo", 0x8005: "focus"}
_CAMBI = {0x8006: "selezione", 0x8007: "selezione aggiunta", 0x8008: "selezione tolta", 0x800A: "stato",
          0x800C: "nome", 0x800E: "valore", 0x8014: "selezione di testo"}


def ascolta_winevent(w: Windows, diario, cambi: Counter) -> None:
    """Gli eventi classici di Windows. I primi si scrivono uno per uno; i «cambi», che arrivano a
    raffica, si contano soltanto, per processo."""
    pronto = threading.Event()
    tipo_proc = ctypes.WINFUNCTYPE(None, wintypes.HANDLE, wintypes.DWORD, wintypes.HWND, wintypes.LONG,
                                   wintypes.LONG, wintypes.DWORD, wintypes.DWORD)

    def gira() -> None:
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        user32.SetWinEventHook.restype = ctypes.c_void_p

        def evento(hook, tipo, hwnd, oggetto, figlio, thread, ms):
            try:
                if tipo in _EVENTI:
                    pid = w.pid(hwnd)
                    diario(f"[WinEvent] {_EVENTI[tipo]}: {w.programma(pid)} ({pid}), classe {w.classe(hwnd)}")
                elif tipo in _CAMBI:
                    cambi[(w.programma(w.pid(hwnd)), _CAMBI[tipo])] += 1
            except Exception as e:
                diario(f"[WinEvent] non letto: {e}")

        proc = tipo_proc(evento)
        ganci = [user32.SetWinEventHook(a, b, None, proc, 0, 0, 2)  # 2: non gli eventi di questo processo
                 for a, b in ((0x0003, 0x0010), (0x8005, 0x8014))]
        diario("WinEvent agganciati" if all(ganci) else f"WinEvent NON agganciati ({ctypes.get_last_error()})")
        pronto.set()
        msg = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))

    threading.Thread(target=gira, daemon=True).start()
    pronto.wait(5)


def ascolta_focus_uia(w: Windows, eventi, diario):
    """Gli eventi del focus di UI Automation: Grillo non li ascolta. Se qui arrivano e tra i
    WinEvent no, quell'applicazione sposta il focus senza che il lettore lo sappia."""
    import comtypes
    from comtypes.gen import UIAutomationClient as U

    class Focus(comtypes.COMObject):
        _com_interfaces_ = [U.IUIAutomationFocusChangedEventHandler]

        def HandleFocusChangedEvent(self, sender):
            try:
                pid = int(sender.CachedProcessId or 0)
                diario(f"[focus UIA] {w.programma(pid)} ({pid}), tipo {sender.CachedControlType}, "
                       f"classe {sender.CachedClassName}")
            except Exception as e:
                diario(f"[focus UIA] non letto: {e}")
            return 0

    gestore = Focus()
    eventi.uia().AddFocusChangedEventHandler(eventi.cache(), gestore)
    return gestore  # va tenuto in vita da chi chiama


def riga_elemento(d: dict, lettore, testi: bool) -> str:
    """Un elemento in una riga: la frase di Grillo e i dati che spiegano perché è quella."""
    return (f"«{lettore.frase(copia_mascherata(d, testi))}»  [tipo {d.get('tipo')} {d.get('tipo_locale') or ''}, "
            f"classe {d.get('classe') or '-'}, processo {d.get('pid')}"
            + (f", aiuto «{maschera(d.get('aiuto'), testi)}»" if d.get("aiuto") else "") + "]")


def diagnosi_focus(w: Windows, eventi, lettore, diario, testi: bool) -> None:
    # Non eventi.focus_ora(): quella ingoia l'errore, che qui è proprio quello che serve.
    try:
        el = eventi.uia().GetFocusedElementBuildCache(eventi.cache())
    except Exception as e:
        diario(f"Focus: ERRORE, Grillo resterebbe muto: {e!r}")
        return
    if not el:
        diario("Focus: nessun elemento, Grillo resterebbe muto")
        return
    d = eventi.descrivi(el)
    diario("Focus: " + riga_elemento(d, lettore, testi))
    prova(diario, "framework del focus",
          lambda: diario(f"  framework: {el.GetCurrentPropertyValue(FRAMEWORK) or '-'}"))
    scrivibile = d.get("tipo") in lettore._SCRIVIBILI
    diario(f"  Grillo lo considera un testo da leggere con le frecce: {'sì' if scrivibile else 'NO'}")

    def testo() -> None:
        _, qui = eventi._testo_del_focus()
        if qui is None:
            diario("  testo al cursore: NON esposto (niente TextPattern o niente cursore): frecce mute")
            return
        zona = qui.Clone()
        zona.ExpandToEnclosingUnit(eventi.RIGA)
        diario(f"  testo al cursore: esposto, riga «{maschera(zona.GetText(2000), testi)}»")

    try:
        testo()
    except Exception as e:
        diario(f"  testo al cursore: ERRORE, frecce mute: {e!r}")

    def contenitori() -> None:
        qui, catena = el, []
        for _ in range(15):
            qui = eventi.cammina(qui, "su")
            if qui is None:
                break
            catena.append(riga_elemento(eventi.descrivi(qui), lettore, testi))
        diario(f"  contenitori, dal più vicino ({len(catena)}):")
        for c in catena:
            diario("    " + c)

    prova(diario, "contenitori del focus", contenitori)


def diagnosi_albero(w: Windows, eventi, lettore, diario, hwnd: int, testi: bool, scrivi: bool) -> int:
    """Percorre l'albero degli elementi della finestra. Ritorna quanti ne ha trovati."""
    u = eventi.uia()
    radice = u.ElementFromHandle(hwnd)
    camminatore, cache = u.ControlViewWalker, eventi.cache()
    tipi, processi, quanti, fine = Counter(), Counter(), 0, time.monotonic() + TEMPO_ALBERO
    pila = [(camminatore.GetFirstChildElementBuildCache(radice, cache), 1)]
    while pila and quanti < MASSIMO_ALBERO and time.monotonic() < fine:
        el, livello = pila.pop()
        if not el:
            continue
        d = eventi.descrivi(el)
        quanti += 1
        tipi[d.get("tipo")] += 1
        processi[d.get("pid")] += 1
        if scrivi:
            diario("  " * min(livello, 20) + riga_elemento(d, lettore, testi))
        # Prima il fratello e poi il figlio: la pila restituisce il figlio per primo.
        pila.append((camminatore.GetNextSiblingElementBuildCache(el, cache), livello))
        pila.append((camminatore.GetFirstChildElementBuildCache(el, cache), livello + 1))
    interrotto = " (interrotto: ce ne sono altri)" if any(el for el, _ in pila) else ""
    diario(f"Albero: {quanti} elementi{interrotto}; per tipo {dict(tipi)}; per processo "
           + str({f"{w.programma(p)} ({p})": n for p, n in processi.items() if p}))
    return quanti


def diagnosi_grillo_b(eventi, lettore, poco: int, diario, hwnd: int, testi: bool) -> None:
    dette = dette_da_grillo_b(eventi.discendenti(hwnd), lettore._CONTENITORI,
                              lambda d: d.get("nome") or lettore.ETICHETTE.nome(d))
    # leggi_finestra non ripete due frasi uguali di fila
    frasi = [lettore.frase(d) for d in dette]
    quante = sum(1 for i, f in enumerate(frasi) if i == 0 or f != frasi[i - 1])
    diario(f"Grillo+B direbbe {quante} elementi; la lettura dai pixel partirebbe da sola: "
           f"{'sì' if quante < poco else 'NO'} (soglia: meno di {poco})")
    for d in dette[:15]:
        diario("    " + riga_elemento(d, lettore, testi))


def diagnosi_finestra(w: Windows, eventi, lettore, poco: int, diario, hwnd: int, testi: bool) -> None:
    pid = w.pid(hwnd)
    diario("")
    diario("=" * 70)
    diario(f"FINESTRA: {w.programma(pid)} (processo {pid}), classe {w.classe(hwnd)}, "
           f"titolo «{maschera(w.titolo(hwnd), testi)}»")
    diario(f"Avviata come amministratore: {w.elevato(pid)}")

    def figlie() -> None:
        gruppi = Counter((w.classe(f), w.programma(w.pid(f)), w.pid(f), bool(w.user32.IsWindowVisible(f)))
                         for f in w.figlie(hwnd))
        diario(f"Finestre figlie ({sum(gruppi.values())}):")
        for (classe, programma, p, visibile), n in gruppi.items():
            diario(f"    {n} x {classe}, {programma} ({p}){'' if visibile else ', nascosta'}")

    prova(diario, "finestre figlie", figlie)
    conte = []
    for passata in (1, 2):
        time.sleep(ATTESA_PRIMA if passata == 1 else ATTESA_SECONDA)
        if w.davanti() != hwnd:
            diario(f"La finestra è cambiata prima della lettura {passata}: resta più a lungo su ogni app")
            return
        diario(f"--- lettura {passata} ---")
        prova(diario, "focus", lambda: diagnosi_focus(w, eventi, lettore, diario, testi))
        prova(diario, "albero", lambda: conte.append(
            diagnosi_albero(w, eventi, lettore, diario, hwnd, testi, scrivi=passata == 2)))
        prova(diario, "Grillo+B", lambda: diagnosi_grillo_b(eventi, lettore, poco, diario, hwnd, testi))
    if len(conte) == 2 and conte[1] > conte[0]:
        diario(f"L'albero è CRESCIUTO tra le due letture ({conte[0]} -> {conte[1]}): contenuto esposto in ritardo")


def cartella_di_grillo(indicata: str | None) -> Path:
    candidate = [Path(indicata)] if indicata else [Path(__file__).resolve().parent.parent,
                                                   Path(os.environ.get("LOCALAPPDATA", "")) / "Grillo"]
    for c in candidate:
        if (c / "grillo" / "lettore.py").is_file():
            return c
    sys.exit("Non trovo il codice di Grillo. Indica la cartella con --grillo.")


def percorso_del_diario() -> Path:
    nome = f"diagnosi-{dt.datetime.now():%Y%m%d-%H%M%S}.txt"
    qui = Path(__file__).resolve().parent / nome
    try:
        qui.touch()
        return qui
    except OSError:
        return Path(tempfile.gettempdir()) / nome


def bip(volte: int) -> None:
    import winsound

    for _ in range(volte):
        winsound.Beep(880, 150)
        time.sleep(0.1)


def main() -> None:
    parser = argparse.ArgumentParser(description="Diagnosi delle applicazioni che Grillo non legge.")
    parser.add_argument("--secondi", type=int, default=120, help="durata della registrazione")
    parser.add_argument("--testi", action="store_true", help="scrive i testi dello schermo invece di mascherarli")
    parser.add_argument("--grillo", help="la cartella di Grillo (quella che contiene «grillo»)")
    args = parser.parse_args()
    if sys.platform != "win32":
        sys.exit("Questa diagnosi gira solo su Windows.")
    radice = cartella_di_grillo(args.grillo)
    sys.path.insert(0, str(radice))
    from grillo import eventi  # per primo: imposta COM multithread, come nel lettore
    from grillo import capire, lettore

    w = Windows()
    diario = Diario(percorso_del_diario())
    diario(f"Diagnosi del {dt.datetime.now():%d/%m/%Y %H:%M}, Windows {sys.getwindowsversion().build}, "
           f"Grillo in {radice}, testi {'visibili' if args.testi else 'mascherati'}")
    diario(f"Windows sa che c'è un lettore di schermo: {'sì' if w.lettore_dichiarato() else 'NO'}")
    diario(f"Questo script è amministratore: {w.elevato()}")
    eventi.uia()
    cambi: Counter = Counter()
    ascolta_winevent(w, diario, cambi)
    tenuti = []
    prova(diario, "eventi del focus UIA", lambda: tenuti.append(ascolta_focus_uia(w, eventi, diario)))

    def annuncio(testo: str, pid: int, t: float) -> None:
        davanti = w.pid(w.davanti())
        diario(f"[annuncio] «{maschera(testo, args.testi)}» da {w.programma(pid) if pid else 'Windows'}: "
               f"{esito_annuncio(pid, davanti)}")

    annunci = eventi.Annunci(annuncio)
    annunci.pronto.wait(10)

    partenza = w.davanti()  # la finestra da cui si è lanciato lo script non interessa
    print(f"Registro per {args.secondi} secondi. Dopo il bip passa al desktop, poi alle applicazioni "
          "da provare. Su ognuna premi qualche Tab o freccia e aspetta due bip. Tre bip: finito.")
    bip(1)
    fatte: set[int] = set()
    fine = time.monotonic() + args.secondi
    try:
        while time.monotonic() < fine:
            hwnd = w.davanti()
            if hwnd and hwnd != partenza and hwnd not in fatte:
                fatte.add(hwnd)
                prova(diario, "finestra", lambda: diagnosi_finestra(w, eventi, lettore, capire.POCO, diario,
                                                                    hwnd, args.testi))
                bip(2)
            time.sleep(0.3)
    except KeyboardInterrupt:
        diario("Interrotto da tastiera")
    diario("")
    diario(f"Finestre esaminate: {len(fatte)}")
    diario("Eventi di cambiamento contati (programma, tipo): numero")
    for (programma, tipo), n in sorted(cambi.copy().items()):
        diario(f"    {programma}, {tipo}: {n}")
    bip(3)
    print(f"Finito. Il risultato è nel file: {diario.percorso}")


if __name__ == "__main__":
    main()
