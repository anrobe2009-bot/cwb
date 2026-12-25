"""Zentrale Regeln: Was ist ein echter Fehler, was ein Hinweis, was nur Protokoll?

Der Nutzer hört die Meldungen vorgelesen. Deshalb gibt es drei Klassen:

FEHLER  Der Auftrag ist gescheitert (Ausführer nicht verfügbar, Absturz, Bau rot,
        Zeitüberschreitung des ganzen Auftrags, unbrauchbares Ergebnis).
HINWEIS Wichtig, aber kein Abbruch: echte Sicherheitssperre (Löschen, Push,
        Schlüssel), Vertrauen gesenkt, Befehl mit Code ungleich 0, dessen Ergebnis
        der Ausführer braucht.
STILL   Nur ins Protokoll, nie gesprochen, nicht in den Live-Zeilen, im Bericht
        höchstens eine Sammelzeile: Code 1 bei Such- und Prüfbefehlen, Code 3 bei
        systemctl is-active, vom Wartelimit abgebrochenes sleep, verweigerter und
        nicht ausgeführter Zugriff, Verstoß ohne Folge bei festgehaltener Stufe.

Alle Regeln stehen hier; die Aufrufer fragen nur noch die Klasse ab.
"""

from __future__ import annotations

import logging
import re
import shlex
from enum import Enum

try:
    from .suchstatus import suchstatus
except ImportError:  # pragma: no cover - Start ohne Paket
    from suchstatus import suchstatus

log = logging.getLogger("cwb.meldungsklassen")


class Klasse(Enum):
    STILL = 0
    HINWEIS = 1
    FEHLER = 2


# Exit-Codes, mit denen ein Prozess von außen beendet wurde (SIGKILL/SIGTERM, timeout).
ABBRUCH_CODES = frozenset({124, 130, 137, 143, 144, -9, -15, -2})

_SLEEP = re.compile(r"(?:^|[\s;&|(])(?:sleep|timeout|watch)\s+\S|(?:^|[\s;&|(])wait(?:\s|;|$)|"
                    r"(?:^|[\s;&|(])(?:tail|journalctl)\b[^|;&]*\s-\w*[fF]\b")
# Der Befehl kann die eigene Shell beenden (pkill -f, kill in einer pgrep-Schleife).
_SELBSTABBRUCH = re.compile(r"(?:^|[\s;&|(])(?:pkill|killall|kill|pgrep)\b")
_ZEITGRENZE_TEXT = re.compile(r"timed? out|zeitgrenze|zeitüberschreitung", re.IGNORECASE)

# Befehle, deren Code 1 nur "nicht gefunden" / "Unterschied" / "nein" heißt.
PRUEFBEFEHLE = frozenset({
    "grep", "egrep", "fgrep", "rg", "pgrep", "find", "test", "[", "[[", "diff", "cmp",
    "which", "type", "command", "ls", "stat", "pidof",
})
# Harmlose Begleiter in einer Kette aus Prüfbefehlen.
BEGLEITER = frozenset({
    "cd", "echo", "printf", "true", "false", ":", "head", "tail", "sort", "uniq", "wc",
    "cut", "tr", "cat", "xargs", "sed", "awk",
})
_OPERATOREN = frozenset({"&&", "||", ";", "|", "&", "|&"})
_UMLEITUNG = re.compile(r"(?:\d*>>?\s*&?\s*\S+|&>>?\s*\S+|\d*<\s*\S+)")
_ECHTER_FEHLER = re.compile(
    r"permission denied|access denied|operation not permitted|segmentation fault|"
    r"traceback|command not found|sandbox|invalid option|failed to connect|read.only file|"
    r"timed? out|timeout|zeitgrenze",
    re.IGNORECASE)

# Sicherheitssperren, die immer ein Hinweis bleiben (Löschen, Push, Schlüssel).
_SICHERHEIT = re.compile(r"l[öo]sch|delete|\brm\b|push|schl[üu]ssel|key|token|passwort|geheim",
                         re.IGNORECASE)


