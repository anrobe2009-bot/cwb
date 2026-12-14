# CWB 1.11.0 – Bedienungsanleitung

CWB ist eine per Tastatur bedienbare grafische Werkbank für Claude Code mit optionaler Sprachausgabe. Du gibst Aufträge ein, CWB führt sie aus, sichert vorher den Stand mit Git und legt danach einen Bericht ab. Jede Funktion ist über eine F-Taste und über eine Schaltfläche erreichbar.

## KI-Anbindung

Jeder ist selbst für seine KI-Anbindungen verantwortlich: für Konten, Schlüssel und Kosten. CWB liefert keinen Zugang mit.

- Empfohlen für die Kommunikation: Claude Code mit eigenem Abo oder eigenem API-Zugang.
- Empfohlen für den Revolver (Ausweichen auf andere Anbieter): OpenRouter.
- Hinweis: Der OpenRouter-Bauer braucht die Codex CLI und einen eigenen OpenRouter-Schlüssel.
- Codex ist optional. Ohne eigenen Zugang bleibt der Revolver bei Claude.
- Bei Ausweichen auf Fremdanbieter geht der Quelltext des Auftrags an diesen Anbieter. Der Schalter dafür steht unter F12, Reiter Revolver.

## Voraussetzungen

- Linux mit grafischer Sitzung. Nur Linux ist getestet.
- Python 3 mit dem Modul venv, dazu Git.
- Ein eigener Claude-Code-Zugang, in Claude Code angemeldet.
- Internet für die Installation der Pakete und für die Stimme Edge (die lokale Stimme eSpeak NG braucht kein Internet).
- Optional: xdotool (Fensterübergabe unter X11), adb (Android-Screenshot), Codex CLI, eSpeak NG.

## Installation

1. Entpacke das ZIP in einen dauerhaft beschreibbaren Ordner.
2. Starte dort `./installieren.sh`.
3. Bestätige den Haftungshinweis: Nutzung auf eigene Gefahr, keine Haftung im gesetzlich zulässigen Umfang. Ohne Bestätigung wird nichts installiert.
4. Das Skript legt die Umgebung `.venv` an und installiert die Pakete aus `requirements.txt`.
5. Es fragt, ob der optionale lokale Code-Index installiert werden soll. Beim ersten Indexaufbau wird ein Modell heruntergeladen. Der Index bleibt lokal.
6. Es legt einen Eintrag im Anwendungsmenü an.

Die Installation braucht rund 1,2 GB Platz und dauert einige Minuten, weil vor allem PySide6 groß ist. Für die Tests musst du `pytest` selbst installieren (`.venv/bin/pip install pytest`); es gehört nicht zu den Paketen von CWB.

Gestartet wird über das Anwendungsmenü oder mit `./cwb_starten.sh`.

## Erster Start

Beim ersten Start zeigt CWB einen Willkommensdialog, legt die Einstellungsvorlage an und erzeugt den Ordner `~/CWB-Projekte`. Die Einstellungen liegen in `einstellungen.json` im Konfigurationsordner (`~/.config/cwb/` bzw. unter `XDG_CONFIG_HOME`), die Daten (Gedächtnis, Index) unter `~/.local/share/cwb-public`. Der Memory Hub beginnt mit einer leeren Datenbank.

Beim ersten Start legt CWB außerdem die Ordner `.toene` und `.stimmen` im Paketordner an (Signaltöne und zwischengespeicherte Sätze).

Die Projektwahl zeigt die Ordner unter `~/CWB-Projekte`. Lege dort für dein erstes Projekt einen Ordner an. Weitere Ordner an anderen Orten trägst du in F12, Reiter Projekte, ein.

In der Voreinstellung sind ausgeschaltet: Brücke, automatische Zustellung an den Chat, Leitstand, Wächter, Kontingent-Zeitplan und Screenshot per Pause-Taste.

## Die Oberfläche

- Kopfzeile: Tätigkeit, Datei, Statusmeldung, Tokenzähler, Modell und Kopieren-Schaltfläche.
- Aktivitätsbalken: Farbe und Ton zeigen, ob CWB arbeitet, wartet oder fertig ist.
- Kachelreihe: Befehle als Schaltflächen. Welche erscheinen, stellst du in F12, Reiter Kacheln, ein. Not-Aus und die Zugriffsplakette (Nur lesen oder Lesen und Schreiben) bleiben immer sichtbar.
- Verlauf: die laufende Ausgabe.
- Eingabefeld: hier schreibst du Aufträge. Strg+Eingabe schickt ab.
- Die Oberfläche passt sich der Fenstergröße und der Schriftgröße an. Der Fokus ist überall mit einem goldenen Rahmen markiert.

## Aufträge

Ein Auftrag kommt auf drei Wegen an: über das Eingabefeld mit Strg+Eingabe, mit F7 aus der Zwischenablage, oder vom Zwischenablage-Wächter von selbst. Der Wächter prüft alle zwei Sekunden, ob in der Zwischenablage Text mit Markierung liegt, leert sie dann und führt den Auftrag aus (F12, Verhalten, Zwischenablage überwachen). Läuft schon ein Auftrag, reiht sich der neue ein.

