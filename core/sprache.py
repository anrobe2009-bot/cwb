"""
CWB - Code Workbench
Sprachausgabe und Signaltöne.

Ausgabewege:
- "edge"  Edge-TTS, natürliche Stimmen, freie Sprecherwahl, braucht Internet
- "sapi"  Windows-Bordstimme, sofort da, keine Verzögerung
- "nvda"  spricht durch NVDA, gleiche Stimme wie der Screenreader
- "stumm" nur Töne

Wiederkehrende Sätze werden zwischengespeichert und beim zweiten Mal
ohne Verzögerung abgespielt. Ohne Internet springt unter Windows SAPI ein,
unter Linux espeak-ng.

Gesprochen wird bewusst wenig: nur die Annahme eines Auftrags, sein Abschluss,
Fehlermeldungen, Rückfragen und was der Nutzer selbst abruft (F3, Strg+L,
Probehören). Welche Satzart durchkommt, steht in ERLAUBTE_ARTEN; alles andere
bleibt stumm, damit sich nie zwei Ansagen überlagern. Die Stufe (Einstellungen,
Reiter "Sprache") wirkt zusätzlich, kann die Sperre aber nicht aufheben.
Jeder Aufruf von `sprich` nennt dazu die Art seines Satzes.
"""

import asyncio
import hashlib
import json
import logging
import math
import queue
import shutil
import struct
import subprocess
import sys
import threading
import time
import wave
from ctypes import create_unicode_buffer
from dataclasses import dataclass
from pathlib import Path

if sys.platform == "win32":
    from ctypes import WinDLL

if __package__:
    from .datenordner import laufzeitordner, windows_dateien_uebernehmen
else:
    from datenordner import laufzeitordner, windows_dateien_uebernehmen

log = logging.getLogger("cwb.sprache")

CWB_WURZEL = Path(__file__).resolve().parent.parent
STIMMEN_ORDNER = laufzeitordner() / ".stimmen"
EINSTELLUNGEN = laufzeitordner() / "einstellungen.json"

TOENE_ORDNER = laufzeitordner() / ".toene"
TOENE_ABTASTRATE = 22050
TOENE_EINAUSBLENDEN_MS = 8

NVDA_DLL_ORTE = [
    CWB_WURZEL / "nvdaControllerClient64.dll",
    CWB_WURZEL / "core" / "nvdaControllerClient64.dll",
    Path(r"C:\Program Files (x86)\NVDA\nvdaControllerClient64.dll"),
    Path(r"C:\Program Files\NVDA\nvdaControllerClient64.dll"),
]

# Rückfall, falls die Stimmenliste nicht abrufbar ist
STIMMEN_NOTNAGEL = [
    ("de-DE-KatjaNeural", "weiblich", "Deutschland"),
    ("de-DE-ConradNeural", "männlich", "Deutschland"),
    ("de-DE-AmalaNeural", "weiblich", "Deutschland"),
    ("de-DE-KillianNeural", "männlich", "Deutschland"),
    ("de-AT-IngridNeural", "weiblich", "Österreich"),
    ("de-CH-JanNeural", "männlich", "Schweiz"),
]

STANDARD_STIMME = "de-DE-KatjaNeural"

# ---------------------------------------------------------------------------
# Stufen der Sprachausgabe (Einstellungen, Reiter "Sprache")
# ---------------------------------------------------------------------------
# Jede Stufe enthaelt alles, was die kleinere schon spricht. Stufe eins ist
# die Voreinstellung: laeuft ein Screenreader, liest der ohnehin vor, worauf
# der Fokus steht - CWB wuerde das nur doppeln.
STUFE_MELDUNGEN = 1
STUFE_BERUEHRT = 2
STUFE_STANDARD = STUFE_MELDUNGEN

# Stufe eins ist bewusst eng: automatisch spricht CWB nur noch, wenn ein
# Auftrag angenommen wird, wenn er fertig ist samt Bilanz, beim Hinweis auf
# den Bericht in der Zwischenablage, sowie kurz bei Rueckfragen und Fehlern.
# Der Inhalt des Ausgabefelds wird nie von allein vorgelesen - dafuer gibt es
# F3 (letzte Antwort) und Strg+L (Markiertes), unabhaengig von der Stufe.
STUFEN = [
    (STUFE_MELDUNGEN, "Nur Meldungen",
     "Auftrag angenommen, Ergebnissatz mit Bilanz nach dem Auftrag, Hinweis "
     "auf den Bericht in der Zwischenablage, Rückfragen und Fehler"),
    (STUFE_BERUEHRT, "Meldungen und Berührtes",
     "zusätzlich, worauf der Mauszeiger ruht und wohin der Tastaturfokus springt"),
]

# Art eines Satzes -> ab welcher Stufe er zu hoeren ist.
# "immer" gilt fuer Saetze, die der Nutzer ausdruecklich abruft (Vorlesetasten,
# Probehoeren, Ersteinrichtung); sie stumm zu schalten hiesse, die Taste
# abzuschalten. Nicht eingeordnete Saetze gelten als "beruehrt" und schweigen
# damit in Stufe eins.
SATZARTEN = {
    "immer": 0,
    "auftrag": 0,
    "fertig": 0,
    "fehler": 0,
    "frage": 0,
    "hinweis": 0,
    "meldung": STUFE_MELDUNGEN,
    "beruehrt": STUFE_BERUEHRT,
}
SATZART_STANDARD = "beruehrt"

# Ueber der Stufe steht seit der Reduzierung der Sprachausgabe eine harte
# Sperre: gesprochen wird nur noch, was hier steht. Alles andere - laufende
# Werkzeugaufrufe, Statusansagen, Ergebnisbilanzen, Bestaetigungen einzelner
# Schritte, Hinweise auf Tastenkuerzel - bleibt stumm, damit sich waehrend
# eines Auftrags nie mehrere Ansagen ueberlagern.
#   "auftrag"  eine kurze Bestaetigung beim Annehmen eines Auftrags
#   "fertig"   eine kurze Meldung nach Abschluss
#   "fehler"   alle Fehlermeldungen, vollstaendig erhalten
#   "frage"    Rueckfragen, die eine Antwort erwarten (sonst wartet CWB stumm)
#   "immer"    was der Nutzer selbst abruft (F3, Strg+L, Probehoeren, Ersteinrichtung)
#   "hinweis"  eine erlaubte, aber meldepflichtige Aktion, einmal je Auftrag -
#              derzeit nur der erste Zugriff ausserhalb des Projektordners
#              (core/sicherheit.py, Ordnergrenze.pruefe; core/fenster.py, _ereignis)
# Soll eine Gruppe wieder sprechen, genuegt es, ihre Art hier einzutragen.
ERLAUBTE_ARTEN = {"immer", "auftrag", "fertig", "fehler", "frage", "hinweis"}