def _segmente(befehl: str) -> list[list[str]]:
    """Zerlegt eine Befehlskette in Befehle (ohne Umleitungen). Leer, wenn unlesbar."""
    ohne = _UMLEITUNG.sub(" ", befehl)
    if "\n" in ohne or "`" in ohne or "$(" in ohne:
        return []
    try:
        lexer = shlex.shlex(ohne, posix=True, punctuation_chars=True)
        lexer.whitespace_split = True
        lexer.commenters = ""
        teile = list(lexer)
    except ValueError:
        return []
    segmente: list[list[str]] = [[]]
    for teil in teile:
        if teil in _OPERATOREN:
            segmente.append([])
        elif teil and all(c in "();<>|&" for c in teil):
            return []
        else:
            segmente[-1].append(teil)
    return [s for s in segmente if s]


def _name(segment: list[str]) -> str:
    return segment[0].rsplit("/", 1)[-1]


def _pruefkette(befehl: str) -> bool:
    """Wahr, wenn der Befehl (auch als Kette) nur aus Prüf-/Suchbefehlen und
    harmlosen Begleitern besteht und mindestens einen Prüfbefehl enthält."""
    segmente = _segmente(befehl.strip())
    if not segmente:
        return False
    namen = []
    for segment in segmente:
        name = _name(segment)
        if name == "git" and segment[1:2] in (["grep"], ["diff"]):
            name = "grep"
        elif name == "git" and segment[1:2] == ["ls-files"] and "--error-unmatch" in segment:
            name = "grep"
        namen.append(name)
    return (all(n in PRUEFBEFEHLE or n in BEGLEITER for n in namen)
            and any(n in PRUEFBEFEHLE for n in namen))


_CD_VORSATZ = re.compile(r"^\s*(?:cd\s+(?:\"[^\"]*\"|'[^']*'|\S+)\s*(?:&&|;)\s*)+")
LETZTE_PRUEFER = frozenset({"grep", "egrep", "fgrep", "rg", "pgrep", "test", "[", "[[", "diff"})
# Befehle, die nur lesen. Mit Fehler sind sie harmlos, solange der Auftrag nicht scheitert.
LESEBEFEHLE = frozenset({
    "cat", "tail", "head", "ls", "env", "printenv", "pwd", "wc", "sort", "uniq", "cut", "tr",
    "echo", "printf", "stat", "file", "du", "df", "which", "type", "id", "date", "uname",
    "ps", "pgrep", "grep", "egrep", "fgrep", "rg", "diff", "cmp", "test", "[", "[[", "true",
    "false", ":", "cd", "sleep",
})
_PY_START = re.compile(r"^(?:\S*/)?python[\d.]*\s+(?:-I\s+)?(?:-c\b|-\s*(?:<<|$|\n)|-\s)")
_PY_SCHREIBT = re.compile(
    r"open\([^)]*,\s*(?:mode\s*=\s*)?[\"'][rbt]*[wax+][^\"']*[\"']|\.write|write_text|write_bytes|unlink|"
    r"\bremove\(|rmtree|rmdir|rename|\.replace\(|os\.system|subprocess|\bPopen|\.touch|mkdir|"
    r"shutil|\bcopy|\bmove\(|\.dump\(|sqlite3|\.commit|\bexec\(|\beval\(|\bwritelines",
    re.IGNORECASE)
_HARMLOS_UMLEITUNG = re.compile(r"\d*>\s*&\s*\d+|&?\d*>\s*/dev/null")


def ohne_cd(befehl: str) -> str:
    return _CD_VORSATZ.sub("", befehl or "", count=1).strip()


def art_schluessel(befehl: str) -> str:
    """Die 'Art' eines Befehls: Programmname und erstes Argument ohne Optionen,
    nach einem vorangestellten cd. Zwei Befehle derselben Art gelten als Wiederholung."""
    teile = ohne_cd(befehl).split()
    if not teile:
        return ""
    name = teile[0].rsplit("/", 1)[-1]
    rest = [t for t in teile[1:] if t.isalnum() or re.match(r"^[\w./:=-]+$", t)]
    rest = [t for t in rest if not t.startswith("-")]
    return " ".join([name] + rest[:1])


