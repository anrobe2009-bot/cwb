# CWB 1.19.1 – Bedienungsanleitung

CWB ist eine per Tastatur bedienbare grafische Werkbank für Claude Code für die Nutzung mit Screenreader (NVDA, Orca). Du gibst Aufträge ein, CWB führt sie aus, sichert vorher den Stand mit Git und legt danach einen Bericht ab. Jede Funktion ist über eine F-Taste und über eine Schaltfläche erreichbar.

## KI-Anbindung

Jeder ist selbst für seine KI-Anbindungen verantwortlich: für Konten, Schlüssel und Kosten. CWB liefert keinen Zugang mit.

- Empfohlen für die Kommunikation: Claude Code mit eigenem Abo oder eigenem API-Zugang.
- Empfohlen für den Revolver (Ausweichen auf andere Anbieter): OpenRouter.
- Claude über OpenRouter steht im Eilmodus für erforderliche Bau-, Installations- und Dienstneustart-Aufträge zur Verfügung. Beim Wechsel wegen erschöpften Claude-Kontingents und bei `Ausführer: claude-openrouter` gehören der Werkzeugzettel mit „Bauen und Testen“ und eine Zeile `Bauauftrag: bauen`, `Bauauftrag: installieren`, `Bauauftrag: dienstneustart` oder `Bauauftrag: fehlersuche` in die ersten sechs Auftragszeilen. `#RUN#`-Befehle laufen direkt im Terminal.
- Unter F12 im Abschnitt mit dem OpenRouter-Schlüssel kannst du Haiku oder Sonnet als Startmodell wählen und beide Modell-IDs einstellen. Standard ist Haiku 4.5. Bei Fehlersuche startet Sonnet direkt. Nach einem Haiku-Fehlschlag übernimmt Sonnet einmalig, sofern das Budget reicht und der Auftrag weiterläuft.
- Beide Versuche teilen sich das Auftragslimit von 3 USD im Eilmodus. Das Tageslimit beträgt dort standardmäßig 5 USD und ist einstellbar. Der Bericht weist die am Schlüssel gemessenen USD-Kosten pro verwendetem Modell und für den ganzen Auftrag aus. Verzögerte Abrechnung und andere Aufrufe über denselben Schlüssel können die Messung beeinflussen.
- Hinweis: Der OpenRouter-Bauer braucht die Codex CLI und einen eigenen OpenRouter-Schlüssel.
- Codex ist optional. Ohne eigenen Zugang bleibt der Revolver bei Claude.
- Bei Ausweichen auf Fremdanbieter geht der Quelltext des Auftrags an diesen Anbieter. Der Schalter dafür steht unter F12, Reiter KI-Dienste.

## Werkzeug-Brücke

CWB kann vorbereitete Aktionen für jeden Ausführer über den systemd-Benutzerdienst
ausführen. Die Brücke benötigt systemd ab Version 254. Lege neben der von CWB
verwendeten `einstellungen.json` eine `werkzeugbruecke.json` an. Jeder Schlüssel
auf der obersten Ebene ist der aufgelöste absolute Pfad eines Projekts.

```json
{
  "/pfad/zum/projekt": {
    "bauen": {
      "befehl": ["/usr/bin/make", "all"],
      "art": "bauen",
      "mindestvertrauen": "eng"
    },
    "testen": {
      "befehl": ["/usr/bin/make", "test"],
      "art": "testen",
      "modelle": {"DeepSeek": "mittel", "Claude Haiku": "weit"}
    },
    "apk_installieren": {
      "befehl": ["/usr/bin/adb", "install", "-r", "build/beispiel.apk"],
      "art": "geraet"
    },
    "dienst_neustart": {
      "befehl": ["/usr/bin/systemctl", "--user", "restart", "beispiel.service"],
      "art": "geraet",
      "mindestvertrauen": "mittel"
    }
  }
}
```

