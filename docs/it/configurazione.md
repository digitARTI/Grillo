# Configurazione e diari

Impostazioni, chiavi dei servizi e file dei diari. Torna al [README](../../README.it.md).

## Configurazione

Le impostazioni di lettore e assistente hanno uno schema solo, in `grillo/settings.py`: per
ognuna tipo, predefinito, limiti, etichetta e aiuto. Un valore viene, dal più forte al più debole, da:

1. i criteri bloccati dall'amministratore (`"locked"` in `policies.json`);
2. le variabili d'ambiente e, in sviluppo, il `.env` (modello in `.env.example`);
3. il file dell'utente, `%APPDATA%\Grillo\settings.json`;
4. i criteri predefiniti (`"defaults"` in `policies.json`);
5. il predefinito dello schema.

`policies.json` sta accanto al programma (quelli del pacchetto) e in `%PROGRAMDATA%\Grillo\`
(quelli della macchina, che vincono):

```json
{"defaults": {"reader.rate": 5}, "locked": {"engines.brain.service": "openai"}}
```

Su Windows i file della macchina valgono **solo se li ha messi un amministratore**: la cartella
`%PROGRAMDATA%\Grillo` e ogni file devono appartenere a SYSTEM o al gruppo Administrators, e nessun altro deve poter
cambiare il file o sostituire quello che c'è nella cartella. Un file fatto da un utente standard (in `%PROGRAMDATA%`
chiunque può creare file e cartelle) non vale, e il diario e la diagnostica dicono perché. Va bene una cartella fatta
a mano da un amministratore, con i permessi che eredita da `%PROGRAMDATA%`. Se il proprietario è l'account
dell'amministratore invece del gruppo (alcuni criteri di dominio fanno così), date il file e la cartella al gruppo:
`icacls "%PROGRAMDATA%\Grillo" /setowner *S-1-5-32-544 /T`. Se la cartella c'era già, fatta da un utente,
cancellatela e rifatela da amministratore. Mentre un altro programma tiene aperto il file in modo che nessuno lo
possa leggere, Grillo usa l'ultima copia letta, tenuta nel profilo dell'utente
(`%LOCALAPPDATA%\Grillo\criteri-macchina.json`).

**I nomi della 0.1.x valgono ancora, per sempre**, nei criteri: allo stesso livello (accanto al programma, o in
`%PROGRAMDATA%\Grillo\`) valgono **tutti e due** i file, `policies.json` e `criteri.json`, se ci sono. Un blocco o
un predefinito di uno dei due vale; dove dicono cose diverse sulla stessa impostazione vince `criteri.json` (il file
che l'amministratore aveva già), e il diario e la diagnostica lo segnalano. Così un `policies.json` nuovo, anche
vuoto, non toglie mai un blocco: in `%PROGRAMDATA%` un utente qualsiasi può creare file. In tutti e due i file valgono le sezioni
`predefinite`/`bloccate` e le chiavi e i valori italiani (`"bloccate": {"lettore.velocita": 5}`). Se lo stesso
file ha la chiave italiana e quella inglese, vince l'inglese. Chi gestisce PC con Grillo 0.1.x e PC con
questa versione tiene `criteri.json` con i nomi italiani, che leggono tutti: la 0.1.x non conosce i nomi
inglesi (li segnala come impostazione sconosciuta). La tabella dei nomi vecchi e nuovi è in
[compat-contracts.md](../compat-contracts.md) (in inglese), sezione 7.A.

Le **chiavi** dei servizi non vanno nei file: stanno nella Gestione credenziali di Windows. Quelle che c'erano
già nella 0.1.x tengono per sempre il loro nome, `Grillo:<impostazione della 0.1.x>` (per esempio
`Grillo:servizi.openai.chiave` per `services.openai.key`), così le ritrova anche una versione rimessa
indietro. Le variabili d'ambiente (`OPENAI_API_KEY`...) valgono anche per loro.

In sviluppo (accanto al codice c'è `.git`) il `.env` vale come sempre. Nel pacchetto installato il
`.env` si importa al primo avvio, e di nuovo se cambia (un aggiornamento): i valori nel file
dell'utente, le chiavi nelle credenziali. L'importazione **riempie solo quello che l'utente non ha
impostato**: un'impostazione già nel file dell'utente, o una chiave già nelle credenziali, resta
com'è, così un aggiornamento non disfa mai le scelte dell'utente. Una variabile vuota
(`KOKORO_VOICE=`) non si importa: l'impostazione resta predefinita, che per le voci è la voce della
lingua di Grillo. Poi il `.env` non si legge più. `--import-env`, lanciato a mano, sostituisce i
valori che ci sono già. Valgono anche i nomi di variabile della 0.1.x
(`LETTORE_VELOCITA`, `COMPATIBILE_API_KEY`, `GRILLO_SCELTA_LOCALE`...): se ci sono il nome nuovo e
quello vecchio, vince il nuovo. `GRILLO_SETTINGS` e `GRILLO_POLICIES` (o `GRILLO_IMPOSTAZIONI` e
`GRILLO_CRITERI`) indicano un altro file, o nessuno con `none` (o `nessuno`).

```
.venv\Scripts\python -m grillo.settings                 valori, da dove vengono, problemi
.venv\Scripts\python -m grillo.settings --schema        tutto lo schema in una tabella
.venv\Scripts\python -m grillo.settings --import-env    importa il .env (anche in sviluppo)
.venv\Scripts\python tools\check_settings.py            le prove (senza tasti né rete)
```

### Voci e assistente su Windows

Su Windows il pacchetto non ha modelli, quindi due predefiniti non sono quelli del Mac, e l'assistente è
spento su entrambi:
- `reader.engine`: `onecore` su Windows (le voci di Windows), `piper` sul Mac;
- `assistant.voice_engine`: `reader` su Windows (motore e voce del lettore, anche una SAPI5 personalizzata),
  `kokoro` sul Mac;
- `general.start_assistant`: spento su Windows e sul Mac (sul Mac era acceso fino alla 0.2.22).

Valgono anche per chi installa dallo zip e per gli altri account del PC. Al primo avvio le scelte dell'installatore
diventano impostazioni dell'account che ha installato, e vincono sui valori rimasti da un'installazione precedente
([installatore.md](installatore.md#voci-e-modelli-a-richiesta)). Chi aveva già Grillo tiene i predefiniti di prima per
quello che c'è sul disco: `general.old_defaults_kept` (avanzata) dice che è stato fatto, una volta per account. Sul
Mac lo stesso segno riguarda solo l'assistente: resta acceso per chi, prima di questa versione, aveva finito la
procedura guidata o avviato l'assistente senza scegliere. Il `.env` del pacchetto non nomina motori della voce (`TTS_BACKEND`, `READER_ENGINE` e i loro nomi vecchi): importati,
diventerebbero scelte dell'utente.

Un'impostazione che ha bisogno di un download (l'assistente, una voce Piper o Kokoro) è una richiesta solo quando la fa
la persona: nella finestra, che prima chiede con i megabyte, o nella procedura guidata. **Un valore fissato dai criteri
della macchina non è una richiesta**: se `general.start_assistant` è acceso in `policies.json`, ogni account conferma
il download con «Scarica i modelli mancanti…» nel menu di Grillo, e Grillo dice all'avvio che cosa manca.

### Lingua

Grillo parla e scrive in italiano e in inglese. L'impostazione `general.language` (categoria Generale, «Lingua di
Grillo») vale `auto`, `en` o `it`:

- `auto` (predefinita): italiano se Windows è in italiano, inglese per qualsiasi altra lingua di Windows;
- `en` o `it`: sempre quella lingua.

Il cambio vale dal prossimo avvio di Grillo. La lingua sceglie anche le voci predefinite, la tabella braille, la
lingua che Whisper trascrive e le parole dei comandi detti. Un amministratore può fissarla con i criteri
(`{"locked": {"general.language": "it"}}`). Per lo sviluppo e le prove, la variabile d'ambiente `GRILLO_LANGUAGE`
(`en` o `it`) vince sull'impostazione.

### Dalla 0.1.x a questa versione

Al primo avvio dopo l'aggiornamento Grillo **copia** i file dell'utente con i nomi nuovi e **lascia com'erano
quelli vecchi**: `impostazioni.json` diventa `settings.json` (chiavi, valori e impronta del `.env` importato
tradotti), `tasti.json` diventa `keys.json`, `dizionario.json` diventa `dictionary.json`, `etichette.json`
diventa `labels.json`, `cronologia.jsonl` diventa `history.jsonl`. La copia si fa solo se il file nuovo non
c'è ancora, file per file: un file che la 0.1.x crea per la prima volta durante un ritorno indietro si copia quando
torna la versione nuova. Il diario dice cosa ha copiato, e avvisa quando un file vecchio è più recente della sua
copia (cambiato dopo un ritorno indietro: non si legge). `cronologia.jsonl` si copia solo se la cronologia è accesa;
spenta, un `history.jsonl` rimasto si toglie. Spegnere o cancellare la cronologia toglie anche `cronologia.jsonl`.
I file scritti a mano (`braille.json`, `braille_tasti.json`) non si copiano: valgono così come sono, con i nomi
italiani (vedi [lettore.md](lettore.md#barra-braille)).

Così, se si torna alla versione di prima (Grillo+N > Torna alla versione precedente, o un aggiornamento che
non parte), la 0.1.x ritrova le impostazioni com'erano al momento dell'aggiornamento. Il prezzo:
- quello che si cambia nella versione nuova non si vede nella 0.1.x rimessa;
- quello che si cambia nella 0.1.x dopo un ritorno indietro **non passa** alla versione nuova quando torna:
  il suo file c'è già, e la copia non si rifà. Per riportarlo, si cancella il file nuovo (per esempio
  `settings.json`) con Grillo chiuso: al prossimo avvio si copia di nuovo da quello vecchio.

Di solito però si cambiano dalla **finestra delle impostazioni**
([grillo/ui/settings_window.py](../../grillo/ui/settings_window.py)), che
si apre con Grillo+N > Impostazioni, dall'icona o dal menu Start, «Impostazioni di Grillo» (`python -m grillo
--settings`; vale anche `--impostazioni`, dei collegamenti della 0.1.x). Il nome del collegamento segue la lingua
scelta nell'installatore: in inglese è «Grillo Settings». È costruita dallo schema:
- a sinistra le categorie, a destra un controllo con il suo nome per ogni impostazione;
- le avanzate compaiono con una casella;
- le chiavi dicono solo se ci sono;
- quelle fissate dall'amministratore o da una variabile d'ambiente si vedono ma non si cambiano.

Con Applica i processi rileggono le impostazioni e applicano subito quelle che possono, cioè
velocità, volume, eco, tasto Grillo, dizionario e overlay. Per le altre la finestra propone di
riavviare il lettore o l'assistente. Ci sono anche «Ascolta la voce», «Prova il collegamento» ed
esportazione e importazione senza chiavi (`grillo-settings.json`; si importa anche un file esportato dalla 0.1.x,
ma non il contrario: la 0.1.x non trova niente da importare in un file di questa versione, e lo dice). Il
dizionario di pronuncia sta in `dictionary.json` accanto alle impostazioni, e la cronologia, se è accesa, in
`history.jsonl`.

Un valore sbagliato non ferma Grillo: si salta e vale il livello sotto, un numero fuori dai
limiti si porta al limite, e il diario lo dice. Fa eccezione il servizio dei motori: scritto male,
ferma l'assistente.


## Aggiornamenti

L'impostazione `updates.mode` (categoria Aggiornamenti) vale `ask`, `notify` o `off` (valgono anche `chiedi`,
`avvisa` e `spento` della 0.1.x). Un amministratore può fissarla con i criteri: `{"locked": {"updates.mode": "off"}}`. Il resto è in
[aggiornamenti.md](aggiornamenti.md).

## Log

Ogni domanda, passaggio del modello (tempo, ragionamento, strumenti scelti) e
risultato degli strumenti finisce in `logs\grillo.log` (ultimi 4 MB). Ogni processo ha il suo diario in `logs\`
(vedi [assistente.md](assistente.md#grillo-intero)). I messaggi dei diari sono in inglese semplice, qualunque sia la
lingua di Grillo.

I diari non conservano i tuoi testi: quello che dici e scrivi, quello che Grillo ti legge, i titoli delle finestre e le
risposte compaiono solo come lunghezza (`<12 characters>`). Per cercare un guasto puoi farli scrivere per intero con
«Scrivi i testi nei diari» (`security.log_texts`, tra le impostazioni avanzate): poi spegnilo di nuovo, e rileggi i
diari prima di mandarli a qualcuno. I diari scritti dalle versioni precedenti contengono ancora quei testi finché non
vengono sostituiti, o finché non li cancelli. Un errore può comunque nominare un file o riportare un pezzo dei dati che
lo hanno causato.

Ogni diario dice, all'avvio di ogni processo e quando l'impostazione cambia, se i testi ci sono. Per mandare i diari premi
Grillo+Maiuscolo+N: il file che crea ha le ultime righe di tutti, senza il tuo nome utente, il nome del PC, le chiavi e
gli indirizzi email (vedi «App che il lettore non legge» in [lettore.md](lettore.md)).
