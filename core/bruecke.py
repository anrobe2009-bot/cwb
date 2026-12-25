"""
CWB - Code Workbench
Brücke zu claude.ai im Browser (Vorhaben "Brücke", Stufe B3, siehe
wissen/plan_bruecke.md). B1 (Eingangsordner, core/eingangsordner.py) und B2
(Server-Dienst im Projekt mein-projekt, Ordner bruecke/) sind fertig.

Dieses Modul fragt den Connector-Dienst ausgehend ab (GET .../abholen) und
legt jeden abgeholten Auftrag über core.eingangsordner.ablegen() in denselben
Eingangsordner wie eine Zeitschaltung - die vorhandene Verarbeitung
(core/eingangsordner.py, core/fenster.py) greift danach unverändert,
inklusive Blocknummern-Prüfung, Dublettensperre und #ADMIN#-Sperre.

Zusätzlich zur Sperre in core.eingangsordner.admin_gesperrt() wird ein
#ADMIN#-Auftrag schon hier erkannt und abgelehnt, bevor er überhaupt in den
Eingangsordner gelangt: nur hier lässt sich sofort ein Ablehnungsbericht an
den Connector zurückschicken - die spätere Ablehnung im Eingangsordner
schreibt nur eine Logzeile und verschiebt die Datei, sie lädt nichts hoch.

Die Zugangsdaten (Connector-Adresse, PC-Token) liegen in
core.pfade.BRUECKE_ZUGANG_DATEI und werden nie geloggt oder angezeigt - im
Log steht höchstens, dass die Datei fehlt oder unvollständig ist, nie ihr
Inhalt. Auch eine Netzfehlermeldung wird nie geloggt, weil requests sie mit
der vollen Adresse (samt geheimem Pfadteil) füllt - geloggt wird nur die
Fehlerklasse (z.B. "ConnectTimeout").

Abgeholt und hochgeladen wird bevorzugt über http://localhost:55557 (nginx
auf diesem PC, siehe B2), erst bei einem Fehler über die öffentliche Adresse
aus der Zugangsdatei - beide mit demselben Pfad, denn der geheime Pfadteil
steckt in der Connector-Adresse selbst, nicht im Hostnamen.
"""

import logging
import time
from dataclasses import dataclass
from urllib.parse import urlsplit

import requests
from PySide6.QtCore import QThread, Signal

try:
    from . import chat_notizen, eingangsordner, rollen, wissen_senden
    from .pfade import BRUECKE_ZUGANG_DATEI, einstellungen_lesen, log_einrichten
except ImportError:
    import chat_notizen
    import eingangsordner
    import rollen
    import wissen_senden
    from pfade import BRUECKE_ZUGANG_DATEI, einstellungen_lesen, log_einrichten

log_einrichten()
log = logging.getLogger("cwb.bruecke")

QUELLE_BRUECKE = "bruecke"

# nginx auf diesem PC (B2) - derselbe Pfad wie die oeffentliche Adresse,
# nur ueber localhost statt ueber den Cloudflare Tunnel.
LOKALE_BASIS = "http://localhost:55557"

ZEITLIMIT_SEKUNDEN = 8
ABFRAGE_ABSTAND_MS = 5000
# Fuenf Minuten ohne jeden Erfolg, bevor die einmalige Ansage kommt
# (wissen/plan_bruecke.md, Stufe B3).
AUSFALL_SCHWELLE_SEKUNDEN = 300

# Muss zum Server passen (bruecke/server.py des Connector-Projekts,
# QUITTUNG_SCHWELLE_SEKUNDEN): liefert er einen Auftrag erneut aus, wenn
# innerhalb dieser Zeit keine Quittung ankam - nur zur Begruendung der
# Logzeilen hier, keine eigene Fristpruefung auf dieser Seite.
QUITTUNG_SCHWELLE_SEKUNDEN = 60


class BrueckenFehler(Exception):
    """Weder lokal noch öffentlich erreichbar."""


