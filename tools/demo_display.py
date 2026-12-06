# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Shows all of Grillo's states on the display, without a microphone or the model.

    .venv\\Scripts\\python tools\\demo_display.py [COM7]

Close Grillo before launching it: the serial port can be used by only one program.
"""

import json
import math
import random
import sys
import threading
import time

import serial

port = sys.argv[1] if len(sys.argv) > 1 else "COM7"
ser = serial.Serial()
ser.port, ser.baudrate, ser.timeout = port, 115200, 0.1
ser.dtr = ser.rts = False
ser.open()
lock = threading.Lock()
started = time.time()
stop = threading.Event()


def tx(**msg) -> None:
    with lock:
        ser.write((json.dumps(msg, ensure_ascii=False) + "\n").encode())


def ping() -> None:
    while True:
        tx(t="ping", time=time.strftime("%H:%M"), cpu=random.randint(8, 30), ram=45)
        time.sleep(2)


def levels(seconds: float, speech: bool) -> None:
    end = time.time() + seconds
    while time.time() < end:
        t = time.time()
        v = 55 + 40 * math.sin(t * 9) * math.sin(t * 2.3) if speech else 30 + 60 * abs(math.sin(t * 3)) * random.random()
        tx(t="level", v=max(0, min(100, int(v))))
        time.sleep(0.06)
    tx(t="level", v=0)


def events() -> None:
    buf = b""
    while not stop.is_set():
        try:
            buf += ser.read(256)
        except serial.SerialException:
            return
        while b"\n" in buf:
            line, buf = buf.split(b"\n", 1)
            if b'"hello"' in line and time.time() - started > 3:
                print("  ATTENZIONE: il display si è riavviato")
            elif line.startswith(b"{") and b'"hello"' not in line:
                print("  dal display:", line.decode(errors="replace"))


threading.Thread(target=ping, daemon=True).start()
threading.Thread(target=events, daemon=True).start()

steps = [
    ("Riposo", lambda: (tx(t="state", s="idle", msg="", icon=""), time.sleep(4))),
    ("Ascolto: spia microfono", lambda: (tx(t="state", s="listening", msg="Ti ascolto", icon="mic"), levels(5, False))),
    ("Testo dell'utente", lambda: (tx(t="text", role="user", msg="Che tempo fa domani a Milano?"), time.sleep(0.5))),
    ("Ragionamento: spia puntini", lambda: (tx(t="state", s="thinking", msg="Ci penso", icon="dots"), time.sleep(4))),
    ("Strumento: spia ingranaggio", lambda: (tx(t="state", s="thinking", msg="Apri web...", icon="gear"), time.sleep(3))),
    ("Risposta: spia altoparlante", lambda: (tx(t="text", role="grillo", msg="Domani a Milano è previsto sole al mattino e qualche nuvola nel pomeriggio, con massime intorno ai 21 gradi. Perfetto per una passeggiata!"),
                          tx(t="state", s="speaking", msg="", icon="speaker"), levels(7, True))),
    ("Non ho sentito: spia ? gialla", lambda: (tx(t="state", s="idle", msg="Non ho sentito niente", icon="question"), time.sleep(3))),
    ("Conferma (prova a toccare un pulsante)", lambda: (tx(t="state", s="confirm", msg="Chiudo Microsoft Excel: le modifiche non salvate andranno perse.", icon=""), time.sleep(8))),
    ("Confermato: spia ✓ verde", lambda: (tx(t="state", s="thinking", msg="Ok, procedo", icon="check"), time.sleep(3))),
    ("Annullato: spia × rossa", lambda: (tx(t="state", s="thinking", msg="Annullato", icon="cross"), time.sleep(3))),
    ("Errore: spia ! rossa", lambda: (tx(t="state", s="error", msg="Il mio cervello non risponde", icon="alert"), time.sleep(3))),
    ("A riposo: dopo 30 s di silenzio la sfera torna al centro", lambda: (tx(t="state", s="idle", msg="", icon=""), time.sleep(34))),
]
for name, step in steps:
    print(name)
    step()
stop.set()
time.sleep(0.3)
ser.close()
