# Contribuire a Grillo

Grazie. Grillo è fatto per essere usato senza vista, quindi la regola numero uno vale per ogni
modifica: **tutto deve funzionare solo con la tastiera e deve dire con la voce quello che
succede.**

## Regole di accessibilità

- Ogni finestra ha un nome, un controllo che riceve il focus subito e un ordine di Tab logico.
- Ogni controllo ha un nome accessibile (`setAccessibleName`) e, se serve, una descrizione.
- Uno stato che cambia (errore, fine di un lavoro, attesa lunga) viene detto con la voce di
  Grillo. Mai solo con il colore o con una finestra che sparisce da sola.
- Gli errori si dicono in italiano semplice, con quello che si può fare. Niente nomi di
  eccezioni o percorsi tecnici nel messaggio detto; i dettagli vanno nel diario.
- Un'azione rischiosa chiede una conferma a voce.

## Come si prova

Su Windows, con il `.venv` creato come nel README:

```
.venv\Scripts\python -m pyflakes grillo tools
.venv\Scripts\python tools\prova_impostazioni.py
.venv\Scripts\python tools\prova_finestre.py
.venv\Scripts\python tools\prova_unica.py
```

Le prove non usano la tastiera né la rete. `tools\bench_*.py` e `tools\prova_revisione.py` invece
prendono la tastiera: non vanno lanciati mentre si lavora (vedi [docs/sviluppo.md](docs/sviluppo.md)).

## Come si propone una modifica

1. Apri una segnalazione per descrivere il problema o l'idea.
2. Fai una modifica piccola per volta, con la sua prova se si può.
3. Nel messaggio del commit scrivi che cosa cambia e perché, in italiano o in inglese.

Il codice e i commenti sono in italiano. Con la licenza GPL-3.0-or-later, ogni contributo viene
distribuito con la stessa licenza.
