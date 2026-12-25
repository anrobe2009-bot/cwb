"""Anzeigezeilen für die Fremdbauer (Codex, Kimi, MiniMax, DeepSeek).

Reine Übersetzung ohne Oberfläche: macht aus den JSON-Ereignissen von
`codex exec --json` Zeilen für das Ausgabefenster, kürzt lange Texte, schwärzt
Schlüssel und baut die Start- und Fertigzeile, die für alle Ausführer gleich
aussehen. Der Volltext langer Ausgaben geht (geschwärzt) ins Protokoll.
"""

import json
import logging
import re
from datetime import datetime

log = logging.getLogger("cwb.fremdbauer_anzeige")

KURZ_GRENZE = 600  # Zeichen, die im Ausgabefenster höchstens stehen
PROTOKOLL_GRENZE = 20000  # Zeichen, die höchstens ins Protokoll gehen

# Kennungen der Art, wie sie in der Zeile stehen.
ART_KENNUNG = {
    "text": "Text",
    "befehl": "Befehl",
    "datei": "Datei geändert",
    "plan": "Plan",
    "fehler": "Fehler",
}

_FELD = (
    r"[a-z0-9_-]*(?:api[_-]?key|token|secret|password|passwd|passphrase|"
    r"authorization|cookie|credential|private[_-]?key|access[_-]?key)[a-z0-9_-]*"
)
_PRAEFIX = (
    r"(?:sk-|gh[pousr]_|github_pat_|xox[baprs]-|glpat-|"
    r"(?:AKIA|ASIA)(?-i:[A-Z0-9]{4,})|eyJ[a-z0-9_-]+\.)"
)
# Bei einem unquotierten Wert kann jede Folgezeile im Absatz zum Wert gehören.
_FORTSETZUNG = r"(?:\\[nr][^\r\n]*|(?:\\?\r?\n)[^\r\n]+)*"
_QUOTIERT = r'''"(?:\\[\s\S]|[^"\\])*(?:"|\\?\Z)|'(?:\\[\s\S]|[^'\\])*(?:'|\\?\Z)'''
_GEHEIM_MUSTER = re.compile(
    r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----[\s\S]*?"
    r"(?:-----END [A-Z0-9 ]*PRIVATE KEY-----|\Z)"
    r'''|(?P<url>[a-z][a-z0-9+.-]*://[^\s<>"']*'''
    r'''(?:[@?#%]|''' + _PRAEFIX + r'''|\\?\r?\n[ \t]*[^\s<>"']*@)'''
    r'''[^\s<>"']*''' + _FORTSETZUNG + r")"
    r'|(?<![\w-])(?P<feld>"' + _FELD + r'"|' + "'" + _FELD + r"'|" + _FELD + r")"
    r"\s*[=:]\s*(?:" + _QUOTIERT + r"|\[entfernt\]|(?P<container>[\[{])"
    r"""|(?:(?:Bearer|Basic)[ \t]+)?[^\s"']*""" + _FORTSETZUNG + r")"
    r"""|(?<!\w)(?P<auth>Bearer|Basic)\s+(?:\[entfernt\]|""" + _QUOTIERT + r"""|[^\s"']+"""
    + _FORTSETZUNG + r")"
    r"|(?<!\w)" + _PRAEFIX + r"[a-z0-9._~+/=\-]*" + _FORTSETZUNG,
    re.IGNORECASE,
)
_JSON_DECODER = json.JSONDecoder()
_JSON_SCHLUESSEL = re.compile(r'"(?:\\[^\r\n]|[^"\\\x00-\x1f])*"(?=\s*:)')
_GEHEIM_FELD = re.compile(_FELD, re.IGNORECASE)
_ABSATZGRENZE = re.compile(r"(\r?\n[ \t]*\r?\n)")
_UMBRUCH = re.compile(r"(?:\\?\r?\n|\\[nr])[ \t]*")


if __package__:
    from .suchstatus import suchstatus
    from . import meldungsklassen as mk
else:
    from suchstatus import suchstatus
    import meldungsklassen as mk


def stiller_befehl(zeile: str) -> bool:
    """Wahr, wenn die Zeile einen fehlgeschlagenen Befehl der Klasse STILL meldet
    (Suchbefehl ohne Treffer, abgebrochenes sleep, ...). Siehe core/meldungsklassen.py."""
    try:
        ereignis = json.loads(zeile)
    except (ValueError, RecursionError):
        return False
    item = ereignis.get("item") if isinstance(ereignis, dict) else None
    if (not isinstance(item, dict) or ereignis.get("type") != "item.completed"
            or item.get("type") != "command_execution"):
        return False
    code = item.get("exit_code")
    if code in (0, None) and item.get("status") != "failed":
        return False
    return mk.befehl_klasse(str(item.get("command") or ""), code,
                            str(item.get("aggregated_output") or "")) is mk.Klasse.STILL


