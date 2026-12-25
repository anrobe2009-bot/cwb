"""
CWB - Code Workbench
Zielfenster: merkt sich das zuletzt aktive fremde Fenster, um dorthin nach
Abschluss eines #RUN#- oder #ADMIN#-Auftrags automatisch einzufuegen.

Reines Python, keine Oberflaeche - wie sicherheit.py. Ein Beobachter im
Hintergrund schreibt mit, welches fremde Fenster (nicht CWB selbst) zuletzt
im Vordergrund stand. Beim Erkennen einer Markierung wird das gemerkt -
unabhaengig davon, ob der Auftrag aus dem eigenen Eingabefeld, aus der
Zwischenablage oder ueber den Zwischenablage-Waechter kam. Ist der Auftrag
fertig, wird ohne weiteres Zutun genau dorthin eingefuegt, statt das
Ergebnis nur in der Zwischenablage liegen zu lassen.

Das Einfuegen soll IMMER geschehen, nicht mal so und mal so. Dafuer sorgen
vier Vorkehrungen:

1. Das zuletzt bekannte Ziel bleibt dauerhaft gemerkt und ueberlebt beliebig
   viele Auftraege. War beim Auftragsstart kein fremdes Fenster vorn (weil
   CWB selbst aktiv war), wird das Ziel des vorigen Auftrags weiterbenutzt.
   Nur wenn noch nie ein Ziel bekannt war, bleibt es beim reinen
   Zwischenablage-Verhalten.
2. Der Beobachter laeuft ab Programmstart mit, nicht erst ab dem ersten
   Auftrag - sonst waere genau der erste Auftrag jeder Sitzung blind.
   Zusaetzlich wird bei jedem Merken sofort selbst nachgesehen.
3. Ein Zielfenster gilt als lebendig, solange sein Prozess lebt - auch wenn
   sich der Fenstertitel geaendert hat (Chatfenster benennen sich um). Ist
   die Fensternummer weg, wird das Fenster ueber Prozess und Titel neu
   gesucht.
4. Das Nachvornholen und das Strg+V sind gegen die Fokussperre von Windows
   abgesichert (AttachThreadInput, mehrere Versuche, Warten auf den echten
   Fokuswechsel) und haengende Zusatztasten werden vorher geloest.

Bewusst einfacher als eine feldgenaue Loesung: kein Suchen nach dem
Eingabefeld ueber UI Automation, nur das Zielfenster nach vorn holen und die
Zwischenablage per Strg+V einfuegen. Das trifft in den allermeisten Chat- und
Editor-Fenstern den zuletzt benutzten Fokus.
"""

import logging
import os
import shutil
import subprocess
import sys
import threading
import time
from concurrent.futures import Future

if sys.platform == "win32":
    import ctypes
    from ctypes import wintypes

from PySide6.QtCore import QMimeData, QTimer, QUrl
from PySide6.QtGui import QGuiApplication

try:
    from .pfade import log_einrichten
except ImportError:
    from pfade import log_einrichten

log_einrichten()
log = logging.getLogger("cwb.zielfenster")

if sys.platform == "win32":
    _u32 = ctypes.windll.user32
    _k32 = ctypes.windll.kernel32

    # Ohne ausdrueckliche Signaturen behandelt ctypes Rueckgaben als 32-Bit-int.
    # Auf 64-Bit-Windows kann eine Fensternummer dabei beschnitten werden - das
    # Ergebnis zeigt dann auf nichts, und das Einfuegen scheitert scheinbar
    # grundlos. Darum sind alle benutzten Aufrufe hier festgelegt.
    _u32.GetForegroundWindow.restype = wintypes.HWND
    _u32.GetForegroundWindow.argtypes = []
    _u32.IsWindow.argtypes = [wintypes.HWND]
    _u32.IsWindowVisible.argtypes = [wintypes.HWND]
    _u32.IsIconic.argtypes = [wintypes.HWND]
    _u32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
    _u32.SetForegroundWindow.argtypes = [wintypes.HWND]
    _u32.BringWindowToTop.argtypes = [wintypes.HWND]
    _u32.SetActiveWindow.argtypes = [wintypes.HWND]
    _u32.SetActiveWindow.restype = wintypes.HWND
    _u32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    _u32.SendMessageTimeoutW.argtypes = [
        wintypes.HWND, wintypes.UINT, wintypes.WPARAM, ctypes.c_void_p,
        wintypes.UINT, wintypes.UINT, ctypes.POINTER(ctypes.c_size_t),
    ]
    _u32.SendMessageTimeoutW.restype = ctypes.c_size_t
    _u32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    _u32.GetWindowThreadProcessId.restype = wintypes.DWORD
    _u32.AttachThreadInput.argtypes = [wintypes.DWORD, wintypes.DWORD, wintypes.BOOL]
    _u32.GetAsyncKeyState.argtypes = [ctypes.c_int]
    _u32.GetAsyncKeyState.restype = ctypes.c_short
    _u32.MapVirtualKeyW.argtypes = [ctypes.c_uint, ctypes.c_uint]
    _u32.MapVirtualKeyW.restype = ctypes.c_uint
    _k32.GetCurrentThreadId.restype = wintypes.DWORD


