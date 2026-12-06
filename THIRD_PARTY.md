# Componenti di terzi e loro licenze

Grillo è distribuito con la licenza GPL-3.0-or-later (file `LICENSE`). Usa le librerie, i modelli e i
font elencati qui sotto, ognuno con la sua licenza.

**Come è stato controllato.** Il 3 dicembre 2026, per le librerie, sono stati letti i metadati pubblicati su
PyPI e i file di licenza dentro i pacchetti per Windows (`pip` con la piattaforma `win_amd64`); per i modelli
le schede su Hugging Face e i repository di origine. Le versioni sono le ultime disponibili in quel giorno:
`requirements.txt` non le fissa. Cambiano da una versione all'altra, quindi prima di distribuire un pacchetto
con altre versioni si ricontrolla (`pip-licenses` nel `.venv`). I testi delle licenze di ogni libreria
viaggiano dentro il pacchetto, nelle cartelle `*.dist-info` di `python\Lib\site-packages`.

## Cosa vale per chi distribuisce un pacchetto

- Grillo e tutto ciò che contiene è compatibile con la GPL-3.0-or-later. Nel pacchetto stanno `LICENSE`,
  questo file e `CODICE_SORGENTE.txt`, che rimanda al commit esatto da cui nasce.
- **Componenti GPL** nei pacchetti binari: piper-tts, phonemizer, espeak-ng (dentro espeakng-loader) e l'FFmpeg
  dentro PyAV, compilato con x264 e x265. Il loro codice sorgente è pubblico (indirizzi in fondo) e va
  tenuto raggiungibile per chi riceve il pacchetto.
- **Componenti LGPL**: Qt (PySide6 e shiboken6) e l'FFmpeg dentro OpenCV. Sono file DLL separati e
  sostituibili nel pacchetto; non vanno mescolati nel codice di Grillo.
