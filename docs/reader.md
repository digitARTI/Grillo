# The screen reader

How Grillo's screen reader works and how to use it from the keyboard. Back to the [README](../README.md).

## Start and commands

`python -m grillo --reader` starts the reader alone: no assistant, no keys, no network (`--lettore`, the Italian
flag of 0.2.1 and earlier, still works). It announces the
element that gets focus as you move with Tab, the arrow keys and Alt+Tab, says what changes after a key (a
check mark, a value) and echoes letters and words as you type.

You give commands by holding down the **Grillo key**, and they follow NVDA's where NVDA has one. The Grillo
key is Insert or Caps Lock. In the settings (Keyboard category, «Grillo key») you can keep only one of the
two, or choose the Applications key or Scroll Lock, which NVDA, JAWS and Narrator do not use. Pressed twice
in a row, the key does its normal job.

They are the same as in the commands window (Grillo + 1), divided by topic in the same way. There each command
also has a short explanation, and you can change its key.

**Reading**

- **Tab**: the element that has focus; pressed twice it spells, three times it spells phonetically
- **T**: the window title; pressed twice it spells, three times it spells phonetically
- **B**: the whole window (if the program tells the reader nothing, the text read from the pixels)
- **L, or up arrow**: the line with the cursor; pressed twice it spells, three times it spells phonetically
- **A, or down arrow**: all the text from here on; any key stops it
- **Shift + S**: the selected text; pressed twice it spells, three times it spells phonetically
- **K**: the word with the cursor; pressed twice it spells, three times it spells phonetically
- **Shift + K**: the character with the cursor; pressed twice it says it with a word, three times with its number
- **X**: spells the last thing said; pressed twice it spells phonetically
- **End**: the status bar
- **P**: the position and the selection in the program, where it has them (an audio editor); twice in a row, the detail
- **Shift + P**: follows the current element in this program: after each key, if it changed, Grillo says it
- **Delete**: where I am, that is the window title and the element, together
- **F12**: the time and date

**Moving between elements** (without moving the focus)

- **Shift + right arrow**: the next element
- **Shift + left arrow**: the previous element
- **Shift + up arrow**: the container
- **Shift + down arrow**: the first element inside
- **Shift + O**: reads again the element you have reached; pressed twice it spells, three times it spells phonetically
- **Enter**: activates the element you have reached, like a click
- **Space**: on web pages, switches between browse mode and focus mode (typing in fields)

**Searching**

- **Control + F**: searches for an element by name: type a part of the name and press Enter
- **F3**: the next result
- **Shift + F3**: the previous result

