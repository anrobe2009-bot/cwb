"""
CWB - Code Workbench
Signaltöne und Meldungen an den Screenreader.

CWB spricht selbst nicht. Was gemeldet werden soll, geht als
Barrierefreiheits-Ereignis an NVDA oder Orca (`ansage_hook`). Welche Satzart
durchkommt, steht in ERLAUBTE_ARTEN. Den Fokus liest der Screenreader selbst.
"""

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
from dataclasses import dataclass
from pathlib import Path

log = logging.getLogger("cwb.sprache")

CWB_WURZEL = Path(__file__).resolve().parent.parent
if sys.platform == "win32":
    if __package__:
        from .datenordner import einstellungsordner
    else:
        from datenordner import einstellungsordner
    _ABLAGE = einstellungsordner()
else:
    _ABLAGE = CWB_WURZEL

EINSTELLUNGEN = _ABLAGE / "einstellungen.json"

TOENE_ORDNER = _ABLAGE / ".toene"
TOENE_ABTASTRATE = 22050
TOENE_EINAUSBLENDEN_MS = 8

# Satzarten, die als Meldung an den Screenreader gehen. Alles andere (laufende
# Werkzeugaufrufe, Zwischenstände, Fokus) bleibt stumm.
ERLAUBTE_ARTEN = {"immer", "auftrag", "fertig", "fehler", "frage", "hinweis"}
SATZART_STANDARD = "beruehrt"

# Derselbe Satz zweimal kurz hintereinander wird nur einmal gemeldet.
DOPPEL_SPERRE_SEKUNDEN = 2.0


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
# Abspielen über ein vorhandenes Linux-Programm
# ---------------------------------------------------------------------------

class Abspieler:
    """Spielt Tondateien über Linux-Programme, abbrechbar. Windows nutzt winsound."""

    _ABBRUCH_TIMEOUT_SEKUNDEN = 1.0

    def __init__(self):
        self._sperre = threading.Lock()
        self._prozess = None

    def stopp(self) -> None:
        """Beendet den laufenden Tonprozess. Aus jedem Faden aufrufbar."""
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

    def _linux_befehl(self, befehl: list[str], warten: bool = True) -> bool:
        """Startet eine abbrechbare Ausgabe ohne Shell oder Fensteroptionen."""
        if not befehl:
            log.error("Kein Befehl für die Tonausgabe angegeben")
            return False
        self.stopp()
        try:
            with self._sperre:
                # Nach einem fehlgeschlagenen Abbruch keinen zweiten Ton starten.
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

    def spiele(self, datei: Path, warten: bool = True) -> bool:
        if not datei:
            return False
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


# ---------------------------------------------------------------------------
# Sprecher
# ---------------------------------------------------------------------------

class Sprecher:
    """Spielt Signaltöne und reicht Meldungen an den Screenreader weiter."""

    def __init__(self, sprechen_an: bool = True, toene_an: bool = True):
        self.sprechen_an = sprechen_an
        self.toene_an = toene_an
        # Von der Oberfläche gesetzt: sendet das Barrierefreiheits-Ereignis.
        self.ansage_hook = None
        self._sperre = threading.Lock()
        self._letzter_satz = ""
        self._letzter_satz_zeit = 0.0

        # Hauptschalter und die drei Gruppen aus den Einstellungen (F12).
        self.toene_alle_aus = False
        self.ton_gruppen = dict(TON_GRUPPEN_STANDARD)
        # Zuletzt geklungener Arbeitszustand. Zehn gelesene Dateien
        # hintereinander ergeben so einen Leseton, nicht zehn.
        self._letzter_arbeitston: str | None = None
        self.toene_uebernehmen(self._toene_lesen())

        self._abspieler = Abspieler()
        self._ton_pfade = _toene_bereitstellen()
        self._ton_schlange: queue.Queue[str | None] = queue.Queue()
        self._ton_faden = threading.Thread(target=self._ton_schleife, daemon=True)
        self._ton_faden.start()

    def _toene_lesen(self) -> dict:
        """Die Toneinstellungen stehen neben dem Abschnitt "sprache" unter
        "toene"."""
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

    # -- Meldungen ----------------------------------------------------------

    def sprich(self, text: str, unterbrechen: bool = True,
               art: str = SATZART_STANDARD) -> None:
        """Meldet Text an den Screenreader. CWB erzeugt selbst keinen Ton dazu."""
        if not self.sprechen_an or not text or art not in ERLAUBTE_ARTEN:
            return
        text = " ".join(text.split())
        jetzt = time.monotonic()
        with self._sperre:
            doppelt = (text == self._letzter_satz
                       and jetzt - self._letzter_satz_zeit < DOPPEL_SPERRE_SEKUNDEN)
            self._letzter_satz = text
            self._letzter_satz_zeit = jetzt
        if doppelt or self.ansage_hook is None:
            return
        try:
            self.ansage_hook(text)
        except Exception as fehler:  # noqa: BLE001
            log.warning("Meldung an den Screenreader gescheitert: %s", fehler)

    def schweig(self) -> None:
        """Das Abbrechen gehört dem Screenreader; CWB spricht nicht selbst."""

    def spricht(self) -> bool:
        return False

    # -- Töne ---------------------------------------------------------------

    def _ton_schleife(self) -> None:
        if sys.platform != "win32":
            while True:
                zustand = self._ton_schlange.get()
                if zustand is None:
                    return
                pfad = self._ton_pfade.get(zustand)
                if pfad is None:
                    log.warning("Keine Tondatei für Zustand %s", zustand)
                    continue
                try:
                    self._abspieler.spiele(pfad)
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
        """Ton immer, Meldung nur wenn ausdrücklich gewünscht."""
        self.ton(zustand)
        if sprechen and ansage:
            self.sprich(ansage, art=art)

    def beenden(self) -> None:
        """Verwirft wartende Töne und beendet den laufenden Tonprozess."""
        self.toene_an = False
        while not self._ton_schlange.empty():
            try:
                self._ton_schlange.get_nowait()
            except queue.Empty:
                break
        self._ton_schlange.put(None)
        self._abspieler.stopp()
