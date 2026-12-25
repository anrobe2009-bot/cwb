"""
CWB - Code Workbench
Terminalbefehle: fuehrt #run# direkt in Bash (Linux) oder PowerShell (Windows)
aus; #admin# verwendet unter Windows einen erhoehten Worker,
ohne Claude Code und ohne Modellaufruf.

#run# laeuft als gewoehnlicher Benutzer im Projektordner. Der Befehl wird in
eine temporaere Skriptdatei geschrieben (UTF-8 ohne Bytereihenfolgezeichen,
Zeilenenden nur LF) und als Datei ausgefuehrt - Mehrzeiler und verschachtelte
Anfuehrungszeichen kommen so zuverlaessig an. Die Ausgabe wird zeilenweise
weitergereicht, waehrend der Befehl noch laeuft.

#admin# braucht erhoehte Rechte. Dafuer gibt es keinen direkten Weg an einen
Kindprozess mit verbundenen Ein-/Ausgaberohren - stattdessen laeuft EIN
dauerhafter, per UAC erhoehter Worker-Prozess (siehe AdminWorkerVerwaltung
und admin_worker_schleife). CWB reicht ihm jeden Auftrag als Auftragsdatei
mit fortlaufender Nummer und HMAC-Unterschrift weiter und liest die Antwort
aus einer zweiten Datei. Der Schluessel entsteht einmal bei Programmstart
(ADMIN_WORKER, unten) und steht in keiner Datei - nur der erhoehte
Worker-Prozess bekommt ihn beim Start als Kommandozeilenargument mit.

Beide Wege laufen in TerminalFaden (eigener Thread), damit weder die
Rechteanforderung noch ein langer Befehl das Fenster haengen laesst.
"""

import hashlib
import hmac
import json
import logging
import os
import queue
import secrets
import signal
import subprocess
import sys
import tempfile
import threading
import time
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QThread, Signal

try:
    from .hintergrund import (
        REGISTER, Auftragslauf, auftragsmarkierung, monitor_zeilen,
    )
    from .datenordner import tempordner
    from .pfade import log_einrichten
except ImportError:
    from hintergrund import (
        REGISTER, Auftragslauf, auftragsmarkierung, monitor_zeilen,
    )
    from datenordner import tempordner
    from pfade import log_einrichten

log_einrichten()
log = logging.getLogger("cwb.terminal")

# Hoechstlaufzeit eines Befehls, bevor er abgebrochen wird.
ZEITLIMIT_RUN = 120
ZEITLIMIT_ADMIN = 300
# CWB wartet auf die Antwort des erhoehten Worker-Prozesses etwas laenger als
# dessen eigenes Zeitlimit: die Zeit fuer die UAC-Rueckfrage und das Anlaufen
# des Prozesses beim allerersten Admin-Befehl muss mit hinein. 120 Sekunden
# Puffer, damit auch beim Suchen des UAC-Dialogs per Bildschirmleser genug
# Zeit zum Bestaetigen bleibt, bevor CWB aufgibt.
ZEITLIMIT_ADMIN_WARTEN = ZEITLIMIT_ADMIN + 120

SW_HIDE = 0

_TEMP = tempordner() or Path(tempfile.gettempdir())
ADMIN_CMD_DATEI = _TEMP / "cwb_admin_cmd.json"
ADMIN_RES_DATEI = _TEMP / "cwb_admin_res.json"
ADMIN_SPERR_DATEI = _TEMP / "cwb_admin_lock"

if sys.platform == "win32":
    import ctypes
    from ctypes import wintypes

    _shell32 = ctypes.WinDLL("shell32", use_last_error=True)

    class _ShellExecuteInfo(ctypes.Structure):
        _fields_ = [
            ("cbSize", wintypes.DWORD),
            ("fMask", ctypes.c_ulong),
            ("hwnd", wintypes.HWND),
            ("lpVerb", wintypes.LPCWSTR),
            ("lpFile", wintypes.LPCWSTR),
            ("lpParameters", wintypes.LPCWSTR),
            ("lpDirectory", wintypes.LPCWSTR),
            ("nShow", ctypes.c_int),
            ("hInstApp", wintypes.HINSTANCE),
            ("lpIDList", ctypes.c_void_p),
            ("lpClass", wintypes.LPCWSTR),
            ("hKeyClass", wintypes.HKEY),
            ("dwHotKey", wintypes.DWORD),
            ("hIcon", wintypes.HANDLE),
            ("hProcess", wintypes.HANDLE),
        ]

    _shell32.ShellExecuteExW.restype = wintypes.BOOL
    _shell32.ShellExecuteExW.argtypes = [ctypes.POINTER(_ShellExecuteInfo)]


