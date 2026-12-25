"""Reine Verbrauchsabfragen außerhalb des GUI-Threads."""

import json
import subprocess
import sys
from datetime import datetime, timezone
from importlib.util import find_spec
from pathlib import Path


class Messfehler(Exception):
    """Nur feste, für die Anzeige geeignete Meldungen."""


def claude():
    sdk = find_spec("claude_agent_sdk")
    if sdk is None or not sdk.origin:
        raise Messfehler("Das Claude-SDK fehlt.")

    name = "claude.exe" if sys.platform == "win32" else "claude"
    programm = Path(sdk.origin).parent / "_bundled" / name
    # Nur eine Steueranfrage, kein Prompt, keine Werkzeuge, kein Sitzungsverlauf.
    anfrage = {"type": "control_request", "request_id": "cwb-usage",
               "request": {"subtype": "get_usage", "skip_behaviors": True}}
    try:
        lauf = subprocess.run(
            [str(programm), "--print", "--verbose", "--input-format", "stream-json",
             "--output-format", "stream-json", "--no-session-persistence",
             "--strict-mcp-config", "--tools", "", "--disable-slash-commands"],
            input=json.dumps(anfrage) + "\n", encoding="utf-8", timeout=20,
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except subprocess.TimeoutExpired:
        raise Messfehler("Claude antwortet nicht innerhalb von 20 Sekunden.") from None
    except OSError:
        raise Messfehler("Das Claude-Programm konnte nicht gestartet werden.") from None
    for zeile in lauf.stdout.splitlines():
        try:
            paket = json.loads(zeile)
        except ValueError:
            continue
        if not isinstance(paket, dict) or paket.get("type") != "control_response":
            continue
        antwort = paket.get("response")
        if not isinstance(antwort, dict) or antwort.get("request_id") != "cwb-usage":
            continue
        daten = antwort.get("response")
        if not isinstance(daten, dict):
            break
        if daten.get("rate_limits_available") is False:
            raise Messfehler("Kein Claude-Abo sichtbar. Bitte Anmeldung prüfen.")
        limits = daten.get("rate_limits")
        if not isinstance(limits, dict):
            raise Messfehler("Claude konnte die Kontingente nicht abrufen.")
        return limits
    raise Messfehler("Das Claude-Programm lieferte keine gültige Verbrauchsantwort.")


def openrouter(werte):
    if __package__:
        from . import claude_openrouter
    else:
        import claude_openrouter
    try:
        budget = claude_openrouter.Budget(werte)
    except ValueError:
        raise Messfehler("Der OpenRouter-Zugang ist nicht verfügbar.") from None
    try:
        _, heute = budget._lesen()
    except (claude_openrouter.requests.RequestException, ValueError, KeyError, TypeError,
            claude_openrouter.InvalidOperation):
        raise Messfehler("OpenRouter konnte den Tagesverbrauch nicht liefern.") from None
    return {"datum": datetime.now(timezone.utc).date(), "verbrauch": heute}
