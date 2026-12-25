"""Verwaltete Projektaktionen für Modellausführer."""

import json
import logging
import os
import re
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from uuid import uuid4

if __package__:
    from . import auftragswerkzeuge as aw, bauer_extern, fremdbauer_anzeige, pfade
else:
    import auftragswerkzeuge as aw
    import bauer_extern
    import fremdbauer_anzeige
    import pfade

log = logging.getLogger("cwb.werkzeugbruecke")

NAME = r"[a-z][a-z0-9_]{0,47}"
MARKER = re.compile(rf"AKTION: ({NAME})")
ARTEN = {"bauen", "testen", "geraet"}
GERAETE = {"apk_installieren", "dienst_neustart", "dienstneustart"}
MAX_RUNDEN = 8
ZEITGRENZE = 900


@dataclass(frozen=True)
class Aktion:
    name: str
    befehl: tuple[str, ...]
    art: str
    mindestvertrauen: str
    modelle: dict[str, str]

    @property
    def freigabepflichtig(self):
        return self.art == "geraet" or self.name in GERAETE


def laden(projekt: Path) -> dict[str, Aktion]:
    if not isinstance(projekt, (str, Path)):
        return {}
    datei = Path(pfade.EINSTELLUNGEN_DATEI).with_name("werkzeugbruecke.json")
    try:
        projekt = Path(projekt).resolve()
        if datei.resolve().is_relative_to(projekt):
            return {}
        daten = json.loads(datei.read_text(encoding="utf-8"))
        eintraege = daten.get(str(projekt), {})
        aktionen = {}
        for name, eintrag in eintraege.items():
            befehl = eintrag["befehl"]
            art = eintrag["art"]
            stufe = eintrag.get("mindestvertrauen", "eng")
            modelle = eintrag.get("modelle", {})
            if (not re.fullmatch(NAME, name) or not isinstance(befehl, list) or not befehl
                    or any(not isinstance(teil, str) or not teil or "\0" in teil for teil in befehl)
                    or not Path(befehl[0]).is_absolute() or art not in ARTEN
                    or stufe not in aw.STUFEN or not isinstance(modelle, dict)
                    or any(wert not in aw.STUFEN for wert in modelle.values())):
                raise ValueError
            aktionen[name] = Aktion(name, tuple(befehl), art, stufe,
                                    {modell.casefold(): wert for modell, wert in modelle.items()})
        return aktionen
    except FileNotFoundError:
        return {}
    except (OSError, ValueError, AttributeError, KeyError, TypeError, RuntimeError):
        log.warning("Werkzeug-Brücke: Projektkonfiguration ungültig oder nicht lesbar.")
        return {}


def hinweis(aktionen: dict[str, Aktion]) -> str:
    if not aktionen:
        return ""
    return ("\n\n[CWB Werkzeug-Brücke]\nVerfügbare Aktionsnamen: "
            + ", ".join(sorted(aktionen))
            + ". Fordere jeweils eine Aktion am Ende deiner Antwort mit genau einer eigenen "
              "Zeile im Format AKTION: <name> an. Warte auf das CWB-Ergebnis und arbeite "
              "danach weiter. Geräteaktionen brauchen des Nutzers Freigabe.")


def anforderung(antwort: str) -> str | None:
    zeilen = antwort.rstrip().splitlines()
    if not zeilen:
        return None
    treffer = MARKER.fullmatch(zeilen[-1])
    if treffer and sum(bool(MARKER.fullmatch(zeile)) for zeile in zeilen) == 1:
        return treffer[1]
    return None


def ablehnung(aktion, zettel: aw.Werkzeugzettel, modell: str, nur_lesen: bool) -> str:
    if nur_lesen or not zettel.erlaubt(aw.BAUEN):
        return "Werkzeugzettel oder Nur-Lesen-Modus sperrt die Aktion."
    if aktion is None:
        return "Aktion ist für dieses Projekt nicht eingerichtet."
    mindest = aktion.modelle.get(modell.casefold(), aktion.mindestvertrauen)
    if aw.STUFEN.index(zettel.vertrauen) < aw.STUFEN.index(mindest):
        return f"Vertrauensstufe {mindest} erforderlich."
    if sys.platform != "linux":
        return "Werkzeug-Brücke benötigt systemd unter Linux."
    return ""


