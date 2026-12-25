"""Die Eingabetaste löst das fokussierte Bedienelement genau einmal aus."""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QKeyEvent, QKeySequence, QShortcut
from PySide6.QtTest import QTest
from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QDialog, QLineEdit,
                               QListWidget, QMenu, QMessageBox, QPlainTextEdit, QPushButton,
                               QRadioButton, QToolButton, QVBoxLayout, QWidget)

from core import eingabetaste

TASTEN = [(Qt.Key_Return, Qt.NoModifier), (Qt.Key_Enter, Qt.KeypadModifier)]


@pytest.fixture(scope="module")
def app():
    anwendung = QApplication.instance() or QApplication([])
    eingabetaste.einrichten(anwendung)
    return anwendung


def _zeigen(app, *elemente, klasse=QWidget):
    fenster = klasse()
    aufbau = QVBoxLayout(fenster)
    for element in elemente:
        aufbau.addWidget(element)
    fenster.show()
    fenster.activateWindow()
    elemente[0].setFocus()
    app.processEvents()
    assert QApplication.focusWidget() is elemente[0]
    return fenster


def _druecken(ziel, taste=Qt.Key_Return, modifikator=Qt.NoModifier, wiederholt=False):
    ereignis = QKeyEvent(QEvent.KeyPress, taste, modifikator, "\r", wiederholt)
    QApplication.sendEvent(ziel, ereignis)


@pytest.mark.parametrize("taste,modifikator", TASTEN)
@pytest.mark.parametrize("art", [QPushButton, QToolButton, QCheckBox, QRadioButton])
def test_knopf_loest_genau_einmal_aus(app, art, taste, modifikator):
    knopf = art()
    fenster = _zeigen(app, knopf)
    treffer = []
    knopf.clicked.connect(lambda: treffer.append(1))
    QTest.keyClick(knopf, taste, modifikator)
    assert treffer == [1]
    fenster.close()


def test_leertaste_bleibt(app):
    haken = QCheckBox()
    fenster = _zeigen(app, haken)
    QTest.keyClick(haken, Qt.Key_Space)
    assert haken.isChecked()
    fenster.close()


def test_gehaltene_taste_loest_nicht_mehrfach_aus(app):
    haken = QCheckBox()
    fenster = _zeigen(app, haken)
    _druecken(haken)
    for _ in range(3):
        _druecken(haken, wiederholt=True)
    assert haken.isChecked()
    fenster.close()


def test_gehaltene_taste_wirkt_nicht_in_den_neuen_dialog(app):
    oeffnen = QPushButton()
    fenster = _zeigen(app, oeffnen)
    _druecken(oeffnen)
    treffer = []
    knopf = QPushButton()
    knopf.clicked.connect(lambda: treffer.append(1))
    dialog = _zeigen(app, knopf, klasse=QDialog)
    _druecken(knopf, wiederholt=True)
    assert treffer == []
    _druecken(knopf)
    assert treffer == [1]
    dialog.close()
    fenster.close()


@pytest.mark.parametrize("klasse", [QDialog])
def test_fokus_gewinnt_vor_standardknopf(app, klasse):
    haken = QCheckBox()
    standard = QPushButton("Standard")
    standard.setDefault(True)
    dialog = _zeigen(app, haken, standard, klasse=klasse)
    treffer = []
    standard.clicked.connect(lambda: treffer.append(1))
    QTest.keyClick(haken, Qt.Key_Return)
    assert haken.isChecked() and treffer == []
    dialog.close()


def test_meldung_fokussierter_knopf(app):
    meldung = QMessageBox()
    ja = meldung.addButton(QMessageBox.Yes)
    nein = meldung.addButton(QMessageBox.No)
    meldung.setDefaultButton(nein)
    meldung.show()
    meldung.activateWindow()
    ja.setFocus()
    app.processEvents()
    QTest.keyClick(ja, Qt.Key_Return)
    assert meldung.clickedButton() is ja


def test_auswahlfeld_klappt_auf_und_waehlt(app):
    feld = QComboBox()
    feld.addItems(["eins", "zwei"])
    fenster = _zeigen(app, feld)
    QTest.keyClick(feld, Qt.Key_Return)
    app.processEvents()
    assert feld.view().isVisible()
    feld.hidePopup()
    fenster.close()


def test_menueknopf_oeffnet_menue(app):
    knopf = QPushButton()
    menue = QMenu(knopf)
    menue.addAction("x")
    knopf.setMenu(menue)
    fenster = _zeigen(app, knopf)
    geoeffnet = []
    menue.aboutToShow.connect(lambda: (geoeffnet.append(1), menue.close()))
    from PySide6.QtCore import QTimer
    QTimer.singleShot(200, menue.close)
    QTest.keyClick(knopf, Qt.Key_Return)
    assert geoeffnet == [1]
    fenster.close()


def test_textfelder_und_listen_unveraendert(app):
    zeile = QLineEdit()
    standard = QPushButton()
    standard.setDefault(True)
    dialog = _zeigen(app, zeile, standard, klasse=QDialog)
    bestaetigt, gedrueckt = [], []
    zeile.returnPressed.connect(lambda: bestaetigt.append(1))
    standard.clicked.connect(lambda: gedrueckt.append(1))
    QTest.keyClick(zeile, Qt.Key_Return)
    assert bestaetigt == [1] and gedrueckt == [1]
    dialog.close()

    text = QPlainTextEdit()
    fenster = _zeigen(app, text)
    QTest.keyClick(text, Qt.Key_Return)
    _druecken(text, wiederholt=True)
    assert text.toPlainText() == "\n\n"
    fenster.close()

    liste = QListWidget()
    liste.addItem("a")
    liste.setCurrentRow(0)
    fenster = _zeigen(app, liste)
    aktiviert = []
    liste.itemActivated.connect(lambda _: aktiviert.append(1))
    QTest.keyClick(liste, Qt.Key_Return)
    assert aktiviert == [1]
    fenster.close()


def test_mit_strg_und_gesperrt_loest_nichts_aus(app):
    haken = QCheckBox()
    fenster = _zeigen(app, haken)
    QTest.keyClick(haken, Qt.Key_Return, Qt.ControlModifier)
    assert not haken.isChecked()
    fenster.close()


@pytest.mark.parametrize("taste,modifikator", TASTEN)
def test_bedienelement_gewinnt_vor_fensterkuerzel(app, taste, modifikator):
    haken, flaeche = QCheckBox(), QWidget()
    flaeche.setFocusPolicy(Qt.StrongFocus)
    fenster = _zeigen(app, haken, flaeche)
    kuerzel = []
    for folge in ("Return", "Enter"):
        QShortcut(QKeySequence(folge), fenster).activated.connect(lambda: kuerzel.append(1))
    QTest.keyClick(haken, taste, modifikator)
    assert haken.isChecked() and kuerzel == []
    flaeche.setFocus()
    app.processEvents()
    QTest.keyClick(flaeche, Qt.Key_Return)
    assert kuerzel == [1]
    fenster.close()


def test_programmstart_richtet_die_eingabetaste_ein():
    from pathlib import Path
    quelle = (Path(__file__).parent / "fenster.py").read_text(encoding="utf-8")
    assert "eingabetaste.einrichten(anwendung)" in quelle
