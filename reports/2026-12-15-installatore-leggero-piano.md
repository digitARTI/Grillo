# Installatore leggero: piano di lavoro

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** un installatore Windows senza modelli (sotto i 500 MB), che fa scegliere la voce e che cosa aggiungere, con i modelli scaricati da Grillo al primo avvio.

**Architecture:** l'installatore scrive le scelte in un file nel profilo di chi installa. Il supervisore le applica alle impostazioni prima di avviare gli altri processi, poi un thread scarica i file che mancano, controllati con SHA-256. Chi ha già Grillo si riconosce dai modelli presenti sul disco e tiene i vecchi predefiniti.

**Tech Stack:** Python 3.12 (solo libreria standard nel supervisore), PySide6, Inno Setup 6.7.1, PowerShell 5.1 a 64 bit, pytest.

**Spec:** [reports/2026-12-15-installatore-leggero-design.md](2026-12-15-installatore-leggero-design.md)

## Global Constraints

- Solo Windows: sul Mac predefiniti e download restano quelli di oggi.
- Mai scaricare senza una richiesta dell'utente. Mai Grillo muto o installazione fallita per colpa della rete.
- Ogni file scaricato: revisione fissata, dimensione e SHA-256 uguali a `modelli.sha256`. `modelli.sha256` non cambia e `BASE` resta 4.
- Host ammessi: `huggingface.co`, `.huggingface.co`, `.hf.co`; solo per Kokoro anche `github.com` e `.githubusercontent.com`.
- Testi nel codice in inglese con `_()`, tradotti in `grillo.po`; messaggi dell'installatore in `en.` e `it.`.
- L'installatore elevato non legge né scrive niente nel profilo dell'utente. Il nucleo con uiAccess non carica modelli dalla cartella dei dati.
- Nomi stabili: task `assistente`, `assistente\piper`, `assistente\kokoro`; `avvio` e `desktop` non cambiano.
- Prove sul Mac: `.venv/bin/python -m pytest -q tests` e `python tools/i18n.py check`. Le `*_windows.py` su elitedesk, in `C:\Tests\grillo\installatore-leggero`. Niente GitHub Actions.

## Review Focus

1. Un portale di rete risponde 200 con una pagina HTML: il file si scarta, non resta niente al suo posto e si riprova (Task 3).
2. Grillo si chiude, o il PC si sospende, a metà di Whisper: al riavvio continua dai byte già scaricati (Task 3).
3. Nome di voce con accenti, virgolette o barra rovesciata: arriva intatto nelle impostazioni, oppure vale la voce predefinita (Task 4 e 9).
4. Installazione annullata dopo la scelta della voce: nessun file di scelte e nessun processo della voce rimasto (Task 9).
5. Disco quasi pieno: Grillo lo dice una volta e non riprova all'infinito nella stessa sessione (Task 5).

## File

| File | Compito |
|---|---|
| `installatore/voci.ps1` (nuovo) | elenca le voci a 64 bit e le fa parlare |
| `installatore/scelta_voce.iss` (nuovo) | la finestra della voce |
| `grillo/model_files.py` (nuovo) | quali file compongono ogni modello, dove stanno, se ci sono |
| `grillo/model_download.py` (nuovo) | scarica un file con ripresa e controllo |
| `grillo/model_fetch.py` (nuovo) | che cosa serve, che cosa è stato chiesto, il thread |
| `grillo/first_run.py` (nuovo) | vecchi predefiniti e scelte dell'installatore |
| `grillo.iss`, `voce.iss`, `create_package.py`, `installa.py` | pacchetto e installatore |
| `settings.py`, `secure_settings.py`, `supervisor.py`, `updater.py`, `assistant.py`, `stt.py`, `tts.py`, `route.py`, `local_decider.py`, `ui/` | uso dei modelli e interfaccia |

---

### Task 1: far parlare le voci dall'installatore

È la parte incerta: si fa per prima. Se una famiglia di voci non parla da qui, si annota e l'ascolto si limita alle altre.

**Files:** Create `installatore/voci.ps1`; Test `tests/test_installer_voices_windows.py`

