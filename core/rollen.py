"""Projektrollen und gemessene Qualität, verwaltet durch CWB."""

import hashlib
import hmac
import json
import logging
import os
import sqlite3
import sys
from contextlib import closing, contextmanager
from pathlib import Path
import re
from uuid import uuid4

if __package__:
    from . import datenordner, pfade
else:
    import datenordner
    import pfade

log = logging.getLogger("cwb.rollen")

ROLLEN = ("bauen", "pruefen", "testen", "installieren", "dienst_neustart", "entwerfen")
MESSUNGEN = {"tests", "pruefer", "app_abgestuerzt", "rueckfragen"}
KOPF = re.compile(r"^\s*#?\s*Rolle\s*[:=]\s*(.*?)\s*$", re.I)
MODELL = re.compile(r"[\w./:+ -]{1,120}")


def rolle(text):
    rollen = [m[1].casefold().replace("ü", "ue")
              for z in text.splitlines()[:8] if (m := KOPF.fullmatch(z))]
    if not rollen:
        return "bauen"
    if len(rollen) != 1 or rollen[0] not in ROLLEN:
        raise ValueError("In der Auftragskopfzeile ist genau eine gültige Rolle erforderlich.")
    return rollen[0]


def ordner(projekt):
    basis = (datenordner.datenordner() if sys.platform == "win32"
             else Path(pfade.EINSTELLUNGEN_DATEI).parent).resolve()
    projekt = Path(projekt).resolve()
    if basis.is_relative_to(projekt):
        raise ValueError("CWB-Rollendaten brauchen einen Datenordner außerhalb des Projekts.")
    return basis / "rollen" / hashlib.sha256(os.path.normcase(str(projekt)).encode()).hexdigest()


def matrix_pruefen(daten):
    if not isinstance(daten, dict) or set(daten) - set(ROLLEN):
        raise ValueError("Ungültige Rollenmatrix.")
    if any(not isinstance(liste, list) or any(
        not isinstance(name, str) or not MODELL.fullmatch(name) or not name.strip()
        for name in liste
    ) for liste in daten.values()):
        raise ValueError("Jede Rolle braucht eine Liste von Ausführern oder Modell-IDs.")
    return {r: list(dict.fromkeys(n.strip() for n in daten.get(r, []))) for r in ROLLEN}


def matrix(pfad):
    try:
        return matrix_pruefen(json.loads((pfad / "rollen.json").read_text(encoding="utf-8")))
    except FileNotFoundError:
        return None


@contextmanager
def konto(pfad):
    pfad.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(pfad / "qualitaet.sqlite3")) as db, db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("""CREATE TABLE IF NOT EXISTS messung (
            auftrag TEXT, modell TEXT, rolle TEXT, signale TEXT, zurueckgesetzt INTEGER DEFAULT 0,
            PRIMARY KEY (auftrag, modell, rolle))""")
        db.execute("""CREATE TABLE IF NOT EXISTS sperre (
            modell TEXT, rolle TEXT, PRIMARY KEY (modell, rolle))""")
        db.execute("CREATE TABLE IF NOT EXISTS bruecke (nummer TEXT PRIMARY KEY, antwort TEXT)")
        yield db


def grund(projekt, r, ausfuehrer, modell=""):
    if not isinstance(projekt, (str, Path)):
        return ""
    try:
        pfad = ordner(projekt)
        regeln = matrix(pfad)
        namen = {n.casefold() for n in (ausfuehrer, modell) if n}
        if regeln is not None and not namen.intersection(n.casefold() for n in regeln[r]):
            return f"{ausfuehrer} ist für die Rolle {r} nicht eingetragen."
        if (pfad / "qualitaet.sqlite3").exists():
            with closing(sqlite3.connect(pfad / "qualitaet.sqlite3")) as db:
                if any(db.execute("SELECT 1 FROM sperre WHERE modell=? AND rolle=?", (n, r))
                       .fetchone() for n in namen):
                    return f"Qualitätskonto sperrt {modell or ausfuehrer} für {r}."
        return ""
    except (OSError, sqlite3.Error, ValueError):
        log.exception("Rollenprüfung fehlgeschlagen")
        return "Rollenregeln konnten nicht geprüft werden."