VK_STRG = 0x11
VK_V = 0x56
VK_UMSCHALT = 0x10
VK_ALT = 0x12
VK_FENSTER_LINKS = 0x5B
VK_FENSTER_RECHTS = 0x5C

WM_GETTEXT = 0x000D
SMTO_ABORTIFHUNG = 0x0002
# GetWindowTextW schickt fuer ein fremdes Fenster intern WM_GETTEXT per
# SendMessage, ohne jedes Zeitlimit - antwortet das Zielfenster nicht (z.B.
# eine Java/Kotlin-Oberflaeche waehrend des Starts oder mitten in einem
# Build, der die CPU voll auslastet), blockiert der aufrufende Faden
# unbegrenzt. Das traf hier sowohl den Beobachter-Faden als auch, ueber
# zielfenster.einfuegen(), den Qt-GUI-Faden selbst - CWB wirkte dann als
# haenge es. SendMessageTimeoutW mit SMTO_ABORTIFHUNG begrenzt das auf
# TITEL_ZEITLIMIT_MS.
TITEL_ZEITLIMIT_MS = 300
TITEL_PUFFERGROESSE = 512

TASTE_LOS = 0x0002
TASTE_SCANCODE_ERWEITERT = 0x0001
EINGABE_TASTATUR = 1
SW_WIEDERHERSTELLEN = 9
LSFW_UNLOCK = 2
ASFW_ANY = -1

# Abstand zwischen zwei Blicken auf das Vordergrundfenster.
BEOBACHTUNGS_ABSTAND_S = 0.5

# Fensterklassen, die nie Ziel sein duerfen: Desktop, Taskleiste, Startmenue
# und die Anmelde-/Rechteabfrage von Windows. Sonst wuerde ein Klick auf den
# Desktop oder eine Rechteanforderung das echte Ziel verdraengen.
KLASSEN_SPERRE = {
    "progman",
    "workerw",
    "shell_traywnd",
    "shell_secondarytraywnd",
    "windows.ui.core.corewindow",
    "credential dialog xaml host",
}

# Nachvornholen: so oft wird es versucht, so lange auf den echten
# Fokuswechsel gewartet.
VORDERGRUND_VERSUCHE = 3
VORDERGRUND_WARTE_S = 0.5
VORDERGRUND_TAKT_S = 0.05
# Ruhe zwischen Fokuswechsel und Strg+V: das Zielfenster braucht einen
# Augenblick, bis der Eingabefokus im Textfeld sitzt.
EINFUEGE_RUHE_S = 0.25

_eigene_pid: int | None = None
_letztes_fremd: tuple | None = None
_ziel: tuple | None = None
_beobachter_laeuft = False
_linux_hinweis_gemeldet = False


def _linux_nicht_verfuegbar() -> None:
    global _linux_hinweis_gemeldet
    if not _linux_hinweis_gemeldet:
        _linux_hinweis_gemeldet = True
        log.info("Zielfenster unter Linux nicht verfügbar")


def _xdotool(*argumente) -> str | None:
    """X11-Aufruf mit Zeitlimit; fehlende Werkzeuge und Fenster sind harmlos."""
    try:
        werkzeug = shutil.which("xdotool") if sys.platform.startswith("linux") else None
        if not werkzeug:
            _linux_nicht_verfuegbar()
            return None
        ergebnis = subprocess.run(
            [werkzeug, *map(str, argumente)], capture_output=True,
            text=True, timeout=FOKUS_ZEITLIMIT_S, check=False,
        )
        if ergebnis.returncode != 0:
            _linux_nicht_verfuegbar()
            return None
        return ergebnis.stdout.strip()
    except Exception:  # noqa: BLE001
        _linux_nicht_verfuegbar()
        return None


def _vorderes_fenster():
    if sys.platform == "win32":
        return _u32.GetForegroundWindow()
    wert = _xdotool("getactivewindow")
    return int(wert) if wert and wert.isdecimal() else 0


def _eigener_prozess(hwnd) -> bool:
    """Erkennt Fenster von CWB selbst ueber die Prozessnummer, nicht ueber
    den Titel: mehrere Projektfenster gehoeren demselben Prozess."""
    return _pid_von(hwnd) == _eigene_pid_holen()


def _eigene_pid_holen() -> int:
    global _eigene_pid
    if _eigene_pid is None:
        _eigene_pid = os.getpid()
    return _eigene_pid


def _pid_von(hwnd) -> int:
    """Liefert 0 statt zu werfen, wenn das Fenster zwischen Abfrage und
    diesem Aufruf schon wieder verschwunden ist (haeufig bei einem Fenster,
    dessen Prozess gerade erst erscheint oder gerade per Stop-Process beendet
    wird)."""
    if sys.platform != "win32":
        wert = _xdotool("getwindowpid", hwnd) if hwnd else None
        return int(wert) if wert and wert.isdecimal() else 0
    pid = wintypes.DWORD(0)
    try:
        _u32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    except OSError:
        return 0
    return pid.value


