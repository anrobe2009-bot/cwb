"""
Holt Notizen, die der Chat auf claude.ai per protokoll_ablegen hinterlegt, und
legt sie beim Ast des genannten Projekts ab. Benutzt dieselbe Connector-Adresse
wie der Chat (MCP über HTTP), der Server bleibt unverändert. Kein Modellaufruf.

Form einer Notiz: art "hinweis", titel "Chat-Notiz", im Text

    CHATNOTIZ <ast>
    ...
    ENDE CHATNOTIZ

Die Adresse enthält ein Geheimnis und wird nie geloggt.
"""

import json
import logging
import re

import requests

try:
    from . import stammwissen
except ImportError:
    import stammwissen

log = logging.getLogger("cwb.chat_notizen")

SCHLUESSEL = "chat_notizen_abholen"
STANDARD = True
TITEL = "Chat-Notiz"
ABSTAND_SEKUNDEN = 300
ZEITLIMIT_SEKUNDEN = 8
LISTE_ANZAHL = 50
GEMERKT_MAX = 500

_NOTIZ = re.compile(r"(?ms)^CHATNOTIZ[ \t]+([^\n]+?)[ \t\r]*\n(.*?)^ENDE CHATNOTIZ[ \t\r]*$")


class NotizFehler(Exception):
    """Werkzeugaufruf gescheitert; die Meldung enthält nie die Adresse."""


def _antwort_lesen(antwort, kennung: int) -> dict:
    text = antwort.content.decode("utf-8", errors="replace")
    if "text/event-stream" in antwort.headers.get("Content-Type", ""):
        stuecke = [z[5:].strip() for z in text.splitlines() if z.startswith("data:")]
    else:
        stuecke = [text]
    for stueck in stuecke:
        try:
            daten = json.loads(stueck)
        except ValueError:
            continue
        if isinstance(daten, dict) and daten.get("id") == kennung:
            ergebnis = daten.get("result")
            if isinstance(ergebnis, dict):
                return ergebnis
            break
    raise NotizFehler("keine brauchbare Antwort")


class Verbindung:
    """Eine MCP-Sitzung gegen eine Connector-Adresse."""

    def __init__(self, url: str):
        self._url = url
        self._kopf = {"Accept": "application/json, text/event-stream"}
        self._kennung = 0
        antwort = self._senden("initialize", {
            "protocolVersion": "2025-06-18", "capabilities": {},
            "clientInfo": {"name": "cwb", "version": "1"},
        })
        sitzung = antwort.headers.get("Mcp-Session-Id")
        if sitzung:
            self._kopf["Mcp-Session-Id"] = sitzung
        version = _antwort_lesen(antwort, self._kennung).get("protocolVersion")
        self._kopf["MCP-Protocol-Version"] = str(version or "2025-06-18")
        self._senden("notifications/initialized", None, meldung=True)

    def _senden(self, methode: str, parameter, meldung: bool = False):
        nachricht = {"jsonrpc": "2.0", "method": methode}
        if not meldung:
            self._kennung += 1
            nachricht["id"] = self._kennung
        if parameter is not None:
            nachricht["params"] = parameter
        try:
            antwort = requests.post(self._url, json=nachricht, headers=self._kopf,
                                    timeout=ZEITLIMIT_SEKUNDEN)
            antwort.raise_for_status()
        except requests.RequestException as fehler:
            raise NotizFehler(type(fehler).__name__) from None
        return antwort

    def werkzeug(self, name: str, argumente: dict) -> str:
        antwort = self._senden("tools/call", {"name": name, "arguments": argumente})
        ergebnis = _antwort_lesen(antwort, self._kennung)
        if ergebnis.get("isError"):
            raise NotizFehler(f"Werkzeug {name} meldet einen Fehler")
        return "\n".join(str(t.get("text", "")) for t in ergebnis.get("content") or []
                         if isinstance(t, dict) and t.get("type") == "text")


def verbinden(urls) -> Verbindung:
    letzter = NotizFehler("keine Adresse")
    for url in urls:
        try:
            return Verbindung(url)
        except NotizFehler as fehler:
            letzter = fehler
    raise letzter


def _nummern(liste: str) -> list[int]:
    """Die erste Zahl jeder Zeile mit dem Notiz-Titel ist die Protokollnummer."""
    nummern = []
    for zeile in liste.splitlines():
        treffer = re.search(r"\d+", zeile)
        if treffer and TITEL.casefold() in zeile.casefold():
            nummern.append(int(treffer[0]))
    return sorted(set(nummern))


def _gemerkt_datei():
    return stammwissen.ordner() / "chat_notizen.json"


def _gemerkt_lesen() -> list[int]:
    try:
        daten = json.loads(_gemerkt_datei().read_text(encoding="utf-8"))
        return [int(n) for n in daten]
    except FileNotFoundError:
        return []
    except (OSError, ValueError, TypeError) as fehler:
        log.error("Merkliste der Chat-Notizen nicht lesbar: %s", type(fehler).__name__)
        return []


def _gemerkt_schreiben(nummern: list[int]) -> None:
    try:
        _gemerkt_datei().parent.mkdir(parents=True, exist_ok=True)
        _gemerkt_datei().write_text(json.dumps(nummern[-GEMERKT_MAX:]), encoding="utf-8")
    except OSError as fehler:
        log.error("Merkliste der Chat-Notizen nicht schreibbar: %s", fehler)


def abholen(urls) -> int:
    """Holt neue Notizen; gibt die Zahl der übernommenen zurück."""
    verbindung = verbinden(urls)
    liste = verbindung.werkzeug("protokolle_liste", {"anzahl": LISTE_ANZAHL, "art": "hinweis"})
    gemerkt = _gemerkt_lesen()
    uebernommen = 0
    for nummer in _nummern(liste):
        if nummer in gemerkt:
            continue
        text = verbindung.werkzeug("protokoll_lesen", {"nummer": nummer})
        notizen = _NOTIZ.findall(text)
        if not notizen:
            log.warning("Chat-Notiz %d ohne CHATNOTIZ-Block, übergangen", nummer)
        erledigt = True
        for ast, inhalt in notizen:
            ergebnis = stammwissen.chat_notiz_ablegen(ast, inhalt, nummer)
            if ergebnis is None:
                erledigt = False
            elif ergebnis:
                uebernommen += 1
                log.info("Chat-Notiz %d übernommen", nummer)
            else:
                log.warning("Chat-Notiz %d: Projekt unbekannt oder Text leer", nummer)
        if erledigt:
            gemerkt.append(nummer)
            _gemerkt_schreiben(gemerkt)
    return uebernommen
