# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Motori di Grillo: quale servizio risponde per il cervello, il decisore e la vista.

Tutti parlano l'API «chat completions» di OpenAI. Il motore si sceglie nelle impostazioni
(settings.py, categoria «Motori dell'assistente») o, in sviluppo, con le variabili di sempre:

    motori.cervello.servizio    LLM_PROVIDER    uno dei nomi in PROVIDERS (predefinito: openai)
    motori.cervello.chiave      LLM_API_KEY     oppure quella del servizio, servizi.<nome>.chiave
                                                (OPENROUTER_API_KEY...)
    motori.cervello.modello     LLM_MODEL       obbligatorio dove non c'è un modello predefinito
    motori.cervello.indirizzo   LLM_BASE_URL    solo per «compatibile» o per cambiare indirizzo

Decisore e vista usano lo stesso motore del cervello, a meno di indicarne un altro con
motori.decisore.* (DECIDER_*) e motori.vista.* (VISION_*): per esempio un cervello senza immagini
e una vista che le legge. Le chiavi stanno nella Gestione credenziali di Windows.
"""

import logging
import re
from dataclasses import dataclass

from openai import AuthenticationError, BadRequestError, OpenAI, PermissionDeniedError

from . import settings
from .i18n import _
from .settings import ROLES, SERVICES, read, service_name

log = logging.getLogger("grillo.provider")

PROVIDERS = SERVICES  # url, modello predefinito, locale (non vuole una chiave)
PREFIXES = ROLES


@dataclass
class Profile:
    role: str
    provider: str
    base_url: str
    api_key: str
    model: str
    reasoning: bool = True       # manda reasoning_effort
    token: str = "max_tokens"       # nome del limite di token (alcuni vogliono max_completion_tokens)

    def __str__(self) -> str:
        return f"{self.provider} ({self.model})"


class MissingKey(SystemExit):
    """Manca la chiave del servizio: ognuno mette la sua (il pacchetto non ne ha). È un SystemExit come
    gli altri errori di configurazione, ma chi parla all'utente può spiegarlo meglio."""

    def __init__(self, message: str, service: str):
        super().__init__(message)
        self.service = service


_profiles: dict[str, Profile] = {}
_clients: dict[tuple[str, str], OpenAI] = {}


def profile(role: str = "cervello") -> Profile:
    if role not in _profiles:
        _profiles[role] = _read(role)
    return _profiles[role]


def _read(role: str) -> Profile:
    pre = PREFIXES[role]
    # Un servizio scritto male deve fermare Grillo, non farlo ripiegare zitto sul modello.
    for k in {"motori.cervello.servizio", f"motori.{role}.servizio"}:
        read(k)
        if k in settings.SETTINGS.problems:
            raise SystemExit(settings.SETTINGS.problems[k])
    base = read("motori.cervello.servizio")
    name = read(f"motori.{role}.servizio") or base
    known_value = PROVIDERS[name]

    def value(field: str, default: str = "") -> str:
        # Prima l'impostazione del ruolo, poi quella del cervello (se il motore è lo stesso), poi
        # quella del servizio: servizi.openai.chiave (OPENAI_API_KEY), servizi.openrouter.chiave...
        sources = [f"motori.{role}.{field}"] + ([f"motori.cervello.{field}"] if name == base else [])
        return next((v for v in map(read, sources + [f"servizi.{name}.{field}"]) if v), default)

    url = value("indirizzo", known_value.get("url", ""))
    key = value("chiave")
    model = value("modello", known_value.get("modello", ""))
    if not key and not known_value.get("locale"):  # prima la chiave: è la cosa che manca a chi non ha ancora configurato niente
        raise MissingKey(_("The {service} key ({variable}) is missing in Grillo's settings, category Assistant "
                            "engines").format(service=service_name(name), variable=f"{name.upper()}_API_KEY"),
                         service_name(name))
    if not url:
        raise SystemExit(_("The address for the {role} ({variable}) is missing in Grillo's settings, "
                           'category Assistant engines: "{service}" has no known one').format(
                               role=_role_name(role), variable=f"{pre}_BASE_URL", service=name))
    if not model:
        raise SystemExit(_("The model for the {role} ({variable}) is missing in Grillo's settings, category "
                           'Assistant engines: say which one to use with "{service}"').format(
                               role=_role_name(role), variable=f"{pre}_MODEL", service=name))
    # I server locali non controllano la chiave, ma l'SDK ne vuole una.
    return Profile(role, name, url, key or "locale", model, reasoning=value("ragionamento", "si") != "no")


def _role_name(role: str) -> str:
    """Il ruolo detto all'utente (cervello, decisore, vista sono id interni)."""
    return {"cervello": _("brain"), "decisore": _("decider"), "vista": _("vision")}.get(role, role)


def verify() -> None:
    """All'avvio: un errore nelle impostazioni deve fermare Grillo subito, non al primo clic."""
    for role in PREFIXES:
        log.info("%s: %s", role.capitalize(), profile(role))


def client(role: str = "cervello") -> OpenAI:
    p = profile(role)
    key = (p.base_url, p.api_key)
    if key not in _clients:
        _clients[key] = OpenAI(base_url=p.base_url, api_key=p.api_key, timeout=60)
    return _clients[key]


def arguments(role: str, max_token: int, strain: str = "low") -> dict:
    """Modello, limite di token e ragionamento nel modo in cui li vuole il motore del ruolo."""
    p = profile(role)
    kw = {"model": p.model, p.token: max_token}
    if p.reasoning:
        kw["reasoning_effort"] = strain
    return kw


def create(api, role: str, **kw):
    """chat.completions.create, adattandosi al servizio.

    Non tutti accettano gli stessi parametri: alcuni modelli rifiutano reasoning_effort, altri
    vogliono max_completion_tokens al posto di max_tokens. Il rifiuto arriva subito (400), quindi
    si toglie o si rinomina il parametro, si riprova e ci si ricorda la scelta per le prossime.
    """
    p = profile(role)
    while True:
        try:
            return api.chat.completions.create(**kw)
        except BadRequestError as e:
            if not _fits(p, kw, str(e).lower()):
                raise


# Nomi di modelli che non fanno conversazione: nell'elenco da scegliere non servono.
_NOT_CHAT = re.compile(r"embed|whisper|tts|transcri|speech|dall-e|image|imagen|moderation|rerank|audio|realtime|"
                       r"\bstt\b|/stt|clip|vae|davinci|babbage", re.I)


def find_models(service: str, address: str = "", key: str = "") -> tuple[list[str], str]:
    """I modelli che il servizio dice di avere (GET /models, come per tutte le API compatibili con OpenAI).

    Indirizzo e chiave: quelli appena scritti nella finestra, se no quelli salvati (dei ruoli che usano
    questo servizio, poi del servizio: come in _leggi). Restituisce l'elenco (prima quelli da
    conversazione; se non ce n'è nessuno, tutti) e, se non si è potuto, il perché in una frase da dire.
    Nessuna eccezione: chi chiama è un'interfaccia."""
    info = PROVIDERS.get(service, {})
    name = service_name(service) if service in PROVIDERS else service
    base = read("motori.cervello.servizio")
    roles = [r for r in ROLES if (read(f"motori.{r}.servizio") or base) == service]

    def saved_one(field: str) -> str:
        return next((v for v in map(read, [f"motori.{r}.{field}" for r in roles] + [f"servizi.{service}.{field}"])
                     if v), "")

    url = (address or saved_one("indirizzo") or info.get("url", "")).strip()
    if not url:
        return [], _("The address of {service} is missing: write it in the address field.").format(service=name)
    key = (key or saved_one("chiave") or ("locale" if info.get("locale") else "")).strip()
    if not key:
        return [], _("The {service} key is missing: write it in the key field.").format(service=name)
    try:
        api = OpenAI(base_url=url, api_key=key, timeout=15, max_retries=0)
        all_items = sorted({m.id for m in api.models.list()}, key=str.lower)
    except (AuthenticationError, PermissionDeniedError) as e:
        log.warning("Elenco dei modelli di %s: chiave rifiutata (%s)", name, e)
        return [], _("The key is not valid: {service} refuses it.").format(service=name)
    except Exception as e:
        log.warning("Elenco dei modelli di %s non disponibile: %s: %s", name, type(e).__name__, e)
        return [], _("{service} does not give the list of models ({error}). You can write the model by hand.").format(
            service=name, error=type(e).__name__)
    chat = [m for m in all_items if not _NOT_CHAT.search(m)]
    log.info("Modelli di %s (%s): %d, %d da conversazione", name, url, len(all_items), len(chat))
    if not all_items:
        return [], _("{service} answers, but the list of models is empty. You can write the model by hand.").format(
            service=name)
    return chat or all_items, ""


def proposed_model(service: str, models: list[str], current: str = "") -> str:
    """Quello da mettere nel campo dopo la ricerca: quello già scelto se c'è ancora, se no il predefinito
    del servizio, se no niente (sceglie l'utente: indovinare tra decine di modelli non aiuta)."""
    if current and current in models:
        return current
    default = PROVIDERS.get(service, {}).get("modello", "")
    if default in models:
        return default
    return models[0] if len(models) == 1 else ""


def try_link() -> str:
    """Una domanda breve al cervello, per «Prova il collegamento» nella procedura e nelle impostazioni.
    Rilegge le impostazioni (la chiave può essere appena cambiata) e dà l'esito in una frase da dire."""
    _profiles.clear()
    _clients.clear()
    try:
        p = profile("cervello")
        r = create(client("cervello"), "cervello", messages=[{"role": "user", "content": "Reply only with the word: ready"}],
                 **arguments("cervello", 400))
        if (r.choices[0].message.content or "").strip():
            return _("The connection works: {service} answered.").format(service=service_name(p.provider))
        return _("{service} answers, but with an empty text.").format(service=service_name(p.provider))
    except MissingKey as e:
        return _("The {service} key is missing: write it in the key field and try again.").format(service=e.service)
    except SystemExit as e:
        return _("Something is missing in the settings. {details}").format(details=e)
    except (AuthenticationError, PermissionDeniedError) as e:
        log.warning("Chiave rifiutata: %s", e)
        service = read("motori.cervello.servizio")
        name = service_name(service) if service in PROVIDERS else _("The service")
        return _("The key is not valid: {service} refuses it. Check that you copied all of it and try again.").format(
            service=name)
    except Exception as e:
        log.warning("Prova del collegamento: %s", e)
        return _("The connection does not work: {error}").format(error=f"{type(e).__name__}: {str(e)[:200]}")


def _fits(p: Profile, kw: dict, error: str) -> bool:
    if "reasoning_effort" in kw and "reasoning" in error:
        log.warning("%s non accetta reasoning_effort: da ora non lo mando", p)
        p.reasoning = False
        del kw["reasoning_effort"]
        return True
    if "max_tokens" in kw and "max_completion_tokens" in error:
        log.warning("%s vuole max_completion_tokens al posto di max_tokens", p)
        p.token = "max_completion_tokens"
        kw["max_completion_tokens"] = kw.pop("max_tokens")
        return True
    return False


def reasoning(extra: dict | None) -> str:
    """Il testo del ragionamento: «reasoning» per OpenRouter e altri, «reasoning_content» per DeepSeek."""
    extra = extra or {}
    return extra.get("reasoning") or extra.get("reasoning_content") or ""
