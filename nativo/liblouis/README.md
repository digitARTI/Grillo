# liblouis

La libreria che traduce il testo in braille (grillo/braille_traduci.py). È di terzi, con la licenza
LGPL-2.1-or-later (testo in `COPYING.LESSER`).

- `liblouis.dll`: dalla release ufficiale 3.40.0, file `liblouis-3.40.0-win64.zip`
  (https://github.com/liblouis/liblouis/releases/tag/v3.40.0), cartella `bin`, senza modifiche.
  Il codice sorgente è a https://github.com/liblouis/liblouis (tag `v3.40.0`).
- `tables/`: dallo stesso zip (`share/liblouis/tables`), senza modifiche, solo le tabelle italiane
  `it-it-comp6.utb` e `it-it-comp8.utb` con i file che includono; le tabelle inglesi `en-ueb-g1.ctb` e
  `en-us-comp8.ctb`, con i file che includono, dalla cartella `tables` del tag `v3.40.0` su GitHub, senza
  modifiche.

La DLL è un file separato e sostituibile: chi vuole può metterne un'altra versione compatibile al suo
posto. Arriva con l'installatore, non con gli aggiornamenti del solo codice. Senza di lei Grillo usa la
tabella a 8 punti di riserva (grillo/braille_tabella.py, generata con tools/genera_tabella_braille.py).
