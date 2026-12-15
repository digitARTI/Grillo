# Grillo sulla richiesta UAC: prova dal vivo (compito 11)

Data: 15 dicembre 2026. Macchina: elitedesk, Windows 10 Pro 22H2 (it-IT), sessione grafica di adminmatto.
Codice: branch `desktop-protetto` (installatore costruito da `f24e792`), installazione per tutti gli utenti.

## Cosa è stato provato e com'è andata

| Prova | Esito |
|---|---|
| Prove con installazione vera (`GRILLO_PROVA_INSTALLATORE=1`, `GRILLO_PROVA_SYSTEM=1`) | 86 passate; con l'installazione presente anche le 67 del lanciatore |
| Chiave `ATs\grillo` (8 valori), `stato\protetto` solo SYSTEM e Administrators, protetta | giusto |
| Avvio di Grillo: `AccessibilityTemp\grillo` scritto, Win+U | non apre nessuna finestra nuova |
| Richiesta UAC vera (`Start-Process cmd -Verb RunAs`) | la copia parte come SYSTEM sul desktop protetto |
| Prima parola | 0,5-0,8 s dopo la comparsa della richiesta (voce Piper «paola») |
| Lettura completa (pronta in 1,8-2,3 s) | titolo, «Chiudi, pulsante», domanda, programma, autore, «Mostra altri dettagli, collegamento», «Sì, pulsante», «No, pulsante» |
| Seconda richiesta subito dopo | parla allo stesso modo |
| Chiusura della richiesta | la copia esce: codice 0 («End: desktop») o 1067 quando la chiude Windows, come fa con la tastiera su schermo e la Lente; nessuna copia rimasta aperta |
| Avvii di Windows nella sessione dell'utente | escono in silenzio con 130 |
| Grillo dell'utente terminato a forza | la copia parla lo stesso |
| Opzione «leggere le richieste di Windows» spenta | la copia esce in silenzio con 144 |
| Grillo chiuso normalmente (avviso «spento» a Windows) | sulla richiesta non parte niente |
| Disinstallazione | sparisce tutto: chiave `ATs`, Program Files, ProgramData, attività, certificato, avvio rapido |

Per sapere cosa diceva la voce, solo durante la prova, `speech.py` dell'installazione scriveva ogni frase in un file
di `stato\protetto`. Il codice del branch non ha niente di questo, e l'installazione è stata tolta.

## Problemi trovati e corretti durante la prova

1. **La copia non partiva mai (codici 132 e 143).** Windows avvia la copia come SYSTEM, ma con un token senza
   `SeTcbPrivilege`, quindi `WTSQueryUserToken` fallisce (errore 1314). Il controllo del codice e la scelta delle
   impostazioni dell'utente dipendevano da quella chiamata. Correzioni:
   - `7c3d911`: il controllo guarda il proprietario e la DACL di file e cartelle; l'utente della sessione si trova
     dal nome con cui ha fatto l'accesso;
   - `f24e792`, dopo la revisione: controllo anche delle voci «solo da ereditare» e di tutte le cartelle con
     codice caricato (`grillo`, `python\Lib`, `Lib\site-packages`, `DLLs`, `nativo`), più le prime DLL.
2. **La lettura tagliava la prima frase e ripeteva il titolo, il collegamento e il pulsante «No».** Corretto in
   `3ffce06`.

## Non provato

- Una barra braille vera: elitedesk non ne ha.
- La schermata di blocco (Win+L): avrebbe bloccato la sessione condivisa di adminmatto.
- NVDA aperto e Grillo solo assistente: coperti dalle prove automatiche, non dal vivo.
- Windows 11, un account standard con la password di un amministratore, account Microsoft o Azure AD.
