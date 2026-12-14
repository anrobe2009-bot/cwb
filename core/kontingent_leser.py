"""Kontingent-Leser: Claude-Limits aus dem Ratenlimit-Ereignis, Codex aus Dateien.

Es wird kein Browser gestartet und keine Seite geöffnet (claude.ai und
chatgpt.com bleiben außen vor). Claude: Das Claude-Programm meldet im
Ausgabestrom ein RateLimitEvent; `claude_limits.py` merkt es in
`kontingent.json` (Quelle "sdk"), dieses Modul macht daraus den Stand
(Sitzung, Woche; Woche notfalls als Schätzung nach der Uhr). Codex kommt aus
den Sitzungsdateien (`codex_limits.py`). Fehler werden mit Grund gemeldet,
nie wird ein Wert geraten, der nicht als Schätzung gekennzeichnet ist.
"""

import logging
import threading
from dataclasses import dataclass, replace
from datetime import datetime, timedelta

try:
    from .zeit import zeitzone_laden
    from . import claude_limits, codex_limits
    from .claude_limits import lokal_naiv  # noqa: F401 (von fenster.py genutzt)
except ImportError:  # Start ohne Paket
    from zeit import zeitzone_laden
    import claude_limits
    import codex_limits
    from claude_limits import lokal_naiv  # noqa: F401

log = logging.getLogger("cwb.kontingent_leser")

ZEITZONE = zeitzone_laden("Europe/Berlin")
TAKT_SEKUNDEN = 15 * 60
VERALTET_NACH = timedelta(minutes=45)


@dataclass(frozen=True)
class ClaudeWerte:
    """Claude-Stand. `sitzung_prozent` ist None ohne Messwert; `woche_art`
    sagt, woher die Woche kommt (gemessen, manuell, manuell_veraltet,
    geschaetzt)."""
    sitzung_prozent: float | None
    sitzung_reset: datetime | None
    woche_prozent: float
    woche_reset: datetime | None
    woche_art: str = "gemessen"


def jetzt_berlin():
    return datetime.now(ZEITZONE)


# ---------------------------------------------------------------- Zustand

@dataclass(frozen=True)
class Messung:
    werte: object = None
    gemessen: datetime | None = None
    fehler: str = ""

    def veraltet(self, jetzt):
        return self.werte is None or self.gemessen is None or \
            jetzt - self.gemessen > VERALTET_NACH or bool(self.fehler)


