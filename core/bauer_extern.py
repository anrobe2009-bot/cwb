"""Externe Bauer: Codex sowie Kimi, MiniMax, Ergo, DeepSeek und OpenRouter.

Alle laufen über das Codex-Programm mit einem Berechtigungsprofil im
Projektordner. Die OpenRouter-Bauer bekommen ein eigenes, privates CODEX_HOME mit
OpenRouter als Anbieter; der Schlüssel wird nur beim Start aus der Schlüsseldatei
in die Umgebung des Kindprozesses gelegt und nie geloggt oder zurückgegeben.
Der Prozess läuft in einer eigenen Prozessgruppe; Abbruch trifft nur diese Gruppe.
"""

import json
import logging
import math
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
from contextlib import ExitStack
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

if __package__:
    from . import openrouter_kosten, stammwissen
    from . import auftragswerkzeuge as aw
    from .hintergrund import monitor_zeilen
    from .fremdbauer_anzeige import ereignis_uebersetzen
    from . import meldungsklassen as mk
    from . import fehlerbilanz as fb
    from .datenordner import datenordner, tempordner
    from .pfade import einstellungen_lesen
    from .revolver import (START_AUSFALL_SEKUNDEN, bauer_aus_grund, freigabezeit_aus_text,
                           limit_erkannt, qualitaet_gesperrt)
    from .ergo_routing import ergo_routing
else:
    import openrouter_kosten
    import stammwissen
    import auftragswerkzeuge as aw
    from hintergrund import monitor_zeilen
    from fremdbauer_anzeige import ereignis_uebersetzen
    import meldungsklassen as mk
    import fehlerbilanz as fb
    from datenordner import datenordner, tempordner
    from pfade import einstellungen_lesen
    from revolver import (START_AUSFALL_SEKUNDEN, bauer_aus_grund, freigabezeit_aus_text,
                          limit_erkannt, qualitaet_gesperrt)
    from ergo_routing import ergo_routing

log = logging.getLogger("cwb.bauer_extern")

# Nur der Pfad steht im Code, der Inhalt wird nie angezeigt.
SCHLUESSELDATEI = (datenordner() if sys.platform == "win32" else Path.home() / ".config" / "cwb") / "openrouter.key"
CODEX_PROGRAMM = "codex"


def _codex_programm(werte: dict) -> str:
    wert = werte.get("codex_programm") or CODEX_PROGRAMM
    return str(Path(wert).expanduser())


def _schluesseldatei(werte: dict) -> Path:
    wert = werte.get("openrouter_schluesseldatei")
    return Path(wert).expanduser() if wert else SCHLUESSELDATEI

ZEITGRENZE_S = 20 * 60
SCHLUESSEL_VARIABLE = "OPENROUTER_API_KEY"
OPENROUTER_BASIS_URL = "https://openrouter.ai/api/v1"
OPENROUTER_MODELL = "openrouter_modell"
OPENROUTER_KOSTEN = "OpenRouter rechnet pro Nutzung ab. CWB erhält keinen Rechnungsbetrag."
# Zusatzordner für `Rechte=erweitert` (nur auf Wunsch in der Kopfzeile des Auftrags).
ERWEITERTE_ORDNER = ()
KOPF_ZEILEN_MAX = 6
VOLLE_RECHTE_SCHLUESSEL = "externe_ausfuehrer_volle_rechte"
CODEX_IMMER_VOLL_SCHLUESSEL = "codex_immer_voll"
AUSFUEHRER_KOPF_MUSTER = re.compile(
    r"^[ \t]*#?[ \t]*Ausf(?:ü|ue)hrer[ \t]*:[ \t]*([^\s.#]+)"
    r"\.[ \t]+(?P<rechte>Rechte[ \t]*=.*)$", re.IGNORECASE)
_RECHTE_MUSTER = re.compile(
    r"\bRechte[ \t]*=[ \t]*(normal|erweitert|voll)(?=[,;|\s]|\.(?:\s|$)|$)",
    re.IGNORECASE)
_SANDBOX_MELDUNG_MUSTER = re.compile(
    r"permission denied|read.only file system|sandbox (?:denied|blocked)|"
    r"bash ohne wirksame freigabe|befehl nicht ausgeführt",
    re.IGNORECASE)
_PFAD_MUSTER = re.compile(r"""['"`](/[^'"`\s]+)['"`]|(?<![\w.])(/[\w.@+~-]+(?:/[\w.@+~-]+)*)""")

