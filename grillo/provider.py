# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Grillo's engines: which service answers for the brain, the decider and the vision.

All of them speak OpenAI's "chat completions" API. The engine is chosen in the settings
(settings.py, category "Assistant engines") or, in development, with the usual variables:

    engines.brain.service   LLM_PROVIDER    one of the names in PROVIDERS (default: openai)
    engines.brain.key       LLM_API_KEY     or the service's own, services.<name>.key
                                            (OPENROUTER_API_KEY...)
    engines.brain.model     LLM_MODEL       required where there is no default model
    engines.brain.url       LLM_BASE_URL    only for "compatible" or to change the address

Decider and vision use the same engine as the brain, unless another is given with
engines.decider.* (DECIDER_*) and engines.vision.* (VISION_*): for example a brain without images
and a vision that reads them. The keys are kept in Windows Credential Manager.
"""

import logging
import re
from dataclasses import dataclass

from openai import AuthenticationError, BadRequestError, OpenAI, PermissionDeniedError

from . import settings
from .i18n import _
from .settings import ROLES, SERVICES, engine_key, read, service_name

log = logging.getLogger("grillo.provider")

PROVIDERS = SERVICES  # url, default model, local (does not want a key)
PREFIXES = ROLES


@dataclass
class Profile:
    role: str
    provider: str
    base_url: str
    api_key: str
    model: str
    reasoning: bool = True       # sends reasoning_effort
    token: str = "max_tokens"       # name of the token limit (some want max_completion_tokens)

    def __str__(self) -> str:
        return f"{self.provider} ({self.model})"


class MissingKey(SystemExit):
    """The service's key is missing: each one puts its own (the package has none). It is a SystemExit like
    the other configuration errors, but whoever talks to the user can explain it better."""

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
    # A misspelled service must stop Grillo, not make it quietly fall back to the model.
    for k in {"engines.brain.service", engine_key(role, "service")}:
        read(k)
        if k in settings.SETTINGS.problems:
            raise SystemExit(settings.SETTINGS.problems[k])
    base = read("engines.brain.service")
    name = read(engine_key(role, "service")) or base
    known_value = PROVIDERS[name]

    def value(field: str, default: str = "") -> str:
        # First the role's setting, then the brain's (if the engine is the same), then
        # the service's: services.openai.key (OPENAI_API_KEY), services.openrouter.key...
        sources = [engine_key(role, field)] + ([engine_key("cervello", field)] if name == base else [])
        return next((v for v in map(read, sources + [f"services.{name}.{field}"]) if v), default)

    url = value("url", known_value.get("url", ""))
    key = value("key")
    model = value("model", known_value.get("modello", ""))
    if not key and not known_value.get("locale"):  # the key first: it is what is missing for whoever has not configured anything yet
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
    # Local servers do not check the key, but the SDK wants one.
    return Profile(role, name, url, key or "locale", model, reasoning=value("reasoning", "yes") != "no")


def _role_name(role: str) -> str:
    """The role as told to the user (brain, decider, vision are internal ids)."""
    return {"cervello": _("brain"), "decisore": _("decider"), "vista": _("vision")}.get(role, role)


def verify() -> None:
    """At startup: an error in the settings must stop Grillo right away, not at the first click."""
    for role in PREFIXES:
        log.info("%s: %s", role.capitalize(), profile(role))


def client(role: str = "cervello") -> OpenAI:
    p = profile(role)
    key = (p.base_url, p.api_key)
    if key not in _clients:
        _clients[key] = OpenAI(base_url=p.base_url, api_key=p.api_key, timeout=60)
    return _clients[key]


def arguments(role: str, max_token: int, strain: str = "low") -> dict:
    """Model, token limit and reasoning the way the role's engine wants them."""
    p = profile(role)
    kw = {"model": p.model, p.token: max_token}
    if p.reasoning:
        kw["reasoning_effort"] = strain
    return kw


def create(api, role: str, **kw):
    """chat.completions.create, adapting to the service.

    Not all accept the same parameters: some models refuse reasoning_effort, others
    want max_completion_tokens instead of max_tokens. The refusal comes right away (400), so
    the parameter is removed or renamed, the call is retried and the choice is remembered for the next ones.
    """
    p = profile(role)
    while True:
        try:
            return api.chat.completions.create(**kw)
        except BadRequestError as e:
            if not _fits(p, kw, str(e).lower()):
                raise


