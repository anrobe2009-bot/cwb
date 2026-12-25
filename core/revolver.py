"""Entscheidungslogik für die Anbieterrotation und ihre Sperren im Speicher."""

import logging
import re
from datetime import datetime, timedelta

log = logging.getLogger("cwb.revolver")


REIHENFOLGE = ["Claude", "Codex", "Ergo", "Kimi", "DeepSeek"]
_ALTE_STANDARDREIHENFOLGE = ["codex", "claude", "kimi", "ergo", "deepseek"]
NUR_AUSDRUECKLICH = ("MiniMax", "OpenRouter")

# Schluessel in einstellungen.json: Reihenfolge der Patronen (Namen aus
# REIHENFOLGE) und die ausgeschalteten Patronen.
SCHLUESSEL_REIHENFOLGE = "revolver_reihenfolge"
SCHLUESSEL_REIHENFOLGE_VERSION = "revolver_reihenfolge_version"
REIHENFOLGE_VERSION = 2
SCHLUESSEL_AUS = "revolver_aus"

# Neuversuch, wenn alle Patronen leer sind (Sekunden), und Ersatz-Sperrzeit
# fuer Claude, wenn die Meldung keine Rueckkehrzeit nennt (Minuten).
NEUVERSUCH_SEKUNDEN = 600
CLAUDE_ERSATZ_MINUTEN = 30
START_AUSFALL_SEKUNDEN = 15.0


def _namenliste(wert):
    if isinstance(wert, str):
        wert = wert.split(",")
    return [str(name).strip().casefold() for name in wert] if isinstance(wert, list) else []


def reihenfolge_aus_werten(werte):
    """Liest (reihenfolge, ausgeschaltet) aus den Einstellungen. Unbekannte
    Namen und Doppelte fallen weg, fehlende Patronen werden hinten
    angehaengt - so geht keine Patrone durch einen Tippfehler verloren."""
    if getattr(werte, "_lesefehler", False):
        return list(REIHENFOLGE), set(REIHENFOLGE) | set(NUR_AUSDRUECKLICH)
    werte = werte or {}
    gewuenscht = _namenliste(werte.get(SCHLUESSEL_REIHENFOLGE))
    if "minimax" in gewuenscht or (
        werte.get(SCHLUESSEL_REIHENFOLGE_VERSION) != REIHENFOLGE_VERSION
        and gewuenscht == _ALTE_STANDARDREIHENFOLGE
    ):
        # Früher gespeicherte Standards auf den aktuellen Standard umstellen.
        gewuenscht = []
    reihe = []
    namen = {name.lower(): name for name in REIHENFOLGE}
    for eintrag in gewuenscht:
        name = namen.get(eintrag)
        if name and name not in reihe:
            reihe.append(name)
    reihe += [name for name in REIHENFOLGE if name not in reihe]
    aus = _namenliste(werte.get(SCHLUESSEL_AUS))
    ausgeschaltet = {namen[name] for name in aus if name in namen} | set(NUR_AUSDRUECKLICH)
    return reihe, ausgeschaltet

# Kleine Aufgaben brauchen einen erkennbaren Dateiumfang. Ohne Angabe oder
# Dateipfade ist die Zahl der betroffenen Dateien vor dem Lauf unbekannt.
_NUR_KLEIN = ["MiniMax", "DeepSeek"]
_ERGO_AUFTRAG_GESPERRT = re.compile(
    r"\b(?:Aufwand\s*[:=]\s*(?:schwer|lesen)|(?:Art|Rolle)\s*[:=]\s*"
    r"(?:Review|Reviewer|Prüfung|Prüfer|Fix|Fixer))\b", re.IGNORECASE,
)
_UI_UMBAU = re.compile(
    r"\b(?:kompose|compose|ui)\s*[-/– ]*\s*(?:umbau|neubau|redesign|"
    r"(?:migrier|umstell|überarbeit)\w*)|\b(?:umbau|redesign)\s+(?:der |des )?"
    r"(?:kompose|compose|ui)\b|\b(?:kompose|compose)-/ui-umbau\b",
    re.IGNORECASE,
)
_DATEIANZAHL = re.compile(r"\b(\d+)\s*(?:Datei(?:en)?|files?)\b", re.IGNORECASE)
_DATEIPFAD = re.compile(
    r"(?<![\w.:/])(?:[\w.-]+[/\\])*[\w-][\w.-]*\."
    r"(?:py|md|txt|json|toml|ya?ml|kt|kts|java|xml|html|css|scss|js|jsx|ts|tsx|"
    r"rs|go|sql|sh|bat|qss|gradle|dart|swift|cpp|h)\b", re.IGNORECASE,
)


