# Structured navigation of charts and scientific plots for blind users (academic and open-source, as of Dec 2026)

Scope note: about 18 tool calls were used. Several items in the assignment (Chartability, Jung et al., Infosonics, TwoTone, xSonify, SonifyR, Plotly's accessibility status, matplotlib SVG gid, ODF charts, Chart2Music's full key list, Olli's exact key list) could not be checked from primary sources in that budget. They are listed under Gaps, not filled in from memory.

## 1. Olli, Umwelt and the "structured navigation" model (summary → axes/legend → intervals → points)

### Takeaway
The MIT/CU Boulder line of work (Zong et al. 2022, then Olli and Umwelt) treats a chart as a keyboard-navigable tree. The root is the chart, branches are axes, legend and intervals, and leaves are data points. Up/down moves between levels and left/right between siblings. The evidence is qualitative: 13 blind and low-vision participants wanted an overview first and then drill-down, and found that more verbosity is not always better.

### Cited Findings
- Paper: Zong, Lee, Lundgard, Jang, Hajas, Satyanarayan, "Rich Screen Reader Experiences for Accessible Data Visualization", EuroVis 2022 (Computer Graphics Forum). It defines three design dimensions: **structure**, **navigation** and **description**. — [MIT Vis page](https://vis.csail.mit.edu/pubs/rich-screen-reader-vis-experiences/); [arXiv 2205.04917](https://arxiv.org/pdf/2205.04917)
- **Structure:** lists, tables or trees over data, encodings and annotations. The authors favour trees because they support moving from overview to detail. The hierarchy follows Kim et al.'s granularity levels:
  - the root signals that the chart exists;
  - branch nodes give overviews (axes, legend, summary statistics);
  - leaves are individual data points.
  
  One prototype builds a binary tree for a line chart in which each child splits the x-domain in half. — [MIT Vis page](https://vis.csail.mit.edu/pubs/rich-screen-reader-vis-experiences/)
- **Navigation** comes in three types:
  - *structural*: local moves (parent/child/sibling) and lateral moves (the same position in another facet);
  - *spatial*: up/down/left/right in the screen's x–y grid;
  - *targeted*: jump to a node chosen from a list or menu.
  
  Prototype keys: Up/Down change level, Left/Right move between siblings, Shift+Left/Right move laterally across facets, WASD move spatially in the x–y grid (video-game style), "t" moves focus into the tree, and drop-down menus per level give targeted navigation. — [MIT Vis page](https://vis.csail.mit.edu/pubs/rich-screen-reader-vis-experiences/)
- **Description** has three parts:
  - *content*: the semantic levels;
  - *composition*: the order of label and value;
  - *verbosity*: how much wayfinding and repetition is spoken.
  
  Example utterance: "Category: O, Point 3 of 15, x = 5, y = 12". A legend node reads, for example, "each datum belongs to either Category O or X". A participant preferred the level label at the start of the utterance, spoken only when the level changes and not on sibling moves. — [MIT Vis page](https://vis.csail.mit.edu/pubs/rich-screen-reader-vis-experiences/)
- **Study:**
  - Setup: 13 blind and low-vision participants in 90-minute Zoom sessions, comparing a table (control), a multi-view trellis tree and a single scatterplot with targeted navigation. Ratings used 1–5 Likert scales.
  - Measures: the paper reports **no task time or accuracy measures**.
  - Ease of use: multi-view was rated harder than the table (Friedman χ²(2, N=13)=15.05, p<0.01). Targeted navigation did not differ significantly from the table.
  - Other medians: enjoyment 4 for multi-view and targeted vs 3 for the table; the table was easiest to learn (median 4); usefulness median was 4 for all three.
  
  — [MIT Vis page](https://vis.csail.mit.edu/pubs/rich-screen-reader-vis-experiences/)
- **Qualitative conclusions:**
  - Participants wanted an overview first and then drill-down; hierarchy reduced the load of building a mental model.
  - Tables remain a necessary, familiar baseline but are tedious for large data.
  - "It can sometimes be too much information all at once." More verbosity helps wayfinding but slows comprehension, so the authors recommend user customization.
  
  — [MIT Vis page](https://vis.csail.mit.edu/pubs/rich-screen-reader-vis-experiences/)
- **Olli library:**
  - Repository: moved from `mitvis/olli` to `umwelt-data/olli`. — [GitHub mitvis/olli](https://github.com/mitvis/olli)
  - It renders visualizations *and diagrams* as a "keyboard-navigable tree view with descriptions at varying levels of detail", with dialogs for filtering and viewing data and user-customizable descriptions.
  - It is BSD-3-Clause, led by the CU Boulder Data & Design Group and the MIT Visualization Group.
  
  — [Olli site](https://umwelt-data.github.io/olli/)
- **Umwelt** (CHI 2024, DOI 10.1145/3613904.3641996):
  - It is an accessible editor in which a screen reader user authors coupled representations: a visualization, a structured text tree and a sonification. It "de-centers" the visual modality and uses heuristics to generate default multimodal representations from data.
  - Study: 5 blind or low-vision expert users, who found the modalities gave complementary overview and detail perspectives.
  
  — [arXiv 2403.00106](https://arxiv.org/pdf/2403.00106); [ACM DL](https://dl.acm.org/doi/10.1145/3613904.3641996)

### Inferences
- For Grillo, the Zong/Olli tree maps directly onto a screen-reader virtual buffer or object-navigation model:
  - root = "Chart: title, type, N series";
  - children = X axis (name, range, scale), Y axis, legend (series list);
  - grandchildren = intervals of the x-domain, either binned or halved recursively;
  - leaves = points.
  
  Up/Down/Left/Right fit naturally into a dedicated "chart mode" like Grillo's other modal browsers.
- Customizable verbosity, with the level label spoken only when the level changes, is a cheap and well-supported design choice.
- Because the binary-split tree yields intervals for any line chart, it gives a generic summarization strategy for long series.

### Gaps
- Olli's current keyboard list (for example whether "t" opens a table, or whether there are shortcuts to axes and legend) and its adapters (Vega-Lite, Observable Plot) could not be read: the docs landing page did not list them. Check the "Using Olli" page and the umwelt-data/olli README.
- I could not verify Umwelt's sonification parameters.

## 2. Other systems: Data Navigator, MAIDR/py-maidr, Chart2Music, VoxLens, Chart Reader, BrailleR

### Takeaway
MAIDR is the most directly reusable system for scientific and statistical plots. It covers bar, box, heatmap, histogram, line, scatter, violin and more, with braille, text, sonification and review modes, and its Python package wraps matplotlib, seaborn, Plotly and Altair. VoxLens shows the largest measured gains from summary, voice Q&A and sonification. BrailleR's `VI()` is the main precedent for describing a plot object's text from code.

### Cited Findings
- **Data Navigator** (Elavsky, Nadolskis, Moritz):
  - Venue: IEEE VIS 2023, published in TVCG 30(1), not EuroVis.
  - Design: it uses a **node–edge graph** as the navigation substrate, because a graph can express lists, tables, trees and maps. Edges carry programmatic source, target and navigation rules.
  - Packaging: three composable modules (structure, input, rendering), JavaScript, on npm as `data-navigator`.
  
  — [Paper PDF](https://www.domoritz.de/papers/2023-DataNavigator-VIS.pdf); [GitHub cmudig/data-navigator](https://github.com/cmudig/data-navigator); [arXiv 2308.08475](https://arxiv.org/pdf/2308.08475)
- **MAIDR** (xability lab, UIUC; Seo et al., CHI 2024) — library:
  - Stable plot types: bar, boxplot, candlestick, heatmap, histogram, line, pie, scatter, smooth curve, step, violin, and stacked/dodged/normalized bars.
  - Experimental types: Sankey, treemap, radar, waterfall.
  - Adapters: React, Recharts, Plotly, Vega-Lite, D3, Chart.js, ECharts, Highcharts, ApexCharts, Mermaid, Graphviz.
  - Data comes as a **maidr JSON schema**: a chart has an id, title and subplots, and each layer has an id, type, axes and data.
  - **py-maidr** makes matplotlib, seaborn, Plotly and Altair figures accessible after `import maidr`.
  - Optional LLM descriptions can use OpenAI, Claude, Gemini or a local Ollama model.
  
  — [GitHub xability/maidr](https://github.com/xability/maidr)
- **MAIDR keys:**
  - Tab focuses the plot; arrows move (left/right along x, up/down along y).
  - B, T, S and R toggle Braille, Text, Sonification and Review; all are off by default in the paper version.
  - H opens help (paper version); M toggles monitor mode for live data.
  - Ctrl+/ shows shortcuts, Ctrl+Shift+P opens a command palette, Shift+/ opens AI chat.
  - In box plots, left/right walks min → Q1 → median → Q3 → max and up/down switches groups.
  - In scatter plots, left/right walks y-values grouped by x, and PageUp/PageDown switches between the point layer and the smoothed-line layer.
  
  — [GitHub xability/maidr](https://github.com/xability/maidr); [arXiv 2403.00717 HTML](https://arxiv.org/html/2403.00717v1)
- **MAIDR braille encodings** (8-dot, single line):
  - Bar: four height levels — dots-78 for 0–25%, 36 for 26–50%, 25 for 51–75%, 14 for 76–100%.
  - Heatmap: rows are separated by dots-1256; intensity uses 36 (0–33%), 25 (34–66%) and 14 (67–100%).
  - Box plot: outlier dot-2, whisker 25, IQR 123456, median 456 and 123.
  - Scatter: braille shows only the smoothed line, because individual points do not fit on one line.
  
  — [arXiv 2403.00717 HTML](https://arxiv.org/html/2403.00717v1)
- **MAIDR sonification:**
  - x maps to **stereo pan** and y to **pitch**.
  - Heatmaps use higher pitch for higher values, with optional 4-channel audio.
  - Box plots use a double tone for the IQR, a single tone for whiskers and stepped sounds for outliers; a beep marks "no outliers".
  - Scatter plots with several y per x play them combined (simultaneously) or separately (in sequence).
  - The excerpt read did not give the Hz range.
  
  — [arXiv 2403.00717 HTML](https://arxiv.org/html/2403.00717v1)
- **MAIDR text verbosity:** verbose reads "Cut is Fair, Count is 1610"; terse reads "Fair, 1610". — [arXiv 2403.00717 HTML](https://arxiv.org/html/2403.00717v1)
- **MAIDR study:**
  - Participants: 11 blind people (mean age 35.7), 4–6 tasks per plot on Gapminder data.
  - SUS scores: bar 81.4, heatmap 75.5, box plot 74.0, scatter 70.3.
  - Braille was valued most for box plots, somewhat for heatmaps, and least for bar and scatter plots.
  - Most participants worked **whole-to-part**, starting with a sonification or braille overview; one started from text. A participant with high-frequency hearing loss preferred text and braille.
  - The excerpt read gave no accuracy numbers.
  
  — [arXiv 2403.00717 HTML](https://arxiv.org/html/2403.00717v1); [arXiv abstract](https://arxiv.org/abs/2403.00717)
- **Chart2Music:**
  - MIT-licensed JavaScript library: "Turns charts into music so the blind can hear data."
  - API: `c2mChart({type, element, cc, data})`, where data can be a plain numeric array. It auto-generates a description announcing that interaction is available, and is navigated with arrow keys and shortcuts.
  - Examples exist for Chart.js, D3, Highcharts, Plotly, Vega-Lite, Google Charts and others, plus multi-line, bar-line and candlestick charts.
  - Blind people are on the development team.
  
  — [GitHub julianna-langston/chart2music](https://github.com/julianna-langston/chart2music)
- **VoxLens** (Sharif et al., CHI 2022):
  - Modes: **summary** (the same kind of high-level overview for every chart), **sonification**, and **voice Q&A** (for example asking for the mean or minimum).
  - Results: 122% more accurate and 36% less interaction time than a *prior, separate* cohort without the tool. The paper abstract says N=21; the press release says 22.
  - Limits: JavaScript libraries only (D3, chart.js, Google Sheets), and speech recognition was frustrating.
  - Follow-up (W4A 2023): screen-reader users reached roughly the same accuracy as sighted users, with 22% less time.
  
  — [UW News](https://washington.edu/news/2022/06/01/voxlens-adding-one-line-of-code-can-make-some-interactive-visualizations-accessible-to-screen-reader-users); [CHI 2022 PDF](https://wildlab.cs.washington.edu/Publications_files/Sharif_CHI2022.pdf); [W4A 2023 PDF](https://faculty.washington.edu/wobbrock/pubs/w4a-23.01.pdf)
- **Chart Reader** (Thompson, Martinez, Sarikaya, Cutrell, Lee; Microsoft Research, CHI 2023, DOI 10.1145/3544548.3581186):
  - It is an accessibility engine that renders SVG charts from three JavaScript inputs and adds non-speech audio and alternative navigation of chart components.
  - It was designed with 10 blind and low-vision Microsoft design partners (7 men, 3 women) over about 5 months of iteration.
  
  — [ACM DL](https://dl.acm.org/doi/10.1145/3544548.3581186)
- **BrailleR** (R, CRAN v1.0.2, "Improved Access for Blind Users"):
  - `VI()` on a ggplot object returns a hierarchical representation **plus** a text description, printed automatically. A `threshold` argument caps how many data items are listed individually.
  - `Describe()` gives a generic, plot-type description for learning. SVG plots support a detailed exploration.
  - Since 2021, ggplot2's print method calls `VI()` automatically if the user has declared they are blind.
  
  — [VI docs](https://search.r-project.org/CRAN/refmans/BrailleR/html/VI.html); [Exploring Graphs vignette](https://search.r-project.org/CRAN/packages/BrailleR/vignettes/ExploringGraphs.html); [BrailleR in Action, ggplot chapter](https://r-resources.massey.ac.nz/braillerinaction/GGPlot.html)

### Inferences
- MAIDR's JSON schema (layers with type, axes and data) is a ready-made intermediate format. Grillo could produce the same schema from any source (Plotly JSON, OOXML, Vega) and drive one navigation engine with it, or consume what py-maidr produces from matplotlib and seaborn.
- MAIDR's per-plot-type navigation rules (the box-plot five-number walk, scatter grouped by x, heatmap rows and columns) are concrete specifications worth copying.
- VoxLens's summary-first plus on-demand statistics is the best-evidenced lightweight feature. A Grillo key that speaks "min, max, mean, trend" without needing speech recognition would be low-risk.
- `VI()` shows that "describe the plot object, not the pixels" is practical for scientists who use code. A Python equivalent for matplotlib figures, walking `Figure.axes`, `Line2D.get_xydata()` and so on, would be an analogue; that is inference, not a found tool.

### Gaps
- Chart2Music's full key list and sonification mapping: the docs URLs I tried returned 404, and the README does not list them. Check chart2music.com directly.
- Chart Reader's key-level findings: the full ACM text was not read.
- Chartability (Elavsky's audit heuristics), Accessible Graphs, Infosonics, TwoTone, xSonify, SonifyR and Highcharts Sonification Studio: not researched in this budget.

## 3. Evidence on what blind readers want: overview, trends, statistics, modality preferences

### Takeaway
Screen-reader users are far slower and less accurate with ordinary web charts: 61% less accurate and 211% more time. Blind readers prefer descriptions with summary statistics and trends (the middle semantic levels) over a list of encodings or the author's interpretation. They tend to want an overview first, but preferences between sonification, braille, text and tables vary by person and by plot type.

### Cited Findings
- **Sharif et al. (ASSETS 2021, not CHI):** 36 screen-reader and 36 non-screen-reader users. Screen-reader users extracted information **61.48% less accurately** and spent **210.96% more time**; a qualitative study with 9 screen-reader users followed. — [ASSETS 2021 PDF](https://faculty.washington.edu/wobbrock/pubs/assets-21.01.pdf); [Crossref](https://api.crossref.org/works/10.1145%2F3441852.3471202)
- **Lundgard & Satyanarayan four-level model:**
  - Levels: L1 construction/encodings, L2 statistics/relations, L3 perceptual trends, L4 domain insight.
  - Study: 30 blind and 90 sighted readers. Sighted readers favoured the higher levels; blind readers favoured the **middle levels** (L2–L3, statistics and trends).
  - A list of encodings alone was much less useful to blind readers.
  - 63% (n=19) of blind readers did not want the author's interpretation or editorializing included.
  
  — [MIT Vis page](https://vis.csail.mit.edu/pubs/vis-text-model/); [PDF](https://vis.csail.mit.edu/pubs/vis-text-model.pdf); [MIT News](https://news.mit.edu/2021/data-visualizations-accessible-blind-1012)
- **Whole-to-part:** most MAIDR participants started from a global overview in sonification or braille. Individual differences (hearing loss, prior experience) drove the choice of modality, so autonomy and the ability to toggle modes matter. — [arXiv 2403.00717 HTML](https://arxiv.org/html/2403.00717v1)
- **Overview, then drill-down:** Zong et al.'s participants asked for this. Tables were the familiar baseline but tedious for large data. — [MIT Vis page](https://vis.csail.mit.edu/pubs/rich-screen-reader-vis-experiences/)

### Inferences
- The default spoken summary should be L2/L3: chart type, axes and ranges, N points or series, min/max with their x, mean, and a trend phrase ("rises from … to …", "peak at …"). Leave domain interpretation (L4) out by default.
- Always offer a data table or CSV view as a fallback: it is the most familiar mode.

### Gaps
- Jung et al., "Communicating Visualizations without Visuals" (2021 guidelines for alt text), was not fetched; its specific recommendations are not cited here.
- No sourced head-to-head numeric comparison of preferences between sonification, table and text was found in this budget.

## 4. Scientific plots: large scatter plots, histograms, heatmaps, many series, astronomy sonification

### Takeaway
The tools found handle dense plots by aggregation rather than reading every point:
- MAIDR groups scatter y-values by x and offers a smoothed-line layer;
- Zong et al.'s tree uses x-interval bins;
- BrailleR caps listed items with `threshold`.

Astronomy sonification works well for strong signals but not weak ones. With Astronify's default 440–880 Hz mapping, transits at SNR ≥ 30 were detected 85–100% of the time, but at SNR ≤ 5 detection was at chance.

### Cited Findings
- **MAIDR scatter plots:** the point layer groups y-values sharing an x, for example (1, [2.1, 3.5, 4.0]), and the smoothed line is a separate layer. Heatmaps are navigated cell by cell, with pitch and braille intensity levels. Box plots use the five-number summary walk. — [arXiv 2403.00717 HTML](https://arxiv.org/html/2403.00717v1)
- **Binary x-domain split tree** for line charts: intervals as intermediate levels. — [MIT Vis page](https://vis.csail.mit.edu/pubs/rich-screen-reader-vis-experiences/)
- **BrailleR `VI()`'s `threshold`** limits how many data items are listed individually. — [VI docs](https://search.r-project.org/CRAN/refmans/BrailleR/html/VI.html)
- **Astronify** (STScI, Python, pip `astronify`):
  - It maps one column to time and another to pitch. For light curves, observation time is scaled to listening time and flux maps to pitch. Any two columns can be used via `SoniSeries`.
  - It ships with a light-curve simulator (flat, sinusoid, transit, flare).
  - Status: early development and "may not be completely stable".
  
  — [Astronify docs](https://astronify.readthedocs.io/en/latest/astronify/); [PyPI](https://pypi.org/project/astronify/)
- **Astronify evaluation** (MNRAS 516, 2022):
  - Mapping: brightness was mapped linearly to pitch over one octave, **440–880 Hz**, with discrete tones and about 10 s per sonification.
  - Participants: 192 sighted responses (118 experts, 38 non-experts).
  - High SNR: at SNR 30/100, experts scored 91%/100% and non-experts 85%.
  - Low SNR: at SNR 3–5, sonification performance was at chance (≤14–20%).
  - Medium SNR: at SNR 7–10, sonification alone gave about 25%, while experts scored about 70% with plots.
  - Adding sound to plots gave no significant benefit. The authors call for training, interactivity and better mappings such as filter cutoff.
  
  — [arXiv 2209.04465](https://arxiv.org/html/2209.04465); [MNRAS](https://academic.oup.com/mnras/article/516/4/5674/6698731)

### Inferences
- For scatter plots with thousands of points, a practical Grillo design follows from the above:
  - overview: N, x/y ranges, correlation or trend line;
  - level 2: x-bins with count and mean y per bin, sonified as pitch;
  - level 3: the points inside a bin.
  
  Heatmaps: row/column navigation plus a row-level sonification sweep. Histograms: treat as bar charts over the bins.
- Sonification is good for gestalt (shape, peaks, trends) but not for detecting faint features. It should complement exact numbers, not replace them.
- Blind scientists' habit of computing statistics in code (as with R plus BrailleR) suggests Grillo should make it easy to export the underlying data to CSV for analysis.

### Gaps
- I found no sourced blog posts by blind scientists, xSonify details, or error-bar handling within this budget.
- The astronomy study participants were sighted; blind participants with vision impairment were *excluded* from that analysis.

## 5. Getting the underlying data out of chart files and live charts

### Takeaway
Reading the data rather than the pixels is possible for the main formats:
- OOXML charts (Excel, PowerPoint, Word) cache every series' values in `c:ser/c:val/c:numRef/c:numCache/c:pt/c:v`, with categories in `c:cat`;
- MAIDR and Chart2Music already accept data from Plotly, Vega-Lite, Highcharts, D3 and others;
- py-maidr extracts data from matplotlib, seaborn, Plotly and Altair figure objects.

### Cited Findings
- **OOXML DrawingML charts:**
  - `c:ser` holds `c:val`; this contains `c:numRef`, which holds a formula `c:f` pointing to the worksheet range plus a `c:numCache` with `c:formatCode`, `c:ptCount` and `c:pt idx=".."` / `c:v`. `c:numLit` is the literal alternative.
  - Categories sit in `c:cat`/`c:strRef`. numCache stores "the last data displayed on the chart" (ISO/IEC 29500-1 §21.2.2.120; val is §21.2.2.224).
  
  — [python-pptx chart plot-data analysis](https://python-pptx.readthedocs.io/en/latest/dev/analysis/cht-plot-data.html); [OpenXML NumberingCache](https://learn.microsoft.com/en-us/dotnet/api/documentformat.openxml.drawing.charts.numberreference.numberingcache?view=openxml-3.0.1)
- **Library adapters:**
  - MAIDR's include Plotly, Vega-Lite, D3, Chart.js, ECharts, Highcharts, ApexCharts and Recharts. — [GitHub xability/maidr](https://github.com/xability/maidr)
  - Chart2Music has examples for 14 or more libraries and takes plain arrays. — [GitHub chart2music](https://github.com/julianna-langston/chart2music)
  - VoxLens works only with JavaScript libraries (D3, chart.js, Google Sheets). — [UW News](https://washington.edu/news/2022/06/01/voxlens-adding-one-line-of-code-can-make-some-interactive-visualizations-accessible-to-screen-reader-users)
- **Chart Reader** takes its input from JavaScript and renders SVG. — [ACM DL](https://dl.acm.org/doi/10.1145/3544548.3581186)

### Inferences
- **Offline files:** a Python screen reader can open .xlsx/.pptx/.docx as ZIP, parse `xl/charts/chartN.xml` (or `ppt/charts/`, `word/charts/`) with ElementTree, and build series from `numCache`/`strCache` without Excel running. For a live Excel instance, the COM object model (`Chart.SeriesCollection(i).Values` / `.XValues`) is the standard path; this comes from general knowledge, not a source fetched here.
- **Web:** for Plotly, Highcharts and Vega pages, the data lives in page JavaScript objects rather than in the accessibility tree. Getting it needs a browser extension or developer hooks, which is outside a screen reader's usual reach. The MAIDR/py-maidr route (the author exports accessible HTML) is more realistic.

### Gaps
- Not verified from sources this session:
  - Plotly's own accessibility status, and reading `gd.data` / `_fullData` from the DOM element;
  - matplotlib SVG `gid` attributes;
  - Vega `view.data()`;
  - Highcharts' built-in accessibility and sonification modules;
  - LibreOffice ODF chart XML (`chart:series` with `chart:values-cell-range-address` and the embedded `table:table` in `content.xml` of the chart object).
  
  All are plausible routes but need their own checks.
