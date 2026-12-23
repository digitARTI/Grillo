**English** · [Italiano](README.it.md)

<div align="center">
  <img src="docs/immagini/grillo.png" alt="Grillo's icon, a green sphere" width="112" />

  <h1>Grillo</h1>

  <p><strong>Screen reader and voice assistant for Windows, in a single application.</strong><br>
  Free software, made for blind and low-vision people.</p>

[![Latest version on GitHub](https://img.shields.io/github/v/release/digitARTI/Grillo?label=version&color=2e7d32)](https://github.com/digitARTI/Grillo/releases/latest) [![License GPL-3.0 or later](https://img.shields.io/badge/license-GPL--3.0-blue)](LICENSE) [![Works on Windows 10 and 11](https://img.shields.io/badge/Windows-10%20%7C%2011-0078D4)](#what-you-need) [![Written in Python 3.12](https://img.shields.io/badge/Python-3.12-3776AB)](requirements.txt)

**[Download Grillo](https://github.com/digitARTI/Grillo/releases/latest)** · [Documentation](#documentation) · [Contributing](CONTRIBUTING.md)

  <p><img src="https://raw.githubusercontent.com/digitARTI/Grillo/glancecard/glancecard/Grillo.svg" width="880" alt="Grillo at a glance, updated every day: commits of the last 30 days, releases, stars, issues and pull requests, a year of commits, the rhythm of the week, the languages, the latest commits and releases, who contributed." /><br>
  <sub>Card made with <a href="https://github.com/gfazioli/glancecard">glancecard</a> · updated every day</sub></p>

</div>

> [!NOTE]
> Grillo is in development (version 0.2.19) and is tested by its author and, in real use,
> by the editorial team of Radio Risorse. The installer is not signed yet.
> More tests by people who use a screen reader every day are the most useful contribution.

### At a glance

| | |
|---|---|
| **System** | Windows 10 and 11; installs for all the users, or only for you without administrator rights |
| **Languages** | English and Italian |
| **Code** | Python 3.12, Qt interface (PySide6) |
| **Accessibility** | UI Automation, Windows OCR and RapidOCR |
| **Voice** | the Windows voices; Piper and Kokoro on the PC, downloaded when you choose them |
| **Transcription** | faster-whisper, on the PC, downloaded with the assistant |
| **Assistant** | services compatible with OpenAI, or Ollama and LM Studio on the PC |
| **Braille** | HID displays, others being tested |
| **License** | GPL-3.0 or later |

### Try it

1. Download the installer from the [releases page](https://github.com/digitARTI/Grillo/releases/latest) and open it.
2. The installer is not signed yet, so Windows may warn you: see [Installation](#installation) for what to do.
3. Start Grillo from anywhere with **Ctrl+Alt+G**.
4. Grillo key (Insert or Caps Lock) + 1: the list of the reader's commands.

## What it does

The **screen reader** says where you are as you move with the keyboard: windows, buttons, fields, web pages. It
says what changes after a key and echoes letters and words as you type. Its commands follow NVDA's where NVDA has
one.

The **voice assistant** does things on the PC when you ask it aloud: opening programs and folders, reading and
clicking the controls of a window, typing text, searching for files, setting a timer, describing the screen. A risky
action, like sending a message or shutting down the PC, is always announced and waits for a spoken confirmation.

The reader and the assistant are in the same application and have a single voice: if the reader has to say
something while the assistant is speaking, the answer stops and then goes on.

## Project status

Grillo is made for Windows 10 and 11; on macOS there is a [preview](docs/macos.md). It is used and tested by its author, and tested in real use by
the editorial team of Radio Risorse, in Italy, who are all blind and work with a screen reader every day. Grillo speaks and writes English and
Italian: it follows the Windows display language (Italian if Windows is in Italian, English otherwise), and you can
choose the language in the settings. The documentation is in English, and the user guide is also
[in Italian](docs/it/lettore.md). An open project needs tests by people who really use a screen reader every day:
every report is welcome (see «Contributing»).

## What you need

- Windows 10 or 11, with a microphone if you want to talk to the assistant.
- Python 3.12, if you install from the source code.
- For the assistant, an API key of a service compatible with OpenAI (OpenAI, OpenRouter, DeepSeek, Groq, Mistral,
  Gemini, another compatible service) or a model on your own PC with Ollama or LM Studio. The reader works without
  keys and without network too.

## Installation

When there is a release, the normal way is to download the installer from the
[releases page](https://github.com/digitARTI/Grillo/releases) and open it. It uses the standard Windows pages, in
English or Italian, and installs in one of two ways:

- **If your Windows account is an administrator,** Windows asks for permission and Grillo installs for all the users, in
  `Program Files`. Only this way can it read the apps started as administrator. This install adds to the PC a trusted
  root certificate, made there and different on every PC, that Windows needs to give Grillo that permission. Its private
  key is deleted right after use, so nothing else can be signed with it, and uninstalling Grillo removes it
  ([details](docs/installer.md#the-all-users-install)).
- **If you answer No, or your account is not an administrator,** Grillo installs only for you, without administrator
  rights and without the certificate.

The installer **is not digitally signed yet** (see [CODE_SIGNING_POLICY.md](CODE_SIGNING_POLICY.md)): its name is
`Grillo-Setup-X.Y.Z-unsigned.exe`, and Windows, or the antivirus, may warn you. What to do, from the keyboard:

- After the download select the file, press Alt and Enter, Tab to the «Unblock» check box, press Space and then Enter.
  This way Windows no longer treats it as a file from the internet.
- If «Windows protected your PC» still appears, press Tab until «More info» and Enter, then Tab until «Run anyway» and
  Enter.
- To check that the file is the right one, compare the SHA-256 fingerprint written in the release notes (and in the
  `.sha256` file next to it) with that of the file: `certutil -hashfile Grillo-Setup-X.Y.Z-unsigned.exe SHA256`.

These steps have not been tested with a screen reader yet.

### Voices and the assistant

The installer has no voices and no models of its own: Grillo speaks with the voices of Windows from the first start,
even without internet.

- At a first install, the first window asks which voice Grillo speaks with. It lists the voices found in Windows: the
  up and down arrows choose one, and each says its name. Enter goes on.
- The options page has three check boxes, all off: «Add the voice assistant» (it downloads about 760 MB), «Piper voice
  for the assistant» (about 63 MB) and «Kokoro voice for the assistant» (about 354 MB). You can check the assistant
  alone. Checking a voice checks the assistant too.
- What you check is downloaded at the first start, in the background. Grillo says how many megabytes, and tells you
  when everything is ready. Without internet it tries again later, and the reader works anyway.
- The voice question and the check boxes appear only at a first install. Later you change them in the settings or in
  the guided setup, and the Grillo menu has «Download the missing models».

On Windows Grillo never downloads a model you did not ask for. More in
[docs/installer.md](docs/installer.md#voices-and-models-on-request).

### On a Mac (preview)

Open Terminal, paste this line and press Return:

```
curl -fsSL https://github.com/digitARTI/Grillo/releases/latest/download/install-grillo.sh | bash
```

It works with the releases after 0.2.19. The app is not signed by Apple. Read [Grillo on macOS](docs/macos.md) first: the
permissions are turned on by hand, and not everything of Windows is there.

### From the source code

From the command prompt, in Grillo's folder:

```
py -3.12 -m venv .venv
.venv\Scripts\python -m pip install -r requirements-windows.lock
.venv\Scripts\python -m avvio
```

Grillo starts with a Windows voice. When you turn on the assistant, in the guided setup or in the settings, Grillo
downloads into `modelli\` what it needs: the Whisper transcription model, the classifier of spoken commands and the
decider, about 760 MB, and the Piper or Kokoro voice if you choose one.

To make a package to install on other PCs, without internet, see [docs/development.md](docs/development.md).

## First start

At the first start a guided setup begins, which you use with the keyboard alone. It asks for the voice, if the installer
did not, and the speed. Then it asks whether you want the assistant: the check box says how many megabytes it downloads.
If you check it, it also asks for the service, the address and the key. Grillo finds the list of the service's models by
itself. The key does not go in any file: it stays in the Windows Credential Manager, in the user's profile.

To open the settings at any time: Grillo key + N, then «Settings».

To start Grillo when it is off: **Ctrl+Alt+G**, from anywhere (like Ctrl+Alt+N for NVDA). The key is there after
installing, with the installer or with «Install Grillo.cmd»; there is also a «Grillo» icon on the desktop. If Grillo
is already open, the key does not open another one.

## Main commands

The **Grillo key** is Insert or Caps Lock (in the settings, also the Applications key or Scroll Lock), and you hold
it down together with the letter. Pressed twice in a row, it does its normal job.

- Grillo key + V, held down: you talk to the assistant while you hold it. With «Grillo+V opens a conversation» in the
  settings (off by default, new) you press it once and talk freely: [docs/assistant.md](docs/assistant.md#the-conversation).
- Grillo key + G: you type a question to the assistant.
- Grillo key + D: describes the screen. Grillo key + R: summarizes it.
- Grillo key + H: repeats the last answer.
- Grillo key + U: checks for a new version and installs it.
- Grillo key + Esc: stops the assistant's work.
- Grillo key + N: the Grillo menu.
- Grillo key + Alt + arrow keys: the rotor, to turn between headings, links, speed and more (also on the touchpad
  with Grillo + Shift + T). See [docs/reader.md](docs/reader.md#rotor).
- Grillo key + 1: the list of the reader's commands.
- Grillo key + Q, twice: closes Grillo.
- Ctrl, or any other key: silences the voice.
- Confirmations: Y confirms, N or Esc cancels.

All the commands, divided by topic, are in the «Keyboard commands» window (Grillo key + 1, or from the Grillo menu),
where you can also change the keys, and in [docs/reader.md](docs/reader.md#start-and-commands), with the keys for web
pages, screen review and the touchpad gestures.

## Privacy

- Screen reading, voice transcription, speech synthesis and the choice of clicks run only on the PC. Audio never
  leaves it.
- If you use an online service as the brain, that service receives the questions, the text of the window the
  assistant is using and, only when needed, an image of the window. With Ollama or LM Studio nothing leaves.
- Grillo remembers the apps it uses in `memoria\`, only on the PC and without the texts typed.
- The logs keep the length of your texts, not the texts, unless you turn that on to look for a fault. See
  [docs/configuration.md](docs/configuration.md#logs).
- **Updates.** Once a day Grillo asks GitHub whether there is a new version: an anonymous request to `api.github.com`,
  with only the program name and the version. It is the first network request Grillo makes without you asking. It
  installs nothing unless you want it, and it can be turned off in the settings (Updates category) or in the guided
  setup. See [docs/updates.md](docs/updates.md).
- **Voices and models.** On Windows Grillo downloads them only when you ask: from Hugging Face (`huggingface.co`), and
  the Kokoro voice from GitHub. Each file is checked against its size and SHA-256 before it is used, except the Whisper
  base and medium models, which faster-whisper downloads by itself when you choose them.
  If you choose RapidOCR instead of the Windows OCR, its library downloads its models at first use from ModelScope
  (`www.modelscope.cn`, a server in China) and checks their SHA-256.

## If you already use another screen reader

NVDA, JAWS and Narrator use Insert and, sometimes, Caps Lock, the same keys as Grillo. With two readers on, the
voices overlap and the keys may be taken by only one of the two. Keep one reader on at a time, or choose for Grillo
a single key (Insert or Caps Lock) different from the other reader's, or the Applications key or Scroll Lock, which
the other readers do not use: settings, Keyboard category, Grillo key. Grillo warns you aloud at start if it finds
another reader already open.

## Known limits

- It does not read the lock screen or the sign-in screen. It reads apps started as administrator, and the Windows
  permission prompt (User Account Control), only with the all-users install
  ([docs/reader.md](docs/reader.md#windows-prompts-user-account-control)).
- Some apps do not describe to Windows what happens and talk directly to NVDA or JAWS (Sonarpad, for example).
  Grillo receives those messages and reads them: it is a new feature, not yet tested with real NVDA and JAWS open
  together with Grillo. Details and limits in
  [docs/reader.md](docs/reader.md#apps-that-talk-only-to-nvda-or-jaws).
- The braille display was tried with a real one on an earlier version. The other tests are automatic: with the displays of the HID standard, and experimentally with
  the Help Tech, Eurobraille, Baum and Brailliant ones. See [docs/reader.md](docs/reader.md#braille-display).
- In apps in a remote session and in those drawn by hand it uses Windows OCR: it reads the text but does not know the
  type of the controls.
- With an online brain, quality and cost depend on the service chosen.

## Documentation

- [Frequently asked questions](docs/faq.md): other screen readers, the unsigned installer, privacy, services, disk
  space, uninstalling, languages, braille, reporting a problem.
- [Safety and testing](docs/safety-and-testing.md): what Grillo installs, what leaves the PC, what has been tried.
- [The screen reader](docs/reader.md): commands, voice, web pages, screen review, braille display.
- [The assistant and the whole application](docs/assistant.md): how the processes work together, tools,
  confirmations, supported services.
- [Configuration and logs](docs/configuration.md): settings, language, keys, administrator policies, log files.
- [Updates from the releases](docs/updates.md): how they work and how they are checked.
- [Accessibility: status and work to do](docs/accessibility.md): what has been checked and what is missing.
- [Development, package and tests](docs/development.md): building the package, test benches, display firmware.
- [The signed installer](docs/installer.md): how the installer is built and signed.
- [Publishing a release](docs/releasing.md): the steps, urgent fixes, the signing keys.
- [Security](SECURITY.md): how to report a problem in private.
- [Compatibility contracts](docs/compat-contracts.md): the names that stay on disk from Grillo 0.1.x, and what
  happens to each one.
- [Grillo on macOS](docs/macos.md): a preview, installed as an app with one command or run from the source code.
- The user guide in Italian: [docs/it](docs/it/lettore.md).

## Contributing

Read [CONTRIBUTING.md](CONTRIBUTING.md). In short: every feature must be usable with the keyboard alone and must say
aloud what happens.

## License

Grillo is free software, distributed under the GNU General Public License version 3 or later. The text is in the
[LICENSE](LICENSE) file. The licenses of the libraries, voices and models Grillo uses are listed in
[THIRD_PARTY.md](THIRD_PARTY.md).

---

<p align="center">
  <a href="https://digitarti.github.io">
    <picture>
      <source media="(prefers-color-scheme: dark)" srcset="https://digitarti.github.io/assets/brand/logo-orizzontale-negativo.svg" />
      <img src="https://digitarti.github.io/assets/brand/logo-orizzontale.svg" alt="digitARTI" width="150" />
    </picture>
  </a>
  <br>
  <sub>A digitARTI project</sub>
</p>
