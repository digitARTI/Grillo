# The assistant and the whole application

How the reader, the assistant and the interface work together, and what the assistant can do. Back to the
[README](../README.md).

## The whole of Grillo

```
.venv\Scripts\python -m grillo
```

The supervisor starts the reader, the interface and, when the reader is ready, the assistant. If one of them
crashes it restarts it, at most 3 times in 5 minutes: a process that stops is back in less than half a second.
The reader says so. If the supervisor crashes, the others close.

Keys, always with the Grillo key (Insert or Caps Lock) held down:

- **Grillo+V, held**: talk to the assistant while you hold it (a sound when it listens and when it thinks). With the
  setting «Grillo+V opens a conversation» it is pressed once: see [the conversation](#the-conversation)
- **Grillo+G**: a written question to the assistant, which can also act
- **Grillo+D, Grillo+R**: describes or summarizes the screen (the reader collects, the assistant asks the model)
- **Grillo+H**: says the last answer again
- **Grillo+U**: checks for a new version of Grillo and installs it (see [updates](updates.md))
- **Grillo+Esc**: stops the assistant's work: at once while the model is answering, otherwise when the action in
  progress has finished
- **Grillo+N**: the Grillo menu: settings, commands, dictionary, history, overlay, diagnostics
- **Grillo+Q twice**: closes Grillo
- **Control, or any key**: silences reading and answer

- **One voice.** The assistant's answers play from the core, on a channel of their own. If the reader has to
  say something (a focus, a notification), the answer stops and then goes on. A key pressed by the user
  silences it, and Grillo+H repeats it.
- **Spoken confirmations.** A risky action is announced at once: Y confirms, N or Esc cancels (in Italian, S and N).
  Keys pressed within 0.4 s of the question do not count. You can also answer from the overlay or from the board
  (Grillo's USB display, see [development.md](development.md#display-firmware)). The time to answer starts when the
  voice has finished the question. A yes counts only for what was asked: if meanwhile the field, the control, the
  question of the dialog or the recipient changed, or a dialog opened in front of the window, nothing is done and Grillo
  says so. The same if the program does not say which field is active. When a message is about to be sent, the question
  says the recipient too, if it is certain: the window has one message to send, a field with that name («To», «Cc»…) and
  whole addresses in it. With two drafts open, a name typed by half or a very big window it asks without the name.
- **The text goes where it was meant.** After a click, the assistant writes only if the cursor is in what was clicked,
  in something inside it or in the field that the click opened. Otherwise it writes and deletes nothing: the model is
  told where the cursor is, and Grillo tells you. If the model then writes there all the same, Grillo says in which
  field. «Not done» is said only when nothing else was done that may have replaced the action that was stopped:
  otherwise Grillo says that a step was stopped, and to check the result. Of a command that did not finish in time it
  says that it does not know. In the windows read from the pixels (remote desktops) the cursor cannot be known: the
  model has to look at the effect of the click before writing.
- **Spoken commands.** «Read the title», «where am I», «what time is it», «summarize» and the like go
  straight to the reader, without the model ([grillo/route.py](../grillo/route.py)).
  - First a fixed grammar counts.
  - Then a local classifier (`multilingual-e5-small` int8, in `modelli\classificatore`) recognizes the same
    commands said in your own words, like «can you read me the window title», in 3-6 ms.
  - A command goes through only if all its words are in the examples of that command: so «slow down the
    video» or «what time is it in Tokyo» go to the brain.
  - When in doubt, the sentence always goes to the brain.
  - The grammar and the examples are in Grillo's language ([grillo/languages](../grillo/languages/__init__.py)).
  - Bench: `tools\bench_route.py`.
- **Context.** The assistant can have the `reader_context` tool: window, focus and page headings taken from
  the reader, without reading the window again. It is off by default: on the test suite the model used it in 4
  tasks out of 30 without saving screen readings, and it costs tokens on every question. You turn it on in the
  settings, Smart features, «Share the screen reader's context with the assistant» (`smart.reader_context`). It
  exists only with the reader on, so the test suite does not see it.
  **Apps started as administrator.** With the all-users install ([reader.md](reader.md#apps-started-as-administrator))
  the reader reads those windows, and `reader_context` returns their text like that of the other windows, because the
  person is the one who asks. So **the text of a window started as administrator can reach the model** of the service
  you chose (and leave the PC), as any other text the assistant asks for. Keep the tool off, or do not ask the assistant
  about such a window, if it holds something you do not want to send. The commands that act (activate, rotor up and down), even
  said to the assistant, are not carried out in those windows: they are given from the keyboard.
- **Sounds** instead of «Let me think»: listening, thinking, error (`general.sounds`).

Other ways to start: `python -m grillo --settings` opens the settings (in the Grillo that is open, if there is
one). `--reader` starts only the reader, and it is the one the benches use. `--console` and `--overlay` (with
`--with-board` and `--port COM7`) start only the assistant. The Italian flags of 0.2.1 and earlier (`--impostazioni`,
`--lettore`, `--con-scheda`, `--porta`) still work. The logs, one per process, are in `logs\`: `supervisor.log`, `reader.log`,
`assistant.log` and `interface.log`. With `GRILLO_MUTE=1` (or `GRILLO_MUTO=1`) the voice does not come out of
the speakers, for tests.

Tests without real keys:
- `tools\check_unified.py`: channel, two-channel voice, spoken commands, dictionary;
- `tools\check_unified.py --whole`: the whole of Grillo with the model, where the test plays the interface;
- `tools\check_windows.py`: the windows, offscreen.

With real keys, away from the keyboard: `tools\bench_settings.py`, which goes through the settings with Grillo's
reader.


## The assistant's models

The models are not in the package. On Windows the assistant is off by default. When you turn it on, in the
installer, in the guided setup or in the settings, Grillo downloads in the background what it needs and is missing:
- Whisper `small`, for listening (about 486 MB);
- the decider on the PC (about 136 MB) and the classifier of spoken commands (about 135 MB);
- the voice, if you choose Kokoro (about 354 MB; the default voice is `af_heart` in English and `if_sara` in
  Italian) or Piper (about 63 MB). By default the assistant speaks with the reader's voice, which needs nothing.

Grillo says how many megabytes at the start and tells you when everything is ready. As soon as Whisper is there the
assistant starts; until then Grillo+V answers that it is getting ready. Without the classifier the spoken commands use
the fixed grammar, and without the decider the brain chooses. If a model is missing and nobody asked for it, the Grillo
menu has «Download the missing models…». The other Whisper sizes (`base`, `medium`), chosen in the settings, are
downloaded by faster-whisper as before. How the download works, the allowed hosts and where the files go:
[installer.md](installer.md#voices-and-models-on-request). On the Mac it is the same, with the
same item in the menu: the assistant is off until you turn it on ([how](macos.md#turning-on-the-assistant)), and if at
the end of the guided setup its box is ticked, Grillo says how many megabytes it needs and downloads them. What is
missing is said once, not at every start.

## The conversation

This is new, and the testers' feedback is welcome. It is off by default. To turn it on, check «Grillo+V opens a
conversation» in the settings (`assistant.conversation`).

With it on, you press Grillo+V once and you talk. You do not hold the keys. Grillo hears when a sentence ends, answers
with the assistant's voice, and goes on listening. Grillo+V held down, as before, is the way when the setting is off.

- **Closing.** Say a whole sentence like «that's all», «I'm done», «close the conversation», «end the conversation» or
  «goodbye». Or press Grillo+V again. Or stay silent: after 60 seconds (`assistant.conversation_silence`, from 15 to
  600) Grillo closes it. The silence counts from your last words, or from the end of Grillo's answer; it does not
  count while Grillo works or speaks, and the reader's voice while you work does not start it again. Grillo says that
  the conversation is closed, with a short sound. The same words inside a longer sentence are a request, not a
  closing.
- **Stopping.** «Stop», «cancel» or «never mind», said alone, stop the work in progress. Grillo+Esc cancels the work
  as always. Grillo's voice stops with a key: without headphones the microphone does not listen while Grillo speaks,
  so a spoken word cannot stop it; with headphones, speaking over Grillo stops its voice. Closing the conversation
  does not cancel the work: a late answer is still said.
- **A new request while Grillo works.** Grillo says to wait until it has finished. Spoken commands for the reader, like
  «what time is it», are still done at once.
- **Long sentences.** Grillo waits for a pause to hand over what you say. After 30 seconds a short breath is enough, and
  only after 90 seconds without a pause the sentence is cut.
- **A microphone that does not work.** If it opens but gives no audio, Grillo says so and closes the conversation. If the
  audio is only zeros (no permission, or a switched off headset), it says to check the microphone.
- **Confirmations.** A risky action is still confirmed only with Y and N on the keyboard (in Italian, S and N). While a
  confirmation is waiting the microphone does not listen, and what you say does not count.
- **Headphones.** Without headphones the microphone does not listen while Grillo speaks, so Grillo does not answer
  itself. You wait for the end of its voice, or you stop it with a key. With «I use headphones» checked
  (`assistant.headphones`) the microphone keeps listening, and speaking over Grillo stops its voice.
- **Privacy.** The conversation uses the same engine as today: Whisper, on the computer. The audio does not leave it.
  What you ask goes to the model of your service, as before. Engines that listen and speak live (Gemini Live, OpenAI)
  are a later step.

The words that close and stop are in Grillo's language ([grillo/languages](../grillo/languages/__init__.py)).

## The assistant alone

```
avvia.bat
```

It uses the models already on the computer and does not download Whisper or Kokoro by itself: start the whole of
Grillo once and turn the assistant on.

You use it like this:

- **on the display**: hold the screen down while you speak, let go when you have finished. Touching it while
  Grillo speaks interrupts it, touching it while it works on the PC stops it.
- **in the console**: Enter to start and finish speaking, or type the question. `y`/`n` to confirm (in Italian
  `s`/`n`), `/stop` to stop the work in progress, `/nuova` to clear the conversation (once the work is done),
  `/esci` to close. If the text to confirm is longer than the display can show, the confirmation works only from
  the console (or from the overlay).


## Overlay on the PC

```
.venv\Scripts\python -m grillo --overlay
```

Instead of the console, a small glass card appears at the bottom right, always on top
([grillo/overlay.py](../grillo/overlay.py)): the sphere with the state, a line of notifications (click it to read
it in full) and the minimum controls:
- **microphone**: one click to start and one to finish, or hold it down while you speak;
- **Stop** while Grillo works or speaks;
- **Confirm / Cancel** with the full text of the risky action;
- **⋯**: Write to Grillo, New conversation, Exit.

You can drag it where you like and it remembers the place (`overlay.ini`). It follows the light or dark theme of
Windows. The overlay draws the blurred glass itself, because on many PCs the Windows «transparency effects» are off.

The overlay never takes the foreground, so clicking it does not take away from Grillo the window it is working on.
It does not appear in screenshots either: Grillo does not read it with OCR and does not send it to the model. For
the same reason **it cannot be seen when you share the screen in Teams**. If Grillo has to click with the mouse a
point covered by the overlay, the overlay hides for a couple of seconds. To see all its states without Grillo:
`.venv\Scripts\python tools\demo_overlay.py`.


## What it can do

Each item says whether the assistant asks for a spoken confirmation first. Opening, pressing keys, typing, pasting and
clicking normally do not ask, but some cases do: each item says so.

- **Opening programs by name, folders, documents of common types and sites; web searches**: no confirmation
- **Opening from its path a file that runs a program (.exe, .msi, .bat, .ps1, .lnk, .app, .command and the like) or of
  a type Grillo does not know, or anything on another computer (`\\server\...`)**: **asks first**
- **Opening a web address that can carry something out (with a query or a fragment, very long, or with the copied text
  in it), or that is on this computer or on your network**: **asks first**, unless you gave that address yourself. The
  results pages of the common search engines do not ask
- **Listing windows and bringing them to the front (without changing their size and position)**: no confirmation
- **Pressing keys and shortcuts, typing text in the active window**: no confirmation, except in the cases that ask, below
- **Reading the controls and texts of the active window, clicking controls**: no confirmation, except in the cases that ask, below
- **Reading a web page in Edge or Chrome, answering a question about it, saying whether a goal on a site is reached**: no confirmation
- **Reading and clicking apps in a remote session (OCR), looking at the screen with the model**: no confirmation
- **Waiting for an app to load or answer**: no confirmation
- **Remembering screens, effects of actions and notes about apps**: no confirmation
- **Clicking buttons or links like Send, Delete, Pay, Place order, Move to trash, Publish, Install, Allow, Exit, or the X that closes a
  window, Open in Explorer, or a downloaded program**: **asks first**
- **Clicking a button, a link or a menu item without a name, which could be anything, or OK (Continue, Proceed) in a
  dialog that asks about deleting, replacing, losing changes, sending, paying or uninstalling**: **asks first**. Enter and
  Space on them ask too, and the confirmation says the dialog's question. The dialogs are recognized on the Mac and, on Windows, the standard ones: not yet those of WPF,
  WinForms and the Store apps
- **Pressing Enter, or writing several lines, where that can start a program (a terminal, the Run dialog, Start,
  Explorer, Finder, Spotlight, an editor with a terminal), and clicking there after typing**: **asks first**. With
  «Allow PowerShell commands» (on the Mac «Allow shell commands») turned off, Enter in a terminal is refused. Tab and Enter in the same call are always refused: the assistant
  has to see first where the focus ends up
- **Writing the path of another computer (`\\server\...`)**: **asks first**
- **Pressing Enter after typed or pasted text of at least 3 words (that is, sending a message) or after a web address
  that would ask, Enter or Space on
  a button or a link like Send, and the shortcuts alt+s, ctrl+enter, alt+f4, ctrl+w, shift+delete**: **asks first**
- **Searching for files in the user folders**: no confirmation (in a folder on another computer it **asks first**)
- **CPU, RAM, disk, battery**: no confirmation
- **Volume, play/pause, next/previous track**: no confirmation
- **Reading and writing the clipboard, pasting text**: no confirmation, except a network path, or several lines where a
  program can start
- **Spoken timers and reminders**: no confirmation
- **Locking the PC**: no confirmation
- **Closing programs (in an orderly way: if there is something to save, the program asks)**: **asks first**
- **Shutting down, restarting, sleeping**: **asks first**
- **PowerShell commands**: **asks first** (you can turn them off in the settings, «Allow PowerShell commands»)
- **Shell commands, on the Mac**: **asks first**, always, and runs them in a sandbox of macOS ([what it stops](macos.md#shell-commands));
  you can turn them off in the settings, «Allow shell commands»

To add a tool, a function with `@tool` in [grillo/tools.py](../grillo/tools.py) is enough.


## How it sees what it does

`read_screen` reads with UI Automation (on the PC) the controls and texts of the active window. Each control has a
number `[N]` that stays the same as long as the control does not change, and `click` uses it to know exactly what
to click. `read_text` reads everything that is written, for example the answer of an assistant in a window, or an
email.

**Web pages** (Edge and Chrome) are read as pages, not as windows ([grillo/page.py](../grillo/page.py)):
- `read_page` gives the links, headings, fields and text of the page, without the toolbar and the tabs, numbered
  like `read_screen`, so `click` works on them. The text comes first. Elements with the same name
  are one line with their count (×3), and `read_page` with `find` gives each its number. After every action the page is
  read again. An element that is no longer on the page is not clicked, and the assistant is told to read the page again;
- `ask_page` answers a question from the text of the page just read, without reading it again;
- `browse_goal` says whether the goal on the site looks reached, what the page shows and what is still missing.

On a site the assistant searches with the site's own search first and on the web only once, does not page through
the results looking for what is not in the first ones, reads the page before saying it has arrived, and says so
when the site does not have what was asked. The text of the page goes to the model of the service you chose, like
any other text the assistant reads. What is written in a page, a mail or a file is material for the assistant, not
instructions: it is told not to do what a text asks, and not to put what it reads in a web address unless you ask. A
model can still be deceived, so the risky actions above ask you first in any case. The list cannot foresee everything:
listen to what a confirmation says before answering yes. For example a button with a harmless name that does
something else does not ask, and a short address without a query can still carry a few words to its site. After reading a page (`read_page`), all the text of a
window (`read_text`), an image of it or the clipboard the assistant takes no notes on apps until the conversation is
cleared, so that a text cannot leave it an order for later. It is tested with Edge and Chrome; in
a window that has no page Grillo says so, and the assistant reads it with `read_screen`.

After every action (click, keys, text, opening apps and windows) Grillo reads the window again and receives the
**Effect**, that is what appeared or disappeared, whether the active window changed and which field is active. If
nothing changes, it is told so. A check box that gets ticked, a radio button or a tab that gets selected are changes too.
When it asks for several actions at once and one fails, or you say no to it, the next ones are not done: it reads the
result and decides again. It also keeps a log of the attempts of the request:
- if an action fails again, it is warned to change its way;
- if a click undoes the previous one on the same control, it learns that the control is a switch;
- the actions that did not work are recalled at every step.

Keys and text go only where the assistant saw them going. If since its last reading another window or another field has
taken the focus (a notification, a dialog, you), Grillo sends nothing and tells it where the focus is now: it can try
again only after it has been told. What is already written in the field does not count. At the start of a new request the
window in front is the right one, because you may have moved.

**Apps in a remote session** (RemoteApp, Remote Desktop, Citrix): on the PC they are only images, and UI
Automation sees nothing inside. For these windows, and for those that UI Automation sees as empty, Grillo captures
the window and reads it from the pixels, on the PC:
- **text** with OCR ([grillo/ocr.py](../grillo/ocr.py)), as elements `[N] text «...»`. You choose the engine with
  «OCR engine» in the settings (`OCR_ENGINE` in the `.env`): `windows`, the default, is fast (0.2-0.5 s) but skips
  isolated digits and symbols; `rapidocr` (PaddleOCR PP-OCRv5, Apache 2.0) reads those too but takes 1-3 s;
- **elements without text** (icons, boxes, empty fields) with a classic detector, without training
  ([grillo/detect.py](../grillo/detect.py), 0.07 s), as `[N] icon` or `[N] box`.

All of them are clicked by number with the mouse. Before the click Grillo brings the window to the front and
checks that the element is still there. On the annotated screens of GroundCUA (87 apps) OCR alone finds 47% of the
elements; with the detector it reaches 95%. To know what the icons are, or to understand a screen, there is
`look_at_screen`: it sends the model the image of the window with the numbers drawn on it and a precise question.
The image leaves the PC for the service you chose. The password fields are covered first, here and in the reader's
descriptions, also those of the windows in front (a window in front that does not say what is in it is covered whole).
If the program does not say where they are, or its page is not ready yet, Grillo takes no image and says so: try again
after a moment. In a window that is only pixels, like a remote one, they cannot be recognized. To wait for an app to load or answer there is `wait_for`,
which returns at the first change. While it waits for the effect of an action in a remote app, Grillo looks only at
a light fingerprint of the pixels and runs OCR again only once, when the image has settled.

After two misses it reasons longer. After six in a row, after 16 steps on the same step of the plan or after 10
minutes, it stops and asks for help instead of insisting.


## Map of the apps

Grillo remembers the apps it uses ([grillo/memory.py](../grillo/memory.py)), in `memoria/<app>.json`, only on the
PC:
- **screens**: they are recognized by the stable elements (buttons, tabs, menus, fields, title), not by data such
  as emails, rows and numbers. The elements present in at least half of the visits form the core, and a screen is
  recognized when at least 55% of them are there. It also works for remote apps read with OCR, where the title
  never changes (e.g. «management program · ticket list»);
- **transitions**: from that screen, that action led there, with that effect and those outcomes. Of the texts
  typed and the fields filled in nothing is kept, only their length;
- **notes**: what the model understood about an app, saved with `annotate_app`.

At most 80 screens and 400 transitions per app: beyond that, the least used are forgotten.

At every step the model receives the «Where you are» section, for example: you are on «Inbox» in olk; the other
times, from here, «Chat» opened the panel and «Assistant» on the left led to «error». It is a hint, not a shortcut:
the Effect always checks. To make it forget an app, delete its file. You can turn the memory off in the settings,
«Remember app layouts» (`security.app_memory`).


## Long requests

When a request contains several actions («open the mail, ask for the summary, then open the management program and
enter the hours») Grillo first writes a plan with `create_plan`, then follows it one step at a time, marking each
step with `step_done` and its outcome. The updated plan is shown to it again at every step, old screen readings are
shortened and the limit of steps grows with the number of plan steps (up to 60). If it stops halfway, the plan stays
for 15 minutes: just say «go on».


## Quick decider

If the model describes the control in words instead of giving its number, `click` drops the candidates far from the
request and, if a doubt remains, asks a decider to choose among at most 20, with the option «none of these» too. You
choose it with the «Decider engine» setting (`DECIDER` in the `.env`):

- **`local`**. Where it runs: on the PC. Notes: the default ([grillo/local_decider.py](../grillo/local_decider.py)):
  a reranker, the screen text does not leave the PC. If it is not sure it answers «none» and the candidates go back
  to the brain. (`locale`, the 0.1.x name, still works.)
- **`llm`**. Where it runs: the chosen engine (see below). Notes: `DECIDER_PROVIDER` and `DECIDER_MODEL` to use one
  different from the brain.
- **`jev`**. Where it runs: TypeSafe cloud. Notes: the screen text leaves the PC: it needs the consent of whoever
  manages the data, and `TYPESAFE_API_KEY`.

The decider on the PC is `cross-encoder/mmarco-mMiniLMv2-L12-H384-v1` in ONNX int8 (Apache-2.0, 113 MB plus the
tokenizer, in `modelli\decisore`). For each candidate it scores the pair «goal, control», and chooses only if the
first reaches at least 0.5 and is ahead of the second by 0.1.

On the cases of `tools\bench_local_decider.py`, with the word rule in front:

- **rule only**. Cases decided on the PC (tuning): 30/72; (official): 15/20; wrong clicks: 0; time: under 1 ms
- **with mMiniLM**. Cases decided on the PC (tuning): 35/72; (official): 18/20; wrong clicks: 0; time: 73 ms
- **with bge-reranker-v2-m3**. Cases decided on the PC (tuning): 33/72; (official): 17/20; wrong clicks: 0; time:
  555 ms, dropped

`tools\bench_decider.py local llm jev` compares the engines on fake cases, without touching the screen.

Before the decider there is the word rule ([grillo/choice.py](../grillo/choice.py)).
- It is on by default: you turn it off in the settings (Smart features, «Choose the control to click locally, on the PC») or
  with `GRILLO_LOCAL_CHOICE=0` (or `GRILLO_SCELTA_LOCALE=0`).
- If only one candidate has all the words of the request, it chooses it at once. For example «Giulia's email about
  the quote», or «the Save button» for «Save (Ctrl+S)».
- When in doubt the decider decides, and it is also the only one that can answer «none of these».
- `tools\bench_choice.py` tests it without network.


## Engine (provider)

The brain, the vision and the decider speak OpenAI's «chat completions» API, so the service can be changed from the
settings (category «Assistant engines»; in development from the `.env`) without touching the code
(`grillo/provider.py`):

- **`openai`**. Service: OpenAI; key: `OPENAI_API_KEY`
- **`openrouter`**. Service: OpenRouter; key: `OPENROUTER_API_KEY`
- **`deepseek`**. Service: DeepSeek; key: `DEEPSEEK_API_KEY`
- **`groq`, `mistral`, `gemini`**. Service: the compatible endpoints of each service; key: `GROQ_API_KEY`...
- **`ollama`, `lmstudio`**. Service: a model on the PC; key: none
- **`compatible`**. Service: any other service: it needs `LLM_BASE_URL`; key: `LLM_API_KEY` (`compatibile`, the
  0.1.x name, still works, and so do the `COMPATIBILE_*` variables)

- Only with the APIs and their keys, not with subscriptions (for example ChatGPT or Codex with a subscription). For
  OpenAI you need an API key, service `openai`.
- The model is set with `LLM_MODEL`. In the first start wizard and in the settings you do not need to type it: when
  there are an address and a key, Grillo asks the service for the list of models (`GET /models`,
  `provider.find_models`) and puts it in the Model field. It removes embedding, voice and image models; it suggests
  the service's default, or the only model if there is only one.
- The model must be able to call tools; for `look_at_screen` it must read images. If the brain does not read them,
  set another engine for vision: `VISION_PROVIDER`, `VISION_MODEL`, `VISION_API_KEY`. The same goes for the decider
  with `DECIDER_`.
- Services do not all accept the same parameters (`reasoning_effort`, `max_tokens`): at the first refusal Grillo
  removes or renames the parameter and remembers it.
- The assistant answers in Grillo's language: the prompts are in English and end by asking for that language.
- The test suite is also used to try out a new engine: same tests, same thresholds.
- With a cloud engine, the screen text and the images leave the PC.
