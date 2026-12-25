"""
CWB - Code Workbench
Sicherheitsbaustein: Ordnergrenze, Git-Sicherungspunkte, Rollback,
Befehlsklassifizierung, Geheimnis-Sperrliste.

Reines Python, keine Oberflaeche. Direkt testbar ueber __main__.
"""

import logging
import os
import re
import shlex
import shutil
import subprocess
import sys
import time
import zipfile
from uuid import uuid4
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from pathlib import Path
from typing import Callable, Iterable

try:
    from .datenordner import datenordner
    from .pfade import (
        LOG_DATEI,
        einstellungen_lesen,
        freigaben_lesen,
        log_einrichten,
        projektwurzel,
        zusatzprojekte_lesen,
    )
except ImportError:
    from datenordner import datenordner
    from pfade import (
        LOG_DATEI,
        einstellungen_lesen,
        freigaben_lesen,
        log_einrichten,
        projektwurzel,
        zusatzprojekte_lesen,
    )

CWB_WURZEL = Path(__file__).resolve().parent.parent

log_einrichten()
log = logging.getLogger("cwb.sicherheit")


# ---------------------------------------------------------------------------
# Schutzschalter mit sicheren Rueckfallwerten
# ---------------------------------------------------------------------------

# Fehlt ein Schluessel, hat er keinen Wahrheitswert oder ist einstellungen.json
# nicht lesbar, gilt der sichere Wert - nie lautlos der unsichere.
SICHERE_STANDARDS = {
    "rueckfrage_bei_befehl": True,
    "auto_push_bei_sicherung": False,
    "ordnergrenze_streng": True,
    "sperrliste_auch_bei_befehlen": True,
    "internet_ohne_rueckfrage": False,
    "loeschen_ohne_rueckfrage": False,
    "installieren_ohne_rueckfrage": False,
}

# Wird von der Sitzung gesetzt und sagt einen Satz laut an.
LESEFEHLER_MELDER: Callable[[str], None] | None = None
_lesefehler_gemeldet = False


def schutz_werte() -> dict:
    """Liest einstellungen.json und liefert das Woerterbuch. Ist die Datei
    unlesbar oder kaputt, wird einmal laut angesagt und ins Log geschrieben."""
    global _lesefehler_gemeldet
    werte = einstellungen_lesen()
    if getattr(werte, "_lesefehler", False):
        if not _lesefehler_gemeldet:
            _lesefehler_gemeldet = True
            satz = ("Die Einstellungsdatei ist nicht lesbar. "
                    "Es gelten die sicheren Standardwerte.")
            log.error("einstellungen.json nicht lesbar - sichere Standardwerte gelten")
            melder = LESEFEHLER_MELDER
            if melder is not None:
                try:
                    melder(satz)
                except Exception as fehler:  # noqa: BLE001
                    log.error("Ansage zum Lesefehler gescheitert: %s", fehler)
    else:
        _lesefehler_gemeldet = False
    return werte


def schutzwert(name: str, werte: dict | None = None) -> bool:
    """Wert eines Schutzschalters; fehlt er oder ist er kein Wahrheitswert,
    gilt SICHERE_STANDARDS."""
    if werte is None:
        werte = schutz_werte()
    wert = werte.get(name)
    if isinstance(wert, bool):
        return wert
    return SICHERE_STANDARDS[name]



# ---------------------------------------------------------------------------
# Konfiguration
# ---------------------------------------------------------------------------

# Wo die Projekte liegen, steht nicht hier: es wird beim ersten Start
# erfragt und in einstellungen.json gemerkt (siehe pfade.py).

# Ordner, die nie als Projekt angeboten werden.
ORDNER_AUSSCHLUSS = {
    ".git", ".idea", ".vscode", "__pycache__", "node_modules",
    "venv", ".venv", "env", "dist", "build", ".pytest_cache",
}

# Dateien und Muster, die nie gelesen oder geschrieben werden duerfen.
GEHEIMNIS_MUSTER = [
    r"(^|[\\/])\.env($|\.|[\\/])",
    r"(^|[\\/])\.env\.[^\\/]+$",
    r"(^|[\\/])secrets?\.(json|ya?ml|txt|ini|cfg)$",
    r"(^|[\\/])credentials?\.(json|ya?ml|txt|ini|cfg)$",
    r"(^|[\\/])\.netrc$",
    r"(^|[\\/])\.npmrc$",
    r"(^|[\\/])\.pypirc$",
    r"(^|[\\/])id_(rsa|ed25519|ecdsa)($|\.)",
    r"(^|[\\/])\.ssh([\\/]|$)",
    r"(^|[\\/])\.aws([\\/]|$)",
    r"(^|[\\/])[^\\/]*token[^\\/]*\.(json|txt|ini|cfg)$",
    r"(^|[\\/])[^\\/]*passwo?r?t?[^\\/]*\.(json|txt|ini|cfg)$",
    r"\.(pem|key|pfx|p12|keystore|jks)$",
]
_GEHEIMNIS_REGEX = [re.compile(m, re.IGNORECASE) for m in GEHEIMNIS_MUSTER]

# Ordner ausserhalb des Projekts, in denen ohne Rueckfrage gelesen und
# geschrieben werden darf, stehen nicht mehr fest hier eingebaut: sie kommen
# aus der gepflegten Liste im Reiter "Freigaben" der Einstellungen
# (core/pfade.py, `freigaben_lesen`). Skill-Ordner, Claude-Temp-Ordner und
# cwb-werkzeuge sind dort nur noch Voreintraege und lassen sich entfernen;
# die Sperrliste fuer Zugangsdaten gilt in jeder Freigabe unveraendert weiter.

# Erzeugte Daten: taucht nie in Bilanz oder Bericht auf.
ERZEUGTE_ORDNER = {".stimmen", ".toene", ".ablage", ".cwb", "__pycache__"}


# Harte Ordnersperre. Wird in Ordnergrenze.pruefe vor allem anderen geprueft -
# auch vor den Freigaben aus einstellungen.json, damit ein dort eingetragener
# Ordner die Sperre nicht aushebelt. Zwei Arten:
#   mit_unterordnern=True   der Ordner samt allem darunter (Windows, Programme)
#   mit_unterordnern=False  nur der Ordner selbst und die Dateien direkt darin;
#                           seine Unterordner bleiben erlaubt.
# Der Ordner ueber dem CWB-Programmordner (unter Windows z.B. C:\Users\...\Desktop\start)
# ist von der zweiten Art: dort liegen die Projekte nebeneinander, die erlaubt
# bleiben muessen - gesperrt sind nur seine eigenen Dateien und sein eigenes
# Git-Repository (.git), denn der Ordner ist selbst ein Repository. Nichts ist
# fest auf einen Rechner eingetragen: Windows- und Programme-Ordner kommen aus
# der Umgebung, der start-Ordner aus der Lage von CWB.

@dataclass(frozen=True)
class Ordnersperre:
    name: str
    pfad: Path
    mit_unterordnern: bool

    def trifft(self, kandidat: Path) -> bool:
        """Wahr, wenn der (aufgeloeste) Pfad unter diese Sperre faellt."""
        if kandidat == self.pfad:
            return True
        if self.mit_unterordnern:
            try:
                kandidat.relative_to(self.pfad)
                return True
            except ValueError:
                return False
        # Nur der Ordner selbst: Dateien direkt darin und sein .git-Ordner.
        # Ein Unterordner (ein Projekt) ist erlaubt, eine Datei direkt im
        # Ordner nicht - das gilt auch fuer noch nicht vorhandene Ziele.
        if kandidat.parent == self.pfad and not kandidat.is_dir():
            return True
        git = self.pfad / ".git"
        if kandidat == git:
            return True
        try:
            kandidat.relative_to(git)
            return True
        except ValueError:
            return False