**Rotor** (see [Rotor](#rotor))

- **Alt + right arrow**: turns the rotor to the next mode
- **Alt + left arrow**: turns the rotor to the previous mode
- **Alt + up arrow**: in the chosen mode, goes to the previous one (or raises the value)
- **Alt + down arrow**: in the chosen mode, goes to the next one (or lowers the value)
- **Shift + T**: the rotor on the touchpad, on and off

**Reading the screen as an image, and labels**

- **Shift + B**: the text in the window, read from the pixels (Windows OCR; on the Mac the Apple one)
- **Shift + R**: [screen review](#keys-without-the-grillo-key): text and icons from the pixels, to move through
  and click
- **Shift + G**: [chart exploration](#keys-without-the-grillo-key): in the Performance tab of Task Manager, and on
  the Mac in Activity Monitor, the chart point by point, with the values Grillo measures itself
- **E**: gives a name to the element you have reached, for example an icon with no name
- **Shift + E**: like E, but the model suggests the name by looking at the element

**Voice and echo** (speed, volume and echo stay saved for next time too)

- **S**: speech on or off
- **Control + up arrow**: faster voice
- **Control + down arrow**: slower voice
- **Control + right arrow**: louder volume
- **Control + left arrow**: lower volume
- **2**: character echo, on or off
- **3**: word echo, on or off

**Assistant and model** (see [assistant.md](assistant.md))

- **V, held down**: talk to the assistant while you hold it
- **G**: a question or a written request to the assistant, who looks at the screen
- **H**: says the assistant's last answer again
- **Esc**: stops the assistant's work
- **D**: describes the screen, with the model
- **Shift + D**: describes the image or element you have reached, with the model
- **R**: summarizes the page or document, with the model

**Grillo**

- **1**: the commands window (with the reader alone, without an interface, it says them aloud)
- **N**: the Grillo menu: settings, commands, dictionary, history, overlay, pause voice, reporting
  or recording a problem, diagnostics, guided setup, update, going back to the previous version, exit
- **Shift + N**: reports a problem: saves on the Desktop a file to send, and puts it in the clipboard; pressed twice in a
  row, it records until you press it again (see [How do I report a problem?](faq.md#how-do-i-report-a-problem)).
- **U**: checks for a new version of Grillo and installs it (see [updates.md](updates.md))
- **Q**: closes Grillo; press it twice within three seconds, so you do not close it by mistake (with the
  reader alone, once is enough)

### Keys without the Grillo key

These keys cannot be changed. The commands window shows them at the bottom, in the same groups.

**Web pages, without the Grillo key** (in Edge and Chrome, on the Mac in Safari, Chrome, Edge and Firefox, in browse
mode; with Shift the letters go backwards)

- **H**: the next heading
- **1 … 6**: the heading of that level
- **K**: the next link
- **F**: the next field
- **E**: the next text field
- **B**: the next button
- **X**: the next check box
- **C**: the next combo box
- **R**: the next radio button
- **T**: the next table
- **D**: the next landmark
- **G**: the next image
- **L**: the next list
- **Up and down arrow**: one element at a time
- **Left and right arrow**: the character before and after, in the text of the element
- **Control plus left and right arrow**: the word before and after (on the Mac **Option plus left and right arrow**)
- **Enter, Space**: activates the element
- **Control plus Alt plus arrow keys**: in tables, one cell at a time
- **Esc**: from focus mode goes back to browse mode

On the Mac the Alt key is Option: in tables you press Control + Option + arrow keys. The word is Option + arrows
because Control + arrows changes desktop on the Mac. Shift with the arrows stays with the browser, to select text. In
the pages of an app (Mail, Teams, Slack), in focus mode, Esc goes to the app: Grillo + Space goes back to browse mode.

**Screen review, without the Grillo key** (after Grillo + Shift + R, until you leave)

- **Down arrow, up arrow**: the element after and the one before (also Tab and Shift + Tab)
- **Home, End**: the first and the last element
- **Page down, Page up**: the line after and the one before
- **A letter**: the next text that starts with that letter
- **Space**: moves only the mouse over the element, for the tooltips that appear
- **Enter**: clicks the element
- **Shift plus Enter**: double click
- **Applications key**: right click (on the Mac Control + Enter, or Fn + Shift + F10 on an Apple keyboard)
- **Esc**: leaves the review

**Chart exploration, without the Grillo key** (after Grillo + Shift + G, until you leave)

- **Left arrow, right arrow**: the point before and the one after
- **Page up, Page down**: 10 points back or forward
- **Home, End**: the oldest point and now
- **Up arrow, down arrow**: the series before and the one after, in a chart with more than one
- **Tab, Shift plus Tab**: the next chart and the previous one
- **S**: minimum, maximum, mean and trend
- **M, Shift plus M**: the highest point and the lowest one
- **C**: copies the data of the chart, to paste into a spreadsheet
- **Minus, plus**: the last 10 minutes and the last 60 seconds
- **R**: reads the chart again, with the newest values
- **Esc**: leaves the exploration

**Rotor on the touchpad, gestures** (after Grillo + Shift + T; details in [The rotor on the
touchpad](#the-rotor-on-the-touchpad))

- **Rotate two fingers**: turns the rotor, one mode every 30 degrees or so: clockwise goes forward
- **One finger up or down**: like Grillo + Alt + up or down arrow
- **One finger right or left**: the element after or before
- **Double tap**: activates the element
- **Two-finger tap**: silences the voice
- **Esc**: leaves touchpad mode

**Always, without the Grillo key**

- **Control**: silences the voice (any other key also stops the sentence)
- **Grillo key twice**: does its normal job, for example Caps Lock
- **Control plus Alt plus G**: starts Grillo when it is off, from anywhere (available after installing)
- **Y, or N or Escape**: in an assistant confirmation: confirms, or cancels
- **Arrow keys in text fields**: the character to the right and left, the line up and down, the word with Control
- **Shift with the arrows, Home, End, Page Up or Page Down in text fields**: the piece just selected or unselected, as in NVDA
- **Control plus A in text fields**: what is now selected
- **Caps Lock, Num Lock, Scroll Lock**: whether they are now on or off

- Selecting text in fields and documents: with Shift and a key only the piece that changes is said («selected a»,
  «unselected a»), a piece longer than 200 characters by its length. Text selected with the mouse is said once the
  button is let go; a click that takes the selection away says nothing. On a braille bar the selection is on dots 7
  and 8.
- The voice (`grillo/speech.py`) is synthesized in memory and played with low latency. You choose the engine
  with `reader.engine` in the settings, or with `READER_ENGINE` in the `.env` (the `LETTORE_*` names of 0.1.x
  still work):
  - `piper` (the default on the Mac): a neural voice on the PC, the one in `PIPER_VOICE` or another one set with
    `READER_PIPER_VOICE`. First sound after 40-160 ms on the reader's sentences, up to 450 ms on a long sentence
    with no commas. It loads in 5-7 s at start. If the model is not in `modelli/piper`, the reader uses
    Windows OneCore.
  - `onecore` (the default on Windows): the modern Windows voices, the quickest (about 50 ms). `READER_VOICE` (a
    part of the name, for example `Aria` or `Elsa`) chooses which one.
  - `sapi5`: Microsoft's SAPI5 voices (the «Desktop» ones); `sapi5_other` (formerly `sapi5_altre`, which
    still works): custom SAPI5 voices, installed by other programs (Eloquence, Vocalizer...). You choose the
    voice in the settings. An engine with no voices falls back to OneCore. The old `windows` means `onecore`.
  `READER_RATE` (from -10 to 10) and `READER_VOLUME` apply to every engine. On Windows the voice is chosen at the
  first install, among those found in Windows, or on the first page of the guided setup. Whoever already had Grillo
  with Piper keeps Piper ([installer.md](installer.md#voices-and-models-on-request)).
  - A long text is synthesized in pieces (with Piper at most 12 words, with the other voices 40, cut at the
    punctuation when there is some), so a key is never kept waiting by a long sentence. Continuous reading keeps at
    most 12 seconds of sound ready.
  - If the audio output vanishes (headphones turned off), after about two seconds the voice goes on from the output
    that is there now: the chosen one, if it is there, otherwise the default one. It does not go back by itself to
    an output that returns later while another one is playing.
- **A program that does not answer**: after about three seconds without an answer Grillo says «... is not
  responding», once. When Windows itself says that the program is hung (after about five seconds), Grillo no longer
  waits for it at every key, and says where you are as soon as it is back. Otherwise, and on the Mac, every key may
  wait up to three seconds, and you hear where you are at the next key.
- In fields and documents the arrow keys read what is at the cursor: the character with right and left, the
  word with Ctrl, the line with up and down.
- It says by itself what applications announce: Windows notifications, the notices that apps send to screen
  readers (the result in Calculator) and the areas of a window or page that update. From apps only when they
  are in the foreground, and after the sentence being said.
- **Long operations**: in a copy or an installation Grillo says by itself how far the progress bar is, every
  10% and at most every five seconds, then how it ended and where the focus is now («Completed. Finish, button»).
  - A bar without a percentage: «Operation in progress», repeated every 30 seconds. One that stops for 30 seconds:
    «Stalled at 40 percent», once.
  - At the end you hear the outcome the window shows, if there is a new one, otherwise «Completed». If a new text was already
    there before the end, an error or the name of a file, you hear «Operation ended» and the text. A bar that goes
    away before the end is not called completed: «Progress bar gone at 69 percent», or «The window of the operation
    closed». Windows's copies and many installers close their window just before 100%, and end this way.
  - If you move to another window the percentages stop, and the end is said with the name of the window.
  - If nothing has the focus after the end: «No active element, press Tab». A button that changes name or is disabled
    without a key (Next that becomes Finish) is said too.
  - The percentages never interrupt: they wait for the voice to be free, and only the newest is said. They are on the
    braille display as well.
  - Setting «Progress of operations» (`reader.progress`, General category): `voice`, the default, `end` for the end
    only, `off`.
  - Limits: not on the Windows prompts; not the bars inside web pages and apps made with Chrome, Edge or
    Firefox; not those a program draws by itself without telling Windows. Operations shorter than three seconds
    are not announced. A player that shows the position of a song with a progress bar is taken for an operation.
    TeraCopy has its own announcements.
- `tools/bench_reader_app.py` runs the same test on real applications: Notepad, File Explorer, Calculator, a
  page in Edge and a Windows notification.
- The reader is woken by the classic Windows events, which arrive a few milliseconds after the key, and
  describes the element with UI Automation (`grillo/events.py`).
- `tools/bench_reader.py` opens a test window, sends it real keys and measures what is said and how long it
  takes. For about twenty seconds it holds the keyboard and the foreground: do not run it while you work (it
  stops by itself if the window loses the foreground). At the end it splits the delay into phases (Windows
  event, reader queue, UI Automation, voice queue, synthesis, handing to the sound card, output) with median,
  p95, p99 and maximum for each: so you can see where the time goes. With about twenty steps p99 and maximum
  almost coincide: the queues need more rounds.
- **Web pages** (Edge and Chrome, [grillo/web.py](../grillo/web.py)): in browse mode the single-letter keys work
  as in NVDA, that is H headings, K links, F fields, B buttons, D landmarks, with Shift backwards (the full list
  is in [Keys without the Grillo key](#keys-without-the-grillo-key)). Up and down move one element at a time.
  - Right and left read the text of the element a character at a time, Control + right and left a word at a time
    (Option on the Mac): at the end of the text you go on to the next element that has text, an image without a name
    is skipped. Up, down and the letters start again from the beginning of the element they reach. Shift with the
    arrows stays with the browser, to select.
  - Grillo + K, Grillo + Shift + K and Grillo + L read the word, the character and the whole text there, with the
    same repetitions as in a field (twice it spells).
  - The page is read in two steps. First the beginning, so the keys work at once: on the test page with 2002
    elements, after 137 ms in Edge and 246 ms in Chrome, against 592 and 934 with a single read.
  - Then all the rest, in the background.
  - A key that searches beyond the part already read says «Reading the rest of the page» and answers as soon
    as it is there.
  - Measures without keys: `tools\measure_page.py`.
  - Live regions, the parts of a page that change by themselves, are read when they change, as on the Mac (below):
    only what is new, and the urgent ones interrupt the voice. Of a text too long to be said whole
    (about 600 characters) you hear the opening, how many items were skipped («3 items skipped») and the last one;
    a long paragraph that does not fit is said in part, then «Text cut short». The first time a log (`role="log"`)
    changes you hear only its last entry: nothing says what was already there.
  - With «Change voice according to the language of the page» in the settings (off by default), a text the page marks
    in another language (the `lang` attribute) is read by a voice of that language, with the arrows, the quick keys
    and «read from here»; its role stays in Grillo's language. Dates and times in that text
    are left as written. With Piper it takes a Piper voice of that language (Grillo offers to download the
    Italian or English one), otherwise a system voice of that language. Without one the voice does not change. Not yet with Tab, in table cells, in fields and documents.
- **Web pages on the Mac** (Safari, Chrome and Firefox; Edge has not been tried,
  [grillo/mac/web.py](../grillo/mac/web.py)): the same keys and the same two steps. In tables you press
  Ctrl + Option + arrows instead of Ctrl + Alt.
  - The first keys work after about 0.1 seconds on a GitHub page, half a second on a Wikipedia page of 27,000
    elements.
  - Live regions, the parts of a page that change by themselves, are read when they change. You hear only what is new,
    at the top, in the middle or at the end, in the order of the page; if it is too long, also how many items were
    skipped. The urgent ones interrupt the voice.
    - A message is new if its element is new: two «ok» in a row are both said. If the page draws everything again, the
      texts are compared.
    - A text that changes is said, unless the page asks for the additions only (`aria-relevant="additions"`). A very
      short part is said whole: «2 a 3», not «3»; in a longer one a number is said with the text before it. Of a long
      text that grows, such as the answer of an AI, only what was added, also if it ends with a cursor («text|»).
    - If the texts roll through the same rows (two lines of subtitles, the last calls), only the one that comes in.
    - What is removed is never said, not even with `aria-relevant="removals"` or `"all"`.
    - A part with `aria-atomic="true"` is always said whole.
    - Limits. A message drawn again with the same text is said again: nothing tells it from a new one. If a message
      goes and one with the same text comes in the same change, the new one can be silent. On Windows a
      chat drawn again without one of its messages is read again, as a form that finds the same errors. With the
      additions only, a text put in place of another in a paragraph of its own is silent, even if it is a new message:
      it is what the page asks for. In a part of more than 600 characters a notice put in place of an identical one is
      silent. The first time a part changes you hear all of it, even if something was only removed.
  - F and E reach a password field without putting the focus in it: Enter does that. There macOS keeps the keys for
    itself, and Grillo's commands do not work until you leave the field with Tab. You hear it in every app.
  - The pages that apps show (Mail, Teams, Slack, Discord, WhatsApp, Notion) are read as in a browser; there, in focus
    mode, Esc goes to the app. Details in [macos.md](macos.md#web-pages-in-apps).
  - Not all the commands of this guide work on the Mac: with `--reader` alone the questions to the
    model are missing. The whole list is in [macos.md](macos.md#not-yet-in-the-mac-reader).
- **Classic Windows menus** ([grillo/menu.py](../grillo/menu.py)): the items of drop-down and right-click menus
  are read from the classic Windows event, because with the menu open UI Automation keeps pointing at the menu
  bar item. You hear the name, then «checked», «submenu», the shortcut, «unavailable» and the position: «New,
  Ctrl+N, 1 of 12».
  - The same goes for the list of a classic combo box: with the arrow keys you hear each item with its
    position («Arial Black, 2 of 146»), with the list open or closed.
- **Classic lists with columns** ([grillo/focus.py](../grillo/focus.py)): in Disk Management, Services,
  Programs and Features and the other classic Windows lists in details view, the arrow keys read the whole
  row, one column after the other: «(C:), Simple, Basic, NTFS, Healthy (…), 237.81 GB, 65.93 GB, 28 %». The
  column names are not repeated on every row: Grillo+B says them. Empty columns are skipped. File Explorer
  is unchanged: you hear only the file name.
  - An element that moves on the screen while a menu appears is not repeated, and Grillo does not announce the
    menu bar alone, nor the window that hosts a modern menu: the item comes right after.
- **Pages hosted inside an app** (WhatsApp, [grillo/focus.py](../grillo/focus.py)): in an app that shows a web
  page inside a modern window, to the question «who has the focus?» Windows answers with the panel that hosts
  the page, with no name. There Grillo uses the element brought by the UI Automation focus event (the button,
  the chat, the field).
- **When Windows's answer is not enough** ([grillo/focus.py](../grillo/focus.py)): the same rule, «the element
  of the focus event counts, if it still has the focus», covers other cases found by testing one family of
  programs at a time.
  - Open menus and lists of **Qt 5** (VLC), **Chrome** menus, column header menus: Windows answers with the
    menu bar, the box or the page, and the item is only in the event.
  - **LibreOffice**: Windows answers with the whole window. This way the right-click menus and the dialogs are
    read; the text of the document and the cells are not (see the limits below).
  - **Passing** elements: while a window opens or closes, the focus touches for a moment the window itself, a
    panel or the element of the window below. They are said only if the focus stays there for a quarter of a
    second; the whole desktop, which Windows gives when it does not know what to answer, never.
  - An element that moves on the screen (a panel that slides closed) is not repeated.
- **What was chosen without taking the focus** comes only as the classic «selection» event:
  - the suggestions under a search box (Windows Settings): with the arrow keys you hear the chosen item, not
    the line of the field;
  - the tab of a window with tabs: after Ctrl+Tab you hear «Folders tab» before the control.
- **How some elements are said**: the switches of modern windows are «switch, on» or «off»; tree items
  with a check box «checked» or «not checked»; a menu item that opens another one is «submenu»; a modern combo
  box says the chosen item.
- **Java programs (Swing)** ([grillo/java.py](../grillo/java.py)): of a Swing window Windows sees only the
  frame. Grillo asks Java for the rest through its «bridge» (Java Access Bridge), the library
  `windowsaccessbridge-64.dll` in the `bin` folder of every Java: it loads it from there the first time it
  reaches a Java window.
  - Text fields (with the arrow keys: character, word, line), check boxes, radio buttons, combo boxes with
    their value, lists and tabs with their position, menus and submenus are read.
  - The bridge must be on for the user: Control Panel, Ease of Access, «Enable Java Access Bridge», or
    `jabswitch -enable` from Java's `bin` folder. If it is off, of a Java program you hear only the title:
    screen review remains.
  - Limits: the items of an open drop-down are not heard until you choose one; in trees you hear the chosen
    node but not always its children; the Backspace echo does not say the deleted character.
- **Text areas in web pages**: up and down arrow read the line with the cursor
  ([grillo/lines.py](../grillo/lines.py)), even if the browser returns the whole field as the «line».
- **Piper voices**: the catalog has Paola (the Italian default), Serena and Ugo in Italian, and Linda (the English
  default). On Windows the package has none: you choose them in the settings, «Piper voice», where the missing ones
  appear as «(to download)». Apply says how many megabytes and asks; with Yes Grillo downloads the voice in the
  background and tells you when it is ready, with No the setting stays as it was. The list also has the voices in
  `modelli\piper`: a voice put there by hand (files `.onnx` and `.onnx.json`) appears with the file name. See
  [updates.md](updates.md), «New voices».
- **Windows voices** ([grillo/voices.py](../grillo/voices.py)): three engines, each with its own list of
  installed voices in the settings (the voices of Grillo's language first): «Windows OneCore» (the modern
  voices), «Windows SAPI5» (Microsoft's SAPI5 voices) and «Custom SAPI5» (the 64-bit SAPI5 voices of other
  programs, recognized by their vendor). 32-bit SAPI5 voices do not appear: Grillo is 64-bit and cannot load
  them. The voice chosen with versions up to 0.1.9 (only one, «Windows voice») moves by itself to the right
  engine. The settings show only the fields of the chosen engine.
- **Backspace** says the deleted character even when you did not just type it.
  - The reader keeps a copy of the line, taken when it reaches the field and after every arrow key, and
    updates it with every letter typed.
  - After the key it reads the line again.
  - If exactly one character before the cursor has gone, it says it; otherwise it stays quiet.
- **English words for an Italian voice** ([grillo/dictionary.py](../grillo/dictionary.py)): an Italian voice
  reads «download» or «browser» with Italian rules, and they cannot be understood.
  - Grillo has a built-in list of English words common in programs, already respelled so that an Italian voice
    says them well («download» becomes «daunlod»). It is in `grillo/risorse/pronuncia_inglese.json` and arrives
    with the updates. The words were also chosen among the English loanwords listed by the Italian Wiktionary.
  - It is used only when Grillo speaks Italian: an English voice already says these words well.
  - The user's pronunciation dictionary always wins: to remove a respelling, add the word there with «said»
    equal to «written».
  - Words that also exist in Italian (come, sale, fine) are not in the list.
  - It applies to navigation: control names, menus, titles, notices, web pages. The text of a field or a
    document is read as it is written: the arrow keys, the word echo while you type, the line, the selection
    and «read from here» use only the user's dictionary.
  - You turn it off in the settings, «Pronounce common English words correctly» (`reader.english_words`). It applies to
    the assistant's voice too.
- **File names** ([grillo/file_names.py](../grillo/file_names.py)): Piper, unlike the Windows voices, does not
  normalize the text, and «IMG_20240312_154502.jpg» reaches it as a single word.
  - Only what looks like a file name is rewritten: a word with a known extension or with an underscore, plus
    dates written 2024-03-12.
  - The name is split on hyphens, dots, CamelCase and between letters and digits; dates become «March 12,
    2024», «v2» becomes «version 2», long numbers or numbers with leading zeros are said digit by digit,
    acronyms (IMG, CV) and words with no vowels letter by letter.
  - The extension is said after «dot» («dot P D F»), even a double one (.tar.gz, .xml.p7m). The extensions are
    in the module and not in the dictionary because many are also words (app, log, c).
  - The words for dates, «dot» and «version» follow Grillo's language
    ([grillo/languages](../grillo/languages/__init__.py)).
  - It applies to every voice, before the dictionary, but like the English words not to the text of a field or
    a document.
- **Version numbers** ([grillo/versions.py](../grillo/versions.py)): «0.2.19» is said «zero point 2 point 19», because
  some Windows voices take «0.2» for a date. On the screen and in braille it stays as written.
  - Three or more numbers joined by dots are a version; a network address (192.168.1.1) has the same form and is said
    the same way. Two numbers are one only after «version» or a «v»: elsewhere 0.2 is a decimal number.
  - Dates, times after «at» and numbers with thousands (1.234.567) are not touched.
  - It applies to every voice and also to the text of a document. A text read by a voice of another language gets the
    words of that language, if it is Italian or English.
- **Learned labels** ([grillo/labels.py](../grillo/labels.py)): for controls that have no name, like icons.
  - Grillo+E gives the element a name: type it and press Enter.
  - Grillo+Shift+E asks the vision model for the name, on the cut-out of the element: Enter saves it.
  - From then on the reader uses that name. The labels are in `labels.json` next to the settings
    (`etichette.json` in 0.1.x: it is copied at the first start).
  - An element is recognized by program, type and AutomationId; if the AutomationId is missing, by class and
    position in the window.
- **Grillo+Shift+D** describes the image or element you have reached, sending its cut-out to the vision model.
- **Screen review, Grillo+Shift+R** ([grillo/review.py](../grillo/review.py)): for the windows that UI Automation
  cannot see inside, like an app in a remote session (for example a management program), a Java program
  without its bridge on, or one drawn by hand. There the reader finds only pixels: Grillo+B reads their text in
  a row, but you cannot stop on one piece and click it.
  - The text (Windows OCR, on the Mac the Apple one) and the elements without text (icons, boxes, empty fields) become a list in reading
    order. All on the PC and without a model: 0.2-1 s per screen.
  - The role is said only when a fixed rule recognizes it ([grillo/roles.py](../grillo/roles.py)): button,
    field, check box or option with its state (selected), drop-down. An icon is named from the text next to it
    («icon, before Print»).
  - Keys, while in review: down and up arrow (or Tab and Shift+Tab) the element after and before; Home and End
    the first and the last; Page down and Page up the line after and before; a letter the next text that starts
    with it; Space moves only the mouse over it (for tooltips); Enter clicks, Shift+Enter double-clicks, the
    Applications key (on the Mac Control+Enter, or Fn+Shift+F10) right-clicks; Esc leaves.
  - After a click you leave the review, because the screen changes or you type into the app: to review it
    again, press Grillo+Shift+R again. You also leave if the foreground window changes.
  - Only the inside of the window is read, not the title bar. Live test: `tools\check_review.py` (16 steps,
    holds keyboard and mouse for about twenty seconds).
- **Chart exploration, Grillo+Shift+G** ([grillo/chart_mode.py](../grillo/chart_mode.py)): for the charts of
  Task Manager's Performance tab (CPU, memory, disks, network, GPU). Task Manager draws them but does not tell a
  screen reader their values. Tested on the Windows 10 Task Manager; the one of Windows 11 is different and has
  not been tried yet.
  - Grillo measures the same quantities itself, once a second, while Task Manager is open
    ([grillo/system_meter.py](../grillo/system_meter.py)); it stops a minute after Task Manager closes. The
    setting «Measure the system charts always» (General) keeps it measuring always, so the history is there
    before you open Task Manager.
  - On entering, Grillo says the chart (title, period, now, highest and lowest, trend) and the last value; from
    the chart list on the left it starts from the one you are on. The keys are in the list
    [above](#keys-without-the-grillo-key).
  - Right after opening Task Manager there may be no values yet: Grillo says «No data yet, try again in a
    second». A chart of the page that Grillo does not measure is still
    reached with Tab, and says «Grillo does not measure this chart». You leave with Esc, or if the
    foreground window changes.
  - On the Mac it is for Activity Monitor ([grillo/mac/meter.py](../grillo/mac/meter.py)), with the same keys: the chart
    is the one of the open tab. CPU: total, user and system. Memory: the pressure (the part of the memory that macOS
    does not count as free) and the memory used. Disk and Network: the data per second and, with Tab, the operations or
    the packets per second. The energy impact cannot be measured, and Grillo says so. The window GPU History
    (Command+4) has each graphics card. Tested with macOS 15.
- **Commands window, Grillo+1** (or «Keyboard commands» in the Grillo menu): a tree with the commands divided by
  topic (reading, moving between elements, searching, rotor, screen from pixels, voice, assistant, Grillo) and,
  at the bottom, the [keys without the Grillo key](#keys-without-the-grillo-key): web pages, screen review,
  touchpad gestures and the ones that always work. Each item says what it does, the key and a short
  explanation; the same explanation is written under the tree.
- **Keys you can change**: in the commands window choose a command, «Change key…», and press the new key.
  The keys without the Grillo key cannot be changed.
  - If the key is already used by another command, the window says so and asks before removing it.
  - The choices are in `keys.json` (`tasti.json` in 0.1.x: it is copied at the first start, and the Italian
    command ids still work), and the reader uses them at once.
- Known limits: it reads apps started as administrator only with the all-users install, on an administrator account
  ([below](#apps-started-as-administrator)); never the lock screen or the sign-in screen. It reads the Windows permission prompt
  (User Account Control) only with the all-users install ([below](#windows-prompts-user-account-control)).
  - **LibreOffice**: the text of Writer and Calc is read with IAccessible2 (see [LibreOffice](#libreoffice)),
    and needs LibreOffice installed normally. Without its library Grillo does what it does for any other app. Menus and
    dialogs are read; the menu bar only if LibreOffice has already turned on its accessibility. The echo of what you
    type works.
  - **GTK programs** (Geany, GIMP, Inkscape): on Windows they expose nothing to any screen reader. Screen review
    remains (Grillo+Shift+R).
- **Apps the reader cannot read**: press Grillo+Shift+N there, and send the file it makes ([How do I report a
  problem?](faq.md#how-do-i-report-a-problem)). For a longer look, run `tools\diagnosi.bat`, in Grillo's folder, with
  Grillo open (it comes with the installer from 0.2.12, not with an update; before, only with the source code). For
  every window you move through it writes what the reader receives: process, element with focus, element tree, what
  Grillo+B would find, and the Windows and UI Automation events. The screen texts are masked (`--texts` shows them);
  the keyboard is not recorded. The files `tools\diagnosi-*.txt` stay on the PC (they are in `.gitignore`).

## Apps started as administrator

**What changes.** Some apps are started «as administrator» (for example Task Manager, with its graphs, or an
installer). Windows keeps them apart from normal programs, and a screen reader that does not have a special permission
sees nothing inside them. Grillo has that permission when it is installed **for all the users of the PC**:

- **All-users install** (the installer asks for the confirmation of an administrator, once): Grillo reads the windows of
  apps started as administrator and receives your keys there, like in every other app.
- **Per-user install** (the installer does not ask for anything, or you refused the confirmation, or your account is
  not an administrator): as before. Grillo does not read them, and apart from the reminder below says nothing about it (when you refuse
  the confirmation, the installer says it in one sentence).
- **All-users install where the permission did not work** (the launcher is not signed, the certificate was removed,
  an antivirus took the signature away): Grillo starts the reader without the permission, as in the per-user install,
  and says «I can't read apps started as administrator.» once, until it is closed. It tries again at the next start,
  and writes the cause in the log.

**The reminder at the start.** On Windows, at every start, Grillo ends its greeting with «If you have trouble reading
an app, try restarting Grillo as administrator.»; any key stops it, like the rest. It does not say it when it is already
running as administrator, when only the reader starts again, or in the copy on the secure desktop. To do it: close Grillo
(Grillo+Q twice), look for «Grillo» in the Start menu, press the Applications key (or Shift+F10) on it and choose «Run as
administrator»; Windows asks for permission.

**What Grillo never reads, in either install.** The lock screen and the sign-in screen. They are a protected part of
Windows that only a screen reader registered with Windows can reach. That is a later project. The Windows permission
prompt is read only with the all-users install, as the next section says; in a per-user install Grillo says, before
the prompt opens, that a Windows window is about to appear.

**The local signature.** Windows gives that permission only to a program that is **signed** by someone the PC trusts.
Grillo does not buy a certificate (no cost to you): the installer makes one on your PC.
- During the all-users install it creates a certificate called «Grillo (firma locale di questo PC)» (the name is the
  same in every language) and puts it among the **trusted root certificates of the computer**. It is limited to
  signing programs.
- It uses it only to sign `grillo_lettore.exe`, the small launcher of the reader, and **destroys the private key right
  after the signature**: nobody, not even Grillo, can sign anything else with it later. Each full install makes a new
  one, and removes the previous one.
- Why a root and not a simpler way: Windows checks that the signer is trusted; with a certificate of your own that
  means adding it among the roots. Nothing else in Windows or in your apps uses it.
- **It goes away by itself** when you uninstall Grillo.
- To check or remove it by hand: press Windows+R, type `certlm.msc` and Enter; open «Trusted Root Certification
  Authorities», then «Certificates», and look for «Grillo (firma locale di questo PC)». To remove it, select it and press
  Delete. Grillo then keeps working, but does not read apps started as administrator, and says so. Its fingerprint is
  also written in the registry, in `HKLM\Software\Grillo` (value `CertificatoLocale`).

**Updates in the all-users install.** Grillo is in `Program Files`, where a normal program cannot write. So the update
(Grillo plus U, as always) goes through a **system task**, `\Grillo\Aggiorna`, that the installer creates. Windows asks
for no confirmation, which Grillo could not read. Grillo downloads and verifies the update as always, leaves the
files in its own folder in your profile (`%LOCALAPPDATA%\Grillo\arrivo`), and starts the task; the task checks
everything again (the signature, the checksum, the version, no programs inside) before it swaps the folders. The same
task installs the Piper voices of the catalog. See [updates.md](updates.md#the-all-users-install).

**Going back to the previous version.** In the all-users install only **an administrator** can go back, from the menu
of Grillo («Go back to the previous version») or from the Start menu shortcut «Grillo - previous version». The
Windows confirmation window opens: Grillo says so first, but it cannot read it. If you cancel it, Grillo says that an
administrator is needed. **Grillo never goes back by itself**: if an update does not start, it says so, with the
shortcut to use.

**Commands from the channel and by voice.** Other programs and the assistant (also the commands you say to it) send
commands to the reader through its channel. In front of an app that is, or may be, started as administrator, those programs and the assistant cannot press
buttons or move the rotor in your place (the commands that **act**: activate the element, rotor up and down); you do it
from the keyboard. Grillo says «In apps started as administrator, give
this command from the keyboard.». The ones that only read or speak work as always. Otherwise a normal program could
click in a window that Windows protects from it. The text of those windows can reach the assistant, if you ask it (see
[assistant.md](assistant.md)).

**Java and LibreOffice.** In apps started as administrator the reader loads their accessibility libraries (the Java
Access Bridge, the one of LibreOffice) only from protected folders (`Program Files`, `Windows`). A copy in a folder that
a normal program can write to is ignored, and Grillo writes it in the log.

**Silent install by the IT department.** `Grillo-Setup-X.Y.Z.exe /VERYSILENT /ALLUSERS` from an elevated process installs
for all the users and touches no user's profile: no desktop or sign-in shortcut, no per-user install removed, Grillo
not started. Every user finds Grillo in the common Start menu. Without `/ALLUSERS`, a silent install is per-user.
More in [installer.md](installer.md).

**Uninstalling the all-users install.** It removes the files, the system task, the certificate, `%PROGRAMDATA%\Grillo`
and `HKLM\Software\Grillo`. **The personal data of every user stay** (settings, memory, keys, voices downloaded in the
profile): each user removes them from their own account (`python -m grillo.installa_passi --clean-data`).

### Risks that remain (technical)

The launcher runs with the permission `uiAccess` at the level of administrators' windows, so every way for a normal
program to put code or commands in the core was closed (an isolated Python, a closed environment, only `Program Files`
code, no input from the channel on elevated windows, no libraries from writable folders). What remains, known:

- `TEMP` and the user's folders come from whoever starts the launcher: a normal program can choose them. The core
  reads only data from there, and nothing the user wrote can name a program, a library, a module or a model to load.
  The caches of generated code that comtypes and pywin32 keep there (`%APPDATA%\Python\…\comtypes_cache`,
  `%TEMP%\gen_py`) are never read: with uiAccess comtypes generates in memory, and pywin32 uses only the
  installation's `win32com\gen_py`, which the package carries with an empty index.
- The variables in `HKCU\Environment` also reach scripts that run elevated (generic UAC bypasses, unrelated to
  Grillo): nothing here makes them worse.
- A user can keep the system task busy and delay the updates of the other users, at most **15 minutes** (the time
  limit of the task).
- The delay between checking that the foreground window is elevated and generating an input is a small window that is
  accepted.
- Any normal program of the user can start `grillo_lettore.exe` itself, with a start file and a channel key of its own,
  and so get a core with uiAccess that answers it. It cannot make that core act (the commands that act are refused in
  front of elevated windows, and no code or library of its own gets in), but it can **read**: with the reading
  commands, and with the question for the context of the screen (`contesto?`, what the assistant uses), it gets the text
  of the windows of apps started as administrator in that session. This is accepted, by design: the same holds for any
  screen reader with uiAccess, and the assistant needs it. Whoever does not want it keeps the per-user install.
- The all-users install and uninstall **remake** `%PROGRAMDATA%\Grillo`, the folder that also holds the IT policies
  (`policies.json`, `criteri.json`): the old folder is renamed and, if only administrators ever wrote in it, deleted.
  The policies files are copied by content into the new folder first (at the uninstall it stays with them alone), only
  if they are plain files with one name, owned by SYSTEM or the administrators, that nobody else can change or replace;
  otherwise the install log says they were not kept, and they go back by hand.
- **Not verified yet:** Windows 11 24H2 (where the permission is lost if the launcher is started with the short path
  `C:\PROGRA~1\…`; Grillo uses the long one), antivirus programs other than Windows Defender (which reports nothing),
  a real standard account. On a standard account, and on an administrator's that UAC does not split, the core of the
  all-users install starts **without** the launcher, as in a per-user install: the launcher is used only by an account
  whose token UAC splits, not elevated (an administrator, or a member of another group UAC filters, such as Backup
  Operators or Power Users). For a standard account uiAccess would be medium integrity, not
  enough for the apps started with an administrator's credentials, and what COM reads at that level was never checked.

## Windows prompts (User Account Control)

The Windows permission prompt («Do you want to allow this app to make changes to your device?») is shown on a protected
desktop that no normal program reaches. NVDA and JAWS read it because they are registered with Windows as assistive
technologies. With the all-users install, Grillo is registered too, and reads it.

**What you hear.** Within a few seconds of the prompt: the title, the name of the program, the verified publisher (or
that it is unknown) and the button that has the focus. Tab, the arrows, Enter, Esc and Alt+Y or Alt+N are read as
always. The braille display works with its usual keys. The language, the voice, the speed and the volume are the ones
you use every day, and you do nothing to get them.

**Which commands work.** Only the ones that read: the focus, the title, the window, the line, the word, the character,
spelling, the objects (next, previous, parent, first child, current), reading from here, the position, where am I, the
time, and speed, volume and voice for that moment (they are not saved). Any other command says «Not available on
Windows prompts.»

**What is not there.** The assistant, the screen review and the OCR, the commands that act (click, activate, the
rotor), the network, the updates and the windows of Grillo. Windows does not let Grillo press keys or click on that
desktop, so the braille keys that would press a system key, type braille or move the cursor do nothing there. If the
prompt asks for a name and a password (a standard account), Grillo never reads the password field, does not echo what
you type in it and never records it.

**What you need.**
- The all-users install, on a PC where Windows has the key that [the installer](installer.md#the-all-users-install)
  writes. Whoever installed for all the users before this version must **run the installer again**: the update of the
  code alone does not write that key. Until then Grillo stays silent on the prompt, as before. In a per-user install
  nothing changes.
- Nothing to set up. The reader asks the system task to copy a closed list of its settings (language, voice, speed,
  volume, Grillo key, echoes and braille) to a folder that only the system and the administrators can write. The prompt
  never uses your profile folder, and asks for no permission to do this. The volume is never under 40%, whatever the
  settings say. If you use a Piper voice that is not ready within two seconds, or none is usable, it speaks with the
  Windows voice (SAPI). It also uses SAPI when your settings say Windows OneCore, the default on Windows (OneCore has
  not been tried on the prompt yet), and when it has no readable copy of your settings.
- **To turn it off**: Settings, General, «Read Windows prompts (User Account Control)» (only in the all-users install:
  in a per-user install the switch is not there). With it off, Grillo does not tell Windows that it is open, and
  nothing starts on the prompt; if Windows starts the copy anyway (after a crash, say), the copy reads that it is off
  and leaves at once. The same happens when Grillo runs as the assistant only («Start the screen reader» off).

**With NVDA or JAWS open.** Grillo does not tell Windows that it is open: the other reader reads the prompt, and two
voices and a contended braille display are what this avoids. It checks again at each start of Grillo.

**The braille display.** While the prompt is shown, Grillo gives the display to the copy that reads the prompt, and
takes it back when the prompt closes. If the display does not come back, Grillo tries again as when the display is
unplugged and plugged back in.

**If something does not work, Windows stays usable.** The copy that reads the prompt is only a voice: if it does not
start, or stops, the prompt works as without it and no key is lost. It lives at most 15 minutes. Its log is
`%PROGRAMDATA%\Grillo\stato\protetto\reader.log`, readable only by the administrators, and holds start, times and
errors, never the text read or the keys pressed.

**Limits.**
- An elevated uninstall by a different administrator than the one who uses Grillo leaves, in the profile of the
  normal user, the value `grillo` under `HKCU\Software\Microsoft\Windows NT\CurrentVersion\AccessibilityTemp`. It
  does nothing: the key that Windows looks for is gone with the uninstall.
- Going back to the previous version (the «Grillo - previous version» shortcut, or the automatic rollback after a failed
  update) puts back only Grillo's code: the launcher (`grillo_protetto.exe`) and the registration stay. An older
  Grillo never tells Windows that it is open, and if Windows starts the copy anyway, the older code does not know the
  secure desktop and leaves at once. Running the installer of an older version over this one removes the launcher but
  not the registration, which points to a missing file until a full install of a version that has it. In both cases
  nothing starts on the prompt, and nothing breaks.
- It was proved on an administrator account. A standard account that types an administrator's password uses the same
  way, but was not tried live.
- The lock screen and the sign-in screen are the next project.

**For maintainers.** The launcher, its exit codes and the option `--secure-desktop` are in
[compat-contracts.md](compat-contracts.md) (15.2 and 15.3). Design:
[reports/2026-12-14-desktop-protetto-design.md](../reports/2026-12-14-desktop-protetto-design.md).

## Rotor

Like VoiceOver's: you turn between some «modes» and then, with up and down, you do that mode. You use it with
the Grillo key held down, like the other commands, and with the **left Alt**: on many keyboards, the right Alt
is AltGr.

- **Grillo + Alt + right and left arrow**: turns the rotor to the next and previous mode. It says the name of
  the mode and, for settings, the value («Rate, 3»). After the last one it goes back to the first.
- **Grillo + Alt + up and down arrow**: does what the mode says, backwards with up and forwards with down. For
  settings, up raises and down lowers.

The modes available depend on where you are:

- **On a web page in browse mode**: headings, links, fields, buttons, landmarks, characters, words. Up and down go
  to the previous and the next one, like H, K, F, B and D with and without Shift; with characters and words they move
  in the text of the element, like the left and right arrow and the word key.
- **In a text field** (or on a page in focus mode): characters, words, lines. Up and down are the left and right
  arrow (characters), Ctrl plus arrow (words), up and down arrow (lines), and you hear what that key would read.
- **Always**: speed, volume, character echo, word echo. You hear the value at every step. Character and word
  echo are turned on and off with up and down.

The rotor remembers the chosen mode for each kind of place. If the chosen mode also applies where you go
(speed, volume, echo), it stays; otherwise it goes back to the last one chosen there, and in a place where you
have never been it starts from the first mode.

- What you change from the rotor is **saved**, as with the settings: speed and volume stay for next time. The
  same goes for Grillo + Ctrl + arrow keys (speed and volume) and for Grillo + 2 and 3 (echo). If a setting is
  locked by IT policies, Grillo says so and the value does not change.
- The arrow keys the rotor sends to the application arrive **without Alt**: Grillo removes Alt before sending
  them, otherwise in the browser Alt + left arrow would mean «back». With every command given with Alt held,
  Grillo at once sends (while Alt is still down) a key that does nothing, so that when you let go of Alt
  Windows **does not open the menu** of the application.
- **On screen**: for sighted people, a disc with the modes appears in the middle of the screen that holds the
  foreground window, with the chosen mode highlighted and its value. It disappears by itself after a second and
  a half, does not take the foreground, cannot be clicked and does not appear in screenshots
  ([grillo/ui/disc.py](../grillo/ui/disc.py)). To see it without Grillo: `tools\demo_disc.py`.

How to test it by hand (with Grillo open):

- Notepad: Grillo + Alt + right arrow, then let go of Alt. The menu bar does not activate (the next key types in
  the document, it does not open a menu).
- Notepad with some text, rotor on «Characters»: Grillo + Alt + down arrow. The cursor moves forward one
  character, you hear the character, and no menu opens.
- Edge on a page with headings, rotor on «Headings»: Grillo + Alt + down arrow, then let go of Alt. You go to
  the next heading, and letting go of Alt does not go back to the previous page.

### The rotor on the touchpad

**Grillo + Shift + T** turns touchpad mode on, and off. It says «Rotor on the touchpad, the mouse is frozen too.
Escape to leave»; when it leaves, «Normal touchpad». **Esc** also leaves. With Esc and with Grillo + Shift + T the
mouse is released at once, even if the reader is busy with an application that does not answer.

While it is on, the touchpad no longer moves the pointer and does not click: it is only for the gestures. The
mouse stays still too. For sighted people, a small «Rotor» label stays in a corner of the screen.

Gestures:

- **Two fingers turning**: turns the rotor, one step every 30 degrees or so (like Grillo + Alt + right or left
  arrow: clockwise goes forward).
- **One finger sliding up or down**: like Grillo + Alt + up or down arrow.
- **One finger sliding right or left**: the next or previous element. Inside a page in browse mode it is the
  down or up arrow; elsewhere, like Grillo + Shift + right or left arrow (without moving the focus).
- **Double tap** with one finger: activates the element (Enter on the page, elsewhere like Grillo + Enter).
- **Two-finger tap**: silences the voice, like Ctrl.

Limits:

- It needs **Windows 11** and a **precision touchpad**. Otherwise Grillo says «Touchpad mode needs Windows 11» or
  «No precision touchpad: use the rotor from the keyboard», and the rotor stays the keyboard one.
- **On the Mac** it needs a trackpad (the built-in one or a Magic Trackpad), and nothing else: Grillo reads the fingers
  by itself, without changing the trackpad settings. Without one it says «No trackpad: use the rotor from the
  keyboard». The gestures with three and four fingers stay with macOS. If Grillo falls while it is on, macOS frees the
  pointer by itself. On the Mac it has been tried with real fingers. The limits below about the Windows gestures
  and administrator windows are Windows only.
- While it is on, Grillo turns off the Windows touchpad gestures (tap, tap and drag, two-finger tap, scrolling,
  zoom), so they do not get in the way of its own, and puts them back as they were when it leaves. If Grillo
  crashes while it is on, it puts them back at the next start.
- The Windows **three and four finger** gestures (switching desktops, open windows) stay on and still work.
  Grillo ignores them.
- With the per-user install and a window started **as administrator** in the foreground, the mouse block and Esc do not work there,
  unless Grillo is administrator too; taps stay off, because the Windows gestures are off for every window.
- The restore file of the Windows gestures (`%APPDATA%\Grillo\touchpad_ripristino.json`), if it is left over from
  a fall, puts the gestures back as they were then: if you changed them in the Windows settings in the meantime,
  they go back to how they were before.
- In the test benches that make Grillo react also to keys sent by a program (`also_injected`), moving in the
  text from the rotor (characters, words, lines) does not work.
- **It has not yet been tested on a real touchpad**: the logic is tested automatically, the rest is not. To test
  it: `tools\check_rotor.py` (Windows 11, Grillo closed) turns the mode on, asks you to tap, turn and slide, and
  at the end writes on the screen how many finger frames arrived, the gestures recognized and the clicks that
  reached a button (they must be zero). It lasts at most 60 seconds, Esc to finish.

## Command Prompt and terminal

In the Command Prompt and in PowerShell, both in the classic Windows console and in Windows Terminal, Grillo
reads by itself what the commands write: one line after another, after what it is saying, including the new
prompt at the end. What you type is heard with the character and word echo, as in a text field, and is not
repeated as output; with the arrow keys you read characters, words and lines.

- **Long output.** If a command writes more than 50 lines at once, Grillo says «N more lines above» and then
  only the last 20. In the classic console only the screen can be seen: when the output goes past it, Grillo
  says «more lines above», without the number, and then the lines of the screen.
- **Stopping the reading.** Any key stops it, as always (Control alone too); the lines not yet said are dropped.
  If the command keeps writing, the new lines are read again.
- **Up and down arrow** recall the earlier commands: you hear the command once. **Tab** completes a name: in
  Windows Terminal you hear the completion.
- **Passwords.** A key is said only when its letter has appeared on the screen, and Backspace only when a character goes
  away. So what you type at a question that does not show it (the password of `ssh`, of a Python program) is not said,
  not even as a whole word, not shown in braille, and forgotten after half a second. Where PowerShell shows asterisks
  (`Read-Host -AsSecureString`) you hear «star» at each letter, as in the other password fields. When Grillo cannot
  tell, it is silent: if the letter takes more than half a second (a very slow connection), if the console does not
  answer, if a program writes at the same moment, and for the keys that are commands in programs such as vim, and
  for a letter typed before what Tab completes has appeared. One case is left: if within that half second a program
  writes by itself, where the cursor is, the same character you typed, that character may be said. Tried in the classic console of Windows 10; in Windows Terminal and in the console of Windows 11 it is made the same way, and
  not tried yet. The terminal of Visual Studio Code is told
  below; the other terminals are not followed: there what you type at a hidden question may be said.
- **PuTTY** (Windows) gives no text: Grillo cannot read what the server writes, and cannot know whether the window shows
  what you type or hides it. So nothing of what you type is said, not even in ordinary commands: no letters, words or
  Backspace. To hear the commands use `ssh` in the Command Prompt or in PowerShell. Tried with PuTTY 0.85 on Windows 10.
- **The terminal inside Visual Studio Code**, on Windows and on the Mac. Here too a key is said only when its letter has
  appeared, so a password that is not shown is not said, not as a whole word nor in braille; asterisks are «star». VS
  Code tells its screen at most once a second: typing slowly you hear the letter at once, typing fast the letters may
  come together, up to a second later. A letter typed within a second after an answer of the program may not be said.
  For this Grillo waits up to 1.6 seconds for a letter here, instead of half a second: a letter that comes later is not
  said, and until then what you typed is kept in memory, never in the logs. So if a program hides what you type and
  within that time writes by itself the same character, where the cursor is, that character may be said.
  Grillo+A reads the line of the cursor, and the field where the keys go is never read, nor given to the assistant.
  Grillo needs VS Code's support for screen readers. On the Mac it turns on by itself. On Windows VS Code does not
  recognize Grillo: in the terminal press F1, then Shift+Alt+F1, then Escape. It is needed once, the setting stays.
  Until then what you type in the terminal is not said, because Grillo cannot know whether it is shown: it tells you,
  once each time it is started, with the keys to press. In the other programs the keys are not these, and are not told.
  Tried with VS Code 1.100 on Windows 10 and 1.92 on macOS. Other programs with the same terminal (xterm.js) should work
  if they show its rows, also in a page of the browser: where the rows are not shown, what you type is not said. Those
  have not been tried.
- **On the Mac** it is the same in Terminal. The prompt of the shell is said when it changes, not after each command. A
  question that waits on its line («Password:», «yes/no?») is said as soon as the command is still; a percentage that
  goes up on its line is not repeated. Of an output over 20,000 characters you hear «more lines above» and the last 20
  lines. The programs that take the whole window (less, nano, vim, top) are not
  read by themselves: there the arrows read the line of the cursor. Other terminal apps, such as iTerm2, are not
  followed.
- **Passwords in Terminal, on the Mac.** A key is said only when its letter has appeared on the screen, and Backspace
  only when a character goes away. So what you type at a question that does not show it (the password of `ssh`, of
  `sudo`, of a program inside `screen`) is not said, not even as a whole word, not shown in braille, and forgotten after half a second. When
  Grillo cannot tell, it is silent: if the letter takes more than half a second (a very slow connection), if Terminal does
  not answer, if a program writes at the same moment, and for the keys that are commands in programs such as vim, and
  for a letter typed before what Tab completes has appeared. One case
  is left: if within that half second a program writes by itself, where the cursor is, the same character you typed, that
  character may be said.

## LibreOffice

In LibreOffice Grillo reads with IAccessible2, the accessibility that LibreOffice exposes (LibreOffice must be
installed normally: its interfaces are in `program\UAccCOM.dll`).

- **Writer.** With the right and left arrows you hear the character, with Control plus arrows the word, with
  Home, End, up and down the line (not the whole paragraph); with Shift plus arrows the selection;
  Grillo + L says the line, Grillo + Shift + S the selection. An empty paragraph is said as «empty». The
  braille display follows the cursor.
- **Calc.** Moving between cells you hear the coordinates and the content: «A1, 42», «A3, empty». If the
  content of the cell changes, you hear the new value.
- **On the Mac** you hear the same things, with Option plus arrows for the word and Command plus arrows for the start
  and the end of the line. When Grillo does not find the paragraph with the cursor at once it says nothing, rather
  than another paragraph. Continuous reading (Grillo + A) goes only as far as the paragraphs LibreOffice shows.

## Apps that talk only to NVDA or JAWS

Some applications made for blind people (Sonarpad, for example) do not describe to Windows what happens: they
tell it directly to the screen reader they know. With another reader they would stay silent. Grillo takes the
place of the receiver, on two channels:

- **NVDA**: the local service that `nvdaControllerClient.dll` talks to. A small separate program,
  `nativo\grillo_nvdactl.exe`, hosts it; the reader starts and closes it
  ([how it is made](../nativo/nvdactl/README.md)).
- **JAWS**: the `FreedomSci.JawsApi` object, for the apps that call it by name. Grillo registers it only for your
  user and only while it is open. **Not in the all-users install when the reader has the uiAccess permission** (see
  [Apps started as administrator](#apps-started-as-administrator)): there the reader serves COM at the level of
  administrators' windows, and an app started normally does not find the object (Windows answers «class not
  registered»), so Grillo does not register it and the log says why. Apps that talk only to JAWS stay silent
  with Grillo there.

What arrives is said after what Grillo is saying, without interrupting it; a key stops it like any other reading.
The same message sent to both channels is said only once.

**You turn it off** in the settings, General category: «Receive the messages meant for NVDA» and «Receive the
messages meant for JAWS».

**With real NVDA or JAWS.** If NVDA or JAWS are open (or JAWS is installed) Grillo steps aside, to leave the
messages to them. This behavior is tested only automatically, not with real NVDA and JAWS: if after starting NVDA
the apps no longer talk to it, turn off «Receive the messages meant for NVDA» and restart NVDA.

**Limits.**

- Any program on the PC can talk to these two channels, as happens with NVDA. That is why at most 5000
  characters of each message are said, and if an app talks faster than can be said (over about three minutes of
  voice waiting) the extra messages are lost. A key stops the voice and empties the queue.
- A message from an app waits in the queue for the end of what Grillo is saying, but it is interrupted, like any
  reading, if right after it Grillo has something else to read (for example a change of focus). The same happens
  with NVDA.
- For JAWS, the apps that call it by name work; those that load its DLL usually try NVDA too.
- The libraries that recognize NVDA or JAWS by their window, before talking, do not find Grillo.
- Requests to be quiet are accepted and ignored. The messages for braille (`brailleMessage` of NVDA,
  `BrailleString` of JAWS) go to the braille display as messages, without voice; NVDA's only with the
  `grillo_nvdactl.exe` of version 0.1.14 or later, which comes with a reinstall.
- Whoever installed Grillo before this feature and only updated it does not have `grillo_nvdactl.exe` (an update
  brings only the code): the NVDA channel stays off until they reinstall. The JAWS one works.

## Audio programs

**Audacity.** Audacity does not speak by itself when you edit, so Grillo says what the key did, in one short
sentence, a moment after it: «Cut 2.0 seconds. Cursor at 0:03.0» after Control + X, «Split at 0:03.0», «Pasted
2.0 seconds at 0:03.0», «Undone. Cursor at 0:03.0» and «Redone. Cursor at 0:03.0». Delete says the same as cut.
Home and End say the time of the cursor; the left and right arrows say it too, and Shift plus the arrows says
the length of the selection («Selection 0.02 seconds»). A small move is said with as many decimals as it needs
to sound different from the one before: hundredths, or milliseconds for the smallest. Grillo takes these
numbers from the Start and End fields of the selection toolbar, so keep that toolbar visible. If a key changes
nothing you can hear, Grillo stays silent. The length of the whole track is not available.
On the Mac it is the same with Command instead of Control, and Command + Shift + Z to redo; Grillo finds the two
fields only if Audacity is in English or Italian.

**Grillo + P** says where you are in the program: «Cursor at 0:03.0, selection 2.0 seconds». Press it twice
quickly for the start, the end and the length of the selection. It works in the programs that have a module for
it, for now Audacity and mp3DirectCut, and in the programs where you follow an element (see «Programs without
their own support»); in any other it says «No position in this program».

**mp3DirectCut.** mp3DirectCut draws its graph by itself and does not tell Windows where you are, so Grillo
reads its position and selection fields after each key. The arrows, Page Up and Page Down, Home, End, Up and
Down (to the start and end of the selection) and Control plus the left and right arrows (to the next part) say
the new position: «0:14.5», and at an edge of the selection which one: «Selection start 0:02.2»; Up and Down say
it even when you are already there. B and N, also while it plays or while you prelisten a cut (F4 to F9), and the
keys 1 to 4 say the edge they set: «Selection end 0:14.5, length 12.3 seconds». The keys 5 and 6, Control + Home and
Control + End, Control + A, Control + K and Control + R say the selection: «Start 0:02.2, end 0:14.5, length
12.3 seconds», or «No selection». Delete, C and Control + X say what was cut: «Cut from 0:02.2 to 0:14.5, length
12.3 seconds. Cursor at 0:02.2». With only the start of the selection set, Delete and C make a cue, and Grillo says the
new part. If you had changed the selection with the mouse, Grillo may not know what was cut: then it says only where
the cursor is. Control + Z says «Undone. Cursor at …», but after a cut mp3DirectCut may open its notice instead (see
below), and you hear that. Cut, Paste, Undo and the commands of the selection say the same when you choose them in the
Edit menu; you also hear the window you are back in, usually after it. Space or S, when they stop the audio, say where
it got: «Stopped at 0:06.8»;
when it starts Grillo is silent, not to cover it, and during playback Grillo + P says where it is. Grillo + P
says the position and the selection, twice quickly also the length of the file; «read selection» reads the
selection; the status bar command reads the line about the file (format, ID3 tags, decoder), then position and
selection. One-letter keys are commands here, so they are not echoed. The first time mp3DirectCut starts it shows
a notice about the audio graph that Enter and Escape do not close: press Space on «Ok»; then Escape closes the
About window and the choice of language. The same notice comes back after Control + Z, which reloads the file:
Grillo reads it, Space closes it, and the cut is back. Control + P and Control + L take you into the position and selection
fields, where you can type a time; Escape takes you back to the graph.

**REAPER.** Use REAPER with the OSARA extension: it is OSARA that says the tracks, the positions and what
the commands do, and Grillo speaks its messages. When you hold an arrow key and OSARA sends many messages
in a row, each new one interrupts the old one, so you hear the last position and not a queue. In REAPER Grillo
does not echo the one-letter shortcuts (S to split, M for a marker, T and so on): you hear only what OSARA says
about them. In the text fields, such as the name of a track, the letters you type are echoed as always.

## Programs without their own support

Many classic Windows programs keep the focus on a control they draw themselves, a graph, a grid or a panel, and
write what changes in a field or a label next to it. Windows does not say it, so for Grillo nothing happened. Some
Mac apps do the same.

**By itself.** In a program that has no module of its own, after a key Grillo reads the text
fields and the short labels of the window and says the part that changed: in a program that writes «Total: 0'23.01
Current: 0'02.24 (9%)», after an arrow you hear «Current: 0'03.26, (14%)». It does so only when the focus says
nothing by itself (a window, a pane, a control drawn by the program) and you are not in a field where you write: in
dialogs, lists and fields you hear what you heard before. Texts that change with no key, like a clock, a volume
meter or the time of something playing, are noticed while you do not type and left out as long as they move: when
the playing stops, the arrows say the position again. Tab, Escape and Alt never make it speak. Setting «Say what changes in programs without their own
support» (`reader.watch_fields`, General category), on by default.

**Grillo + Shift + P: follow an element.** Reach a field with object navigation (Grillo + Shift + the arrows), or
stay on the focus, and press Grillo + Shift + P: Grillo says «Following …» and remembers it for that program. From
then on, after each key, if that element changed Grillo says it, also where the focus speaks; and Grillo + P reads
the elements you follow. Press Grillo + Shift + P on it again to stop. On Windows the element needs an
identifier (an AutomationId): the classic Windows fields have it, other programs often; without it Grillo says «This
element cannot be followed». On the Mac an element without an identifier is found again by its place in the window: if
the app moves it, follow it again. In programs with their own support, like Audacity or mp3DirectCut, Grillo already knows what to say,
and it tells you so. The elements you follow are in `followed.json`, next to the settings.

## Braille display

Grillo shows on the braille display what it says: the element with focus, the line with the cursor in fields and
documents, web pages, what the commands and the assistant answer, the notices of applications. You can also use
it with the voice off.

**Connecting it.** Usually there is nothing to do: just plug it in. Grillo looks for it by itself every few
seconds, says «Braille display connected» with the name and the number of cells, and «Braille display
disconnected» when you unplug it; if you plug it back in, it takes it again.

- **Over USB** it finds the displays of the **HID braille standard**, which Windows recognizes without the
  manufacturer's driver (Orbit Reader 20 and 40 set as HID, Orbit Slate 340, APH Mantis Q40, recent Focus 40,
  Brailliant in OpenBraille mode), and those of four families with the **manufacturer's protocol**: Help Tech
  (Handy Tech: Active Braille, Activator, Actilino, Basic Braille, Braille Star and the others), Eurobraille
  (Esys, Esytime, b.note, b.book), Baum and those that use its protocol (VarioUltra, Pronto, Refreshabraille, Orbit
  Reader in Baum mode), HumanWare Brailliant (also APH Mantis Q40 and Chameleon 20, BrailleOne, NLS eReader) in the
  HumanWare protocol.
- **Over Bluetooth** just pair it once in Windows (Settings, Bluetooth & devices, Add device): Grillo recognizes it
  by the name it presents, like NVDA. On the Mac see
  [macos.md](macos.md#braille-displays-on-the-mac). If it is off or far away, it tries again every half minute, so it connects by
  itself when you turn it on.
- **With BRLTTY.** If [BRLTTY](https://brltty.app), the free program that knows almost every display, is installed
  and running on the PC, and Grillo does not find the display by itself, it uses it through BRLTTY: so the displays
  Grillo cannot drive directly work too (old Focus, HIMS, ALVA, Papenmeier, Seika and the others). The keys are
  those BRLTTY has for that display. It is experimental: tested with a fake BRLTTY, not with the real one.
- If you connect a display that Grillo recognizes but cannot drive yet (an old Focus, an ALVA), it says so.
- If the display is already open in another screen reader (NVDA, JAWS, Narrator), Grillo says so once and takes it
  by itself as soon as the other one lets it go. If Windows Narrator holds it even when closed, in Windows Settings,
  Accessibility, Narrator, Braille, choose another driver or turn braille off.
- **If it does not find it**, in the Braille settings choose «Display type» and, for a display over Bluetooth or on
  a serial cable, «Display port» (Windows shows the COM port in Bluetooth & devices, More Bluetooth settings, COM
  Ports). The older Help Tech displays with an FTDI USB-serial cable must be chosen this way: that chip is in many
  other boards (like Grillo's), which Grillo must not disturb by searching by itself.

**Manufacturer drivers: experimental.** They are ported from NVDA, but **none has yet been tested with a real
display**. They are on by default and try only the devices they recognize by brand and model; you turn them off
with «Manufacturer drivers (experimental)». If your display is one of these and something does not work, send the
braille log (below, «If the display does not work»).

**Multi-line displays.** HID displays with several lines (APH/HumanWare Monarch, Dot Pad and the others that
present themselves as HID braille) all work: Grillo says how many lines and cells they have, and the text flows from
one line to the next without breaking words: a word that does not fit starts on the next line. The routing keys work
on every line. There is no real two-dimensional layout yet (tables in columns, a fixed status line) nor tactile
graphics: they must be designed with the people who use these displays.

**What you see.**

- An element: the full name, the role and the state abbreviated. «Send btn», «Volume sldr 40»; check boxes with a
  dot pattern, as in NVDA: ⣏⣿⣹ checked, ⣏⠀⣹ not, ⣏⠤⣹ partly. The abbreviations are provisional and can be changed
  (below, «How an element is shown»). When a state changes (a check mark, a value) the display updates; object
  navigation goes to the display too.
- In a field or a document: the line with the cursor, with the cursor on dots 7 and 8 of its cell. The display
  follows the cursor even when the mouse or the application moves it. Of passwords you see only the element, never
  the text.
- When you change window, its title at the end of the element.
- On a web page in browse mode: the element you reach with the arrow keys, H, K and the other keys; it stays until
  you move.
- What a command answers (title, where I am, time, status bar, OCR, screen review) and the descriptions of the smart
  features: as a message, which lasts according to how long it is and gets longer while you scroll it; long ones
  stay to be read by scrolling.
- The assistant's answer, while the voice says it: you can scroll it, and what comes after does not move your
  reading.
- A notice from an application, including those sent to the NVDA or JAWS display: it stays for the time chosen in
  the settings (4 seconds), then what was there comes back, even if it changed in the meantime.
- The display does not depend on the voice: with the voice silenced it keeps showing everything.

**Display keys.** The basic ones follow NVDA; you change them in `braille_keys.json` (below).

| Key | What it does |
|---|---|
| Scroll forward / back | The part after or before of the line. At the end of a line of text it goes to the start of the next line; at the start, to the end of the line before |
| Routing key above a cell | In text it moves the cursor to that character; on a message it closes it. In study mode it says the character |
| Joystick, d-pad or rocker up and down; space+dot 1, space+dot 4 | Up and down arrow |
| Joystick or d-pad left and right; space+dot 3, space+dot 6 | Left and right arrow |
| Center of the joystick or d-pad, rocker pressed; dot 8 | Enter |
| Space+dots 4-6 / space+dots 1-3 | Tab / Shift+Tab |
| Space+dots 1-5 | Esc |
| Space+dots 1-3-4 | Alt |
| Space+dots 3-4 / space+dots 1-4-5 | Windows / Windows+D |
| Space+dots 2-3-4-5 | Alt+Tab |
| Space+dots 1-2-3-4-5-6 | Read from here (continuous reading) |
| Space+dots 1-3-4-5 | The Grillo menu |
| Space+dots 2-3-4 (s for study) | Study mode on and off |

**Typing from the display.** The dots without space type, with the chosen table: as from the PC keyboard, with
the character and word echo. Space alone is the space, dot 7 alone deletes the last letter, dot 8 is Enter. With 6
dots a sign (capital, number) is written together with the next cell. Italian 6-dot braille gives «à» and «[» the
same cell, and «ì» and «/» too: after a letter Grillo types the accented letter («città», «lunedì»), at the start of
a word the symbol; to type symbols the 8-dot table is better.

**Study mode.** As in JAWS: a routing key says the character under the cell instead of moving the cursor, to learn
or check a sign.

**Continuous reading.** With «read from here» the display shows the sentence the voice is saying, and moves to the
next one when the voice gets there.

**Selection, formatting and tables.** In text the selected part has dots 7 and 8. With «Formatting on dots 7 and
8» on (off by default), bold, italic and underline have them too, like JAWS attributes. In a table cell (Excel,
Word, web pages) the display shows the column header when you change column.

**Assistant confirmations.** When the assistant asks for a confirmation, the question stays on the display until
you answer: y or n typed on the braille keyboard count as Y and N.

**Changing the keys.** In the file `braille_keys.json`, next to `braille.json`, one combination per line: the key
names joined by «+» (`dot1`…`dot8`, `space`, `space_left`, `space_right`, `forward`, `back`, `joystick_up`,
`rocker_up`, `key_home`… and, for the manufacturer displays, the names you read in the braille log) and the
action. For example:

```json
{
  "space+dot1+dot4": "command:read_focus",
  "rocker_up": "display:back",
  "dot8": null
}
```

The actions are `display:forward`, `display:back`, `display:study`, `keys:` with a combination (`keys:ctrl+s`,
`keys:alt+f4`, `keys:shift+tab`) and `command:` with the name of a Grillo command (those of the commands window;
the name is in the braille log when a key has no command). `null` removes a combination. The file is read again
like `braille.json`.

The names of 0.1.x still work, forever: the file `braille_tasti.json` (read if `braille_keys.json` is not there;
the two are not merged), the keys `punto1`, `spazio`, `avanti`, `bilanciere_su`, `tasto_inizio`…, the actions
`barra:avanti`, `tasti:maiusc+tab`, `comando:leggi_focus` with the Italian command ids. The file is never copied
or rewritten: it is written by hand.

**Settings**, Braille category: whether to use the display, the manufacturer drivers, the display type and port
(for those that are not found by themselves), the table, how long messages last, the blinking cursor. They apply
at once. The tables are: the default of Grillo's language (Italian 6 dot in Italian, English UEB grade 1 in
English), Italian 6 dot, Italian 8 dot computer braille, English UEB grade 1, English (U.S.) 8 dot computer
braille, and the Italian 8-dot fallback table. They are those of [liblouis](../nativo/liblouis/README.md),
the same as NVDA's; without liblouis (a code-only update does not bring it) Grillo uses the 8-dot
fallback table.

**How an element is shown.** What goes on the display for an element, the order and the abbreviations are chosen
in the file `braille.json`, next to the settings (in the same folder as `keys.json`). Everything is optional; what
is missing stays as it is. For example:

```json
{
  "order": ["name", "role", "state", "position"],
  "roles": {"button": "btn", "link": ""},
  "states": {"not selected": ""},
  "per_role": {"link": {"order": ["role", "name"]}},
  "app": {"excel": {"order": ["name", "state"]}}
}
```

- `order`: the pieces (`header`, `name`, `role`, `state`, `position`, `context`) and their sequence; a missing one is
  not shown. `header` is the column header in a table, `context` the window title when you change window.
- `roles`, `states`: how a role or a state is written, with its English id (`button`, `check box`, `checked`…, in
  [grillo/braille_presentation.py](../grillo/braille_presentation.py)) or with the name the voice says; `""`
  removes it.
- `per_role`: a different order for a role. For the elements whose role the voice does not say (a list item) the
  name Windows gives it applies.
- `app`: the same rules, only for one program (the name of the executable without `.exe`).

The names of 0.1.x still work, forever: `ordine`, `ruoli`, `stati`, `per_ruolo`, the pieces `nome`, `ruolo`…, the
Italian ids of roles and states (`pulsante`, `non selezionata`…). If the same file has the Italian name and the
English one, the English one wins.

The file is read again when you change a braille setting or restart the reader (Diagnostics, «Restart the
reader»). If something is wrong, `logs\braille.log` says what was dropped and why.

**If the display does not work.** Grillo writes everything it sees of the display in `logs\braille.log`: the display
found, how many cells it has, the keys it declares, every key pressed. In the Grillo menu, Diagnostics, you can read
the «braille» log, and «Copy the report» puts it on the clipboard together with the others: that is the one to send
with your report.