def _json_schluessel_lesen(treffer: re.Match) -> str:
    original = treffer[0]
    if "\\" in original:
        try:
            feld = json.loads(original)
        except ValueError:
            return original
        if _GEHEIM_FELD.fullmatch(feld):
            return json.dumps(feld)
    return original


def _geheim_ersetzen(treffer: re.Match) -> str:
    feld = treffer["feld"]
    if feld:
        if feld.startswith('"'):
            return f'{feld}: "[entfernt]"'
        return f"{feld}=[entfernt]"
    if treffer["auth"]:
        return f'{treffer["auth"]} [entfernt]'
    if treffer["url"]:
        return "[URL entfernt]"
    return "[Schlüssel entfernt]"


def _muster_schwaerzen(text: str) -> str:
    teile = []
    ende = 0
    while treffer := _GEHEIM_MUSTER.search(text, ende):
        teile.extend((text[ende:treffer.start()], _geheim_ersetzen(treffer)))
        ende = treffer.end()
        if treffer["container"]:
            try:
                _, ende = _JSON_DECODER.raw_decode(text, treffer.start("container"))
            except (ValueError, RecursionError):
                # Ein abgeschnittener Container kann weitere Wertteile enthalten.
                ende = len(text)
    teile.append(text[ende:])
    return "".join(teile)


def schwaerzen(text) -> str:
    """Ersetzt Schlüssel, Token und Kennwörter durch Platzhalter."""
    text = str(text if text is not None else "")
    text = _muster_schwaerzen(_JSON_SCHLUESSEL.sub(_json_schluessel_lesen, text))
    # Prüfe verbliebene Absätze auch ohne Umbrüche innerhalb eines Markers,
    # etwa bei einem umgebrochenen Präfix oder URL-Parameter.
    teile = _ABSATZGRENZE.split(text)
    for index in range(0, len(teile), 2):
        absatz = teile[index]
        verbunden = _UMBRUCH.sub("", absatz)
        if verbunden != absatz and _muster_schwaerzen(verbunden) != verbunden:
            teile[index] = "[Absatz entfernt]"
    return "".join(teile)


def kuerzen(text: str, grenze: int = KURZ_GRENZE) -> str:
    """Kürzt auf `grenze` Zeichen und nennt die Gesamtlänge im Hinweis."""
    if len(text) <= grenze:
        return text
    return f"{text[:grenze].rstrip()} … gekürzt, {len(text)} Zeichen"


def _fertig_machen(text, art: str, protokoll_quelle: str) -> str:
    sauber = schwaerzen(text).strip()
    if len(sauber) > KURZ_GRENZE:
        log.info("Volltext %s (%s, %d Zeichen): %s", protokoll_quelle, art, len(sauber),
                 sauber[:PROTOKOLL_GRENZE])
    return kuerzen(sauber)


def kennzeichnen(ausfuehrer: str, art: str, text: str, jetzt: datetime | None = None) -> str:
    """`14:03:12 Kimi · Datei geändert: a.py` - Uhrzeit, Ausführer, Kennung der Art.
    Bei Fehlern trägt schon der Vorsatz „FEHLER:“ des Verlaufs die Kennung."""
    uhr = (jetzt or datetime.now()).strftime("%H:%M:%S")
    if art == "fehler":
        return f"{uhr} {ausfuehrer} · {text}"
    return f"{uhr} {ausfuehrer} · {ART_KENNUNG[art]}: {text}"


def _listeneintraege(item: dict, feld: str) -> list:
    eintraege = item.get(feld)
    return eintraege if isinstance(eintraege, list) else []


def _dateien(item: dict) -> str:
    namen = []
    for aenderung in _listeneintraege(item, "changes"):
        pfad = aenderung.get("path") if isinstance(aenderung, dict) else None
        if isinstance(pfad, str) and pfad:
            kind = {"add": "neu", "delete": "gelöscht", "update": "geändert"}.get(
                str(aenderung.get("kind")), "")
            namen.append(f"{pfad} ({kind})" if kind else pfad)
    return ", ".join(namen)