@dataclass
class Zugangsdaten:
    connector_url: str
    pc_token: str


def zugangsdaten_lesen() -> Zugangsdaten | None:
    """Liest Connector-Adresse und PC-Token aus BRUECKE_ZUGANG_DATEI. `None`,
    wenn die Datei fehlt oder eines der beiden Felder leer ist - der Inhalt
    wird dabei nie geloggt, nur dass das Lesen gelang oder nicht."""
    try:
        zeilen = BRUECKE_ZUGANG_DATEI.read_text(encoding="utf-8-sig").splitlines()
    except OSError as fehler:
        log.info("Brücken-Zugangsdatei nicht lesbar: %s", type(fehler).__name__)
        return None
    werte: dict[str, str] = {}
    for zeile in zeilen:
        schluessel, trenner, wert = zeile.partition("=")
        if trenner:
            werte[schluessel.strip()] = wert.strip()
    connector_url = werte.get("connector_url", "")
    pc_token = werte.get("pc_token", "")
    if not connector_url or not pc_token:
        log.warning("Brücken-Zugangsdatei unvollständig (vorhandene Felder: %s)",
                    sorted(werte.keys()))
        return None
    return Zugangsdaten(connector_url=connector_url, pc_token=pc_token)


def _pfad_ohne_mcp(pfad: str) -> str:
    pfad = pfad.rstrip("/")
    if pfad.lower().endswith("/mcp"):
        pfad = pfad[: -len("/mcp")]
    return pfad


def _basis_urls(connector_url: str) -> tuple[str, str]:
    """(lokale Basis, öffentliche Basis), beide ohne "/mcp" und ohne
    abschließenden Schrägstrich."""
    teile = urlsplit(connector_url)
    pfad = _pfad_ohne_mcp(teile.path)
    oeffentlich = f"{teile.scheme}://{teile.netloc}{pfad}"
    lokal = f"{LOKALE_BASIS}{pfad}"
    return lokal, oeffentlich


def _anfrage(methode: str, endpunkt: str, zugang: Zugangsdaten, **kwargs) -> requests.Response:
    """Versucht `methode` auf `endpunkt` zuerst lokal, bei jedem Fehler
    (Zeitüberschreitung, Verbindungsfehler, Fehlerstatus) danach öffentlich.
    Scheitern beide, steht BrueckenFehler - ihre Meldung ist nur die
    Fehlerklasse, nie der volle requests-Fehlertext (der die Adresse samt
    geheimem Pfadteil enthielte)."""
    lokal, oeffentlich = _basis_urls(zugang.connector_url)
    headers = {"X-PC-Token": zugang.pc_token}
    letzter_fehlertyp = "unbekannt"
    for name, basis in (("lokal", lokal), ("öffentlich", oeffentlich)):
        try:
            antwort = requests.request(
                methode, basis + endpunkt, headers=headers,
                timeout=ZEITLIMIT_SEKUNDEN, **kwargs,
            )
            antwort.raise_for_status()
            return antwort
        except requests.RequestException as fehler:
            letzter_fehlertyp = type(fehler).__name__
            log.info("Brücke %s nicht erreichbar (%s)", name, letzter_fehlertyp)
    raise BrueckenFehler(letzter_fehlertyp)


def abholen(zugang: Zugangsdaten) -> dict | None:
    """Ein Abholversuch gegen GET .../abholen. Der Server (server.py,
    cwb_abholen) antwortet immer mit {"auftrag": {...}} oder {"auftrag":
    None} - nie mit den Feldern direkt auf oberster Ebene. `None` kommt
    zurueck, wenn gerade kein Auftrag wartet (leere Antwort, "auftrag" fehlt
    oder ist None, oder das verschachtelte Objekt hat kein Feld "text").
    Wirft BrueckenFehler, wenn der Dienst weder lokal noch öffentlich
    erreichbar war."""
    antwort = _anfrage("GET", "/abholen", zugang)
    if antwort.status_code == 204 or not antwort.content:
        return None
    try:
        daten = antwort.json()
    except ValueError:
        log.warning("Antwort von /abholen ist kein gültiges JSON")
        return None
    if not isinstance(daten, dict):
        return None
    auftrag = daten.get("auftrag")
    if not isinstance(auftrag, dict) or not str(auftrag.get("text", "")).strip():
        return None
    return auftrag