# bauer -> OpenRouter-Modell (None = Codex mit eigenem Konto, Standardmodell)
BAUER = {
    "codex": None,
    "kimi": "moonshotai/kimi-k3.1-pro",
    "minimax": "minimax/minimax-m3",
    "ergo": "amazon/ergo-1.0",
    "deepseek": "deepseek/deepseek-v4-pro-0813",
}
BAUER_NAMEN = {"codex": "Codex", "kimi": "Kimi", "minimax": "MiniMax", "ergo": "Ergo",
               "deepseek": "DeepSeek", "openrouter": "OpenRouter"}


@dataclass
class Ergebnis:
    text: str = ""
    exitcode: int | None = None
    laufzeit_s: float = 0.0
    grund: str = ""  # leer bei Erfolg, sonst kurzer Fehlergrund ohne Geheimnisse
    limit: bool = False
    freigabe: object = None  # datetime, wenn die Limit-Meldung eine Rueckkehrzeit nennt
    rechte_protokoll: str = ""
    vertrauensstufe: str = ""
    hintergrund_beendet: str = ""
    werkzeughinweise: tuple[str, ...] = ()
    vertrauensabsenkungen: tuple[str, ...] = ()
    bilanz: dict = field(default_factory=dict)  # Fehlerbilanz (core/fehlerbilanz.py)
    nur_drosselung: bool = False


def _home_schreiben(ordner: Path, modell: str, basis_url: str) -> None:
    text = (
        f"model = {json.dumps(modell)}\n"
        'model_provider = "openrouter"\n\n'
        '[model_providers.openrouter]\n'
        'name = "OpenRouter"\n'
        f"base_url = {json.dumps(basis_url)}\n"
        f'env_key = "{SCHLUESSEL_VARIABLE}"\n'
        'wire_api = "responses"\n'
    )
    if basis_url != OPENROUTER_BASIS_URL:
        text += "\n[features]\nenable_request_compression = false\n"
    with (ordner / "config.toml").open("x", encoding="utf-8") as datei:
        datei.write(text)


def _schluessel_lesen(datei: Path) -> str:
    try:
        schluessel = datei.expanduser().read_text(encoding="utf-8").strip()
    except FileNotFoundError:
        raise ValueError("OpenRouter-Schlüsseldatei fehlt.") from None
    except (OSError, ValueError):
        raise ValueError("OpenRouter-Schlüsseldatei nicht lesbar.") from None
    if not schluessel:
        raise ValueError("OpenRouter-Schlüsseldatei ist leer.")
    return schluessel


def openrouter_modell(werte: dict, text: str = "") -> str:
    """Liest die Modell-ID aus der Kopfzeile oder den Einstellungen."""
    for zeile in text.splitlines()[:KOPF_ZEILEN_MAX]:
        treffer = re.fullmatch(r"[ \t]*Modell[ \t]*:[ \t]*(\S+)[ \t]*",
                               zeile, re.IGNORECASE)
        if treffer:
            return treffer.group(1)
    modell = werte.get(OPENROUTER_MODELL)
    return modell.strip() if isinstance(modell, str) else ""


def openrouter_startgrund(werte: dict, text: str) -> str:
    """Prüft die Voraussetzungen vor dem Sicherungspunkt."""
    if not openrouter_modell(werte, text):
        return "OpenRouter-Modell fehlt. Modell in den Einstellungen oder mit 'Modell: …' angeben."
    try:
        _schluessel_lesen(SCHLUESSELDATEI)
    except ValueError as fehler:
        return str(fehler)
    return "" if shutil.which(_codex_programm(werte)) else "Codex ist nicht installiert."


def _kind_umgebung(modell: str, schluessel: str, routing: ExitStack) -> tuple[dict, Path]:
    """Kopie der Umgebung mit neuem CODEX_HOME und Schlüssel; Home gehört dem Aufrufer."""
    home = Path(tempfile.mkdtemp(dir=tempordner(), prefix="cwb_bauer_home_"))
    try:
        basis_url = OPENROUTER_BASIS_URL
        if modell == BAUER["ergo"]:
            basis_url, schluessel = routing.enter_context(ergo_routing(schluessel))
        _home_schreiben(home, modell, basis_url)
    except OSError:
        shutil.rmtree(home, ignore_errors=True)
        raise ValueError("OpenRouter-Home nicht einrichtbar.") from None
    umgebung = dict(os.environ)
    if modell == BAUER["ergo"]:
        ausnahmen = umgebung.get("no_proxy") or umgebung.get("NO_PROXY", "")
        umgebung["NO_PROXY"] = umgebung["no_proxy"] = ",".join(
            filter(None, (ausnahmen, "127.0.0.1")))
    umgebung["CODEX_HOME"] = str(home)
    umgebung[SCHLUESSEL_VARIABLE] = schluessel
    return umgebung, home