Die Markierung steht allein in der ersten nicht-leeren Zeile. Groß- und Kleinschreibung sind egal. Steht in der Zeile noch etwas anderes, wird sie nicht erkannt. Ein Markdown-Zaun vor der Markierung verhindert die Erkennung. Ohne Markierung gilt der Text als gewöhnlicher Auftrag an Claude Code.

### CODE

`#CODE#` schickt den Text darunter als Auftrag an Claude Code. Vor jedem Auftrag legt CWB mit Git einen Sicherungspunkt an. Strg+Z nimmt den letzten Auftrag zurück. Im Nur-Lesen-Modus (F10) werden schreibende Aktionen abgelehnt.

### RUN

`#RUN#` führt den Befehl darunter direkt in Bash aus, ohne Modell und ohne Token. Arbeitsordner ist das Projekt. Die Ausgabe erscheint live, das Zeitlimit beträgt 120 Sekunden. Verbotene Befehle werden immer abgelehnt. Ist F12, Verhalten, Sicherheitsrückfrage bei Befehlen an, fragen auch riskante Befehle nach.

### BILD

`#BILD#` holt einen Screenshot vom per USB verbundenen Android-Gerät. Dazu braucht es adb und ein freigegebenes Gerät. Text unter der Markierung wird ignoriert.

### ADMIN

`#ADMIN#` gibt es nur unter Windows. Unter Linux wird der Befehl abgelehnt.

### Zusatzzeilen

Diese Zeilen stehen direkt unter der Markierung und werden vor der Ausführung entfernt:

- `#MODELL# sonnet` (auch opus, haiku, fable): Modell nur für diesen einen Auftrag.
- `Modell: Opus` und `Dringend: ja`: Dringende Aufträge laufen auch im Sparmodus sofort.
- `Ausführer: Claude`, `Codex`, `Kimi`, `MiniMax`, `DeepSeek` oder `Auto`: wählt, wer den Auftrag ausführt.
- `Projekt: Name`: bestimmt das Projekt. Gehört ein Auftrag vermutlich zu einem anderen Projekt, führt CWB ihn nicht aus, sondern merkt ihn vor. F9 wechselt dorthin, F5 führt ihn trotzdem hier aus.
- `Block N` als erste und `Ende Block N` als letzte Zeile: nummerierte Aufträge. CWB meldet fehlende Nummern und unvollständige Blöcke.

### Berichte

Nach jedem Auftrag legt CWB einen Bericht im Projekt unter `.cwb/bericht/` ab und legt ihn in die Zwischenablage. F6 kopiert den Bericht-Text erneut, Strg+F7 die Bericht-Datei, Strg+F6 öffnet den Berichtordner. Mit dem Schalter Bericht als ZIP-Datei (F12, Verhalten) entsteht eine ZIP-Datei.

## Tastenkürzel

- Strg+Eingabe: Auftrag abschicken
- F7: Zwischenablage abschicken
- F8: Not-Aus, bricht den laufenden Auftrag ab
- Escape: Ansage abbrechen oder Rückfrage mit Nein beantworten
- Eingabe: Rückfrage mit Ja beantworten
- F1: Hilfe, liest alle Kürzel vor
- F2: Wo stehen wir
- F3: letzte Antwort vorlesen
- Strg+L: markierten Text vorlesen
- Strg+K: Verlauf kopieren
- Strg+0: Schrift zurücksetzen
- F4: Warteschlange leeren, Umschalt+F4: Warteschlange verwalten, Strg+F4: CWB neu starten
- F5: vorgemerkten Auftrag trotzdem ausführen
- F6: Bericht-Text kopieren, Strg+F6: Berichtordner öffnen, Strg+F7: Bericht-Datei kopieren
- F9: Projekt wechseln
- F10: Nur lesen an oder aus
- F11: zum Verlauf springen
- F12: Einstellungen
- Strg+B: Bild anhängen (es geht mit dem nächsten Auftrag mit)
- Strg+Z: letzten Auftrag zurücknehmen
- Umschalt+F8: Brücke an oder aus
- Umschalt+F9: Leitstand an oder aus

Alle Kürzel gelten nur im CWB-Fenster.

## Einstellungen (F12)

Die Einstellungen haben zehn Reiter in alphabetischer Reihenfolge. Änderungen wirken sofort und werden in `einstellungen.json` gespeichert.

