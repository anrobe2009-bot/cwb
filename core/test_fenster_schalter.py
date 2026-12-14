"""Prüft die Schalter im echten Fensteraufbau ohne Hintergrunddienste."""

from itertools import combinations
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from PySide6.QtWidgets import QApplication, QMainWindow

from core import fenster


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
