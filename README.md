# CWB 1.19.1

CWB ist eine per Tastatur bedienbare grafische Werkbank für Claude Code, gemacht für die Nutzung mit Screenreader (NVDA, Orca).

## Voraussetzungen und Installation

Unter Linux und Windows im täglichen Einsatz getestet. Die Windows-Fassung ist auch mit NVDA getestet.
Die folgenden Schritte gelten für Linux. Du brauchst Python mit dem Modul `venv`, Git, eine grafische Sitzung
und einen eigenen Claude-Code-Zugang per Abo oder API. Für Codex brauchst du einen
eigenen Zugang. Codex ist optional. Die Paketinstallation benötigt Internet.

Entpacke das Archiv in einen dauerhaft beschreibbaren Ordner. Starte dort
`./installieren.sh` und bestätige den Haftungshinweis. Anschließend startest du
CWB über das Anwendungsmenü oder mit `./cwb_starten.sh`. Die Projektwahl
zeigt vorhandene Projektordner unter `~/CWB-Projekte`. Lege dort bei Bedarf
einen Ordner für dein erstes Projekt an.

## Erster Start

CWB erzeugt seine Einstellungsvorlage unter `~/.config/cwb/einstellungen.json`
(bzw. unter `XDG_CONFIG_HOME`) und legt `~/CWB-Projekte` an. Eigene
Ordner stellst du über F12 oder in der JSON-Datei ein.
Die Brücke und automatische Zustellung zum Claude-Chat, Leitstand und Nachtplan, Wächter, Browser-Kontingentleser
und Kontingent-Zeitplan starten in der Voreinstellung ausgeschaltet.
Für Fensterübergabe wird unter Linux X11 mit `xdotool` benötigt. Der optionale
Android-Screenshot verwendet `adb`. In der Beispieldatei stehen die Schlüssel
für den Fenstertitel, den Codex-Pfad, adb, den Downloadordner und die lokalen
Screenshot-Tasten. Ein leerer Tastenwert deaktiviert die jeweilige Belegung.
Beim ersten Start wählst du dein Claude-Abo oder deinen API-Schlüssel.
Danach wählst du ein Projekt. Escape verschiebt die Anmeldung auf den nächsten Start.
Unter F12 findest du „Claude-Zugang“ an erster Stelle.
Der Memory Hub beginnt mit
einer leeren SQLite-Datenbank. Seine Daten liegen standardmäßig unter
`~/.local/share/cwb-public`.

## Sicherheit – bitte vor dem ersten Einsatz lesen

CWB startet mit sicheren Standardwerten: Rückfrage vor Befehlen, Löschen,
Installieren und Internetzugriff ist an, automatisches Pushen ist aus, die
Ordnergrenze ist streng und Zugangsdaten in Befehlen sind gesperrt.
Jeden dieser Punkte kannst du in den Einstellungen (F12) selbst lockern.
Was du dort lockerst, geschieht auf deine eigene Verantwortung.

## Optionaler Code-Index

Der Installationsdialog bietet den lokalen Code-Index als Zusatz an. Später
kannst du ihn mit `.venv/bin/python -m pip install -r requirements-gedaechtnis.txt`
installieren. Der erste Indexaufbau für ein eigenes Projekt lädt ein
Embedding-Modell herunter. Der Index bleibt lokal.

## Haftung und Lizenz

Nutzung auf eigene Gefahr. Keine Haftung im gesetzlich zulässigen Umfang.
Lizenz ist MIT, siehe `LICENSE`.
