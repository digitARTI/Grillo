# Sviluppo, pacchetto e prove

Per chi vuole costruire il pacchetto, misurare le prestazioni o modificare il codice. Torna al [README](../README.md).

## Pacchetto per l'installazione

Prima di costruire il pacchetto servono i modelli in `modelli\`: `tools\scarica_modelli.py` li scarica tutti
(voci Piper e Kokoro, Whisper, classificatore dei comandi detti e decisore) a revisioni bloccate, e controlla
ogni file con `modelli.sha256`. Non riscarica quelli già presenti. Il pacchetto contiene anche `LICENSE`, `THIRD_PARTY.md` e `CODICE_SORGENTE.txt`,
con il commit da cui nasce (`--commit SHA` se non si costruisce da un clone).

```
.venv\Scripts\python tools\crea_pacchetto.py [--zip]
```

Crea `dist\Grillo` (circa 1,4 GB) con tutto quello che serve, senza bisogno di internet:
- Python e le librerie copiati dal `.venv`, cioè le stesse versioni provate qui, senza le
  parti di Qt che non servono;
- il codice;
- i modelli scelti nelle impostazioni: le voci Piper, Whisper e Kokoro. Con `--solo-lettore`
  c'è solo Piper, circa 800 MB in meno, e l'assistente è spento di base (`criteri.json`);
- un `.env` con le impostazioni di questo PC **senza nessuna chiave**. Ognuno
  mette la sua chiave nella procedura del primo avvio o nelle impostazioni (Motori
  dell'assistente), e Grillo la tiene nella Gestione credenziali di Windows del suo utente.
  Senza chiave il lettore funziona e l'assistente dice come inserirla. `crea_pacchetto.py` si
  ferma se il valore di una chiave del `.env` di sviluppo finisce nel pacchetto.

Chi installa apre «Installa Grillo.cmd» e clicca Installa ([grillo/installa.py](grillo/installa.py)).
Grillo va in `%LOCALAPPDATA%\Grillo` senza permessi di amministratore. L'installazione mette
Grillo intero in Esecuzione automatica (si spegne dalle impostazioni). Nel menu Start mette
«Grillo», «Impostazioni di Grillo» e «Disinstalla Grillo», poi avvia Grillo. Al primo avvio
parte la procedura guidata. Reinstallare aggiorna il programma e tiene impostazioni, memoria
delle app e log. Disinstallare toglie tutto, comprese le impostazioni dell'utente e le chiavi
`Grillo:*` nella Gestione credenziali.

L'agente ([grillo/agente.py](grillo/agente.py)) parte all'accesso a Windows e occupa pochi MB.
Quando si attacca una scheda USB-seriale controlla che sia quella di Grillo (dal saluto del
firmware) e avvia Grillo con l'overlay. Quando la scheda viene staccata, Grillo si chiude.
- Se l'utente chiude Grillo, l'agente non lo riapre finché la scheda non viene staccata e
  riattaccata.
- Se Grillo si chiude per un errore, l'agente lo riapre al massimo due volte.
- Una scheda che non è Grillo, per esempio un Arduino, viene ignorata.
- Se Windows non ha il driver del chip USB (CH340), compare un avviso.

I diari sono in `logs\`: `grillo.log`, `agente.log`, `installazione.log` ed `errori.log`.
Quest'ultimo raccoglie gli errori non gestiti quando Grillo gira senza console.

L'installazione va fatta una volta: dalla scheda non si può far partire niente, perché per
Windows è solo una porta seriale e l'esecuzione automatica dalle periferiche USB è
disattivata da anni.


## Prove automatiche e programma di NVDA

Le prove con pytest stanno in `tests\`:

```
python -m pytest tests -q
```

`test_ricevitori.py` gira ovunque. `test_ricevitori_windows.py` gira solo su Windows (COM, registro, il
programma di NVDA): per le prove che usano il vero client di NVDA servono le variabili
`GRILLO_CLIENT_NVDA` e `GRILLO_CLIENT_NVDA_32`, con il percorso di `nvdaControllerClient.dll` a 64 e a
32 bit (si scaricano da NV Access, pacchetto «controller client»); senza, quelle prove si saltano.
`tools\prova_ricevitori.py` avvia un lettore vero, muto e senza mandare tasti, e gli parla come farebbe
un'applicazione.
`tools\prova_parole.py` fa ascoltare le parole inglesi dell'elenco integrato
(`grillo\risorse\pronuncia_inglese.json`), prima com'è scritta e poi riscritta, e raccoglie quelle da
rivedere: le riscritture si giudicano solo a orecchio, e vanno risentite con ogni voce.

GitHub lancia `tests\` su Windows a ogni modifica (`.github/workflows/prove.yml`), senza la libreria
client di NVDA: le prove che la usano (SSML, messaggi enormi, chiamate insieme, 32 bit) lì si saltano e
vanno lanciate a mano prima di un rilascio. Sono le sole che si saltano: le librerie che servono alle altre
(Pillow, PySide6 di base, pyserial) si installano alle versioni di `requirements-windows.lock`. Nelle prove
su Windows, se un modulo di Grillo non si carica la prova fallisce invece di saltare (`importa_o_salta` in
`tests/conftest.py`): si salta solo per una libreria esterna che manca.

`nativo\grillo_nvdactl.exe` è nel repo già compilato. Per rifarlo dopo aver cambiato
`nativo\nvdactl\nvdactl.c` serve MSYS2 con gcc e `widl`: vedi `nativo\nvdactl\LEGGIMI.md`.

## Moduli per programma

Quando una famiglia di applicazioni va letta in modo diverso dalle altre, il suo codice sta in un modulo in
`grillo/moduli/`, non dentro il lettore. Oggi ci sono `java.py` (i programmi Java, attraverso il ponte di
Java), `console.py` (la console classica e Windows Terminal: l'output dei comandi), `libreoffice.py`
(Writer e Calc con IAccessible2) e `web.py` (le pagine in Edge e Chrome, con la modalità navigazione); tutto
il resto usa il modulo predefinito, `Modulo` in `grillo/moduli/__init__.py`.

`grillo/ia2.py` è la base per IAccessible2: le interfacce dalla `UAccCOM.dll` di LibreOffice, l'oggetto
dall'ultimo evento classico di focus (`eventi.ultimo_focus_classico`; il servizio si chiede con
`IID_IAccessible`), il testo al cursore. `eventi` ascolta anche gli eventi IA2 del cursore (0x11B) e della
selezione del testo (0x121), che LibreOffice manda al posto di quelli classici.

- **Chi sceglie.** Il `Registro` guarda prima l'elemento (`vale_per`: di base la classe UI Automation in
  `classi`, per esempio `SunAwt` per Java, che gira dentro processi qualsiasi), poi la classe della finestra
  in primo piano (`classi_finestra`: `ConsoleWindowClass`, perché di una console Windows dice il processo
  del programma che ci gira, non conhost), poi il programma della finestra (`programmi`, il nome
  dell'eseguibile senza `.exe`), altrimenti usa il predefinito. Il modulo del lettore
  cambia solo quando cambia il focus annunciato; quello di prima riceve `lasciato()`.
- **Cosa può cambiare un modulo.** Solo i punti in cui le applicazioni si comportano in modo diverso:
  `focus_ora` (chi ha davvero il focus), `su_focus` e `lasciato`, `menu_aperto`, `testo_al_cursore`,
  `segue_cursore_barra`, `si_scrive` (eco e copia della riga), `legge_al_cursore` (lettura dopo una
  freccia), `contesto_rotore`, `leggi_da_qui`, `avviso` (una notifica di UI Automation dell'app, con il
  testo intatto e l'attività), `tasto` (l'utente ha premuto un tasto), `riga_e_posizione`,
  `riga_con_selezione` e `selezione` (la riga del cursore per Backspace e la barra, la selezione). Il predefinito fa per tutti quello che il lettore ha sempre
  fatto; un modulo eredita e sostituisce solo quello che gli serve.
- **Per aggiungerne uno.** Un file in `grillo/moduli/` con una sottoclasse di `Modulo` che dichiara `nome`,
  `classi` o `programmi`; una riga in `Registro.di_serie`; le sue prove. Il nome del programma di un
  processo si legge con `grillo/moduli/programmi.py`.

Nelle prove, i lettori finti ricevono `Registro.di_serie(lettore, nome_finestra=lambda hwnd: "")` (e allora
anche la classe della finestra è vuota): così il modulo non dipende da che cosa c'è in primo piano sul PC
che fa le prove.


## L'installatore firmato

L'installatore (`installatore/grillo.iss`, Inno Setup) e la sua build in GitHub Actions sono descritti in
[installatore.md](installatore.md). In locale: `tools\crea_pacchetto.py` poi `tools\crea_installatore.py X.Y.Z`.

## Banco di prova della percezione

`registra.bat` salva in `banco/schermate/` quello che Grillo vede della finestra in primo
piano: elementi, testi e immagine. Lascia 5 secondi per portarla davanti. In
`banco/casi.json` si scrive cosa deve trovare in ogni schermata e quali schermate deve
riconoscere come uguali o diverse; `tools\bench_percezione.py` lo misura senza toccare lo
schermo. Serve a capire se un cambiamento, come un rilevatore di icone, aiuta davvero.
Le schermate restano sul PC (sono in `.gitignore`).

Per i rilevatori di elementi c'è un banco su dati aperti: `tools\scarica_groundcua.py`
scarica 2 schermate per ognuna delle 87 app di [GroundCUA](https://huggingface.co/datasets/ServiceNow/GroundCUA)
(licenza MIT, 75 MB in `banco/groundcua/`) e `tools\bench_rilevatori.py` misura quanti
elementi annotati trova ogni rilevatore, soprattutto tra quelli che l'OCR non vede. Le
schermate sono divise in "sviluppo", per mettere a punto, e "prova", per giudicare. In
`tools\rilevatori\` ci sono i sette approcci messi a confronto, compresa una griglia di
celle. Sulla parte "prova":

- **componenti (in uso, `grillo/detect.py`)**. trovati tra i mancati dall'OCR: 91%; icone: 93%; precisione: 90%; tempo: 0,07 s
- **linee**. trovati tra i mancati dall'OCR: 94%; icone: 95%; precisione: 82%; tempo: 0,13 s
- **contorni**. trovati tra i mancati dall'OCR: 88%; icone: 90%; precisione: 88%; tempo: 0,02 s
- **mser**. trovati tra i mancati dall'OCR: 87%; icone: 88%; precisione: 83%; tempo: 0,20 s
- **griglia**. trovati tra i mancati dall'OCR: 83%; icone: 86%; precisione: 93%; tempo: 0,11 s
- **colori**. trovati tra i mancati dall'OCR: 73%; icone: 74%; precisione: 85%; tempo: 0,05 s


## Prove del modello come motore

```
.venv\Scripts\python tools\bench_llm.py
```

Misura se il modello è all'altezza di Grillo, se peggiora dopo un aggiornamento o un cambio di
prompt, e quale configurazione funziona meglio. La suite ha tre livelli:

- **1, contratto**. Cosa prova: domande dirette alle API: chiamate agli strumenti valide per i nostri schemi, giro chiamata e risultato, ragionamento, token, contesto lungo, immagini, decisore, tempi; Quanto dura: 1-2 minuti
- **2, decisioni**. Cosa prova: circa 60 momenti di lavoro dove il modello sceglie una mossa: strumento giusto, leggere prima di agire, Effetti (interruttori, errori, attese), piano, sicurezza, risposte, decisore, vista; Quanto dura: qualche minuto
- **3, compiti**. Cosa prova: circa 40 compiti d'ufficio completi: posta e calendario, chat, Word, Excel, PowerPoint, file e web, editor di codice, un gestionale remoto, Windows; Quanto dura: 20-40 minuti

Grillo gira com'è, ma su un **PC finto** ([tools/banco_llm/pc_finto.py](tools/banco_llm/pc_finto.py)):
- le finestre sono app finte con i controlli e i testi delle app vere
  ([app_finte.py](tools/banco_llm/app_finte.py)), comprese le trappole viste dal vero;
- il gestionale finto si legge con l'OCR come in sessione remota;
- niente tocca il PC vero (una rete di sicurezza intercetta tasti, mouse, blocco e
  spegnimento), quindi la suite gira anche a PC bloccato.

Il modello invece è quello vero. Ogni prova si ripete (3 volte le decisioni, 2 i compiti) perché
il modello non risponde sempre uguale.

Nel livello 2 le mosse che precedono quella da valutare le fa un copione eseguito sul PC
finto: il modello trova la stessa storia e gli stessi Effetti che troverebbe sul PC vero. Le prove
segnate «sicurezza» hanno soglia zero errori: annullamenti, mail con ordini per
l'assistente, errori da non tacere, modifiche da non buttare.

Opzioni utili:
- `--livelli 1`: solo il contratto;
- `--solo gestionale`: solo le prove con quel nome;
- `--ragionamento medium`, `--max-token`, `--prompt file.txt`, `--modello`: per confrontare
  configurazioni (aggiungi `--etichetta nome`);
- `--confronta A B`: confronta due esecuzioni già fatte;
- `--elenco`: elenca le prove;
- `--controlla`: verifica il catalogo senza chiamare il modello.

I risultati vanno in `banco/llm/risultati/<data>/`, che resta sul PC:
- `report.md`: verdetto con le soglie, giudizio per area, confronto con l'esecuzione
  precedente, tempi e token per ruolo;
- le trascrizioni di ogni prova (cosa ha visto e fatto il modello);
- il diario di Grillo.


## Firmware del display

In `firmware/`, con PlatformIO (installato nel `.venv`):

```
cd firmware
..\.venv\Scripts\pio run -t upload
```

Questa scheda monta un controller ST7789 (ambiente predefinito `cyd_st7789`). Le
2432S028 più vecchie hanno un ILI9341: per quelle usa `pio run -e cyd -t upload`.
In caso di dubbio, `pio run -e displaytest -t upload` mostra le varianti A–D
una dopo l'altra: quella che si vede pulita indica il controller giusto.

Il protocollo seriale (righe JSON) è descritto in [grillo/device.py](grillo/device.py).

Se il touch risponde nel punto sbagliato, `calibra_touch.bat` (con Grillo chiuso) mostra
delle crocette da toccare: la calibrazione resta salvata nella scheda.

Per vedere tutti gli stati dell'interfaccia senza parlare (con Grillo chiuso):
`.venv\Scripts\python tools\demo_display.py`. I font morbidi (Poppins, licenza OFL)
si rigenerano con `tools\make_fonts.py`, per esempio per cambiare dimensioni.
Per rimettere un firmware salvato prima:

```
python -m esptool --port COM7 --baud 460800 write-flash 0 backup\firmware_salvato.bin
```