def _titel_von(hwnd) -> str:
    if sys.platform != "win32":
        return (_xdotool("getwindowname", hwnd) or "") if hwnd else ""
    puffer = ctypes.create_unicode_buffer(TITEL_PUFFERGROESSE)
    ergebnis = ctypes.c_size_t(0)
    try:
        erfolg = _u32.SendMessageTimeoutW(
            hwnd, WM_GETTEXT, TITEL_PUFFERGROESSE, ctypes.cast(puffer, ctypes.c_void_p),
            SMTO_ABORTIFHUNG, TITEL_ZEITLIMIT_MS, ctypes.byref(ergebnis),
        )
    except OSError:
        return ""
    if not erfolg:
        return ""
    return puffer.value


def _klasse_von(hwnd) -> str:
    if sys.platform != "win32":
        return ""
    try:
        puffer = ctypes.create_unicode_buffer(256)
        _u32.GetClassNameW(hwnd, puffer, 256)
        return puffer.value.lower()
    except OSError:
        return ""


def _taugt_als_ziel(hwnd) -> bool:
    """Nur sichtbare, fremde Fenster mit Titel kommen als Ziel in Frage -
    nicht Desktop, Taskleiste oder der Rechteanforderungs-Dialog. Ist das
    Fenster gerade erst erschienen oder schon wieder zerstoert (z.B. weil ein
    eigener #RUN#-Befehl von CWB den dazugehoerigen Prozess per
    Stop-Process beendet), darf das nicht crashen - nur False zaehlen."""
    if not hwnd:
        return False
    if sys.platform != "win32":
        pid = _pid_von(hwnd)
        return bool(pid and pid != _eigene_pid_holen() and _titel_von(hwnd))
    try:
        if not _u32.IsWindowVisible(hwnd):
            return False
    except OSError:
        return False
    if _eigener_prozess(hwnd):
        return False
    if _klasse_von(hwnd) in KLASSEN_SPERRE:
        return False
    return bool(_titel_von(hwnd))


def _blick() -> tuple | None:
    """Sieht einmal nach, welches fremde Fenster gerade vorn ist, und merkt
    es als zuletzt gesehen. Wird vom Beobachter im Takt aufgerufen und
    zusaetzlich beim Merken, damit der allererste Auftrag einer Sitzung nicht
    ins Leere greift."""
    global _letztes_fremd
    try:
        hwnd = _vorderes_fenster()
        if _taugt_als_ziel(hwnd):
            _letztes_fremd = (hwnd, _titel_von(hwnd), _pid_von(hwnd))
    except Exception as fehler:  # noqa: BLE001
        # Breiter als OSError gefangen: dieser Blick laeuft alle 0,5s in
        # einem eigenen Dauerfaden (_beobachten) - eine entwischende
        # Ausnahme wuerde dort nicht CWB abschiessen, aber den Faden lautlos
        # beenden und den Beobachter fuer den Rest der Sitzung blind machen.
        # Ein verschwindendes Fenster (z.B. per Stop-Process waehrend ein
        # #RUN#-Befehl laeuft) darf das nicht auslösen.
        log.exception("Vordergrundfenster nicht lesbar: %s", fehler)
    return _letztes_fremd


def _beobachten() -> None:
    while True:
        _blick()
        time.sleep(BEOBACHTUNGS_ABSTAND_S)


def beobachter_starten() -> None:
    """Startet den Hintergrundbeobachter. Mehrfacher Aufruf ist ungefaehrlich.
    Wird beim Programmstart aufgerufen, damit schon der erste Auftrag ein
    Ziel hat."""
    global _beobachter_laeuft
    if _beobachter_laeuft:
        return
    if sys.platform != "win32" and _xdotool("getactivewindow") is None:
        return
    _beobachter_laeuft = True
    threading.Thread(target=_beobachten, daemon=True).start()
    log.info("Fensterbeobachter gestartet")


def letztes_ziel() -> tuple | None:
    """Das zuletzt bekannte Zielfenster - bleibt ueber beliebig viele
    Auftraege hinweg stehen, bis ein neues an seine Stelle tritt."""
    return _ziel


def fenster_merken() -> tuple | None:
    """Merkt sich das zuletzt beobachtete fremde Fenster - aufgerufen, sobald
    eine #RUN#- oder #ADMIN#-Markierung erkannt wird. Ist gerade keins
    bekannt (CWB war selbst vorn, oder der Beobachter hatte noch keinen
    Blick), bleibt das Ziel des vorigen Auftrags bestehen."""
    global _ziel
    beobachter_starten()
    frisch = _blick()
    if frisch is None:
        if _ziel is not None:
            log.info("Kein frisches Zielfenster - bleibe bei: %s", _ziel[1][:60])
        else:
            log.info("Noch kein Zielfenster bekannt - Ergebnis geht in die Zwischenablage")
        return _ziel
    _ziel = frisch
    log.info("Zielfenster gemerkt: %s", _ziel[1][:60])
    return _ziel


def _gleicher_titel(a: str, b: str) -> bool:
    """Chat-Titel aendern sich vorn (Gespraechsname), das Ende bleibt meist
    stehen (Anwendungsname) - darum nur das stabile Ende vergleichen."""
    return bool(a) and bool(b) and a.lower()[-24:] == b.lower()[-24:]


