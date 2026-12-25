"""Gemeinsamer, auch bei großer Systemschrift verkleinerbarer Dialog."""

from PySide6.QtCore import QEvent, QObject, QSize, Qt, QTimer
from PySide6.QtWidgets import (QDialog, QFrame, QLabel, QLayout, QMessageBox,
                               QScrollArea, QVBoxLayout, QWidget)


def rollbereich_fuer(inhalt):
    bereich = QScrollArea()
    bereich.setFrameShape(QFrame.NoFrame)
    bereich.setWidgetResizable(True)
    bereich.setFocusPolicy(Qt.NoFocus)
    bereich.setWidget(inhalt)
    return bereich


class RollDialog(QDialog):
    def __init__(self, eltern=None):
        super().__init__(eltern)
        rahmen = QVBoxLayout(self)
        rahmen.setContentsMargins(0, 0, 0, 0)
        inhalt = QWidget()
        self.aufbau = QVBoxLayout(inhalt)
        self.rollbereich = rollbereich_fuer(inhalt)
        rahmen.addWidget(self.rollbereich)
        self._schirm = None
        self._begrenzen(self.screen())

    def _schirm_gewechselt(self, schirm):
        if self._schirm is not None:
            self._schirm.availableGeometryChanged.disconnect(self._flaeche_geaendert)
        self._schirm = schirm
        if schirm is not None:
            schirm.availableGeometryChanged.connect(self._flaeche_geaendert)
            self._begrenzen(schirm)

    def _flaeche_geaendert(self, _flaeche):
        self._begrenzen(self._schirm)

    def _begrenzen(self, schirm):
        if schirm is None:
            return
        _dialog_begrenzen(self, schirm)

    def showEvent(self, ereignis):
        super().showEvent(ereignis)
        self._schirm_gewechselt(self.screen())
        if not hasattr(self, "_fenster"):
            self._fenster = self.windowHandle()
            self._fenster.screenChanged.connect(self._schirm_gewechselt)


def _dialog_begrenzen(dialog, schirm):
    flaeche = schirm.availableGeometry()
    rand = dialog.frameGeometry().size() - dialog.size()
    grenze = QSize(flaeche.width() * 85 // 100, flaeche.height() * 85 // 100) - rand
    if isinstance(dialog, RollDialog):
        dialog.setMinimumSize(QSize(320, 240).boundedTo(grenze))
    elif dialog.size() != dialog.size().boundedTo(grenze):
        # Qt setzt insbesondere für Meldungen eine feste Größe. Bei langen
        # Texten bleiben die Antwortknöpfe außerhalb des Scrollbereichs.
        layout = dialog.layout()
        if layout is not None:
            layout.setSizeConstraint(QLayout.SetNoConstraint)
            if isinstance(dialog, QMessageBox):
                text = dialog.findChild(QLabel, "qt_msgbox_label")
                if text is not None and layout.indexOf(text) >= 0:
                    inhalt = QWidget()
                    bereich = rollbereich_fuer(inhalt)
                    layout.replaceWidget(text, bereich)
                    text.setWordWrap(True)
                    QVBoxLayout(inhalt).addWidget(text)
                    bereich.show()
                    text.show()
        dialog.setMinimumSize(dialog.minimumSize().boundedTo(grenze))
    dialog.setMaximumSize(grenze)
    if dialog.isVisible():
        rahmen = dialog.frameGeometry()
        x = max(flaeche.left(), min(rahmen.left(), flaeche.right() - rahmen.width() + 1))
        y = max(flaeche.top(), min(rahmen.top(), flaeche.bottom() - rahmen.height() + 1))
        dialog.move(x, y)


class StandarddialogFilter(QObject):
    """Erfasst auch die über statische Qt-Funktionen geöffneten Dialoge."""

    def eventFilter(self, ziel, ereignis):
        if (ereignis.type() == QEvent.Show and isinstance(ziel, QDialog)
                and ziel.isWindow() and not isinstance(ziel, RollDialog)):
            # Qt legt die endgültige Größe erst in seinem showEvent fest.
            QTimer.singleShot(0, ziel, lambda: _dialog_begrenzen(ziel, ziel.screen()))
        return False
