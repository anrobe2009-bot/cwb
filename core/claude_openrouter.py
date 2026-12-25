"""OpenRouter-Zugang und Kostenüberwachung für die Claude-CLI."""

import asyncio
import logging
import re
from contextlib import contextmanager
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation

import requests

try:
    from . import bauer_extern, openrouter_kosten
    from . import auftragswerkzeuge as aw
except ImportError:
    import bauer_extern, openrouter_kosten
    import auftragswerkzeuge as aw

log = logging.getLogger("cwb.claude_openrouter")
NAME = "Claude über OpenRouter"
WAHL = "claude-openrouter"
STARTMODELL = "claude_openrouter_startmodell"
HAIKU = "Haiku"
SONNET = "Sonnet"
MODELLFELDER = {
    HAIKU: ("claude_openrouter_haiku_modell", "anthropic/claude-haiku-4.5"),
    SONNET: ("claude_openrouter_modell", "anthropic/claude-sonnet-4.5"),
}
STANDARD_MODELL = MODELLFELDER[HAIKU][1]
BETRIEBSART = "claude_betriebsart"
NORMALBETRIEB = "NORMALBETRIEB"
EILMODUS = "EILMODUS"
TAG_USD = openrouter_kosten.TAG_USD
ABSTAND = openrouter_kosten.ABSTAND
tageslimit = openrouter_kosten.tageslimit


def bauauftrag(text: str) -> bool:
    kopf = text.removeprefix(aw.KONTINGENT_VORSPANN).splitlines()[:6]
    if kopf and kopf[0].strip().upper() == "#RUN#":
        return True
    try:
        return aw.BAUEN in aw.lesen(text, standard=frozenset())
    except ValueError:
        return False


def kostenpflichtiger_bauauftrag(text: str) -> bool:
    """Ein Werkzeugzettel erlaubt den Bau. Die Kopfzeile meldet den Bedarf."""
    kopf = text.removeprefix(aw.KONTINGENT_VORSPANN).lstrip().splitlines()[:6]
    if not kopf or kopf[0].strip().upper() in ("#RUN#", "#ADMIN#", "#BILD#"):
        return False
    return bauauftrag(text) and any(
        re.fullmatch(r"Bauauftrag:\s*(bauen|installieren|dienstneustart|fehlersuche)\s*",
                     zeile.strip(), re.IGNORECASE)
        for zeile in kopf
    )


def kontingent_erschoepft(kontingent: dict) -> bool:
    quelle = kontingent.get("quelle", "")
    return quelle.startswith("RateLimitEvent ") or bool(re.search(
        r"usage limit|hit your limit|out of (?:extra )?usage|"
        r"quota (?:exceeded|exhausted)|kontingent (?:ist )?erschöpft",
        quelle, re.IGNORECASE))


def wechselgrund(text: str, bilanz: dict) -> str:
    if (kostenpflichtiger_bauauftrag(text) and not bilanz.get("abgebrochen")
            and not bilanz.get("ausfuehrer")
            and kontingent_erschoepft(bilanz.get("kontingent") or {})):
        return "Claude-Kontingent erschöpft"
    return ""


def fehlersuche(text: str) -> bool:
    return bool(re.search(
        r"\bfehlersuche\b|\b(?:fehler(?:ursache)?|ursache|fehlschlag|problem)\b"
        r"[^\n.!?]{0,80}\b(?:suchen|finden|ermitteln|analysieren|diagnostizieren|beheben|untersuchen)\b"
        r"|\b(?:diagnostiziere|untersuche|analysiere|behebe)\b[^\n.!?]{0,80}"
        r"\b(?:fehler(?:ursache)?|ursache|fehlschlag|problem)\b",
        text, re.IGNORECASE))


def startmodell(werte: dict) -> str:
    name = werte.get(STARTMODELL)
    return SONNET if name == SONNET else HAIKU


def modell(werte: dict, familie: str | None = None) -> str:
    familie = familie or startmodell(werte)
    schluessel, standard = MODELLFELDER[familie]
    name = str(werte.get(schluessel) or "").strip()
    if name and not re.fullmatch(rf"anthropic/claude-{familie.lower()}-[0-9][0-9.-]*", name):
        raise ValueError(f"Für Claude über OpenRouter ist eine {familie}-Modell-ID erforderlich.")
    return name or standard


