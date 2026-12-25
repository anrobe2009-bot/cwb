"""Tests zur Barrierefreiheit: Namen, Tab-Reihenfolge, Verlauf, Einstellungsliste
und die Wahl der Sprachausgabe neben NVDA oder Orca.

Aufruf: python -m unittest core.test_barrierefreiheit -v
Kein Ton, kein Netz, kein echter Screenreader: alles per Monkeypatch.
"""

import os
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QEvent
from PySide6.QtGui import QTextCursor
from PySide6.QtWidgets import (
    QAbstractButton, QApplication, QMainWindow, QPlainTextEdit, QTextEdit, QWidget,
)

from core import barrierefrei, fenster


def _entsorgen(widget):
    widget.hide()
    widget.deleteLater()
    QApplication.sendPostedEvents(widget, QEvent.Type.DeferredDelete)
    QApplication.processEvents()


def _fenster_bauen():
    """Nur die Oberflaeche, ohne Dienste (wie test_fenster_schalter)."""
    bank = fenster.Werkbank.__new__(fenster.Werkbank)
    QMainWindow.__init__(bank)
    bank._schrift_ausgang = []
    bank.sprecher = mock.Mock()
    bank._bericht_nachlegen = mock.Mock()
    bank._verlauf_waechst = False
    with mock.patch.object(fenster.Werkbank, "_hintergrund_aktualisieren"):
        bank._aufbauen()
    bank._sanduhr_uhr.stop()
    bank._hintergrund_uhr.stop()
    bank._vormerkung_zeigen(False)
    return bank


class HauptfensterTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.muster = [
            mock.patch.object(fenster, "einstellungen_lesen", lambda: {"bruecke_aktiv": False}),
            mock.patch.object(fenster, "stil_verzoegert", mock.Mock()),
        ]
        for muster in cls.muster:
            muster.start()
        cls.bank = _fenster_bauen()
        cls.bank.show()
        cls.app.processEvents()

    @classmethod
    def tearDownClass(cls):
        _entsorgen(cls.bank)
        for muster in cls.muster:
            muster.stop()

    def test_jedes_bedienelement_hat_einen_namen(self):
        ohne = []
        for widget in self.bank.findChildren(QWidget):
            bedienbar = isinstance(widget, (QAbstractButton, QPlainTextEdit, QTextEdit)) \
                or barrierefrei.ist_fokussierbar(widget)
            if not bedienbar or widget.objectName().startswith("qt_"):
                continue
            if not widget.accessibleName().strip():
                ohne.append((type(widget).__name__, widget.objectName()))
        self.assertEqual(ohne, [])

    def test_hauptelemente_sind_benannt(self):
        self.assertEqual(self.bank.eingabe.accessibleName(), "Auftrag eingeben")
        self.assertEqual(self.bank.senden.accessibleName(), "Auftrag abschicken")
        self.assertEqual(self.bank.verlauf.accessibleName(), "Verlauf")
        self.assertTrue(self.bank.verlauf.isReadOnly())

    def _kette(self):
        """Tab-Kette ab dem Eingabefeld, einmal rundherum, nur Sichtbares."""
        start = self.bank.eingabe
        kette, widget = [start], start.nextInFocusChain()
        while widget is not start and len(kette) < 500:
            if barrierefrei.ist_fokussierbar(widget) and widget.isVisibleTo(self.bank):
                kette.append(widget)
            widget = widget.nextInFocusChain()
        return kette

    def test_tab_reihenfolge_eingabe_senden_verlauf_kopfzeile_kacheln(self):
        kette = self._kette()
        kopf = self.bank.ausgabekopf
        self.assertEqual(kette[:4], [self.bank.eingabe, self.bank.senden,
                                     self.bank.verlauf, self.bank.kopieren])
        stellen = {id(w): i for i, w in enumerate(kette)}
        for chip in (kopf.bruecke_anzeige, kopf.leitstand_anzeige):
            self.assertGreater(stellen[id(chip)], stellen[id(self.bank.kopieren)])
        for kachel in self.bank.kacheln.sichtbare() if hasattr(self.bank.kacheln, "sichtbare") \
                else [k for k in self.bank.kacheln.kacheln if not k.verborgen]:
            self.assertGreater(stellen[id(kachel)], stellen[id(kopf.leitstand_anzeige)])

    def test_tab_kette_enthaelt_alle_fokussierbaren_ohne_luecke(self):
        kette = {id(w) for w in self._kette()}
        fehlen = [
            (type(w).__name__, w.objectName(), w.accessibleName())
            for w in self.bank.findChildren(QWidget)
            if barrierefrei.ist_fokussierbar(w) and w.isVisibleTo(self.bank)
            and id(w) not in kette
        ]
        self.assertEqual(fehlen, [])

    def test_statusfelder_per_tastatur_erreichbar(self):
        # Eigene Kopfzeile: im Hauptfenster oeffnen die Signale modale Dialoge.
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        from core.kopfzeile import Ausgabekopf
        kopf = Ausgabekopf()
        self.addCleanup(_entsorgen, kopf)
        kopf.show()
        for feld in (kopf.warteanzeige, kopf.such_effizienz):
            with self.subTest(feld=feld.objectName()):
                self.assertTrue(barrierefrei.ist_fokussierbar(feld))
                gemeldet = []
                feld.geklickt.connect(lambda: gemeldet.append(1))
                QTest.keyClick(feld, Qt.Key_Return)
                QTest.keyClick(feld, Qt.Key_Space)
                self.assertEqual(len(gemeldet), 2)

    def test_statusbeschreibung_aendert_sich_mit_dem_zustand(self):
        kopf = self.bank.ausgabekopf
        kopf.warteschlange_zeigen(3)
        vorher = kopf.warteanzeige.accessibleDescription()
        kopf.warteschlange_zeigen(0)
        nachher = kopf.warteanzeige.accessibleDescription()
        self.assertNotEqual(vorher, nachher)

    # -- Verlauf ------------------------------------------------------------

    def _verlauf_leeren(self):
        self.bank.verlauf.clear()
        self.bank._bauer_kontext = {"bauer": "codex"}
        self.bank._letzter_anzeigebefehl = None

    def test_antwortquelle_ohne_aenderung_des_kopiertexts(self):
        self._verlauf_leeren()
        self.bank._absatz_schreiben("Mach das", "auftrag")
        self.bank._absatz_schreiben("Erster Satz", "antwort")
        self.bank._absatz_schreiben("Zweiter Satz", "antwort")
        zeilen = [b.strip() for b in self.bank.verlauf.toPlainText().split("\n") if b.strip()]
        self.assertEqual(" ".join(zeilen[0].split()), "▶ Auftrag: Mach das")
        self.assertEqual(zeilen[1], "Erster Satz")
        self.assertEqual(zeilen[2], "Zweiter Satz")
        self.assertEqual(self.bank.verlauf.accessibleDescription(), "Letzte Antwort von Codex")

    def test_lesecursor_und_auswahl_springen_nicht(self):
        self._verlauf_leeren()
        for nummer in range(30):
            self.bank._absatz_schreiben(f"Absatz {nummer}", "antwort")
        verlauf = self.bank.verlauf
        verlauf.setFocus()
        self.app.processEvents()
        if not verlauf.hasFocus():
            self.skipTest("Offscreen-Plattform gibt dem Verlauf keinen Fokus")
        cursor = verlauf.textCursor()
        cursor.setPosition(5)
        cursor.setPosition(12, QTextCursor.KeepAnchor)
        verlauf.setTextCursor(cursor)
        leiste = verlauf.verticalScrollBar()
        leiste.setValue(0)
        vorher = (cursor.anchor(), cursor.position(), leiste.value())
        self.bank._absatz_schreiben("Neuer Absatz", "antwort")
        neu = verlauf.textCursor()
        self.assertEqual((neu.anchor(), neu.position(), leiste.value()), vorher)

    def test_folgt_nur_bei_fokus_in_der_eingabe(self):
        self._verlauf_leeren()
        for nummer in range(40):
            self.bank._absatz_schreiben(f"Absatz {nummer}", "antwort")
        leiste = self.bank.verlauf.verticalScrollBar()
        self.bank.eingabe.setFocus()
        self.app.processEvents()
        if not self.bank.eingabe.hasFocus():
            self.skipTest("Offscreen-Plattform gibt dem Eingabefeld keinen Fokus")
        leiste.setValue(0)
        self.bank._absatz_schreiben("Noch einer", "antwort")
        self.assertEqual(leiste.value(), leiste.maximum())


# ---------------------------------------------------------------------------
if __name__ == "__main__":
    unittest.main()
