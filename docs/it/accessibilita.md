# Accessibilità: stato e lavoro da fare

Grillo è fatto per chi non vede. Prima della pubblicazione tutto il codice è stato riletto con
questo criterio, parte per parte: finestre Qt, overlay, installatore, lettore, voce, assistente,
file di avvio. Questo documento dice che cosa è stato corretto e che cosa resta da fare. Torna al
[README](../../README.it.md).

La revisione è stata fatta leggendo il codice, non con un lettore di schermo reale. Va confermata
su Windows con NVDA, l'Assistente vocale e Accessibility Insights. Chi lo fa può scrivere i risultati in una
segnalazione: è il contributo più utile che si possa dare.

## Corretto prima della pubblicazione

- I pulsanti dell'installatore si raggiungono con Tab e si attivano con Invio e Spazio. Il focus
  parte su «Installa». Esc annulla.
- Tutti i pulsanti hanno un nome accessibile, anche quelli con la sola icona.
- L'installatore parla con la voce di Windows, perché Grillo non è ancora in esecuzione: apertura,
  avanzamento ogni quarto, esito finale. Il titolo della finestra cambia a fine lavoro.
- La barra di avanzamento è una vera barra, con nome e valore.
- Gli errori dell'installatore sono in parole semplici, con il file dove sta il dettaglio.
- Ogni pagina della procedura guidata ha un testo raggiungibile con Tab, letto insieme al titolo.
- Messaggi di errore a voce senza testo tecnico: microfono, trascrizione, avvio dell'assistente.
- Se la tastiera di Grillo non parte, il saluto lo dice.
- La conferma a voce (S o N; Y o N in inglese) si dice anche a voce spenta.
- Conflitti di mnemonici (Alt + lettera) nel dizionario e nella procedura guidata.
- «Togli», «Copia tutto» e il ripristino di un tasto dicono che cosa è successo. «Cancella la
  cronologia» chiede conferma.
- Il campo «Scrivi a Grillo» dell'overlay ha un nome. «Install Grillo.cmd» (nella 0.1.x «Installa
  Grillo.cmd») e `avvia.bat` dicono
  che cosa fanno e non si chiudono in silenzio se manca qualcosa.

## Corretto dopo la pubblicazione

- **Tasto Grillo.** Due scelte che NVDA, JAWS e l'Assistente vocale di Windows non usano: il tasto Applicazioni e Bloc Scorr.
  La procedura guidata lo dice. Grillo controlla ogni 30 secondi se è stato aperto un altro lettore
  e lo dice una volta.
- **Voce muta.** Se la voce o l'uscita audio non partono, o il lettore non si avvia del tutto, Grillo
  suona tre toni bassi, che non dipendono dalla sintesi.
- **Volume.** Con i tasti non si arriva più a zero (minimo 10).
- **Conferma a voce.** Un tasto sbagliato ripete la domanda intera. Se il tempo scade, Grillo dice
  «Tempo scaduto, non ho fatto niente».
- **Finestre senza il lettore di Grillo.** Gli esiti (ricerca dei modelli, dizionario salvato e simili) sono
  annunciati anche come evento di accessibilità di Qt, così li sente chi usa NVDA o l'Assistente vocale di Windows. Con le
  versioni di Qt più vecchie della 6.8 si usa la descrizione del controllo che cambia.
  Non provato con un lettore vero.
- **Lingua.** Grillo parla italiano e inglese, scelti dalla lingua di Windows o dalle impostazioni. I messaggi
  sono brevi e detti a voce, nella lingua dell'utente. Gli errori sono in parole semplici, senza nomi di eccezioni
  o percorsi tecnici; i dettagli vanno nel diario, in inglese.

## Ancora da fare, dal più importante

1. **Convivenza con un altro lettore.** Non esiste ancora una modalità che tolga a Grillo la voce o i tasti
   quando NVDA, JAWS o l'Assistente vocale di Windows sono accesi: oggi Grillo lo dice e basta. Da provare su Windows con i
   tre lettori, con il tasto Applicazioni e con Bloc Scorr (su molti portatili mancano).
2. **Overlay.** I suoi pulsanti restano senza focus di proposito (non deve rubare il primo
   piano), quindi si usano solo con i tasti di Grillo. Il testo della risposta è disegnato a mano e
   non è esposto agli altri lettori di schermo. Contrasto del testo secondario, alto contrasto di
   Windows e testo ingrandito non sono gestiti.
3. **Richiesta di conferma con l'overlay spento.** Va verificato che sia sempre detta a voce dal
   lettore. Mancano gli avvisi a metà dei 30 secondi.
4. **Silenzi lunghi.** Durante gli strumenti e il caricamento dei modelli non c'è voce né suono
   periodico. Il primo scaricamento dei modelli non lo annuncia.
5. **Errori in rete.** «Il mio cervello non risponde» vale per rete assente, chiave rifiutata ed
   errore del servizio: vanno distinti.
6. **Voce.** Mancano pausa e ripresa, la ripetizione dell'ultima frase del lettore e il cambio
   voce da tastiera. I testi in un'altra lingua sono letti
   con la voce della lingua di Grillo.
7. **Impostazioni.** Lo stato della chiave («impostata», «non impostata») sta in un testo che i
   lettori di schermo non leggono. Cambiare servizio con le frecce lancia una ricerca di rete per
   ogni freccia. Il dizionario scarta le modifiche alla chiusura senza chiedere.
8. **Segni di spunta.** «Voce in pausa» e «Mostra l'overlay» nel menu non mostrano lo stato.
