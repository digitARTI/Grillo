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
- **Per tutti, partendo da adminmatto senza diritti di amministratore** (provata alle 13:27, con il «Sì» alla richiesta
  di Windows premuto da uno script e la rete chiusa a Grillo): voce Elsa scelta nella prima finestra, casella Kokoro
  accesa nell'installatore da amministratore, che ha detto anche quella dell'assistente. Le scelte sono arrivate a
  Grillo: partito senza diritti di amministratore, con la voce Elsa, l'assistente acceso e Kokoro tra i modelli da
  scaricare. Dalla richiesta di Windows alla fine, meno di due minuti.
- **Annullare** dopo la scelta della voce non lascia file né programmi aperti. **Reinstallare** senza caselle non
  scarica niente. **Tornare alla versione precedente** dopo un aggiornamento del codice funziona.

## Che cosa non andava, e com'è ora

1. **All'avvio, 15 secondi di silenzio.** Il piccolo file che elenca le voci era l'ultimo dentro l'installatore
   compresso, e per prenderlo si decomprimeva tutto. Ora è il primo: la finestra della voce compare dopo 1 secondo e le
   prime parole dopo 1,3. La prima volta che si apre un installatore appena creato ci sono voluti 8,5 secondi: 7,5
   passano prima che parta il nostro codice, probabilmente per il controllo di Defender (non dimostrato).
2. **Una casella di voce accendeva l'assistente senza dirlo.** Ora l'installatore dice anche l'altra casella che è
   cambiata. Se poi si toglie Piper o Kokoro, l'assistente resta acceso finché non si toglie anche la sua casella.
3. **Il motivo di un download di Piper non riuscito** ora è scritto nel registro.

Resta «Preparo l'installazione» detto due volte: succedeva già nelle versioni precedenti.

## Che cosa resta da provare con orecchie o mani

- Ascoltare davvero l'installatore e Grillo dalle casse.
- L'assistente che risponde con Kokoro: sul PC non c'è una chiave dell'assistente, né un microfono da usare.
- La voce di Grillo sulla richiesta di Windows senza Piper: la copia di Grillo parte ed è pronta in meno di un secondo,
  con la voce SAPI5, ma che cosa dice va sentito.
- Una vera voce SAPI5 di un altro programma, e un PC con solo voci a 32 bit.

## Il PC alla fine

Niente Grillo installato, niente attività, niente in ProgramData, niente certificato tra le autorità principali. Le cartelle di
Grillo di adminmatto sono state rimesse identiche. Era rimasto un valore `grillo` nel registro di adminmatto
(AccessibilityTemp): trovato in un controllo successivo e tolto.

**Un difetto trovato nell'ultima prova, presente anche prima di questo ramo:** a ogni installazione per tutti Windows mette una copia del
certificato di Grillo anche tra le autorità intermedie, e la disinstallazione non la toglie. È senza chiave privata e da
lì non dà fiducia a niente, ma resta. Quella dell'ultima prova è stata tolta; sul PC ce ne sono ancora 25, di prove dal
12 al 16 dicembre (anche di queste e di altre sessioni), lasciate dove sono.

Tra le 03:07 e le 03:50 un'altra sessione provava NVDA sullo stesso schermo. I risultati vengono dai registri e i due
difetti corretti sono stati riprovati dopo, a schermo libero; le altre prove di quella fascia non sono state ripetute.
I dettagli, con tutte le righe di prova, sono nel rapporto in inglese della sessione.
