# Accessibility: status and work to do

Grillo is made for people who cannot see. Before publication all the code was read again with this in mind, part by
part: Qt windows, overlay, installer, reader, voice, assistant, start files. This document says what was fixed and
what is left to do. Back to the [README](../README.md).

The review was done by reading the code, not with a real screen reader. It must be confirmed on Windows with NVDA,
Narrator and Accessibility Insights. Whoever does it can write the results in an issue: it is the most useful
contribution there is.

## Fixed before publication

- The buttons of the installer are reached with Tab and activated with Enter and Space. The focus starts on
  «Install». Esc cancels.
- Every button has an accessible name, including those with only an icon.
- The installer speaks with the Windows voice, because Grillo is not running yet: opening, progress every quarter,
  final outcome. The window title changes when the work is done.
- The progress bar is a real bar, with a name and a value.
- The installer's errors are in plain words, with the file where the details are.
- Every page of the guided setup has a text that can be reached with Tab, read together with the title.
- Spoken error messages without technical text: microphone, transcription, start of the assistant.
- If Grillo's keyboard does not start, the greeting says so.
- The spoken confirmation (Y or N) is said even with the voice off.
- Mnemonic conflicts (Alt + letter) in the dictionary and in the guided setup.
- «Remove», «Copy all» and resetting a key say what happened. «Clear the history» asks for confirmation.
- The «Write to Grillo» field of the overlay has a name. «Install Grillo.cmd» and `avvia.bat` say what they do and
  do not close silently if something is missing.

## Fixed after publication

- **Grillo key.** Two choices that NVDA, JAWS and Narrator do not use: the Applications key and Scroll Lock. The
  guided setup says so. Grillo checks every 30 seconds whether another screen reader has been opened, and says so
  once.
- **Silent voice.** If the voice or the audio output does not start, or the reader does not start at all, Grillo
  plays three low tones, which do not depend on speech synthesis.
- **Volume.** The keys no longer go down to zero (minimum 10).
- **Spoken confirmation.** A wrong key repeats the whole question. If the time runs out, Grillo says «Time is up, I
  did nothing».
- **Windows without Grillo's reader.** The outcomes (model search, dictionary saved and the like) are also announced
  as a Qt accessibility event, so whoever uses NVDA or Narrator hears them. With Qt versions older than 6.8 the
  description of the changing control is used. Not tested with a real screen reader.
- **Language.** Grillo speaks English and Italian, chosen from the Windows display language or in the settings. The
  messages are short and spoken, in the user's language. Errors are in plain language, without exception names or
  technical paths; the details go to the log, in English.

## Still to do, most important first

1. **Living with another screen reader.** There is no mode yet that takes away Grillo's voice or keys when NVDA,
   JAWS or Narrator are on: today Grillo says so and that is all. To be tested on Windows with the three readers,
   with the Applications key and with Scroll Lock (many laptops lack them).
2. **Overlay.** Its buttons stay without focus on purpose (it must not steal the foreground), so they can be used
   only with Grillo's keys. The text of the answer is drawn by hand and is not exposed to other screen readers.
   Contrast of the secondary text, Windows high contrast and enlarged text are not handled.
3. **Confirmation request with the overlay off.** It must be checked that the reader always says it aloud. The
   reminders halfway through the 30 seconds are missing.
4. **Long silences.** During tools and model loading there is no voice and no periodic sound. The first download of
   the models is not announced.
5. **Network errors.** «My brain is not answering» covers no network, a refused key and a service error: they must be
   told apart.
6. **Voice.** Pause and resume, repeating the reader's last sentence and changing voice from the keyboard are
   missing. Text in another language is read with the voice of Grillo's language.
7. **Settings.** The state of the key («set», «not set») is in a text that screen readers do not read. Changing the
   service with the arrow keys starts a network search for every arrow. The dictionary drops its changes on closing
   without asking.
8. **Check marks.** «Pause voice» and «Show the overlay» in the menu do not show their state.
