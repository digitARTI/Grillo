# Frequently asked questions

Short answers, each with the document of this repository it comes from. Back to the [README](../README.md).

## How is Grillo different from NVDA or Narrator? Can I keep using them?

Grillo is a screen reader and a voice assistant in a single application, with one voice: the assistant opens
programs, reads and clicks controls, types and describes the screen when you ask aloud
([README](../README.md#what-it-does)). Its reader commands follow NVDA's where NVDA has one
([docs/reader.md](reader.md#start-and-commands)).

You can keep NVDA, JAWS or Narrator installed, but keep one reader on at a time: they use the same keys (Insert,
Caps Lock) and the voices overlap. Otherwise give Grillo a different key, such as the Applications key or Scroll
Lock. Grillo warns you at start if another reader is already open
([README](../README.md#if-you-already-use-another-screen-reader)). If NVDA or JAWS are open, Grillo leaves to them the
messages that apps send to those readers ([docs/reader.md](reader.md#apps-that-talk-only-to-nvda-or-jaws)).

## Why is the installer not signed? How do I check it is the right file?

The request for free signing to the SignPath Foundation was not accepted, because the project is new and has little
public reputation yet. It will be made again when there is a history of releases and users. The signing flow is
already in the release workflow and turns on by itself
([CODE_SIGNING_POLICY.md](../CODE_SIGNING_POLICY.md)).

To check the file, compare the SHA-256 written in the release notes, and in the `.sha256` file next to the
installer, with the one of the file you downloaded:
`certutil -hashfile Grillo-Setup-X.Y.Z-unsigned.exe SHA256`. The README also explains, from the keyboard, how to get
past the Windows warning ([README](../README.md#installation)).

## Are updates safe if the installer is not signed?

Most updates are only Grillo's code, in a zip without executable programs. Sometimes a new version needs the full
installer: then Grillo asks first, downloads it, and opens it only when you press Grillo plus U again. Both come with a
manifest signed with Ed25519, whose key stays on the maintainer's computer; Grillo checks that signature, then the
SHA-256 and the size of the file, before installing or opening anything ([docs/updates.md](updates.md#how-it-works),
[CODE_SIGNING_POLICY.md](../CODE_SIGNING_POLICY.md#code-only-updates)).

## What leaves my PC?

Screen reading, voice transcription, speech synthesis and the choice of clicks run only on the PC, and audio never
leaves it. With an online service as the assistant's brain, that service receives your questions, the text of the
window the assistant is using and, only when needed, an image of the window. With Ollama or LM Studio nothing leaves
([README](../README.md#privacy), [docs/assistant.md](assistant.md#engine-provider)).

On Windows voices and models are downloaded only when you ask for them, from Hugging Face, and the Kokoro voice from
GitHub ([docs/installer.md](installer.md#voices-and-models-on-request)); on the Mac the assistant still downloads its
models by itself the first time it needs them. The only request Grillo makes without you asking is
the daily check for a new version: an anonymous request to `api.github.com`, which you can turn off in the settings
([docs/updates.md](updates.md), [docs/configuration.md](configuration.md#updates)). Service keys stay in the Windows
Credential Manager, not in a file ([README](../README.md#first-start)).

## Which assistant services are supported?

Any service that speaks OpenAI's «chat completions» API: OpenAI, OpenRouter, DeepSeek, Groq, Mistral, Gemini, any
other compatible address, and models on your own PC with Ollama or LM Studio. You need an API key, not a chat
subscription such as ChatGPT Plus. The model must be able to call tools, and to read images for describing the
screen ([docs/assistant.md](assistant.md#engine-provider)). The reader works without any key and without network
([README](../README.md#what-you-need)).

## How much disk space does it take?

The installer is about 195 MB: it has Python and the libraries, and no models
([docs/installer.md](installer.md#how-it-works)). Grillo speaks with the voices of Windows, which are already on the PC.

What you add is downloaded only when you ask, and takes room too
([docs/assistant.md](assistant.md#the-assistants-models)):
- the assistant: about 760 MB (the Whisper transcription model, the classifier of spoken commands and the decider);
- a Piper voice: about 63 MB;
- the Kokoro voice: about 354 MB.

On a PC with more accounts and the all-users install, each account that turns on the assistant downloads its own
models. Updates do not download the whole package again, only the code ([docs/updates.md](updates.md#why)).

## How do I uninstall it?

From the Start menu, «Uninstall Grillo» («Disinstalla Grillo» in Italian). It removes the program folder and asks
whether to remove also your settings, the memory of the apps and the keys in the Credential Manager; the default
answer is «No», so a reinstall keeps them. The uninstaller says each step aloud with a Windows voice when no screen
reader is open. Without questions: `unins000.exe /VERYSILENT /CLEANDATA=yes`
([docs/installer.md](installer.md#how-it-works)).

## Which languages does it speak?

English and Italian. By default Grillo follows the Windows display language: Italian if Windows is in Italian, English
otherwise. You can choose it in the settings, General category; the change applies at the next start. The language
also chooses the default voices, the braille table, the transcription language and the words of the spoken commands
([docs/configuration.md](configuration.md#language)). The user guide is also in Italian
([docs/it](it/lettore.md)).

## Does it work with a braille display?

Yes, for what it says: the focused element, the line with the cursor, web pages, answers and notices. Over USB it
finds the displays of the HID braille standard, and has drivers for Help Tech, Eurobraille, Baum and HumanWare
Brailliant; over Bluetooth after pairing once in Windows; through BRLTTY for other displays. The manufacturer drivers
and BRLTTY are experimental: they are tested only automatically, not yet with a real display
([docs/reader.md](reader.md#braille-display), [README](../README.md#known-limits)).

## Can it read apps started as administrator, the lock screen and the permission prompt?

Apps started as administrator: only with the all-users install, on an administrator account (it needs `uiAccess`:
[docs/reader.md](reader.md#apps-started-as-administrator)). The Windows permission prompt (User Account Control): yes,
with the all-users install; whoever installed for all the users before this version must run the installer again
([docs/reader.md](reader.md#windows-prompts-user-account-control)). The lock screen and the sign-in screen: not yet, it
is the next project. With an administrator window in
the foreground, some touchpad features do not work there either ([docs/reader.md](reader.md#the-rotor-on-the-touchpad)).

## How do I report a problem?

Go where the problem is and press Grillo+Shift+N (on Windows from the version after 0.2.21, on the Mac from the one
after 0.2.22). Grillo saves on the Desktop a text file with what it knows of that program, and puts it in the clipboard:
open the chat and press Control+V (Command+V on the Mac). If the problem shows only while you do something, press the same key twice in a row: Grillo records, you do
again what does not work, and another press ends it (it ends by itself after five minutes). Both are also in the Grillo
menu (Grillo+N), for the window you were using before the menu.

What is in the file, in plain English: the versions of Grillo, Windows or macOS and the program, the settings (the keys only
say whether they are set, an audio device only whether you chose one, an address only its site, and what Grillo does
not recognize only how long it is), the state of Grillo's processes, the last lines of the logs, the element with
focus and the list of the elements of the window, with their type and only the length of their texts; in a recording
also the windows you went through, the events the system sent and the names of the Grillo commands you used. What is not
in it: what is on the screen, what Grillo said, the keys you press, passwords, your user name, the name of the computer, and
the names of your files and folders (of a path only the extension stays).

Two exceptions. If you turned on «Write the texts in the logs» ([docs/configuration.md](configuration.md#logs)),
Grillo warns you, and the file says so at the top; of the logs of the versions up to 0.2.21, which did not say whether
they hold texts, the lines are left out. And an error in the logs can quote a piece of the data that caused it: Grillo
takes out paths, addresses, keys and emails, but it cannot recognize every text. Nothing is sent by itself: have a
look at the file before sending it. If Grillo runs as administrator and your Desktop is a link to another folder, the
file goes to Documents; a link higher up, in the path of the Desktop, is not noticed.

On the Mac the file also says the processor, which permissions of macOS are given or missing and whether VoiceOver is on.
The name of the Mac («Anna's MacBook») and your name in those of your devices are taken out too. The first time, macOS
may ask whether the program you start Grillo from can use the Desktop: Grillo does not wait for the answer. After three
seconds it saves in Documents and, if it cannot even there, in Grillo's `segnalazioni` folder, and says where. If you close
Grillo while macOS is asking, the file goes in the `segnalazioni` folder, and Grillo says so the next time it starts. If your Desktop and Documents
are in iCloud Drive (System Settings, your name, iCloud), macOS uploads the file to your iCloud too, like everything else there.

Send it with an issue on <https://github.com/digitARTI/Grillo/issues>, which everyone can read, describing what you
did, what you heard and what you expected ([CONTRIBUTING.md](../CONTRIBUTING.md#how-to-propose-a-change)). If
Grillo does not start, the logs are in the `logs\` folder of the installation, in plain English. For a longer
look at an app Grillo cannot read there is also `tools\diagnosi.bat` ([docs/reader.md](reader.md#start-and-commands)).
Reports from people who use a screen reader every day are the most useful ([README](../README.md#project-status)).
