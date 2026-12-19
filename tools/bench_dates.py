# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Live tour of the dates and times on Windows: what the reader says where a date can be read or chosen.

    .venv\\Scripts\\python tools\\bench_dates.py --report FILE          all of it, mute
    .venv\\Scripts\\python tools\\bench_dates.py winforms wpf --report FILE

Notepad with dates written in every form, a Windows Forms window with the date and time pickers and a month
calendar, a WPF DatePicker and Calendar, the date and time fields of Edge, File Explorer with the "Date modified"
column and the Properties of a file, the calendar of the taskbar clock (Win+Alt+D), Settings > Date and time, the
Date and Time applet, Event Viewer, Alarms and Clock, and Grillo's own "what time is it".

For every step the report has what the reader asked the voice to say ("scritto", before the pronunciation) and what
the voice got ("detto", after it): the dates must arrive in words, and a date with its time as two pieces.
Only the windows of the tour change value (its own pickers); every window it opened is closed again.
About five minutes, holding keyboard and foreground: never launch it while someone uses the PC.
"""

import argparse
import collections
import datetime
import json
import logging
import os
import shutil
import subprocess
import sys
import tempfile
import time
import ctypes

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))

import outcome  # noqa: E402

if __name__ == "__main__":
    outcome.remove_old(sys.argv[1:])

from bench_system_apps import (ALT, APPS as SYSTEM_APPS, DOWN, ENTER, ESC, HOME, LEFT, RIGHT, TAB, UP,  # noqa: E402
                               WIN, CTRL, Tour, close, combo, generic, grillo, key, opened)
from cliflags import add_flag  # noqa: E402
from grillo.dictionary import Pronunciation  # noqa: E402
from grillo.reader import Reader  # noqa: E402
from grillo.reader_start import reader_present  # noqa: E402
from grillo.speech import Speaker  # noqa: E402

SHIFT, END, PGDN, PGUP = 0x10, 0x23, 0x22, 0x21
user32 = ctypes.windll.user32
WHEN = datetime.datetime(2026, 3, 5, 9, 5, 7)   # day and month below 10: the two-digit forms with a zero

LINES = """Data breve: 05/03/26
Data con anno lungo: 05/03/2026
Senza zeri: 5/3/26
Con i punti: 05.03.2026
Con i trattini: 05-03-2026
Anno prima: 2026-03-05
Mese breve: 5 mar 2026
Giorno breve: gio 05/03/2026
Primo del mese: 1° aprile 2026
Ora: 09:05
Ora con i secondi: 09:05:07
Ora col punto: ore 9.05
Data e ora: 05/03/2026 09:05
Data e ora con la virgola: 05/03/2026, 09:05:07
Data e ora ISO: 2026-03-05T09:05:07
Modificato il 05/03/26 alle 9:05 da Mario
Intervallo: 05/03/2026-12/03/2026, dalle 10:00-12:30
Non date: versione 1.10.24, voto 10/10, rapporto 16:9, indirizzo 192.168.1.1""".split("\n")


def _raw_capture(voice: Speaker) -> None:
    """voice.written: what the reader asked to say, before the pronunciation (voice.spoken has it after)."""
    voice.written = collections.deque()
    say = voice.say

    def recorded(text, *args, **kw):
        voice.written.append(" ".join(str(text).split()))
        return say(text, *args, **kw)
    voice.say = recorded


_step = Tour.step


def _step_with_written(self, name, action, *args, **kw):
    voice = self.reader.voice
    voice.wait_for(3)
    n = len(voice.written)
    s = _step(self, name, action, *args, **kw)
    s["scritto"] = list(voice.written)[n:]
    return s


Tour.step = _step_with_written


# --- the windows ------------------------------------------------------------------------------------------------

def notepad(reader, folder, name):
    file = os.path.join(folder, "grillo date.txt")
    with open(file, "w", encoding="utf-8") as f:
        f.write("\n".join(LINES) + "\n")
    t, err, before = opened(reader, name, ["notepad.exe", file], "grillo date")
    if not t:
        return err
    try:
        t.step("Ctrl+Inizio", lambda: combo(CTRL, HOME))
        t.step("Grillo+Su: riga", lambda: grillo(UP), check="5 marzo")
        for line in LINES[1:]:
            t.step(f"Giù: {line.split(':')[0]}", lambda: key(DOWN))
        t.step("Su: torna alla riga di data e ora", lambda: [key(UP) for _ in range(4)])
        t.step("Inizio", lambda: key(HOME))
        for i in range(5):
            t.step(f"Ctrl+Destra {i + 1}: parola", lambda: combo(CTRL, RIGHT))
        t.step("Maiusc+Fine: seleziona", lambda: combo(SHIFT, END))
        t.step("Fine", lambda: key(END))
        for i in range(3):
            t.step(f"Ctrl+Sinistra {i + 1}", lambda: combo(CTRL, LEFT))
        t.step("Alt+F4", lambda: combo(ALT, 0x73), wait=1.0)
    finally:
        close(t, before)
    return t


WINFORMS = r"""
Add-Type -AssemblyName System.Windows.Forms
$when = [datetime]::new(2026, 3, 5, 9, 5, 7)
$f = New-Object Windows.Forms.Form
$f.Text = 'Grillo date WinForms'; $f.Width = 700; $f.Height = 620
$y = 10
function Add-Label($text) { $l = New-Object Windows.Forms.Label; $l.Text = $text; $l.Left = 10; $l.Top = $script:y
    $l.Width = 250; $f.Controls.Add($l) }