def _umgebungsordner(name: str) -> Path | None:
    wert = os.environ.get(name, "").strip()
    if not wert:
        return None
    try:
        return Path(wert).resolve()
    except (OSError, ValueError):
        return None


def gesperrte_ordner() -> list[Ordnersperre]:
    """Die Sperrliste, beim Anlegen einer Ordnergrenze einmal aufgebaut."""
    sperren: list[Ordnersperre] = []
    for name, variable in (
        ("Windows", "SystemRoot"),
        ("Programme", "ProgramFiles"),
        ("Programme (x86)", "ProgramFiles(x86)"),
    ):
        pfad = _umgebungsordner(variable)
        if pfad is not None:
            sperren.append(Ordnersperre(name, pfad, True))
    ueber_cwb = CWB_WURZEL.parent
    sperren.append(Ordnersperre(ueber_cwb.name or str(ueber_cwb), ueber_cwb, False))
    return sperren


class Stufe(Enum):
    """Wie ein Vorgang behandelt wird."""
    FREI = "frei"              # ohne Rueckfrage ausfuehren
    RUECKFRAGE = "rueckfrage"  # erst nach ausdruecklicher Zustimmung
    VERBOTEN = "verboten"      # nie ausfuehren


@dataclass
class Urteil:
    """Ergebnis einer Pruefung. Immer vorlesbar formuliert."""
    stufe: Stufe
    begruendung: str
    detail: str = ""
    # Ein Satz, den der Nutzer einmal hoeren soll, obwohl der Vorgang frei
    # ist - etwa beim ersten Zugriff ausserhalb des Projekts in einem Auftrag.
    # Leer, wenn nichts anzusagen ist.
    hinweis: str = ""

    @property
    def frei(self) -> bool:
        return self.stufe is Stufe.FREI

    @property
    def verboten(self) -> bool:
        return self.stufe is Stufe.VERBOTEN

    def ziel(self) -> str:
        """Der betroffene Pfad oder Befehl, immer vollstaendig."""
        return self.detail.strip()

    def ansage(self) -> str:
        """Vorlesbarer Satz. Nennt bei Rueckfrage und Ablehnung immer das Ziel."""
        if self.stufe is Stufe.FREI:
            return self.begruendung
        kopf = "Rueckfrage" if self.stufe is Stufe.RUECKFRAGE else "Abgelehnt"
        ziel = self.ziel()
        if ziel and ziel not in self.begruendung:
            return f"{kopf}: {self.begruendung}: {ziel}"
        return f"{kopf}: {self.begruendung}"


# Befehlsklassen. Reihenfolge zaehlt: verboten schlaegt Rueckfrage schlaegt frei.
BEFEHL_VERBOTEN = [
    (r"\bformat\s+[a-z]:", "Formatieren eines Laufwerks"),
    (r"\bdiskpart\b", "Diskpart-Aufruf"),
    (r"\bmkfs\b", "Dateisystem anlegen"),
    (r"\bshutdown\b|\brestart-computer\b", "Rechner herunterfahren oder neu starten"),
    (r"\bremove-item\b[^\n]*\b[a-z]:\\\s*(-recurse|$)", "Loeschen einer ganzen Laufwerkswurzel"),
    (r"\brm\s+-rf\s+/", "Rekursives Loeschen ab Wurzel"),
    (r"\breg\s+delete\b", "Loeschen in der Registrierung"),
    (r"\bcipher\s+/w", "Ueberschreiben freien Speicherplatzes"),
]

# Befehle, die Dateien schreiben, aendern oder loeschen. Nur im Nur-Lesen-Modus
# ausgewertet; dort fuehrt jeder Treffer zur harten Ablehnung.
BEFEHL_SCHREIBT = [
    (r"(^|[\s;|&(])(rm|del|erase|rmdir|rd|unlink|shred)\b", "Loeschen von Dateien"),
    (r"\bremove-item\b|\bclear-content\b", "Loeschen oder Leeren von Dateien"),
    (r"(^|[\s;|&(])(mv|cp|move|copy|xcopy|robocopy|ren|rename)\b", "Verschieben oder Kopieren"),
    (r"\bmove-item\b|\bcopy-item\b|\brename-item\b", "Verschieben oder Umbenennen"),
    (r"\bset-content\b|\badd-content\b|\bout-file\b|\bnew-item\b", "Schreiben in eine Datei"),
    (r"(^|[\s;|&(])(touch|tee|truncate|mkdir|md)\b", "Anlegen oder Ueberschreiben"),
    (r"(^|[\s;|&(])(sed|awk|perl)\b[^\n]*\s-i\b", "Datei an Ort und Stelle aendern"),
    (r">>?[^>]", "Umleitung in eine Datei"),
    (r"\bgit\s+(add|commit|rm|mv|apply|restore|revert|merge|rebase|stash|checkout|switch|reset|clean|push)\b",
     "Schreibender Git-Befehl"),
    (r"\bpip3?\s+(install|uninstall)\b", "Python-Paket installieren oder entfernen"),
    (r"\bnpm\s+(install|uninstall|update|ci)\b|\byarn\b|\bpnpm\b", "Node-Paket installieren"),
    (r"\bwinget\b|\bchoco\b|\bscoop\b", "Programminstallation"),
    (r"\bnew-itemproperty\b|\bset-itemproperty\b|\breg\s+add\b", "Aenderung in der Registrierung"),
    (r"\bcompress-archive\b|\bexpand-archive\b|\btar\s+[^\n]*-[a-z]*[xc]", "Archiv schreiben oder entpacken"),
]

# Werkzeuge, die im Nur-Lesen-Modus nie laufen duerfen.
SCHREIB_WERKZEUGE = {"Write", "Edit", "MultiEdit", "NotebookEdit"}

# Begruendungen, auf die core/sicherheit.py und die beiden Rueckfrage-
# Ausnahmen in den Einstellungen (Reiter Verhalten) sich gemeinsam beziehen -
# als Konstante, damit ein spaeterer Umbau des Wortlauts die Ausnahme nicht
# stillschweigend verfehlt.
GRUND_LOESCHEN = "Loeschen von Dateien"
GRUND_INTERNET = "Zugriff auf das Internet"
GRUND_INSTALLIEREN_PIP = "Python-Paket installieren oder entfernen"
GRUND_INSTALLIEREN_NODE = "Node-Paket installieren oder ausfuehren"
GRUND_INSTALLIEREN_PROGRAMM = "Programminstallation"

# Begruendungen, bei denen der Schalter "Installieren ohne Rueckfrage
# erlauben" (Einstellungen, Reiter Verhalten) greift - unabhaengig davon,
# ob das Ziel im Projektordner liegt.
GRUENDE_INSTALLIEREN = {
    GRUND_INSTALLIEREN_PIP,
    GRUND_INSTALLIEREN_NODE,
    GRUND_INSTALLIEREN_PROGRAMM,
}

BEFEHL_RUECKFRAGE = [
    (r"\bremove-item\b|\bdel\b|\berase\b|\brmdir\b|\brd\b|\brm\b", GRUND_LOESCHEN),
    (r"\bmove-item\b|\bmove\b|\bmv\b|\brename-item\b|\bren\b", "Verschieben oder Umbenennen"),
    (r"\bgit\b(?:\s+(?:-c\s+\S+|-C\s+\S+|-\S+))*\s+push\b", "Hochladen zu GitHub"),
    (r"(^|[\s;|&(])(scp|rsync|ssh|sftp)\b", "Datei- oder Fernzugriff übers Netz"),
    (r"\bgit\s+reset\s+--hard\b|\bgit\s+clean\b", "Verwerfen lokaler Aenderungen"),
    (r"\bgit\s+checkout\b|\bgit\s+switch\b", "Wechsel des Git-Standes"),
    (r"\bpip\s+(install|uninstall)\b|\bpip3\s+(install|uninstall)\b", GRUND_INSTALLIEREN_PIP),
    (r"\bnpm\s+(install|uninstall|update)\b|\bnpx\b|\byarn\b|\bpnpm\b", GRUND_INSTALLIEREN_NODE),
    (r"\bwinget\b|\bchoco\b|\bscoop\b", GRUND_INSTALLIEREN_PROGRAMM),
    (r"\bcurl\b|\bwget\b|\binvoke-webrequest\b|\biwr\b|\binvoke-restmethod\b", GRUND_INTERNET),
    (r"\bstart-process\b|\bstart\b\s+\S+\.(exe|msi|bat|cmd)", "Starten eines fremden Programms"),
    (r"\bset-executionpolicy\b", "Aenderung der Ausfuehrungsrichtlinie"),
    (r"\bschtasks\b|\bnew-scheduledtask\b", "Aufgabenplanung aendern"),
    (r"\bnetsh\b|\bnew-netfirewallrule\b", "Netzwerk- oder Firewalleinstellung aendern"),
]


