"""
CWB - Code Workbench
Baustein 3: Hauptfenster (Werkbank) und Programmstart.

Die ständig gebrauchten Befehle liegen als flache Kachelreihe unter dem
Fortschrittsbalken (core/tastenleiste.py), alles Übrige über Tastenkürzel;
F1 liest sie vor. Ruht der Mauszeiger kurz auf einem Bedienelement oder
einem Anzeigefeld, wird dessen Inhalt angesagt - im ganzen Fenster und auf
der Einstellungsseite (core/zeigeransage.py).

Grundregel: gesprochen wird nur, was du wissen musst - fertig, Fehler,
Rückfrage, Abbruch. Alles andere nur auf Tastendruck oder Klick.

Was nicht zum Hauptfenster gehört, liegt daneben: der Arbeitsfaden in
core/faden.py, die Projektwahl in core/projektwahl.py, die Kopfzeile des
Ausgabefelds in core/kopfzeile.py, Pfade und Einstellungen in
core/grundlagen.py.

Aussehen kommt vollständig aus stil.qss. Im Python steht keine Gestaltung.
"""

import atexit
import ctypes
import faulthandler
import functools
import html
import json
import logging
import os
import re
import shutil
import struct
import subprocess
import sys
import threading
import time
import weakref
import zipfile
from collections import deque
from contextlib import contextmanager
from concurrent.futures import ThreadPoolExecutor
from typing import NamedTuple
from datetime import datetime, timedelta, timezone
from pathlib import Path

def _importfehler_anzeigen(typ, wert, spur):
    """Vor main() stehen weder der normale Logger noch zwingend Qt bereit."""
    import traceback

    try:
        if __package__:
            from .datenordner import datenordner
        else:
            from datenordner import datenordner
        pfad = datenordner() / "cwb_fehler.log"
        pfad.parent.mkdir(parents=True, exist_ok=True)
        with pfad.open("a", encoding="utf-8") as datei:
            traceback.print_exception(typ, wert, spur, file=datei)
        info = f"Fehlerprotokoll: {pfad}"
    except Exception:
        info = "Das Fehlerprotokoll konnte nicht geschrieben werden."
    titel = "CWB konnte nicht starten"
    text = f"Eine Programmkomponente konnte nicht geladen werden. {wert}\n{info}"
    if sys.platform == "win32":
        ctypes.windll.user32.MessageBoxW(None, text, titel, 0x10)
    else:
        try:
            from PySide6.QtWidgets import QApplication, QMessageBox
            app = QApplication.instance() or QApplication(sys.argv)
            QMessageBox.critical(None, titel, text)
        except ImportError:
            print(titel, text, file=sys.stderr)
            if shutil.which("zenity"):
                subprocess.run(["zenity", "--error", "--title", titel, "--text", text],
                               check=False)


if __name__ == "__main__":
    sys.excepthook = _importfehler_anzeigen


from PySide6.QtCore import (
    QObject,
    QEasingCurve,
    QEvent,
    QLockFile,
    QPoint,
    QRect,
    QSize,
    QPropertyAnimation,
    Qt,
    QThread,
    QTimer,
    QUrl,
    Signal,
    qInstallMessageHandler,
)
from PySide6.QtGui import (
    QDesktopServices,
    QFont,
    QGuiApplication,
    QIcon,
    QKeySequence,
    QPainter,
    QPixmap,
    QShortcut,
    QTextCursor,
)
from shiboken6 import isValid
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QInputDialog,
    QMainWindow,
    QMenu,
    QPlainTextEdit,
    QPushButton,
    QSizePolicy,
    QStyle,
    QStyleOptionButton,
    QStylePainter,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

try:
    from . import einzelstart
    from . import eingabetaste
    from .taskleiste import Taskleiste, holen
    from .ablagewaechter import Zwischenablagewaechter
    from .android_screenshot import ZEITLIMIT_S as BILD_ZEITLIMIT_S, screenshot_ablegen
    from .bloecke import aufwand_modell, block_erkennen, block_zaehler_aktualisieren, kopf_metadaten_entfernen, \
        naechste_block_nummer
    from .bruecke import QUELLE_BRUECKE, ZAEHL_ABSTAND_SEKUNDEN, BerichtFaden, \
        BrueckenFaden, BrueckenWarnung, NachtberichtFaden, WarteZaehler, ZaehlFaden
    from .datenordner import datenordner_anlegen, erstuebernahme
    from .eingangsordner import AuftragSpaeter, Eingangswaechter, EingangsFehler, QUELLE_LOKAL, ablegen, \
        abschliessen, auftrag_lesen, naechste_fremde_projekt_datei, projekt_gleichwertig, \
        verwerfen, wartende_dateien, wieder_aufnehmen, unbekannte_beiseitelegen
    from . import hilfe
    from .dialog import RollDialog, StandarddialogFilter, rollbereich_fuer
    from .einstellungen import EinstellungenFenster
    from .faden import SitzungsFaden
    from .hintergrund import ABSTAND_MS as HINTERGRUND_ABSTAND_MS
    from .hintergrund import (
        REGISTER, Anzeigestand, Hintergrund, auftrag_aufteilen, auftragsmarkierung,
    )
    from . import leitstand
    from . import modellwechsel
    from .grundlagen import (
        CWB_WURZEL,
        OFFENE_FENSTER,
        auftrags_kennung,
        einstellungen_lesen,
        einstellungen_schreiben,
        farbe_fuer_ausfuehrer,
        fenster_geometrie_merken,
        kontingent_entscheidung,
        slot_geschuetzt,
        stil_erneuern,
        stil_laden,
        stil_verzoegert,
        stil_wird_angewandt,
        systemfaktor,
        such_effizienz_details,
        such_effizienz_prozent,
        tagesverbrauch_erhoehen,
        tagesverbrauch_heute,
        qt_meldung_behandeln,
        unbehandelte_ausnahme,
        unbehandelte_ausnahme_im_faden,
        verlauf_stil_lesen,
    )
    from .kopfzeile import (
        Ausgabekopf,
        ZUGRIFF_NUR_LESEN,
        ZUGRIFF_SCHREIBEN,
        ZUSTAND_TAETIGKEIT,
        zahl_lang,
    )
    from .modelle import (
        MODELLE_RUECKFALL,
        VOREINSTELLUNG as MODELL_VOREINSTELLUNG,
        anzeige_name,
        eintrag_suchen,
        modellname_aufloesen,
    )
    from .pausetaste import PausenTaste
    from .barrierefrei import (ansage_senden, nach_vorn, beschreibung_setzen, tab_reihenfolge_setzen,
        bereich_wechseln, erstes_fokussieren)
    from .pfade import LAUFZEITORDNER, ABSTURZ_DATEI, LOG_DATEI, EINSTELLUNGEN_DATEI, STATUS_DATEI, VERSION, \
        ausfallwechsel_lesen, bruecke_aktiv_lesen, freigaben_lesen
    from .projektwahl import Start, programmstart
    from .revolver import (NEUVERSUCH_SEKUNDEN, START_AUSFALL_SEKUNDEN, Revolver, bauer_aus_grund,
                           geeignetheit_grund, oberflaechen_arbeit, qualitaet_gesperrt,
                           rueckkehrzeit, startphase_ausfall)
    from .revolver_anzeige import RevolverProtokoll, patronen_zustaende, statuszeile as revolver_statuszeile
    from . import claude_zugang, claude_limits, claude_openrouter
    from .kontingent_leser import LESER, jetzt_berlin, lokal_naiv
    from .sicherheit import GitNetz, Projekt, Stufe, Wache, projekte_finden, schutzwert
    from . import auftragswerkzeuge as aw, bauer_extern, rollen, stammwissen, werkzeugbruecke as wb
    from . import fremdbauer_anzeige, meldungsklassen, fehlerbilanz
    from .suchstatus import suchstatus
    from .sprache import Sprecher
    from .tastenleiste import KACHELN_SCHALTBAR, KACHELN_VOREINSTELLUNG, Kachelreihe
    from .terminal import ADMIN_WORKER, TerminalFaden, admin_worker_schleife
    from .zeigeransage import zeigeransage_einrichten
    from . import zielfenster
    from .zuordnung import (
        auftrag_vormerken,
        fremdes_projekt_erkennen,
        genanntes_projekt,
        hinweis_auf_projekt,
        vormerkung_abholen,
        vormerkung_einloesen,
        vormerkung_offen,
        vormerkung_verwerfen,
    )
except ImportError:
    import einzelstart
    from taskleiste import Taskleiste, holen
    from ablagewaechter import Zwischenablagewaechter
    from android_screenshot import ZEITLIMIT_S as BILD_ZEITLIMIT_S, screenshot_ablegen
    from bloecke import aufwand_modell, block_erkennen, block_zaehler_aktualisieren, kopf_metadaten_entfernen, \
        naechste_block_nummer
    from bruecke import QUELLE_BRUECKE, ZAEHL_ABSTAND_SEKUNDEN, BerichtFaden, \
        BrueckenFaden, BrueckenWarnung, NachtberichtFaden, WarteZaehler, ZaehlFaden
    from datenordner import datenordner_anlegen, erstuebernahme
    from eingangsordner import AuftragSpaeter, Eingangswaechter, EingangsFehler, QUELLE_LOKAL, ablegen, \
        abschliessen, auftrag_lesen, naechste_fremde_projekt_datei, projekt_gleichwertig, \
        verwerfen, wartende_dateien, wieder_aufnehmen, unbekannte_beiseitelegen
    import hilfe
    from dialog import RollDialog, StandarddialogFilter, rollbereich_fuer
    from einstellungen import EinstellungenFenster
    from faden import SitzungsFaden
    from hintergrund import ABSTAND_MS as HINTERGRUND_ABSTAND_MS
    from hintergrund import (
        REGISTER, Anzeigestand, Hintergrund, auftrag_aufteilen, auftragsmarkierung,
    )
    import leitstand
    import modellwechsel
    from grundlagen import (
        CWB_WURZEL,
        OFFENE_FENSTER,
        auftrags_kennung,
        einstellungen_lesen,
        einstellungen_schreiben,
        farbe_fuer_ausfuehrer,
        fenster_geometrie_merken,
        kontingent_entscheidung,
        slot_geschuetzt,
        stil_erneuern,
        stil_laden,
        stil_verzoegert,
        stil_wird_angewandt,
        systemfaktor,
        such_effizienz_details,
        such_effizienz_prozent,
        tagesverbrauch_erhoehen,
        tagesverbrauch_heute,
        qt_meldung_behandeln,
        unbehandelte_ausnahme,
        unbehandelte_ausnahme_im_faden,
        verlauf_stil_lesen,
    )
    from kopfzeile import (
        Ausgabekopf,
        ZUGRIFF_NUR_LESEN,
        ZUGRIFF_SCHREIBEN,
        ZUSTAND_TAETIGKEIT,
        zahl_lang,
    )
    from modelle import (
        MODELLE_RUECKFALL,
        VOREINSTELLUNG as MODELL_VOREINSTELLUNG,
        anzeige_name,
        eintrag_suchen,
        modellname_aufloesen,
    )
    from pausetaste import PausenTaste
    from barrierefrei import (ansage_senden, nach_vorn, beschreibung_setzen, tab_reihenfolge_setzen,
        bereich_wechseln, erstes_fokussieren)
    from pfade import LAUFZEITORDNER, ABSTURZ_DATEI, LOG_DATEI, EINSTELLUNGEN_DATEI, STATUS_DATEI, VERSION, \
        ausfallwechsel_lesen, bruecke_aktiv_lesen, freigaben_lesen
    from projektwahl import Start, programmstart
    from revolver import (NEUVERSUCH_SEKUNDEN, START_AUSFALL_SEKUNDEN, Revolver, bauer_aus_grund,
                           geeignetheit_grund, oberflaechen_arbeit, qualitaet_gesperrt,
                           rueckkehrzeit, startphase_ausfall)
    from revolver_anzeige import RevolverProtokoll, patronen_zustaende, statuszeile as revolver_statuszeile
    import claude_zugang
    import claude_limits
    import claude_openrouter
    from kontingent_leser import LESER, jetzt_berlin, lokal_naiv
    from sicherheit import GitNetz, Projekt, Stufe, Wache, projekte_finden, schutzwert
    import auftragswerkzeuge as aw
    import rollen
    import bauer_extern
    import stammwissen
    import werkzeugbruecke as wb
    import fremdbauer_anzeige
    import meldungsklassen
    import fehlerbilanz
    from suchstatus import suchstatus
    from sprache import Sprecher
    from tastenleiste import KACHELN_SCHALTBAR, KACHELN_VOREINSTELLUNG, Kachelreihe
    from terminal import ADMIN_WORKER, TerminalFaden, admin_worker_schleife
    from zeigeransage import zeigeransage_einrichten
    import zielfenster
    from zuordnung import (
        auftrag_vormerken,
        fremdes_projekt_erkennen,
        genanntes_projekt,
        hinweis_auf_projekt,
        vormerkung_abholen,
        vormerkung_einloesen,
        vormerkung_offen,
        vormerkung_verwerfen,
    )

log = logging.getLogger("cwb.fenster")

BILD_ENDUNGEN = (".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp")

# Die Kachel fuer das Schreibrecht nennt immer den geltenden Zustand, nie
# eine Aufforderung: "Lesen und Schreiben" oder "Nur lesen". Die Aufschrift
# beim Aufbau dient zugleich als Kennung, um die Kachel spaeter
# wiederzufinden - sie bleibt gleich, auch wenn die Aufschrift wechselt.
ZUGRIFF_KENNUNG = ZUGRIFF_SCHREIBEN

# Symbol und Farbe je Zustand. Die Farben selbst stehen in stil.qss.
ZUGRIFF_SYMBOL_SCHREIBEN = "✎"
ZUGRIFF_SYMBOL_NUR_LESEN = "⊘"
ZUGRIFF_FARBE_SCHREIBEN = "4"
ZUGRIFF_FARBE_NUR_LESEN = "nurlesen"

# Was beim Umschalten gesprochen wird: nur der neue Zustand.
ZUGRIFF_SATZ_NUR_LESEN = "Nur lesen."
ZUGRIFF_SATZ_SCHREIBEN = "Lesen und Schreiben erlaubt."

# Die Kachel hinter der Projektwarnung. Sie steht nur da, solange ein Auftrag
# vorgemerkt ist, und fuehrt ihn im geoeffneten Projekt aus. Die Aufschrift
# beim Aufbau dient zugleich als Kennung zum Wiederfinden.
TROTZDEM_KENNUNG = "Trotzdem hier ausführen"
TROTZDEM_SYMBOL = "⤓"
TROTZDEM_FARBE = "1"

# Kontingent-Pause (Max-Abo): bricht ein Auftrag mit einer RateLimitEvent-
# Meldung status="rejected" ab (core/sitzung.py, auftrag()), haelt CWB die
# Warteschlange an statt den Auftrag als gescheitert zu werten. Die
# Zeitentscheidung (Wochenlimit oder Fuenf-Stunden-Fenster, wann der naechste
# Versuch startet) liegt reiner Logik wegen in core/grundlagen.py,
# kontingent_entscheidung() - hier nur der Vorspann fuer den
# Fortsetzungsversuch.
KONTINGENT_VORSPANN = aw.KONTINGENT_VORSPANN

# Ordner fuer die Berichtdateien, relativ zum Projekt. Der Bericht liegt schon
# in der Zwischenablage; fuer den Fall, dass daraus beim Einfuegen im Chat nur
# eine leere Anlage wird, gibt es ihn zusaetzlich als Datei zum Hochladen.
# Die Datei ist ein ZIP mit der Textdatei darin: einzeln hochgeladene
# Textdateien kamen im Chat regelmaessig leer an, verpackt kommen sie durch.
# Eine lose Textdatei daneben braucht niemand - vorgelesen wird aus dem
# Speicher (_letzter_bericht), nicht von der Platte.
BERICHT_UNTERORDNER = Path(".cwb") / "bericht"
# So viele Berichtdateien bleiben liegen, aeltere werden beim naechsten
# Speichern entfernt - sonst sammeln sich dort Hunderte an.
BERICHTE_BEHALTEN = 30

# Markierungen am Anfang des Eingabefelds. Steht eine davon in der ersten
# Zeile, gilt alles darunter als Auftrag; die Markierungszeile selbst wird
# nicht mit uebergeben. Gross- und Kleinschreibung ist egal.
#
# #CODE# geht wie ein gewoehnlicher Auftrag an Claude Code.
# #RUN# und #ADMIN# laufen dagegen nie ueber Claude Code, sondern direkt als
# PowerShell-Befehl im Projektordner - ohne Modellaufruf, ohne
# Tokenverbrauch. #ADMIN# fragt dafuer immer erst mit dem vollen Befehl
# zurueck und laeuft danach mit erhoehten Rechten (siehe core/terminal.py).
# #BILD# braucht keinen Befehlstext dahinter: die Markierung allein holt
# einen Screenshot vom verbundenen Android-Geraet (core/android_screenshot.py,
# BildFaden unten) und legt einen Dateiverweis in die Zwischenablage - ohne
# Claude Code, ohne Terminal, ohne jede Text-Rueckspielung ins Zielfenster.
MARKIERUNG_CODE = "#CODE#"
MARKIERUNG_RUN = "#RUN#"
MARKIERUNG_ADMIN = "#ADMIN#"
MARKIERUNG_BILD = "#BILD#"

# #RUN#-Befehle, die ihr Ergebnis selbst als Bild in die Zwischenablage legen
# (core/android_screenshot.py, auch ueber das Startskript in
# .cwb-werkzeuge). Fuer sie darf die Text-Rueckspielung unten in
# _terminal_fertig() das Bild nicht mit der gedruckten Meldung ueberschreiben.
# Bleibt fuer den alten #RUN#-Aufrufweg bestehen - #BILD# unten braucht diese
# Ausnahme nicht mehr, weil es nie ueber das Terminal laeuft.
BEFEHLE_OHNE_TEXT_RUECKSPIELUNG = ("android_screenshot.py",)

_MARKIERUNGEN = {
    MARKIERUNG_CODE: "code",
    MARKIERUNG_RUN: "run",
    MARKIERUNG_ADMIN: "admin",
    MARKIERUNG_BILD: "bild",
}

# Leerraum, der vor der Markierung stehen darf. Neben den ueblichen
# Leerzeichen und Zeilenumbruechen auch die unsichtbaren Zeichen, die beim
# Kopieren aus Browser oder Editor mitkommen (Byte-Markierung, Nullbreite).
RANDZEICHEN = " \t\r\n\v\f\u00a0\u200b\u200e\u200f\ufeff"


def markierung_erkennen(text: str) -> tuple[str, str]:
    """Zerlegt eine Eingabe in Markierung und Inhalt.

    Rueckgabe: ("code" | "run" | "admin" | "bild" | "", Inhalt ohne
    Markierungszeile). Leerraum und Leerzeilen vor der Markierung werden
    uebergangen. Ohne Markierung bleibt der Text unveraendert und die Art ist
    leer - er gilt dann als gewoehnlicher Auftrag und wird nie verworfen. Bei
    "bild" ist ein leerer Inhalt der Normalfall: die Markierung allein loest
    schon aus, es gehoert kein Befehlstext dahinter."""
    ohne_rand = text.lstrip(RANDZEICHEN)
    kopf, _, rest = ohne_rand.partition("\n")
    art = _MARKIERUNGEN.get(kopf.strip(RANDZEICHEN).upper())
    if art:
        return art, rest.strip(RANDZEICHEN)
    return "", text.strip(RANDZEICHEN)


# Block 649: "#MODELL# name" als optionale zweite Zeile direkt nach einer
# Markierung (#CODE#/#RUN#/#ADMIN#/#BILD#) - markierung_erkennen() oben hat
# die erste Zeile da schon entfernt, diese Zeile ist jetzt die erste von
# `inhalt`. Steht sie nicht an dieser Stelle, bleibt sie unangetastet und
# gilt als gewoehnlicher Auftragstext.
_MODELL_ZEILE_MUSTER = re.compile(r"^#MODELL#\s*(.+?)\s*$", re.IGNORECASE)


def modell_zeile_erkennen(inhalt: str) -> tuple[str, str | None]:
    """Zerlegt den Auftragsinhalt in (Inhalt ohne '#MODELL#'-Zeile, roher
    Modellname oder None). Die Zeile muss die allererste von `inhalt` sein -
    steht sie weiter unten, wird sie nicht erkannt und bleibt als normaler
    Text stehen, statt irgendwo im Auftrag herausgegriffen zu werden."""
    kopf, trenner, rest = inhalt.partition("\n")
    treffer = _MODELL_ZEILE_MUSTER.match(kopf.strip(RANDZEICHEN))
    if not treffer:
        return inhalt, None
    if not trenner:
        return "", treffer.group(1).strip()
    return rest.strip(RANDZEICHEN), treffer.group(1).strip()


AUSFUEHRER_MUSTER = re.compile(
    r"^[ \t]*#?[ \t]*Ausf(?:ü|ue)hrer[ \t]*:[ \t]*([^\s#]+)[ \t]*$", re.IGNORECASE | re.MULTILINE)
BAUER_NAMEN = bauer_extern.BAUER_NAMEN


_revolver = Revolver()
_leser = LESER
_leser.werte_quelle = einstellungen_lesen  # Von-Hand-Wochenwert aus F12
_revolver_protokoll = aw.PROTOKOLL
_ALLE_ANBIETER_LEER = "Alle Anbieter leer, Auftrag nicht ausgeführt"
_KONTINGENT_ENTSPERRKNOPF = "Kontingent-Sperre aufheben"
_KONTINGENT_ENTSPERRHINWEIS = f" Es gibt den Knopf „{_KONTINGENT_ENTSPERRKNOPF}“."


def _claude_gemerkt_leer(bilder) -> bool:
    """True, wenn Claude noch als leer gemerkt ist und ein Auftrag ohne
    Bilder gleich auf die naechste Patrone gehen kann."""
    try:
        if bilder:
            return False
        werte = einstellungen_lesen()
        if not werte.get("kontingent_ausweichen_extern", True):
            return False
        _revolver.konfigurieren(werte)
        jetzt = datetime.now()
        pause = claude_limits.sdk_ablehnung(jetzt)
        _revolver.claude_dateisperre_abgleichen(pause, jetzt)
        return _revolver.ist_gesperrt("Claude", jetzt)
    except Exception as fehler:  # noqa: BLE001
        log.exception("Claude-Leerstand nicht geprueft: %s", fehler)
        return False


def ausfuehrer_erkennen(text: str, *, auch_unbekannt=False) -> str | None:
    """Liefere die feste Wahl, "auto" oder None für den normalen Claude-Weg."""
    treffer = AUSFUEHRER_MUSTER.search(text or "")
    for zeile in (text or "").split("\n")[:bauer_extern.KOPF_ZEILEN_MAX]:
        kombiniert = bauer_extern.AUSFUEHRER_KOPF_MUSTER.match(zeile)
        if kombiniert:
            treffer = kombiniert
            break
    if not treffer:
        return None
    name = treffer.group(1).lower()
    return name if auch_unbekannt or name in BAUER_NAMEN or name in ("claude", "auto", claude_openrouter.WAHL) else None


def _auto_bericht(name: str, wechsel: list[str], inhalt: str, *, auto: bool,
                  hinweise=()) -> str:
    zusatz = " (Auto)" if auto and name else ""
    zeilen = [f"Ausführer: {name or 'Auto'}{zusatz}", *wechsel, *hinweise]
    if name == "OpenRouter":
        zeilen.append(bauer_extern.OPENROUTER_KOSTEN)
    elif name.casefold() in bauer_extern.BAUER and name != "Codex":
        zeilen.append("OpenRouter kostet pro Nutzung.")
    return "\n".join([*zeilen, "", inhalt]).rstrip()


def bauer_lauf(bauer: str, projekt_pfad: Path, text: str, abbruch: threading.Event,
               nur_lesen: bool = False, ausfuehren=None, verfuegbar=None,
               netz_klasse=None, bei_start=None, *, auto: bool = False,
               ausfallwechsel: bool = False, bei_anzeige=None, auftragsnummer=None,
               fest: bool = False, hintergrundlauf=None,
               vertrauen_hoechstens: str | None = None, bei_aktionsfreigabe=None) -> dict:
    """Ein kompletter externer Lauf (im Arbeitsfaden, nie im Fenster):
    Verfuegbarkeit pruefen, Git-Sicherungspunkt wie vor einem Claude-Auftrag,
    Bauer ausfuehren, geaenderte Dateien ermitteln, Bericht bauen. Rueckgabe:
    {"ok", "bericht", "antwort", "geaendert", "punkt", "grund"}.
    Bei Limit zusaetzlich "limit" und "rueckbau_ok".
    `bei_start` meldet den Beginn der externen Ausfuehrung."""
    name = BAUER_NAMEN[bauer]
    verfuegbar = verfuegbar or bauer_extern.verfuegbare_bauer
    netz_klasse = netz_klasse or GitNetz
    werte = einstellungen_lesen()
    try:
        vertrauen = aw.vertrauen_gedeckelt(werte, name, vertrauen_hoechstens)
        werkzeuge = aw.Werkzeugzettel(aw.lesen(text), vertrauen)
    except ValueError as fehler:
        grund = str(fehler)
        return {"ok": False, "bericht": f"Ausführer: {name}\n\n{grund}", "antwort": "",
                "geaendert": [], "punkt": None, "grund": grund}
    aw.protokollieren(auftragsnummer, name, "Werkzeuge", werkzeuge.bericht().replace("\n", " | "))
    kopf = f"Ausführer: {name}\n{werkzeuge.bericht()}"
    modell_id = (bauer_extern.openrouter_modell(werte, text) if bauer == "openrouter"
                 else bauer_extern.BAUER.get(bauer)) or name
    rollenablehnung = rollen.auftragsgrund(projekt_pfad, text, name, modell_id)
    grund = bauer_aus_grund(name, werte) or rollenablehnung
    if grund:
        return {"ok": False, "bericht": f"{kopf}\n\n{grund}", "antwort": "",
                "geaendert": [], "punkt": None, "grund": grund, "uebersprungen": True,
                "rollenablehnung": rollenablehnung}
    if nur_lesen:
        grund = f"Nur-Lesen-Modus aktiv, Auftrag nicht an {name} gegeben"
        return {"ok": False, "bericht": f"{kopf}\n\n{grund}.", "antwort": "",
                "geaendert": [], "punkt": None, "grund": grund}
    if bauer == "openrouter":
        grund = bauer_extern.openrouter_startgrund(werte, "" if auto else text)
    elif bauer not in verfuegbar():
        grund = f"Bauer {name} nicht verfügbar, Auftrag nicht ausgeführt"
    if grund:
        if bauer == "openrouter":
            log.warning("%s: %s", name, grund)
        return {"ok": False, "bericht": f"{kopf}\n\n{grund}.", "antwort": "",
                "geaendert": [], "punkt": None, "grund": grund, "uebersprungen": True}
    netz = netz_klasse(projekt_pfad)
    try:
        punkt = netz.sicherungspunkt(text)
    except Exception as fehler:  # noqa: BLE001
        log.error("Sicherungspunkt vor %s nicht angelegt: %s", name, type(fehler).__name__)
        punkt = None
    aktionsberichte = []
    test_ergebnisse = {}
    rueckfrage = False
    try:
        if ausfuehren is None:
            optionen = {"auftragsnummer": auftragsnummer}
            if vertrauen_hoechstens is not None:
                optionen["vertrauen_hoechstens"] = vertrauen_hoechstens
            if bei_anzeige is not None:
                optionen["bei_anzeige"] = bei_anzeige
            if hintergrundlauf is not None:
                optionen["hintergrund_abschliessen"] = functools.partial(
                    REGISTER.abschluss_hinweis, hintergrundlauf
                )
                if sys.platform == "linux":
                    optionen["hintergrund_erfassen"] = functools.partial(
                        REGISTER.ausfuehrer_erfassen, hintergrundlauf
                    )
            markierung = auftragsmarkierung(hintergrundlauf or auftragsnummer)
            if markierung:
                def starter(befehl, *, env, **optionen):
                    umgebung = {**env, **markierung}
                    return subprocess.Popen(befehl, env=umgebung, **optionen)

                optionen["starter"] = starter
        else:
            optionen = {}
            if bei_start is not None:
                bei_start()
        aktionen = wb.laden(projekt_pfad)
        anfrage = text + wb.hinweis(aktionen)
        for runde in range(wb.MAX_RUNDEN + 1):
            if ausfuehren is None:
                ergebnis = bauer_extern.bauer_ausfuehren(
                    bauer, projekt_pfad, anfrage, abbruch,
                    bei_start=bei_start if runde == 0 else None, **optionen)
            else:
                ergebnis = ausfuehren(bauer, projekt_pfad, anfrage, abbruch)
            if abbruch.is_set() or ergebnis.grund or ergebnis.limit or ergebnis.exitcode != 0:
                break
            aktionsname = wb.anforderung(stammwissen.ohne_block(ergebnis.text))
            if aktionsname is None:
                break
            aktion = aktionen.get(aktionsname)
            aktuell = aw.vertrauen_gedeckelt(einstellungen_lesen(), name, werkzeuge.vertrauen)
            zettel = aw.Werkzeugzettel(werkzeuge.zettel, aktuell)
            modell = (bauer_extern.openrouter_modell(werte, text)
                      if bauer == "openrouter" else name)
            sperre = wb.ablehnung(aktion, zettel, modell, nur_lesen)
            if not sperre:
                sperre = rollen.grund(projekt_pfad, rollen.aktion_rolle(aktion), name, modell_id)
            if runde == wb.MAX_RUNDEN:
                sperre = "Rundengrenze erreicht."
            if not sperre and aktion.freigabepflichtig:
                rueckfrage = bei_aktionsfreigabe is not None
                if not rueckfrage or not bei_aktionsfreigabe(aktionsname, modell):
                    sperre = "der Nutzer hat die Aktion nicht freigegeben."
            code, ende = (sperre, "") if sperre else wb.starten(projekt_pfad, aktion, abbruch.is_set)
            teststatus = rollen.teststatus(code) if not sperre and aktion.art == "testen" else None
            if teststatus is not None:
                test_ergebnisse[aktionsname] = teststatus
            bericht = wb.ergebnis(aktionsname, modell, auftragsnummer, code, ende)
            aktionsberichte.append(bericht)
            if runde == wb.MAX_RUNDEN:
                ergebnis.grund = sperre
                break
            if abbruch.is_set():
                break
            anfrage += "\n" * max(0, 6 - len(anfrage.splitlines()))
            anfrage += ("\n\n[Bisherige Modellantwort]\n" + ergebnis.text
                        + "\n\n" + wb.fortsetzung(bericht))
    except Exception as fehler:  # noqa: BLE001
        log.error("Bauer %s nicht ausgefuehrt: %s", name, type(fehler).__name__)
        ergebnis = bauer_extern.Ergebnis(grund=f"{name} konnte nicht ausgeführt werden")
    werkzeugbericht = werkzeuge.bericht(ergebnis.vertrauensstufe, ergebnis.vertrauensabsenkungen)
    kopf = f"Ausführer: {name}\n{werkzeugbericht}"
    if ergebnis.rechte_protokoll:
        _revolver_protokoll.schreiben(auftragsnummer, name, "rechte", ergebnis.rechte_protokoll)
    grund = fremdbauer_anzeige.schwaerzen(ergebnis.grund)
    hintergrund_beendet = ergebnis.hintergrund_beendet
    if hintergrundlauf is not None:
        hintergrund_beendet = REGISTER.abschluss_hinweis(hintergrundlauf) or hintergrund_beendet
    signale = {"rueckfragen": False} if rueckfrage else {}
    if ergebnis.bilanz.get("tests") is not None:
        signale["tests"] = ergebnis.bilanz["tests"]
    if test_ergebnisse:
        signale["tests"] = all(test_ergebnisse.values()) and signale.get("tests", True)
    hinweise = {"hintergrund_beendet": hintergrund_beendet,
                "qualitaet_modell": modell_id,
                "werkzeughinweise": ergebnis.werkzeughinweise,
                "bilanz": ergebnis.bilanz}
    if signale or (ergebnis.exitcode == 0 and not ergebnis.grund):
        hinweise["qualitaet"] = signale
    if hintergrundlauf is not None and ergebnis.exitcode == 0 and not (
            ergebnis.grund or ergebnis.limit or abbruch.is_set()):
        REGISTER.hinweisprozesse(hintergrundlauf)
    if grund.startswith("Bauer ausgeschaltet:"):
        return {"ok": False, "bericht": f"{kopf}\n\n{grund}",
                "antwort": "", "geaendert": [], "punkt": punkt, "grund": grund,
                "uebersprungen": True, **hinweise}
    ausfall = ""
    kostenstopp = grund in (bauer_extern.openrouter_kosten.LIMIT, bauer_extern.openrouter_kosten.FEHLER)
    if ergebnis.nur_drosselung and not abbruch.is_set():
        # HTTP 429 allein belegt kein leeres ChatGPT-Kontingent.
        ausfall = "Ausfall durch vorübergehende Drosselung"
    elif not kostenstopp and not ergebnis.limit and not abbruch.is_set():
        if ergebnis.grund == "Start-Zeitüberschreitung.":
            ausfall = "Ausfall Start-Zeitüberschreitung"
        elif ergebnis.grund == "Zeitgrenze überschritten.":
            ausfall = "Ausfall Zeitgrenze"
        elif bauer == "openrouter" and grund:
            ausfall = f"Ausfall ({grund.rstrip('.')})"
        elif type(ergebnis.exitcode) is int and ergebnis.exitcode != 0:
            ausfall = f"Ausfall Code {ergebnis.exitcode}"
        elif ergebnis.exitcode == 0 and not ergebnis.text.strip():
            ausfall = "Ausfall ohne Antwort"
        elif grund:
            ausfall = f"Ausfall ({grund.rstrip('.')})"
        elif not ergebnis.text.strip():
            ausfall = "Ausfall ohne Antwort"
    start_ausfall = startphase_ausfall(ausfall, ergebnis.laufzeit_s, ergebnis.text)
    automatisch = auto or ausfallwechsel
    limit_wechsel = ergebnis.limit and not ergebnis.nur_drosselung and (
        not automatisch or ergebnis.laufzeit_s <= START_AUSFALL_SEKUNDEN)
    if not aktionsberichte and (limit_wechsel or (automatisch and start_ausfall)):
        grund = (f"{name} Limit erreicht, Auftrag nicht ausgeführt" if limit_wechsel
                 else f"{name}: {start_ausfall}")
        rueckbau_ok = False
        if (auto or fest or (ausfallwechsel and start_ausfall)) and not abbruch.is_set() and punkt is not None:
            try:
                rueckbau_ok = netz.auftrag_zurueckbauen(punkt)
            except Exception as fehler:  # noqa: BLE001
                log.error("Rückbau fehlgeschlagen (%s): %s", name, type(fehler).__name__)
        if ergebnis.rechte_protokoll:
            kopf += f"\n{ergebnis.rechte_protokoll}"
        stammwissen.abschliessen(projekt_pfad, name, text, ergebnis.text, (), grund)
        return {"ok": False, "bericht": f"{kopf}\n\n{grund}", "antwort": "",
                "geaendert": [], "punkt": punkt, "grund": grund, "limit": limit_wechsel,
                "ausfall": start_ausfall, "rueckbau_ok": rueckbau_ok, "freigabe": ergebnis.freigabe,
                "rechte_protokoll": ergebnis.rechte_protokoll,
                "werkzeugbericht": werkzeugbericht,
                "vertrauensabsenkungen": ergebnis.vertrauensabsenkungen, **hinweise}
    geaendert: list[str] = []
    if punkt is not None:
        try:
            geaendert = [fremdbauer_anzeige.schwaerzen(datei)
                         for datei in netz.geaenderte_dateien(punkt)]
        except Exception as fehler:  # noqa: BLE001
            log.error("Geaenderte Dateien nach %s nicht ermittelt: %s", name, type(fehler).__name__)
    stand = ("abgebrochen" if abbruch.is_set()
             else "Fehler" if ergebnis.grund or ausfall or ergebnis.limit else "fertig")
    antwort = fremdbauer_anzeige.schwaerzen(stammwissen.abschliessen(
        projekt_pfad, name, text, ergebnis.text, geaendert, stand))
    zeilen = [f"Ausführer: {name}", f"Laufzeit: {ergebnis.laufzeit_s:.0f} s", werkzeugbericht]
    if ergebnis.rechte_protokoll:
        zeilen.append(ergebnis.rechte_protokoll)
    if bauer == "openrouter" and fest and ergebnis.exitcode is not None:
        zeilen.append(bauer_extern.OPENROUTER_KOSTEN)
    if grund:
        zeilen.append(f"Fehler: {grund}")
    zeilen += ["", antwort or "(keine Antwort)", "", "Geänderte Dateien:"]
    zeilen += [f"- {datei}" for datei in geaendert] or ["- keine"]
    return {"ok": not (ergebnis.grund or ausfall), "bericht": "\n".join(zeilen),
            "antwort": antwort, "geaendert": geaendert, "punkt": punkt,
            "aktionsberichte": aktionsberichte,
            "grund": grund or ausfall, "rechte_protokoll": ergebnis.rechte_protokoll,
            "werkzeugbericht": werkzeugbericht,
            "vertrauensabsenkungen": ergebnis.vertrauensabsenkungen,
            **hinweise}


def _abschluss_hinweise(ergebnis: dict, fuer_bericht: bool = False) -> list[str]:
    """Wichtige Meldungen des Laufs (nur diese machen aus "fertig" ein "fertig mit
    Hinweis"). Im Bericht stehen sie schon im Schlussblock der Fehlerbilanz."""
    hinweise = [] if fuer_bericht else [fremdbauer_anzeige.schwaerzen(text)
                                         for text in ergebnis.get("werkzeughinweise", ())]
    if ergebnis.get("hintergrund_beendet"):
        hinweise.append(ergebnis["hintergrund_beendet"])
    return [f"Hinweis: {hinweis}" for hinweis in dict.fromkeys(hinweise)]


_zustellung_sperre = threading.Lock()

# Bereits gemeldete (Projekt, Nummer, Zustand) je Werkbank: dieselbe
# Fertig-Meldung geht nur einmal in den Chat, auch wenn mehrere Abschlusspfade
# sie ausloesen. Die Liste haengt schwach an der Werkbank und verschwindet mit ihr.
_GEMELDET_MAX = 200
_gemeldet: "weakref.WeakKeyDictionary" = weakref.WeakKeyDictionary()
_gemeldet_sperre = threading.Lock()


# Die Merkliste wird auch auf die Platte geschrieben, damit ein Neustart alte
# Fertig-Meldungen nicht noch einmal verschickt. Eintraege verfallen nach 24 Stunden.
_GEMELDET_ALTER_S = 24 * 3600


def _gemeldet_datei():
    umleitung = os.environ.get("CWB_GEMELDET_DATEI")
    if umleitung and (sys.platform != "win32" or (Path(umleitung).is_absolute()
            and not Path(umleitung).resolve().is_relative_to(CWB_WURZEL))):
        return Path(umleitung)
    try:
        from .datenordner import datenordner
    except ImportError:
        from datenordner import datenordner
    return datenordner() / "gemeldet.json"


def _gemeldet_lesen() -> dict:
    try:
        daten = json.loads(_gemeldet_datei().read_text(encoding="utf-8"))
        jetzt = time.time()
        return {k: t for k, t in daten.items()
                if isinstance(t, (int, float)) and jetzt - t < _GEMELDET_ALTER_S}
    except FileNotFoundError:
        return {}
    except Exception:  # noqa: BLE001
        log.exception("Merkliste der Fertig-Meldungen nicht lesbar")
        return {}


def _gemeldet_schreiben(daten: dict) -> None:
    try:
        datei = _gemeldet_datei()
        datei.parent.mkdir(parents=True, exist_ok=True)
        kurz = dict(sorted(daten.items(), key=lambda e: e[1])[-_GEMELDET_MAX:])
        tmp = datei.with_suffix(".tmp")
        tmp.write_text(json.dumps(kurz), encoding="utf-8")
        os.replace(tmp, datei)
    except Exception:  # noqa: BLE001
        log.exception("Merkliste der Fertig-Meldungen nicht schreibbar")


def _meldung_vormerken(bank, schluessel) -> bool:
    """True, wenn der Schluessel neu ist und jetzt vorgemerkt wurde."""
    with _gemeldet_sperre:
        liste = _gemeldet.setdefault(bank, deque())
        if schluessel in liste:
            return False
        platte = _gemeldet_lesen()
        text = "|".join(str(t) for t in schluessel)
        if text in platte:
            liste.append(schluessel)
            return False
        liste.append(schluessel)
        while len(liste) > _GEMELDET_MAX:
            liste.popleft()
        platte[text] = time.time()
        _gemeldet_schreiben(platte)
        return True


def _meldung_freigeben(bank, schluessel) -> None:
    with _gemeldet_sperre:
        try:
            _gemeldet.get(bank, deque()).remove(schluessel)
        except ValueError:
            pass
        platte = _gemeldet_lesen()
        if platte.pop("|".join(str(t) for t in schluessel), None) is not None:
            _gemeldet_schreiben(platte)


class _ChatFehlergrund(logging.Filter):
    """Liest den Debug-Grund des fehlgeschlagenen Aufrufs im Zustellfaden."""

    def __init__(self):
        super().__init__()
        self.faden = threading.get_ident()
        self.grund = "Chat-Einfügen meldete einen Fehlschlag"

    def filter(self, eintrag):
        if eintrag.thread == self.faden and eintrag.levelno == logging.DEBUG:
            self.grund = eintrag.getMessage()
            return False
        return True


def _chat_zustellung_aktiv() -> bool:
    return bool(einstellungen_lesen().get("chat_zustellung_aktiv", False))


def _fertigmeldung_starten(bank, block_nummer, bruecke_nummer, zustand, text,
                           *, bericht_pfad=None, protokoll_nummer=None):
    if not _chat_zustellung_aktiv():
        return
    app = QGuiApplication.instance()
    projekt = getattr(bank.projekt, "name", None)
    if app is None or not isinstance(projekt, str) or not projekt:
        return
    nummer = block_nummer if block_nummer is not None else bruecke_nummer
    zeile = f"CWB: Auftrag {nummer if nummer is not None else '?'} {zustand} ({projekt})"
    if protokoll_nummer is not None:
        zeile += f", Protokoll {protokoll_nummer}"
    zeile = " ".join(zeile.split())
    schluessel = (projekt, nummer, zustand) if nummer is not None else None
    if schluessel is not None and not _meldung_vormerken(bank, schluessel):
        log.info("%s bereits gemeldet, uebersprungen", zeile)
        return
    sprecher = bank.sprecher

    def rueckfall():
        try:
            if text is not None and not (
                bericht_pfad and datei_in_zwischenablage(bericht_pfad)
            ):
                app.clipboard().setText(text)
        except Exception:  # noqa: BLE001
            log.exception("Ergebnis konnte nicht in die Zwischenablage gelegt werden")
        sprecher.sprich("Meldung nicht zugestellt", unterbrechen=False, art="fehler")

    def zustellen():
        with _zustellung_sperre:
            chat_log = logging.getLogger("cwb.zielfenster")
            grund = _ChatFehlergrund()
            bisherige_stufe = chat_log.level
            chat_log.addFilter(grund)
            chat_log.setLevel(logging.DEBUG)
            try:
                zugestellt = zielfenster.chat_einfuegen(zeile)
            except Exception as fehler:  # noqa: BLE001
                zugestellt = False
                grund.grund = str(fehler) or type(fehler).__name__
            finally:
                chat_log.setLevel(bisherige_stufe)
                chat_log.removeFilter(grund)
            if zugestellt:
                log.info("%s zugestellt", zeile)
            else:
                if schluessel is not None:
                    _meldung_freigeben(bank, schluessel)
                log.info("%s nicht zugestellt: %s", zeile, grund.grund)
                QTimer.singleShot(0, app, rueckfall)

    threading.Thread(target=zustellen, name="CWB-Chat-Zustellung", daemon=True).start()


class BauerFaden(QThread):
    """Fuehrt einen externen Bauer in eigenem Thread aus, damit die Oberflaeche
    frei bleibt. Meldet den Ausfuehrungsbeginn und das Ergebnis."""

    gestartet_da = Signal(str)
    lebenszeichen_da = Signal(str)
    anzeige_da = Signal(str, str, str)
    fertig_da = Signal(object)
    aktionsfreigabe_da = Signal(str, str, object)

    def __init__(self, bauer: str, projekt_pfad: Path, text: str, nur_lesen: bool,
                 eltern=None, *, auto: bool = False, ausfallwechsel: bool = False,
                 fest: bool = False, vertrauen_hoechstens: str | None = None):
        super().__init__(eltern)
        self.auto = auto
        self.ausfallwechsel = ausfallwechsel
        self.fest = fest
        self.vertrauen_hoechstens = vertrauen_hoechstens
        self.bauer = bauer
        self._projekt_pfad = projekt_pfad
        self._text = text
        self._nur_lesen = nur_lesen
        self.auftragsnummer = None
        self._abbruch = threading.Event()

    def not_aus(self) -> None:
        self._abbruch.set()

    def ist_abgebrochen(self) -> bool:
        return self._abbruch.is_set()

    def _gestartet_melden(self) -> None:
        self.gestartet_da.emit(BAUER_NAMEN[self.bauer])

    def _anzeige_melden(self, zeile: str) -> None:
        name = BAUER_NAMEN[self.bauer]
        self.lebenszeichen_da.emit(name)
        if bauer_extern.sandbox_befund(zeile):
            # Der Abschlussbericht übernimmt den zusammengefassten Befund.
            return
        # Der Reader liefert physische Zeilen. Klartext kann das unmarkierte
        # Reststück eines Zugangswerts aus einer früheren Zeile sein.
        art, text = bauer_anzeigezeile(zeile, name, nur_ereignisse=True)
        if text:
            self.anzeige_da.emit(name, art, text)

    def _aktionsfreigabe(self, aktion: str, modell: str) -> bool:
        entschieden = threading.Event()
        erlaubt = False

        def antwort(ja):
            nonlocal erlaubt
            erlaubt = ja
            entschieden.set()

        self.aktionsfreigabe_da.emit(aktion, modell, antwort)
        while not entschieden.wait(0.25):
            if self._abbruch.is_set():
                return False
        return erlaubt and not self._abbruch.is_set()

    def run(self) -> None:
        lauf = REGISTER.beginnen(self.auftragsnummer, self._text) if self.auftragsnummer is not None else None
        try:
            auftrag = ({"auftragsnummer": self.auftragsnummer, "hintergrundlauf": lauf}
                       if self.auftragsnummer is not None else {})
            if self.fest:
                auftrag["fest"] = True
            ergebnis = bauer_lauf(self.bauer, self._projekt_pfad, self._text,
                                  self._abbruch, self._nur_lesen,
                                  bei_start=self._gestartet_melden, auto=self.auto,
                                  ausfallwechsel=self.ausfallwechsel,
                                  vertrauen_hoechstens=self.vertrauen_hoechstens,
                                  bei_anzeige=self._anzeige_melden,
                                  bei_aktionsfreigabe=self._aktionsfreigabe, **auftrag)
        except Exception as fehler:  # noqa: BLE001
            log.error("Bauerlauf gescheitert: %s", type(fehler).__name__)
            name = BAUER_NAMEN[self.bauer]
            ergebnis = {"ok": False, "bericht": f"Ausführer: {name}\n\n{name} fehlgeschlagen.",
                        "antwort": "", "geaendert": [], "punkt": None,
                        "grund": f"{name} fehlgeschlagen"}
        if self._abbruch.is_set():
            ergebnis["abgebrochen"] = True
        if lauf is not None:
            warnung = REGISTER.abschluss_hinweis(lauf)
            if warnung:
                ergebnis["hintergrund_beendet"] = warnung
        self.fertig_da.emit(ergebnis)


class BildFaden(QThread):
    """#BILD#/Pause-Taste/Strg+Umschalt+B: holt den Android-Screenshot in
    einem eigenen Thread (core/android_screenshot.py, screenshot_ablegen) -
    der adb-Aufruf darf das Fenster nicht haengen lassen. Legt die Datei nur
    unter wissen\\bilder\\ im uebergebenen Projektordner ab, ruehrt die
    Zwischenablage nicht an: QClipboard darf nur auf dem GUI-Thread laufen,
    das erledigt _bild_fertig() unten nach fertig_da."""

    fertig_da = Signal(object)

    def __init__(self, projekt_ordner: Path, eltern=None):
        super().__init__(eltern)
        self._projekt_ordner = projekt_ordner

    def run(self) -> None:
        self.fertig_da.emit(screenshot_ablegen(self._projekt_ordner))


# Hoechstzahl Saetze, die von einer Rueckfrage oder Fehlermeldung gesprochen
# wird. Notbremse in Zeichen fuer Meldungen ganz ohne Satzzeichen, etwa
# Stapelverfolgungen oder JSON-Brocken.
ANSAGE_SAETZE = 2
ANSAGE_ZEICHEN = 240

SATZ_MUSTER = re.compile(r"[^.!?…]+(?:[.!?…]+|$)")

# Datei- und Ordnerpfade in Rueckfragen und Fehlermeldungen: weder Windows-
# ("C:\a\b.py") noch Unix-Schreibweise ("a/b.py") soll die Stimme vorlesen -
# nur der Wortlaut ohne Pfad. Volle Pfade bleiben im Ausgabefeld und im Log.
PFAD_MUSTER = re.compile(r"(?:[A-Za-zÄÖÜäöüß]:[\\/])?(?:[\w.\-]+[\\/])+[\w.\-]+")


def kurzfassen(text: str, saetze: int = ANSAGE_SAETZE) -> str:
    """Kuerzt eine Meldung auf hoechstens zwei Saetze fuer die Sprachausgabe.

    Rueckfragen und Fehlermeldungen muessen gesprochen werden, aber niemand
    will eine Stapelverfolgung oder einen Dateipfad vorgelesen bekommen. Der
    volle Wortlaut bleibt im Ausgabefeld, in der Statuszeile und im Log
    stehen; gekuerzt wird nur, was durch die Stimme geht."""
    sauber = " ".join(PFAD_MUSTER.sub("Datei", str(text)).split())
    if not sauber:
        return ""
    kurz = "".join(SATZ_MUSTER.findall(sauber)[:saetze]).strip() or sauber
    if len(kurz) > ANSAGE_ZEICHEN:
        kurz = kurz[:ANSAGE_ZEICHEN].rstrip() + " …"
    return kurz


# Textarten im Ausgabefeld. Der Schluessel ist zugleich die Klasse in
# verlauf.css, der Wert das Vorsatzzeichen samt Klartextwort - damit die
# Bedeutung nicht nur in der Farbe steckt, sondern auch vorgelesen wird.
VERLAUF_ARTEN = {
    "auftrag": "▶  Auftrag: ",
    "antwort": "",
    "frage": "❓  FRAGE: ",
    "fehler": "✖  FEHLER: ",
    "hinweis": "Hinweis: ",
    "terminal": "▸  TERMINAL: ",
    # Werkzeugaufrufe waehrend des Auftrags: kein Vorsatzzeichen, der Satz
    # beginnt schon mit der Taetigkeit ("liest fenster.py"). Wird nicht
    # gesprochen, nur farblich passend zum Aktivitaetsbalken mitgefuehrt.
    "liest": "",
    "sucht": "",
    "schreibt": "",
    "fuehrt_aus": "",
    "netz": "",
    "denkt": "",
}

def _bauer_klartext(zeile: str) -> tuple[str, str]:
    """Verwendet für Klartext dieselben Zeilenarten wie für Ereignisse."""
    inhalt = zeile.strip()
    text = inhalt.lstrip("—▶✖❓ ").strip()
    anfang = text.casefold()
    if anfang.startswith("auftrag aus dem eingangsordner"):
        return "auftrag", text
    for vorsatz, art in (
        (("auftrag:",), "auftrag"),
        (("fehler:", "error:", "fatal:"), "fehler"),
        (("frage:",), "frage"),
    ):
        if anfang.startswith(vorsatz):
            return art, text.partition(":")[2].strip()
    for vorsatz, art in (
        (("führt aus:", "fuehrt aus:"), "fuehrt_aus"),
        (("liest ", "liest:"), "liest"),
        (("sucht im netz",), "netz"),
        (("sucht ", "sucht:"), "sucht"),
        (("schreibt ", "schreibt:"), "schreibt"),
        (("denkt:", "überlegt:"), "denkt"),
        (("hinweis:", "warn:", "warning:", "patrone gewechselt"), "hinweis"),
        (("kommentar:", "bericht:", "ergebnis:"), "antwort"),
    ):
        if anfang.startswith(vorsatz):
            return art, text
    if inhalt.startswith("—"):
        return "hinweis", text
    return "antwort", inhalt


def bauer_anzeigezeile(zeile: str, ausfuehrer: str = "", *,
                       nur_ereignisse: bool = False) -> tuple[str, str]:
    """Übersetzt ein CLI-Ereignis oder eine Klartextzeile in den CWB-Verlauf.

    Schlüssel werden geschwärzt, lange Texte gekürzt (Volltext im Protokoll).
    Mit `ausfuehrer` tragen neue Zeilenarten (Datei geändert, Plan, Fehler)
    zusätzlich Uhrzeit und Ausführer."""
    uebersetzt = fremdbauer_anzeige.ereignis_uebersetzen(zeile)
    if uebersetzt is None:
        if nur_ereignisse:
            return "", ""
        art, text = _bauer_klartext(zeile)
        return art, fremdbauer_anzeige.kuerzen(fremdbauer_anzeige.schwaerzen(text))
    art, kennung, text = uebersetzt
    if kennung == "werkzeug":
        return "", ""  # fehlgeschlagene Werkzeugaufrufe nur im Ereignisprotokoll, nicht live
    if text and ausfuehrer and kennung in ("datei", "plan", "fehler"):
        text = fremdbauer_anzeige.kennzeichnen(ausfuehrer, kennung, text)
    return art, text


# Zustaende, die einen echten Werkzeugaufruf markieren (siehe
# sitzung.WERKZEUG_ZUSTAND) - fuer diese, und nur wenn eine Taetigkeit
# mitkommt, entsteht eine eigene Zeile im Ausgabefeld.
WERKZEUG_ZUSTAENDE = {"liest", "sucht", "schreibt", "fuehrt_aus", "netz", "denkt"}


# Platzwoerter fuer die Ansage der Warteschlange. Gesprochen klingt "Platz
# zwei" natuerlicher als "Platz 2"; ab zwoelf reicht die Ziffer.
PLATZWOERTER = {
    2: "zwei", 3: "drei", 4: "vier", 5: "fünf", 6: "sechs",
    7: "sieben", 8: "acht", 9: "neun", 10: "zehn", 11: "elf",
}


def platzwort(platz: int) -> str:
    """Die Platznummer als gesprochenes Wort, ab zwoelf als Ziffer."""
    return PLATZWOERTER.get(int(platz), str(platz))


# Block 77, Punkt 2: ab wie vielen Fehlschlaegen eines Auftrags aus Eingang/
# Bruecke/Leitstand in Folge der naechste (dritte) Versuch mit Opus laeuft.
HOCHSTUFUNG_AB_FEHLSCHLAEGEN = 2


def _modell_ist_opus(wert: str) -> bool:
    """Block 77, Punkt 2: ob der in F12 gewaehlte Standard (CLI-Kurzname wie
    "default"/"opus[1m]"/"opus"/"sonnet"/"haiku") schon Opus ist - dann
    hochstuft nichts mehr. "default"/leer zaehlt mit: core/modelle.py loest
    ihn (Stand 05.09.2026) auf Opus auf."""
    wert = (wert or "default").lower()
    return wert in ("", "default") or "opus" in wert


def datei_in_zwischenablage(pfad: Path) -> bool:
    """Legt eine Datei als Dateiverweis in die Windows-Zwischenablage
    (CF_HDROP) - so, wie beim Kopieren einer Datei im Explorer. Andere
    Programme (etwa ein Chat-Fenster) fuegen sie damit ueber Strg+V als
    echten Anhang ein, nicht als Text."""
    if not pfad:
        return False
    if sys.platform != "win32":
        return zielfenster.datei_in_zwischenablage_legen(str(pfad))
    try:
        import win32clipboard
        import win32con
    except ImportError as fehler:
        log.error("pywin32 fehlt, Datei nicht in Zwischenablage legbar: %s", fehler)
        return False
    dateiliste = (str(pfad) + "\0\0").encode("utf-16le")
    # DROPFILES-Kopf (20 Byte): Offset zur Dateiliste, Bildpunkt (ungenutzt),
    # kein Nicht-Client-Modus, Dateiliste in UTF-16 (fWide=1).
    kopf = struct.pack("<Iiiii", 20, 0, 0, 0, 1)
    try:
        win32clipboard.OpenClipboard()
        try:
            win32clipboard.EmptyClipboard()
            win32clipboard.SetClipboardData(win32con.CF_HDROP, kopf + dateiliste)
        finally:
            win32clipboard.CloseClipboard()
    except Exception as fehler:  # noqa: BLE001
        log.exception("Datei nicht in die Zwischenablage gelegt (%s): %s", pfad, fehler)
        return False
    return True


# ---------------------------------------------------------------------------
# Aktivitätsbalken: Farbe zeigt den Zustand, ein wandernder Streifen zeigt,
# dass gerade gearbeitet wird
# ---------------------------------------------------------------------------

class FremdUrteil(NamedTuple):
    """Ergebnis von `fremdprojekt_entscheiden`."""
    aktion: str          # "nichts" | "wechseln" | "warten" | "fehlt"
    meldung: str         # Bandtext, leer wenn keine Anzeige noetig
    ansage: str          # zu sprechender Satz, leer wenn nichts anzusagen ist
    angesagt: str | None  # neuer Merker fuer den zuletzt angesagten fehlenden Namen


def fremdprojekt_entscheiden(ziel: str | None, bekannt: bool, leerlauf: bool,
                              angesagt: str | None, still: bool = False) -> FremdUrteil:
    """Reine Entscheidung ohne Fenster: was tun mit dem aeltesten wartenden
    Auftrag fuer ein fremdes Projekt `ziel` (None = keiner wartet)?
    `bekannt`: steht es in der Projektliste; `leerlauf`: Wechsel waere jetzt
    erlaubt (nichts laeuft, keine Warteschlange, keine Rueckfrage);
    `angesagt`: zuletzt angesagter fehlender Name; `still`: gerade nicht
    sprechen (Ansage wird dann nachgeholt, der Merker bleibt)."""
    if not ziel:
        return FremdUrteil("nichts", "", "", None)
    if bekannt:
        return FremdUrteil("wechseln" if leerlauf else "warten", "", "", None)
    meldung = f"Projekt {ziel} fehlt"
    if angesagt == ziel or still:
        return FremdUrteil("fehlt", meldung, "", angesagt)
    return FremdUrteil("fehlt", meldung,
                       f"Ein Auftrag für ein unbekanntes Projekt namens {ziel} "
                       "wartet im Eingang. Projekt fehlt.", ziel)


def _arbeitet_noch(fenster) -> bool:
    """Wahr, solange ein Befehl, Screenshot oder Bauer laeuft - ein
    Fensterwechsel wuerde ihn abbrechen."""
    for name in ("_terminal_faden", "_bild_faden"):
        faden = getattr(fenster, name, None)
        if faden is not None and faden.isRunning():
            return True
    return getattr(fenster, "_bauer_faden", None) is not None


class Aktivitaetsbalken(QFrame):
    """Der Balken oben. Ein heller Streifen wandert waehrend eines Auftrags
    ruhig und gleichmaessig von links nach rechts und beginnt von vorn.
    Die Farbe (Zustand) kommt weiter aus stil.qss ueber das Attribut.

    Der Balken traegt selbst die laufende Taetigkeit ('liest', 'schreibt', …)
    und dahinter den Dateinamen, gross und fett - die frueheren getrennten
    Felder in der Kopfzeile (core/kopfzeile.py) entfallen dafuer."""

    STREIFEN_ANTEIL = 0.22
    STREIFEN_DAUER_MS = 2600

    def __init__(self, parent=None):
        super().__init__(parent)
        self.glanz = QFrame(self)
        self.glanz.setObjectName("balkenglanz")
        self.glanz.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.glanz.hide()

        self.text = QLabel("", self)
        self.text.setObjectName("balkentext")
        self.text.setAlignment(Qt.AlignCenter)
        self.text.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.text.raise_()

        self._animation = QPropertyAnimation(self.glanz, b"pos", self)
        self._animation.setDuration(self.STREIFEN_DAUER_MS)
        self._animation.setEasingCurve(QEasingCurve.Linear)
        self._animation.setLoopCount(-1)
        self._laeuft = False
        self._ausfuehrer = ""
        self._taetigkeit = ""
        self._dateipfad = ""
        self._laufende_nummern: dict[str, int | None] = {}
        self._letzte_nummer: int | None = None
        self._letzte_abschlussanzeige = ""
        self._projekt_fehlt = ""

    def _streifen_geometrie_setzen(self) -> None:
        breite = max(30, int(self.width() * self.STREIFEN_ANTEIL))
        self.glanz.setFixedSize(breite, self.height())
        self._animation.setStartValue(QPoint(-breite, 0))
        self._animation.setEndValue(QPoint(self.width(), 0))

    def ausfuehrer_setzen(self, name: str) -> None:
        self._ausfuehrer = name
        self._text_aktualisieren()

    def resizeEvent(self, ereignis) -> None:
        super().resizeEvent(ereignis)
        self._streifen_geometrie_setzen()
        self.text.setGeometry(self.rect())
        if self._laeuft:
            self._animation.start()

    def animation_starten(self) -> None:
        self._laeuft = True
        self._streifen_geometrie_setzen()
        self.glanz.show()
        self._animation.start()

    def animation_stoppen(self) -> None:
        self._laeuft = False
        self._animation.stop()
        self.glanz.hide()
        self.ausfuehrer_setzen("")

    def zustand_setzen(self, zustand: str) -> None:
        """Faerbt Balken und Text gemeinsam. Die Farben stehen in stil.qss
        und haengen am Attribut 'zustand'."""
        self.setProperty("zustand", zustand)
        self.style().polish(self)
        self.update()
        self.text.setProperty("zustand", zustand)
        self.text.style().polish(self.text)

    def auftrag_begonnen(self, art: str, block: int | None, bruecke: int | None) -> None:
        self._laufende_nummern[art] = block if block is not None else bruecke
        self._text_aktualisieren()

    def auftrag_beendet(self, art: str, taetigkeit: str = "") -> None:
        self._letzte_nummer = self._laufende_nummern.pop(art, None)
        self._letzte_abschlussanzeige = taetigkeit
        self._text_aktualisieren()

    def taetigkeit_zeigen(self, taetigkeit: str, pfad: str = "") -> None:
        """Zeigt die Tätigkeit und hält den vollen Pfad als Kurzhinweis."""
        self._taetigkeit = taetigkeit
        self._dateipfad = pfad
        if not self._laufende_nummern:
            self._letzte_abschlussanzeige = ""
        self._text_aktualisieren()

    def _text_aktualisieren(self) -> None:
        try:
            taetigkeit, pfad = self._taetigkeit, self._dateipfad
            name = Path(pfad).name if pfad else ""
            if self._laufende_nummern:
                # Der CODE-Auftrag gibt bei parallelen Aufträgen die Bandfarbe vor.
                art = next(reversed(self._laufende_nummern))
                if "code" in self._laufende_nummern:
                    art = "code"
                nummer = self._laufende_nummern[art]
                if nummer is not None and art != "code":
                    taetigkeit = {"terminal": "führt aus", "bild": "holt Screenshot"}[art]
                    pfad, name = "", ""
            else:
                nummer = self._letzte_nummer
                if nummer is not None and self._letzte_abschlussanzeige:
                    taetigkeit = self._letzte_abschlussanzeige
                    pfad = ""
            if nummer is not None:
                taetigkeit = taetigkeit or "wartet"
                text = f"{taetigkeit} · Auftrag {nummer}"
                ansage = f"{taetigkeit}. Auftrag {nummer}."
            else:
                text = f"{taetigkeit}  —  {name}" if taetigkeit and name else taetigkeit
                ansage = f"{taetigkeit or 'keine Tätigkeit'}. {name or 'keine Datei'}."
            if self._projekt_fehlt and not self._laufende_nummern:
                text = f"Projekt {self._projekt_fehlt} fehlt"
                ansage = f"{text}."
            if self._ausfuehrer and not text.startswith(self._ausfuehrer + " "):
                text = f"{self._ausfuehrer} · {text}"
                ansage = f"{self._ausfuehrer}. {ansage}"
            self.text.setText(text)
            self.text.setToolTip(pfad)
            beschreibung_setzen(self.text, ansage)
        except Exception as fehler:  # noqa: BLE001
            log.exception("Tätigkeit im Balken nicht gesetzt: %s", fehler)

    def fehlt_zeigen(self, name: str) -> None:
        """Zeigt "Projekt X fehlt", solange ein Auftrag fuer ein unbekanntes
        Projekt wartet; leerer Name nimmt die Anzeige zurueck."""
        name = name or ""
        if name == self._projekt_fehlt:
            return
        self._projekt_fehlt = name
        self._text_aktualisieren()


@contextmanager
def fokus_zurueck():
    """Merkt sich, was vor einem Dialog den Fokus hatte, und gibt ihn nach dem
    Schliessen dorthin zurueck - sonst landet er irgendwo und der Nutzer
    verliert seine Stelle."""
    vorher = QApplication.focusWidget()
    try:
        yield
    finally:
        try:
            if vorher is not None and isValid(vorher):
                vorher.setFocus(Qt.OtherFocusReason)
        except Exception as fehler:  # noqa: BLE001
            log.warning("Fokus nicht zurückgegeben: %s", fehler)


class SuchEffizienzFenster(RollDialog):
    def __init__(self, details: dict, eltern=None):
        super().__init__(eltern)
        self.setWindowTitle("Such-Effizienz")
        self.setAccessibleName("Such-Effizienz")
        aufbau = self.aufbau
        aufbau.setContentsMargins(20, 20, 20, 20)
        aufbau.setSpacing(12)

        grundwert, schnitt = (f"{details[key]:.4g}".replace(".", ",")
                              if details[key] is not None else "–"
                              for key in ("grundwert", "schnitt"))
        for text in (
            details["text_kurz"],
            f"Gezählte Aufträge: {details['auftraege']}",
            f"Grundwert pro Auftrag: {grundwert}. Aktueller Schnitt: {schnitt}.",
            f"Gespart (geschätzt): {details['gespart_zugriffe']} Zugriffe und "
            f"{details['gespart_tokens']} Tokens.",
            "Chroma-Code-Index und Memory Hub arbeiten zusammen; die Schätzung "
            "vergleicht mit dem Grundwert vom 21.09.2026, vor dem Index.",
            details["hinweis"],
        ):
            zeile = QLabel(text, self)
            zeile.setTextFormat(Qt.PlainText)
            zeile.setAccessibleName(text)
            zeile.setWordWrap(True)
            aufbau.addWidget(zeile)

        schliessen = QPushButton("Schließen", self)
        schliessen.setAccessibleName("Schließen")
        schliessen.setMinimumHeight(48)
        schliessen.clicked.connect(self.accept)
        aufbau.addWidget(schliessen)
        schliessen.setFocus()
        # Groesse folgt dem Inhalt und der Schrift, keine festen Pixel.
        self.adjustSize()


# ---------------------------------------------------------------------------
# Warteschlange einzeln verwalten
# ---------------------------------------------------------------------------

# Ein Eintrag in self._warteschlange/self._sparmodus_wartend: Auftragstext,
# Bilder, Bruecken-/Blocknummer, Eingangsordner-Datei, Modellwunsch/-grund
# und - seit Block 82 - Quelle und Zeitpunkt der Annahme (core/grundlagen.py,
# auftrags_kennung) fuer die Leiste "Wartet: ..." ueber dem Ausgabefeld.
WARTESCHLANGEN_EINTRAG = tuple[
    str, list[Path], int | None, int | None, Path | None, str | None, str | None,
    str, datetime, str | None, str,
]


# Wie lange das Schliessen auf eine laufende Zaehl-Abfrage wartet (Zeitlimit
# der Abfrage ist 8 s, lokal und oeffentlich nacheinander).
ZEITLIMIT_ZAEHLEN_MS = 17000


class BrueckeAusFrage(RollDialog):
    """Ja/Nein-Rückfrage, vorbelegt für "Brücke wirklich ausschalten?". "Nein"
    ist vorbelegt und hat den Fokus; Alt+J = Ja, Alt+N oder Esc = Nein. Große Schrift, Farbe und Text
    (Grün „Nein“, Rot „Ja“) kommen aus stil.qss."""

    def __init__(self, eltern=None, frage="Brücke wirklich ausschalten?",
                 nein="Nein, Brücke bleibt an", ja="Ja, ausschalten",
                 titel="Brücke ausschalten?"):
        super().__init__(eltern)
        self.setWindowTitle(titel)
        self.setAccessibleName(frage)
        self.setModal(True)
        aufbau = self.aufbau
        text = QLabel(frage)
        text.setObjectName("bruecke_frage_text")
        text.setWordWrap(True)
        text.setAccessibleName(frage)
        aufbau.addWidget(text)
        reihe = QHBoxLayout()
        self.nein = QPushButton(f"✓ {nein}")
        self.nein.setObjectName("bruecke_frage_nein")
        self.nein.setAccessibleName(nein)
        self.nein.setAccessibleDescription("Tastenkürzel Alt+N")
        self.nein.setDefault(True)
        self.nein.setAutoDefault(True)
        self.nein.clicked.connect(self.reject)
        self.ja = QPushButton(f"✗ {ja}")
        self.ja.setObjectName("bruecke_frage_ja")
        self.ja.setAccessibleName(
            "Ja, Brücke ausschalten" if ja == "Ja, ausschalten" else ja)
        self.ja.setAccessibleDescription("Tastenkürzel Alt+J")
        self.ja.setAutoDefault(False)
        self.ja.clicked.connect(self.accept)
        for knopf in (self.nein, self.ja):
            knopf.setMinimumHeight(knopf.fontMetrics().height() * 3)
            knopf.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
            reihe.addWidget(knopf)
        aufbau.addLayout(reihe)
        self.nein.setFocus()

    def keyPressEvent(self, ereignis) -> None:
        if ereignis.modifiers() == Qt.AltModifier:
            if ereignis.key() == Qt.Key_J:
                self.accept()
                return
            if ereignis.key() == Qt.Key_N:
                self.reject()
                return
        super().keyPressEvent(ereignis)


class WarteschlangenFenster(RollDialog):
    """Zeigt jeden wartenden Auftrag als eigene Zeile und entfernt einen
    einzelnen daraus - anders als F4/Umschalt+F4 zusammen: F4 leert die
    ganze Warteschlange, dieses Fenster (Umschalt+F4 oder Antippen der
    Warteanzeige in der Kopfzeile) nimmt nur den ausgewaehlten Eintrag
    heraus. Die Liste ist eine per QListWidget normal mit Pfeiltasten
    navigierbare, vom Bildschirmleser vorgelesene Auswahl - kein eigener
    Zustand hier, `warteschlange` wird direkt veraendert und wirkt sofort
    im aufrufenden Fenster. Rechtsklick auf einen Eintrag oeffnet zusaetzlich
    ein Kontextmenue mit "Löschen" (Block 60) - Entf/Rueckschritt bleiben
    daneben bestehen."""

    def __init__(self, warteschlange: list[WARTESCHLANGEN_EINTRAG], eltern=None):
        super().__init__(eltern)
        self._warteschlange = warteschlange
        self.setWindowTitle("Warteschlange verwalten")
        self.setAccessibleName("Warteschlange verwalten")

        aufbau = self.aufbau

        hinweis = QLabel(
            "Zahl in der Kopfzeile antippen öffnet dieses Fenster. "
            "Rechtsklick auf einen Eintrag löscht ihn, ebenso Entf oder "
            "die Schaltfläche „Entfernen“."
        )
        hinweis.setObjectName("warteschlange_hinweis")
        hinweis.setWordWrap(True)
        aufbau.addWidget(hinweis)

        self.liste = QListWidget(self)
        self.liste.setAccessibleName("Wartende Aufträge")
        # Lange Eintraege brechen um, statt waagerecht abgeschnitten zu werden.
        self.liste.setWordWrap(True)
        self.liste.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.liste.setContextMenuPolicy(Qt.CustomContextMenu)
        self.liste.customContextMenuRequested.connect(self._kontextmenue)
        aufbau.addWidget(self.liste)

        knopfreihe = QHBoxLayout()
        self.entfernen = QPushButton("Entfernen")
        self.entfernen.setAccessibleName("Ausgewählten Auftrag entfernen")
        self.entfernen.clicked.connect(self._entfernen)
        self.schliessen = QPushButton("Schließen")
        self.schliessen.setAccessibleName("Schließen")
        self.schliessen.clicked.connect(self.accept)
        knopfreihe.addWidget(self.entfernen)
        knopfreihe.addWidget(self.schliessen)
        aufbau.addLayout(knopfreihe)

        self._liste_fuellen()
        self.liste.setFocus()

    def _liste_fuellen(self) -> None:
        self.liste.clear()
        for nummer, (text, _bilder, _bruecke_nummer, _block_nummer, _eingang_datei,
                     _modell_wunsch, _modell_grund, _quelle, _zeit, _modell_sticky,
                     _modell_hinweis) in enumerate(
                self._warteschlange, start=1):
            kurz = " ".join(text.split())[:80]
            self.liste.addItem(f"Platz {nummer}: {kurz}")
        if self._warteschlange:
            self.liste.setCurrentRow(0)
        else:
            self.accept()

    def keyPressEvent(self, ereignis) -> None:
        if ereignis.key() in (Qt.Key_Delete, Qt.Key_Backspace):
            self._entfernen()
            return
        # Menütaste und Umschalt+F10 öffnen das Kontextmenü am aktuellen
        # Eintrag - auch dort, wo Qt dafür kein eigenes Ereignis schickt.
        if ereignis.key() == Qt.Key_Menu or (
                ereignis.key() == Qt.Key_F10 and ereignis.modifiers() & Qt.ShiftModifier):
            eintrag = self.liste.currentItem()
            if eintrag is not None:
                self._kontextmenue(self.liste.visualItemRect(eintrag).center())
            ereignis.accept()
            return
        super().keyPressEvent(ereignis)

    def _entfernen(self) -> None:
        zeile = self.liste.currentRow()
        if zeile < 0 or zeile >= len(self._warteschlange):
            return
        log.info("Auftrag einzeln aus der Warteschlange entfernt, Platz %d: %s",
                  zeile + 1, self._warteschlange[zeile][0][:120])
        eingang_datei = self._warteschlange[zeile][4]
        if eingang_datei is not None:
            verwerfen(eingang_datei, "Einzeln aus der Warteschlange entfernt")
        del self._warteschlange[zeile]
        self._liste_fuellen()

    def _kontextmenue(self, position) -> None:
        """Rechtsklick auf einen Eintrag (Block 60): waehlt ihn aus und
        bietet "Löschen" an, statt nur die Pfeiltasten-/Entf-Bedienung zu
        verlangen."""
        eintrag = self.liste.itemAt(position)
        if eintrag is None:
            return
        self.liste.setCurrentItem(eintrag)
        menue = QMenu(self.liste)
        loeschen = menue.addAction("Löschen")
        gewaehlt = menue.exec(self.liste.viewport().mapToGlobal(position))
        if gewaehlt == loeschen:
            self._entfernen()


# ---------------------------------------------------------------------------
# Hauptfenster
# ---------------------------------------------------------------------------

_HINTERGRUND_LESER = ThreadPoolExecutor(max_workers=1, thread_name_prefix="CWB-Prozessanzeige")


class _SanduhrKnopf(QPushButton):
    def __init__(self, text: str):
        super().__init__(text)
        self.sanduhr_schritt = 0

    def sanduhr_drehen(self) -> None:
        self.sanduhr_schritt = (self.sanduhr_schritt + 1) % 8
        self.update()

    def sanduhr_aufrichten(self) -> None:
        if self.sanduhr_schritt:
            self.sanduhr_schritt = 0
            self.repaint()

    def sizeHint(self) -> QSize:
        self.ensurePolished()
        option = QStyleOptionButton()
        self.initStyleOption(option)
        _, _, option.text = option.text.partition(" ")
        schrift = option.fontMetrics
        # Qt zeichnet das quadratische Icon mit vier Pixeln Abstand zum Text.
        seite = schrift.height()
        option.iconSize = QSize(seite, seite)
        inhalt = QSize(schrift.horizontalAdvance(option.text) + seite + 4, seite)
        return self.style().sizeFromContents(QStyle.CT_PushButton, option, inhalt, self)

    def minimumSizeHint(self) -> QSize:
        return self.sizeHint()

    def paintEvent(self, ereignis) -> None:
        option = QStyleOptionButton()
        self.initStyleOption(option)
        zeichen, _, option.text = option.text.partition(" ")
        groesse = self.fontMetrics().height()
        faktor = self.devicePixelRatioF()
        bild = QPixmap(round(groesse * faktor), round(groesse * faktor))
        bild.setDevicePixelRatio(faktor)
        bild.fill(Qt.transparent)
        with QPainter(bild) as maler:
            maler.setFont(self.font())
            maler.setPen(option.palette.buttonText().color())
            mitte = groesse / 2
            maler.translate(mitte, mitte)
            maler.rotate(45 * self.sanduhr_schritt)
            maler.translate(-mitte, -mitte)
            maler.drawText(QRect(0, 0, groesse, groesse), Qt.AlignCenter, zeichen)
        option.icon = QIcon(bild)
        option.iconSize = QSize(groesse, groesse)
        with QStylePainter(self) as maler:
            maler.drawControl(QStyle.CE_PushButton, option)


class _WerkbankAusgabekopf(Ausgabekopf):
    def _such_effizienz_breite(self) -> None:
        # Die zweite Reihe misst den Text nach jeder Schriftanpassung neu.
        # Feste Grenzen würden der Reihe eine frühere Schriftbreite aufzwingen.
        pass


class Werkbank(QMainWindow):

    def __init__(self, projekt: Projekt, sprecher: Sprecher):
        super().__init__()
        self.projekt = projekt
        self.sprecher = sprecher
        self.bilder: list[Path] = []
        self.letzte_antwort = ""
        self.letzter_auftrag = ""
        self.letzter_verbrauch: dict = {}
        # Bericht des zuletzt beendeten Auftrags. Er wird gemerkt, damit F6 ihn
        # jederzeit erneut in die Zwischenablage legen kann.
        self._letzter_bericht = ""
        # Pfad der zuletzt gespeicherten Berichtdatei unter .cwb/bericht/ -
        # damit sich die Datei erneut als Dateiverweis in die Zwischenablage
        # legen laesst (Strg+F7), ohne den Bericht neu zu bauen.
        self._letzter_bericht_pfad: Path | None = None
        self.frage_offen = False
        self._pending_aktionsfreigabe = None
        # Steht ein #run#- oder #admin#-Befehl auf eine Rueckfrage-Antwort,
        # liegt er hier - unabhaengig von den Rueckfragen aus Claude Code
        # selbst, die ueber den Arbeitsfaden laufen.
        self._pending_terminal: dict | None = None
        # Ein Block, dessen "Ende Block N"-Zeile fehlte (core/bloecke.py) -
        # er wurde NICHT ausgefuehrt, sondern liegt hier zur Entscheidung:
        # F5 fuehrt ihn trotzdem aus, Escape verwirft ihn. Ein neu
        # ankommender Block ueberschreibt eine aeltere Vormerkung, so wie bei
        # der Projektwarnung (siehe _vormerkung_zeigen).
        self._pending_block: dict | None = None
        # Die letzten zehn angenommenen Auftraege an Claude Code (Art "code"
        # oder ohne Markierung, geglaetteter Text, Zeitpunkt) - einzige
        # Grundlage der Dublettensperre, siehe _dublette_abgewiesen.
        # Waechter, F7 und das Eingabefeld tragen hier ein; "run", "admin"
        # und "bild" laufen an dieser Stelle nie vorbei, weil sie nie an
        # Claude Code gehen.
        self._auftragsverlauf: deque[tuple[str, str, datetime]] = deque(maxlen=10)
        # Haelt den laufenden Terminalbefehl, damit er nicht vom Garbage
        # Collector eingesammelt wird, bevor er fertig ist.
        self._terminal_faden: TerminalFaden | None = None
        # Haelt den laufenden #BILD#-Auftrag, aus demselben Grund.
        self._bild_faden: BildFaden | None = None
        # Laufender externer Bauer (Bauerwahl) samt Auftragskontext.
        self._bauer_faden: BauerFaden | None = None
        self._bauer_kontext: dict = {}
        self._auto_claude_wechsel: list[str] | None = None
        self._schliesst = False

        # Bruecke zu claude.ai im Browser (core/bruecke.py, Vorhaben
        # "Bruecke" Stufe B3): laeuft nur, solange der Schalter an ist
        # (siehe _bruecke_zustand_anwenden). Die drei Nummer-Felder tragen
        # die auftrag_nummer eines laufenden Bruecken-Auftrags vom Eingang
        # bis zum Abschluss mit - None heisst "kein Bruecken-Auftrag". Ein
        # #CODE#-Auftrag kann in der Warteschlange stehen, darum traegt dort
        # jeder Eintrag seine eigene Nummer mit (siehe _warteschlange).
        self.bruecke_faden: BrueckenFaden | None = None
        self.leitstand_faden: leitstand.EntscheidungsFaden | None = None
        self._leitstand_plan_mtime: float | None = None
        self._nachtberichte: list[NachtberichtFaden] = []
        self._bruecke_berichte: list[BerichtFaden] = []
        self._bruecke_code_nummer: int | None = None
        self._terminal_bruecke_nummer: int | None = None
        self._bild_bruecke_nummer: int | None = None
        # Die Blocknummer (core/bloecke.py, "Block N") eines laufenden oder
        # wartenden #CODE#-Auftrags, bis _fertig() sie in den Bericht
        # uebernimmt - None, wenn der Auftrag keine Nummer trug.
        self._aktueller_block_nummer: int | None = None
        # Block 82: Kennung des GERADE LAUFENDEN Auftrags (CODE, RUN, ADMIN
        # oder BILD - nie zwei davon gleichzeitig) fuer die F2-Ansage, gesetzt in
        # _auftrag_starten/_terminal_starten/_bild_markierung, gelesen in
        # _laeuft_kennung(). Bleibt nach Abschluss unveraendert stehen (wie
        # _laufender_modell_wunsch) statt eigens zurueckgesetzt zu werden:
        # _laeuft_kennung() prueft ohnehin zuerst, ob ueberhaupt noch etwas
        # laeuft, ein veralteter Wert wird also nie angesagt.
        self._laufender_block_nummer: int | None = None
        self._laufender_quelle: str = ""
        self._laufender_zeit: datetime | None = None
        # Block 77, Punkte 1/2: der einmalige Modellwunsch (CLI-Kurzname wie
        # "opus") des gerade laufenden oder wartenden Auftrags sowie, nur bei
        # einer Hochstufung nach Fehlschlaegen (nicht bei einer ausdruecklichen
        # "Modell:"-Zeile), ein kurzer Grund fuer Ansage und Bericht - beide
        # None im Regelfall. Gesetzt in _auftrag_starten, verbraucht in
        # _fertig (Bericht) bzw. _kontingent_pause_behandeln (Fortsetzung).
        self._laufender_modell_wunsch: str | None = None
        self._laufender_modell_grund: str | None = None
        # Block 649: Hinweistext, wenn die Zeile "#MODELL# name" einen
        # unbekannten Namen nannte (dann leer) - landet im Bericht (_fertig)
        # genauso wie ein spaeter async gemeldeter Fehlschlag des
        # Modellwechsels selbst (core/faden.py, bilanz["modell_hinweis"]).
        self._laufender_modell_hinweis: str = ""
        # Block 70, Teil A: die laeuft/-Datei (core/eingangsordner.py) eines
        # laufenden oder wartenden Auftrags aus dem Eingangsordner - None,
        # wenn der Auftrag ueber die Zwischenablage oder das Eingabefeld kam.
        # Erst wenn der Auftrag wirklich abgeschlossen ist (Bericht
        # geschrieben oder hochgeladen), verschiebt abschliessen() die Datei
        # nach erledigt/ - vorher gilt sie als nicht erledigt und wird nach
        # einem Absturz oder Projektwechsel wieder aufgenommen.
        self._eingang_code_datei: Path | None = None
        self._terminal_eingang_datei: Path | None = None
        self._bild_eingang_datei: Path | None = None
        # Bildanhaenge des gerade laufenden Auftrags - fuer den Fall, dass
        # ihn _fertig() wegen einer Kontingent-Pause fortsetzen muss.
        self._aktuelle_bilder: list[Path] = []
        # Kontingent-Pause (Max-Abo): None ausserhalb einer Pause. Haelt den
        # pausierten Auftrag (Text, Bilder, Bruecken-/Blocknummer) sowie die
        # zuletzt gemeldete Freigabezeit, bis _kontingent_fortsetzen() ihn
        # erneut startet (core/fenster.py, _fertig).
        self._kontingent_info: dict | None = None
        # Modellwechsel bei Kontingent: erschoepfte Modelle samt Rueckkehrzeit,
        # die in diesem Auftrag schon versuchten Modelle und die Hinweise
        # fuer den Bericht (modellwechsel.py).
        self._modell_erschoepft = modellwechsel.ErschoepftMerker()
        self._kontingent_versucht: set[str] = set()
        self._kontingent_wechsel_hinweise: list[str] = []
        self._kontingent_uhr = QTimer(self)
        self._kontingent_uhr.setSingleShot(True)
        self._kontingent_uhr.timeout.connect(self._kontingent_fortsetzen)
        self._terminal_block_nummer: int | None = None
        # Wahr, solange das Ausgabefeld einem laufenden #run#/#admin#-Befehl
        # gehoert. Ein gleichzeitig laufender Claude-Auftrag schreibt so lange
        # nicht mit hinein, sondern wartet in `_verlauf_puffer` - sonst waere
        # das eben geleerte Feld sofort wieder voll fremdem Text.
        self._terminal_anzeige_belegt = False
        self._verlauf_puffer: list[tuple[str, str]] = []
        # Waehrend `_verlauf_anhaengen` schreibt, wandert der Schreibzeiger und
        # loest `_absatz_ansagen` aus. Ohne diese Sperre laese die Stimme jeden
        # einlaufenden Absatz der Antwort mit vor.
        self._verlauf_waechst = False
        self.wechselt = False
        self.start_fenster = None
        self.nur_lesen = False
        # Block 662: kein Modellfeld mehr in der Oberflaeche - der Standard
        # ist immer Sonnet (core/modelle.py, VOREINSTELLUNG), unabhaengig von
        # einstellungen.json. Ein anderes Modell gilt nur fuer genau einen
        # Auftrag ueber die Zeile "#MODELL# name" (_modell_zeile_verarbeiten,
        # _auftrag_starten). Die Liste der waehlbaren Modelle kommt spaeter
        # von Claude Code selbst; bis dahin steht die Rueckfallliste im Feld.
        self.modell = MODELL_VOREINSTELLUNG
        self.modelle: list[dict] = list(MODELLE_RUECKFALL)
        # Block 70, Teil B: (aufgeloester Name, abweichend?, erwarteter Name)
        # der letzten Modell-Ansage - verhindert, dass ein erneuter Verbindungs-
        # aufbau mit unveraendertem Modell (z.B. nach einer Kontingent-Pause)
        # dieselbe Ansage wiederholt.
        self._modell_angesagt: tuple | None = None
        # Block 77, Punkt 1: haelt mit, wieviele der naechsten Meldungen aus
        # _modell_verbunden zu einem einmaligen Modellwechsel fuer genau
        # einen Auftrag gehoeren (Hinwechsel und Ruecklwechsel zum Standard,
        # siehe _auftrag_starten) - sie werden dort stumm gehalten, die eigene
        # Ansage ("Modell X für Block N.") uebernimmt _auftrag_starten selbst.
        self._modell_eigenauftrag_rest = 0
        # Block 77, Punkt 2: wieviele Auftraege aus Eingang/Bruecke/Leitstand
        # (also mit gesetzter eingang_datei, siehe _absenden) in Folge mit
        # einem Fehler endeten - ab 2 laeuft der naechste (dritte) mit Opus,
        # siehe _absenden und _fertig. Ein manuell abgeschickter Auftrag
        # (Zwischenablage/Eingabefeld) zaehlt nicht mit und setzt ihn auch
        # nicht zurueck.
        self._fehlschlaege_eingang_folge = 0
        # Block 77, Punkt 3: Sparmodus bei knappem Wochenkontingent -
        # solange an, laufen nur noch Auftraege mit der Zeile "Dringend: ja"
        # (siehe _absenden), alle anderen sammeln sich in
        # self._sparmodus_wartend statt in self._warteschlange und werden
        # erst eingereiht, wenn die Warnung endet (siehe _sparmodus_setzen).
        self._sparmodus_aktiv = False
        self._sparmodus_wartend: list[WARTESCHLANGEN_EINTRAG] = []
        # Block 36: je eine einmalige Ansage beim Ueberschreiten von 90 %
        # bzw. 95 % Wochenauslastung - zurueckgesetzt, sobald die Auslastung
        # wieder unter 90 % faellt (neue Woche), damit eine spaetere
        # Ueberschreitung erneut angesagt wird. Siehe
        # _kontingent_anzeige_aktualisieren().
        self._kontingent_warnung_90_gegeben = False
        self._kontingent_warnung_95_gegeben = False
        # Auftraege, die abgeschickt wurden, bevor der Arbeitsfaden stand.
        # Sie gehen nicht verloren, sondern laufen los, sobald er da ist.
        self._wartende_auftraege: list[tuple] = []
        # Warteschlange: Auftraege, die abgeschickt wurden, waehrend schon
        # einer lief. Sie werden der Reihe nach abgearbeitet, einer nach dem
        # anderen - nichts geht verloren, nichts blockiert. F4 leert sie. Das
        # dritte Tupelglied ist die Bruecken-auftrag_nummer (None ausser bei
        # einem #CODE#-Auftrag aus der Bruecke, core/bruecke.py), das vierte
        # die Blocknummer (core/bloecke.py, "Block N", None ohne Nummer), das
        # fuenfte die laeuft/-Datei aus dem Eingangsordner (core/
        # eingangsordner.py, Block 70 Teil A, None ausser bei einem Auftrag
        # von dort) - erst abschliessen() auf diese Datei macht den Auftrag
        # endgueltig erledigt, nicht schon das Einreihen hier. Das sechste und
        # siebte Glied sind Modellwunsch und -grund fuer genau diesen einen
        # Auftrag (Block 77, Punkt 1/2, core/bloecke.py "Modell: …" bzw.
        # Hochstufung nach Fehlschlaegen) - beide None ohne Wunsch. Das achte
        # und neunte Glied sind Quelle und Zeitpunkt der Annahme (Block 82,
        # siehe WARTESCHLANGEN_EINTRAG oben).
        self._warteschlange: list[WARTESCHLANGEN_EINTRAG] = []
        self._gespeicherte_warteschlange_laden()
        # Wahr, solange ein Auftrag beim Arbeitsfaden liegt. Nur daran
        # erkennt _absenden, ob der neue Auftrag warten muss.
        self._auftrag_laeuft = False
        # Wahr, solange ein vorgemerkter Auftrag aus einem anderen Projekt
        # nachgeholt wird. Nur so wird er nicht erneut als fremd erkannt.
        self._holt_vorgemerkten = False
        # Ausgangsschrift der Textfelder, gemerkt beim Aufbau. Strg+0 stellt sie
        # wieder her, falls doch einmal etwas an der Groesse gedreht hat.
        self._schrift_ausgang: list[tuple[QWidget, QFont]] = []

        # Beleg, welche Fassung der Datei wirklich laeuft. Ohne diese Zeile
        # laesst sich nicht unterscheiden, ob eine Aenderung fehlt oder nur
        # ein alter Prozess noch offen ist.
        quelle = Path(__file__).resolve()
        log.info(
            "Werkbank startet aus %s (geändert %s), _aus_zwischenablage vorhanden: %s",
            quelle,
            datetime.fromtimestamp(quelle.stat().st_mtime).strftime("%d.%m.%Y %H:%M:%S"),
            callable(getattr(self, "_aus_zwischenablage", None)),
        )

        self.setWindowTitle(f"{einzelstart.PROGRAMM} {VERSION}{einzelstart.VERSIONSZUSATZ} — Projekt: {projekt.name}")

        # Der Faden entsteht vor der Oberflaeche. Sonst kann eine Kachel oder
        # ein Kuerzel schon zuschlagen, waehrend es ihn noch nicht gibt.
        # Angelegt wird er hier, gestartet erst nach dem Aufbau.
        self.faden = SitzungsFaden(projekt, self.modell)
        self.faden.ereignis_da.connect(self._ereignis)
        self.faden.text_da.connect(self._text)
        self.faden.fertig_da.connect(self._fertig)
        self.faden.openrouter_start_da.connect(self._openrouter_claude_gestartet)
        self.faden.finished.connect(self._claude_faden_beendet)
        self.faden.frage_da.connect(self._frage)
        self.faden.bereit_da.connect(self._bereit)
        self.faden.verbrauch_da.connect(self._verbrauch)
        self.faden.modelle_da.connect(self._modelle_anbieten)
        self.faden.modell_verbunden_da.connect(self._modell_verbunden)

        self._aufbauen()
        self._leser_starten()
        self._tasten()

        # Ansage bei Mauszeiger fuer das ganze Fenster. Sie haengt an der
        # Anwendung und gilt darum auch fuer die Einstellungsseite. Ob
        # gesprochen wird, entscheidet der Schalter in den Einstellungen.
        self.zeigeransage = zeigeransage_einrichten(self.sprecher, einstellungen_lesen)
        if self.zeigeransage is None:
            log.error("Ansage bei Mauszeiger konnte nicht eingerichtet werden")

        # Schreibrecht von Anfang an sichtbar: Kachel und Kopfzeile nennen den
        # geltenden Zustand, nicht erst nach dem ersten Umschalten.
        self._zugriff_zeigen()
        # Rueckfrage-Ausnahmen (Internet, Loeschen im Projekt) von Anfang an
        # sichtbar - beide Schalter stehen ab Werk aus.
        self._sicherheitshinweis_aktualisieren()
        self.ausgabekopf.modell_zeigen("Kein Bauer aktiv")
        self._pauseknopf_anzeigen()
        self._warteschlange_zeigen()
        # "Trotzdem hier ausführen" gibt es erst, wenn eine Projektwarnung
        # einen Auftrag zurueckgehalten hat.
        self._vormerkung_zeigen(False)

        self.faden.start()
        self._wartende_absenden()

        # Der Waechter laeuft immer mit; ob er handelt, entscheidet bei jedem
        # Blick die Einstellung - so wirkt das Umschalten sofort.
        self.ablage_waechter = Zwischenablagewaechter(
            markierung_erkennen,
            lambda: einstellungen_lesen().get("ablage_waechter", True),
            self._ablage_auftrag,
            self,
        )
        self.ablage_waechter.starten()

        # Eingangsordner (core/eingangsordner.py, Vorhaben "Bruecke", Stufe
        # B1, siehe wissen/plan_bruecke.md): Auftraege, die als Datei statt
        # ueber die Zwischenablage hereinkommen - Zeitschaltung, von Hand,
        # spaeter die Bruecke zu claude.ai im Browser. Laeuft bei gesperrter
        # Sitzung genauso weiter wie der Arbeitsfaden selbst.
        # Block 63: Namen der fremden Projekte, fuer die zuletzt angesagt
        # wurde, dass Auftraege im Eingang warten - verhindert, dass dieselbe
        # Ansage bei jedem Blick des Waechters (alle paar Sekunden) wiederholt
        # wird. Nur bei Stillstand aktualisiert (siehe _eingang_fremde_melden);
        # laeuft gerade ein Auftrag, bleibt der alte Stand stehen, damit die
        # Ansage nachgeholt wird, sobald wieder Ruhe ist.
        self._eingang_fremde_angesagt: frozenset = frozenset()
        # Block 70, Teil C: der Rohname aus dem Feld "projekt" der aeltesten
        # wartenden Fremddatei, fuer die zuletzt "unbekanntes Projekt"
        # angesagt wurde - verhindert, dass dieselbe Ansage bei jedem Blick
        # wiederholt wird, solange sich daran nichts aendert.
        self._auto_projekt_unbekannt_angesagt: str | None = None
        self.eingang_waechter = Eingangswaechter(
            markierung_erkennen,
            lambda: not self._warteschlange_pausiert,
            lambda: self.projekt.name,
            self._eingang_auftrag,
            self,
            fremde_melden=self._eingang_fremde_melden,
        )

        # Block 70, Teil A: Auftraege aus dem Eingangsordner oder der Bruecke,
        # die beim letzten Mal nicht fertig wurden - sei es durch Absturz,
        # kompletten Neustart (Strg+F4) oder Projektwechsel (F9), der den
        # Faden und die Warteschlange dieses Fensters mitnimmt. Ihre Datei
        # liegt noch in core/eingangsordner.py, laeuft_ordner(), weil nur ein
        # echter Abschluss (abschliessen(), siehe _fertig/_terminal_fertig/
        # _bild_fertig) sie je nach erledigt/ verschiebt - verarbeiten()
        # selbst tut das nicht mehr.
        wieder_aufgenommen, befehle_verworfen, wegen_alter_uebersprungen = wieder_aufnehmen(
            markierung_erkennen, self.projekt.name, self._eingang_auftrag,
            bereits_erledigt=self._bericht_fuer_block_vorhanden,
            auslassen=self._gespeicherte_eingangsdateien)
        if wieder_aufgenommen:
            satz = (f"{wieder_aufgenommen} Aufträge wieder aufgenommen."
                     if wieder_aufgenommen > 1 else "Ein Auftrag wieder aufgenommen.")
            log.info("Beim Start wieder aufgenommen: %d Auftraege", wieder_aufgenommen)
            self._verlauf_anhaengen(satz, "hinweis")
            self.sprecher.sprich(satz, art="hinweis")
        if befehle_verworfen:
            # #RUN#/#ADMIN# werden beim Wiederaufnehmen nie automatisch
            # erneut angestossen (core/eingangsordner.py, wieder_aufnehmen) -
            # sie koennten schon gewirkt oder ein eigenes Programm gestartet
            # haben. Die Datei liegt jetzt in abgelehnt/, dort entscheidet man,
            # ob er sie erneut schickt.
            satz = (f"{befehle_verworfen} Befehle aus dem letzten Mal wurden NICHT "
                     "automatisch wiederholt, bitte bei Bedarf erneut senden."
                     if befehle_verworfen > 1 else
                     "Ein Befehl aus dem letzten Mal wurde NICHT automatisch wiederholt, "
                     "bitte bei Bedarf erneut senden.")
            log.info("Beim Start verworfen: %d #RUN#/#ADMIN#-Befehle", befehle_verworfen)
            self._verlauf_anhaengen(satz, "hinweis")
            self.sprecher.sprich(satz, art="hinweis")
        if wegen_alter_uebersprungen:
            # Block 70, Nachbesserung: core/eingangsordner.py wieder_aufnehmen()
            # hat eine oder mehrere Dateien als vermutlich schon erledigt
            # eingestuft (zu alt oder Bericht zur Blocknummer schon vorhanden)
            # und NICHT erneut angestossen - Begruendung steht im Log.
            satz = (f"{wegen_alter_uebersprungen} Aufträge aus dem letzten Mal wurden als "
                     "vermutlich schon erledigt übersprungen, nicht erneut gestartet."
                     if wegen_alter_uebersprungen > 1 else
                     "Ein Auftrag aus dem letzten Mal wurde als vermutlich schon erledigt "
                     "übersprungen, nicht erneut gestartet.")
            log.info("Beim Start übersprungen (vermutlich schon erledigt): %d Auftraege",
                     wegen_alter_uebersprungen)
            self._verlauf_anhaengen(satz, "hinweis")
            self.sprecher.sprich(satz, art="hinweis")

        self._naechsten_starten()
        self.eingang_waechter.starten()

        # Bruecke zu claude.ai im Browser (core/bruecke.py, Vorhaben
        # "Bruecke" Stufe B3): laeuft nur, solange der Schalter "bruecke_aktiv"
        # an ist (F12 -> Verhalten, Chip/Umschalt+F8). Ab Werk aus - dieser
        # Aufruf bringt Thread und Kopfzeile von Anfang an auf den
        # gemerkten Stand, auch wenn er aus einer frueheren Sitzung noch an war.
        self._bruecke_zustand_anwenden()

        # Leitstand (core/leitstand.py, Block 72): bringt Kachel und
        # Kopfzeile auf den Stand des Schalters "leitstand_aktiv", ohne beim
        # stillen Start selbst etwas anzusagen - reagiert erst nach dem
        # naechsten abgeschlossenen Auftrag.
        self._leitstand_zustand_anwenden()

        # Systemweite Hotkeys fuer den Screenshot (core/pausetaste.py):
        # Pause-Taste und, als zweite Belegung, Strg+Umschalt+B - beide
        # loesen denselben Ablauf wie #BILD# aus, egal welches Fenster
        # gerade vorn ist. Jede der beiden Tasten ist systemweit exklusiv:
        # haelt sie schon ein anderes Programm oder ein vergessenes altes
        # CWB-Fenster, schlaegt nur ihre Registrierung fehl, CWB bleibt
        # bedienbar, nur ohne diese eine Taste (status() in F12 -> Verhalten
        # zeigt, welche der beiden hier tatsaechlich wirkt). Standard AUS
        # (Schalter "pause_screenshot"): angemeldet wird nur, wenn er an ist -
        # sonst bleiben beide Tasten frei fuer das eigenstaendige Werkzeug
        # "Pausetaste" (siehe core/pausetaste.py).
        self._pausetaste = PausenTaste(QApplication.instance(), self._pause_ausgeloest)
        self._pausetaste_zustand_anwenden()

        # Der Fensterbeobachter merkt Ziele für manuelles Einfügen.
        zielfenster.beobachter_starten()

        # Wartet ein Auftrag auf genau dieses Projekt, laeuft er jetzt los.
        # Gehoert die Vormerkung zu einem anderen, verfaellt sie hier.
        QTimer.singleShot(0, self._vorgemerkten_holen)

        # Das Fenster ist sofort bedienbar, die Verbindung laeuft nebenher.
        self._status_zeigen("Verbinde mit Claude Code, Eingabe ist schon moeglich")
        self.eingabe.setEnabled(True)
        self.senden.setEnabled(True)

        self.eingabe.setFocus()

    # -- Aufbau -------------------------------------------------------------

    def _leisten_eintraege(self) -> list[tuple[str, str, object]]:
        """Alle Befehle mit ihrem Tastenkürzel. Grundlage der Hilfe (F1);
        die Kachelreihe zeigt nur die ständig gebrauchten daraus."""
        return [
            ("Strg+Eingabe", "Auftrag abschicken", self._absenden),
            ("F7", "Aus Zwischenablage abschicken", self._aus_zwischenablage),
            ("F8", "Not-Aus, Auftrag abbrechen", self._not_aus),
            ("Escape", "Ansage abbrechen", self.sprecher.schweig),
            ("F3", "Letzte Antwort vorlesen", self._antwort_vorlesen),
            ("F2", "Wo stehen wir", self._wo_stehen_wir),
            ("Strg+L", "Markiertes vorlesen", self._markiertes_vorlesen),
            ("Strg+K", "Ausgabe kopieren", self._verlauf_kopieren),
            ("Strg+0", "Schriftgröße zurücksetzen", self._schrift_zuruecksetzen),
            ("F10", "Nur lesen ein- oder ausschalten", self._nur_lesen_umschalten),
            ("Strg+Z", "Letzten Auftrag zurücknehmen", self._zuruecknehmen),
            ("Strg+B", "Bild anhängen", self._bild_waehlen),
            ("F5", "Zum Eingabefeld, nach Projektwarnung oder unvollständigem "
             "Block: trotzdem ausführen", self._f5),
            ("Strg+Umschalt+K", "Bericht-Text kopieren", self._bericht_erneut_kopieren),
            ("F6", "Nächster Bereich", self._naechster_bereich),
            ("Strg+F6", "Berichtordner öffnen", self._berichtordner_oeffnen),
            ("Strg+F7", "Bericht-Datei kopieren", self._berichtdatei_kopieren),
            ("F11", "Zum Verlauf", lambda: self._springe(self.verlauf, "Verlauf")),
            ("F1", "Hilfe mit allen Tastenkürzeln", self._hilfe),
            ("Strg+Q", "CWB beenden", self._beenden),
            ("Alt+E", "Zum Eingabefeld", self._zur_eingabe),
            ("Alt+A", "Auftrag abschicken", self._absenden),
            ("Alt+V", "Zum Verlauf", self._zum_verlauf),
            ("Alt+S", "Zur Statuszeile", self._zum_status),
            ("Alt+K", "Zu den Kacheln", self._zu_den_kacheln),
            ("F9", "Projekt wechseln", self._projekt_wechseln),
            ("F4", "Warteschlange leeren", self._warteschlange_leeren),
            ("Umschalt+F4", "Warteschlange einzeln verwalten", self._warteschlange_verwalten),
            ("Umschalt+F6", "Warteschlange pausieren oder weitermachen", self._pause_umschalten),
            ("Strg+F4", "Kompletter Neustart", self._neustart),
            *([("Strg+Umschalt+F4", "CWB-Version wechseln", lambda: _version_wechseln(self))]
              if sys.platform == "linux" else []),
            ("Strg+F12", "Rollen und Qualität", self._rollen_brett),
            ("F12", "Einstellungen", self._einstellungen_zeigen),
            ("Umschalt+F8", "Brücke ein- oder ausschalten", self._bruecke_umschalten),
            ("Umschalt+F9", "Leitstand ein- oder ausschalten", self._leitstand_umschalten),
        ]

    def _kachel_eintraege(self) -> list[tuple[str, str, str, str, object]]:
        """Die Kachelreihe unter dem Balken: nur ständig gebrauchte Befehle.
        Reihenfolge (symbol, beschriftung, taste, farbe, ziel). Die Farbnummer
        gehört dauerhaft zur Kachel, damit sie wiedererkennbar bleibt."""
        return [
            # "Abschicken" hat hier keine Kachel: dafuer gibt es den Pfeil
            # neben dem Eingabefeld und Strg+Eingabe.
            # "Aus Zwischenablage" hat keine Kachel mehr: der Waechter holt
            # markierte Auftraege von selbst. F7 bleibt als Notweg.
            ("⏹", "Not-Aus", "F8", "notaus", self._not_aus),
            ("✖", "Ansage abbrechen", "Escape", "2", self.sprecher.schweig),
            ("▶", "Letzte Antwort", "F3", "3", self._antwort_vorlesen),
            # Diese Kachel zeigt den Zustand an, nicht den Befehl: sie heisst
            # so, wie das Schreibrecht gerade steht.
            (ZUGRIFF_SYMBOL_SCHREIBEN, ZUGRIFF_KENNUNG, "F10",
             ZUGRIFF_FARBE_SCHREIBEN, self._nur_lesen_umschalten),
            # Steht nur da, solange ein Auftrag vorgemerkt ist; sonst
            # ausgeblendet (_vormerkung_zeigen).
            (TROTZDEM_SYMBOL, TROTZDEM_KENNUNG, "F5", TROTZDEM_FARBE,
             self._trotzdem_hier),
            ("⧉", "Bericht-Text kopieren", "Strg+Umschalt+K", "2", self._bericht_erneut_kopieren),
            ("📎", "Bericht-Datei kopieren", "Strg+F7", "3", self._berichtdatei_kopieren),
            ("📁", "Berichtordner öffnen", "Strg+F6", "1", self._berichtordner_oeffnen),
            ("⏏", "Warteschlange leeren", "F4", "8", self._warteschlange_leeren),
            ("⟳", "Neu starten", "Strg+F4", "5", self._neustart),
            ("⇄", "Projekt wechseln", "F9", "6", self._projekt_wechseln),
            ("⚙", "Einstellungen", "F12", "7", self._einstellungen_zeigen),
        ]

    def _kacheln_sichtbarkeit_anwenden(self) -> None:
        """Blendet die abschaltbaren Kacheln nach der gemerkten Auswahl ein
        oder aus (Einstellungen, Reiter Kacheln, Schlüssel "sichtbare_kacheln"
        in einstellungen.json). Not-Aus, Zugriffsplakette und "Trotzdem hier
        ausführen" bleiben davon unberührt, ebenso jedes Tastenkürzel."""
        sichtbare = einstellungen_lesen().get("sichtbare_kacheln")
        if not isinstance(sichtbare, list):
            sichtbare = KACHELN_VOREINSTELLUNG
        # Das Ein-/Ausblenden von Kacheln raeumt nur die Kachelreihe neu ein.
        # Die Fenstergroesse wird dabei nicht mehr gemessen und zurueckgesetzt
        # (das war die Quelle unnoetiger resizeEvent-Kaskaden) - die
        # Fenstergroesse aendert sich programmatisch nur noch beim Start
        # (fenster_geometrie_anwenden) und durch aktives Ziehen am Rahmen.
        for name in KACHELN_SCHALTBAR:
            try:
                self.kacheln.kachel_zeigen(name, name in sichtbare)
            except Exception as fehler:  # noqa: BLE001
                log.exception("Kachel-Sichtbarkeit nicht angewendet (%s): %s", name, fehler)

    def _aufbauen(self) -> None:
        mitte = QWidget()
        mitte.setObjectName("arbeitsflaeche")
        aufbau = QVBoxLayout(mitte)
        balken_zeile = QWidget()
        balken_zeile.setObjectName("balkenzeile")
        balken_quer = QHBoxLayout(balken_zeile)
        balken_quer.setContentsMargins(0, 0, 0, 0)

        self.balken = Aktivitaetsbalken()
        self.balken.setObjectName("balken")
        self.balken.setProperty("zustand", "bereit")
        self.balken.setAccessibleName("Aktivitätsanzeige")
        self._letzter_zustand = "bereit"
        balken_quer.addWidget(self.balken, 1)

        self.zeit_anzeige = QLabel("")
        self.zeit_anzeige.setObjectName("zeitanzeige")
        self.zeit_anzeige.setAccessibleName("Verstrichene Zeit")
        balken_quer.addWidget(self.zeit_anzeige)

        self.pauseknopf = QPushButton()
        self.pauseknopf.setAutoDefault(True)
        self.pauseknopf.setAccessibleName("Warteschlange pausieren")
        self.pauseknopf.setObjectName("warteschlangenpause")
        self.pauseknopf.clicked.connect(self._pause_umschalten)
        balken_quer.addWidget(self.pauseknopf)

        aufbau.addWidget(balken_zeile)

        # Kachelreihe direkt unter dem Balken. Sie teilt die Fensterbreite
        # gleichmaessig unter den Kacheln auf und waechst mit dem Fenster.
        self.kacheln = Kachelreihe(self._kachel_eintraege())
        aufbau.addWidget(self.kacheln)
        self._kacheln_sichtbarkeit_anwenden()

        self._auftrags_beginn: datetime | None = None
        self._auftrags_uhr = QTimer(self)
        self._auftrags_uhr.setInterval(1000)
        self._auftrags_uhr.timeout.connect(self._zeit_aktualisieren)

        # Eine einzige Kopfzeile ueber dem Ausgabefeld traegt alles, was zum
        # Stand der Arbeit gehoert (core/kopfzeile.py).
        self.ausgabekopf = _WerkbankAusgabekopf()
        self.ausgabekopf.lebenszeichen_rot.connect(lambda: self.sprecher.ton("wartet"))
        self.ausgabekopf.lebenszeichen_rot.connect(self._stille_zeigen)
        self.ausgabekopf.bruecke_umschalten_angefordert.connect(self._bruecke_chip_geklickt)
        self.ausgabekopf.leitstand_umschalten_angefordert.connect(self._leitstand_umschalten)
        aufbau.addWidget(self.ausgabekopf)
        self.ausgabekopf.installEventFilter(self)
        # Antippen/Anklicken der Warteanzeige oeffnet direkt "Warteschlange
        # verwalten" (Block 60) - derselbe Weg wie Umschalt+F4, nur ohne
        # Tastatur erreichbar.
        self.ausgabekopf.warteanzeige.geklickt.connect(self._warteschlange_verwalten)
        self.ausgabekopf.such_effizienz_angetippt.connect(self._such_effizienz_oeffnen)
        # Merkt sich Schriftart und -groesse, mit der die Kopfzeile zuletzt
        # ausgemessen wurde (siehe changeEvent): so wird bei Stil-Ereignissen
        # ohne echte Schriftaenderung nicht unnoetig neu gemessen.
        self._kopf_schrift_merker = None
        self.ausgabekopf.masse_festlegen()
        # Der Tageszaehler steht schon beim Start richtig da: er kommt aus
        # einstellungen.json und faengt nicht mit jedem Neustart neu an.
        self.ausgabekopf.tag_zeigen(tagesverbrauch_heute())
        # "Such-Effizienz" (Block C10) ebenso: der Verlauf steht schon aus
        # frueheren Auftraegen in einstellungen.json.
        self.ausgabekopf.such_effizienz_zeigen(such_effizienz_prozent())

        self.kopieren = QPushButton("⧉ Kopieren")
        self.kopieren.setObjectName("kopieren")
        self.kopieren.setAccessibleName("Ganze Ausgabe kopieren")
        self.kopieren.setToolTip("Ganze Ausgabe kopieren (Strg+K)")
        # Eingabetaste löst die Schaltfläche auch außerhalb eines Dialogs aus.
        self.kopieren.setAutoDefault(True)
        self.kopieren.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        self.kopieren.clicked.connect(self._verlauf_kopieren)
        self.ausgabekopf.kopieren_knopf_setzen(self.kopieren)
        self._hintergrund_einbauen()

        self.verlauf = QTextEdit()
        self.verlauf.setObjectName("verlauf")
        self.verlauf.setReadOnly(True)
        # Ohne Tastatur-Auswahl hat ein Nur-Lese-Feld keinen Cursor: Pfeiltasten
        # rollten nur, NVDA konnte nichts Zeile fuer Zeile lesen.
        self.verlauf.setTextInteractionFlags(
            Qt.TextSelectableByKeyboard | Qt.TextSelectableByMouse)
        self.verlauf.setTabChangesFocus(True)
        # Bei grosser Schrift gibt die Ausgabe Hoehe an die Chipreihen ab.
        self.verlauf.setMinimumHeight(76)
        self.verlauf.setAccessibleName("Verlauf")
        self.verlauf.setAccessibleDescription("Tastenkürzel Alt+V oder F11")
        self.verlauf.document().setDefaultStyleSheet(verlauf_stil_lesen())
        self.verlauf.cursorPositionChanged.connect(self._absatz_ansagen)
        self.ausgaberahmen = QFrame()
        self.ausgaberahmen.setObjectName("ausgaberahmen")
        rahmenaufbau = QVBoxLayout(self.ausgaberahmen)
        rahmenaufbau.setContentsMargins(0, 0, 0, 0)
        rahmenaufbau.addWidget(self.verlauf)
        aufbau.addWidget(self.ausgaberahmen, 12)
        self.ausgabekopf.arbeitsquelle_gewechselt.connect(self._ausgaberahmen_faerben)

        self._claude_kontingent_felder = []
        for _ in claude_limits.RESERVE_FENSTER:
            feld = QLabel()
            feld.setWordWrap(True)
            feld.setToolTip(claude_limits.RESERVE_HILFE)
            feld.setAccessibleDescription(claude_limits.RESERVE_HILFE)
            self._claude_kontingent_felder.append(feld)
            aufbau.addWidget(feld)

        self._codex_feld = QLabel()
        self._codex_feld.setWordWrap(True)
        aufbau.addWidget(self._codex_feld)
        self._openrouter_tagesfeld = QLabel()
        self._openrouter_tagesfeld.setWordWrap(True)
        for feld in (*self._claude_kontingent_felder, self._codex_feld, self._openrouter_tagesfeld):
            feld.setObjectName("verbrauchszeile")
        aufbau.addWidget(self._openrouter_tagesfeld)
        self._openrouter_tagesverbrauch_zeigen()

        eingabezeile = QWidget()
        eingabezeile.setObjectName("eingabezeile")
        eingabequer = QHBoxLayout(eingabezeile)
        eingabequer.setContentsMargins(0, 0, 0, 0)

        self.eingabe = QPlainTextEdit()
        self.eingabe.setObjectName("eingabe")
        self.eingabe.setAccessibleName("Auftrag eingeben")
        self.eingabe.setAccessibleDescription("Tastenkürzel Alt+E")
        # Tabulator verlaesst das Feld, statt einen Tabulatorschritt in den
        # Auftrag zu schreiben: sonst waere es eine Tastaturfalle.
        self.eingabe.setTabChangesFocus(True)
        eingabequer.addWidget(self.eingabe)

        self.senden = QPushButton("↑")
        self.senden.setObjectName("senden")
        self.senden.setAccessibleName("Auftrag abschicken")
        self.senden.setAccessibleDescription("Wie Strg und Eingabetaste, auch Alt+A")
        self.senden.setAutoDefault(True)
        # Senkrecht mitwachsend: der Knopf ist immer genau so hoch wie das
        # Eingabefeld daneben, auch wenn dessen Hoehe sich aendert.
        self.senden.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Expanding)
        self.senden.clicked.connect(self._absenden)
        eingabequer.addWidget(self.senden)

        # Bei großer Systemschrift zweizeilig, damit nichts quer rollt.
        knopftext = _KONTINGENT_ENTSPERRKNOPF.upper()
        if systemfaktor() > 1.5:
            knopftext = knopftext.replace(" ", "\n", 1)
        self.kontingent_entsperren = QPushButton(knopftext)
        self.kontingent_entsperren.setObjectName("kontingent_entsperren")
        self.kontingent_entsperren.setAutoDefault(True)
        self.kontingent_entsperren.setAccessibleName(_KONTINGENT_ENTSPERRKNOPF)
        self.kontingent_entsperren.clicked.connect(self._kontingent_sperre_aufheben)
        eingabequer.addWidget(self.kontingent_entsperren)

        # Ohne Streckung: das Eingabefeld bleibt flach (Hoehe aus stil.qss),
        # der ganze uebrige Platz geht an das Ausgabefeld.
        aufbau.addWidget(eingabezeile, 0)

        # Strg+Mausrad wuerde in Verlauf und Eingabefeld die Schrift zoomen und
        # die Groesse aus stil.qss dauerhaft ueberschreiben. Der Filter schluckt
        # das Ereignis, damit es gar nicht erst dazu kommt.
        for feld in (self.verlauf, self.eingabe):
            self._schrift_ausgang.append((feld, QFont(feld.font())))
            feld.installEventFilter(self)
            feld.viewport().installEventFilter(self)

        self.setCentralWidget(rollbereich_fuer(mitte))
        self.setMinimumSize(320, 240)
        self._tab_reihenfolge_festlegen()

    def _tab_reihenfolge_festlegen(self) -> list:
        """Wie im Bild von oben links nach unten rechts: Pause, Kacheln,
        Statuszeilen, Verlauf, Eingabe, Senden. Verborgene Widgets überspringt
        Qt von selbst; die Kette ist lückenlos."""
        kopf = self.ausgabekopf
        kette = [
            self.pauseknopf, *self.kacheln.kacheln,
            kopf.bruecke_anzeige, kopf.leitstand_anzeige,
            kopf.warteanzeige, self.hintergrundanzeige, self.kopieren,
            kopf.such_effizienz, self.verlauf,
            self.eingabe, self.senden, self.kontingent_entsperren,
        ]
        self._tab_kette = tab_reihenfolge_setzen(kette)
        return self._tab_kette

    def _kuerzel_merken(self, folge: str, ziel) -> None:
        """Schreibt nur die Logzeile, dass die Taste im Fenster angekommen ist.
        Das Ziel haengt als eigene Verbindung am selben Signal und wird nicht
        von hier aus aufgerufen."""
        log.info("Kürzel ausgelöst: %s → %s", folge, getattr(ziel, "__name__", ziel))

    def _tasten(self) -> None:
        kurz = [
            ("Ctrl+Return", self._absenden),
            ("Ctrl+Enter", self._absenden),
            ("Esc", self._escape),
            ("F1", self._hilfe),
            ("F2", self._wo_stehen_wir),
            ("F3", self._antwort_vorlesen),
            ("F5", self._f5),
            ("Ctrl+Shift+K", self._bericht_erneut_kopieren),
            ("F6", self._naechster_bereich),
            ("Ctrl+Q", self._beenden),
            ("Alt+E", self._zur_eingabe),
            ("Alt+A", self._absenden),
            ("Alt+V", self._zum_verlauf),
            ("Alt+S", self._zum_status),
            ("Alt+K", self._zu_den_kacheln),
            ("Ctrl+F6", self._berichtordner_oeffnen),
            ("Ctrl+F7", self._berichtdatei_kopieren),
            ("F11", lambda: self._springe(self.verlauf, "Verlauf")),
            ("F8", self._not_aus),
            ("F4", self._warteschlange_leeren),
            ("Shift+F4", self._warteschlange_verwalten),
            ("Shift+F6", self._pause_umschalten),
            ("Ctrl+F4", self._neustart),
            *([("Ctrl+Shift+F4", lambda: _version_wechseln(self))]
              if sys.platform == "linux" else []),
            ("F7", self._aus_zwischenablage),
            ("Ctrl+Z", self._zuruecknehmen),
            ("Ctrl+B", self._bild_waehlen),
            ("Ctrl+L", self._markiertes_vorlesen),
            ("Ctrl+K", self._verlauf_kopieren),
            ("Ctrl+0", self._schrift_zuruecksetzen),
            ("F10", self._nur_lesen_umschalten),
            ("F9", self._projekt_wechseln),
            ("F12", self._einstellungen_zeigen),
            ("Shift+F8", self._bruecke_umschalten),
            ("Shift+F9", self._leitstand_umschalten),
            ("Ctrl+F12", self._rollen_brett),
            ("Return", self._enter),
        ]
        # Alle Kuerzel gelten nur im eigenen Fenster, nicht in anderen.
        # Die Kuerzel werden in einer Liste behalten. Ohne eigene Verweise
        # haengen sie nur am Qt-Elternteil; die Liste macht sie zaehlbar und
        # ueberpruefbar.
        self.kuerzel: list[QShortcut] = []
        for folge, ziel in kurz:
            taste = QKeySequence(folge)
            if taste.isEmpty():
                log.error("Kürzel nicht lesbar, wird übergangen: %s", folge)
                continue
            kuerzel = QShortcut(taste, self)
            kuerzel.setContext(Qt.WindowShortcut)
            if folge == "Return":
                kuerzel.setAutoRepeat(False)
            # Zwei getrennte Verbindungen: erst die Logzeile, dann das Ziel
            # selbst - unmittelbar, ohne Zwischenschritt. So steht im Log der
            # echte Methodenname und kein Huellenname, und nichts kann eine
            # Ausnahme des Ziels unterwegs verschlucken.
            kuerzel.activated.connect(functools.partial(self._kuerzel_merken, folge, ziel))
            kuerzel.activated.connect(ziel)
            self.kuerzel.append(kuerzel)
            log.info(
                "Kürzel angelegt: %s (%s) → %s",
                folge, taste.toString(), getattr(ziel, "__name__", ziel),
            )
        log.info("Kürzel insgesamt angelegt: %d von %d", len(self.kuerzel), len(kurz))

    # -- Ansagen ------------------------------------------------------------

    def _zustand_zeigen(self, zustand: str) -> None:
        if zustand == self._letzter_zustand:
            return
        self._letzter_zustand = zustand
        self.balken.zustand_setzen(zustand)

    def _status_zeigen(self, text: str) -> None:
        """Setzt die Statusmeldung in der Kopfzeile."""
        self.ausgabekopf.status_zeigen(text)

    def _taetigkeit_zeigen(self, taetigkeit: str, pfad: str = "") -> None:
        """Setzt Taetigkeit und Dateiname im Aktivitaetsbalken."""
        self.balken.taetigkeit_zeigen(taetigkeit, pfad)

    def _auftrag_aktiv(self) -> bool:
        """Wahr, solange dieses Fenster irgendeinen Auftrag abarbeitet - einen
        Claude-Auftrag (#CODE#, self._auftrag_laeuft) oder einen Terminal-/
        Admin-Befehl bzw. Screenshot (#RUN#/#ADMIN#/#BILD#, eigene Faeden).
        Einzige Stelle, die der Herzschlag fuer core/waechter_anzeige.py
        (Modulende dieser Datei, _herzschlag_schreiben) befragt."""
        return bool(
            self._auftrag_laeuft
            or (self._terminal_faden is not None and self._terminal_faden.isRunning())
            or (self._bild_faden is not None and self._bild_faden.isRunning())
        )

    def _auftrag_kurz(self) -> str:
        """Kurze Bezeichnung des laufenden Auftrags fuer den Herzschlag -
        nur zur Anzeige/zum Nachsehen, nichts haengt an ihrem genauen Text."""
        if self._auftrag_laeuft:
            return self.balken.text.text() or "Claude-Auftrag"
        if self._terminal_faden is not None and self._terminal_faden.isRunning():
            return "Terminalbefehl"
        if self._bild_faden is not None and self._bild_faden.isRunning():
            return "Screenshot"
        return ""

    def _auftrag_lauf_beenden(self) -> None:
        self._auftrag_laeuft = False

    def _zugriff_zeigen(self) -> None:
        """Bringt Kachel und Kopfzeile auf den geltenden Zustand. Die Kachel
        nennt und faerbt ihn als einzige dauerhafte Anzeige; die Kopfzeile
        haengt den Zustand nur an die gesprochene Statusmeldung."""
        if self.nur_lesen:
            text, symbol, farbe = (
                ZUGRIFF_NUR_LESEN, ZUGRIFF_SYMBOL_NUR_LESEN, ZUGRIFF_FARBE_NUR_LESEN
            )
        else:
            text, symbol, farbe = (
                ZUGRIFF_SCHREIBEN, ZUGRIFF_SYMBOL_SCHREIBEN, ZUGRIFF_FARBE_SCHREIBEN
            )
        self.kacheln.kachel_beschriften(ZUGRIFF_KENNUNG, text, text, symbol)
        self.kacheln.kachel_faerben(ZUGRIFF_KENNUNG, farbe)
        self.ausgabekopf.nur_lesen_setzen(self.nur_lesen)

    def _sicherheitshinweis_aktualisieren(self) -> None:
        """Liest die drei Rueckfrage-Schalter aus den Einstellungen (Reiter
        Verhalten) und die Freigabenliste (Reiter Freigaben) und zeigt beides
        in der Kopfzeile an. Wird beim Start und nach jedem Schliessen der
        Einstellungsseite aufgerufen."""
        werte = einstellungen_lesen()
        self.ausgabekopf.sicherheitshinweis_setzen(
            bool(werte.get("internet_ohne_rueckfrage", False)),
            bool(werte.get("loeschen_ohne_rueckfrage", False)),
            bool(werte.get("installieren_ohne_rueckfrage", False)),
        )
        try:
            freigaben = [eintrag["name"] for eintrag in freigaben_lesen()]
        except Exception as fehler:  # noqa: BLE001
            log.exception("Freigabenliste nicht lesbar: %s", fehler)
            freigaben = []
        self.ausgabekopf.freigaben_zeigen(freigaben)

    def _nur_lesen_umschalten(self) -> None:
        """Schaltet den Nur-Lesen-Modus um: Schreiben und Loeschen wird
        abgelehnt, Lesen und Suchen bleiben erlaubt."""
        self.nur_lesen = not self.nur_lesen
        try:
            self.faden.nur_lesen_setzen(self.nur_lesen)
        except Exception as fehler:  # noqa: BLE001
            log.exception("Nur-Lesen-Modus nicht weitergereicht: %s", fehler)
        self._zugriff_zeigen()
        log.info("Schreibrecht: %s", ZUGRIFF_NUR_LESEN if self.nur_lesen
                 else ZUGRIFF_SCHREIBEN)
        self.sprecher.sprich(
            ZUGRIFF_SATZ_NUR_LESEN if self.nur_lesen else ZUGRIFF_SATZ_SCHREIBEN
        )

    def _zeit_aktualisieren(self) -> None:
        if self._auftrags_beginn is None:
            return
        sekunden = int((datetime.now() - self._auftrags_beginn).total_seconds())
        self.zeit_anzeige.setText(f"{sekunden} s")
        # Der Name bleibt fest; der Wert steht in der Beschreibung. Ohne
        # Ereignis, sonst meldete der Screenreader jede Sekunde neu.
        self.zeit_anzeige.setAccessibleDescription(f"{sekunden} Sekunden")

    def _springe(self, feld, name: str) -> None:
        # Den Fokus liest der Screenreader selbst.
        feld.setFocus(Qt.ShortcutFocusReason)

    def hilfe_zeilen(self) -> list[str]:
        return [f"CWB, Version {VERSION}."] + [
            f"{taste}: {beschriftung}." for taste, beschriftung, _ in self._leisten_eintraege()
        ] + hilfe.ALLGEMEIN + hilfe.EINSTELLUNGEN + hilfe.DIALOGE

    @slot_geschuetzt
    def _hilfe(self) -> None:
        dialog = hilfe.HilfeFenster(self.hilfe_zeilen(), self)
        with fokus_zurueck():
            dialog.exec()
        dialog.deleteLater()

    def _bereiche(self) -> list[list]:
        kopf = self.ausgabekopf
        return [
            [self.eingabe, self.senden],
            [self.verlauf, self.kopieren],
            [kopf.bruecke_anzeige, kopf.leitstand_anzeige, kopf.warteanzeige,
             self.hintergrundanzeige, kopf.such_effizienz, self.pauseknopf,
             self.kontingent_entsperren],
            list(self.kacheln.kacheln),
        ]

    def _naechster_bereich(self) -> None:
        bereich_wechseln(self, self._bereiche())

    def _zur_eingabe(self) -> None:
        self._springe(self.eingabe, "Eingabe")

    def _zum_verlauf(self) -> None:
        self._springe(self.verlauf, "Verlauf")

    def _zum_status(self) -> None:
        erstes_fokussieren(self, self._bereiche()[2])

    def _zu_den_kacheln(self) -> None:
        erstes_fokussieren(self, self._bereiche()[3])

    @slot_geschuetzt
    def _beenden(self) -> None:
        if self._auftrag_aktiv():
            frage = BrueckeAusFrage(
                self, "Ein Auftrag läuft noch. CWB trotzdem beenden?",
                "Nein, weiterarbeiten", "Ja, beenden", "CWB beenden?")
            with fokus_zurueck():
                antwort = frage.exec()
            frage.deleteLater()
            if antwort != QDialog.Accepted:
                return
        self.close()

    def _einstellungen_zeigen(self) -> None:
        """F12: die Einstellungsseite mit Tönen, Verhalten und Skills
        (core/einstellungen.py). Jede Änderung wirkt sofort."""
        try:
            fenster = EinstellungenFenster(
                self,
                self.sprecher,
                einstellungen_lesen,
                einstellungen_schreiben,
                self.projekt.pfad,
                pausetaste_status=self._pausetaste.status(),
            )
        except Exception as fehler:  # noqa: BLE001
            log.exception("Einstellungen nicht geöffnet: %s", fehler)
            self.sprecher.sprich("Einstellungen konnten nicht geöffnet werden.",
                                 art="fehler")
            return
        self.sprecher.sprich("Einstellungen.")
        bruecke_vorher = bruecke_aktiv_lesen(einstellungen_lesen())
        with fokus_zurueck():
            fenster.exec()
        # Neuer Verlaufstext folgt dem Kontrast-Schalter.
        self.verlauf.document().setDefaultStyleSheet(verlauf_stil_lesen())
        self._kontingent_zeigen()
        _revolver.konfigurieren(einstellungen_lesen())
        self._revolver_status_zeigen()
        self._sicherheitshinweis_aktualisieren()
        self._kacheln_sichtbarkeit_anwenden()
        self._bruecke_nach_einstellungen(bruecke_vorher)
        self._pausetaste_zustand_anwenden()

    @slot_geschuetzt
    def _such_effizienz_oeffnen(self) -> None:
        dialog = SuchEffizienzFenster(such_effizienz_details(), self)
        with fokus_zurueck():
            dialog.exec()
        dialog.deleteLater()

    def _wo_stehen_wir(self) -> None:
        # Block 82: "Läuft: ..."/"Wartet: ..." gehoert zu fenster.py (mehrere
        # Warteschlangen, Eingangsordner), nicht zu Sitzung.stand() - darum
        # hier angehaengt statt dort eingebaut.
        if self.faden.sitzung:
            satz = self.faden.sitzung.stand()
        else:
            satz = "Noch nicht verbunden."
        self.sprecher.sprich(f"{satz} {self._statusleiste_satz()}", art="immer")

    def _antwort_vorlesen(self) -> None:
        self.sprecher.sprich(self.letzte_antwort or "Keine Antwort vorhanden.",
                             art="immer")

    def _markiertes_vorlesen(self) -> None:
        for feld in (self.verlauf, self.eingabe):
            markiert = feld.textCursor().selectedText().replace("\u2029", " ")
            if markiert.strip():
                self.sprecher.sprich(markiert, art="immer")
                return
        self.sprecher.sprich("Nichts markiert.", art="immer")

    def _schrift_zuruecksetzen(self) -> None:
        """Strg+0: Setzt die Schrift aller Textfelder auf den Ausgangswert aus
        stil.qss zurueck, egal was vorher an der Groesse gedreht wurde."""
        try:
            for feld, schrift in self._schrift_ausgang:
                feld.setFont(QFont(schrift))
                feld.style().unpolish(feld)
                feld.style().polish(feld)
                feld.update()
            stil_erneuern(self.width(), self.height())
        except Exception as fehler:  # noqa: BLE001
            log.exception("Schriftgröße nicht zurückgesetzt: %s", fehler)
            self.sprecher.sprich("Schriftgröße konnte nicht zurückgesetzt werden.",
                                 art="fehler")
            return
        self.sprecher.sprich("Schriftgröße zurückgesetzt.")

    def _verlauf_kopieren(self) -> None:
        text = self.verlauf.toPlainText()
        if not text.strip():
            self.sprecher.sprich("Ausgabefenster ist leer.")
            return
        QGuiApplication.clipboard().setText(text)
        self.sprecher.sprich("Ausgabe kopiert.")

    def _absatz_ansagen(self) -> None:
        """Liest den Absatz vor, auf den der Nutzer im Ausgabefeld springt.

        Nur bei eigener Bewegung: waehrend einlaufender Text angehaengt wird,
        wandert der Zeiger von allein - dann bleibt es still, sonst wuerde die
        Antwort doch wieder automatisch vorgelesen."""
        if self._verlauf_waechst or not self.verlauf.hasFocus():
            return
        zeile = self.verlauf.textCursor().block().text().strip()
        if zeile:
            self.sprecher.sprich(zeile)

    def _escape(self) -> None:
        # Laeuft noch eine Ansage, bricht der erste Druck nur sie ab - sonst
        # wuerde er ungewollt zugleich eine offene Rueckfrage mit Nein
        # beantworten, noch bevor die Rueckfrage ueberhaupt zu Ende gesprochen ist.
        if self.frage_offen and not self.sprecher.spricht():
            self._frage_beantworten(False)
            return
        if self._pending_block is not None and not self.sprecher.spricht():
            self._block_verwerfen()
            return
        self.sprecher.schweig()

    def _enter(self) -> None:
        # Auf Bedienelementen greift dieses Kürzel nicht (core/eingabetaste.py).
        if self.frage_offen:
            self._frage_beantworten(True)

    # -- Rückfrage ----------------------------------------------------------

    @slot_geschuetzt
    def _frage(self, satz: str, kurz_satz: str) -> None:
        self.ausgabekopf.lebenszeichen_melden("Claude")
        self.frage_offen = True
        self._zustand_zeigen("wartet")
        self._status_zeigen(f"Rückfrage: {satz}   Eingabe = ja, Escape = nein")
        self._verlauf_anhaengen(
            f"{satz}\nEingabe = ja, Escape = nein", "frage"
        )
        # Gesprochen wird ausschliesslich der fertig gekuerzte kurz_satz aus
        # sitzung.py (Anlass ohne Befehl oder Pfad, hoechstens ein kurzer
        # Satz). Der volle Wortlaut steht in Statuszeile und Ausgabefeld.
        self.sprecher.melde("wartet", kurz_satz, sprechen=True, art="frage")

    @slot_geschuetzt
    def _aktionsfreigabe_fragen(self, aktion: str, modell: str, antwort) -> None:
        if (self._schliesst or self.nur_lesen or self._bauer_faden is None
                or self._bauer_faden.ist_abgebrochen()):
            antwort(False)
            return
        self._pending_aktionsfreigabe = antwort
        self._frage(f"{modell} möchte {aktion} in {self.projekt.name} ausführen.",
                    f"Aktion {aktion} freigeben?")

    @slot_geschuetzt
    def _frage_beantworten(self, ja: bool) -> None:
        if (ja and self._pending_terminal is not None
                and getattr(self, "_warteschlange_pausiert", False) is True):
            self.sprecher.sprich("Warteschlange pausiert. Bitte nach dem Weitermachen bestätigen.",
                                 art="immer")
            return
        self.frage_offen = False
        self._verlauf_anhaengen("Freigegeben." if ja else "Abgelehnt.", "hinweis")
        self._status_zeigen("Freigegeben." if ja else "Abgelehnt.")
        self.sprecher.sprich("Ja." if ja else "Nein.")
        if self._pending_terminal is not None:
            wartend, self._pending_terminal = self._pending_terminal, None
            if ja:
                self._terminal_starten(wartend["befehl"], wartend["admin"],
                                        bruecke_nummer=wartend.get("bruecke_nummer"),
                                        eingang_datei=wartend.get("eingang_datei"),
                                        block_nummer=wartend.get("block_nummer"),
                                        quelle=wartend.get("quelle", ""),
                                        hintergrundtext=wartend.get("hintergrundtext", ""))
            elif wartend.get("eingang_datei") is not None:
                verwerfen(wartend["eingang_datei"], "Rückfrage mit Nein beantwortet")
            return
        antwort = getattr(self, "_pending_aktionsfreigabe", None)
        if antwort is not None:
            self._pending_aktionsfreigabe = None
            self._zustand_zeigen("arbeitet")
            antwort(ja and not self.nur_lesen)
            return
        self.faden.frage_beantworten(ja)

    # -- Terminal (#run# und #admin#) ---------------------------------------

    def _terminal_markierung(self, art: str, befehl: str, *,
                              bruecke_nummer: int | None = None,
                              eingang_datei: Path | None = None,
                              block_nummer: int | None = None,
                              quelle: str = "Eingabe") -> None:
        """Verarbeitet einen #run#- oder #admin#-Auftrag. Laeuft nie ueber
        Claude Code: kein Modellaufruf, kein Tokenverbrauch. Ordnergrenze,
        verbotene Befehle und Sperrliste aus core/sicherheit.py gelten
        unveraendert; #admin# fragt mit dem vollen Befehl zurueck, bevor er
        mit erhoehten Rechten laeuft - aber nur, wenn der Schalter
        rueckfrage_bei_befehl an ist. `bruecke_nummer` kommt nur aus der
        Bruecke (core/bruecke.py) und wird bis zum Abschluss mitgefuehrt,
        auch ueber eine Rueckfrage hinweg (siehe _pending_terminal).
        `block_nummer`/`quelle` (Block 82) dienen nur der Anzeige ("Läuft: ...",
        core/fenster.py _laeuft_kennung) und werden ebenso durch eine
        Rueckfrage hindurch mitgefuehrt."""
        if getattr(self, "_warteschlange_pausiert", False) is True:
            self._lokalen_auftrag_zurueckstellen(art, befehl, block_nummer)
            return
        hintergrundtext = befehl if art == "run" else ""
        if hintergrundtext:
            befehl, _ = auftrag_aufteilen(befehl)
        befehl = befehl.strip()
        if not befehl:
            self.sprecher.sprich("Nach der Markierung steht kein Befehl.", art="fehler")
            if eingang_datei is not None:
                verwerfen(eingang_datei, "Nach der Markierung stand kein Befehl")
            return
        admin = art == "admin"
        wache = Wache(self.projekt)
        wache.nur_lesen = self.nur_lesen
        urteil = wache.darf_befehl(befehl)
        if urteil.verboten:
            satz = urteil.ansage()
            log.warning("Terminalbefehl abgelehnt: %s", befehl)
            self._verlauf_anhaengen(satz, "terminal")
            self._status_zeigen(satz)
            self.sprecher.sprich(kurzfassen(satz), art="fehler")
            if eingang_datei is not None:
                verwerfen(eingang_datei, satz)
            return
        rueckfrage_an = schutzwert("rueckfrage_bei_befehl")
        if (admin or urteil.stufe is Stufe.RUECKFRAGE) and rueckfrage_an:
            grund = "Admin-Befehl mit erhöhten Rechten" if admin else urteil.begruendung
            satz = f"{grund}: {befehl}. Fortfahren?"
            kurz_satz = f"{grund}. Fortfahren?"
            self._pending_terminal = {"befehl": befehl, "admin": admin,
                                       "bruecke_nummer": bruecke_nummer,
                                       "eingang_datei": eingang_datei,
                                       "block_nummer": block_nummer, "quelle": quelle,
                                       "hintergrundtext": hintergrundtext}
            self._frage(satz, kurz_satz)
            return
        self._terminal_starten(befehl, admin, bruecke_nummer=bruecke_nummer,
                                eingang_datei=eingang_datei, block_nummer=block_nummer,
                                quelle=quelle, hintergrundtext=hintergrundtext)

    def _terminal_starten(self, befehl: str, admin: bool, *,
                           bruecke_nummer: int | None = None,
                           eingang_datei: Path | None = None,
                           block_nummer: int | None = None,
                           quelle: str = "Eingabe", hintergrundtext: str = "") -> None:
        if self._terminal_faden is not None and self._terminal_faden.isRunning():
            self.sprecher.sprich("Es läuft schon ein Terminalbefehl.", art="fehler")
            if eingang_datei is not None:
                verwerfen(eingang_datei, "Terminal war beim Start belegt")
            return
        self._terminal_bruecke_nummer = bruecke_nummer
        self._terminal_block_nummer = block_nummer
        self._terminal_eingang_datei = eingang_datei
        # Block 82: Kennung fuer "Läuft: ..." - siehe Docstring von
        # self._laufender_block_nummer in __init__.
        self._laufender_block_nummer = block_nummer
        self._laufender_quelle = quelle
        self._laufender_zeit = datetime.now()
        self._statusleiste_aktualisieren()
        art = "admin" if admin else "run"
        satz = "Admin-Befehl läuft…" if admin else "Terminalbefehl läuft…"
        log.info("Terminalbefehl gestartet (%s): %s", art, befehl)
        # Diese Methode ist der einzige Weg, auf dem ein Terminalbefehl
        # losgeht - egal ob #run# oder #admin#, aus dem Eingabefeld, aus der
        # Zwischenablage, vom Waechter, nach einer Rueckfrage oder aus einer
        # Vormerkung. Darum steht das Leeren genau hier und nirgends sonst.
        self._ausgabe_leeren(f"Terminalbefehl ({art})")
        self._terminal_anzeige_belegt = True
        self._verlauf_anhaengen(befehl, "terminal")
        self._status_zeigen(satz)
        self.sprecher.sprich(satz, art="meldung")  # stumm: Zwischenmeldung
        self._terminal_faden = TerminalFaden(art, befehl, self.projekt.pfad, self)
        self._terminal_faden.auftragsnummer = (
            bruecke_nummer if bruecke_nummer is not None
            else block_nummer if block_nummer is not None else "lokal"
        )
        self._terminal_faden.hintergrund_verwalten = True
        self._terminal_faden.hintergrundtext = hintergrundtext
        self._terminal_faden.fertig_da.connect(self._terminal_fertig)
        self._terminal_faden.teil_da.connect(self._terminal_teil)
        self._terminal_faden.admin_wartet_auf_uac.connect(self._admin_uac_hinweis)
        self.balken.auftrag_begonnen("terminal", block_nummer, bruecke_nummer)
        self._terminal_faden.start()

    @slot_geschuetzt
    def _admin_uac_hinweis(self) -> None:
        """Ertoent, kurz bevor Windows den UAC-Dialog fuer den erhoehten
        Admin-Worker zeigt - macht hoerbar, dass jetzt eine Reaktion noetig
        ist, statt dass CWB scheinbar haengt."""
        self.sprecher.ton("wartet")
        self.sprecher.sprich("Bitte Rechteanforderung von Windows bestätigen.", art="meldung")

    @slot_geschuetzt
    def _terminal_teil(self, zeile: str) -> None:
        """Nur bei #run#: eine Ausgabezeile, waehrend der Befehl noch laeuft.
        #admin# laeuft im erhoehten Worker-Prozess ohne verbundene Rohre und
        meldet sich erst am Ende ueber _terminal_fertig."""
        zeile = zeile.rstrip("\n")
        if zeile:
            self._verlauf_anhaengen(zeile, "terminal")

    @slot_geschuetzt
    def _terminal_fertig(self, ergebnis) -> None:
        # Block 82: "Läuft: ..." zeigt wieder "–", sobald self._terminal_faden
        # nicht mehr laeuft (_laeuft_kennung prueft das zuerst).
        self._statusleiste_aktualisieren()
        bruecke_nummer, self._terminal_bruecke_nummer = self._terminal_bruecke_nummer, None
        block_nummer, self._terminal_block_nummer = self._terminal_block_nummer, None
        # Block 70, Teil A: der Befehl ist jetzt wirklich fertig (Erfolg oder
        # Fehler) - erst jetzt gilt sein Eingangsordner-Auftrag als erledigt.
        eingang_datei, self._terminal_eingang_datei = self._terminal_eingang_datei, None
        hintergrund_beendet = getattr(ergebnis, "hintergrund_beendet", "")
        if eingang_datei is not None:
            abschliessen(eingang_datei)
        # Das Ausgabefeld ist ab hier wieder frei: der Befehl ist fertig, das
        # Ergebnis kommt gleich hinein - danach darf auch Zurueckgehaltenes
        # aus einem parallel laufenden Auftrag nachruecken.
        self._terminal_anzeige_belegt = False
        befehl_lief = self._terminal_faden.befehl if self._terminal_faden else ""
        neutral = ""
        if not (ergebnis.erfolg or ergebnis.abgebrochen or ergebnis.fehler):
            neutral = suchstatus(befehl_lief, ergebnis.code, ergebnis.ausgabe)
        erfolg = ergebnis.erfolg or bool(neutral)
        text = ergebnis.ausgabe or ergebnis.fehler or neutral or "(keine Ausgabe)"
        if hintergrund_beendet:
            text += f"\n\nHinweis: {hintergrund_beendet}"
        kopf = f"Terminalausgabe ({neutral})" if neutral else "Terminalausgabe"
        if ergebnis.abgebrochen:
            kopf = "Terminalausgabe (abgebrochen)"
        elif not erfolg:
            kopf = f"Terminalausgabe (Fehler, Code {ergebnis.code})"
        log.info("Terminalbefehl beendet, Erfolg=%s, Code=%s", erfolg, ergebnis.code)
        self._verlauf_anhaengen(f"{kopf}:\n{text}", "terminal")
        if ergebnis.abgebrochen:
            satz = "Terminalbefehl abgebrochen."
        elif erfolg:
            satz = f"{neutral.capitalize()}." if neutral else "Terminalbefehl fertig."
        else:
            satz = "Fehler: Terminalbefehl fehlgeschlagen."
        marker_treffer = next(
            (m for m in BEFEHLE_OHNE_TEXT_RUECKSPIELUNG if m in befehl_lief), None
        )
        bild_bleibt = erfolg and marker_treffer is not None
        if marker_treffer and not ergebnis.erfolg:
            log.info(
                "Text-Rueckspielung NICHT uebersprungen: Marker '%s' im Befehl gefunden, "
                "aber Befehl fehlgeschlagen (Code %s): %s",
                marker_treffer, ergebnis.code, befehl_lief,
            )
        elif bild_bleibt:
            log.info(
                "Text-Rueckspielung uebersprungen: Marker '%s' im Befehl gefunden: %s",
                marker_treffer, befehl_lief,
            )
        else:
            log.info(
                "Text-Rueckspielung normal ausgefuehrt: kein Marker aus "
                "BEFEHLE_OHNE_TEXT_RUECKSPIELUNG im Befehl gefunden: %s",
                befehl_lief,
            )
        if bruecke_nummer is not None:
            self._bruecke_bericht_hochladen(bruecke_nummer, text)
            satz += " Auch an Brücke hochgeladen."
        if bild_bleibt:
            satz += " Bild liegt in der Zwischenablage."
        zustand = "abgebrochen" if ergebnis.abgebrochen else "fertig" if erfolg else "FEHLER"
        self.balken.auftrag_beendet("terminal", ZUSTAND_TAETIGKEIT[zustand.lower()])
        if zustand == "fertig" and hintergrund_beendet:
            zustand = "fertig mit Hinweis"
            satz += f" Hinweis: {hintergrund_beendet}"
        _fertigmeldung_starten(self, block_nummer, bruecke_nummer, zustand,
                               None if bild_bleibt and not hintergrund_beendet else text)
        self._status_zeigen(satz)
        # Abschluss eines #run#/#admin#-Auftrags - die eine Ansage am Ende.
        self.sprecher.sprich(satz, art="fehler" if zustand == "FEHLER" else "fertig")
        self._verlauf_nachtragen()

    # -- Bild (#BILD#) --------------------------------------------------------

    def _pausetaste_zustand_anwenden(self) -> None:
        """Bringt die beiden systemweiten Screenshot-Hotkeys (core/pausetaste.py)
        auf den Stand des Schalters "pause_screenshot" (einstellungen.json).
        Aufgerufen beim Start und nach jedem Schliessen der Einstellungen
        (F12), genau wie `_bruecke_zustand_anwenden`. Ist der Schalter aus,
        wird gar nicht erst angemeldet - keine Ansage, kein Fehler im Log,
        die Tasten bleiben frei fuer das eigenstaendige Werkzeug
        "Pausetaste"."""
        an = bool(einstellungen_lesen().get("pause_screenshot", False))
        registriert = any(self._pausetaste.status().values())
        if an and not registriert:
            if not self._pausetaste.registrieren():
                self.sprecher.sprich(
                    "Weder Pause-Taste noch Strg+Umschalt+B für den Screenshot "
                    "konnten eingerichtet werden, vermutlich von einem anderen "
                    "Programm oder einem anderen CWB-Fenster belegt.",
                    art="fehler",
                )
            else:
                fehlende = [name for name, an2 in self._pausetaste.status().items()
                            if not an2]
                if fehlende:
                    self.sprecher.sprich(
                        f"{' und '.join(fehlende)} für den Screenshot konnte nicht "
                        "eingerichtet werden, vermutlich von einem anderen Programm "
                        "oder einem anderen CWB-Fenster belegt.",
                        art="fehler",
                    )
        elif not an and registriert:
            self._pausetaste.abmelden()

    @slot_geschuetzt
    def _pause_ausgeloest(self) -> None:
        """Aufgerufen von einem der beiden systemweiten Screenshot-Hotkeys
        (Pause-Taste oder Strg+Umschalt+B, core/pausetaste.py), egal welches
        Fenster gerade vorn ist. Ruft exakt denselben Ablauf wie ein
        #BILD#-Auftrag auf - keine zweite Logik. Ist die Einstellung
        "Pause-Taste holt Screenshot" (F12 → Verhalten) aus, bleiben beide
        Tasten wirkungslos; geprueft wird das bei jedem Tastendruck neu,
        damit ein Umschalten sofort wirkt. Seit Block 657 Standard AUS: das
        eigenstaendige Werkzeug "Pausetaste"
        (~/.cwb-werkzeuge/pausetaste) uebernimmt die
        Taste, dieser Weg hier funktionierte nur einmal pro CWB-Lauf
        zuverlaessig."""
        if not einstellungen_lesen().get("pause_screenshot", False):
            return
        log.info("Screenshot-Hotkey ausgeloest")
        self._bild_markierung()

    def _bild_markierung(self, *, bruecke_nummer: int | None = None,
                          eingang_datei: Path | None = None,
                          block_nummer: int | None = None,
                          quelle: str = "Eingabe") -> None:
        """Verarbeitet einen #BILD#-Auftrag: die Markierung allein genuegt,
        es gehoert kein Befehlstext dahinter. Laeuft nie ueber Claude Code
        und nie ueber das Terminal - kein Ausgabefeld wird belegt, keine
        Zwischenablage mit Text ueberschrieben, kein Ergebnis in ein fremdes
        Fenster zurueckgespielt. Danach steht nur ein Dateiverweis auf den
        Screenshot in der Zwischenablage (core/android_screenshot.py).
        `bruecke_nummer` kommt nur aus der Bruecke (core/bruecke.py) - die
        Bilddatei selbst laesst sich darueber nicht hochladen (die Brücke
        kennt nur Text), darum bekommt sie dort nur eine kurze Textmeldung.
        `block_nummer`/`quelle` (Block 82) dienen nur der Anzeige
        ("Läuft: ...", core/fenster.py _laeuft_kennung); ohne expliziten
        Aufrufer (Pause-Taste) gilt "Eingabe"."""
        if getattr(self, "_warteschlange_pausiert", False) is True:
            self._lokalen_auftrag_zurueckstellen("bild", "", block_nummer)
            return
        if self._bild_faden is not None and self._bild_faden.isRunning():
            self.sprecher.sprich("Es läuft schon ein Screenshot-Auftrag.", art="fehler")
            if eingang_datei is not None:
                verwerfen(eingang_datei, "Screenshot-Weg war beim Start belegt")
            return
        self._bild_bruecke_nummer = bruecke_nummer
        self._bild_eingang_datei = eingang_datei
        self._laufender_block_nummer = block_nummer
        self._laufender_quelle = quelle
        self._laufender_zeit = datetime.now()
        self._statusleiste_aktualisieren()
        log.info("Bild-Auftrag gestartet (#BILD#)")
        self._status_zeigen("Screenshot wird geholt…")
        self.sprecher.sprich("Screenshot wird geholt…", art="meldung")  # stumm: Zwischenmeldung
        self._bild_faden = BildFaden(self.projekt.pfad, self)
        self._bild_faden.fertig_da.connect(self._bild_fertig)
        self.balken.auftrag_begonnen("bild", block_nummer, bruecke_nummer)
        self._bild_faden.start()

    @slot_geschuetzt
    def _bild_fertig(self, ergebnis) -> None:
        # Block 82: "Läuft: ..." zeigt wieder "–", sobald self._bild_faden
        # nicht mehr laeuft (_laeuft_kennung prueft das zuerst).
        self._statusleiste_aktualisieren()
        # Gehoerte der Auftrag zur Bruecke (core/bruecke.py): die Bilddatei
        # selbst kann dorthin nicht hochgeladen werden (nur Text), darum nur
        # eine kurze Textmeldung - der lokale Ablauf (Zwischenablage, Ansage)
        # bleibt unveraendert, ein blinder Nutzer am PC profitiert ja genauso.
        bruecke_nummer, self._bild_bruecke_nummer = self._bild_bruecke_nummer, None
        self.balken.auftrag_beendet("bild", "fertig" if ergebnis.erfolg else "Fehler")
        # Block 70, Teil A: der Screenshot-Auftrag ist jetzt wirklich fertig
        # (Erfolg oder Fehler) - erst jetzt gilt sein Eingangsordner-Auftrag
        # als erledigt.
        eingang_datei, self._bild_eingang_datei = self._bild_eingang_datei, None
        if eingang_datei is not None:
            abschliessen(eingang_datei)
        if ergebnis.erfolg:
            log.info(
                "Screenshot bereit: %s (%dx%d)", ergebnis.pfad, ergebnis.breite, ergebnis.hoehe
            )
            # Dateiverweis erst hier in die Zwischenablage legen: dieser Slot
            # laeuft auf dem GUI-Thread (fertig_da-Signal), waehrend der
            # BildFaden-Thread QClipboard nicht anfassen darf.
            if not zielfenster.datei_in_zwischenablage_legen(str(ergebnis.pfad)):
                log.error("Screenshot-Dateiverweis nicht in die Zwischenablage gelegt")
                self._status_zeigen(f"Screenshot liegt nur unter: {ergebnis.pfad}")
                self.sprecher.sprich(
                    "Screenshot bereit, aber nicht in die Zwischenablage gelegt.", art="fehler"
                )
                if bruecke_nummer is not None:
                    self._bruecke_bericht_hochladen(
                        bruecke_nummer,
                        f"Screenshot bereit, aber nicht in die Zwischenablage gelegt: "
                        f"{ergebnis.pfad}",
                    )
                return
            self._status_zeigen(f"Screenshot bereit: {ergebnis.pfad}")
            # Die eine kurze Ansage - kein Text geht ins Ausgabefeld, die
            # Zwischenablage traegt schon den Dateiverweis und bleibt
            # unangetastet.
            self.sprecher.sprich("Screenshot bereit.", art="fertig")
            if bruecke_nummer is not None:
                self._bruecke_bericht_hochladen(
                    bruecke_nummer,
                    f"Screenshot bereit ({ergebnis.breite}x{ergebnis.hoehe}). Die Bilddatei "
                    f"selbst lässt sich über die Brücke nicht hochladen, nur diese Meldung.",
                )
        else:
            log.error("Screenshot fehlgeschlagen: %s", ergebnis.fehler)
            self._status_zeigen(f"Screenshot fehlgeschlagen: {ergebnis.fehler}")
            self.sprecher.sprich(
                kurzfassen(ergebnis.fehler) or "Screenshot fehlgeschlagen.", art="fehler"
            )
            if bruecke_nummer is not None:
                self._bruecke_bericht_hochladen(
                    bruecke_nummer, f"Screenshot fehlgeschlagen: {ergebnis.fehler}")

    # -- Modellwahl ---------------------------------------------------------

    @slot_geschuetzt
    def _modelle_anbieten(self, eintraege: list) -> None:
        """Uebernimmt die Liste, die Claude Code selbst gemeldet hat - einzig
        fuer die Aufloesung von Namen in einer "#MODELL#"-Zeile
        (modellname_aufloesen) und fuer die Kopfzeilenanzeige. Kein
        Auswahlfeld mehr in der Oberflaeche (Block 662), darum keine
        Rueckwirkung mehr auf `self.modell`."""
        if not eintraege:
            return
        self.modelle = list(eintraege)

    @slot_geschuetzt
    def _modell_verbunden(self, modell_name: str) -> None:
        """Block 70, Teil B (Wiederholung des verlorenen Block 65): meldet
        sich bei jedem Verbindungsaufbau und jedem Modellwechsel mit dem
        tatsaechlich aufgeloesten Modellnamen (core/sitzung.py,
        Sitzung.modell_name, z.B. "claude-sonnet-5") - nicht nur beim
        allerersten Aufbau. Aktualisiert die Kopfzeile
        waehrend Claude-Auftraegen. Sagt den Namen an, wenn sich der Stand
        seit der letzten Ansage geaendert hat; eine reine Kontingent-
        Reconnect mit demselben Modell wiederholt die Ansage darum nicht.
        Weicht der aufgeloeste Name von der gespeicherten Wahl ab (z.B. weil
        das Abo das gewaehlte Modell nicht mehr hergibt), warnt die Ansage
        ausdruecklich statt nur den neuen Namen zu nennen."""
        lang, kurz = anzeige_name(modell_name)
        fremdbauer_laeuft = self._bauer_faden is not None
        if not fremdbauer_laeuft and self._auftrag_laeuft:
            self._laufendes_claude_modell = modell_name
            self.ausgabekopf.modell_zeigen(lang, kurz)
        if self._modell_eigenauftrag_rest > 0:
            # Block 77, Punkte 1/2: Hin- oder Rueckwechsel eines einmaligen
            # Modellwechsels fuer genau einen Auftrag (_auftrag_starten) -
            # die Kopfzeile zeigt das neue Modell, angesagt wird nichts
            # zusaetzlich: entweder hat _auftrag_starten den Satz schon
            # gesprochen (ausdruecklicher Wunsch), oder es war eine stille
            # Hochstufung.
            self._modell_eigenauftrag_rest -= 1
            return
        if fremdbauer_laeuft:
            return
        erwartet_voll = eintrag_suchen(self.modelle, self.modell).get("voll") or ""
        abweichend = bool(erwartet_voll) and erwartet_voll != modell_name
        erwartet_lang = anzeige_name(erwartet_voll)[0] if erwartet_voll else ""
        stand = (modell_name, abweichend, erwartet_lang)
        if stand == self._modell_angesagt:
            return
        self._modell_angesagt = stand
        if abweichend:
            log.warning("Modell abweichend: verbunden mit %s statt %s",
                        modell_name, erwartet_voll)
            self.sprecher.sprich(f"Achtung, verbunden mit {lang} statt {erwartet_lang}.",
                                  art="immer")
        else:
            self.sprecher.sprich(f"Modell {lang}.", art="immer")

    # -- Ereignisse aus der Sitzung ----------------------------------------

    def _bereit(self) -> None:
        if getattr(self, "_bauer_faden", None) is not None:
            return
        self._zustand_zeigen("bereit")
        modell = self.faden.sitzung.modell_name if self.faden.sitzung else ""
        zusatz = f", Modell {modell}" if modell else ""
        self._status_zeigen(f"Bereit — Projekt {self.projekt.name}{zusatz}")
        self.sprecher.melde("bereit", "Bereit.", sprechen=True)

    @slot_geschuetzt
    def _ereignis(self, zustand: str, ansage: str, detail: str,
                  pfad: str = "", taetigkeit: str = "", ablehnung: bool = False,
                  hinweis: bool = False) -> None:
        """Waehrend der Arbeit bleibt die Statusmeldung leer: die laufende
        Taetigkeit steht ausschliesslich in der Plakette neben 'Ausgabe',
        farblich passend zum Balken, die betroffene Datei im Feld daneben.
        Die Statusmeldung zeigt nur Ergebnisse.

        Bei einer abgelehnten Aktion (ablehnung=True) ist ansage bewusst kurz
        und ohne Pfad. Der volle Wortlaut mit Pfad steckt in detail und
        erscheint als Hinweis im Ausgabefeld.

        Ein Hinweis (hinweis=True) ist eine erlaubte Aktion, von der der
        Nutzer trotzdem einmal erfahren soll - etwa der erste Zugriff
        ausserhalb des Projekts in einem Auftrag. Er wird gesprochen (Art
        'hinweis', siehe sprache.ERLAUBTE_ARTEN), steht in der Statuszeile
        und als Hinweiszeile im Ausgabefeld; Balken und Ton bleiben, wie sie
        sind, der Auftrag laeuft ohne Unterbrechung weiter."""
        if getattr(self, "_bauer_faden", None) is not None:
            return
        if (zustand in WERKZEUG_ZUSTAENDE and taetigkeit) or ansage == "Ueberlegt":
            quelle = getattr(self, "_revolver_aktiv", "") or "Claude"
            self.ausgabekopf.lebenszeichen_melden(quelle)
        if hinweis or ablehnung:
            self._status_zeigen(f"Hinweis: {ansage}")
            self._verlauf_anhaengen(detail or ansage, "hinweis")
            self.sprecher.sprich(kurzfassen(f"Hinweis: {ansage}"), unterbrechen=False, art="hinweis")
            return
        self._zustand_zeigen(zustand)
        self._taetigkeit_zeigen(
            taetigkeit or ZUSTAND_TAETIGKEIT.get(zustand, ""), pfad
        )
        if zustand == "fehler":
            self._status_zeigen(ansage)
            self._verlauf_anhaengen(ansage, "fehler")
        elif zustand in WERKZEUG_ZUSTAENDE and taetigkeit:
            self._verlauf_anhaengen(
                self._werkzeug_zeile(taetigkeit, pfad, ansage), zustand
            )
        # Waehrend der Arbeit wird nichts gesprochen, nur der Ton wechselt.
        # Fehlermeldungen werden auf zwei Sätze gekürzt gesprochen.
        gesprochen = kurzfassen(ansage) if zustand == "fehler" else ""
        self.sprecher.melde(zustand, gesprochen, sprechen=bool(gesprochen),
                            art="fehler")

    def _werkzeug_zeile(self, taetigkeit: str, pfad: str, ansage: str) -> str:
        """Baut die Zeile fuer einen Werkzeugaufruf im Ausgabefeld: bei einer
        betroffenen Datei Taetigkeit und Dateiname ('liest fenster.py'),
        sonst Taetigkeit und das Ziel aus der Ansage ('fuehrt aus: git
        status') - dieselbe Kurzform, die auch im Aktivitaetsbalken steht."""
        if pfad:
            return f"{taetigkeit} {Path(pfad).name}"
        ziel = ansage.split(": ", 1)[1] if ": " in ansage else ""
        return f"{taetigkeit}: {ziel}" if ziel else taetigkeit

    def _ausgaberahmen_faerben(self, name: str) -> None:
        rahmen = self.ausgaberahmen
        rahmen.setProperty("ausfuehrerfarbe", farbe_fuer_ausfuehrer(name) if name else "")
        rahmen.style().polish(rahmen)
        rahmen.update()

    def _ausgabe_leeren(self, grund: str) -> None:
        """Leert das Ausgabefeld. Einzige Stelle, an der das geschieht - der
        Logeintrag macht hinterher nachweisbar, ob und wofuer geleert wurde,
        statt es beim naechsten Zweifel wieder raten zu muessen."""
        try:
            self.verlauf.clear()
            beschreibung_setzen(self.verlauf, "")
            self._letzter_anzeigebefehl = None
            self._verlauf_puffer.clear()
            log.info("Ausgabefeld geleert: %s", grund)
        except Exception as fehler:  # noqa: BLE001
            log.exception("Ausgabefeld nicht geleert (%s): %s", grund, fehler)

    def _terminal_belegt(self) -> bool:
        """Gehoert das Ausgabefeld gerade einem laufenden Terminalbefehl? Der
        Merker allein genuegt nicht: bliebe er nach einem Absturz des Fadens
        haengen, verschwaende jede weitere Ausgabe im Puffer. Darum zaehlt
        zusaetzlich, ob der Faden ueberhaupt noch laeuft."""
        if not self._terminal_anzeige_belegt:
            return False
        faden = self._terminal_faden
        if faden is None or not faden.isRunning():
            self._terminal_anzeige_belegt = False
            return False
        return True

    def _verlauf_nachtragen(self) -> None:
        """Traegt nach, was waehrend eines Terminalbefehls zurueckgehalten
        wurde - nichts geht verloren, es kommt nur spaeter."""
        if not self._verlauf_puffer:
            return
        wartend, self._verlauf_puffer = self._verlauf_puffer, []
        log.info("Zurueckgehaltene Absaetze nachgetragen: %d", len(wartend))
        for text, art in wartend:
            self._absatz_schreiben(text, art)

    def _verlauf_anhaengen(self, text: str, art: str = "antwort") -> None:
        """Haengt einen Absatz an das Ausgabefeld. Die Art bestimmt die Klasse
        (Farbe aus verlauf.css) und das Vorsatzzeichen; unbekannte Arten
        gelten als gewoehnliche Antwort.

        Laeuft gerade ein #run#/#admin#-Befehl, wird alles zurueckgehalten,
        was nicht zu ihm gehoert - nur so bleibt wirklich nur der aktuelle
        Befehl sichtbar. Rueckfragen und Fehler gehen immer sofort durch, die
        darf niemand uebersehen."""
        if art not in VERLAUF_ARTEN:
            art = "antwort"
        if art not in ("terminal", "frage", "fehler") and self._terminal_belegt():
            self._verlauf_puffer.append((text, art))
            return
        self._absatz_schreiben(text, art)

    def _absatz_schreiben(self, text: str, art: str) -> None:
        """Schreibt einen Absatz wirklich ins Feld - ohne die Rueckhaltung aus
        `_verlauf_anhaengen`, damit das Nachtragen nicht wieder im Puffer
        landet."""
        if art == "antwort":
            bauer = (getattr(self, "_bauer_kontext", None) or {}).get("bauer")
            quelle = BAUER_NAMEN.get(bauer) or getattr(self, "_revolver_aktiv", "") or "Claude"
            beschreibung_setzen(self.verlauf, f"Letzte Antwort von {quelle}")
        vorsatz = VERLAUF_ARTEN[art]
        if art == "hinweis" and text.lstrip().casefold().startswith("hinweis:"):
            vorsatz = ""
        inhalt = f"{vorsatz}{text}".strip()
        if not inhalt:
            return
        leiste = self.verlauf.verticalScrollBar()
        wird_gelesen = self.verlauf.hasFocus()
        stand_unten = leiste.value() >= leiste.maximum() - 2
        cursor_vorher = self.verlauf.textCursor()
        marke = (cursor_vorher.anchor(), cursor_vorher.position())
        stelle_vorher = leiste.value()
        self._verlauf_waechst = True
        try:
            letzter = getattr(self, "_letzter_anzeigebefehl", None)
            block = self.verlauf.document().lastBlock()
            if art == "fuehrt_aus" and letzter and letzter[:2] == (inhalt, block.position()):
                anzahl = letzter[2] + 1
                cursor = QTextCursor(block)
                cursor.movePosition(QTextCursor.EndOfBlock)
                if anzahl > 2:
                    cursor.movePosition(QTextCursor.Left, QTextCursor.KeepAnchor,
                                        len(f" (x {anzahl - 1})"))
                cursor.insertText(f" (x {anzahl})")
                self._letzter_anzeigebefehl = (inhalt, block.position(), anzahl)
            else:
                self.verlauf.append(
                    f'<div class="{art}">'
                    + html.escape(inhalt).replace(chr(10), "<br>")
                    + "</div>"
                )
                self._letzter_anzeigebefehl = (
                    (inhalt, self.verlauf.document().lastBlock().position(), 1)
                    if art == "fuehrt_aus" else None
                )
        except Exception as fehler:  # noqa: BLE001
            log.exception("Verlauf nicht ergänzt: %s", fehler)
            return
        finally:
            self._verlauf_waechst = False
        if wird_gelesen:
            # Lesecursor und Auswahl zurueck, falls Qt sie verschoben hat.
            try:
                cursor = self.verlauf.textCursor()
                if (cursor.anchor(), cursor.position()) != marke:
                    cursor = QTextCursor(self.verlauf.document())
                    cursor.setPosition(marke[0])
                    cursor.setPosition(marke[1], QTextCursor.KeepAnchor)
                    gesperrt = self.verlauf.blockSignals(True)
                    try:
                        self.verlauf.setTextCursor(cursor)
                    finally:
                        self.verlauf.blockSignals(gesperrt)
                leiste.setValue(stelle_vorher)
            except Exception as fehler:  # noqa: BLE001
                log.warning("Lesestelle nicht gehalten: %s", fehler)
            return
        if stand_unten or QApplication.focusWidget() is getattr(self, "eingabe", None):
            leiste.setValue(leiste.maximum())

    def _text(self, text: str) -> None:
        quelle = getattr(self, "_revolver_aktiv", "") or "Claude"
        self.ausgabekopf.lebenszeichen_melden(quelle)
        self._verlauf_anhaengen(text, "antwort")

    def _verbrauch(self, verbrauch: dict) -> None:
        """Merkt den Verbrauch fuer den Bericht und zeigt ihn in der Kopfzeile.
        Was dieser Auftrag gekostet hat, wird zugleich dem heutigen Kalendertag
        in einstellungen.json gutgeschrieben - so zaehlt der Tageszaehler ueber
        Sitzungen und Neustarts hinweg weiter."""
        verbrauch = dict(verbrauch)
        verbrauch["heute"] = tagesverbrauch_erhoehen(verbrauch.get("gesamt", 0))
        self.letzter_verbrauch = verbrauch
        self.ausgabekopf.verbrauch_zeigen(verbrauch)

    @slot_geschuetzt
    def _fertig(self, bilanz: dict) -> None:
        try:
            self.ausgabekopf.lebenszeichen_stoppen()
            self.ausgabekopf.modell_zeigen("Kein Bauer aktiv")
        except Exception as fehler:
            log.exception("Modellanzeige nach Auftragsende nicht aktualisiert: %s", fehler)
        openrouter = bilanz.get("ausfuehrer") == claude_openrouter.NAME
        if openrouter:
            stand = bilanz.get("tagesverbrauch_openrouter")
            if stand is not None:
                self._openrouter_tagesstand = stand
                Werkbank._openrouter_tagesverbrauch_zeigen(self)
                nummer = self._aktueller_block_nummer or self._bruecke_code_nummer
                meldung = (f"Tagesverbrauch {stand['verbrauch']:.2f} / "
                           f"{stand['limit']:g} USD")
                fehler = bilanz.get("fehler") or ""
                if fehler.startswith("OpenRouter-Tageslimit"):
                    meldung += " · Tageslimit erreicht"
                    self._verlauf_anhaengen(bauer_extern.openrouter_kosten.LIMIT, "hinweis")
                _revolver_protokoll.schreiben(nummer, claude_openrouter.NAME,
                                             "Kosten", meldung)
        reserve_grund = bilanz.get("kontingent_reserve")
        if reserve_grund and not self._schliesst:
            self._claude_reserve_warten(
                self.letzter_auftrag, self._aktuelle_bilder, "", False, False,
                self._aktueller_block_nummer, self._laufender_modell_wunsch,
                self._laufender_modell_grund, self._laufender_modell_sticky, reserve_grund)
            return
        auto_wechsel = getattr(self, "_auto_claude_wechsel", None)
        auto_claude = isinstance(auto_wechsel, list)
        auto_kontext = None
        if auto_claude:
            self._auto_claude_wechsel = None
            auto_kontext, self._auto_kontext = getattr(self, "_auto_kontext", None), None
        if openrouter:
            auto_kontext = getattr(self, "_rollen_openrouter_kontext", None)
            self._rollen_openrouter_kontext = None
        verweigert = bilanz.get("rollenablehnung")
        if verweigert and not self._schliesst:
            name = claude_openrouter.NAME if openrouter else "Claude"
            if auto_kontext is None and not openrouter:
                text = self.letzter_auftrag
                start = functools.partial(Werkbank._claude_starten, self, text, self._aktuelle_bilder,
                                           "", False, False, self._aktueller_block_nummer,
                                           None, None, None)
                auto_kontext = self._revolver_kontext(text, start, self._bruecke_code_nummer,
                                                       self._aktueller_block_nummer,
                                                       self._eingang_code_datei)
            if auto_kontext is not None and not bilanz.get("werkzeug_aufgerufen"):
                Werkbank._rollen_wechsel(self, name, verweigert, auto_kontext)
                return
        kontingent = bilanz.get("kontingent")
        if kontingent is not None and bilanz.get("aktionsberichte"):
            self._claude_leer_merken(kontingent, datetime.now())
            bilanz = {**bilanz, "kontingent": None,
                      "fehler": "Claude-Kontingent nach Werkzeug-Brücke erschöpft."}
            kontingent = None
        fest_claude = not openrouter and getattr(self, "_fester_ausfuehrer", None) == "claude"
        grund = claude_openrouter.wechselgrund(getattr(self, "letzter_auftrag", ""), bilanz)
        if (grund and not bilanz.get("aktionsberichte") and not self._schliesst
                and (ausfuehrer_erkennen(self.letzter_auftrag) == claude_openrouter.WAHL
                     or Werkbank._codex_leer(datetime.now()))
                and claude_openrouter.betriebsart(einstellungen_lesen()) == claude_openrouter.EILMODUS):
            if kontingent is not None:
                self._claude_leer_merken(kontingent, datetime.now())
            if not bilanz.get("werkzeug_aufgerufen") and not bilanz.get("geaendert"):
                Werkbank._openrouter_claude_starten(self, grund, auto_kontext)
                return
            bilanz = {**bilanz, "kontingent": None,
                      "fehler": f"{grund}. Auftrag nach Werkzeugaufruf gestoppt."}
            kontingent = None
        frueher_fehler = bilanz.get("fehler") and not bilanz.get("antwort") and re.search(
            r"anmelde|anmeldung|unauthorized|\b40[13]\b|nicht erreichbar|service unavailable|"
            r"connection|verbindung|timed out|timeout|code 1",
            str(bilanz.get("fehler")), re.IGNORECASE)
        if (not openrouter and kontingent is None and frueher_fehler
                and not bilanz.get("abgebrochen") and not self._schliesst):
            grund = fremdbauer_anzeige.schwaerzen(str(bilanz["fehler"]))
            if self._fester_claude_ausfall(grund, auto_kontext):
                return
        if (fest_claude and kontingent is not None
                and not bilanz.get("abgebrochen") and not self._schliesst):
            bis = self._claude_leer_merken(kontingent, datetime.now())
            grund = "Claude-Kontingent erschöpft"
            punkt = bilanz.get("sicherungspunkt")
            try:
                rueckbau_ok = (punkt is not None
                               and self.faden.sitzung.wache.netz.auftrag_zurueckbauen(punkt))
            except Exception:
                log.exception("Rückbau nach Claude-Kontingentlimit fehlgeschlagen")
                rueckbau_ok = False
            if rueckbau_ok:
                bilanz = {**bilanz, "geaendert": []}
                kontext = self._revolver_kontext(
                    self.letzter_auftrag, None, self._bruecke_code_nummer,
                    self._aktueller_block_nummer, self._eingang_code_datei)
                kontext["gestartet"] = {"Claude"}
                if self._fest_warten(kontext, "Claude", grund, bis):
                    return
                grund += ". Wartestellung fehlgeschlagen"
            else:
                grund += ". Rückbau fehlgeschlagen"
            bilanz = {**bilanz, "kontingent": None, "fehler": grund}
        elif kontingent is not None and not bilanz.get("abgebrochen") and not self._schliesst:
            ausweichen = (self._ausfall_startphase()
                          and not self._aktuelle_bilder and not self.nur_lesen
                          and einstellungen_lesen().get("kontingent_ausweichen_extern", True))
            if ausweichen:
                if auto_kontext is None:
                    text = self.letzter_auftrag
                    auto_kontext = self._revolver_kontext(
                        text, None, self._bruecke_code_nummer, self._aktueller_block_nummer,
                        self._eingang_code_datei)
                    auto_kontext["claude_starten"] = functools.partial(
                        self._claude_starten, text, [], "", False, False,
                        self._aktueller_block_nummer, None, None, None)
                punkt = bilanz.get("sicherungspunkt")
                try:
                    rueckbau_ok = (punkt is not None
                                   and self.faden.sitzung.wache.netz.auftrag_zurueckbauen(punkt))
                except Exception:
                    log.exception("Rückbau nach Claude-Kontingentlimit fehlgeschlagen")
                    rueckbau_ok = False
                if rueckbau_ok:
                    auto_kontext["text"] = auto_kontext["original"]
                    bilanz = {**bilanz, "geaendert": []}
                    if self._extern_ausweichen(auto_kontext, kontingent):
                        return
                    grund = "Claude: Kontingent erschöpft. Keine geeignete Patrone frei."
                    if self._revolver_warten(auto_kontext, grund):
                        return
                else:
                    self._claude_leer_merken(kontingent, datetime.now())
                    grund = "Claude: Kontingent erschöpft. Rückbau fehlgeschlagen, Auftrag gestoppt."
                bilanz = {**bilanz, "kontingent": None, "fehler": grund}
            elif auto_claude:
                bilanz = {**bilanz, "kontingent": None,
                          "fehler": "Claude hat eine Kontingentpause gemeldet"}
        elif kontingent is not None:
            bilanz = {**bilanz, "kontingent": None}
        qualitaet = [Werkbank._qualitaet_vermerken(
            self, messung, getattr(self, "letzter_auftrag", ""),
            bilanz.get("ausfuehrer", "Claude"), self._bruecke_code_nummer, bruecke=True)
            for messung in (*bilanz.get("qualitaet_vorversuche", ()), bilanz)]
        if any(qualitaet):
            bilanz = {**bilanz, "qualitaetsbericht": "\n".join(filter(None, qualitaet))}
        self.letzte_antwort = bilanz.get("antwort", "")
        # Gehoerte der gerade beendete Auftrag zur Bruecke (core/bruecke.py,
        # Vorhaben "Bruecke" Stufe B3), wird der Bericht weiter unten dorthin
        # hochgeladen - sofort geleert, damit der naechste Auftrag (ohne
        # Bruecke) nicht faelschlich mithochlaedt.
        bruecke_nummer, self._bruecke_code_nummer = self._bruecke_code_nummer, None
        block_nummer, self._aktueller_block_nummer = self._aktueller_block_nummer, None
        eingang_datei, self._eingang_code_datei = self._eingang_code_datei, None
        # Block 649: Hinweis zur Zeile "#MODELL# name" (unbekannter Name) -
        # ein spaeter async gemeldeter Fehlschlag des Wechsels selbst kommt
        # stattdessen ueber bilanz["modell_hinweis"] (core/faden.py), beide
        # schliessen sich gegenseitig aus (ein unbekannter Name versucht nie
        # einen Wechsel).
        modell_hinweis = self._laufender_modell_hinweis or bilanz.get("modell_hinweis") or ""
        self._laufender_modell_hinweis = ""
        # Der Platz beim Arbeitsfaden ist wieder frei; die Bilder wurden schon
        # beim Abschicken uebergeben.
        self._auftrag_lauf_beenden()
        self._auftrags_uhr.stop()
        # Block 70, Nachbesserung (07.10.2026): beide Aufrufe standen hier
        # ungeschuetzt vor abschliessen() weiter unten - eine Ausnahme darin
        # (z.B. eine kaputte Anzeige) wurde von @slot_geschuetzt abgefangen
        # und beendete _fertig() vorzeitig, OHNE dass abschliessen() je
        # lief. Der tatsaechlich fertige Auftrag blieb dadurch in laeuft/
        # liegen und wurde beim naechsten Neustart von wieder_aufnehmen()
        # erneut angestossen, obwohl Claude Code ihn schon erledigt hatte
        # (Rueckmeldung "schon erledigt", 07.10.2026). Darum jetzt abgesichert:
        # ein Fehler hier darf den Abschluss nicht mehr verhindern.
        try:
            self.balken.animation_stoppen()
            # Das Auftragsprotokoll (core/sitzung.py, _protokoll_schreiben) hat
            # den Verlauf schon vor diesem Aufruf fortgeschrieben (Block C10).
            self.ausgabekopf.such_effizienz_zeigen(such_effizienz_prozent())
        except Exception as fehler:  # noqa: BLE001
            log.exception("Anzeige nach Auftragsende nicht aktualisiert: %s", fehler)
        # Block 77, Punkte 3/4: Kontingent-Zustand (Kopfzeile/F2) und
        # Sparmodus-Umschaltung - unabhaengig davon, ob der Auftrag gleich
        # als Kontingent-Pause zurueckkehrt oder normal fertig wird.
        self._kontingent_anzeige_aktualisieren()

        kontingent = bilanz.get("kontingent")
        if kontingent is None:
            self._kontingent_versucht.clear()
            self._kontingent_wechsel_hinweise.clear()
        if kontingent is not None and not auto_claude:
            # Das Max-Kontingent ist erschoepft (core/sitzung.py, auftrag()) -
            # kein gescheiterter Auftrag, sondern eine Pause. Weder Bericht
            # noch Bruecken-Upload noch "naechsten_starten" noch abschliessen()
            # auf eingang_datei: das holt _kontingent_fortsetzen() nach,
            # sobald der Auftrag wirklich zu Ende ist - bis dahin bleibt die
            # Datei in laeuft/ liegen.
            self._kontingent_pause_behandeln(kontingent, bruecke_nummer, block_nummer,
                                              eingang_datei)
            return
        # Block 70, Teil A: der Auftrag ist jetzt wirklich fertig (Erfolg,
        # Fehler oder Abbruch) - erst jetzt gilt sein Eingangsordner-Auftrag
        # als erledigt.
        if eingang_datei is not None:
            abschliessen(eingang_datei)
            # Block 77, Punkt 2: Hochstufung bei Misserfolg - nur Auftraege
            # aus Eingang, Bruecke oder Leitstand zaehlen mit (erkennbar an
            # eingang_datei), ein manuell abgeschickter Auftrag weder zaehlt
            # noch setzt zurueck (siehe Docstring von
            # self._fehlschlaege_eingang_folge). "Abgebrochen" (Not-Aus) ist
            # keine Modell-Schwaeche und bleibt neutral - weder Zaehlung noch
            # Ruecksetzung.
            if bilanz.get("fehler"):
                self._fehlschlaege_eingang_folge += 1
            elif not bilanz.get("abgebrochen"):
                self._fehlschlaege_eingang_folge = 0

        # `satz` steht in der Statuszeile und muss in eine Zeile passen.
        # `hinweis` ergaenzt ihn im Ausgabefeld und wird nicht gesprochen.
        # `ansage` ist das Einzige, was durch die Stimme geht.
        hinweis = ""
        # `satzart` entscheidet, ob der Satz ueberhaupt gesprochen wird
        # (siehe sprache.ERLAUBTE_ARTEN): nur Abschluss und Fehler.
        satzart = "fertig"
        if bilanz.get("fehler"):
            band_zustand = "fehler"
            self._zustand_zeigen(band_zustand)
            satz = "Fehler."
            hinweis = f" {bilanz['fehler']}"
            if fest_claude:
                ansage = self._fester_grund("Claude", str(bilanz["fehler"]))
                bilanz = {**bilanz, "fehler": ansage}
                hinweis = f" {ansage}"
            else:
                ansage = kurzfassen(f"Fehler. {bilanz['fehler']}")
            satzart = "fehler"
        elif bilanz.get("abgebrochen"):
            band_zustand = "abgebrochen"
            self._zustand_zeigen(band_zustand)
            satz = "Abgebrochen."
            ansage = satz
        else:
            band_zustand = "fertig"
            self._zustand_zeigen(band_zustand)
            geaendert = bilanz.get("geaendert", [])
            anzahl = len(geaendert)
            if anzahl == 0:
                satz = "Fertig, keine Datei geändert."
            elif anzahl == 1:
                satz = f"Fertig, eine Datei geändert: {Path(geaendert[0]).name}."
            else:
                satz = f"Fertig, {anzahl} Dateien geändert."
            hinweis = " Antwort vorlesen mit F3, zurücknehmen mit Strg Z."
            # Gesprochen wird nur "Fertig" - die Bilanz (wie viele Dateien
            # geaendert) steht in Statuszeile und Ausgabefeld.
            ansage = "Fertig."

        self.balken.auftrag_beendet("code", ZUSTAND_TAETIGKEIT[band_zustand])

        try:
            self._letzter_bericht = self._bericht_bauen(bilanz, block_nummer, modell_hinweis)
            if auto_claude:
                versucht = (auto_kontext or {}).get("versucht", {})
                verlauf = [*auto_wechsel]
                if bilanz.get("fehler"):
                    verlauf += [f"{name}: {grund}" for name, grund in versucht.items()]
                self._letzter_bericht = _auto_bericht(
                    "Claude", verlauf, self._letzter_bericht,
                    auto=ausfuehrer_erkennen((auto_kontext or {}).get("original")) == "auto",
                    hinweise=(auto_kontext or {}).get("hinweise", []))
        except Exception as fehler:  # noqa: BLE001
            log.exception("Bericht nicht gebaut: %s", fehler)
            self._letzter_bericht = ""

        self._letzter_bericht_pfad = (
            self._bericht_datei_speichern() if self._letzter_bericht else None
        )
        if self._letzter_bericht_pfad:
            hinweis += f" Bericht auch gespeichert unter {self._letzter_bericht_pfad}."

        if bruecke_nummer is not None:
            self._bruecke_bericht_hochladen(
                bruecke_nummer, self._letzter_bericht or ansage)
            hinweis += " Bericht an Brücke hochgeladen."

        hinweise = _abschluss_hinweise(bilanz)
        if band_zustand == "fertig" and (hinweise or modell_hinweis):
            satz = satz.replace("Fertig,", "Fertig mit Hinweis,", 1)
            ansage = "Fertig mit Hinweis."
        self._status_zeigen(satz)
        self._verlauf_anhaengen(satz + hinweis,
                                "fehler" if bilanz.get("fehler") else "hinweis")
        self._start_fertig_zeile(
            "fertig", bilanz.get("ausfuehrer", "Claude"),
            block_nummer if block_nummer is not None else bruecke_nummer,
            ok=not bilanz.get("fehler"), abgebrochen=bool(bilanz.get("abgebrochen")))
        if bilanz.get("hintergrund_beendet"):
            self._verlauf_anhaengen(bilanz["hintergrund_beendet"], "hinweis")
        self.sprecher.sprich(ansage, art=satzart)
        if bilanz.get("abgebrochen"):
            zustand = "abgebrochen"
        elif bilanz.get("fehler"):
            zustand = "FEHLER"
        else:
            zustand = "fertig"
        if zustand == "fertig" and (hinweise or modell_hinweis):
            zustand = "fertig mit Hinweis"
        bericht_kopieren = einstellungen_lesen().get("bericht_kopieren", True)
        ergebnistext = self._letzter_bericht if bericht_kopieren else "\n\n".join(
            filter(None, (self.letzte_antwort, *hinweise)))
        _fertigmeldung_starten(
            self, block_nummer, bruecke_nummer, zustand, ergebnistext or ansage,
            bericht_pfad=self._letzter_bericht_pfad if bericht_kopieren else None,
            protokoll_nummer=bilanz.get("protokoll_nummer"),
        )

        # Wartet noch ein Auftrag, laeuft er jetzt von allein los.
        self._naechsten_starten()
        # Block 82: "Läuft: ..." auf den neuen Stand bringen - entweder den
        # gerade gestarteten naechsten Auftrag (schon in _auftrag_starten
        # gesetzt, hier nur zur Sicherheit erneut gezeichnet) oder "–", wenn
        # die Warteschlange jetzt leer ist.
        self._statusleiste_aktualisieren()

        # Leitstand (core/leitstand.py, Block 72): reagiert nur, wenn der
        # Schalter an ist und das Projekt wissen/nachtplan.md hat - sonst
        # kehrt die Methode sofort zurueck.
        self._leitstand_nach_auftrag(bilanz, block_nummer, satz)

    def _kontingent_anzeige_aktualisieren(self) -> None:
        """Block 36 (vorher 77, Punkte 3 und 4): liest nach jedem beendeten
        Auftrag die zuletzt gemeldeten RateLimitEvent-Meldungen der Sitzung
        (core/sitzung.py, `kontingent_zustand`/`sparmodus_aktiv`) und zieht
        daraus die einmalige Ansage beim Ueberschreiten von
        90 % bzw. 95 % Wochenauslastung sowie, sofern F12 -> Verhalten ->
        "Sparmodus bei knappem Wochenkontingent" an ist (Ab Werk an), die
        Sparmodus-Umschaltung anhand der dort einstellbaren Prozent-Schwelle
        (Ab Werk 95 %): beim Eintritt eine einmalige Ansage, beim Austritt
        laufen die zurueckgestellten Auftraege (`self._sparmodus_wartend`)
        wieder in die normale Warteschlange ein. Ohne Sitzung (ganz am
        Anfang, Verbindung steht noch nicht) geschieht nichts."""
        faden = getattr(self, "faden", None)
        sitzung = getattr(faden, "sitzung", None) if faden else None
        if sitzung is None:
            return
        try:
            zustand = sitzung.kontingent_zustand()
            self._kontingent_zeigen(
                zustand.get("stufe", "normal"), zustand.get("text", ""),
                zustand.get("woche_anzeige", ""), zustand.get("sitzung_anzeige"),
            )

            woche_prozent = zustand.get("woche_prozent")
            if woche_prozent is not None:
                if woche_prozent >= 90 and not self._kontingent_warnung_90_gegeben:
                    self._kontingent_warnung_90_gegeben = True
                    self.sprecher.sprich("Wochenkontingent 90 Prozent.", art="immer")
                if woche_prozent >= 95 and not self._kontingent_warnung_95_gegeben:
                    self._kontingent_warnung_95_gegeben = True
                    self.sprecher.sprich("Wochenkontingent 95 Prozent.", art="immer")
                if woche_prozent < 90:
                    self._kontingent_warnung_90_gegeben = False
                    self._kontingent_warnung_95_gegeben = False

            einstellungen = einstellungen_lesen()
            schalter_an = einstellungen.get("sparmodus_wochenkontingent", True)
            schwelle_prozent = int(einstellungen.get("sparmodus_schwelle_prozent", 95))
            soll_aktiv = schalter_an and sitzung.sparmodus_aktiv(schwelle_prozent)
            if soll_aktiv and not self._sparmodus_aktiv:
                self._sparmodus_aktiv = True
                log.info("Sparmodus eingeschaltet: Wochenkontingent wird knapp")
                self.sprecher.sprich(
                    "Wochenkontingent wird knapp, nur noch dringende Aufträge.",
                    art="immer")
            elif not soll_aktiv and self._sparmodus_aktiv:
                self._sparmodus_aktiv = False
                log.info("Sparmodus ausgeschaltet, %d zurückgestellte Aufträge laufen wieder an",
                          len(self._sparmodus_wartend))
                if self._sparmodus_wartend:
                    self._warteschlange.extend(self._sparmodus_wartend)
                    self._sparmodus_wartend = []
                    self._pausenstand_aktualisieren()
                    self._warteschlange_zeigen()
                    if not self._auftrag_laeuft and self._kontingent_info is None:
                        self._naechsten_starten()
        except Exception as fehler:  # noqa: BLE001
            log.exception("Kontingent-Anzeige/Sparmodus nicht aktualisiert: %s", fehler)

    def _kontingent_pause_behandeln(self, kontingent: dict, bruecke_nummer: int | None,
                                     block_nummer: int | None,
                                     eingang_datei: Path | None = None) -> None:
        """Haelt die Warteschlange an, statt den Auftrag als gescheitert zu
        werten: das Max-Kontingent ist erschoepft (core/sitzung.py,
        auftrag(), Rueckgabefeld "kontingent", RateLimitEvent des Agent-SDK
        mit status="rejected"). Beim ersten Aufruf einer Pause merkt
        `self._kontingent_info` Text, Bilder sowie Bruecken-/Blocknummer
        einmalig - jeder weitere Aufruf (ein Fortsetzungsversuch, der selbst
        wieder abgewiesen wurde) aktualisiert nur die Freigabezeit, damit
        der Fortsetzungs-Vorspann (KONTINGENT_VORSPANN) sich nicht mit jedem
        Versuch neu um den Auftragstext legt."""
        erster_versuch = self._kontingent_info is None
        if erster_versuch:
            self._kontingent_info = {
                "text": self.letzter_auftrag,
                "bilder": list(self._aktuelle_bilder),
                "bruecke_nummer": bruecke_nummer,
                "block_nummer": block_nummer,
                "eingang_datei": eingang_datei,
                # Block 77: ein einmaliger Modellwunsch fuer diesen Auftrag
                # (Punkt 1) bzw. eine Hochstufung (Punkt 2) gilt auch fuer
                # den Fortsetzungsversuch nach der Pause.
                "modell_wunsch": self._laufender_modell_wunsch,
                "modell_grund": self._laufender_modell_grund,
                "modell_wunsch_original": self._laufender_modell_wunsch,
                # Block 82: Kennung fuer "Läuft: ..." waehrend der Pause
                # (core/fenster.py, _laeuft_kennung).
                "quelle": self._laufender_quelle,
                "zeit": self._laufender_zeit,
            }
        else:
            log.info("Kontingent weiterhin erschöpft, neue Freigabezeit übernommen")

        if self._kontingent_modell_wechseln(kontingent):
            return

        # Claude ist ganz erschoepft: auf einen eingetragenen externen Bauer
        # (Codex, Ergo, Kimi, DeepSeek) ausweichen, statt zu warten.
        info = self._kontingent_info
        vorspann_text = KONTINGENT_VORSPANN + (info.get("text") or "")
        kontext = {
            "bruecke_nummer": bruecke_nummer, "block_nummer": block_nummer,
            "eingang_datei": eingang_datei, "text": vorspann_text,
            "original": info.get("text") or "",
            "bilder": list(info.get("bilder") or []), "wechsel": [],
            "claude_starten": functools.partial(
                self._claude_starten, vorspann_text, list(info.get("bilder") or []),
                "", False, False, block_nummer, info.get("modell_wunsch"),
                info.get("modell_grund"), None),
        }
        if self._extern_ausweichen(kontext, kontingent, neu_beginnen=True):
            if self._kontingent_info is info:
                self._kontingent_info = None
            self._kontingent_versucht.clear()
            self._statusleiste_aktualisieren()
            return

        # Alle Modelle erschoepft: der naechste Versuch beginnt wieder mit dem
        # urspruenglichen Wunsch bzw. dem bevorzugten Modell.
        self._kontingent_versucht.clear()
        self._kontingent_info["modell_wunsch"] = self._kontingent_info.get(
            "modell_wunsch_original")
        entscheidung = kontingent_entscheidung(kontingent.get("resets_at"), datetime.now())

        if entscheidung["wochenlimit"]:
            # Vermutlich das Wochenlimit, nicht das Fuenf-Stunden-Fenster:
            # kein automatischer Fortsetzungsversuch, die Warteschlange
            # bleibt angehalten, bis man selbst eingreift.
            # Block 70, Nachbesserung: abschliessen() steht hier ganz vorn,
            # VOR Anzeige, Ansage und Berichtsbau - ein Fehler dort darf
            # nicht mehr verhindern, dass die Datei aus laeuft/ kommt.
            if eingang_datei is not None:
                abschliessen(eingang_datei)
            grund = entscheidung["grund"]
            log.warning("Kontingent-Pause abgebrochen (Wochenlimit): %s", grund)
            self._zustand_zeigen("fehler")
            self._status_zeigen(grund)
            self._verlauf_anhaengen(grund, "fehler")
            self.sprecher.sprich(grund, art="fehler")
            try:
                bilanz_fuer_bericht = {
                    "antwort": self.letzte_antwort, "geaendert": [], "fehler": grund,
                    "abgebrochen": False,
                }
                self._letzter_bericht = self._bericht_bauen(
                    bilanz_fuer_bericht, self._kontingent_info.get("block_nummer"))
            except Exception as fehler:  # noqa: BLE001
                log.exception("Bericht nicht gebaut (Kontingent-Wochenlimit): %s", fehler)
                self._letzter_bericht = ""
            self._letzter_bericht_pfad = (
                self._bericht_datei_speichern() if self._letzter_bericht else None
            )
            _fertigmeldung_starten(
                self, block_nummer, bruecke_nummer, "FEHLER",
                self._letzter_bericht or grund, bericht_pfad=self._letzter_bericht_pfad,
            )
            self.balken.auftrag_beendet("code", "Fehler")
            self._kontingent_info = None
            self._statusleiste_aktualisieren()
            return

        status, ansage = entscheidung["status"], entscheidung["ansage"]
        self._zustand_zeigen("wartet_kontingent")
        self._taetigkeit_zeigen("wartet auf Kontingent")
        self._status_zeigen(status)
        if erster_versuch:
            # Nur beim ersten Mal gesprochen - ein stiller Fortsetzungsversuch,
            # der selbst wieder abgewiesen wird, loest keine zweite Ansage aus.
            self._verlauf_anhaengen(status, "hinweis")
            self.sprecher.sprich(ansage + _KONTINGENT_ENTSPERRHINWEIS, art="fehler")
        log.warning(
            "Kontingent erschöpft (Typ %s): %s - nächster Versuch in %d Sekunden",
            kontingent.get("rate_limit_type"), status, int(entscheidung["wartesekunden"]),
        )
        self._kontingent_uhr.start(int(entscheidung["wartesekunden"] * 1000))
        self._statusleiste_aktualisieren()
        if erster_versuch:
            try:
                _fertigmeldung_starten(
                    self, block_nummer, bruecke_nummer, "WARTET",
                    f"Alle Modelle erschöpft. {status}")
            except Exception as fehler:  # noqa: BLE001
                log.exception("Wartemeldung nicht zugestellt: %s", fehler)

    @slot_geschuetzt
    def _kontingent_sperre_aufheben(self):
        if not claude_limits.sitzung_verwerfen():
            self.sprecher.sprich("Kontingent-Sperre konnte nicht aufgehoben werden.", art="fehler")
            return
        _revolver.entsperren("Claude")
        self._claude_openrouter_leer_bis = None
        _leser.claude_lesen()
        self._kontingent_zeigen()
        self.sprecher.sprich(
            "Kontingent-Sperre aufgehoben. Der nächste Auftrag versucht es wieder mit Claude.",
            art="immer",
        )
        self._revolver_status_zeigen()
        info = getattr(self, "_kontingent_info", None)
        if info and info.get("warte_ausfuehrer") in (None, "Claude"):
            self._kontingent_uhr.start(0)

    def _claude_leer_merken(self, kontingent: dict, jetzt: datetime) -> datetime:
        """Merkt Claude als leer, bis die Rueckkehrzeit aus der Meldung
        (resets_at) erreicht ist; ohne lesbare Zeit CLAUDE_ERSATZ_MINUTEN."""
        _leser.claude_lesen()
        werte = _leser.werte("claude").werte
        leser_zeit = lokal_naiv(werte.sitzung_reset) if werte is not None else None
        bis = rueckkehrzeit(jetzt, str(kontingent.get("meldung") or ""),
                            leser_zeit, kontingent.get("resets_at"))
        pause = claude_limits.sdk_ablehnung(jetzt)
        if pause == bis:
            _revolver.claude_dateisperre_abgleichen(pause, jetzt)
        else:
            _revolver.sperre_bis("Claude", bis)
        if claude_openrouter.kontingent_erschoepft(kontingent):
            self._claude_openrouter_leer_bis = bis
        self._revolver_status_zeigen()
        return bis

    @staticmethod
    def _fester_grund(name, grund, bis=None):
        ende = f"Auftrag wartet bis {bis:%H:%M}." if bis is not None else "Auftrag abgebrochen."
        return f"{name} ausdrücklich gewählt. {grund.rstrip('.')}. {ende}"

    @staticmethod
    def _feste_startfreigabe(name, text, claude_modell=""):
        if name != "Claude" and name not in BAUER_NAMEN.values():
            return "Ausführer nicht verfügbar", None
        werte = einstellungen_lesen()
        grund = bauer_aus_grund(name, werte)
        if grund:
            return grund, None
        if name != "Claude" and name in qualitaet_gesperrt(text, werte):
            return "Qualitätsschutz sperrt diesen Ausführer für den Auftrag", None
        jetzt = datetime.now()
        sperre = _revolver.sperre_ende(name)
        if name == "Claude":
            pause = claude_limits.sdk_ablehnung(jetzt)
            _revolver.claude_dateisperre_abgleichen(pause, jetzt)
            sperre = _revolver.sperre_ende(name)
        elif name == "Codex":
            sperre = max(filter(None, (sperre, Werkbank._codex_bis(jetzt))), default=None)
        stoerung = _revolver.stoerung_ende(name)
        if stoerung is not None and stoerung > max(jetzt, sperre or jetzt):
            return "Ausführer gestört", stoerung
        if sperre is not None and sperre > jetzt:
            return f"{name}-Kontingent erschöpft", sperre
        if ausfallwechsel_lesen(werte):
            grund = geeignetheit_grund(name, text, werte, claude_modell=claude_modell)
            if grund:
                return grund, None
        return "", None

    @staticmethod
    def _ausfall_uebrig(kontext):
        versucht = kontext.get("versucht", {})
        gestartet = kontext.get("gestartet", set())
        kandidaten = set(kontext.get("kandidaten", _revolver.reihenfolge))
        return (kandidaten - _revolver.ausgeschaltet
                - {name for name in versucht if name in gestartet}
                - set(kontext.get("ungeeignet", {})))

    def _ausfall_wartetext(self, kontext, grund):
        teile = [f"Auftrag wartet: {grund.rstrip('.')}."
                 " Kein geeigneter Ausführer ist zurzeit frei."]
        versucht = kontext.get("versucht", {})
        ungeeignet = kontext.get("ungeeignet", {})
        jetzt = datetime.now()
        for name in _revolver.reihenfolge:
            bis = self._rueckkehr_von(name)
            ursache = versucht.get(name) or ungeeignet.get(name)
            if not ursache and name in kontext.get("nicht_verfuegbar", set()):
                ursache = "Dienst nicht verfügbar"
            if not ursache and name not in ("Claude", "Codex") and name not in kontext.get("kandidaten", _revolver.reihenfolge):
                ursache = "OpenRouter wartet auf zwei leere Abos"
            if not ursache and name in _revolver.ausgeschaltet:
                ursache = "ausgeschaltet"
            if name == "Claude" and name not in versucht:
                erlaubt, reserve_grund, _ = self._claude_reserve(jetzt)
                if not erlaubt:
                    ursache = reserve_grund
            if not ursache:
                ursache = "gesperrt oder gestört" if bis is not None else "nicht geeignet"
            reset = ""
            if bis is not None and bis > jetzt:
                reset = f", Reset {bis:%d.%m. %H:%M}"
            teile.append(f"{name}: {str(ursache).rstrip('.')}{reset}.")
        return " ".join(teile)

    def _ausfall_weiter(self, kontext, name, grund):
        if not ausfallwechsel_lesen() or name not in _revolver.reihenfolge:
            return False
        kontext["ausfallwechsel"] = True
        kontext.setdefault("versucht", {})[name] = grund
        reihe, _moeglich, _qualitaet = self._revolver_auswahl(kontext, nach=name)
        if reihe:
            self._patrone_wechseln(name, reihe[0], grund, kontext)
            return True
        kontext["bauer_zuletzt"] = name
        if kontext.get("gestartet") and not self._ausfall_uebrig(kontext):
            return False
        return self._revolver_warten(kontext, f"{name}: {grund}", fortsetzen=True)

    def _fest_warten(self, kontext, name, grund, bis):
        if ausfallwechsel_lesen() and self._ausfall_startphase():
            return self._ausfall_weiter(kontext, name, grund)
        kontext["ausfallwechsel"] = False
        return self._revolver_warten(kontext, self._fester_grund(name, grund, bis),
                                     bis=bis, warte_ausfuehrer=name)

    def _revolver_warten(self, kontext: dict, grund: str, *, nur_claude=False,
                         fortsetzen=False, bis=None, warte_ausfuehrer=None, bestaetigen=False) -> bool:
        """Alle Patronen leer: den Auftrag zurueckstellen und nach
        NEUVERSUCH_SEKUNDEN erneut versuchen (derselbe Weg wie die
        Kontingent-Pause). Hinweis ueber die vorhandene Zustellung."""
        try:
            original = kontext.get("original") or kontext.get("text") or ""
            self._kontingent_info = {
                "text": original, "bilder": list(self._aktuelle_bilder),
                "revolver_neustart": True,
                "bruecke_nummer": kontext.get("bruecke_nummer"),
                "block_nummer": kontext.get("block_nummer"),
                "eingang_datei": kontext.get("eingang_datei"),
                "modell_wunsch": None, "modell_grund": None,
                "quelle": self._laufender_quelle or "Eingabe",
                "zeit": self._laufender_zeit,
            }
            if bis is not None or bestaetigen:
                self._kontingent_info.update(
                    warte_grund=grund,
                    warte_ausfuehrer=warte_ausfuehrer,
                    modell_wunsch=self._laufender_modell_wunsch,
                    modell_grund=self._laufender_modell_grund,
                    modell_sticky=self._laufender_modell_sticky,
                    modell_hinweis=self._laufender_modell_hinweis,
                )
            if nur_claude or fortsetzen:
                self._kontingent_info["revolver"] = (kontext, nur_claude)
            if kontext.get("ausfallwechsel") and ausfallwechsel_lesen():
                status = self._ausfall_wartetext(kontext, grund)
                self._kontingent_info["warte_grund"] = status
            self._auftrag_lauf_beenden()
            self._auftrags_uhr.stop()
            try:
                self.balken.animation_stoppen()
            except Exception as fehler:  # noqa: BLE001
                log.exception("Anzeige beim Warten nicht aktualisiert: %s", fehler)
            if kontext.get("ausfallwechsel") and ausfallwechsel_lesen():
                pass
            elif bis is not None or bestaetigen:
                status = grund
            elif nur_claude:
                status = "Auftrag wartet wegen Qualitätsschutz auf Claude. Neuversuch in 10 Minuten."
            elif fortsetzen:
                status = "Keine weitere Patrone frei. Neuversuch in 10 Minuten."
            else:
                status = "Alle Patronen leer, nächster Versuch in 10 Minuten."
            self._zustand_zeigen("wartet_kontingent")
            self._taetigkeit_zeigen("wartet auf Kontingent")
            self._revolver_aktiv = ""
            self._revolver_status_zeigen(status)
            rueckkehr = bis if bis is not None else min(
                (b for _n, a, b in self._revolver_zustaende() if b), default=None)
            self._revolver_protokoll_schreiben(kontext, "Keine", "warten", grund, rueckkehr)
            self._verlauf_anhaengen(status, "hinweis")
            ansage = status if (bis is not None or bestaetigen or nur_claude or fortsetzen
                                or kontext.get("ausfallwechsel")) else (
                "Alle Patronen leer, ich versuche es alle 10 Minuten.")
            if warte_ausfuehrer in (None, "Claude"):
                ansage += _KONTINGENT_ENTSPERRHINWEIS
            self.sprecher.sprich(ansage, art="fehler")
            log.warning("Revolver wartet (%s): %s", grund, status)
            weckzeit = bis
            if (weckzeit is None and kontext.get("ausfallwechsel")
                    and ausfallwechsel_lesen()):
                weckzeit = rueckkehr
            warte_ms = (max(1, int((weckzeit - datetime.now()).total_seconds() * 1000))
                        if weckzeit is not None else NEUVERSUCH_SEKUNDEN * 1000)
            if bestaetigen:
                self._kontingent_uhr.stop()
            else:
                self._kontingent_uhr.start(min(warte_ms, 2_147_483_647))
            self._statusleiste_aktualisieren()
            try:
                if bis is not None:
                    self._letzter_bericht = status
                    self._letzter_bericht_pfad = self._bericht_datei_speichern()
                _fertigmeldung_starten(
                    self, kontext.get("block_nummer"), kontext.get("bruecke_nummer"),
                    "WARTET", status,
                    **({"bericht_pfad": self._letzter_bericht_pfad} if bis is not None else {}))
            except Exception as fehler:  # noqa: BLE001
                log.exception("Wartemeldung nicht zugestellt: %s", fehler)
            return True
        except Exception as fehler:  # noqa: BLE001
            log.exception("Warten bei leerem Revolver gescheitert: %s", fehler)
            self._kontingent_info = None
            return False

    def _extern_ausweichen(self, kontext: dict, kontingent: dict,
                           neu_beginnen: bool = False) -> bool:
        """Claude hat kein Kontingent mehr: startet den Auftrag auf dem ersten
        freien externen Bauer der Revolver-Reihenfolge (core/revolver.py).
        Schalter "kontingent_ausweichen_extern" (Standard an). Nicht bei
        Bildern im Auftrag (die erreichen den Bauer nicht). True, wenn ein
        Bauer uebernommen hat; sonst wird wie bisher gewartet."""
        try:
            werte = einstellungen_lesen()
            if not werte.get("kontingent_ausweichen_extern", True):
                log.info("Ausweichen auf externen Bauer ausgeschaltet")
                return False
            if kontext.get("bilder"):
                log.info("Kein Ausweichen auf externen Bauer: Auftrag enthaelt Bilder")
                return False
            jetzt = datetime.now()
            kontext.setdefault("original", kontext.get("text", ""))
            self._claude_leer_merken(kontingent, jetzt)
            kontext.setdefault("versucht", {})["Claude"] = "Kontingent"
            reihe, moeglich, qualitaet = self._revolver_auswahl(kontext, nach="Claude")
            if not reihe:
                kontext["bauer_zuletzt"] = "Claude"
                if kontext.get("ausfallwechsel") and self._ausfall_uebrig(kontext):
                    return self._revolver_warten(
                        kontext, "keine geeignete Patrone frei", fortsetzen=True)
                mit_ausfall = any(g.startswith("Ausfall") for g in kontext["versucht"].values())
                return (qualitaet or (moeglich and mit_ausfall)) and self._revolver_warten(
                    kontext, "keine geeignete Patrone frei", nur_claude=qualitaet,
                    fortsetzen=mit_ausfall)
            if neu_beginnen:
                self._revolver_wieder_starten()
            self._patrone_wechseln("Claude", reihe[0], "Kontingent", kontext)
            return True
        except Exception as fehler:  # noqa: BLE001
            log.exception("Ausweichen auf externen Bauer gescheitert: %s", fehler)
            return False

    def _kontingent_modell_wechseln(self, kontingent: dict) -> bool:
        """Schaltet bei erschoepftem Kontingent auf das naechste Modell der
        Reihenfolge (Einstellung "modell_reihenfolge", Standard Sonnet, Opus,
        Haiku; des Nutzers Wahl zuerst) und setzt den Auftrag sofort fort. Je
        Modell hoechstens ein Wechsel je Auftrag. True, wenn umgeschaltet
        wurde; False, wenn kein Modell mehr frei ist (dann wird gewartet)."""
        try:
            if kontingent.get("rate_limit_type") in ("five_hour", "seven_day"):
                # Fuenf-Stunden- und Wochenfenster gelten fuer alle Claude-
                # Modelle zugleich: ein anderes Claude-Modell wuerde nur
                # sofort wieder abgewiesen.
                log.info("Kontingent %s gilt fuer alle Claude-Modelle, kein Wechsel "
                         "innerhalb von Claude", kontingent.get("rate_limit_type"))
                return False
            faden = getattr(self, "faden", None)
            aktuell = kontingent.get("modell") or modellwechsel.kurzname(self.modell)
            self._modell_erschoepft.merken(aktuell, kontingent.get("resets_at"))
            self._kontingent_versucht.add(modellwechsel.kurzname(aktuell))
            if faden is None or self._kontingent_info is None:
                return False
            reihenfolge = modellwechsel.reihenfolge_lesen(
                einstellungen_lesen(), bevorzugt=self.modell)
            verfuegbar = [e.get("wert") for e in self.modelle if e.get("wert")]
            neu = modellwechsel.naechstes_modell(
                reihenfolge, aktuell, self._kontingent_versucht, verfuegbar,
                self._modell_erschoepft.aktuell())
            if neu is None:
                log.warning("Kein weiteres Modell frei (versucht: %s)",
                            sorted(self._kontingent_versucht))
                return False
            satz = f"Modell gewechselt: {aktuell} -> {neu} (Grund Kontingent)"
            self._kontingent_wechsel_hinweise.append(satz)
            self._kontingent_info["modell_wunsch"] = neu
            self._kontingent_info["modell_grund"] = "Kontingent erschöpft"
            log.warning(satz)
            self._status_zeigen(satz)
            self._verlauf_anhaengen(satz, "hinweis")
            self.sprecher.sprich(f"Kontingent erschöpft, weiter mit {neu}.", art="fehler")
            QTimer.singleShot(0, self._kontingent_fortsetzen)
            return True
        except Exception as fehler:  # noqa: BLE001
            log.exception("Modellwechsel bei Kontingent gescheitert: %s", fehler)
            return False

    @slot_geschuetzt
    def _kontingent_fortsetzen(self) -> None:
        """Vom Kontingent-Timer gerufen (_kontingent_pause_behandeln): setzt
        den pausierten Auftrag mit dem Fortsetzungs-Vorspann fort - in
        derselben Sitzung, wenn sie noch lebt, sonst verbindet
        core/sitzung.py (_neu_verbinden) von selbst neu, bevor der Auftrag
        gesendet wird.

        Block 80: vorher dieselbe Eingangsreihenfolge-Pruefung wie im
        Leerlauf (_naechstes_fremdes_projekt/_auto_projekt_pruefen) - sonst
        wuerde nach jeder Pause immer das zuletzt aktive Projekt fortgesetzt,
        auch wenn laut Eingangsordner ein anderes Projekt laenger wartet. Nur
        bei einem Auftrag aus dem Eingangsordner (eingang_datei gesetzt):
        seine Datei liegt bereits unveraendert in eingang/laeuft/ (Block 70,
        Teil A) und wird beim naechsten Oeffnen dieses Projekts von
        wieder_aufnehmen() erneut angestossen - ein von Hand eingegebener
        Auftrag ohne Eingangsdatei hat keine solche Ablage und wird deshalb
        immer fortgesetzt, sonst ginge er verloren."""
        if getattr(self, "_warteschlange_pausiert", False) is True:
            self._kontingent_fortsetzung_faellig = True
            return
        self._kontingent_fortsetzung_faellig = False
        info, self._kontingent_info = self._kontingent_info, None
        if info is None:
            # F8 (Not-Aus) hat die Pause inzwischen verworfen.
            return
        if "revolver" in info:
            kontext, nur_claude = info["revolver"]
            if nur_claude:
                jetzt = datetime.now()
                _revolver.konfigurieren(einstellungen_lesen())
                # Auch ein Claude-only-Neuversuch prüft die aktuelle Messung.
                if "Claude" in _revolver.anbieter_reihe(jetzt, self._claude_freigabe(jetzt)):
                    self._revolver_wieder_starten()
                    self._auto_anbieter_starten("Claude", kontext)
                    return
                self._revolver_warten(kontext, "Claude noch nicht frei", nur_claude=True)
            else:
                name = kontext["bauer_zuletzt"]
                reihe, moeglich, qualitaet = self._revolver_auswahl(kontext, nach=name)
                if reihe:
                    self._revolver_wieder_starten()
                    if reihe[0] == name:
                        self._revolver_gewaehlt(name, "wahl", "Sperre beendet", kontext)
                        self._auto_anbieter_starten(name, kontext)
                    else:
                        self._patrone_wechseln(name, reihe[0], kontext["versucht"][name], kontext)
                elif (not kontext.get("gestartet") or qualitaet or moeglich or
                      (kontext.get("ausfallwechsel") and self._ausfall_uebrig(kontext))):
                    self._revolver_warten(kontext, "keine weitere Patrone frei",
                                         nur_claude=qualitaet, fortsetzen=True)
                else:
                    grund = "Alle geeigneten Patronen versucht, Auftrag fehlgeschlagen."
                    bericht = grund + "\n\nVersuchte Patronen:\n" + "\n".join(
                        f"- {patrone}: {ursache}" for patrone, ursache in kontext["versucht"].items())
                    self._bauer_kontext = {k: v for k, v in kontext.items() if k != "bauer"}
                    self._bauer_fertig({"grund": grund, "bericht": bericht})
            return
        if info.get("eingang_datei") is not None:
            projekt = self._naechstes_fremdes_projekt()
            if projekt is not None and not _arbeitet_noch(self):
                log.info(
                    "Kontingent-Pause vorbei, aber Projekt %s wartet laenger in der "
                    "Eingangsreihenfolge - wechsle, statt eigenen Auftrag fortzusetzen",
                    projekt.name,
                )
                self._statusleiste_aktualisieren()
                QTimer.singleShot(
                    0, lambda zielprojekt=projekt: self._auto_projekt_wechseln(zielprojekt))
                return
        log.info("Kontingent-Pause vorbei, setze Auftrag fort")
        text = info["text"] if info.get("revolver_neustart") else KONTINGENT_VORSPANN + info["text"]
        self._auftrag_starten(
            text, info["bilder"], ansagen=False,
            bruecke_nummer=info["bruecke_nummer"], block_nummer=info["block_nummer"],
            eingang_datei=info.get("eingang_datei"),
            modell_wunsch=info.get("modell_wunsch"), modell_grund=info.get("modell_grund"),
            quelle=info.get("quelle") or "Eingabe", zeit=info.get("zeit"),
            modell_sticky=info.get("modell_sticky"),
            modell_hinweis=info.get("modell_hinweis") or
            "\n".join(getattr(self, "_kontingent_wechsel_hinweise", [])),
        )

    def _bericht_bauen(self, bilanz: dict, block_nummer: int | None = None,
                        modell_hinweis: str = "") -> str:
        """Baut den Bericht für die Zwischenablage: Auftrag, Antwort, geänderte
        Dateien und Tokenverbrauch des letzten Aufrufs. Trug der Auftrag eine
        Blocknummer (core/bloecke.py, "Block N" - die Zeile selbst wurde vor
        der Übergabe an Claude Code entfernt), steht sie hier im Kopf, sonst
        fehlte sie im Bericht ganz. `modell_hinweis` (Block 649) ist nur bei
        einer unbekannten oder gescheiterten "#MODELL#"-Zeile gesetzt."""
        teile = [f"Projekt: {self.projekt.name}",
                 f"Zeit: {datetime.now():%d.%m.%Y %H:%M}"]
        if bilanz.get("ausfuehrer") == claude_openrouter.NAME:
            teile.insert(0, f"Ausführer: {claude_openrouter.NAME}")
            kosten = bilanz.get("kosten_usd")
            kosten_text = f"{kosten:.4f} USD" if kosten is not None else "nicht verfügbar"
            teile.append(f"Auftragskosten: {kosten_text}")
            for modell, betrag in bilanz.get("openrouter_kosten_je_modell", {}).items():
                betrag_text = f"{betrag:.4f} USD" if betrag is not None else "nicht verfügbar"
                teile.append(f"- {modell}: {betrag_text}")
            if bilanz.get("openrouter_modellwechsel"):
                teile.append(bilanz["openrouter_modellwechsel"])
            stand = bilanz.get("tagesverbrauch_openrouter")
            if stand is not None:
                teile.append(f"OpenRouter-Tagesverbrauch: {stand['verbrauch']:.2f} / "
                             f"{stand['limit']:g} USD")
        if block_nummer is not None:
            teile.append(f"Block: {block_nummer}")
        teile.append("")
        if bilanz.get("werkzeugbericht"):
            teile += [bilanz["werkzeugbericht"], ""]
        for vermerk in bilanz.get("aktionsberichte", ()):
            teile += [vermerk, ""]
        teile += ["Auftrag:", self.letzter_auftrag or "—", ""]
        teile += ["Antwort:", bilanz.get("antwort") or "—", ""]

        if bilanz.get("fehler"):
            teile += ["Fehler:", str(bilanz["fehler"]), ""]
        elif bilanz.get("abgebrochen"):
            teile += ["Abgebrochen.", ""]

        for vermerk in _abschluss_hinweise(bilanz, fuer_bericht=True):
            teile += [vermerk, ""]

        if modell_hinweis:
            teile += [modell_hinweis, ""]

        geaendert = bilanz.get("geaendert") or []
        teile.append("Geänderte Dateien:")
        teile += [f"- {pfad}" for pfad in geaendert] if geaendert else ["- keine"]
        teile.append("")

        verbrauch = self.letzter_verbrauch
        if verbrauch:
            teile += [
                "Tokenverbrauch (ohne Cache gerechnet):",
                f"- Sitzung gesamt: {zahl_lang(verbrauch.get('sitzung', 0))}",
                f"- letzter Aufruf: {zahl_lang(verbrauch.get('gesamt', 0))}",
                f"- letzter Aufruf, Eingabe: {zahl_lang(verbrauch.get('eingabe', 0))}",
                f"- letzter Aufruf, Ausgabe: {zahl_lang(verbrauch.get('ausgabe', 0))}",
                f"- letzter Aufruf, Cache gelesen: {zahl_lang(verbrauch.get('cache_gelesen', 0))}",
                f"- letzter Aufruf, Cache erstellt: {zahl_lang(verbrauch.get('cache_erstellt', 0))}",
            ]
        else:
            teile.append("Tokenverbrauch: keine Daten")
        teile.append("")
        # Block 649/662, Punkt 9: nennt mit voller Versionsbezeichnung das
        # Modell, mit dem dieser Auftrag tatsaechlich lief - unabhaengig
        # davon, ob es die Voreinstellung (Sonnet), eine "#MODELL#"-Zeile
        # oder die Hochstufung nach Fehlschlaegen war.
        faden = getattr(self, "faden", None)
        sitzung = getattr(faden, "sitzung", None) if faden else None
        modell_name = getattr(self, "_laufendes_claude_modell", "") or (
            sitzung.modell_name if sitzung else "")
        lang, _kurz = anzeige_name(modell_name) if modell_name else anzeige_name(self.modell)
        teile.append(f"Modell: {bilanz.get('openrouter_modell', lang)}")
        schluss = fehlerbilanz.block(bilanz.get("bilanz"))
        if schluss:
            teile += ["", schluss]  # Fehlerbilanz: ein Block ganz unten (core/fehlerbilanz.py)
        if bilanz.get("qualitaetsbericht"):
            teile += ["", bilanz["qualitaetsbericht"]]
        return "\n".join(teile).strip() + "\n"

    def _bericht_fuer_block_vorhanden(self, block_nummer: int) -> bool:
        """Block 70, Nachbesserung: True, wenn unter .cwb/bericht/ schon ein
        gespeicherter Bericht mit der Kopfzeile "Block: {block_nummer}"
        liegt (siehe _bericht_bauen) - Grundlage fuer die Sicherung in
        core/eingangsordner.py wieder_aufnehmen() gegen einen Auftrag, der in
        Wahrheit schon fertig war. Scheitert das Lesen eines einzelnen
        Berichts (beschaedigtes ZIP, Zugriffsfehler), gilt das als kein
        Treffer fuer diese Datei, sonst wird einfach weitergesucht."""
        ordner = self.projekt.pfad / BERICHT_UNTERORDNER
        if not ordner.is_dir():
            return False
        kennung = f"Block: {block_nummer}"
        try:
            dateien = [p for p in ordner.iterdir()
                       if p.is_file() and p.suffix.lower() in (".zip", ".txt")]
        except OSError:
            return False
        for pfad in dateien:
            try:
                if pfad.suffix.lower() == ".zip":
                    with zipfile.ZipFile(pfad) as archiv:
                        texte = [archiv.read(name).decode("utf-8", errors="ignore")
                                 for name in archiv.namelist()]
                else:
                    texte = [pfad.read_text(encoding="utf-8", errors="ignore")]
            except (OSError, zipfile.BadZipFile):
                continue
            if any(kennung in text for text in texte):
                return True
        return False

    def _bericht_datei_speichern(self) -> Path | None:
        """Speichert den zuletzt gebauten Bericht (self._letzter_bericht)
        zusaetzlich unter .cwb/bericht/, mit Datum und Uhrzeit im Dateinamen.
        Steht der Schalter "Bericht als ZIP-Datei" an (Standard), liegt der
        Text als ZIP darin - das kommt beim Hochladen in den Chat
        zuverlaessiger an als eine lose Textdatei. Steht er aus, wird die
        Textdatei direkt abgelegt. Raeumt danach alte Berichte weg."""
        ordner = self.projekt.pfad / BERICHT_UNTERORDNER
        try:
            ordner.mkdir(parents=True, exist_ok=True)
        except OSError as fehler:
            log.error("Berichtordner nicht anlegbar: %s", fehler)
            return None
        name = f"{datetime.now():%Y-%m-%d_%H-%M-%S}"
        als_zip = einstellungen_lesen().get("bericht_als_zip", True)
        ziel = ordner / (f"{name}.zip" if als_zip else f"{name}.txt")
        try:
            if als_zip:
                with zipfile.ZipFile(ziel, "w", compression=zipfile.ZIP_DEFLATED) as archiv:
                    archiv.writestr(f"{name}.txt", self._letzter_bericht)
            else:
                ziel.write_text(self._letzter_bericht, encoding="utf-8")
        except (OSError, zipfile.BadZipFile) as fehler:
            log.error("Berichtdatei nicht schreibbar: %s", fehler)
            return None
        log.info("Bericht als Datei gespeichert: %s", ziel)
        self._berichte_aufraeumen(ordner, behalten=ziel)
        return ziel

    @staticmethod
    def _berichte_aufraeumen(ordner: Path, behalten: Path) -> None:
        """Laesst die juengsten BERICHTE_BEHALTEN Berichtdateien liegen und
        loescht den Rest - Textdateien aus der Zeit vor dem ZIP eingeschlossen.
        Die Namen beginnen mit dem Zeitstempel, deshalb reicht Sortieren nach
        Namen. `behalten` bleibt in jedem Fall stehen."""
        try:
            dateien = sorted(
                p for p in ordner.iterdir()
                if p.is_file() and p.suffix.lower() in (".zip", ".txt")
            )
        except OSError as fehler:
            log.warning("Berichtordner nicht lesbar: %s", fehler)
            return
        alte = [p for p in dateien[:-BERICHTE_BEHALTEN] if p != behalten]
        for datei in alte:
            try:
                datei.unlink()
            except OSError as fehler:
                log.warning("Alter Bericht nicht loeschbar: %s (%s)", datei, fehler)
        if alte:
            log.info("Alte Berichte entfernt: %s, %s bleiben", len(alte), BERICHTE_BEHALTEN)

    def _berichtordner_oeffnen(self) -> None:
        """Oeffnet den Ordner mit den Berichtdateien im Explorer, damit die
        zuletzt gespeicherte Datei sofort hochgeladen werden kann."""
        ordner = self.projekt.pfad / BERICHT_UNTERORDNER
        if not ordner.is_dir():
            log.warning("Berichtordner fehlt: %s", ordner)
            self.sprecher.sprich("Es gibt noch keinen gespeicherten Bericht.",
                                 art="fehler")
            return
        try:
            if sys.platform == "win32":
                os.startfile(str(ordner))  # noqa: S606
            elif not QDesktopServices.openUrl(QUrl.fromLocalFile(str(ordner))):
                raise OSError("Kein Dateimanager erreichbar")
        except OSError as fehler:
            log.exception("Dateimanager nicht zu öffnen (%s): %s", ordner, fehler)
            self.sprecher.sprich("Der Ordner ließ sich nicht öffnen.", art="fehler")
            return
        log.info("Berichtordner geöffnet: %s", ordner)
        self.sprecher.sprich("Berichtordner geöffnet.", art="meldung")

    @slot_geschuetzt
    def _bericht_erneut_kopieren(self) -> None:
        """F6: legt den Bericht des letzten Auftrags noch einmal als Text in
        die Zwischenablage, egal was inzwischen dort lag. Fuer die Datei gibt
        es die eigene Taste Strg+F7 (_berichtdatei_kopieren)."""
        if not self._letzter_bericht:
            self.sprecher.sprich("Es gibt noch keinen Bericht.", art="fehler")
            return
        if not zielfenster._in_zwischenablage_legen(self._letzter_bericht):
            self.sprecher.sprich("Bericht konnte nicht kopiert werden.", art="fehler")
            return
        log.info("Bericht-Text erneut in die Zwischenablage gelegt (F6)")
        self.sprecher.sprich("Bericht-Text liegt jetzt in der Zwischenablage.",
                             art="meldung")

    @slot_geschuetzt
    def _berichtdatei_kopieren(self) -> None:
        """Strg+F7: legt die zuletzt gespeicherte Berichtdatei noch einmal als
        Dateiverweis in die Zwischenablage, egal was inzwischen dort lag - so
        laesst sie sich mit Strg+V direkt als Anhang einfuegen."""
        if not self._letzter_bericht_pfad or not self._letzter_bericht_pfad.exists():
            self.sprecher.sprich("Es gibt noch keine gespeicherte Berichtdatei.",
                                 art="fehler")
            return
        if not datei_in_zwischenablage(self._letzter_bericht_pfad):
            self.sprecher.sprich("Bericht-Datei konnte nicht kopiert werden.",
                                 art="fehler")
            return
        log.info("Berichtdatei erneut in die Zwischenablage gelegt: %s",
                 self._letzter_bericht_pfad)
        self.sprecher.sprich("Bericht-Datei liegt jetzt in der Zwischenablage.",
                             art="meldung")

    # -- Bedienung ----------------------------------------------------------

    @slot_geschuetzt
    def _aus_zwischenablage(self) -> None:
        """F7: holt den Text aus der Zwischenablage, sagt die erkannte
        Auftragsart an und schickt ihn sofort ab.

        Notweg von Hand: gewoehnlich holt der Waechter markierte Auftraege von
        selbst, darum gibt es dafuer keine Kachel mehr. Die erste Zeile im Log
        ist der Beleg, dass die Taste ueberhaupt ankommt - vorher
        (Strg+Umschalt+V) verschluckten die Textfelder sie.

        Die Zwischenablage wird sofort nach dem Lesen geleert - sonst faende
        der Waechter zwei Sekunden spaeter denselben Text noch vor und hielte
        ihn faelschlich fuer einen neuen, zweiten Auftrag. Die Dublettensperre
        (`_dublette_abgewiesen`) prueft hier genauso wie beim Waechter - F7
        ist kein Weg an ihr vorbei."""
        log.info("Aus Zwischenablage aufgerufen (F7)")
        try:
            zwischenablage = QGuiApplication.clipboard()
            text = zwischenablage.text()
        except Exception as fehler:  # noqa: BLE001
            log.exception("Zwischenablage nicht lesbar: %s", fehler)
            self.sprecher.sprich("Zwischenablage konnte nicht gelesen werden.",
                                 art="fehler")
            return
        if not text.strip(RANDZEICHEN):
            log.info("Zwischenablage leer")
            self.sprecher.sprich("Zwischenablage ist leer.", art="fehler")
            return
        try:
            zwischenablage.clear()
        except Exception as fehler:  # noqa: BLE001
            log.exception("Zwischenablage nicht leerbar: %s", fehler)
        art, inhalt = markierung_erkennen(text)
        inhalt, modell_sticky, modell_hinweis = self._modell_zeile_verarbeiten(art, inhalt)
        log.info(
            "Zwischenablage: %d Zeichen, Art %r, Inhalt %d Zeichen",
            len(text), art or "ohne Markierung", len(inhalt),
        )
        block_angesagt = False
        block_nummer = None
        if art:
            inhalt, weiter, block_angesagt, block_nummer = self._block_verarbeiten(art, inhalt)
            if not weiter:
                return
        if art == "bild":
            # #BILD# fuellt nie das Eingabefeld: die Markierung allein loest
            # schon aus, kein Inhalt noetig. Keine Dublettenpruefung: ein
            # Bildschirmabzug ohne Inhalt ist zwangslaeufig jedes Mal
            # derselbe Text und laeuft immer sofort.
            if not block_angesagt:
                self.sprecher.sprich("Auftrag erhalten.", art="auftrag")
            self._bild_markierung(block_nummer=block_nummer, quelle="Zwischenablage")
            return
        if art in ("run", "admin"):
            # #run# und #admin# fuellen nie das Eingabefeld: sie laufen direkt
            # im Terminal, ohne Claude Code, und ohne Dublettenpruefung -
            # diese Befehle laufen immer sofort, auch wiederholt.
            if not block_angesagt:
                self.sprecher.sprich("Auftrag erhalten.", art="auftrag")
            self._terminal_markierung(art, inhalt, block_nummer=block_nummer,
                                       quelle="Zwischenablage")
            return
        if self._dublette_abgewiesen(art, inhalt):
            return
        if not inhalt:
            # Nur die Markierung, kein Auftrag darunter: dann gilt der ganze
            # Text als Auftrag, damit nichts stillschweigend verlorengeht.
            inhalt = text.strip(RANDZEICHEN)
            art = ""
        ansage = (
            "Code-Auftrag erkannt." if art == "code" else "Auftrag ohne Markierung."
        )
        self._absenden(vorspann=f"Aus Zwischenablage. {ansage}", art=art, inhalt=inhalt,
                        block_angesagt=block_angesagt, block_nummer=block_nummer,
                        modell_sticky=modell_sticky, modell_hinweis=modell_hinweis)

    @slot_geschuetzt
    def _ablage_auftrag(self, art: str, inhalt: str) -> None:
        """Der Wächter hat einen markierten Auftrag gefunden. #run# und
        #admin# laufen direkt im Terminal, #BILD# holt direkt den Screenshot -
        alle drei ohne Eingabefeld, ohne Claude Code und ohne
        Dublettenpruefung, sie laufen immer sofort. Nur #code# und Auftraege
        ohne Markierung gehen an Claude Code und werden vorher durch die
        Dublettensperre (`_dublette_abgewiesen`) geprueft, dann ueber
        _absenden, mit Art und Inhalt direkt uebergeben statt ueber das
        Eingabefeld neu geparst - sonst ginge die Markierung dabei verloren.
        Die Zwischenablage ist zu diesem Zeitpunkt schon geleert (siehe
        ablagewaechter.py)."""
        inhalt, modell_sticky, modell_hinweis = self._modell_zeile_verarbeiten(art, inhalt)
        inhalt, weiter, block_angesagt, block_nummer = self._block_verarbeiten(art, inhalt)
        if not weiter:
            return
        if art == "bild":
            # Keine Dublettenpruefung: siehe _aus_zwischenablage.
            if not block_angesagt:
                self.sprecher.sprich("Auftrag erhalten.", art="auftrag")
            self._bild_markierung(block_nummer=block_nummer, quelle="Zwischenablage")
            return
        if art in ("run", "admin"):
            # Keine Dublettenpruefung: siehe _aus_zwischenablage.
            if not block_angesagt:
                self.sprecher.sprich("Auftrag erhalten.", art="auftrag")
            self._terminal_markierung(art, inhalt, block_nummer=block_nummer,
                                       quelle="Zwischenablage")
            return
        if self._dublette_abgewiesen(art, inhalt):
            return
        self._absenden(vorspann="Auftrag angenommen.", art=art, inhalt=inhalt,
                        block_angesagt=block_angesagt, block_nummer=block_nummer,
                        modell_sticky=modell_sticky, modell_hinweis=modell_hinweis)

    def _eingang_auftrag(self, auftrag) -> None:
        """Duenner, ABSICHTLICH nicht mit @slot_geschuetzt versehener
        Vorspann vor `_eingang_auftrag_geschuetzt`: prueft, ob das Terminal
        (#run#/#admin#) oder der Screenshot-Weg (#BILD#) gerade belegt ist,
        und wirft dann AuftragSpaeter. @slot_geschuetzt faengt JEDE Ausnahme
        ab und verschluckt sie - stuende es hier, wuerde
        core.eingangsordner.verarbeiten() die Ausnahme nie zu sehen bekommen
        und die Datei faelschlich als erledigt gelten. Anders als
        `_ablage_auftrag` darf ein Auftrag aus dem Eingangsordner nie
        verloren gehen: `verarbeiten()` legt die Datei bei AuftragSpaeter
        unverarbeitet zurueck, der naechste Blick des Waechters versucht sie
        erneut, sobald die Ressource frei ist."""
        art = auftrag.art
        if getattr(self, "_warteschlange_pausiert", False) is True and art in ("run", "admin", "bild"):
            raise AuftragSpaeter("Warteschlange pausiert")
        if art == "bild" and self._bild_faden is not None and self._bild_faden.isRunning():
            raise AuftragSpaeter("Screenshot-Weg belegt")
        if art in ("run", "admin") and self._terminal_faden is not None \
                and self._terminal_faden.isRunning():
            raise AuftragSpaeter("Terminal belegt")
        self._eingang_auftrag_geschuetzt(auftrag)

    @slot_geschuetzt
    def _eingang_auftrag_geschuetzt(self, auftrag) -> None:
        """Der eigentliche Eingangsordner-Auftrag, abgesichert durch
        @slot_geschuetzt wie jeder andere Qt-Slot - die Belegt-Pruefung dafuer
        steht in `_eingang_auftrag` davor (siehe dort). Sonst identisch zu
        `_ablage_auftrag`: gleiche Blocknummern-, Dubletten- und
        Projektpruefung; nur `vorspann` nennt zusaetzlich die Quelle.

        Kommt der Auftrag von der Bruecke (core/bruecke.py, Vorhaben
        "Bruecke" Stufe B3, `auftrag.quelle == "bruecke"`), wird zusaetzlich
        seine `auftrag_nummer` mitgefuehrt - sie kommt am Ende bei
        `_fertig`/`_terminal_fertig`/`_bild_fertig` wieder heraus und sorgt
        dort fuer den Bericht-Upload - und die Blockansage nennt "Claude" als
        Quelle, weil sie es dort tatsaechlich ist."""
        art, inhalt = auftrag.art, auftrag.inhalt
        von_bruecke = auftrag.quelle == QUELLE_BRUECKE
        bruecke_nummer = auftrag.auftrag_nummer if von_bruecke else None
        log.info(
            "Eingangsordner: Auftrag erhalten (Quelle %s, Projekt %r, Art %s, %d Zeichen)",
            auftrag.quelle, auftrag.projekt, art or "ohne Markierung", len(inhalt),
        )
        if von_bruecke:
            log.info("Brücke: Auftrag gestartet (Nummer %s, Art %s)",
                      bruecke_nummer, art or "ohne Markierung")
        inhalt, modell_sticky, modell_hinweis = self._modell_zeile_verarbeiten(art, inhalt)
        inhalt, weiter, block_angesagt, block_nummer = self._block_verarbeiten(
            art, inhalt, herkunft="von Claude" if von_bruecke else "")
        if not weiter:
            # Unvollstaendiger Block, vormerkt als self._pending_block - F5/
            # Escape braucht eine anwesende Person, die ein Eingangsordner-
            # oder Bruecken-Auftrag nicht hat. Die Datei bliebe sonst fuer
            # immer in laeuft/ liegen und wuerde bei jedem Neustart erneut
            # als unvollstaendig vorgemerkt.
            if auftrag.datei is not None:
                verwerfen(auftrag.datei, "Block kam unvollständig an, braucht Eingabe vor Ort")
            return
        quelle_anzeige = "Brücke" if von_bruecke else "Eingang"
        if art == "bild":
            if not block_angesagt:
                self.sprecher.sprich("Auftrag erhalten.", art="auftrag")
            self._bild_markierung(bruecke_nummer=bruecke_nummer, eingang_datei=auftrag.datei,
                                   block_nummer=block_nummer, quelle=quelle_anzeige)
            return
        if art in ("run", "admin"):
            if not block_angesagt:
                self.sprecher.sprich("Auftrag erhalten.", art="auftrag")
            self._terminal_markierung(art, inhalt, bruecke_nummer=bruecke_nummer,
                                       eingang_datei=auftrag.datei, block_nummer=block_nummer,
                                       quelle=quelle_anzeige)
            return
        if self._dublette_abgewiesen(art, inhalt):
            return
        self._absenden(vorspann=f"Auftrag aus dem Eingangsordner ({auftrag.quelle}).",
                        art=art, inhalt=inhalt, block_angesagt=block_angesagt,
                        bruecke_nummer=bruecke_nummer, block_nummer=block_nummer,
                        projekt_vorgegeben=auftrag.projekt, eingang_datei=auftrag.datei,
                        modell_sticky=modell_sticky, modell_hinweis=modell_hinweis)

    def _eingang_fremde_melden(self, projekte: dict) -> None:
        """Rueckruf des Eingangswaechters (core/eingangsordner.py, Block 63):
        `projekte` ist Projektname -> Anzahl der wartenden Auftragsdateien,
        die nicht zum hier offenen Projekt passen. Die Kopfzeilenanzeige wird
        bei jedem Blick aktualisiert; gesprochen wird nur einmal je neuer
        Wartestellung und nur, solange gerade kein eigener Auftrag laeuft -
        sonst wuerde die Ansage mitten in eine laufende Antwort platzen."""
        if not hasattr(self, "ausgabekopf"):
            # Eingangswaechter.starten() blickt sofort einmal nach (siehe
            # core/eingangsordner.py) - zu diesem Zeitpunkt in _aufbauen()
            # existiert die Kopfzeile noch nicht. Der naechste Blick
            # (PRUEF_ABSTAND_MS) holt die Anzeige nach.
            return
        try:
            self.ausgabekopf.eingang_fremde_zeigen(projekte)
            # Block 82: derselbe periodische Blick des Eingangswaechters
            # aktualisiert auch "Wartet: ..." - eigene (oder unspezifische)
            # und fremde liegen gebliebene Auftragsdateien aendern sich sonst
            # ohne eigenes Signal (siehe _wartet_kennungen).
            self._statusleiste_aktualisieren()
            namen = frozenset(projekte.keys())
            if not namen:
                self._eingang_fremde_angesagt = frozenset()
            elif namen != self._eingang_fremde_angesagt and not self._auftrag_laeuft:
                self._eingang_fremde_angesagt = namen
                geordnet = sorted(namen)
                ziel = geordnet[0] if len(geordnet) == 1 else \
                    ", ".join(geordnet[:-1]) + " und " + geordnet[-1]
                self.sprecher.sprich(f"Es warten Aufträge für Projekt {ziel}.",
                                      unterbrechen=False, art="hinweis")
        except Exception as fehler:  # noqa: BLE001
            log.exception("Fremde Projekte im Eingang nicht gemeldet: %s", fehler)
        self._auto_projekt_pruefen()

    def _naechstes_fremdes_projekt(self) -> Projekt | None:
        """Liefert das Projekt des aeltesten wartenden Eingangs-/Bruecken-
        Auftrags, der nicht zum hier offenen Projekt passt (core/
        eingangsordner.py, naechste_fremde_projekt_datei) - None, wenn keiner
        wartet, der Schalter "Automatisch Projekt wechseln" aus ist oder das
        genannte Projekt unbekannt ist (dann nur einmalig angesagt). Block
        80: gemeinsame Grundlage fuer den Leerlauf-Wechsel
        (_auto_projekt_pruefen) UND die Pruefung beim Ende einer Kontingent-
        Pause (_kontingent_fortsetzen) - beide muessen dieselbe
        Eingangsreihenfolge befolgen, nicht nur der Leerlauf."""
        if not einstellungen_lesen().get("auto_projektwechsel", True):
            self.balken.fehlt_zeigen("")
            return None
        projekt = None
        while (ziel_roh := naechste_fremde_projekt_datei(self.projekt.name)) is not None:
            bekannte = projekte_finden()
            projekt = next(
                (p for p in bekannte if projekt_gleichwertig(p.name, ziel_roh)), None
            )
            # Eine leere Projektliste heisst Lesefehler, nicht "unbekannt".
            if projekt is not None or not bekannte:
                break
            anzahl = unbekannte_beiseitelegen(ziel_roh)
            if not anzahl:
                break
            self._unbekannte_melden(ziel_roh, anzahl)
        urteil = fremdprojekt_entscheiden(
            ziel_roh, projekt is not None, self._wechsel_erlaubt(),
            self._auto_projekt_unbekannt_angesagt, still=bool(self._auftrag_laeuft))
        self._auto_projekt_unbekannt_angesagt = urteil.angesagt
        self.balken.fehlt_zeigen(ziel_roh if urteil.aktion == "fehlt" else "")
        if urteil.aktion == "fehlt" and urteil.ansage:
            log.warning("Eingang: Auftrag fuer unbekanntes Projekt wartet: %s", ziel_roh)
            self.sprecher.sprich(urteil.ansage, unterbrechen=False, art="hinweis")
        return projekt

    def _unbekannte_melden(self, ziel: str, anzahl: int) -> None:
        wort = "Ein Auftrag" if anzahl == 1 else f"{anzahl} Aufträge"
        verb = "wurde" if anzahl == 1 else "wurden"
        satz = (f"{wort} für das unbekannte Projekt {ziel} {verb} beiseitegelegt, "
                "im Eingang unter abgelehnt. Bitte mit richtigem Projektnamen neu senden.")
        log.warning("Eingang: %s", satz)
        self._verlauf_anhaengen(satz, "hinweis")
        self._status_zeigen(satz)
        self.sprecher.sprich(satz, unterbrechen=False, art="hinweis")

    def _wechsel_erlaubt(self) -> bool:
        """Wahr, wenn jetzt kein Auftrag laeuft und nichts den Wechsel sperrt."""
        return not (getattr(self, "_warteschlange_pausiert", False) is True
                    or self._auftrag_laeuft or self._warteschlange
                    or self._kontingent_info is not None
                    or self.frage_offen or self.wechselt or _arbeitet_noch(self))

    def _auto_projekt_pruefen(self) -> None:
        """Block 70, Teil C: wechselt im Leerlauf von selbst zu einem anderen
        bekannten Projekt, sobald dort der aelteste wartende Auftrag aus
        Eingang oder Bruecke wartet (_naechstes_fremdes_projekt) - wie F9,
        nur ohne eigenes Zutun. Aufgerufen nach jedem Blick des
        Eingangswaechters (_eingang_fremde_melden), auch dann, wenn gerade
        kein eigener Auftrag lief. Kein Wechsel, solange ein eigener Auftrag
        laeuft, die Warteschlange nicht leer ist, eine Kontingent-Pause
        laeuft, eine Rueckfrage offen ist oder ein Wechsel schon im Gang ist
        - sonst verschwaende das Fenster unter der Hand, waehrend noch etwas
        darauf wartet."""
        # Zuerst entscheiden (Band "Projekt X fehlt", Ansage), auch wenn
        # gerade etwas laeuft; gewechselt wird nur im Leerlauf. Der Waechter
        # blickt alle paar Sekunden erneut, so wird nach dem Leerlauf
        # nachgeholt, was vorher warten musste.
        projekt = self._naechstes_fremdes_projekt()
        if projekt is None or not self._wechsel_erlaubt():
            return
        # Ueber den Ereignisumlauf entkoppelt, statt den Wechsel (der dieses
        # Fenster schliesst) noch innerhalb des Waechter-Rueckrufs
        # auszufuehren, aus dem diese Methode selbst aufgerufen wird.
        QTimer.singleShot(0, lambda zielprojekt=projekt: self._auto_projekt_wechseln(zielprojekt))

    def _auto_projekt_wechseln(self, projekt: Projekt) -> None:
        """Fuehrt den in `_auto_projekt_pruefen` entschiedenen Wechsel aus -
        derselbe Ablauf wie `_projekt_wechseln` (F9), nur ohne die
        Projektwahl zu zeigen: `Start._oeffnen` oeffnet das Zielprojekt
        direkt."""
        if getattr(self, "_warteschlange_pausiert", False) is True:
            return
        # Zwei Waechter-Uhren koennen den Wechsel doppelt vormerken. Ein
        # zweiter Lauf oeffnete ein zweites Fenster und startete den Auftrag
        # ein zweites Mal.
        if (getattr(self, "wechselt", False) is True
                or getattr(self, "_schliesst", False) is True
                or _arbeitet_noch(self)):
            return
        log.info("Automatischer Projektwechsel zu %s", projekt.name)
        self.sprecher.sprich(f"Wechsle zu Projekt {projekt.name}.", art="immer")
        self.wechselt = True
        if self in OFFENE_FENSTER:
            OFFENE_FENSTER.remove(self)
        try:
            self.faden.beenden()
            self.faden.wait(5000)
        except Exception as fehler:  # noqa: BLE001
            log.exception("Faden beim automatischen Projektwechsel nicht beendet: %s", fehler)
        self.start_fenster = Start(self.sprecher, Werkbank, automatisch=False)
        self.start_fenster.projekt_oeffnen(projekt)
        self.close()

    # -- Bruecke (core/bruecke.py, Vorhaben "Bruecke" Stufe B3) ----------------

    # Zustand der Bruecke. Klassenwerte, damit auch ein nur teilweise
    # aufgebautes Fenster (Tests) sie kennt.
    _bruecke_bekannt = None          # zuletzt angewendeter Schalterstand
    _bruecke_quelle = None           # wer gerade umschaltet (fuer das Log)
    _bruecke_not_aus = False         # aus durch Not-Aus: bewusst, keine Warnung
    _bruecke_wartende = 0
    _bruecke_zaehl_faden = None
    _bruecke_zaehl_uhr = None
    _bruecke_zaehler_objekt = None
    _bruecke_warnung_objekt = None

    def _bruecke_zaehler(self) -> WarteZaehler:
        if self._bruecke_zaehler_objekt is None:
            self._bruecke_zaehler_objekt = WarteZaehler()
        return self._bruecke_zaehler_objekt

    def _bruecke_warnung(self) -> BrueckenWarnung:
        if self._bruecke_warnung_objekt is None:
            self._bruecke_warnung_objekt = BrueckenWarnung()
        return self._bruecke_warnung_objekt

    def _bruecke_zustand_anwenden(self, quelle: str | None = None) -> None:
        """Bringt Thread und Kopfzeile auf den Stand des Schalters
        "bruecke_aktiv" (einstellungen.json; fehlt er, gilt AUS). Aufgerufen
        beim Start, nach dem Schliessen der Einstellungen (F12), von
        `_bruecke_umschalten` und vom Not-Aus. Jede Aenderung des Standes
        steht im Log: alter und neuer Wert und die Quelle (Start,
        Umschalt+F8, Chip, F12, Not-Aus, Datei)."""
        an = bruecke_aktiv_lesen(einstellungen_lesen())
        quelle = quelle or self._bruecke_quelle or (
            "Start" if self._bruecke_bekannt is None else "Datei")
        self._bruecke_quelle = None
        alt = self._bruecke_bekannt
        if alt is None or alt != an:
            log.info("Brücke-Schalter: %s -> %s, Quelle %s",
                     "unbekannt" if alt is None else ("an" if alt else "aus"),
                     "an" if an else "aus", quelle)
        if alt is None:
            self._bruecke_standard_festhalten()
        self._bruecke_bekannt = an
        if an:
            self._bruecke_not_aus = False
            self._bruecke_wartende = 0
            self._bruecke_zaehler().leeren()
            self._bruecke_warnung().zuruecksetzen()
        elif alt is not False:
            # Frisch auf "aus": gleich zaehlen, nicht erst nach 20 s.
            self._bruecke_zaehler().leeren()
            self._bruecke_warnung().zuruecksetzen()
            self._bruecke_zaehlen_starten()
        self._bruecke_anzeigen()
        if an:
            self._bruecke_starten()
        else:
            self._bruecke_stoppen()
        self._bruecke_uhr_sicherstellen()

    def _bruecke_standard_festhalten(self) -> None:
        """Beim Start: fehlt der Schluessel in einer vorhandenen, lesbaren
        Datei, wird der Standard AUS ausdruecklich eingetragen, damit auch die
        Einstellungsseite (F12) den richtigen Stand zeigt. Eine kaputte oder
        fehlende Datei bleibt unberuehrt."""
        try:
            werte = einstellungen_lesen()
            if ("bruecke_aktiv" in werte or getattr(werte, "_lesefehler", False)
                    or not EINSTELLUNGEN_DATEI.exists()):
                return
            werte["bruecke_aktiv"] = False
            einstellungen_schreiben(werte)
        except Exception as fehler:  # noqa: BLE001
            log.exception("Brücken-Standard nicht festgehalten: %s", fehler)

    def _bruecke_anzeigen(self) -> None:
        an = bool(self._bruecke_bekannt)
        self.ausgabekopf.bruecke_zeigen(
            an, 0 if an or self._bruecke_not_aus else self._bruecke_wartende,
            not_aus=self._bruecke_not_aus)

    def _bruecke_uhr_sicherstellen(self) -> None:
        """Alle 20 s: prueft, ob die Datei noch zum angezeigten Stand passt
        (sonst Quelle "Datei"), und zaehlt bei "aus" die wartenden Auftraege."""
        if self._bruecke_zaehl_uhr is None:
            uhr = QTimer(self)
            uhr.setInterval(ZAEHL_ABSTAND_SEKUNDEN * 1000)
            uhr.timeout.connect(self._bruecke_uhr_tick)
            self._bruecke_zaehl_uhr = uhr
        if not self._bruecke_zaehl_uhr.isActive():
            self._bruecke_zaehl_uhr.start()

    @slot_geschuetzt
    def _bruecke_uhr_tick(self) -> None:
        if bruecke_aktiv_lesen(einstellungen_lesen()) != self._bruecke_bekannt:
            self._bruecke_zustand_anwenden("Datei")
        if not self._bruecke_bekannt and not self._bruecke_not_aus:
            self._bruecke_zaehlen_starten()
        self._bruecke_warnung_auswerten()

    def _bruecke_zaehlen_starten(self) -> None:
        """Eine Zaehl-Abfrage im eigenen Thread (nichts abholen, nichts
        ausfuehren); laeuft noch eine, wird keine zweite gestartet."""
        if (self._bruecke_bekannt or self._bruecke_not_aus
                or not einstellungen_lesen().get("bruecke_warteschlange_zaehlen", False)):
            return
        faden = self._bruecke_zaehl_faden
        if faden is None:
            faden = ZaehlFaden(self)
            faden.gesehen.connect(self._bruecke_gezaehlt)
            faden.fehler.connect(self._bruecke_zaehlen_fehlgeschlagen)
            self._bruecke_zaehl_faden = faden
        if not faden.isRunning():
            faden.start()

    @slot_geschuetzt
    def _bruecke_gezaehlt(self, nummer) -> None:
        self._bruecke_zaehler().melden(nummer, time.monotonic())
        self._bruecke_warnung_auswerten()

    @slot_geschuetzt
    def _bruecke_zaehlen_fehlgeschlagen(self) -> None:
        # Der letzte Stand bleibt stehen, bis sein Gedaechtnis ablaeuft.
        self._bruecke_warnung_auswerten()

    def _bruecke_warnung_auswerten(self, jetzt: float | None = None) -> None:
        """Zeigt "Brücke aus – N warten" und spricht die Warnung (sofort, dann
        alle 2 Minuten) - nur bei ausgeschalteter Bruecke, nicht bei Not-Aus,
        nur bei N > 0."""
        jetzt = time.monotonic() if jetzt is None else jetzt
        an = bool(self._bruecke_bekannt)
        anzahl = self._bruecke_zaehler().anzahl(jetzt)
        sichtbar = 0 if an or self._bruecke_not_aus else anzahl
        if sichtbar != self._bruecke_wartende:
            self._bruecke_wartende = sichtbar
            self._bruecke_anzeigen()
        satz = self._bruecke_warnung().pruefen(an, self._bruecke_not_aus, anzahl, jetzt)
        if satz:
            log.warning("Brücke aus, %d Aufträge warten (Warnung gesprochen)", anzahl)
            self.sprecher.sprich(satz, art="fehler")

    def _rollen_brett(self):
        stand = rollen.verwalten(self.projekt.pfad, {"aktion": "status"})
        with fokus_zurueck():
            befehl, ok = QInputDialog.getMultiLineText(
                self, "Rollen und Qualität", stand + "\n\nOptionaler Rollenbefehl (JSON)")
        if ok and befehl.strip():
            try:
                ergebnis = rollen.verwalten(self.projekt.pfad, json.loads(befehl))
            except ValueError:
                ergebnis = "Ungültiges JSON."
            with fokus_zurueck():
                QMessageBox.information(self, "Rollen und Qualität", ergebnis)

    def _rollen_grund(self, name, text, *, modell=""):
        if not modell:
            if name == "Claude":
                sitzung = getattr(getattr(self, "faden", None), "sitzung", None)
                modell = (getattr(self, "_laufender_modell_sticky", None)
                          or getattr(self, "_laufender_modell_wunsch", None)
                          or getattr(sitzung, "modell_name", ""))
            elif name == "OpenRouter":
                modell = bauer_extern.openrouter_modell(einstellungen_lesen(), text)
            else:
                modell = bauer_extern.BAUER.get(name.lower()) or ""
        return rollen.auftragsgrund(getattr(getattr(self, "projekt", None), "pfad", None),
                                    text, name, modell)

    def _rollen_wechsel(self, name, grund, kontext):
        self._revolver_protokoll_schreiben(kontext, name, "rolle", grund)
        kontext.setdefault("rollen_abgelehnt", {})[name] = grund
        reihe, _, _ = self._revolver_auswahl(kontext, nach=name)
        if reihe:
            self._fester_ausfuehrer = None
            self._patrone_wechseln(name, reihe[0], grund, kontext)
        else:
            self._bauer_kontext = kontext
            self._bauer_fertig({"grund": grund, "bericht": grund, "fester_grund": True})

    def _qualitaet_vermerken(self, daten, text, name, nummer, *, bruecke=False):
        if ("qualitaet" not in daten or daten.get("abgebrochen")
                or daten.get("limit") or daten.get("kontingent")):
            return ""
        projekt = getattr(getattr(self, "projekt", None), "pfad", None)
        kennung = f"bruecke:{nummer}" if bruecke and nummer is not None else None
        modell = daten.get("qualitaet_modell") or name
        kennung, meldung = rollen.erfassen(projekt, text, name, modell, daten["qualitaet"], kennung)
        if meldung:
            self._verlauf_anhaengen(meldung, "hinweis")
            _revolver_protokoll.schreiben(nummer, name, "qualitaet", meldung)
        return ("Qualitätskonto · " + kennung + " · " + modell + " · " + rollen.rolle(text)
                + ("\n" + meldung if meldung else "")) if kennung else ""

    def _bruecke_starten(self) -> None:
        if self.bruecke_faden is not None and self.bruecke_faden.isRunning():
            return
        self.bruecke_faden = BrueckenFaden(markierung_erkennen, self, rollenprojekt=self.projekt)
        self.bruecke_faden.nicht_erreichbar.connect(self._bruecke_nicht_erreichbar)
        self.bruecke_faden.hinweis.connect(self._bruecke_hinweis)
        self.bruecke_faden.start()
        log.info("Brücke gestartet")

    def _bruecke_stoppen(self) -> None:
        if self.bruecke_faden is None:
            return
        self.bruecke_faden.anhalten()
        self.bruecke_faden.wait(2000)
        self.bruecke_faden = None
        log.info("Brücke angehalten")

    @slot_geschuetzt
    def _bruecke_chip_geklickt(self) -> None:
        """Der Chip in der Kopfzeile: wie Umschalt+F8, nur mit eigener
        Quelle im Log."""
        self._bruecke_quelle = "Chip"
        self._bruecke_umschalten()

    @slot_geschuetzt
    def _bruecke_umschalten(self) -> None:
        """Kachel "Brücke" / Umschalt+F8 / Chip: schaltet den persistierten
        Schalter um - dieselbe Einstellung wie die Kachel in F12 → Verhalten.
        Einschalten geht sofort, AUSSCHALTEN nur nach Rückfrage (Nein ist
        vorbelegt)."""
        quelle = self._bruecke_quelle or "Umschalt+F8"
        self._bruecke_quelle = None
        werte = einstellungen_lesen()
        war_an = bruecke_aktiv_lesen(werte)
        if war_an and not self._bruecke_ausschalten_fragen():
            log.info("Brücke-Schalter: Ausschalten nicht bestätigt, bleibt an, Quelle %s",
                     quelle)
            self.sprecher.sprich("Brücke bleibt an.", art="immer")
            return
        an = not war_an
        werte["bruecke_aktiv"] = an
        if einstellungen_schreiben(werte) is False:
            log.error("Brücke-Schalter: Umschalten nicht gespeichert, Quelle %s", quelle)
            self.sprecher.sprich("Brücke konnte nicht umgeschaltet werden.", art="fehler")
            return
        self._bruecke_zustand_anwenden(quelle)
        self.sprecher.sprich(f"Brücke {'an' if an else 'aus'}.", art="immer")

    def _bruecke_ausschalten_fragen(self) -> bool:
        """Die Rückfrage vor dem Ausschalten. `True` nur bei ausdrücklichem
        Ja."""
        frage = BrueckeAusFrage(self)
        self.sprecher.sprich("Brücke wirklich ausschalten? Nein ist vorbelegt.",
                             art="frage")
        with fokus_zurueck():
            return frage.exec() == QDialog.Accepted

    def _bruecke_nach_einstellungen(self, vorher: bool) -> None:
        """Nach dem Schliessen von F12: wurde die Bruecke dort ausgeschaltet,
        kommt dieselbe Rueckfrage nachtraeglich; bei Nein wird sie wieder
        eingeschaltet."""
        if vorher and not bruecke_aktiv_lesen(einstellungen_lesen()):
            if not self._bruecke_ausschalten_fragen():
                werte = einstellungen_lesen()
                werte["bruecke_aktiv"] = True
                einstellungen_schreiben(werte)
                log.info("Brücke-Schalter: Ausschalten in F12 nicht bestätigt, "
                         "wieder an, Quelle F12")
                self.sprecher.sprich("Brücke bleibt an.", art="immer")
        self._bruecke_zustand_anwenden("F12")

    @slot_geschuetzt
    def _bruecke_nicht_erreichbar(self) -> None:
        """Kommt vom BrueckenFaden, nachdem fünf Minuten lang kein
        Abholversuch gelang (wissen/plan_bruecke.md, Stufe B3) - genau einmal
        pro Ausfallphase, nicht bei jedem einzelnen Fehlschlag."""
        self._status_zeigen("Brücke nicht erreichbar.")
        self.sprecher.sprich("Brücke nicht erreichbar.", art="fehler")

    @slot_geschuetzt
    def _bruecke_hinweis(self, meldung: str) -> None:
        self._verlauf_anhaengen(meldung, "hinweis")

    def _bruecke_bericht_hochladen(self, auftrag_nummer, text: str) -> None:
        """Laedt den Bericht/die Ausgabe eines Bruecken-Auftrags hoch, ohne
        die Oberflaeche zu blockieren - eigener Thread pro Hochladung
        (core/bruecke.py.BerichtFaden), wie beim Terminal- oder
        Bild-Auftrag. Ein Fehlschlag bleibt still (nur Log), passend zu
        "Netzfehler still" aus wissen/plan_bruecke.md."""
        faden = BerichtFaden(auftrag_nummer, text, self)
        faden.fertig_da.connect(functools.partial(self._bruecke_bericht_fertig, faden))
        self._bruecke_berichte.append(faden)
        faden.start()

    @slot_geschuetzt
    def _bruecke_bericht_fertig(self, faden, erfolg: bool) -> None:
        if faden in self._bruecke_berichte:
            self._bruecke_berichte.remove(faden)
        if not erfolg:
            log.info("Bruecken-Bericht nicht hochgeladen (Netzfehler, bleibt stumm)")

    # -- Leitstand (core/leitstand.py, Block 72, wissen/plan_leitstand.md) ----

    def _leitstand_zustand_anwenden(self) -> None:
        """Bringt die Kopfzeile auf den Stand des Schalters
        "leitstand_aktiv" (einstellungen.json). Aufgerufen beim Start und
        nach jedem Schliessen der Einstellungen (F12), wie
        `_bruecke_zustand_anwenden`."""
        an = leitstand.aktiv()
        self.ausgabekopf.leitstand_zeigen(an)

    @slot_geschuetzt
    def _leitstand_umschalten(self) -> None:
        """Kachel "Leitstand" / Umschalt+F9: schaltet den persistierten
        Schalter um - dieselbe Einstellung wie F12 -> Leitstand, nur ohne den
        Umweg ueber das Einstellungsfenster."""
        werte = einstellungen_lesen()
        an = not bool(werte.get("leitstand_aktiv", False))
        werte["leitstand_aktiv"] = an
        einstellungen_schreiben(werte)
        self._leitstand_zustand_anwenden()
        if an and leitstand.wirksamer_anbieter().api_schluessel is None:
            self.sprecher.sprich("Leitstand an. Kein Gemini-Schlüssel hinterlegt.", art="fehler")
        else:
            self.sprecher.sprich(f"Leitstand {'an' if an else 'aus'}.", art="immer")

    def _leitstand_nach_auftrag(self, bilanz: dict, block_nummer: int | None,
                                 satz: str) -> None:
        """Block 72/73: nach jedem abgeschlossenen #CODE#-Auftrag (aufgerufen
        aus `_fertig`) eines Projekts mit wissen/nachtplan.md fragt Leitstand
        den gewaehlten Anbieter (Gemini oder Anthropic, F12 -> Leitstand), ob
        und wie es weitergeht. Prueft dafuer zuerst synchron die Grenzen
        (Fehlschlaege, Aufträge pro Nacht, Aenderung ausserhalb des Projekts)
        - erst danach laeuft der Anbieter-Aufruf selbst in
        core.leitstand.EntscheidungsFaden, damit ein langsamer oder
        haengender Netzaufruf das Fenster nie blockiert."""
        try:
            if not leitstand.aktiv():
                return
            plan_pfad = self.projekt.pfad / "wissen" / "nachtplan.md"
            if not plan_pfad.is_file():
                return
            plan_mtime = plan_pfad.stat().st_mtime
            zustand = leitstand.zustand_lesen()
            if leitstand.ist_angehalten(zustand, self.projekt.name, plan_mtime):
                return
            leitstand.verlauf_anhaengen(zustand, self.projekt.name, block_nummer, satz)
            if bilanz.get("abgebrochen"):
                self._leitstand_anhalten(zustand, plan_mtime,
                                          "Von Hand abgebrochen (Not-Aus).")
                return
            aussen = leitstand.aenderung_ausserhalb(
                self.projekt.pfad, bilanz.get("geaendert", []))
            if aussen:
                self._leitstand_anhalten(
                    zustand, plan_mtime,
                    f"Auftrag hat außerhalb des Projektordners geändert ({aussen}).")
                return
            if bilanz.get("fehler"):
                zustand.fehlschlaege_in_folge += 1
            else:
                zustand.fehlschlaege_in_folge = 0
            if zustand.fehlschlaege_in_folge >= leitstand.MAX_FEHLSCHLAEGE_IN_FOLGE:
                self._leitstand_anhalten(
                    zustand, plan_mtime,
                    f"{zustand.fehlschlaege_in_folge} Fehlschläge hintereinander.")
                return
            if zustand.anzahl_auftraege >= leitstand.max_auftraege_pro_nacht():
                self._leitstand_anhalten(
                    zustand, plan_mtime,
                    f"Höchstzahl von {leitstand.max_auftraege_pro_nacht()} "
                    "Aufträgen pro Nacht erreicht.")
                return
            aufloesung = leitstand.wirksamer_anbieter()
            if aufloesung.anbieter == leitstand.ANBIETER_OLLAMA:
                # Lokal: bei gesperrter Rolle anhalten, nie auf einen
                # Bezahlanbieter ausweichen.
                sperre = rollen.grund(self.projekt.pfad, "entwerfen",
                                      leitstand.ANBIETER_OLLAMA, leitstand.OLLAMA_MODELL)
                if sperre:
                    self._leitstand_anhalten(zustand, plan_mtime, sperre)
                    return
            elif aufloesung.api_schluessel is not None:
                primaer = aufloesung.anbieter
                modell = (leitstand.ANTHROPIC_MODELL if primaer == leitstand.ANBIETER_ANTHROPIC
                          else leitstand.GEMINI_MODELL)
                sperre = rollen.grund(self.projekt.pfad, "entwerfen", primaer, modell)
                if sperre:
                    gemini = primaer == leitstand.ANBIETER_GEMINI
                    ersatz, modell = ((leitstand.ANBIETER_ANTHROPIC, leitstand.ANTHROPIC_MODELL)
                                      if gemini else (leitstand.ANBIETER_GEMINI, leitstand.GEMINI_MODELL))
                    schluessel = None
                    if not rollen.grund(self.projekt.pfad, "entwerfen", ersatz, modell):
                        schluessel = (leitstand.anthropic_api_schluessel_lesen() if gemini
                                      else leitstand.api_schluessel_lesen())
                    if not schluessel:
                        self._leitstand_anhalten(zustand, plan_mtime, sperre)
                        return
                    aufloesung = leitstand.AnbieterAufloesung(ersatz, schluessel, False)
            if aufloesung.zurueckgefallen:
                self.sprecher.sprich("Kein Anthropic-Schlüssel hinterlegt.", art="fehler")
            if aufloesung.api_schluessel is None:
                self.sprecher.sprich("Kein Gemini-Schlüssel hinterlegt.", art="fehler")
                self._leitstand_anhalten(zustand, plan_mtime,
                                          "Kein Gemini-Schlüssel hinterlegt.")
                return
            try:
                plan_text = plan_pfad.read_text(encoding="utf-8")
            except OSError as fehler:
                log.error("Leitstand: nachtplan.md nicht lesbar: %s", fehler)
                self._leitstand_anhalten(zustand, plan_mtime, "nachtplan.md nicht lesbar.")
                return
            offen_text = stammwissen.ast_lesen(self.projekt.pfad)
            leitstand.zustand_schreiben(zustand)
            self._leitstand_plan_mtime = plan_mtime
            self.leitstand_faden = leitstand.EntscheidungsFaden(
                aufloesung.anbieter, aufloesung.api_schluessel, plan_text, offen_text,
                self._letzter_bericht or satz, leitstand.zeitlimit_fuer(aufloesung.anbieter), self)
            self.leitstand_faden.fertig.connect(self._leitstand_entschieden)
            self.leitstand_faden.start()
            log.info("Leitstand: %s-Anfrage gestartet (Projekt %s)",
                      aufloesung.anbieter, self.projekt.name)
        except Exception as fehler:  # noqa: BLE001
            log.exception("Leitstand: Nachbearbeitung fehlgeschlagen: %s", fehler)

    @slot_geschuetzt
    def _leitstand_entschieden(self, ergebnis: dict) -> None:
        """Kommt von core.leitstand.EntscheidungsFaden. `self._leitstand_plan_mtime`
        wurde direkt vor dem Start des Fadens gesetzt (`_leitstand_nach_auftrag`)
        und gehoert zu genau dieser Anfrage."""
        plan_mtime = self._leitstand_plan_mtime
        if plan_mtime is None:
            return
        zustand = leitstand.zustand_lesen()
        if not ergebnis.get("ok"):
            self._leitstand_anhalten(
                zustand, plan_mtime, f"Anfrage gescheitert ({ergebnis.get('text', '')}).")
            return
        benutzter_anbieter = ergebnis.get("anbieter", leitstand.ANBIETER_GEMINI)
        leitstand.nutzung_erfassen(
            zustand, benutzter_anbieter,
            ergebnis.get("eingabe_token", 0), ergebnis.get("ausgabe_token", 0))
        entscheidung = ergebnis["entscheidung"]
        schritt = ergebnis.get("schritt")
        auftrag_text = ergebnis.get("auftrag", "")
        grund = ergebnis.get("grund", "")
        if entscheidung == "stopp":
            self._leitstand_anhalten(zustand, plan_mtime, grund or "Stopp.")
            return
        verboten = leitstand.markierung_verboten(auftrag_text)
        if verboten:
            self._leitstand_anhalten(
                zustand, plan_mtime,
                f"{leitstand.anbieter_anzeigename(benutzter_anbieter)} schlug eine "
                f"gesperrte Markierung vor ({verboten}).")
            return
        if entscheidung == "wiederholen":
            anzahl = leitstand.wiederholung_erhoehen(zustand, self.projekt.name, schritt)
            if anzahl > leitstand.max_wiederholungen_je_schritt():
                self._leitstand_anhalten(
                    zustand, plan_mtime, f"Schritt {schritt} zu oft wiederholt ({anzahl}).")
                return
            # Block 77, Punkt 2: "der Leitstand entscheidet wiederholen"
            # zaehlt wie ein Fehlschlag des Eingang-Auftrags fuer die
            # Modell-Hochstufung - der naechste von _fertig abgelegte Block
            # laeuft wieder ueber eingang_datei und liest den Zaehler.
            self._fehlschlaege_eingang_folge += 1
        zustand.anzahl_auftraege += 1
        leitstand.zustand_schreiben(zustand)
        nummer = naechste_block_nummer(self.projekt.name)
        block = leitstand.codeblock_bauen(self.projekt.name, nummer, auftrag_text)
        ablegen(leitstand.QUELLE_LEITSTAND, block, projekt=self.projekt.name)
        log.info("Leitstand: nächster Auftrag abgelegt (Projekt %s, Schritt %s, Block %d)",
                  self.projekt.name, schritt, nummer)

    def _leitstand_anhalten(self, zustand: "leitstand.Zustand", plan_mtime: float,
                             grund: str) -> None:
        """Haelt Leitstand fuer das aktuelle Projekt an: merkt den Zeitstempel
        des Plans (eine neue nachtplan.md hebt das wieder auf), schreibt
        wissen/nachtbericht.md aus dem bisherigen Verlauf und laedt ihn bei
        aktiver Brücke hoch."""
        leitstand.anhalten_merken(zustand, self.projekt.name, plan_mtime)
        verlauf = leitstand.verlauf_abholen(zustand, self.projekt.name)
        leitstand.verlauf_leeren(zustand, self.projekt.name)
        leitstand.zustand_schreiben(zustand)
        text = leitstand.nachtbericht_bauen(self.projekt.name, verlauf, grund, zustand.nutzung)
        try:
            (self.projekt.pfad / "wissen").mkdir(parents=True, exist_ok=True)
            (self.projekt.pfad / "wissen" / "nachtbericht.md").write_text(
                text, encoding="utf-8")
        except OSError as fehler:
            log.error("Leitstand: nachtbericht.md nicht schreibbar: %s", fehler)
        if bruecke_aktiv_lesen(einstellungen_lesen()):
            faden = NachtberichtFaden(self.projekt.name, text, self)
            faden.fertig_da.connect(functools.partial(self._leitstand_nachtbericht_fertig, faden))
            self._nachtberichte.append(faden)
            faden.start()
        log.warning("Leitstand angehalten (Projekt %s): %s", self.projekt.name, grund)
        self.sprecher.sprich(f"Leitstand angehalten: {kurzfassen(grund)}", art="fehler")

    @slot_geschuetzt
    def _leitstand_nachtbericht_fertig(self, faden, erfolg: bool) -> None:
        if faden in self._nachtberichte:
            self._nachtberichte.remove(faden)
        if not erfolg:
            log.info("Nachtbericht nicht hochgeladen (Netzfehler, bleibt stumm)")

    # -- Dublettensperre ------------------------------------------------------
    # Zehn Minuten - lang genug fuer ein verspaetetes zweites Einfuegen aus
    # der Zwischenablage, kurz genug, dass ein am naechsten Tag bewusst
    # wiederholter Auftrag nicht angemeckert wird.
    DUBLETTE_FENSTER_SEKUNDEN = 600

    def _text_glaetten(self, text: str) -> str:
        return " ".join(text.split())

    def _dublette_abgewiesen(self, art: str, text: str) -> bool:
        """Die einzige Dublettensperre im ganzen Programm - aber nur fuer
        Auftraege, die an Claude Code gehen (Art "code" oder ohne
        Markierung). Waechter, F7 und das normale Absenden ueber das
        Eingabefeld rufen sie deshalb nur fuer diese beiden Arten auf, bevor
        irgendetwas ausgefuehrt oder in die Warteschlange gelegt wird. Bei
        "run", "admin" und "bild" wird gar nicht erst hierher verzweigt:
        diese Befehle laufen immer sofort, auch wenn derselbe Text kurz
        zuvor schon kam - ein Bildschirmabzug ohne Inhalt ist zwangslaeufig
        jedes Mal derselbe Text und darf nie blockieren.

        Wahr, wenn `art`/`text` innerhalb von DUBLETTE_FENSTER_SEKUNDEN schon
        einmal angenommen wurden - dann wird "Läuft bereits." (etwas
        arbeitet noch) oder "Schon erledigt." (nichts arbeitet mehr)
        gemeldet, gesprochen und im Ausgabefeld gezeigt, und der Aufrufer
        muss abbrechen. Sonst merkt sich diese Methode den Auftrag sofort
        selbst mit und gibt Falsch zurueck.

        Leerzeichen und Zeilenumbrueche werden vor dem Vergleich geglaettet,
        damit ein aus der Zwischenablage neu eingefuegter, inhaltlich
        identischer Text trotzdem erkannt wird. Nur wenn weder eine Art noch
        ein Text vorliegt, gibt es nichts zu vergleichen.

        Der Schalter "dubletten_pruefung" (Einstellungen, Verhalten) schaltet
        die ganze Sperre ab - fehlt er in einstellungen.json, gilt aus.

        Zusaetzlich zur Zehn-Minuten-Regel (die unveraendert bleibt) wird
        ohne jedes Zeitfenster auch gegen den Text des gerade laufenden
        Auftrags und gegen alle in der Warteschlange wartenden Auftraege
        verglichen: laeuft ein Auftrag laenger als zehn Minuten oder wartet
        er entsprechend lange in der Warteschlange, faellt er sonst aus dem
        Fenster der `_auftragsverlauf`-Pruefung und ein doppelt
        abgeschickter Text wuerde trotzdem angehaengt und ein zweites Mal
        abgearbeitet."""
        if not einstellungen_lesen().get("dubletten_pruefung", False):
            return False
        geglaettet = self._text_glaetten(text)
        if not art and not geglaettet:
            return False

        if geglaettet and self._auftrag_laeuft and self.letzter_auftrag and (
                self._text_glaetten(self.letzter_auftrag) == geglaettet):
            self._dublette_melden("Läuft bereits.", art, "laufender Auftrag")
            return True
        if geglaettet:
            for wartender_text, _bilder, _bruecke_nummer, _block_nummer, _eingang_datei \
                    in self._warteschlange:
                if self._text_glaetten(wartender_text) == geglaettet:
                    self._dublette_melden("Wartet schon.", art, "Warteschlange")
                    return True

        schluessel = (art, geglaettet)
        jetzt = datetime.now()
        for alte_art, alter_text, zeitpunkt in reversed(self._auftragsverlauf):
            if (alte_art, alter_text) == schluessel:
                if (jetzt - zeitpunkt).total_seconds() <= self.DUBLETTE_FENSTER_SEKUNDEN:
                    satz = "Läuft bereits." if self._auftrag_laeuft else "Schon erledigt."
                    self._dublette_melden(satz, art, "Verlauf")
                    return True
                break
        self._auftragsverlauf.append((art, geglaettet, jetzt))
        return False

    def _dublette_melden(self, satz: str, art: str, quelle: str) -> None:
        log.info("Dublette abgewiesen (%s, %s): %s", quelle, art or "ohne Markierung", satz)
        self._verlauf_anhaengen(satz, "hinweis")
        self._status_zeigen(satz)
        self.sprecher.sprich(satz, art="fehler")

    # -- Blocknummern ---------------------------------------------------------

    def _modell_zeile_verarbeiten(self, art: str, inhalt: str) -> tuple[str, str | None, str]:
        """Block 649/662: erkennt/entfernt die Zeile '#MODELL# name' direkt
        nach der Markierung (oder ganz ohne Markierung, siehe unten), fuer
        alle vier Wege (Waechter, F7, Eingabefeld, Eingangsordner) - vor
        `_block_verarbeiten` aufgerufen, damit eine darauf folgende
        "Block N"-Zeile (core/bloecke.py) trotzdem als erste Zeile erkannt
        wird.

        Rueckgabe: (Inhalt ohne die Zeile, CLI-Wert fuer einen Wechsel oder
        None, Hinweistext bei unbekanntem Namen, sonst leer).

        Ein Wechsel wird fuer '#CODE#' UND fuer einen Auftrag ganz ohne
        Markierung vorgeschlagen - beide gehen an Claude Code
        (markierung_erkennen: Art "" ist ein gewoehnlicher Auftrag, kein
        Sonderfall). Block 662, Ursache des Fehlschlags bei Bruecken-
        Auftraegen ohne "#CODE#": die fruehere Bedingung `if not art` gab den
        Text bei Art "" sofort unveraendert zurueck, die Zeile wurde nie
        erkannt. RUN und ADMIN laufen in CWB direkt im Terminal, BILD holt
        nur einen Screenshot - keines der drei ruft Claude Code auf, darum
        bleibt die Zeile dort nur entfernt (sie soll z.B. kein PowerShell-
        Kommando verfaelschen), ohne dass ein Wechsel versucht wird. Ist der
        aufgeloeste Name bereits das aktive Modell (`self.modell`), gilt das
        ebenfalls als kein Wechsel."""
        bereinigt, roh_name = modell_zeile_erkennen(inhalt)
        if roh_name is None:
            return bereinigt, None, ""
        if art not in ("", "code"):
            return bereinigt, None, ""
        aufgeloest = modellname_aufloesen(roh_name, self.modelle)
        if aufgeloest is None:
            hinweis = f"Modell '{roh_name}' unbekannt, aktives Modell beibehalten"
            log.warning(hinweis)
            return bereinigt, None, hinweis
        if aufgeloest == self.modell:
            return bereinigt, None, ""
        return bereinigt, aufgeloest, ""

    def _block_verarbeiten(self, art: str, inhalt: str,
                            bilder: list[Path] | None = None, *,
                            herkunft: str = "") -> tuple[str, bool, bool, int | None]:
        """Erkennt und entfernt eine Blocknummer am Anfang/Ende von `inhalt`
        (core/bloecke.py, Block 56) und sagt Annahme, Luecke oder
        Unvollstaendigkeit an. Wird fuer alle vier Wege (Waechter, F7,
        Eingabefeld, Eingangsordner) und alle vier Markierungen aufgerufen,
        jeweils bevor der Inhalt an Claude Code oder das Terminal geht.

        Rueckgabe: (bereinigter Inhalt, ausfuehren, schon_angesagt, nummer).
        `nummer` ist die erkannte Blocknummer (None ohne Blockzeile) - sie
        wandert bei einem #CODE#-Auftrag bis in den Bericht (_fertig).

        Ohne Blockzeile bleibt der Inhalt unveraendert, es wird nichts
        gesagt, `schon_angesagt` ist Falsch - der Aufrufer sagt wie bisher
        selbst "Auftrag erhalten." an.

        Fehlt die Zeile "Ende Block N" (bei #BILD# gibt es dafuer keine
        Pruefung), wird NICHT ausgefuehrt (`ausfuehren`=False), sondern als
        `self._pending_block` vorgemerkt - F5 fuehrt ihn aus, Escape
        verwirft ihn (siehe _f5, _escape).

        `herkunft` (z.B. "von Claude") haengt sich nur an die
        Annahme-Ansage - fuer Auftraege aus der Bruecke (core/bruecke.py,
        Vorhaben "Bruecke" Stufe B3, `_eingang_auftrag_geschuetzt`), sonst
        bleibt die Ansage wie bisher ohne Quellenangabe."""
        nummer, bereinigt, vollstaendig = block_erkennen(art, inhalt)
        if nummer is None:
            return inhalt, True, False, None
        luecke = block_zaehler_aktualisieren(self.projekt.name, nummer)
        if luecke:
            log.warning("Block-Luecke (Projekt %s, Block %d): %s",
                        self.projekt.name, nummer, luecke)
        if not vollstaendig:
            self._pending_block = {
                "art": art, "inhalt": bereinigt, "bilder": list(bilder or []),
                "nummer": nummer,
            }
            satz = f"Achtung, Block {nummer} ist unvollständig angekommen."
            if luecke:
                satz += f" {luecke}"
            log.warning("Block %d unvollstaendig angekommen (Art %s), vorgemerkt",
                        nummer, art or "code")
            self._verlauf_anhaengen(satz, "hinweis")
            self._status_zeigen(satz)
            self.sprecher.sprich(satz, art="fehler")
            return bereinigt, False, True, nummer
        mitte = f" {herkunft}" if herkunft else ""
        satz = f"Block {nummer}{mitte} erhalten."
        if luecke:
            satz += f" {luecke}"
        log.info("Block %d erkannt und angenommen (Art %s)", nummer, art or "code")
        self.sprecher.sprich(satz, art="auftrag")
        return bereinigt, True, True, nummer

    @slot_geschuetzt
    def _absenden(self, vorspann: str = "", *, art: str | None = None,
                  inhalt: str | None = None, block_angesagt: bool = False,
                  bruecke_nummer: int | None = None,
                  block_nummer: int | None = None,
                  projekt_vorgegeben: str = "",
                  eingang_datei: Path | None = None,
                  modell_sticky: str | None = None,
                  modell_hinweis: str = "") -> None:
        """`vorspann` ist der Anfang der Annahme-Ansage, wenn der Aufrufer
        schon einen eigenen Satz gebaut hat (Zwischenablage, Wächter,
        Vormerkung) - der Projekt-Hinweis haengt sich dann daran an, statt
        eine zweite Ansage kurz danach auszuloesen. Leer heisst: normaler
        Weg, die Ansage entsteht ganz in dieser Methode und in
        `_auftrag_starten`.

        `projekt_vorgegeben` kommt vom Eingangsordner (core/eingangsordner.py,
        `EingangsAuftrag.projekt`) - gesetzt, wenn die Datei ein Feld
        "projekt" trug und darueber schon VOR dem Beanspruchen gegen
        `passend_fuer_projekt()` geprueft wurde, also nur bei einem Fenster
        mit passendem offenem Projekt ankommt. Dann gilt diese Zuordnung ohne
        erneute Pruefung (Block 63): die Wort- und Dateiregel aus
        core/zuordnung.py wuerde sonst faelschlich auf eine "Projekt: X"-Zeile
        im Auftragstext selbst anspringen und ihn vormerken statt ausfuehren,
        obwohl die Zuordnung laengst feststeht.

        `art`/`inhalt` kommen vom Wächter und von F7 schon fertig zerlegt
        herein - beide haben die Dublettensperre (`_dublette_abgewiesen`)
        vorher selbst schon geprueft, deshalb wird hier nicht zweimal
        geprueft und nicht zweimal gemerkt. So bekommt derselbe Auftrag
        ueber jeden Weg dasselbe Paar aus Art und Text: fruehere Fassungen
        schrieben den markierungsfreien Text zurueck ins Eingabefeld und
        parsten ihn hier neu - dabei ging je nach Herkunft die Markierung
        verloren, und zwei Wege desselben Auftrags sahen fuer die
        Dublettensperre wie zwei verschiedene Auftraege aus. Bleiben beide
        Parameter leer, wird wie gewohnt aus dem Eingabefeld gelesen und
        dabei frisch auf Dubletten geprueft.

        `block_angesagt` kommt vom Aufrufer, wenn er `_block_verarbeiten`
        (core/bloecke.py, Block 56) schon selbst aufgerufen und dabei schon
        "Block N erhalten." gesagt hat - dann bleibt das spaetere generische
        "Auftrag erhalten." hier und in `_auftrag_starten` stumm. Ist `art`
        leer, ruft diese Methode `_block_verarbeiten` selbst auf.

        `modell_sticky`/`modell_hinweis` (Block 649) kommen vom Aufrufer,
        wenn er `_modell_zeile_verarbeiten` schon selbst aufgerufen hat -
        genau wie bei `block_angesagt` nur bei eigener Eingabe ins Feld
        (`art is None`) selbst ermittelt."""
        # Block 82: Kennung fuer "Läuft:"/"Wartet:" (core/fenster.py,
        # _laeuft_kennung/_wartet_kennungen) - VOR der Umdeutung von `art`
        # gleich unten berechnet, weil "art is None" nur in diesem Moment
        # noch zuverlaessig "eigene Eingabe ins Feld" bedeutet.
        if bruecke_nummer is not None:
            quelle = "Brücke"
        elif eingang_datei is not None:
            quelle = "Eingang"
        elif art is None:
            quelle = "Eingabe"
        else:
            quelle = "Zwischenablage"
        zeit = datetime.now()
        if art is None:
            roh = self.eingabe.toPlainText()
            art, text = markierung_erkennen(roh)
            text, modell_sticky, modell_hinweis = self._modell_zeile_verarbeiten(art, text)
            text, weiter, block_angesagt, block_nummer = self._block_verarbeiten(
                art, text, self.bilder)
            if not weiter:
                self.eingabe.clear()
                return
            if (text.strip() and not self._holt_vorgemerkten
                    and art not in ("run", "admin", "bild")
                    and self._dublette_abgewiesen(art, text)):
                self.eingabe.clear()
                return
        else:
            text = inhalt
            roh = f"{MARKIERUNG_CODE}\n{text}" if art == "code" else text

        if art == "bild":
            # #BILD# braucht keinen Befehlstext: die Markierung allein loest
            # schon aus, direkt der Screenshot-Ausloeser, ohne Claude Code.
            self.eingabe.clear()
            self._bild_markierung(block_nummer=block_nummer)
            return
        if art in ("run", "admin"):
            # #run# und #admin# laufen nie ueber Claude Code: kein
            # Modellaufruf, kein Tokenverbrauch, direkt im Terminal.
            self.eingabe.clear()
            self._terminal_markierung(art, text, block_nummer=block_nummer)
            return
        if not text:
            self.sprecher.sprich(
                "Nach der Markierung steht nichts." if art else "Nichts eingegeben.",
                art="fehler",
            )
            return

        # Die Modellzeile bleibt bei OpenRouter für den externen Lauf erhalten.
        # RUN, ADMIN und BILD wurden bereits an ihre eigenen Wege gegeben.
        text, modell_wunsch, dringend = kopf_metadaten_entfernen(
            text, modell_entfernen=ausfuehrer_erkennen(text) != "openrouter")
        modell_grund: str | None = None
        # Punkt 2: Hochstufung nach Fehlschlaegen - nur fuer Auftraege aus
        # Eingang, Bruecke oder Leitstand (erkennbar an eingang_datei, siehe
        # core/eingangsordner.py) und nur ohne ausdruecklichen Modellwunsch,
        # der geht immer vor.
        if (modell_wunsch is None and eingang_datei is not None
                and self._fehlschlaege_eingang_folge >= HOCHSTUFUNG_AB_FEHLSCHLAEGEN
                and not _modell_ist_opus(self.modell)):
            modell_wunsch = "opus"
            modell_grund = (
                f"nach {self._fehlschlaege_eingang_folge} Fehlschlägen in Folge hochgestuft"
            )

        if not self._holt_vorgemerkten:
            # Zwei Regeln halten einen Auftrag hier auf: er nennt Dateien, die
            # es hier nicht gibt, wohl aber in einem anderen Projekt - oder er
            # nennt den Namen eines anderen Projekts aus der Projektliste. In
            # beiden Faellen wird er vorgemerkt und dort ausgefuehrt, sobald
            # das Projekt geoeffnet wird. Bei ausdruecklich vorgegebenem
            # Projekt (siehe Docstring) entfaellt das - sonst koennte eine
            # "Projekt: X"-Kopfzeile im eigenen Auftragstext ihn faelschlich
            # als fremd einstufen, obwohl er genau hier hingehoert.
            fremd = None if projekt_vorgegeben else (
                fremdes_projekt_erkennen(text, self.projekt)
                or genanntes_projekt(text, self.projekt)
            )
            if fremd:
                # Die Warnung haelt niemanden auf: sie merkt den Auftrag nur
                # vor. F9 wechselt zum genannten Projekt, F5 fuehrt ihn hier
                # aus - beides wird mit angesagt, sonst waere die Kachel fuer
                # den blinden Nutzer nicht auffindbar.
                satz = (f"Dieser Auftrag gehört vermutlich zu Projekt {fremd}, "
                        f"geöffnet ist {self.projekt.name}. Mit F9 wechseln, "
                        f"mit F5 trotzdem hier ausführen.")
                auftrag_vormerken(fremd, roh)
                self.eingabe.clear()
                self._vormerkung_zeigen(True)
                self._verlauf_anhaengen(satz, "hinweis")
                self._status_zeigen(satz)
                # Gesprochen nur der Kern ohne Tastenhinweise - der volle
                # Wortlaut steht in Statuszeile und Ausgabefeld.
                self.sprecher.sprich(
                    f"Auftrag gehört vermutlich zu Projekt {fremd}, "
                    f"hier nicht ausgeführt.", art="fehler")
                return
            # Ein neuer Auftrag hier hebt eine aeltere Vormerkung auf.
            vormerkung_verwerfen()
            self._vormerkung_zeigen(False)
            # Laesst der Auftrag gar nicht erkennen, welches Projekt gemeint
            # ist, wird das geoeffnete kurz angesagt - sonst faellt eine
            # Verwechslung erst am Ergebnis auf.
            if not hinweis_auf_projekt(text, self.projekt):
                hinweis = f"Läuft in {self.projekt.name}."
                vorspann = f"{vorspann} {hinweis}".strip() if vorspann else hinweis
        bilder = list(self.bilder)
        self.bilder.clear()
        self.eingabe.clear()

        pausiert = getattr(self, "_warteschlange_pausiert", False) is True
        if (not pausiert and self._sparmodus_aktiv
                and not dringend and ausfuehrer_erkennen(text) != "auto"
                and not Werkbank._claude_bau_wechselgrund(self, text)):
            # Block 77, Punkt 3: Sparmodus bei knappem Wochenkontingent -
            # nur Auftraege mit "Dringend: ja" laufen, alle anderen sammeln
            # sich hier statt in self._warteschlange und werden erst
            # eingereiht, wenn die Warnung endet (siehe _sparmodus_setzen).
            self._sparmodus_wartend.append(
                (text, bilder, bruecke_nummer, block_nummer, eingang_datei,
                 modell_wunsch, modell_grund, quelle, zeit, modell_sticky, modell_hinweis))
            # Block 82: "Wartet: ..." zaehlt auch Sparmodus-Zurueckstellungen
            # mit - anders als die bestehende Kopfzeilen-Warteanzeige, die
            # bewusst nur self._warteschlange zeigt (siehe _warteschlange_zeigen).
            self._statusleiste_aktualisieren()
            satz = "Wochenkontingent knapp, Auftrag wartet, bis das nicht mehr gilt."
            if vorspann:
                satz = f"{vorspann} {satz}"
            log.info("Auftrag im Sparmodus zurueckgestellt: %s", text[:120])
            self._verlauf_anhaengen(f"{satz} {text}", "hinweis")
            self._status_zeigen(satz)
            if block_angesagt:
                self.sprecher.sprich("Er wartet wegen des Sparmodus.", art="auftrag")
            else:
                self.sprecher.sprich(
                    "Auftrag erhalten, er wartet wegen des Sparmodus.", art="auftrag")
            return

        if pausiert or self._warteschlange or self._auftrag_laeuft or self._kontingent_info is not None:
            # Es laeuft schon einer - oder die Sitzung wartet gerade auf ein
            # erschoepftes Kontingent (core/sitzung.py, auftrag(),
            # "kontingent"). Der neue geht nicht verloren und blockiert
            # nichts, sondern reiht sich ein und laeuft los, sobald der
            # vorherige fertig ist.
            self._warteschlange.append(
                (text, bilder, bruecke_nummer, block_nummer, eingang_datei,
                 modell_wunsch, modell_grund, quelle, zeit, modell_sticky, modell_hinweis))
            if pausiert or getattr(self, "_warteschlange_gespeichert", False) is True:
                self._pausenstand_schreiben()
            self._warteschlange_zeigen()
            satz = f"Auftrag vorgemerkt, Platz {platzwort(len(self._warteschlange) + 1)}."
            if vorspann:
                satz = f"{vorspann} {satz}"
            log.info("Auftrag in die Warteschlange auf Platz %d: %s",
                     len(self._warteschlange) + 1, text[:120])
            self._verlauf_anhaengen(f"{satz} {text}", "hinweis")
            self._status_zeigen(satz)
            # Auch ein wartender Auftrag wird einmal kurz bestaetigt, sonst
            # bliebe das Abschicken voellig ohne hoerbare Antwort. War schon
            # eine Blocknummer angesagt (_block_verarbeiten), wird die
            # Annahme nicht ein zweites Mal gesprochen, nur das Warten.
            if block_angesagt:
                self.sprecher.sprich("Er wartet noch.", art="auftrag")
            else:
                self.sprecher.sprich("Auftrag erhalten, er wartet noch.", art="auftrag")
            return

        self._auftrag_starten(text, bilder, vorspann=vorspann, block_angesagt=block_angesagt,
                               bruecke_nummer=bruecke_nummer, block_nummer=block_nummer,
                               eingang_datei=eingang_datei, modell_wunsch=modell_wunsch,
                               modell_grund=modell_grund, quelle=quelle, zeit=zeit,
                               modell_sticky=modell_sticky, modell_hinweis=modell_hinweis)

    def _auftrag_starten(self, text: str, bilder: list[Path], vorspann: str = "",
                          ansagen: bool = True, block_angesagt: bool = False,
                          bruecke_nummer: int | None = None,
                          block_nummer: int | None = None,
                          eingang_datei: Path | None = None,
                          modell_wunsch: str | None = None,
                          modell_grund: str | None = None,
                          quelle: str = "Eingabe",
                          zeit: datetime | None = None,
                          modell_sticky: str | None = None,
                          modell_hinweis: str = "") -> None:
        """Uebergibt genau einen Auftrag an den Arbeitsfaden und stellt die
        Anzeige darauf ein. Gerufen wird das von `_absenden` fuer den ersten
        Auftrag und von `_naechsten_starten` fuer jeden aus der Warteschlange.

        Gesprochen wird hier genau ein kurzer Satz: "Auftrag erhalten." Der
        `vorspann` und der Verbindungshinweis stehen nur noch im Ausgabefeld
        und in der Statuszeile - gesprochen wuerden sie sich mit der naechsten
        Ansage ueberlagern. `ansagen=False` schweigt hier ganz, weil
        `_naechsten_starten` den Auftrag aus der Warteschlange holt, dessen
        Annahme beim Abschicken schon bestaetigt wurde.

        `bruecke_nummer` ist nur bei einem #CODE#-Auftrag aus der Bruecke
        gesetzt (core/bruecke.py, Vorhaben "Bruecke" Stufe B3) - gemerkt, bis
        `_fertig()` den Bericht dorthin hochlaedt. `block_nummer` ist die
        Blocknummer (core/bloecke.py, "Block N", None ohne Nummer) - gemerkt,
        bis `_fertig()` sie in den Bericht schreibt.

        `modell_wunsch` (Block 77, Punkte 1/2) ist ein CLI-Kurzname ("opus",
        "sonnet", "haiku") - verbindet die Sitzung ueber den Arbeitsfaden fuer
        GENAU diesen Auftrag mit diesem Modell und direkt danach wieder mit
        der festen Voreinstellung (`self.modell`, seit Block 662 immer
        Sonnet): core/faden.py verarbeitet "modell"- und "auftrag"-Eintraege
        streng der Reihe nach, darum reicht es, Hin- und Rueckwechsel
        unmittelbar vor bzw. nach `auftrag_geben` einzureihen. `modell_grund`
        ist nur bei einer
        Hochstufung nach Fehlschlaegen gesetzt (Punkt 2) - dann bleibt die
        Ansage aus (in dieser Lage ist oft niemand am Platz), nur der
        Bericht bekommt den Vermerk; ohne Grund (ausdruecklicher Wunsch per
        "Modell: …"-Zeile) wird die Umstellung angesagt.

        `modell_sticky` (Block 649/662, "#MODELL# name" direkt nach der
        Markierung oder ganz ohne Markierung) wird GENAUSO wie `modell_wunsch`
        nur fuer diesen einen Auftrag gesetzt und danach zurueckgewechselt:
        `self.modell` ist seit Block 662 immer die feste Voreinstellung
        (core/modelle.py, VOREINSTELLUNG, Sonnet) und wird nirgends mehr
        dauerhaft veraendert - weder durch F12 (das Feld entfaellt) noch durch
        eine "#MODELL#"-Zeile. `modell_hinweis` (z.B. unbekannter Name) landet
        unveraendert im Bericht, ohne dass etwas unternommen wird."""
        if modell_wunsch is None and modell_sticky is None:
            # Noch erschoepftes Wunschmodell (Rueckkehrzeit bekannt oder
            # Ersatzzeit): gleich auf das naechste freie Modell starten.
            try:
                bevorzugt = modellwechsel.kurzname(self.modell)
                erschoepft = getattr(self, "_modell_erschoepft", None)
                erschoepft = erschoepft.aktuell() if erschoepft is not None else {}
                if bevorzugt in erschoepft:
                    ersatz = modellwechsel.naechstes_modell(
                        modellwechsel.reihenfolge_lesen(einstellungen_lesen(), bevorzugt),
                        bevorzugt, set(),
                        [e.get("wert") for e in self.modelle if e.get("wert")], erschoepft)
                    if ersatz:
                        modell_wunsch = ersatz
                        modell_grund = "Wunschmodell noch ohne Kontingent"
            except Exception as fehler:  # noqa: BLE001
                log.exception("Ersatzmodell nicht bestimmt: %s", fehler)
        self._auftrag_laeuft = True
        self._bruecke_code_nummer = bruecke_nummer
        self._aktueller_block_nummer = block_nummer
        self._eingang_code_datei = eingang_datei
        self._laufender_modell_wunsch = modell_wunsch
        self._laufender_modell_grund = modell_grund
        self._laufender_modell_hinweis = modell_hinweis
        # Block 82: Kennung fuer "Läuft: ..." - siehe Docstring von
        # self._laufender_block_nummer in __init__.
        self._laufender_block_nummer = block_nummer
        self._laufender_quelle = quelle
        self._laufender_zeit = zeit or datetime.now()
        self._statusleiste_aktualisieren()
        # Wie bei einem Terminalbefehl faengt jeder Auftrag mit einem leeren
        # Feld an - egal ob #code#, #run# oder #admin#, egal ob frisch
        # abgeschickt oder aus der Warteschlange geholt. Bliebe die alte
        # Ausgabe stehen, waere ueber die Sprachausgabe nicht zu
        # unterscheiden, was zum neuen Auftrag gehoert und was vom vorigen
        # uebrig ist.
        bauer = ausfuehrer_erkennen(text, auch_unbekannt=True)
        if bauer == claude_openrouter.WAHL:
            bauer = "claude"
        self._fester_ausfuehrer = bauer if bauer not in (None, "auto") else None
        self._laufender_modell_sticky = modell_sticky
        self._laufendes_claude_modell = ""
        if bauer is None and not self.nur_lesen and _claude_gemerkt_leer(bilder):
            bauer = "auto"
            log.info("Claude ist als leer gemerkt - Auftrag geht gleich an die naechste Patrone")
        if (modell_wunsch is None and modell_sticky is None
                and ausfuehrer_erkennen(text) == "auto"):
            # Feld "Aufwand=lesen|klein|schwer" waehlt das Claude-Modell; eine
            # Modellzeile im Auftrag hat immer Vorrang.
            modell_wunsch = aufwand_modell(text)
            self._laufender_modell_wunsch = modell_wunsch
        ziel = "Auto" if bauer == "auto" else BAUER_NAMEN.get(bauer, "Claude Code")
        self._ausgabe_leeren(f"Auftrag an {ziel}")
        self._verlauf_anhaengen(text, "auftrag")
        self.letzter_auftrag = text
        self._aktuelle_bilder = list(bilder)
        self.letzter_verbrauch = {}
        # Die Statuszeile zeigt keine laufende Arbeit an, nur Ergebnisse.
        self._status_zeigen("")
        self.balken.auftrag_begonnen("code", block_nummer, bruecke_nummer)
        self._taetigkeit_zeigen("beginnt")
        self._auftrags_beginn = datetime.now()
        self.zeit_anzeige.setText("0 s")
        self._auftrags_uhr.start()
        self.balken.animation_starten()
        claude_starten = functools.partial(
            Werkbank._claude_starten, self, text, bilder, vorspann, ansagen,
            block_angesagt, block_nummer, modell_wunsch, modell_grund, modell_sticky,
        )
        if bauer != "auto":
            wahl = "Claude" if bauer in (None, "claude") else BAUER_NAMEN.get(bauer, bauer)
            grund = Werkbank._rollen_grund(self, wahl, text)
            if grund:
                kontext = self._revolver_kontext(text, claude_starten, bruecke_nummer,
                                                block_nummer, eingang_datei)
                Werkbank._rollen_wechsel(self, wahl, grund, kontext)
                return
        if bauer in (None, "auto", "claude"):
            grund = Werkbank._claude_bau_wechselgrund(self, text)
            if grund:
                kontext = self._revolver_kontext(text, claude_starten, bruecke_nummer,
                                                block_nummer, eingang_datei)
                Werkbank._openrouter_claude_starten(self, grund, kontext)
                return
        if self._fester_ausfuehrer:
            name = BAUER_NAMEN.get(bauer, "Claude" if bauer == "claude" else bauer)
            kontext = self._revolver_kontext(text, claude_starten, bruecke_nummer,
                                            block_nummer, eingang_datei)
            if name == "Claude":
                erlaubt, reserve_grund, _ = Werkbank._claude_reserve(self, datetime.now())
                if not erlaubt:
                    Werkbank._fest_reserve_warten(self, kontext, reserve_grund)
                    return
            sitzung = getattr(getattr(self, "faden", None), "sitzung", None)
            modell_name = getattr(sitzung, "modell_name", "")
            grund, bis = Werkbank._feste_startfreigabe(name, text, modell_name)
            if grund:
                if bis is not None and self._fest_warten(kontext, name, grund, bis):
                    return
                if bis is None and self._ausfall_weiter(kontext, name, grund):
                    return
                satz = self._fester_grund(name, grund)
                self._bauer_kontext = {**kontext, "name": name, "fest": True}
                self._bauer_fertig({"grund": satz, "bericht": f"Ausführer: {name}\n\n{satz}",
                                    "fester_grund": True})
                return
        if bauer == "auto":
            self._auto_starten(text, claude_starten, bruecke_nummer, block_nummer, eingang_datei)
        elif bauer in BAUER_NAMEN:
            kontext = self._revolver_kontext(text, claude_starten, bruecke_nummer,
                                           block_nummer, eingang_datei)
            kontext["fest"] = True
            self._revolver_gewaehlt(name, "wahl", "fest vorgegeben", kontext)
            self._bauer_starten(bauer, text, bruecke_nummer, block_nummer, eingang_datei,
                                auto=kontext)
        else:
            claude_starten()

    @staticmethod
    def _codex_leer(jetzt):
        if _revolver.ist_gesperrt("Codex", jetzt):
            return True
        stand = _leser.werte("codex").werte
        return any(f is not None and getattr(f, "abgeleitet", True) is False and f.prozent >= 100
                   and lokal_naiv(f.reset) > jetzt
                   for f in (getattr(stand, "fuenf", None), getattr(stand, "woche", None)))

    def _claude_leer(self, jetzt):
        if _revolver.ist_gesperrt("Claude", jetzt):
            return True
        _, _, fenster = Werkbank._claude_reserve(self, jetzt)
        return any(f.zustand == "gesperrt" and f.auslastung == 1 for f in fenster)

    def _claude_bau_wechselgrund(self, text):
        if (claude_openrouter.betriebsart(einstellungen_lesen()) != claude_openrouter.EILMODUS
                or not claude_openrouter.kostenpflichtiger_bauauftrag(text)):
            return ""
        jetzt = datetime.now()
        if ausfuehrer_erkennen(text) != claude_openrouter.WAHL and not Werkbank._codex_leer(jetzt):
            return ""
        bis = getattr(self, "_claude_openrouter_leer_bis", None)
        if claude_limits.sdk_ablehnung(jetzt) or (bis is not None and jetzt < bis):
            return "Claude-Kontingent erschöpft"
        _, _, fenster = Werkbank._claude_reserve(self, jetzt)
        if any(stand.zustand == "gesperrt" and stand.auslastung == 1 for stand in fenster):
            return "Claude-Kontingent erschöpft"
        return ""

    def _openrouter_claude_starten(self, grund, kontext=None):
        kontext = kontext or getattr(self, "_auto_kontext", None)
        self._auto_claude_wechsel = self._auto_kontext = None
        name = claude_openrouter.NAME
        kontext = kontext or {"block_nummer": self._aktueller_block_nummer,
                              "bruecke_nummer": self._bruecke_code_nummer}
        try:
            familie = (claude_openrouter.SONNET
                       if claude_openrouter.fehlersuche(self.letzter_auftrag) else None)
            modell_id = claude_openrouter.modell(einstellungen_lesen(), familie)
        except ValueError as fehler:
            self._fertig({"fehler": str(fehler), "ausfuehrer": name})
            return
        sperre = Werkbank._rollen_grund(self, name, self.letzter_auftrag, modell=modell_id)
        if sperre:
            alt = kontext if "claude_starten" in kontext else None
            if alt:
                Werkbank._rollen_wechsel(self, name, sperre, alt)
            else:
                self._fertig({"fehler": sperre, "ausfuehrer": name})
            return
        self._rollen_openrouter_kontext = kontext if "claude_starten" in kontext else None
        self._revolver_gewaehlt(name, "wahl", grund, kontext)
        self._verlauf_anhaengen(f"Ausführer: {name}. {grund}.", "hinweis")
        self.balken.ausfuehrer_setzen(name)
        self.ausgabekopf.lebenszeichen_starten(name, self.projekt.pfad)
        self.ausgabekopf.modell_zeigen(name)
        nummer = self._bruecke_code_nummer
        if nummer is None:
            nummer = self._aktueller_block_nummer
        faden = getattr(self, "faden", None)
        if faden is None or faden.isFinished():
            self._fertig({"ausfuehrer": name, "fehler": "Claude-Arbeitsfaden nicht verfügbar."})
            return
        faden.openrouter_auftrag_geben(self.letzter_auftrag, self._aktuelle_bilder,
                                       nummer if nummer is not None else "lokal")

    @slot_geschuetzt
    def _openrouter_claude_gestartet(self, stand):
        self._openrouter_tagesstand = stand
        self._openrouter_tagesverbrauch_zeigen()
        nummer = self._aktueller_block_nummer or self._bruecke_code_nummer
        self._start_fertig_zeile("start", claude_openrouter.NAME, nummer)

    def _ausfall_startphase(self):
        beginn = getattr(self, "_auftrags_beginn", None)
        return (beginn is None
                or (datetime.now() - beginn).total_seconds() <= START_AUSFALL_SEKUNDEN)

    def _fester_claude_ausfall(self, grund, kontext=None):
        if not ausfallwechsel_lesen():
            return False
        if not self._ausfall_startphase():
            return False
        if kontext is None:
            kontext = getattr(self, "_auto_kontext", None)
        if kontext is not None:
            self._auto_claude_wechsel = self._auto_kontext = None
            return self._ausfall_weiter(kontext, "Claude", grund)
        text = self.letzter_auftrag
        starten = functools.partial(
            Werkbank._claude_starten, self, text, self._aktuelle_bilder, "", False, False,
            self._aktueller_block_nummer, self._laufender_modell_wunsch,
            self._laufender_modell_grund, self._laufender_modell_sticky)
        kontext = self._revolver_kontext(
            text, starten, self._bruecke_code_nummer, self._aktueller_block_nummer,
            self._eingang_code_datei)
        kontext["gestartet"] = {"Claude"}
        return self._ausfall_weiter(kontext, "Claude", grund)

    @slot_geschuetzt
    def _claude_faden_beendet(self) -> None:
        if (self._auftrag_laeuft and not self._schliesst
                and (getattr(self, "_fester_ausfuehrer", None) == "claude"
                     or getattr(self, "_auto_kontext", None) is not None)):
            grund = "Claude-Arbeitsfaden ausgefallen"
            if self._fester_claude_ausfall(grund):
                return
            self._fertig({"fehler": grund})

    def _claude_starten(self, text, bilder, vorspann, ansagen, block_angesagt,
                        block_nummer, modell_wunsch, modell_grund, modell_sticky) -> None:
        erlaubt, reserve_grund, _ = Werkbank._claude_reserve(self, datetime.now())
        if not erlaubt:
            Werkbank._claude_reserve_warten(
                self, text, bilder, vorspann, ansagen, block_angesagt, block_nummer,
                modell_wunsch, modell_grund, modell_sticky, reserve_grund)
            return
        grund = bauer_aus_grund("Claude", einstellungen_lesen())
        if grund:
            self._fertig({"fehler": grund, "abgebrochen": False})
            return
        faden = getattr(self, "faden", None)
        if ((getattr(self, "_fester_ausfuehrer", None) == "claude"
             or claude_openrouter.bauauftrag(text))
                and getattr(faden, "isFinished", lambda: False)() is True):
            grund = "Claude-Arbeitsfaden nicht verfügbar"
            if self._fester_claude_ausfall(grund):
                return
            self._fertig({"fehler": grund})
            return
        if faden is not None and getattr(self, "_auto_kontext", None) is None:
            wahl = ("fest vorgegeben" if getattr(self, "_fester_ausfuehrer", None) == "claude"
                    else "Standard")
            self._revolver_gewaehlt("Claude", "wahl", wahl, {
                "block_nummer": block_nummer, "bruecke_nummer": self._bruecke_code_nummer})
        self.balken.ausfuehrer_setzen("Claude")
        self.ausgabekopf.lebenszeichen_starten("Claude", self.projekt.pfad)
        self._start_fertig_zeile("start", "Claude", block_nummer)
        nummer = self._bruecke_code_nummer
        if nummer is None:
            nummer = block_nummer
        auftrag = {"auftragsnummer": nummer} if nummer is not None else {}
        sitzung = faden.sitzung if faden is not None else None
        modell_name = getattr(sitzung, "modell_name", "")
        self._laufendes_claude_modell = modell_name
        if modell_name:
            self.ausgabekopf.modell_zeigen(*anzeige_name(modell_name))
        # Block 77: ein Modellwunsch braucht den Arbeitsfaden, um die Sitzung
        # umzuschalten - ohne ihn (siehe "faden is None" unten) entfaellt er,
        # das ist der seltene Fall ganz am Anfang, bevor der erste Faden steht.
        einmal_modell = modell_wunsch if (faden is not None and modell_wunsch) else None
        if einmal_modell:
            lang, _kurz = anzeige_name(einmal_modell)
            if modell_grund:
                satz_modell = f"Modell {lang}, {modell_grund}"
            else:
                ziel = f"für Block {block_nummer}." if block_nummer is not None \
                    else "für diesen Auftrag."
                satz_modell = f"Modell {lang} {ziel}"
            # Die naechsten zwei Meldungen von _modell_verbunden (Hin- und
            # Rueckwechsel) bleiben stumm, siehe dort - die Ansage uebernimmt
            # hier direkt dieser eine Satz.
            self._modell_eigenauftrag_rest += 2
            faden.modell_setzen(einmal_modell)
            log.info("Einmaliger Modellwechsel fuer diesen Auftrag: %s (%s)",
                     einmal_modell, modell_grund or "ausdruecklicher Wunsch")
            if modell_grund:
                self._verlauf_anhaengen(satz_modell, "hinweis")
            else:
                self.sprecher.sprich(satz_modell, art="immer")
                self._verlauf_anhaengen(satz_modell, "hinweis")
        # Block 662: "#MODELL# name" direkt nach der Markierung oder ganz ohne
        # Markierung - wie `einmal_modell` oben NUR fuer diesen einen Auftrag,
        # mit Ruecksprung auf `self.modell` (Sonnet) danach, siehe Docstring.
        einmal_sticky = modell_sticky if (faden is not None and modell_sticky) else None
        if einmal_sticky:
            lang, kurz = anzeige_name(einmal_sticky)
            satz_sticky = f"Modell {kurz} für diesen Auftrag."
            # Wie bei einmal_modell: Hin- und Rueckwechsel bleiben stumm,
            # dieser Satz uebernimmt die Ansage.
            self._modell_eigenauftrag_rest += 2
            faden.modell_setzen(einmal_sticky)
            log.info("Modellwechsel fuer diesen Auftrag (#MODELL#-Zeile): %s", einmal_sticky)
            self.sprecher.sprich(satz_sticky, art="immer")
            self._verlauf_anhaengen(satz_sticky, "hinweis")
        if faden is None:
            # Der Arbeitsfaden steht noch nicht. Der Auftrag wird gemerkt und
            # in _wartende_absenden nachgereicht, sobald es ihn gibt.
            self._wartende_auftraege.append(
                (text, bilder, vorspann, False, block_angesagt, block_nummer,
                 modell_wunsch, modell_grund, modell_sticky))
            self._taetigkeit_zeigen("wartet")
            log.info("Auftrag vorgemerkt, Arbeitsfaden fehlt noch")
            self._status_zeigen(
                f"{vorspann or 'Auftrag angenommen.'} Verbindung wird noch aufgebaut.")
            if ansagen and not block_angesagt:
                self.sprecher.sprich("Auftrag erhalten.", art="auftrag")
            return
        if faden.sitzung is None:
            self._taetigkeit_zeigen("verbindet")
            faden.auftrag_geben(text, bilder, **auftrag)
            if einmal_modell or einmal_sticky:
                faden.modell_setzen(self.modell)
            self._status_zeigen(
                f"{vorspann or 'Auftrag angenommen.'} Verbindung wird noch aufgebaut.")
            if ansagen and not block_angesagt:
                self.sprecher.sprich("Auftrag erhalten.", art="auftrag")
            return
        if ansagen and not block_angesagt:
            self.sprecher.sprich("Auftrag erhalten.", art="auftrag")
        faden.auftrag_geben(text, bilder, **auftrag)
        if einmal_modell or einmal_sticky:
            faden.modell_setzen(self.modell)

    def _claude_reserve(self, jetzt):
        return claude_limits.reserve_freigabe(einstellungen_lesen(), jetzt)

    def _claude_reserve_warten(self, text, bilder, vorspann, ansagen, block_angesagt,
                              block_nummer, modell_wunsch, modell_grund, modell_sticky,
                              grund):
        log.info("Claude-Kontingentgrenze erreicht (%s)", grund)
        wechselgrund = Werkbank._claude_bau_wechselgrund(self, text)
        if wechselgrund:
            Werkbank._openrouter_claude_starten(self, wechselgrund)
            return
        kontext = getattr(self, "_auto_kontext", None)
        if kontext is not None:
            self._auto_claude_wechsel = self._auto_kontext = None
        else:
            starten = functools.partial(
                Werkbank._claude_starten, self, text, bilder, vorspann, ansagen,
                block_angesagt, block_nummer, modell_wunsch, modell_grund, modell_sticky)
            kontext = self._revolver_kontext(
                text, starten, self._bruecke_code_nummer, block_nummer, self._eingang_code_datei)
        if getattr(self, "_fester_ausfuehrer", None) == "claude":
            Werkbank._fest_reserve_warten(self, kontext, grund)
            return
        self._auto_auswahl_starten(kontext, ohne_claude=True)

    def _fest_reserve_warten(self, kontext, grund):
        if ausfallwechsel_lesen():
            if self._ausfall_weiter(kontext, "Claude", grund):
                return
            self._fertig({"fehler": f"Claude: {grund}. Kein geeigneter Ersatz verfügbar."})
            return
        satz = f"Claude ausdrücklich gewählt. {grund}. Auftrag wartet auf Bestätigung."
        if not self._revolver_warten(
                kontext, satz, warte_ausfuehrer="Claude", bestaetigen=True):
            self._fertig({"fehler": satz})

    def _claude_freigabe(self, jetzt: datetime) -> bool:
        erlaubt, _, _ = Werkbank._claude_reserve(self, jetzt)
        pause = claude_limits.sdk_ablehnung(jetzt)
        _revolver.claude_dateisperre_abgleichen(pause, jetzt)
        return erlaubt

    def _leser_pruefen(self) -> None:
        """Im Hauptthread: Claude-Stand neu aus der Datei, Statuszeile bei
        Lesefehlern, Codex-Wochenlimit merken."""
        try:
            _leser.claude_lesen()
            text = _leser.fehlertext()
            if text and text != getattr(self, "_leser_letzter_text", ""):
                self._status_zeigen(text)
            self._leser_letzter_text = text
            # Codex: Wochenlimit ab 95 % mit Rücksetzzeit in der Zukunft = leer.
            codex_text = _leser.codex_text()
            _revolver.codex_woche_leer = bool(codex_text)
            self._codex_letzter_text = codex_text
            pause = claude_limits.sdk_ablehnung(jetzt_berlin())
            _revolver.claude_dateisperre_abgleichen(pause, datetime.now())
            self._revolver_status_zeigen()
        except Exception as fehler:  # noqa: BLE001
            log.exception("Kontingent-Leser-Anzeige: %s", fehler)

    def _leser_starten(self) -> None:
        """Aktualisiert die Anzeige auch bei ausgeschaltetem Hintergrundleser."""
        self._leser_an = einstellungen_lesen().get("kontingent_leser_an", False)
        self._kontingent_zeigen()
        if os.environ.get("PYTEST_CURRENT_TEST"):
            return
        self._leser_uhr = QTimer(self)
        self._leser_uhr.timeout.connect(self._kontingent_zeigen)
        if self._leser_an:
            _leser.starten()
            self._leser_uhr.timeout.connect(self._leser_pruefen)
        self._leser_uhr.start(60_000)

    def _revolver_auswahl(self, kontext, nach=None):
        """Die gemeinsame Reihenfolge für Einstieg und Weitergabe."""
        werte = einstellungen_lesen()
        _revolver.konfigurieren(werte)
        jetzt = datetime.now()
        verfuegbar = {"Claude"}
        if not kontext.get("bilder") and not self.nur_lesen:
            verfuegbar.update(BAUER_NAMEN[b] for b in bauer_extern.verfuegbare_bauer()
                              if BAUER_NAMEN.get(b) in _revolver.reihenfolge)
        qualitaet = qualitaet_gesperrt(kontext["original"], werte).intersection(_revolver.reihenfolge)
        versucht = kontext.get("versucht", {})
        gestartet = kontext.get("gestartet", set())
        verbraucht = {name for name in versucht if name in gestartet}
        wechsel_an = ausfallwechsel_lesen(werte)
        kontext["ausfallwechsel"] = wechsel_an
        kontext["nicht_verfuegbar"] = set(_revolver.reihenfolge) - verfuegbar
        ungeeignet = {}
        if wechsel_an:
            sitzung = getattr(getattr(self, "faden", None), "sitzung", None)
            modell = (getattr(sitzung, "modell_name", "")
                      or getattr(self, "_laufendes_claude_modell", ""))
            for name in _revolver.reihenfolge:
                grund = geeignetheit_grund(
                    name, kontext["original"], werte,
                    vertrauen_hoechstens=kontext.get("vertrauen_hoechstens"),
                    claude_modell=modell)
                if grund:
                    ungeeignet[name] = grund
        rollensperren = {name: grund for name in _revolver.reihenfolge
                         if (grund := Werkbank._rollen_grund(self, name, kontext["original"]))}
        rollensperren.update(kontext.get("rollen_abgelehnt", {}))
        ungeeignet.update(rollensperren)
        kontext["rollensperren"] = rollensperren
        kontext["ungeeignet"] = ungeeignet
        moeglich = (verfuegbar - _revolver.ausgeschaltet - qualitaet
                    - verbraucht - ungeeignet.keys())
        reihe = _revolver.anbieter_reihe(jetzt, self._claude_freigabe(jetzt))
        # Vor der Rotation filtern, auch bei Rollenwechsel und Wiederaufnahme.
        # Ein Ausfall, eine Reserve oder eine Abschaltung ist kein leeres Abo.
        kandidaten = _revolver.automatische_kandidaten(
            claude_leer=Werkbank._claude_leer(self, jetzt), codex_leer=Werkbank._codex_leer(jetzt))
        kontext["kandidaten"] = kandidaten
        moeglich.intersection_update(kandidaten)
        if nach in _revolver.reihenfolge:
            folge = _revolver.reihenfolge
            grenze = folge.index(nach) + 1
            reihe = [a for a in folge[grenze:] + folge[:grenze] if a in reihe]
        frei = [a for a in reihe if a in moeglich]
        if wechsel_an and nach is not None and oberflaechen_arbeit(kontext["original"]) and frei:
            if "Claude" in frei:
                frei = ["Claude", *(name for name in frei if name != "Claude")]
            elif frei[0] != "Claude":
                grund = (ungeeignet.get("Claude") or versucht.get("Claude")
                         or "Claude ist nicht verfügbar oder gesperrt")
                hinweis = f"Oberflächen-Arbeit: {grund.rstrip('.')}. Daher {frei[0]}."
                kontext.setdefault("hinweise", [])
                if hinweis not in kontext["hinweise"]:
                    kontext["hinweise"].append(hinweis)
        log.info("Revolver nach %s: Reihenfolge %s, aus %s, verfügbar %s, leer %s, "
                 "gestört %s, Qualitätsschutz %s, ungeeignet %s, versucht %s, frei %s",
                 nach or "Start", _revolver.reihenfolge, sorted(_revolver.ausgeschaltet),
                 sorted(verfuegbar), [a for a in _revolver.reihenfolge
                                     if _revolver.ist_gesperrt(a, jetzt)],
                 [a for a in _revolver.reihenfolge if _revolver.ist_gestoert(a, jetzt)],
                 sorted(qualitaet), sorted(ungeeignet), list(versucht), frei)
        return frei, moeglich, bool(qualitaet)

    @staticmethod
    def _codex_bis(jetzt):
        """Rückkehrzeit des Codex-Wochenlimits aus dem Leser, sonst None."""
        if not _leser.codex_text():
            return None
        stand = _leser.werte("codex").werte
        bis = lokal_naiv(stand.woche.reset) if stand is not None and stand.woche else None
        return bis if bis is not None and bis > jetzt else None

    def _revolver_zustaende(self):
        jetzt = datetime.now()
        return patronen_zustaende(_revolver, jetzt, self._codex_bis(jetzt))

    def _revolver_status_zeigen(self, vorsatz=""):
        """Die eine Statuszeile: wer arbeitet, wer leer oder gestört ist, bis wann.
        Ersetzt die früheren Einzelmeldungen zu Claude- und Codex-Rückkehr."""
        try:
            jetzt = datetime.now()
            zeile = revolver_statuszeile(_revolver, jetzt, getattr(self, "_revolver_aktiv", "")
                                         if self._auftrag_laeuft else "",
                                         self._codex_bis(jetzt))
            info = getattr(self, "_kontingent_info", None) or {}
            self._status_zeigen(" ".join(t for t in (vorsatz or info.get("warte_grund"), zeile)
                                         if t))
        except Exception as fehler:  # noqa: BLE001
            log.exception("Revolver-Statuszeile: %s", fehler)

    def _rueckkehr_von(self, name):
        """Bekannte Rückkehrzeit einer Patrone (Sperre, Störung, Codex-Woche)."""
        for patrone, _art, bis in self._revolver_zustaende():
            if patrone == name:
                return bis
        return None

    def _revolver_protokoll_schreiben(self, kontext, patrone, ereignis, grund, rueckkehr=None):
        nummer = kontext.get("block_nummer") or kontext.get("bruecke_nummer")
        _revolver_protokoll.schreiben(nummer, patrone, ereignis, grund, rueckkehr)

    def _revolver_gewaehlt(self, name, ereignis, grund, kontext, rueckkehr=None):
        """Merkt die arbeitende Patrone, protokolliert die Wahl und zeigt die Zeile."""
        self._revolver_aktiv = name
        self._revolver_protokoll_schreiben(kontext, name, ereignis, grund, rueckkehr)
        self._revolver_status_zeigen()

    def _revolver_wieder_starten(self):
        self._auftrag_laeuft = True
        self._auftrags_beginn = datetime.now()
        self._auftrags_uhr.start()
        self.balken.animation_starten()

    def _patrone_wechseln(self, alt, neu, grund, kontext):
        satz = f"Patrone gewechselt: {alt} -> {neu} (Grund {grund})"
        kontext["wechsel"].append(satz)
        kontext["wechsel"].append(f"Gewechselt von {alt} zu {neu}, Grund: {grund.rstrip('.')}.")
        log.warning("%s", satz)
        self._verlauf_anhaengen(satz, "hinweis")
        ansage = (f"{alt} nicht verfügbar, Auftrag geht an {neu}."
                  if kontext.get("ausfallwechsel") else satz)
        self.sprecher.sprich(ansage, art="immer")
        self._revolver_gewaehlt(neu, "wechsel", f"{alt}: {grund}", kontext,
                                rueckkehr=self._rueckkehr_von(alt))
        self._auto_anbieter_starten(neu, kontext)

    def _revolver_kontext(self, text, claude_starten, bruecke_nummer, block_nummer,
                          eingang_datei):
        werte = einstellungen_lesen()
        wahl = ausfuehrer_erkennen(text)
        name = "Claude" if wahl in (None, "claude") else BAUER_NAMEN.get(wahl)
        kontext = {"bruecke_nummer": bruecke_nummer, "block_nummer": block_nummer,
                   "eingang_datei": eingang_datei, "text": text, "original": text,
                   "bilder": self._aktuelle_bilder, "claude_starten": claude_starten,
                   "wechsel": [], "hinweise": [], "versucht": {}, "gestartet": set(),
                   "ausfallwechsel": ausfallwechsel_lesen(werte)}
        if name is not None:
            kontext["vertrauen_hoechstens"] = aw.stufe(werte, name)
        return kontext

    def _auto_starten(self, text, claude_starten, bruecke_nummer, block_nummer,
                      eingang_datei) -> None:
        kontext = self._revolver_kontext(text, claude_starten, bruecke_nummer,
                                       block_nummer, eingang_datei)
        self._auto_auswahl_starten(kontext)

    def _auto_auswahl_starten(self, kontext, *, ohne_claude=False):
        reihe, moeglich, qualitaet = self._revolver_auswahl(kontext)
        if ohne_claude:
            reihe = [name for name in reihe if name != "Claude"]
        if reihe:
            self._revolver_gewaehlt(reihe[0], "wahl", "Reihenfolge", kontext)
            self._auto_anbieter_starten(reihe[0], kontext)
        elif kontext.get("rollensperren") and not moeglich:
            meldung = "\n".join(kontext["rollensperren"].values())
            self._bauer_kontext = kontext
            self._bauer_fertig({"grund": "Keine freigegebene Patrone verfügbar", "bericht": meldung})
        elif not self._revolver_warten(
                kontext, "keine Patrone frei",
                nur_claude=qualitaet and "Claude" not in kontext.get("rollensperren", {})):
            self._bauer_kontext = kontext
            self._bauer_fertig({"grund": _ALLE_ANBIETER_LEER, "bericht": _ALLE_ANBIETER_LEER})

    def _auto_anbieter_starten(self, name: str, kontext: dict) -> None:
        if name == "Claude":
            werte = einstellungen_lesen()
            kontext.setdefault("vertrauen_hoechstens", aw.stufe(werte, "Claude"))
            self._auto_claude_wechsel = kontext["wechsel"]
            self._auto_kontext = kontext
            self._bruecke_code_nummer = kontext["bruecke_nummer"]
            self._aktueller_block_nummer = kontext["block_nummer"]
            self._eingang_code_datei = kontext["eingang_datei"]
            kontext.setdefault("gestartet", set()).add(name)
            kontext["claude_starten"]()
        else:
            self._bauer_starten(name.lower(), kontext["text"], kontext["bruecke_nummer"],
                                kontext["block_nummer"], kontext["eingang_datei"], auto=kontext)

    def _bauer_starten(self, bauer: str, text: str, bruecke_nummer, block_nummer,
                       eingang_datei, *, auto: dict | None = None) -> None:
        """Gibt den Auftrag an einen externen Bauer (core/bauer_extern.py) statt
        an Claude. Der Lauf geschieht im BauerFaden; `_bauer_fertig` schliesst ab."""
        name = BAUER_NAMEN[bauer]
        self._bauer_kontext = {**(auto or {}), "bauer": bauer, "bruecke_nummer": bruecke_nummer,
                               "block_nummer": block_nummer, "eingang_datei": eingang_datei}
        self._bruecke_code_nummer = None
        self._aktueller_block_nummer = None
        self._eingang_code_datei = None
        self._taetigkeit_zeigen("beginnt")
        self._start_fertig_zeile("start", name, block_nummer if block_nummer is not None
                                 else bruecke_nummer)
        self._status_zeigen(f"{name} wird vorbereitet.")
        log.info("Auftrag für externen Bauer %s vorbereitet", name)
        wechsel = {}
        if auto is not None:
            auto.setdefault("vertrauen_hoechstens", aw.stufe(einstellungen_lesen(), name))
            auto.setdefault("gestartet", set()).add(name)
            wechsel = ({"fest": True} if auto.get("fest") else {"auto": True})
            wechsel["ausfallwechsel"] = ausfallwechsel_lesen()
            wechsel["vertrauen_hoechstens"] = auto["vertrauen_hoechstens"]
        faden = BauerFaden(bauer, self.projekt.pfad, text, self.nur_lesen, self, **wechsel)
        faden.auftragsnummer = (bruecke_nummer if bruecke_nummer is not None
                                else block_nummer if block_nummer is not None else "lokal")
        faden.gestartet_da.connect(self._bauer_modell_zeigen)
        faden.lebenszeichen_da.connect(self.ausgabekopf.lebenszeichen_melden)
        faden.anzeige_da.connect(self._bauer_zeile_zeigen)
        faden.aktionsfreigabe_da.connect(self._aktionsfreigabe_fragen)
        faden.fertig_da.connect(self._bauer_fertig)
        self._bauer_faden = faden
        faden.start()

    @slot_geschuetzt
    def _bauer_modell_zeigen(self, name: str) -> None:
        self.balken.ausfuehrer_setzen(name)
        self.ausgabekopf.lebenszeichen_starten(name, self.projekt.pfad)
        self.ausgabekopf.modell_zeigen(name)
        log.info("Externer Bauer %s gestartet", name)
        if name == "OpenRouter":
            kosten = bauer_extern.OPENROUTER_KOSTEN
            self._verlauf_anhaengen(kosten, "hinweis")
            self._revolver_protokoll_schreiben(self._bauer_kontext, name, "kosten", kosten)
            log.info("%s", kosten)
        if name != "Codex":
            self._zustand_zeigen("arbeitet")
        self._taetigkeit_zeigen("arbeitet" if name == "Codex" else f"{name} arbeitet")
        self._status_zeigen(f"{name} arbeitet.")
        if not self._bauer_kontext.get("wechsel"):
            self.sprecher.sprich(f"{name} arbeitet.", art="auftrag")

    def _start_fertig_zeile(self, wie: str, ausfuehrer: str, nummer, *, ok: bool = True,
                            abgebrochen: bool = False) -> None:
        """Zeile "Auftrag N gestartet ..." bzw. "Auftrag N fertig ..." im Ausgabefeld,
        für alle Ausführer gleich. Fehler hier dürfen den Auftrag nie stören."""
        try:
            if wie == "start":
                projekt = fremdbauer_anzeige.schwaerzen(self.projekt.name)
                text = fremdbauer_anzeige.startzeile(nummer, ausfuehrer, projekt)
                art = "hinweis"
            else:
                beginn = self._auftrags_beginn
                laufzeit = (datetime.now() - beginn).total_seconds() if beginn else 0
                text = fremdbauer_anzeige.fertigzeile(nummer, ausfuehrer, laufzeit, ok,
                                                      abgebrochen)
                art = "hinweis" if ok or abgebrochen else "fehler"
            log.info("%s", text)
            self._verlauf_anhaengen(text, art)
        except Exception as fehler:  # noqa: BLE001
            log.warning("Start-/Fertigzeile nicht angezeigt: %s", type(fehler).__name__)

    def _stille_zeigen(self) -> None:
        """Rot im Lebenszeichen: ehrlich sagen, dass nichts kam - ohne Zwischenstand zu erfinden."""
        try:
            quelle = self.ausgabekopf._lebenszeichen_quelle or "Ausführer"
            self._verlauf_anhaengen(
                f"{quelle}: keine Meldungen und keine Dateiänderungen seit mindestens "
                "300 s. Der Ausführer kann trotzdem weiterarbeiten.", "hinweis")
        except Exception as fehler:  # noqa: BLE001
            log.warning("Stille nicht angezeigt: %s", type(fehler).__name__)

    @slot_geschuetzt
    def _bauer_zeile_zeigen(self, name: str, art: str, text: str) -> None:
        if name != "Codex" and (
                art in WERKZEUG_ZUSTAENDE or art in {"fehler", "antwort", "frage"}):
            zustand = {"antwort": "arbeitet", "frage": "wartet"}.get(art, art)
            self._zustand_zeigen(zustand)
            self._taetigkeit_zeigen(f"{name} {ZUSTAND_TAETIGKEIT[zustand]}")
        self._verlauf_anhaengen(text, art)

    @slot_geschuetzt
    def _bauer_fertig(self, ergebnis: dict) -> None:
        """Abschluss eines externen Laufs: Anzeige, Bericht, Brueckenupload,
        Ansage, naechster Auftrag."""
        kontext, self._bauer_kontext = self._bauer_kontext, {}
        ergebnis = dict(ergebnis)
        for feld in ("antwort", "bericht", "grund", "ausfall"):
            if ergebnis.get(feld):
                ergebnis[feld] = fremdbauer_anzeige.schwaerzen(ergebnis[feld])
        faden, self._bauer_faden = self._bauer_faden, None
        name = kontext.get("name") or BAUER_NAMEN.get(kontext.get("bauer", ""), "Bauer")
        if ergebnis.get("grund") == bauer_extern.openrouter_kosten.LIMIT:
            self._verlauf_anhaengen(ergebnis["grund"], "hinweis")
        for meldung in ergebnis.get("vertrauensabsenkungen", ()):
            self._bauer_zeile_zeigen(name, "hinweis", meldung)
        fest = kontext.pop("fest", False)
        if kontext.get("bauer") == "codex":
            _leser.jetzt_lesen()  # Codex hat gerade geschrieben: Limits frisch lesen
        wechsel_an = ausfallwechsel_lesen()
        kontext["ausfallwechsel"] = wechsel_an
        start_fehler = bool(ergebnis.get("limit") or ergebnis.get("ausfall")
                            or ergebnis.get("uebersprungen"))
        auto_wechsel = (kontext.get("wechsel")
                        if not fest or (wechsel_an and start_fehler) else None)
        if faden is not None:
            try:
                self.ausgabekopf.lebenszeichen_stoppen()
                self.ausgabekopf.modell_zeigen("Kein Bauer aktiv")
            except Exception as fehler:
                log.exception("Modellanzeige nach Bauerlauf nicht aktualisiert: %s", fehler)
            if isinstance(faden, BauerFaden) and faden.ist_abgebrochen():
                ergebnis["abgebrochen"] = True
            faden.finished.connect(faden.deleteLater)
            if not faden.isRunning():
                faden.deleteLater()
        verweigert = ergebnis.get("rollenablehnung")
        if (verweigert and "original" in kontext and not self._schliesst
                and not ergebnis.get("abgebrochen")):
            Werkbank._rollen_wechsel(self, name, verweigert, kontext)
            return
        # Strg+Z kann nach einem externen Lauf zum Sicherungspunkt zurück.
        sitzung = getattr(getattr(self, "faden", None), "sitzung", None)
        if sitzung is not None and ergebnis.get("punkt") is not None:
            sitzung.wache.letzter_punkt = ergebnis["punkt"]

        if (fest and not ergebnis.get("aktionsberichte")
                and not (wechsel_an and auto_wechsel is not None and start_fehler)
                and not (ergebnis.get("ok") or ergebnis.get("abgebrochen")
                         or self._schliesst or ergebnis.get("fester_grund"))):
            grund = ergebnis.get("grund") or "Ausführer ausgefallen"
            if ergebnis.get("limit"):
                jetzt = datetime.now()
                grund = f"{name}-Kontingent erschöpft"
                bis = ergebnis.get("freigabe") or (self._codex_bis(jetzt) if name == "Codex" else None)
                if bis is not None and bis > jetzt:
                    _revolver.sperre_bis(name, bis)
                    if ergebnis.get("rueckbau_ok"):
                        if self._fest_warten(kontext, name, grund, bis):
                            return
                        grund += ". Wartestellung fehlgeschlagen"
                    else:
                        grund += ". Rückbau fehlgeschlagen"
            satz = self._fester_grund(name, grund)
            ergebnis.update(grund=satz, bericht=f"Ausführer: {name}\n\n{satz}")

        if (name == "OpenRouter" and not ergebnis.get("ok")
                and not ergebnis.get("abgebrochen")):
            grund = ergebnis.get("grund") or "OpenRouter fehlgeschlagen"
            log.warning("OpenRouter: %s", grund)
            self._revolver_protokoll_schreiben(kontext, name, "fehler", grund)

        if auto_wechsel is not None:
            name = BAUER_NAMEN.get(kontext.get("bauer"), "")
            inhalt = ergebnis.get("bericht", "")
            if name:
                _, _, inhalt = inhalt.partition("\n")
                inhalt = inhalt.lstrip("\n")
            if ergebnis.get("abgebrochen") or self._schliesst:
                inhalt = "Abgebrochen."
                ergebnis["abgebrochen"] = True
            elif ergebnis.get("limit") or ergebnis.get("ausfall") or ergebnis.get("uebersprungen"):
                jetzt = datetime.now()
                ausfall = ergebnis.get("ausfall")
                grund = ausfall or ("Limit erreicht" if ergebnis.get("limit") else ergebnis["grund"])
                versucht = kontext.setdefault("versucht", {})
                versucht[name] = grund
                if ausfall:
                    _revolver.stoerung_setzen(name, jetzt)
                elif ergebnis.get("limit"):
                    freigabe = ergebnis.get("freigabe")
                    if freigabe is not None and freigabe > jetzt:
                        _revolver.sperre_bis(name, freigabe + timedelta(minutes=2))
                    elif name == "Codex" and (bis := self._codex_bis(jetzt)) is not None:
                        _revolver.sperre_bis(name, bis)
                    else:
                        _revolver.sperre_setzen(name, jetzt)
                mit_ausfall = any(g.startswith("Ausfall") for g in versucht.values())
                if not (ergebnis.get("rueckbau_ok") or ergebnis.get("uebersprungen")):
                    inhalt = f"{name}: {grund}. Rückbau fehlgeschlagen, Auftrag gestoppt."
                elif wechsel_an:
                    if self._ausfall_weiter(kontext, name, grund):
                        return
                    inhalt = "Alle geeigneten Patronen versucht, Auftrag fehlgeschlagen."
                else:
                    reihe, moeglich, qualitaet = self._revolver_auswahl(kontext, nach=name)
                    if reihe:
                        self._patrone_wechseln(name, reihe[0], grund, kontext)
                        return
                    kontext["bauer_zuletzt"] = name
                    if (qualitaet or moeglich or not mit_ausfall) and self._revolver_warten(
                            kontext, f"{name}: {grund}", nur_claude=qualitaet,
                            fortsetzen=mit_ausfall):
                        return
                    inhalt = "Alle geeigneten Patronen versucht, Auftrag fehlgeschlagen."
                ergebnis["grund"] = inhalt
                ursachen = dict(kontext.get("ungeeignet", {}))
                ursachen.update(versucht)
                inhalt += "\n\nVersuchte Patronen:\n" + "\n".join(
                    f"- {patrone}: {ursache}" for patrone, ursache in ursachen.items())
            ergebnis["bericht"] = _auto_bericht(
                name, auto_wechsel, inhalt,
                auto=ausfuehrer_erkennen(kontext.get("original")) == "auto",
                hinweise=kontext.get("hinweise", []))

        self._auftrag_lauf_beenden()
        self._auftrags_uhr.stop()
        try:
            self.balken.animation_stoppen()
        except Exception as fehler:  # noqa: BLE001
            log.exception("Anzeige nach Bauerlauf nicht aktualisiert: %s", fehler)
        eingang_datei = kontext.get("eingang_datei")
        self._bruecke_code_nummer = None
        self._aktueller_block_nummer = None
        self._eingang_code_datei = None
        if eingang_datei is not None:
            abschliessen(eingang_datei)
        self.letzte_antwort = ergebnis.get("antwort", "")
        bericht = ergebnis.get("bericht", "")
        hinweise = _abschluss_hinweise(ergebnis)
        sonstige = _abschluss_hinweise(ergebnis, fuer_bericht=True)
        qualitaet = Werkbank._qualitaet_vermerken(
            self, ergebnis, kontext.get("original", getattr(self, "letzter_auftrag", "")), name,
            kontext.get("bruecke_nummer"), bruecke=True)
        if qualitaet:
            bericht += f"\n\n{qualitaet}"
        if sonstige:
            bericht = "\n\n".join(filter(None, (bericht, *sonstige)))
        for vermerk in (ergebnis.get("rechte_protokoll"), ergebnis.get("werkzeugbericht")):
            if vermerk and vermerk not in bericht:
                kopf, trennung, rest = bericht.partition("\n")
                bericht = f"{kopf}\n{vermerk}{trennung}{rest}"
        schluss = fehlerbilanz.block(ergebnis.get("bilanz"))
        if schluss:
            bericht = f"{bericht.rstrip()}\n\n{schluss}\n"
        for vermerk in ergebnis.get("aktionsberichte", ()):
            bericht += f"\n\n{vermerk}"
            self._verlauf_anhaengen(vermerk.splitlines()[0], "hinweis")
        if getattr(self, "_pending_aktionsfreigabe", None) is not None:
            self._pending_aktionsfreigabe = None
            self.frage_offen = False
        self._letzter_bericht = fremdbauer_anzeige.schwaerzen(bericht)
        self._letzter_bericht_pfad = (
            self._bericht_datei_speichern() if self._letzter_bericht else None)
        if ergebnis.get("abgebrochen"):
            self._zustand_zeigen("abgebrochen")
            satz, art, zustand = "Abgebrochen.", "fertig", "abgebrochen"
        elif ergebnis.get("ok"):
            self._zustand_zeigen("fertig")
            satz, art, zustand = f"{name} fertig.", "fertig", "fertig"
        else:
            self._zustand_zeigen("fehler")
            satz, art = (ergebnis.get("grund") or f"{name} fehlgeschlagen").rstrip(".") + ".", "fehler"
            zustand = "FEHLER"
        abschluss = ZUSTAND_TAETIGKEIT[zustand.lower()]
        if zustand == "fertig" and hinweise:
            satz, zustand = f"{name} fertig mit Hinweis.", "fertig mit Hinweis"
        openrouter = kontext.get("bauer") in BAUER_NAMEN and name != "Codex"
        if openrouter:
            abschluss = f"{name} {abschluss}"
        self.balken.auftrag_beendet("code", abschluss)
        if openrouter:
            self._taetigkeit_zeigen(abschluss)
        hinweis = ""
        if kontext.get("bruecke_nummer") is not None:
            self._bruecke_bericht_hochladen(kontext["bruecke_nummer"], self._letzter_bericht or satz)
            hinweis = " Bericht an Brücke hochgeladen."
        ansage = f"Fehler: {satz}" if zustand == "FEHLER" else satz
        self._status_zeigen(ansage)
        if openrouter and ergebnis.get("ok") and self.letzte_antwort:
            self._verlauf_anhaengen(f"Ergebnis: {self.letzte_antwort}", "antwort")
        self._start_fertig_zeile(
            "fertig", name, kontext.get("block_nummer") if kontext.get("block_nummer") is not None
            else kontext.get("bruecke_nummer"), ok=bool(ergebnis.get("ok")),
            abgebrochen=bool(ergebnis.get("abgebrochen")))
        self._verlauf_anhaengen(satz + hinweis, "fehler" if zustand == "FEHLER" else "hinweis")
        for vermerk in hinweise:
            self._verlauf_anhaengen(vermerk, "hinweis")
        self.sprecher.sprich(ansage, art=art)
        _fertigmeldung_starten(
            self, kontext.get("block_nummer"), kontext.get("bruecke_nummer"),
            zustand, self._letzter_bericht or satz, bericht_pfad=self._letzter_bericht_pfad,
            protokoll_nummer=ergebnis.get("protokoll_nummer"),
        )
        self._naechsten_starten()
        self._statusleiste_aktualisieren()

    def _hintergrund_einbauen(self) -> None:
        self._hintergrund = Hintergrund(REGISTER)
        self._hintergrund_stand = Anzeigestand()
        self._hintergrund_liste: QListWidget | None = None
        self._hintergrund_abfrage = None
        self.hintergrundanzeige = _SanduhrKnopf("⌛ Hintergrund: 0")
        self.hintergrundanzeige.setObjectName("hintergrundanzeige")
        self.hintergrundanzeige.setProperty("aktiv", False)
        self.hintergrundanzeige.setAccessibleName("Hintergrund: 0, aus")
        self.hintergrundanzeige.setFocusPolicy(Qt.StrongFocus)
        self.hintergrundanzeige.setCursor(Qt.PointingHandCursor)
        self.hintergrundanzeige.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
        self.hintergrundanzeige.clicked.connect(self._hintergrund_oeffnen)
        reihe = self.ausgabekopf._zweite_reihe
        reihe.insertWidget(reihe.indexOf(self.ausgabekopf.warteanzeige) + 1, self.hintergrundanzeige)
        reihe.skalierbare_felder.append(self.hintergrundanzeige)
        self._hintergrund_aktualisieren()
        self._hintergrund_uhr = QTimer(self, interval=HINTERGRUND_ABSTAND_MS)
        self._hintergrund_uhr.timeout.connect(self._hintergrund_aktualisieren)
        self._hintergrund_uhr.start()
        self._sanduhr_uhr = QTimer(self, interval=400)
        self._sanduhr_uhr.timeout.connect(self._sanduhr_aktualisieren)
        self._sanduhr_uhr.start()

    def _sanduhr_aktualisieren(self) -> None:
        abfrage = self._hintergrund_abfrage
        stand = self._hintergrund_stand
        if abfrage is not None and abfrage.done():
            self._hintergrund_abfrage = None
            try:
                stand = abfrage.result()
            except (OSError, ValueError, IndexError):
                pass
        stand = self._hintergrund.anzeigestand(stand)
        if stand != self._hintergrund_stand:
            self._hintergrund_anzeigen(stand)
        if self._hintergrund_stand.anzahl:
            self.hintergrundanzeige.sanduhr_drehen()
        else:
            self.hintergrundanzeige.sanduhr_aufrichten()

    def _hintergrund_aktualisieren(self) -> None:
        if self._hintergrund_abfrage is None:
            self._hintergrund_abfrage = _HINTERGRUND_LESER.submit(self._hintergrund.abfragen)

    def _hintergrund_anzeigen(self, stand: Anzeigestand) -> None:
        vorher = self._hintergrund_stand
        self._hintergrund_stand = stand
        if bool(vorher.anzahl) != bool(stand.anzahl):
            chip = self.hintergrundanzeige
            chip.setProperty("aktiv", bool(stand.anzahl))
            chip.style().unpolish(chip)
            chip.style().polish(chip)
            chip.update()
        text = f"Hintergrund: {stand.anzahl}"
        chiptext = f"⌛ {text}"
        if self.hintergrundanzeige.text() != chiptext:
            self.hintergrundanzeige.setText(chiptext)
            zustand = "aktiv" if stand.anzahl else "aus"
            self.hintergrundanzeige.setAccessibleName(f"{text}, {zustand}")
        if vorher.zeilen != stand.zeilen:
            self._hintergrund_liste_zeigen()
        if stand.ansage:
            art = "fehler" if stand.ansage == "Hintergrund fehlgeschlagen" else "fertig"
            self.sprecher.sprich(stand.ansage, unterbrechen=False, art=art)

    def _hintergrund_oeffnen(self) -> None:
        dialog = RollDialog(self)
        dialog.setObjectName("hintergrunddialog")
        dialog.setWindowTitle("Hintergrundprozesse")
        aufbau = dialog.aufbau
        liste = QListWidget(dialog)
        liste.setAccessibleName("Hintergrundprozesse")
        dialog.resize(max(480, self.width() // 2), max(300, self.height() // 2))
        aufbau.addWidget(liste)
        schliessen = QPushButton("Schließen", dialog)
        schliessen.setAccessibleName("Schließen")
        schliessen.clicked.connect(dialog.accept)
        aufbau.addWidget(schliessen)
        self._hintergrund_liste = liste
        stand = self._hintergrund.anzeigestand(self._hintergrund_stand)
        if stand != self._hintergrund_stand:
            self._hintergrund_anzeigen(stand)
        self._hintergrund_liste_zeigen()
        with fokus_zurueck():
            dialog.exec()
        self._hintergrund_liste = None
        dialog.deleteLater()

    def _hintergrund_liste_zeigen(self) -> None:
        liste = self._hintergrund_liste
        if liste is None:
            return
        zustaende = {
            "gelb": ("▲", "Läuft"),
            "hinweis": ("⚠", "Hinweis"),
            "grün": ("●", "Beendet"),
            "rot": ("■", "Fehlgeschlagen"),
        }
        position = liste.verticalScrollBar().value()
        auswahl = liste.currentRow()
        liste.clear()
        for zeile in self._hintergrund_stand.zeilen:
            symbol, zustand = zustaende[zeile.farbe]
            eintrag = QListWidgetItem(f"{symbol}  {zeile.name} · {zeile.laufzeit} · {zustand}", liste)
            eintrag.setData(Qt.AccessibleDescriptionRole, zustand)
        if not self._hintergrund_stand.zeilen:
            liste.addItem("Keine Hintergrundprozesse.")
        if 0 <= auswahl < liste.count():
            liste.setCurrentRow(auswahl)
        liste.verticalScrollBar().setValue(position)

    _warteschlange_pausiert = False
    _warteschlange_gespeichert = False

    def _gespeicherte_warteschlange_laden(self) -> None:
        werte = einstellungen_lesen()
        self._warteschlange_pausiert = werte.get("warteschlange_pausiert") is True
        projekt = str(self.projekt.pfad)
        gespeichert = werte.get("pausenwarteschlangen", {}).get(projekt, {})
        for liste, name in ((self._warteschlange, "wartend"),
                            (self._sparmodus_wartend, "sparmodus")):
            for eintrag in gespeichert.get(name, []):
                text, bilder, bruecke, block, datei, modell, grund, quelle, zeit, sticky, hinweis = eintrag
                if datei and not Path(datei).is_file():
                    continue
                liste.append((text, [Path(bild) for bild in bilder], bruecke, block,
                              Path(datei) if datei else None, modell, grund, quelle,
                              datetime.fromisoformat(zeit), sticky, hinweis))
        self._warteschlange_gespeichert = bool(gespeichert)
        self._sparmodus_aktiv = bool(self._sparmodus_wartend)

    def _gespeicherte_eingangsdateien(self, pfad: Path) -> bool:
        return any(eintrag[4] == pfad
                   for eintrag in (*self._warteschlange, *self._sparmodus_wartend))

    def _pausenstand_schreiben(self, *, pausiert=None) -> bool:
        werte = einstellungen_lesen()
        schlangen = werte.setdefault("pausenwarteschlangen", {})
        projekt = str(self.projekt.pfad)
        stand = {}
        for liste, name in ((self._warteschlange, "wartend"),
                            (self._sparmodus_wartend, "sparmodus")):
            if liste:
                stand[name] = [
                    [text, [str(bild) for bild in bilder], bruecke, block,
                     str(datei) if datei else None, modell, grund, quelle,
                     zeit.isoformat(), sticky, hinweis]
                    for text, bilder, bruecke, block, datei, modell, grund, quelle, zeit,
                    sticky, hinweis in liste
                ]
        if stand:
            schlangen[projekt] = stand
        else:
            schlangen.pop(projekt, None)
        if pausiert is not None:
            werte["warteschlange_pausiert"] = pausiert
        if not einstellungen_schreiben(werte):
            self.sprecher.sprich("Warteschlange konnte nicht gespeichert werden.", art="fehler")
            return False
        self._warteschlange_gespeichert = bool(stand)
        return True

    def _lokalen_auftrag_zurueckstellen(self, art, text, block_nummer) -> None:
        if block_nummer is not None:
            text = f"Block {block_nummer}\n{text}\nEnde Block {block_nummer}"
        try:
            ablegen(QUELLE_LOKAL, f"#{art.upper()}#\n{text}", projekt=self.projekt.name)
        except OSError:
            log.exception("Pausierter Auftrag konnte nicht abgelegt werden")
            self.sprecher.sprich("Auftrag konnte nicht gespeichert werden.", art="fehler")
            return
        self.sprecher.sprich("Auftrag wartet. Warteschlange pausiert.", art="auftrag")

    def _pauseknopf_anzeigen(self) -> None:
        pausiert = self._warteschlange_pausiert
        self.pauseknopf.setText("▶  Weitermachen" if pausiert else "Ⅱ  Pausieren")
        self.pauseknopf.setAccessibleName(
            "Warteschlange pausiert. Weitermachen" if pausiert else "Warteschlange pausieren")
        self.pauseknopf.setProperty("pausiert", pausiert)
        stil = self.pauseknopf.style()
        stil.unpolish(self.pauseknopf)
        stil.polish(self.pauseknopf)

    @slot_geschuetzt
    def _pause_umschalten(self) -> None:
        pausiert = not self._warteschlange_pausiert
        if not self._pausenstand_schreiben(pausiert=pausiert):
            return
        fenster = [self] + [bank for bank in OFFENE_FENSTER
                            if bank is not self and isinstance(bank, Werkbank)]
        for bank in fenster:
            bank._warteschlange_pausiert = pausiert
            bank._pauseknopf_anzeigen()
            if bank is not self and pausiert:
                bank._pausenstand_schreiben()
        satz = "Warteschlange pausiert." if pausiert else "Warteschlange läuft weiter."
        self.sprecher.sprich(satz, art="immer")
        if not pausiert:
            for bank in fenster:
                if bank._kontingent_fortsetzung_faellig:
                    bank._kontingent_fortsetzen()
                bank._naechsten_starten()

    def _pausenstand_aktualisieren(self) -> None:
        if self._warteschlange_pausiert or self._warteschlange_gespeichert:
            self._pausenstand_schreiben()

    _kontingent_fortsetzung_faellig = False

    def _warteschlange_zeigen(self) -> None:
        """Bringt die Zahl der wartenden Auftraege in die Kopfzeile."""
        try:
            self.ausgabekopf.warteschlange_zeigen(len(self._warteschlange))
        except Exception as fehler:  # noqa: BLE001
            log.exception("Warteschlange nicht angezeigt: %s", fehler)
        self._statusleiste_aktualisieren()

    # -- Block 82: Laufende und wartende Auftraege fuer die F2-Ansage -------------

    def _laeuft_kennung(self) -> str:
        """Kennung des GERADE LAUFENDEN Auftrags (CODE, RUN, ADMIN oder BILD)
        fuer "Läuft: ..." - "–", solange nichts laeuft. Eine Kontingent-Pause
        (self._kontingent_info) zaehlt als "läuft": der Auftrag ist nicht
        verloren, nur kurz angehalten (core/fenster.py, _kontingent_pause_behandeln)."""
        if self._kontingent_info is not None:
            info = self._kontingent_info
            return auftrags_kennung(
                info.get("block_nummer"), info.get("quelle") or "Eingabe",
                info.get("zeit") or datetime.now(),
            )
        laeuft = (
            self._auftrag_laeuft
            or (self._terminal_faden is not None and self._terminal_faden.isRunning())
            or (self._bild_faden is not None and self._bild_faden.isRunning())
        )
        if not laeuft:
            return "–"
        return auftrags_kennung(
            self._laufender_block_nummer, self._laufender_quelle or "Eingabe",
            self._laufender_zeit or datetime.now(),
        )

    def _wartet_kennungen(self) -> list[str]:
        """Kennungen aller wartenden Auftraege in Reihenfolge fuer
        "Wartet: ..." - aus drei Quellen, mit Beleg:

        1. self._warteschlange - CODE-Auftraege aus Eingabefeld, Zwischenablage
           (F7/Waechter), Eingangsordner oder Bruecke, aufgereiht in
           `_absenden`, sobald schon ein Auftrag laeuft (siehe dort).
        2. self._sparmodus_wartend - dieselben Quellen, aber vom Sparmodus
           zurueckgestellt (F12 -> Verhalten, siehe _absenden).
        3. core.eingangsordner.wartende_dateien() - #RUN#/#ADMIN#/#BILD#-
           Auftraege aus dem Eingangsordner, die wegen belegtem Terminal/
           Screenshot-Weg per AuftragSpaeter zurueckgestellt wurden (core/
           eingangsordner.py, `verarbeiten`/`zuruecklegen`) UND frisch
           angekommene, noch nicht beanspruchte Dateien - beide liegen
           ununterscheidbar direkt im Eingangsordner. Dateien fuer ein
           anderes als das hier offene Projekt bekommen den Projektnamen
           davor (core/grundlagen.py, auftrags_kennung)."""
        kennungen = []
        for eintrag in (*self._warteschlange, *self._sparmodus_wartend):
            _text, _bilder, _bruecke_nummer, block_nummer, _eingang_datei, \
                _modell_wunsch, _modell_grund, quelle, zeit, _modell_sticky, \
                _modell_hinweis = eintrag
            kennungen.append(auftrags_kennung(block_nummer, quelle, zeit))
        try:
            for pfad in wartende_dateien():
                try:
                    auftrag = auftrag_lesen(pfad, markierung_erkennen)
                except EingangsFehler:
                    continue
                block_nummer, _rest, _vollstaendig = block_erkennen(auftrag.art, auftrag.inhalt)
                zeit = datetime.fromtimestamp(pfad.stat().st_mtime)
                quelle = "Brücke" if auftrag.quelle == QUELLE_BRUECKE else "Eingang"
                projekt = auftrag.projekt if (
                    auftrag.projekt and not projekt_gleichwertig(auftrag.projekt, self.projekt.name)
                ) else None
                kennungen.append(auftrags_kennung(block_nummer, quelle, zeit, projekt))
        except Exception as fehler:  # noqa: BLE001
            log.exception("Eingangsordner-Dateien nicht in 'Wartet' uebernommen: %s", fehler)
        return kennungen

    def _statusleiste_satz(self) -> str:
        """Der gesprochene Satz fuer F2 ('Wo stehen wir')."""
        wartet = self._wartet_kennungen()
        wartet_satz = ", ".join(wartet) if wartet else "keiner"
        pausiert = getattr(self, "_warteschlange_pausiert", False) is True
        pause = "Warteschlange pausiert. " if pausiert else ""
        return f"{pause}Läuft: {self._laeuft_kennung()}. Wartet: {wartet_satz}."

    def _statusleiste_aktualisieren(self) -> None:
        """Kompatibler Aufruf für die frühere Läuft-Anzeige."""
        return

    def _openrouter_tagesverbrauch_zeigen(self):
        feld = getattr(self, "_openrouter_tagesfeld", None)
        if feld is None:
            return
        werte = einstellungen_lesen()
        limit = claude_openrouter.tageslimit(werte)
        kopf = f"{claude_openrouter.betriebsart(werte)} · OpenRouter-Tagesverbrauch"
        stand = getattr(self, "_openrouter_tagesstand", None)
        zeit = stand.get("gemessen") if stand else None
        messung = _leser.router
        if messung.gemessen and (not zeit or messung.gemessen > zeit):
            stand, zeit = messung.werte, messung.gemessen
        text = f"{kopf} · Limit {limit:g} USD"
        if stand and stand["datum"] == datetime.now(timezone.utc).date():
            verbrauch = stand["verbrauch"]
            text += (f" · {verbrauch:.2f} USD verbraucht, "
                     f"{max(0, limit-verbrauch):.2f} USD übrig")
            if verbrauch >= limit:
                text += " · Tageslimit erreicht"
        if zeit:
            text += f" · Messung {zeit.astimezone():%d.%m. %H:%M}"
        if not getattr(self, "_leser_an", True):
            text += " · Automatische Prüfung ausgeschaltet."
        elif messung.fehler:
            text += " · " + messung.fehler
        elif not zeit:
            text += " · Prüfung läuft."
        feld.setText(text)
        feld.setAccessibleName(text)

    @slot_geschuetzt
    def _kontingent_zeigen(self, stufe="", text="", woche_anzeige="", sitzung_anzeige=None):
        """Zeigt beide SDK-Fenster mit dem Zustand der Startfreigabe."""
        Werkbank._openrouter_tagesverbrauch_zeigen(self)
        felder = getattr(self, "_claude_kontingent_felder", ())
        if not felder:
            return
        _, _, fenster = Werkbank._claude_reserve(self, datetime.now())
        zeichen = {
            "frei": "✓",
            "gesperrt": "⛔",
            "unbekannt": "?",
        }
        aktiv = getattr(self, "_leser_an", True)
        if hasattr(self, "_codex_feld"):
            codex = _leser.codex_anzeige() if aktiv else "Automatische Prüfung ausgeschaltet."
            self._codex_feld.setText("Codex · " + codex)
            self._codex_feld.setAccessibleName(self._codex_feld.text())
        for feld, stand, (typ, *_) in zip(felder, fenster, claude_limits.RESERVE_FENSTER):
            symbol = zeichen[stand.zustand]
            messzeit = (stand.gemessen.astimezone().strftime("%d.%m. %H:%M")
                        if stand.gemessen else "—")
            zeile = f"{symbol} Claude {stand.name}"
            if stand.auslastung is not None:
                zeile += (f" · {stand.prozent_text} verbraucht, "
                          f"{100-100*stand.auslastung:g} % übrig · {stand.zustand}")
            zeile += f" · Messung {messzeit} · Grenze {stand.grenze} %"
            if stand.reset:
                zeile += f" · Rücksetzung {stand.reset.astimezone():%d.%m. %H:%M}"
            if stand.hinweis:
                zeile += " · " + stand.hinweis
            if not aktiv:
                zeile += " · Automatische Prüfung ausgeschaltet."
            elif grund := _leser.abfragefehler.get(typ):
                zeile += " · " + grund
            feld.setText(zeile)
            feld.setAccessibleName(zeile)
            if feld.property("kontingent") != stand.zustand:
                feld.setProperty("kontingent", stand.zustand)
                feld.style().unpolish(feld)
                feld.style().polish(feld)

    def _waechter_platzhalter_geometrie(self) -> dict | None:
        """Der Wächter kann ohne Farbblock im Hauptfenster nicht andocken."""
        return None

    def _naechsten_starten(self) -> None:
        """Startet den ersten wartenden Auftrag, wenn die Freigabe vorliegt."""
        if (getattr(self, "_schliesst", False) is True
                or getattr(self, "_warteschlange_pausiert", False) is True
                or getattr(self, "_auftrag_laeuft", False) is True
                or getattr(self, "_kontingent_info", None) is not None
                or not self._warteschlange):
            return
        eintrag = self._warteschlange.pop(0)
        if (getattr(self, "_warteschlange_gespeichert", False) is True
                and not self._pausenstand_schreiben()):
            self._warteschlange.insert(0, eintrag)
            return
        text, bilder, bruecke_nummer, block_nummer, eingang_datei, modell_wunsch, \
            modell_grund, quelle, zeit, modell_sticky, modell_hinweis = eintrag
        self._warteschlange_zeigen()
        log.info("Nächster Auftrag aus der Warteschlange")
        rest = len(self._warteschlange)
        satz = "Nächster Auftrag aus der Warteschlange."
        if rest:
            satz += f" Danach warten noch {rest}." if rest > 1 else " Danach wartet noch einer."
        # Ohne Unterbrechen: der Ergebnissatz des vorherigen Auftrags darf
        # nicht abgeschnitten werden.
        self.sprecher.sprich(satz, unterbrechen=False, art="meldung")
        self._auftrag_starten(text, bilder, ansagen=False, bruecke_nummer=bruecke_nummer,
                               block_nummer=block_nummer, eingang_datei=eingang_datei,
                               modell_wunsch=modell_wunsch, modell_grund=modell_grund,
                               quelle=quelle, zeit=zeit,
                               modell_sticky=modell_sticky, modell_hinweis=modell_hinweis)

    @slot_geschuetzt
    def _warteschlange_leeren(self) -> None:
        """F4: verwirft alle wartenden Auftraege. Der gerade laufende bleibt -
        den beendet der Not-Aus (F8)."""
        anzahl = len(self._warteschlange)
        for _text, _bilder, _bruecke_nummer, _block_nummer, eingang_datei, _modell_wunsch, \
                _modell_grund, _quelle, _zeit, _modell_sticky, _modell_hinweis \
                in self._warteschlange:
            if eingang_datei is not None:
                verwerfen(eingang_datei, "Warteschlange geleert")
        self._warteschlange.clear()
        self._pausenstand_aktualisieren()
        self._warteschlange_zeigen()
        if anzahl == 0:
            satz = "Warteschlange ist schon leer."
        elif anzahl == 1:
            satz = "Warteschlange geleert, ein Auftrag verworfen."
        else:
            satz = f"Warteschlange geleert, {anzahl} Aufträge verworfen."
        log.info("Warteschlange geleert: %d Auftraege verworfen", anzahl)
        self._verlauf_anhaengen(satz, "hinweis")
        self._status_zeigen(satz)
        self.sprecher.sprich(satz)

    @slot_geschuetzt
    def _warteschlange_verwalten(self) -> None:
        """Umschalt+F4: oeffnet die Warteschlange als Liste, damit ein
        einzelner wartender Auftrag entfernt werden kann - ohne wie F4 alle
        auf einmal zu verwerfen. Man reiht z.B. versehentlich einen
        zweiten Auftrag ein, waehrend ein anderer laeuft, und will nur
        diesen einen wieder herausnehmen."""
        if not self._warteschlange:
            satz = "Warteschlange ist leer."
            self._status_zeigen(satz)
            self.sprecher.sprich(satz, art="fehler")
            return
        vorher = len(self._warteschlange)
        dialog = WarteschlangenFenster(self._warteschlange, self)
        with fokus_zurueck():
            dialog.exec()
        self._pausenstand_aktualisieren()
        self._warteschlange_zeigen()
        entfernt = vorher - len(self._warteschlange)
        if entfernt <= 0:
            return
        satz = ("Ein Auftrag aus der Warteschlange entfernt." if entfernt == 1
                else f"{entfernt} Aufträge aus der Warteschlange entfernt.")
        self._verlauf_anhaengen(satz, "hinweis")
        self._status_zeigen(satz)
        self.sprecher.sprich(satz)

    def _vormerkung_zeigen(self, sichtbar: bool) -> None:
        """Blendet die Kachel "Trotzdem hier ausführen" ein oder aus. Sie steht
        nur da, solange ein Auftrag vorgemerkt ist - sonst zeigte sie auf
        nichts."""
        try:
            self.kacheln.kachel_zeigen(TROTZDEM_KENNUNG, sichtbar)
        except Exception as fehler:  # noqa: BLE001
            log.exception("Kachel für die Vormerkung nicht umgeschaltet: %s", fehler)

    @slot_geschuetzt
    def _f5(self) -> None:
        """F5 hat drei Bedeutungen, je nach Lage: liegt ein unvollstaendig
        angekommener Block vor (core/bloecke.py), fuehrt F5 ihn trotzdem
        aus. Sonst, haelt die Projektwarnung gerade einen Auftrag zurueck,
        fuehrt F5 ihn hier aus. Sonst springt sie wie gewohnt ins
        Eingabefeld."""
        if self._pending_block is not None:
            self._block_trotzdem_ausfuehren()
            return
        if vormerkung_offen():
            self._trotzdem_hier()
            return
        self._springe(self.eingabe, "Eingabefeld")

    @slot_geschuetzt
    def _block_trotzdem_ausfuehren(self) -> None:
        """F5 bei einem unvollstaendig angekommenen Block: er laeuft doch,
        obwohl die Zeile "Ende Block N" fehlte."""
        info, self._pending_block = self._pending_block, None
        if info is None:
            return
        satz = f"Block {info['nummer']} läuft trotzdem."
        log.info("Unvollstaendiger Block %d wird trotzdem ausgefuehrt (Art %s)",
                 info["nummer"], info["art"] or "code")
        self._verlauf_anhaengen(satz, "hinweis")
        self._status_zeigen(satz)
        self.sprecher.sprich(satz, art="auftrag")
        art, inhalt = info["art"], info["inhalt"]
        if art == "bild":
            self._bild_markierung(block_nummer=info["nummer"])
        elif art in ("run", "admin"):
            self._terminal_markierung(art, inhalt, block_nummer=info["nummer"])
        else:
            self.bilder = list(info["bilder"])
            self._absenden(vorspann="Auftrag angenommen.", art=art, inhalt=inhalt,
                            block_angesagt=True)

    @slot_geschuetzt
    def _block_verwerfen(self) -> None:
        """Escape bei einem unvollstaendig angekommenen Block: verwerfen,
        statt ihn auszufuehren."""
        info, self._pending_block = self._pending_block, None
        if info is None:
            return
        satz = f"Block {info['nummer']} verworfen."
        log.info("Unvollstaendiger Block %d verworfen (Art %s)",
                 info["nummer"], info["art"] or "code")
        self._verlauf_anhaengen(satz, "hinweis")
        self._status_zeigen(satz)
        self.sprecher.sprich(satz, art="hinweis")

    @slot_geschuetzt
    def _trotzdem_hier(self) -> None:
        """F5 nach einer Projektwarnung: der vorgemerkte Auftrag läuft doch im
        geöffneten Projekt. Die Vormerkung ist damit verbraucht, ein
        Projektwechsel holt ihn nicht mehr nach."""
        roh = vormerkung_einloesen()
        self._vormerkung_zeigen(False)
        if not roh:
            satz = "Es ist kein Auftrag vorgemerkt."
            self._status_zeigen(satz)
            self.sprecher.sprich(satz, art="meldung")
            return
        satz = f"Auftrag läuft trotzdem in {self.projekt.name}."
        log.info("%s %s", satz, roh[:120])
        self._verlauf_anhaengen(satz, "hinweis")
        self._status_zeigen(satz)
        self.eingabe.setPlainText(roh)
        # Wie beim Nachholen im richtigen Projekt: die Zuordnungspruefung wird
        # uebergangen, sonst hielte dieselbe Warnung den Auftrag sofort wieder
        # auf.
        self._holt_vorgemerkten = True
        try:
            self._absenden(vorspann=satz)
        finally:
            self._holt_vorgemerkten = False

    @slot_geschuetzt
    def _vorgemerkten_holen(self) -> None:
        """Ein Auftrag, der in einem anderen Projekt abgeschickt wurde, aber
        hierher gehoert, laeuft beim Oeffnen dieses Projekts von allein."""
        roh = vormerkung_abholen(self.projekt.name)
        self._vormerkung_zeigen(False)
        if not roh:
            return
        satz = "Vorgemerkter Auftrag wird jetzt ausgeführt."
        log.info("%s %s", satz, roh[:120])
        self._verlauf_anhaengen(satz, "hinweis")
        self._status_zeigen(satz)
        self.eingabe.setPlainText(roh)
        self._holt_vorgemerkten = True
        try:
            self._absenden(vorspann=satz)
        finally:
            self._holt_vorgemerkten = False

    def _wartende_absenden(self) -> None:
        """Reicht Auftraege nach, die vor dem Arbeitsfaden abgeschickt wurden."""
        if not self._wartende_auftraege:
            return
        wartend, self._wartende_auftraege = self._wartende_auftraege, []
        for auftrag in wartend:
            log.info("Vorgemerkten Auftrag nachgereicht")
            Werkbank._claude_starten(self, *auftrag)

    def _not_aus(self) -> None:
        """F8: bricht den laufenden Auftrag ab. Wartende Auftraege werden
        dabei mit verworfen - sonst liefe nach dem Not-Aus der naechste von
        allein los, was niemand erwartet, der eben alles gestoppt hat.
        Schaltet zusaetzlich die Bruecke aus, falls sie an war
        (wissen/plan_bruecke.md, Stufe B3). Bricht ausserdem einen laufenden
        #run#/#admin#-Terminalbefehl hart ab (Block 106) - frueher rief diese
        Methode nur self.faden.not_aus() (die Claude-Code-Sitzung), ein
        haengender Terminalbefehl lief dabei unbeeinflusst weiter."""
        if self._terminal_faden is not None and self._terminal_faden.isRunning():
            self._terminal_faden.not_aus()
            log.info("Not-Aus: laufender Terminalbefehl abgebrochen")
        if self._bauer_faden is not None:
            self._bauer_faden.not_aus()
            log.info("Not-Aus: laufender externer Bauer abgebrochen")
        verworfen = len(self._warteschlange)
        for _text, _bilder, _bruecke_nummer, _block_nummer, eingang_datei, _modell_wunsch, \
                _modell_grund, _quelle, _zeit, _modell_sticky, _modell_hinweis \
                in self._warteschlange:
            if eingang_datei is not None:
                verwerfen(eingang_datei, "Not-Aus")
        self._warteschlange.clear()
        self._pausenstand_aktualisieren()
        self._warteschlange_zeigen()
        kontingent_verworfen = self._kontingent_info is not None
        if kontingent_verworfen:
            self.balken.auftrag_beendet("code", "abgebrochen")
            info = self._kontingent_info
            if info.get("eingang_datei") is not None:
                verwerfen(info["eingang_datei"], "Not-Aus")
            _fertigmeldung_starten(
                self, info.get("block_nummer"), info.get("bruecke_nummer"),
                "abgebrochen", "Abgebrochen (Not-Aus)",
            )
        self._kontingent_uhr.stop()
        self._kontingent_info = None
        satz = "Not-Aus."
        if verworfen == 1:
            satz += " Ein wartender Auftrag verworfen."
        elif verworfen > 1:
            satz += f" {verworfen} wartende Aufträge verworfen."
        if kontingent_verworfen:
            satz += " Kontingent-Pause beendet, wartender Auftrag verworfen."
        werte = einstellungen_lesen()
        if bruecke_aktiv_lesen(werte):
            werte["bruecke_aktiv"] = False
            einstellungen_schreiben(werte)
            # Bewusstes Ausschalten: keine Rueckfrage, keine Warnung "N warten",
            # aber im Log und in der Kopfzeile als "Not-Aus" sichtbar.
            self._bruecke_not_aus = True
            self._bruecke_zustand_anwenden("Not-Aus")
            satz += " Brücke aus."
            log.info("Not-Aus: Brücke zusätzlich ausgeschaltet")
        if bool(werte.get("leitstand_aktiv", False)):
            werte["leitstand_aktiv"] = False
            einstellungen_schreiben(werte)
            self._leitstand_zustand_anwenden()
            satz += " Leitstand aus."
            log.info("Not-Aus: Leitstand zusätzlich ausgeschaltet")
        log.info("Not-Aus, wartende Auftraege verworfen: %d", verworfen)
        # "Abgebrochen." kommt gleich ueber _fertig - diese Zwischenmeldung
        # bleibt still, sonst spricht CWB zweimal fuer denselben Abbruch.
        self.sprecher.sprich(satz)
        self.faden.not_aus()

    def _zuruecknehmen(self) -> None:
        if not self.faden.sitzung:
            return
        urteil = self.faden.sitzung.rueckgaengig()
        self._status_zeigen(urteil.ansage())
        self.sprecher.sprich(urteil.ansage())

    def _bild_waehlen(self) -> None:
        muster = "Bilder (" + " ".join(f"*{e}" for e in BILD_ENDUNGEN) + ")"
        pfade, _ = QFileDialog.getOpenFileNames(self, "Bild anhängen", "", muster)
        for pfad in pfade:
            self.bilder.append(Path(pfad))
        if pfade:
            anzahl = len(self.bilder)
            self.sprecher.sprich(
                "Ein Bild angehängt." if anzahl == 1 else f"{anzahl} Bilder angehängt."
            )

    def _projekt_wechseln(self) -> None:
        """Faden sauber beenden, Projektwahl öffnen, dieses Fenster schließen."""
        self.wechselt = True
        if self in OFFENE_FENSTER:
            OFFENE_FENSTER.remove(self)
        self.sprecher.sprich("Projekt wechseln.")
        try:
            self.faden.beenden()
            self.faden.wait(5000)
        except Exception as fehler:  # noqa: BLE001
            log.exception("Faden beim Projektwechsel nicht beendet: %s", fehler)
        self.start_fenster = Start(self.sprecher, Werkbank, automatisch=False)
        self.start_fenster.show()
        self.close()

    def _neustart(self) -> None:
        """Beendet den laufenden Python-Prozess und startet ihn neu - wie ein
        Neuladen einer Seite. Anders als der Projektwechsel (F9) verwirft das
        auch jeden internen Zustand, der nicht in Dateien gesichert ist."""
        if _LINUX_EINZELSTART is not None:
            self.sprecher.sprich("Kompletter Neustart.")
            _wechsel_starten(self, self._neustart_befehl(), CWB_WURZEL)
            return
        self.sprecher.sprich("Kompletter Neustart.")
        self.wechselt = True
        if self in OFFENE_FENSTER:
            OFFENE_FENSTER.remove(self)
        try:
            self.faden.beenden()
            self.faden.wait(5000)
        except Exception as fehler:  # noqa: BLE001
            log.exception("Faden beim Neustart nicht beendet: %s", fehler)
        try:
            # os.execv wartet unter Windows intern auf das Prozessende des
            # neuen Prozesses, bevor der alte sich beendet - das alte Fenster
            # friert dabei ein, statt zu verschwinden. Daher ein eigener,
            # entkoppelter Prozess statt eines echten Prozess-Austauschs.
            subprocess.Popen(self._neustart_befehl(), cwd=str(CWB_WURZEL))
        except OSError as fehler:
            log.error("Neustart gescheitert: %s", fehler)
            self.sprecher.sprich("Neustart gescheitert.", art="fehler")
            return
        self.close()
        QApplication.instance().quit()

    def _neustart_befehl(self) -> list[str]:
        """Baut die Kommandozeile fuer den Neustart-Unterprozess.

        Im gepackten Zustand (starter.py, setzt `sys.frozen`) hat starter.py
        beim eigenen Start `sys.argv[0]` auf `core/fenster.py` umgeschrieben,
        damit runpy die Datei als __main__ ausfuehrt. Ein Neustart ueber
        `sys.argv` wuerde deshalb core/fenster.py direkt aufrufen und ohne
        den von starter.py gesetzten Suchpfad zum Ordner `pakete` sofort an
        einem fehlenden PySide6-Import scheitern - das Fenster verschwindet,
        ohne dass je ein neues erscheint. Deshalb im gepackten Zustand immer
        ueber starter.py neu starten, im Skript-Start (kein sys.frozen)
        bleibt der bisherige Weg ueber sys.argv unveraendert."""
        if getattr(sys, "frozen", False):
            einstieg = CWB_WURZEL / "starter.py"
            return [sys.executable, str(einstieg)] + sys.argv[1:]
        if getattr(getattr(sys.modules["__main__"], "__spec__", None), "name", None) == "core.fenster":
            return [sys.executable, "-m", "core.fenster", *sys.argv[1:]]
        return [sys.executable] + sys.argv

    def _bild_aus_ablage(self) -> bool:
        ablage = QGuiApplication.clipboard().image()
        if ablage.isNull():
            return False
        ziel = LAUFZEITORDNER / ".ablage"
        try:
            ziel.mkdir(parents=True, exist_ok=True)
            datei = ziel / f"ablage_{len(self.bilder) + 1}.png"
            ablage.save(str(datei), "PNG")
        except OSError as fehler:
            log.error("Bild aus Zwischenablage nicht speicherbar: %s", fehler)
            return False
        self.bilder.append(datei)
        self.sprecher.sprich("Bild aus Zwischenablage angehängt.")
        return True

    def eventFilter(self, gegenstand, ereignis) -> bool:
        art = ereignis.type()
        if art == QEvent.LayoutRequest and gegenstand is self.ausgabekopf:
            # Beide Chipreihen brauchen auch bei wenig Platz ihre volle Höhe.
            gegenstand.setMinimumHeight(gegenstand.sizeHint().height())
        # Strg+Mausrad würde die Schriftgröße aus stil.qss überschreiben.
        if art == QEvent.Wheel and (ereignis.modifiers() & Qt.ControlModifier):
            return True
        return super().eventFilter(gegenstand, ereignis)

    def keyPressEvent(self, ereignis) -> None:
        if ereignis.matches(QKeySequence.Paste) and self._bild_aus_ablage():
            return
        super().keyPressEvent(ereignis)

    def changeEvent(self, ereignis) -> None:
        super().changeEvent(ereignis)
        # Ein neues Stilblatt bringt eine neue Schriftgroesse mit: die eine
        # Zeile wird dann neu ausgemessen und der Text passend gekuerzt. Neu
        # gemessen wird nur bei echtem Schriftwechsel - sonst wuerde jede
        # Groessenaenderung des Fensters (ueber stil_verzoegert) hier immer
        # wieder unnoetig die Kopfzeilen-Maße anfassen.
        if ereignis.type() in (QEvent.StyleChange, QEvent.FontChange) and hasattr(
            self, "ausgabekopf"
        ):
            schrift = self.font()
            schluessel = (schrift.family(), round(schrift.pointSizeF(), 1))
            if schluessel != self._kopf_schrift_merker:
                self._kopf_schrift_merker = schluessel
                # Setzt nur feste Masse an den Kopfzeilen-Widgets selbst
                # (core/kopfzeile.py, masse_festlegen). Ruehrt die
                # Fenstergroesse nicht mehr an - das war die Quelle der
                # resizeEvent-Kaskaden (Korrektur loeste selbst ein neues
                # resizeEvent aus, das die Skalierung erneut anstiess).
                self.ausgabekopf.masse_festlegen()
            self.ausgabekopf.status_zeichnen()

    def resizeEvent(self, ereignis) -> None:
        super().resizeEvent(ereignis)
        # Wiedereintritts-Sperre: setStyleSheet() (in stil_anwenden) loest an
        # jedem Widget - auch hier - ein StyleChange-Ereignis aus, das ueber
        # Qt auch ein resizeEvent nach sich ziehen kann. Das ist keine echte
        # Groessenaenderung durch den Nutzer, sondern ein Nachbeben der
        # eigenen Skalierung - hier wird es nicht weiterverarbeitet, sonst
        # startete stil_verzoegert seinen Zeitgeber immer wieder neu.
        if stil_wird_angewandt():
            return
        log.info(
            "resizeEvent %s: %dx%d (vorher %dx%d)",
            datetime.now().strftime("%H:%M:%S.%f")[:-3],
            self.width(),
            self.height(),
            ereignis.oldSize().width(),
            ereignis.oldSize().height(),
        )
        stil_verzoegert(self.width(), self.height())
        # Die Meldung in der Kopfzeile bleibt einzeilig, also muss die Kuerzung
        # zur neuen Breite passen. Beim allerersten Ereignis steht sie noch nicht.
        if hasattr(self, "ausgabekopf"):
            self.ausgabekopf.status_zeichnen()

    def _hintergrundfaeden_beenden(self) -> None:
        """Block 424: stoppt BildFaden, TerminalFaden und den Leitstand-Faden,
        bevor das Fenster selbst zerstoert wird.

        Alle drei haengen per Qt-Elternschaft an `self` (siehe `eltern`-
        Parameter bei ihrer Erzeugung) und wurden bislang beim Schliessen
        nicht beruecksichtigt: lief einer noch (z.B. ein #RUN#-Gradle-Build
        waehrend Strg+F4), zerstoerte Qt ihn zusammen mit dem Fenster, obwohl
        `isRunning()` noch wahr war - Qt beantwortet das nicht mit einer
        Ausnahme, sondern mit qFatal() und einem harten Prozessabbruch
        (Absturz vom 08.10.2026, 16:58 Uhr: Gradle lief noch, Strg+F4 kam
        dazwischen). `not_aus()` nutzt denselben Abbruchweg wie F8, der den
        Prozessbaum sofort beendet, darum reicht hier ein kurzes Zeitlimit."""
        faden = self._terminal_faden
        if faden is not None and faden.isRunning():
            faden.not_aus()
            if not faden.wait(8000):
                log.error(
                    "Terminalbefehl liess sich beim Beenden nicht rechtzeitig abbrechen"
                )

        bauer = self._bauer_faden
        if bauer is not None:
            bauer.not_aus()
            if bauer.isRunning() and not bauer.wait(8000):
                log.error("Externer Bauer liess sich beim Beenden nicht rechtzeitig abbrechen")

        bild = self._bild_faden
        if bild is not None and bild.isRunning():
            if not bild.wait(BILD_ZEITLIMIT_S * 1000 + 5000):
                log.error(
                    "Bild-Auftrag liess sich beim Beenden nicht rechtzeitig abwarten"
                )

        entscheidung = self.leitstand_faden
        if entscheidung is not None and entscheidung.isRunning():
            if not entscheidung.wait(entscheidung.zeitlimit * 1000 + 5000):
                log.error(
                    "Leitstand-Entscheidung liess sich beim Beenden nicht rechtzeitig "
                    "abwarten"
                )

        # BerichtFaden/NachtberichtFaden (core/bruecke.py) stehen schon in
        # einer eigenen Liste statt nur an einer lokalen Variable - trotzdem
        # haengen sie per Qt-Elternschaft an `self` und muessen vor dem
        # Zerstoeren fertig sein. Jeder Hochladeversuch ist durch
        # bruecke.ZEITLIMIT_SEKUNDEN auf zwei kurze Anfragen begrenzt.
        for faden in list(self._bruecke_berichte) + list(self._nachtberichte):
            if faden.isRunning() and not faden.wait(20000):
                log.error("Bruecken-Hochladung liess sich beim Beenden nicht abwarten")

    def closeEvent(self, ereignis) -> None:
        _leser.stoppen()
        self.ausgabekopf.lebenszeichen_stoppen()
        self._schliesst = True
        if self._auto_claude_wechsel is not None:
            self.faden.not_aus()
        if self in OFFENE_FENSTER:
            OFFENE_FENSTER.remove(self)
        # Nicht die Maximiert-Geometrie merken, sondern die normale - sonst
        # ließe sich nach dem nächsten Start keine kleinere Größe mehr sehen.
        fenster_geometrie_merken(self.normalGeometry())
        try:
            waechter = getattr(self, "ablage_waechter", None)
            if waechter is not None:
                waechter.anhalten()
            eingang_waechter = getattr(self, "eingang_waechter", None)
            if eingang_waechter is not None:
                eingang_waechter.anhalten()
            self._bruecke_stoppen()
            if self._bruecke_zaehl_uhr is not None:
                self._bruecke_zaehl_uhr.stop()
            if self._bruecke_zaehl_faden is not None:
                self._bruecke_zaehl_faden.wait(ZEITLIMIT_ZAEHLEN_MS)
            pausetaste = getattr(self, "_pausetaste", None)
            if pausetaste is not None:
                pausetaste.abmelden()
            self._hintergrundfaeden_beenden()
            self.faden.beenden()
            self.faden.wait(5000)
            if not self.wechselt:
                self.sprecher.beenden()
        except Exception as fehler:  # noqa: BLE001
            log.exception("Beenden gescheitert: %s", fehler)
        super().closeEvent(ereignis)


# ---------------------------------------------------------------------------
# Programmstart
# ---------------------------------------------------------------------------

# ---------------------------------------------------------------------------
# Herzschlag fuer den Waechter-Prozess (core/waechter_anzeige.py)
# ---------------------------------------------------------------------------
# Der Waechter kennt CWB nur ueber STATUS_DATEI - ein eigener, unabhaengiger
# Prozess, der genau deshalb auch anzeigt, wenn dieser Prozess haengt oder
# abstuerzt. Der QTimer unten (main()) laeuft im GUI-Faden und schreibt die
# Datei jede Sekunde neu; haengt der GUI-Faden, bleibt sie automatisch stehen
# - das ist das Signal fuer den Waechter. "Arbeitet" gilt, sobald IRGENDEIN
# offenes Fenster (OFFENE_FENSTER, mehrere Projekte moeglich) einen Auftrag
# laufen hat (Werkbank._auftrag_aktiv, oben). Der Waechter bekommt weiterhin
# den Arbeitszustand und den Minimiert-Status fuer seine Haenge-/Absturzmeldung.

def _herzschlag_schreiben() -> None:
    zustand = "bereit"
    auftrag = ""
    aktives_fenster = None
    for fenster in list(OFFENE_FENSTER):
        try:
            if fenster._auftrag_aktiv():
                zustand = "arbeitet"
                auftrag = fenster._auftrag_kurz()
                aktives_fenster = fenster
                break
        except Exception as fehler:  # noqa: BLE001
            log.exception("Herzschlag: Fensterabfrage gescheitert: %s", fehler)

    geometrie = None
    minimiert = True
    kandidaten = [aktives_fenster] if aktives_fenster is not None else list(OFFENE_FENSTER)
    for fenster in kandidaten:
        if fenster is None:
            continue
        try:
            platz = fenster._waechter_platzhalter_geometrie()
        except Exception as fehler:  # noqa: BLE001
            log.exception("Herzschlag: Platzhaltergeometrie gescheitert: %s", fehler)
            continue
        if platz is not None:
            geometrie = platz
            minimiert = False
            break
        if not fenster.isMinimized():
            minimiert = False

    try:
        STATUS_DATEI.parent.mkdir(parents=True, exist_ok=True)
        daten = {
            "zeit": time.time(), "pid": os.getpid(), "zustand": zustand, "auftrag": auftrag,
            "minimiert": minimiert,
        }
        if geometrie is not None:
            daten.update(geometrie)
        inhalt = json.dumps(daten, ensure_ascii=False)
        temp = STATUS_DATEI.with_suffix(".tmp")
        temp.write_text(inhalt, encoding="utf-8")
        os.replace(temp, STATUS_DATEI)
    except OSError as fehler:
        log.error("Herzschlag nicht schreibbar: %s", fehler)


def _herzschlag_beenden() -> None:
    """An atexit gehaengt: haelt ein regulaeres Programmende fest, damit
    core/waechter_anzeige.py es nicht faelschlich als Absturz meldet. atexit
    laeuft bei einem echten Absturz/Kill nicht - genau der Unterschied, den
    der Waechter braucht."""
    try:
        STATUS_DATEI.write_text(
            json.dumps({"zeit": time.time(), "pid": os.getpid(), "zustand": "beendet"}),
            encoding="utf-8",
        )
    except OSError as fehler:
        log.error("Herzschlag (Ende) nicht schreibbar: %s", fehler)


def _waechter_befehl() -> list[str]:
    """Wie Werkbank._neustart_befehl: im gepackten Zustand (sys.frozen) ueber
    starter.py, sonst fehlt der von starter.py gesetzte Suchpfad zum Ordner
    'pakete' (PySide6 usw.) und der Waechter stuerzte sofort beim Import ab."""
    if getattr(sys, "frozen", False):
        einstieg = CWB_WURZEL / "starter.py"
        return [sys.executable, str(einstieg), "--waechter-anzeige"]
    return [sys.executable, str(Path(sys.argv[0]).resolve()), "--waechter-anzeige"]


def _waechter_starten() -> None:
    """Stoesst core/waechter_anzeige.py als eigenen, konsolenlosen Prozess an
    - ueber denselben Startweg wie CWB selbst (_waechter_befehl). Scheitert
    das, laeuft CWB trotzdem normal weiter, nur ohne Zustandsanzeige."""
    optionen = {}
    if sys.platform == "win32":
        optionen["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        subprocess.Popen(
            _waechter_befehl(),
            cwd=str(CWB_WURZEL),
            **optionen,
        )
        log.info("Waechter-Anzeige gestartet")
    except OSError as fehler:
        log.error("Waechter-Anzeige nicht startbar: %s", fehler)


def _waechter_anzeige_starten_und_beenden() -> None:
    """Zweig fuer den Schalter --waechter-anzeige (siehe main()): dieser
    Prozess wird zum Waechter selbst statt ein Hauptfenster aufzubauen - wie
    _admin_worker_starten_und_beenden fuer --admin-worker."""
    try:
        from . import waechter_anzeige
    except ImportError:
        import waechter_anzeige
    waechter_anzeige.main()


def _admin_worker_starten_und_beenden() -> None:
    """Nimmt CWB als erhoehten Worker-Prozess: gestartet mit --admin-worker
    und --admin-schluessel, ohne jede Oberflaeche. Kehrt erst zurueck, wenn
    sich der Worker von selbst beendet (siehe admin_worker_schleife)."""
    schluessel = ""
    if "--admin-schluessel" in sys.argv:
        index = sys.argv.index("--admin-schluessel")
        if index + 1 < len(sys.argv):
            schluessel = sys.argv[index + 1]
    admin_worker_schleife(schluessel)


_ABSTURZ_HANDHABUNG = None
_EINZELINSTANZ_MUTEX = None
_EINZELINSTANZ_SPERRE = None
_LINUX_EINZELSTART = None


def _faulthandler_einrichten() -> None:
    """Block 424: haelt cwb_absturz.log offen und schaltet Pythons eigenen
    Absturz-Melder ein. logging erreicht einen harten Abbruch (Segfault,
    qFatal(), abort()) nie - dafuer braucht es den C-Stapel, den nur
    faulthandler mitschreibt. Die Datei muss fuer die gesamte Laufzeit offen
    bleiben, darum das globale `_ABSTURZ_HANDHABUNG` statt einer lokalen
    Variable, die der Speicherbereiniger sonst wieder schliessen wuerde."""
    global _ABSTURZ_HANDHABUNG
    try:
        _ABSTURZ_HANDHABUNG = open(ABSTURZ_DATEI, "a", encoding="utf-8")
        faulthandler.enable(file=_ABSTURZ_HANDHABUNG, all_threads=True)
    except OSError as fehler:
        log.error("faulthandler nicht einrichtbar: %s", fehler)


def _einzelinstanz_sicherstellen(*, alt_neustart: bool = False) -> bool:
    """Block 424: sperrt weitere Hauptfenster, unter Windows per Named
    Mutex je Anmeldesitzung, sonst per QLockFile im Datenordner.

    Verhindert ein zweites Hauptfenster: am 08.10.2026 blockierte eine
    bereits laufende CWB-Instanz mit ihrem systemweiten Pause-Hotkey
    (core/pausetaste.py) jede weitere - Windows vergibt einen Hotkey nur
    einmal, jeder weitere Versuch scheitert mit Fehlercode 1409 - und am
    Ende liefen acht pythonw.exe-Prozesse gleichzeitig, weil nichts das
    verhinderte. Windows gibt den Mutex beim Prozessende frei; QLockFile
    erkennt unter Linux die Sperre eines nicht mehr laufenden Prozesses.

    Gilt nur fuer das Hauptfenster, nicht fuer den Admin-Worker oder die
    Waechter-Anzeige - die sind als Begleitprozesse gedacht und haben
    eigene, einfachere Abstimmungen (ADMIN_SPERR_DATEI, STATUS_DATEI).

    Gibt True zurueck, wenn dies die einzige Instanz ist (und haelt den
    Mutex oder die Sperre fuer die Lebenszeit des Prozesses offen); False, wenn schon eine
    andere laeuft."""
    global _EINZELINSTANZ_MUTEX, _EINZELINSTANZ_SPERRE
    if sys.platform != "win32":
        # Qt erkennt auch die Sperre eines abgestuerzten Prozesses. Die
        # Referenz bleibt fuer die gesamte Lebenszeit des Hauptfensters erhalten.
        if _EINZELINSTANZ_SPERRE is not None and _EINZELINSTANZ_SPERRE.isLocked():
            return True
        try:
            from .datenordner import datenordner
        except ImportError:
            from datenordner import datenordner
        try:
            ordner = datenordner()
            ordner.mkdir(parents=True, exist_ok=True)
            sperre = QLockFile(str(ordner / "hauptfenster.sperre"))
            # Eine lange laufende Instanz darf nicht wegen ihres Alters
            # als veraltet gelten; Qt prueft weiterhin die Prozesskennung.
            sperre.setStaleLockTime(0)
            gesperrt = sperre.tryLock(0)
            if alt_neustart and not gesperrt:
                bekannt, pid, _, _ = sperre.getLockInfo()
                if bekannt and pid == os.getppid():
                    gesperrt = sperre.tryLock(10000)
            if gesperrt:
                _EINZELINSTANZ_SPERRE = sperre
                return True
            if sperre.error() == QLockFile.LockError.LockFailedError:
                return False
            log.error("Einzelinstanz-Sperre nicht anlegbar: %s", sperre.error())
        except OSError as fehler:
            log.error("Einzelinstanz-Sperre nicht anlegbar: %s", fehler)
        return True  # wie unter Windows: bei Sperrfehlern bleibt CWB startbar
    ERROR_ALREADY_EXISTS = 183
    kernel32 = ctypes.windll.kernel32
    kernel32.SetLastError(0)
    griff = kernel32.CreateMutexW(None, False, "CWB_Hauptfenster_Einzelinstanz")
    if not griff:
        log.error("Einzelinstanz-Mutex nicht anlegbar (Fehler %s)", kernel32.GetLastError())
        return True  # lieber ein zweites Fenster als eines, das nie startet
    _EINZELINSTANZ_MUTEX = griff
    return kernel32.GetLastError() != ERROR_ALREADY_EXISTS


def _laeuft_bereits_ansagen() -> None:
    """Sichtbarer Hinweis der zweiten Instanz, den der Screenreader vorliest.
    Schliesst sich nach zehn Sekunden selbst."""
    log.warning("Zweite CWB-Instanz erkannt, beendet sich ohne eigenes Fenster")
    try:
        anwendung = QApplication.instance() or QApplication(sys.argv)
        hinweis = QMessageBox()
        hinweis.setWindowTitle("CWB läuft schon")
        hinweis.setText("CWB läuft schon. Dieses Fenster beendet sich wieder.")
        QTimer.singleShot(10000, hinweis, hinweis.accept)
        with fokus_zurueck():
            hinweis.exec()
        anwendung.processEvents()
    except Exception as fehler:  # noqa: BLE001
        log.error("Hinweis der zweiten Instanz fehlgeschlagen: %s", fehler)


def _vorhandenes_nach_vorn() -> None:
    """Ein zweiter Start hat angeklopft: das vorhandene Fenster zeigen."""
    ziel = (QApplication.activeModalWidget()
            or (OFFENE_FENSTER[-1] if OFFENE_FENSTER else None)
            or next((w for w in QApplication.topLevelWidgets() if w.isVisible()), None))
    holen(ziel)
    if ziel is not None:
        ansage_senden(ziel, "CWB läuft schon.")


def _wechsel_starten(fenster, befehl: list[str], ordner: Path) -> None:
    try:
        _LINUX_EINZELSTART.nach_eigenem_ende_starten(befehl, ordner)
    except (OSError, RuntimeError) as fehler:
        QMessageBox.warning(fenster, einzelstart.PROGRAMM, f"Wechsel gescheitert. {fehler}")
        return
    fenster.close()
    QApplication.instance().quit()


def _version_wechseln(fenster) -> None:
    if _LINUX_EINZELSTART is None:
        return
    ziel = CWB_WURZEL.parent / einzelstart.ANDERER_ORDNER
    starter = ziel / "CWB_starten.sh"
    if not os.access(starter, os.X_OK):
        QMessageBox.warning(
            fenster, einzelstart.PROGRAMM,
            f"Der Starter für {einzelstart.ANDERES_PROGRAMM} fehlt oder ist nicht ausführbar.",
        )
        return
    antwort = QMessageBox.question(
        fenster, "CWB-Version wechseln",
        f"{einzelstart.PROGRAMM} beenden und {einzelstart.ANDERES_PROGRAMM} starten?",
        QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        QMessageBox.StandardButton.No,
    )
    if antwort == QMessageBox.StandardButton.Yes:
        _wechsel_starten(fenster, [str(starter)], ziel)


def _linux_einzelstart() -> bool:
    global _LINUX_EINZELSTART
    sperre = einzelstart.Einzelstart(einzelstart.sperrpfad(), einzelstart.PROGRAMM)
    try:
        if sperre.sperren():
            # Zusätzlich die bisherige Qt-Sperre prüfen, solange noch eine
            # ältere CWB-Version laufen kann (etwa vor des Nutzers erstem Neustart).
            if _einzelinstanz_sicherstellen(alt_neustart=True):
                _LINUX_EINZELSTART = sperre
                return True
            programm = "CWB"
        else:
            programm = sperre.inhaber().get("programm")
            if programm == einzelstart.PROGRAMM and einzelstart.vorn_rufen():
                return False
            if programm not in ("CWB", "CWB Chat"):
                programm = "CWB"
        meldung = f"{programm} läuft bereits, bitte zuerst beenden."
    except OSError as fehler:
        meldung = f"Die gemeinsame CWB-Sperre konnte nicht geöffnet werden. {fehler}"
    log.warning("%s", meldung)
    QMessageBox.warning(None, einzelstart.PROGRAMM, meldung)
    return False


def main() -> None:
    # Muss vor allem anderen stehen: ab hier landet jeder Absturz im Log
    # statt auf dem unsichtbaren stderr von pythonw. sys.excepthook faengt
    # nur den Hauptfaden - threading.excepthook ist der eigene Zustaendige
    # fuer alle ueber threading.Thread gestarteten Hintergrundfaeden und war
    # bisher nicht gesetzt, Python schrieb dort mit seiner eigenen Vorgabe
    # weiterhin auf das unsichtbare stderr.
    _faulthandler_einrichten()
    sys.excepthook = unbehandelte_ausnahme
    threading.excepthook = unbehandelte_ausnahme_im_faden
    # Meldungen, die Qt selbst erzeugt (qWarning/qCritical/qFatal aus der
    # C++-Seite, z.B. bei einem Zugriff auf ein Widget aus dem falschen
    # Faden) gingen bisher nach stderr - unter pythonw.exe ins Nichts. Ein
    # qFatal() ruft diesen Handler noch vor dem harten Abbruch auf, darum
    # bekommt auch ein sonst spurloser Absturz jetzt eine Zeile im Log.
    qInstallMessageHandler(qt_meldung_behandeln)

    # Steht bei jedem Start im Log, damit bei einem Fehlerbericht klar ist,
    # welche Fassung lief.
    log.info("CWB startet, Version %s", VERSION)

    # Der erhoehte Admin-Worker ist derselbe Prozess, nur mit anderem
    # Kommandozeilenschalter neu gestartet (siehe
    # AdminWorkerVerwaltung._sicherstellen in core/terminal.py) - er braucht
    # keine Oberflaeche und darf gar nicht erst ein QApplication aufbauen.
    if "--admin-worker" in sys.argv:
        _admin_worker_starten_und_beenden()
        return

    # Der Waechter (core/waechter_anzeige.py) ist derselbe Einstiegspunkt,
    # nur mit anderem Kommandozeilenschalter neu gestartet (_waechter_befehl
    # unten) - genau wie der Admin-Worker braucht er keine Werkbank-
    # Oberflaeche und darf gar nicht erst eine aufbauen.
    if "--waechter-anzeige" in sys.argv:
        _waechter_anzeige_starten_und_beenden()
        return

    # Block 424: ein zweites Hauptfenster blockierte bisher stillschweigend
    # die systemweiten Hotkeys (Pause, Strg+Umschalt+B) der ersten Instanz,
    # statt sich zu erkennen zu geben.
    if sys.platform != "linux" and not _einzelinstanz_sicherstellen():
        if not einzelstart.vorn_rufen():
            _laeuft_bereits_ansagen()
        return

    os.environ["QT_ENABLE_HIGHDPI_SCALING"] = "1"
    QGuiApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    QApplication.setAttribute(Qt.AA_DontUseNativeDialogs)
    anwendung = QApplication(sys.argv)
    # Sonst nennt die Taskleiste den Dateinamen "fenster.py".
    anwendung.setApplicationName(einzelstart.PROGRAMM)
    dialogfilter = StandarddialogFilter(anwendung)
    anwendung.installEventFilter(dialogfilter)
    eingabetaste.einrichten(anwendung)
    if sys.platform == "linux" and not _linux_einzelstart():
        return
    einzelstart.rufannahme(anwendung, _vorhandenes_nach_vorn)

    ADMIN_WORKER.sperre_schreiben()
    atexit.register(ADMIN_WORKER.sperre_entfernen)

    stil_laden(anwendung)

    sprecher = Sprecher()

    datenordner_anlegen()
    if not EINSTELLUNGEN_DATEI.exists():
        vorlage = Path(__file__).resolve().parents[1] / "einstellungen.beispiel.json"
        (Path.home() / "CWB-Projekte").mkdir(exist_ok=True)
        import json
        if not einstellungen_schreiben(json.loads(vorlage.read_text(encoding="utf-8"))):
            raise OSError("CWB konnte seine Einstellungsvorlage nicht speichern.")

    threading.Thread(target=lambda: stammwissen.alle_einrichten(projekte_finden()),
                     daemon=True).start()
    fehlt = not claude_zugang.programm()
    fenster, erststart = programmstart(sprecher, Werkbank, fehlt)
    if fenster.werkbank is None:
        fenster.show()
    # Laeuft in der Ereignisschleife; ein offener Hinweisdialog hat Vorrang.
    QTimer.singleShot(0, anwendung, lambda: nach_vorn(
        QApplication.activeModalWidget() or fenster.werkbank or fenster))
    try:
        Taskleiste(anwendung, lambda: OFFENE_FENSTER,
                   lambda: QApplication.activeModalWidget() or fenster.werkbank or fenster)
    except Exception:  # noqa: BLE001
        log.exception("Taskleistensymbol nicht angelegt, CWB läuft ohne")
    if fehlt and not erststart and not claude_zugang.api_umgebung(einstellungen_lesen()):
        hinweis = QMessageBox(fenster)
        hinweis.setWindowTitle("Claude Code fehlt")
        hinweis.setText("Claude Code wurde nicht gefunden. Installiere Claude Code über "
                        "https://code.claude.com/docs/de/setup und öffne dann „Claude-Zugang“ "
                        "in den Einstellungen.")
        einstellungen = hinweis.addButton("Einstellungen öffnen", QMessageBox.ActionRole)
        hinweis.addButton("Zur Projektwahl", QMessageBox.RejectRole)
        with fokus_zurueck():
            hinweis.exec()
        if hinweis.clickedButton() == einstellungen:
            fenster.einstellungen_oeffnen()

    # Herzschlag fuer den Waechter: ab sofort jede Sekunde, damit die Datei
    # von Anfang an frisch ist, statt die ersten Sekunden als "kein
    # Herzschlag" zu zeigen. atexit sorgt beim regulaeren Ende dafuer, dass
    # der Waechter das von einem Absturz unterscheiden kann (siehe
    # _herzschlag_beenden) - bei einem echten Absturz laeuft atexit nicht.
    if einstellungen_lesen().get("waechter_aktiv", False):
        _herzschlag_schreiben()
        herzschlag_uhr = QTimer(anwendung)
        herzschlag_uhr.setInterval(1000)
        herzschlag_uhr.timeout.connect(_herzschlag_schreiben)
        herzschlag_uhr.start()
        atexit.register(_herzschlag_beenden)
        _waechter_starten()

    sys.exit(anwendung.exec())


if __name__ == "__main__":
    try:
        main()
    except Exception as fehler:  # noqa: BLE001
        log.exception("CWB abgestürzt: %s", fehler)
        app = QApplication.instance() or QApplication(sys.argv)
        QMessageBox.critical(None, "CWB konnte nicht starten",
                             f"Der Start ist fehlgeschlagen. {fehler}\nFehlerprotokoll: {LOG_DATEI}")
        sys.exit(1)