**Interfaces — Produces:** `voci.ps1 -Cartella DIR -Padre PID [-Muto]`, avviato con il PowerShell a 64 bit:
- scrive `DIR\voci.txt` (UTF-8 con BOM), una riga per voce: `famiglia<TAB>nome<TAB>lingua`. La famiglia è `onecore`, `sapi5` o `sapi5_other` (regole di `voices.family`), la lingua è l'id esadecimale. Le voci che esistono solo a 32 bit hanno famiglia `solo32`. L'ultima riga è `fine`;
- poi guarda `DIR\comando.txt` ogni 50 ms: `parla<TAB>numero riga<TAB>testo` interrompe e parla, `esci` termina. Termina anche se il processo `Padre` non c'è più;
- con `-Muto` il volume è zero e ogni frase pronunciata si aggiunge a `DIR\detto.txt`.

- [ ] **Step 1: prove che falliscono**

```python
def test_lists_the_same_voices_as_grillo(helper):
    found = {(f, n) for f, n, _lang in helper.voices() if f != "solo32"}
    assert found == {(v["famiglia"], v["nome"]) for v in voices.listing()}

def test_each_family_speaks(helper):
    for family in {f for f, _n, _l in helper.voices()} - {"solo32"}:
        helper.say(family, "Prova")
        assert helper.said(timeout=5) == "Prova"

def test_it_ends_with_its_parent(helper):
    helper.kill_parent()
    assert helper.process.wait(5) is not None
```

- [ ] **Step 2:** lanciarle su elitedesk. Atteso: FAIL, `voci.ps1` non esiste.
- [ ] **Step 3:** scrivere lo script. OneCore si apre con `SAPI.SpObjectTokenCategory.SetId`, come `speech.py:_choose`. Come gli altri script, la prima riga utile fissa `$env:PSModulePath = "$PSHOME\Modules"`.
- [ ] **Step 4:** rilanciarle. Atteso: PASS. Ascoltare dal vivo una voce per famiglia e misurare il ritardo tra comando e suono: sotto 0,5 s.
- [ ] **Step 5:** commit `feat(installer): a 64-bit helper lists the voices and lets them speak`.

### Task 2: il catalogo dei modelli dell'assistente

**Files:** Create `grillo/model_files.py`; Modify `tools/download_models.py` (usa questo catalogo al posto di `REVISIONS`, `DECIDER`, `CLASSIFIER`); Test `tests/test_model_files.py`

**Interfaces — Consumes:** `install_mode.ROOT`, `install_mode.data_dir()`. **Produces:**

```python
@dataclass(frozen=True)
class ModelFile:
    path: str      # sotto modelli\, con /
    key: str       # la sua riga in modelli.sha256
    url: str
    size: int
    sha256: str

GROUPS: dict[str, tuple[ModelFile, ...]]   # "whisper", "decisore", "classificatore", "kokoro"
def folders() -> list[Path]                 # [ROOT/modelli, data_dir()/modelli], senza doppioni
def find(group: str) -> Path | None         # la prima cartella modelli che ha tutti i file della dimensione giusta
def size(group: str) -> int
```

Whisper usa la disposizione di oggi: `whisper/models--Systran--faster-whisper-small/snapshots/<revisione>/…`. Così la trovano anche le versioni precedenti.

- [ ] **Step 1: prove che falliscono**

```python
def test_the_catalog_matches_modelli_sha256():
    listed = {n: h for h, n in (r.split("  ", 1) for r in SHA_FILE.read_text().splitlines())}
    assert {f.key: f.sha256 for g in GROUPS.values() for f in g} == \
        {n: h for n, h in listed.items() if not n.startswith("piper/")}

def test_the_install_folder_wins_and_a_short_file_does_not_count(tmp_path, monkeypatch): ...
    # file completi in entrambe -> ROOT/modelli; uno accorciato in ROOT -> data_dir()/modelli; in nessuna -> None
```

- [ ] **Step 2:** eseguirle. Atteso: FAIL, modulo assente.
- [ ] **Step 3:** scrivere il modulo. Dimensioni note: `model.bin` 483546902, `kokoro-v1.0.onnx` 325532387, `voices-v1.0.bin` 28214398, classificatore 118346824, decisore 118620017. Le altre si leggono scaricando i file alle revisioni fissate e verificandone lo SHA-256.
- [ ] **Step 4:** eseguirle insieme a `tests/test_voices.py`. Atteso: PASS.
- [ ] **Step 5:** commit `feat: one catalog of the assistant's models, checked against modelli.sha256`.

