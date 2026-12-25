"""Claude Code für Einrichtung und SDK am selben Ort suchen."""
import json
import logging
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time


def programm() -> str | None:
    try:
        fund = shutil.which("claude")
        if fund:
            return fund
        if sys.platform == "win32":
            profil = os.environ.get("USERPROFILE")
            datei = (Path(profil) if profil else Path.home()) / ".local/bin/claude.exe"
            return str(datei) if datei.is_file() else None
        return shutil.which(str(Path.home() / ".local/bin/claude"))
    except (OSError, RuntimeError):
        logging.getLogger(__name__).exception("Claude-CLI-Pfadsuche gescheitert")
        return None


def anmeldung(ausgabe: bytes) -> str:
    """Nur die ausdrückliche Auskunft der CLI werten, keine Kontodaten anzeigen."""
    try:
        daten = json.loads(ausgabe)
    except ValueError:
        return "unbekannt"
    if isinstance(daten, dict) and isinstance(daten.get("loggedIn"), bool):
        return "ja" if daten["loggedIn"] else "nein"
    return "unbekannt"


def terminal_starten(pfad: str) -> None:
    if sys.platform == "win32":
        # cmd erhält den Pfad als Variable, auch bei Leerzeichen und Sonderzeichen.
        cmd = os.environ.get("COMSPEC", "cmd.exe")
        subprocess.Popen(
            f'"{cmd}" /d /v:off /s /k ""%CWB_CLAUDE%" auth login"',
            env=dict(os.environ, CWB_CLAUDE=pfad),
            creationflags=subprocess.CREATE_NEW_CONSOLE,
        )
        return
    for name in ("gnome-terminal", "x-terminal-emulator", "kgx", "konsole", "xterm"):
        terminal = shutil.which(name)
        if terminal:
            option = "--" if name in ("gnome-terminal", "kgx") else "-e"
            subprocess.Popen([terminal, option, pfad, "auth", "login"], start_new_session=True)
            return
    raise FileNotFoundError("Kein Terminal gefunden")


def status_pruefen(pfad: str, abbruch=None) -> str:
    try:
        with subprocess.Popen(
            [pfad, "auth", "status", "--json"], stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        ) as prozess:
            ende = time.monotonic() + 8
            while abbruch is None or not abbruch.is_set():
                rest = ende - time.monotonic()
                if rest <= 0:
                    break
                try:
                    daten, _ = prozess.communicate(timeout=min(rest, 0.1) if abbruch else rest)
                    return anmeldung(daten)
                except subprocess.TimeoutExpired:
                    if abbruch is None:
                        break
            prozess.kill()
            prozess.wait()
    except OSError:
        pass
    return "unbekannt"


def api_pruefen(wert: str) -> str:
    """Nur die Modellliste abfragen. Keine Prompts und keine Weiterleitungen."""
    import requests

    if not wert or not wert.isascii() or not wert.isprintable() or " " in wert:
        return "Prüfe den API-Schlüssel."
    try:
        antwort = requests.get(
            "https://api.anthropic.com/v1/models?limit=1",
            headers={"x-api-key": wert, "anthropic-version": "2023-06-01"},
            timeout=6, allow_redirects=False,
        )
        if antwort.status_code == 200 and isinstance(antwort.json().get("data"), list):
            return ""
        if antwort.status_code in (401, 403):
            return "Zugriff abgelehnt. Prüfe den API-Schlüssel."
    except Exception:
        # Auch Ausnahmetexte können den Header enthalten.
        pass
    return "Prüfung fehlgeschlagen. Versuche es später erneut."


def api_umgebung(werte: dict) -> dict:
    if werte.get("claude_anmeldung") != "api":
        return {}
    if __package__:
        from . import leitstand
    else:
        import leitstand
    wert = leitstand.anthropic_api_schluessel_lesen()
    return {"ANTHROPIC_API_KEY": wert} if wert else {}


def api_speichern(ziel: Path, wert: str) -> None:
    """Andere Zugangsfelder erhalten. Erst die fertige Datei austauschen."""
    import tempfile

    if not wert or not wert.isascii() or not wert.isprintable() or " " in wert:
        raise ValueError("Ungültiger Schlüssel")
    ziel.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    try:
        zeilen = ziel.read_text(encoding="utf-8-sig").splitlines()
    except FileNotFoundError:
        zeilen = []
    feld = "anthropic_api_key"
    zeilen = [z for z in zeilen if z.partition("=")[0].strip() != feld]
    zeilen.append(f"{feld}={wert}")
    with tempfile.NamedTemporaryFile(dir=ziel.parent, delete=False) as datei:
        temp = ziel.parent / datei.name
        try:
            datei.write(("\n".join(zeilen) + "\n").encode("utf-8"))
            datei.close()
            temp.replace(ziel)
        finally:
            temp.unlink(missing_ok=True)