`befehl` enthält den absoluten Programmpfad und die festen Argumente. Der
Projektordner ist das Arbeitsverzeichnis. Eine Aktion kann Projektcode mit
den Rechten des CWB-Benutzers ausführen. Trage daher nur Befehle und
Bauabläufe ein, denen du außerhalb der Modell-Sandbox vertraust. Programme
der Brücke dürfen keine Zugangsdaten ausgeben. CWB reicht seine
Zugangsumgebung nicht an den Aktionsbefehl weiter und schwärzt bekannte
Schlüssel vor der Übernahme der Ausgabe.

Der Auftrag braucht „Bauen und Testen“. Die Stufen sind `eng`, `mittel`
und `weit`. Das Mindestvertrauen gilt standardmäßig für alle Modelle
und ist ohne Angabe `eng`. Unter `modelle` kannst du es pro Aktion und
Modell überschreiben. Verwende den Ausführernamen für Codex, Kimi,
Ergo, DeepSeek und MiniMax, den Familiennamen mit Präfix wie `Claude Haiku`
für Claude im Abo oder die konkrete Modell-ID bei OpenRouter.
Kennzeichne Installationen, Gerätezugriffe und Dienstneustarts mit
`"art": "geraet"`. der Nutzer bestätigt diese Aktionen einzeln in CWB.

Das Modell fordert eine Aktion mit einer eigenen letzten Zeile an, etwa
`AKTION: bauen`. CWB hängt Aktion, Modell, `EXIT` und das geschwärzte
Log-Ende an den Auftragsbericht fürs Brett an und gibt das Ergebnis an
das Modell zurück.

## Voraussetzungen

- Linux mit grafischer Sitzung. Unter Linux und Windows im täglichen Einsatz getestet. Die Windows-Fassung ist auch mit NVDA getestet.
- Python 3 mit dem Modul venv, dazu Git.
- Ein eigener Claude-Code-Zugang, in Claude Code angemeldet.
- Internet für die Installation der Pakete.
- Zum Vorlesen ein Screenreader (NVDA oder Orca); CWB spricht nicht selbst, außer du schaltest in F12 im Reiter Vorlesen „Eigenes Vorlesen“ ein (ab Werk aus).
- Optional: xdotool (Fensterübergabe unter X11), adb (Android-Screenshot), Codex CLI.

## Installation

1. Entpacke das Archiv in einen dauerhaft beschreibbaren Ordner.
2. Starte dort `./installieren.sh`.
3. Bestätige den Haftungshinweis: Nutzung auf eigene Gefahr, keine Haftung im gesetzlich zulässigen Umfang. Ohne Bestätigung wird nichts installiert.
4. Das Skript legt die Umgebung `.venv` an und installiert die Pakete aus `requirements.txt`.
5. Es fragt, ob der optionale lokale Code-Index installiert werden soll. Beim ersten Indexaufbau wird ein Modell heruntergeladen. Der Index bleibt lokal.
6. Es legt einen Eintrag im Anwendungsmenü an.

Die Installation braucht rund 1,2 GB Platz und dauert einige Minuten, weil vor allem PySide6 groß ist. Für die Tests musst du `pytest` selbst installieren (`.venv/bin/pip install pytest`); es gehört nicht zu den Paketen von CWB.

Gestartet wird über das Anwendungsmenü oder mit `./cwb_starten.sh`.

## Erster Start

Beim ersten Start zeigt CWB einen Willkommensdialog, legt die Einstellungsvorlage an und erzeugt den Ordner `~/CWB-Projekte`. Die Einstellungen liegen in `einstellungen.json` im Konfigurationsordner (`~/.config/cwb/` bzw. unter `XDG_CONFIG_HOME`), die Daten (Gedächtnis, Index) unter `~/.local/share/cwb-public`. Der Memory Hub beginnt mit einer leeren Datenbank.

Beim ersten Start legt CWB außerdem den Ordner `.toene` im Paketordner an (Signaltöne).

Mit **Vorhandenes Projekt öffnen** wählst du ein bekanntes Projekt mit den
Pfeiltasten und Eingabe. Über **Anderen Ordner wählen...** öffnest du einen
Ordner direkt an seinem Speicherort. CWB merkt sich die letzten 30 Projekte.

