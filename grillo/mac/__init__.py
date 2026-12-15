# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""What the assistant needs on macOS: windows and controls (ax), keys and mouse (keyboard), the system (system),
the permissions of Privacy and security (permissions). Loaded only on macOS: it needs PyObjC
(requirements-mac.txt)."""


def load_now(framework, names: str) -> None:
    """Asks the framework for its functions now. PyObjC loads a function the first time it is asked for, and that
    loading is not safe between threads: two threads asking for the same new function at once make one of them fail
    (KeyError in objc._lazyimport). The reader asks from several threads, so each module loads its own at import."""
    for name in names.split():
        getattr(framework, name)
