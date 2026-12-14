# Drittlizenzen im Windows-Paket

CWB steht unter der MIT-Lizenz in `LICENSE`. Für mitgelieferte Abhängigkeiten
gelten die jeweiligen Lizenztexte aus der ausgelieferten Python-Distribution
und den installierten Wheels. Der Build behält diese Texte und die Metadaten
der direkten und transitiven Abhängigkeiten bei.

| Komponente | Lizenzhinweise im entpackten Paket |
| --- | --- |
| Python 3.12 und mitgelieferte Standardbibliothek | `python/LICENSE.txt` |
| PySide6-Essentials, Qt und Shiboken6 | Lizenzdateien der PySide6- und Shiboken6-Wheels unter `python/Lib/site-packages` |
| Claude Agent SDK, edge-tts, requests, pywin32 und weitere Python-Abhängigkeiten | Lizenzdateien und `METADATA` in den jeweiligen `.dist-info`-Ordnern unter `python/Lib/site-packages` |

Claude Code wird separat bezogen. Für Claude Code gelten die Bedingungen
seines Anbieters.
