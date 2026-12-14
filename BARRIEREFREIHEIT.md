# Barrierefreiheit in CWB

Für NVDA und reine Tastaturbedienung gebaut, Test mit NVDA steht noch aus, Rückmeldungen willkommen.

Unter Linux ist Orca vorgesehen; auch das ist nicht mit dem echten Screenreader geprüft.

## Tab-Reihenfolge im Hauptfenster

Eingabe → Senden → Verlauf → Kopieren → Brücke → Leitstand → Warteschlange → Such-Effizienz → Kacheln (Einstellungen zuletzt). Verborgene Elemente überspringt Qt. Warteschlange und Such-Effizienz sind per Tabulator erreichbar, Eingabe- oder Leertaste öffnet sie.

## Tastaturbedienung

Geprüft mit `core/tastatur_pruefung.py` (offscreen, temporäre Testdaten, echte Tastendrücke) und als Regressionsschutz in `core/test_tastatur.py`.

**Kürzel im Hauptfenster**

- Strg+Eingabe: Auftrag abschicken. Eingabe oder Leertaste auf „Senden“ ebenso.
- F1 Hilfe mit allen Kürzeln, F2 Wo stehen wir, F3 letzte Antwort vorlesen, Strg+L Markiertes vorlesen, Escape Ansage abbrechen (bei Rückfrage: Nein)
- F4 Warteschlange leeren, Umschalt+F4 Warteschlange einzeln verwalten, Strg+F4 Neustart
- F5 zur Eingabe (oder Auftrag trotz Warnung ausführen), F6 Bericht-Text kopieren, Strg+F6 Berichtordner öffnen, Strg+F7 Bericht-Datei kopieren
- F7 aus Zwischenablage abschicken, F8 Not-Aus, F9 Projekt wechseln, F10 Nur-Lesen umschalten, F11 zum Verlauf, F12 Einstellungen
- Umschalt+F8 Brücke, Umschalt+F9 Leitstand, Strg+Z letzten Auftrag zurücknehmen, Strg+B Bild anhängen, Strg+K Ausgabe kopieren, Strg+0 Schrift zurücksetzen
- Eingabetaste bei offener Rückfrage: Ja

**Bedienwege ohne Kürzel**

- Tab und Umschalt+Tab: Eingabe, Senden, Verlauf, Kopieren, Brücke, Leitstand, Warteschlange, Such-Effizienz, Kacheln. Tab verlässt das Eingabefeld (kein Tabulatorzeichen im Auftrag).
- Kacheln, Brücke/Leitstand, Warteschlange und Such-Effizienz: Eingabe- oder Leertaste löst aus.
- Einstellungen: Tab zur Reiterleiste, Pfeiltasten oder Strg+Tab / Strg+Bild auf/ab wechseln den Reiter, Tab geht in den Inhalt, Leertaste schaltet, Escape schließt. Strg+Pfeil hoch/runter verschiebt eine Patrone im Revolver. Auswahlgruppen (zum Beispiel Sprachstufe) haben einen Tab-Stopp, die Pfeiltasten wechseln darin.
- Warteschlange verwalten: Pfeiltasten wählen, Entf oder „Entfernen“ löscht, Menütaste oder Umschalt+F10 öffnet das Kontextmenü am gewählten Eintrag.
- Projektwahl: Pfeiltasten und Eingabe. Ersteinrichtung: Tab, Eingabe übernimmt.
- Escape schließt jeden Dialog; danach steht der Fokus wieder am auslösenden Element.

**Was geändert wurde** (Lücken, die der Durchlauf fand): Tab blieb im Eingabefeld hängen; Eingabetaste löste Kacheln und „Kopieren“ nicht aus (das Fensterkürzel „Eingabe“ verschluckte sie); Warteschlange und Such-Effizienz waren nur mit der Maus erreichbar; das Kontextmenü der Warteschlange gab es nur per Rechtsklick.

**Noch nicht tastaturbedienbar oder nicht geprüft (ehrlich)**

