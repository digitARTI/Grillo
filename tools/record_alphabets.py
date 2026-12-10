# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Records the spelling alphabets with the reader's voice, to listen to them before a release.

    .venv\\Scripts\\python tools\\record_alphabets.py --language it --engine piper --out C:\\alfabeti
    ... --engine onecore | sapi5         the Windows voices (--voice: a name, or a piece of the name)
    ... --models C:\\path\\modelli         where modelli\\piper is (the models are not in the repository)
    ... --durations                      also prints how long each piece lasts

One WAV per alphabet, <language>-<engine>-<alphabet>.wav: for each letter a-z its word of the
alphabet (the letter's name where the alphabet has none), then the names of the letters a-z,
the accented letters, the word for capitals and the digits. English has only NATO.

The audio is the reader's own: a muted Speaker (it plays nothing) says each piece as the reader
spells it (raw, written, at the spelling speed, with the spelling pause after it), and what would
have gone to the speakers is written to the file instead. Windows only.
"""

import argparse
import json
import logging
import os
import sys
import tempfile
import time
import wave
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

ENGINES = ("piper", "onecore", "sapi5")


def _settings_file(language: str, engine: str, voice: str) -> Path:
    """A settings file of its own, so the user's file is neither read nor changed."""
    values = {"general.language": language, "reader.engine": engine}
    if voice:
        values[{"piper": "reader.voice_piper", "onecore": "reader.voice_onecore",
                "sapi5": "reader.voice_sapi5"}[engine]] = voice
    folder = Path(tempfile.mkdtemp(prefix="grillo-alfabeti-"))
    f = folder / "settings.json"
    f.write_text(json.dumps({"version": 2, "values": values}), encoding="utf-8")
    return f


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--language", choices=("it", "en"), required=True)
    p.add_argument("--engine", choices=ENGINES, required=True)
    p.add_argument("--out", required=True, type=Path)
    p.add_argument("--voice", default="", help="the voice (default: the reader's for the language)")
    p.add_argument("--models", type=Path, help="the folder with piper\\ inside (default: the repository's modelli)")
    p.add_argument("--durations", action="store_true", help="print the duration of each piece")
    args = p.parse_args()

    # Before importing grillo: the settings are read at import time.
    os.environ["GRILLO_SETTINGS"] = str(_settings_file(args.language, args.engine, args.voice))
    os.environ.pop("READER_ENGINE", None)
    os.environ.pop("LETTORE_MOTORE", None)

    logging.basicConfig(level=logging.WARNING, format="%(message)s")
    logging.getLogger("grillo.speech").setLevel(logging.INFO)  # which voice is speaking

    import numpy as np

    from grillo import spelling
    from grillo.config import CONFIG
    from grillo.i18n import set_language
    from grillo.settings import read
    from grillo.speech import Speaker

    set_language(args.language)
    if args.models:
        models = args.models.parent if args.models.name.lower() == "piper" else args.models
        object.__setattr__(CONFIG, "models_dir", models)  # frozen: the reader's voice looks for piper\ there

    class Recorder(Speaker):
        """The muted Speaker without its consumer: the audio stays in _audio and is taken from here."""

        def _injected(self, hz: int):
            return None

        def render(self, text: str, **how) -> np.ndarray:
            self.say(text, interrupt=False, **how)
            end = time.monotonic() + 60
            while self._queue.unfinished_tasks and time.monotonic() < end:
                time.sleep(0.005)
            with self._lock:
                pcm, self._audio = self._audio, np.zeros(0, np.int16)
            return pcm

    speaker = Recorder(mute=True)
    if not speaker._ready.wait(120) or not speaker._hz:
        print("The reader voice did not start", file=sys.stderr)
        return 1
    used = speaker.engine
    if used != args.engine:  # a file named after an engine must have that engine's voice
        print(f"The voice that speaks is {used}, not {args.engine} (no voice of the language, or no model): "
              "nothing recorded", file=sys.stderr)
        return 2

    data = spelling.load(args.language)
    capital = spelling._capital_parts(data)[0]
    letters = [chr(c) for c in range(ord("a"), ord("z") + 1)]
    names = [data["letters"][c] for c in letters]
    common = names + list(data["accented"].values()) + [capital] + list("0123456789")
    rate, pause = read("reader.spelling_rate"), read("reader.spelling_pause")
    how = {"raw": True, "written": True, "remember": False, "speed_offset": rate, "pause_ms": pause}
    hz = speaker._hz
    pause_samples = int(hz * pause / 1000)

    args.out.mkdir(parents=True, exist_ok=True)
    print(f"Voice: {used}, {hz} Hz, rate {speaker.speed}{rate:+d}, pause {pause} ms")
    written = []
    for alphabet in (("nato",) if args.language == "en" else spelling.ALPHABETS):
        words = data["alphabets"][alphabet]
        series = [words.get(c, data["letters"][c]) for c in letters] + common
        parts = []
        for piece in series:
            pcm = speaker.render(piece, **how)
            parts.append(pcm)
            if args.durations:
                speech = max(0, len(pcm) - pause_samples) / hz * 1000
                print(f"  {alphabet:12s} {piece!r:28s} {speech:5.0f} ms" + ("   EMPTY" if not len(pcm) else ""))
        f = args.out / f"{args.language}-{args.engine}-{alphabet}.wav"
        with wave.open(str(f), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(hz)
            w.writeframes(np.concatenate(parts).astype("<i2").tobytes())
        written.append(f)
    for f in written:
        print(f)
    return 0


if __name__ == "__main__":
    sys.exit(main())