# ---------------------------------------------------------------------------
# Ordnergrenze
# ---------------------------------------------------------------------------

class Ordnergrenze:
    """Haelt jeden Zugriff innerhalb des gewaehlten Projektordners."""

    def __init__(self, projekt: Path):
        self.projekt = Path(projekt).resolve()
        if not self.projekt.is_dir():
            raise NotADirectoryError(f"Projektordner nicht gefunden: {self.projekt}")
        self.sperren = gesperrte_ordner()
        # Projektfremde Ordner, die im laufenden Auftrag schon einmal gemeldet
        # wurden. Wird mit jedem Auftrag geleert (auftrag_beginnen) - der
        # Zugriff gilt nur fuer diesen Auftrag, nichts davon wird gespeichert.
        self._fremde_ordner: set[Path] = set()
        log.info("Ordnergrenze gesetzt auf %s, gesperrt: %s", self.projekt,
                 ", ".join(f"{s.name} ({s.pfad})" for s in self.sperren))

    def auftrag_beginnen(self) -> None:
        """Vergisst die im vorigen Auftrag gemeldeten fremden Ordner."""
        self._fremde_ordner.clear()

    def _sperre_treffer(self, pfad: Path) -> Ordnersperre | None:
        return next((s for s in self.sperren if s.trifft(pfad)), None)

    def _ist_geheimnis(self, pfad: Path) -> bool:
        text = str(pfad)
        return any(r.search(text) for r in _GEHEIMNIS_REGEX)

    def _freigabe_treffer(self, pfad: Path) -> str | None:
        """Name der Freigabe, in der der Pfad liegt, sonst None. Die Liste
        (Einstellungen, Reiter Freigaben) wird bei jeder Pruefung neu
        gelesen, damit Aenderungen dort sofort wirken, ohne Neustart.
        Zusatzprojekte bleiben gegeneinander isoliert - memory_hub und
        index/ brauchen hier keine Sonderrolle mehr, sie liegen als feste
        Unterordner innerhalb von CWB selbst. Die Geheimnis-Sperre in
        pruefe() wird vorher geprueft und gilt unveraendert weiter."""
        for eintrag in freigaben_lesen():
            try:
                basis = Path(eintrag["pfad"]).resolve()
            except (OSError, ValueError):
                continue
            try:
                pfad.relative_to(basis)
            except ValueError:
                continue
            return eintrag["name"]
        return None

    def pruefe(self, pfad: str | Path) -> Urteil:
        """Prueft einen Datei- oder Ordnerpfad gegen Grenze und Sperrliste."""
        try:
            kandidat = Path(pfad)
            if not kandidat.is_absolute():
                kandidat = self.projekt / kandidat
            # resolve() loest auch .. und Verknuepfungen auf
            kandidat = kandidat.resolve()
        except (OSError, ValueError) as fehler:
            log.error("Pfad nicht auswertbar, abgelehnt: %s (%s)", pfad, fehler)
            return Urteil(
                Stufe.VERBOTEN,
                f"Pfad ist nicht auswertbar: {pfad}",
                str(pfad),
            )

        # Harte Sperre zuerst - vor Sperrliste, Freigaben und Projektgrenze,
        # damit kein Eintrag in einstellungen.json sie aushebeln kann.
        sperre = self._sperre_treffer(kandidat)
        if sperre is not None:
            log.warning("Zugriff auf gesperrten Ordner %s abgelehnt: %s",
                        sperre.name, kandidat)
            return Urteil(
                Stufe.VERBOTEN,
                f"Ordner {sperre.name} ist gesperrt: {kandidat}",
                str(kandidat),
            )

        if self._ist_geheimnis(kandidat):
            log.warning("Zugriff auf Geheimnisdatei abgelehnt: %s", kandidat)
            return Urteil(
                Stufe.VERBOTEN,
                f"Datei steht auf der Sperrliste fuer Zugangsdaten: {kandidat}",
                str(kandidat),
            )

        freigabe = self._freigabe_treffer(kandidat)
        if freigabe:
            return Urteil(
                Stufe.FREI,
                f"Pfad liegt in der Freigabe {freigabe}",
                str(kandidat),
            )

        try:
            kandidat.relative_to(self.projekt)
        except ValueError:
            # Ausserhalb des Projekts und in keiner Freigabe: erlaubt, aber nur
            # fuer den laufenden Auftrag. Nichts wird in einstellungen.json
            # geschrieben - dauerhafte Freigaben gibt es nur von Hand ueber F12.
            # Beim ersten Zugriff auf diesen Ordner im Auftrag bekommt das
            # Urteil einen Hinweis, den die Oberflaeche ansagt und anzeigt;
            # jeder weitere Zugriff auf denselben Ordner bleibt still.
            ordner = kandidat if kandidat.is_dir() else kandidat.parent
            name = ordner.name or str(ordner)
            hinweis = ""
            if schutzwert("ordnergrenze_streng"):
                # Strenge Grenze: nur ein Ordner, den der Nutzer in diesem
                # Auftrag schon bestaetigt hat (ordner_erlauben), ist frei;
                # sonst wird VOR dem Zugriff zurueckgefragt.
                if ordner in self._fremde_ordner:
                    return Urteil(Stufe.FREI,
                                  f"Ordner {name} ist in diesem Auftrag bestätigt",
                                  str(kandidat))
                return Urteil(
                    Stufe.RUECKFRAGE,
                    f"Zugriff außerhalb des Projekts auf Ordner {name}",
                    str(kandidat),
                )
            if ordner not in self._fremde_ordner:
                self._fremde_ordner.add(ordner)
                hinweis = (
                    f"Zugriff außerhalb des Projekts auf Ordner {name}, "
                    "nur für diesen Auftrag."
                )
                log.warning(
                    "Pfad ausserhalb der Ordnergrenze, nur fuer diesen Auftrag erlaubt: "
                    "Projekt=%s, angefragter Pfad=%s, Ordner=%s",
                    self.projekt, kandidat, ordner,
                )
            return Urteil(
                Stufe.FREI,
                f"Pfad liegt außerhalb des Projekts, erlaubt nur für diesen Auftrag "
                f"(Ordner {name})",
                str(kandidat),
                hinweis,
            )

        return Urteil(Stufe.FREI, "Pfad liegt im Projekt", str(kandidat))

    def ordner_erlauben(self, pfad: str | Path) -> None:
        """Merkt den Ordner dieses Pfads fuer den laufenden Auftrag, nachdem
        der Nutzer die Rueckfrage bejaht hat. Wird nie gespeichert."""
        try:
            kandidat = Path(pfad).resolve()
        except (OSError, ValueError):
            return
        self._fremde_ordner.add(kandidat if kandidat.is_dir() else kandidat.parent)

    # -- Befehle: Geheimnisse und harmlose Liste ----------------------------

    @staticmethod
    def _tokens(befehl: str) -> list[str] | None:
        """Zerlegt einen Befehl in Woerter; Operatoren bleiben eigene Woerter.
        None, wenn er sich nicht sauber zerlegen laesst."""
        try:
            lexer = shlex.shlex(befehl, posix=True, punctuation_chars=True)
            lexer.whitespace_split = True
            return list(lexer)
        except ValueError:
            return None

    def befehl_nennt_geheimnis(self, befehl: str) -> str | None:
        """Nennt das erste Wort des Befehls, das auf der Sperrliste fuer
        Zugangsdaten steht (auch hinter Zuweisungen wie --datei=.env)."""
        woerter = self._tokens(befehl)
        if woerter is None:
            woerter = befehl.split()
        kandidaten: list[str] = []
        for wort in woerter:
            kandidaten.append(wort)
            # Zuweisungen und Zusaetze wie --datei=.env, @.env, host:.env
            kandidaten.extend(t for t in re.split(r"[=@:,]", wort) if t)
        for wort in kandidaten:
            wort = wort.strip("\"'")
            if wort and self._ist_geheimnis(Path("/" + wort)):
                return wort
        return None

    def _pfadwort_im_projekt(self, wort: str) -> bool:
        """Wahr, wenn ein Wort als Pfad gelesen im Projekt liegt (und kein
        Geheimnis ist). Relative Woerter gelten ab dem Projektordner."""
        if "$" in wort or "`" in wort:
            return False
        try:
            kandidat = Path(wort).expanduser()
            if not kandidat.is_absolute():
                kandidat = self.projekt / kandidat
            kandidat = kandidat.resolve()
            kandidat.relative_to(self.projekt)
        except (OSError, ValueError, RuntimeError):
            return False
        return not self._ist_geheimnis(kandidat) and self._sperre_treffer(kandidat) is None

    def ist_harmlos(self, befehl: str) -> bool:
        """Wahr, wenn der ganze Befehl aus der kurzen Liste harmloser Befehle
        besteht. Im Zweifel falsch (dann wird zurueckgefragt)."""
        if not befehl.strip() or "\n" in befehl or "\r" in befehl:
            return False
        woerter = self._tokens(befehl)
        if not woerter:
            return False
        teile: list[list[str]] = [[]]
        for wort in woerter:
            if set(wort) <= set("();<>|&"):
                if wort in ("|", "&&", "||", ";"):
                    teile.append([])
                    continue
                return False  # Umleitung, Hintergrund, Unterschale ...
            if "$" in wort or "`" in wort:
                return False
            teile[-1].append(wort)
        return all(teil and self._teil_harmlos(teil) for teil in teile)

    def _pfadworte_ok(self, args: list[str]) -> bool:
        # Worte ohne Pfadcharakter (Muster, Optionen) bleiben unberuehrt;
        # alles mit Schraegstrich, Tilde oder Aufstieg muss im Projekt liegen.
        for wort in args:
            if wort.startswith("-") and "/" not in wort:
                continue
            if wort.startswith(("/", "~")) or ".." in wort or "/" in wort:
                if not self._pfadwort_im_projekt(wort):
                    return False
            elif self._ist_geheimnis(Path("/" + wort)):
                return False
        return True

    def _teil_harmlos(self, w: list[str]) -> bool:
        name = Path(w[0]).name.lower()
        args = w[1:]
        if name in ("pwd", "date", "which", "echo"):
            if name == "date" and any(a in ("-s", "--set") or a.startswith("--set=") for a in args):
                return False
            return self._pfadworte_ok(args) if name == "which" else not any(
                self._ist_geheimnis(Path("/" + a)) for a in args)
        if name in ("ls", "tree", "wc", "head", "tail", "cat", "grep", "sort", "uniq"):
            if any(a in ("-o", "--output") or a.startswith("--output=") for a in args):
                return False
            if name == "tree" and "-o" in args:
                return False
            if name in ("grep", "head", "tail", "wc", "cat", "ls", "tree") and \
                    any(a.startswith("--") and a.split("=")[0] in ("--pre", "--exclude-from") for a in args):
                return False
            return self._pfadworte_ok(args)
        if name == "find":
            if any(a in ("-delete", "-exec", "-execdir", "-ok", "-okdir")
                   or a.startswith(("-fprint", "-fls")) for a in args):
                return False
            if not args or args[0].startswith("-"):
                return self._pfadworte_ok(args)
            return self._pfadworte_ok(args)
        if name == "sed":
            if "-n" not in args or any(a.startswith("-i") or a.startswith("--in-place") for a in args):
                return False
            rest = [a for a in args if not a.startswith("-")]
            if not rest or not re.fullmatch(r"\$?\d*(,\$?\d+)?p", rest[0]):
                return False
            return self._pfadworte_ok(rest[1:])
        if name == "git":
            if not args or args[0] not in ("status", "diff", "log", "show", "branch"):
                return False
            sub, opts = args[0], args[1:]
            if any(o.split("=")[0] in ("--output", "--ext-diff", "--textconv") for o in opts):
                return False
            if sub == "branch":
                erlaubt = {"-a", "-r", "-v", "-vv", "--list", "--show-current", "--all", "--remotes"}
                return all(o in erlaubt for o in opts)
            return self._pfadworte_ok(opts)
        return False

    def loeschziel_im_projekt(self, befehl: str) -> bool:
        """Wahr, nur wenn jedes erkennbare Ziel eines Loeschbefehls sicher
        innerhalb des Projektordners liegt. Bei jeder Unsicherheit -
        Platzhalter, Aufstieg per '..', ein Ziel ausserhalb - bleibt es bei
        der Rueckfrage, statt zu raten."""
        if re.search(r"\*|\.\.[\\/]|~", befehl):
            return False
        ziele = [t.strip("\"'") for t in befehl.split()[1:] if not t.startswith("-")]
        if not ziele:
            return False
        for ziel in ziele:
            try:
                kandidat = Path(ziel)
                if not kandidat.is_absolute():
                    kandidat = self.projekt / kandidat
                kandidat = kandidat.resolve()
                kandidat.relative_to(self.projekt)
            except (OSError, ValueError):
                return False
        return True

    def pruefe_befehl(self, befehl: str) -> Urteil:
        """Ordnet einen Shell-Befehl einer Stufe zu."""
        text = " ".join(befehl.lower().split())

        for muster, grund in BEFEHL_VERBOTEN:
            if re.search(muster, text):
                log.warning("Befehl verboten (%s): %s", grund, befehl)
                return Urteil(Stufe.VERBOTEN, grund, befehl)

        for muster, grund in BEFEHL_RUECKFRAGE:
            if re.search(muster, text):
                log.info("Befehl rueckfragepflichtig (%s): %s", grund, befehl)
                return Urteil(Stufe.RUECKFRAGE, grund, befehl)

        return Urteil(Stufe.FREI, "Befehl ist unkritisch", befehl)