def bericht_hochladen(zugang: Zugangsdaten, auftrag_nummer, text: str) -> None:
    """POST .../bericht mit {auftrag_nummer, text}. Wirft BrueckenFehler bei
    Netzfehlern - der Aufrufer entscheidet, ob er das nur loggt oder erneut
    versucht."""
    _anfrage("POST", "/bericht", zugang,
             json={"auftrag_nummer": auftrag_nummer, "text": text})


def nachtbericht_hochladen(zugang: Zugangsdaten, projekt: str, text: str) -> None:
    """POST .../nachtbericht mit {projekt, text} - fuer Leitstand (Block 72,
    core/leitstand.py, wissen/plan_leitstand.md), wenn er anhaelt und
    wissen/nachtbericht.md geschrieben hat, damit die KI im Chat ihn morgens
    holen kann, ohne CWB dafuer erst zu oeffnen. Anders als
    `bericht_hochladen` haengt dieser Bericht an keinem Brücken-Auftrag,
    darum ein eigener Endpunkt. Der Connector-Dienst (Projekt mein-projekt)
    muss ihn dafuer kennen - wirft BrueckenFehler wie jede andere Anfrage,
    wenn er es (noch) nicht tut; der Aufrufer behandelt das als
    best-effort und loggt nur."""
    _anfrage("POST", "/nachtbericht", zugang, json={"projekt": projekt, "text": text})


def quittieren(zugang: Zugangsdaten, auftrag_nummer) -> None:
    """POST .../quittung mit {auftrag_nummer}. Erst danach gilt ein Auftrag
    beim Server endgueltig als abgeholt (server.py, cwb_quittung) - ohne
    Quittung liefert er ihn nach QUITTUNG_SCHWELLE_SEKUNDEN erneut aus.
    Wirft BrueckenFehler bei Netzfehlern; der Aufrufer entscheidet, ob er das
    nur loggt (die naechste Auslieferung desselben Auftrags wird dann anhand
    seiner auftrag_nummer erkannt und nicht doppelt abgelegt, siehe
    BrueckenFaden._abgelegt)."""
    _anfrage("POST", "/quittung", zugang, json={"auftrag_nummer": auftrag_nummer})