def ereignis_uebersetzen(zeile: str):
    """Übersetzt ein JSON-Ereignis von `codex exec --json`.

    Gibt None zurück, wenn die Zeile kein JSON-Objekt ist (dann gilt sie als
    Klartext). Sonst `(verlaufsart, kennungsart, text)`; leere Texte bedeuten:
    nichts anzeigen (z. B. Start- und Abschlussereignisse ohne Inhalt, Zeilen mit
    unbekanntem Typ). Eine kaputte Zeile bleibt nie hängen."""
    try:
        ereignis = json.loads(zeile)
    except (ValueError, RecursionError):
        return None
    if not isinstance(ereignis, dict):
        return None
    typ = ereignis.get("type")
    item = ereignis.get("item")
    if typ in ("error", "turn.failed"):
        meldung = ereignis.get("message")
        if not meldung and isinstance(ereignis.get("error"), dict):
            meldung = ereignis["error"].get("message")
        text = _fertig_machen(meldung or "Der Ausführer hat ein Problem gemeldet.",
                              "fehler", "Fehlermeldung")
        if typ == "turn.failed":
            return "fehler", "fehler", text
        return "hinweis", "text", text
    if not isinstance(item, dict):
        return "", "", ""
    art = item.get("type")
    if typ == "item.started" and art == "command_execution":
        befehl = str(item.get("command") or "").strip()
        if befehl:
            text = "führt aus: " + " ↵ ".join(schwaerzen(befehl).splitlines())
            return "fuehrt_aus", "befehl", kuerzen(text)
        return "", "", ""
    if typ != "item.completed":
        return "", "", ""
    if art == "agent_message":
        try:
            from .stammwissen import ohne_block
        except ImportError:
            from stammwissen import ohne_block
        sichtbar = ohne_block(item.get("text") or "")
        return "antwort", "text", _fertig_machen(sichtbar, "text", "Modelltext")
    if art == "reasoning":
        return "denkt", "text", _fertig_machen(item.get("text") or "", "text", "Denkschritt")
    if art == "file_change":
        if item.get("status") == "failed":
            return "hinweis", "werkzeug", "Dateiänderung fehlgeschlagen."
        return "schreibt", "datei", _fertig_machen(_dateien(item) or "Dateien", "datei",
                                                    "Dateiliste")
    if art == "web_search":
        return "netz", "text", "sucht im Netz"
    if art == "todo_list":
        schritte = []
        for eintrag in _listeneintraege(item, "items"):
            text = eintrag.get("text") if isinstance(eintrag, dict) else None
            if isinstance(text, str) and text:
                schritte.append(("[x] " if eintrag.get("completed") else "[ ] ")
                                + text)
        return "hinweis", "plan", _fertig_machen("; ".join(schritte) or "leer", "plan",
                                                  "Plan")
    if art in ("command_execution", "mcp_tool_call"):
        code = item.get("exit_code")
        if art == "command_execution":
            if stiller_befehl(zeile):
                return "", "", ""  # STILL: nur Protokoll, keine Live-Zeile
        if item.get("status") == "failed":
            zusatz = f" (Code {code})" if type(code) is int else ""
            return "hinweis", "werkzeug", f"Werkzeugaufruf fehlgeschlagen{zusatz}."
        if art == "command_execution" and type(code) is int and code != 0:
            return "hinweis", "werkzeug", f"Befehl endete mit Code {code}."
    return "", "", ""


def startzeile(nummer, ausfuehrer: str, projekt: str, jetzt: datetime | None = None) -> str:
    uhr = (jetzt or datetime.now()).strftime("%H:%M:%S")
    kennung = f"Auftrag {nummer}" if nummer is not None else "Auftrag"
    return f"{kennung} gestartet, Ausführer {ausfuehrer}, Projekt {projekt}, {uhr}"


def _laufzeit_text(sekunden: float) -> str:
    sekunden = max(0, int(sekunden))
    minuten, rest = divmod(sekunden, 60)
    return f"{minuten} min {rest} s" if minuten else f"{rest} s"


def fertigzeile(nummer, ausfuehrer: str, laufzeit_s: float, ok: bool,
                abgebrochen: bool = False) -> str:
    kennung = f"Auftrag {nummer}" if nummer is not None else "Auftrag"
    return (f"{kennung} fertig, Ausführer {ausfuehrer}, Laufzeit {_laufzeit_text(laufzeit_s)}, "
            f"Ergebnis {'abgebrochen' if abgebrochen else 'ok' if ok else 'Fehler'}")

