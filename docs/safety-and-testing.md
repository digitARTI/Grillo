# Safety and testing

What Grillo can see and do on your PC, what it installs, what leaves the PC, and what has and has not been tried. Read it
before installing. Checked against version 0.2.12. Back to the [README](../README.md).

## In short

- Grillo is early software. Keep the screen reader you rely on installed.
- A screen reader has to see the screen and receive every key you press, and Grillo does. It does not send them anywhere
  by itself.
- The reader works without internet, without an account and without the assistant.
- The installer is not signed, and no outside expert has reviewed the security of the code.

## What it installs

| | Only for you | For all the users |
|---|---|---|
| **Who can** | Any account | An administrator account, after the Windows prompt |
| **Where** | Your profile | `Program Files\Grillo` |
| **Certificate** | None | A root certificate created on your PC |
| **System task** | None | One, for the updates, that runs as SYSTEM |
| **Reads apps started as administrator and the Windows permission prompt** | No | Yes |

The installer proposes the second way when your account is an administrator. To install only for you, answer No to the
Windows prompt: the installation goes on without those permissions.

**Why a root certificate.** Windows lets a program read the apps started as administrator only if it is signed by someone
the PC trusts. The installer creates a certificate that exists only on that PC, signs one Grillo program with it and
deletes the private key, so nothing else can be signed with it. The uninstaller removes the certificate. The steps, and how
to see it or remove it, are in [installer.md](installer.md#the-all-users-install).

## What leaves the PC

| When | What | Where |
|---|---|---|
| Once a day; you can turn it off | The question whether there is a new version, with the program name and version | GitHub |
| When you ask for a voice or a model | The download | Hugging Face or GitHub; ModelScope, in China, only for RapidOCR |
| When you use the assistant with an online service | Your question, the text of the window it is using and, when needed, an image of it with the password fields covered (not those of a remote app, which cannot be recognized) | The service you chose |
| Only if you choose JEV as the decider and enter its key | Text of the window, to choose which control to click | TypeSafe |
| When you ask the assistant for a web search | The words of the search, in your browser | The search engine |

Your voice is transcribed on the PC: the audio does not leave it. With the assistant on Ollama or LM Studio on your PC, the
questions and the texts of the windows stay there too.

The keys of the services are in the Windows Credential Manager. The logs stay on the PC and hold the length of your
texts, not the texts, unless you turn that on to look for a fault. An error can still quote a piece of the data that caused
it, so reread a log before sending it ([configuration.md](configuration.md#logs)).

## What the assistant can do

The assistant is optional. It can open programs, type, click and, after a confirmation, run PowerShell commands (on
the Mac shell commands, in a [sandbox](macos.md#shell-commands)), which you can turn off in the settings. It asks before sending, deleting, paying, installing, closing programs or shutting down.

**The confirmations do not catch everything.** A button whose name says something harmless does not ask, and a text on a page or in an email can
deceive a model. Listen to what a confirmation says before answering yes, and do not leave the assistant alone on accounts
that matter. The whole list is in [assistant.md](assistant.md#what-it-can-do).

## What has been tried

| | Status |
|---|---|
| **Windows 10** | Used by the author; installing, updating and uninstalling tried on a real PC |
| **Windows 11** | Tried on a real PC with earlier versions; the current one not yet |
| **Windows permission prompt** | Tried on Windows 10, in Italian |
| **Braille displays** | Tried with a real display, on an earlier version; the model was not noted. For the other models there are only automatic tests |
| **Antivirus programs other than Microsoft Defender** | Not tried |
| **People who use a screen reader every day** | Tested in real use by the editorial team of Radio Risorse, in Italy: they are all blind, and run the radio and their daily activities with a screen reader. More testers are the help we need most |

There are more than 2,500 automatic tests. They are run on Windows and on a Mac before a release, on the author's own
computers: the ones on GitHub are turned off at the moment. What has not been tried in a version is written in its
[release notes](https://github.com/digitARTI/Grillo/releases).

## Who makes it, and how to check

Grillo is made by one person, digitARTI. The releases are built on the author's computers, not by GitHub. Updates carry
an Ed25519 signature that Grillo checks before installing them ([updates.md](updates.md#security)). That signature proves
who published the update; it does not prove that the code has no faults.

The code is written with the help of AI tools, as the history shows. The choices and the responsibility for every release
are the author's.

You can check for yourself:

- the code and its whole history are [public](https://github.com/digitARTI/Grillo), and you can start the reader
  [from the source code](../README.md#installation);
- the SHA-256 of the installer is in the notes of each release;
- to remove everything, choose «Uninstall Grillo» in the Start menu and answer Yes when it asks about your data.

If you find a security problem, follow [SECURITY.md](../SECURITY.md).
