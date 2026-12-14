"""Claude-Limits aus dem Ratenlimit-Ereignis des Claude-Programms (ohne Browser).

Das SDK meldet in seinem Ausgabestrom ein RateLimitEvent mit status
(allowed, allowed_warning, rejected), rate_limit_type (five_hour, seven_day, ...),
utilization (0.0 bis 1.0, oft nicht gesetzt) und resets_at (Unix-Sekunden).
Dieses Modul merkt nur diese Felder dauerhaft in `kontingent.json` (Abschnitt
"sdk" im Datenordner), entscheidet die harte Weiche (Pause bis resets_at) und
liefert den Wochenstand: gemessen, manuell oder als Schätzung nach der Uhr
(Wochenbeginn Donnerstag 10:00 Europe/Berlin). Keine Gesprächsinhalte, keine
Anmeldedaten, nie ein Netzzugriff. Fehler gehen nach `cwb_fehler.log`.
"""

import json
import logging
import os
import threading
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

try:
    from .zeit import zeitzone_laden
    from . import datenordner as _datenordner
except ImportError:  # Start ohne Paket
    from zeit import zeitzone_laden
    import datenordner as _datenordner

log = logging.getLogger("cwb.claude_limits")

ZEITZONE = zeitzone_laden("Europe/Berlin")
QUELLE = "sdk"
STATI = ("allowed", "allowed_warning", "rejected")
FUENF_STUNDEN = "five_hour"
WOCHE = "seven_day"
WOCHEN_TYPEN = ("seven_day", "seven_day_opus", "seven_day_sonnet")
# Schlüssel, die in kontingent.json stehen dürfen (nur Kontingentfelder). Steht
# etwas anderes darin, wird die Datei nicht angefasst.
ERLAUBTE_SCHLUESSEL = {
    "sdk", "codex", "quelle", "gemessen", "sitzung_prozent", "sitzung_reset",
    "woche_prozent", "woche_reset", "woche_quelle", "woche_gemessen"}
PAUSE_AB_AUSLASTUNG = 0.90
WOCHE_STUNDEN = 168.0
MANUELL_VERALTET_NACH = timedelta(hours=24)
SCHLUESSEL_MANUELL = "claude_woche_manuell"
SCHLUESSEL_MANUELL_ZEIT = "claude_woche_manuell_zeit"

_SPERRE = threading.Lock()


def datei():
    """Pfad der gemeinsamen kontingent.json im Datenordner."""
    return _datenordner.datenordner() / "kontingent.json"


def jetzt_berlin():
    return datetime.now(ZEITZONE)


def fenster_name(typ):
    """Abschnittsname: alle Wochen-Typen zählen als 'seven_day'."""
    if typ == FUENF_STUNDEN:
        return FUENF_STUNDEN
    if typ in WOCHEN_TYPEN:
        return WOCHE
    return None


# ---------------------------------------------------------------- Merken

def eintrag_bilden(roh, jetzt=None):
    """Macht aus dem Ereignis-dict (status, resets_at, rate_limit_type,
    utilization) den Eintrag für die Datei. None bei unbrauchbarer Zeile
    (kein bekannter Typ oder Status); kaputte Einzelfelder werden None."""
    jetzt = jetzt or jetzt_berlin()
    try:
        typ = roh.get("rate_limit_type")
        status = roh.get("status")
    except AttributeError:
        log.warning("Ratenlimit-Meldung ist kein dict: %r", type(roh).__name__)
        return None
    if fenster_name(typ) is None or status not in STATI:
        log.warning("Ratenlimit-Meldung nicht verwertbar: typ=%r status=%r", typ, status)
        return None
    auslastung = roh.get("utilization")
    try:
        auslastung = float(auslastung) if auslastung is not None else None
        if auslastung is not None and not 0.0 <= auslastung <= 1.0:
            auslastung = None
    except (TypeError, ValueError):
        auslastung = None
    reset = roh.get("resets_at")
    try:
        reset = (datetime.fromtimestamp(float(reset), ZEITZONE).isoformat(timespec="seconds")
                 if reset else None)
    except (TypeError, ValueError, OverflowError, OSError):
        reset = None
    return {"quelle": QUELLE, "typ": typ, "status": status, "utilization": auslastung,
            "resets_at": reset,
            "gemessen": jetzt.astimezone(ZEITZONE).isoformat(timespec="seconds")}