def qualitaet_gesperrt(text, werte):
    """Liefert die Patronen, deren Einsatz auf erkennbare kleine Aufträge begrenzt ist."""
    eintrag = werte.get("revolver_nur_klein", _NUR_KLEIN)
    namen = {str(name).strip().casefold() for name in
             (eintrag if isinstance(eintrag, list) else _NUR_KLEIN)}
    pfade = {pfad.replace(chr(92), "/").removeprefix("./")
             for pfad in _DATEIPFAD.findall(text)}
    umfang = max([len(pfade), *(int(zahl) for zahl in _DATEIANZAHL.findall(text)
                               if len(zahl) < 10)])
    if not (0 < umfang <= 2 and not _UI_UMBAU.search(text)):
        return {name for name in (*REIHENFOLGE, "MiniMax") if name.casefold() in namen} | {"Ergo"}
    return {"Ergo"} if _ERGO_AUFTRAG_GESPERRT.search(text) else set()


def startphase_ausfall(ausfall: str, laufzeit_s: float, antwort: str = "") -> str:
    """Nur frühe Startfehler dürfen einen automatischen Wechsel auslösen."""
    if not ausfall:
        return ""
    if ausfall == "Ausfall Start-Zeitüberschreitung":
        return "" if antwort.strip() else ausfall
    if laufzeit_s > START_AUSFALL_SEKUNDEN:
        return ""
    if ausfall.startswith("Ausfall Code") and antwort.strip():
        return ""
    return ausfall


def geeignetheit_grund(name: str, text: str, werte: dict, *,
                       vertrauen_hoechstens: str | None = None,
                       claude_modell: str = "") -> str:
    """Kurzer Grund, warum ein Ausführer diesen Werkzeugzettel nicht erfüllen kann."""
    if name in qualitaet_gesperrt(text, werte):
        if name == "Ergo" and not _ERGO_AUFTRAG_GESPERRT.search(text):
            return "Ergo eignet sich nur für Aufträge mit ein bis zwei genannten Dateien."
        return f"Qualitätsschutz sperrt {name} für diesen Auftrag."
    try:
        if __package__:
            from . import auftragswerkzeuge as aw
        else:
            import auftragswerkzeuge as aw
        zettel = aw.lesen(text)
    except ValueError:
        return ""
    if (name == "Claude" and "sonnet" in claude_modell.casefold()
            and aw.BAUEN in zettel and werte.get("claude_sandbox_aus") is not True):
        return "Claude Sonnet: Bash-Sandbox startet nicht (seccomp)."
    if name == "Claude" and vertrauen_hoechstens in aw.STUFEN:
        eigen = aw.stufe(werte, name)
        if aw.STUFEN.index(eigen) > aw.STUFEN.index(vertrauen_hoechstens):
            return (f"Claude-Vertrauensstufe {eigen} wäre höher als die ursprüngliche "
                    f"Grenze {vertrauen_hoechstens}.")
    vertrauen = aw.vertrauen_gedeckelt(werte, name, vertrauen_hoechstens)
    werkzeuge = aw.Werkzeugzettel(zettel, vertrauen)
    if aw.NETZ in zettel and not werkzeuge.erlaubt(aw.NETZ):
        return f"{name}: Netz mit Vertrauensstufe {vertrauen} nicht freigegeben."
    if aw.AUSSERHALB in zettel and not werkzeuge.erlaubt(aw.AUSSERHALB):
        return f"{name}: Außerhalb des Projekts mit Vertrauensstufe {vertrauen} nicht freigegeben."
    return ""


