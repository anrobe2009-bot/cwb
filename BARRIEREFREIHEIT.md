# Barrierefreiheit in CWB

Für NVDA und reine Tastaturbedienung gebaut, Test mit NVDA steht noch aus, Rückmeldungen willkommen.

Unter Linux ist Orca vorgesehen; auch das ist nicht mit dem echten Screenreader geprüft.

## Tab-Reihenfolge im Hauptfenster

Eingabe → Senden → Verlauf → Kopieren → Brücke → Leitstand → Warteschlange → Such-Effizienz → Kacheln (Einstellungen zuletzt). Verborgene Elemente überspringt Qt. Warteschlange und Such-Effizienz sind per Tabulator erreichbar, Eingabe- oder Leertaste öffnet sie.

## Wichtige Tastenkürzel

- Strg+Eingabe: Auftrag abschicken
- F11: zum Verlauf, F5: zur Eingabe
- F3: letzte Antwort vorlesen, Strg+L: Markiertes vorlesen, Escape: Ansage abbrechen
- F1: Hilfe mit allen Kürzeln, F12: Einstellungen, F9: Projekt wechseln
- F8: Not-Aus, F10: Nur-Lesen umschalten, Umschalt+F4: Warteschlange verwalten
- In den Einstellungen: Strg+Tab und Pfeiltasten wechseln den Reiter, Escape schließt. Danach kehrt der Fokus zum zuvor fokussierten Element zurück (gilt auch für die übrigen Dialoge).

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