- **MPL-2.0** (certifi, tqdm): i file di quelle librerie non sono modificati.
- **Interfacce di NVDA** (`nativo/nvdactl/nvdaController.idl` e `.acf`): di NV Access, LGPL-2.1, copiate
  senza modifiche da https://github.com/nvaccess/nvda (`nvdaHelper/interfaces/nvdaController/`).
  `nativo/grillo_nvdactl.exe` è compilato da quelle e da `nativo/nvdactl/nvdactl.c` (di Grillo,
  GPL-3.0-or-later) con MinGW-w64: dentro ci sono le parti di avvio di MinGW-w64 (dominio pubblico e
  licenze permissive) e di libgcc (GPL-3.0 con l'eccezione per le librerie di supporto). Il codice del
  servizio dentro NVDA, che è GPL-2.0, non è stato copiato. Come si ricompila:
  `nativo/nvdactl/LEGGIMI.md`.

- **liblouis 3.40.0** (`nativo/liblouis/`): la traduzione in braille. LGPL-2.1-or-later (testo in
  `nativo/liblouis/COPYING.LESSER`). La DLL e le tabelle italiane (`it-it-comp6.utb`, `it-it-comp8.utb` e i
  file che includono) vengono dalla release ufficiale `liblouis-3.40.0-win64.zip`, senza modifiche; la DLL è un
  file separato e sostituibile. Le tabelle inglesi (`en-ueb-g1.ctb`, `en-us-comp8.ctb` e i file che includono:
  `en-ueb-chardefs.uti`, `en-ueb-math.ctb`, `latinUppercaseComp6.uti`, `loweredDigits6Dots.uti`,
  `text_nabcc.dis`) vengono dalla cartella `tables` del tag `v3.40.0` su GitHub, senza modifiche (le tabelle
  italiane del tag sono identiche byte per byte a quelle dello zip). Sorgente: https://github.com/liblouis/liblouis
  (tag `v3.40.0`). La tabella di
  riserva `grillo/braille_tabella.py` è generata da `it-it-comp8.utb` (tools/genera_tabella_braille.py) e, come la
  LGPL permette, è sotto la GPL-3.0-or-later, con i nomi degli autori della tabella.
- **Driver delle barre HID braille** (`grillo/braille_hid.py`): scritto per Grillo sul modello di
  `hidBrailleStandard.py` e `hwIo/hid.py` di NVDA (NV Access, GPL-2.0-or-later); non è codice copiato.

## Librerie Python (le 73 del pacchetto, dirette e indirette)

Generato da `requirements-windows.lock` con `tools/genera_terze_parti.py`: non si modifica a mano.

<!-- inizio-librerie -->
- annotated-types 0.8.0: MIT
- anyio 4.16.0: MIT
- attrs 26.1.0: MIT
- av 19.0.2: BSD-3-Clause; contiene FFmpeg compilato con parti GPL (x264, x265)
- certifi 2026.11.20: MPL-2.0
- cffi 2.1.1: MIT-0
- charset-normalizer 3.5.3: MIT
- click 8.5.1: BSD-3-Clause
- cloudpickle 3.1.3: BSD-3-Clause
- colorlog 6.12.0: MIT
- comtypes 1.5.0: MIT
- ctranslate2 4.9.1: MIT
- dlinfo 2.0.0: MIT
- espeakng-loader 0.2.4: MIT (il caricatore); contiene espeak-ng, GPL-3.0-or-later
- faster-whisper 1.2.1: MIT
- filelock 4.3.2: MIT
- flatbuffers 25.12.19: Apache-2.0
- fsspec 2026.9.0: BSD-3-Clause
- h11 0.16.0: MIT
- hf-xet 1.8.0: Apache-2.0
- httpcore 1.0.9: BSD-3-Clause
- httpcore2 2.17.1: BSD-3-Clause
- httpx 0.29.0: BSD-3-Clause
- httpx2 2.17.1: BSD-3-Clause
- huggingface_hub 2.5.0: Apache-2.0
- idna 3.20: BSD-3-Clause
- jiter 0.19.0: MIT
- joblib 1.6.0: BSD-3-Clause
- kokoro-onnx 0.6.1: MIT
- numpy 2.5.5: BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0
- omegaconf 2.4.0: BSD-3-Clause
- onnxruntime 1.32.0: MIT (con ThirdPartyNotices.txt)
- openai 3.63.0: Apache-2.0
- opencv-python-headless 5.1.0.95: Apache-2.0; contiene FFmpeg (LGPL-2.1)
- packaging 26.4: Apache-2.0 OR BSD-2-Clause
- pathvalidate 3.3.1: MIT
- phonemizer 3.6.0: GPL-3.0-or-later
- pillow 13.0.0: MIT-CMU
- piper-tts 1.9.0: GPL-3.0-or-later (con g2pW, Apache-2.0)
- protobuf 7.36.2: BSD-3-Clause
- psutil 7.2.2: BSD-3-Clause
- pycaw 20260927: MIT
- pyclipper 1.4.0: MIT
- pycparser 3.12: BSD-3-Clause
- pydantic 2.14.4: MIT
- pydantic_core 2.50.5: MIT
- PyNaCl 1.6.2: Apache-2.0
- pyperclip 1.11.0: BSD
- pyserial 3.5: BSD
- PySide6_Essentials 6.12.1: LGPL-3.0 (si sceglie questa tra LGPL-3.0, GPL-2.0 e GPL-3.0)
- python-dotenv 1.2.4: BSD-3-Clause
- pywin32 312: PSF
- PyYAML 6.0.4: MIT
- rapidocr 3.10.0: Apache-2.0
- requests 2.34.2: Apache-2.0
- shapely 2.2.0: BSD-3-Clause
- shiboken6 6.12.1: LGPL-3.0 (come PySide6)
- six 1.17.0: MIT
- sniffio 1.3.1: MIT OR Apache-2.0
- sounddevice 0.5.6: MIT
- tokenizers 0.23.3: Apache-2.0
- tqdm 4.70.1: MPL-2.0 e MIT
- truststore 0.10.5: MIT
- typing-inspection 0.4.5: MIT
- typing_extensions 4.16.0: PSF-2.0
- urllib3 2.8.0: MIT
- winrt-runtime 4.2.1: MIT
- winrt-Windows.Foundation 10.0.28000.2957: MIT
- winrt-Windows.Foundation.Collections 10.0.28000.2957: MIT
- winrt-Windows.Globalization 10.0.28000.2957: MIT
- winrt-Windows.Graphics.Imaging 10.0.28000.2957: MIT
- winrt-Windows.Media.Ocr 10.0.28000.2957: MIT
- winrt-Windows.Storage.Streams 10.0.28000.2957: MIT
<!-- fine-librerie -->

## Modelli (scaricati con `tools\scarica_modelli.py` o messi nel pacchetto in `modelli\`)

- Whisper per faster-whisper (`Systran/faster-whisper-small`, trascrizione): MIT (scheda del modello).
- Kokoro-82M (voce dell'assistente): Apache-2.0 (scheda `hexgrad/Kokoro-82M` e README di kokoro-onnx). I file
  `kokoro-v1.0.onnx` e `voices-v1.0.bin` sono quelli pubblicati dal progetto kokoro-onnx (MIT) nella sua
  release `model-files-v1.0`; `voices-v1.0.bin` contiene anche le voci inglesi usate (`af_heart`, `am_michael`).
- Voci Piper nel pacchetto (elenco in `grillo/url_modelli.py`, scaricate a una revisione fissata):
  - `it_IT-paola-medium` (predefinita), dalla raccolta `rhasspy/piper-voices`: dati di addestramento CC0,
    secondo la scheda della voce.
  - `it_IT-serena-medium`, dalla raccolta `rhasspy/piper-voices`: dati di addestramento
    `committa/serena-synthetic-it-27h`, CC-BY-4.0, secondo la scheda della voce.
  - `it_IT-ugo-medium`, di Einrich99 (`Einrich99/PiperTTS-UGO-Italian` su Hugging Face): CC-BY-4.0, come
    dichiarato dall'autore; derivata dalla voce inglese «lessac» di Piper.
  - `en_US-ljspeech-medium` (predefinita per l'inglese), dalla raccolta `rhasspy/piper-voices`: addestrata da
    zero sul dataset LJ Speech (https://keithito.com/LJ-Speech-Dataset/, letture di Linda Johnson per
    LibriVox), di pubblico dominio secondo la scheda della voce e la pagina del dataset («public domain in the
    US, and most likely other countries as well»).
  **Le altre voci Piper hanno licenze diverse** (per esempio `it_IT-riccardo-x_low` rimanda al dataset
  M-AILABS; tra le inglesi `en_US-lessac` e `en_US-amy` rimandano a licenze da leggere, `en_US-ryan` e
  `en_US-hfc_*` sono non commerciali). Chi aggiunge una voce legge la sua scheda prima di distribuirla.
- multilingual-e5-small (`intfloat/multilingual-e5-small`, classificatore dei comandi detti): MIT.
- mmarco-mMiniLMv2-L12-H384-v1 (`cross-encoder/mmarco-mMiniLMv2-L12-H384-v1`, decisore sul PC): Apache-2.0.
- Modelli di OCR di RapidOCR: derivati dai modelli PaddleOCR (Baidu), Apache-2.0, come dichiarato nel file
  `MODEL_LICENSES.md` dentro il pacchetto rapidocr. Il pacchetto di Grillo contiene quelli che rapidocr porta
  con sé; l'OCR predefinito è quello di Windows, e i modelli PP-OCRv5 che Grillo chiede quando si sceglie
  `rapidocr` si scaricano al primo uso da una fonte di RapidOCR, con la stessa licenza dichiarata da PaddleOCR.

## Dati e font

- GroundCUA (schermate annotate per il banco dei rilevatori, scaricate da `tools\scarica_groundcua.py`):
  MIT, secondo la sua scheda. Non sono nel repository.
- Poppins (font del display, in `tools\fonts\`, con il testo della licenza in `tools\fonts\OFL.txt`):
  SIL Open Font License 1.1.

## Dove sono i sorgenti dei componenti GPL e LGPL

- piper-tts: https://github.com/OHF-voice/piper1-gpl
- phonemizer: https://github.com/bootphon/phonemizer
- espeak-ng: https://github.com/espeak-ng/espeak-ng
- espeakng-loader: https://github.com/thewh1teagle/espeakng-loader
- PyAV: https://github.com/PyAV-Org/PyAV e l'FFmpeg compilato per i suoi pacchetti: https://github.com/PyAV-Org/pyav-ffmpeg
- FFmpeg: https://ffmpeg.org/ , x264: https://code.videolan.org/videolan/x264 , x265: https://bitbucket.org/multicoreware/x265_git
- OpenCV (opencv-python): https://github.com/opencv/opencv-python
- Qt per Python (PySide6 e shiboken6): https://code.qt.io/cgit/pyside/pyside-setup.git
