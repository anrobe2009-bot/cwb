# CWB — Code Workbench

Barrierefreie Desktop-Oberfläche (PySide6) für Claude Code, für einen blinden
Nutzer per Spracheingabe/-ausgabe bedienbar. Jede Funktion ist über F-Taste
und Schaltfläche erreichbar; gesprochen wird nur, was man wissen muss.

## Versionsnummer

Die Version steht als Konstante `VERSION` in `core/pfade.py`; Fenstertitel,
Einstellungen (F12), Hilfe (F1) und der Start-Logeintrag lesen sie von dort.
Format `Hauptversion.Nebenversion.Fehlerbehebung`, z. B. `1.2.3`:

- letzte Stelle hochzählen bei einer Fehlerbehebung,
- mittlere Stelle bei einer neuen Funktion,
- erste Stelle bei einem großen Umbau.

## Dateien in core/

- **fenster.py** — Hauptfenster (`Werkbank`), Aktivitätsbalken und `main()`.
  Gestaltung ausschließlich in `stil.qss`.
- **datenordner.py** — reines Python ohne Qt und ohne Log-Einrichtung beim
  Laden: kennt `%LOCALAPPDATA%\CWB`, wo die Daten liegen, damit sie
  jeden Programmwechsel überleben. `daten_umziehen()` holt
  alte Bestände aus dem Programmordner einmalig herüber (SQLite-Backup-API,
  Nachtrag fehlender Einträge, Ordner per Umbenennen) und wird von
  `pfade.py` beim Laden aufgerufen; alte Datenbanken bleiben erhalten. `erstuebernahme()`
  (aus `fenster.main()`) ist der Gegenfall: startet eine installierte Fassung
  mit leerem Datenordner, kopiert sie einmalig Gedächtnis, Index und
  `einstellungen.json` aus einer älteren Datenhaltung auf demselben Rechner
  (CWB-Ordner aus `~/.claude.json`, `%APPDATA%\CWB`); nie verschieben,
  Marker `uebernahme.json` im Datenordner, bei Fremden passiert still nichts.
- **grundlagen.py** — Pfade, Log-Einrichtung, `einstellungen.json`, Skalierung des
  Stilblatts, Liste der offenen Fenster, `slot_geschuetzt`. Liegt getrennt, weil
  fenster.py beim Start als Hauptmodul läuft und nicht zurückimportiert werden darf.
- **faden.py** — `SitzungsFaden`, hält die `Sitzung` in einem eigenen Thread und
  meldet sich nur über Qt-Signale zurück.
- **projektwahl.py** — `ProjektListe` und die Startansicht `Start`. Welche Klasse
  geöffnet wird, reicht der Aufrufer als `werkbank_klasse` herein.
- **einstellungen.py** — `EinstellungenFenster`, die Seite hinter F12 und der
  Kachel „Einstellungen“: zehn Reiter von A bis Z (Freigaben, Kacheln, Leitstand,
  Pfade, Projekte, Revolver, Skills, Sprache, Töne, Verhalten); Schalter und Felder
  darin ebenfalls alphabetisch, Ausnahmen mit fester Bedeutung (Revolver-Liste,
  Sprachstufen, Paare wie Sparmodus mit Schwelle) behalten ihre Reihenfolge.
  Änderungen wirken sofort und landen in `einstellungen.json`.
- **kopfzeile.py** — `Ausgabekopf`: Tätigkeitsplakette, Dateianzeige,
  Statusmeldung, Tokenzähler, Modellwahl (Auswahlfeld) und Kopieren-Schaltfläche.
- **modelle.py** — wählbare Modelle: deutsche Kurzhinweise, Rückfallliste und
  die Merkfunktionen für `einstellungen.json` (Schlüssel `modell`). Welche
  Modelle das Abo hergibt, liest `sitzung.py` bei jeder Verbindung frisch über
  `get_server_info()["models"]` — dieselbe Liste, aus der `claude --model` wählt.
- **sitzung.py** — Anbindung ans Claude Agent SDK. `Sitzung` führt Aufträge aus,
  meldet Ereignisse/Zustände (Balkenfarbe, Ton), prüft Berechtigungen über
  `sicherheit.Wache`, stellt Rückfragen bei kritischen Aktionen, zählt Tokenverbrauch.
- **revolver.py** — reine Logik der fünf Patronen (Claude, Codex, Kimi, MiniMax,
  DeepSeek): Reihenfolge und An/Aus aus `einstellungen.json`
  (`revolver_reihenfolge`, `revolver_aus`, F12 → Revolver), Sperren mit
  Rückkehrzeit, Limit-Erkennung im Meldungstext, Claude-Wochenformel.
- **modellwechsel.py** — Claude-Stufe des Revolvers: Reihenfolge Sonnet, Opus,
  Haiku bei modellbezogenem Limit, Texterkennung, Merker je Modell.
- **sicherheit.py** — reines Python, keine Oberfläche. `Ordnergrenze` sperrt hart
  Windows, beide Programme-Ordner und den Ordner über CWB (nur ihn selbst samt
  `.git`, seine Unterordner sind die Projekte), dann Geheimnisdateien (.env,
  Keys, …); Pfade außerhalb von Projekt und Freigaben sind nur für den laufenden
  Auftrag erlaubt und werden beim ersten Zugriff je Ordner angesagt
  (`Urteil.hinweis`), nie in `einstellungen.json` geschrieben. `GitNetz` legt vor
  jedem Auftrag einen Git-Sicherungspunkt an und kann zurückrollen. Klassifiziert
  Shell-Befehle in frei / rückfragepflichtig / verboten. `Wache` bündelt beides.
- **sprache.py** — Signaltöne und Meldungen an den Screenreader (Barrierefreiheits-
  Ereignis). CWB spricht nicht selbst, kein TTS-Aufruf.
- **stammwissen.py** — Wissen außerhalb der Projekte, im Datenordner unter
  `stammwissen/`: `stamm.md` (gilt überall, je Ast eine Zeile), `ast/<projekt>.md`
  (vier feste Abschnitte, höchstens 4000 Zeichen) und `verlauf/<projekt>.md` (nur
  angehängt, nie geladen). Jeder Ausführer bekommt Stamm und Ast vor dem Auftrag
  und liefert am Ende einen Block `<cwb-wissen>`, den CWB übernimmt und ausblendet.
  Schlüssel und Passwörter werden gefiltert.

Einstiegspunkt ist `fenster.main()`.

## Konventionen

- Strikte Trennung: keine Inline-Scripts, keine Inline-Styles, keine
  Inline-Event-Handler. Scripts in .js, Styles in .css, Handler nur über
  `addEventListener`.
- Barrierefreiheit hat Vorrang, die Oberfläche muss für sehende Nutzer trotzdem
  gut aussehen.
- Flexible, responsive Raster. Keine festen Pixelgrößen.
- Jede neue Werkzeugdatei bekommt Fehler-Logging über das Modul `logging`
  (siehe Muster in core/*.py: eigener Logger je Modul, Datei `cwb_fehler.log`).
- Fokusrahmen: immer 4 px Gold (#ffcc33) um genau das fokussierte Element, innerhalb
  seiner Fläche, nie um eine Gruppe; zentral in `stil.qss` geregelt, Grundrand gleich breit.
- Deutsche Bezeichner im gesamten Code (Klassen, Funktionen, Variablen).
