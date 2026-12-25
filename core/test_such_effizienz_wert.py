"""Such-Effizienz: Wert bei vorhandenen Zählerdaten, klarer Text ohne Daten."""
import logging
from unittest.mock import patch

from core import grundlagen, kopfzeile

log = logging.getLogger(__name__)


def test_grundwert_standard_wenn_er_in_den_einstellungen_fehlt():
    with patch.object(grundlagen, "einstellungen_lesen",
                      return_value={"suche_gespart": {"verlauf": [3, 4, 5, 6, 4]}}):
        assert grundlagen.suche_grundwert_lesen() == grundlagen.SUCHE_GRUNDWERT_STANDARD
        text, _ = kopfzeile.such_effizienz_feldtext(grundlagen.such_effizienz_details())
    assert text.startswith("Effizienz ") and "%" in text


def test_ohne_zaehlerdaten_klarer_text():
    with patch.object(grundlagen, "einstellungen_lesen", return_value={}):
        text, satz = kopfzeile.such_effizienz_feldtext(grundlagen.such_effizienz_details())
    assert text == "Effizienz –" and "noch nicht bekannt" in satz