### Task 3: scaricare con ripresa

**Files:** Create `grillo/model_download.py`; Test `tests/test_model_download.py`. Modello da seguire: `aggiorna.download_installer`.

**Interfaces — Consumes:** `ModelFile`. **Produces:**

```python
class DownloadError(Exception): ...     # testo già dicibile
class NoRoom(DownloadError): ...
def download_group(group: str, folder: Path, stopped: Callable[[], bool],
                   progress: Callable[[int], None] | None = None, open_=_open) -> bool   # False se fermato
```

- [ ] **Step 1: prove che falliscono**, con un finto `open_` che onora `Range`:

```python
def test_it_goes_on_from_where_it_stopped():      # 2ª chiamata: Range "bytes=N-", file finale giusto
def test_a_server_without_range_starts_again():   # risposta 200 invece di 206: file finale giusto
def test_a_web_page_instead_of_the_file_leaves_nothing():   # DownloadError, né file né .parte
def test_stopping_keeps_the_piece():              # False, .parte resta
def test_no_room_is_said_before_downloading():    # NoRoom, open_ mai chiamato
def test_hosts(): # github.com ammesso solo per kokoro; http e altri host rifiutati, anche dopo un redirect
```

- [ ] **Step 2:** eseguirle. Atteso: FAIL.
- [ ] **Step 3:** scrivere il modulo. Spazio richiesto: byte mancanti più 200 MB. `os.replace` solo dopo il controllo SHA-256. Whisper scrive `refs/main` per ultimo.
- [ ] **Step 4:** eseguirle. Atteso: PASS.
- [ ] **Step 5:** commit `feat: model downloads that resume and are checked`.

### Task 4: predefiniti nuovi, vecchi utenti, scelte dell'installatore

**Files:** Create `grillo/first_run.py`; Modify `grillo/settings.py`, `grillo/secure_settings.py`, `grillo/supervisor.py:main`; Test `tests/test_first_run.py`, `tests/test_settings.py`, `tests/test_secure_settings.py`

**Interfaces — Consumes:** `model_files.find`, `download_voices.present`. **Produces:**

```python
CHOICES = "scelte-installazione.json"     # in %LOCALAPPDATA%\Grillo, anche con /DIR
def keep_old_defaults(spec: Settings) -> list[str]        # chiavi scritte
def apply_choices(spec: Settings, file: Path) -> bool     # True: c'è una richiesta di download; il file sparisce
def prepare(spec: Settings) -> bool                       # i due passi in quest'ordine; niente fuori da Windows
```

Il file: `{"versione": 1, "assistente": bool, "piper": bool, "kokoro": bool, "motore": "onecore"|"sapi5"|"sapi5_other"|"", "voce": str}`.

Predefiniti, con `_schema(platform: str = sys.platform)`:

| Chiave | Windows | Mac |
|---|---|---|
| `reader.engine` | `onecore` | `piper` |
| `assistant.voice_engine` | `reader` | `kokoro` |
| `general.start_assistant` | `False` | `True` |
| `general.old_defaults_kept` (nuova, `advanced`) | `False` | `False` |

- [ ] **Step 1: prove che falliscono**

```python
def test_whoever_has_the_models_keeps_piper_kokoro_and_the_assistant(): ...
    # i tre valori scritti; la seconda chiamata non scrive niente
def test_a_choice_or_a_policy_is_not_touched(): ...      # origin "utente", "criteri", "bloccata"
def test_a_first_install_keeps_the_new_defaults(): ...   # nessun modello: scritto solo old_defaults_kept
@pytest.mark.parametrize("boxes, engine, piper, on", [
    ((False, False, False), None, None, False), ((True, False, False), "reader", None, True),
    ((True, True, False), "piper", None, True), ((True, False, True), "kokoro", None, True),
    ((True, True, True), "kokoro", "it_IT-paola-medium", True)])
def test_the_boxes_become_settings(boxes, engine, piper, on): ...   # anche sopra un vecchio valore dell'utente
@pytest.mark.parametrize("name", ["Élise d'Aosta", 'Voce "x"', "a\\b", "x" * 101])
def test_voice_names(name): ...        # la prima arriva intatta; le altre lasciano la voce predefinita
def test_a_broken_file_is_thrown_away(): ...   # JSON non valido, tipi sbagliati, oltre 4096 byte: nessuna eccezione
def test_the_prompt_never_uses_onecore(): ...  # secure_settings.validate: onecore -> sapi5, con e senza Piper
```