function Add-Picker($label, $format, $custom, $updown) {
    Add-Label $label
    $p = New-Object Windows.Forms.DateTimePicker; $p.Left = 270; $p.Top = $script:y; $p.Width = 300
    $p.Format = $format; if ($custom) { $p.CustomFormat = $custom }; $p.ShowUpDown = $updown; $p.Value = $when
    $f.Controls.Add($p); $script:y += 40 }
Add-Picker 'Data breve' 'Short' $null $false
Add-Picker 'Data lunga' 'Long' $null $false
Add-Picker 'Ora' 'Time' $null $true
Add-Picker 'Data e ora' 'Custom' 'dd/MM/yy HH:mm' $false
Add-Picker 'Giorno della settimana' 'Custom' 'ddd dd MMM yyyy' $false
Add-Label 'Scadenza scritta'
$t = New-Object Windows.Forms.TextBox; $t.Left = 270; $t.Top = $y; $t.Width = 300; $t.Text = '05/03/2026 09:05'
$f.Controls.Add($t); $y += 40
$c = New-Object Windows.Forms.MonthCalendar; $c.Left = 270; $c.Top = $y; $c.SetDate($when); $f.Controls.Add($c)
$f.Add_Shown({ $f.Activate() })
[void]$f.ShowDialog()
"""

WPF = r"""
Add-Type -AssemblyName PresentationFramework
[xml]$x = @'
<Window xmlns="http://schemas.microsoft.com/winfx/2006/xaml/presentation" Title="Grillo date WPF" Width="500" Height="520">
  <StackPanel Margin="10">
    <Label Target="{Binding ElementName=Scelta}">_Data di consegna</Label>
    <DatePicker Name="Scelta" AutomationProperties.Name="Data di consegna" SelectedDate="2026-03-05"/>
    <Label>Data scritta</Label>
    <TextBox AutomationProperties.Name="Data scritta" Text="05/03/26 09:05"/>
    <Calendar Name="Cal" AutomationProperties.Name="Calendario" DisplayDate="2026-03-05" SelectedDate="2026-03-05"/>
    <TextBlock>Ultimo accesso: 05/03/2026 09:05:07</TextBlock>
  </StackPanel>
