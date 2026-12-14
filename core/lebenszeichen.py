"""Liest Zeitstempel für die Anzeige, ohne Dateien zu öffnen."""

import os
import stat
import threading
import time
from pathlib import Path


def dateizeitstempel(projekt: Path, stop: threading.Event) -> dict[str, int]:
    zeiten = {}
    offen = [str(projekt)]
    while offen and not stop.is_set():
        ordner = offen.pop()
        try:
            with os.scandir(ordner) as eintraege:
                for eintrag in eintraege:
                    if stop.is_set():
                        return zeiten
                    if eintrag.name == ".git":
                        continue
                    try:
                        info = eintrag.stat(follow_symlinks=False)
                    except OSError:
                        continue
                    if stat.S_ISDIR(info.st_mode):
                        offen.append(eintrag.path)
                    elif stat.S_ISREG(info.st_mode):
                        if eintrag.name in {"cwb_fehler.log", "cwb_absturz.log"} or (
                            eintrag.name.startswith("cwb_fehler.log.")
                        ):
                            continue
                        zeiten[eintrag.path] = info.st_mtime_ns
        except OSError:
            continue
    return zeiten


class Projektaktivitaet:
    """Vergleicht Dateizeitstempel in einem Hintergrundfaden pro Lauf."""

    def __init__(self, projekt: Path):
        self.letzte_aenderung = None
        self._stop = threading.Event()
        threading.Thread(target=self._beobachten, args=(projekt,),
                         name="CWB-Projektaktivität", daemon=True).start()

    def stoppen(self) -> None:
        self._stop.set()

    def _beobachten(self, projekt: Path) -> None:
        vorher = dateizeitstempel(projekt, self._stop)
        while not self._stop.wait(5):
            aktuell = dateizeitstempel(projekt, self._stop)
            if aktuell != vorher and not self._stop.is_set():
                self.letzte_aenderung = time.monotonic()
            vorher = aktuell