def _datei_lesen(pfad):
    """(Inhalt, Fehler): fehlt die Datei, ist der Inhalt {}; kaputt: (None, Grund)."""
    try:
        text = Path(pfad).read_text(encoding="utf-8")
    except FileNotFoundError:
        return {}, ""
    except OSError as fehler:
        return None, str(fehler)
    try:
        inhalt = json.loads(text) if text.strip() else {}
    except ValueError as fehler:
        return None, f"kein gültiges JSON: {fehler}"
    return (inhalt, "") if isinstance(inhalt, dict) else (None, "kein JSON-Objekt")


def festhalten(roh, jetzt=None, pfad=None):
    """Schreibt das Ereignis in den Abschnitt "sdk" von kontingent.json
    (übrige Schlüssel bleiben). True, wenn geschrieben. Ist die Datei kaputt,
    wird sie NICHT überschrieben."""
    eintrag = eintrag_bilden(roh, jetzt)
    if eintrag is None:
        return False
    pfad = Path(pfad or datei())
    with _SPERRE:
        inhalt, fehler = _datei_lesen(pfad)
        if inhalt is None:
            log.error("kontingent.json NICHT geschrieben, Datei %s: %s", pfad, fehler)
            return False
        fremd = sorted(set(inhalt) - ERLAUBTE_SCHLUESSEL)
        if fremd:
            log.error("kontingent.json NICHT geschrieben, enthält Fremdfelder: %s", fremd)
            return False
        abschnitt = inhalt.get(QUELLE)
        if not isinstance(abschnitt, dict):
            abschnitt = {}
        abschnitt["quelle"] = QUELLE
        abschnitt[fenster_name(eintrag["typ"])] = eintrag
        inhalt[QUELLE] = abschnitt
        temp = pfad.with_name(pfad.name + ".tmp")
        try:
            pfad.parent.mkdir(parents=True, exist_ok=True)
            temp.write_text(json.dumps(inhalt, ensure_ascii=False, indent=2),
                            encoding="utf-8")
            os.replace(temp, pfad)
        except OSError as fehler:
            log.error("kontingent.json nicht geschrieben: %s", fehler)
            return False
    return True


def laden(pfad=None):
    """{'five_hour': Eintrag, 'seven_day': Eintrag} aus der Datei; leer bei
    fehlender oder kaputter Datei (Grund im Protokoll)."""
    inhalt, fehler = _datei_lesen(pfad or datei())
    if inhalt is None:
        log.warning("kontingent.json nicht lesbar: %s", fehler)
        return {}
    abschnitt = inhalt.get(QUELLE)
    if not isinstance(abschnitt, dict):
        return {}
    return {name: abschnitt[name] for name in (FUENF_STUNDEN, WOCHE)
            if isinstance(abschnitt.get(name), dict)}


def _zeit(text):
    """ISO-Text -> aware-Zeit oder None."""
    try:
        zeit = datetime.fromisoformat(str(text))
    except (TypeError, ValueError):
        return None
    return zeit if zeit.tzinfo else zeit.replace(tzinfo=ZEITZONE)


def lokal_naiv(zeit):
    """Aware-Zeit als naive Ortszeit des Rechners, wie der Rest von CWB sie nutzt."""
    if zeit is None:
        return None
    return zeit.astimezone().replace(tzinfo=None) if zeit.tzinfo else zeit


# ---------------------------------------------------------------- Weiche

