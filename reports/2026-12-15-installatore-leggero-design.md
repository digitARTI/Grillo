# Installatore leggero: modelli e voci a richiesta

Stato: approvato dal proprietario il 2026-12-15, con la voce scelta solo tra quelle rilevate. Riferimento del codice: main a f3c5409 (0.2.7, BASE 4). Riguarda solo Windows.

## Perché

L'installatore 0.2.6 pesa 1,78 GB. Circa 1,33 GB sono modelli, di cui solo Piper (254 MB) serve al lettore. Il
proprietario vuole un pacchetto più piccolo e una prima installazione in cui chi installa sceglie che cosa aggiungere.

| Modello | MB | A chi serve |
|---|---|---|
| Whisper small | 484 | assistente |
| Kokoro | 354 | voce dell'assistente |
| Piper, 4 voci | 254 | lettore e assistente |
| Classificatore e decisore | 237 | assistente |

## Deciso dal proprietario

- Nessun modello nel pacchetto: fuori Piper e Kokoro, e anche Whisper, classificatore e decisore.
- Lettore e assistente usano di base le voci di sistema, o una SAPI installata dall'utente.
- Durante l'installazione si chiede se aggiungere Piper e Kokoro, da usare con l'assistente.
- Una delle prime domande è la voce: tra quelle di Windows, le SAPI5 trovate nel sistema. Solo
  la scelta tra quelle rilevate: niente voci da aggiungere e niente link.

Il download al primo avvio, invece che durante l'installazione, è una proposta presentata e non contestata.

## Obiettivi

- Installatore sotto i 500 MB (stima: circa 450; la build lo conferma).
- Chi vuole solo il lettore non scarica niente e Grillo parla al primo avvio, anche senza rete.
- Chi ha già Grillo non perde voci né assistente, e non riscarica quello che ha.

## Non obiettivi

- Ridurre le librerie Python (circa 320 MB di wheel): restano tutte, comprese piper-tts e kokoro-onnx.
- Un secondo installatore completo per i PC senza rete.
- Cambiare il Mac: predefiniti e download restano quelli di oggi.

## Da evitare a ogni costo

- Grillo muto, o un'installazione fallita, perché manca la rete o un download si interrompe.
- Scaricare centinaia di MB senza che l'utente l'abbia chiesto.
- Una casella dell'installatore che chi non vede non può sentire.

## Approcci considerati

1. **Download al primo avvio, in sottofondo (scelto).** L'installatore registra la scelta e finisce. Riusa
   `download_voices.py` e l'attività di sistema; senza rete si riprova. Contro: l'assistente è pronto dopo qualche minuto.
2. **Download dentro l'installatore.** Alla fine è tutto pronto, ma l'attesa è lunga, l'installatore deve annunciare
   avanzamento ed errori, e serve codice Inno nuovo nei due modi di installare.
3. **Togliere solo Piper, o solo le voci.** Meno lavoro, ma il pacchetto resta a circa 1,5 o 1,2 GB.

## Come funziona

### La prima domanda: la voce

Alla prima installazione, prima della richiesta di Windows per i permessi e delle altre pagine, una finestra sola:

    Con quale voce deve parlare Grillo?

      Elsa (Windows)
      Cosimo (Windows)
      Elsa Desktop (SAPI5)
      Loquendo Paola (SAPI5, altro programma)

    [ Prova la voce ]  [ Avanti ]  [ Annulla ]

- **L'elenco:** voci OneCore, SAPI5 di Microsoft e SAPI5 di altri programmi, con le stesse regole di `voices.py`. Prima
  quelle nella lingua dell'installatore, poi le altre con la loro lingua. La prima è già scelta: basta Invio.
- **Ascolto:** spostandosi con le frecce ogni voce dice il proprio nome e una frase. Se è aperto un altro lettore di
  schermo, per non sovrapporsi, si sente solo con «Prova la voce».
- **Solo voci a 64 bit.** Grillo non può usare quelle a 32 bit. L'installatore Inno invece è a 32 bit: deve leggere il
  registro a 64 bit e far parlare le voci con un processo a 64 bit (il PowerShell di Windows, che già usa). Se sul PC ci
  sono solo voci a 32 bit di un certo programma, lo dice invece di nasconderle senza spiegazione.
- **Nessuna voce nella lingua dell'installatore:** lo dice e si va avanti con una delle altre.
- **Prima dei permessi**, così la finestra è uguale nei due modi di installare.
- La scelta va nel file di richiesta: `reader.engine` e `reader.voice_onecore`, `reader.voice_sapi5` o
  `reader.voice_sapi5_other`. Vale anche per l'assistente, se non si aggiunge Piper o Kokoro.
- Non compare in un aggiornamento né in modalità silenziosa. Chi non l'ha vista (zip, altri account, installazione
  avviata già elevata) trova la stessa scelta come prima pagina della guida.

### L'installatore

Tre caselle nuove nella pagina delle opzioni, spente di base:

    [ ] Aggiungi l'assistente vocale (scarica circa 720 MB al primo avvio)
        [ ] Voce Piper per l'assistente (circa 63 MB)
        [ ] Voce Kokoro per l'assistente (circa 354 MB)

