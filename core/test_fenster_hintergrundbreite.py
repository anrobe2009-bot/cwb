"""Prüft den Platz für Sanduhr und Zähler im echten Ausgabekopf."""

import pytest
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QStyle, QStyleOptionButton

from core import grundlagen, hintergrund, kopfzeile
from core.test_fenster_schalter import werkbank


@pytest.mark.parametrize("breite", [480, 550, 700])
@pytest.mark.parametrize("schriftgrad", [1.0, 1.4, 1.8])
@pytest.mark.parametrize("anzahl", [0, 9, 10, 99])
def test_hintergrundzahl_passt(werkbank, breite, schriftgrad, anzahl, request, monkeypatch):
    bank, app = werkbank
    ursprungsstil = app.styleSheet()
    request.addfinalizer(lambda: app.setStyleSheet(ursprungsstil))
    stil = grundlagen.STIL_DATEI.read_text(encoding="utf-8")
    app.setStyleSheet(grundlagen._stil_skaliert(stil, schriftgrad))
    bank.ausgabekopf.warteanzeige.setText("Warteschlange 3")
    monkeypatch.setattr(kopfzeile, "such_effizienz_details", lambda: {
        "grundwert": 1, "auftraege": kopfzeile.SUCHE_MINDEST_AUFTRAEGE,
        "gespart_zugriffe": 1,
    })
    bank.ausgabekopf.such_effizienz_zeigen(100)
    chip = bank.hintergrundanzeige
    beschriftung = f"Hintergrund: {anzahl}"
    bank._hintergrund_anzeigen(hintergrund.Anzeigestand(anzahl))
    assert chip.property("aktiv") == bool(anzahl)
    bank.resize(breite, 600)
    bank.show()
    QTest.qWait(20)

    option = QStyleOptionButton()
    chip.initStyleOption(option)
    inhalt = chip.style().subElementRect(QStyle.SE_PushButtonContents, option, chip)
    schrift = chip.fontMetrics()
    bedarf = schrift.horizontalAdvance(beschriftung) + schrift.height() + 4
    assert inhalt.width() >= bedarf, (
        f"Chip {chip.width()} px, sizeHint {chip.sizeHint().width()} px, "
        f"Schrift {chip.font().pointSizeF()} pt, Text {schrift.horizontalAdvance(beschriftung)} px, "
        f"Sanduhr {schrift.height()} px, Rand und Padding {chip.width() - inhalt.width()} px"
    )
    effizienz = bank.ausgabekopf.such_effizienz
    assert bank.width() == breite
    assert effizienz.text() == "Effizienz 100 %"
    assert effizienz.isVisible()
    assert bank.ausgabekopf.rect().contains(effizienz.geometry())
    assert effizienz.width() >= effizienz.sizeHint().width()
    assert not chip.geometry().intersects(effizienz.geometry())