- [ ] **Step 2:** eseguirle. Atteso: FAIL.
- [ ] **Step 3:** scrivere il codice. Il nome si controlla con `secure_settings._windows_voice`. `secure_settings.DEFAULTS["reader.engine"]` diventa `onecore`; `test_choices_match_the_schema` confronta con `_schema("win32")`. Adeguare `tools/check_settings.py`.
- [ ] **Step 4:** tutta la suite. Atteso: PASS.
- [ ] **Step 5:** commit `feat: Windows voices by default, and whoever has Grillo keeps theirs`.

### Task 5: il thread che scarica quello che è stato chiesto

**Files:** Create `grillo/model_fetch.py`; Modify `grillo/supervisor.py`, `grillo/updater.py`; Test `tests/test_model_fetch.py`, `tests/test_download_voices.py`

**Interfaces — Consumes:** Task 2, 3, 4; `download_voices.download`. **Produces:**

```python
# gli elementi: "whisper", "decisore", "classificatore", "kokoro", "piper:<voce>"
def wanted(read: Callable[[str], Any], default_voice: str) -> list[str]
def missing(items: list[str]) -> list[str]
def megabytes(items: list[str]) -> int
def requested() -> list[str]          # data_dir()/modelli/richiesta.json
class Fetcher:
    def __init__(self, say, stopped: threading.Event, read, on_ready: Callable[[str], None], download=...)
    def request(self, items: list[str]) -> None
    def loop(self) -> None
```

Regole di `wanted`, nell'ordine:
- assistente acceso: `whisper` se `listening.whisper` è `small`, `decisore` se `decider.engine` è `local`, `classificatore` se `smart.classifier`, poi la voce di `assistant.voice_engine` e, con Kokoro, `assistant.voice_piper` se scelta;
- `reader.engine` `piper`: la voce del lettore, con l'assistente acceso o spento.

Messaggi del canale: `{"t": "scarica_modelli"}` verso il supervisore.

- [ ] **Step 1: prove che falliscono**

```python
def test_wanted(): ...                     # una riga per ogni regola qui sopra
def test_nothing_is_downloaded_without_a_request(): ...   # manca Whisper: una frase che nomina il menu, 0 download
def test_a_request_survives_a_restart(): ...
def test_turning_the_assistant_off_stops_and_forgets(): ...
def test_without_network_it_tries_again_and_says_it_once(): ...  # attese 1, 5, 15, 60, 60 minuti
def test_no_room_is_said_once_and_waits_for_the_next_start(): ...
def test_whisper_ready_starts_the_assistant_before_the_rest(): ...  # on_ready("whisper") prima di scaricare il decisore
def test_updates_off_does_not_stop_a_request(): ...
def test_the_daily_check_names_only_the_wanted_voices(): ...        # Updater(wanted_voices=...)
```

- [ ] **Step 2:** eseguirle. Atteso: FAIL.
- [ ] **Step 3:** scrivere il modulo e collegarlo:
  - `Supervisor.run` avvia `loop` dopo il lettore; se `first_run.prepare` ha risposto `True` chiama `request(missing(wanted(...)))`;
  - `_settings_changed` fa lo stesso se cambia `general.start_assistant`, `assistant.voice_engine`, `assistant.voice_piper`, `reader.engine` o `reader.voice_piper`;
  - `on_ready("whisper")` e l'ultimo elemento riavviano l'assistente, aspettando che `busy` sia falso; una voce Piper del lettore riavvia il nucleo;
  - `Updater` prende `wanted_voices: Callable[[], set[str]] | None = None` (`None`: tutte, come oggi).
- [ ] **Step 4:** tutta la suite. Atteso: PASS.
- [ ] **Step 5:** commit `feat: the requested models are downloaded in the background`.

### Task 6: l'assistente usa i modelli dove sono

