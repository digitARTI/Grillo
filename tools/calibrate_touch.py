# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Calibra il touch del display: compaiono delle crocette agli angoli da toccare.

    .venv\\Scripts\\python tools\\calibrate_touch.py [COM7]

I valori restano salvati nella scheda. Chiudi Grillo prima di lanciarla.
"""

import json
import sys
import time

import serial

port = sys.argv[1] if len(sys.argv) > 1 else "COM7"
ser = serial.Serial()
ser.port, ser.baudrate, ser.timeout = port, 115200, 0.2
ser.dtr = ser.rts = False
ser.open()
ser.write((json.dumps({"t": "calibrate"}) + "\n").encode())
print("Tocca il centro di ogni crocetta sul display, una alla volta (hai 2 minuti)...")
buf, end = b"", time.time() + 120
while time.time() < end:
    buf += ser.read(256)
    if b'"calibrated"' in buf:
        print("Fatto: calibrazione salvata sul display.")
        break
else:
    print("Tempo scaduto: nessuna calibrazione ricevuta.")
ser.close()
