# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Da dove si scaricano i modelli di voce. Un modulo piccolo e senza importazioni pesanti: lo usano sia
grillo/tts.py sia tools/scarica_modelli.py (che deve poter girare prima di installare tutte le librerie)."""

PIPER_URL = "https://huggingface.co/rhasspy/piper-voices/resolve/{revisione}/{lang}/{loc}/{name}/{q}/{voice}{ext}"
KOKORO_URL = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/{name}"
# fp32 e non int8: l'int8 è più piccolo ma qui è 3 volte più lento, perché onnxruntime su CPU
# non ha una versione veloce delle sue convoluzioni a 8 bit (ConvInteger).
KOKORO_MODELLO, KOKORO_VOCI = "kokoro-v1.0.onnx", "voices-v1.0.bin"

# Le voci Piper italiane che stanno nel pacchetto, nell'ordine in cui le mostrano le impostazioni. nome è
# il file in modelli\piper (senza estensione); onnx e json sono i percorsi nel repository di Hugging Face,
# che tools/scarica_modelli.py scarica a una revisione fissata. Le licenze, per esteso, in THIRD_PARTY.md.
_RACCOLTA, _UGO = "rhasspy/piper-voices", "Einrich99/PiperTTS-UGO-Italian"


def _ufficiale(nome: str, qualita: str) -> dict:
    base = f"it/it_IT/{nome}/{qualita}/it_IT-{nome}-{qualita}"
    return {"repo": _RACCOLTA, "onnx": base + ".onnx", "json": base + ".onnx.json"}


VOCI_PIPER = (
    {"nome": "it_IT-paola-medium", "etichetta": "Paola", "licenza": "CC0", **_ufficiale("paola", "medium")},
    {"nome": "it_IT-serena-medium", "etichetta": "Serena", "licenza": "CC-BY-4.0", **_ufficiale("serena", "medium")},
    {"nome": "it_IT-ugo-medium", "etichetta": "Ugo", "licenza": "CC-BY-4.0", "repo": _UGO,
     "onnx": "medium/it_IT-ugo-medium.onnx", "json": "medium/it_IT-ugo-medium.onnx.json"},
)
