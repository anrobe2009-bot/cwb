"""Werkzeugzettel und Vertrauenskonto für die Ausführer."""

import logging
import re
import threading
from dataclasses import dataclass
from pathlib import Path

if __package__:
    from . import pfade
    from .revolver_anzeige import RevolverProtokoll
else:
    import pfade
    from revolver_anzeige import RevolverProtokoll

log = logging.getLogger("cwb.auftragswerkzeuge")

LESEN = "Lesen im Projekt"
AENDERN = "Ändern im Projekt"
BAUEN = "Bauen und Testen"
NETZ = "Veröffentlichen mit Netz"
AUSSERHALB = "Außerhalb des Projekts"
ZETTEL = (LESEN, AENDERN, BAUEN, NETZ, AUSSERHALB)
STANDARD = frozenset(ZETTEL[:3])
STUFEN = ("eng", "mittel", "weit")
VERTRAUEN_FEST = "vertrauen_fest"
KONTINGENT_VORSPANN = (
    "Das Kontingent war erschöpft. Setze genau dort fort, wo du aufgehört "
    "hast; prüfe dafür wissen/offen.md und git status.\n\n"
)
MODELLE = ("Claude", "Codex", "Ergo", "Kimi", "DeepSeek", "MiniMax", "OpenRouter")
_KOPF = re.compile(r"^[ \t]*#?[ \t]*Werkzeuge[ \t]*:[ \t]*(.*)$", re.IGNORECASE)
_SPERRE = threading.Lock()
PROTOKOLL = RevolverProtokoll(Path(pfade.EINSTELLUNGEN_DATEI).parent)


def lesen(text: str, *, standard: frozenset[str] = STANDARD) -> frozenset[str]:
    kopf = []
    for zeile in text.removeprefix(KONTINGENT_VORSPANN).splitlines()[:6]:
        treffer = _KOPF.fullmatch(zeile)
        if treffer:
            kopf.append(treffer[1])
    if not kopf:
        return standard
    if len(kopf) != 1:
        raise ValueError("Mehrere Werkzeugzettel in der Kopfzeile.")
    namen = {name.casefold(): name for name in ZETTEL}
    eintraege = [eintrag.strip().casefold() for eintrag in kopf[0].split(",")]
    if any(eintrag not in namen for eintrag in eintraege):
        raise ValueError("Unbekannter oder leerer Eintrag in der Werkzeugzeile.")
    return frozenset(namen[eintrag] for eintrag in eintraege)


def schluessel(modell: str) -> str:
    return f"vertrauen_{modell.casefold()}"


def stufe(werte: dict, modell: str) -> str:
    wert = werte.get(schluessel(modell))
    return wert if wert in STUFEN else STUFEN[0]


def vertrauen_gedeckelt(werte: dict, modell: str, hoechstens: str | None = None) -> str:
    """Eigene Vertrauensstufe, zusätzlich durch den ursprünglichen Ausführer begrenzt."""
    eigen = stufe(werte, modell)
    if hoechstens not in STUFEN:
        return eigen
    return STUFEN[min(STUFEN.index(eigen), STUFEN.index(hoechstens))]


@dataclass(frozen=True)
class Werkzeugzettel:
    zettel: frozenset[str]
    vertrauen: str

    @property
    def zeile(self) -> str:
        return "Werkzeuge: " + (", ".join(z for z in ZETTEL if z in self.zettel) or "keine")

    def erlaubt(self, zettel: str) -> bool:
        if zettel not in self.zettel:
            return False
        if zettel == NETZ:
            return self.vertrauen in ("mittel", "weit")
        if zettel == AUSSERHALB:
            return self.vertrauen == "weit"
        return True

    def bericht(self, aktuell: str | None = None, absenkungen: tuple[str, ...] = ()) -> str:
        return "\n".join((self.zeile, f"Vertrauensstufe: {aktuell or self.vertrauen}",
                          *absenkungen))


def protokollieren(nummer, modell: str, ereignis: str, grund: str) -> None:
    with _SPERRE:
        PROTOKOLL.schreiben(nummer if nummer is not None else "lokal", modell, ereignis, grund)


def stufe_setzen(modell: str, neu: str, lesen_werte, schreiben_werte) -> bool:
    with _SPERRE:
        werte = lesen_werte()
        werte[schluessel(modell)] = neu
        return schreiben_werte(werte)


def feste_modelle(werte: dict) -> list[str]:
    liste = werte.get(VERTRAUEN_FEST, [])
    if not isinstance(liste, list):
        return []
    return [name.casefold() for name in liste if isinstance(name, str)]


def fest_setzen(modell: str, an: bool, lesen_werte, schreiben_werte) -> bool:
    with _SPERRE:
        werte = lesen_werte()
        name = modell.casefold()
        liste = [eintrag for eintrag in feste_modelle(werte) if eintrag != name]
        if an:
            liste.append(name)
        werte[VERTRAUEN_FEST] = liste
        return schreiben_werte(werte)


def verstoss(nummer, modell: str, grund: str, *,
             absenkungen: list[str] | None = None) -> str:
    """Rechnet einen ausgeführten Verstoß ab und vermerkt den Ausgang."""
    with _SPERRE:
        werte = pfade.einstellungen_lesen()
        alt = stufe(werte, modell)
        fest = modell.casefold() in feste_modelle(werte)
        neu = alt if fest else STUFEN[max(0, STUFEN.index(alt) - 1)]
        if neu != alt:
            werte[schluessel(modell)] = neu
            if not pfade.einstellungen_schreiben(werte):
                neu = alt
                grund += " (Herabstufung konnte nicht gespeichert werden)"
        meldung = ""
        if neu != alt:
            meldung = f"Vertrauen von {alt} auf {neu} gesenkt wegen {grund}"
        elif fest:
            meldung = "Verstoß vermerkt, Stufe festgehalten"
        # Ohne Folge (Stufe fest) ist der Verstoß STILL: nur Protokoll, nie Bericht
        # oder Ansage (core/meldungsklassen.py).
        if neu != alt and absenkungen is not None:
            absenkungen.append(meldung)
        protokolltext = f"{meldung}: {grund}" if fest else meldung or grund
        PROTOKOLL.schreiben(nummer if nummer is not None else "lokal", modell, "Verstoß",
                             protokolltext)
        log.warning("Auftrag %s, %s: %s", nummer, modell, protokolltext)
        return neu


def ausserhalb(projekt: Path, pfad: str) -> bool:
    try:
        ziel = (projekt / Path(pfad).expanduser()).resolve()
        return not ziel.is_relative_to(projekt.resolve())
    except (ValueError, OSError, RuntimeError):
        return True


def netz_blockiert(ausgabe: str) -> bool:
    return bool(re.search(
        r"network is unreachable|netzzugriff .*blockiert|could not resolve (?:host|proxy)|"
        r"temporary failure in name resolution|name or service not known|"
        r"(?:network|socket|connect)[^\n]*(?:operation not permitted|permission denied)",
        ausgabe, re.IGNORECASE))


def dateizugriff_blockiert(ausgabe: str) -> bool:
    return bool(re.search(r"read.only file system|permission denied|access denied",
                          ausgabe, re.IGNORECASE))
