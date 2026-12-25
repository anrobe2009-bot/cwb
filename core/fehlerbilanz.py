"""Auftrags-Ereignisprotokoll und Fehlerbilanz.

Während eines Laufs hört der Nutzer keine Fehler-, Hinweis- oder Verstoßmeldungen.
Jedes solche Ereignis landet stattdessen hier (Zeit, Befehl gekürzt, Code, Art).
Nach dem Lauf wertet `auswerten` jedes Ereignis nach den Regeln aus
core/meldungsklassen.py aus:

  behoben  der Befehl lief später im selben Lauf erfolgreich (Wiederholung)
  behoben  auch: ein Befehl derselben Art (Programm + erstes Argument nach cd) lief später
           im selben Lauf erfolgreich
  harmlos  Klasse STILL: Falschmeldung, behindert weder Prozess, Start noch Betrieb;
           ebenso reine Lesebefehle mit Fehler, solange der Auftrag nicht scheitert
  wichtig  Klasse HINWEIS oder FEHLER und nicht behoben

Nur bei "wichtig" > 0 lautet die Fertig-Meldung "fertig mit Hinweis" oder "FEHLER".
Echte Abbrüche (Ausführer fehlt, Absturz) werden weiterhin sofort gemeldet; sie
laufen nicht über dieses Protokoll.
"""

from __future__ import annotations

import logging
import re
import shlex
import threading
from dataclasses import dataclass, field
from datetime import datetime

try:
    from . import meldungsklassen as mk
    from .meldungsklassen import Klasse
except ImportError:  # pragma: no cover - Start ohne Paket
    import meldungsklassen as mk
    from meldungsklassen import Klasse

log = logging.getLogger("cwb.fehlerbilanz")

BEFEHL_KURZ = 120


def normieren(befehl: str) -> str:
    return re.sub(r"\s+", " ", befehl or "").strip()


def kuerzen(befehl: str, grenze: int = BEFEHL_KURZ) -> str:
    text = normieren(befehl)
    return text if len(text) <= grenze else text[:grenze - 1] + "…"


@dataclass
class Ereignis:
    nr: int
    zeit: str
    art: str            # z. B. "befehl", "zugriff", "verstoss", "hinweis"
    klasse: Klasse
    text: str           # Ursache, kurz und vorlesbar
    befehl: str = ""
    code: object = None
    art_schluessel: str = ""   # Art des Befehls (Programm + erstes Argument nach cd)
    lesend: bool = False       # reiner Lesebefehl: Fehler ist harmlos, wenn der Auftrag nicht scheitert


