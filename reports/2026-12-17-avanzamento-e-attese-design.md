# Barre di avanzamento, fine delle attese e focus

Stato: approvato dal proprietario il 2026-12-17. Riferimento del codice: main a dddd184. Riguarda il lettore su Windows.

## Perché

Alcuni utenti segnalano che durante le operazioni lunghe Grillo non dice a che punto sono, non dice quando finiscono
e non dice dove si trova il focus alla fine. Chi non vede lo schermo non sa se aspettare, se c'è stato un errore o se
il programma attende una risposta.

Cause lette nel codice, non ancora riprodotte dal vivo:

- `Reader._on_signal` considera i cambi ("cambio") solo entro `AFTER_CHANGE` (0,5 s) da un tasto, e il segnale non
  porta con sé la finestra né l'elemento. Una barra che avanza da sola viene scartata.
- Solo TeraCopy ha una sorveglianza sua (`app_modules/teracopy.py`, chiamata da `_watch_turn`).
- Un pulsante che si disattiva, sparisce o cambia nome senza un evento di focus non viene riguardato.
- Gli avvisi delle app non in primo piano vengono scartati da `_announcement`.

## Deciso dal proprietario

- L'avanzamento si dice a voce, ogni 10%.

Il resto è stato proposto e approvato insieme al documento.

## Obiettivi

- Durante un'attesa con una barra si sente a che punto è, senza premere tasti.
- Alla fine si sente che è finita e dove si trova il focus.
- Le stesse informazioni arrivano sulla barra braille.

## Non obiettivi

- Mac e pagine web: in un secondo momento.
- Barre che il programma disegna da sé e non espone a Windows: serve un modulo per programma, come per TeraCopy.
- Attese senza alcuna barra: si ricontrolla solo il focus quando la finestra cambia.

## Da evitare a ogni costo

- Dire "completato" quando l'operazione è fallita o è stata annullata.
- Spostare il focus: un Invio potrebbe premere il pulsante sbagliato.
- Rallentare i tasti, o parlare sopra quello che si sta ascoltando.
- Annunciare barre che non sono attese: volume, batteria, spazio su disco, posizione di un brano.

## Alternative considerate

1. **Sorveglianza generale delle barre (proposta).** Copre ogni programma che espone la barra. Costa letture
   periodiche e richiede un filtro contro gli annunci inutili.
2. **Un modulo per programma.** Preciso, ma copre solo i programmi previsti. Resta per le barre disegnate a mano.
3. **Solo il ricontrollo del focus.** Il più rapido, ma durante l'attesa resta il silenzio.

## Comportamento

### Durante

- Una barra viene seguita quando compare o si muove nella finestra in primo piano.
- È un'attesa solo se il valore è cresciuto almeno due volte. Una barra ferma non si annuncia.
- Si dice la percentuale a ogni decina superata, con almeno 5 secondi tra un annuncio e l'altro. Se intanto ne
  passano diverse, si dice solo l'ultima: "40 per cento".
- Gli annunci non interrompono la voce. Se la voce sta ancora parlando, quello vecchio lascia il posto al nuovo.
- Con più barre nella stessa finestra si segue quella con il nome, altrimenti la più grande. Se una barra torna
  indietro (nuova fase), il conto riparte senza annunciare una fine.
- Barra senza percentuale: "Operazione in corso" dopo 3 secondi, poi ogni 30 secondi.
- Valore fermo per 30 secondi: "Fermo al 40 per cento", una volta sola.

### Fine

| Che cosa succede | Che cosa si dice |
|---|---|
| La barra arriva al massimo | I testi nuovi della finestra (possono dire un errore); se non ce ne sono, "Completato" |
| La barra sparisce prima del massimo e la finestra resta | I testi nuovi della finestra; se non ce ne sono, "Barra di avanzamento scomparsa al 70 per cento" |
| La finestra si chiude prima del massimo | "Finestra dell'operazione chiusa" |
| Barra senza percentuale che sparisce | I testi nuovi; se non ce ne sono, "Attesa terminata" |

Le operazioni finite entro 3 secondi non producono annunci: parla il focus, come oggi.
La barra al massimo che resta ferma vale come fine dopo 1 secondo, e la fine si dice una volta sola.

### Focus

- Dopo la fine, e quando l'elemento attivo si disattiva, sparisce o cambia nome, Grillo riguarda il focus.
- Se il focus o il suo nome è cambiato lo dice dopo l'esito: "Completato. Fine, pulsante".
- Se è lo stesso di prima non lo ripete.
- Se non c'è alcun elemento attivo, dopo 1 secondo dice "Nessun elemento attivo, premi Tab".
- Se l'utente ha premuto un tasto nel frattempo, vale quello che il tasto ha provocato.

### In secondo piano

Un'operazione già seguita continua a esserlo se si passa a un'altra finestra: si dice solo la fine, con il titolo
della finestra davanti. Le barre mai viste in primo piano si ignorano. Al massimo 4 operazioni insieme.

### Impostazione

"Avanzamento delle operazioni", nella sezione generale: "Voce ogni 10%" (predefinita), "Solo la fine", "Spento".
Non tocca il ricontrollo del focus. I suoni non fanno parte di questa versione.

## Come si costruisce

- **`grillo/progress.py`**, nuovo: logica pura, sul modello di `CopyWatch`. Riceve letture e orari, restituisce che
  cosa dire. Si prova senza Windows.
- **`grillo/events.py`**: trova le barre (tipo 50012) di una finestra e ne legge valore, minimo e massimo. `Signals`
  passa anche finestra e oggetto per i cambi di valore, così si sa dove guardare senza scandire di continuo.
- **`grillo/reader.py`**: avvia le letture, una al secondo al massimo, e dice i risultati in voce e braille.
- Le domande ai programmi partono da un thread loro, con un limite di tempo: mai dal thread del lettore e mai dal
  callback di Windows. Se un programma non risponde si salta il giro.
- Le raffiche di eventi si riducono a una richiesta per finestra prima di entrare in coda.
- TeraCopy conserva il suo modulo, e la sorveglianza generale ignora le sue finestre per non dire le cose due volte.
- La copia sul desktop protetto non usa questa funzione.
- Se il programma annuncia da sé lo stesso testo, vale la regola già presente contro le ripetizioni.
- Testi in inglese dentro `_()`, con l'italiano in `grillo/locale`; nei log niente testi dello schermo senza `said()`.

## Prove

- Prove automatiche della logica: decine saltate, intervallo minimo, barra che torna indietro, barra senza
  percentuale, sparizione prima della fine, chiusura, secondo piano, barra ferma che non è un'attesa.
- Prove del lettore: focus perso, pulsante che cambia nome, tasto premuto nel frattempo, programma che non risponde.
- Dal vivo su elitedesk, **prima di scrivere la correzione**, per confermare le cause: copia in Esplora file, un
  installatore, una finestra di prova con barra classica e senza percentuale. Le stesse dopo.
- Confronto dei tempi dei tasti prima e dopo con `tools/bench_reader.py`.

## Da sapere

- Non sappiamo ancora in quali programmi gli utenti hanno notato il problema: va chiesto, e quei programmi vanno
  aggiunti alle prove.
- Le soglie (5, 3, 30 e 1 secondi) sono punti di partenza, da correggere con le prove dal vivo.
