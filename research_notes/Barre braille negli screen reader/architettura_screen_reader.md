# Braille subsystem architecture in major screen readers (NVDA, Orca, JAWS, Narrator, VoiceOver, TalkBack)

Research date: 2026-12-05. NVDA and Orca sections come from reading the current source code (NVDA `master` at github.com/nvaccess/nvda, Orca `main` at gitlab.gnome.org/GNOME/orca). The other sections come from vendor documentation and secondary sources.

Version context checked on 2026-12-05:
- The latest NVDA release is **2026.3.2** (published 2026-12-02). 2026.3 came out on 2026-10-26. `master` already carries changelog sections for the unreleased **2027.1/2027.2**. [GitHub releases API](https://api.github.com/repos/nvaccess/nvda/releases); [changes.md](https://github.com/nvaccess/nvda/blob/master/user_docs/en/changes.md)
- The latest Orca tag is **51.2** (2026-11-21). [GNOME GitLab tags](https://gitlab.gnome.org/GNOME/orca/-/tags)
- **Important for anyone reading older NVDA guides:** since **NVDA 2026.3**, `source/braille.py` is no longer one module. It is now a **package** `source/braille/` with submodules, and `brailleInput.py` became `braille.input`. The old names still work through deprecation shims. Most blog posts and add-on code online still use the pre-2026.3 single-file layout. [changes.md, 2026.3 "Changes for Developers"](https://github.com/nvaccess/nvda/blob/master/user_docs/en/changes.md)

---

## Q1. NVDA: the braille subsystem in detail (files, classes, mechanics, threading, extension points)

### Takeaway
NVDA uses a layered pipeline. A singleton `BrailleHandler` reacts to focus, caret and review events. It builds a list of `Region` objects: one per focus ancestor, plus the focused object, plus a `TextInfoRegion` for the text at the caret. Each region translates its own `rawText` to dot cells with liblouis and keeps two-way raw↔braille offset maps. A `BrailleBuffer` concatenates the regions and manages a display-sized "window" (panning, word wrap, routing). The handler then ORs in the blinking cursor and pushes cells to a `BrailleDisplayDriver`. Thread-safe drivers get those cells through a single background I/O thread (`hwIo.bgThread`), using Windows APCs and overlapped I/O, with "latest write wins" coalescing. Grillo can copy this design almost one-to-one.

### Cited findings

**Package layout (NVDA 2026.3+)**
- `source/braille/` contains `brailleHandler.py` (1155 lines), `buffers.py`, `constants.py`, `extensions.py`, `formatting.py`, `labels.py`, `regions/{base,NVDAObject,textInfo,focus,properties,_routing}.py`, `display/{driver,gesture}.py`, and `input/{constants,gesture,inputHandler}.py`. Related top-level modules are `louisHelper.py`, `brailleTables/`, `bdDetect.py`, `hwIo/{base,hid,ioThread,ble}`, `brailleDisplayDrivers/*` and `brailleViewer/`. [nvaccess/nvda git tree](https://github.com/nvaccess/nvda/tree/master/source/braille)
- The changelog describes the split as follows. "The `braille` module is now a package, split into focused submodules such as `braille.constants`, `braille.labels`, `braille.formatting`, `braille.regions`, `braille.display`, `braille.buffers`, `braille.brailleHandler` and `braille.extensions`" (#12772, #20458). `brailleInput` moved to `braille.input` (#20509). "`louisHelper` is now the only module that performs braille translation" (#20600), and `louisHelper.backTranslate` was added. [changes.md 2026.3](https://github.com/nvaccess/nvda/blob/master/user_docs/en/changes.md)
- Built-in drivers in `brailleDisplayDrivers/` include albatross, alva, baum, brailleNote, brailliantB, **brltty** (a BrlAPI client), dotPad, ecoBraille, eurobraille, freedomScientific, handyTech, hedoMobilLine, hedoProfiLine, **hidBrailleStandard**, hims, lilli, nattiqbraille, nlseReaderZoomax, noBraille, papenmeier(+_serial), seika, seikantk and superBrl. [GitHub contents API listing](https://github.com/nvaccess/nvda/tree/master/source/brailleDisplayDrivers)

**Region: the unit of content** (`braille/regions/base.py`)
- The `Region` docstring says: "Each portion of braille to be displayed is represented by a region. The region is responsible for retrieving its text and the cursor and selection positions, translating it into braille cells and handling cursor routing requests relative to its braille cells." [regions/base.py](https://github.com/nvaccess/nvda/blob/master/source/braille/regions/base.py)
- Attributes: `rawText`, `cursorPos`, `selectionStart/End`, `rawTextTypeforms` (a list of `louisHelper.Typeform`), `brailleCells`, `brailleCursorPos`, `brailleSelectionStart/End`, `rawToBraillePos`, `brailleToRawPos`, `hidePreviousRegions` and `focusToHardLeft`. Methods: `update()`, `routeTo(braillePos)`, `nextLine()` and `previousLine(start)`. [regions/base.py](https://github.com/nvaccess/nvda/blob/master/source/braille/regions/base.py)
- `Region.update()` steps, in order:
  1. Pick the mode. It uses `louisHelper.TranslationMode.COMPBRL_AT_CURSOR` when the "expand to computer braille at cursor" setting is on and the cursor is in this region.
  2. Apply optional offset converters: Chinese word segmentation, then Unicode normalisation. Each converter keeps offset maps.
  3. Call `louisHelper.translate([table, "braille-patterns.cti"], text, typeform=..., mode=..., cursorPos=...)`. This returns cells, `brailleToRawPos`, `rawToBraillePos` and `brailleCursorPos`.
  4. Map the offsets back through the converters.
  5. OR `SELECTION_SHAPE` (0xC0, dots 7+8) into every selected cell.
  [regions/base.py](https://github.com/nvaccess/nvda/blob/master/source/braille/regions/base.py)
- `TextRegion(text)` is the plain-string region used for messages. [regions/base.py](https://github.com/nvaccess/nvda/blob/master/source/braille/regions/base.py)

**Region subclasses**
- `NVDAObjectRegion(obj, appendText)` shows an object's name, value, states, role, etc. through `getPropertiesBraille`. `ReviewNVDAObjectRegion` is the review-cursor variant. [regions/NVDAObject.py](https://github.com/nvaccess/nvda/blob/master/source/braille/regions/NVDAObject.py)
- `TextInfoRegion(obj)` handles editable or document text. Subclasses are `CursorManagerRegion` (browse mode / virtual buffers), `ReviewTextInfoRegion` and `ReviewCursorManagerRegion`. [regions/textInfo.py](https://github.com/nvaccess/nvda/blob/master/source/braille/regions/textInfo.py)
- How `TextInfoRegion.update()` builds the line:
  - It gets the selection as a TextInfo and expands it to the reading unit, which is a line, or a paragraph when "read by paragraph" is on.
  - It fetches the unit in three chunks: before the selection, the selection itself, and after the selection. Field and format text goes through `_addTextWithFields`. A `_rawToContentPos` map separates real content from inserted field text.
  - Untranslated braille input is inserted inline at the cursor, between `INPUT_START_IND "⣏"` and `INPUT_END_IND " ⣹"`.
  - Line endings are stripped. A trailing space is appended so the cursor can sit at the end of the line.
  - `hidePreviousRegions` is set when the line is not the start of the object, which hides the context.
  - `focusToHardLeft = self._isMultiline()`, so multiline edits start at the left edge of the display.
  [regions/textInfo.py](https://github.com/nvaccess/nvda/blob/master/source/braille/regions/textInfo.py)
- Routing in `TextInfoRegion.routeTo(braillePos)`:
  - If the position falls inside the untranslated input, it only moves the input cursor.
  - Otherwise `getTextInfoForBraillePos` converts it to a TextInfo. If that equals the current caret, it **activates** the position (`_getSelection().activate()`). If not, it moves the caret with `_setCursor(info)` and speaks the result (`_speakOnRouting`).
  - In other words, the first press moves the caret and a second press at the same spot activates.
  [regions/textInfo.py](https://github.com/nvaccess/nvda/blob/master/source/braille/regions/textInfo.py)
- `getFocusRegions(obj, review)` asks the object to override first (`obj.getBrailleRegions(review=review)`, an app-module hook). If there is no override, it yields an `NVDAObjectRegion`, followed by a `TextInfoRegion` when the object is a `CursorManager`, a `DocumentTreeInterceptor`, or `NVDAObjectHasUsefulText(obj)`. [regions/focus.py](https://github.com/nvaccess/nvda/blob/master/source/braille/regions/focus.py)

**Focus context presentation** (`regions/focus.py`, `constants.py`)
- `getFocusContextRegions(obj, oldFocusRegions)` walks `api.getFocusAncestors()`, skips the desktop (index 0) and any ancestor where `parent.isPresentableFocusAncestor` is false, and yields `NVDAObjectRegion(parent, appendText=" ")`.
- It **reuses cached regions** from the previous focus for the common ancestry. The cache is tagged with `_focusAncestorIndex` and invalidated by `invalidateCachedFocusAncestors(index)`.
- In "changedContext" mode it sets `focusToHardLeft` on the first *new* ancestor.
[regions/focus.py](https://github.com/nvaccess/nvda/blob/master/source/braille/regions/focus.py)
- There are three presentation modes:
  - `CONTEXTPRES_CHANGEDCONTEXT` ("Fill display for context changes", the default)
  - `CONTEXTPRES_FILL` ("Always fill display", the default before 2017.3)
  - `CONTEXTPRES_SCROLL` ("Only when scrolling back")
  [constants.py](https://github.com/nvaccess/nvda/blob/master/source/braille/constants.py)
- `BrailleHandler._doNewObject` clears `mainBuffer`, appends the regions and sets `focusToHardLeft` on the first focus region if the ancestry did not change (for example when moving in a list). It then calls `mainBuffer.focus(lastRegion)` and `scrollToCursorOrSelection`. [brailleHandler.py](https://github.com/nvaccess/nvda/blob/master/source/braille/brailleHandler.py)

**BrailleBuffer: windowing, panning and word wrap** (`buffers.py`)
- Holds `regions`, the concatenated `brailleCells`, and maps such as `bufferPosToRegionPos`, `regionPosToBufferPos`, `bufferPosToWindowPos` and `windowPosToBufferPos`. Also provides `scrollForward/scrollBack/scrollTo(region,pos)/focus(region)/routeTo(windowPos)/saveWindow/restoreWindow` and the properties `windowBrailleCells`, `windowRawText` and `cursorWindowPos`. [buffers.py](https://github.com/nvaccess/nvda/blob/master/source/braille/buffers.py)
- Text wrap (2026.3) replaced the boolean "word wrap" with four values: Off, Show mark when words are cut, At word boundaries, and At word or syllable boundaries.
  - The syllable mode uses `textUtils.hyphenation.getHyphenPositions(word, language)`.
  - When a word is cut, the row's last cell shows `CONTINUATION_SHAPE` (dots 7-8).
  - The window is computed per row, so it works on **multi-line displays** (`_calculateWindowRowBufferOffsets`).
  [buffers.py](https://github.com/nvaccess/nvda/blob/master/source/braille/buffers.py); [changes.md 2026.3 #17010](https://github.com/nvaccess/nvda/blob/master/user_docs/en/changes.md)
- `_set_windowEndPos` (scrolling back) will not scroll past the start of a region with `focusToHardLeft`. With wrap on, it tries not to split words by starting after a block of spaces. [buffers.py](https://github.com/nvaccess/nvda/blob/master/source/braille/buffers.py)

**BrailleHandler: event entry points and state** (`brailleHandler.py`)
- Holds two buffers, `mainBuffer` and `messageBuffer`, with `self.buffer` pointing at the active one. Also holds `_tether`, `_cursorPos`, `_cells`, `_cursorBlinkTimer` and `_regionsPendingUpdate`. [brailleHandler.py](https://github.com/nvaccess/nvda/blob/master/source/braille/brailleHandler.py)
- Entry points called by the event layer:
  - `handleGainFocus(obj)`: auto-tethers to focus, uses the tree interceptor when it is not in pass-through, then calls `_doNewObject(chain(getFocusContextRegions, getFocusRegions))`.
  - `handleCaretMove(obj)`: marks the last region `pendingCaretUpdate` and adds it to `_regionsPendingUpdate`. This is **deferred/coalesced**.
  - `handleUpdate(obj)`: for property changes. It scans the visible regions backwards for the object. Progress bars are a special case: the containing dialog is updated at most once per second.
  - `handleReviewMove()`: auto-tethers to review.
  - `_handlePendingUpdate()`: does a `saveWindow()`, re-runs `region.update()` on all pending regions, calls `mainBuffer.update()`, `restoreWindow()` and `scrollToCursorOrSelection`, then `update()`.
  [brailleHandler.py](https://github.com/nvaccess/nvda/blob/master/source/braille/brailleHandler.py)
- Tethering uses `TetherTo.AUTO/FOCUS/REVIEW` (now in `config.configFlags`). `setTether(tether, auto=True)` lets automatic mode follow whichever of focus or review moved last. [brailleHandler.py](https://github.com/nvaccess/nvda/blob/master/source/braille/brailleHandler.py)
- Messages work through `message(text)`:
  - It switches `self.buffer` to `messageBuffer` and shows a `TextRegion`.
  - It starts `wx.CallLater(messageTimeout*1000, _dismissMessage)`. Panning restarts that timer. "Show indefinitely" disables it.
  - A routing key dismisses the message at once. After any keypress (checked with `keyboardHandler.keyCounter`), the next main-buffer update dismisses it.
  [brailleHandler.py](https://github.com/nvaccess/nvda/blob/master/source/braille/brailleHandler.py)
- Cursor rendering in `_displayWithCursor`:
  - It ORs `cursorShapeFocus` or `cursorShapeReview` into `cells[_cursorPos]`, depending on the tether.
  - Shapes come from `CURSOR_SHAPES`: 0xC0 (dots 7+8), 0x80 (dot 8) or 0xFF (all dots).
  - Blinking uses `gui.NonReEntrantTimer(self._blink)` at `cursorBlinkRate`, started with `wx.CallAfter` "to avoid wx assertions" when called from a detection thread.
  - When the handler uses fewer cells than the physical display has, `END_OF_BRAILLE_OUTPUT_SHAPE` (0xFF) marks the boundary.
  [brailleHandler.py](https://github.com/nvaccess/nvda/blob/master/source/braille/brailleHandler.py); [constants.py](https://github.com/nvaccess/nvda/blob/master/source/braille/constants.py)
- Other features:
  - Automatic scrolling `autoScroll(enable)` (NVDA 2026.2, #18573)
  - `BrailleMode.SPEECH_OUTPUT` ("display speech output" mode, added in 2024.x, #15898). It hooks `speech.extensions.pre_speech` to braille the spoken text.
  - Secure desktop and session-lock handling (`objectBelowLockScreenAndWindowsIsLocked`)
  - Config-profile switch hooks
  [brailleHandler.py](https://github.com/nvaccess/nvda/blob/master/source/braille/brailleHandler.py); [changes.md](https://github.com/nvaccess/nvda/blob/master/user_docs/en/changes.md)

**Threading model**
- Region building, translation and buffer logic all run on NVDA's **main thread** (the wx/event-queue thread). For example, `initialDisplay` is queued with `queueHandler.queueFunction(queueHandler.eventQueue, ...)`. Timers are wx timers. [brailleHandler.py](https://github.com/nvaccess/nvda/blob/master/source/braille/brailleHandler.py)
- Writing cells (`_writeCells`):
  - Cells are first normalised to the physical rows and columns (`_normalizeCellArraySize`).
  - If `display.isThreadSafe` is False, `display.display(cells)` is called synchronously on the main thread.
  - Otherwise the cells are stored in `queuedWrite` under `queuedWriteLock`, and `hwIo.bgThread.queueAsApc(_bgThreadExecutor)` runs only if nothing was already queued and no ACK is pending.
  - The code comment explains: "if multiple writes occur while an earlier write is still in progress, we skip all but the last."
  [brailleHandler.py](https://github.com/nvaccess/nvda/blob/master/source/braille/brailleHandler.py)
- ACK flow control: drivers with `receivesAckPackets=True` set `_awaitingAck` after each write. A waitable timer at twice `driver.timeout` resets it if the ACK never arrives (`_ackTimeoutResetter`). [brailleHandler.py](https://github.com/nvaccess/nvda/blob/master/source/braille/brailleHandler.py)
- `hwIo.IoThread(threading.Thread)` is one background thread. It runs Python callables as Win32 **APCs** (`QueueUserAPC`), overlapped-I/O **completion routines** (`queueAsCompletionRoutine`) and **waitable timers**. `hwIo.base.IoBase` and its subclasses `Serial`, `Bulk` and `Hid` (in `hwIo/hid.py`) do overlapped `ReadFile`/`WriteFile` and call the driver's `onReceive` from the I/O thread. `hwIo.ble` (2026.3) adds Bluetooth LE through the **Bleak** library, with a `Scanner` singleton and a `Ble` class that implements `IoBase`. [hwIo/ioThread.py](https://github.com/nvaccess/nvda/blob/master/source/hwIo/ioThread.py); [hwIo/__init__.py](https://github.com/nvaccess/nvda/blob/master/source/hwIo/__init__.py); [hwIo/ble/__init__.py](https://github.com/nvaccess/nvda/blob/master/source/hwIo/ble/__init__.py); [changes.md 2026.3](https://github.com/nvaccess/nvda/blob/master/user_docs/en/changes.md)
- Driver input (key presses) arrives on the I/O thread. Drivers build `BrailleDisplayGesture` objects and call `inputCore.manager.executeGesture`, which marshals the script to the main thread. [display/driver.py docstring](https://github.com/nvaccess/nvda/blob/master/source/braille/display/driver.py)

**Display driver contract** (`braille/display/driver.py`)
- `BrailleDisplayDriver(driverHandler.Driver)` has these members:
  - Class attributes: `name`, `description`, `isThreadSafe=False`, `supportsAutomaticDetection=False`, `receivesAckPackets=False`, `timeout=0.2`, `numCells` (or `numRows` plus `numCols` for multi-line), `gestureMap`
  - Class methods: `check()`, `registerAutomaticDetection(driverRegistrar)`, `getManualPorts()`
  - Instance methods: `display(cells)`, `terminate()`, which blanks the display
  [display/driver.py](https://github.com/nvaccess/nvda/blob/master/source/braille/display/driver.py)
- For auto-detection, the docstring requires a thread-safe driver with `supportsAutomaticDetection=True` that implements `registerAutomaticDetection`. [display/driver.py](https://github.com/nvaccess/nvda/blob/master/source/braille/display/driver.py)
- `BrailleDisplayGesture(inputCore.InputGesture)` provides `source` (the driver name), `model`, `id` (keys joined by "+") and `cellIndexes`.
  - `cellIndexes` replaced `routingIndex` in 2026.3, to support **multi-routing** (#20001).
  - The gesture's identifiers are `br(source.model):id` and `br(source):id`. They are looked up in the driver `gestureMap`, the user gesture map, and add-on or app-module `__gestures`.
  [display/gesture.py](https://github.com/nvaccess/nvda/blob/master/source/braille/display/gesture.py); [changes.md 2026.3](https://github.com/nvaccess/nvda/blob/master/user_docs/en/changes.md)
- Multi-line support:
  - Standard HID braille uses all rows (2024.4, #16993).
  - DotPad is supported as a multiline display (2025.1).
  - Monarch has point-and-click routing (2025.2).
  [changes.md](https://github.com/nvaccess/nvda/blob/master/user_docs/en/changes.md)

**Auto-detection** (`bdDetect.py`, 886 lines)
- `_Detector` scans on a `ThreadPoolExecutor(1)` background worker.
  - It rescans on `WM_DEVICECHANGE`/`DBT_DEVNODES_CHANGED`, which arrives through `messageWindow.pre_handleWindowMessage`.
  - It polls Bluetooth on app switch (`appModuleHandler.post_appSwitch`).
  - It supports `preferredDevice` and `limitToDevices`.
  [bdDetect.py](https://github.com/nvaccess/nvda/blob/master/source/bdDetect.py)
- Matching:
  - A device is a `DeviceMatch(type, id, port, deviceInfo)`, where `ProtocolType` is HID or SERIAL and `CommunicationType` is BLUETOOTH.
  - Drivers register USB VID/PID lists or Bluetooth match functions through `DriverRegistrar.addUsbDevice(s)/addBluetoothDevices/addDeviceScanner`.
  - Generic **HID braille, usage page 0x41**, is checked *after* vendor drivers, so a vendor-specific driver wins.
  - `scanForDevices` is an `extensionPoints.Chain` that add-ons can extend.
  [bdDetect.py](https://github.com/nvaccess/nvda/blob/master/source/bdDetect.py)

**Braille input** (`braille/input/inputHandler.py`)
- `BrailleInputHandler` keeps `bufferBraille` (cells typed so far), `bufferText`, `untranslatedBraille` and `untranslatedStart`. [inputHandler.py](https://github.com/nvaccess/nvda/blob/master/source/braille/input/inputHandler.py)
- Uncontracted input is back-translated after every cell. Contracted input is back-translated only at the end of a word, when space is pressed.
- `useContractedForCurrentFocus` is true only when the table is contracted, the focus is a text object and no modifiers are held. With modifiers held or a non-text focus, it falls back to per-character input.
- Back-translation uses `louisHelper.backTranslate(...)`, with liblouis `dotsIO | noUndefinedDots`.
- For contracted cells it "reports a guess" by speaking, through `_reportContractedCell`.
- [inputHandler.py](https://github.com/nvaccess/nvda/blob/master/source/braille/input/inputHandler.py); [louisHelper.py](https://github.com/nvaccess/nvda/blob/master/source/louisHelper.py)
- Typed text is sent as `SendInput` with `KEYEVENTF_UNICODE` keyboard events. Modifiers are emulated with `toggleModifier(s)`. `enter()` emulates the Enter gesture. [inputHandler.py](https://github.com/nvaccess/nvda/blob/master/source/braille/input/inputHandler.py)

**Extension points / add-on API** (`braille/extensions.py`)
- Defined there: `pre_writeCells` (an Action with cells, rawText and currentCellCount), `filter_displayDimensions` (a Filter that replaces the deprecated `filter_displaySize`), `displaySizeChanged`, `displayChanged`, `decide_enabled` (a Decider), and the private `_decide_disabledIncludesMessages`, `_pre_showBrailleMessage` and `_post_dismissBrailleMessage`. The documented motivation is Remote Access: mirroring cells and adapting the cell count to the remote display. [extensions.py](https://github.com/nvaccess/nvda/blob/master/source/braille/extensions.py)
- Also available: `brailleViewer.postBrailleViewerToolToggledAction`, per-object `getBrailleRegions(review)` overrides, and add-on drivers dropped into `brailleDisplayDrivers`. [brailleHandler.py](https://github.com/nvaccess/nvda/blob/master/source/braille/brailleHandler.py); [regions/focus.py](https://github.com/nvaccess/nvda/blob/master/source/braille/regions/focus.py)

**Recent changes to note**
- liblouis was updated to 3.39.0 in 2026.3, adding new tables and **new Italian 6-dot tables in 2026.2** (liblouis 3.37.0), and to 3.40.0 on master (2027.1).
- Braille follows say-all in browse mode (2026.3, #3287).
- Sensitive content is no longer shown on shutdown (2026.2 security advisory).
[changes.md](https://github.com/nvaccess/nvda/blob/master/user_docs/en/changes.md)

### Inferences
- The core pattern to copy for Grillo:
  - Regions own their text and offset maps.
  - The buffer owns the window.
  - The handler owns tether, messages and cursor.
  - The driver only gets `display(cells)`.
  - An I/O thread does "latest write wins" coalescing.
  - Caret updates are deferred and batched (`_regionsPendingUpdate`), so rapid caret events don't each trigger a translate-and-write.
- Translating per region, with `rawToBraillePos`/`brailleToRawPos` maps, is the key to routing and to placing the cursor and selection under contracted braille. Grillo should design the data structure around these maps from day one.
- NVDA's `brltty` driver shows that a whole family of displays can be covered with one BrlAPI-client driver. On Windows this needs a BRLTTY service to be installed.

### Gaps
- I did not read `louisHelper.translate` line by line, or the HID driver `hidBrailleStandard.py`. Their contracts are summarised from call sites.
- I did not check whether the 2027.1 items on master (liblouis 3.40, multi-routing selection) have shipped. As of 2026-12-05 they appear unreleased.

---

## Q2. What goes on the display (context, role/state abbreviations, formatting with dots 7-8) and how sync with the caret and review cursor works

### Takeaway
All of the major screen readers use a compact, abbreviated "object line": name, value, states, then the role abbreviation. NVDA and JAWS order these items differently. All of them mark selection with dots 7+8. Formatting is shown either as inline markers or as dot-7/8 underlining, and only for attributes the user enables. Sync works through events: focus events rebuild the whole line, caret events re-translate only the text region and re-scroll to the cursor.

### Cited findings
- **NVDA order** in `getPropertiesBraille`:
  - The order is name, value, states, roleText, then errorMessage and others.
  - Headings become `h<level>` and visited links become `vlnk`.
  - A multiselect list becomes `mslst`, with the child count appended.
  - The role is omitted for roles in `controlTypes.silentRolesOnFocus` when there is a name or a table cell coordinate.
  [regions/properties.py](https://github.com/nvaccess/nvda/blob/master/source/braille/regions/properties.py)
- **NVDA role abbreviations** (`braille/labels.py`, 55 roles): wnd, dlg, chk, rbtn, edt, btn, mnubar, mnuitem, mnu, cbo, lst, gra, hlp, tltip, lnk, tv, tvitem, tabctl, prgbar, bsyind, scrlbar, stbar, tbl, tlbar, drbtn, bqt, doc, app, grp, and so on. A separator is shown as "⠤⠤⠤⠤⠤". All labels are translatable with `_()`. [labels.py](https://github.com/nvaccess/nvda/blob/master/source/braille/labels.py)
- **NVDA state labels** (27 states):
  - selected → "sel"; read-only → "ro"; expanded → "-"; collapsed → "+"; has popup → "submnu"; protected → "***"; required → "req"; invalid entry → "invalid"
  - Checked, half-checked, pressed and half-pressed are shown as **dot-pattern pictograms**: CHECKED "⣏⣿⣹", HALFCHECKED "⣏⣸⣹", PRESSED "⢎⣿⡱", HALF_PRESSED "⢎⣸⡱"
  - There are also negative state labels (for example "not checked").
  [labels.py](https://github.com/nvaccess/nvda/blob/master/source/braille/labels.py)
- **NVDA formatting** has two display modes, set by `fontFormattingDisplay`:
  - **LIBLOUIS mode** passes bold, italic and underline as liblouis **typeforms** (`_getTypeformFromFormatField`), so the table emits its own emphasis indicators.
  - **TAGS mode** inserts translatable markers: bold ⠃…⡃, italic ⠊…⡊, underline ⠥…⡥, strikethrough ⠎…⡎, spelling error ⠑…⡑, grammar error ⠛…⡛. The start marker is the letter and the end marker is the same letter plus dot 7. Format tags are wrapped in ⣋…⣙.
  - There is also an optional paragraph-start marker.
  [formatting.py](https://github.com/nvaccess/nvda/blob/master/source/braille/formatting.py); [regions/textInfo.py](https://github.com/nvaccess/nvda/blob/master/source/braille/regions/textInfo.py)
- **NVDA sync**:
  - A caret event calls `handleCaretMove`, which marks the region pending. The pending update re-runs `TextInfoRegion.update()`, which re-reads the current line around the caret.
  - `scrollToCursorOrSelection` then keeps the cursor visible. When there is a selection, it scrolls to the unanchored end (`isTextSelectionAnchoredAtStart`).
  - Review-cursor moves go through `handleReviewMove` and use `Review*Region` classes, which route by moving the review position instead of the caret.
  [brailleHandler.py](https://github.com/nvaccess/nvda/blob/master/source/braille/brailleHandler.py); [regions/textInfo.py](https://github.com/nvaccess/nvda/blob/master/source/braille/regions/textInfo.py)
- **Orca** abbreviates roles in `braille_rolenames.short_role_names`, keyed by `Atspi.Role`, for example alrt, anim, arw, cal, cnv, cptn and chk. The translator note says: "we strive to keep them around three characters to preserve real estate". Full role names are used when `full_rolenames` is set in the generator context, and a verbose/brief verbosity setting exists. [braille_rolenames.py](https://gitlab.gnome.org/GNOME/orca/-/blob/main/src/orca/braille_rolenames.py); [braille_generator.py](https://gitlab.gnome.org/GNOME/orca/-/blob/main/src/orca/braille_generator.py)
- **Orca indicators** go into a per-cell **attrOr mask** that is sent to BrlAPI:
  - `selector_indicator` defaults to 0xC0 (dots 7 and 8), `link_indicator` to 0xC0, and `text_attributes_indicator` to 0x00 (none).
  - `get_attribute_mask()` ORs the indicator into the cells whose AT-SPI text attributes differ from the defaults, using the user's "attributes to braille" list. Spelling and grammar errors are also marked.
  - Under contraction, the mask is remapped through liblouis `out_position`.
  [braille.py](https://gitlab.gnome.org/GNOME/orca/-/blob/main/src/orca/braille.py)
- **JAWS** uses per-control-type "components" with an order such as `components=name,state,type`, type abbreviations such as `type=chk` or `btn`, and state symbols such as `csChecked=<X>`, `Unchecked < >` and `PartiallyChecked <->`. These are stored in `.jbs` files. [JAWS Scripting From Scratch, ch. 15](https://mrhunsaker.github.io/JAWS-Scripting-From-Scratch/chapter15.html)

### Inferences
- NVDA puts the role last ("Save btn") and JAWS's default puts name, state, type. Both rely on very short, *translatable* abbreviations. Grillo should keep these in an Italian-localisable table (for example "pls" for pulsante, "cas mod" for casella di modifica). There is no Italian standard to copy, so they would need to be checked with users.
- Using dot pictograms (⣏⣿⣹) for checked states avoids the cost of translating them and reads fast. Both NVDA and JAWS (`<X>`) prefer symbols to words for check states.

### Gaps
- I did not find the Italian translations of NVDA's braille role labels (`nvda.po` for `it`). Grillo could reuse them under GPL compatibility (NVDA is GPLv2+, Grillo is GPLv3), but that needs checking.

---

## Q3. Orca: braille module design, BrlAPI usage, liblouis contraction, flat review

### Takeaway
Orca (51.x) is a BrlAPI *client* of the BRLTTY daemon. Its module-level `braille.py` builds `Line`s from `Region`s (`Component`, `Text`, `Link`, `ReviewComponent`, `ReviewText`). It contracts text itself with python-louis. It then sends **text plus an attrOr mask plus a cursor position** through `brlapi.write(WriteStruct)`. All BrlAPI calls run on a dedicated worker thread fed by a queue, with results marshalled back to the GLib main loop.

### Cited findings
- Optional imports: `brlapi` and `louis`. Without liblouis, Orca does not contract. [braille.py](https://gitlab.gnome.org/GNOME/orca/-/blob/main/src/orca/braille.py)
- Class model: `Region(string, cursor_offset, expand_on_cursor, contracted)` → `Component(Region)` (an accessible object, routing performs its action) → `Link(Component)`. Text regions are `_AccessibleTextRegion(Region)` → `Text` (caret-tracking) and `ReviewText` (flat review). `ReviewComponent` is the flat-review object. `Line` holds the regions (`add_regions`, `get_region_at_offset`, `process_routing_key`). [braille.py](https://gitlab.gnome.org/GNOME/orca/-/blob/main/src/orca/braille.py)
- Contraction happens in `Region._contract_line`. It calls `LOUIS.translate([table], line, cursorPos=..., mode=compbrlAtCursor if enabled)` and keeps `_in_position`/`_out_position` for routing and masks. The cursor is clamped when it sits beyond the end. Expanding the word at the cursor is supported. [braille.py](https://gitlab.gnome.org/GNOME/orca/-/blob/main/src/orca/braille.py)
- Output in `_paint_display`:
  - It cuts the viewport substring from `line_info.string` and pads it to `display_size[0]`.
  - It builds a `brlapi.WriteStruct` with `regionBegin=1`, `regionSize`, `text=substring`, `cursor=cursor_cell` and `attrOr=submask`, and enqueues `brlapi.write(write_struct)`.
  - It also calls an on-screen **braille monitor** callback.
  [braille.py](https://gitlab.gnome.org/GNOME/orca/-/blob/main/src/orca/braille.py)
- Orca sends **text**, not dot patterns, so BRLTTY's own text table converts characters to dots. Contracted output from liblouis is still a string. This is a design choice that differs from NVDA, which sends dot bytes. [braille.py](https://gitlab.gnome.org/GNOME/orca/-/blob/main/src/orca/braille.py)
- Threading and connection:
  - `_brlapi_connect_worker` runs on a thread. It creates `brlapi.Connection()`, calls `enterTtyModeWithPath()` and reads `displaySize`, then runs `_brlapi_worker_loop`, which takes `_BrlapiTask`s from a `queue.Queue`.
  - Success and failure callbacks are posted back with `GLib.idle_add`.
  - Key input is read with `GLib.io_add_watch` on the BrlAPI file descriptor, then `brlapi.readKey(False)` and `expandKeyCode`.
  - Retries use exponential backoff, from `_BRLAPI_RETRY_DELAY_MS=2000` up to 60000 ms. There is a connect timeout of 5000 ms and a display-size poll every 500 ms.
  - The client priority is set through `PARAM_CLIENT_PRIORITY`: idle 0, default 50, high 70.
  [braille.py](https://gitlab.gnome.org/GNOME/orca/-/blob/main/src/orca/braille.py)
- Input commands are BRLTTY command codes:
  - `KEY_CMD_FWINLT/FWINRT` (pan), `LNUP/LNDN`, `ROUTE`, `HOME`, `TOP_LEFT/BOT_LEFT`, `SIXDOTS`, `CUTBEGIN/CUTLINE` (copy).
  - `setup_key_ranges` restricts which keys BrlAPI hands to Orca. Everything else stays with BRLTTY.
  - So Orca uses BRLTTY's per-device keymaps and does not map raw keys itself.
  [braille.py](https://gitlab.gnome.org/GNOME/orca/-/blob/main/src/orca/braille.py)
- Messages use `display_message(message, flash_time)`. `_init_flash` saves the current lines, focus region and viewport in `_FlashState`, then `GLib.timeout_add(flash_time, _flash_callback)` restores them. A negative time means the message stays until dismissed (`kill_flash`). [braille.py](https://gitlab.gnome.org/GNOME/orca/-/blob/main/src/orca/braille.py)
- Panning is done by `pan_left/pan_right(pan_amount)`. Word wrap is handled by `_adjust_for_word_wrap`, which uses `_compute_ranges`. There is an optional end-of-line indicator (`enable_eol`). [braille.py](https://gitlab.gnome.org/GNOME/orca/-/blob/main/src/orca/braille.py)
- Flat review lives in `flat_review.py` (the model of the screen as zones and lines) and `flat_review_presenter.py`. The presenter has `_update_braille` (deferred and flushed with `_flush_deferred_braille`) and `pan_braille_left/right`, which move to the previous or next flat-review zone when the display reaches the edge (`braille.get_region_at_cell(1)`). [flat_review_presenter.py](https://gitlab.gnome.org/GNOME/orca/-/blob/main/src/orca/flat_review_presenter.py)
- The braille presenter is split from the generator. `braille_generator.py` produces regions from AT-SPI objects using a `BrailleGeneratorContext` (verbose, full_rolenames, include_context). `braille_presenter.py` handles settings and commands. This is part of Orca's wider "presenter" refactor. [Orca src tree](https://gitlab.gnome.org/GNOME/orca/-/tree/main/src/orca)

### Inferences
- Orca's design shows a clean threading split. A single-consumer worker thread owns the device connection, and the UI or event loop never blocks on I/O. This matches NVDA's `hwIo.bgThread`.
- Relying on BRLTTY for drivers and keymaps cuts driver work to almost nothing, at the cost of depending on an external daemon. On Windows that means installing the BRLTTY service and switching USB drivers (libusb/WinUSB), which can conflict with vendor drivers used by NVDA and JAWS.

### Gaps
- I did not verify how Orca's contracted output string is mapped to dots in BRLTTY. Liblouis output without dotsIO uses the table's display characters, and these must match BRLTTY's text table. This is worth testing before reusing Orca's approach.

---

## Q4. JAWS: structured vs line mode, Braille Study Mode, scripting

### Takeaway
JAWS is closed source. Its braille content is driven by **Braille.jss** functions (`BrailleAddObject<Component>`) and declarative **.jbs** "structured data" files. The .jbs files list, for each control subtype, which components to show, in what order, and with which abbreviation. Users and scripters extend this by adding a component alias and a matching `BrailleAddObject<Name>` function. The idea worth borrowing is a declarative, per-app, per-control template.

### Cited findings
- Modes:
  - **Structured mode** is the default. It shows descriptive control information: name, type, state, and so on.
  - **Line mode** sends the line of text at the active cursor.
  - [FS lesson transcript](https://support.freedomscientific.com/teachers/lessons/8.2_Transcript-StartupWizardBrailleOptions.htm); [CSB JAWS braille](https://srt.csb-cde.ca.gov/jaws/jaws-braille.html)
  - There is also a "Speech output" mode. I could not find a primary source for its details, so they are listed in Gaps.
- Default braille functions live in **Braille.jss**. Global structured settings are in **Default.jbs**, and per-application settings in `<App>.jbs`, alongside `<App>.jss`. [Scripting From Scratch ch.15](https://mrhunsaker.github.io/JAWS-Scripting-From-Scratch/chapter15.html)
- .jbs sections:
  - Each control has a `[SubtypeCodeNN]` section with `components=name,state,type`, `type=chk`, `removed=...` and `displayname`.
  - `[Component Aliases]` maps a key to a description, for example `UnreadMessageCount=Number of Unread Messages`.
  - State aliases and symbols look like `csChecked=<X>`.
  - A custom component needs a function named `BrailleAddObject<Component>(int nSubtypeCode)`. Inside it, `BrailleAddString(text, x, y, attributes)` adds the text.
  [Scripting From Scratch ch.15](https://mrhunsaker.github.io/JAWS-Scripting-From-Scratch/chapter15.html)
- Other built-in functions include `BrailleAddBrlCursorLine`, which adds the line at the braille cursor in Structured mode, and `BrailleAddColorField`. [search summary of FS docs, via Scripting From Scratch appx](https://mrhunsaker.github.io/JAWS-Scripting-From-Scratch/Appx2-8.html)
- **Braille Study Mode** is a learning aid. With it on, pressing a routing key together with a navigation or selector button makes JAWS speak the character or spell the word under that cell. It is toggled in Quick Settings (Insert+V). [FS lesson 8.7](https://support.freedomscientific.com/teachers/lessons/8.7_BrailleStudyMode.htm); [FS blog](https://blog.freedomscientific.com/increase-braille-literacy-with-braille-study-mode/)
- **Split Braille** (JAWS 2024) shows content from different places on the same braille line. [Softpedia JAWS changelog](https://www.softpedia.com/progChangelog/JAWS-Changelog-219438.html) (a secondary source)

### Inferences
- The JAWS model (a template per role, a declared component order, per-app overrides, a script hook per component) maps well onto a Python dict or JSON. One possible shape: `{role: {"components": ["name","value","states","role"], "abbr": "pls"}}` with app-module overrides. That would give Grillo JAWS-like customisability without a scripting language.
- A "Braille Study Mode" equivalent (routing key plus modifier speaks the character or word under it) is cheap to build once routing maps exist, and helps braille learners. Grillo's audience includes Italian schools.

### Gaps
- There is no primary source for the `BrailleString` function or the full `BrailleAddObject*` list. The FS scripting reference was not reachable in this pass.
- I found no detail on how JAWS 2025/2026 handles multi-line displays (Monarch, DotPad) internally. APH announced a JAWS build for multi-line displays, but I did not verify its details. [APH blog](https://www.aph.org/blog/cutting-edge-meets-agility-new-jaws-version-coming-soon-for-multi-line-braille-displays/)

---

## Q5. Windows Narrator: BRLTTY + liblouis integration

### Takeaway
Narrator's braille support is an optional Windows feature, "Accessibility – Braille support". It downloads open-source **BRLTTY** (drivers, running as a service) and **liblouis** (translation), with Narrator acting as a BrlAPI client. It supports USB and serial but **not Bluetooth**. It lets you pick a separate braille display driver so the device can be shared with JAWS or NVDA. Microsoft's current user docs do not name BRLTTY or liblouis, so that link rests on BRLTTY-project and secondary sources.

### Cited findings
- To install, go to Settings > Accessibility > Narrator > "Use a braille display with Narrator" > "Download and install Braille". A restart is required. The feature appears as "Accessibility – Braille support" under Optional features. [MS Support ch.8](https://support.microsoft.com/windows/chapter-8-using-narrator-with-braille-3e5f065b-1c9d-6eb2-ec6d-1d07c9e94b20)
- Connections: USB and serial only. In Microsoft's words, "Bluetooth support is not available when using your braille display with Narrator". [MS Support ch.8](https://support.microsoft.com/windows/chapter-8-using-narrator-with-braille-3e5f065b-1c9d-6eb2-ec6d-1d07c9e94b20)
- Driver sharing: the "Braille display driver" setting picks the driver used by a third-party screen reader, so the user can switch between Narrator and JAWS/NVDA. This is not needed with JAWS 2022.2204.20 or later. This points to a USB driver swap (BRLTTY's libusb/WinUSB versus the vendor driver). [MS Support ch.8](https://support.microsoft.com/windows/chapter-8-using-narrator-with-braille-3e5f065b-1c9d-6eb2-ec6d-1d07c9e94b20)
- Features:
  - Separate input and output tables: grade 1, grade 2 or 8-dot computer braille, per language
  - Cursor shape and blink settings, and a flash-message (notification) timeout
  - Navigation modes such as paragraph
  - Touch cursors: one = primary action, two adjacent = secondary action, two non-adjacent = context menu
  - Modifier chords: Space+dots for Win/Alt/Ctrl/Shift/AltGr/Narrator
  - Space+Routing 1–12 sends F1–F12
  - A **Braille viewer** (August 2025 Windows update, Narrator+Alt+B)
  [MS Support ch.8](https://support.microsoft.com/windows/chapter-8-using-narrator-with-braille-3e5f065b-1c9d-6eb2-ec6d-1d07c9e94b20)
- Windows 11 22H2 added more displays and third-party screen reader co-existence. KB5022913 (February 2023) added newly supported displays. [MS Support ch.8](https://support.microsoft.com/windows/chapter-8-using-narrator-with-braille-3e5f065b-1c9d-6eb2-ec6d-1d07c9e94b20)
- BRLTTY and liblouis:
  - A 2017 Insider-preview write-up says users had to "download and install the BRLTTY and Liblouis open source software libraries" from the Narrator settings. [TheTechPortal, build 15025](https://thetechportal.com/2017/02/02/windows-10-preview-build-15025/)
  - The BrlAPI project page lists "Microsoft's Narrator Braille support" among BrlAPI users. [BrlAPI page](https://brl.thefreecat.org/)
  - A 2019 user report says the BRLTTY service loads when Narrator starts and unloads when it exits. [nvda groups.io](https://nvda.groups.io/g/nvda/topic/brltty_anything_new/32508993)
  - A 2025 forum comment says Narrator ships BRLTTY 6.4.1. This is unverified. [AppleVis comment](https://applevis.com/comment/185957)
- Braille arrived in Windows 10 as a preview/beta feature (about 2017–2019). A February 2019 PRCVI post described USB/serial support and UEB. [PRCVI blog 2019](https://www.prcvi.org/outreach/outreaching-blog/posts/2019/february/braille-support-in-windows-narrator/)

### Inferences
- Narrator shows that "BRLTTY as a Windows service plus a BrlAPI client" is viable in production on Windows. The costs are no Bluetooth and USB driver conflicts with other screen readers.
- For Grillo (Python, GPL-3), BRLTTY (LGPL-2.1 for BrlAPI) and liblouis (LGPL-2.1+) are both licence-compatible.
- A hybrid is possible: native HID braille plus a few native drivers, with a BrlAPI fallback (as NVDA's `brltty` driver does). It would avoid the forced driver swap.

### Gaps
- There is no official Microsoft document describing the internals: the BRLTTY version, the liblouis version, or how input and output translation are split. If 1903 is the cut-off for general availability (versus preview), that is unconfirmed by a primary source.
- I could not confirm whether Narrator supports HID braille (usage page 0x41) natively.

---

## Q6. Apple VoiceOver (macOS/iOS) and Android TalkBack

### Takeaway
Both platforms now treat **HID braille (USB-IF usage page 0x41)** as the generic transport.
- Apple publishes a detailed HID reference and uses liblouis tables alongside its own "System" tables.
- TalkBack (since 13.0, 2022) has a built-in braille display module that replaced BrailleBack. Its open-source code shows the internals: **embedded BRLTTY drivers via JNI** for legacy protocols, a **native HID path**, a **liblouis-based translator**, and a controller made of "consumers", wrap strategies and timed messages.
- Android 15+ also has a public `BrailleDisplayController` HID API for accessibility services.

### Cited findings – Apple
- Apple platforms support the HID braille protocol over **Bluetooth and USB**. On iPhone and iPad, USB works only on USB-C models. Availability starts at iOS/iPadOS 12, macOS 10.14 and watchOS 7.2. [Apple Braille HID reference](https://developer.apple.com/documentation/accessibility/braille-hid-reference-for-connecting-to-apple-platforms)
- Descriptor details:
  - Usages are `BrailleDisplay 0x01`, `BrailleRow 0x02`, 6-dot cell 0x03, 8-dot cell 0x04, `RouterSet1 0xFA`, `RouterKey 0x100`, Braille keyboard dots 0x201–0x208, Space 0x209, Pan Left/Right 0x21A/0x21B, plus face/left/right/top controls, joystick, D-pad and rocker.
  - Cell bytes use **ISO/TR 11548-1** dot-bit order. For example "h" = 19 = dots 1, 2, 5.
  - Input reports must send separate key-down and key-up events.
  [Apple Braille HID reference](https://developer.apple.com/documentation/accessibility/braille-hid-reference-for-connecting-to-apple-platforms)
- Two optional features:
  - A **Screen Reader Identifier** feature report (0x07). VoiceOver replies with a 16-byte UUID that differs between iOS and macOS, so firmware can adapt.
  - **Screen Reader Controls** (0x06), which carry semantic commands: NextInputMode, PanLeft, ToggleContracted, ReadAll, Rotor, NextHeading, and so on.
  For composite devices (braille plus keyboard), "the system handles keyboard events, but the screen reader handles the braille page events". [Apple Braille HID reference](https://developer.apple.com/documentation/accessibility/braille-hid-reference-for-connecting-to-apple-platforms)
- VoiceOver on Mac has separate input and output tables, with "System" and "Liblouis" tables offered for many languages. The default is uncontracted 6-dot, with contracted and 8-dot options, and status cells can be turned on and placed. [Apple VoiceOver guide – braille translation](https://support.apple.com/guide/voiceover/vo3017c92426/mac); [Use braille displays with VoiceOver on Mac](https://support.apple.com/guide/voiceover/use-braille-displays-with-voiceover-vo15607/mac)
- **Braille Access** (iOS/iPadOS 26, macOS Tahoe 26, announced May 2025) is a system braille note-taker mode. It includes a Nemeth/UEB-math calculator, BRF file reading, and Live Captions on the braille display. [Apple Newsroom May 2025](https://www.apple.com/newsroom/2025/05/apple-unveils-powerful-accessibility-features-coming-later-this-year/); [Helen Keller National Center](https://www.helenkeller.org/ios-26-braille-access/)

### Cited findings – Android TalkBack
- Built-in braille display support started in **TalkBack 13.0**, and BrailleBack is no longer needed. The first release supported UEB grades 1 and 2, Spanish, Arabic and Polish. TalkBack 13.1 added **USB** for HID displays such as the Humanware Mantis and BI 20X/40X and the Freedom Scientific Focus Blue. Today about 60 languages are listed. [Google support – Connect to a braille display](https://support.google.com/accessibility/android/answer/3535226?hl=en); [What's new 13.1](https://support.google.com/accessibility/android/answer/13208602?hl=en); [What's new 13.0](https://support.google.com/accessibility/android/answer/12345706?hl=en-GB); [Google blog](https://blog.google/products/android/braille-display-talkback/)
- Open-source layout (github.com/google/talkback, last commit 2026-03-19). The `braille/` directory has these modules:
  - `brailledisplay`
    - `controller/`: `BdController`, `CellsContent`, `CellsContentManager`, `TranslatorManager`, `EventManager`, `EditorConsumer`, `DefaultConsumer`, `SystemEventConsumer`, `NodeBrailler`, `TimedMessager`, `AutoScrollManager`, `CellContentOverlay`, `popupmessage/*` (Toast, Snackbar and Notification parsers with a pop-up history), `rule/BrailleRule`, and `wrapping/{SimpleWrapStrategy,EditorWordWrapStrategy}`
    - `platform/`: `BrailleDisplayManager`, `Displayer`, `connect/{bt,usb,hid}`
  - `brltty`: Java `BrlttyEncoder`, a per-vendor `SupportedDevice*` list (Al, Bm, Eu, Fs, Hm, Ht, Hw, Mm, Pm, Sk, Vo, Hid) and JNI `brlttywrapper/{libbrltty.c, BrlttyWrapper.c, hid_android.c, bluetooth_android.c}`
  - `translate`: `LibLouis`, `LibLouisTranslator(+Ueb1/Ueb2/French/Spanish)`, `ExpandableContractedTranslator`, `GoogleBrailleTranslator`
  - `brailleime`: the touch-screen braille keyboard
  - `common` and `interfaces`
  [google/talkback tree](https://github.com/google/talkback/tree/master/braille)
- Threading in `Displayer`: "a pair of handlers: a background handler which puts display encoding/decoding" on a `HandlerThread("DisplayerBG")`, and a main-looper handler for results. Writes go through `writeBrailleDots(byte[])`, and a queued write is replaced if one is already pending (`hasMessages(WRITE_BRAILLE_DOTS)`). This is the same "latest write wins" pattern as NVDA. [Displayer.java](https://github.com/google/talkback/blob/master/braille/brailledisplay/src/phone/java/com/google/android/accessibility/braille/brailledisplay/platform/Displayer.java)
- Android platform API: `android.accessibilityservice.BrailleDisplayController` lets an accessibility service connect to a **HID braille** display (usage page 0x41) over Bluetooth or USB. It receives the HID report descriptor in a callback, gets input reports as raw bytes, and sends output with `write(byte[])`, formatted per the descriptor and HIDRAW. [Android developers – BrailleDisplayController](https://developer.android.com/reference/android/accessibilityservice/BrailleDisplayController)

### Inferences
- TalkBack's architecture is the closest *recent, open-source* design after NVDA. It separates consumers (which decide content per context: editor, default, system events), a translator manager (liblouis), wrap strategies, a timed messager and a pop-up history, and a displayer on its own I/O thread with legacy protocols handled by embedded BRLTTY. The "consumer per context" split (an editor consumer versus a default object consumer) is a good pattern for Grillo.
- HID braille (0x41) is now the cross-platform baseline (Apple, Android, NVDA `hidBrailleStandard`, NVDA BLE HID since 2024.1). Implementing the HID standard first would cover most new displays with one driver.

### Gaps
- VoiceOver internals are not public. It is unknown how VoiceOver chooses the role abbreviations on the display, and how Braille Screen Input (touch) is wired to the braille translator.
- I did not confirm the exact API level of `BrailleDisplayController`. It appears to be Android 15 (API 35), but the reference page was only seen in search results.
- I did not read TalkBack's `CellsContent`/`BdController` code in detail.

---

## Q7. Published design documents, developer guides and papers

### Takeaway
There is no single authoritative design document on screen-reader braille architecture. The best "design docs" are the source code and docstrings of NVDA (`braille` package, `hwIo`, `bdDetect`), Orca (`braille.py`), TalkBack (`braille/`), plus the NVDA Developer Guide, the BRLTTY/BrlAPI documentation, and Apple's HID reference.

### Cited findings
- The NVDA Developer Guide covers the API deprecation process and how add-ons extend gestures, drivers and extension points. The changelog's "Changes for Developers" section is the de-facto braille API history. [NVDA changes.md](https://github.com/nvaccess/nvda/blob/master/user_docs/en/changes.md); [developerGuide](https://download.nvaccess.org/documentation/developerGuide.html)
- BrlAPI ("let applications write braille") is BRLTTY's client protocol. Its project page lists users including Orca, NVDA and Narrator. [BrlAPI page](https://brl.thefreecat.org/)
- Apple's HID reference is the clearest public spec of what a screen reader must handle from a HID braille device. [Apple Braille HID reference](https://developer.apple.com/documentation/accessibility/braille-hid-reference-for-connecting-to-apple-platforms)
- The BRLTTY on Windows documentation covers driver and service installation. [BRLTTY Windows doc (Debian sources)](https://sources.debian.org/data/main/b/brltty/6.9-1/doc/Windows.html)

### Inferences
- For Grillo, the practical "design document" is: (1) the NVDA `braille` package structure for content, buffering and tethering, (2) TalkBack's consumer/wrap/messager split, (3) Orca's and TalkBack's single-consumer I/O worker, and (4) Apple's HID spec for a generic driver.

### Gaps
- In this pass I found no peer-reviewed academic paper that specifically compares screen reader braille subsystem architectures. A targeted search on ACM ASSETS or the Journal on Technology and Persons with Disabilities might turn something up.
