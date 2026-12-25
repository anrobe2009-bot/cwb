"""Statuszeile und Protokoll des Revolvers (reines Python, ohne Oberfläche).

`statuszeile()` baut eine einzige Zeile: welche Patrone arbeitet, welche
gestört oder leer ist und bis wann. Es ist reiner Text; Farbe trägt keine
Information, der Screenreader liest dieselbe Zeile. `RevolverProtokoll`
schreibt jede Patronenwahl und jeden Wechsel als Zeile in
`revolver_protokoll.csv` (Datenordner), ohne Auftragstexte und Schlüssel.
"""

import csv
import logging
import re
import threading
from datetime import datetime
from pathlib import Path

log = logging.getLogger("cwb.revolver_anzeige")

DATEINAME = "revolver_protokoll.csv"
KOPF = ["zeit", "auftrag", "patrone", "ereignis", "grund", "rueckkehr"]
MAX_ZEILEN = 5000
_GRUND_MAX = 60
_LANGES_GEHEIMNIS = re.compile(r"[A-Za-z0-9_\-]{24,}")


def zeit_text(bis, jetzt):
    """'15:10' am selben Tag, sonst '25.11. 10:00'."""
    if bis.date() == jetzt.date():
        return f"{bis:%H:%M}"
    return f"{bis:%d.%m. %H:%M}"


def patronen_zustaende(revolver, jetzt, codex_bis=None):
    """Liefert (name, art, bis) je eingeschalteter Patrone in Reihenfolge.
    art: 'leer' (gesperrt oder Codex-Woche leer), 'gestoert' oder 'frei'."""
    ergebnis = []
    for name in revolver.reihenfolge:
        if name in revolver.ausgeschaltet:
            continue
        sperre = revolver.sperre_ende(name)
        stoerung = revolver.stoerung_ende(name)
        if sperre is not None and sperre > jetzt:
            ergebnis.append((name, "leer", sperre))
        elif name == "Codex" and codex_bis is not None and codex_bis > jetzt:
            ergebnis.append((name, "leer", codex_bis))
        elif stoerung is not None and stoerung > jetzt:
            ergebnis.append((name, "gestoert", stoerung))
        else:
            ergebnis.append((name, "frei", None))
    return ergebnis


def statuszeile(revolver, jetzt, aktiv="", codex_bis=None):
    """Eine Zeile, z. B. 'Codex arbeitet. Claude wieder ab 15:10. Kimi gestört
    bis 16:28.' Ohne arbeitende Patrone und ohne freie: 'Keine Patrone frei.'"""
    zustaende = patronen_zustaende(revolver, jetzt, codex_bis)
    teile = []
    if aktiv:
        teile.append(f"{aktiv} arbeitet.")
    for name, art, bis in zustaende:
        if art == "leer":
            teile.append(f"{name} wieder ab {zeit_text(bis, jetzt)}.")
        elif art == "gestoert":
            teile.append(f"{name} gestört bis {zeit_text(bis, jetzt)}.")
    if not aktiv and zustaende and not any(art == "frei" for _n, art, _b in zustaende):
        teile.insert(0, "Keine Patrone frei.")
    return " ".join(teile)


def _grund_bereinigen(grund, max_laenge=_GRUND_MAX):
    """Kurz, einzeilig, ohne lange Zeichenketten, die wie Schlüssel aussehen."""
    text = " ".join(str(grund or "").split())
    text = _LANGES_GEHEIMNIS.sub("…", text)
    return text[:max_laenge]


class RevolverProtokoll:
    """Hängt Zeilen an die CSV-Datei an und begrenzt sie auf MAX_ZEILEN."""

    def __init__(self, ordner, max_zeilen=MAX_ZEILEN):
        self.datei = Path(ordner) / DATEINAME
        self.max_zeilen = max_zeilen
        self._sperre = threading.Lock()

    def schreiben(self, auftrag, patrone, ereignis, grund="", rueckkehr=None, jetzt=None):
        """Eine Zeile. Fehler werden nur protokolliert, nie ausgelöst."""
        try:
            jetzt = jetzt or datetime.now().astimezone()
            zeile = [
                jetzt.isoformat(timespec="seconds"),
                "" if auftrag is None else str(auftrag)[:20],
                str(patrone)[:20], str(ereignis)[:20],
                _grund_bereinigen(grund, 512 if ereignis in {"Werkzeuge", "Verstoß"} else _GRUND_MAX),
                rueckkehr.astimezone().isoformat(timespec="seconds")
                if rueckkehr is not None else "",
            ]
            with self._sperre:
                self.datei.parent.mkdir(parents=True, exist_ok=True)
                neu = not self.datei.exists() or self.datei.stat().st_size == 0
                with open(self.datei, "a", encoding="utf-8", newline="") as ziel:
                    schreiber = csv.writer(ziel)
                    if neu:
                        schreiber.writerow(KOPF)
                    schreiber.writerow(zeile)
                self._kuerzen()
        except Exception as fehler:  # noqa: BLE001
            log.exception("Revolver-Protokoll nicht geschrieben: %s", fehler)

    def _kuerzen(self):
        """Behält die jüngsten max_zeilen Datenzeilen, sobald es mehr werden."""
        with open(self.datei, "r", encoding="utf-8", newline="") as quelle:
            zeilen = list(csv.reader(quelle))
        if len(zeilen) - 1 <= self.max_zeilen:
            return
        behalten = [zeilen[0]] + zeilen[-self.max_zeilen:]
        temp = self.datei.with_suffix(".csv.tmp")
        with open(temp, "w", encoding="utf-8", newline="") as ziel:
            csv.writer(ziel).writerows(behalten)
        temp.replace(self.datei)
