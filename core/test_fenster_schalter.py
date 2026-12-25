"""Prüft die Schalter im echten Fensteraufbau ohne Hintergrunddienste."""

import shutil
import sys
from itertools import combinations
from pathlib import Path
from signal import SIGTERM
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from PySide6.QtWidgets import QApplication, QMainWindow

from core import fenster
from core.test_hintergrund_abschluss import PID, prozess, umgebung


@pytest.fixture
def werkbank(monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication([])
    # Die Brücke ist ab Werk EIN; der Test geht vom ausgeschalteten Chip aus.
    werte = {"bruecke_aktiv": False}
    monkeypatch.setattr(fenster, "einstellungen_lesen", werte.copy)
    monkeypatch.setattr(fenster, "einstellungen_schreiben", werte.update)
    monkeypatch.setattr(fenster.leitstand, "einstellungen_lesen", werte.copy)
    monkeypatch.setattr(fenster.leitstand, "wirksamer_anbieter",
                        lambda: SimpleNamespace(api_schluessel=None))
    monkeypatch.setattr(fenster, "stil_verzoegert", Mock())
    # Ausschalten fragt zurück; hier ausdrücklich mit Ja beantwortet, und die
    # Zähl-Abfrage bei "aus" läuft nicht gegen einen echten Server.
    monkeypatch.setattr(fenster.Werkbank, "_bruecke_ausschalten_fragen", lambda self: True)
    monkeypatch.setattr(fenster.Werkbank, "_bruecke_zaehlen_starten", lambda self: None)

    # Nur die Oberfläche aufbauen. Der normale Start öffnet Dienste und Projekte.
    bank = fenster.Werkbank.__new__(fenster.Werkbank)
    QMainWindow.__init__(bank)
    bank._schrift_ausgang = []
    bank.sprecher = Mock()
    bank._bericht_nachlegen = Mock()
    bank._bruecke_starten = Mock()
    bank._bruecke_stoppen = Mock()
    bank._bruecke_umschalten = Mock(wraps=bank._bruecke_umschalten)
    bank._leitstand_umschalten = Mock(wraps=bank._leitstand_umschalten)
    bank._aufbauen()
    bank._vormerkung_zeigen(False)
    yield bank, app
    bank.hide()
    bank.deleteLater()


@pytest.mark.parametrize(("name", "kennung", "andere_kennung"), [
    ("Brücke", "bruecke", "leitstand"),
    ("Leitstand", "leitstand", "bruecke"),
])
def test_chip_schaltet_den_richtigen_zustand_um(werkbank, name, kennung, andere_kennung):
    bank, _ = werkbank
    chip = getattr(bank.ausgabekopf, f"{kennung}_anzeige")
    methode = getattr(bank, f"_{kennung}_umschalten")
    andere_methode = getattr(bank, f"_{andere_kennung}_umschalten")

    assert chip.text() == f"{name}: aus"
    chip.click()
    methode.assert_called_once_with()
    assert chip.text() == f"{name}: an"
    chip.click()
    assert methode.call_count == 2
    assert chip.text() == f"{name}: aus"
    andere_methode.assert_not_called()


def test_kachel_eintraege_behalten_beschriftungen_und_reihenfolge(werkbank):
    bank, _ = werkbank
    assert [eintrag[1] for eintrag in bank._kachel_eintraege()] == [
        "Not-Aus",
        "Ansage abbrechen",
        "Letzte Antwort",
        "Lesen und Schreiben",
        "Trotzdem hier ausführen",
        "Bericht-Text kopieren",
        "Bericht-Datei kopieren",
        "Berichtordner öffnen",
        "Warteschlange leeren",
        "Neu starten",
        "Projekt wechseln",
        "Einstellungen",
    ]


@pytest.mark.parametrize("breite", [480, 700, 1000])
def test_sechs_sichtbare_kacheln_passen_ins_layout(werkbank, breite):
    bank, app = werkbank
    bank.resize(breite, 600)
    bank.show()
    app.processEvents()

    reihe = bank.kacheln
    rechtecke = [kachel.geometry() for kachel in reihe.kacheln if kachel.isVisible()]
    assert len(rechtecke) == 6
    assert all(reihe.rect().contains(rechteck) for rechteck in rechtecke)
    assert all(not links.intersects(rechts) for links, rechts in combinations(rechtecke, 2))


@pytest.mark.skipif(sys.platform != "linux", reason="Linux-Prozessgruppen")
@pytest.mark.parametrize("code, wird_beendet", [(0, False), (1, False), (0, True), (1, True)])
def test_fertigbericht_mit_restprozess(umgebung, tmp_path, monkeypatch, werkbank, code, wird_beendet):
    import threading

    from PySide6.QtCore import QTimer
    from PySide6.QtGui import QPalette
    from PySide6.QtWidgets import QListWidget

    from core import fenster

    proc, _, register, signale = umgebung
    lauf = register.beginnen(5502)
    rest = prozess(proc, lauf, "bash")
    if wird_beendet:
        signale.side_effect = lambda gruppe, sig: shutil.rmtree(rest)
    else:
        # Ein fremdes Gruppenmitglied macht die Gruppe absichtlich unsignalisierbar.
        prozess(proc, None, "fremd", pid=PID + 1, gruppe=PID)
    monkeypatch.setattr(fenster, "REGISTER", register)
    bank, app = werkbank
    monkeypatch.setattr(fenster._leser, "jetzt_lesen", Mock())
    meldung = Mock()
    monkeypatch.setattr(fenster, "_fertigmeldung_starten", meldung)
    bank._bauer_kontext = {"bauer": "codex", "block_nummer": 5502}
    bank._bauer_faden = None
    bank._letzter_zustand = ""
    bank._auftrags_beginn = None
    bank._schliesst = False
    for name in ("_auftrag_lauf_beenden", "_auftrags_uhr", "_bericht_datei_speichern",
                 "_verlauf_anhaengen", "_naechsten_starten", "_statusleiste_aktualisieren"):
        setattr(bank, name, Mock())
    bank.balken.setStyleSheet(
        Path(fenster.__file__).resolve().parents[1].joinpath("stil.qss").read_text(encoding="utf-8")
    )
    bank.show()
    stand_vor_abschluss = bank._hintergrund.abfragen()
    assert stand_vor_abschluss.zeilen[0].farbe == "gelb"
    ergebnis = fenster.bauer_lauf(
        "codex", tmp_path, "Auftrag", threading.Event(), verfuegbar=lambda: ["codex"],
        ausfuehren=lambda *_: fenster.bauer_extern.Ergebnis("**FERTIG**", code),
        netz_klasse=Mock(), auftragsnummer=5502, hintergrundlauf=lauf,
    )
    fenster.Werkbank._bauer_fertig.__wrapped__(bank, ergebnis)
    bank._hintergrund_anzeigen(bank._hintergrund.abfragen())
    app.processEvents()
    if wird_beendet:
        hinweis = ("Hinweis: CWB hat 1 Hintergrundprozess(e) am Auftragsende beendet.\n"
                   "- bash (bash)")
        assert bank._letzter_bericht.count(hinweis) == 1
        assert meldung.call_args.args[3] == ("FEHLER" if code else "fertig mit Hinweis")
        assert bank.balken.property("zustand") == ("fehler" if code else "fertig")
        signale.assert_called_once_with(PID, SIGTERM)
        return
    assert bank.hintergrundanzeige.text() == "⌛ Hintergrund: 1"
    assert bank.hintergrundanzeige.palette().color(QPalette.Button).name() == "#3a2b17"
    if code == 0:
        # Auch eine Aufnahme von vor dem Abschluss muss beim Anzeigen umschalten.
        bank._hintergrund_anzeigen(stand_vor_abschluss)
        bank._hintergrund_abfrage = None
        bank._sanduhr_aktualisieren()
        assert bank.balken.property("zustand") == "fertig"
        assert bank.balken.palette().color(QPalette.Window).name() == "#ffffff"
        assert bank._hintergrund_stand.zeilen[0].farbe == "hinweis"
        assert "Hintergrundprozesse noch offen" not in bank._letzter_bericht
        assert "Hintergrundprozess(e) am Auftragsende beendet" not in bank._letzter_bericht
        assert "FEHLER" not in bank._letzter_bericht
        assert meldung.call_args.args[3:5] == ("fertig", bank._letzter_bericht)
        assert any("Auftrag 5502 fertig" in aufruf.args[0]
                   for aufruf in bank._verlauf_anhaengen.call_args_list)
        details = []

        def dialog_lesen():
            dialog = app.activeModalWidget()
            liste = dialog.findChild(QListWidget)
            details.append(liste.item(0).text())
            dialog.accept()

        QTimer.singleShot(0, dialog_lesen)
        bank.hintergrundanzeige.click()
        assert details[0].startswith("⚠  Auftrag 5502 · bash")
        assert details[0].endswith("· Hinweis")
        shutil.rmtree(rest)
        QTimer.singleShot(0, dialog_lesen)
        bank.hintergrundanzeige.click()
        assert details[1] == "Keine Hintergrundprozesse."
        assert bank.hintergrundanzeige.text() == "⌛ Hintergrund: 0"
        # Ohne neue Aufnahme und ohne Klick verschwindet derselbe veraltete Stand.
        bank._hintergrund_anzeigen(stand_vor_abschluss)
        bank._sanduhr_aktualisieren()
        assert bank.hintergrundanzeige.text() == "⌛ Hintergrund: 0"
    else:
        assert bank.balken.property("zustand") == "fehler"
        assert bank.balken.palette().color(QPalette.Window).name() == "#ff2d2d"
        assert meldung.call_args.args[3] == "FEHLER"
    signale.assert_not_called()
