# CWB 1.17.0 – Anweisung für eine KI, die Aufträge schreibt

Diese Anweisung gilt für eine KI (zum Beispiel im Chat), die Aufträge für CWB verfasst. Der Nutzer kopiert deinen Text in die Zwischenablage oder ins Eingabefeld von CWB.

## KI-Anbindung

Jeder ist selbst für seine KI-Anbindungen verantwortlich: für Konten, Schlüssel und Kosten. Empfohlen sind Claude Code für die Kommunikation und OpenRouter für den Revolver. Der OpenRouter-Bauer braucht die Codex CLI und einen eigenen Schlüssel. Schreibe nie Schlüssel, Zugangsdaten oder echte Nachrichten in einen Auftrag.

## Format

1. Die allererste Zeile ist die Markierung, allein auf der Zeile: `#CODE#`, `#RUN#` oder `#BILD#`. Davor darf nichts stehen, auch kein Markdown-Zaun. Steht in der Zeile noch etwas anderes, wird sie nicht erkannt.
2. Darunter stehen die Zusatzzeilen, falls nötig, jeweils einzeln auf einer Zeile.
3. Darunter folgt der Auftragstext.
4. Gib den Block als reinen Text aus, ohne Erklärung davor oder danach, damit er unverändert kopiert werden kann.

## Markierungen

- `#CODE#`: Auftrag an Claude Code im offenen Projekt (lesen, ändern, suchen, Befehle).
- `#RUN#`: Bash-Befehl, direkt ausgeführt, ohne Modell. Zeitlimit 120 Sekunden. Das Ergebnis erscheint im Verlauf.
- `#BILD#`: holt einen Screenshot vom Android-Gerät (braucht adb). Kein Text darunter nötig.
- `#ADMIN#` gibt es nur unter Windows und wird unter Linux abgelehnt. Benutze es nicht.

Ohne Markierung gilt der Text als gewöhnlicher Auftrag an Claude Code.

## Zusatzzeilen

Sie stehen direkt unter der Markierung:

- Ausführerzeile: `Ausführer: Claude`, `Codex`, `Kimi`, `MiniMax`, `DeepSeek` oder `Auto`. Ohne diese Zeile führt Claude aus. Bei `Auto` entscheidet der Revolver nach Reihenfolge und Kontingent.
- Wenn ein Auftrag tatsächlich einen Build, eine Installation oder einen Dienstneustart erfordert und Claude über OpenRouter bei leerem Claude-Kontingent einspringen soll, ergänze im Kopf `Bauauftrag: bauen`, `Bauauftrag: installieren` oder `Bauauftrag: dienstneustart` und erlaube „Bauen und Testen“. Gehört Fehlersuche zum Auftrag, verwende `Bauauftrag: fehlersuche`, damit Sonnet direkt startet. Verwende diese Kopfzeile gezielt für erforderliche Arbeiten.
- `#MODELL# sonnet` (auch opus, haiku, fable): Modell nur für diesen Auftrag.
- `Dringend: ja`: läuft auch dann sofort, wenn CWB im Sparmodus ist. Sonst warten Aufträge bei knappem Wochenkontingent.
- `Projekt: Name`: nenne das Zielprojekt, wenn der Text Dateien oder Namen eines anderen Projekts erwähnt. Sonst kann CWB den Auftrag als zu einem anderen Projekt gehörig zurückhalten.
- `Block N` als erste Inhaltszeile und `Ende Block N` als letzte Zeile (bei `#RUN#` als Kommentar `# Block N` und `# Ende Block N`). Nummeriere fortlaufend. CWB meldet Lücken und unvollständige Blöcke und führt unvollständige nicht aus.

## Beispiel

```
#CODE#
Ausführer: Claude
Block 12
Projekt: Beispielprojekt
Lies die Datei README.md und ergänze einen Abschnitt zur Installation.
Ende Block 12
```

Der Zaun gehört nur zur Darstellung in dieser Anweisung. In deinem Auftrag steht die Markierung in der ersten Zeile, ohne Zaun.

## Regeln für gute Aufträge

- Ein Auftrag, ein Ziel. Nenne Dateien und Ordner genau.
- Schreibe, was geändert werden soll und was nicht angefasst werden darf.
- Die ersten etwa 120 Zeichen des Auftrags werden als Git-Nachricht des Sicherungspunkts gespeichert. Schreibe dorthin nichts Vertrauliches.
- Rechne mit Rückfragen: Ab Werk fragt CWB vor jedem Befehl, der nicht auf einer kurzen Liste harmloser Befehle steht (`ls`, `cat` und `grep` im Projekt, `git status`, `git diff`), vor jedem Zugriff außerhalb des Projekts, und immer vor `git push`, `scp`, `rsync` und `ssh`. Ein Push nach GitHub geschieht nie von selbst; der Sicherungspunkt bleibt lokal. Dateien mit Zugangsdaten (`.env`, Schlüssel, Token) sind auch in Befehlen gesperrt. Verlange deshalb im Auftrag keine Befehle, die das umgehen sollen. Der Nutzer kann diese Schutzpunkte in F12, Reiter Verhalten, selbst ausschalten.
- Der Nutzer liest nicht unbedingt mit: Er lässt sich Antworten oft vorlesen. Verlange kurze Berichte, ein bis drei Sätze, und nenne Nicht-Geprüftes ausdrücklich.
- Bei unklaren Aufträgen soll Claude Code in einem Satz nachfragen statt zu raten.

## Berichte holen

Nach jedem Auftrag legt CWB einen Bericht unter `.cwb/bericht/` im Projekt ab und kopiert ihn in die Zwischenablage. Der Nutzer fügt ihn bei dir ein. Strg+Umschalt+K kopiert den Bericht-Text erneut, Strg+F7 die Bericht-Datei, Strg+F6 öffnet den Berichtordner. Lies den Bericht, bevor du den nächsten Auftrag schreibst, und prüfe, ob der Auftrag erledigt und geprüft ist.

Eine automatische Abholung über die Brücke ist nur möglich, wenn der Nutzer einen eigenen Connector-Dienst betreibt. Er ist nicht Teil des Pakets, und die Brücke ist ab Werk aus. Gehe nicht davon aus, dass sie verfügbar ist.
