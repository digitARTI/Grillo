# Novità nelle barre braille: display multiriga e grafici tattili, standard, idee di interazione (2023-2026)

Note di ricerca per Grillo (screen reader per Windows, Python, GPL-3.0). Data delle note: dicembre 2026. Ogni affermazione indica la data e se il prodotto è stato solo annunciato o è già in vendita. Alcune pagine (dotincorp.com/guide, blog Freedom Scientific, AppleVis) hanno restituito HTTP 403. Per queste fonti ho solo lo snippet del motore di ricerca: vanno trattate come meno affidabili.

## 1. Display multiriga e grafici: prodotti, prezzi, disponibilità, connessione, API/SDK

### Takeaway
Nel 2024-2026 i display multiriga sono passati dai prototipi ai prodotti in vendita. Monarch è in consegna da settembre 2024, Dot Pad 320 e Dot Pad X sono in commercio, Canute 360 è in vendita dal 2020 e Graphiti Plus accetta ordini. I prezzi vanno però da circa 3.000 a oltre 15.000 dollari. L'integrazione con gli screen reader passa per lo standard HID braille, come per Monarch con NVDA, oppure per driver o SDK proprietari, come per Dot Pad.

### Cited Findings
- **Monarch (APH + HumanWare, con tecnologia delle celle di Dot Inc.)**: ha 10 righe da 32 celle e mostra grafici tattili integrati con il braille — [APH product](https://aph.org/product/monarch); [AFB, 11 gen 2024](https://afb.org/blog/entry/spotlighting-multi-line-displays). APH ha iniziato le consegne agli studenti il 17 settembre 2024 — [APH](https://www.aph.org/blog/making-the-monarch-a-revolutionary-device-for-all/) (dato riportato nello snippet di ricerca). Prezzo:
  - promozione HumanWare per i membri NFB a 12.900 $, con un risparmio dichiarato di 2.600 $ (quindi un prezzo pieno di circa 15.500 $, ricavato per calcolo) — [HumanWare](https://www.humanware.com/news/company-news/exclusive-monarch-pricing-nfb-members/);
  - un utente di AppleVis cita 17.995 £ nel Regno Unito (dato non verificato) — [AppleVis](https://applevis.com/comment/193980).
- **Monarch firmware 1.3 (luglio 2025)**: aggiunge l'uscita multiriga per gli screen reader su Windows, con JAWS (in beta) e NVDA. Nello stesso mese esce *Treasure Island* precaricato, il primo libro eBraille pubblico, con grafici tattili integrati e una mappa interattiva — [APH, 9 lug 2025](https://www.aph.org/blog/a-historic-leap-monarch-gains-multiline-screen-reader-support-and-premieres-first-public-ebraille-book/). Altre informazioni su questa versione:
  - lo snippet del post APH sul "terminal mode" dice che con la 1.3 il collegamento funziona via USB e che il Bluetooth è "previsto più avanti" — [APH terminal mode](https://www.aph.org/blog/terminal-mode-goes-live-with-jaws-on-monarch/) (solo snippet);
  - HumanWare dice che il supporto JAWS sarebbe arrivato con l'aggiornamento JAWS di settembre — [HumanWare fw 1.3](https://www.humanware.com/news/product-announcements/monarch-firmware-update-v-1-3).
- **Dot Pad 320 / Dot Pad X (Dot Inc., Corea)**: ha un'area grafica e una riga braille. Secondo una recensione AppleVis del 2026, il Dot Pad X ha circa 300 celle e può mostrare 8 righe da 20 celle di testo; su iOS 18 e versioni successive funzionano sia la grafica sia il testo — [AppleVis](https://www.applevis.com/comment/212746) (solo snippet). Altri punti:
  - Dot dichiara la compatibilità con VoiceOver (iOS dalla 15.2, iPadOS, macOS) e con NVDA tramite un "NVDA Dot Pad 320 Driver" da installare — [Dot guide](https://www.dotincorp.com/guide/dotpad), [Dot NVDA guide](https://www.dotincorp.com/guide/nvda) (pagine 403, solo snippet);
  - esiste un **Dot Pad SDK** con cui software di terze parti può produrre braille e grafici tattili — [manuale DPA320X](https://dev-www.dotincorp.com/guide/resources/products/DPA320X-UserManual-English.docx) (snippet). Non ho trovato i dettagli: piattaforme, linguaggi, licenza e protocollo;
  - c'è un manuale in italiano, quindi il prodotto è distribuito anche per il mercato italiano — [manuale IT](https://www.dotincorp.com/guide/resources/products/DPA320X-UserManual-Italian.docx).
- **Supporto degli screen reader per Dot Pad, secondo Dot Inc.** — [Dot, screen reader](https://www.dotincorp.com/en/service/sr):
  - JAWS usa tutta l'area multiriga e incolonna verticalmente tabelle e fogli di calcolo;
  - NVDA, con Excel e Word, può mostrare grafici e tabelle come grafica tattile;
  - VoiceOver mostra immagini, foto e icone come grafica tattile.
- **Canute 360 (Bristol Braille Technology, non profit nel Regno Unito)**: lettore autonomo da 9 righe x 40 celle, in vendita dal 2020 — [NFB](https://nfb.org/node/11456), [AFB](https://afb.org/blog/entry/spotlighting-multi-line-displays). Altri modelli:
  - **Canute Console**: Canute più tastiera e Raspberry Pi 400 con Linux, mostra il terminale in braille. Costa 2.495 £ (gennaio 2024, preordini per il secondo lotto) — [AFB](https://afb.org/blog/entry/spotlighting-multi-line-displays). La versione "Console Premium" lavora su testo, tabelle, grafici, mappe e codice — [Bristol Braille](https://bristol-braille-website-8ad67c.gitlab.io/canute-console.html);
  - **Canute Scientific**: postazione open source da 360 celle per scienziati. Su Crowd Supply è "coming soon", quindi solo annunciata — [Crowd Supply](https://www.crowdsupply.com/bristol-braille-technology/canute-scientific).
- **Orbit Research**:
  - **Slate 340** (3 righe x 40) e **Slate 520** (5 x 20), con USB e Bluetooth. Prezzi apparentemente introduttivi (gennaio 2024): 3.995 $ e 3.495 $ — [AFB](https://afb.org/blog/entry/spotlighting-multi-line-displays);
  - **Graphiti Plus**: 2.400 pin (40 righe x 60 colonne) più una riga di 40 celle. È stato lanciato il 16 marzo 2022, l'ordine si fa via email e il prezzo non è pubblico — [Orbit](https://www.orbitresearch.com/product/graphiti-plus/), [press release](https://www.orbitresearch.com/orbit-research-introduces-the-graphiti-plus-interactive-tactile-graphic-and-braille-display/). Un forum del giugno 2024 riferisce difficoltà a ottenerlo — [AppleVis](https://applevis.com/forum/assistive-technology/tactile-braille-displays).
- **Cadence (Tactile Engineering)**: tablet modulare per grafica e braille multiriga, aggiornato fino a 3 volte al secondo. Era "in early production" e alcune organizzazioni si erano impegnate ad acquistarlo — [demo CSDB](https://csdb.colorado.gov/sites/csdb/files/documents/Cadence%20Device%20Product%20Demo%20pdf.pdf), [CB Insights](https://www.cbinsights.com/company/tactile-engineering/customers). Il prezzo non è pubblico.

### Inferences
- Per Grillo ci sono tre famiglie di integrazione:
  - **HID braille standard** (Monarch, Orbit, Focus 40, Mantis);
  - **protocollo o SDK proprietario** (Dot Pad, Canute);
  - **dispositivi autonomi**, che contano poco per uno screen reader.
- Un driver HID ben fatto copre la maggior parte dei casi. Dot Pad richiede un driver dedicato, con documentazione dell'SDK da chiedere al produttore.
- Canute ha un aggiornamento lento e meccanico. Uno screen reader deve evitare di riscrivere tutto lo schermo e aggiornare solo le righe cambiate.

### Gaps
- Non ho trovato in fonti accessibili la licenza, il linguaggio e il protocollo del Dot Pad SDK: le pagine di Dot erano in 403. Bisogna contattare Dot Inc.
- Non ho trovato alcuna fonte su NewHaptics.
- Non ho trovato prezzi ufficiali 2025-2026 per Graphiti Plus, Cadence e Dot Pad X, né prezzi italiani.

## 2. Standard: HID braille multiriga ed eBraille

### Takeaway
Non esiste un nuovo standard "HID multiriga" del 2023-2024. Lo standard di riferimento resta l'HID Braille Usage Page (0x41), approvato dall'USB-IF il 31 maggio 2018, già capace di descrivere più righe. Il multiriga è arrivato con il supporto nei driver: NVDA nel 2024-2025 e Narrator nel 2026. eBraille 1.0 (DAISY) è stato pubblicato il 14 agosto 2025 e approvato dal Board DAISY a novembre 2025.

### Cited Findings
- **HID braille**: l'USB-IF ha approvato lo standard HID per le barre braille il 31 maggio 2018, con il contributo di Microsoft e Apple (il ruolo di Google è incerto) — [Microsoft On the Issues, 2018](https://blogs.microsoft.com/on-the-issues/2018/05/31/technology-sector-collaborates-to-develop-hid-standard-for-braille-displays/); [AccessWorld](https://afb.org/aw/19/8/15068). Non ho trovato annunci 2023-2024 di un nuovo standard multiriga: le ricerche restituiscono solo l'annuncio del 2018.
- Apple pubblica un riferimento per sviluppatori, "Braille HID reference for connecting to Apple platforms". Il descrittore HID dichiara le caratteristiche del display e la usage page 0x41 copre celle, tasti e cursor routing — [Apple Developer](https://developer.apple.com/documentation/accessibility/braille-hid-reference-for-connecting-to-apple-platforms.md).
- **Dettaglio tecnico rilevante per Windows**: Windows raggruppa le usage dei tasti di routing per cella in un intervallo. NVDA ha dovuto trattarle come tasti individuali per instradare il cursore su qualsiasi cella di Monarch (PR #18248, unita il 16 giugno 2025) — [NVDA PR 18248](https://github.com/nvaccess/nvda/pull/18248).
- **eBraille 1.0**: pubblicato in agosto 2025 (FINAL-ebraille-20250814) e approvato dal DAISY Board a novembre 2025 — [DAISY eBraille](https://daisy.org/activities/standards/ebraille), [spec 1.0](https://daisy.github.io/ebraille/published/1.0). Altri punti:
  - **Strumenti**: DAISY Pipeline converte i file per la stampa in eBraille e "eBraille Check" li valida — [DAISY](https://daisy.org/ebraille/);
  - **Limiti dichiarati**: la versione 1.0 non copre ogni esigenza di formattazione, che sarà oggetto delle versioni future — [spec](https://daisy.github.io/ebraille/published/1.0);
  - **Documento di tagging**: le "Tagging Best Practices" sono ancora una bozza (ottobre 2024) — [DAISY](https://daisy.github.io/ebraille/published/best-practices/tagging);
  - **Origine**: APH ha avviato il formato (inizialmente "eBRF") con DAISY — [APH](https://www.aph.org/blog/aph-partners-with-daisy-consortium-on-new-digital-braille-standard/), [APH Meet eBraille](https://www.aph.org/meet-ebraille/);
  - **Primo uso pubblico**: *Treasure Island* su Monarch, luglio 2025 — [APH](https://www.aph.org/blog/a-historic-leap-monarch-gains-multiline-screen-reader-support-and-premieres-first-public-ebraille-book/).

### Inferences
- Lo snippet di ricerca descrive eBraille come pacchetto basato su web/EPUB, cioè HTML con grafiche SVG, ma non l'ho verificato nel testo della specifica. Se fosse così, Grillo potrebbe leggere i file eBraille con librerie Python standard (zip, HTML, SVG) e offrire un "lettore eBraille" integrato, cosa che nessuno screen reader desktop sembra fare oggi.
- Per HID, Grillo dovrebbe leggere dal descrittore il numero di righe e di celle e non dare per scontata una riga sola. Deve anche gestire i tasti di routing in intervallo (lezione di NVDA PR 18248).

### Gaps
- Non ho trovato conferma di revisioni 2025-2026 delle HID Usage Tables specifiche per il braille multiriga o per la grafica a pin (pixel). Va verificato sul documento USB-IF HID Usage Tables più recente.
- Non ho trovato date per eBraille 1.1 o per una roadmap.

## 3. Quali screen reader supportano multiriga e grafica oggi, e come

### Takeaway
NVDA usa tutte le righe dei display HID multiriga dalla 2024.4, ha il routing multiriga su Monarch da metà 2025 e aveva pianificato Dot Pad per la 2025.1. JAWS ha il multiriga per Monarch e Dot Pad dall'autunno 2025, con disposizione spaziale delle tabelle ("Split Braille"). VoiceOver supporta i display multiriga e la grafica Dot Pad, ma non in Braille Access. Narrator ha ottenuto il supporto HID nativo solo nelle build Insider del 2026, senza multiriga dichiarato. Il modello più diffuso resta "una lunga riga spezzata su più righe", non un vero layout 2D.

### Cited Findings
- **NVDA**:
  - **2024.1**: i display multiriga non mandano più in crash il driver BRLTTY ma sono trattati come un unico display continuo. Arriva anche il supporto HID su Bluetooth LE;
  - **2024.4**: tutte le righe sono usate sui display HID multiriga;
  - **2025.1 (pianificato, "subject to change")**: Dot Pad supportato come display multiriga.

  Fonte: [NV Access, 9 ott 2024](https://nvaccess.org/?p=31052); [PR 17001](https://github.com/nvaccess/nvda/pull/17001).
- **NVDA, routing**: il cursor routing su qualsiasi cella di Monarch è stato unito il 16 giugno 2025 — [PR 18248](https://github.com/nvaccess/nvda/pull/18248).
- **JAWS**: Freedom Scientific ha annunciato il multiriga per Monarch e DotPad, con rilascio ufficiale atteso per l'autunno 2025 — [FS blog](https://blog.freedomscientific.com/jaws-and-multi-line-braille-expanding-the-way-we-read/) (snippet). Altri punti:
  - un webinar del 20 gennaio 2026 ha presentato Dot Pad X con JAWS, con viste "wrapped" e "cropped" e "Split Braille" per le tabelle — [Freedom Scientific](https://www.freedomscientific.com/?p=12825) (snippet);
  - su Monarch è attivo il "terminal mode" con JAWS — [APH](https://www.aph.org/blog/terminal-mode-goes-live-with-jaws-on-monarch/).
- **APH sul multiriga**: descrive un layout "spaziale anziché sequenziale" per menu, moduli, tabelle, matematica, fogli di calcolo e codice, in cui si conservano indentazione e struttura delle parentesi — [APH, lug 2025](https://www.aph.org/blog/a-historic-leap-monarch-gains-multiline-screen-reader-support-and-premieres-first-public-ebraille-book/).
- **Apple VoiceOver**: Apple dichiara il supporto ai display braille multiriga come "industry first" — [Apple accessibility](https://apple.com/accessibility/vision). Altri punti:
  - Dot Pad X su iOS 18 e versioni successive mostra grafica tattile e testo — [AppleVis 2026](https://www.applevis.com/comment/212746);
  - **Braille Access** (annunciato a maggio 2025, uscito con iOS 26) è un prendi-appunti braille con sottotitoli in tempo reale e apertura di file BRF — [Apple Newsroom, mag 2025](https://www.apple.com/in/newsroom/2025/05/apple-unveils-powerful-accessibility-features-coming-later-this-year), [AFB iOS 26](https://afb.org/blog/entry/ios-26-accessibility-features);
  - Braille Access non supporta i display multiriga, secondo una richiesta degli utenti di aprile 2026 — [AppleVis](https://applevis.com/blog/feature-suggestion-multi-line-braille-support-braille-access) (snippet).
- **Windows Narrator**:
  - **agosto 2025**: un "braille viewer" mostra a schermo il testo e la rappresentazione braille dell'output — [Windows Report](https://windowsreport.com/?p=1468383) (snippet);
  - **2026**: supporto HID nativo nelle build Insider per 26H1 (Beta 28020.2539, poi Experimental 28120.2546, luglio 2026). Funziona in plug-and-play via USB, anche durante la prima configurazione (OOBE), e con il Bluetooth secondo alcune fonti. Displays citati: Orbit Reader 20, Orbit Slate 340, Focus 40 e Mantis Q40. Il multiriga non è menzionato — [Windows Insider blog, 21 lug 2026](https://blogs.windows.com/windows-insider/2026/07/21/announcing-windows-11-insider-preview-build-28120-2546-for-experimental-26h1/), [TheWinCentral, 28 lug 2026](https://thewincentral.com/windows-11-narrator-hid-braille-display-support/), [Pureinfotech](https://pureinfotech.com/build-28020-2539-windows-11-26h1/).
- **Le fonti sul Bluetooth HID in Narrator non concordano**: le note Insider citano solo l'USB, mentre TheWinCentral cita anche il Bluetooth — [Insider blog](https://blogs.windows.com/windows-insider/2026/07/21/announcing-windows-11-insider-preview-build-28120-2546-for-experimental-26h1/) vs [TheWinCentral](https://thewincentral.com/windows-11-narrator-hid-braille-display-support/).

### Inferences
- Lo spazio libero per Grillo è il **vero layout 2D**. Oggi NVDA tratta il multiriga come una riga continua spezzata. JAWS è più avanzato (Split Braille, viste cropped e wrapped) ma è commerciale e in parte in beta. Si possono offrire fin dall'inizio:
  - viste spaziali per tabelle, codice e moduli;
  - una "riga di stato" fissa su una riga dedicata;
  - aggiornamento parziale delle sole righe cambiate.
- Su Windows lo stack HID è maturo (`hid.dll` via ctypes, come fa NVDA). Narrator in generale disponibilità sarà presto un concorrente "gratuito" su HID a riga singola, ma non sul multiriga.

### Gaps
- Non ho trovato il numero esatto della versione JAWS che ha portato il multiriga stabile, né conferma che Dot Pad sia arrivato in una release di NVDA (2025.1 o successiva).
- Non ho trovato informazioni sul supporto multiriga in Android (TalkBack) o ChromeOS. Esiste una pagina Google su "come gli elementi sono mostrati sul display braille" per ChromeOS/Googlebook, che non ho approfondito — [Google](https://support.google.com/googlebook/answer/18226252?hl=en).

## 4. Nuove idee di interazione e ricerca (immagini e grafici tattili, IA, layout spaziale, riassunti)

### Takeaway
I produttori stanno già spingendo grafici e immagini come grafica tattile (Dot Pad con NVDA e VoiceOver) e layout spaziali per tabelle e codice (JAWS, APH). Non ho trovato paper ASSETS/CHI 2022-2026 specifici su UX braille multiriga negli screen reader. Le combinazioni con l'IA (descrizione generata e poi resa in braille o in grafica tattile, riassunti per chi legge in braille) restano poco documentate: è un'area aperta.

### Cited Findings
- **Dot Inc.**: con NVDA, Excel e Word, grafici e tabelle diventano grafica tattile. Con VoiceOver, immagini, foto e icone diventano grafica tattile — [Dot](https://www.dotincorp.com/en/service/sr).
- **APH**: il multiriga serve per menu, moduli, tabelle, matematica, fogli di calcolo e codice, con indentazione e parentesi conservate. *Treasure Island* include una mappa tattile interattiva — [APH](https://www.aph.org/blog/a-historic-leap-monarch-gains-multiline-screen-reader-support-and-premieres-first-public-ebraille-book/).
- **Canute Console**: mostra il terminale Linux in braille e aggiorna in tempo reale solo parti del display — [AFB](https://afb.org/blog/entry/spotlighting-multi-line-displays).
- **Ricerca accademica**:
  - JBIR (NFB) ha pubblicato uno studio sulle preferenze degli utenti braille per lo sviluppo di un display multiriga — [JBIR](https://nfb.org/images/nfb/publications/jbir/jbir25/jbir150101.html);
  - McDonnall et al. (2026) studiano i vantaggi dei dispositivi braille al lavoro — [Mississippi State](https://www.blind.msstate.edu/sites/www.blind.msstate.edu/files/2026-07/McDonnall%20et%20al.%20%282026%29%20Advantages%20of%20Using%20Refreshable%20Braille%20Devices%20at%20Work.pdf);
  - non ho aperto i due articoli, quindi non ne riporto i risultati.

### Inferences
- Funzioni concrete che Grillo potrebbe offrire fin dall'inizio:
  - immagine a schermo trasformata in descrizione IA, che il comando "mostra in braille" porta sul display;
  - su display grafici, il contorno dell'immagine o del grafico rasterizzato sulla matrice di pin (Graphiti, Dot Pad, Monarch);
  - fogli di calcolo con colonne allineate;
  - codice con indentazione reale e numeri di riga in una colonna fissa;
  - riassunto IA di pagine lunghe pensato per la lettura braille (frasi brevi, niente decorazioni).

### Gaps
- La ricerca sull'ACM Digital Library per ASSETS/CHI 2022-2026 non ha prodotto paper identificabili. Serve una ricerca mirata su dl.acm.org (es. "multi-line braille", "refreshable tactile display", "pin array screen reader").
- Non ho trovato fonti su riassunti con IA o descrizioni di immagini generate da IA destinati specificamente a chi legge in braille.

## 5. Display a basso costo e open hardware: impatto sull'adozione (anche in Italia)

### Takeaway
Il segmento economico è rappresentato da Orbit Reader 20 (sotto i 1.000 $ storicamente) e da APH Mantis Q40, entrambi HID. È proprio la classe che Narrator ora supporta in plug-and-play. Fra i progetti open: BrailleRAP è una **stampante a rilievo** (certificata OSHWA nel luglio 2025), non un display. I display open (es. MOLBED, progetti con ESP32) sono prototipi.

### Cited Findings
- **Orbit Reader 20** è citato come uno dei primi display sotto i 1.000 $ — [AFB](https://afb.org/blog/entry/spotlighting-multi-line-displays).
- **HID nel segmento economico**: Orbit Reader 20 e Mantis Q40 sono fra i display HID compatibili con Narrator — [TheWinCentral](https://thewincentral.com/windows-11-narrator-hid-braille-display-support/).
- **BrailleRAP**: stampante a rilievo open source (CERN OHL v1.2), certificazione OSHWA il 17 luglio 2025 e finanziamento NLnet — [Raspberry Pi magazine](https://magazine.raspberrypi.com/articles/braillerap), [NLnet](https://nlnet.nl/project/BrailleRAP/), [doc](https://braillerap.readthedocs.io/en/v6.6-oshw-fr000027/history.html).
- **MOLBED**: display braille modulare open source e a basso costo — [Hackster](https://www.hackster.io/news/modular-low-cost-braille-electronic-display-molbed-f3872d53f0d3).
- **Progetto con ESP32**: un progetto amatoriale cita un costo dei display di 1.200-6.000 $ e punta a un'alternativa economica con ESP32. Lo stato non è chiaro — [Hackaday.io](https://hackaday.io/project/182904-project-low-cost-braille-display).

### Inferences
- Poiché i display economici sono HID, un driver HID robusto è la priorità per la massima adozione, anche in Italia. Le barre più vecchie e diffuse richiederanno comunque protocolli proprietari o BRLTTY.
- Si potrebbe supportare BrailleRAP come stampante a rilievo, ad esempio con un comando "invia documento in braille alla stampante". È una funzione utile ma marginale per uno screen reader.

### Gaps
- Non ho trovato prezzi italiani, distributori italiani né dati sul canale di fornitura ASL/INAIL (nomenclatore ausili) per display multiriga o economici. Servono ricerche su distributori come Tiflosystem e Subvedenti.
- Non ho trovato fonti sul progetto "Open Braille", su APH Chameleon 20 né su Braille Me per il periodo 2023-2026.
- Non ho trovato prezzi correnti dell'Orbit Reader 40.

## 6. Braille su Windows 11 (Narrator, driver HID)

### Takeaway
Microsoft ha migliorato il braille di Narrator in due tempi. Ad agosto 2025 è arrivato il braille viewer a schermo. Nel 2026 è arrivato il supporto HID nativo, finora solo in build Insider 26H1 (Beta ed Experimental). Questo supporto funziona in plug-and-play via USB anche durante la prima configurazione, ma non è ancora dichiarato per la versione generale né per il multiriga.

### Cited Findings
- **Braille viewer**: è stato introdotto nella versione di Windows di agosto 2025 — [Windows Report](https://windowsreport.com/?p=1468383) (snippet).
- **HID nativo in Narrator**: è arrivato nella build Beta 28020.2539 (26H1) e nella build Experimental 28120.2546 (21 luglio 2026). Funziona in plug-and-play via USB e anche durante la prima configurazione (OOBE), rendendo il setup possibile in autonomia per le persone sordocieche — [Windows Insider blog](https://blogs.windows.com/windows-insider/2026/07/21/announcing-windows-11-insider-preview-build-28120-2546-for-experimental-26h1/), [Pureinfotech](https://pureinfotech.com/build-28020-2539-windows-11-26h1/).
- **Prima del 2026**: il braille di Narrator è documentato nel capitolo 8 della guida di Narrator. Il driver HID di Windows è usato anche da NVDA ("HidBrailleDriver") — [Microsoft Support](https://support.microsoft.com/windows/chapter-8-using-narrator-with-braille-3e5f065b-1c9d-6eb2-ec6d-1d07c9e94b20), [NVDA PR 17001](https://github.com/nvaccess/nvda/pull/17001).

### Inferences
- Grillo deve coesistere con Narrator, che su Windows 11 aggiornato potrebbe prendere il controllo dei display HID. Serve una logica che ceda o acquisisca il dispositivo in modo pulito.
- Non ho trovato fonti sul fatto che Narrator usi BRLTTY in modo condiviso; storicamente usava un pacchetto basato su BRLTTY, ma qui non l'ho verificato.

### Gaps
- Non ho trovato una data di rilascio generale del supporto HID in Narrator.
- Non ho trovato conferma ufficiale del Bluetooth.
- Non ho trovato conferma che il nuovo stack Narrator abbia abbandonato BRLTTY.
- Non ho trovato informazioni sul multiriga in Narrator.