- Freigaben: Ordner außerhalb des Projekts, in denen Claude Code ohne Rückfrage lesen und schreiben darf. Die Sperre für Zugangsdaten und die verbotenen Befehle gelten dort weiter.
- Kacheln: welche Befehle als Kachel unter dem Balken erscheinen.
- Leitstand: übernimmt nachts die Rolle der KI im Chat für Projekte mit einem Nachtplan. Schalter und Grenzen für Aufträge pro Nacht, Wiederholungen je Schritt und Zeitlimit je Aufruf. Er braucht einen eigenen Zugang des gewählten Anbieters und ist ab Werk aus.
- Pfade: Projektordner, Skill-Ordner.
- Projekte: zusätzliche Projekte an beliebigen Orten, mit Anzeigenamen. Sichtbar ab dem nächsten Projektwechsel (F9).
- Revolver: Reihenfolge der Patronen Claude, Codex, Kimi, MiniMax, DeepSeek. Leertaste schaltet eine Patrone an oder aus, Strg+Pfeil hoch oder runter verschiebt sie. Dazu: Ausweichen bei leerem Claude-Kontingent, Chat-Reserve, Claude-Woche von Hand, Kontingent-Prüfung jede Minute, der Sparmodus bei knappem Wochenkontingent mit Schwelle (ab Werk 95 Prozent) und der OpenRouter-Schlüssel mit Verbindungstest.
- Skills: Anzeige der gefundenen Skills aus Nutzer- und Projektordner. Nur zur Ansicht.
- Sprache: Ausgabeweg (Edge oder eSpeak NG), Stimme, Tempo, Probehören, dazu die Stufe der Sprachausgabe: Nur Meldungen, oder zusätzlich, worauf Mauszeiger und Fokus ruhen.
- Töne: Hauptschalter Alle Töne aus und drei Gruppen: Abschlusstöne, Warntöne, Arbeitstöne.
- Verhalten: Ansage bei Mauszeiger, automatisch Projekt wechseln, Bericht als ZIP, Bericht nach jedem Auftrag kopieren, Brücke, doppelte Aufträge nachfragen, Gedächtnis vor jedem Auftrag, Installieren, Internetzugriff und Löschen ohne Rückfrage, Pause-Taste holt Screenshot, Sicherheitsrückfrage bei Befehlen, Sicherungspunkt automatisch nach GitHub schieben, Suchpflicht vor Änderungen, Vor Zugriff außerhalb des Projekts fragen, Zugangsdaten auch in Terminalbefehlen sperren, Zwischenablage überwachen.

## Sicherheit

CWB sperrt Systemordner, Programmordner und Dateien mit Zugangsdaten (zum Beispiel `.env` und Schlüsseldateien). Verbotene Shell-Befehle werden immer abgelehnt. Dazu kommen vier Schutzpunkte, die du in F12, Reiter Verhalten, einzeln ausschalten kannst. Sie sind ab Werk so eingestellt, dass nichts ungefragt nach außen geht.

Vier Schutzpunkte sind ab Werk an. Jeder lässt sich in F12, Reiter Verhalten, einzeln ausschalten.

- **Sicherheitsrückfrage bei Befehlen.** Wirkung: Terminalbefehle laufen nur ohne Rückfrage, wenn sie auf einer kurzen Liste harmloser Befehle stehen (zum Beispiel `ls`, `cat` und `grep` im Projekt, `git status`, `git diff`). Alles andere wird vorgelesen und abgefragt; `git push`, `scp`, `rsync` und `ssh` immer. Standard: an. Ausschalten: F12, Verhalten, „Sicherheitsrückfrage bei Befehlen“. Die Einzelausnahmen „Internetzugriff“, „Löschen“ und „Installieren ohne Rückfrage“ bleiben ab Werk aus. Verbotene Befehle sind immer gesperrt.
- **Zugangsdaten auch in Terminalbefehlen sperren.** Wirkung: Befehle, die Dateien wie `.env`, SSH-Schlüssel, Token oder Zertifikate nennen, werden abgelehnt, auch bei `#RUN#`. Standard: an. Ausschalten: F12, Verhalten, „Zugangsdaten auch in Terminalbefehlen sperren“.
- **Vor Zugriff außerhalb des Projekts fragen.** Wirkung: Bevor Claude Code einen Ordner außerhalb von Projekt und Freigaben anfasst, fragt CWB vorher nach (Eingabe = ja, Escape = nein). Ein Ja gilt nur für den laufenden Auftrag. Standard: an. Ausschalten: F12, Verhalten, „Vor Zugriff außerhalb des Projekts fragen“; dann wird so ein Zugriff nur angesagt.
- **Sicherungspunkt automatisch nach GitHub schieben.** Wirkung: Nach jedem Sicherungspunkt schiebt CWB den Stand ins Netz, wenn das Projekt ein Fernarchiv hat. Standard: aus, der Sicherungspunkt bleibt lokal. Einschalten: F12, Verhalten, „Sicherungspunkt automatisch nach GitHub schieben“.

Fehlt ein Schalter in `einstellungen.json` oder ist die Datei nicht lesbar, gelten die sicheren Werte: Rückfragen an, Push aus, Ordnergrenze streng, Sperrliste für Befehle an. Bei einer unlesbaren Datei sagt CWB das einmal an. Die Datei `einstellungen.beispiel.json` enthält diese sicheren Werte.

## Brücke zum Chat

Der Client für die Brücke ist enthalten, der dazugehörige Server (Connector-Dienst) nicht. Die Brücke ist ab Werk aus. Ohne eigenen Connector brauchst du sie nicht.

## Haftung und Lizenz

Nutzung auf eigene Gefahr. Keine Haftung im gesetzlich zulässigen Umfang. Die Lizenz ist MIT, siehe `LICENSE`.
