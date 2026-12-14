"""Tests zur Barrierefreiheit: Namen, Tab-Reihenfolge, Verlauf, Reiterleiste
und die Wahl der Sprachausgabe neben NVDA oder Orca.

Aufruf: python -m unittest core.test_barrierefreiheit -v
Kein Ton, kein Netz, kein echter Screenreader: alles per Monkeypatch.
"""

import os
import queue
import sys
import threading
import unittest
from contextlib import contextmanager
from types import SimpleNamespace
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtGui import QTextCursor
from PySide6.QtWidgets import (
    QAbstractButton, QApplication, QMainWindow, QPlainTextEdit, QTextEdit, QWidget,
)

try:
    from . import barrierefrei, fenster, sprache
    from .einstellungen import EinstellungenFenster
except ImportError:
    import barrierefrei
    import fenster
    import sprache
    from einstellungen import EinstellungenFenster


def _fenster_bauen():
    """Nur die Oberflaeche, ohne Dienste (wie test_fenster_schalter)."""
    bank = fenster.Werkbank.__new__(fenster.Werkbank)
    QMainWindow.__init__(bank)
    bank._schrift_ausgang = []
    bank.sprecher = mock.Mock()
    bank._bericht_nachlegen = mock.Mock()
    bank._verlauf_waechst = False
    bank._aufbauen()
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
        cls.bank.hide()
        cls.bank.deleteLater()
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
        self.addCleanup(kopf.deleteLater)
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
        self.bank._letzter_sprecher = ""
        self.bank._letzter_anzeigebefehl = None

    def test_sprecher_vorsaetze(self):
        self._verlauf_leeren()
        self.bank._absatz_schreiben("Mach das", "auftrag")
        self.bank._absatz_schreiben("Erster Satz", "antwort")
        self.bank._absatz_schreiben("Zweiter Satz", "antwort")
        zeilen = [b.strip() for b in self.bank.verlauf.toPlainText().split("\n") if b.strip()]
        self.assertEqual(zeilen[0], "Du: Mach das")
        self.assertEqual(zeilen[1], "Claude: Erster Satz")
        self.assertEqual(zeilen[2], "Zweiter Satz")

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


class ReiterleisteTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_reiter_x_von_y_und_ausgewaehlt(self):
        with mock.patch("core.einstellungen.stil_verzoegert", mock.Mock(), create=True):
            dialog = EinstellungenFenster(
                None, mock.Mock(stufe=1, weg="edge", stimme="x", tempo=0, modus="automatisch"),
                lambda: {}, lambda werte: True)
        self.addCleanup(dialog.deleteLater)
        leiste = dialog.reiter.tabBar()
        anzahl = dialog.reiter.count()
        self.assertEqual(anzahl, 10)
        leiste.stelle_setzen(2)
        self.assertEqual(leiste.accessibleName(), f"Reiter: Leitstand, 3 von {anzahl}, ausgewählt")
        knoepfe = leiste._knoepfe
        self.assertIn("Reiter 3 von 10, ausgewählt", knoepfe[2].accessibleName())
        self.assertIn("Reiter 1 von 10, nicht ausgewählt", knoepfe[0].accessibleName())

    def test_modus_auswahl_und_beschriftung(self):
        sprecher = mock.Mock(stufe=1, weg="edge", stimme="x", tempo=0, modus="immer")
        dialog = EinstellungenFenster(None, sprecher, lambda: {}, lambda werte: True)
        self.addCleanup(dialog.deleteLater)
        wahl = dialog.modus_wahl
        self.assertEqual(wahl.accessibleName(), "Eigene Sprachausgabe")
        self.assertEqual([wahl.itemData(i) for i in range(wahl.count())],
                         ["automatisch", "immer", "aus"])
        self.assertEqual(wahl.currentData(), "immer")
        wahl.setCurrentIndex(2)
        sprecher.modus_setzen.assert_called_with("aus")

    def test_escape_schliesst_den_dialog(self):
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        dialog = EinstellungenFenster(
            None, mock.Mock(stufe=1, weg="edge", stimme="x", tempo=0, modus="automatisch"),
            lambda: {}, lambda werte: True)
        self.addCleanup(dialog.deleteLater)
        dialog.show()
        self.app.processEvents()
        QTest.keyClick(dialog, Qt.Key_Escape)
        self.app.processEvents()
        self.assertFalse(dialog.isVisible())


# ---------------------------------------------------------------------------
# Sprachausgabe neben dem Screenreader
# ---------------------------------------------------------------------------

def _sprecher(modus: str, nvda: bool, orca: bool):
    """Ein Sprecher ohne Faeden und Ton, nur die Entscheidung und die Schlange."""
    s = sprache.Sprecher.__new__(sprache.Sprecher)
    s.sprechen_an = True
    s.modus = modus
    s.stufe = sprache.STUFE_STANDARD
    s.weg = "edge"
    s._nvda = None
    s._sr_stand = (0.0, False, False)
    s.ansage_hook = None
    s._generation_sperre = threading.Lock()
    s._sprech_generation = 0
    s._letzter_satz = ""
    s._letzter_satz_zeit = 0.0
    s._letzter_weg = ""
    s._aktuell_sprechend = False
    s._sprech_schlange = queue.Queue()
    s._abspieler = mock.Mock()
    s._nvda_laeuft = nvda
    s._orca_laeuft = orca
    return s


