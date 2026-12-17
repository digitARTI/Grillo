# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Where the keys of the services are kept: Windows Credential Manager, or the login Keychain of macOS. Never in files."""

import logging
import sys

from . import migrate
from .i18n import _

log = logging.getLogger("grillo.settings")

# The keys of Grillo 0.1.x keep their credential target forever, «Grillo:<old setting key>» (for example
# «Grillo:servizi.openai.chiave»): a rollback finds them, and clearing a key in this version clears the
# only copy (docs/compat-contracts.md, decision 2). Secrets added later get their English key as target.
CREDENTIAL_TARGETS = {new: old for old, new in migrate.SETTING_ALIASES.items()
                      if new.endswith(".key") or new == "decider.typesafe_key"}


def _label(key: str) -> str:
    """How the settings call this key, for whoever looks in the Credential Manager or in Keychain Access."""
    from .settings import SCHEMA  # settings.py imports this file

    return SCHEMA[key].label_text() if key in SCHEMA else key


class Credentials:
    """The keys as Windows "generic credentials", one per setting, for this user only
    on this PC (they do not follow the network profile). On macOS the same names in the login Keychain
    (MacCredentials); elsewhere there is nowhere to keep them: only the environment and the .env give keys."""

    def __new__(cls, *args, **kwargs):
        if cls is Credentials and sys.platform == "darwin":
            return super().__new__(MacCredentials)
        return super().__new__(cls)

    def __init__(self, prefix: str = "Grillo:"):
        self.prefix = prefix

    def _name(self, key: str) -> str:
        return self.prefix + CREDENTIAL_TARGETS.get(key, key)

    def read(self, key: str) -> str:
        if sys.platform != "win32":
            return ""
        import pywintypes
        import win32cred

        try:
            c = win32cred.CredRead(self._name(key), win32cred.CRED_TYPE_GENERIC, 0)
        except pywintypes.error as e:
            if e.winerror != 1168:  # ERROR_NOT_FOUND
                log.warning("Cannot read %s from the credentials: %s", self._name(key), e.strerror)
            return ""
        blob = c.get("CredentialBlob") or b""
        return blob.decode("utf-16-le") if isinstance(blob, bytes) else str(blob)

    def write(self, key: str, value: str) -> None:
        import win32cred

        if not value:
            self.delete(key)
            return
        label = _label(key)
        win32cred.CredWrite({"Type": win32cred.CRED_TYPE_GENERIC, "TargetName": self._name(key),
                             "UserName": "Grillo", "CredentialBlob": value, "Comment": f"Grillo: {label}",
                             "Persist": win32cred.CRED_PERSIST_LOCAL_MACHINE}, 0)

    def delete(self, key: str) -> None:
        import pywintypes
        import win32cred

        try:
            win32cred.CredDelete(self._name(key), win32cred.CRED_TYPE_GENERIC, 0)
        except pywintypes.error as e:
            if e.winerror != 1168:
                raise


class MacCredentials(Credentials):
    """The keys in the user's login Keychain, as generic passwords: the service is the same name as on Windows
    («Grillo:services.openai.key»), the account "Grillo". Keychain Access shows them; only this user reads them."""

    _ACCOUNT = "Grillo"

    def _query(self, key: str) -> dict:
        import Security as S

        return {S.kSecClass: S.kSecClassGenericPassword, S.kSecAttrService: self._name(key),
                S.kSecAttrAccount: self._ACCOUNT}

    def read(self, key: str) -> str:
        import Security as S

        query = {**self._query(key), S.kSecReturnData: True, S.kSecMatchLimit: S.kSecMatchLimitOne}
        status, data = S.SecItemCopyMatching(query, None)
        if status == S.errSecItemNotFound:
            return ""
        if status != 0 or data is None:
            log.warning("Cannot read %s from the Keychain: error %s", self._name(key), status)
            return ""
        return bytes(data).decode("utf-8")

    def write(self, key: str, value: str) -> None:
        import Security as S

        if not value:
            self.delete(key)
            return
        data = value.encode("utf-8")
        status = S.SecItemUpdate(self._query(key), {S.kSecValueData: data})
        if status == S.errSecItemNotFound:
            label = _label(key)
            status, __ = S.SecItemAdd({**self._query(key), S.kSecValueData: data,
                                       S.kSecAttrLabel: f"Grillo: {label}"}, None)
        if status != 0:
            raise OSError(_("the Keychain did not save {name} (error {status})").format(name=self._name(key), status=status))

    def delete(self, key: str) -> None:
        import Security as S

        status = S.SecItemDelete(self._query(key))
        if status not in (0, S.errSecItemNotFound):
            raise OSError(_("the Keychain did not delete {name} (error {status})").format(name=self._name(key), status=status))
