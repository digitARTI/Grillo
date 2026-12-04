# Politica di firma del codice

Grillo è software libero (GPL-3.0-or-later). Torna al [README](README.md).

**Stato attuale: gli installatori NON sono ancora firmati.** La richiesta alla SignPath Foundation non è stata
accettata (il progetto è nuovo e ha ancora poca reputazione pubblica); si riprova quando ci saranno una storia di
release e degli utenti. Le release hanno un installatore con `-non-firmato` nel nome, con il suo SHA-256 nelle note.
Questa politica descrive come si firmerà quando la firma ci sarà. Il flusso di build e firma è già pronto in
[.github/workflows/rilascio.yml](.github/workflows/rilascio.yml) e si attiva da solo con il segreto
`SIGNPATH_API_TOKEN`.

Quando la firma sarà attiva, qui comparirà la riga richiesta: «Free code signing provided by SignPath.io,
certificate by SignPath Foundation».

## Che cosa si firma

- Solo gli installatori `Grillo-Setup-X.Y.Z.exe` delle release pubblicate su
  <https://github.com/digitARTI/Grillo/releases>.
- Si firma soltanto quello che la build di GitHub Actions di questo repository produce dal codice sorgente
  pubblico, con i passi scritti in [.github/workflows/rilascio.yml](.github/workflows/rilascio.yml). Un file
  costruito altrove non si firma.
- Il disinstallatore creato dentro l'installatore e i programmi di terzi che l'installatore contiene (Python, Qt,
  librerie) non sono firmati da noi: restano con le firme e le licenze dei loro autori, elencate in
  [THIRD_PARTY.md](THIRD_PARTY.md).

## Chi decide

- **Autore e approvatore delle firme:** digitARTI (account GitHub `digitARTI`), proprietario del progetto.
  Approva ogni richiesta di firma di una release.
- **Chi contribuisce con codice:** le modifiche arrivano con richieste di integrazione (pull request) che
  l'autore rivede. Nessun contributo esterno entra in una release senza la sua revisione.
- Chi firma e chi approva usa la verifica a due fattori su GitHub e su SignPath.

## Aggiornamenti del solo codice

L'aggiornatore di Grillo scarica soltanto il codice, mai programmi eseguibili, e lo verifica con una firma
Ed25519 diversa da questa (la chiave resta sul computer del proprietario). È descritto in
[docs/aggiornamenti.md](docs/aggiornamenti.md). Non va confusa con la firma di Windows.

## Riservatezza

Grillo e il suo installatore non inviano dati personali a nessuno. L'unica richiesta di rete non chiesta
dall'utente è il controllo giornaliero degli aggiornamenti a `api.github.com`, anonimo e spegnibile dalle
impostazioni. L'assistente manda le richieste dell'utente al servizio che l'utente stesso sceglie e configura.
Le chiavi di quel servizio restano nella Gestione credenziali di Windows. Dettagli nel
[README](README.md), sezione Privacy.

## Come segnalare un problema

Per un file firmato che sembra manomesso, o per una richiesta di revoca, apri una segnalazione su
<https://github.com/digitARTI/Grillo/issues>.
