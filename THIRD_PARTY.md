# Third-party components and their licenses

Grillo is distributed under the GPL-3.0-or-later license (file `LICENSE`). It uses the libraries, models and fonts
listed below, each under its own license.

**How it was checked.** On 3 December 2026, for the libraries, the metadata published on PyPI and the license files
inside the Windows packages (`pip` with the `win_amd64` platform) were read; for the models, the cards on Hugging Face
and the source repositories. The versions are those locked in `requirements-windows.lock`, from which the list below is
generated. They change from one version to the next, so before distributing a package with other versions check again
(`pip-licenses` in the `.venv`, and `tools/generate_third_party.py`). The license texts of the libraries travel inside
the package, in the `*.dist-info` folders of `python\Lib\site-packages` (onnxruntime's in its own folder). Checked on
17 December 2026: the Windows packages of ctranslate2, espeakng-loader, flatbuffers, pyserial and tokenizers carry none,
so theirs, taken from their repositories, are in the `licenses` folder; espeak-ng's, GPL-3.0, is the same text as
`LICENSE`.

## What applies to whoever distributes a package

- Grillo and everything it contains is compatible with the GPL-3.0-or-later. The package holds `LICENSE`, this file
  and `SOURCE_CODE.txt`, which points to the exact commit it comes from.
- **GPL components** in the binary packages: piper-tts, phonemizer, espeak-ng (inside espeakng-loader) and the FFmpeg
  inside PyAV, built with x264 and x265. Their source code is public (addresses at the end) and must be kept reachable
  for whoever receives the package.
- **LGPL components**: Qt (PySide6 and shiboken6) and the FFmpeg inside OpenCV. They are separate, replaceable DLL
  files in the package; they must not be mixed into Grillo's code.
- **MPL-2.0** (certifi, tqdm): the files of those libraries are not modified.
- **NVDA interfaces** (`nativo/nvdactl/nvdaController.idl` and `.acf`): by NV Access, LGPL-2.1, copied without changes
  from https://github.com/nvaccess/nvda (`nvdaHelper/interfaces/nvdaController/`). `nativo/grillo_nvdactl.exe` is
  compiled from those and from `nativo/nvdactl/nvdactl.c` (Grillo's, GPL-3.0-or-later) with MinGW-w64: inside there are
  the startup parts of MinGW-w64 (public domain and permissive licenses) and of libgcc (GPL-3.0 with the runtime library
  exception). The code of the service inside NVDA, which is GPL-2.0, was not copied. How to recompile it:
  [nativo/nvdactl/README.md](nativo/nvdactl/README.md).

- **liblouis 3.40.0** (`nativo/liblouis/`): braille translation. LGPL-2.1-or-later (text in
  `nativo/liblouis/COPYING.LESSER`). The DLL and the Italian tables (`it-it-comp6.utb`, `it-it-comp8.utb` and the files
  they include) come from the official release `liblouis-3.40.0-win64.zip`, without changes; the DLL is a separate,
  replaceable file. `liblouis.dylib`, for macOS (Apple silicon and Intel), is the same version and a separate,
  replaceable file too: liblouis publishes none, so it was built for Grillo with `nativo/liblouis/build_mac.sh` from
  the source of the official release, `liblouis-3.40.0.tar.gz`, without changes
  (https://github.com/liblouis/liblouis/releases/tag/v3.40.0; the SHA-256 of both is in
  [nativo/liblouis/README.md](nativo/liblouis/README.md)). The English tables (`en-ueb-g1.ctb`, `en-us-comp8.ctb` and the files they include:
  `en-ueb-chardefs.uti`, `en-ueb-math.ctb`, `latinUppercaseComp6.uti`, `loweredDigits6Dots.uti`, `text_nabcc.dis`) come
  from the `tables` folder of the `v3.40.0` tag on GitHub, without changes (the Italian tables of the tag are identical
  byte for byte to those of the zip). Source: https://github.com/liblouis/liblouis (tag `v3.40.0`). The fallback table
  `grillo/braille_table.py` is generated from `it-it-comp8.utb` (`tools/generate_braille_table.py`) and, as the LGPL
  allows, is under the GPL-3.0-or-later, with the names of the authors of the table.
- **HID braille display driver** (`grillo/braille_hid.py`): written for Grillo on the model of
  `hidBrailleStandard.py` and `hwIo/hid.py` of NVDA (NV Access, GPL-2.0-or-later); it is not copied code.
- **Braille drivers ported from NVDA** (https://github.com/nvaccess/nvda, `source/brailleDisplayDrivers/`), licensed
  GPL-2.0-or-later and used here under GPL-3.0-or-later. These are derived code; each file carries its notes:
  - `grillo/braille_vendors/baum.py`, from `baum.py`: Copyright (C) 2010-2026 NV Access Limited, Babbage B.V.,
    Leonard de Ruijter.
  - `grillo/braille_vendors/brailliant.py`, from `brailliantB.py`: Copyright (C) 2012-2026 NV Access Limited,
    Babbage B.V., Leonard de Ruijter.
  - `grillo/braille_vendors/eurobraille.py`, from `eurobraille/`: Copyright (C) 2017-2026 NV Access Limited,
    Babbage B.V., Eurobraille, Cyrille Bougot, Leonard de Ruijter.
  - `grillo/braille_vendors/handytech.py`, from `handyTech.py`: Copyright (C) 2008-2026 NV Access Limited, Bram
    Duvigneau, Babbage B.V., Felix Grützmacher (Handy Tech Elektronik GmbH), Leonard de Ruijter, Bill Dengler.

## Python libraries (the 73 in the package, direct and indirect)

Generated from `requirements-windows.lock` with `tools/generate_third_party.py`: do not edit by hand.

<!-- inizio-librerie -->
- annotated-types 0.8.0: MIT
- anyio 4.16.0: MIT
- attrs 26.1.0: MIT
- av 19.0.2: BSD-3-Clause; contains FFmpeg built with GPL parts (x264, x265)
- certifi 2026.11.20: MPL-2.0
- cffi 2.1.1: MIT-0
- charset-normalizer 3.5.3: MIT
- click 8.5.1: BSD-3-Clause
- cloudpickle 3.1.3: BSD-3-Clause
- colorlog 6.12.0: MIT
- comtypes 1.5.0: MIT
- ctranslate2 4.9.1: MIT
- dlinfo 2.0.0: MIT
- espeakng-loader 0.2.4: MIT (the loader); contains espeak-ng, GPL-3.0-or-later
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
- onnxruntime 1.32.0: MIT (with ThirdPartyNotices.txt)
- openai 3.63.0: Apache-2.0
- opencv-python-headless 5.1.0.95: Apache-2.0; contains FFmpeg (LGPL-2.1)
- packaging 26.4: Apache-2.0 OR BSD-2-Clause
- pathvalidate 3.3.1: MIT
- phonemizer 3.6.0: GPL-3.0-or-later
- pillow 13.0.0: MIT-CMU
- piper-tts 1.9.0: GPL-3.0-or-later (with g2pW, Apache-2.0)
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
- PySide6_Essentials 6.12.1: LGPL-3.0 (chosen among LGPL-3.0, GPL-2.0 and GPL-3.0)
- python-dotenv 1.2.4: BSD-3-Clause
- pywin32 312: PSF
- PyYAML 6.0.4: MIT
- rapidocr 3.10.0: Apache-2.0
- requests 2.34.2: Apache-2.0
- shapely 2.2.0: BSD-3-Clause
- shiboken6 6.12.1: LGPL-3.0 (like PySide6)
- six 1.17.0: MIT
- sniffio 1.3.1: MIT OR Apache-2.0
- sounddevice 0.5.6: MIT
- tokenizers 0.23.3: Apache-2.0
- tqdm 4.70.1: MPL-2.0 and MIT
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

## Python libraries of the Mac package that differ from the list above

The Mac packages (`requirements-mac.lock`, Apple and Intel chips the same) hold the libraries of the list above, except
those of Windows, and these: other libraries, or the same at another version. The license text of each library of a
Mac package is in its `*.dist-info` folder of `python/lib/python3.12/site-packages`, or, where that package carries
none, in the `licenses` folder: `lgpl-3.0.txt` and `gpl-3.0.txt` for PySide6 and shiboken6, `pyobjc.txt` for PyObjC,
and one named after the library for the others. `tools/create_mac_package.py` stops if one is missing. Generated as
the list above: do not edit by hand.

<!-- inizio-librerie-mac -->
- av 15.1.0: BSD-3-Clause; contains FFmpeg built with GPL parts (x264, x265)
- coloredlogs 15.0.1: MIT
- ctranslate2 4.9.4: MIT
- filelock 4.7.0: MIT
- flatbuffers 26.12.11: Apache-2.0
- hf-xet 1.8.2: Apache-2.0
- httpcore2 2.18.1: BSD-3-Clause
- httpx2 2.18.1: BSD-3-Clause
- huggingface-hub 2.8.0: Apache-2.0
- humanfriendly 10.1: MIT
- idna 3.22: BSD-3-Clause
- jiter 0.21.0: MIT
- mpmath 1.3.0: BSD
- onnxruntime 1.23.2: MIT (with ThirdPartyNotices.txt)
- openai 3.74.1: Apache-2.0
- opencv-python-headless 4.11.0.86: Apache-2.0; contains FFmpeg (LGPL-2.1)
- piper-tts 1.9.2: GPL-3.0-or-later (with g2pW, Apache-2.0)
- protobuf 7.37.1: BSD-3-Clause
- pyobjc-core 12.2.1: MIT
- pyobjc-framework-applicationservices 12.2.1: MIT
- pyobjc-framework-avfoundation 12.2.1: MIT
- pyobjc-framework-cocoa 12.2.1: MIT
- pyobjc-framework-coreaudio 12.2.1: MIT
- pyobjc-framework-coremedia 12.2.1: MIT
- pyobjc-framework-coreml 12.2.1: MIT
- pyobjc-framework-coretext 12.2.1: MIT
- pyobjc-framework-quartz 12.2.1: MIT
- pyobjc-framework-security 12.2.1: MIT
- pyobjc-framework-vision 12.2.1: MIT
- pyside6-essentials 6.11.3: LGPL-3.0 (chosen among LGPL-3.0, GPL-2.0 and GPL-3.0)
- pyyaml 6.0.5: MIT
- rapidocr 3.10.1: Apache-2.0
- shiboken6 6.11.3: LGPL-3.0 (like PySide6)
- sympy 1.14.0: BSD
- tqdm 4.70.2: MPL-2.0 and MIT
- urllib3 2.8.1: MIT
<!-- fine-librerie-mac -->

## Models (not in the package: Grillo downloads them when the person asks; in development `tools\download_models.py`)

The packages up to 0.2.7 had these models inside. Since the light installer none is distributed with Grillo: each one
is downloaded from its source (Hugging Face; the Kokoro files from the kokoro-onnx releases on GitHub) at a fixed
revision, and checked against `modelli.sha256`. Their licenses and attributions stay those below.


- Whisper for faster-whisper (`Systran/faster-whisper-small`, transcription): MIT (model card).
- Kokoro-82M (the assistant's voice): Apache-2.0 (card `hexgrad/Kokoro-82M` and README of kokoro-onnx). The files
  `kokoro-v1.0.onnx` and `voices-v1.0.bin` are those published by the kokoro-onnx project (MIT) in its release
  `model-files-v1.0`; `voices-v1.0.bin` also contains the English voices used (`af_heart`, `am_michael`).
- Piper voices of the catalog (list in `grillo/model_urls.py`, downloaded at a fixed revision):
  - `it_IT-paola-medium` (the Italian default), from the `rhasspy/piper-voices` collection: CC0 training data,
    according to the voice card.
  - `it_IT-serena-medium`, from the `rhasspy/piper-voices` collection: training data
    `committa/serena-synthetic-it-27h`, CC-BY-4.0, according to the voice card.
  - `it_IT-ugo-medium`, by Einrich99 (`Einrich99/PiperTTS-UGO-Italian` on Hugging Face): CC-BY-4.0, as declared by
    the author; derived from Piper's English voice «lessac».
  - `en_US-ljspeech-medium` (the English default), from the `rhasspy/piper-voices` collection: trained from scratch on
    the LJ Speech dataset (https://keithito.com/LJ-Speech-Dataset/, readings by Linda Johnson for LibriVox), public
    domain according to the voice card and the dataset page («public domain in the US, and most likely other
    countries as well»).
  **The other Piper voices have different licenses** (for example `it_IT-riccardo-x_low` refers to the M-AILABS
  dataset; among the English ones `en_US-lessac` and `en_US-amy` refer to licenses to be read, `en_US-ryan` and
  `en_US-hfc_*` are non-commercial). Whoever adds a voice to the catalog reads its card first.
- multilingual-e5-small (`intfloat/multilingual-e5-small`, classifier of spoken commands): MIT.
- mmarco-mMiniLMv2-L12-H384-v1 (`cross-encoder/mmarco-mMiniLMv2-L12-H384-v1`, the decider on the PC): Apache-2.0.
- RapidOCR's OCR models: derived from the PaddleOCR models (Baidu), Apache-2.0, as declared in the file
  `MODEL_LICENSES.md` inside the rapidocr package. Grillo's package contains those rapidocr brings with it; the default
  OCR is Windows's, and the PP-OCRv5 models Grillo asks for when `rapidocr` is chosen are downloaded at first use, by the
  rapidocr library itself, from ModelScope (`www.modelscope.cn`), with the same license declared by PaddleOCR.

## Data and fonts

- GroundCUA (annotated screens for the detector bench, downloaded by `tools\download_groundcua.py`): MIT, according to
  its card. They are not in the repository.
- Poppins (the display font, in `tools\fonts\`, with the license text in `tools\fonts\OFL.txt`): SIL Open Font
  License 1.1.

## Where the sources of the GPL and LGPL components are

- piper-tts: https://github.com/OHF-voice/piper1-gpl
- phonemizer: https://github.com/bootphon/phonemizer
- espeak-ng: https://github.com/espeak-ng/espeak-ng
- espeakng-loader: https://github.com/thewh1teagle/espeakng-loader
- PyAV: https://github.com/PyAV-Org/PyAV and the FFmpeg built for its packages: https://github.com/PyAV-Org/pyav-ffmpeg
- FFmpeg: https://ffmpeg.org/ , x264: https://code.videolan.org/videolan/x264 , x265: https://bitbucket.org/multicoreware/x265_git
- OpenCV (opencv-python): https://github.com/opencv/opencv-python
- Qt for Python (PySide6 and shiboken6): https://code.qt.io/cgit/pyside/pyside-setup.git
