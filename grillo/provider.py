# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Motori di Grillo: quale servizio risponde per il cervello, il decisore e la vista.

Tutti parlano l'API «chat completions» di OpenAI. Il motore si sceglie nelle impostazioni
(impostazioni.py, categoria «Motori dell'assistente») o, in sviluppo, con le variabili di sempre:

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

from . import impostazioni
from .i18n import _
from .impostazioni import RUOLI, SERVIZI, leggi, nome_servizio

log = logging.getLogger("grillo.provider")

PROVIDERS = SERVIZI  # url, modello predefinito, locale (non vuole una chiave)
PREFISSI = RUOLI


@dataclass
class Profilo:
    ruolo: str
    provider: str
    base_url: str
    api_key: str
    modello: str
    ragionamento: bool = True       # manda reasoning_effort
    token: str = "max_tokens"       # nome del limite di token (alcuni vogliono max_completion_tokens)

    def __str__(self) -> str:
        return f"{self.provider} ({self.modello})"


class MancaChiave(SystemExit):
    """Manca la chiave del servizio: ognuno mette la sua (il pacchetto non ne ha). È un SystemExit come
    gli altri errori di configurazione, ma chi parla all'utente può spiegarlo meglio."""

    def __init__(self, messaggio: str, servizio: str):
        super().__init__(messaggio)
        self.servizio = servizio


_profili: dict[str, Profilo] = {}
_clienti: dict[tuple[str, str], OpenAI] = {}


def profilo(ruolo: str = "cervello") -> Profilo:
    if ruolo not in _profili:
        _profili[ruolo] = _leggi(ruolo)
    return _profili[ruolo]


def _leggi(ruolo: str) -> Profilo:
    pre = PREFISSI[ruolo]
    # Un servizio scritto male deve fermare Grillo, non farlo ripiegare zitto sul modello.
    for k in {"motori.cervello.servizio", f"motori.{ruolo}.servizio"}:
        leggi(k)
        if k in impostazioni.IMPOSTAZIONI.problemi:
            raise SystemExit(impostazioni.IMPOSTAZIONI.problemi[k])
    base = leggi("motori.cervello.servizio")
    nome = leggi(f"motori.{ruolo}.servizio") or base
    noto = PROVIDERS[nome]

    def valore(campo: str, default: str = "") -> str:
        # Prima l'impostazione del ruolo, poi quella del cervello (se il motore è lo stesso), poi
        # quella del servizio: servizi.openai.chiave (OPENAI_API_KEY), servizi.openrouter.chiave...
        fonti = [f"motori.{ruolo}.{campo}"] + ([f"motori.cervello.{campo}"] if nome == base else [])
        return next((v for v in map(leggi, fonti + [f"servizi.{nome}.{campo}"]) if v), default)

    url = valore("indirizzo", noto.get("url", ""))
    chiave = valore("chiave")
    modello = valore("modello", noto.get("modello", ""))
    if not chiave and not noto.get("locale"):  # prima la chiave: è la cosa che manca a chi non ha ancora configurato niente
        raise MancaChiave(_("The {service} key ({variable}) is missing in Grillo's settings, category Assistant "
                            "engines").format(service=nome_servizio(nome), variable=f"{nome.upper()}_API_KEY"),
                         nome_servizio(nome))
    if not url:
        raise SystemExit(_("The address for the {role} ({variable}) is missing in Grillo's settings, "
                           'category Assistant engines: "{service}" has no known one').format(
                               role=_nome_ruolo(ruolo), variable=f"{pre}_BASE_URL", service=nome))
    if not modello:
        raise SystemExit(_("The model for the {role} ({variable}) is missing in Grillo's settings, category "
                           'Assistant engines: say which one to use with "{service}"').format(
                               role=_nome_ruolo(ruolo), variable=f"{pre}_MODEL", service=nome))
    # I server locali non controllano la chiave, ma l'SDK ne vuole una.
    return Profilo(ruolo, nome, url, chiave or "locale", modello, ragionamento=valore("ragionamento", "si") != "no")


def _nome_ruolo(ruolo: str) -> str:
    """Il ruolo detto all'utente (cervello, decisore, vista sono id interni)."""
    return {"cervello": _("brain"), "decisore": _("decider"), "vista": _("vision")}.get(ruolo, ruolo)


def verifica() -> None:
    """All'avvio: un errore nelle impostazioni deve fermare Grillo subito, non al primo clic."""
    for ruolo in PREFISSI:
        log.info("%s: %s", ruolo.capitalize(), profilo(ruolo))


def client(ruolo: str = "cervello") -> OpenAI:
    p = profilo(ruolo)
    chiave = (p.base_url, p.api_key)
    if chiave not in _clienti:
        _clienti[chiave] = OpenAI(base_url=p.base_url, api_key=p.api_key, timeout=60)
    return _clienti[chiave]


def argomenti(ruolo: str, max_token: int, sforzo: str = "low") -> dict:
    """Modello, limite di token e ragionamento nel modo in cui li vuole il motore del ruolo."""
    p = profilo(ruolo)
    kw = {"model": p.modello, p.token: max_token}
    if p.ragionamento:
        kw["reasoning_effort"] = sforzo
    return kw


def crea(api, ruolo: str, **kw):
    """chat.completions.create, adattandosi al servizio.

    Non tutti accettano gli stessi parametri: alcuni modelli rifiutano reasoning_effort, altri
    vogliono max_completion_tokens al posto di max_tokens. Il rifiuto arriva subito (400), quindi
    si toglie o si rinomina il parametro, si riprova e ci si ricorda la scelta per le prossime.
    """
    p = profilo(ruolo)
    while True:
        try:
            return api.chat.completions.create(**kw)
        except BadRequestError as e:
            if not _adatta(p, kw, str(e).lower()):
                raise


# Nomi di modelli che non fanno conversazione: nell'elenco da scegliere non servono.
_NON_CHAT = re.compile(r"embed|whisper|tts|transcri|speech|dall-e|image|imagen|moderation|rerank|audio|realtime|"
                       r"\bstt\b|/stt|clip|vae|davinci|babbage", re.I)


def cerca_modelli(servizio: str, indirizzo: str = "", chiave: str = "") -> tuple[list[str], str]:
    """I modelli che il servizio dice di avere (GET /models, come per tutte le API compatibili con OpenAI).

    Indirizzo e chiave: quelli appena scritti nella finestra, se no quelli salvati (dei ruoli che usano
    questo servizio, poi del servizio: come in _leggi). Restituisce l'elenco (prima quelli da
    conversazione; se non ce n'è nessuno, tutti) e, se non si è potuto, il perché in una frase da dire.
    Nessuna eccezione: chi chiama è un'interfaccia."""
    info = PROVIDERS.get(servizio, {})
    nome = nome_servizio(servizio) if servizio in PROVIDERS else servizio
    base = leggi("motori.cervello.servizio")
    ruoli = [r for r in RUOLI if (leggi(f"motori.{r}.servizio") or base) == servizio]

    def salvato(campo: str) -> str:
        return next((v for v in map(leggi, [f"motori.{r}.{campo}" for r in ruoli] + [f"servizi.{servizio}.{campo}"])
                     if v), "")

    url = (indirizzo or salvato("indirizzo") or info.get("url", "")).strip()
    if not url:
        return [], _("The address of {service} is missing: write it in the address field.").format(service=nome)
    chiave = (chiave or salvato("chiave") or ("locale" if info.get("locale") else "")).strip()
    if not chiave:
        return [], _("The {service} key is missing: write it in the key field.").format(service=nome)
    try:
        api = OpenAI(base_url=url, api_key=chiave, timeout=15, max_retries=0)
        tutti = sorted({m.id for m in api.models.list()}, key=str.lower)
    except (AuthenticationError, PermissionDeniedError) as e:
        log.warning("Elenco dei modelli di %s: chiave rifiutata (%s)", nome, e)
        return [], _("The key is not valid: {service} refuses it.").format(service=nome)
    except Exception as e:
        log.warning("Elenco dei modelli di %s non disponibile: %s: %s", nome, type(e).__name__, e)
        return [], _("{service} does not give the list of models ({error}). You can write the model by hand.").format(
            service=nome, error=type(e).__name__)
    chat = [m for m in tutti if not _NON_CHAT.search(m)]
    log.info("Modelli di %s (%s): %d, %d da conversazione", nome, url, len(tutti), len(chat))
    if not tutti:
        return [], _("{service} answers, but the list of models is empty. You can write the model by hand.").format(
            service=nome)
    return chat or tutti, ""


def modello_proposto(servizio: str, modelli: list[str], attuale: str = "") -> str:
    """Quello da mettere nel campo dopo la ricerca: quello già scelto se c'è ancora, se no il predefinito
    del servizio, se no niente (sceglie l'utente: indovinare tra decine di modelli non aiuta)."""
    if attuale and attuale in modelli:
        return attuale
    predefinito = PROVIDERS.get(servizio, {}).get("modello", "")
    if predefinito in modelli:
        return predefinito
    return modelli[0] if len(modelli) == 1 else ""


def prova_collegamento() -> str:
    """Una domanda breve al cervello, per «Prova il collegamento» nella procedura e nelle impostazioni.
    Rilegge le impostazioni (la chiave può essere appena cambiata) e dà l'esito in una frase da dire."""
    _profili.clear()
    _clienti.clear()
    try:
        p = profilo("cervello")
        r = crea(client("cervello"), "cervello", messages=[{"role": "user", "content": "Reply only with the word: ready"}],
                 **argomenti("cervello", 400))
        if (r.choices[0].message.content or "").strip():
            return _("The connection works: {service} answered.").format(service=nome_servizio(p.provider))
        return _("{service} answers, but with an empty text.").format(service=nome_servizio(p.provider))
    except MancaChiave as e:
        return _("The {service} key is missing: write it in the key field and try again.").format(service=e.servizio)
    except SystemExit as e:
        return _("Something is missing in the settings. {details}").format(details=e)
    except (AuthenticationError, PermissionDeniedError) as e:
        log.warning("Chiave rifiutata: %s", e)
        servizio = leggi("motori.cervello.servizio")
        nome = nome_servizio(servizio) if servizio in PROVIDERS else _("The service")
        return _("The key is not valid: {service} refuses it. Check that you copied all of it and try again.").format(
            service=nome)
    except Exception as e:
        log.warning("Prova del collegamento: %s", e)
        return _("The connection does not work: {error}").format(error=f"{type(e).__name__}: {str(e)[:200]}")


def _adatta(p: Profilo, kw: dict, errore: str) -> bool:
    if "reasoning_effort" in kw and "reasoning" in errore:
        log.warning("%s non accetta reasoning_effort: da ora non lo mando", p)
        p.ragionamento = False
        del kw["reasoning_effort"]
        return True
    if "max_tokens" in kw and "max_completion_tokens" in errore:
        log.warning("%s vuole max_completion_tokens al posto di max_tokens", p)
        p.token = "max_completion_tokens"
        kw["max_completion_tokens"] = kw.pop("max_tokens")
        return True
    return False


def ragionamento(extra: dict | None) -> str:
    """Il testo del ragionamento: «reasoning» per OpenRouter e altri, «reasoning_content» per DeepSeek."""
    extra = extra or {}
    return extra.get("reasoning") or extra.get("reasoning_content") or ""