def oberflaechen_arbeit(text: str) -> bool:
    """Erkennt Aufträge, bei denen Claude für die Oberfläche bevorzugt wird."""
    return bool(re.search(
        r"\b(?:oberfläche|oberflaeche|frontend|dialog|fenster|kompose|compose|qss|css|ui)\b",
        text, re.IGNORECASE))


def bauer_aus_grund(name: str, werte: dict) -> str:
    """Prüft die gespeicherte Abschaltung auch bei ausdrücklicher Wahl."""
    if getattr(werte, "_lesefehler", False) or name.casefold() in _namenliste(
            (werte or {}).get(SCHLUESSEL_AUS)):
        return f"Bauer ausgeschaltet: {name}"
    return ""


_KURZMELDUNG_MAX_ZEICHEN = 120
_FEHLERANFANG = re.compile(
    r"^(?:error\b|fehler\b|exception\b|fatal\b|http\b|"
    r"api\s+error\b|(?:429|402)\s+(?:too many requests|payment required)\b)",
    re.IGNORECASE,
)
_LIMITMELDUNG = re.compile(
    r"\b(?:usage[ _]limit(?:_reached)?|rate[ _]limit(?:_exceeded)?|limit[ _]reached|hit your limit|quota|"
    r"insufficient credits|out of credits|\w*limit erreicht|too many requests|"
    r"payment required|overloaded(?:_error)?|insufficient[_ ]quota|resource[_ ]exhausted|"
    r"credit balance|out of (?:extra )?usage|guthaben|kontingent|"
    r"limit exceeded)\b",
    re.IGNORECASE,
)
_HTTP_LIMIT = re.compile(
    r"\b(?:http(?:/\d+(?:\.\d+)?)?(?:\s+(?:error|fehler|status(?:\s+code)?))?|"
    r"status(?:[ _]code)?|error\s+code|fehlercode)"
    r"[\s:=]+(?:429|402)\b",
    re.IGNORECASE,
)


def woche_soll_prozent(jetzt):
    """Berechne den Wochenfortschritt seit Donnerstag 10:00 in lokaler Zeit."""
    lokal = jetzt.replace(tzinfo=None)
    donnerstag = lokal - timedelta(days=(lokal.weekday() - 3) % 7)
    wochenbeginn = donnerstag.replace(hour=10, minute=0, second=0, microsecond=0)
    woche = timedelta(days=7)
    if lokal < wochenbeginn:
        wochenbeginn -= woche
    return max(0.0, min(100.0, (lokal - wochenbeginn) / woche * 100))


def claude_darf_arbeiten(woche_ist, sitzung_ist, jetzt, puffer=5.0,
                        sitzung_grenze=90.0):
    """Prüfe bekannte Nutzungswerte und gib Freigabe und kurzen Grund zurück."""
    if sitzung_ist is not None and sitzung_ist >= sitzung_grenze:
        return False, "Sitzung fast voll"
    if woche_ist is not None and woche_ist > woche_soll_prozent(jetzt) + puffer:
        return False, "Woche über Soll"
    return True, "Claude darf arbeiten"


def limit_erkannt(text, exitcode=None):
    """Erkenne Limit-Hinweise bei Fehlerstatus, Fehleranfang oder Kurzmeldung.

    Eine Kurzmeldung hat eine Zeile und höchstens 120 Zeichen nach dem Trimmen.
    Bloße Zahlen im Text gelten nur mit einem erkennbaren Fehlerkontext.
    """
    if exitcode in (429, 402):
        return True

    meldung = text.strip()
    kurz = (len(meldung) <= _KURZMELDUNG_MAX_ZEICHEN
            and len(meldung.splitlines()) == 1)
    fehlgeschlagen = exitcode not in (None, 0)
    if not (fehlgeschlagen or _FEHLERANFANG.match(meldung) or kurz):
        return False

    return bool(_LIMITMELDUNG.search(meldung) or _HTTP_LIMIT.search(meldung)
                or (fehlgeschlagen and meldung in ("429", "402")))


