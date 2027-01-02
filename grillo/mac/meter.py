# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The quantities Activity Monitor draws, measured on macOS for the system meter (grillo/system_meter.py).

Keys: "cpu", "cpu_user", "cpu_system" (percent); "memory_gb" (the "Memory Used" of Activity Monitor: apps, wired and
compressed) and "memory_pressure" (percent of the memory that macOS does not count as free: what `memory_pressure -Q`
says, upside down); "disk_read", "disk_write" (bytes per second, all the disks) and "disk_reads", "disk_writes"
(operations per second); "net_recv", "net_send" (bytes per second) and "net_recv_packets", "net_send_packets";
"gpu:MODEL" (percent). Checked against the numbers Activity Monitor writes, on macOS 15 Intel.
"""

import ctypes
import logging
import os
import time
from collections.abc import Callable

log = logging.getLogger("grillo.mac")

_NET = ("en", "pdp_ip")  # the cards: what goes through a VPN (utun) or a bridge goes through one of them too
_HOST_VM_INFO64 = 4
_SEARCH_PARENTS = 3  # kIORegistryIterateRecursively | kIORegistryIterateParents
_UTF8 = 0x08000100
_32, _64 = ctypes.c_uint32, ctypes.c_uint64


class _VmStatistics(ctypes.Structure):
    """vm_statistics64 of mach/vm_statistics.h."""
    _fields_ = ([(n, _32) for n in ("free", "active", "inactive", "wired")]
                + [(n, _64) for n in ("zero_filled", "reactivations", "pageins", "pageouts", "faults", "cow_faults",
                                      "lookups", "hits", "purges")]
                + [(n, _32) for n in ("purgeable", "speculative")]
                + [(n, _64) for n in ("decompressions", "compressions", "swapins", "swapouts")]
                + [(n, _32) for n in ("compressor", "throttled", "external", "internal")]
                + [("uncompressed", _64)])


_system = None


def _libsystem():
    global _system
    if _system is None:
        lib = ctypes.CDLL(None)
        lib.mach_host_self.restype = _32
        lib.host_statistics64.argtypes = [_32, ctypes.c_int, ctypes.c_void_p, ctypes.POINTER(_32)]
        lib.sysctlbyname.argtypes = [ctypes.c_char_p, ctypes.c_void_p, ctypes.POINTER(ctypes.c_size_t), ctypes.c_void_p,
                                     ctypes.c_size_t]
        _system = lib, lib.mach_host_self()  # one port, kept: each call would add a reference to it
    return _system


def memory() -> dict[str, float]:
    lib, host = _libsystem()
    out = {}
    vm, count = _VmStatistics(), _32(ctypes.sizeof(_VmStatistics) // 4)
    if lib.host_statistics64(host, _HOST_VM_INFO64, ctypes.byref(vm), ctypes.byref(count)) == 0:
        pages = vm.internal - vm.purgeable + vm.wired + vm.compressor
        out["memory_gb"] = max(0, pages) * os.sysconf("SC_PAGE_SIZE") / 1024 ** 3
    free, length = ctypes.c_int(), ctypes.c_size_t(ctypes.sizeof(ctypes.c_int))
    if lib.sysctlbyname(b"kern.memorystatus_level", ctypes.byref(free), ctypes.byref(length), None, 0) == 0:
        out["memory_pressure"] = min(100.0, max(0.0, 100.0 - free.value))
    return out


_registry = None


def _iokit():
    """IOKit and CoreFoundation, with the types of the calls used here."""
    global _registry
    if _registry is None:
        iokit = ctypes.cdll.LoadLibrary("/System/Library/Frameworks/IOKit.framework/IOKit")
        cf = ctypes.cdll.LoadLibrary("/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation")
        pointer = ctypes.c_void_p
        iokit.IOServiceMatching.restype, iokit.IOServiceMatching.argtypes = pointer, [ctypes.c_char_p]
        iokit.IOServiceGetMatchingServices.argtypes = [_32, pointer, ctypes.POINTER(_32)]
        iokit.IOIteratorNext.restype, iokit.IOIteratorNext.argtypes = _32, [_32]
        iokit.IOObjectRelease.argtypes = [_32]
        iokit.IORegistryEntrySearchCFProperty.restype = pointer
        iokit.IORegistryEntrySearchCFProperty.argtypes = [_32, ctypes.c_char_p, pointer, pointer, _32]
        iokit.IORegistryEntryGetRegistryEntryID.argtypes = [_32, ctypes.POINTER(_64)]
        cf.CFStringCreateWithCString.restype = pointer
        cf.CFStringCreateWithCString.argtypes = [pointer, ctypes.c_char_p, _32]
        cf.CFRelease.argtypes = [pointer]
        names = {n: cf.CFStringCreateWithCString(None, n.encode(), _UTF8) for n in ("PerformanceStatistics", "model")}
        _registry = iokit, cf, names
    return _registry


def _property(entry: int, name: str, parents: bool = False):
    """A property of a registry entry, or of the entries above it; None if there is none."""
    import objc

    iokit, cf, names = _iokit()
    how = _SEARCH_PARENTS if parents else 0
    found = iokit.IORegistryEntrySearchCFProperty(entry, b"IOService", names[name], None, how)
    if not found:
        return None
    try:
        return objc.objc_object(c_void_p=found)  # it keeps its own reference
    finally:
        cf.CFRelease(found)


_models: dict[int, str] = {}  # a card's name by the number of its entry in the registry: it is asked once


def gpus() -> dict[str, float]:
    """How busy each graphics card is, from the statistics its driver keeps in the registry."""
    iokit, _cf, _names = _iokit()
    cards, out = _32(), {}
    if iokit.IOServiceGetMatchingServices(0, iokit.IOServiceMatching(b"IOAccelerator"), ctypes.byref(cards)):
        return out
    try:
        while entry := iokit.IOIteratorNext(cards):
            try:
                number = _64()
                iokit.IORegistryEntryGetRegistryEntryID(entry, ctypes.byref(number))
                used = (_property(entry, "PerformanceStatistics") or {}).get("Device Utilization %")
                if used is None:
                    continue
                if number.value not in _models:
                    model = _property(entry, "model", parents=True)
                    # A string on Apple silicon, the bytes of a C string on a PCI card.
                    text = model if isinstance(model, str) else bytes(model or b"").decode("utf-8", "replace")
                    _models[number.value] = text.strip("\0 ") or f"GPU {len(_models) + 1}"
                out[f"gpu:{_models[number.value]}"] = min(100.0, max(0.0, float(used)))
            finally:
                iokit.IOObjectRelease(entry)
    finally:
        iokit.IOObjectRelease(cards)
    return out


def _sums(counters: dict, fields: tuple[str, ...], before: dict) -> list[float]:
    """The growth of each field over the counters there were also before; one that started again counts as still."""
    return [sum(max(0, getattr(c, f) - getattr(before[n], f)) for n, c in counters.items() if n in before)
            for f in fields]


def source(clock: Callable[[], float] = time.monotonic) -> Callable[[], dict[str, float]]:
    """All of them, for Meter. The rates are since the previous call, so the first one has none."""
    last: dict = {}
    failed: set[str] = set()

    def rates(out: dict[str, float]) -> None:
        import psutil

        now, cpu = clock(), psutil.cpu_times()
        disks = psutil.disk_io_counters(perdisk=True) or {}
        nets = {n: c for n, c in psutil.net_io_counters(pernic=True).items() if n.startswith(_NET)}
        before = dict(last)
        last.update(at=now, cpu=cpu, disks=disks, nets=nets)
        if not before:
            return
        user = cpu.user + cpu.nice - before["cpu"].user - before["cpu"].nice
        system, idle = cpu.system - before["cpu"].system, cpu.idle - before["cpu"].idle
        if (whole := user + system + idle) > 0:
            out["cpu_user"], out["cpu_system"] = 100 * user / whole, 100 * system / whole
            out["cpu"] = out["cpu_user"] + out["cpu_system"]
        if (seconds := now - before["at"]) <= 0:
            return
        grown = _sums(disks, ("read_bytes", "write_bytes", "read_count", "write_count"), before["disks"])
        grown += _sums(nets, ("bytes_recv", "bytes_sent", "packets_recv", "packets_sent"), before["nets"])
        for key, value in zip(("disk_read", "disk_write", "disk_reads", "disk_writes", "net_recv", "net_send",
                               "net_recv_packets", "net_send_packets"), grown):
            out[key] = value / seconds

    def measure() -> dict[str, float]:
        out: dict[str, float] = {}
        for which, ask in (("rates", lambda: rates(out)), ("memory", lambda: out.update(memory())),
                           ("gpu", lambda: out.update(gpus()))):
            try:
                ask()
            except Exception as e:
                if which not in failed:
                    failed.add(which)
                    log.warning("System meter, %s not measured: %s: %s", which, type(e).__name__, e)
        return out

    measure.reset = last.clear
    return measure