@contextmanager
def _erkennung(nvda: bool, orca: bool):
    with mock.patch.object(sprache, "nvda_laeuft", lambda dll=None: nvda), \
            mock.patch.object(sprache, "orca_laeuft", lambda: orca):
        yield


class SprachausgabeWahlTest(unittest.TestCase):
    def test_reine_entscheidung_tabelle(self):
        e = sprache.ausgabe_entscheiden
        # aus: nie
        for nvda, orca in ((0, 0), (1, 0), (0, 1)):
            self.assertEqual(e("aus", "fehler", bool(nvda), bool(orca)), "stumm")
        # immer: immer eigener Weg, auch neben Screenreader und fuer Fokusarten
        for nvda, orca in ((0, 0), (1, 0), (0, 1)):
            self.assertEqual(e("immer", "fehler", bool(nvda), bool(orca)), "eigen")
            self.assertEqual(e("immer", "beruehrt", bool(nvda), bool(orca)), "eigen")
        # automatisch ohne Screenreader: eigener Weg
        self.assertEqual(e("automatisch", "fertig", False, False), "eigen")
        # automatisch mit NVDA: Meldungen ueber den Controller, Fokusarten stumm
        self.assertEqual(e("automatisch", "fertig", True, False), "nvda")
        self.assertEqual(e("automatisch", "fehler", True, False), "nvda")
        self.assertEqual(e("automatisch", "beruehrt", True, False), "stumm")
        self.assertEqual(e("automatisch", "meldung", True, False), "stumm")
        # automatisch mit Orca
        self.assertEqual(e("automatisch", "fertig", False, True), "orca")
        self.assertEqual(e("automatisch", "beruehrt", False, True), "stumm")
        # unbekannter Modus gilt als automatisch
        self.assertEqual(e("quatsch", "fertig", True, False), "nvda")

    def test_modus_pruefen(self):
        self.assertEqual(sprache.modus_pruefen("immer"), "immer")
        self.assertEqual(sprache.modus_pruefen(None), "automatisch")
        self.assertEqual(sprache.modus_pruefen("xyz"), "automatisch")

    def test_sprich_je_modus_und_screenreader(self):
        # (modus, nvda, orca, erwartetes Ziel oder None = nichts eingereiht)
        faelle = [
            ("automatisch", False, False, "eigen"),
            ("automatisch", True, False, "nvda"),
            ("automatisch", False, True, "orca"),
            ("immer", True, False, "eigen"),
            ("immer", False, True, "eigen"),
            ("aus", False, False, None),
            ("aus", True, False, None),
        ]
        for modus, nvda, orca, ziel in faelle:
            with self.subTest(modus=modus, nvda=nvda, orca=orca), _erkennung(nvda, orca):
                s = _sprecher(modus, nvda, orca)
                s.sprich("Auftrag fertig.", art="fertig")
                if ziel is None:
                    self.assertTrue(s._sprech_schlange.empty())
                else:
                    self.assertEqual(s._sprech_schlange.get_nowait()[2], ziel)

    def test_fokusart_wird_neben_screenreader_nie_gesprochen(self):
        # "beruehrt" ist ohnehin durch ERLAUBTE_ARTEN gesperrt; hier zaehlt, dass
        # auch eine freigegebene Fokusart neben dem Screenreader schweigt.
        with _erkennung(True, False), \
                mock.patch.object(sprache, "ERLAUBTE_ARTEN", sprache.ERLAUBTE_ARTEN | {"beruehrt"}):
            s = _sprecher("automatisch", True, False)
            s.stufe = sprache.STUFE_BERUEHRT
            s.sprich("Eingabe", art="beruehrt")
            self.assertTrue(s._sprech_schlange.empty())
        with _erkennung(False, False), \
                mock.patch.object(sprache, "ERLAUBTE_ARTEN", sprache.ERLAUBTE_ARTEN | {"beruehrt"}):
            s = _sprecher("automatisch", False, False)
            s.stufe = sprache.STUFE_BERUEHRT
            s.sprich("Eingabe", art="beruehrt")
            self.assertEqual(s._sprech_schlange.get_nowait()[2], "eigen")

    def test_erkennung_ist_kurz_zwischengespeichert(self):
        zaehler = []
        def nvda(dll=None):
            zaehler.append(1)
            return True
        with mock.patch.object(sprache, "nvda_laeuft", nvda), \
                mock.patch.object(sprache, "orca_laeuft", lambda: False):
            s = _sprecher("automatisch", True, False)
            s.screenreader_stand()
            s.screenreader_stand()
            self.assertEqual(len(zaehler), 1)

    def test_erkennung_darf_nie_eine_ausnahme_werfen(self):
        def kaputt(*_):
            raise RuntimeError("kaputt")
        with mock.patch.object(sprache, "nvda_laeuft", kaputt):
            s = _sprecher("automatisch", False, False)
            self.assertEqual(s.screenreader_stand(), (False, False))
            self.assertEqual(s.ausgabe_ziel("fertig"), "eigen")

    # -- Windows-Zweig per Monkeypatch --------------------------------------

    def test_windows_nvda_ueber_controller(self):
        dll = mock.Mock()
        dll.nvdaController_testIfRunning.return_value = 0
        with mock.patch.object(sys, "platform", "win32"):
            self.assertTrue(sprache.nvda_laeuft(dll))
            self.assertFalse(sprache.orca_laeuft())

    def test_windows_nvda_ueber_prozessliste(self):
        dll = mock.Mock()
        dll.nvdaController_testIfRunning.return_value = 1
        ausgabe = SimpleNamespace(stdout='"System","4"\n"nvda.exe","1234"\n')
        with mock.patch.object(sys, "platform", "win32"), \
                mock.patch.object(sprache.subprocess, "run", return_value=ausgabe):
            self.assertTrue(sprache.nvda_laeuft(dll))
        leer = SimpleNamespace(stdout='"System","4"\n"explorer.exe","8"\n')
        with mock.patch.object(sys, "platform", "win32"), \
                mock.patch.object(sprache.subprocess, "run", return_value=leer):
            self.assertFalse(sprache.nvda_laeuft(None))

    def test_windows_prozessliste_fehler_gilt_als_nicht_laufend(self):
        with mock.patch.object(sys, "platform", "win32"), \
                mock.patch.object(sprache.subprocess, "run", side_effect=OSError("weg")):
            self.assertFalse(sprache.nvda_laeuft(None))

    def test_linux_kennt_kein_nvda_und_windows_kein_orca(self):
        with mock.patch.object(sys, "platform", "linux"), \
                mock.patch.object(sprache, "_prozess_laeuft", return_value=True):
            self.assertFalse(sprache.nvda_laeuft(None))
            self.assertTrue(sprache.orca_laeuft())
        with mock.patch.object(sys, "platform", "win32"), \
                mock.patch.object(sprache, "_prozess_laeuft", return_value=True):
            self.assertFalse(sprache.orca_laeuft())

    def test_windows_sprechen_ueber_nvda_controller_statt_sapi(self):
        s = _sprecher("automatisch", True, False)
        s._nvda = mock.Mock()
        s._sapi_sprechen = mock.Mock()
        with mock.patch.object(sys, "platform", "win32"):
            s._sprich_jetzt(0, "Auftrag fertig.", "nvda")
        s._nvda.nvdaController_speakText.assert_called_once_with("Auftrag fertig.")
        s._sapi_sprechen.assert_not_called()

    def test_windows_ohne_controller_faellt_auf_sapi_zurueck(self):
        s = _sprecher("automatisch", True, False)
        s.weg = "sapi"
        s._nvda = None
        s._nvda_laden = mock.Mock(return_value=None)
        s._sapi_sprechen = mock.Mock()
        with mock.patch.object(sys, "platform", "win32"):
            s._sprich_jetzt(0, "Auftrag fertig.", "nvda")
        s._sapi_sprechen.assert_called_once()

    def test_orca_ansage_ueber_hook_sonst_eigene_stimme(self):
        s = _sprecher("automatisch", False, True)
        s.ansage_hook = mock.Mock()
        s._sprich_jetzt(0, "Auftrag fertig.", "orca")
        s.ansage_hook.assert_called_once_with("Auftrag fertig.")

        s = _sprecher("automatisch", False, True)
        s.ansage_hook = mock.Mock(side_effect=RuntimeError("kein Bus"))
        s.weg = "stumm"
        with mock.patch.object(sprache.shutil, "which", return_value=None):
            s._sprich_jetzt(0, "Auftrag fertig.", "orca")  # darf nicht werfen
        s.ansage_hook.assert_called_once()


class KontrastTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        QApplication.instance() or QApplication([])

    def test_verhaeltnis(self):
        self.assertAlmostEqual(barrierefrei.kontrast("#ffffff", "#000000"), 21.0, places=1)
        self.assertAlmostEqual(barrierefrei.kontrast("#777777", "#777777"), 1.0, places=2)

    def test_fokusrahmen_und_grundtext(self):
        self.assertGreaterEqual(
            barrierefrei.kontrast("#ffcc33", "#101216"), barrierefrei.KONTRAST_BEDIENELEMENT)
        self.assertGreaterEqual(
            barrierefrei.kontrast("#ffcc33", "#0b0d10"), barrierefrei.KONTRAST_BEDIENELEMENT)
        self.assertGreaterEqual(
            barrierefrei.kontrast("#f2f4f8", "#101216"), barrierefrei.KONTRAST_TEXT)
        self.assertGreaterEqual(
            barrierefrei.kontrast("#101216", "#ffcc33"), barrierefrei.KONTRAST_TEXT)


if __name__ == "__main__":
    unittest.main()
