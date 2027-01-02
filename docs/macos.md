# Grillo on macOS (preview)

Grillo is a Windows program. On a Mac there is a preview of the **whole Grillo**: the screen reader, the voice
assistant and the icon in the menu bar, with the Grillo menu, the settings and the first-start guide. You can install it
as an app with one command, which is what this page explains first. Developers can also
[run it from the source code](#from-the-source-code-for-developers).

The app is **not signed by Apple**: it is signed with a certificate of our own. There is no disk image to download and
open. Once the first-start guide is done, Grillo starts when you log in to the Mac, and
[you can turn that off](#grillo-goes-on-by-itself). The steps on this page have not been tried with VoiceOver by a
new user yet.

## Install Grillo as an app

The command works with the releases after 0.2.22, the first ones that carry the Mac files.

You need a Mac with an Apple chip or an Intel processor and an Internet connection. You do not need git, Python or an
administrator password.

Grillo has been installed, opened, closed and uninstalled on a real Mac with macOS 26 (Apple chip) and with macOS 15.8
(Intel processor). macOS 13 and 14 have not been tried. The install command refuses anything older than macOS 13.

### Run the command

If Grillo is already on, the command closes it. VoiceOver comes back by itself only if it was on when Grillo started:
Command plus F5 turns it on.

1. Open Terminal: press Command plus Space, type «Terminal» and press Return.
2. Copy this whole line: select it here and press Command plus C.

   ```bash
   curl -fsSL https://github.com/digitARTI/Grillo/releases/latest/download/install-grillo.sh | bash
   ```

3. Go back to the Terminal window, press Command plus V to paste the line, then Return.
4. Wait. Do not close the window. VoiceOver reads the new lines as they appear; if it does not, move through the text of
   the window to read them.

### What the script says

The script speaks the language of the Mac, English or Italian. It writes one sentence for each step, in this order:

- «Downloading Grillo, about N megabytes.» The download is big: it can take several minutes.
- «Unpacking.»
- «Closing Grillo.», only if Grillo was on.
- «Installing.»
- «Grillo X is installed.»
- «Open Grillo from the Applications folder.», or «from the Applications folder inside your home folder».
- A reminder of the permissions: Grillo asks for them one at a time and goes on by itself.

Before installing anything the script checks the signature of the package. If the check fails, it installs nothing and
says so.

### Where things go

- **Grillo.app** goes in the Applications folder. If you cannot write there, it goes in the Applications folder inside
  your home folder.
- Everything else goes in your home folder, in Library, Application Support, Grillo: Python and its libraries, Grillo's
  code, your settings, the logs, and the voices and models. Voices and models are not in the package: Grillo
  downloads them [when you ask](#from-the-source-code-for-developers).

## The first start

### Open Grillo

Press Command plus Space, type «Grillo» and press Return. You can also open it from the Applications folder. Grillo has
no icon in the Dock: it has an icon in the menu bar. Opening it again while it is on does nothing.

### The permissions

macOS asks four permissions for Grillo. They are lists in System Settings, under Privacy and security:

- **Accessibility**: to read the windows and press keys.
- **Input Monitoring**: for the screen reader, to hear the keys.
- **Screen Recording** (recent versions of macOS call it «Screen & System Audio Recording»): for the text read from the
  pixels, screen review and the descriptions of the screen.
- **Microphone**: to hear you when you talk to the assistant.

**Microphone is the only one that macOS asks with an «Allow» button**, the first time Grillo listens: press Allow.

**The other three you turn on by hand.** Grillo says which one is missing and opens its page; when you have turned it
on, it says the next one and opens that page. macOS may also show windows of its own about them: they have no «Allow»
button, and you can close them or let them open System Settings. Until Grillo has Accessibility and Input Monitoring,
VoiceOver stays on, so you can do this with VoiceOver.

1. If no page has opened, open System Settings from the Apple menu, then «Privacy & Security».
2. Choose «Accessibility».
3. Move with VoiceOver to the list, find «Grillo» and its switch, and press Control plus Option plus Space to turn it
   on. If macOS asks for your password or Touch ID, give it.
4. Go back to «Privacy & Security», choose «Input Monitoring» and turn on Grillo in the same way.
5. Go back again, choose «Screen Recording» and turn on Grillo in the same way.
6. If macOS offers to quit and reopen Grillo, either answer is fine: Grillo goes on by itself.

If Grillo is not in a list, these lists have a button to add an app: choose Grillo in the Applications folder. If a
window says that Grillo could not use a microphone and you did not press Allow, turn on Grillo in the «Microphone» list.

### Grillo goes on by itself

You do not have to close Grillo. When Accessibility and Input Monitoring are on, Grillo asks for Screen Recording; when
that is on too, or after one minute without it, the screen reader starts again by itself and from then on it works.
Screen Recording given later counts from the next time you open Grillo, or within a minute of its start.

If VoiceOver was on, Grillo turns it off, says so, and turns it on again when it closes. Grillo plus F5 hands the Mac
to VoiceOver, and back. The first time, the first-start guide opens once the screen reader works and has finished its
greeting: the voice, the speed, the assistant's service and key, the microphone.

**Starting by itself.** From then on Grillo starts when you log in to the Mac, as on Windows. You choose it in the
first-start guide, page «Start with the Mac», or in the settings, page General, «Start Grillo when you log in to the Mac».
macOS may say that Grillo was added to the items that open at login. What you turn off in System Settings, General, Login
Items, stays off there until you turn it on again, whatever Grillo's setting says. Grillo run from the source code does
not have this setting.

The permissions are Grillo's and should stay after an update, because every version is signed with the same certificate.

**A known limit.** Python and Grillo's code are in a folder of yours, where every program you run can write. A program
that changes them, or that starts Grillo.app with a folder of its own, can use the permissions you gave to Grillo: read
the windows, press keys, see the screen. macOS does not prevent it. Give Grillo the permissions only on a Mac where you
trust the programs you run.

## Closing Grillo

Press Grillo plus Q twice. The Grillo key is Caps Lock. You can also open the Grillo menu with Grillo plus N, or from the
icon in the menu bar, and choose «Exit Grillo». Caps Lock goes back as it was, and so does VoiceOver
([with two exceptions](#from-the-source-code-for-developers)).

## Updating: Grillo plus U

Grillo checks for a new version once a day and tells you. Press Grillo plus U to get it, or choose «Update Grillo» in the
Grillo menu (Grillo plus N, or the icon in the menu bar). The same menu has «Go back to the previous version», for the
version before the last update of the code; after an update of the whole package there is none.

**An update of the code** is small. Grillo says «Downloading Grillo X.», then «Update ready.» with the notes, then «I
am restarting to update, I will be back in a few seconds.» After the restart it says that it is updated. If the new
version does not start, Grillo goes back to the previous one by itself and says so. If it says that it could not, the
disk may be full: free some space and open Grillo again, and it tries again. There is one case where you have to help:
if the new version stops all at once, with the window «Grillo stopped because of an error», open Grillo again from the
Applications folder. After two starts that fail, the third brings the previous version back.

**An update of the whole package** is needed when the libraries change. It is big, and nothing is downloaded without your
yes. Grillo calls the package «the installer».

1. The first Grillo plus U says how many megabytes it is.
2. Press Grillo plus U again within two minutes to download it. You can keep working: Grillo says every 25 percent, and
   then that it is ready.
3. Press Grillo plus U a third time to install it. Grillo says «I am preparing the installation.» and «I am installing
   Grillo X: Grillo closes and opens again by itself.»

While it installs, the assistant takes no new requests: it says «Grillo is installing an update: try again when it has
opened again.» If the install fails, Grillo says «I could not install Grillo X.»: press Grillo plus U to try again, or run
the install command again.

**A whole-package update has no automatic way back.** If the new version installs but does not work, run the install
command again, with VoiceOver on.

If Grillo says that the new version needs the full package and to download it from the releases page, run the install
command again instead.

## Uninstalling

Open Terminal and run:

```bash
curl -fsSL https://github.com/digitARTI/Grillo/releases/latest/download/install-grillo.sh | bash -s -- --uninstall
```

It closes Grillo and removes the app, Python, Grillo's code and the start at login. Your settings, logs and downloaded
voices and models stay in the Grillo folder, and macOS keeps the permissions.

To remove those too, add `--purge`:

```bash
curl -fsSL https://github.com/digitARTI/Grillo/releases/latest/download/install-grillo.sh | bash -s -- --uninstall --purge
```

This deletes the whole Grillo folder and makes macOS forget the permissions. It cannot be undone. The keys you saved stay
in the keychain.

## If you used Grillo from the source code

- The app finds your **settings and keys**: they are already in the Grillo folder and in the keychain. macOS may ask once
  whether Grillo may use a saved key.
- **Models, logs, the assistant's memory and `.env`** stay in your copy of the source code. They are not moved: the app
  downloads the models again when you ask.
- **The app and the source code cannot run together**, because they share the settings. If one is on, the other does not
  start. From Terminal you read «Grillo is already open.»; the app says it aloud with the Mac's voice.
- The install command closes a Grillo started from the source code too.
- `--purge` deletes the settings that the source code uses as well.

## When something goes wrong

**Grillo does not start and says why**, aloud and in a window with an OK button:

- «Grillo is not installed completely. Run the install command again.»
- «Grillo cannot start: it cannot use its folder, Library, Application Support, Grillo.» Check the free space on the
  disk and the permissions of that folder.
- «Grillo stopped because of an error. Turn on VoiceOver with Command F5, then open Grillo again from the Applications
  folder. If it stops again, run the install command again.»

**Grillo does not start and says so** with the Mac's voice only, without a window: «Grillo does not start. Turn on
VoiceOver with Command F5, open Terminal and run the install command again.» If an update was on trial, Grillo goes back
to the previous version instead, and tells you; if it stopped because of an error, only
[at the third start](#updating-grillo-plus-u).

**The install command stops and says why.** The most common sentences:

- «The download did not work.» Check the connection and the free space, then run the command again.
- «The signature of the package is not valid, so nothing was installed.» Do not go on: try again later, and report it if
  it happens again.
- «Grillo does not close, so nothing was changed.» Close Grillo from its menu and run the command again.
- «Another Grillo installation is running. Wait for it to finish.»
- «Another program called Grillo is in the Applications folder. Move it, then run the command again.»

**Running the install command again** is safe and repairs a broken install. Your settings stay. A newer Grillo already
installed is kept.

**If you force Grillo.app to quit**, Grillo may stay on without it. In that state, when it needs to restart it only
closes: open Grillo again.

**The logs** are in the Grillo folder, under `logs`. In Finder press Command plus Shift plus G and type
`~/Library/Application Support/Grillo/logs`. `avvio.log` holds what stopped Grillo from starting, `install.log` what the
install said during a Grillo plus U update; `supervisor.log`, `reader.log` and `assistant.log` are Grillo's own logs. What
you say to the assistant and what it answers are not written there, unless you turn on «Write the texts in the logs» in the
settings; still, the message of another program or of the assistant's service may quote a few words. A trial version of
the app from before 23 December 2026 wrote them in `avvio.log`: if you used one, do not send that file.

## What the assistant does

- Talking and typing to the assistant, the voice (Kokoro, Piper) and the transcription on the Mac.
- Reading the window in front (`read_screen`, `read_text`) and clicking its controls (`click`), through the
  accessibility of macOS; `look_at_screen` and the Apple OCR (RapidOCR if Vision is missing) for what the
  accessibility does not show.
- Opening and closing apps (Italian and English names: "calcolatrice", "blocco note" opens TextEdit), listing the
  windows and bringing one to the front, pressing keys and writing text, searching files with Spotlight, the
  volume, the media keys, locking the Mac, sleep, restart and shut down (they ask first), the clipboard, opening
  web sites, timers.
- The shortcuts follow the Mac: `cmd+c`, `cmd+v`, `cmd+f`. The ones that close, quit, send or move to the Trash
  (`cmd+w`, `cmd+q`, `cmd+enter`, `cmd+backspace`) ask for confirmation.

- Web pages as on Windows: `read_page` reads the page in front with its links, fields and headings numbered, and
  `click` uses those numbers (a field takes the focus, a link is followed, an element just outside the view is
  scrolled to first and never clicked in the toolbar); `ask_page` answers a question from the text of the page,
  `browse_goal` says whether a mission on a site has arrived. They read the page with the engine of browse mode, so
  they should work also in the pages that apps show, but they have been tried only in Safari: on Wikipedia with
  `gpt-oss-120b` a page was read in about 0.2 seconds, a step of the model took 1-4 seconds, `ask_page` about 6
  seconds, `browse_goal` about 10. A text field clicked with `click` takes the focus, also when it was read with
  `read_screen`: this too was checked only in Safari.

### Turning on the assistant

As on Windows, the assistant is off at the start: Grillo is only a screen reader, without the microphone and without
an artificial intelligence service. To turn it on:

- in the guide of the first start, or later with Grillo + N, "Guided setup": in the page «The assistant» write the key
  of your service and check «Use the assistant too»;
- or in the settings (Grillo + N, "Settings"): «Start the assistant» in General, and the key in Assistant engines.

Grillo does not need a restart. The first time the assistant does not start at once: its model for understanding speech,
Whisper, has to be downloaded first. Whoever already used Grillo on this Mac up to version 0.2.22 and never touched this
setting keeps the assistant on.

### Shell commands

Where Windows has PowerShell, the assistant on the Mac has the shell (zsh). **Every command asks first**, and the question
reads the whole command, with its signs in words: `a > b` is «a space greater than space b». A letter that is not of the
alphabet of Grillo's language is named, as in an address that only looks like the real one; an accented letter of
Italian is named after its word. **The yes counts only when the question has been read to the end**; a no, or Esc,
counts at once. If you silence the voice halfway, pressing Y reads it again from the start. The braille display shows
the command as it is written. Before the command, Grillo says if the command can delete files, download and run
something, change settings, close programs or run a file. This warning does not recognize everything: listen to the
command.

The command runs in a sandbox of macOS, which also holds the programs it starts. From there it cannot:
- become administrator (`sudo`), nor use `ps` and `top`;
- command other apps, open them, read the screen, press keys or use the clipboard;
- read the keychain and Grillo's `.env`;
- change Grillo, its settings, its Python and the libraries it loads, or the files that run by themselves later
  (`LaunchAgents`, `.zshrc` and the other files of the shells, `.ssh`), also through the links that lead to them.
  This list cannot be complete: if your `.zshrc` loads a file of yours from somewhere else, a command can change that file.

A command lasts at most 60 seconds, and then what it started is closed, also if Grillo has fallen meanwhile. If something
does not let itself be closed, Grillo says that the command is not finished. Commands longer than 1000 characters, or with
invisible characters, are refused: they cannot be judged by ear. If macOS does not start the sandbox, no command runs.
«Allow shell commands» in the settings, Security and privacy, turns them off.

**The sandbox does not protect your files and the network**: after your yes a command can delete your documents or send
them to the internet, as on Windows. It can also leave a file that does harm if you open it later. The keys of the
services are kept out of the environment of Grillo's processes, where a command could read them; a key you export in your
shell stays in the environment of the other programs started from there.

The sandbox is `sandbox-exec`, which Apple calls deprecated; it was tried on macOS 15 with an Intel processor.

## What the reader does

It says the element that has the focus, what changes after a key, the text at the cursor, the menus and the
notices of the apps, with most of the commands of [the reader's guide](reader.md); those that do not work are
[listed below](#not-yet-in-the-mac-reader). The Grillo key is Caps Lock. While the
reader runs VoiceOver is off: Grillo turns it off at the start and turns it on again when it closes, if it was on.
Grillo + F5 hands the Mac to VoiceOver, and back.

**Windows that show only pixels** (a remote desktop, a virtual machine, a program drawn by hand) are read with
the Apple OCR (Vision), on the Mac and without a model: Grillo + Shift + B reads their text, Grillo + Shift + R turns
the window into a list of texts, icons and boxes to go through with the arrows and click with Enter (Shift + Enter
double click, Control + Enter right click, as Control + click is on the Mac; also Shift + F10, which on an Apple
keyboard needs Fn, because F10 alone mutes the Mac), and Grillo + B goes to the pixels by itself when a window
exposes almost no text. It needs the Screen Recording permission: without it Grillo says where to give it. Measured
on a Mac with Apple silicon: the first text after about 0.5-0.8 seconds, the review ready in about half a second.

**Web pages** are read in Safari, Chrome and Firefox. Edge is handled as Chrome, but it has not been tried.

- In browse mode the keys are [those of Windows](reader.md#keys-without-the-grillo-key): H the next heading, K the
  next link, F the next field, T the next table, with Shift backwards; the up and down arrows move one element at a
  time; Enter or Space activates. The rotor has headings, links, fields, buttons, landmarks, characters and words.
- The right and left arrows read the text of the element a character at a time, **Option** + right and left a word
  at a time (Control + arrows changes desktop on the Mac). At the end of the text you go on to the next element with
  text. Grillo + K, Grillo + Shift + K and Grillo + L read the word, the character and the text there. Shift with the
  arrows, and Shift + Option, stay with the browser, to select.
- In a text field the letters go to the field. Esc goes back to browse mode, Grillo + Space changes mode by hand.
- In a password field macOS keeps the keys for itself, in every app: Grillo says so, and its commands do not work until
  you leave the field with Tab. On a page F and E only bring you to the field, so the letters are never typed into it:
  Enter puts the focus there.
- In tables **Ctrl + Option + arrows** move one cell at a time. When the column changes you hear its header first.
- The parts of a page that change by themselves (live regions: a notice, a new message in a chat) are read when they
  change: only what is new, wherever it is. The urgent ones interrupt what is being said. The rules are in
  [reader.md](reader.md).
- The letters are Grillo's only with the focus in the page: in the address bar, in a menu and in another app they
  do what they always do.
- The start of the page is read first, so the keys work before the rest is there: after about 0.1 seconds on a
  GitHub page, half a second on a Wikipedia page of 27,000 elements.

### Web pages in apps

Many Mac apps show a web page inside their window: a message in Mail, the chats of Teams, Slack, Discord and
WhatsApp, the pages of Notion, the previews of VS Code. Where the focus is in such a page, browse mode works as in a
browser, with the same keys.

- In the fields you write: the letters go to the app.
- The parts that work with their own keys stay with the app: lists, trees, tabs, menus, grids and toolbars, and
  whatever the page declares an «application». There the letters and the arrows do what the app wants, as in NVDA.
  Outside the page (the sidebar of Mail, the list of the messages) the reader is the usual one.
- In focus mode **Esc goes to the app**: it closes a thread, a menu, the emoji picker. Grillo + Space goes back to
  browse mode. In the browsers Esc is still Grillo's.
- **Grillo + Space** in the page of an app puts it in focus mode, and Grillo remembers it for that app while Grillo
  runs, until Grillo + Space again: in an app where browse mode gets in the way you turn it off once.
- **Thunderbird** draws its whole window as a page, but only the text of a message is one for Grillo: in the folders, in
  the list and where you write the keys are Thunderbird's. In a document that Grillo does not recognize they are too.
- The Electron apps (Teams, Slack, Discord, VS Code) show their accessibility only when asked: Grillo asks.

### Other commands of the Mac reader

- **Terminal**: Grillo reads by itself what the commands write, as in the
  [console of Windows](reader.md#command-prompt-and-terminal).
- **The status bar** (Grillo + End): Mac apps have no status bar of their own, so Grillo reads the texts at the bottom
  of the window, from left to right, as Finder shows them with View › Show Status Bar. Without any, «No status bar».
- **The charts of Activity Monitor** (Grillo + Shift + G): point by point, as those of Task Manager on Windows; see
  [chart exploration](reader.md#keys-without-the-grillo-key).
- **Giving a name to an element** (Grillo + E, Grillo + Shift + E) works also when its app gives it no identifier:
  Grillo recognizes it by the app, its kind and its place in the window. `labels.json` is the same as on Windows.
- **Reporting a problem** (Grillo + Shift + N, twice in a row to record; also in the Grillo menu), as on Windows: see
  [How do I report a problem?](faq.md#how-do-i-report-a-problem). The file goes on the Desktop and in the clipboard, and
  Command + V attaches it to a chat. It is prepared by a process of its own, which has the permissions of the
  Grillo app, or of the program you start the source code from: without Accessibility the file says so, and
  the window is not read.
- **Suggestions under a field**: in the address bar of Safari and in the search boxes of the pages, the up and down
  arrows say the chosen suggestion while the focus stays in the field. Where the arrows move the focus out of the
  field, as in System Settings, you hear where it went. The lists a
  page makes with `<datalist>` say nothing in Safari: it does not tell which one is chosen.
- **Long operations**: the percentages of a copy or an installation, how it ended and where the focus is, with the
  sentences and the setting of [the reader's guide](reader.md). In a window with too many elements to look through, a
  bar that the program makes anew during the operation can be said to be gone while it goes on.
- **Programs without their own support** (Grillo + Shift + P, Grillo + P, and what Grillo says by itself after a key):
  as in [the reader's guide](reader.md#programs-without-their-own-support). By itself Grillo watches the short texts and
  the fields outside lists, tables, pages and toolbars.
- **The rotor on the trackpad** (Grillo + Shift + T): the gestures of
  [the reader's guide](reader.md#the-rotor-on-the-touchpad), with the built-in trackpad or a Magic Trackpad. Grillo reads the fingers by itself: no trackpad setting is
  needed or changed. While it is on the pointer stays still and does not click; Esc or Grillo + Shift + T free it at
  once, and if Grillo falls macOS frees it by itself. The gestures with three and four fingers stay with macOS.
- **Java programs (Swing)** ([grillo/mac/java.py](../grillo/mac/java.py)): Java speaks to the Mac by itself, with nothing to
  turn on. Fields, check boxes, radio buttons, combo boxes (also while they are open), tabs and lists with their
  position, trees (expanded or collapsed), the message of a dialog and the menus inside the window are read.
  - In a table up and down read the row; left and right read the cell, with the title of its column.
  - Of a very long message of a dialog the beginning and the last line, the question, are read.
  - What Java does not say: whether a field is locked (Grillo does not say «read only» there), the check mark of a menu
    item, the position of an item in a tree. A button that stays pressed is called a check box.
  - A list with thousands of items is slow in Java itself: with the arrow held down the voice can stay behind for a few
    seconds.
  - Tried with Java 25 on macOS 15 with a test window. Not tried: older versions of Java, IntelliJ and other large programs,
    JavaFX and SWT (Eclipse), which draw their windows in another way.

### Braille displays on the Mac

They work as in [the reader's guide](reader.md#braille-display): the same keys, tables and settings, and nothing to
set up for a display of the HID standard. **No real display has been tried on a Mac yet**: the tests are automatic, with
fake ones. What is different from Windows:

- **Over Bluetooth** pair the display once in System Settings › Bluetooth. A display with the manufacturer's protocol
  is recognized by the name of its port, which macOS makes from the name of the display. If Grillo does not find it,
  choose «Display type» and write the port in «Display port»: it starts with `/dev/cu.`, for example
  `/dev/cu.OrbitReader20`.
- **VoiceOver** takes the display for itself. Grillo + F5 leaves it to VoiceOver together with the voice, and takes it
  back when you return. If VoiceOver holds it at another time, Grillo says that the display is in use by another program
  and takes it as soon as it is free.
- **A display with a keyboard** is one device for macOS. Grillo writes and reads only its braille part: what is typed
  on its keyboard goes to the apps, and never to Grillo's logs.
- **If macOS does not let Grillo open the display**, Grillo says it once, with the place of the permission: System
  Settings › Privacy & Security › Input Monitoring.
- **BRLTTY**: Grillo looks for its local socket (`BrlAPI`) in the folders of a build by hand, of MacPorts and of
  Homebrew, then on port 4101. BRLTTY has no installer for the Mac, and Grillo was not tried with a real one.
- **Bold, italic and underlined** on dots 7 and 8 («Formatting on dots 7 and 8») were read from TextEdit and Safari;
  an app that does not tell them shows plain text.
- The liblouis library is in `nativo/liblouis/liblouis.dylib`, for Apple silicon and Intel, and in the package of
  the app with its tables; the Apple silicon half has not been run yet.

### Not yet in the Mac reader

- With `--reader` alone (not the whole Grillo): the keys that need the assistant or the icon (Grillo + V, H, Esc,
  N, Shift + N, D, Shift + D, R, G), and Grillo + 1 says the commands aloud instead of opening the window.
- The notices a program sends to the NVDA or JAWS display: those readers are only on Windows.

What the reader does for single Windows programs is not on the Mac, by choice: those programs, or the way they talk to
a screen reader, are Windows only. Java programs are read here too, without a bridge: see above.
Audacity (3.7.9) has its support here too: what a cut, a paste or a move did, and the position with Grillo + P.

LibreOffice is read on the Mac too, through the accessibility of macOS: what you hear in Writer and Calc is in
[the reader's guide](reader.md#libreoffice).

In the whole Grillo the keys that ask the assistant's model were tried on a Mac (macOS 15) with an OpenAI-compatible
service: the summary (Grillo + R) and the answer to a written question (Grillo + G) with `gpt-oss-120b`, the summary
in about 4 seconds. Describing the screen (Grillo + D) and an image (Grillo + Shift + D) need the Screen Recording
permission: without it Grillo says where to give it and sends nothing to the model. The model that sees the images
was `gemini-3.1-flash-lite` (an answer in about 6 seconds; `gemini-2.5-flash-lite` is no longer offered); the
description of a real window has not been tried yet, because the Mac of the test had no Screen Recording permission.

The hands-free conversation (the setting «Grillo+V opens a conversation», off by default) is new and not yet tried on a
Mac by testers; see [the conversation](assistant.md#the-conversation).

Talking to the assistant (Grillo + V) works: it was tried on a Mac with Apple silicon with `gemini-3.5-flash-lite`
(`gpt-oss-120b` had reached its daily limit), and the conversation keeps its context from one question to the next.
Whisper `small` runs on the processor: about 1-2.3 seconds for 2-3 seconds of speech. It misheard short sentences,
2 of 4.

## From the source code (for developers)

From the source code Grillo is updated with `git pull`: Grillo plus U says so.

### Starting it

Python 3.12 and the libraries of `requirements-mac.txt`, then Grillo from Terminal:

```bash
python3.12 -m venv .venv
.venv/bin/pip install -r requirements-mac.txt
.venv/bin/python -m grillo
```

This is the normal start: the screen reader speaks within a couple of seconds, then the icon appears in the menu bar
(Grillo has no icon in the Dock). The assistant is off until you [turn it on](#turning-on-the-assistant). Only one
Grillo runs at a time. Control C in Terminal, or Grillo + Q, or "Exit Grillo" in the menu, closes all of it: Caps Lock
goes back as it was, and so does VoiceOver, with two exceptions. If the Mac was handed to VoiceOver with Grillo + F5, or
Grillo gave up restarting a reader that kept closing, VoiceOver stays on after Grillo closes, even if it was off when
Grillo started: turning it off would leave the Mac silent.

- The first time the **first-start guide** opens by itself: the voice, the speed, the assistant's service and key,
  the microphone. Grillo + N, "Guided setup", opens it again. If you only want the screen reader, leave «Use the
  assistant too» unchecked.
- **The voice**: Piper, if its voice is on the disk, or one of the **Apple voices** of Grillo's language (Alice,
  Federica, Luca…). It is chosen in the guide or in the settings, Reader voice.
- **Voices and models**: Grillo downloads what your settings need only when you ask, as on Windows: at the end of the
  first guide if the assistant's box is ticked, after a change in the settings that needs it (it says how many
  megabytes first), or with «Download the missing models…» in the Grillo menu. It works in the background and says when
  it is ready. If something is missing and you did not ask for it, Grillo says so once. The details are in [assistant.md](assistant.md#the-assistants-models).
- `python -m grillo --settings` opens the settings: in the Grillo that is running, or alone if Grillo is closed.
- Grillo + N opens the Grillo menu, Grillo + 1 the window with the commands, Grillo + U says that on the Mac Grillo is
  updated from its source code.
- If the screen reader closes by mistake, VoiceOver speaks at once and Grillo starts the reader again (after a few
  seconds it turns VoiceOver off). If it keeps closing, the system voice says so and VoiceOver stays on:
  Grillo turns it on if it is not running, even if it was off when Grillo started. If the
  Mac was handed to VoiceOver with Grillo + F5, it stays so.
- A known defect: after the screen reader has restarted, the first Grillo + F5 can be lost. If nothing happens,
  press it again.

For development, `--console` and `--overlay` start the assistant alone, with the console or the glass card, and
`--reader` the screen reader alone, which needs no API key. The API key and the models are set as on Windows (in the
settings, or `.env`, see [configuration.md](configuration.md)).

### Permissions from Terminal

macOS gives the permissions to the program you start Grillo from (Terminal), not to Python. The first time, in
**System Settings › Privacy and security**:

- **Accessibility**: to read the windows and press keys. Without it the assistant talks, but does not act, and the
  reader cannot read.
- **Input monitoring**: for the reader, to hear the keys.
- **Screen recording**: for `look_at_screen`, the text read from the pixels (Grillo + Shift + B), screen
  review (Grillo + Shift + R) and the descriptions of the model (Grillo + D, Grillo + Shift + D).
- **Microphone**: macOS asks by itself the first time Grillo listens.

Grillo says at start which one is missing and opens its page. After turning it on, start Grillo again.

## How it is made

`grillo/desktop.py` gives the tools the same calls for the windows on both systems. `grillo/mac/` has what is
Mac only: `ax.py` (windows and controls with AXUIElement, the same kinds of control as UI Automation),
`keyboard.py` (keys, text and clicks with Quartz events), `system.py` (apps, volume, lock, shutdown, Spotlight)
and `permissions.py`. For the reader: `events.py` (the focus, the text and the notifications of the app in front),
`keys.py` (the Grillo key and the keys heard), `diagnosis.py` and `report.py` (the Mac side of «Report a problem»), `web.py` (the web pages) and `vision_ocr.py` (the Apple OCR, which
reads the picture at full Retina resolution and answers in points). On Windows nothing changes: the tools
and the reader still call the same Windows functions.

The whole Grillo is the same four processes as on Windows (`supervisor.py`, the core, the interface, the assistant),
connected by the same channel (`channel.py`): on the Mac a Unix socket in a folder only the user can open, with the
same random key. The single instance is a lock on `grillo.lock` in the data folder. The supervisor keeps whether
VoiceOver was on when Grillo started, and gives it to each core it starts (`GRILLO_VOICEOVER_AT_START`,
`GRILLO_HANDED_OVER`); after a fall it starts the new core only when the guardian of the old one has put Caps Lock and
VoiceOver back, also when the old core fell before it was ready (the guardian is found by its command line). A core
closed to start again (a reader setting, Finish in the guide) does not turn VoiceOver on: the new one would turn it
off again, and two voices would speak meanwhile.

The app is `Grillo.app` (`mac/launcher.c`), a small program that starts the Python in the Grillo folder and stays on as
long as it, so that macOS gives the permissions to the app. It is described in [the updates](updates.md#the-mac-installed-as-an-app),
in [publishing a release](releasing.md#the-mac-files) and in [the compatibility contracts](compat-contracts.md#17-grillo-installed-as-a-mac-app).

The tests that need macOS (`tests/test_mac_*.py` and a few others) are skipped on Windows.