def weiche(eintrag, jetzt=None):
    """Harte Weiche für ein Fenster: (pause_bis, grund).

    Fünf-Stunden-Fenster: Pause bis resets_at bei status rejected oder
    allowed_warning und ab utilization 0.90. Wochenfenster: NUR status
    rejected sperrt; Warnung und Auslastung ab 0.90 sperren nicht (das SDK
    warnt schon bei etwa 76 bis 80 Prozent), siehe `woche_warnung`.
    pause_bis ist eine Berlin-Zeit (aware) oder None. Fehlt resets_at oder
    liegt es in der Vergangenheit, gibt es keine Pause (der Aufrufer nimmt
    bei rejected seine Ersatzzeit)."""
    jetzt = (jetzt or jetzt_berlin()).astimezone(ZEITZONE)
    if not isinstance(eintrag, dict):
        return None, ""
    status = eintrag.get("status")
    auslastung = eintrag.get("utilization")
    ist_woche = fenster_name(eintrag.get("typ")) == WOCHE
    hoch = isinstance(auslastung, (int, float)) and auslastung >= PAUSE_AB_AUSLASTUNG
    if ist_woche:
        if status != "rejected":
            return None, ""
    elif status not in ("rejected", "allowed_warning") and not hoch:
        return None, ""
    reset = _zeit(eintrag.get("resets_at"))
    if status == "rejected":
        grund = "Limit erreicht"
    elif status == "allowed_warning":
        grund = "Limit-Warnung"
    else:
        grund = f"Auslastung {auslastung:.0%}"
    name = "Woche" if ist_woche else "Sitzung"
    if reset is None or reset <= jetzt:
        return None, ""
    return reset, f"{name}: {grund}"


def woche_warnung(fenster, jetzt=None):
    """(warnt, prozent) für das Wochenfenster: True bei allowed_warning oder
    utilization ab 0.90, solange resets_at in der Zukunft liegt und nicht
    rejected (das sperrt ohnehin). Das ist nur eine Anzeige: sie sperrt
    nichts, nimmt aber den Puffer aus dem Plan. prozent ist None ohne
    utilization."""
    jetzt = (jetzt or jetzt_berlin()).astimezone(ZEITZONE)
    eintrag = (fenster or {}).get(WOCHE)
    if not isinstance(eintrag, dict) or eintrag.get("status") == "rejected":
        return False, None
    reset = _zeit(eintrag.get("resets_at"))
    if reset is None or reset <= jetzt:
        return False, None
    auslastung = eintrag.get("utilization")
    zahl = auslastung if isinstance(auslastung, (int, float)) else None
    if eintrag.get("status") == "allowed_warning" or (
            zahl is not None and zahl >= PAUSE_AB_AUSLASTUNG):
        return True, (zahl * 100 if zahl is not None else None)
    return False, None


def warnung_text(prozent):
    """Statuszeile 'Woche Warnung N %' (ohne Zahl, wenn keine gemeldet wurde)."""
    return "Woche Warnung" if prozent is None else f"Woche Warnung {prozent:.0f} %"


def tagesbudget(stand, jetzt, warnung=False):
    """Tagesbudget in Prozentpunkten: (100 - Woche) / Resttage + Puffer. Bei
    Wochenwarnung ohne Puffer (Soll, nichts darüber). Ohne Ist-Wert rechnet
    `stand` bereits mit dem Soll."""
    try:
        from . import revolver
    except ImportError:  # Start ohne Paket
        import revolver
    puffer = 0.0 if warnung else revolver.PUFFER_STANDARD
    reset = lokal_naiv(stand.reset or woche_ende(jetzt))
    return revolver.tagesbudget(stand.prozent, lokal_naiv(jetzt), reset, puffer)


def pause_aus_datei(jetzt=None, pfad=None, fenster=None):
    """Späteste Pause über beide Fenster: (bis als naive Ortszeit, Grund)
    oder (None, ""). `fenster` ersetzt das Laden (für Tests)."""
    fenster = fenster if fenster is not None else laden(pfad)
    beste, grund = None, ""
    for eintrag in fenster.values():
        bis, text = weiche(eintrag, jetzt)
        if bis is not None and (beste is None or bis > beste):
            beste, grund = bis, text
    return lokal_naiv(beste), grund


# ---------------------------------------------------------------- Woche

def wochenbeginn(jetzt):
    """Letzter Donnerstag 10:00 Europe/Berlin (aware) vor oder gleich jetzt."""
    jetzt = jetzt.astimezone(ZEITZONE)
    tag = jetzt.date() - timedelta(days=(jetzt.weekday() - 3) % 7)
    beginn = datetime(tag.year, tag.month, tag.day, 10, 0, tzinfo=ZEITZONE)
    return beginn if beginn <= jetzt else beginn - timedelta(days=7)


