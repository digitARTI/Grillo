# Grafici di Gestione attività: prova dal vivo

Data: 14 dicembre 2026. PC: elitedesk (Windows 10 Pro 22H2, in italiano, Intel HD Graphics 530, un disco, una
scheda Ethernet), sessione grafica di adminmatto, tema delle app chiaro. Codice: branch
`claude/ricerca-grafici-be6402` (compiti 1-5 del [piano](2026-12-14-grafici-piano.md)).

## Come è stata fatta

- **Installazione per tutti gli utenti**, con il permesso dell'utente: installatore costruito su elitedesk dal
  branch (`create_package.py --reader-only`, `create_installer.py`), installato con
  `/VERYSILENT /SUPPRESSMSGBOXES /NORESTART /ALLUSERS`. Il lanciatore `grillo_lettore.exe` risulta firmato
  («Valid», `CN=Grillo (firma locale di questo PC)`), il certificato è nelle radici del PC e l'attività
  `\Grillo\Aggiorna` c'è.
- **Due ritocchi solo per la prova**, nella copia in `Program Files`: il lettore accetta i tasti mandati da un
  programma (`also_injected=True`), e ogni frase detta va con l'ora in `%TEMP%\grillo-diario.txt`. Grillo è
  stato avviato per adminmatto da un'attività pianificata, senza privilegi, come lo avvia il menu Start.
- **Un programma di guida** (elevato, nella stessa sessione) apre Gestione attività, va su Prestazioni, aspetta
  40 secondi e, per CPU, Memoria, Disco 0, Ethernet e GPU 0: annota i testi di Gestione attività, manda
  Grillo+Maiusc+G e poi Fine, Sinistra due volte, Pagina su, Inizio, Giù, Su, S, M, Maiusc+M, meno, Sinistra,
  più, R, Tab, Maiusc+Tab, C, Esc; infine legge gli appunti.

## Che cosa è uscito

**Primo giro: nessun grafico.** Grillo leggeva Gestione attività (diceva «CPU 15%, pulsante»: uiAccess
funziona), ma Grillo+Maiusc+G rispondeva sempre «Non trovo un grafico qui». Causa: `UiaNode.children` usava
`FindAll`, che dà la vista «controlli» di UI Automation, anche con una condizione sempre vera e con
`RawViewCondition`. In quella vista mancano i due contenitori delle pagine (`performancetab_tables`,
`performancetab_graphs`), e il modulo credeva che la scheda Prestazioni non fosse aperta. Le prove sul Mac non
lo vedevano perché gli alberi finti sono quelli della vista completa dell'esplorazione. Correzione: i figli si
leggono con `RawViewWalker` (commit 9d6c4b9), con una prova che fallisce se si torna a `FindAll`.

**Secondo giro: funziona su tutte le pagine.** Grillo+Maiusc+G parla dopo circa 0,2 secondi (lettura
dell'albero intorno ai 90 ms). Le frasi, per la CPU:

- «Grafico CPU, ultimi 60 secondi, valori misurati da Grillo. Adesso 18%, minimo 5%, massimo 36%, 26 secondi
  fa, in salita» (Gestione attività scriveva 16%: scarto di 2 punti, sotto i 5 attesi);
- frecce: «meno 1 secondo, 22%», «meno 12 secondi, 34%»; S: «Minimo 5%, 35 secondi fa. Massimo 36%, 26 secondi
  fa. Media 16%. In salita.»; M e Maiusc+M portano al massimo e al minimo;
- meno: «Grafico CPU, ultimi 10 minuti…», e Sinistra lì dice «meno 10 secondi, 16%, punta 34%»; più torna ai 60
  secondi;
- C: «Dati copiati», e negli appunti c'è una riga per secondo separata da tabulazioni («meno 59 secondi	16%»);
- Esc: «Esplorazione del grafico chiusa».

Disco: Tab passa da «Tempo di attività» a «Velocità di trasferimento disco, Lettura». Ethernet: Giù e Su passano
tra Invio e Ricezione. GPU: «Grafico 3D». Memoria: «Utilizzo memoria» in GB.

**Un difetto che si sentiva: le linee piatte.** Con la memoria ferma Grillo diceva «minimo 4,5 GB, massimo
4,5 GB, adesso, in salita», e con il disco fermo «massimo 0%, 27 secondi fa, in calo»: tendenza, minimo e
massimo si calcolavano su decimali che la voce non dice. Ora, se minimo e massimo detti a voce sono uguali, la
linea è piatta: «Sempre 4,5 GB», senza massimo, minimo o punta sui punti (commit 73a8a6c). Verificato dal vivo
nel terzo giro: «Grafico Utilizzo memoria, ultimi 60 secondi, valori misurati da Grillo. Sempre 4,5 GB»,
«Grafico 3D, … Sempre 0%».

## Che cosa non è stato provato

- **Tema scuro:** non cambiato. Questi grafici non si leggono dai pixel: il modulo usa gli id di UI Automation e i
  valori li misura Grillo, quindi il tema non conta. Servirà provarlo con la lettura dal disegno (sorgente B),
  che non è in questo branch.
- **Tastiera vera e voce ascoltata:** i tasti erano mandati da un programma e le frasi lette dal diario.
- **Un PC con più GPU, più dischi o più schede di rete:** elitedesk ne ha una di ciascuno.
- **Windows 11.**

## La prova per Windows

`tests/test_taskmgr_module_windows.py` si salta nella suite di ogni giorno. Eseguita da un processo elevato con
Gestione attività aperta su Prestazioni: 2 passate. Con la finestra ridotta a icona `alive()` la trova ancora,
mentre l'albero non si legge e la prova dei grafici si salta (su una finestra ridotta a icona Grillo+Maiusc+G non
si preme). Suite intera su elitedesk con le due correzioni: 1971 passate, 14 saltate; sul Mac 1031 passate.

## Dopo la revisione finale

La revisione di tutto il branch ha trovato che il «Tempo di attività» del disco si misurava con `% Disk Time`,
che sotto carico supera 100, mentre Gestione attività disegna 100 − `% Idle Time` (corretto in 1d5eee6, con altre
11 correzioni minori in 392bf8e..65ceb51). Verificato dal vivo su elitedesk, con un programma che scrive un file
da 1,5 GB per 25 secondi: Grillo 85-92%, Gestione attività 85-93%, al più un secondo di sfasamento tra le due
letture; a disco fermo 0-0,9% contro 0%. Suite intera su elitedesk: 1992 passate, 16 saltate.

Restano da provare dal vivo: un PC con più dischi, schede di rete o GPU (gli id della pagina e le istanze dei
contatori devono corrispondere: finora visto solo con uno di ciascuno), la GPU sotto carico (un video per
«Video Decode») e la scheda Processi dopo Prestazioni.

## Pulizia

Disinstallato Grillo per tutti gli utenti con `unins000.exe /VERYSILENT`. Sono andati via la cartella in
`Program Files`, `%PROGRAMDATA%\Grillo`, `HKLM\Software\Grillo`, il certificato nelle radici e l'attività
`\Grillo\Aggiorna`. Il disinstallatore è però uscito con il codice 15 invece di 0: da guardare a parte. Tolte
anche le attività pianificate della prova, le cartelle di Grillo di adminmatto create dalla prova (impostazioni,
registri, diario) e `C:\Tests\grillo\grafici`. In `C:\Tests\grillo` resta solo l'ambiente comune `.venv`.