**Files:** Modify `grillo/stt.py`, `tts.py`, `route.py`, `local_decider.py`, `assistant.py`, `config.py`; Test `tests/test_assistant_models.py`, `tests/test_apply_pending.py` (prove di `_load_kokoro`)

**Interfaces — Consumes:** `model_files.find`, `model_fetch.requested`. **Produces:** `route.folder() -> Path` e `local_decider.folder() -> Path` al posto delle costanti `FOLDER`.

- [ ] **Step 1: prove che falliscono**

```python
def test_models_are_found_in_either_folder(): ...          # i quattro gruppi
def test_on_windows_kokoro_and_whisper_small_never_download_by_themselves(): ...  # la rete finta solleva
def test_another_whisper_still_downloads(): ...            # "base": local_files_only False
def test_without_whisper_the_assistant_says_why(): ...     # richiesto: si sta preparando; non richiesto: nomina il menu
def test_without_kokoro_the_reader_voice_answers(): ...    # e Piper, se la voce di riserva c'è
```

- [ ] **Step 2:** eseguirle. Atteso: FAIL.
- [ ] **Step 3:** scrivere il codice. Senza Whisper `assistant.main` non costruisce `Grillo`: usa `state["error"]`, come per `MissingKey`. `install_kokoro` si toglie; `apply_pending` continua ad accettare `kokoro`. Adeguare `create_package.py` e `bench_local_decider.py`, che usano `FOLDER`.
- [ ] **Step 4:** tutta la suite. Atteso: PASS.
- [ ] **Step 5:** commit `feat: the assistant finds its models in the install or in the user's data`.

### Task 7: guida, impostazioni e menu

**Files:** Modify `grillo/ui/guide.py`, `grillo/ui/settings_window.py`, `grillo/ui/__init__.py`; Test `tests/test_guide_windows.py` (nuovo), `tests/test_settings_window_windows.py`

**Interfaces — Consumes:** `voices.listing`, `voices.FAMILIES`, `model_fetch.wanted/missing/megabytes`, il messaggio `scarica_modelli`.

- [ ] **Step 1: prove che falliscono**

```python
def test_the_guide_asks_the_voice_first_only_if_nobody_chose_it(): ...
    # origin("reader.engine") "predefinita": prima pagina dopo il benvenuto; altrimenti assente
def test_choosing_a_voice_in_the_guide_saves_its_engine_and_name(): ...
def test_the_assistant_box_says_the_megabytes(): ...       # solo se manca qualcosa
def test_turning_the_assistant_on_in_the_settings_asks_first(): ...   # No: resta spento e niente parte
def test_the_menu_says_what_is_missing_and_asks(): ...     # "Download the &missing models…"; se non manca niente lo dice
```

- [ ] **Step 2:** eseguirle su elitedesk. Atteso: FAIL.
- [ ] **Step 3:** scrivere il codice. La guida dice anche che nelle impostazioni ci sono altre voci, tra cui Piper.
- [ ] **Step 4:** rilanciarle. Atteso: PASS.
- [ ] **Step 5:** commit `feat(ui): choose the voice in the guide, download the missing models from the menu`.

### Task 8: il pacchetto senza modelli

**Files:** Modify `tools/create_package.py`, `grillo/installa.py`; Test `tests/test_package_models.py` (nuovo), `tests/test_voices.py` (prove di `package_piper`)

- [ ] **Step 1: prove che falliscono**

```python
def test_the_package_has_no_models(): ...                  # niente modelli\, modelli.sha256 c'è
def test_the_package_env_chooses_no_voice_engine(): ...    # né TTS_BACKEND, READER_ENGINE, LETTORE_MOTORE
def test_reader_only_is_still_accepted(): ...
def test_reinstalling_from_the_zip_keeps_the_models(): ... # "modelli" non è in SYNCED
```

- [ ] **Step 2:** eseguirle. Atteso: FAIL.
- [ ] **Step 3:** togliere `copy_models` e `package_piper`, escludere le tre variabili in `write_env`, aggiornare README del pacchetto e la dimensione detta da `installa.py`.
- [ ] **Step 4:** tutta la suite. Atteso: PASS.
- [ ] **Step 5:** commit `feat(package): no models in the package`.

### Task 9: l'installatore

