# CWB 1.12.0

CWB ist eine per Tastatur bedienbare grafische Werkbank für Claude Code mit optionaler Sprachausgabe.

## Neu in 1.12.0

- Windows-Fassung für x64 als MSI und ZIP, ungetestet.
- Eigene Sprachausgabe mit den Modi „Automatisch“, „Immer“ und „Aus“, ohne Doppelansagen. Tab-Reihenfolge und Statusfelder überarbeitet.
- Beim Tastatur-Durchlauf wurden fünf Lücken geschlossen. Dazu gehören die Tastaturfalle im Eingabefeld, das Öffnen von Kacheln per Enter und der Aufruf des Kontextmenüs per Tastatur.
- Der Absturz unter Windows bei fehlenden Zeitzonendaten und Probleme bei der Installation wurden behoben.

Für NVDA und reine Tastaturbedienung gebaut, Test mit NVDA steht noch aus, Rückmeldungen willkommen.

## Voraussetzungen und Installation

Nur Linux getestet. Du brauchst Python mit dem Modul `venv`, Git, eine grafische Sitzung
und einen eigenen Claude-Code-Zugang per Abo oder API. Für Codex brauchst du einen
eigenen Zugang. Codex ist optional. Paketinstallation und Edge-TTS benötigen Internet.

Entpacke das Archiv in einen dauerhaft beschreibbaren Ordner. Starte dort
`./installieren.sh` und bestätige den Haftungshinweis. Anschließend startest du
CWB über das Anwendungsmenü oder mit `./cwb_starten.sh`. Die Projektwahl
zeigt vorhandene Projektordner unter `~/CWB-Projekte`. Lege dort bei Bedarf
einen Ordner für dein erstes Projekt an.

## Windows

Die Windows-Fassung für x64 ist ungetestet. Das MSI installiert CWB nach
`C:\Program Files\CWB` und legt Verknüpfungen im Startmenü und auf dem Desktop
an. Alternativ kannst du das ZIP vollständig entpacken und
`cwb_starten_windows.exe` öffnen. Das Paket enthält Python und die
Abhängigkeiten für Chat, Einstellungen und Sprache. Der Autostart ist aus.

Installiere Claude Code für Windows separat und melde dich mit deinem
Claude-Code-Zugang per Abo oder API an. CWB speichert Einstellungen und
andere beschreibbare Daten unter `%LOCALAPPDATA%\CWB`.

Hinweise zur Tastaturbedienung und Barrierefreiheit stehen in [BARRIEREFREIHEIT.md](BARRIEREFREIHEIT.md).

## Erster Start unter Linux

CWB erzeugt seine Einstellungsvorlage unter `~/.config/cwb/einstellungen.json`
(bzw. unter `XDG_CONFIG_HOME`) und legt `~/CWB-Projekte` an. Eigene
Ordner und die Sprachstimme stellst du über F12 oder in der JSON-Datei ein.
Die Brücke und automatische Zustellung zum Claude-Chat, Leitstand und Nachtplan, Wächter, Browser-Kontingentleser
und Kontingent-Zeitplan starten in der Voreinstellung ausgeschaltet.
Für Fensterübergabe wird unter Linux X11 mit `xdotool` benötigt. Der optionale
Android-Screenshot verwendet `adb`. In der Beispieldatei stehen die Schlüssel
für den Fenstertitel, den Codex-Pfad, adb, den Downloadordner und die lokalen
Screenshot-Tasten. Ein leerer Tastenwert deaktiviert die jeweilige Belegung.
Die Claude-Anmeldung erfolgt in Claude Code. Der Memory Hub beginnt mit
einer leeren SQLite-Datenbank. Seine Daten liegen standardmäßig unter
`~/.local/share/cwb-public`.

## Optionaler Code-Index

Der Installationsdialog bietet den lokalen Code-Index als Zusatz an. Später
kannst du ihn mit `.venv/bin/python -m pip install -r requirements-gedaechtnis.txt`
installieren. Der erste Indexaufbau für ein eigenes Projekt lädt ein
Embedding-Modell herunter. Der Index bleibt lokal.

## Haftung und Lizenz

Nutzung auf eigene Gefahr. Keine Haftung im gesetzlich zulässigen Umfang.
Lizenz ist MIT, siehe `LICENSE`.
