# Configurazione e diari

Impostazioni, chiavi dei servizi e file dei diari. Torna al [README](../README.md).

## Configurazione

Le impostazioni di lettore e assistente hanno uno schema solo, in `grillo/impostazioni.py`: per
ognuna tipo, predefinito, limiti, etichetta e aiuto in italiano. Un valore viene, dal più forte al
più debole, da:

1. i criteri bloccati dall'amministratore (`"bloccate"` in `criteri.json`);
2. le variabili d'ambiente e, in sviluppo, il `.env` (modello in `.env.example`), come prima;
3. il file dell'utente, `%APPDATA%\Grillo\impostazioni.json`;
4. i criteri predefiniti (`"predefinite"` in `criteri.json`);
5. il predefinito dello schema.

`criteri.json` sta accanto al programma (quelli del pacchetto) e in `%PROGRAMDATA%\Grillo\`
(quelli della macchina, che vincono):

```json
{"predefinite": {"lettore.velocita": 5}, "bloccate": {"motori.cervello.servizio": "openai"}}
```

Le **chiavi** dei servizi non vanno nei file: stanno nella Gestione credenziali di Windows, alla
voce `Grillo:<impostazione>` (per esempio `Grillo:servizi.openai.chiave`). Le variabili
d'ambiente (`OPENAI_API_KEY`...) valgono anche per loro.

In sviluppo (accanto al codice c'è `.git`) il `.env` vale come sempre. Nel pacchetto installato il
`.env` si importa al primo avvio, e di nuovo se cambia: i valori nel file dell'utente, le chiavi
nelle credenziali. Poi non si legge più.

```
.venv\Scripts\python -m grillo.impostazioni                 valori, da dove vengono, problemi
.venv\Scripts\python -m grillo.impostazioni --schema        tutto lo schema in una tabella
.venv\Scripts\python -m grillo.impostazioni --importa-env   importa il .env (anche in sviluppo)
.venv\Scripts\python tools\prova_impostazioni.py            le prove (senza tasti né rete)
```

Di solito però si cambiano dalla **finestra delle impostazioni**
([grillo/interfaccia/finestra_impostazioni.py](grillo/interfaccia/finestra_impostazioni.py)), che
si apre con Grillo+N > Impostazioni, dall'icona o dal menu Start. È costruita dallo schema:
- a sinistra le categorie, a destra un controllo con il suo nome per ogni impostazione;
- le avanzate compaiono con una casella;
- le chiavi dicono solo se ci sono;
- quelle fissate dall'amministratore o da una variabile d'ambiente si vedono ma non si cambiano.

Con Applica i processi rileggono le impostazioni e applicano subito quelle che possono, cioè
velocità, volume, eco, tasto Grillo, dizionario e overlay. Per le altre la finestra propone di
riavviare il lettore o l'assistente. Ci sono anche «Ascolta la voce», «Prova il collegamento» ed
esportazione e importazione senza chiavi. Il dizionario di pronuncia sta in `dizionario.json`
accanto alle impostazioni, e la cronologia, se è accesa, in `cronologia.jsonl`.

Un valore sbagliato non ferma Grillo: si salta e vale il livello sotto, un numero fuori dai
limiti si porta al limite, e il diario lo dice. Fa eccezione il servizio dei motori: scritto male,
ferma l'assistente come prima.


## Aggiornamenti

L'impostazione `aggiornamenti.modo` (categoria Aggiornamenti) vale `chiedi`, `avvisa` o `spento`. Un amministratore può
fissarla con i criteri: `{"bloccate": {"aggiornamenti.modo": "spento"}}`. Il resto è in
[aggiornamenti.md](aggiornamenti.md).

## Log

Ogni domanda, passaggio del modello (tempo, ragionamento, strumenti scelti) e
risultato degli strumenti finisce in `logs/grillo.log` (ultimi 4 MB).
