# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Da dove si scaricano i modelli di voce. Un modulo piccolo e senza importazioni pesanti: lo usano sia
grillo/tts.py sia tools/scarica_modelli.py (che deve poter girare prima di installare tutte le librerie)."""

PIPER_URL = "https://huggingface.co/rhasspy/piper-voices/resolve/{revisione}/{lang}/{loc}/{name}/{q}/{voice}{ext}"
KOKORO_URL = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/{name}"
# fp32 e non int8: l'int8 è più piccolo ma qui è 3 volte più lento, perché onnxruntime su CPU
# non ha una versione veloce delle sue convoluzioni a 8 bit (ConvInteger).
KOKORO_MODELLO, KOKORO_VOCI = "kokoro-v1.0.onnx", "voices-v1.0.bin"
