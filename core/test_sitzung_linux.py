"""Startwege isoliert vom SDK, Heimordner und echten Claude-Prozessen pruefen."""

import ast
import asyncio
import __future__
import json
import logging
import os
from pathlib import Path
import shutil
import subprocess
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from core import claude_zugang, auftragswerkzeuge, hintergrund, revolver

log = logging.getLogger("cwb.test_sitzung_linux")
linux = unittest.skipUnless(sys.platform.startswith("linux"), "Linux-Start")
windows = unittest.skipUnless(sys.platform == "win32", "Windows-Start")


def sitzung_laden():
    # Originaldefinitionen ausfuehren, ohne beim Import Datenumzug, Qt oder
    # Memory Hub zu starten. Kein Ersatzcode fuer die gepruefte Startlogik.
    quelle = Path(__file__).with_name("sitzung.py").read_text(encoding="utf-8")
    baum = ast.parse(quelle)
    funktionen = {"_unterdruecke_konsolenfenster", "_cli_startoptionen"}
    methoden = {"_einstellungen", "_code_index_anstossen", "_klient_verbinden", "verbinden", "schaerfen"}
    methoden.update({"_ausserhalb_freigegeben", "_werkzeug_hook", "_schwaerzen", "_antwortstrom"})
    knoten = []
    for knoten_original in baum.body:
        if isinstance(knoten_original, ast.FunctionDef) and knoten_original.name in funktionen:
            knoten.append(knoten_original)
        elif isinstance(knoten_original, ast.Expr) and isinstance(knoten_original.value, ast.Call):
            aufruf = knoten_original.value.func
            if isinstance(aufruf, ast.Name) and aufruf.id == "_unterdruecke_konsolenfenster":
                knoten.append(knoten_original)
        elif isinstance(knoten_original, ast.ClassDef) and knoten_original.name == "Sitzung":
            knoten_original.body = [
                methode for methode in knoten_original.body
                if isinstance(methode, (ast.FunctionDef, ast.AsyncFunctionDef))
                and methode.name in methoden
            ]
            knoten.append(knoten_original)
    popen = subprocess.Popen.__init__
    raum = {
        "claude_zugang": claude_zugang, "aw": auftragswerkzeuge, "json": json, "HookMatcher": Mock(),
        "asyncio": asyncio, "ZWISCHENSTAND_TAKT_SEKUNDEN": 0.001,
        "sys": sys, "os": os, "subprocess": subprocess, "shutil": shutil, "Path": Path,
        "log": log, "threading": SimpleNamespace(Thread=Mock()),
        "ClaudeAgentOptions": lambda **werte: SimpleNamespace(**werte),
        "ClaudeSDKClient": Mock(), "Fehlerstrom": Mock(),
        "PermissionResultDeny": Mock(), "freigaben_lesen": lambda: [],
        "_memory_hub_server": lambda: None, "SYSTEM_ZUSATZ": "",
        "HINTERGRUND_WERKZEUGE_GESPERRT": [], "NACHRICHT_MAX_BYTES": 1024,
        "INDEX_ORDNER": Path(__file__).parent,
        "revolver": revolver, "einstellungen_lesen": Mock(return_value={}),
        "claude_limits": SimpleNamespace(
            reserve_freigabe=Mock(return_value=(True, "", ()))),
        "auftragsmarkierung": hintergrund.auftragsmarkierung,
        "importlib": SimpleNamespace(util=SimpleNamespace(find_spec=Mock(return_value=object()))),
        "Zustand": SimpleNamespace(DENKT="denkt", SCHAERFT="schaerft"),
    }
    exec(compile(ast.Module(body=knoten, type_ignores=[]), "sitzung.py", "exec",
                 flags=__future__.annotations.compiler_flag), raum)
    return SimpleNamespace(**raum, original_popen=popen)


