"""Lokale Claude-Code-Installation unter Windows finden."""

import os
from pathlib import Path


class ClaudeCodeFehlt(FileNotFoundError):
    """Claude Code ist noch nicht lokal verfügbar."""


def cli_pfad() -> str:
    ordner = [
        Path(eintrag.strip().strip('"'))
        for eintrag in os.environ.get("PATH", "").split(";")
        if eintrag.strip().strip('"')
    ]
    profil = os.environ.get("USERPROFILE") or str(Path.home())
    ordner.append(Path(profil) / ".local" / "bin")
    roaming = os.environ.get("APPDATA")
    if roaming:
        ordner.append(Path(roaming) / "npm")
    lokal = os.environ.get("LOCALAPPDATA") or str(Path(profil) / "AppData" / "Local")
    programme = Path(lokal) / "Programs"
    ordner.append(programme)
    for name in ("Claude", "Claude Code", "ClaudeCode", "claude-code"):
        ordner.extend((programme / name, programme / name / "bin"))
    for verzeichnis in ordner:
        if not verzeichnis.is_absolute():
            continue
        for name in ("claude.exe", "claude.cmd"):
            datei = verzeichnis / name
            try:
                if datei.is_file():
                    return str(datei)
            except OSError:
                continue
    raise ClaudeCodeFehlt(
        "Claude Code wurde nicht gefunden. Installiere Claude Code für Windows nach "
        "der Anleitung auf code.claude.com oder mit npm install -g @anthropic-ai/claude-code. "
        "Starte danach CWB neu."
    )