def _fenster_wiederfinden(pid: int, titel: str):
    """Sucht ein Fenster desselben Prozesses (oder mit gleichem Titelende),
    wenn die gemerkte Fensternummer nicht mehr gilt - etwa weil das
    Zielprogramm sein Fenster neu aufgebaut hat."""
    treffer = []
    if sys.platform != "win32":
        nummern = _xdotool("search", "--onlyvisible", "--name", ".") or ""
        for nummer in nummern.splitlines():
            if not nummer.isdecimal():
                continue
            hwnd = int(nummer)
            if _taugt_als_ziel(hwnd):
                eintrag = (hwnd, _titel_von(hwnd), _pid_von(hwnd))
                if eintrag[2] == pid or _gleicher_titel(eintrag[1], titel):
                    treffer.append(eintrag)
        return next((eintrag for eintrag in treffer if eintrag[2] == pid),
                    treffer[0] if treffer else None)

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def _sammeln(hwnd, _lparam):
        # Laeuft als ctypes-Rueckruf direkt aus EnumWindows (C-Code) heraus -
        # eine hier entwischende Ausnahme wuerde ctypes nur still verschlucken
        # und die Aufzaehlung mitten im System-Fensterbestand abbrechen.
        # Lieber dieses eine Fenster uebergehen und weiterzaehlen.
        try:
            if _taugt_als_ziel(hwnd):
                eigen_pid = _pid_von(hwnd)
                if eigen_pid == pid or _gleicher_titel(_titel_von(hwnd), titel):
                    treffer.append((hwnd, _titel_von(hwnd), eigen_pid))
        except Exception as fehler:  # noqa: BLE001
            log.exception("Fenster bei der Suche uebersprungen: %s", fehler)
        return True

    try:
        _u32.EnumWindows(_sammeln, 0)
    except OSError as fehler:
        log.exception("Fenstersuche fehlgeschlagen: %s", fehler)
        return None
    # Fenster desselben Prozesses haben Vorrang vor blossen Titeltreffern.
    for eintrag in treffer:
        if eintrag[2] == pid:
            return eintrag
    return treffer[0] if treffer else None


def _gueltiges_ziel(ziel: tuple | None) -> tuple | None:
    """Prueft, ob das gemerkte Fenster noch da ist. Fensternummern vergibt
    Windows wieder - darum zaehlt zusaetzlich die Prozessnummer. Passt die
    Nummer nicht mehr, wird ueber Prozess und Titel neu gesucht."""
    if not ziel:
        return None
    if sys.platform != "win32":
        if not isinstance(ziel, tuple) or len(ziel) != 3:
            return None
        hwnd, titel, pid = ziel
        if not hwnd or not isinstance(pid, int) or pid <= 0 or not isinstance(titel, str):
            return None
        if _taugt_als_ziel(hwnd) and _pid_von(hwnd) == pid:
            return (hwnd, _titel_von(hwnd) or titel, pid)
        return _fenster_wiederfinden(pid, titel)
    hwnd, titel, pid = ziel
    try:
        if _u32.IsWindow(hwnd) and _u32.IsWindowVisible(hwnd) and _pid_von(hwnd) == pid:
            return (hwnd, _titel_von(hwnd) or titel, pid)
    except OSError:
        pass
    ersatz = _fenster_wiederfinden(pid, titel)
    if ersatz is not None:
        log.info("Zielfenster neu gefunden: %s", ersatz[1][:60])
    return ersatz


def _fokus_setzen(hwnd) -> None:
    """Nimmt Windows die Fokussperre: nur der Vordergrundprozess darf den
    Fokus vergeben. Durch das voruebergehende Anhaengen an dessen
    Eingabewarteschlange zaehlt CWB fuer diesen Moment dazu."""
    if sys.platform != "win32":
        if hwnd:
            _xdotool("windowactivate", "--sync", hwnd)
        return
    eigener = _k32.GetCurrentThreadId()
    vorne = _u32.GetForegroundWindow()
    fremder = _u32.GetWindowThreadProcessId(vorne, None) if vorne else 0
    angehaengt = bool(fremder) and fremder != eigener and bool(
        _u32.AttachThreadInput(eigener, fremder, True)
    )
    try:
        _u32.LockSetForegroundWindow(LSFW_UNLOCK)
        _u32.AllowSetForegroundWindow(ASFW_ANY)
        if _u32.IsIconic(hwnd):
            _u32.ShowWindow(hwnd, SW_WIEDERHERSTELLEN)
        _u32.BringWindowToTop(hwnd)
        _u32.SetForegroundWindow(hwnd)
        _u32.SetActiveWindow(hwnd)
    finally:
        if angehaengt:
            _u32.AttachThreadInput(eigener, fremder, False)


def eigenes_fenster_nach_vorn(hwnd) -> bool:
    """Holt ein eigenes CWB-Fenster nach vorn (Programmstart unter Windows)."""
    return _in_vordergrund(hwnd)