# Die Freigabezeit steht oft im Text der
# Limit-Meldung ("...limit reached|1760000000", "try again in 2 hours",
# "resets 3pm", "um 15 Uhr"). Damit bekommt auch eine Meldung ohne
# RateLimitEvent eine Rueckkehrzeit.
_FREIGABE_MAX = timedelta(days=8)
_UNIX_NACH_STRICH = re.compile(r"\|\s*(\d{10})\b")
_ISO_ZEIT = re.compile(r"(\d{4})-(\d{2})-(\d{2})[ T](\d{1,2}):(\d{2})")
_RELATIV = re.compile(
    r"\b(?:in|nach|after)\s+(\d+)\s*(hours?|hrs?|h|minutes?|mins?|stunden?|std|minuten?)\b",
    re.IGNORECASE)
_UHR_AMPM = re.compile(r"\b(\d{1,2})(?::(\d{2}))?\s*(am|pm)\b", re.IGNORECASE)
_UHR_DOPPELPUNKT = re.compile(r"\b(\d{1,2}):(\d{2})(?:\s*uhr)?(?!\d)", re.IGNORECASE)
_UHR_WORT = re.compile(r"\b(\d{1,2})\s*uhr\b", re.IGNORECASE)


def freigabezeit_aus_text(text, jetzt):
    """Liest die Rueckkehrzeit aus einer Limit-Meldung: Unix-Zeit hinter '|',
    ISO-Datum, 'in 2 hours'/'in 3 Stunden', '3pm', '15:00', '15 Uhr'. Sonst
    None. Zeiten in der Vergangenheit oder mehr als acht Tage entfernt zaehlen
    nicht (dann ist die Stelle keine Freigabezeit)."""
    text = str(text or "")
    ergebnis = None
    roh = _UNIX_NACH_STRICH.search(text)
    iso = _ISO_ZEIT.search(text)
    rel = _RELATIV.search(text)
    try:
        if roh:
            ergebnis = datetime.fromtimestamp(int(roh.group(1)))
        elif iso:
            ergebnis = datetime(*(int(x) for x in iso.groups()))
        elif rel:
            menge = int(rel.group(1))
            minuten = rel.group(2).lower().startswith("min")
            ergebnis = jetzt + (timedelta(minutes=menge) if minuten else timedelta(hours=menge))
        else:
            uhr = _UHR_AMPM.search(text) or _UHR_DOPPELPUNKT.search(text) or _UHR_WORT.search(text)
            if uhr:
                gruppen = uhr.groups()
                stunde = int(gruppen[0])
                minute = int(gruppen[1]) if len(gruppen) > 1 and gruppen[1] else 0
                if len(gruppen) > 2 and gruppen[2]:
                    stunde = stunde % 12 + (12 if gruppen[2].lower() == "pm" else 0)
                if stunde < 24 and minute < 60:
                    ziel = jetzt.replace(hour=stunde, minute=minute, second=0, microsecond=0)
                    ergebnis = ziel if ziel > jetzt else ziel + timedelta(days=1)
    except (OSError, OverflowError, ValueError):
        return None
    if ergebnis is None or ergebnis <= jetzt or ergebnis - jetzt > _FREIGABE_MAX:
        return None
    return ergebnis


# --- Plan nach Uhrzeit und Prozent (Kontingent-Leser, 24.11.2026) -----------
SCHLUESSEL_CHAT_RESERVE = "chat_reserve_punkte_pro_tag"
CHAT_RESERVE_STANDARD = 5.0
PUFFER_STANDARD = 5.0
SITZUNG_GRENZE_STANDARD = 90.0
WOCHE_DAUER = timedelta(days=7)


def chat_reserve(werte):
    """Chat-Reserve in Prozentpunkten aus den Einstellungen (Platzhalter 3)."""
    try:
        wert = float((werte or {}).get(SCHLUESSEL_CHAT_RESERVE, CHAT_RESERVE_STANDARD))
    except (TypeError, ValueError):
        return CHAT_RESERVE_STANDARD
    return wert if 0 <= wert <= 50 else CHAT_RESERVE_STANDARD


def resttage(jetzt, woche_reset):
    """Angefangene Tage bis zur Wochen-Rücksetzung, mindestens 1."""
    rest = (woche_reset - jetzt).total_seconds() / 86400
    return max(1, int(rest) + (0 if rest == int(rest) else 1))


def tagesbudget(woche_verbraucht, jetzt, woche_reset, puffer=PUFFER_STANDARD):
    """(100 - Woche verbraucht) / Resttage + Puffer, in Prozentpunkten."""
    return (100.0 - woche_verbraucht) / resttage(jetzt, woche_reset) + puffer