def woche_soll(jetzt):
    """Soll-Prozent nach Uhr: Stunden seit Wochenbeginn / 168 * 100 (UTC-genau,
    auch über Sommer-/Winterzeit-Wechsel)."""
    jetzt = jetzt.astimezone(ZEITZONE)
    stunden = (jetzt.astimezone(timezone.utc)
               - wochenbeginn(jetzt).astimezone(timezone.utc)).total_seconds() / 3600
    return max(0.0, min(100.0, stunden / WOCHE_STUNDEN * 100))


def woche_ende(jetzt):
    """Nächste Rücksetzung nach Uhr (Donnerstag 10:00 Berlin, aware)."""
    beginn = wochenbeginn(jetzt)
    tag = beginn.date() + timedelta(days=7)
    return datetime(tag.year, tag.month, tag.day, 10, 0, tzinfo=ZEITZONE)


@dataclass(frozen=True)
class WocheStand:
    prozent: float
    reset: datetime | None
    art: str             # 'gemessen', 'manuell', 'manuell_veraltet', 'geschaetzt'
    stand: datetime | None = None

    @property
    def gemessen(self):
        return self.art == "gemessen"


def _manuell(werte, jetzt):
    """(Prozent, Messzeit) des von Hand gesetzten Wochenwerts oder None."""
    try:
        prozent = float((werte or {}).get(SCHLUESSEL_MANUELL) or 0)
    except (TypeError, ValueError):
        return None
    if not 0 < prozent <= 100:
        return None
    return prozent, _zeit((werte or {}).get(SCHLUESSEL_MANUELL_ZEIT))


def woche_stand(fenster, werte, jetzt):
    """Wochenstand: Von-Hand-Wert (Vorrang, nach 24 Stunden 'veraltet'),
    sonst gemessener Wert aus dem Ereignis (nur mit utilization und
    resets_at in der Zukunft), sonst Soll nach Uhr, als Schätzung markiert.
    Ein veralteter Von-Hand-Wert weicht einer frischen Messung."""
    jetzt = jetzt.astimezone(ZEITZONE)
    eintrag = (fenster or {}).get(WOCHE) or {}
    reset = _zeit(eintrag.get("resets_at"))
    auslastung = eintrag.get("utilization")
    gemessen = None
    if isinstance(auslastung, (int, float)) and reset is not None and reset > jetzt:
        gemessen = WocheStand(auslastung * 100, reset, "gemessen", _zeit(eintrag.get("gemessen")))
    hand = _manuell(werte, jetzt)
    if hand is not None:
        prozent, zeit = hand
        veraltet = zeit is None or jetzt - zeit.astimezone(ZEITZONE) > MANUELL_VERALTET_NACH
        if not veraltet:
            return WocheStand(prozent, reset or woche_ende(jetzt), "manuell", zeit)
        if gemessen is None:
            return WocheStand(prozent, reset or woche_ende(jetzt), "manuell_veraltet", zeit)
    if gemessen is not None:
        return gemessen
    return WocheStand(woche_soll(jetzt), woche_ende(jetzt), "geschaetzt", None)


def sitzung_stand(fenster, jetzt):
    """(Prozent oder None, Rücksetzzeit oder None) des Fünf-Stunden-Fensters;
    Prozent nur mit utilization und resets_at in der Zukunft, nie geraten."""
    eintrag = (fenster or {}).get(FUENF_STUNDEN) or {}
    reset = _zeit(eintrag.get("resets_at"))
    if reset is None or reset <= jetzt.astimezone(ZEITZONE):
        return None, None
    auslastung = eintrag.get("utilization")
    prozent = auslastung * 100 if isinstance(auslastung, (int, float)) else None
    return prozent, reset


def stand_text(stand):
    """Statuszeile zur Woche; leer, wenn gemessen. (Die Wochenwarnung kommt
    getrennt über `warnung_text`.)"""
    if stand.art == "geschaetzt":
        return f"Woche geschätzt {stand.prozent:.0f} %"
    if stand.art == "manuell_veraltet":
        return f"Woche von Hand {stand.prozent:.0f} %, veraltet"
    return ""