def _in_vordergrund(hwnd) -> bool:
    """Holt das Zielfenster nach vorn und wartet, bis Windows den Wechsel
    wirklich vollzogen hat. Ein einzelner Versuch reicht nicht: je nach
    Fokuslage lehnt Windows den ersten Anlauf stillschweigend ab - genau
    daher ruehrt das sprunghafte Verhalten."""
    if sys.platform != "win32":
        return bool(hwnd and _xdotool("windowactivate", "--sync", hwnd) is not None
                    and _vorderes_fenster() == hwnd)
    for versuch in range(1, VORDERGRUND_VERSUCHE + 1):
        try:
            _fokus_setzen(hwnd)
        except OSError as fehler:
            log.exception("Zielfenster nicht nach vorn geholt: %s", fehler)
            return False
        ende = time.monotonic() + VORDERGRUND_WARTE_S
        while time.monotonic() < ende:
            if _u32.GetForegroundWindow() == hwnd:
                if versuch > 1:
                    log.info("Zielfenster erst im %d. Versuch vorn", versuch)
                return True
            time.sleep(VORDERGRUND_TAKT_S)
    return False


# BringWindowToTop/SetForegroundWindow (in _fokus_setzen) senden intern
# Nachrichten, auf deren Bearbeitung durch das Zielfenster sie warten - ganz
# ohne eigenes Zeitlimit, anders als SendMessageTimeoutW bei _titel_von.
# Pumpt das Zielfenster keine Nachrichten mehr (etwa eine Anwendung mitten in
# einem rechenintensiven Build, Belegfall: BEISPIELPROJEKT), blockieren sie
# unbegrenzt. Belegt per Nachbau: ein Testfenster ohne GetMessage-Schleife
# liess _in_vordergrund() beliebig lange haengen. Da einfuegen() synchron aus
# einem Qt-Slot heraus laeuft (core/fenster.py, _terminal_fertig), haengte
# sich dabei der gesamte CWB-Hauptfaden mit auf - das Ausgabefeld wirkte dann
# leer, weil Qt waehrend des Haengens nicht mehr neu zeichnete.
FOKUS_ZEITLIMIT_S = 2.0


def _in_vordergrund_mit_zeitlimit(hwnd) -> bool:
    """Wie _in_vordergrund(), aber in einem Wegwerf-Faden mit Zeitlimit -
    schuetzt den aufrufenden (meist den Qt-Haupt-)Faden davor, an einem nicht
    mehr antwortenden Zielfenster haengen zu bleiben. Kehrt der Wegwerf-Faden
    nicht fristgerecht zurueck, gilt das Einfuegen als gescheitert; der Faden
    bleibt als Daemon im Hintergrund zurueck, was ungefaehrlich ist."""
    ergebnis: dict = {}

    def _lauf() -> None:
        ergebnis["erfolg"] = _in_vordergrund(hwnd)

    faden = threading.Thread(target=_lauf, daemon=True)
    faden.start()
    faden.join(FOKUS_ZEITLIMIT_S)
    if faden.is_alive():
        log.error(
            "Zielfenster nach vorn holen haengt seit %.1fs (Fenster pumpt "
            "keine Nachrichten mehr) - abgebrochen, Ergebnis bleibt in der "
            "Zwischenablage",
            FOKUS_ZEITLIMIT_S,
        )
        return False
    return bool(ergebnis.get("erfolg", False))


if sys.platform == "win32":
    class _TASTATUR(ctypes.Structure):
        _fields_ = [
            ("wVk", wintypes.WORD),
            ("wScan", wintypes.WORD),
            ("dwFlags", wintypes.DWORD),
            ("time", wintypes.DWORD),
            ("dwExtraInfo", ctypes.POINTER(ctypes.c_ulong)),
        ]


    class _EINGABE_INHALT(ctypes.Union):
        _fields_ = [("ki", _TASTATUR), ("polster", ctypes.c_ubyte * 32)]


    class _EINGABE(ctypes.Structure):
        _fields_ = [("art", wintypes.DWORD), ("inhalt", _EINGABE_INHALT)]


    _u32.SendInput.argtypes = [wintypes.UINT, ctypes.POINTER(_EINGABE), ctypes.c_int]
    _u32.SendInput.restype = wintypes.UINT


def _taste(vk: int, los: bool):
    if sys.platform != "win32":
        return None
    scan = _u32.MapVirtualKeyW(vk, 0)
    flaggen = TASTE_LOS if los else 0
    return _EINGABE(
        art=EINGABE_TASTATUR,
        inhalt=_EINGABE_INHALT(ki=_TASTATUR(wVk=vk, wScan=scan, dwFlags=flaggen)),
    )


def _senden(tasten: list) -> bool:
    if sys.platform != "win32":
        return False
    feld = (_EINGABE * len(tasten))(*tasten)
    gesendet = _u32.SendInput(len(tasten), feld, ctypes.sizeof(_EINGABE))
    if gesendet != len(tasten):
        # Haeufigster Grund: das Zielfenster laeuft mit hoeheren Rechten,
        # dann verweigert Windows die Eingabe aus einem gewoehnlichen Prozess.
        log.warning(
            "Tastendruck nur teilweise angenommen (%d von %d), Windows-Fehler %d",
            gesendet,
            len(tasten),
            _k32.GetLastError(),
        )
        return False
    return True