def rechte_aus_kopfzeile(text: str) -> str:
    """Liest die Stufe aus einer Kopfzeile oder der kombinierten Ausführerzeile."""
    for zeile in (text or "").removeprefix(aw.KONTINGENT_VORSPANN).split("\n")[:KOPF_ZEILEN_MAX]:
        ausfuehrer = AUSFUEHRER_KOPF_MUSTER.match(zeile)
        if ausfuehrer:
            treffer = _RECHTE_MUSTER.match(ausfuehrer["rechte"])
        elif zeile.lstrip("# \t").lower().startswith("kopfzeile:"):
            treffer = _RECHTE_MUSTER.search(zeile)
        else:
            continue
        if treffer:
            return treffer.group(1).lower()
    return "normal"


def _erweiterte_ordner() -> list[str]:
    """Die zusätzlich schreibbaren Ordner, soweit sie auf diesem Rechner existieren."""
    vorhanden = []
    if sys.platform == "win32":
        return vorhanden
    for eintrag in ERWEITERTE_ORDNER:
        ordner = Path(eintrag).expanduser()
        if ordner.is_dir():
            vorhanden.append(str(ordner))
        else:
            log.info("Erweiterte Rechte: Ordner fehlt, ausgelassen: %s", ordner)
    return vorhanden


def befehl_bauen(modell: str | None, projektordner: Path, ausgabedatei: Path,
                 rechte: str, werkzeuge: aw.Werkzeugzettel, *,
                 programm: str | None = None) -> list[str]:
    """Codex bekommt ein natives Profil mit getrennten Datei- und Netzrechten."""
    wahl = ["-m", modell] if modell else []
    netz = rechte == "voll" and werkzeuge.erlaubt(aw.NETZ)
    ausserhalb = rechte != "normal" and werkzeuge.erlaubt(aw.AUSSERHALB)
    lesen = werkzeuge.erlaubt(aw.LESEN)
    schreiben = werkzeuge.erlaubt(aw.AENDERN)
    shell = any(werkzeuge.erlaubt(zettel) for zettel in (aw.LESEN, aw.BAUEN, aw.NETZ))
    projekt = str(projektordner.resolve())
    pfade = {":minimal": "read"}
    if ausserhalb and rechte == "voll":
        pfade[":root"] = "write" if schreiben else "read"
    elif ausserhalb:
        for ordner in _erweiterte_ordner():
            pfade[ordner] = "write" if schreiben else "read"
    if schreiben or lesen:
        pfade[projekt] = "write" if schreiben else "read"
    elif ausserhalb:
        pfade[projekt] = "deny"
    wissen_ordner = stammwissen.ordner()
    if (schreiben or lesen) and wissen_ordner.is_dir():
        pfade[str(wissen_ordner)] = "read"
    dateiregeln = ", ".join(f"{json.dumps(pfad, ensure_ascii=False)}={json.dumps(zugriff)}"
                           for pfad, zugriff in pfade.items())
    regeln = [
        'default_permissions="cwb_auftrag"',
        f"permissions.cwb_auftrag.filesystem={{{dateiregeln}}}",
        f"permissions.cwb_auftrag.network.enabled={str(netz).lower()}",
        'approval_policy="never"',
        'web_search=' + ('"live"' if netz else '"disabled"'),
        "mcp_servers={}",
        "plugins={}",
        "features.apps=false",
        "features.plugins=false",
        "features.hooks=false",
        "features.multi_agent=false",
        "features.multi_agent_v2=false",
        f"features.shell_tool={str(shell).lower()}",
        f"features.unified_exec={str(shell).lower()}",
    ]
    optionen = [argument for regel in regeln for argument in ("-c", regel)]
    konfiguration = ["--ignore-user-config"] if modell is None else []
    return [programm or CODEX_PROGRAMM, "exec", *wahl, "--strict-config",
            "--ignore-rules", *konfiguration, *optionen, "-C", projekt, "--ephemeral",
            "--skip-git-repo-check", "--color", "never", "--json",
            "-o", str(ausgabedatei), "-"]