def auftragsgrund(projekt, text, ausfuehrer, modell=""):
    try:
        return grund(projekt, rolle(text), ausfuehrer, modell)
    except ValueError as fehler:
        return str(fehler)


def teststatus(code):
    if isinstance(code, (int, str)) and re.fullmatch(r"-?\d+", str(code)):
        return str(code) == "0"
    return None


def aktion_rolle(aktion):
    if aktion.name in ("dienst_neustart", "dienstneustart"):
        return "dienst_neustart"
    if aktion.freigabepflichtig:
        return "installieren"
    return aktion.art


def _grenze(werte, schluessel, standard, maximum):
    wert = werte.get("qualitaet_" + schluessel)
    return wert if type(wert) is int and 1 <= wert <= maximum else standard


def _konto_auswerten(db, modell, r):
    ergebnisse = []
    for (roh,) in db.execute("""SELECT signale FROM messung
          WHERE modell=? AND rolle=? AND zurueckgesetzt=0 ORDER BY rowid DESC""", (modell, r)):
        signale = json.loads(roh)
        if signale:
            ergebnisse.append(all(signale.values()))
    folge = next((i for i, ok in enumerate(ergebnisse) if ok), len(ergebnisse))
    return len(ergebnisse), sum(ergebnisse), folge


def _sperre_pruefen(db, modell, r):
    anzahl, gut, folge = _konto_auswerten(db, modell, r)
    werte = pfade.einstellungen_lesen()
    if (folge >= _grenze(werte, "fehlschlaege", 3, 1000)
            or (anzahl >= _grenze(werte, "mindestauftraege", 5, 10000)
                and 100 * gut < _grenze(werte, "mindestquote", 70, 100) * anzahl)):
        neu = db.execute("INSERT OR IGNORE INTO sperre VALUES (?, ?)", (modell, r)).rowcount
        if neu:
            return f"Qualitätskonto: {modell} für {r} gesperrt ({gut}/{anzahl} erfolgreich)."
    return ""


def erfassen(projekt, text, ausfuehrer, modell, signale, auftrag=None):
    if not isinstance(projekt, (str, Path)):
        return "", ""
    try:
        pfad = ordner(projekt)
        r = rolle(text)
        modell = (modell or ausfuehrer).casefold()
        auftrag = auftrag or uuid4().hex
        with konto(pfad) as db:
            neu = db.execute("INSERT OR IGNORE INTO messung VALUES (?, ?, ?, ?, 0)",
                             (auftrag, modell, r, json.dumps(signale))).rowcount
            return auftrag, _sperre_pruefen(db, modell, r) if neu else ""
    except (OSError, sqlite3.Error, ValueError):
        log.exception("Qualitätsmessung konnte nicht gespeichert werden")
        return "", ""


def _brett(pfad, db):
    regeln = matrix(pfad)
    zeilen = ["Rollen und Qualität"]
    if regeln is None:
        zeilen.append("Standardmatrix")
    for r in ROLLEN:
        erlaubt = (", ".join(regeln[r]) or "keine Ausführer"
                   if regeln is not None else "alle konfigurierten Ausführer")
        zeilen.append(f"{r} — {erlaubt}")
        for (modell,) in db.execute("SELECT DISTINCT modell FROM messung WHERE rolle=? ORDER BY modell", (r,)):
            anzahl, gut, folge = _konto_auswerten(db, modell, r)
            gesperrt = db.execute("SELECT 1 FROM sperre WHERE modell=? AND rolle=?", (modell, r)).fetchone()
            zeilen.append(f"  {modell} — {gut}/{anzahl} erfolgreich, {folge} Fehlschläge in Folge"
                          + (" · GESPERRT" if gesperrt else ""))
    return "\n".join(zeilen)


