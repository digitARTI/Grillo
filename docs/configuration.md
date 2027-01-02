# Configuration and logs

Settings, service keys and log files. Back to the [README](../README.md).

## Configuration

The settings of the reader and the assistant have a single schema, in `grillo/settings.py`: for each one its
type, default, limits, label and help. A value comes, from the strongest to the weakest, from:

1. the policies locked by the administrator (`"locked"` in `policies.json`);
2. the environment variables and, in development, the `.env` (template in `.env.example`);
3. the user's file, `%APPDATA%\Grillo\settings.json`;
4. the default policies (`"defaults"` in `policies.json`);
5. the schema default.

`policies.json` sits next to the program (the package's policies) and in `%PROGRAMDATA%\Grillo\` (the machine's,
which win):

```json
{"defaults": {"reader.rate": 5}, "locked": {"engines.brain.service": "openai"}}
```

On Windows the machine's files count **only if an administrator put them there**: the folder
`%PROGRAMDATA%\Grillo` and each file must belong to SYSTEM or to the Administrators group, and nobody else may change
the file or replace what is in the folder. A file made by a standard user (in `%PROGRAMDATA%` anyone can create
files and folders) is ignored, and the log and the diagnostics say why. A folder made by hand by an administrator,
with the rights it inherits from `%PROGRAMDATA%`, is fine. If the owner is an administrator's own account instead of
the group (some domain policies do this), give the file and the folder to the group:
`icacls "%PROGRAMDATA%\Grillo" /setowner *S-1-5-32-544 /T`. If the folder was already there, made by a user, delete
it and make it again as an administrator. While another program holds the file open so that nobody can read it,
Grillo uses the last copy it read, kept in the user's profile (`%LOCALAPPDATA%\Grillo\criteri-macchina.json`).