class KontingentLeser:
    """Hält je Dienst die letzte Messung; Lesen im Takt oder auf Zuruf."""

    def __init__(self, bei_aenderung=None, uhr=jetzt_berlin, codex_quelle=None,
                 fenster_quelle=None, werte_quelle=None):
        self._codex_quelle = codex_quelle or codex_limits.lesen
        # Quelle der Ratenlimit-Einträge (Standard: kontingent.json) und der
        # Einstellungen (für den Von-Hand-Wochenwert); in Tests ersetzbar.
        self._fenster_quelle = fenster_quelle or claude_limits.laden
        self.werte_quelle = werte_quelle or (lambda: {})
        self._bei_aenderung = bei_aenderung
        self._uhr = uhr
        self._sperre = threading.Lock()
        self._lauf = threading.Event()
        self._ende = threading.Event()
        self.messungen = {name: Messung() for name in ("claude", "codex")}
        self.fenster = {}

    def claude_lesen(self):
        """Baut den Claude-Stand aus den gemerkten Ratenlimit-Einträgen. Ohne
        Eintrag gilt die Woche als Schätzung nach der Uhr, die Sitzung bleibt
        unbekannt (None). Kein Browser, keine Anmeldung."""
        jetzt = self._uhr()
        try:
            fenster = self._fenster_quelle()
            woche = claude_limits.woche_stand(fenster, self.werte_quelle(), jetzt)
            sitzung, sitzung_reset = claude_limits.sitzung_stand(fenster, jetzt)
        except Exception as fehler:  # noqa: BLE001
            grund = f"claude: unerwarteter Fehler {type(fehler).__name__}: {fehler}"
            log.exception("Claude-Limits lesen: %s", grund)
            with self._sperre:
                self.messungen["claude"] = replace(self.messungen["claude"], fehler=grund)
            self._melden()
            return self.messungen["claude"]
        werte = ClaudeWerte(sitzung, sitzung_reset, woche.prozent, woche.reset, woche.art)
        # Messzeit: nur ein echter Messwert hat eine; Schätzung hat keine.
        gemessen = woche.stand if woche.gemessen else None
        with self._sperre:
            vorher = self.messungen["claude"].werte
            self.fenster = fenster
            self.messungen["claude"] = Messung(werte, gemessen)
        if werte != vorher:
            log.info("Claude-Stand: Woche %.0f %% (%s), Sitzung %s", werte.woche_prozent,
                     werte.woche_art, sitzung)
            self._melden()
        return self.messungen["claude"]

    def claude_woche_warnung(self, jetzt=None):
        """(warnt, Prozent): Wochenwarnung des SDK (nur Anzeige, sperrt nicht)."""
        with self._sperre:
            fenster = dict(self.fenster)
        return claude_limits.woche_warnung(fenster, jetzt or self._uhr())

    def claude_text(self, jetzt=None):
        """Statuszeile zur Woche: 'Woche Warnung N %', 'Woche geschätzt N %' u. ä.,
        leer bei unauffälligem Messwert."""
        werte = self.werte("claude").werte
        if werte is None:
            return ""
        warnt, prozent = self.claude_woche_warnung(jetzt)
        if warnt:
            return claude_limits.warnung_text(prozent)
        return claude_limits.stand_text(claude_limits.WocheStand(
            werte.woche_prozent, werte.woche_reset, werte.woche_art))

    def claude_pause(self, jetzt=None):
        """Harte Weiche: (Pause bis als naive Ortszeit, Grund) oder (None, "")."""
        with self._sperre:
            fenster = dict(self.fenster)
        return claude_limits.pause_aus_datei(jetzt or self._uhr(), fenster=fenster)

    def codex_lesen(self):
        """Liest den Codex-Stand aus den Sitzungsdateien (kein Browser, jederzeit
        möglich). Bei Fehler bleibt der letzte Wert; es wird nichts geraten."""
        jetzt = self._uhr()
        try:
            stand = self._codex_quelle(jetzt=jetzt)
        except codex_limits.CodexFehler as fehler:
            grund = f"codex: {fehler}"
        except Exception as fehler:  # noqa: BLE001
            grund = f"codex: unerwarteter Fehler {type(fehler).__name__}: {fehler}"
            log.exception("Codex-Limits lesen: %s", grund)
        else:
            with self._sperre:
                self.messungen["codex"] = Messung(stand, stand.gemessen)
            log.info("Codex-Limits gelesen: Messzeit %s, 5h %s, Woche %s", stand.gemessen,
                     stand.fuenf and (stand.fuenf.prozent, stand.fuenf.abgeleitet),
                     stand.woche and (stand.woche.prozent, stand.woche.abgeleitet))
            self._melden()
            return self.messungen["codex"]
        log.warning("Codex-Limits nicht lesbar - %s", grund)
        with self._sperre:
            self.messungen["codex"] = replace(self.messungen["codex"], fehler=grund)
        self._melden()
        return self.messungen["codex"]

    def alle_lesen(self):
        """Claude (Datei) und Codex (Dateien): beides ohne Browser."""
        self.claude_lesen()
        self.codex_lesen()

    def werte(self, dienst):
        with self._sperre:
            return self.messungen[dienst]

    def fehlertext(self, jetzt=None):
        """Eine Zeile für die Statuszeile, leer wenn alles lesbar ist."""
        teile = []
        for dienst, m in list(self.messungen.items()):
            if dienst == "codex":
                continue  # Codex-Stand ändert sich nur bei Codex-Läufen; siehe codex_text
            if m.fehler:
                teile.append(f"Kontingent {m.fehler}")
        return "; ".join(teile)

    def codex_text(self, jetzt=None):
        """Statuszeile zu Codex: 'Codex wieder ab HH:MM' bei leerem Wochenlimit,
        sonst leer. Meldet nie 'nicht angemeldet'."""
        jetzt = jetzt or self._uhr()
        stand = self.werte("codex").werte
        if codex_limits.woche_leer(stand, jetzt):
            return f"Codex wieder ab {stand.woche.reset:%H:%M}"
        return ""

    def _melden(self):
        if self._bei_aenderung:
            try:
                self._bei_aenderung()
            except Exception:  # noqa: BLE001
                log.exception("Rückmeldung des Kontingent-Lesers gescheitert")

    def starten(self):
        """Startet den Takt (alle 15 Minuten) in einem eigenen Thread."""
        def schleife():
            while not self._ende.is_set():
                self.alle_lesen()
                self._lauf.wait(TAKT_SEKUNDEN)
                self._lauf.clear()
        threading.Thread(target=schleife, name="kontingent-leser", daemon=True).start()

    def jetzt_lesen(self):
        """Weckt den Takt sofort, etwa vor einer Umschaltung."""
        self._lauf.set()

    def stoppen(self):
        self._ende.set()
        self._lauf.set()


def lokal_heute(zeit):
    """Hilfe für Statuszeilen: 'HH:MM' einer aware- oder naiven Zeit."""
    return zeit.strftime("%H:%M") if zeit else ""


LESER = KontingentLeser()  # gemeinsam für Fenster und Einstellungen


if __name__ == "__main__":  # pragma: no cover
    sys.exit("Nur als Modul von CWB gedacht.")
