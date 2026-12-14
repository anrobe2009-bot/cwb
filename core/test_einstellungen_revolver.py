"""Tests fuer die Revolver-Gruppe in F12 (Reihenfolge, An/Aus, Sprachausgabe).

Offscreen, ohne echte Einstellungsdatei und ohne Netz."""

import logging
from unittest.mock import Mock

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from core import einstellungen, pfade

log = logging.getLogger("cwb.test_einstellungen_revolver")


@pytest.fixture(autouse=True)
def stimmen_und_schluessel_attrappen(monkeypatch):
    monkeypatch.setattr(einstellungen.StimmenLader, "starten", lambda self: None)
    monkeypatch.setattr(einstellungen.schluesselmodul, "status", lambda: "Schlüssel fehlt")


@pytest.fixture
def fenster(monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication([])
    speicher = {}
    sprecher = Mock(tempo=0)
    dialog = einstellungen.EinstellungenFenster(
        None, sprecher, lambda: dict(speicher), lambda w: speicher.update(w))
    yield dialog, speicher, sprecher
    dialog.close()
    app.processEvents()


def _namen(dialog):
    return [dialog.revolver_liste.item(i).text()
            for i in range(dialog.revolver_liste.count())]


def test_liste_zeigt_standardreihenfolge(fenster):
    dialog, _speicher, _sprecher = fenster
    assert _namen(dialog) == ["Codex", "Claude", "Kimi", "MiniMax", "DeepSeek"]
    assert all(dialog.revolver_liste.item(i).checkState() == Qt.Checked
               for i in range(5))


def test_verschieben_sichert_und_sagt_an(fenster):
    dialog, speicher, sprecher = fenster
    dialog.revolver_liste.setCurrentRow(1)
    dialog.revolver_hoch.click()
    assert _namen(dialog)[:2] == ["Claude", "Codex"]
    assert speicher["revolver_reihenfolge"][:2] == ["Claude", "Codex"]
    sprecher.sprich.assert_called_with("Claude: Platz 1 von 5.")


def test_ganz_oben_und_unten_bleiben_stehen(fenster):
    dialog, speicher, sprecher = fenster
    dialog.revolver_liste.setCurrentRow(0)
    dialog.revolver_hoch.click()
    sprecher.sprich.assert_called_with("Ganz oben.")
    dialog.revolver_liste.setCurrentRow(4)
    dialog.revolver_runter.click()
    sprecher.sprich.assert_called_with("Ganz unten.")
    assert "revolver_reihenfolge" not in speicher


def test_ausschalten_sichert_und_sagt_an(fenster):
    dialog, speicher, sprecher = fenster
    dialog.revolver_liste.setCurrentRow(2)
    dialog.revolver_an_aus.click()
    assert speicher["revolver_aus"] == ["Kimi"]
    sprecher.sprich.assert_called_with("Kimi: aus.")
    dialog.revolver_an_aus.click()
    assert speicher["revolver_aus"] == []
    sprecher.sprich.assert_called_with("Kimi: an.")


def test_gespeicherte_reihenfolge_wird_angezeigt(monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    QApplication.instance() or QApplication([])
    speicher = {"revolver_reihenfolge": ["DeepSeek", "Claude"], "revolver_aus": ["Codex"]}
    dialog = einstellungen.EinstellungenFenster(
        None, Mock(tempo=0), lambda: dict(speicher), lambda w: speicher.update(w))
    assert _namen(dialog) == ["DeepSeek", "Claude", "Codex", "Kimi", "MiniMax"]
    assert dialog.revolver_liste.item(2).checkState() == Qt.Unchecked
    dialog.close()


def test_schalter_ausweichen_extern(fenster):
    dialog, speicher, _sprecher = fenster
    assert dialog.kontingent_ausweichen_extern.isChecked()
    dialog.kontingent_ausweichen_extern.setChecked(False)
    assert speicher["kontingent_ausweichen_extern"] is False


def test_minimax_und_deepseek_werden_in_datei_gespeichert(monkeypatch, fenster, tmp_path):
    dialog, _, _ = fenster
    monkeypatch.setattr(pfade, "EINSTELLUNGEN_DATEI", tmp_path / "einstellungen.json")
    monkeypatch.setattr(dialog, "_lesen", pfade.einstellungen_lesen)
    monkeypatch.setattr(dialog, "_schreiben", pfade.einstellungen_schreiben)
    for zeile in (3, 4):
        dialog.revolver_liste.setCurrentRow(zeile)
        dialog.revolver_an_aus.click()
    werte = pfade.einstellungen_lesen()
    assert werte["revolver_aus"] == ["MiniMax", "DeepSeek"]
    assert werte["revolver_reihenfolge"] == _namen(dialog)


def test_schreibfehler_stellt_schalter_zurueck(fenster, monkeypatch):
    dialog, speicher, sprecher = fenster
    monkeypatch.setattr(dialog, "_schreiben", lambda werte: False)
    dialog.revolver_an_aus.click()
    assert dialog.revolver_liste.currentItem().checkState() == Qt.Checked
    assert "revolver_aus" not in speicher
    sprecher.sprich.assert_called_with("Revolver-Einstellung konnte nicht gespeichert werden.")