# Derselbe Satz zweimal kurz hintereinander (zwei Wege, die beide melden)
# wird nur einmal gesprochen.
DOPPEL_SPERRE_SEKUNDEN = 2.0


# ---------------------------------------------------------------------------
# Eigene Sprachausgabe neben einem Screenreader (NVDA, Orca)
# ---------------------------------------------------------------------------
# Modus "automatisch": laeuft ein Screenreader, spricht CWB nur, was der
# Screenreader nicht von allein vorliest. "immer": wie eingestellt, auch neben
# dem Screenreader. "aus": CWB spricht nie, es bleiben nur Toene.
MODUS_AUTOMATISCH = "automatisch"
MODUS_IMMER = "immer"
MODUS_AUS = "aus"
MODI = [
    (MODUS_AUTOMATISCH, "Automatisch",
     "Läuft ein Screenreader, spricht CWB nur, was dieser nicht von allein vorliest"),
    (MODUS_IMMER, "Immer", "CWB spricht immer, auch neben einem Screenreader"),
    (MODUS_AUS, "Aus", "CWB spricht nie, es bleiben nur die Signaltöne"),
]
MODUS_STANDARD = MODUS_AUTOMATISCH

# Diese Satzarten liest ein Screenreader beim Fokuswechsel ohnehin selbst vor
# (Name, Zustand, Beschreibung des Elements). Neben ihm bleiben sie stumm.
ARTEN_VOM_SCREENREADER_GELESEN = {"beruehrt", "meldung"}

# Wie lange ein Erkennungsergebnis gilt, damit nicht jeder Satz die
# Prozessliste durchsucht.
SCREENREADER_GUELTIG_SEKUNDEN = 3.0


def modus_pruefen(wert) -> str:
    """Macht aus einem gespeicherten Wert einen gueltigen Modus."""
    return wert if wert in (MODUS_AUTOMATISCH, MODUS_IMMER, MODUS_AUS) else MODUS_STANDARD