class BrueckenFaden(QThread):
    """Fragt den Connector-Dienst alle fünf Sekunden ab, solange der Schalter
    "Brücke" an ist (core/fenster.py, F12 → Verhalten, Umschalt+F8). Läuft in
    einem eigenen Thread und blockiert die Oberfläche nie: jeder
    Abholversuch hat ein kurzes Zeitlimit, `anhalten()` wirkt spätestens nach
    100 ms.

    `markierung_erkennen` kommt wie beim Eingangsordner von außen herein
    (core/fenster.py) - dieses Modul kennt sonst kein fenster.py."""

    nicht_erreichbar = Signal()
    hinweis = Signal(str)

    def __init__(self, markierung_erkennen, eltern=None, *, rollenprojekt=None):
        super().__init__(eltern)
        self._markierung_erkennen = markierung_erkennen
        self._rollenprojekt = rollenprojekt
        self._laeuft = True
        self._letzter_erfolg = time.monotonic()
        self._ausfall_gemeldet = False
        # auftrag_nummern, die in diesem Lauf schon im Eingangsordner liegen
        # (abgelegt oder als #ADMIN# abgelehnt) - schuetzt vor doppelter
        # Ablage, wenn der Server denselben Auftrag erneut ausliefert, weil
        # die Quittung nicht ankam (Netzfehler zwischen Ablage und Quittung).
        self._abgelegt: set[int] = set()
        self._naechste_notizen = 0.0
        self._naechstes_senden = 0.0

    def _notizen_holen(self) -> None:
        """Chat-Notizen beim Start und dann alle paar Minuten; stört die Brücke nie."""
        if time.monotonic() < self._naechste_notizen:
            return
        self._naechste_notizen = time.monotonic() + chat_notizen.ABSTAND_SEKUNDEN
        try:
            wert = einstellungen_lesen().get(chat_notizen.SCHLUESSEL)
            if not (chat_notizen.STANDARD if wert is None else bool(wert)):
                return
            zugang = zugangsdaten_lesen()
            if zugang is not None:
                chat_notizen.abholen(
                    [basis + "/mcp" for basis in _basis_urls(zugang.connector_url)])
        except chat_notizen.NotizFehler as fehler:
            log.info("Chat-Notizen nicht abgeholt: %s", fehler)
        except Exception as fehler:  # noqa: BLE001 - nur die Klasse, die Adresse ist geheim
            log.error("Chat-Notizen nicht abgeholt: %s", type(fehler).__name__)

    def _wissen_senden(self) -> None:
        """Geändertes Stammwissen an den Chat; stört die Brücke nie."""
        if time.monotonic() < self._naechstes_senden:
            return
        self._naechstes_senden = time.monotonic() + wissen_senden.ABSTAND_SEKUNDEN
        try:
            wert = einstellungen_lesen().get(wissen_senden.SCHLUESSEL)
            if not (wissen_senden.STANDARD if wert is None else bool(wert)):
                return
            zugang = zugangsdaten_lesen()
            if zugang is None:
                return
            meldung = wissen_senden.abgleichen(
                lambda daten: _anfrage("POST", "/protokoll", zugang, json=daten).json(),
                lambda: self._laeuft)
            if meldung:
                self.hinweis.emit(meldung)
        except BrueckenFehler as fehler:
            log.info("Stammwissen nicht gesendet: %s", fehler)
        except Exception as fehler:  # noqa: BLE001 - nur die Klasse, die Adresse ist geheim
            log.error("Stammwissen nicht gesendet: %s", type(fehler).__name__)

    def anhalten(self) -> None:
        self._laeuft = False

    def _warten(self) -> None:
        """Wartet bis zu ABFRAGE_ABSTAND_MS, bricht aber in 100-ms-Schritten
        sofort ab, sobald `anhalten()` aufgerufen wurde - sonst dauerte ein
        Stopp bis zu fünf Sekunden."""
        for _ in range(max(1, ABFRAGE_ABSTAND_MS // 100)):
            if not self._laeuft:
                return
            self.msleep(100)

    def run(self) -> None:
        log.info("Brücke gestartet")
        while self._laeuft:
            try:
                self._einen_durchlauf()
                self._letzter_erfolg = time.monotonic()
                self._ausfall_gemeldet = False
                self._notizen_holen()
                self._wissen_senden()
            except BrueckenFehler:
                self._fehler_merken()
            except Exception:  # noqa: BLE001
                log.exception("Brücke: unerwarteter Fehler beim Abholen")
            self._warten()
        log.info("Brücke angehalten")

    def _fehler_merken(self) -> None:
        if not self._ausfall_gemeldet and (
                time.monotonic() - self._letzter_erfolg > AUSFALL_SCHWELLE_SEKUNDEN):
            self._ausfall_gemeldet = True
            self.nicht_erreichbar.emit()

    def _einen_durchlauf(self) -> None:
        """Eine Abfrage. Fehlt die Zugangsdatei, zählt das wie ein
        Netzfehler (BrueckenFehler) - ohne sie ist die Brücke ohnehin nicht
        erreichbar, und auch das soll nach fünf Minuten einmal angesagt
        werden.

        Das Feld heisst beim Server "nummer" (server.py, cwb_abholen), nicht
        "auftrag_nummer" - das ist nur der interne Name in core/
        eingangsordner.py."""
        zugang = zugangsdaten_lesen()
        if zugang is None:
            raise BrueckenFehler("keine Zugangsdaten")
        auftrag = abholen(zugang)
        if auftrag is None:
            return
        nummer = auftrag.get("nummer")
        text = str(auftrag.get("text", ""))
        projekt = str(auftrag.get("projekt", ""))
        log.info("Brücke: Auftrag abgeholt (Nummer %s)", nummer)
        if nummer in self._abgelegt:
            log.info("Brücke: Auftrag %s erneut zugestellt (Quittung wohl verloren) - "
                      "nicht erneut abgelegt, nur erneut quittiert", nummer)
            self._quittieren_versuchen(zugang, nummer)
            return
        if text.lstrip().startswith("#ROLLEN#"):
            ziel = self._rollenprojekt
            if ziel is None or projekt != ziel.name:
                antwort = "Rollenbefehl erfordert den genauen Namen des in CWB geöffneten Projekts."
            else:
                antwort = rollen.brueckenbefehl(ziel.pfad, projekt, text.lstrip()[len("#ROLLEN#"):])
            bericht_hochladen(zugang, nummer, antwort)
            self._abgelegt.add(nummer)
            self._quittieren_versuchen(zugang, nummer)
            return
        if text.strip().casefold() == "status":
            pausiert = einstellungen_lesen().get("warteschlange_pausiert") is True
            bericht_hochladen(zugang, nummer, "pausiert" if pausiert else "aktiv")
            self._abgelegt.add(nummer)
            self._quittieren_versuchen(zugang, nummer)
            return
        art, _ = self._markierung_erkennen(text)
        if art == "admin":
            log.warning("Brücke: #ADMIN#-Auftrag abgelehnt (Auftrag %s)", nummer)
            try:
                bericht_hochladen(
                    zugang, nummer, "Abgelehnt: #ADMIN# ist über die Brücke gesperrt.",
                )
            except BrueckenFehler:
                log.info("Brücke: Ablehnungsbericht nicht hochgeladen (Netzfehler)")
            self._abgelegt.add(nummer)
            self._quittieren_versuchen(zugang, nummer)
            return
        # Block 73: eingangsordner.ablegen() prueft selbst, auf der Platte
        # statt im Speicher, ob diese auftrag_nummer schon einmal abgelegt
        # wurde - auch aus einem frueheren CWB-Lauf oder einem anderen
        # Fenster. `self._abgelegt` bleibt als schnelle Abkuerzung innerhalb
        # dieses Laufs bestehen, ist fuer die eigentliche Dublettensperre
        # aber nicht mehr nötig.
        ziel = eingangsordner.ablegen(QUELLE_BRUECKE, text, projekt=projekt, auftrag_nummer=nummer)
        self._abgelegt.add(nummer)
        if ziel is None:
            log.info("Brücke: Auftrag %s war schon da, übersprungen", nummer)
        else:
            log.info("Brücke: Auftrag abgelegt (Nummer %s, Projekt %r)", nummer, projekt or "egal")
        # Quittung sofort, sobald die Datei sicher im Eingangsordner liegt
        # (oder feststeht, dass sie schon dort liegt) - VOR jeder Ausführung,
        # die asynchron im GUI-Faden passiert. Damit hoert der Server auf,
        # denselben Auftrag erneut auszuliefern, bevor er ueberhaupt
        # begonnen hat.
        self._quittieren_versuchen(zugang, nummer)

    def _quittieren_versuchen(self, zugang: Zugangsdaten, nummer) -> None:
        """Best-effort: scheitert die Quittung an einem Netzfehler, liefert
        der Server denselben Auftrag nach QUITTUNG_SCHWELLE_SEKUNDEN erneut
        aus - `_einen_durchlauf` erkennt ihn dann ueber `self._abgelegt` und
        versucht nur die Quittung erneut, ohne ihn ein zweites Mal
        abzulegen."""
        try:
            quittieren(zugang, nummer)
        except BrueckenFehler:
            log.info("Brücke: Quittung nicht gesendet (Auftrag %s), Server liefert nach "
                      "%d s erneut aus", nummer, QUITTUNG_SCHWELLE_SEKUNDEN)
            return
        log.info("Brücke: Auftrag quittiert (Nummer %s)", nummer)


# ---------------------------------------------------------------------------
# Zaehlen bei ausgeschalteter Bruecke: nichts abholen, nichts ausfuehren.
# ---------------------------------------------------------------------------

# Wie oft bei "aus" gezaehlt wird und wie oft die Warnung gesprochen wird.
ZAEHL_ABSTAND_SEKUNDEN = 20
ANSAGE_ABSTAND_SEKUNDEN = 120
# Der Server liefert einen Auftrag ohne Quittung nach QUITTUNG_SCHWELLE_SEKUNDEN
# erneut aus; dazwischen taucht er bei der naechsten Abfrage nicht auf. Ein
# gesehener Auftrag zaehlt deshalb so lange als wartend.
ZAEHL_GEDAECHTNIS_SEKUNDEN = QUITTUNG_SCHWELLE_SEKUNDEN + 15


def zaehl_abfrage(zugang: Zugangsdaten):
    """Dieselbe Abfrage wie sonst (GET /abholen), aber der Auftrag wird NICHT
    quittiert, NICHT abgelegt und NICHT ausgefuehrt: der Server liefert ihn
    spaeter erneut aus, nichts geht verloren. Gibt die Auftragsnummer zurueck
    (oder "?", wenn der Server keine nennt), `None` wenn nichts wartet.
    Wirft BrueckenFehler bei Netzfehlern."""
    auftrag = abholen(zugang)
    if auftrag is None:
        return None
    nummer = auftrag.get("nummer")
    return nummer if nummer is not None else "?"


class WarteZaehler:
    """Merkt sich die zuletzt gesehenen Auftragsnummern mit Zeitpunkt. Die
    Zahl der wartenden ist die Zahl der Nummern, die innerhalb des
    Gedaechtnisses gesehen wurden (untere Schranke: der Server nennt nur den
    jeweils naechsten Auftrag)."""

    def __init__(self, gedaechtnis: float = ZAEHL_GEDAECHTNIS_SEKUNDEN):
        self._gedaechtnis = gedaechtnis
        self._gesehen: dict = {}

    def melden(self, nummer, jetzt: float) -> None:
        if nummer is not None:
            self._gesehen[nummer] = jetzt

    def anzahl(self, jetzt: float) -> int:
        self._gesehen = {n: t for n, t in self._gesehen.items()
                         if jetzt - t <= self._gedaechtnis}
        return len(self._gesehen)

    def leeren(self) -> None:
        self._gesehen.clear()


def warnsatz(anzahl: int) -> str:
    """Der gesprochene Warnsatz."""
    if anzahl == 1:
        return "Die Brücke ist aus, ein Auftrag wartet."
    return f"Die Brücke ist aus, {anzahl} Aufträge warten."


class BrueckenWarnung:
    """Entscheidet, wann die Warnung "Brücke aus, N warten" gesprochen wird:
    nur bei ausgeschalteter Brücke, nicht bei Not-Aus, nur bei N > 0, sofort
    beim ersten Mal und dann alle ANSAGE_ABSTAND_SEKUNDEN. Reine Logik ohne
    Qt, `jetzt` kommt von aussen."""

    def __init__(self, abstand: float = ANSAGE_ABSTAND_SEKUNDEN):
        self._abstand = abstand
        self._letzte = None

    def zuruecksetzen(self) -> None:
        self._letzte = None

    def pruefen(self, an: bool, not_aus: bool, wartende: int, jetzt: float) -> str | None:
        if an or not_aus or wartende <= 0:
            self._letzte = None
            return None
        if self._letzte is not None and jetzt - self._letzte < self._abstand:
            return None
        self._letzte = jetzt
        return warnsatz(wartende)


class ZaehlFaden(QThread):
    """Eine einzelne Zaehl-Abfrage im eigenen Thread (blockiert die
    Oberflaeche nie). `gesehen` liefert die Nummer oder None, `fehler` meldet
    einen Netzfehler."""

    gesehen = Signal(object)
    fehler = Signal()

    def run(self) -> None:
        zugang = zugangsdaten_lesen()
        if zugang is None:
            self.fehler.emit()
            return
        try:
            nummer = zaehl_abfrage(zugang)
        except BrueckenFehler:
            self.fehler.emit()
            return
        except Exception:  # noqa: BLE001
            log.exception("Brücke: Zählen der wartenden Aufträge fehlgeschlagen")
            self.fehler.emit()
            return
        self.gesehen.emit(nummer)


class NachtberichtFaden(QThread):
    """Laedt einen Nachtbericht hoch (core/leitstand.py, Block 72,
    wissen/plan_leitstand.md) - eigener Thread wie BerichtFaden, ein
    Netzfehler beim Hochladen darf die Oberflaeche nie blockieren. Anders als
    BerichtFaden haengt dieser Bericht an keinem Brücken-Auftrag, sondern am
    Projektnamen (core.bruecke.nachtbericht_hochladen)."""

    fertig_da = Signal(bool)

    def __init__(self, projekt: str, text: str, eltern=None):
        super().__init__(eltern)
        self._projekt = projekt
        self._text = text

    def run(self) -> None:
        zugang = zugangsdaten_lesen()
        if zugang is None:
            log.info("Nachtbericht nicht hochgeladen (Projekt %s): keine Zugangsdaten",
                      self._projekt)
            self.fertig_da.emit(False)
            return
        try:
            nachtbericht_hochladen(zugang, self._projekt, self._text)
        except BrueckenFehler:
            log.info("Nachtbericht nicht hochgeladen (Projekt %s): Brücke nicht erreichbar",
                      self._projekt)
            self.fertig_da.emit(False)
            return
        except Exception:  # noqa: BLE001
            log.exception("Nachtbericht nicht hochgeladen (Projekt %s)", self._projekt)
            self.fertig_da.emit(False)
            return
        log.info("Nachtbericht hochgeladen (Projekt %s)", self._projekt)
        self.fertig_da.emit(True)


class BerichtFaden(QThread):
    """Lädt genau einen Bericht-Text zu einem bereits abgeschlossenen
    Brücken-Auftrag hoch (core/fenster.py, _fertig/_terminal_fertig/
    _bild_fertig). Eigener Thread pro Hochladung, wie BildFaden/TerminalFaden
    - ein Netzfehler beim Hochladen darf die Oberfläche nie blockieren."""

    fertig_da = Signal(bool)

    def __init__(self, auftrag_nummer, text: str, eltern=None):
        super().__init__(eltern)
        self._auftrag_nummer = auftrag_nummer
        self._text = text

    def run(self) -> None:
        zugang = zugangsdaten_lesen()
        if zugang is None:
            log.warning("Bericht nicht hochgeladen (Auftrag %s): keine Zugangsdaten",
                        self._auftrag_nummer)
            self.fertig_da.emit(False)
            return
        try:
            bericht_hochladen(zugang, self._auftrag_nummer, self._text)
        except BrueckenFehler:
            log.info("Bericht nicht hochgeladen (Auftrag %s): Brücke nicht erreichbar",
                      self._auftrag_nummer)
            self.fertig_da.emit(False)
            return
        except Exception:  # noqa: BLE001
            log.exception("Bericht nicht hochgeladen (Auftrag %s)", self._auftrag_nummer)
            self.fertig_da.emit(False)
            return
        log.info("Bericht hochgeladen (Auftrag %s)", self._auftrag_nummer)
        self.fertig_da.emit(True)