- Sono `[Tasks]` di Inno con nomi stabili: `assistente`, `assistente\piper`, `assistente\kokoro`. Accendere una voce
  accende l'assistente; accendere l'assistente non accende le voci (`dontinheritcheck`); spegnerlo le spegne.
- **Solo alla prima installazione.** Se Grillo c'è già (per utente o per tutti) le caselle non compaiono e
  l'installatore non tocca le scelte fatte: si cambiano nelle impostazioni.
- La voce dell'installatore dice ogni casella quando ci si arriva con le frecce, non solo quando cambia come oggi, con
  stato e dimensione. Oggi `VoiceCheckBoxChanged` conosce due sole posizioni: va reso generale.
- Come «avvio» e «desktop», valgono per l'account che installa (`ForWhoInstalls`). Un'installazione per tutti avviata già
  elevata non le mostra: ogni account sceglie nella guida.
- In silenzio sono spente. Per utente si accendono con `/MERGETASKS`; per tutti l'IT usa `general.start_assistant` nei
  criteri della macchina, e ogni account conferma il download. È un cambiamento da scrivere nelle note della versione:
  oggi l'installazione silenziosa ha già l'assistente completo.

### Dove va la scelta

L'installatore non elevato scrive un piccolo file di richiesta nel profilo di chi installa (`%LOCALAPPDATA%\Grillo`).
Nell'installazione per tutti la copia elevata gli passa le caselle con il codice d'uscita, come oggi per i collegamenti
(`GetCustomSetupExitCode`, da allargare insieme al controllo `100..103`).

Al primo avvio il supervisore legge il file come dati, con un elenco chiuso di valori, e scrive le scelte nelle
impostazioni dell'utente. Vincono quindi anche su impostazioni rimaste da una vecchia installazione; i criteri della
macchina vincono su tutto.

Lo stesso file porta la voce scelta nella prima finestra.

| Caselle | Impostazioni dell'utente |
|---|---|
| assistente | `general.start_assistant: true`, `assistant.voice_engine: reader` |
| e Piper | `assistant.voice_engine: piper` |
| e Kokoro | `assistant.voice_engine: kokoro` |
| tutte | Kokoro, e `assistant.voice_piper` con la voce della lingua di Grillo, come riserva |
| nessuna | `general.start_assistant: false` |

### I valori predefiniti

- `reader.engine`: `onecore` su Windows, `piper` sul Mac.
- `assistant.voice_engine`: `reader` su Windows, `kokoro` sul Mac. Così la voce scelta per il lettore, anche una SAPI
  personalizzata, vale per tutti e due.
- `general.start_assistant`: spento su Windows, acceso sul Mac. Vale per chi installa dallo zip e per gli altri account
  del PC: la casella è nella guida, che dirà quanti MB si scaricano.
- `create_package.py` non deve mettere nel `.env` del pacchetto `TTS_BACKEND`, `READER_ENGINE` e i loro nomi
  italiani: all'importazione diventerebbero scelte dell'utente. Oggi `.env.example` contiene `TTS_BACKEND=kokoro`.

### Il download

- Un modulo nuovo, avviato dal supervisore in un thread, confronta quello che le impostazioni richiedono con quello che
  c'è sul disco: assistente acceso → Whisper, classificatore e decisore; motore Piper o Kokoro → quella voce;
  `assistant.voice_piper` scelta → quella voce di riserva.
- Parte da solo se la richiesta viene dall'installatore, o se l'utente ha appena acceso l'assistente o scelto una voce
  nella guida o nelle impostazioni, dove si dice quanti MB sono. La richiesta si ricorda finché non è completa.
- La richiesta è di un account. Gli altri account di un'installazione per tutti non scaricano niente finché non accendono
  l'assistente o scelgono una voce.
- Se un modello manca senza una richiesta, Grillo lo dice una volta e rimanda a una voce nuova del suo menu, «Scarica i
  modelli mancanti», che dice i MB e chiede conferma. Funziona anche con gli aggiornamenti spenti; Grillo+U resta per
  gli aggiornamenti.
- Ordine: Whisper, decisore, classificatore, voce. Con Whisper pronto l'assistente si avvia; gli altri si aggiungono.
- Ogni file ha revisione fissata, dimensione e SHA-256 nel codice, controllati con `modelli.sha256` da una prova, come
  per Piper. Il download interrotto riprende; il file entra al suo posto solo se corretto. Prima si controlla lo spazio.
- Gli host ammessi sono un elenco chiuso: Hugging Face e, per Kokoro, le release di GitHub.
- Senza rete riprova a intervalli crescenti e al prossimo avvio. A voce: inizio con i MB, fine, e un solo avviso di
  errore per sessione. Mai percentuali non richieste.
- Spegnere l'assistente ferma il download. `updates.mode: off` non lo blocca: è una richiesta esplicita.
- `tts.py` smette di scaricare Kokoro per conto suo, e `stt.py` Whisper `small`.
- Gli altri Whisper (`base`, `medium`), scelti a mano nelle impostazioni, si scaricano come oggi con faster-whisper,
  senza SHA-256 fissato: la scelta è la richiesta.

