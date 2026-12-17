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
