# Calendari di Windows: quattro controlli che tacevano (2026-12-19)

Segue il resoconto «Date e orari» dello stesso giorno, sezione «Cosa resta», punti 1-4.

## Prima e dopo (dal vivo, elitedesk, Windows 10 22H2, italiano)

| Dove | Prima | Ora |
|---|---|---|
| WinForms MonthCalendar, Tab | «pannello» (o niente) | «calendario, giovedì 5 marzo 2026» |
| MonthCalendar, frecce e Pagina giù | niente | «venerdì 6 marzo 2026», «venerdì 13 marzo 2026», «lunedì 13 aprile 2026» |
| WinForms DateTimePicker, Destra/Sinistra | niente | «marzo», «anno 2026», «marzo» (anche data lunga, data e ora, giorno della settimana) |
| DateTimePicker dell'ora | niente | «minuti 5», «secondi 7» |
| Calendario della barra (Win+Alt+D), frecce | «19, non selezionato» | «domenica 20 dicembre 2026, non selezionato» |
| Calendario della barra, giorni del mese prima | «28, non selezionato» | «sabato 28 novembre 2026, non selezionato» |
| WPF DatePicker, campo | «campo di testo, 5 marzo 2026» | «Data di consegna, campo di testo, 5 marzo 2026» |
| WPF, Grillo+B | ogni giorno due volte («lunedì 30 marzo 2026, pulsante», «30»), il segnaposto «<Inserire testo qui>» al posto della data | ogni giorno una volta; «Data di consegna, campo di testo, 5 marzo 2026» |

Ultimo giro di `tools/bench_dates.py` col codice finale: `winforms` 48/50, `wpf` 12/12, `calendario_barra` 14/14.
I due «no» di `winforms`: Alt+Giù apre il calendario a discesa in silenzio (parla alla prima freccia, come prima di
questo lavoro); Grillo+Tab sul primo selettore ha il testo scritto («05/03/2026») ma la voce registrata vuota, un
problema di tempi del banco: negli altri quattro giri lo stesso passo diceva «5 marzo 2026».

## Come

- `grillo/control_messages.py` (nuovo): domande a un controllo classico coi suoi messaggi, con `SendMessageTimeout`
  (300 ms, si arrende se il programma è bloccato). Per i messaggi che scrivono la risposta in memoria del programma,
  presta memoria dentro il processo (`VirtualAllocEx`), legge (`ReadProcessMemory`) e la restituisce; se il programma
  non risponde in tempo la memoria resta prestata, perché la risposta potrebbe arrivare dopo. Solo sui thread che
  interrogano i programmi (`events._ask`), mai su quello del lettore.
- `grillo/month_calendar.py` (nuovo): `MCM_GETSELRANGE` (il MonthCalendar di WinForms permette più giorni, 7 di
  base) o `MCM_GETCURSEL`; solo nella vista dei giorni (`MCM_GETCURRENTVIEW`). Un intervallo si dice «da … a …».
  Risponde in meno di un millisecondo.
- `grillo/date_picker.py` (nuovo): il selettore non dice in nessun modo la parte attiva (niente eventi, figli,
  proprietà: provato). La parte è disegnata col colore della selezione: Grillo copia dallo schermo il rettangolo del
  selettore, trova le colonne di quel colore e quelle del testo, e capisce quale pezzo della data c'è sotto. Se il
  selettore disegna i pezzi distanziati (data lunga) usa i gruppi di colonne; se li disegna attaccati (05/03/2026)
  misura il testo col carattere dei dialoghi e lo stira sulla larghezza vera (il carattere del programma non si può
  usare da un altro processo). Che cosa sia il pezzo (giorno, mese…) lo dice la data del selettore
  (`DTM_GETSYSTEMTIME`): «03» è il mese se il mese è marzo; un numero vicino ai due punti è dell'ora.
- `grillo/events.py`: `_dates` aggiunge queste informazioni solo per quei controlli; per i giorni del calendario
  moderno legge le intestazioni di colonna (giorno della settimana) e di riga (mese e anno) del `TableItem`.
- `grillo/reader.py`: Sinistra/Destra in un selettore dicono la parte raggiunta (`_moved_part`), anche quando il
  selettore mostra l'anno a quattro cifre mentre ci si è sopra (prima avrebbe ripetuto tutta la data). Grillo+B non
  ripete il testo che mostra il nome o il valore dell'elemento appena letto, e dà al campo del DatePicker il nome del
  controllo.
- `grillo/focus.py`: `calendar_day`, `shows_name_of`, e il nome del campo `PART_TextBox` di WPF.
- `grillo/dates.py`: `said_date` e `said_range` per una data data come numeri.
- Testi nuovi in italiano: «giorno {day}», «anno {year}», «ore {hour}», «minuti {minute}», «secondi {second}».

## Prove automatiche

- `tests/test_calendars.py` (nuovo, 42 casi): risposte dei controlli, tipi dei pezzi in vari formati (anche inglese,
  ora con AM/PM, data e ora dove giorno e minuti valgono entrambi 5), colonne e gruppi della figura, cosa dice il
  lettore con Destra/Sinistra, Grillo+B su un calendario e su un DatePicker WPF.
- Mac (macOS 26): `pytest -q tests` 3433 superati, 899 saltati, 1 fallito (`check_updates`: manca pip nel venv uv,
  ambiente); `ruff check` pulito; `tools/i18n.py check` completo.
- Windows (elitedesk, Windows 10 Pro 22H2): `pytest -q tests` 3769 superati, 260 saltati, 1 fallito (`check_updates`:
  «La firma dell'aggiornamento non è valida»; fallisce uguale sul codice di partenza, ambiente); `tools/i18n.py
  check` completo. `ruff` non è installato nell'ambiente comune di elitedesk: girato solo sul Mac.

## Cosa resta

1. DateTimePicker: il metodo dei pixel vale per lo schermo al 100% e i colori di sistema normali; non provato con
   lo schermo ingrandito, il contrasto elevato o la casella di spunta (`ShowCheckBox`).
2. MonthCalendar nelle viste mese/anno/decennio (clic sul titolo): le frecce lì non dicono niente.
3. Alt+Giù su un DateTimePicker apre il calendario a discesa in silenzio; parla alla prima freccia.
4. WinForms TextBox: Ctrl+Destra dopo Grillo+Su dice «vuoto» (visto durante le prove, non toccato).
5. Windows 11 non provato.
