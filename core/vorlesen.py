"""
CWB - Code Workbench
Schalter "Eigenes Vorlesen" (F12, Verhalten), ab Werk aus.

Ein: CWB liest nur das Element unter dem Fokus mit der lokalen Stimme (SAPI
unter Windows, espeak-ng unter Linux). Jede neue Ansage bricht die laufende
ab, es gibt keine Warteschlange. Läuft NVDA oder Orca, bleibt CWB stumm.
"""

import atexit
import logging
import shutil
import subprocess
import sys
import time
from pathlib import Path

from PySide6.QtCore import QEvent, QObject, Qt, QTimer
from PySide6.QtWidgets import (
    QAbstractSlider, QAbstractSpinBox, QApplication, QCheckBox, QComboBox,
    QLineEdit, QListWidget, QPushButton, QRadioButton, QTabBar, QTextEdit, QWidget,
)
from shiboken6 import isValid

try:
    from .pfade import einstellungen_lesen
except ImportError:
    from pfade import einstellungen_lesen

log = logging.getLogger("cwb.vorlesen")

SCHLUESSEL = "eigenes_vorlesen"
_ERKENNUNG_GUELTIG_S = 3.0
_WERTTASTEN = (Qt.Key_Up, Qt.Key_Down, Qt.Key_Left, Qt.Key_Right, Qt.Key_Home,
               Qt.Key_End, Qt.Key_PageUp, Qt.Key_PageDown, Qt.Key_Space)


def screenreader_laeuft() -> bool:
    """NVDA/Orca (unter Windows jeder angemeldete Screenreader)."""
    try:
        if sys.platform == "win32":
            import ctypes
            if ctypes.windll.user32.FindWindowW("wxWindowClassNR", "NVDA"):
                return True
            an = ctypes.c_int(0)
            # SPI_GETSCREENREADER
            ctypes.windll.user32.SystemParametersInfoW(0x46, 0, ctypes.byref(an), 0)
            return bool(an.value)
        for ordner in Path("/proc").iterdir():
            if not ordner.name.isdigit():
                continue
            try:
                teile = (ordner / "cmdline").read_bytes().split(b"\0")[:2]
            except OSError:
                continue
            if any(Path(t.decode("utf-8", "replace")).name == "orca" for t in teile):
                return True
    except Exception as fehler:  # noqa: BLE001
        log.warning("Screenreader-Erkennung gescheitert: %s", fehler)
    return False