@dataclass
class Protokoll:
    """Sammelt die Ereignisse eines Auftrags. Thread-sicher."""
    ereignisse: list = field(default_factory=list)
    _erfolge: dict = field(default_factory=dict)   # normierter Befehl -> letzte laufende Nr.
    _tests: dict = field(default_factory=dict)
    _zaehler: int = 0
    _sperre: threading.Lock = field(default_factory=threading.Lock)

    def ereignis(self, art: str, klasse: Klasse, text: str, befehl: str = "",
                 code=None) -> None:
        with self._sperre:
            self._zaehler += 1
            eintrag = Ereignis(self._zaehler, datetime.now().strftime("%H:%M:%S"), art,
                               klasse, text, kuerzen(befehl), code,
                               mk.art_schluessel(befehl),
                               bool(befehl) and klasse is not Klasse.STILL
                               and mk.ist_lesebefehl(befehl))
            self.ereignisse.append(eintrag)
        log.info("Auftragsereignis %s %s %s Code=%s Befehl=%s: %s", eintrag.zeit, art,
                 klasse.name, code, eintrag.befehl, (text or "")[:200])

    def erfolg(self, befehl: str) -> None:
        """Ein Befehl lief erfolgreich: frühere Fehlschläge desselben Befehls gelten als behoben."""
        name = kuerzen(befehl)
        if not name:
            return
        with self._sperre:
            self._zaehler += 1
            self._erfolge[name] = self._zaehler
            art = mk.art_schluessel(befehl)
            if art:
                self._erfolge["art:" + art] = self._zaehler

    def test_ergebnis(self, befehl: str, ok: bool) -> None:
        """Übernimmt den Exitstatus direkt beobachteter Testbefehle."""
        try:
            teile = shlex.split(befehl)
            if len(teile) == 3 and teile[0].rsplit("/", 1)[-1] in ("bash", "sh", "zsh") and teile[1] in ("-c", "-lc"):
                teile = shlex.split(teile[2])
        except ValueError:
            return
        if not teile or any(zeichen in befehl for zeichen in (";", "|", "&", "\n")):
            return
        programm = teile[0].replace(chr(92), "/").rsplit("/", 1)[-1]
        argumente = teile[1:]
        tests = (programm in ("pytest", "pytest.exe")
                 or (programm in ("python", "python3", "python.exe")
                     and argumente[:1] == ["-m"] and argumente[1:2] in (["pytest"], ["unittest"]))
                 or (programm in ("npm", "pnpm", "yarn", "go", "cargo", "dotnet")
                     and argumente[:1] == ["test"]))
        if tests:
            with self._sperre:
                self._tests[(programm, *argumente)] = ok

    def auswerten(self, gescheitert: bool = False) -> dict:
        ergebnis = auswerten(self.ereignisse, self._erfolge, gescheitert)
        if self._tests:
            ergebnis["tests"] = all(self._tests.values())
        return ergebnis


def auswerten(ereignisse, erfolge: dict | None = None, gescheitert: bool = False) -> dict:
    """Stuft jedes Ereignis ein und zählt. Rückgabe: gesamt, wichtig, behoben, harmlos,
    wichtig_texte (Ursache je wichtige Meldung), klasse (höchste Klasse der wichtigen)."""
    erfolge = erfolge or {}
    zaehler = {"wichtig": 0, "behoben": 0, "harmlos": 0}
    texte: list[str] = []
    hoechste = Klasse.STILL
    for e in ereignisse:
        spaeter = bool(e.befehl) and (
            erfolge.get(e.befehl, 0) > e.nr
            or (bool(e.art_schluessel) and erfolge.get("art:" + e.art_schluessel, 0) > e.nr))
        if spaeter:
            zaehler["behoben"] += 1
        elif e.klasse is Klasse.STILL or (e.lesend and not gescheitert):
            zaehler["harmlos"] += 1
        else:
            zaehler["wichtig"] += 1
            texte.append(e.text)
            if e.klasse.value > hoechste.value:
                hoechste = e.klasse
    return {"gesamt": len(ereignisse), **zaehler,
            "wichtig_texte": tuple(dict.fromkeys(texte)), "klasse": hoechste.name}


def block(bilanz: dict | None) -> str:
    """Schlussblock für den Bericht, kurz und vorlesbar. Leer, wenn es keine Meldungen gab."""
    if not bilanz or not bilanz.get("gesamt"):
        return ""
    zeilen = [f"Meldungen: {bilanz['gesamt']}. Wichtig: {bilanz['wichtig']}. "
              f"Im Lauf behoben: {bilanz['behoben']}. Harmlos: {bilanz['harmlos']}."]
    zeilen += [f"Wichtig: {text}" for text in bilanz.get("wichtig_texte", ())]
    return "\n".join(zeilen)


def zusammenfuehren(*bilanzen: dict | None) -> dict:
    """Addiert mehrere Bilanzen (z. B. nach einem Ausführerwechsel)."""
    summe = {"gesamt": 0, "wichtig": 0, "behoben": 0, "harmlos": 0}
    texte: list[str] = []
    for b in bilanzen:
        if not b:
            continue
        for schluessel in summe:
            summe[schluessel] += int(b.get(schluessel) or 0)
        texte += list(b.get("wichtig_texte", ()))
    return {**summe, "wichtig_texte": tuple(dict.fromkeys(texte)),
            "klasse": "HINWEIS" if summe["wichtig"] else "STILL"}