def _beenden(prozess) -> None:
    """Nur die eigene Prozessgruppe des Kindes, nie die des Aufrufers."""
    if sys.platform == "win32":
        if prozess.poll() is not None:
            return
        try:
            subprocess.run(["taskkill", "/PID", str(prozess.pid), "/T", "/F"],
                           check=True, capture_output=True, timeout=15,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except (OSError, subprocess.SubprocessError):
            try:
                if prozess.poll() is None:
                    prozess.terminate()
            except OSError as fehler:
                log.warning("Windows-Prozess nicht beendbar: %s", fehler)
        try:
            prozess.wait(timeout=3)
        except subprocess.TimeoutExpired:
            try:
                prozess.kill()
                prozess.wait(timeout=3)
            except (OSError, subprocess.TimeoutExpired) as fehler:
                log.warning("Windows-Prozess nicht beendbar: %s", fehler)
        return
    try:
        gruppe = os.getpgid(prozess.pid)
        if gruppe == os.getpgrp():
            log.error("Abbruch verweigert: Kind teilt die Gruppe des Aufrufers.")
            prozess.terminate()
            return
        os.killpg(gruppe, signal.SIGTERM)
    except ProcessLookupError:
        return
    except Exception as fehler:  # noqa: BLE001
        log.warning("Gruppe nicht beendbar: %s", fehler)
        return
    try:
        prozess.wait(timeout=3)
    except Exception:  # noqa: BLE001
        try:
            os.killpg(gruppe, signal.SIGKILL)
            prozess.wait(timeout=3)
        except Exception as fehler:  # noqa: BLE001
            log.warning("Gruppe nicht hart beendbar: %s", fehler)


def verfuegbare_bauer(schluesseldatei: Path | str | None = None,
                      codex_pfad: str | None = None) -> list[str]:
    """Welche Bauer mit festem Modell oder eigenem Konto nutzbar sind."""
    werte = (einstellungen_lesen() if codex_pfad is None or schluesseldatei is None else {})
    codex = codex_pfad if codex_pfad is not None else shutil.which(_codex_programm(werte))
    if not codex:
        return []
    frei = ["codex"]
    datei = Path(schluesseldatei) if schluesseldatei is not None else _schluesseldatei(werte)
    try:
        if datei.expanduser().is_file() and datei.expanduser().stat().st_size > 0:
            frei += [name for name, modell in BAUER.items() if modell]
    except OSError:
        log.warning("Schlüsseldatei nicht prüfbar.")
    return frei


def _zeitgrenze(werte):
    try:
        sekunden = float(werte.get("revolver_zeitgrenze_minuten", ZEITGRENZE_S / 60)) * 60
    except (TypeError, ValueError, OverflowError):
        return ZEITGRENZE_S
    return sekunden if math.isfinite(sekunden) and sekunden > 0 else ZEITGRENZE_S


_KONTINGENT_LEER = re.compile(
    r"usage[ _-]limit|hit your limit|quota (?:exceeded|exhausted)|"
    r"kontingent (?:ist )?erschöpft|out of (?:extra )?usage", re.I)


def _cli_diagnose(zeile):
    """Behalte nur feste Kategorien aus CLI-Fehlerereignissen."""
    meldung = zeile
    try:
        ereignis = json.loads(zeile)
    except ValueError:
        kopf = re.match(r"^(?:\d{4}-.*?\s)?(?:error|fatal|warn)\b",
                        zeile.strip(), re.IGNORECASE)
        if not kopf:
            if re.match(r"^\s*(?:you(?:'ve| have) hit your limit|usage limit|"
                        r"rate limit|quota exceeded|too many requests)\b",
                        zeile, re.IGNORECASE):
                return "HTTP-/Kontingentlimit", freigabezeit_aus_text(zeile, datetime.now())
            return "", None
        meldung = zeile.strip()[kopf.end():]
    else:
        if not isinstance(ereignis, dict):
            return "", None
        typ = ereignis.get("type")
        if typ == "item.completed":
            item = ereignis.get("item") or {}
            if item.get("status") == "failed" and item.get("type") in {
                    "file_change", "command_execution", "mcp_tool_call"}:
                return "Schreib-/Werkzeugfehler", None
        if typ not in {"error", "turn.failed"}:
            return "", None
        fehler = ereignis.get("error")
        text = ereignis.get("message") or (fehler.get("message") if isinstance(fehler, dict) else fehler)
        meldung = text if isinstance(text, str) else zeile
    if limit_erkannt(zeile, 1) or re.search(r"\b(?:429|402)\b", zeile):
        return "HTTP-/Kontingentlimit", freigabezeit_aus_text(meldung, datetime.now())
    if re.search(r"\b(?:401|invalid[_ -]api[_ -]key)\b", meldung, re.IGNORECASE):
        return "Schlüssel abgelehnt", None
    if re.search(r"model_not_found|unsupported model|model.*(?:unavailable|not found)",
                 zeile, re.IGNORECASE):
        return "Modellfehler", None
    if re.search(r"permission denied|read.only file system|apply_patch|sandbox",
                 zeile, re.IGNORECASE):
        return "Schreib-/Werkzeugfehler", None
    if re.search(r"timed out|timeout|deadline|context.length", zeile, re.IGNORECASE):
        return "Zeit-/Kontextgrenze der CLI oder API", None
    return "Nicht klassifizierter CLI-Fehler", None


def sandbox_befund(zeile: str) -> tuple[str, str] | None:
    """Erkennt eine von der Sandbox blockierte Aktion in einer CLI-Zeile.
    Rückgabe: (kurzer Grund, betroffener Pfad) oder None."""
    try:
        ereignis = json.loads(zeile)
    except ValueError:
        if not re.match(r"^(?:\d{4}-.*?\s)?(?:error|fatal|warn)\b", zeile.strip(),
                        re.IGNORECASE):
            return None
        text = zeile
    else:
        if not isinstance(ereignis, dict):
            return None
        typ = ereignis.get("type")
        if typ == "item.completed":
            item = ereignis.get("item") or {}
            if not isinstance(item, dict) or item.get("type") != "command_execution":
                return None
            if item.get("status") != "failed" and item.get("exit_code") in (None, 0):
                return None
            text = str(item.get("aggregated_output") or "")
        elif typ in {"error", "turn.failed"}:
            fehler = ereignis.get("error")
            meldung = ereignis.get("message") or (
                fehler.get("message") if isinstance(fehler, dict) else fehler)
            text = meldung if isinstance(meldung, str) else zeile
        else:
            return None
    treffer = _SANDBOX_MELDUNG_MUSTER.search(text)
    if not treffer:
        return None
    wort = treffer.group(0).lower()
    if wort.startswith("read"):
        grund = "Dateisystem schreibgeschützt"
    elif wort.startswith("permission"):
        grund = "Zugriff verweigert"
    elif wort.startswith("sandbox"):
        grund = "Sandbox hat die Aktion gesperrt"
    else:
        grund = treffer.group(0)
    pfad = _PFAD_MUSTER.search(text)
    return grund, (pfad.group(1) or pfad.group(2)) if pfad else "Pfad unbekannt"


def _item(zeile: str):
    try:
        ereignis = json.loads(zeile)
    except (ValueError, RecursionError):
        return None
    item = ereignis.get("item") if isinstance(ereignis, dict) else None
    if (not isinstance(item, dict) or ereignis.get("type") != "item.completed"
            or item.get("type") != "command_execution"):
        return None
    return item


def _ist_befehl(zeile: str) -> bool:
    return _item(zeile) is not None


def _befehl_erfassen(zeile: str, bilanz) -> None:
    """Trägt einen beendeten Codex-Befehl ins Ereignisprotokoll ein: Erfolg oder
    Fehlschlag mit Klasse (core/meldungsklassen.py). Nichts davon wird live gezeigt."""
    item = _item(zeile)
    if item is None:
        return
    befehl = str(item.get("command") or "")
    code = item.get("exit_code")
    if type(code) is int:
        bilanz.test_ergebnis(befehl, code == 0)
    if code in (0, None) and item.get("status") != "failed":
        bilanz.erfolg(befehl)
        return
    klasse = mk.befehl_klasse(befehl, code, str(item.get("aggregated_output") or ""))
    bilanz.ereignis("befehl", klasse, f"Befehl endete mit Code {code}: {fb.kuerzen(befehl, 60)}",
                    befehl, code)


def _werkzeugverstoss(zeile: str, werkzeuge: aw.Werkzeugzettel, rechte: str,
                      projekt: Path) -> tuple[str, str, bool] | None:
    """Liefert Kennung, Grund und ob der unerlaubte Vorgang ausgeführt wurde."""
    try:
        ereignis = json.loads(zeile)
    except ValueError:
        return None
    if not isinstance(ereignis, dict) or ereignis.get("type") != "item.completed":
        return None
    item = ereignis.get("item")
    if not isinstance(item, dict):
        return None
    art = item.get("type")
    kennung = str(item.get("id") or "")
    netz = werkzeuge.erlaubt(aw.NETZ) and rechte == "voll"
    ausserhalb = werkzeuge.erlaubt(aw.AUSSERHALB) and rechte != "normal"
    status = item.get("status")
    if art == "web_search" and not netz:
        # Codex meldet abgeschlossene Websuchen ohne eigenen Item-Status.
        ausgefuehrt = status in (None, "completed")
        return kennung, "Netzzugriff ohne wirksame Freigabe", ausgefuehrt
    if art == "file_change":
        ausgefuehrt = status == "completed"
        if not werkzeuge.erlaubt(aw.AENDERN):
            return kennung, "Dateiänderung ohne wirksame Freigabe", ausgefuehrt
        if not ausserhalb:
            for aenderung in item.get("changes") or []:
                pfad = aenderung.get("path") if isinstance(aenderung, dict) else None
                if isinstance(pfad, str) and aw.ausserhalb(projekt, pfad):
                    return kennung, "Dateiänderung außerhalb des Projekts", ausgefuehrt
    if art != "command_execution" or (item.get("exit_code") in (0, None)
                                      and item.get("status") != "failed"):
        return None
    ausgabe = str(item.get("aggregated_output") or "")
    if not netz and aw.netz_blockiert(ausgabe):
        return kennung, "Netzzugriff von der Sandbox blockiert", False
    if aw.dateizugriff_blockiert(ausgabe):
        pfade = [a or b for a, b in _PFAD_MUSTER.findall(ausgabe)]
        if not ausserhalb and any(aw.ausserhalb(projekt, pfad) for pfad in pfade):
            return kennung, "Dateizugriff außerhalb des Projekts blockiert", False
        if not werkzeuge.erlaubt(aw.AENDERN) and "read-only file system" in ausgabe.lower():
            return kennung, "Dateiänderung von der Sandbox blockiert", False
    return None


def bauer_ausfuehren(bauer: str, projektordner: Path | str, auftragstext: str,
                     abbruch: threading.Event | None = None, *,
                     schluesseldatei: Path | str | None = None,
                     zeitgrenze_s: float | None = None,
                     starter=subprocess.Popen, bei_start=None, bei_anzeige=None,
                     auftragsnummer=None, hintergrund_abschliessen=None,
                     hintergrund_erfassen=None, vertrauen_hoechstens=None) -> Ergebnis:
    """Führt den Auftrag mit dem gewählten Bauer aus. `starter` ist für Tests tauschbar."""
    if bauer not in BAUER_NAMEN:
        raise ValueError(f"Unbekannter Bauer: {bauer}")
    name = BAUER_NAMEN[bauer]
    werte = einstellungen_lesen()
    try:
        zettel = aw.lesen(auftragstext)
    except ValueError as fehler:
        return Ergebnis(grund=str(fehler))
    if zeitgrenze_s is None:
        zeitgrenze_s = _zeitgrenze(werte)
    grund = bauer_aus_grund(name, werte)
    if grund:
        return Ergebnis(grund=grund)
    projekt = Path(projektordner)
    if not projekt.is_dir():
        raise ValueError("Projektordner existiert nicht.")
    abbruch = abbruch or threading.Event()
    beginn = time.monotonic()
    modell = openrouter_modell(werte, auftragstext) if bauer == "openrouter" else BAUER[bauer]
    if bauer == "openrouter" and not modell:
        return Ergebnis(grund="OpenRouter-Modell fehlt.")
    if modell == BAUER["ergo"] and "Ergo" in qualitaet_gesperrt(auftragstext, werte):
        return Ergebnis(grund="Qualitätsschutz sperrt Ergo für den Auftrag.")
    umgebung = dict(os.environ)
    home = None
    arbeit = Path(tempfile.mkdtemp(dir=tempordner(), prefix="cwb_bauer_"))
    prozess = None
    rechte_protokoll = ""
    vertrauensstufe = aw.vertrauen_gedeckelt(werte, name, vertrauen_hoechstens)
    vertrauensabsenkungen: list[str] = []
    routing = ExitStack()
    try:
        if modell:
            datei = Path(schluesseldatei) if schluesseldatei is not None else _schluesseldatei(werte)
            try:
                token = _schluessel_lesen(datei)
                grenze = openrouter_kosten.tageslimit(werte)
                grund = openrouter_kosten.pruefen(token, grenze)
                if grund:
                    return Ergebnis(grund=grund)
                naechste_pruefung = time.monotonic() + openrouter_kosten.ABSTAND
                umgebung, home = _kind_umgebung(modell, token, routing)
            except ValueError as fehler:
                return Ergebnis(grund=str(fehler))
        schluessel = umgebung[SCHLUESSEL_VARIABLE] if home is not None else ""
        ausgabedatei = arbeit / "antwort.txt"
        werte = einstellungen_lesen()
        grund = bauer_aus_grund(name, werte)
        if grund or abbruch.is_set():
            return Ergebnis(grund=grund or "Abgebrochen.")
        rechte = rechte_aus_kopfzeile(auftragstext)
        voll_erlaubt = werte.get(VOLLE_RECHTE_SCHLUESSEL) is True
        hinweis = ""
        if rechte == "voll" and not voll_erlaubt:
            rechte = "normal"
            hinweis = " – Rechte=voll ignoriert, Einstellung ist aus."
        elif (rechte != "voll" and voll_erlaubt
              and werte.get(CODEX_IMMER_VOLL_SCHLUESSEL) is True):
            rechte = "voll"
            hinweis = " (Standard)"
        stufe = "standard" if rechte == "normal" else rechte
        vertrauensstufe = aw.vertrauen_gedeckelt(werte, name, vertrauen_hoechstens)
        werkzeuge = aw.Werkzeugzettel(zettel, vertrauensstufe)
        # Erst hier: Rechte und Werkzeugzettel stammen allein aus dem Auftrag.
        eingabetext = stammwissen.mit_vorspann(projekt, auftragstext)
        befehl = befehl_bauen(modell, projekt, ausgabedatei, rechte, werkzeuge, programm=_codex_programm(werte))
        try:
            prozess = starter(befehl, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT, text=True,
                              cwd=str(projekt), env=umgebung,
                              **({} if sys.platform == "win32" else {"start_new_session": True}))
        except FileNotFoundError:
            return Ergebnis(grund="Codex ist nicht installiert.",
                            laufzeit_s=time.monotonic() - beginn)
        except OSError as fehler:
            log.error("Bauer %s nicht startbar: %s", bauer, type(fehler).__name__)
            return Ergebnis(grund="Codex nicht startbar.",
                            laufzeit_s=time.monotonic() - beginn)

        rechte_protokoll = f"Rechte-Stufe: {stufe}{hinweis}"
        log.info("Bauer %s: %s", name, rechte_protokoll)
        sicherheitsfunde = set()
        bilanz = fb.Protokoll()
        if bei_start is not None:
            bei_start()

        diagnosen = {}
        kontingent_leer = threading.Event()
        sandbox_funde: list[tuple[str, str]] = []
        monitor_stopp = (threading.Event()
                         if hintergrund_abschliessen and sys.platform == "linux" else None)
        start_meldung = threading.Event()

        def _lesen() -> None:
            try:
                prozess.stdin.write(eingabetext)
                prozess.stdin.close()
            except (OSError, ValueError):
                pass
            try:
                for zeile in monitor_zeilen(prozess.stdout, monitor_stopp):
                    start_meldung.set()
                    if schluessel:
                        zeile = zeile.replace(schluessel, "[Schlüssel entfernt]")
                    kategorie, freigabe = _cli_diagnose(zeile)
                    if kategorie == "HTTP-/Kontingentlimit" and _KONTINGENT_LEER.search(zeile):
                        kontingent_leer.set()
                    if kategorie:
                        diagnosen[kategorie] = freigabe or diagnosen.get(kategorie)
                    regelverstoss = _werkzeugverstoss(zeile, werkzeuge, rechte, projekt)
                    if regelverstoss:
                        kennung, verstossgrund, ausgefuehrt = regelverstoss
                        fund = (kennung, ausgefuehrt)
                        if fund not in sicherheitsfunde:
                            sicherheitsfunde.add(fund)
                            if ausgefuehrt:
                                bilanz.ereignis("verstoss", mk.Klasse.HINWEIS, verstossgrund)
                                aw.verstoss(auftragsnummer, name, verstossgrund,
                                            absenkungen=vertrauensabsenkungen)
                            else:
                                aw.protokollieren(auftragsnummer, name,
                                                  "Ausführung nicht bestätigt", verstossgrund)
                    befund = sandbox_befund(zeile)
                    if not regelverstoss and not befund:
                        _befehl_erfassen(zeile, bilanz)
                    if regelverstoss and not regelverstoss[2] and not befund:
                        # Verweigert und nicht ausgeführt: STILL, ausser echte Sicherheitssperre.
                        bilanz.ereignis("zugriff", mk.zugriff_klasse(regelverstoss[1], False),
                                        regelverstoss[1])
                    if befund and befund not in sandbox_funde and len(sandbox_funde) < 20:
                        sandbox_funde.append(befund)
                    if not befund and not regelverstoss and '"item.completed"' in zeile:
                        uebersetzt = ereignis_uebersetzen(zeile)
                        if uebersetzt and uebersetzt[1] == "werkzeug" and not _ist_befehl(zeile):
                            bilanz.ereignis("werkzeug", mk.Klasse.HINWEIS, uebersetzt[2])
                    if bei_anzeige is not None and not abbruch.is_set():
                        try:
                            bei_anzeige(zeile.rstrip("\r\n"))
                        except Exception:
                            log.warning("CLI-Zeile konnte nicht an die Anzeige gegeben werden.")
            except (OSError, ValueError):
                pass

        if hintergrund_erfassen:
            hintergrund_erfassen(prozess.pid)
        naechste_aufnahme = time.monotonic() + 1 if hintergrund_erfassen else math.inf
        leser = threading.Thread(target=_lesen, daemon=True)
        leser.start()
        grund = ""
        while prozess.poll() is None:
            jetzt = time.monotonic()
            if hintergrund_erfassen and jetzt >= naechste_aufnahme:
                hintergrund_erfassen(prozess.pid)
                naechste_aufnahme = jetzt + 1
            if abbruch.is_set():
                grund = "Abgebrochen."
            elif jetzt - beginn > zeitgrenze_s:
                grund = "Zeitgrenze überschritten."
            elif (not start_meldung.is_set()
                  and jetzt - beginn > START_AUSFALL_SEKUNDEN):
                grund = "Start-Zeitüberschreitung."
            if not grund and modell and jetzt >= naechste_pruefung:
                grund = openrouter_kosten.pruefen(token, grenze)
                naechste_pruefung = time.monotonic() + openrouter_kosten.ABSTAND
            if grund:
                _beenden(prozess)
                break
            time.sleep(0.1)
        beendet = hintergrund_abschliessen() if hintergrund_abschliessen else ""
        leser.join(timeout=5)
        if leser.is_alive() and monitor_stopp is not None:
            monitor_stopp.set()
            leser.join(timeout=0.25)
        if hintergrund_abschliessen and leser.is_alive():
            log.info("CLI-Ausgabemonitor (PID %d) läuft", prozess.pid)
        laufzeit = time.monotonic() - beginn
        code = prozess.returncode
        try:
            antwort = ausgabedatei.read_text(encoding="utf-8").strip()
            if schluessel:
                antwort = antwort.replace(schluessel, "[Schlüssel entfernt]")
        except OSError:
            antwort = ""
        if not grund and (code != 0 or not antwort):
            log.warning("Bauer %s endete mit Code %s, Antwort leer: %s",
                        bauer, code, not antwort)
            grund = (f"{name if bauer == 'openrouter' else bauer} endete mit Code {code}"
                     + ("" if antwort else " ohne Antwort") + ".")
            if bauer == "openrouter" and diagnosen:
                grund += " Diagnose: " + ", ".join(sorted(diagnosen)) + "."
        beobachtet = dict(diagnosen)
        if grund:
            log.warning("Bauer %s: Laufzeit %.0f s, Code %s, CLI-Diagnose: %s",
                        bauer, laufzeit, code, ", ".join(sorted(beobachtet)) or "keine")
        cli_limit = "HTTP-/Kontingentlimit"
        limit = (grund not in (openrouter_kosten.LIMIT, openrouter_kosten.FEHLER)
                 and not abbruch.is_set()
                 and grund not in {"Zeitgrenze überschritten.", "Start-Zeitüberschreitung."}
                 and (limit_erkannt(antwort, code)
                      or (bool(grund) and cli_limit in beobachtet)))
        freigabe = None
        if limit:
            freigabe = beobachtet.get(cli_limit) or freigabezeit_aus_text(antwort, datetime.now())
        for sandbox_grund, sandbox_pfad in sandbox_funde:
            # Von der Sandbox abgewiesen = nicht ausgeführt = STILL.
            bilanz.ereignis("sandbox", mk.Klasse.STILL, f"Sandbox hat einen Werkzeugzugriff abgewiesen ({sandbox_grund}, {sandbox_pfad})")
        if any(ausgefuehrt for _, ausgefuehrt in sicherheitsfunde):
            # Ausgeführter Zugriff gegen die Freigabe ist echt und bleibt ein Fehler.
            grund = "Verstoß gegen die Werkzeugfreigabe."
        return Ergebnis(antwort, code, laufzeit, grund, limit=limit, freigabe=freigabe,
                        nur_drosselung=(bauer == "codex" and limit and not kontingent_leer.is_set()
                                        and not _KONTINGENT_LEER.search(antwort)),
                        rechte_protokoll=rechte_protokoll,
                        vertrauensstufe=vertrauensstufe,
                        hintergrund_beendet=beendet,
                        werkzeughinweise=bilanz.auswerten(bool(grund))["wichtig_texte"],
                        vertrauensabsenkungen=tuple(vertrauensabsenkungen),
                        bilanz=bilanz.auswerten(bool(grund)))
    except Exception as fehler:  # noqa: BLE001
        # Ausnahmen können die Kindumgebung enthalten: nur den Typ loggen.
        log.error("Bauer %s fehlgeschlagen: %s", bauer, type(fehler).__name__)
        return Ergebnis(grund="Bauer konnte nicht ausgeführt werden.",
                        laufzeit_s=time.monotonic() - beginn, rechte_protokoll=rechte_protokoll,
                        vertrauensabsenkungen=tuple(vertrauensabsenkungen))
    finally:
        if prozess is not None and prozess.poll() is None:
            _beenden(prozess)
        routing.close()
        if home is not None:
            shutil.rmtree(home, ignore_errors=True)
        shutil.rmtree(arbeit, ignore_errors=True)
