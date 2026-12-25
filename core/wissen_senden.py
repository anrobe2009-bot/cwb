"""
Legt Stamm und Äste des Stammwissens beim Connector-Dienst ab, damit der Chat
sie lesen kann: je Eintrag ein Protokoll, das mit ersetzen=wahr überschrieben
wird. Gesendet wird nur Geändertes, ohne Modellaufruf. Das Stammwissen selbst
wird dabei nur gelesen.
"""

import hashlib
import json
import logging

try:
    from . import stammwissen
except ImportError:
    import stammwissen

log = logging.getLogger("cwb.wissen_senden")

SCHLUESSEL = "wissen_senden"
STANDARD = True
ABSTAND_SEKUNDEN = 30
TITEL_AST = "Stammwissen"
TITEL_STAMM = "Stammwissen Stamm"
PROJEKT_STAMM = "zentrale"
MELDUNG_OHNE_ERSETZEN = (
    "Stammwissen an den Chat: Der Server kann Protokolle noch nicht ersetzen. "
    "Bis zum nächsten Start wird nichts mehr gesendet.")

# Gilt für den ganzen Programmlauf, auch wenn die Brücke neu gestartet wird.
_gesperrt = False


def _gemerkt_datei():
    return stammwissen.ordner() / "gesendet.json"


def _gemerkt_lesen() -> dict:
    try:
        daten = json.loads(_gemerkt_datei().read_text(encoding="utf-8"))
        return daten if isinstance(daten, dict) else {}
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as fehler:
        log.error("Sendestand nicht lesbar: %s", type(fehler).__name__)
        return {}


def _gemerkt_schreiben(stand: dict) -> None:
    try:
        _gemerkt_datei().parent.mkdir(parents=True, exist_ok=True)
        _gemerkt_datei().write_text(json.dumps(stand), encoding="utf-8")
    except OSError as fehler:
        log.error("Sendestand nicht schreibbar: %s", fehler)


def _eintraege():
    """(Datei, Projekt, Titel) für Stamm und jeden Ast."""
    yield stammwissen.stamm_datei(), PROJEKT_STAMM, TITEL_STAMM
    for datei in sorted((stammwissen.ordner() / "ast").glob("*.md")):
        yield datei, datei.stem, TITEL_AST


def abgleichen(senden, weiter=lambda: True) -> str:
    """Sendet Geändertes über `senden(daten) -> Antwort als dict`.
    Gibt eine Meldung für den Verlauf zurück, sonst einen leeren Text.
    Netzfehler aus `senden` gehen an den Aufrufer."""
    global _gesperrt
    if _gesperrt:
        return ""
    stand = _gemerkt_lesen()
    for datei, projekt, titel in _eintraege():
        if not weiter():
            break
        try:
            text = stammwissen.bereinigen(datei.read_text(encoding="utf-8", errors="replace")).strip()
        except FileNotFoundError:
            continue
        except OSError as fehler:
            log.error("%s nicht lesbar: %s", datei.name, type(fehler).__name__)
            continue
        schluessel = f"{projekt}/{titel}"
        kennung = hashlib.sha256(text.encode("utf-8")).hexdigest()
        if not text or stand.get(schluessel) == kennung:
            continue
        antwort = senden({"projekt": projekt, "titel": titel, "art": "hinweis",
                          "text": text, "ersetzen": True})
        # Auch ohne "ersetzt" ist der Text angekommen: nie zweimal denselben anhängen.
        stand[schluessel] = kennung
        _gemerkt_schreiben(stand)
        if not isinstance(antwort, dict) or "ersetzt" not in antwort:
            _gesperrt = True
            log.warning(MELDUNG_OHNE_ERSETZEN)
            return MELDUNG_OHNE_ERSETZEN
        log.info("Stammwissen gesendet: %s", schluessel)
    return ""
