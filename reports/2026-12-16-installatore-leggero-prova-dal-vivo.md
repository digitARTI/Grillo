# Installatore leggero: prova dal vivo

Data: 16 dicembre 2026, di notte. PC: elitedesk (Windows 10, italiano), con l'account adminmatto (la sua sessione) e
l'account claude. Installatore 0.2.8 del ramo `installatore-leggero`, 195 MB (prima 1,78 GB).

**Nessuno ha sentito niente**: il volume del PC è stato spento per tutta la prova e poi rimesso com'era. Che cosa diceva
Grillo si è visto dai file in cui l'installatore scrive le sue frasi (`/VOICELOG`) e dai registri di Grillo. Per
togliere la rete solo a Grillo gli è stato dato un proxy chiuso; la rete del PC non è stata toccata.

## Che cosa funziona

- **Prima installazione senza caselle e senza rete:** Grillo parte, parla con la voce scelta nella prima finestra e non
  scarica niente.
- **Tutte le caselle:** Grillo scarica i modelli da solo (circa 1,15 GB, qui in 25 secondi). Chiuso a metà, al riavvio
  riprende da dove era rimasto. I file corrispondono a `modelli.sha256`; Kokoro parla e Whisper capisce la frase di
  Kokoro.
- **Per un utente e per tutti, con due account:** l'installazione silenziosa per tutti non tocca il profilo; l'altro
  account parte con le voci di Windows e non scarica niente. Le prove automatiche con l'installatore vero: 28 passate.
- **Aggiornamento dalla 0.2.7:** silenzioso, normale e del solo codice. Restano la voce Piper e l'assistente, i modelli
  non cambiano e non si scarica niente. Anche chi passa da «per utente» a «per tutti» tiene Piper.
- **Le caselle si sentono con le frecce**, compresa quella dell'assistente da sola.
- **La voce:** nella prima finestra ci sono le voci di Windows, le SAPI5 di Microsoft, una SAPI5 «di un altro
  programma» (finta, creata per la prova) e la nota sulle voci solo a 32 bit. Con NVDA aperto le voci parlano solo con
  «Prova la voce». Grillo parte con la voce scelta.
- **Annullare** dopo la scelta della voce non lascia file né programmi aperti. **Reinstallare** senza caselle non
  scarica niente. **Tornare alla versione precedente** dopo un aggiornamento del codice funziona.

## Che cosa non va

1. **All'avvio, 15 secondi di silenzio.** Dopo il doppio clic sull'installatore non si vede e non si sente niente per
   15-16 secondi: chi non vede può pensare che non sia partito. Causa probabile: il piccolo file che elenca le voci
   (`voci.ps1`) è l'ultimo dentro l'installatore compresso, e per prenderlo va decompresso tutto. Basta probabilmente
   metterlo per primo nella sezione [Files] di `installatore/grillo.iss`.
2. **Una casella di voce accende l'assistente senza dirlo.** Se si seleziona «Voce Piper» si accende anche
   l'assistente, ma la voce dell'installatore dice solo «Voce Piper: casella selezionata». Se poi si toglie Piper,
   l'assistente resta acceso: si scaricano 760 MB che forse nessuno voleva.

Altre cose piccole: «Preparo l'installazione» si sente due volte; quando un download di Piper non riesce, il registro
non dice perché (al secondo tentativo, un minuto dopo, è andato).

## Che cosa resta da provare con orecchie o mani

- Ascoltare davvero l'installatore e Grillo dalle casse.
- L'assistente che risponde con Kokoro: sul PC non c'è una chiave dell'assistente, né un microfono da usare.
- L'installazione per tutti partendo da un account normale: serve qualcuno che risponda «Sì» alla richiesta di
  Windows. Le due metà sono state provate separatamente.
- La voce di Grillo sulla richiesta di Windows senza Piper: la copia di Grillo parte ed è pronta in meno di un secondo,
  con la voce SAPI5, ma che cosa dice va sentito.
- Una vera voce SAPI5 di un altro programma, e un PC con solo voci a 32 bit.

## Il PC alla fine

Com'era all'inizio: niente Grillo installato, niente certificato, niente attività, niente in ProgramData. Le cartelle di
Grillo di adminmatto sono state rimesse identiche. I dettagli, con tutte le righe di prova, sono nel rapporto in inglese
della sessione.