def woche_soll_aus_reset(jetzt, woche_reset):
    """Soll-Wochenprozent aus der gelesenen Rücksetzzeit (gleichmäßiger Verbrauch)."""
    rest = woche_reset - jetzt
    return max(0.0, min(100.0, (1 - rest / WOCHE_DAUER) * 100))


def claude_darf_nach_plan(woche_ist, sitzung_ist, jetzt, woche_reset=None,
                          reserve=CHAT_RESERVE_STANDARD, puffer=PUFFER_STANDARD,
                          sitzung_grenze=SITZUNG_GRENZE_STANDARD):
    """Claude darf arbeiten, solange Woche <= Soll + Puffer - Reserve und die
    Sitzung unter (Grenze - Reserve) liegt. Ohne Rücksetzzeit gilt der feste
    Wochenrhythmus (Donnerstag 10:00). Gibt (erlaubt, Grund) zurück."""
    if sitzung_ist is not None and sitzung_ist >= sitzung_grenze - reserve:
        return False, "Sitzung fast voll"
    if woche_ist is not None:
        soll = (woche_soll_aus_reset(jetzt, woche_reset) if woche_reset is not None
                else woche_soll_prozent(jetzt))
        if woche_ist > soll + puffer - reserve:
            return False, "Woche über Soll"
    return True, "Claude darf arbeiten"


def rueckkehrzeit(jetzt, meldung="", leser_zeit=None, resets_at=None, *, ersatz=True):
    """Rückkehrzeit für Claude: Zeit aus Meldung/SDK, sonst die des Lesers,
    optional feste Wartezeit (CLAUDE_ERSATZ_MINUTEN)."""
    kandidaten = []
    if resets_at:
        try:
            kandidaten.append(datetime.fromtimestamp(float(resets_at)))
        except (TypeError, ValueError, OverflowError, OSError):
            pass
    kandidaten.append(freigabezeit_aus_text(meldung, jetzt))
    kandidaten.append(leser_zeit)
    for zeit in kandidaten:
        if zeit is not None and zeit > jetzt:
            return zeit
    return jetzt + timedelta(minutes=CLAUDE_ERSATZ_MINUTEN) if ersatz else None


def rueckkehr_text(bis):
    """Statuszeilen-Text, z. B. 'Claude wieder ab 17:30'."""
    return f"Claude wieder ab {bis:%H:%M}"


def codex_rueckkehr_text(bis):
    """Statuszeilen-Text, z. B. 'Codex wieder ab 16:28'."""
    return f"Codex wieder ab {bis:%H:%M}"


