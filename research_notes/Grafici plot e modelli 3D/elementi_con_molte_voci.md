# Screen readers and accessibility APIs with very large lists, trees, tables and grids (state as of Dec 2026)

Scope note: research done with ~20 tool calls (web search + fetch). Microsoft Learn pages were read in full; NVDA user guide read in part; JAWS, Narrator and Excel/Outlook coverage is thinner (see Gaps). Claims marked "(prior knowledge, not verified this session)" are in Inferences only.

## 1. What Windows UI Automation offers for large collections (ItemContainer, VirtualizedItem, Grid/Table, Selection, Scroll, PositionInSet/SizeOfSet/Level, caching) and its pitfalls

### Takeaway
UIA only exposes *realized* items as elements; virtualized items are invisible to tree walking, FindAll and caching. The official route to off-screen items is ItemContainerPattern.FindItemByProperty (returns a placeholder) + VirtualizedItemPattern.Realize, but in File Explorer this call is blocking on the provider's UI thread, supports only Name (exact, case-insensitive) and IsSelected, and enumerating everything realizes everything. Totals and indexes for virtualized controls are typically exposed as text in ItemStatus/DescribedBy or custom properties, not via children count; CacheRequest bulk-fetching is the main client-side performance tool.

### Cited Findings
**ItemContainer / VirtualizedItem (spec)**
- Virtualized items "do not exist in the tree, so information about them is not available"; only realized items are full UIA elements. Example in the doc: a list box with thousands of items exposes elements only for items 100-127 — [MS Learn: ItemContainer pattern](https://learn.microsoft.com/en-us/windows/win32/winauto/uiauto-implementingitemcontainer)
- FindItemByProperty: Microsoft "highly recommends" support for Name, AutomationId and IsSelected; it "can be slow if it needs to traverse multiple objects"; can be called repeatedly with pStartAfter to find items in sequence (any order, each item once); propertyId = 0 returns the next item after pStartAfter (value ignored); pStartAfter NULL + propertyId 0 returns the first item; not found → pFound NULL and S_OK — [MS Learn: ItemContainer pattern](https://learn.microsoft.com/en-us/windows/win32/winauto/uiauto-implementingitemcontainer)
- Placeholder elements need only support VirtualizedItem; the provider may invalidate a previous placeholder when FindItemByProperty is called again or when the viewport changes, so "if a client needs to realize the placeholder element, it should do so immediately" — [MS Learn: ItemContainer pattern](https://learn.microsoft.com/en-us/windows/win32/winauto/uiauto-implementingitemcontainer)
- Virtualization can affect other patterns: Selection.GetSelection "may support only elements that are in the viewport"; Scroll "should be unaffected"; "No item count or index information is available for virtualized items. A virtualized control can use the DescribedBy or the ItemStatus property to provide this information" — [MS Learn: ItemContainer pattern](https://learn.microsoft.com/en-us/windows/win32/winauto/uiauto-implementingitemcontainer)
- Placeholder properties may return UIA_E_ELEMENTNOTAVAILABLE; Realize must fill in full properties/patterns; Realize *may* scroll the item into view but is not required to; off-screen non-virtualized items should support ScrollItem.ScrollIntoView — [MS Learn: VirtualizedItem pattern](https://learn.microsoft.com/en-us/windows/win32/winauto/uiauto-implementingvirtualizeditem)

**File Explorer "Items View" (the 10,000-file case)**
- Items View (Explorer, common file dialog, Start search) is virtualized; virtualized items have no UIA elements and "control patterns operate only on visible elements" — e.g. GetCurrentSelection returns only *visible* selected items — [MS Learn: Query a virtualized item in Items View](https://learn.microsoft.com/en-us/windows/win32/winauto/uiauto-howto-query-a-virtualized-item-in-itemsview) (doc says "applies to Windows 7 only... may change in future versions")
- Total count: ItemStatus of the ItemsView list element is a localized string like "3 items, 1 item selected", speakable directly; custom properties ItemCount (GUID ABBF5C45-5CCC-47b7-BB4E-87CB87BBD162) and SelectedItemCount (92A053DA-2969-4021-BF27-514CFC2E4A69), registered via IUIAutomationRegistrar::RegisterProperty — same source
- Item index: ListItem ItemStatus is like "item 1 of 3"; custom ItemIndex property (1-based absolute index). Note: the doc lists the *same GUID* for ItemIndex as for SelectedItemCount, which looks like a documentation error — same source
- FindItemByProperty in Items View supports only Name (full match, case-insensitive, no wildcards/partial) and SelectionItem_IsSelected; "attempting to search on any other property will fail". It "runs on the UI thread and is blocking"; "in some instances... must process the entire data set". Enumerating with NULL name "is discouraged because it causes all items in the view to be realized" — same source
- After Realize the item is visible (scrolled into view). "When an on-screen element is scrolled off-screen, the element becomes invalid" — same source
- Groups ("A-H" etc.) are Group elements containing ListItems; both are virtualized, but only ListItems are returned by ItemContainer — same source
- Explorer lag in Windows 11 has been attributed by Microsoft (Nov 2026 reports) to work on Explorer's UI thread — [Windows Latest, 29 Nov 2026](https://windowslatest.com/2026/11/29/loading-loading-loading-microsoft-reveals-why-windows-11s-file-explorer-kept-hanging-and-says-it-now-opens-substantially-faster) (secondary press source)
- An NVDA issue comment notes "File Explorer is now a UIA world", making some problems hard to fix from the screen reader side — [nvaccess/nvda #3152](https://github.com/nvaccess/nvda/issues/3152)

**Properties for position/size/level**
- PositionInSet (30152): 1-based ordinal among siblings, works with SizeOfSet (30153); Level (30154): 1-based depth in hierarchical structures, recommended with CustomNavigation pattern; defaults 0 (= not provided) — [MS Learn: Automation element property IDs](https://learn.microsoft.com/en-us/windows/win32/winauto/uiauto-automation-element-propids)
- DescribedBy example in the official doc: a text element "2,529 items in 85 groups, 10 items selected" for a complex custom list — same source
- ItemType ("Document File", "Folder") is meant for items in lists/trees/grids; ItemStatus is a localized status string — same source
- OptimizeForVisualContent (30111): provider exposes only visible elements and may destroy elements as the user pages, returning UIA_E_ELEMENTNOTAVAILABLE — same source
- IsOffscreen is TRUE for items scrolled out of the viewport or collapsed in a tree; such items remain part of the UI model — same source

**Caching / FindAll performance**
- Per-property calls are "slow and inefficient because it requires a cross-process call for each property"; caching retrieves all desired properties of all desired elements in one call — [MS Learn: Caching for clients](https://learn.microsoft.com/en-us/windows/win32/winauto/uiauto-cachingforclients)
- CacheRequest: AddProperty/AddPattern (pattern caching does not cache its properties), TreeScope (Element must be included to cache the root itself; Parent/Ancestors not allowed), TreeFilter default = control view; AutomationElementMode_None gives cache-only references — explicitly suggested for "a screen reader, which might prefetch the name and control type properties"; GetCachedChildren; BuildUpdatedCache for a fresh snapshot; cache is only valid while UI doesn't change — same source
- FindAllBuildCache returns matches with prefetched properties; IUIAutomationElement7::FindAllWithOptionsBuildCache adds traversal options/order — [MS Learn: FindAllBuildCache](https://learn.microsoft.com/en-us/windows/desktop/api/uiautomationclient/nf-uiautomationclient-iuiautomationelement-findallbuildcache); [FindAllWithOptionsBuildCache](https://learn.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationelement7-findallwithoptionsbuildcache)
- WPF: ItemAutomationPeer handles the virtualized case only when the item is not in the automation tree; WPF added UIA virtualization support (ItemContainer/VirtualizedItem) in .NET 4 era — [ItemAutomationPeer source](https://referencesource.microsoft.com/PresentationFramework/src/Framework/System/Windows/Automation/Peers/ItemAutomationPeer.cs.html); [WPF blog: UIA Virtualization](https://learn.microsoft.com/en-us/archive/blogs/llobo/new-wpf-features-uia-virtualization)

### Inferences
- For Grillo: never compute "N items" from GetChildren/FindAll on a virtualized list; prefer, in order: SizeOfSet/PositionInSet on the focused item → container ItemStatus / Explorer custom ItemCount → Grid/Table RowCount → realized-children count (label it as "visible").
- Do Explorer-style "find in list" with FindItemByProperty(Name, exact) only for exact names; for substring/type-ahead search, enumerate via FindItemByProperty(propertyId=0) only with explicit user action, a cancel path and a worker thread, because it realizes every item and blocks Explorer's UI thread.
- Realize must be called immediately after retrieving the placeholder (placeholders are invalidated by the next call or by scrolling). Treat UIA_E_ELEMENTNOTAVAILABLE as normal.
- For bulk reading of the visible page (e.g. "summarize visible items"), one FindAllBuildCache with TreeScope_Children, control view, Name+ControlType+PositionInSet+SizeOfSet+IsSelected+ItemStatus, and AutomationElementMode_None should be far cheaper than per-item comtypes calls. All UIA calls on a background thread (prior knowledge, matches MS guidance cited in search snippets).
- (Prior knowledge, not verified this session) GridPattern exposes RowCount/ColumnCount/GetItem(row, col) zero-based; TablePattern adds GetRowHeaders/GetColumnHeaders and RowOrColumnMajor; GridItem/TableItem give Row/Column/RowSpan/ColumnSpan and header items. For virtualized grids GetItem on an off-screen row may fail or force realization depending on provider. Win32 SysListView32 (non-virtualized from UIA's view, even with LVS_OWNERDATA the proxy can return all items) generally reports correct PositionInSet via the MSAA/UIA proxy. ScrollPattern.SetScrollPercent offers a provider-independent "jump to N%".

### Gaps
- Did not fetch GridPattern/TablePattern docs this session; no benchmarks found for FindAll on thousands of elements (no published numbers).
- No primary source found for WinUI 3 ItemsRepeater/ListView virtualization behaviour with UIA (whether it implements ItemContainer, and SizeOfSet accuracy).
- No primary source for Outlook message list or Excel 1M-row UIA behaviour (Excel's UIA provider exposes the grid; NVDA has an option "Use UI automation to access Microsoft Excel spreadsheet controls when available" — [NVDA User Guide](https://download.nvaccess.org/documentation/userGuide.html) — but performance characteristics not found).
- Whether the Explorer Items View custom properties still work on Windows 11 is not documented (doc is Windows 7-scoped).

## 2. How NVDA, JAWS, Narrator and VoiceOver handle large lists and tables

### Takeaway
Mainstream screen readers mostly rely on the application's own keyboard (arrows, Home/End, PageUp/Down, native type-ahead) plus position announcements ("x of y"); the "power" features for big lists come from table navigation commands, generic find dialogs, element lists (NVDA+F7, VoiceOver Item Chooser with type-to-filter) and, on NVDA, add-ons such as Columns Review (find in list, column reading, position on demand, selected-items report).

### Cited Findings
**NVDA**
- Table navigation: Ctrl+Alt+arrows (cell by cell), Ctrl+Alt+Home/End first/last column, Ctrl+Alt+PageUp/PageDown first/last row; say all in column NVDA+Ctrl+Alt+DownArrow, say all in row NVDA+Ctrl+Alt+RightArrow; read entire column NVDA+Ctrl+Alt+UpArrow, entire row NVDA+Ctrl+Alt+LeftArrow — [NVDA User Guide](https://download.nvaccess.org/documentation/userGuide.html)
- Browse mode find NVDA+Ctrl+F, next/previous NVDA+F3 / NVDA+Shift+F3; quick nav L (list), I (list item), T (table); Elements List NVDA+F7 (links, headings, etc.; in Excel: charts, notes, formulas, sheets, form fields) — same source
- Object navigation: parent NVDA+Numpad8, first child NVDA+Numpad2, previous/next NVDA+Numpad4/6, flattened previous/next NVDA+Numpad9/3 — same source
- Object presentation settings "Report object position information" and "Guess object position information when unavailable" exist (the latter computes position by counting siblings when the app does not provide it) — same source (setting names confirmed; description of "guess" is prior knowledge)
- Columns Review add-on (NVDA 2019.3+, store version 5.7.0): NVDA+Ctrl+digit reads/copies column N, NVDA+Ctrl+minus pages through column groups of 10; NVDA+Ctrl+F find in list with NVDA+F3/Shift+F3 next/previous and optional multi-select of results; NVDA+Ctrl+Enter header manager; NVDA+Ctrl+Delete reports position "item 7 of 10"; NVDA+Shift+UpArrow reports number and names of selected items; announces empty lists ("0 items"); edge beeps; Say All. Supports SysListView32, DirectUIHWND (Explorer), WinForms list views, multi-column treeviews, Thunderbird and Outlook message tables; "Outlook list search is not recommended in thread view" — [Columns Review on GitHub](https://github.com/ABuffEr/columnsReview); [add-on page (it)](https://addons.nvda-project.org/addons/columnsReview.it.html)
- NVDA users have asked to extend the Elements List dialog with more element types (e.g. tabs) — [nvda-users thread](https://groups.google.com/a/nvaccess.org/g/nvda-users/c/4Lpr1jxqbo8)
- Performance complaint example: navigation in VS Code editors gets slower the larger the file — [nvaccess/nvda #17039](https://github.com/nvaccess/nvda/issues/17039)

**JAWS**
- Table layer: Insert+Space then T; "?" inside a layer lists its commands; Esc exits — [Freedom Scientific: JAWS Keystrokes](https://support.freedomscientific.com/content/html/jawshq/JAWS-Keystrokes.html); [FS: HTML Tables with JAWS](https://support.freedomscientific.com/SurfsUp/8-Tables.htm)
- JAWS announces list views as e.g. "List view, 1 of 13" — [NetBeans bug 229526](https://bz.apache.org/netbeans/show_bug.cgi?id=229526)
- JAWS lets users customize ListView reading (Insert+F2 → Customize ListView) to choose which column headers/columns are spoken — [Oracle Smart View accessibility guide](https://docs.oracle.com/applications/smartview/610/SVAAA/enabling_jaws_to_read_listview_headers.htm)

**Narrator**
- Standard layout: Narrator+arrows next/previous item, Narrator+Home/End first/last item in window; Narrator+F6 headings list, Narrator+F7 links list; legacy layout has table commands (Narrator+F8 row, F7 column, F6 jump to cell, K next table) — [Complete guide to Narrator](https://support.microsoft.com/en-us/help/22798); [Appendix: legacy layout](https://support.microsoft.com/en-us/Accessibility/windows/narrator/appendix-i-legacy-keyboard-layout-commands)
- Scan mode lets you move with Up/Down arrows across Windows apps — [Narrator guide](https://support.microsoft.com/en-us/help/22798)

**VoiceOver (macOS)**
- Item Chooser VO+I: list of items in the window; typing filters to items containing the typed letters; Delete restores the full list; arrows move, Return/Space jumps, Esc exits; the rotor is a separate category-based navigator — [Apple VoiceOver User Guide: Item Chooser](https://support.apple.com/guide/voiceover/vo2724/mac)

### Inferences
- The VoiceOver Item Chooser (type-to-filter, substring match, live narrowing) and the Columns Review "find in list" are the closest existing models for a Grillo "search in this list" dialog; NVDA's built-in Elements List is document-oriented and does not cover arbitrary list views.
- Position on demand ("item 7 of 10", Columns Review) and "how many selected" (Columns Review, Explorer ItemStatus) are distinct, cheap features users value.
- Native type-ahead (first-letter/incremental search) is implemented by the control itself (Win32 ListView, TreeView, Explorer); screen readers just announce the resulting focus change — prior knowledge; no source fetched.

### Gaps
- No Freedom Scientific primary doc fetched for JAWS "Select a List Item"/list-view summaries, JAWS Smart Navigation, or JAWS behaviour in virtualized lists; JAWS row/column count commands not confirmed.
- No source on Narrator's handling of virtualized lists, nor on Narrator scan-mode table commands in the standard layout.
- No specific NVDA issue found on Explorer folders with ~10,000 files; no Outlook-message-list performance reports found.

## 3. ARIA patterns for big data (aria-rowcount/rowindex, setsize/posinset, treegrid, feed) and AT exposure

### Takeaway
ARIA lets virtualized web grids declare the true size (aria-rowcount/colcount, -1 = unknown) and each row's absolute position (aria-rowindex/colindex); support in screen readers is partial and inconsistent indexes break table commands. Browsers map these to UIA (e.g. via AriaProperties and Grid/Table patterns), so a UIA screen reader sees them only indirectly.

### Cited Findings
- aria-rowcount/aria-colcount on table/grid/treegrid give the full size including header rows, needed when the DOM holds only part of the data; aria-rowindex/aria-colindex are 1-based positions, must increase monotonically; colindex may go on the row if columns are contiguous, else on each cell; -1 means total unknown — [W3C APG: Grid and table properties](https://www.w3.org/WAI/ARIA/apg/practices/grid-and-table-properties/)
- "Missing or inconsistent index values" can make screen reader table functions skip rows/cells or stop working — same source
- a11ysupport.io rates aria-rowcount support as partial (8/22 test combinations); NVDA and JAWS listed as supporting "convey row count when some rows are hidden", results possibly dated — [a11ysupport.io aria-rowcount](https://a11ysupport.io/tech/aria/aria-rowcount_attribute)
- Grid libraries (AG Grid, Adobe Spectrum) set aria-rowcount so the true unvirtualized size is announced — [AG Grid accessibility](https://www.ag-grid.com/react-data-grid/accessibility/); [Spectrum issue 4156](https://github.com/adobe/spectrum-web-components/issues/4156)
- Slack virtualizes all lists and uses aria-setsize="-1" (unknown size), yet VoiceOver still announced a list size (WebKit bug 246426, 2022) — [WebKit bug 246426](https://bugs.webkit.org/show_bug.cgi?id=246426)
- UIA exposes raw ARIA attributes in the AriaProperties property as "name=value;" pairs — [MS Learn: property IDs](https://learn.microsoft.com/en-us/windows/win32/winauto/uiauto-automation-element-propids)

### Inferences
- Grillo should read SizeOfSet/PositionInSet (which Chromium/Edge populate from aria-setsize/posinset) and GridPattern.RowCount, and, if they disagree with what the DOM shows, trust the declared count. Handle -1/unknown as "unknown total, more available" rather than speaking "of -1".
- (Prior knowledge) In UIA, aria-rowindex is not a standard UIA property; Chromium reflects it via GridItem.Row and/or AriaProperties; verify empirically in Edge/Chrome.

### Gaps
- Did not verify exact UIA mapping of aria-rowcount/rowindex in Chromium and Firefox (Core-AAM / HTML-AAM not fetched), nor role=feed and live-region behaviour for large updating lists.

## 4. Summaries for large collections (counts, groups, alphabetical index, jump to percent, filters)

### Takeaway
The most concrete summary primitives already in the ecosystem are: total and selected counts (Explorer ItemStatus "N items, M selected"; DescribedBy "2,529 items in 85 groups, 10 items selected"), group structure (Explorer group elements like "A-H"), and filtered item lists (VoiceOver Item Chooser, NVDA Elements List). No research literature specific to screen-reader summaries of long lists was found in this session.

### Cited Findings
- Microsoft's own example of a list summary string: "2,529 items in 85 groups, 10 items selected" exposed via DescribedBy — [MS Learn: property IDs](https://learn.microsoft.com/en-us/windows/win32/winauto/uiauto-automation-element-propids)
- Explorer groups items by header (e.g. "A-H (1)") exposed as Group elements named "A-H" — [MS Learn: Items View](https://learn.microsoft.com/en-us/windows/win32/winauto/uiauto-howto-query-a-virtualized-item-in-itemsview)
- Headings are the dominant navigation strategy on long pages (71.6% first choice), Find is second (13.6%) — [WebAIM Screen Reader Survey #10](https://webaim.org/projects/screenreadersurvey10/)

### Inferences
- Candidate Grillo features, grounded on the above: (a) one-key summary "N elementi, M selezionati, K gruppi" from ItemStatus/SizeOfSet/Group children; (b) list of groups/first letters as a jump menu (heading-like navigation, mirroring the survey preference for headings); (c) "jump to %" via ScrollPattern.SetScrollPercent then announce focused/first visible item; (d) filterable list dialog of visible or enumerated items (Item Chooser model); (e) bookmarks keyed by item Name/RuntimeId re-found with FindItemByProperty(Name).

### Gaps
- No academic papers on alphabetical-index or "jump to percent" for screen reader list navigation were retrieved; this area needs dedicated searching (e.g. ACM ASSETS).

## 5. Blind users' complaints and wishes about long lists/trees (surveys, forums)

### Takeaway
The WebAIM survey shows long-content navigation relies on structure (headings) and Find; "too many links or navigation items" and "complex data tables" remain in the top-12 problems. Forum/issue evidence points at slowness in big documents/lists and at UIA-only apps like Explorer being hard for screen readers to fix.

### Cited Findings
- WebAIM survey #10 (Dec 2023-Jan 2024, 1,539 respondents): primary desktop SR JAWS 40.5%, NVDA 37.7%, VoiceOver 9.7%, Narrator 0.7% primary but 37.3% use it commonly — [WebAIM Survey #10](https://webaim.org/projects/screenreadersurvey10/)
- Problem ranking: CAPTCHA 1st, unexpected interactive elements 2nd, complex forms 7th, missing headings 8th, too many links/navigation items 9th, complex data tables 10th, missing search 11th — same source
- An NVDA issue reporter called "list with N items" on entry misleading when individual item positions were not given (setsize history; old Mozilla-era discussion) — [Mozilla bug 764757](https://bugzilla.mozilla.org/show_bug.cgi?id=764757)
- Large-file slowness complaint in NVDA + VS Code — [nvaccess/nvda #17039](https://github.com/nvaccess/nvda/issues/17039)

### Inferences
- Wishes recurring across sources: reliable "x of y" even when virtualized, fast search inside a list, ability to know selection counts, structure-based jumping.

### Gaps
- Could not confirm whether a WebAIM survey #11 (2025/2026) was published; only #10 data used.
- No systematic forum survey of complaints specific to File Explorer with 10,000 files, Outlook large inboxes, or Excel 1M rows was found.