Mit **Neues Projekt anlegen** gibst du einen Namen ein. Der vorgeschlagene
Ort ist `CWB-Projekte` im Benutzerordner. Über **Ort wählen...** kannst du
ihn ändern. **Anlegen** erstellt den Projektordner. Existiert er schon,
fragt CWB, ob du ihn öffnen möchtest. Escape führt eine Ebene zurück und
öffnet auf der obersten Ebene der Projektwahl die Einstellungen.

In der Voreinstellung sind ausgeschaltet: Brücke, automatische Zustellung an den Chat, Leitstand, Wächter, Kontingent-Zeitplan und Screenshot per Pause-Taste.

## Die Oberfläche

- Kopfzeile: Tätigkeit, Datei, Statusmeldung, Tokenzähler, Modell und Kopieren-Schaltfläche.
- Aktivitätsbalken: Farbe und Ton zeigen, ob CWB arbeitet, wartet oder fertig ist.
- Kachelreihe: Befehle als Schaltflächen. Welche erscheinen, stellst du in F12, Reiter Allgemein, ein. Not-Aus und die Zugriffsplakette (Nur lesen oder Lesen und Schreiben) bleiben immer sichtbar.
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

Nach jedem Auftrag legt CWB einen Bericht im Projekt unter `.cwb/bericht/` ab und legt ihn in die Zwischenablage. Strg+Umschalt+K kopiert den Bericht-Text erneut, Strg+F7 die Bericht-Datei, Strg+F6 öffnet den Berichtordner. Mit dem Schalter Bericht als ZIP-Datei (F12, Verhalten) entsteht eine ZIP-Datei.

## Tastenkürzel

- Strg+Eingabe: Auftrag abschicken
- F7: Zwischenablage abschicken
- F8: Not-Aus, bricht den laufenden Auftrag ab
- Escape: Ansage abbrechen oder Rückfrage mit Nein beantworten
- Eingabe: Rückfrage mit Ja beantworten
- F1: Hilfefenster mit allen Kürzeln
- F6: nächster Bereich
- Strg+Q: CWB beenden
- Alt+E Eingabe, Alt+A Abschicken, Alt+V Verlauf, Alt+S Statuszeile, Alt+K Kacheln
- F2: Wo stehen wir
- F3: letzte Antwort vorlesen
- Strg+L: markierten Text vorlesen
- Strg+K: Verlauf kopieren
- Strg+0: Schrift zurücksetzen
- Umschalt+F6 schaltet zwischen **Pausieren** und **Weitermachen** um. Der große gelbe Knopf mit Dreieck zeigt die Pause an. Laufende Aufträge dürfen fertig werden, und CWB merkt sich Pause und Warteschlange beim Neustart.
- F4: Warteschlange leeren, Umschalt+F4: Warteschlange verwalten, Strg+F4: CWB neu starten
- F5: vorgemerkten Auftrag trotzdem ausführen
- Strg+Umschalt+K: Bericht-Text kopieren, Strg+F6: Berichtordner öffnen, Strg+F7: Bericht-Datei kopieren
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

Sechs Reiter. Änderungen wirken sofort und werden in `einstellungen.json` gespeichert. Strg+Tab wechselt den Reiter, Tab geht durch die Einstellungen, Escape schließt.

- Allgemein: Arbeiten (automatisch Projekt wechseln, doppelte Aufträge nachfragen, Zwischenablage überwachen), Berichte, Kacheln.
- Vorlesen: Eigenes Vorlesen (ab Werk aus) und die Signaltöne.
- KI-Dienste: Claude-Zugang, Kontingentgrenzen, Sparmodus, Reihenfolge der KI-Dienste (Leertaste schaltet an oder aus, Strg+Pfeil verschiebt), Verhalten bei Ausfall, OpenRouter-Schlüssel.
- Projekte: zusätzliche Projekte, Projektordner und Skill-Ordner.
- Sicherheit: wann CWB nachfragt, freigegebene Ordner.
- Erweitert: Gedächtnis und Suche, Brücke, Rechte und Vertrauensstufen, Leitstand, Modelle, Hintergrundprozesse, zusätzliche Bedienung, Tokenverbrauch, Skills.

