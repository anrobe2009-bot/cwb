"""Liest laufende Hintergrundarbeit unter Linux und hält ihren Anzeigestand."""

import codecs
import io
import logging
import os
import re
import select
import shlex
import signal
import stat
import sys
from dataclasses import dataclass, field, replace
from datetime import datetime
from pathlib import Path
from threading import RLock
from time import monotonic, sleep, time
from uuid import uuid4

if __package__:
    from .fremdbauer_anzeige import schwaerzen
    from .pfade import LOG_DATEI, einstellungen_lesen
else:
    from fremdbauer_anzeige import schwaerzen
    from pfade import LOG_DATEI, einstellungen_lesen

ABSTAND_MS = 3000
ANZEIGEDAUER_S = 60
AUFTRAGS_ENV = "CWB_AUFTRAG"

_MARKIERUNG = f"{AUFTRAGS_ENV}=".encode("ascii")
_LAUF_MARKIERUNG = b"CWB_AUFTRAGSLAUF="
log = logging.getLogger("cwb.hintergrund")

# Programmname und erforderliches Argument bzw. Argumentpräfix.
GEMEINSAME_DIENSTE = (
    ("adb", "fork-server"),
    ("adb", "server"),
    ("rclone", "mount"),
    ("google-drive-ocamlfuse", ""),
    ("org.jitsi.jicofo.Main", ""),
    ("org.jitsi.videobridge.Main", ""),
    ("org.jitsi.videobridge.MainKt", ""),
    ("org.jitsi.jibri.Main", ""),
    ("prosody", ""),
    ("java", "org.gradle.launcher.daemon.bootstrap.GradleDaemon"),
)
_JITSI_CONTAINER = re.compile(rb"(?<![\w-])max_jitsi_(?:web|prosody|jicofo|jvb|jibri)(?![\w-])")

_EXIT = re.compile(rb"EXIT=([+-]?[0-9]+)")
_CODEX_INFRASTRUKTUR = {b"codex-code-mode-host", b"codex-linux-sandbox", b"bwrap"}
_USER_EINHEIT = re.compile(
    rb"/user@\d+\.service/(?:[^/\n]+/)*[^/\n]+\.(?:service|scope)(?=/|\n|$)"
)
_GEHEIME_OPTION = re.compile(
    r"(?<!\S)(--[\w-]*(?:api[_-]?key|token|secret|password|passwd|passphrase|"
    r"authorization|cookie|credential|private[_-]?key|access[_-]?key)[\w-]*) (?=[^-\s])",
    re.IGNORECASE,
)
BEHALTEN = "hintergrund_behalten"
EGAL = "hintergrund_egal"


def hintergrundmuster(wert) -> list[str]:
    if not isinstance(wert, list):
        return []
    return [muster.strip() for muster in wert if isinstance(muster, str) and muster.strip()]


def auftrag_aufteilen(text: str) -> tuple[str, list[str]]:
    """Liest die Metadatenzeilen und liefert den ausführbaren Rest für #RUN#."""
    zeilen, muster = [], []
    for zeile in text.splitlines(keepends=True):
        kopf, trennzeichen, wert = zeile.strip().partition(":")
        if trennzeichen and kopf.casefold() == "hintergrund behalten":
            muster.append(wert)
        else:
            zeilen.append(zeile)
    return "".join(zeilen), hintergrundmuster(muster)


@dataclass(frozen=True)
class Auftragslauf:
    nummer: int | str
    kennung: str = field(default_factory=lambda: uuid4().hex)

    def __str__(self) -> str:
        return str(self.nummer)


def auftragsmarkierung(nummer: int | str | Auftragslauf | None) -> dict[str, str]:
    """Liefert den Zusatz zur Startumgebung für die Prozesserkennung."""
    if sys.platform == "linux" and nummer is not None:
        umgebung = {AUFTRAGS_ENV: str(nummer)}
        if isinstance(nummer, Auftragslauf):
            umgebung["CWB_AUFTRAGSLAUF"] = nummer.kennung
        return umgebung
    return {}


