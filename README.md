# Grillo

Grillo è un lettore di schermo e un assistente vocale per Windows, in un'applicazione sola. È
software libero (GPL-3.0) e nasce per le persone cieche e ipovedenti.

## Che cosa fa

Il **lettore di schermo** dice dove ci si trova mentre ci si sposta con la tastiera: finestre,
pulsanti, campi, pagine web. Dice che cosa cambia dopo un tasto e fa l'eco di lettere e parole
mentre si scrive. I suoi comandi seguono quelli di NVDA dove esistono.

L'**assistente vocale** fa le cose sul PC quando glielo si chiede a voce: aprire programmi e
cartelle, leggere e cliccare i controlli di una finestra, scrivere testo, cercare file, impostare
un timer, descrivere la schermata. Un'azione rischiosa, come inviare un messaggio o spegnere il
PC, viene sempre annunciata e aspetta una conferma a voce.

Lettore e assistente stanno nella stessa applicazione e hanno una voce sola: se il lettore deve
dire qualcosa mentre l'assistente parla, la risposta si ferma e poi riprende.

## Stato del progetto

Grillo funziona solo su Windows 10 e 11. È usato e provato dall'autore. La documentazione e i
messaggi di Grillo sono in italiano. Un progetto aperto ha bisogno di prove fatte da chi usa
davvero un lettore di schermo ogni giorno: ogni segnalazione è benvenuta (vedi «Contribuire»).

## Che cosa serve

- Windows 10 o 11, con un microfono se si vuole parlare all'assistente.
- Python 3.12, se si installa dal codice sorgente.
- Per l'assistente, una chiave API di un servizio compatibile con OpenAI (OpenAI, OpenRouter,
  DeepSeek, Groq, Mistral, Gemini, un altro servizio compatibile) oppure un modello sul proprio
  PC con Ollama o LM Studio. Il lettore funziona anche senza chiavi e senza rete.

## Installazione

Quando c'è una release, il modo normale è scaricare `Grillo-Setup-X.Y.Z.exe` dalla
[pagina delle release](https://github.com/digitARTI/Grillo/releases) e aprirlo: l'installazione è per il tuo utente, senza
permessi di amministratore, e usa le pagine standard di Windows. L'installatore **non è ancora firmato digitalmente**
(vedi [CODE_SIGNING_POLICY.md](CODE_SIGNING_POLICY.md)): il nome del file finisce con `-non-firmato` e Windows, o
l'antivirus, possono avvisare. Come fare, da tastiera:

- Dopo il download seleziona il file, premi Alt e Invio, vai con Tab alla casella «Annulla blocco» (o «Sblocca»),
  premi Spazio e poi Invio. Così Windows non lo tratta più come file preso da internet.
- Se compare lo stesso «Windows ha protetto il PC», premi Tab fino a «Ulteriori informazioni» e Invio, poi
  Tab fino a «Esegui comunque» e Invio.
- Per controllare che il file sia quello giusto, confronta l'impronta SHA-256 scritta nelle note della release (e nel
  file `.sha256` accanto) con quella del file: `certutil -hashfile Grillo-Setup-X.Y.Z-non-firmato.exe SHA256`.

Questi passi non sono ancora stati provati con un lettore di schermo.

### Dal codice sorgente

Dal prompt dei comandi, nella cartella di Grillo:

```
py -3.12 -m venv .venv
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\python -m avvio
```