- Die Meldung beim Zeigen mit der Maus (Ansage bei Mauszeiger) gibt es per Tastatur nur über die Fokusansage; sie ist an Stufe 2 der Sprachausgabe gebunden.
- Datei- und Ordnerauswahl sind die Standarddialoge des Systems; ihre Tastaturbedienung liegt beim Betriebssystem und wurde nicht geprüft.
- Der Wächter-Knopf (kleiner Farbpunkt) ist reine Anzeige und nicht fokussierbar; sein Zustand kommt über Töne und Ansage.
- Die Prüfung läuft offscreen: echte Menü- und Kontextmenütasten der Plattform, Windows und Fokuswechsel zwischen Fenstern sind damit nicht abgedeckt.
- Das Drücken von Leertaste/Eingabe auf Einstellungs-Schaltflächen wurde nicht ausgeführt (Wirkung nach außen, etwa Ordner öffnen, Verbindungstest); geprüft ist, dass sie Tab-Fokus und einen Namen haben.

## Was für Screenreader getan wurde

- Jedes bedienbare Element hat einen Namen; Beschriftungen sind per Buddy mit ihrem Feld verbunden.
- Reiterleiste der Einstellungen: Name „Reiter: Titel, x von y, ausgewählt“, jeder Reiterknopf nennt seine Stelle und ob er ausgewählt ist. Die Rolle ist Schaltfläche, nicht „Reiter“ (eigene Leiste, keine QTabBar).
- Statusfelder (Warteschlange, Brücke, Leitstand, Modell, Such-Effizienz, Freigaben, Tätigkeit im Balken) melden Änderungen als Barrierefreiheits-Ereignis.
- Verlauf: Lesecursor, Auswahl und Scrollstellung bleiben beim Anhängen neuer Absätze stehen, solange der Fokus im Verlauf liegt. Nur bei Fokus im Eingabefeld rollt er ans Ende. Eigene Aufträge beginnen mit „Du:“, der erste Absatz einer Antwort mit „Claude:“.
- Fokusrahmen: Gold #ffcc33, auch an den neuen Statusfeldern.

## Eigene Sprachausgabe neben dem Screenreader

Einstellungen, Reiter Sprache, „Eigene Sprachausgabe“:

- Automatisch (Standard): läuft NVDA, gehen Meldungen über den NVDA-Controller statt über SAPI. Läuft Orca, gehen sie als Ansage-Ereignis an Orca. Was ein Screenreader beim Fokuswechsel ohnehin vorliest, sagt CWB dann nicht zusätzlich.
- Immer: CWB spricht wie eingestellt, auch neben dem Screenreader.
- Aus: CWB spricht nie, es bleiben die Signaltöne.

Erkennung: NVDA über Controller-DLL und Prozess `nvda.exe`, Orca über den Prozess `orca`. Das Ergebnis gilt drei Sekunden; Fehler dabei zählen als „läuft nicht“.

## Kontrast (WCAG: Text 4,5:1, Bedienelemente 3:1)

Gemessen an stil.qss, verlauf.css, waechter.qss. Nichts geändert, weil nichts Wesentliches darunter lag. Unter der Grenze:

- Fokusgold #ffcc33 gegen die Pastellflächen der Kacheln innen: 1,1 bis 1,4. Der Rahmen grenzt außen an den dunklen Fensterhintergrund (12,9:1) und bleibt dort gut sichtbar.
- Deaktivierte Kacheln: 3,6:1 (deaktiviert, von WCAG ausgenommen).
- Rand des Brücken-Chips „aus“: 3,5:1, über 3:1.

## Ungetestet

- Alles mit echtem NVDA und echtem Orca (Ansage-Ereignis, NVDA-Controller, Prozesserkennung).
- Ob Qt-Namensänderungen der Reiterleiste von NVDA beim Pfeiltasten-Wechsel vorgelesen werden.
- Windows-Zweig nur per Monkeypatch geprüft (core/test_barrierefreiheit.py).
- Skalierung bei gesperrtem Strg+Mausrad: nicht geändert, Strg+0 setzt die Schrift zurück.