def verwalten(projekt, befehl, nummer=None):
    """Nur aus dem Connector-Transport oder einer lokalen UI-Aktion aufrufen."""
    try:
        pfad = ordner(projekt)
        if not isinstance(befehl, dict):
            raise ValueError("Rollenbefehl muss ein JSON-Objekt sein.")
        with konto(pfad) as db:
            if nummer is not None:
                alt = db.execute("SELECT antwort FROM bruecke WHERE nummer=?", (str(nummer),)).fetchone()
                if alt:
                    return alt[0]
            art = befehl.get("aktion")
            if art == "setzen":
                regeln = matrix_pruefen(befehl.get("rollen"))
                temp = pfad / (uuid4().hex + ".tmp")
                try:
                    temp.write_text(json.dumps(regeln, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
                    temp.replace(pfad / "rollen.json")
                finally:
                    temp.unlink(missing_ok=True)
            elif art in ("entsperren", "messen"):
                r, modell = befehl.get("rolle"), befehl.get("modell")
                if (r not in ROLLEN or not isinstance(modell, str)
                        or not modell.strip() or not MODELL.fullmatch(modell)):
                    raise ValueError("Gültige Rolle und Modell-ID erforderlich.")
                modell = modell.strip().casefold()
                if art == "entsperren":
                    db.execute("DELETE FROM sperre WHERE modell=? AND rolle=?", (modell, r))
                    db.execute("UPDATE messung SET zurueckgesetzt=1 WHERE modell=? AND rolle=?", (modell, r))
                else:
                    _nachtragen(db, befehl, modell, r)
            elif art != "status":
                raise ValueError("Unbekannter Rollenbefehl.")
            antwort = _brett(pfad, db)
            if nummer is not None:
                db.execute("INSERT INTO bruecke VALUES (?, ?)", (str(nummer), antwort))
            return antwort
    except (OSError, sqlite3.Error, ValueError) as fehler:
        log.warning("Rollenbefehl abgelehnt: %s", type(fehler).__name__)
        return f"Rollenbefehl abgelehnt. {fehler}" if isinstance(fehler, ValueError) else (
            "Rollenbefehl fehlgeschlagen. Details im CWB-Log.")


def _nachtragen(db, befehl, modell, r):
    auftrag, signal, wert = (befehl.get(n) for n in ("auftrag", "signal", "wert"))
    if not isinstance(auftrag, str) or not isinstance(signal, str) or signal not in MESSUNGEN or type(wert) is not bool:
        raise ValueError("Auftragskennung, Messsignal und boolescher Messwert erforderlich.")
    zeile = db.execute("SELECT signale, zurueckgesetzt FROM messung WHERE auftrag=? AND modell=? AND rolle=?",
                       (auftrag, modell, r)).fetchone()
    if zeile is None:
        raise ValueError("Auftrag für dieses Modell und diese Rolle nicht gefunden.")
    signale = json.loads(zeile[0])
    signale[signal] = not wert if signal in ("app_abgestuerzt", "rueckfragen") else wert
    db.execute("UPDATE messung SET signale=? WHERE auftrag=? AND modell=? AND rolle=?",
               (json.dumps(signale), auftrag, modell, r))
    if not zeile[1]:
        _sperre_pruefen(db, modell, r)


def brueckenbefehl(projekt, projektname, roh):
    """Prüft eine vom Rollenverwalter signierte Nachricht aus dem Connector."""
    try:
        if len(roh) > 16000:
            raise ValueError
        nachricht = json.loads(roh)
        if not isinstance(nachricht, dict):
            raise ValueError
        signatur = nachricht.pop("signatur", None)
        nonce = nachricht.get("nonce")
        if (not isinstance(signatur, str) or not re.fullmatch(r"[a-f0-9]{64}", signatur)
                or not isinstance(nonce, str) or not re.fullmatch(r"[a-f0-9]{32}", nonce)
                or nachricht.get("projekt") != projektname):
            raise ValueError
        schluesseldatei = ordner(projekt).parent / "bruecke.hmac"
        schluessel = bytes.fromhex(schluesseldatei.read_text(encoding="ascii").strip())
        if len(schluessel) != 32:
            raise ValueError
        kanonisch = json.dumps(nachricht, sort_keys=True, ensure_ascii=False,
                               separators=(",", ":"), allow_nan=False).encode("utf-8")
        erwartet = hmac.new(schluessel, kanonisch, hashlib.sha256).hexdigest()
        if not hmac.compare_digest(signatur, erwartet):
            raise ValueError
        return verwalten(projekt, nachricht.get("befehl"), nonce)
    except (OSError, ValueError, RecursionError):
        log.warning("Rollenbefehl der Brücke ohne gültige Autorisierung")
        return "Rollenbefehl abgelehnt. Gültige Signatur für dieses Projekt erforderlich."
