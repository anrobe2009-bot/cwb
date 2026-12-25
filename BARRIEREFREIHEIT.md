# Barrierefreiheit in CWB 1.19.1

Gebaut und selbst geprüft nach DIN EN 301 549 und WCAG 2.2, Stufe AA. Prüfung mit KI-Unterstützung und automatischen Tastaturtests. Keine Prüfung durch Dritte. Test mit NVDA steht noch aus.

**Umfang der bisherigen Prüfung**  
Für diese Übernahme liefen die statischen Tastaturtests, Kontrastberechnungen und Tests mit simulierten Screenreadern. Der Durchlauf mit echten Qt-Tastendrücken steht in dieser Version noch aus. In der Testumgebung fehlte PySide6. Auch Orca, Windows, Systemdialoge, der Fokuswechsel zwischen Fenstern und die Darstellung bei 200 % müssen noch praktisch geprüft werden.

## Bedienung ohne Maus

Tab wechselt von der Eingabe zu Senden, Verlauf, Kopieren, Brücke, Leitstand, Warteschlange, Hintergrund, Such-Effizienz, Pause, Kontingentfreigabe und den Kacheln. Einstellungen steht am Ende. Verborgene und deaktivierte Elemente werden übersprungen. Umschalt+Tab geht zurück. Tab verlässt das Eingabefeld.

Ohne laufenden Screenreader sagt CWB selbst an, wo der Fokus steht und was Pfeil- oder Leertaste geändert haben. Neben NVDA oder Orca schweigt diese Ansage.

- Eingabe und Leertaste betätigen die fokussierte Schaltfläche oder das anklickbare Statusfeld. Bei einer offenen Rückfrage hat Eingabe die Bedeutung Ja. Escape bricht zuerst eine laufende Ansage ab und beantwortet die Frage bei ruhender Ansage mit Nein.
- Strg+Eingabe sendet, F1 nennt die Tastenkürzel, F5 springt zur Eingabe oder führt einen vorgemerkten Auftrag aus. F11 führt zum Verlauf, F12 zu den Einstellungen. Umschalt+F6 schaltet die Warteschlangenpause um.
- Umschalt+F4 öffnet die Warteschlange. Pfeiltasten wählen einen Eintrag. Menütaste oder Umschalt+F10 öffnet sein Menü. Entf entfernt ihn.
- In den Einstellungen wechselt die Reiterleiste mit den Pfeiltasten, Strg+Tab oder Strg+Bild auf/ab. Tab führt in den Inhalt. Leertaste schaltet eine Option um. Im Revolver verschiebt Strg+Pfeil hoch/runter den Eintrag.
- Escape schließt Dialoge. Die Werkbank gibt den Fokus an das auslösende Element zurück, sofern es noch verfügbar ist. Die Ersteinrichtung speichert wie bisher auch beim Schließen mit Escape.

## Screenreader und Darstellung

Beschriftungen sind mit den zugehörigen Feldern verbunden. Die eigene Reiterleiste nennt Titel, Position und Auswahl. Statusfelder melden Änderungen. Wer im Verlauf liest, behält beim Anhängen von Text Leseposition und Auswahl. Die Beschreibung des Verlaufs nennt die letzte Antwortquelle. Der kopierbare Text bleibt unverändert.

Unter Einstellungen → Sprache → Eigene Sprachausgabe gibt es Automatisch, Immer und Aus. Automatisch erkennt NVDA oder Orca und nutzt nach Möglichkeit den NVDA-Controller oder ein Qt-Ansageereignis. Immer nutzt den eingestellten Sprachweg. Aus lässt Signaltöne verfügbar. Welche Meldungen tatsächlich vorgelesen werden, muss mit den Screenreadern geprüft werden.

Der goldene Fokus hat zum dunklen Grund einen berechneten Kontrast von 12,4 zu 1, der Grundtext 17,0 zu 1. Das sind Stichproben. Auf hellen Kacheln ist die dunkle Außenfläche für die Sichtbarkeit wichtig. Die Oberfläche skaliert weiterhin mit der Fenstergröße. Strg+0 setzt die Schrift zurück, Strg+Mausrad bleibt gesperrt. Ein unabhängiger Tastaturzoom ist nicht vorhanden.

## Automatische Prüfung unter Linux

Im Projektordner mit vollständig installiertem Projekt-venv ausführen. Das Skript erstellt eine temporäre Kopie aus Quelltexten und Stildateien, verwendet ein leeres HOME und startet Qt offscreen. Die Tastaturprüfung trennt die Aktionen vor dem Auslösen der Schaltflächen. Verbindungstests und echte Aufträge gehören nicht zum Durchlauf.

```bash
bash tools/tastatur_testen.sh
bash tools/tastatur_testen.sh core index
```

Der erste Aufruf prüft Tastatur, Barrierefreiheit, Screenreader-Logik, Sprache und Version. Der zweite startet die Tests in core und index. Die statische Prüfung erkennt mögliche Mausfunktionen und Fokusregeln im Quelltext. Sie kann weder die tatsächliche Darstellung noch die Ausgabe eines Screenreaders bestätigen.
