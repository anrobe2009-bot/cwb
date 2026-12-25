# CWB für Windows x64 bauen

Die Windows-Fassung ist im täglichen Einsatz und mit NVDA getestet. Der Workflow `windows-paket.yml` wird in
GitHub Actions manuell auf `windows-latest` gestartet. Er liest die Version aus
`VERSION` und stellt MSI, ZIP und `SHA256SUMS.txt` als Artefakt bereit.
Der UpgradeCode `A20246BE-E4A8-4F39-A782-936484650F35` bleibt für alle CWB-x64-MSI-Versionen gleich.

1. Der Runner lädt das offizielle Python-3.12-Embeddable-Archiv für AMD64 herunter.
   Die eingebettete Laufzeit ist für private Installationen gedacht und enthält
   Interpreter, Standardbibliothek und Laufzeit-DLLs in einer portablen Struktur.
   Dieselbe Struktur funktioniert im MSI und im ZIP, unabhängig von Registry
   und Python-Installation des Zielrechners. Python aus `setup-python` dient
   als Build-Werkzeug für pip und die Paketskripte.
2. `laufzeit.py` kopiert die Programmdateien und bereitet die Anforderungen für
   den Build vor. pip installiert die Windows-x64-Wheels unter
   `python/Lib/site-packages`. Für die verwendeten Qt-Module reicht
   PySide6-Essentials. CWB erzeugt Sprach- und Tondaten bei Bedarf im
   Benutzerdatenordner. Die vorhandene Grafik liegt unter `bilder/`.
3. Der Workflow kompiliert `windows/cwb_starten_windows.cs` mit dem
   x64-C#-Compiler aus dem .NET Framework als Windows-Anwendung mit dem Symbol `windows/cwb.ico` (`/win32icon`) und legt
   `cwb_starten_windows.exe` direkt im Paketordner für MSI und ZIP ab.
   Der Starter ruft `pythonw.exe -B -m core.fenster` im
   Programmordner und setzt `PYTHONPATH` auf diesen Ordner. Das eingebettete
   Python verwendet dafür den expliziten Eintrag in `python312._pth` und lädt
   über `import site` auch die Pfadkonfiguration von pywin32.
4. Der Workflow prüft Paketpfade, Windows-Importe und Qt-Initialisierung.
   WiX 5 erfasst die Paketdateien mit `Files` und baut das x64-MSI für den
   Programmordner mit Startmenü- und Desktop-Verknüpfung.
   Das ZIP enthält denselben Programmordnerinhalt zur direkten Verwendung.

Lokal lassen sich die Paketregeln mit
`python3 -B -m unittest discover -s windows -p test_paket.py` prüfen.
Für ein gebautes Paket akzeptiert `python3 -B windows/paket_pruefen.py PFAD`
ein ZIP oder einen entpackten Ordner.

## Deinstallation

Bei echter Deinstallation (nie beim Upgrade) fragt die MSI, ob Einstellungen und
Schlüssel gelöscht werden sollen. Gelöscht werden nur bekannte CWB-Einträge
(Liste in `cwb_starten_windows.cs`); neue Datendateien dort ergänzen. Projekte,
`sicherungen` und Unbekanntes bleiben.

## Fenster der Installation

Die MSI braucht eigene Fortschritts- und Abschlussfenster. Ohne sie läuft die
Installation minutenlang unsichtbar und wirkt wie ein Hänger.

## Bau in einer virtuellen Maschine

Für den Bau in einer virtuellen Maschine die exportierten Quelldateien in den Gast übertragen.
