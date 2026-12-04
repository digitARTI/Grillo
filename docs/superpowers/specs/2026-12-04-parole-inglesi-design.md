# Parole inglesi nel testo italiano: dizionario integrato

## Perché

Programmi e testi italiani sono pieni di parole inglesi (download, update, browser, settings).
Una voce italiana le legge con le regole italiane e spesso non si capiscono. Oggi l'unico rimedio
è il dizionario di pronuncia dell'utente, che parte vuoto: ognuno deve scoprire e correggere le
stesse parole da sé.

## Che cosa si fa

Grillo esce con un elenco di parole inglesi frequenti già riscritte in modo che una voce italiana
le dica bene («download» → «daunlod»). Funziona appena installato, senza che l'utente faccia nulla.

## Obiettivi

- Le parole inglesi più comuni nei programmi si capiscono con tutte le voci, dal primo avvio.
- L'utente può correggere o annullare qualsiasi riscrittura dal dizionario che ha già.
- Nessun ritardo percepibile nella lettura.

## Fuori da questo lavoro

- Riconoscere da soli la lingua di una parola o di una frase.
- Cambiare voce a metà frase.
- Leggere con una voce inglese le frasi o le pagine interamente in inglese (possibile passo dopo).

## Da evitare

- Rovinare parole italiane: una parola che esiste anche in italiano (come, sale, fine, more, pace,
  dove, cane, mare) non entra nell'elenco.
- Togliere all'utente il controllo: una riscrittura integrata non deve mai vincere sulla sua.

## Strade considerate

1. **Dizionario integrato** (scelta). Funziona con tutte le voci, non aggiunge ritardo, la voce
   resta la stessa per tutta la frase, riusa `dizionario.Pronuncia`. Copre solo le parole in elenco.
2. **Cambio di voce a metà frase.** Scartata: il timbro cambia di colpo, riconoscere la lingua di
   una parola sola sbaglia spesso, e su un Windows italiano la voce inglese spesso manca.
3. **Voce inglese per le frasi intere in inglese.** Risolve un altro problema (testi tutti in
   inglese); si può aggiungere dopo, non sostituisce la 1.

## Come

- **L'elenco** sta in `grillo/risorse/pronuncia_inglese.json`, nello stesso formato del dizionario
  dell'utente (`scritto`, `detto`, `maiuscole`). Sta dentro `grillo\`, quindi arriva con
  l'installatore e si aggiorna con gli aggiornamenti.
- **Chi vince.** `Pronuncia.carica()` legge prima l'elenco integrato e poi le voci dell'utente:
  a parità di parola vale quella dell'utente. Per annullare una riscrittura integrata basta
  aggiungere la parola al proprio dizionario con «detto» uguale a «scritto».
- **Dove vale.** Ovunque passa già `Pronuncia`: lettore e assistente, con tutte le voci.
- **Interruttore.** Un'impostazione per spegnere l'elenco integrato, accesa di serie; cambia
  subito, come il dizionario.
- **Parole.** Circa 200 per cominciare: termini delle interfacce (download, upload, update, file,
  browser, desktop, mouse, touchpad, settings, password, account, login, link, online, backup,
  feedback…) e nomi di programmi e servizi molto diffusi (Google, Chrome, Windows, YouTube,
  WhatsApp, Facebook, Teams, Outlook…). Solo parole intere, nella forma scritta: niente plurali
  o derivati ricavati da soli. Sono ammesse voci di più parole («touch screen»).
- **Ascolto.** `tools/prova_parole.py` dice ogni parola dell'elenco con la voce scelta, prima e
  dopo la riscrittura, per controllarle a orecchio.
- **Prove.** `tests/test_dizionario.py`: l'utente vince sull'integrato, l'annullamento funziona,
  l'interruttore spegne, le parole italiane di una lista di guardia non sono nell'elenco, ogni voce
  del file è ben formata e senza doppioni.
- **Documenti.** Un paragrafo in `docs/lettore.md`.

## Vincoli

- La voce di Windows oggi risponde in 6-56 ms a frase: la sostituzione non deve farsi sentire.
  Va misurata con `tools/bench_lettore.py` prima e dopo.
- Le riscritture si possono giudicare solo a orecchio, e possono rendere diversamente tra la voce
  di Windows, Piper e Kokoro. La prima stesura è una proposta: la verifica chi ascolta.

## Lasciato a chi costruisce

- Il nome e la sezione dell'impostazione.
- Se tenere un'unica espressione regolare con tutte le parole o cercare parola per parola.
- La scelta precisa delle 200 parole e delle loro riscritture.

## Punto aperto

Kokoro riceve già da espeak i fonemi inglesi di alcune parole (`tts.py`, `_kokoro_audio`): per
quelle la riscrittura potrebbe peggiorare invece di migliorare. Si parte applicando l'elenco anche
a Kokoro; se all'ascolto è peggio, l'elenco integrato si salta per quella voce.
