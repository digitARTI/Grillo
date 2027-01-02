# Sicurezza e prove

Che cosa può vedere e fare Grillo sul tuo PC, che cosa installa, che cosa esce dal PC, che cosa è stato provato e che cosa
no. Da leggere prima di installarlo. Controllato sulla versione 0.2.12. Torna al [README](../../README.it.md).

## In breve

- Grillo è un programma giovane. Tieni installato lo screen reader su cui conti.
- Un lettore di schermo deve vedere lo schermo e ricevere ogni tasto che premi, e Grillo lo fa. Da solo non li manda da
  nessuna parte.
- Il lettore funziona senza internet, senza account e senza l'assistente.
- L'installatore non è firmato, e nessun esperto esterno ha controllato la sicurezza del codice.

## Che cosa installa

| | Solo per te | Per tutti gli utenti |
|---|---|---|
| **Chi può** | Qualsiasi account | Un account amministratore, dopo la richiesta di Windows |
| **Dove** | Nel tuo profilo | `Program Files\Grillo` |
| **Certificato** | Nessuno | Un certificato radice creato sul tuo PC |
| **Attività di sistema** | Nessuna | Una, per gli aggiornamenti, che gira come SYSTEM |
| **Legge le app avviate come amministratore e la richiesta di permesso di Windows** | No | Sì |

L'installatore propone il secondo modo quando il tuo account è amministratore. Per installarlo solo per te rispondi No alla
richiesta di Windows: l'installazione continua senza quei permessi.

**Perché un certificato radice.** Windows lascia leggere le app avviate come amministratore solo a un programma firmato da
qualcuno di cui il PC si fida. L'installatore crea un certificato che esiste solo su quel PC, ci firma un programma di
Grillo e cancella la chiave privata, quindi nessuno può firmarci altro. Il programma di disinstallazione toglie il
certificato. I passi, e come vederlo o toglierlo, sono in [installatore.md](installatore.md#linstallazione-per-tutti-gli-utenti).

## Che cosa esce dal PC

| Quando | Che cosa | Dove |
|---|---|---|
| Una volta al giorno; si può spegnere | La domanda se c'è una versione nuova, con il nome del programma e la versione | GitHub |
| Quando chiedi una voce o un modello | Lo scaricamento | Hugging Face o GitHub; ModelScope, in Cina, solo per RapidOCR |
| Quando usi l'assistente con un servizio online | La tua domanda, il testo della finestra che sta usando e, quando serve, una sua immagine con i campi password coperti (non quelli di un'app remota, che non si possono riconoscere) | Il servizio che hai scelto |
| Solo se scegli JEV come decisore e metti la sua chiave | Il testo della finestra, per scegliere il controllo da cliccare | TypeSafe |
| Quando chiedi all'assistente una ricerca sul web | Le parole della ricerca, nel tuo browser | Il motore di ricerca |

La tua voce si trascrive sul PC: l'audio non esce. Se l'assistente usa Ollama o LM Studio sul tuo PC, restano lì anche le
domande e i testi delle finestre.

Le chiavi dei servizi stanno in Gestione credenziali di Windows. I diari restano sul PC e tengono la lunghezza dei tuoi
testi, non i testi, se non lo accendi tu per cercare un guasto. Un errore può comunque citare un pezzo dei dati che l'hanno
causato: rileggi un diario prima di mandarlo a qualcuno ([configurazione.md](configurazione.md)).

## Che cosa può fare l'assistente

L'assistente è facoltativo. Può aprire programmi, scrivere, cliccare e, dopo una conferma, eseguire comandi PowerShell (sul
Mac comandi della shell, in un [recinto](assistente.md#i-comandi-della-shell-sul-mac)), che si possono spegnere nelle impostazioni. Chiede prima di inviare, eliminare, pagare, installare, chiudere programmi o
spegnere il PC.

**Le conferme non prendono tutto.** Un pulsante il cui nome dice una cosa innocua non chiede, e un testo in una pagina o in un'email può ingannare
un modello. Ascolta che cosa dice una conferma prima di rispondere sì, e non lasciare l'assistente da solo su account
importanti. L'elenco completo è in [assistente.md](assistente.md).

## Che cosa è stato provato

| | Stato |
|---|---|
| **Windows 10** | Usato dall'autore; installare, aggiornare e disinstallare provati su un PC vero |
| **Windows 11** | Provato su un PC vero con versioni precedenti; quella attuale non ancora |
| **Richiesta di permesso di Windows** | Provata su Windows 10, in italiano |
| **Barre braille** | Provato con una barra vera, su una versione precedente; il modello non è stato annotato. Per gli altri modelli ci sono solo prove automatiche |
| **Antivirus diversi da Microsoft Defender** | Non provati |
| **Persone che usano uno screen reader ogni giorno** | Provato nell'uso reale dalla redazione di Radio Risorse: sono tutti non vedenti, e gestiscono la radio e le loro attività quotidiane con lo screen reader. Altre persone che lo provano sono l'aiuto che serve di più |

Le prove automatiche sono più di 2.500. Si lanciano su Windows e su Mac prima di una versione, sui computer dell'autore:
quelle su GitHub per ora sono spente. Che cosa non è stato provato in una versione è scritto nelle sue
[note](https://github.com/digitARTI/Grillo/releases).

## Chi lo fa, e come controllare

Grillo è fatto da una persona sola, digitARTI. Le versioni si preparano sui computer dell'autore, non su GitHub. Gli
aggiornamenti hanno una firma Ed25519 che Grillo controlla prima di installarli ([aggiornamenti.md](aggiornamenti.md)). La
firma prova chi ha pubblicato l'aggiornamento, non che il codice sia senza difetti.

Il codice è scritto con l'aiuto di strumenti AI, come si vede nella cronologia. Le scelte e la responsabilità di ogni
versione sono dell'autore.

Puoi controllare da te:

- il codice e tutta la sua storia sono [pubblici](https://github.com/digitARTI/Grillo), e il lettore si può avviare
  [dal codice sorgente](../../README.it.md#installazione);
- l'impronta SHA-256 dell'installatore è nelle note di ogni versione;
- per togliere tutto, scegli «Disinstalla Grillo» nel menu Start e rispondi Sì quando chiede dei tuoi dati.

Se trovi un problema di sicurezza, segui [SECURITY.md](../../SECURITY.md#in-italiano).
