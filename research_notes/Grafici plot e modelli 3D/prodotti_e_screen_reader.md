# How commercial products and screen readers make charts accessible (as of late 2026)

Scope note: about 20 searches and fetches. Several primary pages blocked automated fetching: Freedom Scientific keystroke pages (403), the Desmos help center (403), and Apple's developer doc page, which returned an empty body. Where that happened, facts come from search-result excerpts of the same pages and are marked that way. Anything not sourced is listed under Gaps or Inferences.

## Highcharts accessibility module and sonification (incl. Sonification Studio)

### Takeaway
Highcharts makes the SVG chart an accessible structure. Before the chart there is an information region, each series is a region or landmark, and each point is reachable and announced. Keyboard navigation uses Tab between elements and arrows within an element. An optional data-table view and live announcements are available. A separate sonification module plays series as instrument or speech tracks. This all happens on the web page, so on Windows a screen reader just browses it like any ARIA content.

### Cited Findings
- Without the accessibility module, the chart is treated as an image and its title goes into the SVG's `aria-label`. With the module, chart elements get ARIA roles and attributes. — [Highcharts docs: Accessibility module](https://www.highcharts.com/docs/accessibility/accessibility-module)
- Description sources:
  - `accessibility.linkedDescription`, a page element with the class `highcharts-description`;
  - `caption`, which is visible and exported;
  - `accessibility.description`, which is hidden and read only by screen readers. Highcharts advises against hidden-only descriptions.

  — [Highcharts: Accessibility module](https://www.highcharts.com/docs/accessibility/accessibility-module)
- Keyboard: Tab moves between chart elements, arrow keys move within an element, and Space clicks. Data points, the chart menu and other controls are reachable by keyboard. — [Highcharts: feature overview](https://www.highcharts.com/docs/accessibility/accessibility-module-feature-overview)
- Screen-reader structure:
  - The first region reached is an information region with the title, chart type, axis information and the description.
  - Users can view the chart as a data table instead.
  - Series are marked up as regions or landmarks by default.
  - Point values are exposed.
  - The chart menu, including SVG download, is usable.
  - Tested with JAWS, NVDA, Narrator, VoiceOver and TalkBack.

  — [Highcharts: feature overview](https://www.highcharts.com/docs/accessibility/accessibility-module-feature-overview)
- Dynamic data and drilldown: Highcharts can announce changes, and developers control how often and what. — [Highcharts: feature overview](https://www.highcharts.com/docs/accessibility/accessibility-module-feature-overview)
- Other features:
  - Windows High Contrast support, pattern fills, distinct marker shapes.
  - Voice-control operability with Dragon and Windows Speech Recognition (since v7.1).
  - SVG export suitable for embossed or tactile printing.
  - Localizable accessibility strings (`lang.accessibility`).

  — [Highcharts: feature overview](https://www.highcharts.com/docs/accessibility/accessibility-module-feature-overview)
- Sonification module (`sonification.js`):
  - API: `Chart.sonify`, `Chart.toggleSonify`, `Series.sonify`, `Point.sonify`.
  - Playback: `duration` sets total playback length, and `order` plays series one after another or together.
  - Tracks: by default each series gets one piano-like instrument track. Tracks are either instrument tracks (built-in synth with presets) or speech tracks (speech synthesis).
  - `globalTracks` apply to all series. "Context tracks" play at fixed intervals, for example to mark thresholds or axis ticks.
  - During playback a marker shows the tooltip and crosshair.
  - Also: timeline filters and scrubbing, musical-scale mapping, multi-axis and log-axis support, conditional tracks and earcons, MIDI export.

  — [Highcharts: Sonification getting started](https://www.highcharts.com/docs/sonification/getting-started)
- Highcharts Sonification Studio (HSS):
  - Free, open-source, browser-based tool from Highsoft and the Georgia Tech Sonification Lab. Successor of the Java "Sonification Sandbox".
  - Released 2021, with a paper at ICAD 2021 (Cantrell, Walker, Moseng).
  - Users enter data in a spreadsheet, chart it, sonify it and export the result. Hosted at sonification.highcharts.com.

  — [Georgia Tech news](https://cc.gatech.edu/news/649087/new-browser-based-chart-builder-gives-line-graphs-scatterplots-their-own-audio-track); [HSS repo](https://www.github.com/highcharts/sonification-studio); [ICAD 2021 paper](https://icad2021.icad.org/wp-content/uploads/2021/06/ICAD_2021_5.pdf)

### Inferences
- For Grillo, a Highcharts chart in a browser already reaches UIA through the browser's ARIA-to-UIA mapping: regions, list items or buttons with point labels like "x, y. Series". The useful additions would be detecting the Highcharts region pattern, giving the series and points navigation keys, and offering local sonification of the exposed point labels. This assumes the per-point labels are parseable, which is not verified here.
- The default mapping (time = x, pitch = y, one instrument per series, plus speech and context ticks) is a proven model worth copying.

### Gaps
- No primary source fetched for the exact per-point `aria-label` format, the default pitch range, or the default keyboard keys for sonification (for example `playAdjacent`). Those are on the "Mapping to data" and "Navigation" pages, which were not fetched.
- No list found of major sites that use Highcharts accessibility.

## SAS Graphics Accelerator

### Takeaway
SAS Graphics Accelerator is a Chrome extension, announced at CSUN 2017, that turns SAS charts into verbal descriptions, data tables and interactive sonification. It runs on Windows 10+ and macOS. Its interface is English-only. No 2025–2026 news or changes were found.

### Cited Findings
- It produces verbal descriptions, tabular data and interactive sonification. In sonification, left-to-right stereo follows x and bar height maps to pitch. — [SAS 2017 press release](https://www.sas.com/sv_se/news/press-releases/2017/february/sas-graphics-accelerator-education.html)
- Grouped charts can be explored with sonification. Requirements: Windows 10 or later, macOS 10.13 or later, Chrome 88 or later. English-only UI. — [SAS product page](https://support.sas.com/software/products/graphics-accelerator/)
- AFB review: sonification is easiest to follow with a single variable on x. — [AFB AccessWorld](https://afb.org/aw/19/7/15075)
- There is a Chrome Web Store listing, a SAS accessibility gallery of samples and a "SASGA101" self-study course. SAS offers no public training. — [Chrome Web Store](https://chrome.google.com/webstore/detail/sas-graphics-accelerator/ockmipfaiiahknplinepcaogdillgoko/reviews); [SAS Accessibility Gallery](https://support.sas.com/accessibility/Samples/index.html); [SASGA101](https://support.sas.com/accessibility/SASGA101/index.html)
- Custom sonification tasks were shown in SAS Communities ("Custom Task Tuesday: Sonification Using the SAS Graphics Accelerator"). — [SAS Communities](https://communities.sas.com/t5/SAS-Communities-Library/Custom-Task-Tuesday-Sonification-Using-the-SAS-Graphics/m-p/630635)

### Inferences
- The product looks maintained but static, with no 2025–2026 announcements found. Treat it as reference design, not as a living ecosystem.

### Gaps
- The tactile output, the exact keyboard commands and any 2025–2026 release notes were not verified.

## Apple Audio Graphs (VoiceOver; AXChart / AXChartDescriptor)

### Takeaway
Apps implement the `AXChart` protocol and provide an `AXChartDescriptor` (title, summary, x/y axis descriptors, data series). VoiceOver then offers an "Audio Graph" rotor action that opens "Chart Details", with:
- a Play button that sonifies the data;
- a Summary written by the app;
- automatically inferred Features (trend, shape, outliers);
- Statistics (minimum, maximum, mean);
- point-by-point exploration.

This is the most complete OS-level model, and it is Apple-only.

### Cited Findings
- To make a chart an audio graph, the app adopts `AXChart` and provides the chart's title, axes, data points and a summary of its key takeaways. — [Apple: Representing chart data as an audio graph](https://developer.apple.com/documentation/accessibility/representing-chart-data-as-an-audio-graph.md)
- The explorer view summarizes important features of the data (shape, trend, outliers), inferred by automatic statistical analysis. — [WWDC21 session 10122](https://developer.apple.com/videos/play/wwdc2021/10122/)
- iOS flow:
  1. Rotate the rotor to Audio Graph, then swipe to "Chart Details" and double-tap.
  2. In the Chart Details view, focus starts on the title. Swipe to Play and double-tap.
  3. The sections are Summary (developer text), Features (trend etc.) and Statistics (min, max, mean).

  — [Kodeco tutorial](https://www.kodeco.com/31561694-ios-accessibility-in-swiftui-create-accessible-charts-using-audio-graphs)
- macOS: press VO-U for the rotor, then go to "Audio Graphs". — [Apple VoiceOver User Guide for Mac](https://support.apple.com/en-qa/guide/voiceover/mchlp2723/10/mac/26). Seen through a search excerpt; the page was not fetched.
- A developer forum thread (2025–26) reports that Swift Charts has no modifier for setting a grouped summary. — [Apple Developer Forums](https://developer.apple.com/forums/thread/815419?answerId=910984022)

### Inferences
- The descriptor types (from general knowledge, not fetched) are:
  - `AXNumericDataAxisDescriptor` (title, range, gridlines, value formatter);
  - `AXCategoricalDataAxisDescriptor`;
  - `AXDataSeriesDescriptor` (name, `isContinuous`, points);
  - `AXDataPoint`.

  These are a good template for an internal Grillo "chart model" that any source (Excel COM, web ARIA, parsed SVG) could fill in.
- Windows has no equivalent OS-level chart API. UIA has no chart control pattern, so the screen reader has to build the model itself.

### Gaps
- Apple's developer documentation page returned an empty body. The exact class names and initializers above come from general knowledge and should be checked.
- Exact pitch range, playback duration, and the gestures for scrubbing in the Chart Details view were not verified.

## JAWS, Narrator and Microsoft Excel/PowerPoint charts; what UIA exposes

### Takeaway
Microsoft's official guidance covers creating and selecting charts with a screen reader, and adding a title, data labels, legend and alt text. No source found shows Excel itself offering point-by-point navigation or sonification for screen readers by 2026. JAWS has long read Excel charts: an old help text says each series is described starting with its legend, followed by its point count. NVDA reads chart elements through the Office object model (see the NVDA section). No evidence was found that UIA exposes chart elements.

### Cited Findings
- Microsoft "Use a screen reader to create a chart and select a chart in Excel":
  - Select the chart first, through the Selection Pane, before editing.
  - Tested with Narrator, JAWS and NVDA. The Search box may be called "Tell Me" depending on the Microsoft 365 version.

  — [Microsoft Support](https://support.microsoft.com/en-us/accessibility/excel/use-a-screen-reader-to-create-a-chart-and-select-a-chart-in-excel)
- Microsoft: titles, data labels and legends "provide non-visual descriptions" that make a chart accessible. — [Microsoft Support: add title, data labels, legend](https://support.microsoft.com/en-US/accessibility/excel/use-a-screen-reader-to-add-a-title-data-labels-and-a-legend-to-a-chart-in-excel)
- When creating a chart in PowerPoint, an embedded Excel worksheet opens and focus lands in a cell. Data is edited with Tab and arrows. — [Microsoft Support: charts in PowerPoint](https://support.microsoft.com/en-US/accessibility/powerpoint/use-a-screen-reader-to-create-charts-in-powerpoint)
- JAWS 7.10 help text (outdated, circa 2006): when an Excel chart gains focus, JAWS reads it with the Virtual Cursor. Each series is described, beginning with its legend, followed by the number of points. — [jaws-users-list archive](https://www.mail-archive.com/jaws-users-list@googlegroups.com/msg02973.html)
- University guidance: screen reader users may not be able to navigate individual data points in Office charts, though the type and title may be announced. Charts sit on a separate drawing layer. Supply the data as a table. — [UND TDX: Create Accessible Charts](https://und.teamdynamix.com/TDClient/2048/IT/KB/Article/161400/Create-Accessible-Charts); [MSU Denver](https://www.msudenver.edu/teaching-learning-design/instructional-accessibility/guides-resources/stem/charts-tables-microsoft/)
- Microsoft Research "Chart Reader" (CHI 2023):
  - A web engine for screen-reader-friendly charts, built from a CSV plus an "insights" JSON plus a config.
  - Supports single-series line, multi-series line, stacked bar and grouped bar.
  - The GitHub repo was archived on 15 June 2026, so it is not shipped in Office.

  — [microsoft/chart-reader](https://github.com/microsoft/chart-reader); [ChartReader CHI2023 paper](https://microsoft.com/en-us/research/uploads/prod/2023/04/ChartReader-CHI2023.pdf)

### Inferences
- The practical path on Windows is the Excel/PowerPoint COM object model: `ChartObjects`, `Chart.SeriesCollection`, `Series.Values` / `XValues`, `Axes`, `HasTitle`, `ChartType`. NVDA already does this.
- The chart window itself seems to expose little to UIA: neither NVDA nor JAWS relies on UIA for charts, and no doc describes UIA chart elements.
- Grillo would need COM (for example `comtypes` or pywin32 `GetObject`) to get the data.

### Gaps
- No primary source fetched for current JAWS chart keystrokes (the Freedom Scientific Excel keystroke page returned 403). Commonly cited items such as "list charts" and "select chart" are unverified here; Ctrl+Shift+F8 could not be confirmed.
- No concrete evidence about UIA tree contents for an Excel chart (for example ControlType or names of chart parts in Inspect.exe). This needs a direct test on Windows (Inspect or Accessibility Insights on Excel 365).
- Nothing found on Narrator-specific chart reading or a 2024–2026 Office chart-accessibility feature, such as Copilot chart descriptions.

## NVDA: built-in Office chart support, add-ons, SVG graphics roles

### Takeaway
NVDA core has a full Office chart navigator in `source/NVDAObjects/window/_msOfficeChart.py`, driven by the Office COM object model:
- Up/Down move between top-level elements, and Left/Right move within series, points or elements, selecting each in Office.
- Each point is spoken with category, value and position. Line charts also get the difference from the previous point.
- Trendline equations are spoken in natural language, and colors can be reported.

Sonification exists only in add-ons: AudioChart for Excel columns, Math Sonifier for functions, and brailleChart for a braille display.

### Cited Findings
From the NVDA source, `_msOfficeChart.py` ([nvaccess/nvda master](https://raw.githubusercontent.com/nvaccess/nvda/master/source/NVDAObjects/window/_msOfficeChart.py)):
- The object uses Office OM members: `SeriesCollection()`, `Axes()`, `HasTitle`, `Select()`.
- Gestures:
  - Chart level: Up/Down move between elements. Enter, NumpadEnter or Space toggles pass-through. Escape returns to the document.
  - Element lists: Left/Right move to the previous or next item, and each item is selected in Office.
  - NVDA+D reports the element with extra info. NVDA+F reports its color. NVDA+5 reports series or slice color.
- Spoken templates:
  - Chart: "Chart title: {title}, type: {chartType}". Description: "There are %d series in this chart" followed by "series {n} {name}".
  - Axes: "Primary Category Axis" / "Secondary Value Axis" / "Primary Series Axis", plus " title: {axisTitle}".
  - Series: "{seriesName} series {i} of {n}".
  - Point: "{categoryAxisTitle} {category}: {valueAxisTitle} {value} {segmentType} {i} of {n}". Without axis titles it uses "Category …" and "value …". The segment type is slice, column, data point or item.
  - Pie: "fraction {x:.2f} Percent slice i of n".
  - Line charts: "increased by {d} from point {k}" / "decreased by …" / "no change from point {k}". This is an absolute difference, not a percentage.
  - Trendline: "{series} trendline type: {Linear|Exponential|Logarithmic|Moving Average|Polynomial|Power}, name…, label…". Superscript 2 becomes "square", 3 becomes "cube", other exponents become "to the power", and the minus sign becomes "minus".
  - Legend entries: "Legend entry for series {name} {i} of {n}".
  - Chart area and plot area with dimensions on request. "Data Table".
- Chart types: about 70 Office chart types are mapped to names, including a known mislabel where `xlCylinderColClustered` is spoken as "Clustered Cone Column".

Other NVDA facts:
- The NVDA User Guide, as far as checked (first 100k of 385k characters), has browse-mode quick navigation "g" for graphics and an unassigned "Figure" navigation command. No chart-specific section was found in that part. — [NVDA userGuide.md](https://raw.githubusercontent.com/nvaccess/nvda/master/user_docs/en/userGuide.md)
- Add-on AudioChart (Tony Malykh): select a cell or a column of time-series data in Excel and press NVDA+A to play it as a continuous sound. Press NVDA+A twice for calibration (laptop: NVDA+Ctrl+Shift+A). GPL-2.0, and it appears unmaintained. — [GitHub mltony/nvda-audio-chart](https://github.com/mltony/nvda-audio-chart); [addons.nvda-project.org AudioChart](https://addons.nvda-project.org/addons/AudioChart.en.html)
- Add-on Math Sonifier (Anmol Narula), v1.0.2 in the NVDA Add-on Store: plays functions as audio, with pitch for y and stereo for x. The repo says development was AI-assisted. — [GitHub anmoln-dev/mathSonifier](https://github.com/anmoln-dev/mathSonifier); [NVDA Add-on Store](https://addonstore.nvaccess.org/)
- Add-on brailleChart (Travis Roth): select a row or column in Excel and press NVDA+B to show the series as a line graph on a braille display. — [GitHub travisroth/brailleChart](https://github.com/travisroth/brailleChart)
- SVG roles: HTML-AAM gives `<svg>` the implicit role graphics-document, but browser support for graphics-document and SVG-AAM is inconsistent. The W3C ACT rule says that using `role="img"` on non-decorative SVG "significantly improves" support. — [W3C ACT rule 7d6734](https://w3.org/WAI/standards-guidelines/act/rules/7d6734/proposed); [Graphics-AAM](https://w3c.github.io/aria/graphics-aam/); [MDN graphics-document](https://developer.mozilla.org/en-US/docs/Web/Accessibility/ARIA/Reference/Roles/graphics-document_role)
- Older evidence: NVDA on Firefox 50 read inline SVG content, while JAWS 16 did not (it did on IE11 and Chrome). — [Mozilla bug 1324569](https://bugzilla.mozilla.org/show_bug.cgi?id=1324569). This is outdated.

### Inferences
- The NVDA string templates are a ready specification for what Grillo should say per element. Possible improvements:
  - percentage change;
  - minimum, maximum and mean per series, like Apple;
  - an overall trend sentence;
  - sonification of a series, like AudioChart, but driven from the chart's own series rather than cell selection.
- The graphics-document/graphics-symbol roles reach UIA as Group/Image-like controls, depending on the browser. Grillo should treat `role=img` with a name as an atomic image, and graphics-document as a navigable container.

### Gaps
- The NVDA User Guide was only partly read. The NVDA source code was the primary evidence for chart behavior.
- No other chart add-ons, beyond the three above, were confirmed in the 2026 Add-on Store listing.
- No current test data for NVDA or JAWS with graphics-document/graphics-symbol.
- AudioScreen (an audio screen exploration add-on) was not researched.

## LibreOffice Calc charts and screen readers

### Takeaway
LibreOffice chart accessibility is weak. Bug 157398 (reported against 7.6.1, also seen with Orca) says NVDA cannot announce charts or their options after inserting one. As of a May 2026 list thread, the advice is to set the chart's text alternative and read settings from the properties dialogs.

### Cited Findings
- Bug 157398: NVDA does not announce charts or chart options after Insert > Chart. Also reproduced with Orca. The chart data table accessibility looks wrong. — [LibreOffice Bugzilla 157398](https://www.libreoffice.org/bugzilla/show_bug.cgi?id=157398)
- Related Calc–NVDA performance and verbosity bugs (146306, 146307) are described on the list as basically a full stop for screen reader use. — [Bugzilla dependency tree 146307](https://www.libreoffice.org/bugzilla/showdependencytree.cgi?id=146307)
- A May 2026 accessibility-list reply: set a text alternative manually. Chart data and settings are otherwise available in the chart's properties dialogs. — [LibreOffice accessibility list](https://www.libreoffice.org/lists/accessibility/msg00977.html)

### Gaps
- What IA2/UIA actually exposes for chart sub-elements was not determined. No fix for 157398 was found.

## Google Sheets/Docs, Desmos, GeoGebra, Microsoft Math, Datawrapper, Vega/Vega-Lite, Power BI, Tableau

### Takeaway
- Desmos has the most developed audio chart interaction among these products: Audio Trace with pitch sonification, point stepping and spoken descriptions.
- Google Sheets offers only chart alt text.
- Power BI offers spoken title, type and alt text for each visual, plus "show data as table".
- Research libraries (Olli, Umwelt, Chart Reader) show tree-based navigation of charts.

### Cited Findings
Desmos:
- Alt+T (Windows) / Option+T (Mac) turns on Audio Trace from an expression or the graph. H plays the graph.
- Left/Right or Up/Down arrows, or J/L, step through previous and next points.
- Descriptions for screen readers: T for points, Alt+S for curves, Alt+G for axes.
- If a key conflicts, use the screen reader's pass-through first (JAWS+3).

Sources: [Desmos Accessibility intro](https://help.desmos.com/hc/en-us/articles/4404860698253); [Desmos Audio Trace](https://help.desmos.com/hc/en-us/articles/37064105800333-Audio-Trace); [Desmos shortcuts](https://desmos.com/graphingshortcuts). These come from search excerpts; the help center returned 403 when fetched.

Google Sheets:
- Screen reader support is turned on with Ctrl+Alt+Z (Windows). Charts support alt text.
- No documented point-by-point chart navigation was found.

Sources: [Google: Use Sheets with a screen reader](https://support.google.com/docs/answer/1632199?hl=en); [Google Docs Editors with a screen reader](https://support.google.com/docs/answer/6282736?hl=en)

Power BI:
- When the user reaches a visual, the screen reader reads its title, visual type and alt text.
- "Show visuals as tables" does not apply to slicers, cards, smart narrative, Power Apps, Paginated Report, Key Influencers or Q&A.
- Microsoft recommends turning off browse or scan mode.
- University testing (2020, outdated) said Power BI was largely inaccessible. Mass.gov says dashboards are not fully compatible with assistive technology.

Sources: [MS Learn: creating accessible reports](https://learn.microsoft.com/en-gb/power-BI/create-reports/desktop-accessibility-creating-reports); [MS Learn: consuming tools](https://learn.microsoft.com/en-gb/power-BI/create-reports/desktop-accessibility-consuming-tools); [CU Boulder](https://oit.colorado.edu/services/messaging-collaboration/microsoft-365/applications/power-bi/accessibility); [Mass.gov](https://www.mass.gov/info-details/accessibility-information-for-power-bi-dashboards)

Vega/Vega-Lite (Olli and Umwelt, MIT):
- Olli turns Vega, Vega-Lite or Observable Plot charts into an ARIA tree view. Users move with arrow keys through levels: chart, then axes or encodings, then intervals.
- Pressing t opens a data table for the individual points.
- Umwelt (CHI 2024) renders the same spec as a chart, a text structure and a sonification.

Sources: [Olli](https://mitvis.github.io/olli/); [Olli paper](https://vis.mit.edu/pubs/olli.pdf); [Umwelt paper](https://vis.mit.edu/pubs/umwelt.pdf); [Data Navigator](https://arxiv.org/pdf/2308.08475)

### Inferences
- Common building blocks across products:
  - a spoken summary (title, type, axes, ranges);
  - hierarchical navigation (chart, series, point) with arrows;
  - a data-table fallback;
  - sonification with pitch for y, time or stereo for x, plus a speed setting;
  - "jump to" key points.

  A Windows screen reader can offer all of these on top of any source that gives series data.

### Gaps
- No sources found for GeoGebra, Microsoft Math Solver/Assistant, Datawrapper or Tableau screen reader chart support, because the search budget ran out. Datawrapper and Tableau are known to publish accessibility docs, which would need a separate check.
- Desmos's exact sound mapping (pitch range, how negative values or discontinuities sound, points-of-interest jumps) was not verified.