def _zusatztasten_loesen() -> None:
    """Haengt noch eine Zusatztaste vom Bedienen per Tastenkuerzel fest,
    wuerde aus Strg+V ein Strg+Umschalt+V - in vielen Programmen etwas ganz
    anderes. Darum vorher alles loslassen, was gedrueckt gemeldet wird."""
    if sys.platform != "win32":
        return
    los = [
        _taste(vk, True)
        for vk in (VK_UMSCHALT, VK_ALT, VK_FENSTER_LINKS, VK_FENSTER_RECHTS, VK_STRG)
        if _u32.GetAsyncKeyState(vk) & 0x8000
    ]
    if los:
        _senden(los)
        time.sleep(0.05)


def _strg_v() -> bool:
    """Sendet Strg+V ueber SendInput. keybd_event gilt als veraltet und wird
    von Programmen mit eigener Eingabeverarbeitung mitunter uebergangen."""
    if sys.platform != "win32":
        return _xdotool("key", "--clearmodifiers", "ctrl+v") is not None
    _zusatztasten_loesen()
    return _senden(
        [
            _taste(VK_STRG, False),
            _taste(VK_V, False),
            _taste(VK_V, True),
            _taste(VK_STRG, True),
        ]
    )


# Anzahl Versuche und Basis-Wartezeit fuer das Zwischenablage-Schreiben.
# Direkt nach einem UAC-Wechsel (sicherer Desktop) kann der Windows-Aufruf
# hinter QClipboard.setText() stillschweigend fehlschlagen, ohne dass Qt das
# als Python-Ausnahme meldet - das setText() tut dann einfach nichts. Darum
# wird nach jedem Versuch zurueckgelesen und bei Abweichung mit steigender
# Wartezeit erneut versucht.
ZWISCHENABLAGE_VERSUCHE = 5
ZWISCHENABLAGE_WARTE_BASIS_S = 0.15


def _in_zwischenablage_legen(text: str) -> bool:
    """Schreibt `text` in die Zwischenablage und liest ihn sofort zurueck -
    das prueft echten Erfolg, statt nur das Fehlen einer Python-Ausnahme zu
    werten (die es bei einem stillen Win32-Fehlschlag ohnehin nicht gibt).
    Stimmt der zurueckgelesene Text nicht, wird bis zu ZWISCHENABLAGE_VERSUCHE
    mal erneut versucht, mit steigender Wartezeit dazwischen."""
    for versuch in range(1, ZWISCHENABLAGE_VERSUCHE + 1):
        try:
            QGuiApplication.clipboard().setText(text)
            zurueckgelesen = QGuiApplication.clipboard().text()
        except Exception as fehler:  # noqa: BLE001
            log.exception("Zwischenablage-Versuch %d fehlgeschlagen: %s", versuch, fehler)
            zurueckgelesen = None
        if zurueckgelesen == text:
            if versuch > 1:
                log.info("Zwischenablage erst im %d. Versuch angekommen", versuch)
            return True
        if versuch < ZWISCHENABLAGE_VERSUCHE:
            wartezeit = ZWISCHENABLAGE_WARTE_BASIS_S * versuch
            log.warning(
                "Zwischenablage-Versuch %d: Text kam nicht an, warte %.2fs", versuch, wartezeit
            )
            time.sleep(wartezeit)
    log.error(
        "Ergebnis nach %d Versuchen nicht in die Zwischenablage gelegt - "
        "vermutlich Zugriffskonflikt rund um eine Rechteanforderung (UAC)",
        ZWISCHENABLAGE_VERSUCHE,
    )
    return False


def datei_in_zwischenablage_legen(pfad: str) -> bool:
    """Legt einen Dateiverweis auf `pfad` in die Zwischenablage - dasselbe
    CF_HDROP-Format, das der Windows-Explorer beim Kopieren einer Datei per
    Strg+C erzeugt und das Chatfenster als Bild annehmen, waehrend rohe
    Bilddaten (CF_DIB/CF_BITMAP ueber QClipboard.setImage()) dort mitunter
    abgelehnt werden (core/android_screenshot.py). Direkt ueber
    QClipboard.setMimeData() im laufenden CWB-Prozess, ohne PowerShell oder
    sonst einen zweiten Prozess - muss auf dem GUI-Thread laufen, wie
    _in_zwischenablage_legen auch. Gleiches Schreiben-zurücklesen-Muster:
    bei Abweichung mit steigender Wartezeit erneut versucht."""
    if not isinstance(pfad, str) or not pfad:
        return False
    url = QUrl.fromLocalFile(pfad)
    for versuch in range(1, ZWISCHENABLAGE_VERSUCHE + 1):
        try:
            mime = QMimeData()
            mime.setUrls([url])
            QGuiApplication.clipboard().setMimeData(mime)
            zurueckgelesen = QGuiApplication.clipboard().mimeData().urls()
        except Exception as fehler:  # noqa: BLE001
            log.exception("Zwischenablage-Versuch %d (Bild) fehlgeschlagen: %s", versuch, fehler)
            zurueckgelesen = []
        if zurueckgelesen == [url]:
            if versuch > 1:
                log.info("Bild erst im %d. Versuch in der Zwischenablage angekommen", versuch)
            return True
        if versuch < ZWISCHENABLAGE_VERSUCHE:
            wartezeit = ZWISCHENABLAGE_WARTE_BASIS_S * versuch
            log.warning(
                "Zwischenablage-Versuch %d (Bild): Dateiverweis kam nicht an, warte %.2fs",
                versuch, wartezeit,
            )
            time.sleep(wartezeit)
    log.error(
        "Bild nach %d Versuchen nicht in die Zwischenablage gelegt", ZWISCHENABLAGE_VERSUCHE
    )
    return False