# Names of models that do not do conversation: not needed in the list to choose from.
_NOT_CHAT = re.compile(r"embed|whisper|tts|transcri|speech|dall-e|image|imagen|moderation|rerank|audio|realtime|"
                       r"\bstt\b|/stt|clip|vae|davinci|babbage", re.I)


def find_models(service: str, address: str = "", key: str = "") -> tuple[list[str], str]:
    """The models the service says it has (GET /models, as for all OpenAI-compatible APIs).

    Address and key: those just typed in the window, otherwise the saved ones (of the roles that use
    this service, then of the service: as in _read). Returns the list (conversation models first;
    if there are none, all of them) and, if it could not, the reason in a sentence to say aloud.
    No exception: the caller is an interface."""
    info = PROVIDERS.get(service, {})
    name = service_name(service) if service in PROVIDERS else service
    base = read("engines.brain.service")
    roles = [r for r in ROLES if (read(engine_key(r, "service")) or base) == service]

    def saved_one(field: str) -> str:
        return next((v for v in map(read, [engine_key(r, field) for r in roles] + [f"services.{service}.{field}"])
                     if v), "")

    url = (address or saved_one("url") or info.get("url", "")).strip()
    if not url:
        return [], _("The address of {service} is missing: write it in the address field.").format(service=name)
    key = (key or saved_one("key") or ("locale" if info.get("locale") else "")).strip()
    if not key:
        return [], _("The {service} key is missing: write it in the key field.").format(service=name)
    try:
        api = OpenAI(base_url=url, api_key=key, timeout=15, max_retries=0)
        all_items = sorted({m.id for m in api.models.list()}, key=str.lower)
    except (AuthenticationError, PermissionDeniedError) as e:
        log.warning("Model list of %s: key rejected (%s)", name, e)
        return [], _("The key is not valid: {service} refuses it.").format(service=name)
    except Exception as e:
        log.warning("Model list of %s not available: %s: %s", name, type(e).__name__, e)
        return [], _("{service} does not give the list of models ({error}). You can write the model by hand.").format(
            service=name, error=type(e).__name__)
    chat = [m for m in all_items if not _NOT_CHAT.search(m)]
    log.info("Models of %s (%s): %d, %d for conversation", name, url, len(all_items), len(chat))
    if not all_items:
        return [], _("{service} answers, but the list of models is empty. You can write the model by hand.").format(
            service=name)
    return chat or all_items, ""


def proposed_model(service: str, models: list[str], current: str = "") -> str:
    """The one to put in the field after the search: the one already chosen if it is still there, otherwise the service's
    default, otherwise nothing (the user chooses: guessing among dozens of models does not help)."""
    if current and current in models:
        return current
    default = PROVIDERS.get(service, {}).get("modello", "")
    if default in models:
        return default
    return models[0] if len(models) == 1 else ""


def try_link() -> str:
    """A short question to the brain, for "Test the connection" in the wizard and in the settings.
    It rereads the settings (the key may have just changed) and gives the outcome in a sentence to say aloud."""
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
        log.warning("Key rejected: %s", e)
        service = read("engines.brain.service")
        name = service_name(service) if service in PROVIDERS else _("The service")
        return _("The key is not valid: {service} refuses it. Check that you copied all of it and try again.").format(
            service=name)
    except Exception as e:
        log.warning("Connection test: %s", e)
        return _("The connection does not work: {error}").format(error=f"{type(e).__name__}: {str(e)[:200]}")


def _fits(p: Profile, kw: dict, error: str) -> bool:
    if "reasoning_effort" in kw and "reasoning" in error:
        log.warning("%s does not accept reasoning_effort: not sending it from now on", p)
        p.reasoning = False
        del kw["reasoning_effort"]
        return True
    if "max_tokens" in kw and "max_completion_tokens" in error:
        log.warning("%s wants max_completion_tokens instead of max_tokens", p)
        p.token = "max_completion_tokens"
        kw["max_completion_tokens"] = kw.pop("max_tokens")
        return True
    return False


def reasoning(extra: dict | None) -> str:
    """The reasoning text: "reasoning" for OpenRouter and others, "reasoning_content" for DeepSeek."""
    extra = extra or {}
    return extra.get("reasoning") or extra.get("reasoning_content") or ""