def instanz_erzeugen(sitzung):
    objekt = sitzung.Sitzung()
    objekt.wache = SimpleNamespace(projekt=SimpleNamespace(pfad=Path(__file__).parent, name="Test"))
    objekt.modell = "sonnet"
    objekt.fehlerstrom = Mock()
    objekt._darf_werkzeug = Mock()
    objekt._melde = Mock()
    objekt._code_index_warten = Mock()
    objekt.klient = None
    objekt._werkzeuge = auftragswerkzeuge.Werkzeugzettel(auftragswerkzeuge.STANDARD, "eng")
    objekt._auftragsnummer = None
    objekt._sitzungs_id = None
    return objekt


class SitzungsStartTests(unittest.TestCase):
    def setUp(self):
        original = subprocess.Popen.__init__
        self.addCleanup(setattr, subprocess.Popen, "__init__", original)
        self.sitzung = sitzung_laden()
        self.instanz = instanz_erzeugen(self.sitzung)

    @linux
    def test_linux_popen_bleibt_beim_laden_und_wiederholen_unveraendert(self):
        self.assertIs(subprocess.Popen.__init__, self.sitzung.original_popen)
        self.sitzung._unterdruecke_konsolenfenster()
        self.assertIs(subprocess.Popen.__init__, self.sitzung.original_popen)

    @linux
    def test_linux_claude_aus_path(self):
        with patch.object(shutil, "which", return_value="/nachgebildet/bin/claude") as suchen:
            self.assertEqual(self.sitzung._cli_startoptionen(), {"cli_path": "/nachgebildet/bin/claude"})
        suchen.assert_called_once_with("claude")

    @linux
    def test_linux_rueckfall_bei_leer_oder_none(self):
        heim = Path(__file__).parent / "nachgebildeter_heimordner"
        rueckfall = str(heim / ".local/bin/claude")
        for erster_fund in (None, ""):
            with self.subTest(erster_fund=erster_fund):
                with patch.object(Path, "home", return_value=heim):
                    with patch.object(shutil, "which", side_effect=[erster_fund, rueckfall]) as suchen:
                        self.assertEqual(self.sitzung._cli_startoptionen(), {"cli_path": rueckfall})
                self.assertEqual(suchen.call_args_list[1].args, (rueckfall,))

    @linux
    def test_linux_cli_fehlt_sdk_darf_selbst_suchen(self):
        with patch.object(Path, "home", return_value=Path(__file__).parent):
            with patch.object(shutil, "which", return_value=None):
                with self.assertLogs(log, level="WARNING") as ausgabe:
                    self.assertEqual(self.sitzung._cli_startoptionen(), {})
        self.assertIn("Claude-CLI nicht gefunden", " ".join(ausgabe.output))

    @linux
    def test_linux_pfadsuche_fehler_wird_geloggt(self):
        with patch.object(shutil, "which", side_effect=OSError("nicht erreichbar")):
            with self.assertLogs(claude_zugang.__name__, level="ERROR") as ausgabe:
                self.assertEqual(self.sitzung._cli_startoptionen(), {})
        self.assertIn("Pfadsuche gescheitert", " ".join(ausgabe.output))

    @linux
    def test_linux_sdk_optionen_enthalten_claude_pfad(self):
        with patch.object(shutil, "which", return_value="/nachgebildet/claude"):
            self.assertEqual(self.instanz._einstellungen().cli_path, "/nachgebildet/claude")

    def test_ausgeschaltetes_claude_oeffnet_keine_sdk_verbindung(self):
        self.sitzung.einstellungen_lesen.return_value = {"revolver_aus": ["Claude"]}
        asyncio.run(self.instanz.verbinden())
        self.assertIsNone(self.instanz.klient)
        self.sitzung.ClaudeSDKClient.assert_not_called()

    @linux
    def test_linux_schaerfen_verwendet_denselben_pfad(self):
        optionen = []

        async def nachrichten(**werte):
            optionen.append(werte["options"])
            for nachricht in []:
                yield nachricht

        with patch.object(shutil, "which", return_value="/nachgebildet/claude"):
            with patch.dict(self.sitzung.Sitzung.schaerfen.__globals__, query=nachrichten):
                self.assertEqual(asyncio.run(self.instanz.schaerfen("Auftrag")), "Auftrag")
        self.assertEqual(optionen[0].cli_path, "/nachgebildet/claude")
        self.sitzung.claude_limits.reserve_freigabe.assert_called_once_with({})

    def test_schaerfen_ueberspringt_sdk_bei_reservesperre(self):
        self.sitzung.claude_limits.reserve_freigabe.return_value = (False, "Grenze erreicht", ())
        query = Mock()
        with patch.dict(self.sitzung.Sitzung.schaerfen.__globals__, query=query):
            self.assertEqual(asyncio.run(self.instanz.schaerfen("Ein  Auftrag")), "Ein Auftrag")
        query.assert_not_called()

    @linux
    def test_linux_nicht_erreichbare_cli_verbindung(self):
        async def verbinden():
            raise FileNotFoundError("Claude nicht erreichbar")

        self.sitzung.ClaudeSDKClient.return_value = SimpleNamespace(connect=verbinden)
        with patch.object(shutil, "which", return_value="/nachgebildet/claude"):
            with self.assertLogs(log, level="ERROR"):
                with self.assertRaisesRegex(FileNotFoundError, "Claude nicht erreichbar"):
                    asyncio.run(self.instanz.verbinden())
        self.assertIsNone(self.instanz.klient)
        self.instanz.fehlerstrom.protokollieren.assert_called_once_with("Verbindung gescheitert")

    @linux
    def test_linux_index_ohne_creationflags(self):
        with patch.object(Path, "is_file", return_value=True):
            with patch.object(subprocess, "Popen") as starten:
                self.instanz._code_index_anstossen()
        starten.assert_called_once()
        self.assertNotIn("creationflags", starten.call_args.kwargs)
        self.sitzung.threading.Thread.return_value.start.assert_called_once()

    @linux
    def test_linux_index_startfehler(self):
        with patch.object(Path, "is_file", return_value=True):
            with patch.object(subprocess, "Popen", side_effect=OSError("nicht erreichbar")):
                with self.assertLogs(log, level="WARNING") as ausgabe:
                    self.instanz._code_index_anstossen()
        self.assertIn("Code-Index nicht gestartet", " ".join(ausgabe.output))
        self.sitzung.threading.Thread.assert_not_called()

    @windows
    def test_windows_patch_flag_und_einmaligkeit(self):
        with patch.object(subprocess.Popen, "__init__", Mock()) as original:
            self.sitzung._unterdruecke_konsolenfenster()
            gepatcht = subprocess.Popen.__init__
            self.sitzung._unterdruecke_konsolenfenster()
            self.assertIs(subprocess.Popen.__init__, gepatcht)
            objekt = object()
            gepatcht(objekt, ["claude"], creationflags=8)
            original.assert_called_once_with(objekt, ["claude"], creationflags=8 | subprocess.CREATE_NO_WINDOW)

    def test_windows_sdk_nutzt_profil(self):
        with patch.object(sys, "platform", "win32"), patch.dict(os.environ, USERPROFILE="Profil Test"):
            with patch.object(shutil, "which", return_value=None), patch.object(Path, "is_file", return_value=True):
                pfad = str(Path("Profil Test/.local/bin/claude.exe"))
                self.assertEqual(self.sitzung._cli_startoptionen(), {"cli_path": pfad})

    @windows
    def test_windows_index_mit_creationflags(self):
        with patch.object(Path, "is_file", return_value=True):
            with patch.object(subprocess, "Popen") as starten:
                self.instanz._code_index_anstossen()
        self.assertEqual(starten.call_args.kwargs["creationflags"], subprocess.CREATE_NO_WINDOW)


if __name__ == "__main__":
    unittest.main()