def befehl_schreibt(befehl: str) -> str | None:
    """Nennt den Grund, wenn ein Befehl Dateien schreibt, aendert oder loescht.
    Sonst None. Wird nur im Nur-Lesen-Modus ausgewertet."""
    text = " ".join(befehl.lower().split())
    for muster, grund in BEFEHL_SCHREIBT:
        if re.search(muster, text):
            return grund
    return None


# ---------------------------------------------------------------------------
# Git-Sicherungspunkte
# ---------------------------------------------------------------------------

@dataclass
class Sicherungspunkt:
    """Ein Stand, auf den zurueckgerollt werden kann."""
    kennung: str
    zeitpunkt: datetime
    auftrag: str
    war_sauber: bool = False
    archiv: Path | None = None  # Rueckfall ohne git: Archivkopie des Projekts

    def ansage(self) -> str:
        uhr = self.zeitpunkt.strftime("%H:%M")
        art = " (Archivkopie)" if self.archiv else ""
        return f"Sicherungspunkt {uhr}{art}, Auftrag: {self.auftrag}"


class GitNetz:
    """Legt vor jedem Auftrag einen Sicherungspunkt an und rollt zurueck."""

    def __init__(self, projekt: Path, autor: str = "CWB <cwb@lokal>"):
        self.projekt = Path(projekt).resolve()
        self.autor = autor
        self.verfuegbar = shutil.which("git") is not None
        # Genauer Grund und Abhilfe des letzten Misserfolgs - fuer den Bericht.
        self.letzter_grund = ""
        if not self.verfuegbar and sys.platform != "win32":
            log.error("Git nicht gefunden - Sicherungspunkte nicht moeglich")

    # -- innere Hilfen ------------------------------------------------------

    @staticmethod
    def _vereinheitlicht(pfad: str) -> str:
        """Vergleichsform: nur Schraegstriche, kein Schlusszeichen, klein."""
        return pfad.replace("\\", "/").rstrip("/").lower()

    def _alte_sperre_entfernt(self) -> bool:
        """Loescht eine verwaiste index.lock, die aelter als 60 Sekunden ist."""
        sperre = self.projekt / ".git" / "index.lock"
        try:
            if not sperre.is_file():
                return False
            if time.time() - sperre.stat().st_mtime <= 60:
                return False
            sperre.unlink()
        except OSError as fehler:
            log.error("index.lock nicht entfernbar: %s", fehler)
            return False
        log.warning("Verwaiste index.lock entfernt: %s", sperre)
        return True

    def _git(self, *argumente: str, pruefen: bool = True,
             zeitgrenze: int = 30) -> subprocess.CompletedProcess:
        # Feste Kennung per -c: Repos ohne user.name/user.email (und ohne
        # globale Einstellung) konnten sonst nie einen Sicherungspunkt anlegen.
        befehl = ["git", "-C", str(self.projekt),
                  "-c", "user.name=CWB", "-c", "user.email=cwb@lokal",
                  *argumente]

        def lauf() -> subprocess.CompletedProcess:
            try:
                return subprocess.run(
                    befehl,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=zeitgrenze,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
            except (OSError, subprocess.SubprocessError) as fehler:
                log.error("Git-Aufruf gescheitert %s: %s", argumente, fehler)
                raise RuntimeError(f"Git-Aufruf gescheitert: {fehler}") from fehler

        ergebnis = lauf()
        if (
            ergebnis.returncode != 0
            and "index.lock" in (ergebnis.stderr or "")
            and self._alte_sperre_entfernt()
        ):
            ergebnis = lauf()

        if pruefen and ergebnis.returncode != 0:
            log.error("Git meldet Fehler %s: %s", argumente, ergebnis.stderr.strip())
            raise RuntimeError(ergebnis.stderr.strip() or "Git meldet einen Fehler")
        return ergebnis

    # -- oeffentliche Schnittstelle ----------------------------------------

    def wurzel_stimmt(self) -> bool:
        """True nur, wenn die Wurzel des Repositorys der Projektordner selbst ist."""
        if not self.verfuegbar:
            return False
        try:
            ergebnis = self._git("rev-parse", "--show-toplevel", pruefen=False)
        except RuntimeError:
            return False
        if ergebnis.returncode != 0:
            return False
        gemeldet = ergebnis.stdout.strip()
        if not gemeldet:
            return False
        return self._vereinheitlicht(gemeldet) == self._vereinheitlicht(str(self.projekt))

    def ist_repository(self) -> bool:
        if not self.verfuegbar:
            return False
        try:
            ergebnis = self._git("rev-parse", "--is-inside-work-tree", pruefen=False)
        except RuntimeError:
            return False
        if ergebnis.returncode != 0 or ergebnis.stdout.strip() != "true":
            return False
        return self.wurzel_stimmt()

    def einrichten(self) -> bool:
        """Legt ein Repository an, wenn noch keins da ist. Idempotent."""
        if not self.verfuegbar:
            return False
        if self.ist_repository():
            return True
        try:
            innen = self._git("rev-parse", "--is-inside-work-tree", pruefen=False)
            fremd = innen.returncode == 0 and innen.stdout.strip() == "true"
        except RuntimeError:
            fremd = False
        if fremd:
            log.info(
                "Projekt liegt in einem fremden Repository - eigenes wird angelegt: %s",
                self.projekt,
            )
        try:
            self._git("init")
            self._git("config", "user.name", "CWB")
            self._git("config", "user.email", "cwb@lokal")
            self._schreibe_ignoriere()
            self._git("add", "-A")
            self._git("commit", "-m", "CWB: Ausgangsstand", "--allow-empty")
            log.info("Repository angelegt in %s", self.projekt)
            return True
        except RuntimeError as fehler:
            log.error("Repository konnte nicht angelegt werden: %s", fehler)
            return False

    def _schreibe_ignoriere(self) -> None:
        datei = self.projekt / ".gitignore"
        eintraege = [
            "__pycache__/", "*.pyc", ".venv/", "venv/", "env/",
            "node_modules/", "dist/", "build/",
            ".env", ".env.*", "*.pem", "*.key", "*.pfx", "*.p12",
            "*.log",
        ]
        try:
            vorhanden = datei.read_text(encoding="utf-8").splitlines() if datei.exists() else []
            fehlend = [e for e in eintraege if e not in vorhanden]
            if fehlend:
                inhalt = "\n".join(vorhanden + fehlend).strip() + "\n"
                datei.write_text(inhalt, encoding="utf-8")
        except OSError as fehler:
            log.error("gitignore nicht schreibbar: %s", fehler)

    def hat_aenderungen(self) -> bool:
        if not self.ist_repository():
            return False
        try:
            ergebnis = self._git("status", "--porcelain")
        except RuntimeError:
            return False
        return bool(ergebnis.stdout.strip())

    # Grosse Projekte (Medien, Sicherungskopien) brauchen fuer add/commit weit
    # mehr als die 30 Sekunden normaler Git-Aufrufe.
    LANGE_ZEITGRENZE = 900

    def sicherungspunkt(self, auftrag: str) -> Sicherungspunkt | None:
        """Vor jedem Auftrag aufrufen. Gibt den Punkt zum Zurueckrollen zurueck.

        Scheitert git, greift eine Archivkopie des Projektordners als
        Rueckfall; `letzter_grund` nennt dann Grund und Abhilfe."""
        self.letzter_grund = ""
        kurz = " ".join(auftrag.split())[:120] or "ohne Beschreibung"
        grund = ""
        if not self.verfuegbar:
            if sys.platform == "win32":
                grund = "Git ist nicht installiert, es wird eine einfache Sicherungskopie angelegt."
            else:
                grund = "git ist nicht installiert (Abhilfe: sudo apt install git)"
        elif not self.ist_repository() and not self.einrichten():
            grund = ("Repository liess sich nicht anlegen, Einzelheiten in "
                     "cwb_fehler.log (Abhilfe: im Projektordner 'git init' von Hand pruefen)")
        else:
            try:
                war_sauber = not self.hat_aenderungen()
                if not war_sauber:
                    self._git("add", "-A", zeitgrenze=self.LANGE_ZEITGRENZE)
                    self._git("commit", "-m", f"CWB Sicherungspunkt: {kurz}",
                              zeitgrenze=self.LANGE_ZEITGRENZE)
                    if schutzwert("auto_push_bei_sicherung"):
                        self._push_im_hintergrund()
                    else:
                        log.info("Kein Push: auto_push_bei_sicherung ist aus")
                kennung = self._git("rev-parse", "HEAD").stdout.strip()
                punkt = Sicherungspunkt(kennung, datetime.now(), kurz, war_sauber)
                log.info("Sicherungspunkt %s | %s", kennung[:8], kurz)
                return punkt
            except RuntimeError as fehler:
                log.error("Sicherungspunkt gescheitert: %s", fehler)
                grund = f"git meldet: {fehler}"
                if "index.lock" in str(fehler):
                    grund += " (Abhilfe: laeuft noch ein git-Prozess? Sonst .git/index.lock loeschen)"
                elif "Zeit" in str(fehler) or "timed out" in str(fehler):
                    grund += " (Abhilfe: Projekt ist sehr gross, grosse Dateien in .gitignore aufnehmen)"
        return self._archiv_sicherung(kurz, grund)

    def _zip_sicherung(self, kurz: str, grund: str) -> Sicherungspunkt | None:
        """Windows-Rückfall ohne externe Programme, mit Projektordner im ZIP."""
        zeit = datetime.now()
        basis = (datenordner() / "sicherungen").resolve()
        ordner = basis / self.projekt.name
        ziel = ordner / f"{zeit:%Y-%m-%d_%H-%M-%S}_{uuid4().hex[:8]}.zip"
        teil = ziel.with_suffix(".teil")
        auslassen = {".cwb", ".git", "node_modules", "__pycache__", "venv", ".venv"}

        def aufnehmen(archiv, pfad):
            # scandir meldet auch unlesbare Unterordner. Keine Verweise auf
            # fremde Verzeichnisse oder auf frühere Sicherungen verfolgen.
            archiv.write(pfad, pfad.relative_to(self.projekt.parent))
            with os.scandir(pfad) as eintraege:
                for eintrag in eintraege:
                    quelle = Path(eintrag.path)
                    if (eintrag.name.casefold() in auslassen or eintrag.is_symlink()
                            or (hasattr(quelle, "is_junction") and quelle.is_junction())
                            or quelle == basis):
                        continue
                    if eintrag.is_dir(follow_symlinks=False):
                        aufnehmen(archiv, quelle)
                    elif eintrag.is_file(follow_symlinks=False):
                        archiv.write(quelle, quelle.relative_to(self.projekt.parent))

        log.info("%s", grund)
        try:
            if ordner.is_relative_to(self.projekt) and self.projekt.is_relative_to(basis):
                raise ValueError("Projekt liegt im Zielordner der Sicherung.")
            ordner.mkdir(parents=True, exist_ok=True)
            with zipfile.ZipFile(teil, "x", zipfile.ZIP_DEFLATED, strict_timestamps=False) as archiv:
                aufnehmen(archiv, self.projekt)
            teil.replace(ziel)
        except (OSError, ValueError, RuntimeError, zipfile.LargeZipFile) as fehler:
            self.letzter_grund = f"Sicherungskopie fehlgeschlagen: {fehler}"
            log.error("%s", self.letzter_grund)
            try:
                teil.unlink(missing_ok=True)
            except OSError:
                log.warning("Unvollständige Sicherung nicht löschbar: %s", teil)
            return None
        log.info("Sicherungskopie angelegt: %s", ziel)
        return Sicherungspunkt(f"archiv:{ziel}", zeit, kurz, False, archiv=ziel)

    def _archiv_sicherung(self, kurz: str, git_grund: str) -> Sicherungspunkt | None:
        """Windows nutzt ZIP im Datenordner, Linux tar.zst unter ~/sicherungen."""
        if sys.platform == "win32":
            return self._zip_sicherung(kurz, git_grund)
        ziel_ordner = Path.home() / "sicherungen" / self.projekt.name
        zeit = datetime.now()
        ziel = ziel_ordner / f"{zeit:%Y-%m-%d_%H-%M-%S}.tar.zst"
        if shutil.which("tar") is None or shutil.which("zstd") is None:
            self.letzter_grund = (f"{git_grund}; Rueckfall unmoeglich, tar oder zstd fehlt "
                                  "(Abhilfe: sudo apt install tar zstd)")
            log.error("Sicherungspunkt unmoeglich: %s", self.letzter_grund)
            return None
        try:
            ziel_ordner.mkdir(parents=True, exist_ok=True)
            ausschluss = [f"--exclude={n}" for n in
                          (".git", "node_modules", "__pycache__", "venv", ".venv")]
            ergebnis = subprocess.run(
                ["tar", "--zstd", "-cf", str(ziel), *ausschluss,
                 "-C", str(self.projekt.parent), self.projekt.name],
                capture_output=True, text=True, errors="replace",
                timeout=self.LANGE_ZEITGRENZE)
        except (OSError, subprocess.SubprocessError) as fehler:
            ergebnis = None
            meldung = str(fehler)
        else:
            meldung = (ergebnis.stderr or "").strip()
        # tar-Rueckgabe 1 = "Datei beim Lesen geaendert": Archiv ist brauchbar.
        if ergebnis is None or ergebnis.returncode > 1 or not ziel.is_file():
            self.letzter_grund = (f"{git_grund}; auch die Archivkopie scheiterte: {meldung} "
                                  f"(Abhilfe: Platz in {ziel_ordner} pruefen, df -h)")
            log.error("Sicherungspunkt unmoeglich: %s", self.letzter_grund)
            return None
        log.warning("Sicherungspunkt ohne git als Archiv: %s (%s)", ziel, git_grund)
        return Sicherungspunkt(f"archiv:{ziel}", zeit, kurz, False, archiv=ziel)

    @staticmethod
    def archiv_wiederherstellen(archiv: Path, ziel: Path) -> None:
        """Entpackt eine Archivkopie in einen leeren Ordner (Test, Notfall)."""
        Path(ziel).mkdir(parents=True, exist_ok=True)
        if archiv.suffix.lower() == ".zip":
            with zipfile.ZipFile(archiv) as kopie:
                kopie.extractall(ziel)
            return
        subprocess.run(["tar", "--zstd", "-xf", str(archiv), "-C", str(ziel)],
                       check=True, capture_output=True, timeout=GitNetz.LANGE_ZEITGRENZE)

    def _push_im_hintergrund(self) -> None:
        """Push darf den Auftrag nicht aufhalten (Netz kann 30 s haengen)."""
        import threading
        threading.Thread(target=self._push_versuchen, daemon=True).start()

    def _push_versuchen(self) -> None:
        """Nach einem Sicherungspunkt-Commit: still zum konfigurierten Remote pushen.

        Kein Remote, kein Netzwerk oder ein Konflikt duerfen den Auftrag nicht
        unterbrechen - jeder Fehlschlag landet nur im Log.
        """
        if not schutzwert("auto_push_bei_sicherung"):
            return
        try:
            fern = self._git("remote", pruefen=False)
        except RuntimeError as fehler:
            log.error("Push uebersprungen, Fernabfrage gescheitert: %s", fehler)
            return
        if not fern.stdout.strip():
            return
        try:
            ergebnis = self._git("push", pruefen=False)
        except RuntimeError as fehler:
            log.error("Push nach Sicherungspunkt gescheitert: %s", fehler)
            return
        if ergebnis.returncode != 0:
            log.error("Push nach Sicherungspunkt gescheitert: %s", ergebnis.stderr.strip())
        else:
            log.info("Push nach Sicherungspunkt erfolgreich")

    def geaenderte_dateien(self, punkt: Sicherungspunkt) -> list[str]:
        """Was sich seit dem Sicherungspunkt geaendert hat - fuer die Ansage."""
        if punkt.archiv and punkt.archiv.suffix == ".zip":
            return []
        if not self.ist_repository():
            return []
        try:
            verfolgt = self._git("diff", "--name-only", punkt.kennung).stdout.split("\n")
            neu = self._git("ls-files", "--others", "--exclude-standard").stdout.split("\n")
        except RuntimeError as fehler:
            log.error("Aenderungsliste gescheitert: %s", fehler)
            return []
        alle = {d.strip() for d in verfolgt + neu if d.strip()}
        return sorted(d for d in alle if not self._ist_erzeugt(d))

    @staticmethod
    def _ist_erzeugt(pfad: str) -> bool:
        """Wahr, wenn der Pfad in einem Ordner mit erzeugten Daten liegt."""
        teile = pfad.replace("\\", "/").split("/")
        return any(t in ERZEUGTE_ORDNER for t in teile)

    def _auftragsaenderungen(self, punkt: Sicherungspunkt) -> list[str]:
        # Index und Arbeitsbaum getrennt prüfen, auch wenn ihre Änderungen
        # einander im kombinierten Diff aufheben.
        index = self._git("diff", "--cached", "--no-renames", "--name-only",
                          "-z", punkt.kennung, "--").stdout
        arbeitsbaum = self._git("diff", "--no-renames", "--name-only", "-z", "--").stdout
        neu = self._git("ls-files", "--others", "--exclude-standard", "-z").stdout
        pfade = set(index.split("\0") + arbeitsbaum.split("\0") + neu.split("\0"))
        return sorted(pfad for pfad in pfade if pfad and pfad != "wissen/landkarte.md")

    def auftrag_zurueckbauen(self, punkt: Sicherungspunkt) -> bool:
        """Stellt nur Änderungen seit dem Sicherungspunkt pfadweise wieder her."""
        if punkt.archiv and punkt.archiv.suffix == ".zip":
            log.warning("Kein automatischer Rückbau mit ZIP-Kopie: %s", punkt.archiv)
            return False
        if self._git("rev-parse", "HEAD").stdout.strip() != punkt.kennung:
            log.error("Rückbau angehalten: HEAD hat sich seit dem Sicherungspunkt geändert")
            return False
        for pfad in self._auftragsaenderungen(punkt):
            pfadangabe = f":(top,literal){pfad}"
            im_punkt = self._git("--literal-pathspecs", "ls-tree", "--full-tree", "-z", punkt.kennung,
                                 "--", pfad).stdout
            im_index = self._git("ls-files", "-z", "--", pfadangabe).stdout
            if im_punkt or im_index:
                self._git("restore", f"--source={punkt.kennung}", "--staged",
                          "--worktree", "--", pfadangabe)
            else:
                self._git("clean", "-f", "--", pfadangabe)
        return not self._auftragsaenderungen(punkt)

    def zuruecksetzen(self, punkt: Sicherungspunkt) -> Urteil:
        """Stellt den Stand des Sicherungspunkts wieder her.

        `git clean` ist reine Aufraeumarbeit nach dem eigentlichen Rollback
        (`git reset --hard`, versionierte Dateien). Scheitert `clean` an
        einem einzelnen Pfad (z.B. gesperrt von einem anderen Prozess), war
        der Rollback selbst trotzdem erfolgreich - das darf nicht als
        gescheitert gemeldet werden, nur der betroffene Pfad wird genannt."""
        if punkt.archiv:
            if punkt.archiv.suffix.lower() == ".zip":
                return Urteil(Stufe.VERBOTEN, f"Sicherungskopie {punkt.archiv} im Explorer "
                              "über „Alle extrahieren“ in einen leeren Ordner entpacken.")
            return Urteil(Stufe.VERBOTEN,
                          f"Nur eine Archivkopie vorhanden: {punkt.archiv}. "
                          "Zum Zurueckholen in einen leeren Ordner entpacken: "
                          "tar --zstd -xf <Datei> -C <Ordner>")
        if not self.ist_repository():
            return Urteil(Stufe.VERBOTEN, "Kein Repository vorhanden")
        try:
            self._git("reset", "--hard", punkt.kennung)
        except RuntimeError as fehler:
            log.error("Rollback gescheitert: %s", fehler)
            return Urteil(Stufe.VERBOTEN, f"Zuruecksetzen gescheitert: {fehler}")
        log.info("Zurueckgesetzt auf %s", punkt.kennung[:8])
        ergebnis = self._git("clean", "-fd", pruefen=False)
        if ergebnis.returncode != 0:
            meldung = ergebnis.stderr.strip() or "unbekannter Grund"
            log.warning("Aufraeumen nach Rollback unvollstaendig: %s", meldung)
            return Urteil(
                Stufe.FREI,
                f"Stand wiederhergestellt: {punkt.ansage()}. Nicht aufgeraeumt: {meldung}",
            )
        return Urteil(Stufe.FREI, f"Stand wiederhergestellt: {punkt.ansage()}")


# ---------------------------------------------------------------------------
# Projektverwaltung
# ---------------------------------------------------------------------------

@dataclass
class Projekt:
    name: str
    pfad: Path
    unter_git: bool = False

    def ansage(self) -> str:
        stand = "mit Sicherungsnetz" if self.unter_git else "ohne Sicherungsnetz"
        return f"{self.name}, {stand}"


def projekte_finden(wurzel: Path | None = None) -> list[Projekt]:
    """Liest die Auswahlliste fuer den Startdialog.

    Ergebnis: alle Unterordner der Projektwurzel plus alle Zusatzprojekte
    (Reiter "Projekte" der Einstellungen). Zusatzprojekte ergaenzen die
    Ordner nur, sie ersetzen sie nicht. Ohne Dubletten: gleicher Name (ohne
    Beachtung der Gross-/Kleinschreibung) oder gleicher Pfad erscheint einmal;
    ein Zusatzprojekt mit dem Namen eines Ordners behaelt seinen Pfad."""
    gefunden: list[Projekt] = []
    standardliste = wurzel is None

    if wurzel is None:
        wurzel = projektwurzel()

    if wurzel is None:
        log.info("Keine Projektwurzel eingestellt")
    elif not Path(wurzel).is_dir():
        log.error("Projektwurzel nicht gefunden: %s", wurzel)
    else:
        wurzel = Path(wurzel)
        try:
            for eintrag in sorted(wurzel.iterdir(), key=lambda p: p.name.lower()):
                if not eintrag.is_dir():
                    continue
                if eintrag.name in ORDNER_AUSSCHLUSS or eintrag.name.startswith("."):
                    continue
                gefunden.append(
                    Projekt(eintrag.name, eintrag.resolve(), (eintrag / ".git").is_dir())
                )
        except OSError as fehler:
            log.error("Projektliste nicht lesbar: %s", fehler)

    anzahl_ordner = len(gefunden)
    anzahl_zusatz = 0
    for zusatz in zusatzprojekte_lesen():
        pfad = Path(zusatz["pfad"])
        if not pfad.is_dir():
            log.warning("Zusatzprojekt nicht gefunden: %s (%s)", zusatz["name"], pfad)
            continue
        pfad = pfad.resolve()
        neu = Projekt(zusatz["name"], pfad, (pfad / ".git").is_dir())
        gleicher_name = next(
            (i for i, p in enumerate(gefunden) if p.name.casefold() == neu.name.casefold()),
            None,
        )
        if gleicher_name is not None:
            gefunden[gleicher_name] = neu
        elif any(p.pfad == pfad for p in gefunden):
            continue
        else:
            gefunden.append(neu)
        anzahl_zusatz += 1

    # Bei einer eigenen Projektwurzel bleibt die installierte Chat-Kopie
    # über denselben Namen wie in der Eingangsordner-Zuordnung erreichbar.
    if standardliste and sys.platform == "linux":
        chat = CWB_WURZEL.parent / "cwb_chat"
        if (chat / "core" / "fenster.py").is_file():
            ziel = chat.resolve()
            if not any(p.name.casefold() == "cwb_chat" or p.pfad == ziel for p in gefunden):
                gefunden.append(Projekt("cwb_chat", ziel, (chat / ".git").is_dir()))

    log.info("%d Projektordner, %d Zusatzprojekte (Wurzel: %s)",
             anzahl_ordner, anzahl_zusatz, wurzel)
    return gefunden


# ---------------------------------------------------------------------------
# Wache: fasst alles zu einem Objekt zusammen
# ---------------------------------------------------------------------------

@dataclass
class Wache:
    """Ein Projekt, seine Grenze und sein Sicherungsnetz."""
    projekt: Projekt
    grenze: Ordnergrenze = field(init=False)
    netz: GitNetz = field(init=False)
    letzter_punkt: Sicherungspunkt | None = field(default=None, init=False)
    nur_lesen: bool = field(default=False, init=False)

    def __post_init__(self):
        self.grenze = Ordnergrenze(self.projekt.pfad)
        self.netz = GitNetz(self.projekt.pfad)

    @classmethod
    def oeffnen(cls, projekt: Projekt, git_anlegen: bool = True) -> "Wache":
        wache = cls(projekt)
        if git_anlegen:
            wache.projekt.unter_git = wache.netz.einrichten()
        return wache

    def auftrag_beginnen(self, auftrag: str) -> Sicherungspunkt | None:
        # Die im vorigen Auftrag gemeldeten fremden Ordner gelten nicht weiter.
        self.grenze.auftrag_beginnen()
        self.letzter_punkt = self.netz.sicherungspunkt(auftrag)
        return self.letzter_punkt

    def auftrag_bilanz(self) -> list[str]:
        if self.letzter_punkt is None:
            return []
        return self.netz.geaenderte_dateien(self.letzter_punkt)

    def rueckgaengig(self) -> Urteil:
        if self.letzter_punkt is None:
            return Urteil(Stufe.VERBOTEN, "Kein Sicherungspunkt aus diesem Auftrag vorhanden")
        return self.netz.zuruecksetzen(self.letzter_punkt)

    # -- Nur-Lesen-Modus ----------------------------------------------------

    def nur_lesen_setzen(self, an: bool) -> str:
        """Schaltet den Nur-Lesen-Modus und gibt den Ansagesatz zurueck."""
        self.nur_lesen = bool(an)
        log.info("Nur-Lesen-Modus %s", "ein" if self.nur_lesen else "aus")
        if self.nur_lesen:
            return "Nur lesen ist an. Es wird nichts geschrieben und nichts geloescht."
        return "Nur lesen ist aus. Schreiben ist wieder erlaubt."

    def darf_werkzeug(self, name: str) -> Urteil:
        """Prueft ein Werkzeug nach Namen. Im Nur-Lesen-Modus sind alle
        schreibenden Werkzeuge hart gesperrt."""
        if self.nur_lesen and name in SCHREIB_WERKZEUGE:
            log.warning("Nur-Lesen-Modus: Werkzeug %s abgelehnt", name)
            return Urteil(
                Stufe.VERBOTEN,
                f"Nur lesen ist an, {name} ist gesperrt",
                name,
            )
        return Urteil(Stufe.FREI, "Werkzeug ist erlaubt", name)

    def darf_pfad(self, pfad: str | Path) -> Urteil:
        return self.grenze.pruefe(pfad)

    def darf_befehl(self, befehl: str) -> Urteil:
        if self.nur_lesen:
            grund = befehl_schreibt(befehl)
            if grund:
                log.warning("Nur-Lesen-Modus: Befehl abgelehnt (%s): %s", grund, befehl)
                return Urteil(Stufe.VERBOTEN, f"Nur lesen ist an, {grund} ist gesperrt", befehl)

        urteil = self.grenze.pruefe_befehl(befehl)
        if urteil.verboten:
            return urteil

        werte = schutz_werte()

        # Zugangsdaten in Befehlen: immer verboten, auch bei #RUN#.
        if schutzwert("sperrliste_auch_bei_befehlen", werte):
            wort = self.grenze.befehl_nennt_geheimnis(befehl)
            if wort:
                log.warning("Befehl nennt Zugangsdaten (%s), abgelehnt: %s", wort, befehl)
                return Urteil(Stufe.VERBOTEN,
                              "Befehl nennt eine Datei mit Zugangsdaten", befehl)

        # Schalter "rueckfrage_bei_befehl" (ab Werk an): steht er auf aus,
        # entfaellt die Rueckfrage fuer JEDEN rueckfragepflichtigen Befehl -
        # BEFEHL_VERBOTEN und die Sperrliste oben bleiben davon unberuehrt.
        if not schutzwert("rueckfrage_bei_befehl", werte):
            if urteil.stufe is Stufe.RUECKFRAGE:
                log.info(
                    "Rueckfrage bei Befehlen ausgeschaltet, direkt ausgefuehrt (%s): %s",
                    urteil.begruendung, befehl,
                )
                return Urteil(Stufe.FREI, "Rueckfrage bei Befehlen ausgeschaltet", befehl)
            return urteil

        if urteil.stufe is Stufe.FREI:
            if self.grenze.ist_harmlos(befehl):
                return Urteil(Stufe.FREI, "Befehl steht auf der Liste harmloser Befehle", befehl)
            log.info("Befehl nicht auf der harmlosen Liste, Rueckfrage: %s", befehl)
            return Urteil(Stufe.RUECKFRAGE, "Befehl steht nicht auf der Liste harmloser Befehle", befehl)

        # Einzelausnahmen; Push und Fernzugriff fragen immer.
        if urteil.begruendung == GRUND_INTERNET and schutzwert("internet_ohne_rueckfrage", werte):
            log.info("Internetzugriff ohne Rueckfrage erlaubt: %s", befehl)
            return Urteil(Stufe.FREI, "Internetzugriff ohne Rueckfrage erlaubt", befehl)

        if (
            urteil.begruendung == GRUND_LOESCHEN
            and schutzwert("loeschen_ohne_rueckfrage", werte)
            and self.grenze.loeschziel_im_projekt(befehl)
        ):
            log.info("Loeschen ohne Rueckfrage erlaubt (Projektordner): %s", befehl)
            return Urteil(Stufe.FREI, "Loeschen ohne Rueckfrage erlaubt (Projektordner)", befehl)

        if (
            urteil.begruendung in GRUENDE_INSTALLIEREN
            and schutzwert("installieren_ohne_rueckfrage", werte)
        ):
            log.info("Installation ohne Rueckfrage erlaubt: %s", befehl)
            return Urteil(Stufe.FREI, "Installation ohne Rueckfrage erlaubt", befehl)

        return urteil

    def internet_frei(self) -> bool:
        """Wahr, wenn der Schalter 'Internetzugriff ohne Rueckfrage erlauben'
        an ist (Einstellungen, Reiter Verhalten). Fuer Werkzeuge wie
        WebFetch und WebSearch, die keinen Shell-Befehl durchlaufen."""
        return schutzwert("internet_ohne_rueckfrage")


# ---------------------------------------------------------------------------
# Selbsttest
# ---------------------------------------------------------------------------

def _selbsttest() -> None:
    print("CWB Sicherheitsbaustein - Selbsttest\n")

    wurzel = projektwurzel()
    projekte = projekte_finden()
    if not projekte:
        print(f"Keine Projekte unter {wurzel or '(nicht eingestellt)'} gefunden.")
    else:
        print(f"{len(projekte)} Projekte gefunden:")
        for p in projekte:
            print("  -", p.ansage())

    print("\nBefehlspruefung:")
    grenze_test = Ordnergrenze(wurzel) if wurzel and wurzel.is_dir() else None
    beispiele = [
        "python test.py",
        "git status",
        "Remove-Item alt.txt",
        "pip install requests",
        "git push origin main",
        "format c:",
    ]
    if grenze_test:
        for befehl in beispiele:
            urteil = grenze_test.pruefe_befehl(befehl)
            print(f"  {befehl:32} -> {urteil.ansage()}")

        print("\nPfadpruefung:")
        pfade = ["unterordner/datei.py", r"..\anderes_projekt\x.py", ".env"]
        freigaben_beispiel = freigaben_lesen()
        if freigaben_beispiel:
            pfade.append(str(Path(freigaben_beispiel[0]["pfad"]) / "SKILL.md"))
        for pfad in pfade:
            urteil = grenze_test.pruefe(pfad)
            print(f"  {pfad:32} -> {urteil.ansage()}")

    print(f"\nLogdatei: {LOG_DATEI}")


if __name__ == "__main__":
    try:
        _selbsttest()
    except Exception as fehler:  # noqa: BLE001
        log.exception("Selbsttest abgebrochen: %s", fehler)
        print(f"Selbsttest abgebrochen: {fehler}")
