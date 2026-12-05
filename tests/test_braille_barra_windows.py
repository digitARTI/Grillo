# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Prove del braille che servono Windows: liblouis.dll vera, la ricerca dei dispositivi HID, i tasti della
barra nel lettore. Una barra vera non serve: quella si prova a mano (logs/braille.log)."""

import sys
import time
from types import SimpleNamespace

import pytest

from grillo.i18n import _

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="serve Windows")


def test_liblouis_a_6_punti_mette_il_segno_di_maiuscola_e_le_posizioni_tornano():
    from grillo.braille_traduci import Louis

    t = Louis("it-it-comp6")
    assert t.versione.startswith("3.")
    celle, da, a = t("Ciao")
    assert len(celle) == 5                    # il segno di maiuscola prende una cella in più
    assert da == [0, 2, 3, 4]                 # la C è dopo il segno
    assert a[0] == a[1] == 0 and a[2:] == [1, 2, 3]
    assert all(0 <= c <= 0x3F for c in celle)  # 6 punti: niente punti 7 e 8


def test_liblouis_a_8_punti_e_un_carattere_una_cella_come_la_tabella_di_riserva():
    from grillo.braille_traduci import Louis, tabella_8_punti

    t = Louis("it-it-comp8")
    testo = "Grillo 2026, è già qui?"
    celle, da, a = t(testo)
    assert celle == tabella_8_punti(testo)[0]
    assert da == a == list(range(len(testo)))


def test_liblouis_sopporta_i_caratteri_fuori_dal_piano_base_e_il_testo_vuoto():
    from grillo.braille_traduci import Louis

    t = Louis("it-it-comp8")
    celle, da, _ = t("a\U0001F600b")
    assert len(da) == 3 and len(celle) >= 3
    assert t("") == ([], [], [])


def test_si_trovano_i_dispositivi_hid_senza_errori():
    from grillo import braille_hid

    percorsi = braille_hid.percorsi()
    assert isinstance(percorsi, list)
    assert all(p.startswith("\\\\?\\") for p in percorsi)


def test_il_cercatore_parte_e_si_ferma_senza_barra():
    from grillo import braille_hid

    arrivati = []
    c = braille_hid.Cercatore(arrivati.append, ogni=0.2)
    time.sleep(0.6)
    c.ferma()
    # Su questo PC non c'è una barra: niente deve arrivare al lettore, e niente deve cadere.
    assert all(m[0] != "barra" or m[1] is None for m in arrivati)


@pytest.fixture
def con_barra(lettore_finto, display_finto, monkeypatch):
    from grillo import braille
    from grillo.braille_hid import Gesto

    l = lettore_finto
    l.braille = braille.Braille(display_finto)
    frecce = []
    monkeypatch.setattr(type(l), "_rotore_freccia", lambda self, vk, ctrl: frecce.append(vk))
    monkeypatch.setattr(type(l), "contesto_rotore", lambda self: "testo")
    l._ultimo, l._riga, l._parola, l._leggi = {"tipo": 50004}, None, "", None
    return l, display_finto, frecce, Gesto


def test_avanti_e_indietro_scorrono_la_barra(con_barra):
    l, display, frecce, Gesto = con_barra
    l.braille.elemento([("nome", "a" * 30), ("ruolo", "pulsante")])
    l._barra_tasti(Gesto(frozenset({"avanti"})), time.perf_counter())
    assert display.cursore is None and frecce == []
    l._barra_tasti(Gesto(frozenset({"indietro"})), time.perf_counter())
    assert frecce == []


def test_in_fondo_alla_riga_avanti_va_alla_riga_dopo(con_barra, monkeypatch):
    l, display, frecce, Gesto = con_barra
    monkeypatch.setattr(type(l), "_piu_righe", lambda self, quando: True)
    l._riga = ("ciao", 1)
    l._riga_al_braille()
    l._barra_tasti(Gesto(frozenset({"avanti"})), time.perf_counter())
    assert frecce == [0x28, 0x24]   # giù e Inizio


def test_un_tasto_di_instradamento_porta_il_cursore_su_quel_carattere(con_barra):
    l, display, frecce, Gesto = con_barra
    l._riga = ("ciao mondo", 2)
    l._riga_al_braille()
    l._barra_tasti(Gesto(frozenset(), (7,)), time.perf_counter())
    assert frecce == [0x27] * 5
    frecce.clear()
    l._riga = ("ciao mondo", 7)
    l._riga_al_braille()
    l._barra_tasti(Gesto(frozenset(), (0,)), time.perf_counter())
    assert frecce == [0x25] * 7


def test_un_tasto_di_instradamento_su_un_messaggio_lo_chiude_e_basta(con_barra):
    l, display, frecce, Gesto = con_barra
    l._riga = ("ciao", 0)
    l._riga_al_braille()
    l.braille.messaggio("Salvato", time.perf_counter())
    l._barra_tasti(Gesto(frozenset(), (3,)), time.perf_counter())
    assert frecce == [] and display.riga == "ciao"


def test_il_joystick_fa_le_frecce(con_barra):
    l, display, frecce, Gesto = con_barra
    l._barra_tasti(Gesto(frozenset({"joystick_giu"})), time.perf_counter())
    assert frecce == [0x28]


def test_la_barra_collegata_e_scollegata_si_dice(lettore_finto, display_finto):
    from types import SimpleNamespace

    barra = SimpleNamespace(nome="Orbit Reader 20", celle=20, scrivi=display_finto.scrivi)
    lettore_finto.barre = SimpleNamespace(barra=barra)
    lettore_finto._barra(barra)
    assert lettore_finto.voce.detto[-1] == "Barra braille collegata: Orbit Reader 20, 20 celle"
    lettore_finto._barra(None)
    assert lettore_finto.voce.detto[-1] == "Barra braille scollegata"


def test_si_trovano_hid_e_porte_seriali_con_vid_e_pid():
    from grillo import braille_io

    hid = braille_io.hid_presenti()
    assert all(t.tipo == "hid" and t.dove.startswith("\\\\?\\") for t in hid)
    assert all(t.tipo == "seriale" for t in braille_io.seriali_presenti())


def test_il_cercatore_con_i_driver_dei_produttori_parte_e_si_ferma_senza_barra():
    from grillo import braille_hid, braille_produttori

    assert [m.NOME for m in braille_produttori.driver()] == ["Help Tech", "Eurobraille", "Baum", "HumanWare Brailliant"]
    arrivati = []
    c = braille_hid.Cercatore(arrivati.append, ogni=0.2, produttori=True, escludi={"COM1"})
    time.sleep(0.8)
    c.ferma()
    assert all(m[0] != "barra" or m[1] is None for m in arrivati)


@pytest.fixture
def scritto(con_barra, monkeypatch):
    from grillo import braille_tasti

    l, display, frecce, Gesto = con_barra
    mandati = []
    monkeypatch.setattr(braille_tasti, "scrivi", lambda testo, cancella=0: mandati.append((cancella, testo)) or True)
    monkeypatch.setattr(braille_tasti, "premi", lambda testo: mandati.append(("premi", testo)) or True)
    l._riga = ("", 0)
    return l, mandati, Gesto


def _punti(*n):
    return frozenset(f"punto{i}" for i in n)


def test_dalla_tastiera_braille_si_scrive_e_la_barra_e_l_eco_seguono(scritto):
    l, mandati, Gesto = scritto
    for p in ((1, 4), (2, 4), (1,), (1, 3, 5)):            # c i a o, tabella a 8 punti di riserva
        l._barra_tasti(Gesto(_punti(*p)), time.perf_counter())
    l._barra_tasti(Gesto(frozenset({"spazio"})), time.perf_counter())
    assert "".join(t for c, t in mandati) == "ciao "
    assert l._riga == ("ciao ", 5)
    assert "ciao" in l.voce.detto                            # l'eco della parola, come dalla tastiera


def test_il_punto_7_cancella_l_ultima_lettera_della_parola(scritto):
    l, mandati, Gesto = scritto
    l._barra_tasti(Gesto(_punti(1)), time.perf_counter())
    l._barra_tasti(Gesto(_punti(7)), time.perf_counter())
    assert mandati == [(0, "a"), (1, "")] and l._riga == ("", 0)


def test_spazio_e_punti_fanno_i_comandi_della_mappa(scritto, monkeypatch):
    l, mandati, Gesto = scritto
    l._barra_tasti(Gesto(_punti(1, 5) | {"spazio"}), time.perf_counter())
    assert mandati == [("premi", "esc")]


def test_la_modalita_studio_dice_il_carattere_e_non_sposta_il_cursore(con_barra):
    l, display, frecce, Gesto = con_barra
    l._riga = ("ciao", 0)
    l._riga_al_braille()
    l._barra_tasti(Gesto(_punti(2, 3, 4) | {"spazio"}), time.perf_counter())
    assert l._studio and display.riga == "studio"        # anche chi non sente lo sa
    l.braille.chiudi_messaggio()
    l._barra_tasti(Gesto(frozenset(), (2,)), time.perf_counter())
    assert l.voce.detto[-1] == "a" and frecce == []


def test_una_conferma_dell_assistente_si_da_con_s_sulla_tastiera_braille(con_barra):
    l, display, frecce, Gesto = con_barra
    inviati = []
    l.canale = SimpleNamespace(invia=inviati.append)
    l.tasti = SimpleNamespace(cattura=None)
    l._chiedi_conferma("Invio il messaggio a Marco")
    assert display.riga.startswith("Invio il messaggio")
    l._conferma -= 1.0                                     # la domanda è stata letta
    l._barra_tasti(Gesto(_punti(2, 3, 4)), time.perf_counter())   # s
    assert inviati == [{"t": "confirm", "a": "assistente", "v": True, "src": "nucleo"}]
    assert not display.riga.startswith("Invio il messaggio")


# I casi della segnalazione liblouis #1783 (NVDA #18110): a 6 punti si scrivevano cifre al posto di a-j, a 8
# punti la lettera dopo «h» spariva. Testo -> celle -> testo deve tornare uguale, con liblouis vera.
CASI_ITALIANI = ["abcdefghij", "hai", "chiave", "(prova)", "è però più così perché città lunedì", "Ciao Mondo",
                 "perché?"]


@pytest.mark.parametrize("tabella", ["it-it-comp6", "it-it-comp8"])
@pytest.mark.parametrize("testo", CASI_ITALIANI)
def test_liblouis_italiano_torna_indietro_uguale(tabella, testo):
    from grillo.braille_traduci import Louis

    t = Louis(tabella)
    assert t.indietro(t(testo)[0]) == testo


@pytest.mark.parametrize("tabella", ["en-ueb-g1", "en-us-comp8"])
@pytest.mark.parametrize("testo", ["abcdefghij", "Hello World", "the quick brown fox", "what's this?"])
def test_liblouis_inglese_carica_e_torna_indietro_uguale(tabella, testo):
    from grillo.braille_traduci import Louis, scegli

    t = Louis(tabella)
    celle, da, _ = t(testo)
    assert celle and len(da) == len(testo)
    assert t.indietro(celle) == testo
    assert isinstance(scegli(tabella)[0], Louis)


@pytest.mark.parametrize("testo", CASI_ITALIANI)
def test_scrivendo_una_cella_alla_volta_si_arriva_allo_stesso_testo(testo):
    from grillo.braille_tasti import Scrittura
    from grillo.braille_traduci import Louis

    t = Louis("it-it-comp6")
    s, scritto = Scrittura(t.indietro), ""
    for parola in testo.split(" "):
        for c in t(parola)[0]:
            cancella, nuovo = s.cella(c)
            scritto = scritto[:len(scritto) - cancella] + nuovo
        s.fine()
        scritto += " "
    assert scritto.rstrip(" ") == testo


def test_a_6_punti_un_simbolo_che_ha_la_cella_di_una_lettera_accentata_resta_simbolo_a_inizio_parola():
    from grillo.braille_traduci import Louis

    t = Louis("it-it-comp6")
    assert t.indietro(t("[x] e /usr")[0]) == "[x] e /usr"
    assert t.indietro(t("città")[0]) == "città"


def test_in_un_campo_di_una_riga_scorrere_oltre_la_fine_non_manda_frecce(con_barra, monkeypatch):
    l, display, frecce, Gesto = con_barra
    monkeypatch.setattr(type(l), "_piu_righe", lambda self, quando: False)   # barra degli indirizzi, ricerca
    l._riga = ("ciao", 1)
    l._riga_al_braille()
    l._barra_tasti(Gesto(frozenset({"avanti"})), time.perf_counter())
    l._barra_tasti(Gesto(frozenset({"indietro"})), time.perf_counter())
    assert frecce == []


def test_in_una_pagina_web_le_frecce_della_barra_sono_quelle_di_grillo(con_barra, monkeypatch):
    l, display, frecce, Gesto = con_barra
    rapidi = []
    monkeypatch.setattr(type(l), "contesto_rotore", lambda self: "web")
    monkeypatch.setattr(type(l), "_rapido", lambda self, ca, m, vk, t: rapidi.append(vk))
    l._barra_tasti(Gesto(frozenset({"joystick_giu"})), time.perf_counter())
    assert rapidi == [0x28] and frecce == []


def test_lo_spazio_sinistro_e_destro_valgono_come_lo_spazio(scritto):
    l, mandati, Gesto = scritto
    l._barra_tasti(Gesto(frozenset({"spazio_destro"})), time.perf_counter())
    l._barra_tasti(Gesto(_punti(1, 5) | {"spazio_sinistro"}), time.perf_counter())
    assert mandati == [(0, " "), ("premi", "esc")]


def test_una_finestra_che_rifiuta_i_tasti_si_dice_e_la_riga_non_cambia(language, scritto, monkeypatch):
    from grillo import braille_tasti

    l, mandati, Gesto = scritto
    monkeypatch.setattr(braille_tasti, "scrivi", lambda testo, cancella=0: False)
    l._barra_tasti(Gesto(_punti(1)), time.perf_counter())
    assert l._riga == ("", 0) and l.voce.detto[-1] == _("This window does not accept typing from the display")
    if language == "it":  # ancora
        assert l.voce.detto[-1] == "Questa finestra non accetta la scrittura dalla barra"


def test_durante_una_conferma_un_avviso_non_copre_la_domanda_e_la_si_puo_scorrere(con_barra):
    l, display, frecce, Gesto = con_barra
    l.canale = SimpleNamespace(invia=lambda m: None)
    l.tasti = SimpleNamespace(cattura=None)
    l._chiedi_conferma("Invio il messaggio a Marco con il riepilogo della riunione")
    l.braille.messaggio("Nuova email", time.perf_counter())
    assert display.riga.startswith("Invio il messaggio")
    detti = len(l.voce.detto)
    l._barra_tasti(Gesto(frozenset({"avanti"})), time.perf_counter())
    assert not display.riga.startswith("Invio") and len(l.voce.detto) == detti   # scorre, non ripete
    l._barra_tasti(Gesto(frozenset(), (1,)), time.perf_counter())
    assert l._conferma is not None                                             # l'instradamento non risponde


def test_una_barra_a_piu_righe_si_dice_con_righe_e_celle_e_il_testo_le_riempie(lettore_finto):
    scritte = []
    barra = SimpleNamespace(nome="Monarch", celle=10 * 32, righe=10, scrivi=lambda c, cur: scritte.append((c, cur)))
    lettore_finto._riga = ("x" * 40, 35)
    lettore_finto._ultimo = {"tipo": 50004}
    lettore_finto.barre = SimpleNamespace(barra=barra)
    lettore_finto._barra(barra)
    assert lettore_finto.voce.detto[-1] == "Barra braille collegata: Monarch, 10 righe da 32 celle"
    celle, cursore = scritte[-1]
    assert len(celle) == 320 and cursore == 35    # la riga di 40 caratteri va a capo nella seconda riga della barra


def test_quello_che_dice_un_comando_va_sulla_barra_se_il_comando_non_l_ha_gia_aggiornata(con_barra):
    l, display, frecce, Gesto = con_barra
    l._eco = None
    l.braille.elemento([("nome", "Invia"), ("ruolo", "pulsante")])

    def dice(testo):
        l.voce.di(testo)
        l._eco.append(testo)                               # come fa la voce avvolta del lettore vero

    l._con_eco(lambda: dice("Ore 10 e 30"))
    assert display.riga == "Ore 10 e 30"
    l.braille.chiudi_messaggio()
    l._con_eco(lambda: (dice("Documenti"), l.braille.elemento([("nome", "Documenti")])))
    assert display.riga == "Documenti"                     # già sulla barra: niente avviso in più
    l._con_eco(lambda: dice("Titolo, Esempio Dominio"), lettura=True)   # una pagina web: resta
    l.braille.tempo(time.perf_counter() + 1000)
    assert display.riga == "Titolo, Esempio Domin"[:20]


def test_la_risposta_dell_assistente_si_accumula_sulla_barra(con_barra):
    l, display, frecce, Gesto = con_barra
    l._assistente = ("", 0.0)
    l._risposta_assistente("Ho aperto")
    l._risposta_assistente("il Blocco note.")
    assert display.riga == "Ho aperto il Blocco"   # la riga del finto toglie gli spazi in fondo


def test_l_elenco_usb_e_le_porte_bluetooth_si_leggono_senza_errori():
    from grillo import braille_io

    usb = braille_io.usb_presenti()
    # Una macchina virtuale (la CI) può non avere nessun dispositivo USB: l'elenco può essere vuoto.
    assert isinstance(usb, list) and all(isinstance(v, int) and isinstance(p, int) for v, p in usb)
    assert all(t.bluetooth and t.dove.upper().startswith("COM") for t in braille_io.bluetooth_presenti())


def test_una_barra_di_una_ricerca_gia_fermata_si_chiude_e_non_si_usa(lettore_finto):
    chiusa = []
    vecchia = SimpleNamespace(nome="Vecchia", celle=20, scrivi=lambda c, cur: None, chiudi=lambda: chiusa.append(1))
    lettore_finto.barre = SimpleNamespace(barra=None)
    lettore_finto._barra(vecchia)
    assert chiusa == [1] and lettore_finto.braille.display is None and lettore_finto.voce.detto == []


def test_quello_che_un_comando_dice_di_lungo_va_sulla_barra_da_leggere_non_come_avviso(con_barra):
    l, display, frecce, Gesto = con_barra
    l._eco = None

    def dice_tanto():
        for i in range(100):
            l.voce.di(f"riga {i} della pagina")
            l._eco.append(f"riga {i} della pagina")

    l._con_eco(dice_tanto)
    assert not l.braille.ha_messaggio() and display.riga.startswith("riga 0 della pagin")


def test_una_domanda_nuova_all_assistente_fa_ripartire_la_risposta(con_barra):
    l, display, frecce, Gesto = con_barra
    l._assistente = ("", 0.0)
    l._risposta_assistente("Risposta di prima.")
    l._assistente = ("", 0.0)          # come fa Grillo+V quando si comincia a parlare
    l._risposta_assistente("Nuova.")
    assert display.riga == "Nuova."


def test_con_la_formattazione_accesa_il_grassetto_della_riga_va_sulla_barra(con_barra, monkeypatch):
    from grillo import braille

    l, display, frecce, Gesto = con_barra
    l.braille = braille.Braille(display, evidenzia=str.upper)
    chieste = []
    monkeypatch.setattr(l_eventi(), "formattazione_riga", lambda: chieste.append(1) or [(5, 10)])
    l._formattazione, l._formati = True, None
    l._riga = ("ciao mondo", 0)
    l._formati_della("ciao mondo")
    l._riga_al_braille()
    assert display.riga == "ciao MONDO"
    l._riga_al_braille()
    assert len(chieste) == 1                     # la stessa riga non si richiede


def l_eventi():
    from grillo import eventi

    return eventi


def test_senza_brltty_il_tentativo_fallisce_subito():
    from grillo import braille_brlapi

    t = time.perf_counter()
    with pytest.raises(OSError):
        braille_brlapi.Driver(lambda g: None, lambda d: None)
    assert time.perf_counter() - t < 2.0     # la ricerca ogni 3 secondi non deve rallentare


def test_una_conferma_si_da_anche_con_la_s_tradotta_da_brltty(con_barra):
    l, display, frecce, Gesto = con_barra
    inviati = []
    l.canale = SimpleNamespace(invia=inviati.append)
    l.tasti = SimpleNamespace(cattura=None)
    l._chiedi_conferma("Spengo il PC")
    l._conferma -= 1.0
    l._barra_tasti(Gesto(frozenset({"carattere:s"})), time.perf_counter())
    assert inviati and inviati[0]["v"] is True
