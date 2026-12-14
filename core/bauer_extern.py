"""Externe Bauer: Codex (OpenAI-Konto) sowie Kimi, MiniMax und DeepSeek über OpenRouter.

Alle laufen über das Codex-Programm (`codex exec -s workspace-write`) im
Projektordner. Die OpenRouter-Bauer bekommen ein eigenes, privates CODEX_HOME mit
OpenRouter als Anbieter; der Schlüssel wird nur beim Start aus der Schlüsseldatei
in die Umgebung des Kindprozesses gelegt und nie geloggt oder zurückgegeben.
Der Prozess läuft in einer eigenen Prozessgruppe; Abbruch trifft nur diese Gruppe.
"""

import json
import logging
import math
import re
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

if __package__:
    from .windows_prozess import eigener_prozessbaum, prozess_beenden
    from .pfade import DATENORDNER, einstellungen_lesen
    from .revolver import bauer_aus_grund, freigabezeit_aus_text, limit_erkannt
else:
    from windows_prozess import eigener_prozessbaum, prozess_beenden
    from pfade import DATENORDNER, einstellungen_lesen
    from revolver import bauer_aus_grund, freigabezeit_aus_text, limit_erkannt

log = logging.getLogger("cwb.bauer_extern")

# Nur der Pfad steht im Code, der Inhalt wird nie angezeigt.
SCHLUESSELDATEI = (
    DATENORDNER if sys.platform == "win32" else Path.home() / ".config" / "cwb"
) / "openrouter.key"
CODEX_PROGRAMM = "codex"


def _codex_programm(werte: dict) -> str:
    wert = werte.get("codex_programm") or CODEX_PROGRAMM
    return str(Path(wert).expanduser())


def _schluesseldatei(werte: dict) -> Path:
    wert = werte.get("openrouter_schluesseldatei")
    return Path(wert).expanduser() if wert else SCHLUESSELDATEI

ZEITGRENZE_S = 20 * 60
SANDBOX = "workspace-write"
SCHLUESSEL_VARIABLE = "OPENROUTER_API_KEY"

# bauer -> OpenRouter-Modell (None = Codex mit eigenem Konto, Standardmodell)
BAUER = {
    "codex": None,
    "kimi": "moonshotai/kimi-k3.1-pro",
    "minimax": "minimax/minimax-m3",
    "deepseek": "deepseek/deepseek-v4-pro-0813",
}
BAUER_NAMEN = {"codex": "Codex", "kimi": "Kimi", "minimax": "MiniMax",
               "deepseek": "DeepSeek"}


@dataclass
class Ergebnis:
    text: str = ""
    exitcode: int | None = None
    laufzeit_s: float = 0.0
    grund: str = ""  # leer bei Erfolg, sonst kurzer Fehlergrund ohne Geheimnisse
    limit: bool = False
    freigabe: object = None  # datetime, wenn die Limit-Meldung eine Rueckkehrzeit nennt


def _home_schreiben(ordner: Path, modell: str) -> None:
    text = (
        f"model = {json.dumps(modell)}\n"
        'model_provider = "openrouter"\n\n'
        '[model_providers.openrouter]\n'
        'name = "OpenRouter"\n'
        'base_url = "https://openrouter.ai/api/v1"\n'
        f'env_key = "{SCHLUESSEL_VARIABLE}"\n'
        'wire_api = "responses"\n'
    )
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


def _kind_umgebung(modell: str, schluesseldatei: Path) -> tuple[dict, Path]:
    """Kopie der Umgebung mit neuem CODEX_HOME und Schlüssel; Home gehört dem Aufrufer."""
    schluessel = _schluessel_lesen(schluesseldatei)
    home = Path(tempfile.mkdtemp(
        prefix="cwb_bauer_home_", dir=DATENORDNER if sys.platform == "win32" else None,
    ))
    try:
        _home_schreiben(home, modell)
    except OSError:
        shutil.rmtree(home, ignore_errors=True)
        raise ValueError("OpenRouter-Home nicht einrichtbar.") from None
    umgebung = dict(os.environ)
    umgebung["CODEX_HOME"] = str(home)
    umgebung[SCHLUESSEL_VARIABLE] = schluessel
    return umgebung, home


def befehl_bauen(modell: str | None, projektordner: Path, ausgabedatei: Path, *, programm: str | None = None) -> list[str]:
    """Der Auftrag kommt über stdin ("-"); Netzwerk im Werkzeug-Sandkasten aus."""
    wahl = ["-m", modell] if modell else []
    return [(programm or _codex_programm(einstellungen_lesen())), "exec", *wahl, "-s", SANDBOX,
            "-c", "sandbox_workspace_write.network_access=false",
            "-C", str(projektordner), "--ephemeral",
            "--skip-git-repo-check", "--color", "never", "--json",
            "-o", str(ausgabedatei), "-"]


def _beenden(prozess) -> None:
    """Nur die eigene Prozessgruppe des Kindes, nie die des Aufrufers."""
    if sys.platform == "win32" or os.name == "nt":
        prozess_beenden(prozess)
        try:
            prozess.wait(timeout=3)
        except subprocess.TimeoutExpired:
            log.warning("Windows-Bauer nach Abbruch noch aktiv: %s", prozess.pid)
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
    """Welche Bauer jetzt nutzbar sind. Die Schlüsseldatei wird nicht gelesen,
    nur auf Vorhandensein und Nichtleere geprüft."""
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
    if re.search(r"model_not_found|unsupported model|model.*(?:unavailable|not found)",
                 zeile, re.IGNORECASE):
        return "Modellfehler", None
    if re.search(r"permission denied|read.only file system|apply_patch|sandbox",
                 zeile, re.IGNORECASE):
        return "Schreib-/Werkzeugfehler", None
    if re.search(r"timed out|timeout|deadline|context.length", zeile, re.IGNORECASE):
        return "Zeit-/Kontextgrenze der CLI oder API", None
    return "Nicht klassifizierter CLI-Fehler", None