@dataclass(frozen=True)
class Logdatei:
    pfad: Path
    geraet: int
    inode: int

    def exitcode(self, start: float) -> int | None:
        if sys.platform != "linux":
            return None
        try:
            # Auch wenn der Pfad inzwischen ausgetauscht wurde, nie auf
            # eine Pipe warten oder das Ergebnis einer anderen Datei übernehmen.
            fd = os.open(self.pfad, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
            with os.fdopen(fd, "rb") as datei:
                daten = os.fstat(datei.fileno())
                if (not stat.S_ISREG(daten.st_mode)
                        or (daten.st_dev, daten.st_ino) != (self.geraet, self.inode)
                        or daten.st_mtime < start):
                    return None
                datei.seek(max(0, daten.st_size - 8192))
                ende = datei.read(8192).rstrip().rsplit(b"\n", 1)[-1].strip()
        except OSError:
            return None
        exit_code = _EXIT.fullmatch(ende)
        try:
            return int(exit_code[1]) if exit_code else None
        except ValueError:
            return None

    def fehlgeschlagen(self, start: float) -> bool:
        return bool(self.exitcode(start))


@dataclass(frozen=True)
class Prozess:
    pid: int
    start_tick: int
    start: float
    name: str
    logs: tuple[Logdatei, ...] = ()
    nummer: str = ""
    gruppe: int = 0
    auftragslauf: str = ""


@dataclass(frozen=True)
class Zeile:
    name: str
    sekunden: int
    farbe: str

    @property
    def laufzeit(self) -> str:
        if self.sekunden < 60:
            return f"{self.sekunden} s"
        return f"{self.sekunden // 60} Min"


@dataclass(frozen=True)
class _ProzessZeile(Zeile):
    prozess: Prozess


@dataclass(frozen=True)
class Anzeigestand:
    anzahl: int = 0
    zeilen: tuple[Zeile, ...] = ()
    ansage: str = ""


class Hintergrund:
    def __init__(self, register=None):
        self._register = register
        self._laufend: dict[tuple[int, int], Prozess] = {}
        self._beendet: list[tuple[float, Zeile]] = []
        self._fehler = False
        self.zeilen: tuple[Zeile, ...] = ()

    @property
    def anzahl(self) -> int:
        return len(self._laufend)

    def abfragen(self) -> Anzeigestand:
        if self._register is not None:
            prozesse = self._register.abfragen()
            self._laufend = {(p.pid, p.start_tick): p for p in prozesse}
            jetzt = time()
            self.zeilen = tuple(
                _ProzessZeile(p.name, _laufzeit(p, jetzt),
                             "hinweis" if self._register.ist_hinweis(p) else "gelb", p)
                for p in prozesse
            )
            return Anzeigestand(self.anzahl, self.zeilen)
        ansage = self.aktualisieren(prozesse_lesen(), time())
        return Anzeigestand(self.anzahl, self.zeilen, ansage)

    def anzeigestand(self, stand: Anzeigestand) -> Anzeigestand:
        """Prüft beim Anzeigen Prozessidentität und aktuelle Einstufung."""
        if self._register is None:
            return stand
        zeilen = []
        for zeile in stand.zeilen:
            if isinstance(zeile, _ProzessZeile):
                if not self._register.prozess_laeuft(zeile.prozess):
                    continue
                if zeile.farbe == "gelb" and self._register.ist_hinweis(zeile.prozess):
                    zeile = replace(zeile, farbe="hinweis")
            zeilen.append(zeile)
        return replace(stand, anzahl=stand.anzahl - (len(stand.zeilen) - len(zeilen)),
                       zeilen=tuple(zeilen))

    def aktualisieren(self, prozesse: list[Prozess], jetzt: float) -> str:
        laufend = {(p.pid, p.start_tick): p for p in prozesse}
        for kennung, prozess in self._laufend.items():
            if kennung in laufend:
                # Eine später geschlossene Umleitung gehört weiterhin zu
                # diesem Lauf.
                neu = laufend[kennung]
                logs = tuple(dict.fromkeys((*prozess.logs, *neu.logs)))
                laufend[kennung] = replace(neu, start=prozess.start, logs=logs)
                continue
            fehler = any(logdatei.fehlgeschlagen(prozess.start) for logdatei in prozess.logs)
            self._fehler |= fehler
            zeile = Zeile(prozess.name, _laufzeit(prozess, jetzt), "rot" if fehler else "grün")
            self._beendet.append((jetzt + ANZEIGEDAUER_S, zeile))
        ansage = ""
        if self._laufend and not laufend:
            ansage = "Hintergrund fehlgeschlagen" if self._fehler else "Hintergrund fertig"
            self._fehler = False
        self._laufend = laufend
        self._beendet = [(bis, zeile) for bis, zeile in self._beendet if jetzt < bis]
        self.zeilen = (
            *(Zeile(p.name, _laufzeit(p, jetzt), "gelb") for p in laufend.values()),
            *(zeile for _, zeile in self._beendet),
        )
        return ansage


def _laufzeit(prozess: Prozess, jetzt: float) -> int:
    return max(0, int(jetzt - prozess.start))


def _logs(prozess: Path) -> tuple[Logdatei, ...]:
    logs = {}
    for nummer in ("1", "2"):
        fd = prozess / "fd" / nummer
        try:
            pfad = fd.readlink()
            if not pfad.is_absolute() or pfad.is_relative_to("/dev"):
                continue
            daten = fd.stat()
            if stat.S_ISREG(daten.st_mode):
                kennung = daten.st_dev, daten.st_ino
                logs[kennung] = Logdatei(pfad, *kennung)
        except OSError:
            continue
    return tuple(logs.values())


def _markierungen(pfad: Path) -> tuple[str, str]:
    with (pfad / "environ").open("rb") as datei:
        umgebung = datei.read(2 * 1024 * 1024).split(b"\0")
    nummer = next((e[len(_MARKIERUNG):] for e in umgebung if e.startswith(_MARKIERUNG)), b"")
    lauf = next((e[len(_LAUF_MARKIERUNG):] for e in umgebung if e.startswith(_LAUF_MARKIERUNG)), b"")
    return (
        nummer.decode("ascii") if nummer == b"lokal" or len(nummer) <= 20 and nummer.isdigit() else "",
        lauf.decode("ascii") if re.fullmatch(rb"[0-9a-f]{32}", lauf) else "",
    )


def _dienst(argv: list[bytes], auftragslauf: str) -> bool:
    programm = os.path.basename(os.fsdecode(argv[0]))
    argumente = [os.fsdecode(arg) for arg in argv[1:]]
    return any(
        name == programm and (not argument or argument in argumente)
        and not (name == "java" and auftragslauf)
        or programm == "java" and name.startswith("org.jitsi.") and name in argumente
        for name, argument in GEMEINSAME_DIENSTE
    )


@dataclass(frozen=True)
class _LinuxProzess:
    pfad: Path
    nummer: str
    auftragslauf: str
    elter: int
    gruppe: int
    sitzung: int
    start_tick: int
    argv: list[bytes]
    dienst: bool
    user_einheit: bool = False
    name: str = ""

    @property
    def befehl(self) -> str:
        return " ".join(os.fsdecode(arg) for arg in self.argv)


def _aufnahme(proc: Path) -> dict[int, _LinuxProzess]:
    aufnahme = {}
    if sys.platform != "linux":
        return aufnahme
    try:
        eigene_einheiten = set(_USER_EINHEIT.findall((proc / str(os.getpid()) / "cgroup").read_bytes()))
    except OSError:
        eigene_einheiten = set()
    for pfad in proc.iterdir():
        if not pfad.name.isdecimal():
            continue
        try:
            kopf, rest = (pfad / "stat").read_bytes().rsplit(b")", 1)
            werte = rest.split()
            name = os.fsdecode(kopf.split(b"(", 1)[1])
            if werte[0] in {b"Z", b"X", b"x"}:
                continue
            gruppe, sitzung, elter, start = map(int, (werte[2], werte[3], werte[1], werte[19]))
        except (OSError, IndexError, ValueError):
            continue
        nummer = lauf = ""
        argv = [b""]
        dienst = user_einheit = False
        try:
            if pfad.stat().st_uid == os.geteuid():
                with (pfad / "cmdline").open("rb") as datei:
                    argv = datei.read(4096).rstrip(b"\0").split(b"\0")
                nummer, lauf = _markierungen(pfad)
                if nummer:
                    dienst = _dienst(argv, lauf)
        except OSError:
            # Unlesbare Prozesse bleiben bei der Gruppenprüfung sichtbar.
            lauf = ""
        if nummer:
            try:
                cgroup = (pfad / "cgroup").read_bytes()
                user_einheit = bool(set(_USER_EINHEIT.findall(cgroup)) - eigene_einheiten)
                dienst |= user_einheit or bool(_JITSI_CONTAINER.search(cgroup))
            except FileNotFoundError:
                pass
            except OSError:
                # Ohne lesbare cgroup ist der Schutz externer Einheiten unklar.
                lauf = ""
        aufnahme[int(pfad.name)] = _LinuxProzess(
            pfad, nummer, lauf, elter, gruppe, sitzung, start, argv, dienst, user_einheit, name,
        )
    for pid, prozess in aufnahme.items():
        elter = prozess.elter
        gesehen = {pid}
        while elter in aufnahme and elter not in gesehen:
            vorfahr = aufnahme[elter]
            if vorfahr.dienst:
                aufnahme[pid] = replace(prozess, dienst=True)
                break
            gesehen.add(elter)
            elter = vorfahr.elter
    return aufnahme


def prozesse_lesen(proc: Path = Path("/proc")) -> list[Prozess]:
    """Linux: eine Zeile je abgekoppelter, markierter Prozesskette."""
    return _hintergrundprozesse(proc, _aufnahme(proc))


def _hintergrundprozesse(proc: Path, aufnahme: dict[int, _LinuxProzess]) -> list[Prozess]:
    if not aufnahme:
        return []
    start_system = time() - float((proc / "uptime").read_bytes().split()[0])
    ticks = os.sysconf("SC_CLK_TCK")
    eigene_pid = os.getpid()
    kandidaten: dict[int, Prozess] = {}
    for pid, daten in aufnahme.items():
        # Direkte Starter und deren Vordergrundkinder bleiben ausgeblendet.
        # Ein Sitzungswechsel wird schon vor dem Ende des Starters erkannt.
        if daten.elter == eigene_pid or not daten.nummer or daten.dienst:
            continue
        elter = aufnahme.get(daten.elter)
        if elter and (elter.nummer, elter.auftragslauf, elter.sitzung, elter.gruppe) == (
            daten.nummer, daten.auftragslauf, daten.sitzung, daten.gruppe
        ):
            continue
        try:
            argv = daten.argv
            if not argv[0]:
                continue
            programm = Path(os.fsdecode(argv[0])).name
            if programm in {"codex", "claude"} or programm.startswith("claude-"):
                continue
            # Das Programm benennen, ohne Zugangsdaten aus Argumenten zu zeigen.
            befehl = " ".join(programm.split())
            if len(befehl) > 80:
                befehl = befehl[:79] + "…"
            kandidaten[pid] = Prozess(
                pid, daten.start_tick, start_system + daten.start_tick / ticks,
                f"Auftrag {daten.nummer} · {befehl}", _logs(daten.pfad),
                daten.nummer, daten.gruppe, daten.auftragslauf,
            )
        except OSError:
            continue

    return [prozess for pid, prozess in sorted(kandidaten.items())
            if not _hat_kandidaten_als_vorfahren(pid, aufnahme, kandidaten)]


def _hat_kandidaten_als_vorfahren(
    pid: int, aufnahme: dict[int, _LinuxProzess], kandidaten: dict[int, Prozess],
) -> bool:
    nummer = aufnahme[pid].nummer
    gesehen = {pid}
    elter = aufnahme[pid].elter
    while elter in aufnahme and elter not in gesehen and aufnahme[elter].nummer == nummer:
        if (elter in kandidaten and aufnahme[elter].gruppe == aufnahme[pid].gruppe
                and aufnahme[elter].auftragslauf == aufnahme[pid].auftragslauf):
            return True
        gesehen.add(elter)
        elter = aufnahme[elter].elter
    return False


def _alte_abschluesse(logdatei: Path, jetzt: float) -> dict[str, float]:
    """Übernimmt bestätigte Abschlüsse aus dem vorhandenen CWB-Log."""
    abschluesse = {}
    for pfad in [logdatei, *logdatei.parent.glob(logdatei.name + ".[0-9]*")]:
        try:
            with pfad.open(encoding="utf-8", errors="replace") as datei:
                for zeile in datei:
                    treffer = re.search(
                        r"\| cwb\.fenster \| Auftrag (\d+) fertig, Ausführer "
                        r"[^,]+, Laufzeit [^,]+, Ergebnis ", zeile,
                    )
                    if treffer:
                        try:
                            ende = datetime.fromisoformat(zeile[:23].replace(",", ".")).timestamp()
                        except ValueError:
                            continue
                        nummer = treffer[1]
                        abschluesse[nummer] = max(ende, abschluesse.get(nummer, 0))
        except OSError:
            continue
    return {nummer: ende for nummer, ende in abschluesse.items() if jetzt - ende > 3600}


def monitor_zeilen(strom, stopp):
    """Liest die Linux-Pipe mit kurzer Wartefrist, damit der Monitor enden kann."""
    if stopp is None:
        yield from strom
        return
    dekoder = io.IncrementalNewlineDecoder(
        codecs.getincrementaldecoder(strom.encoding)(errors=strom.errors or "strict"), True,
    )
    rest = ""
    fd = strom.fileno()
    while True:
        beenden = stopp.is_set()
        lesbar, _, _ = select.select([fd], [], [], 0 if beenden else 0.1)
        if not lesbar:
            if beenden:
                break
            continue
        daten = os.read(fd, 8192)
        text = rest + dekoder.decode(daten, final=not daten)
        *zeilen, rest = text.split("\n")
        yield from (zeile + "\n" for zeile in zeilen)
        if not daten or beenden:
            break
    if rest:
        yield rest


class Hintergrundregister:
    """Koordiniert die Prozessaufnahme und den Abschluss über die Arbeitsfäden."""

    def __init__(self, proc: Path = Path("/proc"), logdatei: Path | None = None):
        self._proc = proc
        self._logdatei = logdatei
        self._alte = None
        self._sperre = RLock()
        self._laeufe: dict[str, dict[tuple[int, int], Prozess]] = {}
        self._laufnummern: dict[str, str] = {}
        self._monitore: dict[str, dict[str, str]] = {}
        self._hinweislaeufe: set[tuple[str, str]] = set()
        self._ausfuehrer: dict[str, tuple[int, int]] = {}
        self._infrastruktur: dict[str, set[tuple[int, int]]] = {}
        self._muster: dict[str, tuple[tuple[str, ...], tuple[str, ...]]] = {}
        self._behalten: set[tuple[int, int]] = set()

    def beginnen(self, nummer: int | str, text: str = "") -> Auftragslauf:
        lauf = Auftragslauf(nummer)
        werte = einstellungen_lesen() if sys.platform == "linux" else {}
        _, auftragsmuster = auftrag_aufteilen(text)
        with self._sperre:
            self._laeufe[lauf.kennung] = {}
            self._laufnummern[lauf.kennung] = str(lauf)
            self._monitore[lauf.kennung] = {}
            self._muster[lauf.kennung] = (
                tuple(m.casefold() for m in auftragsmuster + hintergrundmuster(werte.get(BEHALTEN))),
                tuple(m.casefold() for m in hintergrundmuster(werte.get(EGAL))),
            )
        return lauf

    def monitor_gestartet(self, lauf: Auftragslauf, monitor_id: str, beschreibung: str) -> None:
        with self._sperre:
            if lauf.kennung in self._monitore:
                self._monitore[lauf.kennung][monitor_id] = beschreibung

    def monitor_beendet(self, lauf: Auftragslauf, monitor_id: str) -> None:
        with self._sperre:
            if lauf.kennung in self._monitore:
                self._monitore[lauf.kennung].pop(monitor_id, None)
                if lauf.kennung not in self._laeufe and not self._monitore[lauf.kennung]:
                    del self._monitore[lauf.kennung]

    def _lesen(self, aufnahme=None):
        if aufnahme is None:
            aufnahme = _aufnahme(self._proc)
        for lauf, (wurzel, start) in self._ausfuehrer.items():
            prozess = aufnahme.get(wurzel)
            if prozess is None or prozess.start_tick != start:
                continue
            for pid, kind in aufnahme.items():
                if (kind.auftragslauf != lauf or kind.nummer != self._laufnummern[lauf]
                        or pid == wurzel):
                    continue
                elter = pid
                infrastruktur = False
                gesehen = set()
                while elter != wurzel and elter in aufnahme and elter not in gesehen:
                    gesehen.add(elter)
                    vorfahr = aufnahme[elter]
                    wrapper = os.path.basename(vorfahr.argv[0]) in _CODEX_INFRASTRUKTUR
                    vorgaenger = aufnahme.get(vorfahr.elter)
                    # Eine neue Sitzung außerhalb der Wrapper kann ein
                    # per setsid abgekoppelter Auftragsjob sein.
                    if (vorgaenger is None or vorgaenger.start_tick > vorfahr.start_tick
                            or (not wrapper and vorgaenger.sitzung != vorfahr.sitzung)):
                        break
                    infrastruktur |= wrapper
                    elter = vorfahr.elter
                if elter == wurzel and infrastruktur:
                    self._infrastruktur[lauf].add((pid, kind.start_tick))
        prozesse = _hintergrundprozesse(self._proc, aufnahme)
        for pid, prozess in aufnahme.items():
            if prozess.dienst and prozess.auftragslauf in self._laeufe:
                self._laeufe[prozess.auftragslauf].pop((pid, prozess.start_tick), None)
        for prozess in prozesse:
            laeufe = self._laeufe.get(prozess.auftragslauf)
            if laeufe is None or prozess.nummer != self._laufnummern[prozess.auftragslauf]:
                continue
            kennung = prozess.pid, prozess.start_tick
            vorher = laeufe.get(kennung)
            if vorher:
                prozess = replace(
                    prozess, start=vorher.start,
                    logs=tuple(dict.fromkeys((*vorher.logs, *prozess.logs))),
                )
            laeufe[kennung] = prozess
        return aufnahme, prozesse

    def ausfuehrer_erfassen(self, lauf: Auftragslauf, pid: int) -> None:
        """Sichert die Elternkette, solange der gestartete Prozess noch lebt."""
        with self._sperre:
            if lauf.kennung not in self._laeufe or sys.platform != "linux":
                return
            aufnahme = _aufnahme(self._proc)
            if lauf.kennung not in self._ausfuehrer:
                wurzel = aufnahme.get(pid)
                if (wurzel is None or wurzel.elter != os.getpid()
                        or (wurzel.nummer, wurzel.auftragslauf) != (str(lauf), lauf.kennung)):
                    return
                self._ausfuehrer[lauf.kennung] = (pid, wurzel.start_tick)
                self._infrastruktur[lauf.kennung] = set()
            self._lesen(aufnahme)

    def abfragen(self) -> list[Prozess]:
        with self._sperre:
            if self._alte is None:
                self._alte = _alte_abschluesse(self._logdatei, time()) if self._logdatei else {}
            aufnahme, prozesse = self._lesen()
            self._behalten.intersection_update((pid, p.start_tick) for pid, p in aufnahme.items())
            behalten = set(self._behalten)
            for lauf, registriert in self._laeufe.items():
                gruppen = {p.gruppe for p in registriert.values()}
                einstufungen = self._einstufungen(aufnahme, gruppen, self._laufnummern[lauf], lauf)
                behalten.update(kennung for kennung, art in einstufungen.items() if art == BEHALTEN)
            prozesse = [p for p in prozesse if (p.pid, p.start_tick) not in behalten]
            self._hinweislaeufe.intersection_update((p.nummer, p.auftragslauf) for p in prozesse)
            return [p for p in prozesse if p.start > self._alte.get(p.nummer, 0)]

    def hinweisprozesse(self, lauf: Auftragslauf) -> tuple[Prozess, ...]:
        with self._sperre:
            kennzeichnung = str(lauf), lauf.kennung
            prozesse = tuple(p for p in self.abfragen()
                             if (p.nummer, p.auftragslauf) == kennzeichnung)
            if prozesse:
                self._hinweislaeufe.add(kennzeichnung)
            return prozesse

    def ist_hinweis(self, prozess: Prozess) -> bool:
        with self._sperre:
            return (prozess.nummer, prozess.auftragslauf) in self._hinweislaeufe

    def prozess_laeuft(self, prozess: Prozess) -> bool:
        try:
            werte = (self._proc / str(prozess.pid) / "stat").read_bytes().rsplit(b")", 1)[1].split()
            return (werte[0] not in {b"Z", b"X", b"x"}
                    and int(werte[2]) == prozess.gruppe
                    and int(werte[19]) == prozess.start_tick)
        except (OSError, IndexError, ValueError):
            return False

    @staticmethod
    def _gruppenmitglieder(aufnahme, gruppe):
        return {pid: p for pid, p in aufnahme.items() if p.gruppe == gruppe}

    @staticmethod
    def _exit_bestaetigt(prozess: Prozess) -> bool:
        return any(datei.exitcode(prozess.start) is not None for datei in prozess.logs)

    def _einstufen(self, mitglieder, gruppe, nummer, lauf):
        """Nur Gruppen mit bestätigter Laufzuordnung können Muster anwenden."""
        if (gruppe <= 1 or gruppe == os.getpgrp() or not mitglieder
                or any((p.nummer, p.auftragslauf) != (nummer, lauf)
                       or (p.dienst and not p.user_einheit) or not p.argv[0]
                       or p.elter == os.getpid()
                       or os.path.basename(p.argv[0]) in {b"claude", b"codex"}
                       or os.path.basename(p.argv[0]).startswith(b"claude-")
                       for p in mitglieder.values())):
            return {}
        behalten, egal = self._muster[lauf]
        einstufungen = {}
        for pid, prozess in mitglieder.items():
            identitaet = pid, prozess.start_tick
            if prozess.user_einheit:
                art = BEHALTEN
            elif identitaet in self._infrastruktur.get(lauf, ()):
                art = ""
            elif identitaet in self._behalten:
                art = BEHALTEN
            else:
                befehl = prozess.befehl.casefold()
                name = prozess.name.casefold()
                art = (BEHALTEN if any(m in befehl or m in name for m in behalten) else
                       EGAL if any(m in befehl or m in name for m in egal) else "")
            einstufungen[pid] = art
        return einstufungen

    def _einzeln_abbrechen(self, pid, prozess):
        """Ein PID-Dateideskriptor verhindert Signale an wiederverwendete PIDs."""
        try:
            fd = os.pidfd_open(pid)
            try:
                identitaet = Prozess(pid, prozess.start_tick, 0, "", gruppe=prozess.gruppe)
                if not self.prozess_laeuft(identitaet):
                    return False
                signal.pidfd_send_signal(fd, signal.SIGKILL)
                return True
            finally:
                os.close(fd)
        except ProcessLookupError:
            return False
        except OSError:
            log.exception("Prozess %d nicht signalisierbar", pid)
            return False

    def _signalisieren(self, aufnahme, gruppe, lauf, sig):
        mitglieder = self._gruppenmitglieder(aufnahme, gruppe)
        einstufungen = self._einstufen(mitglieder, gruppe, str(lauf), lauf.kennung)
        if not einstufungen:
            return {}
        ziele = {pid: p for pid, p in mitglieder.items() if einstufungen[pid] != BEHALTEN}
        if len(ziele) != len(mitglieder):
            # Ein Wrapper wie timeout könnte SIGTERM an die Gruppe weiterreichen.
            ziele = {pid: p for pid, p in ziele.items() if self._einzeln_abbrechen(pid, p)}
            return self._signalziele(ziele, einstufungen)
        try:
            os.killpg(gruppe, sig)
            return self._signalziele(ziele, einstufungen)
        except ProcessLookupError:
            return {}
        except OSError:
            log.exception("Prozessgruppe %d nicht signalisierbar", gruppe)
            return {}

    @staticmethod
    def _signalziele(ziele, einstufungen):
        return {(pid, p.start_tick): p if einstufungen[pid] != EGAL else None
                for pid, p in ziele.items()}

    def abschliessen(self, lauf: Auftragslauf) -> list[str]:
        befunde, _ = self._abschliessen(lauf)
        return befunde

    def abschluss_hinweis(self, lauf: Auftragslauf) -> str:
        _, beendet = self._abschliessen(lauf)
        if not beendet:
            return ""
        zeilen = []
        for prozess in sorted(beendet, key=lambda p: int(p.pfad.name)):
            name = os.path.basename(os.fsdecode(prozess.argv[0]))
            # Optionswerte in der Form "--password wert" vor der Schwärzung
            # genauso behandeln wie "--password=wert".
            befehl = _GEHEIME_OPTION.sub(r"\1=", shlex.join(map(os.fsdecode, prozess.argv)))
            befehl = " ".join(schwaerzen(befehl).split())
            befehl = "".join(zeichen for zeichen in befehl if zeichen.isprintable())
            anfang = befehl if len(befehl) <= 120 else befehl[:119] + "…"
            name = "".join(zeichen for zeichen in schwaerzen(name) if zeichen.isprintable())[:80]
            zeilen.append(f"- {name} ({anfang})")
        return (f"CWB hat {len(beendet)} Hintergrundprozess(e) am Auftragsende beendet.\n"
                + "\n".join(zeilen))

    def _einstufungen(self, aufnahme, gruppen, nummer, lauf):
        return {
            (pid, aufnahme[pid].start_tick): art
            for gruppe in gruppen
            for pid, art in self._einstufen(self._gruppenmitglieder(aufnahme, gruppe),
                                          gruppe, nummer, lauf).items()
        }

    def _lauf_entfernen(self, lauf):
        del self._laeufe[lauf.kennung]
        del self._laufnummern[lauf.kennung]
        self._ausfuehrer.pop(lauf.kennung, None)
        self._infrastruktur.pop(lauf.kennung, None)
        del self._muster[lauf.kennung]
        if not self._monitore[lauf.kennung]:
            del self._monitore[lauf.kennung]

    def _abschliessen(self, lauf: Auftragslauf) -> tuple[list[str], list[_LinuxProzess]]:
        with self._sperre:
            if sys.platform != "linux":
                # Nur Linux registriert /proc-Gruppen. Unter Windows beendet
                # der jeweilige Starter seinen Prozessbaum über taskkill.
                if lauf.kennung not in self._laeufe:
                    return [], []
                meldungen = [f"Monitor {kennung} – {beschreibung}"
                             for kennung, beschreibung in self._monitore[lauf.kennung].items()]
                self._lauf_entfernen(lauf)
                return meldungen, []
            auslauffrist = monotonic() + 10 if lauf.kennung in self._ausfuehrer else None
        if auslauffrist is not None:
            # Der Aufrufer hat den Starter bereits beendet. Die erste
            # Aufnahme soll auch frisch umgehängte Kinder erfassen.
            sleep(1)
        while True:
            with self._sperre:
                if lauf.kennung not in self._laeufe:
                    return [], []
                aufnahme, _ = self._lesen()
                registriert = self._laeufe[lauf.kennung]
                gruppen = {p.gruppe for p in registriert.values()}
                einstufungen = self._einstufungen(aufnahme, gruppen, str(lauf), lauf.kennung)
                if auslauffrist is None or not any(
                    (aktuell := aufnahme.get(p.pid)) and aktuell.start_tick == p.start_tick
                    and einstufungen.get((p.pid, p.start_tick)) != BEHALTEN
                    for p in registriert.values()
                ):
                    break
                rest = auslauffrist - monotonic()
                if rest <= 0:
                    break
            sleep(min(1, rest))

        with self._sperre:
            if lauf.kennung not in self._laeufe:
                return [], []
            registriert = self._laeufe[lauf.kennung]
            aufnahme, _ = self._lesen()
            auslaufend = {(pid, p.start_tick) for pid, p in aufnahme.items()}
            gruppen = {p.gruppe for p in registriert.values()
                       if (aktuell := aufnahme.get(p.pid)) and aktuell.start_tick == p.start_tick
                       and aktuell.gruppe == p.gruppe}
            einstufungen = self._einstufungen(aufnahme, gruppen, str(lauf), lauf.kennung)
            self._behalten.update(kennung for kennung, art in einstufungen.items() if art == BEHALTEN)
            abbruch = set()
            signalisiert = {}
            for gruppe in sorted(gruppen):
                if ziele := self._signalisieren(aufnahme, gruppe, lauf, signal.SIGTERM):
                    abbruch.add(gruppe)
                    signalisiert.update(ziele)
            for sig in (signal.SIGKILL, None):
                frist = monotonic() + 0.5
                while abbruch:
                    aufnahme, _ = self._lesen()
                    aktuell = self._einstufungen(aufnahme, abbruch, str(lauf), lauf.kennung)
                    einstufungen.update(aktuell)
                    self._behalten.update(kennung for kennung, art in aktuell.items() if art == BEHALTEN)
                    uebrig = {g for g in abbruch if any(
                        p.auftragslauf == lauf.kennung and not p.dienst
                        and aktuell.get((pid, p.start_tick)) != BEHALTEN
                        for pid, p in self._gruppenmitglieder(aufnahme, g).items()
                    )}
                    if not uebrig or monotonic() >= frist:
                        break
                    sleep(0.025)
                if abbruch and sig is not None:
                    for gruppe in uebrig:
                        signalisiert.update(self._signalisieren(aufnahme, gruppe, lauf, sig))
            aufnahme, _ = self._lesen()
            meldungen = [
                f"Monitor {kennung} – {beschreibung}"
                for kennung, beschreibung in self._monitore[lauf.kennung].items()
            ]
            for prozess in registriert.values():
                identitaet = prozess.pid, prozess.start_tick
                if einstufungen.get(identitaet) in {BEHALTEN, EGAL}:
                    continue
                mitglieder = self._gruppenmitglieder(aufnahme, prozess.gruppe)
                # Nur belegte und von selbst beendete Infrastruktur braucht kein EXIT=.
                if (prozess.gruppe not in abbruch
                        and identitaet in self._infrastruktur.get(lauf.kennung, ())
                        and identitaet not in auslaufend):
                    continue
                if any(not p.dienst and einstufungen.get((pid, p.start_tick)) != BEHALTEN
                       for pid, p in mitglieder.items()):
                    grund = "Prozessgruppe läuft"
                elif prozess.gruppe in abbruch:
                    log.info("%s, Prozessgruppe %d: Abbruch bestätigt", prozess.name, prozess.gruppe)
                    if auslauffrist is None:
                        continue
                    grund = "Prozessgruppe nach Wartezeit abgebrochen"
                elif self._exit_bestaetigt(prozess):
                    continue
                elif auslauffrist is not None and identitaet in auslaufend:
                    grund = "Prozess lief nach Wartezeit noch"
                else:
                    grund = "EXIT= fehlt"
                meldungen.append(f"{prozess.name} (PID {prozess.pid}, PGID {prozess.gruppe}) – {grund}")
            self._lauf_entfernen(lauf)
            if meldungen:
                log.info("%s: Hintergrundbefunde: %s", lauf, meldungen)
            noch_aktiv = {(pid, p.start_tick) for pid, p in aufnahme.items()}
            return meldungen, [p for identitaet, p in signalisiert.items()
                               if p is not None and identitaet not in noch_aktiv]


REGISTER = Hintergrundregister(logdatei=LOG_DATEI)
