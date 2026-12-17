# Barre di avanzamento: prova dal vivo

Elitedesk, Windows 10 Pro 22H2, 17 dicembre 2026. Lettore vero, muto, in italiano. Banco: `tools/bench_progress.py`.

## Prima della correzione (main a dddd184)

Il problema si riproduce in tutti gli otto scenari: si sente solo il focus iniziale, "Prova avanzamento. Avanti,
pulsante", e poi niente fino alla fine, per 12 secondi di barra e 6 di ascolto dopo.

| Scenario | Dopo il focus iniziale | Eventi di Windows |
|---|---|---|
| percent, phases, vanish | niente | un "valore" a ogni passo della barra (69-200) |
| marquee | niente | nessuno dalla barra |
| closed | solo la finestra che torna davanti | 69 valori, poi il primo piano |
| focus-disabled | niente | uno "stato" dal pulsante |
| focus-renamed | niente | due "nome" dal pulsante |
| background | solo la seconda finestra | 100 valori anche da dietro |

Programmi veri:

| Programma | Finestra | Barra in UI Automation | Intervallo | Ricerca | Detto da Grillo |
|---|---|---|---|---|---|
| Copia di Windows (4 GB) | `OperationStatusWindow` | `CCProgressBar` | 0-1000 | 31-45 ms | focus, poi niente fino alla chiusura |
| Inno Setup (960 MB) | `TWizardForm` | `TNewProgressBar` | 0-65535 | 290-360 ms | focus, poi niente fino alla chiusura |

## Che cosa ne segue

- Gli eventi ci sono e UI Automation vede le barre: l'intervento previsto è possibile.
- La barra senza percentuale dice comunque 0 su 0-100: va riconosciuta dallo stile della finestra (`PBS_MARQUEE`).
- Una ricerca può costare 300 ms: una barra già trovata si rilegge da sola, senza cercare di nuovo.
- Tutti e due i programmi veri chiudono la finestra appena finiscono.

## Dopo la correzione

Stesso PC, stesso banco, con quattro scenari in più. Le frasi dopo quella del focus iniziale:

| Scenario | Percentuali | Fine |
|---|---|---|
| percent | 20, 60 per cento | Completato |
| marquee | Operazione in corso | Attesa terminata |
| vanish | 10, 40 per cento | Barra di avanzamento scomparsa al 63 per cento |
| phases | 40, poi di nuovo 40 per cento | Completato, una volta sola |
| closed | 10, 40 per cento | Finestra dell'operazione chiusa |
| focus-disabled | 20, 60 per cento | Completato, poi Nessun elemento attivo, premi Tab |
| focus-renamed | 10, 50, 90 per cento | Completato. Fine, pulsante |
| background | 10 per cento, poi silenzio | Prova avanzamento: Completato |
| minimised (ridotta a icona) | 10 per cento, poi silenzio | Prova avanzamento: Completato |
| blocked (ferma 7 secondi) | 20 per cento | Completato, quando riparte |
| two-bars (file e totale) | 20, 60 per cento | Completato, solo alla fine del totale |
| error (errore prima del 100%) | 20, 60 per cento | Errore: 3 file non copiati |

Programmi veri:

- **Copia di Windows**, 15.000 file piccoli: ogni 10% dal 10 al 90, poi l'esito.
- **Inno Setup**, 960 MB: 30 e 70 per cento, poi «Finestra dell'operazione chiusa»: chiude la finestra prima del 100%.
- **Copia di Windows, 4 GB**: solo la fine. Con il disco saturo le voci di Windows impiegano fino a 10 secondi per una
  frase, anche senza Grillo (misurato con una copia semplice), e le percentuali aspettano la voce.

Falsi annunci, in Impostazioni (archiviazione, aggiornamenti, alimentazione, audio), Questo PC, Pannello di controllo e
mixer del volume: al primo giro «Operazione in corso» ogni 30 secondi nella pagina Alimentazione, per una barra della
pagina precedente che rispondeva vuota. Corretto, e al secondo giro nessun annuncio.

Non provati: un lettore multimediale (nessuno si è aperto sul PC), la voce udibile, una barra braille vera, Windows 11.
