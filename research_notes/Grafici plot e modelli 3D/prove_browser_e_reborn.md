# Prove dal vivo (10 dicembre 2026)

## Reborn
- Al momento della prova Reborn era alla schermata di accesso (nella sessione c'era solo LogonUI): le prove UIA con un desktop vero non si potevano fare.
- Programmi installati utili: LibreOffice 26.8.3.1, Chrome, Edge, Firefox, Python 3.12. **Niente Microsoft Office** (quindi niente grafici di Excel da provare), niente Visualizzatore 3D, 3D Builder, PrusaSlicer, Cura o Blender.

## Albero di accessibilità di Chromium (albero che Chromium passa anche a UIA)
Pagina locale con Highcharts 11.4.8 (modulo accessibility), Plotly 2.35.2 e un `<canvas aria-label>`; letto con l'albero di accessibilità del browser integrato (Chromium).

**Highcharts** (modulo accessibility attivo, come nella maggior parte dei siti recenti che usano Highcharts):
```
region "Temperature medie. Highcharts interactive chart."
 heading "Temperature medie"
 generic "Line chart with 2 lines."
 generic "The chart has 1 X axis displaying categories."
 generic "The chart has 1 Y axis displaying Gradi. Data ranges from 3 to 15."
 generic "Interactive chart"
   region "Roma, line 1 of 2 with 4 data points."
    img "Gen, 8. Roma."   img "Feb, 9. Roma."  ...
   region "Milano, line 2 of 2 with 4 data points."
    img "Gen, 3. Milano." ...
 region "Toggle series visibility, Temperature medie"  (pulsanti Show Roma / Show Milano)
 generic "End of interactive chart."
```
Quindi su una pagina con Highcharts i dati veri ci sono già, nella struttura: riassunto (tipo, numero di serie, assi, intervallo dei valori), una regione per serie con il conteggio dei punti, un'immagine con nome «categoria, valore. serie.» per ogni punto. Un lettore che sa riconoscere questa forma può offrire la navigazione a struttura (riassunto → serie → punti) senza modello e senza indovinare. Le frasi sono nella lingua impostata nel grafico (di solito inglese).

**Plotly**: nell'albero restano solo il titolo («Plot di prova») e i nomi degli assi («Tempo», «Valore») come testo, più 10 link senza nome (la barra degli strumenti). I punti sono `path` SVG senza semantica: i numeri non si leggono. I dati esistono solo nell'oggetto JavaScript (`div.data`), che un lettore di schermo non vede.

**Canvas** con `aria-label`: si legge solo l'etichetta («Vendite 2025»).

## Conseguenze per Grillo
- Pagine web: i grafici «buoni» (Highcharts, e chi segue lo stesso schema di ruoli: regione per serie, img per punto) hanno dati veri nell'albero; vanno riconosciuti e resi navigabili. Gli altri (Plotly, canvas, immagini) danno al massimo titolo e assi: lì resta OCR + modello, con il rischio di numeri inventati.
- Da verificare su Windows con UIA (quando Reborn è libero): che le regioni e le img dei punti arrivino uguali in UIA da Chrome/Edge (ruoli Group/Image, LocalizedControlType "region"), quanto costa leggerle con il TreeWalker di `grillo/web.py` su grafici con migliaia di punti.