</Window>
'@
$w = [Windows.Markup.XamlReader]::Load((New-Object System.Xml.XmlNodeReader $x))
$w.Add_ContentRendered({ $w.Activate() })
[void]$w.ShowDialog()
"""

PAGE = """<!doctype html><html lang="it"><head><meta charset="utf-8"><title>Grillo date Edge</title></head><body>
<h1>Prenotazione</h1>
<p>Pubblicato il <time datetime="2026-03-05T09:05">05/03/26 alle 09:05</time>.</p>
<p>Scadenza: gio 05.03.2026, ore 9.05</p>
<label>Data <input type="date" value="2026-03-05"></label>
<label>Ora <input type="time" value="09:05"></label>
<label>Data e ora <input type="datetime-local" value="2026-03-05T09:05"></label>
<label>Mese <input type="month" value="2026-03"></label>
<label>Scritta a mano <input type="text" value="05/03/2026 09:05"></label>
<table><tr><th>Data</th><th>Ora</th><th>Evento</th></tr>
<tr><td>05/03/2026</td><td>09:05</td><td>Arrivo</td></tr>
<tr><td>06/03/2026</td><td>18:30</td><td>Partenza</td></tr></table>
</body></html>"""


def _script(folder: str, name: str, text: str) -> list[str]:
    path = os.path.join(folder, name)
    with open(path, "w", encoding="utf-8-sig") as f:
        f.write(text)
    return ["powershell.exe", "-NoProfile", "-STA", "-ExecutionPolicy", "Bypass", "-WindowStyle", "Hidden",
            "-File", path]


def winforms(reader, folder, name):
    t, err, before = opened(reader, name, _script(folder, "date_winforms.ps1", WINFORMS), "grillo date winforms",
                            wait=25)
    if not t:
        return err
    try:
        time.sleep(1.0)
        t.step("Grillo+Tab: primo selettore", lambda: grillo(TAB), check="5 marzo")
        for picker in ("Data breve", "Data lunga", "Ora", "Data e ora", "Giorno della settimana"):
            t.step(f"{picker}: Destra (campo dopo)", lambda: key(RIGHT))
            t.step(f"{picker}: Destra (ancora)", lambda: key(RIGHT))
            t.step(f"{picker}: Sinistra (torna)", lambda: key(LEFT))
            t.step(f"{picker}: Su (cambia)", lambda: key(UP))
            t.step(f"{picker}: Giù (torna)", lambda: key(DOWN))
            t.step(f"{picker}: Grillo+Tab", lambda: grillo(TAB))
            if picker == "Data breve":  # the drop-down calendar: the native one of Windows, not the one of WinForms
                t.step("Alt+Giù: apre il calendario", lambda: combo(ALT, DOWN), wait=1.2)
                for k, label in ((RIGHT, "Destra"), (DOWN, "Giù"), (PGDN, "Pagina giù")):
                    t.step(f"Calendario a discesa: {label}", lambda k=k: key(k))
                t.step("Esc: chiude il calendario", lambda: key(ESC), wait=1.0)
            t.step(f"Tab dopo {picker}", lambda: key(TAB))
        t.step("Testo: Grillo+Su (riga)", lambda: grillo(UP), check="5 marzo")
        t.step("Testo: Ctrl+Destra", lambda: combo(CTRL, RIGHT))
        t.step("Tab: calendario", lambda: key(TAB), check="marzo")
        for k, label, said in ((RIGHT, "Destra", "6 marzo"), (DOWN, "Giù", "13 marzo"), (PGDN, "Pagina giù", "aprile"),
                               (LEFT, "Sinistra", "12 aprile")):
            t.step(f"Calendario: {label}", lambda k=k: key(k), check=said)
        t.read_window()
    finally:
        close(t, before)
    return t


def _tab_to(t: Tour, fragment: str, most: int = 8) -> bool:
    """Tab until the focus is of a class with the fragment (a day of a calendar)."""
    for i in range(most):
        s = t.step(f"Tab {i + 1} verso {fragment}", lambda: key(TAB))
        if fragment.lower() in str(s.get("focus_classe") or "").lower():
            return True
    t.notes.append(f"never reached {fragment} with Tab")
    return False


def _days(t: Tour, prefix: str) -> None:
    for k, label in ((RIGHT, "Destra"), (DOWN, "Giù"), (LEFT, "Sinistra"), (UP, "Su"), (PGDN, "Pagina giù")):
        t.step(f"{prefix}: {label}", lambda k=k: key(k))


def wpf(reader, folder, name):
    t, err, before = opened(reader, name, _script(folder, "date_wpf.ps1", WPF), "grillo date wpf", wait=25)
    if not t:
        return err
    try:
        time.sleep(1.0)
        t.step("Tab: data di consegna", lambda: key(TAB))
        t.step("Grillo+Tab", lambda: grillo(TAB), check="5 marzo")
        t.step("Grillo+Su: riga", lambda: grillo(UP))
        if _tab_to(t, "CalendarDayButton"):
            _days(t, "Calendario")
        t.read_window()
    finally:
        close(t, before)
    return t


def taskbar_calendar(reader, folder, name):
    t = Tour(name, reader, user32.GetForegroundWindow())
    t.front = lambda: True
    t.step("Win+Alt+D: apre", lambda: combo(WIN, ALT, ord("D")), wait=2.0, until=4)
    t.hwnd = user32.GetForegroundWindow()
    try:
        if _tab_to(t, "CalendarViewDayItem"):
            _days(t, "Giorni")
            # back to the month of today, then up into the days the grid shows of the month before
            t.step("Giorni: Pagina su", lambda: key(PGUP))
            for i in range(3):
                t.step(f"Giorni: Su {i + 1}", lambda: key(UP), check="novembre|dicembre")
    finally:
        key(ESC)
        time.sleep(0.5)
        reader.voice.silence()
    return t


def edge(reader, folder, name):
    page = os.path.join(folder, "date.html")
    with open(page, "w", encoding="utf-8") as f:
        f.write(PAGE)
    profile_dir = os.path.join(folder, "edge-profilo")
    exe = next((p for p in (r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
                            r"C:\Program Files\Microsoft\Edge\Application\msedge.exe") if os.path.exists(p)), None)
    if not exe:
        return "Edge is not installed"
    command = [exe, f"--user-data-dir={profile_dir}", "--no-first-run", "--no-default-browser-check",
               "--disable-features=msImplicitSignin", "--new-window", page]
    t, err, before = opened(reader, name, command, "grillo date edge", wait=30)
    if not t:
        return err
    try:
        time.sleep(3.0)
        t.step("Ctrl+Inizio", lambda: combo(CTRL, HOME), wait=1.5)
        for i in range(9):
            t.step(f"Giù {i + 1}: lettura", lambda: key(DOWN))
        for i in range(6):
            t.step(f"Tab {i + 1}: campo", lambda: key(TAB), wait=1.2)
            if i < 4:
                t.step(f"Tab {i + 1}: Su (cambia)", lambda: key(UP))
                t.step(f"Tab {i + 1}: Grillo+Tab", lambda: grillo(TAB))
        t.read_window()
    finally:
        close(t, before)
        try:
            subprocess.run(["taskkill", "/F", "/T", "/FI", "WINDOWTITLE eq grillo date edge*"], capture_output=True)
        except Exception:
            pass
    return t


def explorer(reader, folder, name):
    where = os.path.join(folder, "grillo cartella date")
    os.mkdir(where)
    stamp = WHEN.timestamp()
    for i, f in enumerate(("alfa.txt", "beta.txt", "gamma.txt")):
        p = os.path.join(where, f)
        with open(p, "w") as h:
            h.write("x" * (i + 1))
        os.utime(p, (stamp + i * 86400 * 40, stamp + i * 86400 * 40))
    t, err, before = opened(reader, name, ["explorer.exe", where], "grillo cartella date")
    if not t:
        return err
    try:
        time.sleep(1.5)
        t.step("Ctrl+Maiusc+6: dettagli", lambda: combo(CTRL, SHIFT, ord("6")), wait=1.2)
        t.step("Giù: file", lambda: key(DOWN))
        t.step("Giù: file", lambda: key(DOWN))
        t.step("Grillo+Tab", lambda: grillo(TAB), check="marzo|aprile")
        t.step("Alt+Invio: proprietà", lambda: combo(ALT, ENTER), wait=2.0)
        t.read_window()
        t.step("Ctrl+Tab: Dettagli", lambda: [combo(CTRL, TAB), combo(CTRL, TAB)], wait=1.2)
        t.read_window()
        t.step("Esc: chiude proprietà", lambda: key(ESC), wait=1.0)
        t.read_window()
    finally:
        close(t, before)
    return t


def read_time(reader, folder, name):
    t = Tour(name, reader, 0)
    t.front = lambda: True
    t.step("Che ore sono (Grillo)", reader.read_time, check="Sono le")
    return t


APPS = {
    "blocconote": notepad,
    "winforms": winforms,
    "wpf": wpf,
    "edge": edge,
    "esplora": explorer,
    "calendario_barra": taskbar_calendar,
    "impostazioni_data": generic("ms-settings:dateandtime", "impostazioni|settings", tabs=6, arrows=0, settle=2,
                                 click=False),
    "data_ora": SYSTEM_APPS["data_ora"],
    "visualizzatore_eventi": SYSTEM_APPS["visualizzatore_eventi"],
    "sveglie": generic("ms-clock:", "sveglie|alarms", tabs=5, settle=2, click=False),
    "che_ore_sono": read_time,
}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split(chr(10))[0])
    parser.add_argument("which", nargs="*", help=f"which (default: all): {', '.join(APPS)}")
    add_flag(parser, "--play", "--suona", action="store_true", help="with the real voice", dest="play")
    parser.add_argument("--report", metavar="FILE", help="everything said, per window (JSON)")
    add_flag(parser, "--outcome", "--esito", metavar="FILE", help="the outcome per step", dest="outcome")
    args = parser.parse_args()
    unknown = [a for a in args.which if a not in APPS]
    if unknown:
        sys.exit(f"unknown: {unknown}")
    logging.basicConfig(level=logging.WARNING)
    sys.stdout.reconfigure(line_buffering=True)
    voice = Speaker(mute=not args.play)
    voice.pronunciation = Pronunciation([])
    voice.spoken = collections.deque()
    _raw_capture(voice)
    reader = Reader(voice=voice, also_injected=True, with_receivers=False)
    if not reader.ready_flag():
        sys.exit("The reader did not start")
    before = reader_present(True)
    folder = tempfile.mkdtemp(prefix="grillo_date_")
    report: dict[str, dict] = {}
    steps: list[dict] = []
    try:
        for name in args.which or list(APPS):
            try:
                result = APPS[name](reader, folder, name)
            except Exception as e:
                result = repr(e)
            if isinstance(result, str):
                report[name] = {"errore": result}
                steps.append({"nome": f"{name}: avvio", "ok": False, "detto": result})
                print(f"== {name}: NOT RUN, {result}")
                continue
            report[name] = {"note": result.notes, "passi": result.steps}
            steps += [{"nome": f"{name}: {s['passo']}", "ok": bool(s.get("ok")),
                       "detto": " | ".join(map(str, s.get("detto", [])))[:300]} for s in result.steps]
            print(f"== {name}: {sum(bool(s.get('ok')) for s in result.steps)}/{len(result.steps)} ok")
            if args.report:
                with open(args.report, "w", encoding="utf-8") as f:
                    json.dump(report, f, ensure_ascii=False, indent=1)
    finally:
        reader_present(before)
        reader.keys.close()
        time.sleep(0.5)
        shutil.rmtree(folder, ignore_errors=True)
    sys.exit(outcome.write(args.outcome, "date", outcome.unique_names(steps)))


if __name__ == "__main__":
    main()