@dataclass
class Ergebnis:
    """Ergebnis eines Terminalbefehls, immer im Ausgabefeld anzeigbar."""
    erfolg: bool
    ausgabe: str
    code: int
    fehler: str = ""
    abgebrochen: bool = False
    hintergrund_beendet: str = ""


def _baum_beenden(pid: int) -> None:
    """Beendet den eigenen Prozessbaum bzw. die beim Start erzeugte Gruppe."""
    if not isinstance(pid, int) or isinstance(pid, bool) or pid <= 0:
        log.error("Ungueltige PID fuer Prozessabbruch: %r", pid)
        return
    try:
        if sys.platform == "win32":
            subprocess.run(
                ["taskkill", "/PID", str(pid), "/T", "/F"],
                capture_output=True,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                timeout=15,
            )
        else:
            # start_new_session=True macht die eigene Kind-PID zur Gruppen-ID.
            # Kein getpgid(): die Shell kann bereits beendet sein, waehrend
            # ihre Kinder noch unter dieser Gruppen-ID laufen.
            os.killpg(pid, signal.SIGKILL)
    except ProcessLookupError:
        pass  # Der eigene Prozessbaum ist bereits beendet.
    except (OSError, subprocess.TimeoutExpired) as fehler:
        log.error("Prozessbaum (PID %d) nicht beendbar: %s", pid, fehler)