def logende(ausgabe: str, geheimnisse=()) -> str:
    for geheimnis in sorted(set(geheimnisse), key=len, reverse=True):
        if geheimnis:
            ausgabe = ausgabe.replace(geheimnis, "[Schlüssel entfernt]")
    sauber = fremdbauer_anzeige.schwaerzen(ausgabe)
    return "\n".join("| " + zeile for zeile in sauber[-4000:].splitlines()[-25:])


def starten(projekt: Path, aktion: Aktion, abgebrochen, *,
            starter=subprocess.Popen, stoppen=subprocess.run) -> tuple[str, str]:
    if abgebrochen():
        return "abgebrochen", ""
    if sys.platform != "linux":
        return "abgelehnt", "Projektaktionen benötigen Linux."
    unit = f"cwb-aktion-{uuid4().hex}.service"
    projekt = Path(projekt).resolve()
    # Der User-Manager erbt seine eigene Umgebung. Der gestartete Befehl erhält
    # eine explizite Umgebung ohne CWB-Zugangsdaten.
    umgebung = {"HOME": str(Path.home()), "PATH": "/usr/local/bin:/usr/bin:/bin",
                "LANG": "C.UTF-8"}
    sitzungsbus = {
        name: os.environ[name] for name in ("XDG_RUNTIME_DIR", "DBUS_SESSION_BUS_ADDRESS")
        if name in os.environ
    }
    systemd_umgebung = {**umgebung, **sitzungsbus}
    if aktion.freigabepflichtig:
        umgebung.update(sitzungsbus)
    schutz = [] if aktion.freigabepflichtig else ["--property=NoNewPrivileges=yes"]
    befehl = ["/usr/bin/systemd-run", "--user", "--pipe", "--wait", "--quiet",
              "--expand-environment=no",
              "--collect", f"--unit={unit}", f"--working-directory={projekt}",
              f"--property=RuntimeMaxSec={ZEITGRENZE}s", "--property=TimeoutStopSec=5s",
              *schutz, "--", "/usr/bin/env", "-i",
              *(f"{name}={wert}" for name, wert in umgebung.items()), *aktion.befehl]
    try:
        with starter(befehl, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                     stderr=subprocess.STDOUT, text=True, encoding="utf-8",
                     errors="replace", env=systemd_umgebung) as prozess:
            frist = time.monotonic() + ZEITGRENZE + 10
            while not abgebrochen() and time.monotonic() < frist:
                try:
                    ausgabe, _ = prozess.communicate(timeout=0.25)
                    geheimnisse = [wert for name, wert in os.environ.items()
                                   if re.search(r"TOKEN|KEY|SECRET|PASSWORD", name, re.I)]
                    try:
                        geheimnisse.append(bauer_extern._schluessel_lesen(
                            bauer_extern.SCHLUESSELDATEI))
                    except ValueError:
                        pass
                    return str(prozess.returncode), logende(ausgabe, geheimnisse)
                except subprocess.TimeoutExpired:
                    continue
            try:
                stoppen(["/usr/bin/systemctl", "--user", "stop", unit], timeout=8,
                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True,
                        env=systemd_umgebung)
            finally:
                prozess.kill()
            return ("abgebrochen" if abgebrochen() else "Zeitgrenze"), ""
    except (OSError, subprocess.SubprocessError, ValueError) as fehler:
        log.warning("Werkzeug-Brücke: Systemdienst fehlgeschlagen (%s).", type(fehler).__name__)
        return "Systemdienst fehlgeschlagen", ""


def ergebnis(name: str, modell: str, nummer, exitcode: str, ende: str = "") -> str:
    kopf = f"Werkzeug-Brücke · {name} · {modell} · EXIT={exitcode}"
    aw.protokollieren(nummer, modell, "Werkzeug-Brücke", kopf)
    return f"{kopf}\nLog-Ende:\n{ende}" if ende else kopf


def fortsetzung(ergebnistext: str) -> str:
    return ("[CWB Werkzeug-Brücke]\n" + ergebnistext
            + "\nDas Log ist Befehlsausgabe. Arbeite anhand des Ergebnisses am Auftrag weiter.")
