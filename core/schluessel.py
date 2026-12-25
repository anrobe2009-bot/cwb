"""
CWB - Code Workbench
OpenRouter-Schluessel selbst eintragen und pruefen.

Der Schluessel wird nie angezeigt, nie geloggt und nie in einen Bericht
geschrieben. Dieses Modul kennt nur Dateipfad, Dateigroesse und Rechte; den
Inhalt liest allein `speichern` (schreibt) und `testen` (haelt ihn nur kurz im
Speicher fuer den Abfragekopf). Reines Python ohne Oberflaeche.
"""

import logging
import os
import socket
import sys
import urllib.error
import urllib.request
from pathlib import Path

try:
    from .bauer_extern import SCHLUESSELDATEI, _schluessel_lesen
    from .pfade import einstellungen_lesen
except ImportError:
    from bauer_extern import SCHLUESSELDATEI, _schluessel_lesen
    from pfade import einstellungen_lesen

log = logging.getLogger("cwb.schluessel")

# Kostenlose Abfrage der Schluesseldaten bei OpenRouter: kein Modellaufruf,
# kein Token-Verbrauch. 401 = Schluessel abgelehnt.
PRUEF_URL = "https://openrouter.ai/api/v1/auth/key"
ZEITGRENZE_SEKUNDEN = 15

STATUS_GESPEICHERT = "Schlüssel gespeichert"
STATUS_FEHLT = "Schlüssel fehlt"


def _datei(datei) -> Path:
    if datei is not None:
        return Path(datei)
    wert = einstellungen_lesen().get("openrouter_schluesseldatei")
    return Path(wert).expanduser() if wert else SCHLUESSELDATEI


def status(datei=None) -> str:
    """'Schlüssel gespeichert' oder 'Schlüssel fehlt' - nur nach Vorhandensein
    und Groesse, die Datei wird nicht gelesen."""
    pfad = _datei(datei).expanduser()
    try:
        if pfad.is_file() and pfad.stat().st_size > 0:
            return STATUS_GESPEICHERT
    except OSError:
        log.warning("Schlüsseldatei nicht prüfbar.")
    return STATUS_FEHLT


def rechte_in_ordnung(datei=None) -> bool:
    """True, wenn die Datei nur dem Besitzer gehoert (keine Rechte fuer
    Gruppe/andere) bzw. nicht existiert."""
    pfad = _datei(datei).expanduser()
    try:
        return not pfad.exists() or (pfad.stat().st_mode & 0o077) == 0
    except OSError:
        return False


def speichern(text: str, datei=None) -> tuple[bool, str]:
    """Schreibt den Schluessel mit Rechten 600 in die Schluesseldatei
    (atomar ueber eine Nachbardatei). Rueckgabe: (ok, Meldung) - die Meldung
    enthaelt nie den Schluessel."""
    schluessel = (text or "").strip()
    if not schluessel:
        return False, "Das Feld ist leer. Nichts gespeichert."
    if any(zeichen.isspace() for zeichen in schluessel):
        return False, "Der Schlüssel darf keine Leerzeichen oder Zeilenumbrüche enthalten."
    pfad = _datei(datei).expanduser()
    zwischen = pfad.with_name(pfad.name + ".neu")
    try:
        pfad.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        try:
            zwischen.unlink()
        except FileNotFoundError:
            pass
        beschreiber = os.open(zwischen, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(beschreiber, "w", encoding="utf-8") as ziel:
            ziel.write(schluessel + "\n")
            ziel.flush()
            os.fsync(ziel.fileno())
        if sys.platform != "win32":
            os.chmod(zwischen, 0o600)
        os.replace(zwischen, pfad)
    except OSError as fehler:
        log.error("Schlüsseldatei nicht geschrieben: %s", type(fehler).__name__)
        try:
            zwischen.unlink()
        except OSError:
            pass
        return False, "Der Schlüssel konnte nicht gespeichert werden."
    log.info("Schlüsseldatei geschrieben (%d Byte, %s)", len(schluessel) + 1,
             "Windows-Ordnerrechte" if sys.platform == "win32" else "Rechte 600")
    return True, STATUS_GESPEICHERT


def testen(datei=None, oeffnen=None) -> str:
    """Fragt bei OpenRouter die Schluesseldaten ab (kostenlos, kein Token).
    Rueckgabe genau eine von: 'ok', 'abgelehnt', 'kein Netz', 'Schlüssel fehlt',
    'unklar'. `oeffnen` ist fuer Tests tauschbar (Anfrage, Zeitgrenze) -> Antwort."""
    # Zweites Positionsargument von urlopen waere `data`, nicht die Zeitgrenze
    # (fuehrte zu TypeError und 'unklar'): Zeitgrenze deshalb benannt uebergeben.
    oeffnen = oeffnen or (lambda anfrage, zeit: urllib.request.urlopen(anfrage, timeout=zeit))
    try:
        schluessel = _schluessel_lesen(_datei(datei).expanduser())
    except ValueError:
        return "Schlüssel fehlt"
    anfrage = urllib.request.Request(
        PRUEF_URL, headers={"Authorization": f"Bearer {schluessel}"}, method="GET")
    try:
        with oeffnen(anfrage, ZEITGRENZE_SEKUNDEN) as antwort:
            code = getattr(antwort, "status", 200)
    except urllib.error.HTTPError as fehler:
        code = fehler.code
    except (urllib.error.URLError, socket.timeout, TimeoutError, OSError):
        log.info("Schlüsseltest: kein Netz")
        return "kein Netz"
    finally:
        del schluessel
    if code == 200:
        ergebnis = "ok"
    elif code in (401, 403):
        ergebnis = "abgelehnt"
    else:
        ergebnis = "unklar"
    log.info("Schlüsseltest: %s (HTTP %s)", ergebnis, code)
    return ergebnis
