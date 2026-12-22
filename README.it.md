[English](README.md) · **Italiano**

<div align="center">
  <img src="docs/immagini/grillo.png" alt="L'icona di Grillo, una sfera verde" width="112" />

  <h1>Grillo</h1>

  <p><strong>Lettore di schermo e assistente vocale per Windows, in un'applicazione sola.</strong><br>
  Software libero, fatto per le persone cieche e ipovedenti.</p>

[![Ultima versione su GitHub](https://img.shields.io/github/v/release/digitARTI/Grillo?label=versione&color=2e7d32)](https://github.com/digitARTI/Grillo/releases/latest) [![Licenza GPL-3.0 o successiva](https://img.shields.io/badge/licenza-GPL--3.0-blue)](LICENSE) [![Funziona su Windows 10 e 11](https://img.shields.io/badge/Windows-10%20%7C%2011-0078D4)](#che-cosa-serve) [![Scritto in Python 3.12](https://img.shields.io/badge/Python-3.12-3776AB)](requirements.txt)

**[Scarica Grillo](https://github.com/digitARTI/Grillo/releases/latest)** · [Documentazione](#documentazione) · [Contribuire](CONTRIBUTING.md)

  <p><img src="https://raw.githubusercontent.com/digitARTI/Grillo/glancecard/glancecard/Grillo.svg" width="880" alt="Grillo a colpo d'occhio, aggiornato ogni giorno: commit degli ultimi 30 giorni, release, stelle, segnalazioni e richieste di modifica, un anno di commit, il ritmo della settimana, i linguaggi, gli ultimi commit e le ultime release, chi ha contribuito. Le scritte della scheda sono in inglese." /><br>
  <sub>Scheda fatta con <a href="https://github.com/gfazioli/glancecard">glancecard</a> · aggiornata ogni giorno</sub></p>

</div>

> [!NOTE]
> Grillo è in sviluppo (versione 0.2.18) ed è provato dall'autore e, nell'uso reale,
> dalla redazione di Radio Risorse. L'installatore non è ancora firmato.
> Altre prove di chi usa un lettore di schermo ogni giorno sono il contributo più utile.

### Scheda tecnica

| | |
|---|---|
| **Sistema** | Windows 10 e 11; si installa per tutti gli utenti, o solo per te senza permessi di amministratore |
| **Lingue** | italiano e inglese |
| **Codice** | Python 3.12, interfaccia Qt (PySide6) |
| **Accessibilità** | UI Automation, OCR di Windows e RapidOCR |
| **Voce** | le voci di Windows; Piper e Kokoro sul PC, scaricate quando le scegli |
| **Trascrizione** | faster-whisper, sul PC, scaricato con l'assistente |
| **Assistente** | servizi compatibili con OpenAI, oppure Ollama e LM Studio sul PC |
| **Braille** | barre HID, altre in prova |
| **Licenza** | GPL-3.0 o successiva |

### Provalo

1. Scarica l'installatore dalla [pagina delle release](https://github.com/digitARTI/Grillo/releases/latest) e aprilo.
2. L'installatore non è ancora firmato, quindi Windows può avvisare: vedi [Installazione](#installazione) per come fare.
3. Avvia Grillo da qualsiasi punto con **Ctrl+Alt+G**.
4. Tasto Grillo (Ins oppure Bloc Maiusc) + 1: l'elenco dei comandi del lettore.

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

Grillo è fatto per Windows 10 e 11; su macOS c'è un'[anteprima](docs/it/macos.md). È usato e provato dall'autore, e provato nell'uso reale dalla
redazione di Radio Risorse, tutta di persone non vedenti che lavorano ogni giorno con lo screen reader. Grillo parla e scrive in italiano e
in inglese: segue la lingua di Windows (italiano se Windows è in italiano, altrimenti inglese), e la lingua si
può scegliere dalle impostazioni. La guida per chi usa Grillo è in italiano in [docs/it](docs/it/lettore.md);
la documentazione per chi sviluppa è in inglese. Un progetto aperto ha bisogno di prove fatte da chi usa
davvero un lettore di schermo ogni giorno: ogni segnalazione è benvenuta (vedi «Contribuire»).

## Che cosa serve

- Windows 10 o 11, con un microfono se si vuole parlare all'assistente.
- Python 3.12, se si installa dal codice sorgente.
- Per l'assistente, una chiave API di un servizio compatibile con OpenAI (OpenAI, OpenRouter,
  DeepSeek, Groq, Mistral, Gemini, un altro servizio compatibile) oppure un modello sul proprio
  PC con Ollama o LM Studio. Il lettore funziona anche senza chiavi e senza rete.

## Installazione

Quando c'è una release, il modo normale è scaricare l'installatore dalla
[pagina delle release](https://github.com/digitARTI/Grillo/releases) e aprirlo. Usa le pagine standard di Windows, in
italiano o in inglese, e installa in uno di due modi:

- **Se il tuo account di Windows è amministratore,** Windows chiede il permesso e Grillo si installa per tutti gli utenti,
  in `Program Files`. Solo così può leggere le app avviate come amministratore. Questa installazione aggiunge al PC un
  certificato radice attendibile, creato lì e diverso su ogni PC, che serve a Windows per dare a Grillo quel permesso. La
  sua chiave privata si cancella subito dopo l'uso, quindi nessuno può firmarci altro, e disinstallando Grillo il
  certificato si toglie ([dettagli](docs/it/installatore.md#linstallazione-per-tutti-gli-utenti)).
- **Se rispondi No, o il tuo account non è amministratore,** Grillo si installa solo per te, senza permessi di
  amministratore e senza il certificato.

L'installatore **non è ancora firmato digitalmente** (vedi [CODE_SIGNING_POLICY.md](CODE_SIGNING_POLICY.md), in inglese): il file si chiama
`Grillo-Setup-X.Y.Z-unsigned.exe` («unsigned» vuol dire non firmato; nella 0.1.x finiva con `-non-firmato`) e
Windows, o l'antivirus, possono avvisare. Come fare, da tastiera:

- Dopo il download seleziona il file, premi Alt e Invio, vai con Tab alla casella «Annulla blocco» (o «Sblocca»),
  premi Spazio e poi Invio. Così Windows non lo tratta più come file preso da internet.
- Se compare lo stesso «Windows ha protetto il PC», premi Tab fino a «Ulteriori informazioni» e Invio, poi
  Tab fino a «Esegui comunque» e Invio.
- Per controllare che il file sia quello giusto, confronta l'impronta SHA-256 scritta nelle note della release (e nel
  file `.sha256` accanto) con quella del file: `certutil -hashfile Grillo-Setup-X.Y.Z-unsigned.exe SHA256`.

Questi passi non sono ancora stati provati con un lettore di schermo.

### Le voci e l'assistente

L'installatore non ha voci né modelli suoi: Grillo parla con le voci di Windows dal primo avvio, anche senza
internet.

- Alla prima installazione la prima finestra chiede con quale voce deve parlare Grillo. Elenca le voci trovate in
  Windows: le frecce su e giù ne scelgono una, e ognuna dice il suo nome. Invio va avanti.
- La pagina delle opzioni ha tre caselle, tutte spente: «Aggiungi l'assistente vocale» (scarica circa 760 MB), «Voce
  Piper per l'assistente» (circa 63 MB) e «Voce Kokoro per l'assistente» (circa 354 MB). Puoi spuntare solo
  l'assistente. Spuntare una voce spunta anche l'assistente.
- Quello che spunti si scarica al primo avvio, in sottofondo. Grillo dice quanti megabyte sono, e ti avvisa quando è
  tutto pronto. Senza internet riprova più tardi, e il lettore funziona lo stesso.
- La domanda sulla voce e le caselle compaiono solo alla prima installazione. Dopo si cambiano nelle impostazioni o
  nella procedura guidata, e il menu di Grillo ha «Scarica i modelli mancanti».

Su Windows Grillo non scarica mai un modello che non hai chiesto. Altro in
[docs/it/installatore.md](docs/it/installatore.md#voci-e-modelli-a-richiesta).

### Sul Mac (anteprima)

Apri Terminale, incolla questa riga e premi Invio:

```
curl -fsSL https://github.com/digitARTI/Grillo/releases/latest/download/install-grillo.sh | bash
```

Funziona con le release successive alla 0.2.18. L'app non è firmata da Apple. Leggi prima
[Grillo su macOS](docs/it/macos.md): i permessi si attivano a mano, e non c'è tutto quello di Windows.

### Dal codice sorgente

Dal prompt dei comandi, nella cartella di Grillo:

```
py -3.12 -m venv .venv
.venv\Scripts\python -m pip install -r requirements-windows.lock
.venv\Scripts\python -m avvio
```

Grillo parte con una voce di Windows. Quando accendi l'assistente, nella procedura guidata o nelle impostazioni,
Grillo scarica in `modelli\` quello che gli serve: il modello di trascrizione Whisper, il classificatore dei comandi
detti e il decisore, circa 760 MB, e la voce Piper o Kokoro se ne scegli una.

Per fare un pacchetto da installare su altri PC, senza internet, vedi
[docs/development.md](docs/development.md) (in inglese).

## Primo avvio

Al primo avvio parte una procedura guidata, che si usa solo con la tastiera. Chiede la voce, se non l'ha chiesta
l'installatore, e la velocità. Poi chiede se vuoi l'assistente: la casella dice quanti megabyte scarica. Se la spunti,
chiede anche il servizio, l'indirizzo e la chiave. Grillo cerca da solo l'elenco dei modelli del servizio. La chiave non
va in nessun file: resta nella Gestione credenziali di Windows, nel profilo dell'utente.

Per aprire le impostazioni in qualsiasi momento: tasto Grillo + N, poi «Impostazioni».

Per avviare Grillo quando è spento: **Ctrl+Alt+G**, da qualsiasi punto (come Ctrl+Alt+N per NVDA). Il tasto
c'è dopo l'installazione, con l'installatore o con «Install Grillo.cmd»; c'è anche un'icona «Grillo» sul desktop.
Se Grillo è già aperto, il tasto non ne apre un altro.

## Comandi principali

Il **tasto Grillo** è Ins oppure Bloc Maiusc (dalle impostazioni anche il tasto Applicazioni o Bloc
Scorr), e si tiene premuto insieme alla lettera. Premuto due volte di fila, fa il suo mestiere normale.

- Tasto Grillo + V, tenuto premuto: parli all'assistente finché lo tieni.
  Con «Grillo+V apre una conversazione» nelle impostazioni (spenta all'inizio, novità) la premi una volta e parli
  liberamente: [docs/it/assistente.md](docs/it/assistente.md#la-conversazione).
- Tasto Grillo + G: scrivi una domanda all'assistente.
- Tasto Grillo + D: descrive la schermata. Tasto Grillo + R: la riassume.
- Tasto Grillo + H: ripete l'ultima risposta.
- Tasto Grillo + U: controlla se c'è una versione nuova e la installa.
- Tasto Grillo + Esc: ferma il lavoro dell'assistente.
- Tasto Grillo + N: il menu di Grillo.
- Tasto Grillo + Alt + frecce: il rotore, per girare tra titoli, collegamenti, velocità e altro
  (anche sul touchpad con Grillo + Maiuscolo + T). Vedi [docs/it/lettore.md](docs/it/lettore.md#rotore).
- Tasto Grillo + 1: l'elenco dei comandi del lettore.
- Tasto Grillo + Q, due volte: chiude Grillo.
- Ctrl, o qualsiasi altro tasto: fa tacere la voce.
- Conferme: S conferma, N o Esc annulla.

Tutti i comandi, divisi per argomento, sono nella finestra «Comandi da tastiera» (tasto Grillo + 1, o dal menu
di Grillo), dove i tasti si possono anche cambiare, e in [docs/it/lettore.md](docs/it/lettore.md#avvio-e-comandi), con i
tasti delle pagine web, della revisione dello schermo e i gesti del touchpad.

## Privacy

- Lettura dello schermo, trascrizione della voce, sintesi vocale e scelta dei clic girano solo
  sul PC. L'audio non esce mai.
- Se si usa un servizio in rete come cervello, a quel servizio arrivano le domande, il testo
  della finestra che l'assistente sta usando e, solo quando serve, un'immagine della finestra.
  Con Ollama o LM Studio non esce niente.
- Grillo ricorda le app che usa in `memoria\`, solo sul PC e senza i testi scritti.
- I diari conservano la lunghezza dei tuoi testi, non i testi, a meno che tu non lo accenda per cercare un guasto. Vedi
  [docs/it/configurazione.md](docs/it/configurazione.md#log).
- **Aggiornamenti.** Una volta al giorno Grillo chiede a GitHub se c'è una versione nuova: una richiesta anonima
  a `api.github.com`, con il solo nome del programma e la versione. È la prima richiesta di rete che Grillo
  fa senza che tu la chieda. Non installa niente senza che tu lo voglia, e si può spegnere
  dalle impostazioni (categoria Aggiornamenti) o dalla procedura guidata. Vedi
  [docs/it/aggiornamenti.md](docs/it/aggiornamenti.md).
- **Voci e modelli.** Su Windows Grillo li scarica solo quando li chiedi: da Hugging Face (`huggingface.co`), e la
  voce Kokoro da GitHub. Ogni file è controllato, dimensione e SHA-256, prima di usarlo, tranne i modelli Whisper base e
  medium, che faster-whisper scarica da sé quando li scegli. Se scegli RapidOCR al posto dell'OCR di Windows, la sua
  libreria scarica i propri modelli al primo uso da ModelScope (`www.modelscope.cn`, un server in Cina) e ne controlla
  lo SHA-256.

## Se usi già un altro lettore di schermo

NVDA, JAWS e l'Assistente vocale di Windows usano Ins e, a volte, Bloc Maiusc, gli stessi tasti di Grillo. Con due
lettori accesi le voci si sovrappongono e i tasti possono essere presi da uno solo dei due.
Tieni acceso un lettore alla volta, oppure scegli per Grillo un solo tasto (Ins o Bloc Maiusc)
diverso da quello dell'altro lettore, oppure il tasto Applicazioni o Bloc Scorr, che gli altri lettori non usano:
impostazioni, categoria Tastiera, Tasto Grillo. Grillo
avvisa a voce all'avvio se trova un altro lettore già aperto.

## Limiti noti

- Non legge la schermata di blocco né quella di accesso. Legge le app avviate come amministratore, e la richiesta di
  permesso di Windows (Controllo account utente), solo con l'installazione per tutti gli utenti
  ([docs/it/lettore.md](docs/it/lettore.md#richieste-del-controllo-account-utente)).
- Alcune app non descrivono a Windows quello che succede e parlano direttamente a NVDA o a JAWS
  (Sonarpad, per esempio). Grillo riceve quei messaggi e li legge: è una funzione nuova, non ancora
  provata con NVDA e JAWS veri aperti insieme a Grillo. Dettagli e limiti in
  [docs/it/lettore.md](docs/it/lettore.md#app-che-parlano-solo-a-nvda-o-a-jaws).
- La barra braille è stata provata con una barra vera su una versione precedente. Le altre prove sono automatiche: con le barre dello standard HID, e in modo sperimentale con
  quelle Help Tech, Eurobraille, Baum e Brailliant. Vedi [docs/it/lettore.md](docs/it/lettore.md#barra-braille).
- Nelle app in sessione remota e in quelle disegnate a mano usa l'OCR di Windows: legge le scritte
  ma non conosce il tipo dei controlli.
- Con un cervello in rete, qualità e costo dipendono dal servizio scelto.

## Documentazione

La guida in italiano:

- [Sicurezza e prove](docs/it/sicurezza-e-prove.md): che cosa installa Grillo, che cosa esce dal PC, che cosa è stato provato.
- [Il lettore di schermo](docs/it/lettore.md): comandi, voce, pagine web, revisione dello schermo, barra braille.
- [L'assistente e l'applicazione intera](docs/it/assistente.md): come lavorano insieme i processi,
  strumenti, conferme, servizi supportati.
- [Configurazione e diari](docs/it/configurazione.md): impostazioni, lingua, chiavi, criteri
  dell'amministratore, file di log.
- [Aggiornamenti dalle release](docs/it/aggiornamenti.md): come funzionano e come si controllano.
- [Accessibilità: stato e lavoro da fare](docs/it/accessibilita.md): che cosa è stato controllato e che cosa manca.
- [L'installatore firmato](docs/it/installatore.md): come si costruisce e si firma l'installatore.
- [Sicurezza](SECURITY.md#in-italiano): come segnalare un problema in privato.
- [Domande frequenti](docs/faq.md), per ora in inglese: altri lettori di schermo, installatore non firmato,
  privacy, servizi, spazio su disco, disinstallazione, lingue, braille, come segnalare un problema.

Per chi sviluppa, in inglese:

- [Development, package and tests](docs/development.md): costruire il pacchetto, banchi di prova,
  firmware del display.
- [Publishing a release](docs/releasing.md): i passi per pubblicare, le correzioni urgenti, le chiavi di firma.
- [Compatibility contracts](docs/compat-contracts.md): i nomi che restano su disco dalla 0.1.x e che cosa
  succede a ciascuno.
- [Grillo su macOS](docs/it/macos.md): un'anteprima, installata come app con un comando o avviata dal codice sorgente.
- [Tutta la documentazione in inglese](README.md#documentation).

## Contribuire

Leggi [CONTRIBUTING.md](CONTRIBUTING.md) (in inglese). In breve: ogni funzione deve potersi usare solo con la
tastiera e deve dire con la voce quello che succede.

## Licenza

Grillo è software libero, distribuito con la licenza GNU General Public License versione 3 o
successiva. Il testo è nel file [LICENSE](LICENSE). Le licenze di librerie, voci e modelli che
Grillo usa sono elencate in [THIRD_PARTY.md](THIRD_PARTY.md) (in inglese).

---

<p align="center">
  <a href="https://digitarti.github.io">
    <picture>
      <source media="(prefers-color-scheme: dark)" srcset="https://digitarti.github.io/assets/brand/logo-orizzontale-negativo.svg" />
      <img src="https://digitarti.github.io/assets/brand/logo-orizzontale.svg" alt="digitARTI" width="150" />
    </picture>
  </a>
  <br>
  <sub>Un progetto digitARTI</sub>
</p>
