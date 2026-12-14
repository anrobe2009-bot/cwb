"""Codex-Limits aus den Sitzungsdateien von Codex lesen (ohne Browser).

Quelle: ~/.codex/sessions/JJJJ/MM/TT/rollout-*.jsonl, jüngste Zeile mit
"type":"token_count" und dem Objekt `rate_limits`. Gelesen werden nur die Felder
primary (window_minutes 300 = 5-Stunden-Limit) und secondary (10080 = Woche),
je used_percent und resets_at (Unix-Sekunden), dazu der Zeitstempel des Eintrags
(UTC) als Messzeit. Nichts anderes wird ausgewertet oder protokolliert;
auth.json und alles mit Schlüsseln wird nie geöffnet.
"""

import json
import logging
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

try:
    from .zeit import zeitzone_laden
except ImportError:  # Start ohne Paket
    from zeit import zeitzone_laden

log = logging.getLogger("cwb.codex_limits")

ZEITZONE = zeitzone_laden("Europe/Berlin")
SITZUNGEN = Path.home() / ".codex" / "sessions"
FENSTER_FUENF_STUNDEN = 300
FENSTER_WOCHE = 10080
WOCHE_LEER_AB = 95.0
FRISCH_BIS = timedelta(hours=6)
MAX_DATEIEN = 12  # so viele jüngste Dateien werden höchstens durchsucht


@dataclass(frozen=True)
class Fenster:
    """Ein Limitfenster. `prozent` ist der verbrauchte Anteil.

    abgeleitet=True: Rücksetzzeit liegt in der Vergangenheit, das Fenster ist
    zurückgesetzt, der Wert gilt als 0 Prozent (aus der Rücksetzzeit abgeleitet).
    abgeleitet=False: `prozent` ist nur ein Mindestwert (andere Stellen verbrauchen
    das Kontingent mit)."""
    prozent: float
    reset: datetime
    abgeleitet: bool

    def quelle(self):
        return "abgeleitet aus Rücksetzzeit" if self.abgeleitet else "gemessen (Mindestwert)"


@dataclass(frozen=True)
class CodexStand:
    gemessen: datetime
    fuenf: Fenster | None
    woche: Fenster | None

    def alt(self, jetzt):
        return jetzt - self.gemessen > FRISCH_BIS


class CodexFehler(Exception):
    """Keine auswertbare Messung; die Meldung nennt den Grund."""


def _fenster(roh, jetzt):
    """Wandelt primary/secondary um; None, wenn Felder fehlen oder unbrauchbar sind."""
    if not isinstance(roh, dict):
        return None
    try:
        prozent = float(roh["used_percent"])
        reset = datetime.fromtimestamp(float(roh["resets_at"]), ZEITZONE)
    except (KeyError, TypeError, ValueError, OverflowError, OSError):
        return None
    if not 0 <= prozent <= 100:
        return None
    if reset <= jetzt:
        return Fenster(0.0, reset, True)
    return Fenster(prozent, reset, False)


def zeile_auswerten(zeile, jetzt):
    """Eine Dateizeile -> CodexStand oder None (kein token_count, kaputt, ohne Limits)."""
    if "rate_limits" not in zeile:
        return None
    try:
        eintrag = json.loads(zeile)
        nutzlast = eintrag["payload"]
        if nutzlast.get("type") != "token_count":
            return None
        limits = nutzlast["rate_limits"]
        messzeit = datetime.fromisoformat(
            str(eintrag["timestamp"]).replace("Z", "+00:00"))
    except (ValueError, KeyError, TypeError, AttributeError):
        return None
    if not isinstance(limits, dict):
        return None
    if messzeit.tzinfo is None:
        messzeit = messzeit.replace(tzinfo=timezone.utc)
    fenster = {}
    for name in ("primary", "secondary"):
        roh = limits.get(name)
        minuten = roh.get("window_minutes") if isinstance(roh, dict) else None
        fenster[minuten] = _fenster(roh, jetzt)
    fuenf = fenster.get(FENSTER_FUENF_STUNDEN)
    woche = fenster.get(FENSTER_WOCHE)
    if fuenf is None and woche is None:
        return None
    return CodexStand(messzeit.astimezone(ZEITZONE), fuenf, woche)


def _dateien(ordner):
    try:
        return sorted(Path(ordner).glob("*/*/*/rollout-*.jsonl"), reverse=True)
    except OSError as fehler:
        log.warning("Codex-Sitzungsordner nicht lesbar: %s", fehler)
        return []


def lesen(ordner=None, jetzt=None):
    """Liest den jüngsten Limitstand; wirft CodexFehler mit Grund, rät nie."""
    jetzt = (jetzt or datetime.now(ZEITZONE)).astimezone(ZEITZONE)
    ordner = Path(ordner or SITZUNGEN)
    if not ordner.is_dir():
        raise CodexFehler("Keine Codex-Sitzungsdateien vorhanden")
    dateien = _dateien(ordner)[:MAX_DATEIEN]
    if not dateien:
        raise CodexFehler("Keine Codex-Sitzungsdateien vorhanden")
    for datei in dateien:
        try:
            with open(datei, encoding="utf-8", errors="replace") as quelle:
                zeilen = quelle.read().splitlines()
        except OSError as fehler:
            log.warning("Codex-Sitzungsdatei nicht lesbar (%s): %s", datei.name, fehler)
            continue
        for zeile in reversed(zeilen):
            stand = zeile_auswerten(zeile, jetzt)
            if stand is not None:
                return stand
    raise CodexFehler("In den Codex-Sitzungsdateien steht keine Limit-Messung")


def woche_leer(stand, jetzt=None):
    """True: Wochenlimit ab 95 Prozent und Rücksetzzeit in der Zukunft."""
    jetzt = (jetzt or datetime.now(ZEITZONE)).astimezone(ZEITZONE)
    woche = stand.woche if stand is not None else None
    return bool(woche is not None and not woche.abgeleitet
                and woche.prozent >= WOCHE_LEER_AB and woche.reset > jetzt)