def einfuegen(ziel: tuple | None, text: str) -> bool:
    """Legt `text` in die Zwischenablage und fuegt ihn per Strg+V in das
    gemerkte Fenster `ziel` (aus fenster_merken()) ein. Ist kein Ziel
    uebergeben, wird das zuletzt bekannte Ziel benutzt - so landet das
    Ergebnis auch dann im Chatfenster, wenn der Auftrag aus CWB selbst kam.
    Nur wenn ueberhaupt noch nie ein Ziel bekannt war oder es sich nicht mehr
    ansprechen laesst, bleibt der Text in der Zwischenablage liegen.
    Rueckgabe sagt, ob das Einfuegen geklappt hat."""
    if not text:
        return False
    if not _in_zwischenablage_legen(text):
        return False
    ziel = _gueltiges_ziel(ziel or letztes_ziel())
    if not ziel:
        log.info("Kein ansprechbares Zielfenster - Ergebnis bleibt in der Zwischenablage")
        return False
    hwnd, titel, _pid = ziel
    if not _in_vordergrund_mit_zeitlimit(hwnd):
        log.warning("Zielfenster liess sich nicht nach vorn holen: %s", titel[:60])
        return False
    time.sleep(EINFUEGE_RUHE_S)
    # Letzte Sicherung: nur einfuegen, wenn das Ziel in diesem Augenblick
    # wirklich noch vorn ist - sonst ginge der Text an ein fremdes Fenster.
    if _vorderes_fenster() != hwnd:
        log.warning("Fokus vor dem Einfuegen wieder verloren: %s", titel[:60])
        return False
    if not _strg_v():
        log.warning("Strg+V wurde nicht angenommen: %s", titel[:60])
        return False
    log.info("Ergebnis eingefuegt in: %s", titel[:60])
    return True


_chat_sperre = threading.Lock()


def _chat_werkzeug() -> str:
    if os.environ.get("XDG_SESSION_TYPE", "").lower() == "wayland" or (
        os.environ.get("WAYLAND_DISPLAY") and os.environ.get("XDG_SESSION_TYPE") != "x11"
    ):
        raise RuntimeError("Wayland")
    if not sys.platform.startswith("linux"):
        raise RuntimeError("X11 unter Linux erforderlich")
    werkzeug = shutil.which("xdotool")
    if not werkzeug:
        raise RuntimeError("xdotool fehlt")
    return werkzeug


def _chat_aufruf(werkzeug, *argumente, kein_treffer_ok=False) -> str:
    ergebnis = subprocess.run(
        [werkzeug, *map(str, argumente)], capture_output=True, text=True,
        timeout=FOKUS_ZEITLIMIT_S, check=False,
    )
    if kein_treffer_ok and ergebnis.returncode == 1 and not ergebnis.stderr.strip():
        return ""
    ergebnis.check_returncode()
    return ergebnis.stdout.strip()


def _chat_ziel(werkzeug: str, aktiv: int) -> int | None:
    if __package__:
        from .pfade import einstellungen_lesen
    else:
        from pfade import einstellungen_lesen

    muster = (os.environ.get("CWB_CHAT_FENSTER")
              or einstellungen_lesen().get("chat_fenster_titel") or "Claude")
    ausgabe = _chat_aufruf(werkzeug, "search", "--name", muster, kein_treffer_ok=True)
    treffer = []
    for nummer in dict.fromkeys(ausgabe.split()):
        if not nummer.isdecimal():
            continue
        try:
            pid = int(_chat_aufruf(werkzeug, "getwindowpid", nummer))
        except (subprocess.CalledProcessError, ValueError):
            # Fenster ohne verifizierbare PID koennen zu CWB gehoeren.
            continue
        if pid > 0 and pid != _eigene_pid_holen():
            treffer.append(int(nummer))

    if aktiv in treffer:
        return aktiv
    letztes = _letztes_fremd
    if letztes and letztes[0] in treffer:
        return letztes[0]
    if len(treffer) > 1:
        xprop = shutil.which("xprop")
        if xprop:
            try:
                stapel = _chat_aufruf(xprop, "-root", "_NET_CLIENT_LIST_STACKING")
                # EWMH liefert die Fenster von unten nach oben. Bei einem
                # WM, der beim Aktivieren anhebt, entspricht das der Fokusfolge.
                for nummer in reversed(stapel.partition("#")[2].split(",")):
                    hwnd = int(nummer.strip(), 16)
                    if hwnd in treffer:
                        return hwnd
            except (OSError, subprocess.SubprocessError, ValueError):
                pass
    return treffer[0] if treffer else None