**The names of 0.1.x still work, forever**, in policies: at the same level (next to the program, or in
`%PROGRAMDATA%\Grillo\`) **both** files count, `policies.json` and `criteri.json`, if they are there. A lock or a
default from either one counts; where they say different things about the same setting, `criteri.json` wins (the
file the administrator already had), and the log and the diagnostics report it. So a new `policies.json`, even an
empty one, never removes a lock: in `%PROGRAMDATA%` any user can create files. Both files accept the sections
`predefinite`/`bloccate` and the Italian keys and values (`"bloccate": {"lettore.velocita": 5}`). If the same file
has the Italian key and the English one, the English one wins. Whoever manages PCs with Grillo 0.1.x and PCs with
this version keeps `criteri.json` with the Italian names, which every version reads: 0.1.x does not know the English
names (it reports them as unknown settings). The table of old and new names is in
[compat-contracts.md](compat-contracts.md), section 7.A.

The service **keys** do not go in files: they are in the Windows Credential Manager. Those that already existed in
0.1.x keep their name forever, `Grillo:<setting of 0.1.x>` (for example `Grillo:servizi.openai.chiave` for
`services.openai.key`), so that a version put back after a rollback finds them too. The environment variables
(`OPENAI_API_KEY`...) work for them as well.

In development (there is a `.git` next to the code) the `.env` works as always. In the installed package the `.env`
is imported at the first start, and again if it changes (an update): the values go to the user's file, the keys to
the credentials. The import **only fills what the user has not set**: a setting already in the user's file, or a
key already in the credentials, stays as it is, so an update never undoes the user's choices. An empty variable
(`KOKORO_VOICE=`) is not imported: the setting keeps its default, which for the voices is the voice of Grillo's
language. After that the `.env` is no longer read. `--import-env`, run by hand, replaces the values that are
already there. The variable names of 0.1.x work too (`LETTORE_VELOCITA`,
`COMPATIBILE_API_KEY`, `GRILLO_SCELTA_LOCALE`...): if both the new name and the old one are there, the new one wins.
`GRILLO_SETTINGS` and `GRILLO_POLICIES` (or `GRILLO_IMPOSTAZIONI` and `GRILLO_CRITERI`) point to another file, or to
none with `none` (or `nessuno`).

```
.venv\Scripts\python -m grillo.settings                 values, where they come from, problems
.venv\Scripts\python -m grillo.settings --schema        the whole schema in a table
.venv\Scripts\python -m grillo.settings --import-env    imports the .env (in development too)
.venv\Scripts\python tools\check_settings.py            the tests (no keys, no network)
```

### Voices and the assistant on Windows

On Windows the package has no models, so two defaults are not those of the Mac, and the assistant is off on
both:
- `reader.engine`: `onecore` on Windows (the Windows voices), `piper` on the Mac;
- `assistant.voice_engine`: `reader` on Windows (the reader's engine and voice, a custom SAPI5 too), `kokoro` on the
  Mac;
- `general.start_assistant`: off on Windows and on the Mac (on the Mac it was on up to 0.2.22).

They apply to whoever installs from the zip and to the other accounts of the PC too. At the first start the installer's
choices become settings of the account that installed, and win over the values left by an older install
([installer.md](installer.md#voices-and-models-on-request)). Whoever already had Grillo keeps the defaults of before
for what is on the disk: `general.old_defaults_kept` (advanced) says this was done, once per account. On the Mac the
same mark covers the assistant alone: it stays on for whoever finished the guided setup, or ran the assistant, before
this version without choosing. The package's
`.env` names no voice engine (`TTS_BACKEND`, `READER_ENGINE` and their old names): imported, they would become
choices of the user.

A setting that needs a download (the assistant, a Piper or Kokoro voice) is a request only when the person makes it:
in the window, which asks first with the megabytes, or in the guided setup. **A value set by the machine policies is
not a request**: if `general.start_assistant` is on in `policies.json`, each account confirms the download with
«Download the missing models…» in the Grillo menu, and Grillo says at start what is missing.

### Language

Grillo speaks and writes English and Italian. The setting `general.language` (General category, «Grillo language»)
is `auto`, `en` or `it`:

- `auto` (the default): Italian if the Windows display language is Italian, English for any other language;
- `en` or `it`: always that language.

The change applies the next time Grillo starts. The language also chooses the default voices, the braille table,
the language Whisper transcribes and the words of the spoken commands. An administrator can fix it with the
policies (`{"locked": {"general.language": "it"}}`). For development and tests, the environment variable
`GRILLO_LANGUAGE` (`en` or `it`) wins over the setting.

### From 0.1.x to this version

At the first start after the update Grillo **copies** the user's files with the new names and **leaves the old ones
as they were**: `impostazioni.json` becomes `settings.json` (keys, values and fingerprint of the imported `.env`
translated), `tasti.json` becomes `keys.json`, `dizionario.json` becomes `dictionary.json`, `etichette.json`
becomes `labels.json`, `cronologia.jsonl` becomes `history.jsonl`. The copy is made only if the new file is not
there yet, file by file: a file that 0.1.x creates for the first time during a rollback is copied when the new
version comes back. The log says what it copied, and warns when an old file is newer than its copy (changed after a
rollback: it is not read). `cronologia.jsonl` is copied only if the history is on; when it is off, a leftover
`history.jsonl` is removed. Turning off or clearing the history also removes `cronologia.jsonl`. The files written
by hand (`braille.json`, `braille_tasti.json`) are not copied: they work as they are, with the Italian names (see
[reader.md](reader.md#braille-display)).

So, if you go back to the previous version (Grillo+N > Go back to the previous version, or an update that does not
start), 0.1.x finds the settings as they were at the moment of the update. The price:
- what you change in the new version is not seen in the 0.1.x that is put back;
- what you change in 0.1.x after a rollback **does not pass** to the new version when it comes back: its file is
  already there, and the copy is not made again. To bring it over, delete the new file (for example
  `settings.json`) with Grillo closed: at the next start it is copied again from the old one.

Usually, though, you change them from the **settings window**
([grillo/ui/settings_window.py](../grillo/ui/settings_window.py)), which opens with Grillo+N > Settings, from the
icon or from the Start menu, «Grillo Settings» (`python -m grillo --settings`; `--impostazioni` works too, the flag
of the 0.1.x shortcuts). The shortcut's name follows the language chosen in the installer: in Italian it is
«Impostazioni di Grillo». It is built from the schema:
- on the left the categories, on the right a control with its name for each setting;
- the advanced ones appear with a check box;
- the keys only say whether they are set;
- those fixed by the administrator or by an environment variable can be seen but not changed.

With Apply the processes read the settings again and apply at once those they can, that is speed, volume, echo,
Grillo key, dictionary and overlay. For the others the window offers to restart the reader or the assistant. There
are also «Listen to the voice», «Test the connection», and export and import without keys (`grillo-settings.json`;
you can also import a file exported from 0.1.x, but not the other way round: 0.1.x finds nothing to import in a
file of this version, and says so). The pronunciation dictionary is in `dictionary.json` next to the settings, and
the history, if it is on, in `history.jsonl`.

A wrong value does not stop Grillo: it is skipped and the level below applies, a number out of limits is brought to
the limit, and the log says so. The exception is the engines' service: if it is misspelled, it stops the assistant.


## Updates

The setting `updates.mode` (Updates category) is `ask`, `notify` or `off` (`chiedi`, `avvisa` and `spento` from
0.1.x work too). An administrator can fix it with the policies: `{"locked": {"updates.mode": "off"}}`. The rest is
in [updates.md](updates.md).

## Logs

Every question, model step (time, reasoning, tools chosen) and tool result ends up in `logs\grillo.log` (the last 4
MB). Each process has its own log in `logs\` (see [assistant.md](assistant.md#the-whole-of-grillo)). Log messages are
in plain English, whatever Grillo's language.

The logs do not keep your texts: what you say and type, what Grillo reads to you, the window titles and the answers
appear only as a length (`<12 characters>`). To look for a fault you can have them written whole with «Write the texts
in the logs» (`security.log_texts`, among the advanced settings): turn it off again afterwards, and reread the logs
before sending them to anyone. Logs written by earlier versions still hold those texts until they rotate, or you delete
them. An error can still name a file or quote a piece of the data that caused it.

Every log says, at the start of each process and when the setting changes, whether the texts are in it. To send the logs
press Grillo+Shift+N: the file it makes has the last lines of all of them, without your user name, the name of the PC,
keys and email addresses ([How do I report a problem?](faq.md#how-do-i-report-a-problem)).