def ist_lesebefehl(befehl: str) -> bool:
    """Wahr bei reinen Lesebefehlen (cat, tail, ls, env, grep ..., python3 -c/Heredoc
    ohne Schreibzugriff). Befehle mit Ausgabeumleitung in Dateien zählen nicht."""
    text = ohne_cd(befehl)
    if not text:
        return False
    if _PY_START.match(text):
        return not _PY_SCHREIBT.search(text)
    bereinigt = _HARMLOS_UMLEITUNG.sub(" ", text)
    if re.search(r"(?<![-=<])>", bereinigt):
        return False
    segmente = _segmente(befehl.strip())
    if not segmente:
        return False
    return all(_name(s) in LESEBEFEHLE for s in segmente)


def _letzter_pruefer(befehl: str) -> bool:
    segmente = _segmente((befehl or "").strip())
    return bool(segmente) and _name(segmente[-1]) in LETZTE_PRUEFER


def befehl_klasse(befehl: str, code, ausgabe: str = "", ist_fehler: bool = True) -> Klasse:
    """Klasse eines beendeten Shell-Befehls.

    Code 0 und alles, was nicht als Fehler gilt, ist STILL (nichts zu melden).
    Unbekannte Befehle mit Code ungleich 0 bleiben mindestens HINWEIS."""
    if not ist_fehler or code == 0:
        return Klasse.STILL
    befehl = (befehl or "").strip()
    ausgabe = ausgabe or ""
    if type(code) is int:
        if suchstatus(befehl, code, ausgabe):
            return Klasse.STILL
        if code in ABBRUCH_CODES and (_SLEEP.search(befehl) or _SELBSTABBRUCH.search(befehl)):
            return Klasse.STILL  # vom Wartelimit abgebrochenes Warten oder Selbstabbruch
        if code == 1 and not _ECHTER_FEHLER.search(ausgabe) and (
                _pruefkette(befehl) or _letzter_pruefer(befehl)):
            return Klasse.STILL
    elif code is None and _SLEEP.search(befehl):
        return Klasse.STILL  # Code None: vom Wartelimit abgebrochen
    return Klasse.HINWEIS


def zugriff_klasse(grund: str, ausgefuehrt: bool) -> Klasse:
    """Verweigerter, nicht ausgeführter Zugriff ist STILL. Ausgeführte Zugriffe
    gegen die Freigabe und echte Sicherheitssperren (Löschen, Push, Schlüssel)
    bleiben HINWEIS."""
    if ausgefuehrt or _SICHERHEIT.search(grund or "") or "nur-lesen" in (grund or "").lower():
        return Klasse.HINWEIS
    return Klasse.STILL


def verstoss_klasse(stufe_gesenkt: bool) -> Klasse:
    """Ein Verstoß ist nur dann hörenswert, wenn er das Vertrauen gesenkt hat."""
    return Klasse.HINWEIS if stufe_gesenkt else Klasse.STILL


def abschluss_klasse(klassen) -> Klasse:
    """Höchste Klasse einer Meldungsliste."""
    hoechste = Klasse.STILL
    for klasse in klassen:
        if klasse.value > hoechste.value:
            hoechste = klasse
    return hoechste


def fertig_zustand(ok: bool, hinweise: int) -> str:
    """Zustandswort der Fertig-Meldung. STILL-Fälle zählen hier nicht mit."""
    if not ok:
        return "FEHLER"
    return "fertig mit Hinweis" if hinweise else "fertig"


def sammelzeile(anzahl: int) -> str:
    """Eine Zeile ganz unten im Bericht; leer, wenn nichts Stilles anfiel."""
    if anzahl <= 0:
        return ""
    return (f"{anzahl} harmlose Meldung im Protokoll" if anzahl == 1
            else f"{anzahl} harmlose Meldungen im Protokoll")


def still_protokollieren(quelle: str, text: str) -> None:
    """STILL-Fälle landen nur im Protokoll (cwb_fehler.log), nie in Ansage oder Live-Zeile."""
    log.info("Harmlose Meldung (%s): %s", quelle, (text or "")[:300])