def chat_fenster_finden() -> int | None:
    """Sucht das Chat-Fenster per Titel. Aus einem eigenen Faden aufrufen."""
    try:
        werkzeug = _chat_werkzeug()
        aktiv = int(_chat_aufruf(werkzeug, "getactivewindow"))
        return _chat_ziel(werkzeug, aktiv)
    except Exception:
        return None


def _chat_zwischenablage(aktion):
    """Fuehrt einen kurzen Clipboard-Zugriff im Qt-Hauptfaden aus."""
    app = QGuiApplication.instance()
    if app is None:
        raise RuntimeError("Qt-Zwischenablage fehlt")
    ergebnis = Future()

    def ausfuehren():
        if ergebnis.set_running_or_notify_cancel():
            try:
                ergebnis.set_result(aktion(app.clipboard()))
            except Exception as fehler:
                ergebnis.set_exception(fehler)

    QTimer.singleShot(0, app, ausfuehren)
    try:
        return ergebnis.result(timeout=FOKUS_ZEITLIMIT_S)
    finally:
        ergebnis.cancel()


def _chat_ablage_sichern(ablage):
    quelle = ablage.mimeData()
    if quelle is None:
        return {}
    return {formatname: quelle.data(formatname) for formatname in quelle.formats()}


def _chat_ablage_wiederherstellen(ablage, inhalt):
    if inhalt:
        mime = QMimeData()
        for formatname, daten in inhalt.items():
            mime.setData(formatname, daten)
        ablage.setMimeData(mime)
    else:
        ablage.clear()


def chat_einfuegen(text: str, mit_enter: bool = True) -> bool:
    """Fuegt Text im Chat ein und stellt Fokus und Zwischenablage wieder her.

    Aus einem eigenen Faden aufrufen. Die laufende Qt-Ereignisschleife muss
    im Hauptfaden Clipboard-Zugriffe bearbeiten koennen. Fehlergruende
    stehen im Debug-Log.
    """
    if not _chat_sperre.acquire(blocking=False):
        log.debug("Chat-Einfuegen laeuft bereits")
        return False
    grund = "xdotool oder X11 nicht verfuegbar"
    try:
        try:
            werkzeug = _chat_werkzeug()
        except RuntimeError as fehler:
            log.debug("Chat-Einfuegen: %s", fehler)
            return False
        grund = "Aktives Fenster nicht lesbar"
        vorher = int(_chat_aufruf(werkzeug, "getactivewindow"))
        if vorher <= 0:
            raise RuntimeError(grund)
        grund = "kein Chat-Fenster gefunden"
        ziel = _chat_ziel(werkzeug, vorher)
        if ziel is None:
            raise RuntimeError(grund)
        grund = "Zwischenablage nicht lesbar"
        inhalt = _chat_zwischenablage(_chat_ablage_sichern)

        def fokus_pruefen():
            if int(_chat_aufruf(werkzeug, "getactivewindow")) != ziel:
                raise RuntimeError("Chat-Fokus verloren")

        def text_setzen(ablage):
            ablage.setText(text)
            if ablage.text() != text:
                raise RuntimeError("Zwischenablage nicht beschreibbar")

        ablage_geaendert = False
        abschlussfehler = False
        try:
            grund = "Chat-Fenster nicht aktivierbar"
            if ziel != vorher:
                _chat_aufruf(werkzeug, "windowactivate", "--sync", ziel)
            grund = "Zwischenablage nicht beschreibbar"
            ablage_geaendert = True
            _chat_zwischenablage(text_setzen)
            grund = "Strg+V fehlgeschlagen oder Chat-Fokus verloren"
            fokus_pruefen()
            _chat_aufruf(werkzeug, "key", "--clearmodifiers", "ctrl+v")
            # X11 stellt die Tasten asynchron zu. Der Browser braucht Zeit,
            # um die Zwischenablage anzufordern und den Text einzusetzen.
            time.sleep(EINFUEGE_RUHE_S)
            if mit_enter:
                grund = "Enter fehlgeschlagen oder Chat-Fokus verloren"
                fokus_pruefen()
                _chat_aufruf(werkzeug, "key", "--clearmodifiers", "Return")
        finally:
            try:
                if ziel != vorher or int(_chat_aufruf(werkzeug, "getactivewindow")) != vorher:
                    _chat_aufruf(werkzeug, "windowactivate", "--sync", vorher)
            except Exception:
                log.debug("Chat-Einfuegen: Vorheriges Fenster nicht aktivierbar")
                abschlussfehler = True
            try:
                if ablage_geaendert:
                    _chat_zwischenablage(lambda ablage: _chat_ablage_wiederherstellen(ablage, inhalt))
            except Exception:
                log.debug("Chat-Einfuegen: Zwischenablage nicht wiederherstellbar")
                abschlussfehler = True
        return not abschlussfehler
    except Exception:
        log.debug("Chat-Einfuegen: %s", grund)
        return False
    finally:
        _chat_sperre.release()