**Files:** Create `installatore/scelta_voce.iss`; Modify `installatore/grillo.iss`, `installatore/voce.iss`; Test `tests/test_installer.py`, `tests/test_installer_windows.py`

**Interfaces — Consumes:** `voci.ps1` (Task 1), formato di `scelte-installazione.json` (Task 4). **Produces:** codice d'uscita `100 + 1 avvio + 2 desktop + 4 assistente + 8 piper + 16 kokoro`, accettato da 100 a 131; parametro interno `/FIRST=yes` per la copia elevata.

- [ ] **Step 1: prove che falliscono**

```python
def test_the_three_boxes(): ...          # nomi, unchecked, dontinheritcheck, Check: FirstInstall e ForWhoInstalls
def test_the_models_are_never_deleted_by_a_reinstall(): ...   # nessuna riga [InstallDelete] su {app}\modelli
def test_moving_to_all_users_keeps_the_assistant_s_models(): ...  # whisper, classificatore, decisore, kokoro
def test_the_exit_code_carries_the_boxes(): ...               # 131 nel controllo e nella somma
# su Windows
def test_silent_first_install_writes_no_request(): ...        # assistente spento, nessun download
def test_silent_with_mergetasks_writes_the_request(): ...     # /MERGETASKS="assistente,assistente\\kokoro"
def test_an_upgrade_keeps_models_and_choices(): ...
def test_every_box_is_said(): ...                             # /VOICELOG: cinque caselle, stato e MB
```

- [ ] **Step 2:** eseguirle. Atteso: FAIL.
- [ ] **Step 3:** la finestra della voce, in `InitializeSetup` prima di `runas`, solo se `FirstInstall`, non silenziosa e non già elevata. Elenco, «Prova la voce», «Avanti», «Annulla»; prima le voci della lingua dell'installatore, la prima già scelta; con le frecce parla la voce scelta, salvo con un altro lettore aperto. Dice se non ci sono voci nella lingua e se un programma ha solo voci a 32 bit. Se `voci.ps1` non risponde entro 5 s si va avanti con la voce predefinita.
- [ ] **Step 4:** caselle, voce con le frecce per tutte le opzioni, codici d'uscita e file delle scelte. Lo scrive la copia non elevata dopo un'installazione riuscita, in UTF-8, con `\` e `"` protetti. Annullare ferma `voci.ps1` e non scrive niente.
- [ ] **Step 5:** compilare e rilanciare. Atteso: PASS. A mano: annullare dopo la scelta della voce e controllare che non restino processi né file.
- [ ] **Step 6:** commit `feat(installer): choose the voice first, then what to add`.

### Task 10: traduzioni e documenti

**Files:** Modify `grillo/locale/`, `README.md`, `README.it.md`, `docs/{installer,assistant,reader,updates,configuration,faq,development,compat-contracts}.md` e le versioni in `docs/it/`, `THIRD_PARTY.md` se cita modelli inclusi.

- [ ] **Step 1:** `python tools/i18n.py update`, tradurre, `compile`, `check`. Atteso: nessun messaggio mancante.
- [ ] **Step 2:** documentare scelta della voce, caselle, `/MERGETASKS`, dove stanno i modelli, host contattati e, per le IT, che l'installazione silenziosa non include più l'assistente. In `compat-contracts.md`: nomi dei task, codici d'uscita e i due file JSON.
- [ ] **Step 3:** tutta la suite, comprese `test_readme*.py`. Atteso: PASS.
- [ ] **Step 4:** commit `docs: the light installer`.

### Task 11: prove dal vivo su elitedesk

- [ ] **Step 1:** pacchetto e installatore dal ramo. Atteso: sotto i 500 MB. Annotare la dimensione esatta.
- [ ] **Step 2:** eseguire gli otto controlli della sezione «Come si controlla» del progetto, annotando esito e log.
- [ ] **Step 3:** aggiornare da 0.2.7, con l'installatore e con il solo codice. Atteso: stesse voci, assistente acceso, nessun download.
- [ ] **Step 4:** ripulire elitedesk e scrivere `reports/2026-12-15-installatore-leggero-prova-dal-vivo.md`; mettere la dimensione vera nei documenti.
- [ ] **Step 5:** commit `docs: live tests of the light installer`.

La pubblicazione della versione non fa parte di questo piano.