def _prozess_laeuft(namen: tuple[str, ...]) -> bool:
    """Laeuft ein Prozess mit einem dieser Namen? Nie eine Ausnahme: im
    Zweifel gilt er als nicht laufend."""
    try:
        gesucht = {name.lower() for name in namen}
        if sys.platform == "win32":
            ergebnis = subprocess.run(
                ["tasklist", "/FO", "CSV", "/NH"], capture_output=True, text=True,
                timeout=2, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            for zeile in ergebnis.stdout.splitlines():
                name = zeile.split(",", 1)[0].strip().strip('"').lower()
                if name in gesucht:
                    return True
            return False
        for ordner in Path("/proc").iterdir():
            if not ordner.name.isdigit():
                continue
            try:
                kurz = (ordner / "comm").read_text(encoding="utf-8", errors="replace").strip()
                if kurz.lower() in gesucht:
                    return True
                befehl = (ordner / "cmdline").read_bytes().split(b"\0")[:2]
                for teil in befehl:
                    if Path(teil.decode("utf-8", "replace")).name.lower() in gesucht:
                        return True
            except OSError:
                continue
        return False
    except Exception as fehler:  # noqa: BLE001
        log.warning("Prozessliste nicht lesbar: %s", fehler)
        return False


def nvda_laeuft(dll=None) -> bool:
    """Laeuft NVDA? Nur unter Windows. Erst der Controller (wenn geladen),
    sonst der Prozess nvda.exe."""
    if sys.platform != "win32":
        return False
    try:
        if dll is not None and dll.nvdaController_testIfRunning() == 0:
            return True
    except Exception as fehler:  # noqa: BLE001
        log.debug("NVDA-Controller antwortet nicht: %s", fehler)
    return _prozess_laeuft(("nvda.exe",))


def orca_laeuft() -> bool:
    """Laeuft Orca? Nur unter Linux, ueber den Prozess orca."""
    if sys.platform == "win32":
        return False
    return _prozess_laeuft(("orca",))


def ausgabe_entscheiden(modus: str, art: str, nvda: bool, orca: bool) -> str:
    """Reine Entscheidung ohne Nebenwirkung. Antwort:
    "stumm"  gar nicht sprechen
    "eigen"  ueber den eingestellten eigenen Weg (Edge, SAPI, espeak)
    "nvda"   ueber den NVDA-Controller
    "orca"   als Ansage an Orca (Barrierefreiheits-Ereignis)"""
    modus = modus_pruefen(modus)
    if modus == MODUS_AUS:
        return "stumm"
    if modus == MODUS_IMMER:
        return "eigen"
    if nvda:
        return "stumm" if art in ARTEN_VOM_SCREENREADER_GELESEN else "nvda"
    if orca:
        return "stumm" if art in ARTEN_VOM_SCREENREADER_GELESEN else "orca"
    return "eigen"


def stufe_pruefen(wert) -> int:
    """Macht aus einem gespeicherten Wert eine gueltige Stufe."""
    try:
        zahl = int(wert)
    except (TypeError, ValueError):
        return STUFE_STANDARD
    return zahl if STUFE_MELDUNGEN <= zahl <= STUFE_BERUEHRT else STUFE_STANDARD


@dataclass(frozen=True)
class Signal:
    """Ein kurzer Ton. Höhe in Hertz, Dauer in Millisekunden."""
    hoehe: int
    dauer: int


# Zustandsname aus sitzung.Zustand -> Ton.
# Tief für Ruhe, mittel für Arbeit, hoch für Aufmerksamkeit.
SIGNALE: dict[str, Signal] = {
    "bereit": Signal(520, 90),
    "schaerft": Signal(600, 60),
    "denkt": Signal(440, 60),
    "liest": Signal(660, 50),
    "sucht": Signal(700, 50),
    "schreibt": Signal(780, 70),
    "fuehrt_aus": Signal(340, 70),
    "netz": Signal(900, 60),
    "wartet": Signal(1050, 160),
    "fertig": Signal(880, 140),
    "abgebrochen": Signal(300, 200),
    "fehler": Signal(220, 300),
    # Eigener, weicher Ton fuer den Waechter-Prozess (core/waechter_anzeige.py),
    # wenn er auf "Arbeitet" wechselt - "bereit" gibt es dafuer schon.
    "waechter_arbeitet": Signal(600, 90),
}


# ---------------------------------------------------------------------------
# Tongruppen: geschaltet wird in dreien, nicht Ton fuer Ton.
# "bereit" zaehlt zum Abschluss, weil es das Ende des Verbindens meldet;
# "schaerft" und "netz" zur Arbeit, weil sie waehrend eines Auftrags klingen.
# ---------------------------------------------------------------------------

TON_GRUPPEN: dict[str, tuple[str, ...]] = {
    "abschluss": ("fertig", "abgebrochen", "bereit"),
    "warnung": ("fehler", "wartet"),
    "arbeit": ("liest", "schreibt", "fuehrt_aus", "sucht", "denkt", "schaerft", "netz",
               "waechter_arbeitet"),
}

TON_GRUPPEN_TITEL = {
    "abschluss": "Abschlusstöne, fertig und abgebrochen",
    "warnung": "Warntöne, Fehler und Rückfragen",
    "arbeit": "Arbeitstöne, liest, schreibt, führt aus, sucht, denkt",
}

# Alle drei Gruppen sind ab Werk an. Frueher stand "arbeit" auf False - damit
# fielen sieben der zwoelf Toene weg, naemlich genau die, die waehrend eines
# Auftrags klingen. Uebrig blieben nur Start und Abschluss, und es wirkte, als
# gaebe es ueberhaupt keine Toene mehr. Wer sie nicht will, schaltet sie in
# den Einstellungen (F12) selbst ab.
TON_GRUPPEN_STANDARD = {"abschluss": True, "warnung": True, "arbeit": True}

# Welcher Ton beim Probehoeren einer Gruppe erklingt.
TON_GRUPPEN_PROBE = {"abschluss": "fertig", "warnung": "wartet", "arbeit": "schreibt"}

GRUPPE_JE_ZUSTAND = {
    zustand: gruppe
    for gruppe, zustaende in TON_GRUPPEN.items()
    for zustand in zustaende
}


# ---------------------------------------------------------------------------
# Tondateien: einmalig erzeugte Sinustoene mit weichem Ein- und Ausblenden
# ---------------------------------------------------------------------------

def _ton_erzeugen(hoehe: int, dauer_ms: int, ziel: Path) -> None:
    """Schreibt einen Sinuston mit weichem Ein- und Ausblenden als WAV-Datei."""
    anzahl = int(TOENE_ABTASTRATE * dauer_ms / 1000)
    einausblenden = max(1, min(anzahl // 4, int(TOENE_ABTASTRATE * TOENE_EINAUSBLENDEN_MS / 1000)))
    rahmen = bytearray()
    for i in range(anzahl):
        lautstaerke = 1.0
        if i < einausblenden:
            lautstaerke = i / einausblenden
        elif i > anzahl - einausblenden:
            lautstaerke = (anzahl - i) / einausblenden
        wert = math.sin(2 * math.pi * hoehe * i / TOENE_ABTASTRATE) * lautstaerke
        rahmen += struct.pack("<h", int(wert * 32767 * 0.8))
    with wave.open(str(ziel), "wb") as datei:
        datei.setnchannels(1)
        datei.setsampwidth(2)
        datei.setframerate(TOENE_ABTASTRATE)
        datei.writeframes(bytes(rahmen))


def _toene_bereitstellen() -> dict[str, Path]:
    """Erzeugt fehlende Tondateien einmalig unter .toene/ und liefert Zustand -> Pfad."""
    pfade: dict[str, Path] = {}
    try:
        TOENE_ORDNER.mkdir(parents=True, exist_ok=True)
    except OSError as fehler:
        log.error("Toeneordner nicht anlegbar: %s", fehler)
        return pfade
    for zustand, signal in SIGNALE.items():
        ziel = TOENE_ORDNER / f"{zustand}.wav"
        if not ziel.exists():
            try:
                _ton_erzeugen(signal.hoehe, signal.dauer, ziel)
            except OSError as fehler:
                log.error("Ton nicht erzeugbar (%s): %s", zustand, fehler)
                continue
        pfade[zustand] = ziel
    return pfade


# ---------------------------------------------------------------------------
# Abspielen über Windows-Multimedia oder ein vorhandenes Linux-Programm
# ---------------------------------------------------------------------------

class Abspieler:
    """Spielt Tondateien über winmm oder Linux-Programme, abbrechbar.

    `play alias wait` blockierte frueher den Sprech-Faden bis zum Ende des
    Stuecks. Ein "close" von einem anderen Faden - etwa Escape ueber
    `schweig()` - reihte sich dann hinter diesem blockierenden Befehl ein und
    kam faktisch nie rechtzeitig an, die Ansage liess sich nicht abbrechen.
    Jetzt startet `play` ohne `wait`, ein eigener Wartelauf fragt den Stand ab.

    MCI bindet ein per `open` angelegtes Geraet an den Faden, der es geoeffnet
    hat: `stop`/`close` aus einem ANDEREN Faden scheitern dort mit "Geraet ist
    nicht geoeffnet", OHNE dass die Wiedergabe wirklich endet - frueher rief
    `stopp()` diese Befehle direkt im aufrufenden Faden auf (bei `schweig()`
    meist der Oberflaechen-Faden), waehrend `open`/`play` immer im Sprech-
    Faden liefen. Genau das erzeugte zwei gleichzeitig hoerbare Stimmen: die
    naechste Ansage startete, obwohl die vorige mangels wirksamem Stop
    weiterlief. `stopp()` schickt darum selbst keine MCI-Befehle mehr; es
    fordert nur per `_abbruch` ein Ende an und wartet, bis der Sprech-Faden
    (in `_bis_fertig_warten`) das Geraet tatsaechlich - auf dem richtigen
    Faden - gestoppt und geschlossen hat."""

    _ABFRAGE_SEKUNDEN = 0.05
    _ABBRUCH_TIMEOUT_SEKUNDEN = 1.0

    def __init__(self):
        self._zaehler = 0
        self._laufend: str | None = None
        self._sperre = threading.Lock()
        self._abbruch = threading.Event()
        self._prozess = None
        self._winmm = None
        if sys.platform != "win32":
            return
        try:
            self._winmm = WinDLL("winmm.dll")
        except OSError as fehler:
            log.error("winmm nicht ladbar: %s", fehler)
            self._winmm = None

    def _befehl(self, text: str) -> bool:
        if self._winmm is None:
            return False
        fehlercode = self._winmm.mciSendStringW(text, None, 0, None)
        if fehlercode:
            puffer = create_unicode_buffer(256)
            self._winmm.mciGetErrorStringW(fehlercode, puffer, 256)
            log.warning("MCI-Fehler bei '%s': %s", text, puffer.value)
            return False
        return True

    def _status(self, alias: str) -> str:
        if self._winmm is None:
            return ""
        puffer = create_unicode_buffer(32)
        if self._winmm.mciSendStringW(f"status {alias} mode", puffer, 32, None):
            return ""
        return puffer.value.strip().lower()

    def _stoppen_und_schliessen(self, alias: str) -> None:
        """Schickt die eigentlichen MCI-Befehle `stop`/`close`. Darf nur aus
        dem Faden aufgerufen werden, der `alias` per `open` angelegt hat -
        also nur aus `spiele()`/`_bis_fertig_warten()` im Sprech-Faden."""
        self._befehl(f"stop {alias}")
        # Auf die Bestaetigung warten, statt sofort zu schliessen: "stop"
        # kehrt bei komprimiertem Ton (mp3) manchmal zurueck, bevor die
        # Hardware wirklich still ist. Die Wartezeit ist eng begrenzt, damit
        # eine haengende Abfrage nicht die naechste Ansage blockiert.
        ende = time.monotonic() + 0.5
        while self._status(alias) == "playing" and time.monotonic() < ende:
            time.sleep(0.01)
        self._befehl(f"close {alias}")

    def stopp(self) -> None:
        """Aus jedem Faden aufrufbar. Fordert das Beenden der laufenden
        Wiedergabe an und wartet, bis der Sprech-Faden sie wirklich beendet
        hat - schickt aber selbst keine MCI-Befehle (siehe Klassen-Docstring)."""
        with self._sperre:
            prozess = self._prozess
        if prozess is not None:
            try:
                if prozess.poll() is None:
                    prozess.terminate()
                    try:
                        prozess.wait(timeout=self._ABBRUCH_TIMEOUT_SEKUNDEN)
                    except subprocess.TimeoutExpired:
                        prozess.kill()
                        prozess.wait(timeout=self._ABBRUCH_TIMEOUT_SEKUNDEN)
            except (OSError, subprocess.TimeoutExpired) as fehler:
                log.error("Tonprozess nicht beendbar: %s", fehler)
                return
            with self._sperre:
                if self._prozess is prozess:
                    self._prozess = None
        with self._sperre:
            if self._laufend is None:
                return
            self._abbruch.set()
        ende = time.monotonic() + self._ABBRUCH_TIMEOUT_SEKUNDEN
        while time.monotonic() < ende:
            with self._sperre:
                if self._laufend is None:
                    return
            time.sleep(self._ABFRAGE_SEKUNDEN)
        log.warning("Wiedergabe liess sich nicht rechtzeitig abbrechen")

    def _linux_befehl(self, befehl: list[str], warten: bool = True) -> bool:
        """Startet eine abbrechbare Ausgabe ohne Shell oder Fensteroptionen."""
        if not befehl:
            log.error("Kein Befehl für die Tonausgabe angegeben")
            return False
        self.stopp()
        try:
            with self._sperre:
                # Nach einem fehlgeschlagenen Abbruch keine zweite Stimme starten.
                if self._prozess is not None:
                    return False
                prozess = subprocess.Popen(
                    befehl, stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                )
                self._prozess = prozess
        except OSError as fehler:
            log.error("Tonausgabe nicht startbar (%s): %s", befehl[0], fehler)
            return False

        def fertig_warten() -> bool:
            try:
                code = prozess.wait()
                if code:
                    log.warning("Tonausgabe beendet (%s): %s", befehl[0], code)
                return code == 0
            except OSError as fehler:
                log.error("Tonausgabe gescheitert (%s): %s", befehl[0], fehler)
                return False
            finally:
                with self._sperre:
                    if self._prozess is prozess:
                        self._prozess = None

        if warten:
            return fertig_warten()
        threading.Thread(target=fertig_warten, daemon=True).start()
        return True

    def spiele(self, datei: Path, warten: bool = True) -> bool | None:
        if not datei:
            return False
        if self._winmm is None and sys.platform != "win32":
            for programm, optionen in (
                ("mpv", ["--no-video", "--really-quiet"]),
                ("ffplay", ["-nodisp", "-autoexit"]),
                ("paplay", []),
            ):
                pfad = shutil.which(programm)
                if pfad:
                    return self._linux_befehl([pfad, *optionen, str(datei)], warten)
            log.error("Kein Abspielprogramm verfügbar (mpv, ffplay, paplay)")
            return False
        self.stopp()
        with self._sperre:
            self._abbruch.clear()
            self._zaehler += 1
            alias = f"cwb{self._zaehler}"
        # Der eigentliche MCI-Aufruf laeuft bewusst AUSSERHALB von
        # `_sperre`: haengt er an einer echten Geraete-/Treiberstoerung
        # (Block 106, Fall A), darf das `stopp()` aus einem anderen Faden
        # (jedes `sprich()` mit unterbrechen=True ruft es im GUI-Faden auf)
        # nicht ebenfalls fuer die Dauer dieses Aufrufs blockieren - sonst
        # friert die Oberflaeche ein, bis der Not-Aus kommt. `stopp()` sieht
        # waehrenddessen einfach noch kein `_laufend` und tut nichts.
        if not self._befehl(f'open "{datei}" type mpegvideo alias {alias}'):
            return
        with self._sperre:
            self._laufend = alias
        if not self._befehl(f"play {alias}"):
            with self._sperre:
                if self._laufend == alias:
                    self._laufend = None
            return
        if warten:
            self._bis_fertig_warten(alias)

    def _bis_fertig_warten(self, alias: str) -> None:
        """Fragt den Wiedergabestatus ab, statt mit `play ... wait` zu
        blockieren. So merkt diese Methode sofort, wenn `stopp()` aus einem
        anderen Faden ein Ende angefordert hat, statt bis zum natuerlichen
        Ende des Stuecks zu warten - und beendet die Wiedergabe dann selbst,
        im richtigen Faden."""
        while True:
            with self._sperre:
                if self._laufend != alias:
                    return
                abgebrochen = self._abbruch.is_set()
            if abgebrochen or self._status(alias) != "playing":
                break
            time.sleep(self._ABFRAGE_SEKUNDEN)
        self._stoppen_und_schliessen(alias)
        with self._sperre:
            if self._laufend == alias:
                self._laufend = None
            self._abbruch.clear()


# ---------------------------------------------------------------------------
# Sprecher
# ---------------------------------------------------------------------------

class Sprecher:
    """Spricht Texte und spielt Signaltöne. Blockiert die Oberfläche nie."""

    def __init__(
        self,
        weg: str | None = None,
        stimme: str | None = None,
        tempo: int | None = None,
        sprechen_an: bool = True,
        toene_an: bool = True,
        stufe: int | None = None,
    ):
        if sys.platform == "win32":
            windows_dateien_uebernehmen()
        gespeichert = self._einstellungen_lesen()
        self.weg = weg or gespeichert.get("weg", "edge")
        self.stimme = stimme or gespeichert.get("stimme", STANDARD_STIMME)
        self.tempo = tempo if tempo is not None else int(gespeichert.get("tempo", 0))
        self.stufe = stufe_pruefen(
            stufe if stufe is not None else gespeichert.get("stufe", STUFE_STANDARD)
        )
        self.sprechen_an = sprechen_an
        self.toene_an = toene_an
        self.modus = modus_pruefen(gespeichert.get("modus", MODUS_STANDARD))
        # Von der Oberflaeche gesetzt: nimmt Ansagen fuer Orca entgegen.
        self.ansage_hook = None
        self._sr_stand: tuple[float, bool, bool] = (0.0, False, False)

        # Hauptschalter und die drei Gruppen aus den Einstellungen (F12).
        self.toene_alle_aus = False
        self.ton_gruppen = dict(TON_GRUPPEN_STANDARD)
        # Zuletzt geklungener Arbeitszustand. Zehn gelesene Dateien
        # hintereinander ergeben so einen Leseton, nicht zehn.
        self._letzter_arbeitston: str | None = None
        self.toene_uebernehmen(self._toene_lesen())

        self._nvda = self._nvda_laden() if self.weg == "nvda" else None
        self._abspieler = Abspieler()
        # Fuer schweig() und spricht(): welcher Weg zuletzt tatsaechlich
        # gesprochen hat (self.weg kann "edge" sagen, waehrend ein einzelner
        # Satz mangels Netz doch ueber SAPI ausweicht), und ob gerade ein Satz
        # laeuft.
        self._letzter_weg = ""
        self._aktuell_sprechend = False
        # Zaehlt hoch, sobald schweig() eine neue Ansage gegen die laufende
        # durchsetzt. Ein Satz, dessen Erzeugung (Netzabruf bei Edge-TTS)
        # noch laeuft, wenn schweig() schon einmal weiterzaehlt, wird beim
        # Fertigwerden verworfen statt verspaetet und ueberlappend zu klingen.
        self._sprech_generation = 0
        self._generation_sperre = threading.Lock()
        # Fuer die Doppelsperre: welcher Satz wann zuletzt eingereiht wurde.
        self._letzter_satz = ""
        self._letzter_satz_zeit = 0.0

        if self.weg == "edge" and not self._edge_vorhanden():
            log.warning("Edge-TTS nicht vorhanden, nutze lokale Sprachausgabe")
            self.weg = "sapi" if sys.platform == "win32" else "espeak-ng"
        if self.weg == "nvda" and self._nvda is None:
            log.warning("NVDA nicht erreichbar, nutze lokale Sprachausgabe")
            self.weg = "sapi" if sys.platform == "win32" else "espeak-ng"

        try:
            STIMMEN_ORDNER.mkdir(parents=True, exist_ok=True)
        except OSError as fehler:
            log.error("Stimmenordner nicht anlegbar: %s", fehler)

        self._sprech_schlange: queue.Queue[tuple[int, str, str] | None] = queue.Queue()
        self._sprech_faden = threading.Thread(target=self._sprech_schleife, daemon=True)
        self._sprech_faden.start()

        self._ton_pfade = _toene_bereitstellen()
        self._ton_schlange: queue.Queue[str | None] = queue.Queue()
        self._ton_faden = threading.Thread(target=self._ton_schleife, daemon=True)
        self._ton_faden.start()

        log.info("Sprachausgabe über %s, Stimme %s, Tempo %+d%%, Stufe %d",
                 self.weg, self.stimme, self.tempo, self.stufe)

    # -- Einstellungen ------------------------------------------------------

    def _einstellungen_lesen(self) -> dict:
        try:
            if EINSTELLUNGEN.exists():
                inhalt = json.loads(EINSTELLUNGEN.read_text(encoding="utf-8"))
                return inhalt.get("sprache", {})
        except (OSError, ValueError) as fehler:
            log.error("Einstellungen nicht lesbar: %s", fehler)
        return {}

    def _toene_lesen(self) -> dict:
        """Die Toneinstellungen stehen neben dem Abschnitt "sprache" unter
        "toene", damit das Einstellungsfenster sie schreiben kann, ohne die
        Stimmenwahl anzufassen."""
        try:
            if EINSTELLUNGEN.exists():
                inhalt = json.loads(EINSTELLUNGEN.read_text(encoding="utf-8"))
                werte = inhalt.get("toene", {})
                return werte if isinstance(werte, dict) else {}
        except (OSError, ValueError) as fehler:
            log.error("Toneinstellungen nicht lesbar: %s", fehler)
        return {}

    def toene_uebernehmen(self, werte: dict) -> None:
        """Nimmt Hauptschalter und Gruppen an. Wirkt sofort, ohne Neustart."""
        if not isinstance(werte, dict):
            return
        self.toene_alle_aus = bool(werte.get("alle_aus", False))
        for gruppe, standard in TON_GRUPPEN_STANDARD.items():
            self.ton_gruppen[gruppe] = bool(werte.get(gruppe, standard))
        log.info("Töne: alle aus %s, Gruppen %s", self.toene_alle_aus, self.ton_gruppen)

    def einstellungen_sichern(self) -> None:
        if sys.platform == "win32":
            if __package__:
                from .pfade import einstellungen_schreiben
            else:
                from pfade import einstellungen_schreiben
            einstellungen_schreiben({"sprache": {
                "weg": self.weg, "stimme": self.stimme, "tempo": self.tempo, "stufe": self.stufe,
                "modus": self.modus,
            }})
            return
        daten = {}
        try:
            if EINSTELLUNGEN.exists():
                daten = json.loads(EINSTELLUNGEN.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            daten = {}
        daten["sprache"] = {
            "weg": self.weg,
            "stimme": self.stimme,
            "tempo": self.tempo,
            "stufe": self.stufe,
            "modus": self.modus,
        }
        try:
            EINSTELLUNGEN.write_text(
                json.dumps(daten, indent=2, ensure_ascii=False), encoding="utf-8"
            )
        except OSError as fehler:
            log.error("Einstellungen nicht schreibbar: %s", fehler)

    # -- Ausgabewege --------------------------------------------------------

    @staticmethod
    def _edge_vorhanden() -> bool:
        try:
            import edge_tts  # noqa: F401
            return True
        except ImportError:
            return False

    def _nvda_laden(self):
        if sys.platform != "win32":
            return None
        for ort in NVDA_DLL_ORTE:
            if not ort.exists():
                continue
            try:
                dll = WinDLL(str(ort))
                if dll.nvdaController_testIfRunning() == 0:
                    return dll
            except OSError as fehler:
                log.warning("NVDA-DLL nicht ladbar %s: %s", ort, fehler)
        return None

    def _sapi_sprechen(self, generation: int, text: str) -> None:
        # COM-Objekt und alle Aufrufe bleiben im Sprachfaden.
        try:
            import pythoncom
            import win32com.client
        except ImportError as fehler:
            log.error("SAPI benötigt pywin32: %s", fehler)
            return
        pythoncom.CoInitialize()
        stimme = None
        try:
            stimme = win32com.client.Dispatch("SAPI.SpVoice")
            self._letzter_weg = "sapi"
            stimme.Speak(text, 1)
            while not stimme.WaitUntilDone(50):
                if generation != self._sprech_generation:
                    stimme.Speak("", 1 | 2)
                    break
        except Exception as fehler:  # noqa: BLE001
            log.error("SAPI nicht verfügbar: %s", fehler)
        finally:
            del stimme
            pythoncom.CoUninitialize()

    # -- Stimmenwahl --------------------------------------------------------

    @staticmethod
    def stimmen_auflisten() -> list[tuple[str, str, str]]:
        """Deutschsprachige Edge-Stimmen. Fällt auf eine feste Liste zurück."""
        try:
            import edge_tts
        except ImportError:
            return list(STIMMEN_NOTNAGEL)

        geschlecht = {"Female": "weiblich", "Male": "männlich"}
        land = {"de-DE": "Deutschland", "de-AT": "Österreich", "de-CH": "Schweiz"}

        try:
            alle = asyncio.run(edge_tts.list_voices())
        except Exception as fehler:  # noqa: BLE001
            log.error("Stimmenliste nicht abrufbar: %s", fehler)
            return list(STIMMEN_NOTNAGEL)

        gefunden = [
            (
                eintrag.get("ShortName", ""),
                geschlecht.get(eintrag.get("Gender", ""), eintrag.get("Gender", "")),
                land.get(eintrag.get("Locale", ""), eintrag.get("Locale", "")),
            )
            for eintrag in alle
            if str(eintrag.get("Locale", "")).startswith("de")
        ]
        return sorted(gefunden) or list(STIMMEN_NOTNAGEL)

    def weg_setzen(self, weg: str, sichern: bool = True) -> None:
        """Wechselt den Ausgabeweg im laufenden Betrieb. Ist der gewaehlte Weg
        nicht erreichbar, spricht lokal SAPI beziehungsweise espeak-ng."""
        if weg == "edge" and not self._edge_vorhanden():
            log.warning("Edge-TTS nicht vorhanden, nutze lokale Sprachausgabe")
            weg = "sapi" if sys.platform == "win32" else "espeak-ng"
        if weg == "nvda":
            self._nvda = self._nvda or self._nvda_laden()
            if self._nvda is None:
                log.warning("NVDA nicht erreichbar, nutze lokale Sprachausgabe")
                weg = "sapi" if sys.platform == "win32" else "espeak-ng"
        self.schweig()
        self.weg = weg
        if sichern:
            self.einstellungen_sichern()
        log.info("Ausgabeweg jetzt %s", self.weg)

    def stimme_setzen(self, stimme: str, tempo: int | None = None, sichern: bool = True) -> None:
        self.stimme = stimme
        if tempo is not None:
            self.tempo = tempo
        if sichern:
            self.einstellungen_sichern()

    # -- Erzeugen und Zwischenspeichern -------------------------------------

    def _pfad_fuer(self, text: str) -> Path:
        schluessel = f"{self.stimme}|{self.tempo}|{text}"
        name = hashlib.sha1(schluessel.encode("utf-8")).hexdigest()[:20]
        return STIMMEN_ORDNER / f"{name}.mp3"

    def _erzeugen(self, text: str, ziel: Path) -> bool:
        try:
            import edge_tts
        except ImportError:
            return False

        async def lauf():
            ansage = edge_tts.Communicate(text, self.stimme, rate=f"{self.tempo:+d}%")
            await ansage.save(str(ziel))

        try:
            asyncio.run(lauf())
            return ziel.exists() and ziel.stat().st_size > 0
        except Exception as fehler:  # noqa: BLE001
            log.error("Edge-TTS gescheitert: %s", fehler)
            try:
                if ziel.exists():
                    ziel.unlink()
            except OSError:
                pass
            return False

    # -- Sprechen -----------------------------------------------------------

    def _sprech_schleife(self) -> None:
        while True:
            eintrag = self._sprech_schlange.get()
            if eintrag is None:
                return
            generation, text, ziel = eintrag
            if generation != self._sprech_generation:
                # Schon vor dem Start durch eine neuere Ansage ueberholt.
                continue
            try:
                self._sprich_jetzt(generation, text, ziel)
            except Exception as fehler:  # noqa: BLE001
                log.exception("Sprechen gescheitert: %s", fehler)

    def _sprich_jetzt(self, generation: int, text: str, ziel: str = "eigen") -> None:
        if not text or not text.strip():
            return
        self._aktuell_sprechend = True
        try:
            if ziel == "orca" and self.ansage_hook is not None:
                try:
                    self._letzter_weg = "orca"
                    self.ansage_hook(text)
                    return
                except Exception as fehler:  # noqa: BLE001
                    log.warning("Ansage an Orca gescheitert, spreche selbst: %s", fehler)
            if ziel == "nvda" and sys.platform == "win32":
                self._nvda = self._nvda or self._nvda_laden()
                if self._nvda:
                    try:
                        self._letzter_weg = "nvda"
                        self._nvda.nvdaController_cancelSpeech()
                        self._nvda.nvdaController_speakText(text)
                        return
                    except Exception as fehler:  # noqa: BLE001
                        log.warning("NVDA-Controller gescheitert, spreche selbst: %s", fehler)
            if sys.platform == "win32" and self.weg == "nvda" and self._nvda:
                self._letzter_weg = "nvda"
                self._nvda.nvdaController_cancelSpeech()
                self._nvda.nvdaController_speakText(text)
                return

            if self.weg == "edge":
                datei = self._pfad_fuer(text)
                erzeugt = datei.exists() or self._erzeugen(text, datei)
                if generation != self._sprech_generation:
                    # Waehrend der Erzeugung (Netzabruf) kam eine neuere
                    # Ansage dazwischen - jetzt noch abzuspielen wuerde sich
                    # mit ihr ueberlagern, darum lieber schweigen.
                    return
                if erzeugt:
                    self._letzter_weg = "edge (mp3)"
                    if self._abspieler.spiele(datei, warten=True) is not False:
                        return
                log.warning("Für diesen Satz nutze ich die lokale Sprachausgabe")

            if generation != self._sprech_generation:
                return
            if sys.platform != "win32" and self.weg != "stumm":
                programm = shutil.which("espeak-ng")
                if programm:
                    self._letzter_weg = "espeak-ng"
                    self._abspieler._linux_befehl([programm, "-v", "de", "--", text])
                else:
                    log.error("Lokale Sprachausgabe espeak-ng nicht verfügbar")
            elif sys.platform == "win32" and self.weg != "stumm":
                self._sapi_sprechen(generation, text)
        finally:
            self._aktuell_sprechend = False

    def modus_setzen(self, modus: str, sichern: bool = True) -> None:
        """Wechselt "Eigene Sprachausgabe: automatisch / immer / aus"."""
        self.schweig()
        self.modus = modus_pruefen(modus)
        if sichern:
            self.einstellungen_sichern()
        log.info("Eigene Sprachausgabe jetzt %s", self.modus)

    def screenreader_stand(self) -> tuple[bool, bool]:
        """(NVDA laeuft, Orca laeuft), kurz zwischengespeichert, nie mit Ausnahme."""
        jetzt = time.monotonic()
        zeit, nvda, orca = self._sr_stand
        if zeit and jetzt - zeit < SCREENREADER_GUELTIG_SEKUNDEN:
            return nvda, orca
        try:
            nvda = bool(nvda_laeuft(self._nvda))
            orca = bool(orca_laeuft())
        except Exception as fehler:  # noqa: BLE001
            log.warning("Screenreader-Erkennung gescheitert: %s", fehler)
            nvda = orca = False
        self._sr_stand = (jetzt, nvda, orca)
        return nvda, orca

    def ausgabe_ziel(self, art: str) -> str:
        """Wohin geht ein Satz dieser Art? Siehe ausgabe_entscheiden."""
        nvda, orca = self.screenreader_stand()
        return ausgabe_entscheiden(self.modus, art, nvda, orca)

    def stufe_setzen(self, stufe: int, sichern: bool = True) -> None:
        """Wechselt die Redseligkeit im laufenden Betrieb."""
        self.stufe = stufe_pruefen(stufe)
        if sichern:
            self.einstellungen_sichern()
        log.info("Sprachstufe jetzt %d", self.stufe)

    def art_erlaubt(self, art: str) -> bool:
        """Passt ein Satz dieser Art zur eingestellten Stufe?"""
        return SATZARTEN.get(art, SATZARTEN[SATZART_STANDARD]) <= self.stufe

    def sprich(self, text: str, unterbrechen: bool = True,
               art: str = SATZART_STANDARD) -> None:
        """Reiht Text zum Sprechen ein. Kehrt sofort zurück.

        `art` ordnet den Satz einer Stufe zu (siehe SATZARTEN). Was ueber der
        eingestellten Stufe liegt, wird gar nicht erst eingereiht. Vor der
        Stufe greift die harte Sperre ERLAUBTE_ARTEN: nur Auftragsannahme,
        Abschluss, Fehler, Rueckfragen und ausdruecklich Abgerufenes werden
        ueberhaupt gesprochen."""
        if not self.sprechen_an or not text:
            return
        if art not in ERLAUBTE_ARTEN:
            log.debug("Stumm geschaltet (Art %s): %s", art, text[:80])
            return
        if not self.art_erlaubt(art):
            return
        ziel = self.ausgabe_ziel(art)
        if ziel == "stumm":
            log.debug("Neben Screenreader oder aus: stumm (Art %s): %s", art, text[:80])
            return
        text = " ".join(text.split())
        jetzt = time.monotonic()
        with self._generation_sperre:
            doppelt = (text == self._letzter_satz
                       and jetzt - self._letzter_satz_zeit < DOPPEL_SPERRE_SEKUNDEN)
            self._letzter_satz = text
            self._letzter_satz_zeit = jetzt
        if doppelt:
            log.debug("Doppelte Ansage verworfen: %s", text[:80])
            return
        if unterbrechen:
            self.schweig()
        with self._generation_sperre:
            generation = self._sprech_generation
        self._sprech_schlange.put((generation, text, ziel))

    def schweig(self) -> None:
        """Bricht laufende Sprachausgabe ab und leert die Warteschlange."""
        # Erst hochzaehlen: jeder Satz, der schon in der Erzeugung steckt
        # (Netzabruf bei Edge-TTS) oder noch in der Schlange wartet, traegt
        # eine aeltere Generation und wird beim Fertigwerden verworfen statt
        # sich mit der neuen Ansage zu ueberlagern.
        with self._generation_sperre:
            self._sprech_generation += 1
        # Damit sich am Log ablesen laesst, ob schweig() ueberhaupt ankommt
        # und ob die Ansage gerade wirklich ueber die MP3-Datei lief oder
        # mangels Netz stillschweigend auf SAPI auswich.
        log.info(
            "schweig() aufgerufen: Ausgabeweg=%s, zuletzt gesprochen ueber=%s, "
            "spricht gerade=%s, wartend in der Schlange=%d",
            self.weg, self._letzter_weg or "-", self._aktuell_sprechend,
            self._sprech_schlange.qsize(),
        )
        while not self._sprech_schlange.empty():
            try:
                self._sprech_schlange.get_nowait()
            except queue.Empty:
                break
        try:
            self._abspieler.stopp()
            if self._nvda:
                self._nvda.nvdaController_cancelSpeech()
        except Exception as fehler:  # noqa: BLE001
            log.exception("Abbrechen gescheitert: %s", fehler)

    def spricht(self) -> bool:
        """Ist gerade eine Ansage unterwegs oder wartet noch eine in der
        Schlange? Fuer Escape: der erste Druck soll nur die Ansage abbrechen,
        nicht zugleich eine offene Rueckfrage mit Nein beantworten."""
        return self._aktuell_sprechend or not self._sprech_schlange.empty()

    # -- Töne ---------------------------------------------------------------

    def _ton_schleife(self) -> None:
        if sys.platform != "win32":
            abspieler = Abspieler()
            while True:
                zustand = self._ton_schlange.get()
                if zustand is None:
                    return
                pfad = self._ton_pfade.get(zustand)
                if pfad is None:
                    log.warning("Keine Tondatei für Zustand %s", zustand)
                    continue
                try:
                    abspieler.spiele(pfad)
                except Exception as fehler:  # noqa: BLE001
                    log.exception("Ton gescheitert (%s): %s", pfad, fehler)
        try:
            import winsound
        except ImportError:
            log.warning("winsound nicht verfügbar, keine Töne")
            return
        # Ohne SND_ASYNC: dieser Faden gehoert allein den Toenen, er darf die
        # 50 bis 300 Millisekunden warten. Asynchron schnitt der naechste Ton
        # den vorigen ab, sodass bei dichter Folge kaum etwas zu hoeren war.
        flags = winsound.SND_FILENAME | winsound.SND_NODEFAULT
        while True:
            zustand = self._ton_schlange.get()
            if zustand is None:
                return
            pfad = self._ton_pfade.get(zustand)
            if pfad is None:
                log.warning("Keine Tondatei für Zustand %s", zustand)
                continue
            try:
                winsound.PlaySound(str(pfad), flags)
            except Exception as fehler:  # noqa: BLE001
                log.warning("Ton gescheitert (%s): %s", pfad, fehler)

    def _einreihen(self, zustand: str) -> None:
        if zustand in self._ton_pfade and self._ton_schlange.qsize() < 3:
            self._ton_schlange.put(zustand)

    def ton(self, zustand: str) -> None:
        """Spielt den Ton eines Zustands, sofern seine Gruppe eingeschaltet
        ist. Der Hauptschalter geht allen Gruppen vor.

        Arbeitstoene klingen nur beim Zustandswechsel: liest er zehn Dateien
        nacheinander, kommt der Leseton einmal. Erst der Wechsel zum Schreiben
        bringt den Schreibton. Abschluss- und Warntoene (fertig, abgebrochen,
        Fehler, Rueckfrage) klingen dagegen immer und setzen das Gedaechtnis
        zurueck, damit der naechste Auftrag wieder von vorn beginnt."""
        if not self.toene_an or self.toene_alle_aus:
            return
        gruppe = GRUPPE_JE_ZUSTAND.get(zustand)
        if gruppe == "arbeit":
            if zustand == self._letzter_arbeitston:
                return
            self._letzter_arbeitston = zustand
        else:
            self._letzter_arbeitston = None
        if gruppe is not None and not self.ton_gruppen.get(gruppe, True):
            return
        self._einreihen(zustand)

    def ton_probe(self, zustand: str) -> None:
        """Probehoeren aus den Einstellungen: klingt auch, wenn die Gruppe
        gerade aus ist - sonst bliebe die Schaltflaeche unerklaerlich stumm."""
        self._einreihen(zustand)

    # -- Verbund ------------------------------------------------------------

    def melde(self, zustand: str, ansage: str = "", sprechen: bool = False,
              art: str = SATZART_STANDARD) -> None:
        """Ton immer, Sprache nur wenn ausdrücklich gewünscht und die Stufe
        sie zulässt. Der Ton bleibt von der Stufe unberührt."""
        self.ton(zustand)
        if sprechen and ansage:
            self.sprich(ansage, art=art)

    def vorwaermen(self, saetze: list[str]) -> int:
        """Erzeugt feste Sätze im Voraus, damit sie später sofort da sind."""
        if self.weg != "edge":
            return 0
        anzahl = 0
        for satz in saetze:
            ziel = self._pfad_fuer(satz)
            if not ziel.exists() and self._erzeugen(satz, ziel):
                anzahl += 1
        return anzahl

    def beenden(self) -> None:
        self._sprech_schlange.put(None)
        self._ton_schlange.put(None)
        self._abspieler.stopp()


# Sätze, die immer wieder vorkommen - lohnen sich zum Vorwärmen
FESTE_SAETZE = [
    "Bereit.",
    "Auftrag läuft.",
    "Fertig, keine Datei geändert.",
    "Fertig, eine Datei geändert.",
    "Abgebrochen.",
    "Fehler aufgetreten.",
    "Fortfahren?",
    "Nur lesen.",
    "Lesen und Schreiben erlaubt.",
]


# ---------------------------------------------------------------------------
# Selbsttest
# ---------------------------------------------------------------------------

def _selbsttest() -> None:
    import time

    print("Deutsche Stimmen werden abgerufen …\n")
    stimmen = Sprecher.stimmen_auflisten()
    for nummer, (name, geschlecht, land) in enumerate(stimmen, 1):
        print(f"  {nummer:2}. {name:36} {geschlecht:9} {land}")

    wahl = input("\nNummer wählen (leer = Katja): ").strip()
    stimme = STANDARD_STIMME
    if wahl.isdigit() and 1 <= int(wahl) <= len(stimmen):
        stimme = stimmen[int(wahl) - 1][0]

    eingabe = input("Tempo in Prozent, z. B. 0, 20 oder -10 (leer = 0): ").strip()
    tempo = int(eingabe) if eingabe.lstrip("+-").isdigit() else 0

    sprecher = Sprecher(weg="edge", stimme=stimme, tempo=tempo)
    print(f"\nAusgabeweg: {sprecher.weg}   Stimme: {sprecher.stimme}   Tempo: {sprecher.tempo:+d}%")

    probe = (
        "Größe, Prüfung, Änderung, Öffnen, Übersicht und Straße. "
        "Fertig, drei Dateien geändert."
    )
    print("\nProbesatz wird gesprochen …")
    sprecher.sprich(probe, art="immer")
    time.sleep(10)

    print("\nTöne der Reihe nach:")
    for zustand in SIGNALE:
        print("  ", zustand)
        sprecher.ton(zustand)
        time.sleep(0.6)

    antwort = input("\nDiese Stimme dauerhaft übernehmen? [j/n] ").strip().lower()
    if antwort.startswith("j"):
        sprecher.einstellungen_sichern()
        print(f"Gesichert in {EINSTELLUNGEN}")
        print("Feste Sätze werden vorgewärmt …")
        print(f"{sprecher.vorwaermen(FESTE_SAETZE)} Sätze erzeugt.")

    sprecher.beenden()
    print("\nSelbsttest beendet.")


if __name__ == "__main__":
    logging.getLogger().setLevel(logging.INFO)
    try:
        _selbsttest()
    except KeyboardInterrupt:
        print("\nAbgebrochen.")
    except Exception as fehler:  # noqa: BLE001
        log.exception("Selbsttest abgebrochen: %s", fehler)
        print(f"Selbsttest abgebrochen: {fehler}")