## Sicherheit

CWB sperrt Systemordner, Programmordner und Dateien mit Zugangsdaten (zum Beispiel `.env` und Schlüsseldateien). Verbotene Shell-Befehle werden immer abgelehnt. Dazu kommen vier Schutzpunkte, die du in F12, Reiter Sicherheit, einzeln ausschalten kannst. Sie sind ab Werk so eingestellt, dass nichts ungefragt nach außen geht.

Vier Schutzpunkte sind ab Werk an. Jeder lässt sich in F12, Reiter Sicherheit, einzeln ausschalten.

- **Sicherheitsrückfrage bei Befehlen.** Wirkung: Terminalbefehle laufen nur ohne Rückfrage, wenn sie auf einer kurzen Liste harmloser Befehle stehen (zum Beispiel `ls`, `cat` und `grep` im Projekt, `git status`, `git diff`). Alles andere wird vorgelesen und abgefragt; `git push`, `scp`, `rsync` und `ssh` immer. Standard: an. Ausschalten: F12, Verhalten, „Sicherheitsrückfrage bei Befehlen“. Die Einzelausnahmen „Internetzugriff“, „Löschen“ und „Installieren ohne Rückfrage“ bleiben ab Werk aus. Verbotene Befehle sind immer gesperrt.
- **Zugangsdaten auch in Terminalbefehlen sperren.** Wirkung: Befehle, die Dateien wie `.env`, SSH-Schlüssel, Token oder Zertifikate nennen, werden abgelehnt, auch bei `#RUN#`. Standard: an. Ausschalten: F12, Verhalten, „Zugangsdaten auch in Terminalbefehlen sperren“.
- **Vor Zugriff außerhalb des Projekts fragen.** Wirkung: Bevor Claude Code einen Ordner außerhalb von Projekt und Freigaben anfasst, fragt CWB vorher nach (Eingabe = ja, Escape = nein). Ein Ja gilt nur für den laufenden Auftrag. Standard: an. Ausschalten: F12, Verhalten, „Vor Zugriff außerhalb des Projekts fragen“; dann wird so ein Zugriff nur angesagt.
- **Sicherungspunkt automatisch nach GitHub schieben.** Wirkung: Nach jedem Sicherungspunkt schiebt CWB den Stand ins Netz, wenn das Projekt ein Fernarchiv hat. Standard: aus, der Sicherungspunkt bleibt lokal. Einschalten: F12, Verhalten, „Sicherungspunkt automatisch nach GitHub schieben“.

Fehlt ein Schalter in `einstellungen.json` oder ist die Datei nicht lesbar, gelten die sicheren Werte: Rückfragen an, Push aus, Ordnergrenze streng, Sperrliste für Befehle an. Bei einer unlesbaren Datei sagt CWB das einmal an. Die Datei `einstellungen.beispiel.json` enthält diese sicheren Werte.

## Brücke zum Chat

Der Client für die Brücke ist enthalten, der dazugehörige Server (Connector-Dienst) nicht. Die Brücke ist ab Werk aus. Ohne eigenen Connector brauchst du sie nicht.

## Haftung und Lizenz

Nutzung auf eigene Gefahr. Keine Haftung im gesetzlich zulässigen Umfang. Die Lizenz ist MIT, siehe `LICENSE`.

## Projektrollen und Qualitätskonto

**Strg+F12** öffnet das Brett „Rollen und Qualität“. Dort sieht der Nutzer die
erlaubten Ausführer, die gemessene Erfolgsquote und aktive Sperren des
geöffneten Projekts. Das Eingabefeld nimmt Rollenbefehle als JSON entgegen.