class Stimme:
    """Genau eine Ansage zur Zeit, jederzeit abbrechbar."""

    def __init__(self):
        self._prozess = None
        self._sapi = None

    def stopp(self) -> None:
        try:
            if self._sapi is not None:
                self._sapi.Speak("", 1 | 2)  # asynchron, Warteschlange verwerfen
            prozess, self._prozess = self._prozess, None
            if prozess is not None and prozess.poll() is None:
                prozess.terminate()
                try:
                    prozess.wait(timeout=1)
                except subprocess.TimeoutExpired:
                    prozess.kill()
                    prozess.wait(timeout=1)
        except Exception as fehler:  # noqa: BLE001
            log.error("Vorlesen nicht abbrechbar: %s", fehler)

    def sprich(self, text: str) -> None:
        self.stopp()
        try:
            if sys.platform == "win32":
                if self._sapi is None:
                    import win32com.client
                    self._sapi = win32com.client.Dispatch("SAPI.SpVoice")
                self._sapi.Speak(text, 1 | 2 | 16)  # 16: Text ist kein XML
                return
            programm = shutil.which("espeak-ng")
            if not programm:
                log.error("espeak-ng fehlt, Vorlesen nicht möglich")
                return
            self._prozess = subprocess.Popen(
                [programm, "-v", "de", "--", text], stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except Exception as fehler:  # noqa: BLE001
            log.error("Vorlesen gescheitert: %s", fehler)


def wert(widget: QWidget) -> str:
    """Was sich mit Pfeil- oder Leertaste ändert; leer, wenn nichts davon."""
    if isinstance(widget, QRadioButton):
        return "gewählt" if widget.isChecked() else "nicht gewählt"
    if isinstance(widget, QCheckBox):
        return "ein" if widget.isChecked() else "aus"
    if isinstance(widget, QComboBox):
        return widget.currentText()
    if isinstance(widget, QAbstractSpinBox):
        return widget.text()
    if isinstance(widget, QAbstractSlider):
        return str(widget.value())
    if isinstance(widget, QListWidget):
        eintrag = widget.currentItem()
        return eintrag.text() if eintrag else "leer"
    if isinstance(widget, QTabBar):
        return widget.tabText(widget.currentIndex())
    if isinstance(widget, QTextEdit) and widget.isReadOnly():
        return widget.textCursor().block().text().strip()
    return ""


def ansage_fuer(widget: QWidget) -> str:
    """Name, Zustand, Art und Erklärung des Elements unter dem Fokus."""
    name = str(widget.accessibleName())
    if not name and hasattr(widget, "text"):
        name = str(widget.text())
    teile = [name or widget.__class__.__name__]
    if isinstance(widget, QLineEdit):
        if widget.echoMode() == QLineEdit.Password:
            teile.append("gefüllt" if widget.text() else "leer")  # nie den Inhalt
        else:
            teile.append(widget.text() or "leer")
    elif isinstance(widget, QPushButton):
        teile.append("Schaltfläche")
    elif not isinstance(widget, QTextEdit):
        teile.append(wert(widget))
    teile.append(str(widget.accessibleDescription()))
    return ". ".join(teil.rstrip(".") for teil in teile if teil) + "."


class Vorleser(QObject):
    def __init__(self, anwendung, an: bool):
        super().__init__(anwendung)
        self.an = an
        self.stimme = Stimme()
        self._erkannt = (0.0, False)
        anwendung.focusChanged.connect(self._fokus)
        anwendung.applicationStateChanged.connect(self._zustand)
        anwendung.aboutToQuit.connect(self.stimme.stopp)
        anwendung.installEventFilter(self)
        atexit.register(self.stimme.stopp)

    def schalten(self, an: bool) -> None:
        self.an = bool(an)
        if not self.an:
            self.stimme.stopp()

    def _sagen(self, satz: str) -> None:
        jetzt = time.monotonic()
        zeit, laeuft = self._erkannt
        if not zeit or jetzt - zeit > _ERKENNUNG_GUELTIG_S:
            laeuft = screenreader_laeuft()
            self._erkannt = (jetzt, laeuft)
        if laeuft:
            self.stimme.stopp()
        else:
            self.stimme.sprich(satz)

    def _fokus(self, _alt, neu) -> None:
        try:
            if neu is None or not self.an or not neu.window().isActiveWindow():
                self.stimme.stopp()
                return
            self._sagen(ansage_fuer(neu))
        except Exception as fehler:  # noqa: BLE001
            log.exception("Vorlesen beim Fokuswechsel gescheitert: %s", fehler)

    def _zustand(self, zustand) -> None:
        if zustand != Qt.ApplicationActive:
            self.stimme.stopp()

    def _wert_pruefen(self, widget: QWidget, vorher: str) -> None:
        if not self.an or not isValid(widget) or QApplication.focusWidget() is not widget:
            return
        neu = wert(widget)
        if neu and neu != vorher:
            self._sagen(neu)

    def eventFilter(self, ziel, ereignis) -> bool:
        try:
            art = ereignis.type()
            if art in (QEvent.Close, QEvent.WindowDeactivate, QEvent.Hide):
                # Nur echte Fenster: ein verschwindender Tooltip schneidet nichts ab.
                if (isinstance(ziel, QWidget) and ziel.isWindow()
                        and ziel.windowType() in (Qt.Window, Qt.Dialog)):
                    self.stimme.stopp()
            elif (art == QEvent.KeyPress and self.an and isinstance(ziel, QWidget)
                    and ereignis.key() in _WERTTASTEN
                    and ziel is QApplication.focusWidget()):
                vorher = wert(ziel)
                QTimer.singleShot(0, self, lambda: self._wert_pruefen(ziel, vorher))
        except Exception as fehler:  # noqa: BLE001
            log.exception("Vorlesen: Ereignis nicht verarbeitet: %s", fehler)
        return False


def vorleser() -> Vorleser | None:
    anwendung = QApplication.instance()
    return anwendung.findChild(Vorleser) if anwendung is not None else None


def einrichten() -> Vorleser | None:
    """Hängt den Vorleser einmal an die Anwendung; gilt für alle Fenster."""
    anwendung = QApplication.instance()
    if anwendung is None:
        log.error("Keine Anwendung vorhanden, Vorlesen nicht angemeldet")
        return None
    return vorleser() or Vorleser(anwendung, bool(einstellungen_lesen().get(SCHLUESSEL, False)))


def schalten(an: bool) -> None:
    vorhanden = vorleser()
    if vorhanden is not None:
        vorhanden.schalten(an)
