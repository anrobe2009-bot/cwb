"""Optionalen Code-Index ohne SDK, Heimordner oder echte Prozesse prüfen."""

import ast
import logging
from pathlib import Path
import subprocess
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

log = logging.getLogger("cwb.test_code_index_optional")


class OptionalerCodeIndexTests(unittest.TestCase):
    def setUp(self):
        quelle = Path(__file__).with_name("sitzung.py").read_text(encoding="utf-8")
        baum = ast.parse(quelle)
        klasse = next(k for k in baum.body if isinstance(k, ast.ClassDef) and k.name == "Sitzung")
        methoden = [k for k in klasse.body if isinstance(k, ast.FunctionDef)
                    and k.name in {"_code_index_anstossen", "_code_index_warten"}]
        self.suchen = Mock(return_value=object())
        self.starten = Mock()
        self.faden = Mock()
        self.cli = Mock()
        self.cli.is_file.return_value = True
        self.indexordner = Mock()
        self.indexordner.__truediv__ = Mock(return_value=self.cli)
        self.raum = {
            "importlib": SimpleNamespace(util=SimpleNamespace(find_spec=self.suchen)),
            "_code_index_fehlend_gemeldet": False,
            "log": logging.getLogger("cwb.sitzung"),
            "INDEX_ORDNER": self.indexordner,
            "CODE_INDEX_ZEITLIMIT": 1800,
            "subprocess": SimpleNamespace(Popen=self.starten, PIPE=subprocess.PIPE,
                                          TimeoutExpired=subprocess.TimeoutExpired,
                                          CREATE_NO_WINDOW=0x08000000),
            "sys": SimpleNamespace(platform="linux", executable="python"),
            "threading": SimpleNamespace(Thread=self.faden),
            "Zustand": SimpleNamespace(DENKT="denkt", FERTIG="fertig", FEHLER="fehler"),
        }
        exec(compile(ast.Module(body=methoden, type_ignores=[]), "sitzung.py", "exec"), self.raum)
        self.objekt = SimpleNamespace(
            wache=SimpleNamespace(projekt=SimpleNamespace(pfad=Path("projekt"), name="Projekt")),
            _melde=Mock(), _code_index_warten=Mock(),
        )

    def anstossen(self):
        self.raum["_code_index_anstossen"](self.objekt)

    def test_ohne_chromadb_kein_start_keine_ansage_nur_ein_info(self):
        self.suchen.return_value = None
        with self.assertLogs("cwb.sitzung", level="INFO") as ausgabe:
            self.anstossen()
            self.objekt._melde.assert_not_called()
            self.objekt = SimpleNamespace(_melde=Mock())
            self.anstossen()
        self.assertEqual(ausgabe.output, [
            "INFO:cwb.sitzung:Code-Index übersprungen: chromadb nicht installiert"])
        self.starten.assert_not_called()
        self.faden.assert_not_called()
        self.indexordner.__truediv__.assert_not_called()
        self.objekt._melde.assert_not_called()
        self.assertEqual(self.suchen.call_args.args, ("chromadb",))

    def test_ohne_chromadb_auch_leeres_oder_none_projekt_still(self):
        self.suchen.return_value = None
        for projekt in (None, ""):
            with self.subTest(projekt=projekt):
                self.objekt.wache.projekt = projekt
                self.anstossen()
        self.starten.assert_not_called()
        self.objekt._melde.assert_not_called()

    def test_mit_chromadb_start_und_ansage(self):
        self.anstossen()
        self.starten.assert_called_once()
        self.assertEqual(self.starten.call_args.args[0], ["python", str(self.cli), "projekt"])
        self.objekt._melde.assert_called_once_with("denkt", "Indiziere Projekt fuer die Codesuche …")
        self.faden.assert_called_once_with(target=self.objekt._code_index_warten,
                                          args=(self.starten.return_value, "Projekt"), daemon=True)
        self.faden.return_value.start.assert_called_once()

    def test_fehlende_cli_startet_nicht(self):
        self.cli.is_file.return_value = False
        self.anstossen()
        self.starten.assert_not_called()
        self.objekt._melde.assert_not_called()

    def test_nicht_erreichbarer_prozess_wird_wie_bisher_geloggt(self):
        self.starten.side_effect = OSError("nicht erreichbar")
        with self.assertLogs("cwb.sitzung", level="WARNING") as ausgabe:
            self.anstossen()
        self.assertIn("nicht erreichbar", ausgabe.output[0])
        self.objekt._melde.assert_not_called()
        self.faden.assert_not_called()

    def test_prozessfehler_mit_chromadb_bleibt_hoerbar(self):
        prozess = Mock(returncode=1)
        prozess.communicate.return_value = (None, "Gegenstelle nicht erreichbar")
        with self.assertLogs("cwb.sitzung", level="WARNING"):
            self.raum["_code_index_warten"](self.objekt, prozess, "Projekt")
        self.objekt._melde.assert_called_once_with("fehler", "Indizieren von Projekt fehlgeschlagen.")

    def test_leere_oder_none_erfolgsausgabe_bleibt_erfolgreich(self):
        for ausgabe in (None, ""):
            with self.subTest(ausgabe=ausgabe):
                self.objekt._melde.reset_mock()
                prozess = Mock(returncode=0)
                prozess.communicate.return_value = (ausgabe, None)
                self.raum["_code_index_warten"](self.objekt, prozess, "Projekt")
                self.objekt._melde.assert_called_once_with("fertig", "Index aktuell: Projekt")


if __name__ == "__main__":
    ergebnis = unittest.main(exit=False).result
    if ergebnis.wasSuccessful():
        print(f"OK, alle {ergebnis.testsRun} Tests grün in 1 Modulen")
    raise SystemExit(0 if ergebnis.wasSuccessful() else 1)
