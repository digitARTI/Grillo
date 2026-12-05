# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Da dove si scaricano i modelli di voce. Un modulo piccolo e senza importazioni pesanti: lo usano sia
grillo/tts.py sia tools/scarica_modelli.py (che deve poter girare prima di installare tutte le librerie)."""

PIPER_URL = "https://huggingface.co/rhasspy/piper-voices/resolve/{revisione}/{lang}/{loc}/{name}/{q}/{voice}{ext}"
KOKORO_URL = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/{name}"
# fp32 e non int8: l'int8 è più piccolo ma qui è 3 volte più lento, perché onnxruntime su CPU
# non ha una versione veloce delle sue convoluzioni a 8 bit (ConvInteger).
KOKORO_MODELLO, KOKORO_VOCI = "kokoro-v1.0.onnx", "voices-v1.0.bin"

# Le voci Piper del catalogo, una tupla per lingua, nell'ordine in cui le mostrano le impostazioni: VOCI_PIPER
# le italiane, VOCI_PIPER_INGLESI le inglesi (CATALOGO_PIPER per lingua, TUTTE_LE_VOCI_PIPER tutte: vanno
# tutte nel pacchetto, le impostazioni mostrano quelle della lingua di Grillo). nome è il file in
# modelli\piper (senza estensione); onnx e json sono i percorsi nel repository di Hugging Face, fermo alla
# revisione in REVISIONI_PIPER. sha256 e dimensione dicono come devono essere i file: li usano sia
# tools/scarica_modelli.py (il pacchetto) sia grillo/scarica_voci.py (le voci che mancano a chi ha già
# Grillo). Devono combaciare con modelli.sha256 (lo controlla tests/test_voci.py). Le licenze in THIRD_PARTY.md.
_RACCOLTA, _UGO = "rhasspy/piper-voices", "Einrich99/PiperTTS-UGO-Italian"
REVISIONI_PIPER = {  # commit dei repository di Hugging Face
    _RACCOLTA: "9642c3d66c983be64ac78d7c95eaa30aee17f638",  # al 2026-12-03
    _UGO: "9866449b3c8ff677289816ffbb784709a5662a43",       # al 2026-12-04
}
HF_URL = "https://huggingface.co/{repo}/resolve/{revisione}/{file}"


def _ufficiale(nome: str, qualita: str, loc: str = "it_IT") -> dict:
    base = f"{loc.split('_')[0]}/{loc}/{nome}/{qualita}/{loc}-{nome}-{qualita}"
    return {"repo": _RACCOLTA, "onnx": base + ".onnx", "json": base + ".onnx.json"}


VOCI_PIPER = (
    {"nome": "it_IT-paola-medium", "etichetta": "Paola", "lingua": "it", "licenza": "CC0", **_ufficiale("paola", "medium"),
     "sha256": {"onnx": "f9b8658aa8c01f8280aa88488f6e7643a639b6225a81514c40440a01f6364a20",
                "json": "10e46e8534dd2d4051f1534ba6542f189f854454acea44a6d45ff464a83260fa"},
     "dimensione": {"onnx": 63221984, "json": 6114}},
    {"nome": "it_IT-serena-medium", "etichetta": "Serena", "lingua": "it", "licenza": "CC-BY-4.0", **_ufficiale("serena", "medium"),
     "sha256": {"onnx": "fe4e26b2c1236e2a44d2e295cad564d94a0d8b0a9fca1ccdfd70dd4af3116eb5",
                "json": "14cb4995874138b2792ae07753b5540942124761af9ae6609f9b520f28837881"},
     "dimensione": {"onnx": 63516051, "json": 5254}},
    {"nome": "it_IT-ugo-medium", "etichetta": "Ugo", "lingua": "it", "licenza": "CC-BY-4.0", "repo": _UGO,
     "onnx": "medium/it_IT-ugo-medium.onnx", "json": "medium/it_IT-ugo-medium.onnx.json",
     "sha256": {"onnx": "8be36a89f0f11f8a87751e7cf25ae5c07d1ff1c46c3ccb0fd3541102a1e9476d",
                "json": "c317d2dc05042750dab17b5e49a4af0662dd6671810cf72b7729ee1c7cf23dc8"},
     "dimensione": {"onnx": 63516050, "json": 5094}},
)
VOCI_PIPER_INGLESI = (
    # Dati di addestramento: LJ Speech, di pubblico dominio; addestrata da zero (scheda della voce).
    {"nome": "en_US-ljspeech-medium", "etichetta": "Linda", "lingua": "en", "licenza": "dominio pubblico",
     **_ufficiale("ljspeech", "medium", "en_US"),
     "sha256": {"onnx": "6f52a751e2349abe7a76735eb09dc1875298c77ea2342ffd2fef79ff81b87f22",
                "json": "141d612cc0a95ed7efc1ca936b845c2364967f2e9217c5dbfcf69fc4d6c65860"},
     "dimensione": {"onnx": 63531379, "json": 4972}},
)
CATALOGO_PIPER = {"it": VOCI_PIPER, "en": VOCI_PIPER_INGLESI}
TUTTE_LE_VOCI_PIPER = VOCI_PIPER + VOCI_PIPER_INGLESI
