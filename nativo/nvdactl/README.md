# grillo_nvdactl

Il programma che riceve quello che le applicazioni dicono a NVDA. Ospita il servizio locale a cui
parla `nvdaControllerClient.dll` (nome `NvdaCtlr.<sessione>.<desktop>`) e passa il testo al
lettore di Grillo su standard output. Lo avvia e lo chiude `grillo/ricevitori.py`.

È un programma a parte, e non una libreria dentro il lettore, perché Windows lascia il nome del
servizio al processo che l'ha aperto finché quel processo vive: per lasciarlo a NVDA vero bisogna
uscire.

## File

| File | Che cos'è | Licenza |
|---|---|---|
| `nvdaController.idl`, `nvdaController.acf` | Le interfacce di NVDA, copiate senza modifiche da `nvaccess/nvda` (`nvdaHelper/interfaces/nvdaController/`, ramo `master`, 2026-12-04) | LGPL 2.1, di NV Access |
| `nvdactl.c` | Il programma | GPL-3.0-or-later, di Grillo |
| `compila.ps1` | Lo script di compilazione | GPL-3.0-or-later, di Grillo |

Il codice del servizio dentro NVDA (`rpcSrv.cpp`, `nvdaController.cpp`, GPL v2) non è stato copiato.

## Compilare

Serve MSYS2 con `mingw-w64-x86_64-gcc` e `mingw-w64-x86_64-tools` (che porta `widl`):

    powershell -ExecutionPolicy Bypass -File nativo\nvdactl\compila.ps1

Il risultato è `nativo\grillo_nvdactl.exe`, che sta nel repo già compilato: per lavorare su Grillo e
per fare il pacchetto il compilatore non serve. Sta fuori da `grillo\` perché gli aggiornamenti portano
solo il codice e non possono contenere programmi: `tools\crea_pacchetto.py` lo mette nel pacchetto,
accanto ad `avvio.py`. Chi ha installato Grillo prima che esistesse non lo riceve con un
aggiornamento: il ricevitore di NVDA gli resta spento finché non reinstalla.

`widl` non conosce l'attributo `[callback]`: lo script toglie dalla copia di lavoro dell'IDL la
sola riga di `onSsmlMarkReached`, che Grillo non chiama mai. È l'ultima funzione della sua
interfaccia, quindi i numeri delle altre non cambiano.

## Che cosa risponde

| Funzione | Risposta |
|---|---|
| `testIfRunning` | 0 |
| `speakText` | 0, e una riga `testo<TAB>…` al lettore (al massimo i primi 20 000 caratteri) |
| `speakSsml` | 0, e una riga `ssml<TAB>…`; livello dei simboli, priorità e segnalibri si ignorano |
| `brailleMessage` | 0, e una riga `braille<TAB>…`: il lettore lo mostra sulla barra braille come avviso |
| `cancelSpeech` | 0, senza fare niente |
| `getProcessId` | il processo di questo programma |
| `isSpeaking` | 120 (non realizzato) |

Provato il 2026-12-04 su Windows 11 con il client di NVDA 2026.2 a 64 e a 32 bit. Non provato:
`isSpeaking` (c'è nei client da NVDA 2026.3).
