# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The certificates with which the downloads recognize a site.

On Windows its own store, as always. Elsewhere a Python may find none (the one of python.org on a Mac, until its
"Install Certificates" is run): those of certifi are added to the system's. The check is never turned off."""

import logging
import ssl
import sys
from urllib.request import HTTPSHandler

from .i18n import _

log = logging.getLogger("grillo.certificates")


def context() -> ssl.SSLContext:
    c = ssl.create_default_context()
    c.set_alpn_protocols(["http/1.1"])   # as http.client does with its own
    if sys.platform != "win32":
        try:
            import certifi

            c.load_verify_locations(certifi.where())
        except (ImportError, OSError) as e:
            log.warning("No certificates of certifi: %r", e)
    return c


def handler() -> HTTPSHandler:
    """For build_opener."""
    return HTTPSHandler(context=context())


def refusal(e: BaseException | None) -> str:
    """What to say if e is a site not recognized (also inside a URLError), "" if it is something else."""
    if not isinstance(e, ssl.SSLCertVerificationError) \
            and not isinstance(getattr(e, "reason", None), ssl.SSLCertVerificationError):
        return ""
    return _("The identity of the site could not be verified: the certificates of this computer are missing or out of date, or "
             "something on the network is in the middle.")