def befehl_ausfuehren(befehl: str, ordner: Path, zeitlimit: int = ZEITLIMIT_RUN,
                       teil_callback=None, abbruch: threading.Event | None = None, *,
                       auftragsnummer: int | str | Auftragslauf | None = None) -> Ergebnis:
    """Fuehrt einen Befehl im angegebenen Ordner mit der Plattform-Shell aus.
    Linux startet /bin/bash in einer eigenen Sitzung, Windows PowerShell.
    Der Befehl wird zuerst in eine temporaere .sh- bzw. .ps1-Datei geschrieben
    (UTF-8 ohne Bytereihenfolgezeichen, Zeilenenden nur LF) und als Datei
    aufgerufen (PowerShell: -File), damit Mehrzeiler und Anfuehrungszeichen
    zuverlaessig ankommen. Ist `teil_callback` gesetzt, bekommt er jede
    Ausgabezeile sofort, waehrend der Befehl noch laeuft; Stdout und Stderr
    kommen gemeinsam zurueck. Ist `abbruch` gesetzt (F8, Not-Aus) und wird es
    waehrenddessen ausgeloest, wird genauso hart abgebrochen wie bei
    Zeitueberschreitung.

    Die Ausgabe wird ueber einen eigenen Lesefaden eingesammelt, nicht direkt
    im Aufrufer per `for zeile in prozess.stdout:` - dieses Muster blockiert
    auf readline() und prueft das Zeitlimit erst, NACHDEM eine Zeile ankam.
    Bleibt ein Befehl ganz ohne Ausgabe haengen (z.B. ein fehlerhafter
    Unit-Test ohne Konsolenausgabe), kam diese Pruefung nie zum Zug und das
    Zeitlimit griff nicht - genau das liess Block 106 trotz ZEITLIMIT_RUN
    unbegrenzt haengen. Die Warteschlange hier bekommt dagegen unabhaengig
    von der Ausgabe alle `_ABFRAGE_SEKUNDEN` die Kontrolle zurueck."""
    if not isinstance(befehl, str) or not befehl.strip():
        log.error("Terminalbefehl fehlt oder ist kein Text")
        return Ergebnis(False, "", -1, "Kein Terminalbefehl angegeben")
    if ordner is None:
        log.error("Projektordner fuer Terminalbefehl fehlt")
        return Ergebnis(False, "", -1, "Kein Projektordner angegeben")
    vollbefehl = befehl
    if sys.platform == "win32":
        vollbefehl = (
            "[Console]::OutputEncoding = [System.Text.Encoding]::UTF8; "
            "$OutputEncoding = [System.Text.Encoding]::UTF8; " + befehl
        )
    vollbefehl = vollbefehl.replace("\r\n", "\n").replace("\r", "\n")
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", newline="\n", delete=False,
            suffix=".ps1" if sys.platform == "win32" else ".sh", prefix="cwb_run_", dir=tempordner(),
        ) as datei:
            skript_datei = Path(datei.name)
            datei.write(vollbefehl)
            if not vollbefehl.endswith("\n"):
                datei.write("\n")
    except OSError as fehler:
        log.error("Vorbereitung des Terminalbefehls gescheitert: %s (%s)", befehl, fehler)
        return Ergebnis(False, "", -1, str(fehler))

    try:
        if sys.platform == "win32":
            aufruf = [
                "powershell.exe", "-NoLogo", "-NoProfile", "-NonInteractive",
                "-ExecutionPolicy", "Bypass", "-File", str(skript_datei),
            ]
            startoptionen = {"creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0)}
        else:
            aufruf = ["/bin/bash", str(skript_datei)]
            startoptionen = {"start_new_session": True}
        markierung = auftragsmarkierung(auftragsnummer)
        if markierung:
            startoptionen["env"] = {**os.environ, **markierung}
        prozess = subprocess.Popen(
            aufruf,
            cwd=str(Path(ordner)),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
            **startoptionen,
        )
    except OSError as fehler:
        log.error("Terminalbefehl nicht startbar: %s (%s)", befehl, fehler)
        try:
            skript_datei.unlink(missing_ok=True)
        except OSError:
            pass
        return Ergebnis(False, "", -1, str(fehler))

    # Eigener Lesefaden statt "for zeile in prozess.stdout": readline()
    # blockiert, bis eine Zeile ankommt oder der Strom endet - ohne Ausgabe
    # kaeme die Zeitlimit-Pruefung unten nie zum Zug. Der Lesefaden legt jede
    # Zeile in eine Queue; `zeilen_queue.get(timeout=...)` gibt die Kontrolle
    # dagegen garantiert alle 0.2s zurueck, egal ob der Befehl etwas ausgibt.
    zeilen_queue: queue.Queue = queue.Queue()
    ABFRAGE_SEKUNDEN = 0.2
    monitor_stopp = (threading.Event()
                     if sys.platform == "linux" and isinstance(auftragsnummer, Auftragslauf) else None)

    def _lesen() -> None:
        try:
            for zeile in monitor_zeilen(prozess.stdout, monitor_stopp):
                zeilen_queue.put(zeile)
        except (OSError, ValueError):
            pass
        finally:
            zeilen_queue.put(None)  # Ende der Ausgabe

    lesefaden = threading.Thread(target=_lesen, daemon=True)
    lesefaden.start()

    zeilen: list[str] = []
    ablauf = time.monotonic() + zeitlimit
    zeitueberschritten = False
    abgebrochen = False
    # Wird True, wenn PowerShell selbst sich beendet hat, OHNE dass Zeitlimit
    # oder Not-Aus zugeschlagen haben - der Normalfall, wenn das Skript einen
    # Kindprozess per Start-Process abgesetzt hat und dann selbst durchlaeuft.
    selbst_beendet = False
    strom_zu_ende = False

    def _zeile_uebernehmen(zeile: str) -> None:
        zeilen.append(zeile)
        if teil_callback is not None:
            try:
                teil_callback(zeile)
            except Exception as fehler:  # noqa: BLE001
                log.exception("Live-Ausgabe nicht weitergereicht: %s", fehler)

    while not strom_zu_ende:
        if abbruch is not None and abbruch.is_set():
            abgebrochen = True
            break
        if time.monotonic() > ablauf:
            zeitueberschritten = True
            break
        if prozess.poll() is not None:
            # PowerShell ist fertig. NICHT laenger auf das Streamende warten:
            # haelt ein per Start-Process abgesetzter Enkelprozess (z.B. eine
            # noch laufende App) das Schreibende unserer Pipe offen, kommt
            # EOF nie - das war der eigentliche Haenger (Terminal blieb bis
            # zum manuellen Schliessen der App "belegt", obwohl der Befehl
            # selbst laengst durch war).
            selbst_beendet = True
            break
        try:
            zeile = zeilen_queue.get(timeout=ABFRAGE_SEKUNDEN)
        except queue.Empty:
            continue
        if zeile is None:
            strom_zu_ende = True
            break
        _zeile_uebernehmen(zeile)

    if selbst_beendet:
        # Kurze Gnadenfrist: schon in der Pipe wartende Zeilen noch abholen,
        # aber nicht unbegrenzt - genau das wuerde wieder haengen, wenn der
        # Enkelprozess die Pipe offenhaelt.
        gnadenfrist = time.monotonic() + 1.5
        while time.monotonic() < gnadenfrist:
            try:
                zeile = zeilen_queue.get(timeout=0.1)
            except queue.Empty:
                continue
            if zeile is None:
                strom_zu_ende = True
                break
            _zeile_uebernehmen(zeile)

    if zeitueberschritten or abgebrochen:
        _baum_beenden(prozess.pid)

    try:
        code = prozess.wait(timeout=15)
    except subprocess.TimeoutExpired:
        _baum_beenden(prozess.pid)
        try:
            code = prozess.wait(timeout=5)
        except subprocess.TimeoutExpired:
            code = -1

    warnung = ""
    if isinstance(auftragsnummer, Auftragslauf):
        warnung = REGISTER.abschluss_hinweis(auftragsnummer)
        if monitor_stopp is not None:
            monitor_stopp.set()
        lesefaden.join(timeout=0.25)
        while not zeilen_queue.empty():
            zeile = zeilen_queue.get_nowait()
            if zeile is not None:
                _zeile_uebernehmen(zeile)
        if lesefaden.is_alive():
            log.info("Terminal-Ausgabemonitor (PID %d) läuft", prozess.pid)
    if lesefaden.is_alive():
        # Der Lesefaden steckt noch in readline() - ein Enkelprozess haelt
        # die Pipe offen. prozess.stdout.close() wuerde hier auf denselben
        # Lock warten, den die blockierte readline() haelt, und selbst
        # haengen bleiben. Lieber ein Pipe-Handle offen lassen (folgenlos,
        # wird beim Prozessende der GC los) als befehl_ausfuehren() haengen.
        log.info("Pipe bleibt offen, Enkelprozess haelt sie noch: %s", befehl)
    else:
        try:
            prozess.stdout.close()
        except OSError:
            pass

    try:
        skript_datei.unlink(missing_ok=True)
    except OSError as fehler:
        log.error("Temporaere Datei nicht loeschbar: %s (%s)", skript_datei, fehler)

    ausgabe = "".join(zeilen).strip()
    if abgebrochen:
        log.error("Terminalbefehl abgebrochen (Not-Aus): %s", befehl)
        return Ergebnis(False, ausgabe, -1, "Abgebrochen (Not-Aus)", abgebrochen=True,
                        hintergrund_beendet=warnung)
    if zeitueberschritten:
        log.error("Terminalbefehl abgebrochen (Zeitueberschreitung): %s", befehl)
        return Ergebnis(False, ausgabe, -1, f"Zeitueberschreitung nach {zeitlimit} Sekunden",
                        hintergrund_beendet=warnung)

    log.info("Terminalbefehl beendet, Code %d: %s", code, befehl)
    return Ergebnis(code == 0, ausgabe, code, hintergrund_beendet=warnung)


def _admin_unterschrift(schluessel: str, auftrag_id: int, befehl: str, ordner: str) -> str:
    """Die Unterschrift ueber einen Admin-Auftrag. Sie geht ueber alle drei
    Felder - ginge sie nur ueber den Befehl, liesse sich das
    Arbeitsverzeichnis nachtraeglich austauschen und derselbe unterschriebene
    Befehl woanders zur Wirkung bringen."""
    rohtext = f"{auftrag_id}\n{befehl}\n{ordner}".encode("utf-8")
    return hmac.new(schluessel.encode("utf-8"), rohtext, hashlib.sha256).hexdigest()


class AdminWorkerVerwaltung:
    """Verwaltet den dauerhaften, erhoehten Admin-Worker-Prozess: den
    Schluessel, mit dem Auftraege unterschrieben werden, die fortlaufende
    Auftragsnummer und das Anstossen des Prozesses.

    Es gibt genau eine Instanz je CWB-Prozess (ADMIN_WORKER, unten) - mehrere
    gleichzeitig offene Projektfenster teilen sich denselben Worker, damit
    die Windows-Rechteanforderung (UAC) nur einmal erscheint, nicht bei
    jedem einzelnen Admin-Befehl neu."""

    def __init__(self) -> None:
        # Bei jedem Programmstart neu gewuerfelt und nur im Speicher
        # gehalten. Ein Auftrag ohne die passende Unterschrift wird vom
        # erhoehten Worker nicht ausgefuehrt.
        self.schluessel = secrets.token_urlsafe(32)
        self._auftrag_id = 0
        self._gestartet = False
        # Schuetzt Zaehler und Auftragsdatei, falls mehrere Projektfenster
        # im selben CWB-Prozess gleichzeitig einen Admin-Befehl abschicken.
        self._sperre = threading.Lock()

    def sperre_schreiben(self) -> None:
        """Haelt fest, dass CWB laeuft - der Worker beendet sich von allein,
        sobald diese Datei eine Weile fehlt (siehe admin_worker_schleife)."""
        try:
            ADMIN_SPERR_DATEI.write_text(str(os.getpid()), encoding="utf-8")
        except OSError as fehler:
            log.error("Sperrdatei fuer Admin-Worker nicht schreibbar: %s", fehler)

    def sperre_entfernen(self) -> None:
        try:
            ADMIN_SPERR_DATEI.unlink(missing_ok=True)
        except OSError as fehler:
            log.error("Sperrdatei fuer Admin-Worker nicht loeschbar: %s", fehler)

    def uac_bevorstehend(self) -> bool:
        """True, solange der erhoehte Worker noch nicht gestartet wurde - der
        naechste Aufruf von auftrag_ausfuehren loest dann den UAC-Dialog aus."""
        return sys.platform == "win32" and not self._gestartet

    def _sicherstellen(self) -> None:
        """Startet den erhoehten Worker beim ersten Admin-Befehl - danach nie
        wieder in diesem Prozess, auch nicht nach einem abgelehnten
        UAC-Dialog. Ein zweiter Versuch waere ohnehin nutzlos: der Nutzer hat
        gerade erst abgelehnt."""
        if sys.platform != "win32" or self._gestartet:
            return
        self._gestartet = True
        self.sperre_schreiben()
        skript = Path(sys.argv[0]).resolve()
        parameter = f'"{skript}" --admin-worker --admin-schluessel {self.schluessel}'
        info = _ShellExecuteInfo()
        info.cbSize = ctypes.sizeof(_ShellExecuteInfo)
        info.fMask = 0
        info.hwnd = None
        info.lpVerb = "runas"
        info.lpFile = sys.executable
        info.lpParameters = parameter
        info.lpDirectory = str(skript.parent)
        info.nShow = SW_HIDE
        if not _shell32.ShellExecuteExW(ctypes.byref(info)):
            fehlercode = ctypes.get_last_error()
            log.error("Admin-Worker nicht startbar (Fehler %s)", fehlercode)
        else:
            log.info("Admin-Worker angestossen (%s)", skript)

    def auftrag_ausfuehren(self, befehl: str, ordner: Path,
                           zeitlimit: int = ZEITLIMIT_ADMIN_WARTEN,
                           abbruch: threading.Event | None = None) -> Ergebnis:
        """Reicht einen Befehl an den erhoehten Worker weiter und wartet auf
        die Antwort. Startet den Worker beim allerersten Aufruf; lehnt der
        Nutzer die Rechteanforderung ab, laeuft diese Methode bis zum
        Zeitlimit und meldet dann einen Fehlschlag - kein zweiter Versuch.
        Wird `abbruch` (F8, Not-Aus) waehrenddessen gesetzt, gibt CWB das
        Warten sofort auf - der erhoehte Worker selbst beendet den haengenden
        Befehl ohnehin spaetestens nach ZEITLIMIT_ADMIN ueber befehl_ausfuehren."""
        if sys.platform != "win32":
            log.error("Erhoehter Windows-Worker ist auf diesem System nicht verfuegbar")
            return Ergebnis(False, "", -1, "Admin-Befehle sind nur unter Windows verfügbar")
        self._sicherstellen()
        with self._sperre:
            self._auftrag_id += 1
            auftrag_id = self._auftrag_id
            unterschrift = _admin_unterschrift(self.schluessel, auftrag_id, befehl, str(ordner))
            try:
                ADMIN_CMD_DATEI.write_text(
                    json.dumps({"id": auftrag_id, "cmd": befehl, "cwd": str(ordner),
                                "sig": unterschrift}),
                    encoding="utf-8",
                )
            except OSError as fehler:
                log.error("Admin-Auftrag nicht schreibbar: %s", fehler)
                return Ergebnis(False, "", -1, str(fehler))

        ablauf = time.monotonic() + zeitlimit
        while time.monotonic() < ablauf:
            if abbruch is not None and abbruch.is_set():
                log.error("Admin-Auftrag %d: Warten per Not-Aus abgebrochen", auftrag_id)
                return Ergebnis(False, "", -1, "Abgebrochen (Not-Aus)", abgebrochen=True)
            time.sleep(0.25)
            try:
                if not ADMIN_RES_DATEI.exists():
                    continue
                antwort = json.loads(ADMIN_RES_DATEI.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if antwort.get("id") != auftrag_id:
                continue
            try:
                ADMIN_RES_DATEI.unlink(missing_ok=True)
            except OSError:
                pass
            log.info("Admin-Auftrag %d beendet, Code %s", auftrag_id, antwort.get("code"))
            return Ergebnis(
                bool(antwort.get("erfolg")),
                str(antwort.get("ausgabe", "")),
                int(antwort.get("code", -1)),
                str(antwort.get("fehler", "")),
            )

        log.error("Admin-Auftrag %d: keine Antwort innerhalb %d Sekunden", auftrag_id, zeitlimit)
        return Ergebnis(
            False, "", -1,
            "Keine Antwort vom erhöhten Worker (Rechteanforderung abgelehnt oder "
            "Zeitüberschreitung)",
        )


# Eine einzige, geteilte Instanz je Prozess - siehe Klassendoku oben.
ADMIN_WORKER = AdminWorkerVerwaltung()


def admin_worker_schleife(schluessel: str) -> None:
    """Laeuft im erhoehten Worker-Prozess (gestartet mit --admin-worker und
    --admin-schluessel). Nimmt Auftraege nur mit gueltiger Unterschrift und
    einer Nummer an, die groesser ist als die zuletzt ausgefuehrte - Schutz
    dagegen, dass ein alter, richtig unterschriebener Auftrag noch einmal
    abgelegt und wiederholt wird.

    Beendet sich von selbst, sobald die Sperrdatei laenger als fuenf Sekunden
    fehlt: dann laeuft der CWB-Prozess, der diesen Worker angestossen hat,
    nicht mehr."""
    if sys.platform != "win32":
        log.error("Windows-Admin-Worker kann auf diesem System nicht laufen")
        return
    if not schluessel:
        log.error("Admin-Worker ohne Schluessel gestartet, beende mich")
        return
    letzte_id = 0
    fehlt_seit: float | None = None
    log.info("Admin-Worker gestartet (PID %d)", os.getpid())
    while True:
        if not ADMIN_SPERR_DATEI.exists():
            fehlt_seit = fehlt_seit or time.monotonic()
            if time.monotonic() - fehlt_seit > 5:
                log.info("Admin-Worker beendet sich, CWB laeuft nicht mehr")
                return
        else:
            fehlt_seit = None
        try:
            if ADMIN_CMD_DATEI.exists():
                auftrag = json.loads(ADMIN_CMD_DATEI.read_text(encoding="utf-8"))
                try:
                    ADMIN_CMD_DATEI.unlink(missing_ok=True)
                except OSError:
                    pass
                auftrag_id = auftrag.get("id")
                befehl = str(auftrag.get("cmd") or "").strip()
                ordner = str(auftrag.get("cwd") or "") or os.path.expanduser("~")
                echt = (
                    isinstance(auftrag_id, int) and auftrag_id > letzte_id
                    and hmac.compare_digest(
                        str(auftrag.get("sig") or ""),
                        _admin_unterschrift(schluessel, auftrag_id, befehl, ordner),
                    )
                )
                if echt:
                    letzte_id = auftrag_id
                    ergebnis = befehl_ausfuehren(befehl, Path(ordner), ZEITLIMIT_ADMIN)
                    try:
                        ADMIN_RES_DATEI.write_text(
                            json.dumps({
                                "id": auftrag_id, "ausgabe": ergebnis.ausgabe,
                                "code": ergebnis.code, "erfolg": ergebnis.erfolg,
                                "fehler": ergebnis.fehler,
                            }),
                            encoding="utf-8",
                        )
                    except OSError as fehler:
                        log.error("Admin-Ergebnis nicht schreibbar: %s", fehler)
                else:
                    log.warning("Admin-Auftrag abgelehnt (Nummer oder Unterschrift ungueltig)")
        except Exception as fehler:  # noqa: BLE001
            log.exception("Admin-Worker-Schleife: %s", fehler)
        time.sleep(0.25)


class TerminalFaden(QThread):
    """Fuehrt genau einen Terminalbefehl aus - im eigenen Faden, damit weder
    eine UAC-Rueckfrage noch ein langer Befehl das Fenster haengen laesst."""

    fertig_da = Signal(object)
    # Nur bei #run#: jede Ausgabezeile, sobald sie ankommt. #admin# laeuft in
    # einem eigenen, erhoehten Prozess ohne verbundene Rohre - dort gibt es
    # nur das Endergebnis.
    teil_da = Signal(str)
    # Nur beim allerersten Admin-Befehl im Prozess: kurz bevor der UAC-Dialog
    # erscheint, damit das Fenster eine Ansage/einen Ton abspielen kann - sonst
    # wirkt es, als haenge CWB, bis der Dialog beachtet wird.
    admin_wartet_auf_uac = Signal()

    def __init__(self, art: str, befehl: str, ordner: Path, eltern=None):
        super().__init__(eltern)
        self.art = art
        self.befehl = befehl
        self.ordner = ordner
        self.auftragsnummer: int | str | None = None
        self.hintergrund_verwalten = False
        self.hintergrundtext = ""
        # F8 (Not-Aus) setzt dieses Ereignis - befehl_ausfuehren bzw.
        # AdminWorkerVerwaltung.auftrag_ausfuehren pruefen es unabhaengig vom
        # Zeitlimit und brechen dann genauso hart (Prozessbaum, nicht nur den
        # direkten Kindprozess) ab.
        self._abbruch = threading.Event()

    def not_aus(self) -> None:
        self._abbruch.set()

    def run(self) -> None:
        if self.art == "admin":
            if ADMIN_WORKER.uac_bevorstehend():
                self.admin_wartet_auf_uac.emit()
            ergebnis = ADMIN_WORKER.auftrag_ausfuehren(self.befehl, self.ordner,
                                                        abbruch=self._abbruch)
        else:
            nummer = self.auftragsnummer
            if self.hintergrund_verwalten and nummer is not None:
                nummer = REGISTER.beginnen(nummer, self.hintergrundtext)
            ergebnis = befehl_ausfuehren(
                self.befehl, self.ordner, ZEITLIMIT_RUN, teil_callback=self.teil_da.emit,
                abbruch=self._abbruch, auftragsnummer=nummer,
            )
            if isinstance(nummer, Auftragslauf):
                hinweis = REGISTER.abschluss_hinweis(nummer)
                if hinweis:
                    ergebnis.hintergrund_beendet = hinweis
        self.fertig_da.emit(ergebnis)