Eine Auftragskopfzeile wie `Rolle: pruefen` weist dem Auftrag eine Rolle zu.
Ohne Rollenangabe gilt `bauen`. Unterstützte Rollen sind `bauen`, `pruefen`,
`testen`, `installieren`, `dienst_neustart` und `entwerfen`. Die Rollenwahl
gilt für Modellaufträge. Die verwaltete Werkzeugbrücke prüft zusätzlich die
Rolle der angeforderten Aktion. Für Geräteaktionen gilt weiterhin des Nutzers
Freigabe.

Mit folgendem Befehl setzt der Nutzer oder Chat-Claude die vollständige Matrix.
Ausführernamen gelten für alle Modelle des Ausführers. Eine konkrete Modell-ID
beschränkt den Eintrag auf dieses Modell. Fehlende Rollen sind nach dem Setzen
gesperrt. Ohne eigene Matrix gilt die im Brett angezeigte „Standardmatrix“.
Sie erlaubt allen konfigurierten Ausführern alle Rollen. Gemessene Sperren
des Qualitätskontos gelten auch mit der Standardmatrix.

```json
{"aktion":"setzen","rollen":{"bauen":["Codex"],"pruefen":["claude-sonnet-5"],"testen":["Codex"]}}
```

CWB hält je Projekt eine eigene `rollen.json` und `qualitaet.sqlite3` neben
`einstellungen.json` unter `rollen/<SHA-256 des aufgelösten Projektpfads>/`.
Unter Windows liegt `rollen/` im lokalen CWB-Datenordner. Der Speicherort
liegt außerhalb des Projektordners.

CWB zählt pro Modell und Rolle jeden Auftrag mit mindestens einer Messung
einmal. Ein negatives Signal macht den Auftrag zum Fehlschlag. CWB übernimmt
Exitcodes verwalteter Testaktionen, Exitstatus erkannter direkter Testbefehle
und protokollierte Claude-Rückfragen. Prüfer-Rückgaben und beobachtete
App-Abstürze werden mit der Auftragskennung und Modell-ID aus dem
Auftragsbericht nachgetragen. Der folgende Befehl liefert eine
Prüfer-Rückgabe. Für `pruefer` und `tests` bedeutet `true` bestanden. Für
`app_abgestuerzt` und `rueckfragen` bedeutet `true` eingetreten.

```json
{"aktion":"messen","auftrag":"bruecke:123","modell":"Codex","rolle":"bauen","signal":"pruefer","wert":false}
```

Die Einstellungen `qualitaet_fehlschlaege`, `qualitaet_mindestquote` und
`qualitaet_mindestauftraege` haben die Standardwerte 3, 70 und 5. Nach drei
gemessenen Fehlschlägen in Folge oder unter 70 Prozent bei mindestens fünf
gemessenen Aufträgen sperrt CWB das Modell für die Rolle. Der Befehl unten
öffnet ein neues Messfenster für dieses Modell und diese Rolle.

```json
{"aktion":"entsperren","modell":"Codex","rolle":"bauen"}
```

Chat-Claude sendet Rollenbefehle als CODE-Auftrag an den Connector und gibt
den genauen Namen des in CWB geöffneten Projekts an. Der Text beginnt mit
`#ROLLEN#`, gefolgt von einem JSON-Objekt mit `projekt`, `nonce` und `befehl`.
`nonce` besteht aus 32 zufälligen kleinen Hexzeichen und wird pro Befehl
einmal vergeben. Die zusätzliche Eigenschaft `signatur` enthält den
Hex-Tag von HMAC-SHA256 über das Objekt vor Einfügen der Signatur. Zum
Signieren werden die JSON-Schlüssel sortiert, UTF-8 und die Trennzeichen
`(",", ":")` ohne Leerzeichen verwendet. Der gemeinsame 32-Byte-Schlüssel
muss autorisiert für Chat-Claude bereitgestellt werden. CWB liest ihn
hexkodiert aus `rollen/bruecke.hmac` neben den projektspezifischen Rollenordnern. Der
Connector liefert den aktuellen Brettstand als Auftragsbericht zurück.
`{"aktion":"status"}` ruft den Stand ab.
