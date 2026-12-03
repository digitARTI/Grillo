# Componenti di terzi e loro licenze

Grillo è distribuito con la licenza GPL-3.0-or-later (file `LICENSE`). Usa le librerie, i modelli e i
font elencati qui sotto, ognuno con la sua licenza.

**Come è stato controllato.** Il 3 dicembre 2026 le licenze delle librerie sono state lette dai
metadati pubblicati su PyPI (versione indicata) e quelle dei modelli dalle schede su Hugging Face e
dai repository di origine. Cambiano da una versione all'altra: prima di distribuire un pacchetto
con i modelli dentro vanno ricontrollate (per le librerie: `pip-licenses` nel `.venv`). Dove manca
la certezza c'è scritto «da verificare».

## Librerie Python (`requirements.txt`)

- openai 3.63.0: Apache-2.0
- httpx 0.29.0: BSD-3-Clause
- python-dotenv 1.2.4: BSD-3-Clause
- pyserial 3.5: BSD
- sounddevice 0.5.6: MIT
- numpy 2.5.5: BSD-3-Clause, con parti 0BSD, MIT, Zlib e CC0-1.0
- faster-whisper 1.2.1: MIT
- piper-tts 1.8.0: GPL-3.0-or-later, compatibile con la GPL-3.0 di Grillo. Il fonemizzatore che porta
  con sé (espeak-ng) ha una sua licenza, da verificare, che va rispettata nei pacchetti.
- kokoro-onnx 0.6.1: MIT (dal repository del progetto; i metadati di PyPI non la riportano)
- psutil 7.2.2: BSD-3-Clause
- pyperclip 1.11.0: BSD
- pycaw 20260927: MIT
- comtypes 1.5.0: MIT
- pywin32 312: PSF
- pillow 13.0.0: MIT-CMU
- winrt-runtime 4.2.1 e gli altri `winrt-*`: MIT (controllato su winrt-runtime, gli altri da verificare)
- rapidocr 3.10.0: Apache-2.0
- pynacl 1.6.2: Apache-2.0 (verifica la firma degli aggiornamenti)
- PySide6-Essentials 6.12.1 (Qt per Python): LGPL-3.0, oppure GPL-2.0 o GPL-3.0, a scelta. Il pacchetto per
  l'installazione include le librerie Qt come file separati e sostituibili, come richiede la LGPL.

Le versioni sono quelle più recenti al momento del controllo, non quelle fissate: `requirements.txt`
non fissa le versioni.

## Modelli (scaricati o messi nel pacchetto in `modelli\`)

- Whisper per faster-whisper (`Systran/faster-whisper-small`, trascrizione): MIT.
- Kokoro-82M (`hexgrad/Kokoro-82M`, voce dell'assistente): Apache-2.0. I file `kokoro-v1.0.onnx` e
  `voices-v1.0.bin` sono quelli del progetto kokoro-onnx (MIT): da verificare nel suo elenco dei file.
- Voce Piper `it_IT-paola-medium` (voce di ripiego e predefinita): dati di addestramento CC0, secondo la
  scheda del modello. **Le altre voci Piper hanno licenze diverse** (per esempio `it_IT-riccardo-x_low`
  rimanda al dataset M-AILABS: «See URL»). Chi cambia voce deve leggere la scheda di quella voce.
- multilingual-e5-small (`intfloat/multilingual-e5-small`, classificatore dei comandi detti): MIT.
- mmarco-mMiniLMv2-L12-H384-v1 (`cross-encoder/mmarco-mMiniLMv2-L12-H384-v1`, decisore sul PC): Apache-2.0.
- Modelli di OCR di rapidocr (PP-OCRv5): Apache-2.0, da verificare nel repository dei modelli.

## Dati e font

- GroundCUA (schermate annotate per il banco dei rilevatori, scaricate da `tools\scarica_groundcua.py`):
  MIT, secondo la sua scheda. Non sono nel repository.
- Poppins (font del display, in `tools\fonts\`, con il testo della licenza in `tools\fonts\OFL.txt`):
  SIL Open Font License 1.1.
