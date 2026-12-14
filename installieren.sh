#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "$(readlink -f -- "$0")")"
hinweis="Nutzung auf eigene Gefahr. Keine Haftung im gesetzlich zulässigen Umfang. CWB installieren?"
fragen() {
  if command -v zenity >/dev/null && [[ -n "${DISPLAY:-}${WAYLAND_DISPLAY:-}" ]]; then
    zenity --question --title="CWB" --text="$1" --ok-label=Ja --cancel-label=Nein
  else
    local antwort
    read -r -p "$1 [j/N] " antwort || return 1
    [[ "${antwort,,}" == j || "${antwort,,}" == ja ]]
  fi
}
fragen "$hinweis" || exit 0
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
if fragen "Optionalen lokalen Code-Index installieren? Beim ersten Indexaufbau wird ein Modell heruntergeladen."; then
  .venv/bin/python -m pip install -r requirements-gedaechtnis.txt
fi
.venv/bin/python - "$PWD" <<'DESKTOP'
import os
import sys
from pathlib import Path

data_home = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share")
menu = data_home / "applications"
menu.mkdir(parents=True, exist_ok=True)
script = str(Path(sys.argv[1]) / "cwb_starten.sh")
for char in ('"', "`", "$"):
    script = script.replace(char, chr(92) + char)
script = script.replace("%", "%%").replace(chr(92), chr(92) * 2)
(menu / "cwb-public.desktop").write_text(
    '[Desktop Entry]\nType=Application\nName=CWB\n'
    f'Exec="{script}"\nTerminal=false\nCategories=Development;\n',
    encoding="utf-8",
)
DESKTOP
echo "CWB kann jetzt über das Anwendungsmenü oder ./cwb_starten.sh gestartet werden."