class Revolver:
    """Verwalte Anbietersperren und die Reihenfolge der Patronen im Speicher."""

    def __init__(self, reihenfolge=None, ausgeschaltet=()):
        """Starte ohne Sperren, mit der Standardreihenfolge."""
        self._sperren = {}
        self._claude_dateisperre = False
        self._stoerungen = {}
        self.reihenfolge = [name for name in (reihenfolge or REIHENFOLGE)
                            if name not in NUR_AUSDRUECKLICH]
        self.ausgeschaltet = set(ausgeschaltet).union(NUR_AUSDRUECKLICH)
        # True, solange der Leser fuer Codex 0 Prozent Wochenlimit uebrig meldet.
        self.codex_woche_leer = False

    def konfigurieren(self, werte):
        """Uebernimmt Reihenfolge und An/Aus aus den Einstellungen."""
        self.reihenfolge, self.ausgeschaltet = reihenfolge_aus_werten(werte)

    @staticmethod
    def _anbieter_pruefen(anbieter):
        """Löse bei unbekanntem Anbieter ValueError aus."""
        if anbieter not in (*REIHENFOLGE, *NUR_AUSDRUECKLICH):
            raise ValueError(f"Unbekannter Anbieter: {anbieter!r}")

    def sperre_setzen(self, anbieter, jetzt):
        """Verdopple die Sperrdauer ab 30 bis 300 Minuten, auch nach Ablauf."""
        self._anbieter_pruefen(anbieter)
        if anbieter == "Claude":
            self._claude_dateisperre = False
        sperre = self._sperren.get(anbieter)
        minuten = 30 if sperre is None else min(300, sperre[0] * 2)
        self._sperren[anbieter] = minuten, jetzt + timedelta(minutes=minuten)

    def sperre_bis(self, anbieter, bis):
        """Merke den Anbieter bis zur genannten Rueckkehrzeit als leer."""
        self._anbieter_pruefen(anbieter)
        if anbieter == "Claude":
            self._claude_dateisperre = False
        alt = self._sperren.get(anbieter)
        minuten = alt[0] if alt is not None else 30
        self._sperren[anbieter] = minuten, bis
        log.info("Patrone %s leer bis %s", anbieter, bis)

    def claude_dateisperre_abgleichen(self, bis, jetzt):
        """Aktualisiert eine aus dem SDK-Stand übernommene Sperre."""
        bisher = self.sperre_ende("Claude")
        if self._claude_dateisperre and bis is None:
            self.entsperren("Claude")
        elif bis is not None and bis != bisher and (
                self._claude_dateisperre or bis > (bisher or jetzt)):
            self.sperre_bis("Claude", bis)
            self._claude_dateisperre = True

    def sperre_ende(self, anbieter):
        """Zeitpunkt, bis zu dem der Anbieter gesperrt ist, sonst None."""
        self._anbieter_pruefen(anbieter)
        sperre = self._sperren.get(anbieter)
        return sperre[1] if sperre is not None else None

    def ist_gesperrt(self, anbieter, jetzt):
        """Prüfe, ob die Sperre zum übergebenen Zeitpunkt noch läuft."""
        self._anbieter_pruefen(anbieter)
        sperre = self._sperren.get(anbieter)
        return sperre is not None and jetzt < sperre[1]

    def entsperren(self, anbieter):
        """Hebe die Sperre auf und setze die nächste Sperrdauer auf 30 Minuten."""
        self._anbieter_pruefen(anbieter)
        self._sperren.pop(anbieter, None)
        if anbieter == "Claude":
            self._claude_dateisperre = False

    def stoerung_setzen(self, anbieter, jetzt):
        bis = jetzt + timedelta(minutes=30)
        self._stoerungen[anbieter] = bis
        log.warning("Patrone %s gestört bis %s", anbieter, bis)

    def stoerung_ende(self, anbieter):
        """Zeitpunkt, bis zu dem der Anbieter als gestört gilt, sonst None."""
        return self._stoerungen.get(anbieter)

    def ist_gestoert(self, anbieter, jetzt):
        bis = self._stoerungen.get(anbieter)
        return bis is not None and jetzt < bis

    def automatische_kandidaten(self, *, claude_leer, codex_leer):
        """Nur erschöpfte Abos öffnen die bezahlte Reserve, auch bei eigener Reihenfolge."""
        if claude_leer and codex_leer:
            return set(self.reihenfolge) - {"Claude", "Codex"}
        if codex_leer:
            return {"Claude"}
        if claude_leer:
            return {"Codex"}
        return {"Claude", "Codex"}

    def anbieter_reihe(self, jetzt, claude_ok=True):
        """Liefere die verfügbaren Anbieter in der eingestellten Reihenfolge."""
        reihe = [
            anbieter for anbieter in self.reihenfolge
            if anbieter not in self.ausgeschaltet
            and (anbieter != "Claude" or claude_ok)
            and not self.ist_gesperrt(anbieter, jetzt)
            and not self.ist_gestoert(anbieter, jetzt)
        ]
        if self.codex_woche_leer and "Codex" in reihe:
            reihe.remove("Codex")
            reihe.append("Codex")
        return reihe

    def naechster(self, aktueller, jetzt, claude_ok=True):
        """Liefere den nächsten verfügbaren Anbieter ohne Umlauf oder None."""
        self._anbieter_pruefen(aktueller)
        if aktueller in self.reihenfolge:
            nachfolger = self.reihenfolge[self.reihenfolge.index(aktueller) + 1:]
        else:
            nachfolger = []
        return next(
            (anbieter for anbieter in self.anbieter_reihe(jetzt, claude_ok)
             if anbieter in nachfolger),
            None,
        )