Mentre si scarica, a Grillo+V l'assistente risponde che si sta preparando. Se manca la voce scelta parla quella del
lettore. Senza classificatore vale la grammatica fissa e senza decisore sceglie il modello in rete, come già oggi.

### Dove stanno i file

- **Piper** resta in `{app}\modelli\piper`: lo carica il nucleo con uiAccess. Per tutti gli utenti lo mette al suo posto
  l'attività di sistema, come oggi.
- **Whisper, classificatore, decisore e Kokoro** li carica solo il processo dell'assistente. Vanno nella cartella dei dati
  (`install_mode.data_dir()\modelli`), dove sta già Whisper: nessun permesso in più. Si cercano prima in
  `{app}\modelli`, dove li ha chi aggiorna. Con più account ognuno scarica i suoi.
- L'attività di sistema continua ad accettare la richiesta `kokoro` delle versioni precedenti.

### Chi ha già Grillo

- L'installatore non cancella più `{app}\modelli`; lo stesso vale per `installa.py` (`SYNCED`).
- Passando da per utente a per tutti, `RemovePerUserInstall` conserva anche classificatore, decisore e Kokoro.
- Una volta sola per account, prima di avviare gli altri processi, il supervisore scrive nelle impostazioni dell'utente i
  vecchi predefiniti, solo per quello che è davvero sul disco e dove non c'è già una scelta o un criterio: voce Piper
  della lingua → `reader.engine: piper`; Kokoro → `assistant.voice_engine: kokoro`; Whisper →
  `general.start_assistant: true`. Una prima installazione non ha modelli, quindi non cambia niente. Conta la presenza
  dei file e non la guida, che qualcuno può non aver mai finito. Un segno a parte ricorda che è stato fatto.
- Vale anche per l'aggiornamento del solo codice. `BASE` resta quella di oggi (4) se `modelli.sha256` non cambia.
- L'annuncio delle voci nuove riguarda solo quelle richieste, non più tutto il catalogo.

### La richiesta UAC

Senza Piper la copia sul desktop protetto usa già SAPI5. Il nuovo predefinito la porterebbe però a OneCore quando Piper
c'è: OneCore come SYSTEM non è mai stato misurato, quindi lì `onecore` diventa `sapi5` finché una prova dal vivo non
dice altro.

### Pacchetto e documenti

`create_package.py` non copia più modelli; `--reader-only` resta accettato e non cambia niente. `download_models.py`
resta per sviluppo e controllo degli SHA-256. Si aggiornano testi della guida e delle impostazioni, traduzioni, README,
documenti di installatore, assistente, lettore, aggiornamenti, configurazione e FAQ nelle due lingue, e
`compat-contracts.md`.

## Come si controlla

Prove automatiche: calcolo di quello che manca, ripresa e file sbagliati, file di richiesta dell'installatore, passaggio dei
vecchi predefiniti, ricerca nelle due cartelle, pacchetto senza modelli. Dal vivo su elitedesk:

1. dimensione dell'installatore;
2. prima installazione senza caselle, senza rete: Grillo parla e non scarica;
3. tutte le caselle: download, interruzione, ripresa, assistente che risponde con Kokoro;
4. nei due modi, per utente e per tutti, con un secondo account; installazione silenziosa con e senza `/MERGETASKS`;
5. aggiornamento da 0.2.6, normale e silenzioso: stesse voci, assistente acceso, nessun download;
6. le caselle lette con le frecce, tramite `/VOICELOG`;
7. la voce sulla richiesta UAC senza Piper;
8. la scelta della voce: OneCore, SAPI5 di Microsoft, una SAPI5 a 64 bit di un altro programma, solo voci a 32 bit, NVDA aperto; Grillo parte con la voce scelta.

## Rischi

- Le voci di Windows suonano meno naturali di Piper: è la prima impressione di chi installa. La guida deve dire che ci
  sono altre voci nelle impostazioni.
- Senza una voce nella lingua di Grillo l'installatore avvisa, ma chi va avanti sente una voce in un'altra lingua.
- Far parlare da 64 bit una voce OneCore o di terzi durante l'installazione va provato per primo: se una famiglia non
  funziona lì, l'ascolto si limita alle altre e la voce si può scegliere lo stesso.
- Una rete aziendale può bloccare Hugging Face: lì l'assistente non si attiva.

## Scelte fatte scrivendo il progetto

Non le ha chieste il proprietario: sono da controllare leggendo.

- Le caselle compaiono solo alla prima installazione.
- Ogni account del PC decide per sé; nessuno scarica per la scelta di un altro.
- Le voci Piper e Kokoro nell'installatore dipendono dalla casella dell'assistente. Piper per il lettore si sceglie nelle
  impostazioni.
- L'installazione silenziosa non accende più l'assistente da sola.
- I modelli mancanti hanno una voce nel menu di Grillo.

## Lasciato a chi costruisce

Nomi di moduli e funzioni, forma della richiesta ricordata, intervalli, testi esatti e disposizione dei file di Whisper
(le cartelle già esistenti devono continuare a funzionare).
