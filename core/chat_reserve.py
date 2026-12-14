"""Chat-Reserve aus Messung: wie viele Wochenprozent der Chat am Tag verbraucht.

Chat-Verbrauch ist der Anstieg des Claude-Wochenprozents zwischen zwei Messungen,
zwischen denen kein CWB-Lauf mit Claude aktiv war. Reserve pro Tag = Median der
Chat-Tagesanstiege der letzten fünf abgeschlossenen Tage, aufgerundet, mindestens
5 Punkte; unter zwei Tagen Daten gilt der Startwert 5. Ein von Hand gesetzter
Wert (F12) hat Vorrang. Die Messwerte stehen in einer kleinen CSV-Datei.
"""

import csv
import logging
import math
import statistics
import threading
from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import Path

try:
    from .zeit import zeitzone_laden
except ImportError:  # Start ohne Paket
    from zeit import zeitzone_laden

log = logging.getLogger("cwb.chat_reserve")

ZEITZONE = zeitzone_laden("Europe/Berlin")
STARTWERT = 5
MINIMUM = 5
TAGE = 5
MIN_TAGE = 2
KOPF = ["zeit", "quelle", "wert"]
QUELLE_CHAT = "chat"
QUELLE_LAUF = "uebersprungen_cwb_lauf"
QUELLE_WECHSEL = "wochenwechsel"
SCHLUESSEL = "chat_reserve_punkte_pro_tag"


class ChatMesser:
    """Misst den Chat-Anstieg und schreibt jeden Wert ins CSV-Protokoll."""

    def __init__(self, datei):
        self.datei = Path(datei)
        self._sperre = threading.Lock()
        self._letzte = None          # (zeit, wochenprozent)
        self._lauf_dazwischen = False

    def claude_lauf_markieren(self):
        """Ein CWB-Lauf mit Claude war seit der letzten Messung aktiv."""
        self._lauf_dazwischen = True

    def messen(self, zeit, woche_prozent):
        """Neue Messung; liefert den gezählten Chat-Anstieg oder None."""
        with self._sperre:
            alt, lauf = self._letzte, self._lauf_dazwischen
            self._letzte, self._lauf_dazwischen = (zeit, woche_prozent), False
        if alt is None:
            return None
        delta = woche_prozent - alt[1]
        if lauf:
            self._schreiben(zeit, QUELLE_LAUF, max(delta, 0))
            return None
        if delta < 0:
            self._schreiben(zeit, QUELLE_WECHSEL, delta)
            return None
        self._schreiben(zeit, QUELLE_CHAT, delta)
        return delta

    def _schreiben(self, zeit, quelle, wert):
        try:
            neu = not self.datei.exists()
            self.datei.parent.mkdir(parents=True, exist_ok=True)
            with self.datei.open("a", newline="", encoding="utf-8") as f:
                w = csv.writer(f)
                if neu:
                    w.writerow(KOPF)
                w.writerow([zeit.isoformat(timespec="seconds"), quelle, f"{wert:g}"])
        except OSError as fehler:
            log.error("Chat-Messprotokoll nicht geschrieben: %s", fehler)

    def tageswerte(self):
        """{Datum: Summe der Chat-Anstiege} aus dem Protokoll."""
        summen = defaultdict(float)
        try:
            with self.datei.open(newline="", encoding="utf-8") as f:
                for zeile in csv.DictReader(f):
                    if zeile.get("quelle") != QUELLE_CHAT:
                        continue
                    try:
                        tag = datetime.fromisoformat(zeile["zeit"]).astimezone(ZEITZONE).date()
                        summen[tag] += float(zeile["wert"])
                    except (KeyError, TypeError, ValueError):
                        log.warning("Messzeile unlesbar: %s", zeile)
        except FileNotFoundError:
            pass
        except OSError as fehler:
            log.error("Chat-Messprotokoll nicht lesbar: %s", fehler)
        return dict(summen)

    def gemessene_reserve(self, jetzt):
        """Gemessene Reserve oder None bei weniger als zwei abgeschlossenen Tagen."""
        return reserve_aus_tageswerten(self.tageswerte(), jetzt)


def reserve_aus_tageswerten(tageswerte, jetzt):
    heute = jetzt.astimezone(ZEITZONE).date()
    ab = heute - timedelta(days=TAGE)
    werte = [w for tag, w in tageswerte.items() if ab <= tag < heute]
    if len(werte) < MIN_TAGE:
        return None
    return max(MINIMUM, math.ceil(statistics.median(werte)))


def reserve_info(einstellungen, messer, jetzt):
    """(Punkte, Art) mit Art 'fest', 'gemessen' oder 'Startwert'. Von Hand
    gesetzter Wert (> 0) hat Vorrang."""
    try:
        fest = float((einstellungen or {}).get(SCHLUESSEL) or 0)
    except (TypeError, ValueError):
        fest = 0
    if fest > 0:
        return fest, "fest"
    gemessen = messer.gemessene_reserve(jetzt) if messer is not None else None
    if gemessen is not None:
        return float(gemessen), "gemessen"
    return float(STARTWERT), "Startwert"


def reserve_text(punkte, art):
    """Statuszeile, z. B. 'Chat-Reserve 6 Punkte, gemessen'."""
    return f"Chat-Reserve {punkte:g} Punkte, {'fest' if art == 'fest' else art}"