def bauer_ausfuehren(bauer: str, projektordner: Path | str, auftragstext: str,
                     abbruch: threading.Event | None = None, *,
                     schluesseldatei: Path | str | None = None,
                     zeitgrenze_s: float | None = None,
                     starter=subprocess.Popen, bei_start=None, bei_anzeige=None) -> Ergebnis:
    """Führt den Auftrag mit dem gewählten Bauer aus. `starter` ist für Tests tauschbar."""
    if bauer not in BAUER:
        raise ValueError(f"Unbekannter Bauer: {bauer}")
    name = BAUER_NAMEN[bauer]
    werte = einstellungen_lesen()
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
    modell = BAUER[bauer]
    umgebung = dict(os.environ)
    home = None
    arbeit = Path(tempfile.mkdtemp(
        prefix="cwb_bauer_", dir=DATENORDNER if sys.platform == "win32" else None,
    ))
    prozess = None
    try:
        if modell:
            datei = Path(schluesseldatei) if schluesseldatei is not None else _schluesseldatei(werte)
            try:
                umgebung, home = _kind_umgebung(modell, datei)
            except ValueError as fehler:
                return Ergebnis(grund=str(fehler))
        ausgabedatei = arbeit / "antwort.txt"
        befehl = befehl_bauen(modell, projekt, ausgabedatei, programm=_codex_programm(werte))
        grund = bauer_aus_grund(name, einstellungen_lesen())
        if grund or abbruch.is_set():
            return Ergebnis(grund=grund or "Abgebrochen.")
        try:
            prozess = starter(befehl, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT, text=True,
                              cwd=str(projekt), env=umgebung, **eigener_prozessbaum())
        except FileNotFoundError:
            return Ergebnis(grund="Codex ist nicht installiert.",
                            laufzeit_s=time.monotonic() - beginn)
        except OSError as fehler:
            log.error("Bauer %s nicht startbar: %s", bauer, type(fehler).__name__)
            return Ergebnis(grund="Codex nicht startbar.",
                            laufzeit_s=time.monotonic() - beginn)

        if bei_start is not None:
            bei_start()

        diagnosen = {}

        def _lesen() -> None:
            try:
                prozess.stdin.write(auftragstext)
                prozess.stdin.close()
            except (OSError, ValueError):
                pass
            try:
                for zeile in prozess.stdout:
                    kategorie, freigabe = _cli_diagnose(zeile)
                    if kategorie:
                        diagnosen[kategorie] = freigabe or diagnosen.get(kategorie)
                    if bei_anzeige is not None and not abbruch.is_set():
                        try:
                            bei_anzeige(zeile.rstrip("\r\n"))
                        except Exception:
                            log.warning("CLI-Zeile konnte nicht an die Anzeige gegeben werden.")
            except (OSError, ValueError):
                pass

        leser = threading.Thread(target=_lesen, daemon=True)
        leser.start()
        grund = ""
        while prozess.poll() is None:
            if abbruch.is_set():
                grund = "Abgebrochen."
            elif time.monotonic() - beginn > zeitgrenze_s:
                grund = "Zeitgrenze überschritten."
            if grund:
                _beenden(prozess)
                break
            time.sleep(0.1)
        leser.join(timeout=5)
        laufzeit = time.monotonic() - beginn
        code = prozess.returncode
        try:
            antwort = ausgabedatei.read_text(encoding="utf-8").strip()
        except OSError:
            antwort = ""
        if not grund and (code != 0 or not antwort):
            log.warning("Bauer %s endete mit Code %s, Antwort leer: %s",
                        bauer, code, not antwort)
            grund = (f"{bauer} endete mit Code {code}"
                     + ("" if antwort else " ohne Antwort") + ".")
        beobachtet = dict(diagnosen)
        if grund:
            log.warning("Bauer %s: Laufzeit %.0f s, Code %s, CLI-Diagnose: %s",
                        bauer, laufzeit, code, ", ".join(sorted(beobachtet)) or "keine")
        cli_limit = "HTTP-/Kontingentlimit"
        limit = not abbruch.is_set() and grund != "Zeitgrenze überschritten." and (
            limit_erkannt(antwort, code) or (bool(grund) and cli_limit in beobachtet))
        freigabe = None
        if limit:
            freigabe = beobachtet.get(cli_limit) or freigabezeit_aus_text(antwort, datetime.now())
        return Ergebnis(antwort, code, laufzeit, grund, limit=limit, freigabe=freigabe)
    except Exception as fehler:  # noqa: BLE001
        # Ausnahmen können die Kindumgebung enthalten: nur den Typ loggen.
        log.error("Bauer %s fehlgeschlagen: %s", bauer, type(fehler).__name__)
        return Ergebnis(grund="Bauer konnte nicht ausgeführt werden.",
                        laufzeit_s=time.monotonic() - beginn)
    finally:
        if prozess is not None and prozess.poll() is None:
            _beenden(prozess)
        if home is not None:
            shutil.rmtree(home, ignore_errors=True)
        shutil.rmtree(arbeit, ignore_errors=True)
