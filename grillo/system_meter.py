# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""System meter: measures once a second the quantities that Task Manager draws in its performance charts.

Grillo cannot read the drawn history, so it measures the same quantities itself, while Task Manager is in use.

Keys of the history (stable strings, used by the chart explorer):
    "cpu"                    percent, PDH "Processor Utility" like Task Manager (psutil reads lower)
    "memory_percent"         percent of physical memory in use
    "memory_gb"              GB of physical memory in use
    "disk_time:N"            active time of physical disk N, 100 - % Idle Time like Task Manager (0 to 100)
    "disk_read:N"            bytes per second read from disk N
    "disk_write:N"           bytes per second written to disk N
    "net_send:NAME"          bits per second sent, NAME as in psutil
    "net_recv:NAME"          bits per second received
    "gpu:LUID:ENGTYPE"       percent of the busiest engine of a type, ENGTYPE as PDH names it ("3D", "VideoDecode"...)
    "gpu_shared:LUID"        bytes of shared GPU memory in use

On macOS the quantities are those of Activity Monitor: their keys are in grillo/mac/meter.py.

A key missing on this machine (no GPU counters, a vanished network card) is not an error: it does not
appear, and a key that appears late has a history that starts when it appeared.

The core (Meter, MeterControl) is pure and takes its sources by injection. Only pdh_source() and
psutil_source() need Windows (pywin32) or psutil, imported lazily so that this module loads everywhere.
"""

import logging
import re
import sys
import threading
import time
from collections import deque
from collections.abc import Callable

log = logging.getLogger("grillo.system_meter")

HISTORY = 600
INTERVAL = 1.0
STOP_AFTER = 60.0  # seconds without Task Manager before the meter stops
MONITORS = {"taskmgr", "activity monitor"}  # the programs whose charts it is for (app_modules/programs.name)

Source = Callable[[], dict[str, float]]


def _stock_sources() -> list[Source]:
    if sys.platform == "darwin":
        from .mac import meter

        return [meter.source()]
    return [pdh_source(), psutil_source()]


class Meter:
    """Keeps a ring of HISTORY values per key, fed once a second by its sources."""

    def __init__(self, sources: list[Source] | None = None, clock=time.monotonic):
        self._sources = sources if sources is not None else _stock_sources()
        self._clock = clock
        self._data: dict[str, deque[float | None]] = {}
        self._lock = threading.Lock()
        self._failed: set[int] = set()  # sources already written to the log
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def sample(self) -> None:
        """One value per key: a key already known that this sample did not give (a failed source, a counter
        not readable now) gets None, so every ring keeps one point per sample and the time axis stays true."""
        given: dict[str, float] = {}
        for index, source in enumerate(self._sources):
            try:
                values = source()
            except Exception as e:
                if index not in self._failed:
                    self._failed.add(index)
                    log.debug("meter source %d failed: %s: %s", index, type(e).__name__, e)
                continue
            given.update((k, float(v)) for k, v in values.items() if v is not None)
        with self._lock:
            for key, ring in self._data.items():
                if key not in given:
                    ring.append(None)
            for key, value in given.items():
                ring = self._data.get(key)
                if ring is None:
                    ring = self._data[key] = deque(maxlen=HISTORY)
                ring.append(value)

    def history(self, key: str) -> list[float | None]:
        """The values of the key, oldest first (at most HISTORY), None for a sample that missed it; [] if the
        key does not exist."""
        with self._lock:
            return list(self._data.get(key, ()))

    def keys(self) -> set[str]:
        with self._lock:
            return set(self._data)

    @property
    def running(self) -> bool:
        return self._thread is not None and self._thread.is_alive() and not self._stop.is_set()

    def start(self) -> None:
        """Starts from scratch, like Task Manager's own history: the rings are cleared and the sources reset
        (a source may have a `reset()` that drops its baselines), so no rate spans the time it was stopped."""
        thread = self._thread
        if thread is not None and thread.is_alive():
            # Already running, or told to stop but still inside a sample: never two threads at once, and never
            # a wait here (the reader calls this): the next tick tries again.
            return
        with self._lock:
            self._data.clear()
        self._failed.clear()
        for source in self._sources:
            reset = getattr(source, "reset", None)
            if reset is not None:
                try:
                    reset()
                except Exception as e:
                    log.debug("meter source reset failed: %s: %s", type(e).__name__, e)
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, args=(self._stop,), name="misura-grafici", daemon=True)
        self._thread.start()

    def stop(self, wait: bool = True) -> None:
        """Stops the thread. With wait=False it only signals (it never blocks); the thread is kept while alive."""
        self._stop.set()
        thread = self._thread
        if thread is None:
            return
        if wait and thread is not threading.current_thread():
            thread.join(timeout=5)
        if not thread.is_alive():
            self._thread = None

    def _run(self, stop: threading.Event) -> None:
        next_at = self._clock()
        while not stop.is_set():
            self.sample()
            next_at += INTERVAL
            wait = next_at - self._clock()
            if wait < 0:  # late (sleep, slow source): do not try to catch up
                next_at = self._clock()
                wait = 0
            stop.wait(wait)


class MeterControl:
    """Decides when the meter runs, without threads of its own: the reader calls tick() at every change of the
    foreground and from a 10 second timer. It starts the meter when Task Manager is in the foreground (or
    `always`), and stops it when Task Manager has been gone for STOP_AFTER seconds and `always` is off."""

    def __init__(self, meter: Meter):
        self._meter = meter
        self._dead_since: float | None = None

    def tick(self, foreground_program: str, taskmgr_alive: bool, always: bool, now: float) -> None:
        if taskmgr_alive:
            self._dead_since = None
        elif self._dead_since is None:
            self._dead_since = now
        if always or foreground_program in MONITORS:
            if not self._meter.running:
                self._meter.start()
            return
        if self._meter.running and self._dead_since is not None and now - self._dead_since >= STOP_AFTER:
            self._meter.stop(wait=False)


# ---- parsing of the PDH instance names ----

_GPU_ENGINE = re.compile(r"luid_(0x[0-9a-fA-F]+_0x[0-9a-fA-F]+)_phys_(\d+)_eng_(\d+)_engtype_(.+)$")
_GPU_LUID = re.compile(r"luid_(0x[0-9a-fA-F]+_0x[0-9a-fA-F]+)")


def _parse_gpu_engine(instance: str) -> tuple[str, str, str, str] | None:
    """"pid_1_luid_0x0_0xAB_phys_0_eng_2_engtype_3D" -> ("0x0_0xAB", "0", "2", "3D"): LUID, physical adapter,
    engine and engine type."""
    m = _GPU_ENGINE.search(instance)
    return (m.group(1), m.group(2), m.group(3), m.group(4)) if m else None


def _disk_number(instance: str) -> str | None:
    """"0 C:" -> "0"; "_Total" -> None."""
    first = instance.split(" ", 1)[0]
    return first if first.isdigit() else None


# ---- real sources (Windows / psutil) ----

CPU_PATH = r"\Processor Information(_Total)\% Processor Utility"
DISK_IDLE_PATH = r"\PhysicalDisk(*)\% Idle Time"  # active time = 100 - idle; % Disk Time is queue based
_DISK_PATHS = {
    "disk_time": DISK_IDLE_PATH,
    "disk_read": r"\PhysicalDisk(*)\Disk Read Bytes/sec",
    "disk_write": r"\PhysicalDisk(*)\Disk Write Bytes/sec",
}
GPU_ENGINE_PATH = r"\GPU Engine(*)\Utilization Percentage"
GPU_SHARED_PATH = r"\GPU Adapter Memory(*)\Shared Usage"


class PdhQuery:
    """A PDH query with English counter paths (valid in any Windows language). A counter that cannot be added
    is skipped, once, in the log."""

    def __init__(self, paths: list[str]):
        import win32pdh

        self._pdh = win32pdh
        self._query = win32pdh.OpenQuery()
        self._counters: dict[str, object] = {}
        for path in paths:
            try:
                self._counters[path] = win32pdh.AddEnglishCounter(self._query, path)
            except Exception as e:
                log.debug("PDH counter not available %s: %s", path, e)
        self._warned: set[str] = set()
        try:
            self.collect()  # rate counters need two readings: this one is the first
        except Exception:
            self.close()  # no handle leaked when the caller retries
            raise

    def collect(self) -> None:
        self._pdh.CollectQueryData(self._query)

    def read(self, path: str) -> dict[str, float]:
        """{instance: value} of the counter; {} if it is missing or not readable now."""
        counter = self._counters.get(path)
        if counter is None:
            return {}
        try:
            return dict(self._pdh.GetFormattedCounterArray(counter, self._pdh.PDH_FMT_DOUBLE))
        except Exception as e:
            if path not in self._warned:
                self._warned.add(path)
                log.debug("PDH counter not readable %s: %s", path, e)
            return {}

    def close(self) -> None:
        try:
            self._pdh.CloseQuery(self._query)
        except Exception:
            pass


def read_cpu_utility(query: PdhQuery) -> float | None:
    values = query.read(CPU_PATH)
    if not values:
        return None
    return min(100.0, max(0.0, float(next(iter(values.values())))))


def pdh_source() -> Source:
    """CPU, disks and GPU from PDH. The query opens on the first call, so building the source is free."""
    state: dict[str, PdhQuery] = {}

    def reset() -> None:
        query = state.pop("q", None)
        if query is not None:
            query.close()

    def source() -> dict[str, float]:
        query = state.get("q")
        if query is None:
            query = state["q"] = PdhQuery([CPU_PATH, *_DISK_PATHS.values(), GPU_ENGINE_PATH, GPU_SHARED_PATH])
            return {}  # the first reading is only the baseline of the rate counters
        query.collect()
        out: dict[str, float] = {}
        cpu = read_cpu_utility(query)
        if cpu is not None:
            out["cpu"] = cpu
        for name, path in _DISK_PATHS.items():
            for instance, value in query.read(path).items():
                number = _disk_number(instance)
                if number is None:
                    continue
                out[f"{name}:{number}"] = min(100.0, max(0.0, 100.0 - value)) if name == "disk_time" else max(0.0, value)
        # An instance is one process on one engine: the processes of an engine add up; a type with several
        # engines (several Copy, a second physical adapter) is its busiest engine, as Task Manager draws it.
        engines: dict[tuple[str, str, str, str], float] = {}
        for instance, value in query.read(GPU_ENGINE_PATH).items():
            parsed = _parse_gpu_engine(instance)
            if parsed is not None:
                engines[parsed] = engines.get(parsed, 0.0) + max(0.0, value)
        for (luid, _phys, _eng, engtype), total in engines.items():
            key = f"gpu:{luid}:{engtype}"
            out[key] = max(out.get(key, 0.0), min(100.0, total))
        for instance, value in query.read(GPU_SHARED_PATH).items():
            m = _GPU_LUID.search(instance)
            if m:
                out[f"gpu_shared:{m.group(1)}"] = max(0.0, value)
        return out

    source.reset = reset
    return source


def psutil_source(clock=time.monotonic) -> Source:
    """Memory and network. The network rate is the difference of the bytes since the previous call, so the
    first reading of a card gives no value."""
    last: dict[str, tuple[float, int, int]] = {}

    def source() -> dict[str, float]:
        import psutil

        out: dict[str, float] = {}
        mem = psutil.virtual_memory()
        out["memory_percent"] = float(mem.percent)
        out["memory_gb"] = (mem.total - mem.available) / 1024**3
        now = clock()
        counters = psutil.net_io_counters(pernic=True)
        for name in set(last) - set(counters):
            del last[name]  # a card that disappeared
        for name, io in counters.items():
            before = last.get(name)
            last[name] = (now, io.bytes_sent, io.bytes_recv)
            if before is None or now <= before[0]:
                continue
            dt = now - before[0]
            out[f"net_send:{name}"] = max(0.0, (io.bytes_sent - before[1]) * 8 / dt)
            out[f"net_recv:{name}"] = max(0.0, (io.bytes_recv - before[2]) * 8 / dt)
        return out

    source.reset = last.clear
    return source
