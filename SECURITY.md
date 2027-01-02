# Security

Grillo reads the screen and every key pressed, and its assistant acts on the PC: a security problem is serious, and
every report is welcome. Back to the [README](README.md). [In italiano](#in-italiano), below.

## Reporting a problem

**Please do not describe it in a public issue.** On the [Security page](https://github.com/digitARTI/Grillo/security) of
the repository press «Report a vulnerability»: only you and the maintainer see the report. If you do not find that
button, open an [issue](https://github.com/digitARTI/Grillo/issues) that only says that you have a security problem to
report, without details, and you will get a private way to send it.

Write in English or in Italian. What helps:

- the version of Grillo and of Windows, and whether Grillo is installed for you or for all the users;
- what someone could do with the problem, and what they need to start from;
- the steps to see it. Remove passwords, keys and personal texts from logs and screenshots.

Grillo is maintained by one person in their free time: there is no guaranteed answer time and no reward. The fix goes out
as a normal release, and the notes name you if you want.

## Versions

Only the [latest release](https://github.com/digitARTI/Grillo/releases/latest) gets fixes. To update press Grillo plus U;
whoever has 0.2.6, or a version up to 0.2.2, downloads the installer.

## What counts

For example: an update or a model accepted without the right signature or fingerprint; a web page, a document or a
message that makes the assistant act without the confirmation it should ask for; a standard user who gets administrator
rights through Grillo; keys or texts of the screen that end up in a log or leave the PC without the user asking.

The limits already known are in [docs/updates.md](docs/updates.md#security),
[docs/installer.md](docs/installer.md#risks) and, for the Mac app, [docs/macos.md](docs/macos.md#grillo-goes-on-by-itself).
That the installer is not signed with a commercial certificate is known too
([CODE_SIGNING_POLICY.md](CODE_SIGNING_POLICY.md)).

## In italiano

**Non descrivere il problema in una segnalazione pubblica.** Nella
[pagina Security](https://github.com/digitARTI/Grillo/security) del repository premi «Report a vulnerability» («segnala una
vulnerabilità»): la segnalazione la vedete solo tu e chi mantiene il progetto. Se il pulsante non c'è, apri una
[segnalazione](https://github.com/digitARTI/Grillo/issues) che dice solo che hai un problema di sicurezza da comunicare,
senza dettagli: riceverai un modo privato per mandarlo.

Scrivi in italiano o in inglese. Servono la versione di Grillo e di Windows, che cosa si potrebbe fare con il problema e i
passi per vederlo. Togli password, chiavi e testi personali da diari e schermate. Riceve correzioni solo l'ultima
versione: si aggiorna con Grillo più U, oppure con l'installatore da 0.2.6 e dalle versioni fino alla 0.2.2.