La prima volta Grillo scarica in `modelli\` il modello di trascrizione Whisper (circa 480 MB), la
voce Kokoro (circa 350 MB) e una voce Piper di ripiego. Serve la rete una volta sola.

Per fare un pacchetto da installare su altri PC, senza internet, vedi
[docs/sviluppo.md](docs/sviluppo.md).

## Primo avvio

Al primo avvio parte una procedura guidata, che si usa solo con la tastiera. Chiede la voce e la
velocità e, se si vuole l'assistente, il servizio, l'indirizzo e la chiave. Grillo cerca da solo
l'elenco dei modelli del servizio. La chiave non va in nessun file: resta nella Gestione
credenziali di Windows, nel profilo dell'utente.

Per aprire le impostazioni in qualsiasi momento: tasto Grillo + N, poi «Impostazioni».

Per avviare Grillo quando è spento: **Ctrl+Alt+G**, da qualsiasi punto (come Ctrl+Alt+N per NVDA). Il tasto
c'è dopo l'installazione, con l'installatore o con «Installa Grillo.cmd»; c'è anche un'icona «Grillo» sul desktop.
Se Grillo è già aperto, il tasto non ne apre un altro.

## Comandi principali

Il **tasto Grillo** è Ins oppure Bloc Maiusc (dalle impostazioni anche il tasto Applicazioni o Bloc
Scorr), e si tiene premuto insieme alla lettera. Premuto due volte di fila, fa il suo mestiere normale.

- Tasto Grillo + V, tenuto premuto: parli all'assistente finché lo tieni.
- Tasto Grillo + G: scrivi una domanda all'assistente.
- Tasto Grillo + D: descrive la schermata. Tasto Grillo + R: la riassume.
- Tasto Grillo + H: ripete l'ultima risposta.
- Tasto Grillo + U: controlla se c'è una versione nuova e la installa.
- Tasto Grillo + Esc: ferma il lavoro dell'assistente.
- Tasto Grillo + N: il menu di Grillo.
- Tasto Grillo + Alt + frecce: il rotore, per girare tra titoli, collegamenti, velocità e altro
  (anche sul touchpad con Grillo + Maiuscolo + T). Vedi [docs/lettore.md](docs/lettore.md#rotore).
- Tasto Grillo + 1: l'elenco dei comandi del lettore.
- Tasto Grillo + Q, due volte: chiude Grillo.
- Ctrl, o qualsiasi altro tasto: fa tacere la voce.
- Conferme: S conferma, N o Esc annulla.

Tutti i comandi, divisi per argomento, sono nella finestra «Comandi da tastiera» (tasto Grillo + 1, o dal menu
di Grillo), dove i tasti si possono anche cambiare, e in [docs/lettore.md](docs/lettore.md#avvio-e-comandi), con i
tasti delle pagine web, della revisione dello schermo e i gesti del touchpad.

## Privacy

- Lettura dello schermo, trascrizione della voce, sintesi vocale e scelta dei clic girano solo
  sul PC. L'audio non esce mai.
- Se si usa un servizio in rete come cervello, a quel servizio arrivano le domande, il testo
  della finestra che l'assistente sta usando e, solo quando serve, un'immagine della finestra.
  Con Ollama o LM Studio non esce niente.
- Grillo ricorda le app che usa in `memoria\`, solo sul PC e senza i testi scritti.
- **Aggiornamenti.** Una volta al giorno Grillo chiede a GitHub se c'è una versione nuova: una richiesta anonima
  a `api.github.com`, con il solo nome del programma e la versione. È la prima richiesta di rete che Grillo
  fa senza che tu la chieda. Non installa niente senza che tu lo voglia, e si può spegnere
  dalle impostazioni (categoria Aggiornamenti) o dalla procedura guidata. Vedi
  [docs/aggiornamenti.md](docs/aggiornamenti.md).

## Se usi già un altro lettore di schermo

NVDA, JAWS e Narrator usano Ins e, a volte, Bloc Maiusc, gli stessi tasti di Grillo. Con due
lettori accesi le voci si sovrappongono e i tasti possono essere presi da uno solo dei due.
Tieni acceso un lettore alla volta, oppure scegli per Grillo un solo tasto (Ins o Bloc Maiusc)
diverso da quello dell'altro lettore, oppure il tasto Applicazioni o Bloc Scorr, che gli altri lettori non usano:
impostazioni, categoria Tastiera, Tasto Grillo. Grillo
avvisa a voce all'avvio se trova un altro lettore già aperto.

## Limiti noti

- Non legge le app avviate come amministratore né la schermata di blocco.
- Alcune app non descrivono a Windows quello che succede e parlano direttamente a NVDA o a JAWS
  (Sonarpad, per esempio). Grillo riceve quei messaggi e li legge: è una funzione nuova, non ancora
  provata con NVDA e JAWS veri aperti insieme a Grillo. Dettagli e limiti in
  [docs/lettore.md](docs/lettore.md#app-che-parlano-solo-a-nvda-o-a-jaws).
- La barra braille è provata solo in automatico: con le barre dello standard HID, e in modo sperimentale con
  quelle Help Tech, Eurobraille, Baum e Brailliant. Vedi [docs/lettore.md](docs/lettore.md#barra-braille).
- Nelle app in sessione remota e in quelle disegnate a mano usa l'OCR di Windows: legge le scritte
  ma non conosce il tipo dei controlli.
- Con un cervello in rete, qualità e costo dipendono dal servizio scelto.

## Documentazione

- [Il lettore di schermo](docs/lettore.md): comandi, voce, pagine web, revisione dello schermo, barra braille.
- [L'assistente e l'applicazione intera](docs/assistente.md): come lavorano insieme i processi,
  strumenti, conferme, servizi supportati.
- [Configurazione e diari](docs/configurazione.md): impostazioni, chiavi, criteri
  dell'amministratore, file di log.
- [Aggiornamenti dalle release](docs/aggiornamenti.md): come funzionano, come si pubblica una release firmata.
- [Accessibilità: stato e lavoro da fare](docs/accessibilita.md): che cosa è stato controllato e che cosa manca.
- [Sviluppo, pacchetto e prove](docs/sviluppo.md): costruire il pacchetto, banchi di prova,
  firmware del display.

## Contribuire

Leggi [CONTRIBUTING.md](CONTRIBUTING.md). In breve: ogni funzione deve potersi usare solo con la
tastiera e deve dire con la voce quello che succede.

## Licenza

Grillo è software libero, distribuito con la licenza GNU General Public License versione 3 o
successiva. Il testo è nel file [LICENSE](LICENSE). Le licenze di librerie, voci e modelli che
Grillo usa sono elencate in [THIRD_PARTY.md](THIRD_PARTY.md).