def betriebsart(werte: dict) -> str:
    return EILMODUS if werte.get(BETRIEBSART) == EILMODUS else NORMALBETRIEB


class Budget:
    def __init__(self, werte: dict, familie: str | None = None):
        self.modell = modell(werte, familie)
        self._token = bauer_extern._schluessel_lesen(bauer_extern.SCHLUESSELDATEI)
        self._auftrag = Decimal(3 if betriebsart(werte) == EILMODUS else 1)
        self._tag = tageslimit(werte)
        self._beginn = None
        self.kosten = None
        self.kostenstand_gueltig = False
        self.tagesverbrauch = None
        self.fehler = ""
        self._zuletzt = float("-inf")
        self._sperre = asyncio.Lock()

    def umgebung(self) -> dict[str, str]:
        return {
            "ANTHROPIC_BASE_URL": "https://openrouter.ai/api",
            "ANTHROPIC_AUTH_TOKEN": self._token,
            "ANTHROPIC_API_KEY": "",
            "ANTHROPIC_MODEL": self.modell,
            "ANTHROPIC_DEFAULT_OPUS_MODEL": self.modell,
            "ANTHROPIC_DEFAULT_SONNET_MODEL": self.modell,
            "ANTHROPIC_DEFAULT_HAIKU_MODEL": self.modell,
            "CLAUDE_CODE_SUBAGENT_MODEL": self.modell,
            "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1",
        }

    def schwaerzen(self, text: str) -> str:
        return text.replace(self._token, "[geschwärzt]")

    @contextmanager
    def sdk_log_schuetzen(self):
        # SDK-Fehler können Ausschnitte der rohen CLI-Ausgabe enthalten.
        loggers = [logging.getLogger(name) for name in tuple(logging.Logger.manager.loggerDict)
                   if name.startswith("claude_agent_sdk.")]

        def filtere(eintrag):
            meldung = eintrag.getMessage()
            if eintrag.exc_info:
                meldung += "\n" + logging.Formatter().formatException(eintrag.exc_info)
                eintrag.exc_info = None
                eintrag.exc_text = None
            eintrag.msg = self.schwaerzen(meldung)
            eintrag.args = ()
            return True

        for logger in loggers:
            logger.addFilter(filtere)
        try:
            yield
        finally:
            for logger in loggers:
                logger.removeFilter(filtere)

    def _lesen(self):
        return openrouter_kosten.verbrauch(self._token)

    async def pruefen(self, *, sofort=False) -> str:
        async with self._sperre:
            jetzt = asyncio.get_running_loop().time()
            if not sofort and (self.fehler or jetzt - self._zuletzt < ABSTAND):
                return self.fehler
            self._zuletzt = jetzt
            try:
                gesamt, heute = await asyncio.to_thread(self._lesen)
                zeit = datetime.now(timezone.utc)
                self.tagesverbrauch = {
                    "datum": zeit.date(), "gemessen": zeit,
                    "verbrauch": heute, "limit": self._tag,
                }
                if self._beginn is None:
                    self._beginn = gesamt
                if gesamt < self._beginn:
                    raise ValueError("Schlüsselverbrauch rückläufig")
                self.kosten = gesamt - self._beginn
                self.kostenstand_gueltig = True
            except (requests.RequestException, ValueError, KeyError, TypeError, InvalidOperation):
                self.kostenstand_gueltig = False
                self.fehler = self.fehler or "OpenRouter-Kosten konnten nicht geprüft werden."
                log.warning("OpenRouter-Schlüsselverbrauch nicht abrufbar")
                return self.fehler
            if heute >= self._tag:
                self.fehler = self.fehler or f"OpenRouter-Tageslimit erreicht ({heute:.2f} USD)."
            if self.kosten >= self._auftrag:
                self.fehler = self.fehler or f"OpenRouter-Auftragslimit erreicht ({self.kosten:.2f} USD)."
            return self.fehler
