"""
CWB - Code Workbench
Modellwechsel bei erschoepftem Kontingent.

Reines Python ohne Oberflaeche: erkennt Limit-Meldungen im Text, bestimmt das
naechste Modell einer Reihenfolge und merkt, welche Modelle bis wann
erschoepft sind. fenster.py setzt das um (Umschalten, Fortsetzen, Anzeige).
"""

import logging
import re
import time

log = logging.getLogger("cwb.modellwechsel")

# Standardreihenfolge, wenn nichts eingestellt ist (CLI-Kurznamen).
STANDARD_REIHENFOLGE = ["sonnet", "opus", "haiku"]
EINSTELLUNGS_SCHLUESSEL = "modell_reihenfolge"

# Texte, an denen ein erschoepftes Kontingent auch ohne RateLimitEvent
# erkennbar ist (Fehlertext, ResultMessage.result).
LIMIT_MUSTER = [
    r"usage limit",
    r"limit reached",
    r"\bhit your limit\b",
    r"rate.?limit",
    r"too many requests",
    r"\b429\b",
    r"overloaded",
    r"\b529\b",
    r"quota",
    r"kontingent",
    r"credit balance",
    r"out of (extra )?usage",
]
_LIMIT_RE = re.compile("|".join(LIMIT_MUSTER), re.IGNORECASE)


def ist_limit_text(text: object) -> bool:
    """True, wenn der Text nach erschoepftem Kontingent/Ueberlastung klingt."""
    if not text:
        return False
    return bool(_LIMIT_RE.search(str(text)))


def kurzname(modell: str | None) -> str:
    """Macht aus 'claude-sonnet-5', 'opus[1m]', 'default', None den
    Familiennamen: sonnet, opus, haiku, fable - sonst den Rohwert."""
    roh = (modell or "").lower()
    for familie in ("sonnet", "opus", "haiku", "fable"):
        if familie in roh:
            return familie
    if roh in ("", "default"):
        return "opus"  # Claude Code loest "default" auf Opus auf
    return roh


def reihenfolge_lesen(werte: dict, bevorzugt: str | None = None) -> list[str]:
    """Reihenfolge aus den Einstellungen (Liste oder Komma-Text), sonst
    Standard. `bevorzugt` (des Nutzers Wahl) steht, falls gesetzt, ganz vorn."""
    roh = (werte or {}).get(EINSTELLUNGS_SCHLUESSEL)
    if isinstance(roh, str):
        roh = [teil.strip() for teil in roh.split(",")]
    liste: list[str] = []
    for eintrag in (roh if isinstance(roh, list) else STANDARD_REIHENFOLGE):
        name = kurzname(str(eintrag))
        if name and name not in liste:
            liste.append(name)
    if not liste:
        liste = list(STANDARD_REIHENFOLGE)
    if bevorzugt:
        erster = kurzname(bevorzugt)
        liste = [erster] + [m for m in liste if m != erster]
    return liste


def naechstes_modell(reihenfolge: list[str], aktuell: str | None,
                     versucht: set[str] | list[str],
                     verfuegbar: list[str] | None = None,
                     erschoepft: dict[str, float] | None = None,
                     jetzt: float | None = None) -> str | None:
    """Das naechste Modell der Reihenfolge nach `aktuell`: nicht schon in
    diesem Auftrag versucht (je Modell hoechstens ein Wechsel), laut Konto
    verfuegbar (`verfuegbar` None = unbekannt, dann nicht gefiltert) und nicht
    als erschoepft gemerkt. None, wenn keins uebrig ist."""
    jetzt = time.time() if jetzt is None else jetzt
    erschoepft = erschoepft or {}
    schon = {kurzname(m) for m in versucht} | {kurzname(aktuell)}
    frei = {kurzname(m) for m in verfuegbar} if verfuegbar else None
    for name in reihenfolge:
        if name in schon:
            continue
        if frei is not None and name not in frei:
            continue
        if erschoepft.get(name, 0) > jetzt:
            continue
        return name
    return None


class ErschoepftMerker:
    """Merkt je Modell die Rueckkehrzeit (Unix-Sekunden) bis zu der es als
    erschoepft gilt. Ohne bekannte Zeit gilt `ersatz_sekunden`."""

    def __init__(self, ersatz_sekunden: float = 600.0) -> None:
        self.ersatz_sekunden = ersatz_sekunden
        self.bis: dict[str, float] = {}

    def merken(self, modell: str | None, resets_at: float | None,
               jetzt: float | None = None) -> None:
        jetzt = time.time() if jetzt is None else jetzt
        ende = float(resets_at) if resets_at else jetzt + self.ersatz_sekunden
        self.bis[kurzname(modell)] = ende
        log.info("Modell %s erschoepft bis %s", kurzname(modell), ende)

    def aktuell(self, jetzt: float | None = None) -> dict[str, float]:
        jetzt = time.time() if jetzt is None else jetzt
        self.bis = {m: t for m, t in self.bis.items() if t > jetzt}
        return dict(self.bis)

    def frueheste_rueckkehr(self) -> float | None:
        aktiv = self.aktuell()
        return min(aktiv.values()) if aktiv else None
