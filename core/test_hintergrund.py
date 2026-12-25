"""
CWB - Code Workbench
Unit-Tests fuer Block 52 (core/sitzung.py): wiederkehrender Fehler, bei dem
Claude Code eine Hintergrundaufgabe startete und den Auftrag beendete, ohne
auf deren Ergebnis zu warten oder es umzusetzen. Geprueft werden die
Konstanten, mit denen core/sitzung.py Unteragenten/Hintergrundaufgaben ganz
abschaltet (HINTERGRUND_WERKZEUGE_GESPERRT) und im festen System-Zusatz
verbietet (SYSTEM_ZUSATZ).

Dazu Block 80: disallowed_tools und SYSTEM_ZUSATZ sperren nur die
Werkzeugnamen "Agent"/"Workflow" - ein Bash-Befehl mit run_in_background
oder ein Skill, der von sich aus im Hintergrund laeuft (ohne dass
run_in_background im Werkzeugaufruf steht), trifft trotzdem ein. Seit
Block 80 reagiert Sitzung._hintergrund_gestartet() darauf nicht nur mit
einer Warnung, sondern bricht die Aufgabe aktiv ab (client.stop_task) -
geprueft hier mit einer nachgebildeten TaskStartedMessage und einem
nachgebildeten Klienten statt einer echten SDK-Verbindung.

Aufruf: python -m unittest core.test_hintergrund -v
        (oder, aus dem Ordner core/: python test_hintergrund.py -v)
Die Tests für die Hintergrundanzeige laufen mit pytest.
"""

import os
import sys
import types
import unittest
from dataclasses import asdict
from pathlib import Path
from unittest.mock import Mock

import pytest

try:
    from . import hintergrund, sitzung
except ImportError:
    import hintergrund
    import sitzung


Hintergrund = hintergrund.Hintergrund
prozesse_lesen = hintergrund.prozesse_lesen


class HintergrundaufgabenAbgeschaltetTest(unittest.TestCase):
    """core/sitzung.py: Agent und Workflow stehen in der Sperrliste, die
    _einstellungen() unveraendert an ClaudeAgentOptions.disallowed_tools
    weiterreicht - und beide tauchen auch im festen System-Zusatz als
    verboten auf."""

    def test_agent_und_workflow_sind_gesperrt(self):
        self.assertIn("Agent", sitzung.HINTERGRUND_WERKZEUGE_GESPERRT)
        self.assertIn("Workflow", sitzung.HINTERGRUND_WERKZEUGE_GESPERRT)

    def test_system_zusatz_verbietet_hintergrundbefehle(self):
        self.assertIn("Agent", sitzung.SYSTEM_ZUSATZ)
        self.assertIn("Workflow", sitzung.SYSTEM_ZUSATZ)
        self.assertIn("Hintergrund-Befehle", sitzung.SYSTEM_ZUSATZ)


class HintergrundGestartetTest(unittest.IsolatedAsyncioTestCase):
    """Block 80: Sitzung._hintergrund_gestartet() bricht eine trotz Verbot
    gestartete Hintergrundaufgabe aktiv ab, statt sie nur zu vermerken -
    geprueft auf einem nachgebildeten Fenster (types.SimpleNamespace statt
    echter Sitzung/SDK-Verbindung)."""

    @staticmethod
    def _nachricht(task_id="task-1", description="Codebase durchsuchen"):
        return sitzung.TaskStartedMessage(
            subtype="task_started", data={}, task_id=task_id,
            description=description, uuid="u-1", session_id="s-1",
        )

    async def test_stop_task_wird_mit_der_richtigen_id_aufgerufen(self):
        gestoppt = []

        class FakeKlient:
            async def stop_task(self, task_id):
                gestoppt.append(task_id)

        fake = types.SimpleNamespace(klient=FakeKlient(), _hintergrundaufgaben={})
        nachricht = self._nachricht(task_id="task-42", description="Recherche")
        await sitzung.Sitzung._hintergrund_gestartet(fake, nachricht)
        self.assertEqual(gestoppt, ["task-42"])
        self.assertEqual(fake._hintergrundaufgaben, {"task-42": "Recherche"})

    async def test_fehlschlag_beim_abbrechen_wirft_nicht(self):
        class FehlerKlient:
            async def stop_task(self, task_id):
                raise RuntimeError("Verbindung weg")

        fake = types.SimpleNamespace(klient=FehlerKlient(), _hintergrundaufgaben={})
        nachricht = self._nachricht()
        # Darf keine Ausnahme nach aussen durchlassen, sonst risse das den
        # ganzen Auftrag mit sich.
        await sitzung.Sitzung._hintergrund_gestartet(fake, nachricht)
        self.assertIn("task-1", fake._hintergrundaufgaben)


JETZT = 10_000
PID = 999_001


@pytest.fixture
def umgebung(tmp_path, monkeypatch):
    if sys.platform != "linux":
        pytest.skip("Linux-Prozessmarkierung")
    proc = tmp_path / "proc"
    proc.mkdir()
    (proc / "uptime").write_text("1000.00 0.00")
    projekt = tmp_path / "projekt"
    projekt.mkdir()
    monkeypatch.setattr(hintergrund, "time", lambda: JETZT)
    return proc, projekt


def prozess_anlegen(proc, cwd, *argv, pid=PID, elter=1, gruppe=None, sitzung=None, log=None, nummer=5186, zustand="S"):
    pfad = proc / str(pid)
    pfad.mkdir()
    tick = 280 * os.sysconf("SC_CLK_TCK")
    felder = [zustand, str(elter), str(gruppe or pid), str(sitzung or pid), *(["0"] * 15), str(tick)]
    (pfad / "stat").write_text(f"{pid} (Prozess (Test)) " + " ".join(felder))
    (pfad / "cwd").symlink_to(cwd)
    if nummer is not None:
        (pfad / "environ").write_bytes(f"X=foo\0CWB_AUFTRAG={nummer}\0".encode())
    (pfad / "cmdline").write_bytes(b"\0".join(map(os.fsencode, argv)) + b"\0")
    if log is not None:
        (pfad / "fd").mkdir()
        (pfad / "fd" / "1").symlink_to(log)
        (pfad / "fd" / "2").symlink_to(log)


def test_nichts_laeuft(umgebung):
    proc, projekt = umgebung
    stand = Hintergrund()
    assert stand.aktualisieren(prozesse_lesen(proc), JETZT) == ""
    assert stand.anzahl == 0
    assert stand.zeilen == ()


def test_markierte_prozesskette_zaehlt_einmal(umgebung):
    proc, projekt = umgebung
    prozess_anlegen(proc, projekt, "/bin/bash", "./gradlew", "test")
    prozess_anlegen(proc, projekt.parent, "gradle", "test", pid=PID + 1,
                    elter=PID, gruppe=PID, sitzung=PID)
    prozess_anlegen(proc, projekt, "java", "TestMain", pid=PID + 2,
                    elter=PID + 1, gruppe=PID, sitzung=PID)
    prozess_anlegen(proc, projekt, "java",
                    "org.gradle.launcher.daemon.bootstrap.GradleDaemon", pid=PID + 3)
    prozess_anlegen(proc, projekt, "gradle", "test", pid=PID + 4, nummer=None)
    prozess_anlegen(proc, projekt, "sleep", "30", pid=PID + 5, zustand="Z")
    stand = Hintergrund()
    stand.aktualisieren(prozesse_lesen(proc), JETZT)
    assert stand.anzahl == 1
    zeile, = stand.zeilen
    assert (zeile.name, zeile.farbe, zeile.sekunden, zeile.laufzeit) == (
        "Auftrag 5186 · bash", "gelb", 720, "12 Min"
    )


def test_beendet_gruen_und_nach_60_sekunden_weg(umgebung):
    proc, projekt = umgebung
    prozess_anlegen(proc, projekt, "gradle", "test")
    stand = Hintergrund()
    stand.aktualisieren(prozesse_lesen(proc), JETZT)
    (proc / str(PID) / "stat").unlink()
    stand.aktualisieren(prozesse_lesen(proc), JETZT + 3)
    assert stand.anzahl == 0
    assert stand.zeilen[0].farbe == "grün"
    stand.aktualisieren([], JETZT + 62)
    assert len(stand.zeilen) == 1
    stand.aktualisieren([], JETZT + 63)
    assert stand.zeilen == ()


def test_log_mit_exit_1_rot_und_fehleransage(umgebung):
    proc, projekt = umgebung
    log = projekt / "lauf.log"
    log.write_text("Testlauf\n")
    prozess_anlegen(proc, projekt, "bash", "./tests.sh", log=log)
    prozess_anlegen(proc, projekt, "ffmpeg", pid=PID + 1)
    stand = Hintergrund()
    laufend = prozesse_lesen(proc)
    stand.aktualisieren(laufend, JETZT)
    log.write_text("Testlauf\nEXIT=1\n")
    assert stand.aktualisieren(laufend[1:], JETZT + 3) == ""
    assert [zeile.farbe for zeile in stand.zeilen] == ["gelb", "rot"]
    # Auch ein früherer Fehler zählt beim Ende der laufenden Gruppe noch.
    assert stand.aktualisieren([], JETZT + 90) == "Hintergrund fehlgeschlagen"
    assert stand.aktualisieren([], JETZT + 93) == ""


def test_altes_exit_im_log_zaehlt_nicht(umgebung):
    proc, projekt = umgebung
    log = projekt / "lauf.log"
    log.write_text("EXIT=1\n")
    os.utime(log, (JETZT - 721, JETZT - 721))
    prozess_anlegen(proc, projekt, "bash", "./tests.sh", log=log)
    stand = Hintergrund()
    stand.aktualisieren(prozesse_lesen(proc), JETZT)
    assert stand.aktualisieren([], JETZT + 3) == "Hintergrund fertig"
    assert stand.zeilen[0].farbe == "grün"


def test_befehlszeile_ist_nicht_in_der_ausgabe(umgebung):
    proc, projekt = umgebung
    prozess_anlegen(proc, projekt, "python3.12", "-m", "unittest", "--token=geheimer_wert")
    stand = Hintergrund()
    prozesse = prozesse_lesen(proc)
    stand.aktualisieren(prozesse, JETZT)
    assert [asdict(zeile) for zeile in stand.zeilen] == [
        {"name": "Auftrag 5186 · python3.12", "sekunden": 720, "farbe": "gelb"}
    ]
    assert "geheimer_wert" not in repr(prozesse)


def test_starter_und_vordergrund_ausblenden(umgebung):
    proc, projekt = umgebung
    prozess_anlegen(proc, projekt, "codex", elter=os.getpid())
    prozess_anlegen(proc, projekt, "bash", pid=PID + 1, elter=PID,
                    gruppe=PID, sitzung=PID)
    prozess_anlegen(proc, projekt.parent, "sleep", "30", pid=PID + 2, elter=PID + 1)
    assert [p.name for p in prozesse_lesen(proc)] == ["Auftrag 5186 · sleep"]


def test_skript_bleibt_nach_schliessen_der_log_umleitung_sichtbar(umgebung):
    proc, projekt = umgebung
    log = projekt / "lauf.log"
    log.touch()
    prozess_anlegen(proc, projekt, "bash", "./tests.sh", log=log)
    stand = Hintergrund()
    stand.aktualisieren(prozesse_lesen(proc), JETZT)
    for fd in ("1", "2"):
        (proc / str(PID) / "fd" / fd).unlink()
    laufend = prozesse_lesen(proc)
    assert stand.aktualisieren(laufend, JETZT + 3) == ""
    assert stand.anzahl == 1
    log.write_text("EXIT=1\n")
    assert stand.aktualisieren([], JETZT + 6) == "Hintergrund fehlgeschlagen"


def test_wechsel_auf_null_spricht_einmal(umgebung):
    from core import fenster

    proc, projekt = umgebung
    prozess_anlegen(proc, projekt, "gradle", "test")
    laufend = prozesse_lesen(proc)
    werkbank = Mock()
    werkbank._hintergrund_stand = hintergrund.Anzeigestand()
    hintergrundmodell = Hintergrund()
    werkbank.hintergrundanzeige.text.side_effect = [
        "⌛ Hintergrund: 0", "⌛ Hintergrund: 1", "⌛ Hintergrund: 0",
    ]
    for prozesse in (laufend, [], []):
        ansage = hintergrundmodell.aktualisieren(prozesse, JETZT)
        stand = hintergrund.Anzeigestand(hintergrundmodell.anzahl, hintergrundmodell.zeilen, ansage)
        fenster.Werkbank._hintergrund_anzeigen(werkbank, stand)
    assert [aufruf.args[0] for aufruf in werkbank.hintergrundanzeige.setAccessibleName.call_args_list] == [
        "Hintergrund: 1, aktiv", "Hintergrund: 0, aus"
    ]
    werkbank.sprecher.sprich.assert_called_once_with(
        "Hintergrund fertig", unterbrechen=False, art="fertig"
    )


def test_feld_oeffnet_uebersicht_per_enter_und_klick(umgebung, monkeypatch):
    from PySide6.QtCore import Qt, QTimer
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication, QListWidget, QPushButton, QVBoxLayout, QWidget

    from core import fenster

    class Anzeige(QWidget):
        _hintergrund_einbauen = fenster.Werkbank._hintergrund_einbauen
        _hintergrund_oeffnen = fenster.Werkbank._hintergrund_oeffnen
        _hintergrund_liste_zeigen = fenster.Werkbank._hintergrund_liste_zeigen
        _sanduhr_aktualisieren = fenster.Werkbank._sanduhr_aktualisieren

        def _hintergrund_aktualisieren(self):
            pass

    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication([])
    anzeige = Anzeige()
    kopf = anzeige.ausgabekopf = fenster.Ausgabekopf(anzeige)
    QVBoxLayout(anzeige).addWidget(kopf)
    kopf.kopieren_knopf_setzen(QPushButton("Kopieren"))
    anzeige._hintergrund_einbauen()
    anzeige.resize(1200, 300)
    anzeige.show()
    app.processEvents()
    try:
        feld = anzeige.hintergrundanzeige
        assert feld.isVisible()
        assert feld.geometry().left() > kopf.warteanzeige.geometry().right()
        assert feld.accessibleName() == "Hintergrund: 0, aus"
        assert feld.focusPolicy() == Qt.StrongFocus

        proc, projekt = umgebung
        prozess_anlegen(proc, projekt, "gradle", "test")
        anzeige._hintergrund.aktualisieren(prozesse_lesen(proc), JETZT)
        anzeige._hintergrund_stand = hintergrund.Anzeigestand(1, anzeige._hintergrund.zeilen)
        zeilen = []

        def dialog_auslesen():
            dialog = app.activeModalWidget()
            liste = dialog.findChild(QListWidget)
            zeilen.extend(liste.item(i).text() for i in range(liste.count()))
            dialog.accept()

        QTimer.singleShot(0, dialog_auslesen)
        QTest.keyClick(feld, Qt.Key_Return)
        QTimer.singleShot(0, dialog_auslesen)
        feld.click()
        assert zeilen == ["▲  Auftrag 5186 · gradle · 12 Min · Läuft"] * 2
    finally:
        anzeige.close()


def test_externer_agent_erhaelt_auftragsnummer(tmp_path, monkeypatch):
    import threading

    from core import fenster

    if sys.platform != "linux":
        pytest.skip("Linux-Prozessmarkierung")
    starter = Mock()
    monkeypatch.setattr(fenster.subprocess, "Popen", starter)

    def ausfuehren(*args, starter, **optionen):
        starter(["codex", "exec"], env={"TEST": "bleibt"}, start_new_session=True)
        return fenster.bauer_extern.Ergebnis("Fertig.", 0, 1.0)

    monkeypatch.setattr(fenster.bauer_extern, "bauer_ausfuehren", ausfuehren)
    ergebnis = fenster.bauer_lauf(
        "codex", tmp_path, "Auftrag", threading.Event(), verfuegbar=lambda: ["codex"],
        netz_klasse=Mock(), auftragsnummer=5186,
    )
    assert ergebnis["ok"]
    starter.assert_called_once_with(
        ["codex", "exec"], env={"TEST": "bleibt", "CWB_AUFTRAG": "5186"}, start_new_session=True,
    )


@pytest.mark.skipif(sys.platform != "linux", reason="Linux-Prozessmarkierung")
@pytest.mark.parametrize("weg", ["Claude", "Claude nach Neuverbindung", "RUN"])
def test_abgekoppelter_lauf_bleibt_nach_auftragsende_sichtbar(weg, tmp_path, monkeypatch):
    import asyncio
    import signal
    import subprocess
    import time

    from core import terminal

    monkeypatch.delenv("CWB_AUFTRAG", raising=False)
    # Der Starter gibt die PID erst nach dem exec von sleep zurück.
    befehl = (
        "setsid sleep 20 </dev/null >/dev/null 2>&1 & pid=$!\n"
        'while [[ $(cat "/proc/$pid/comm") != sleep ]]; do :; done\n'
        'echo "$pid"'
    )
    if weg != "RUN":
        from unittest.mock import AsyncMock

        sitz = sitzung.Sitzung(types.SimpleNamespace(
            projekt=types.SimpleNamespace(pfad=tmp_path)))
        monkeypatch.setattr(sitzung, "_memory_hub_server", lambda: None)
        monkeypatch.setattr(sitzung, "freigaben_lesen", lambda: [])
        klient_erzeugen = Mock(side_effect=lambda **_: AsyncMock())
        monkeypatch.setattr(sitzung, "ClaudeSDKClient", klient_erzeugen)
        monkeypatch.setattr(sitz, "verbinden", sitz._klient_verbinden)

        async def starten():
            await sitz.verbinden()
            await sitz.auftrag_markieren(73901)
            if weg == "Claude nach Neuverbindung":
                await sitz._neu_verbinden()

        asyncio.run(starten())
        optionen = klient_erzeugen.call_args.kwargs["options"]
        pid = int(subprocess.check_output(
            ["/bin/bash", "-c", befehl], cwd=tmp_path, timeout=5,
            env={**os.environ, **optionen.env},
        ))
    else:
        faden = terminal.TerminalFaden("run", befehl, tmp_path)
        faden.auftragsnummer = 73902
        ergebnis = []
        faden.fertig_da.connect(ergebnis.append)
        faden.run()
        assert ergebnis[0].erfolg
        pid = int(ergebnis[0].ausgabe)

    echte_prozesse_lesen = hintergrund.prozesse_lesen
    monkeypatch.setattr(hintergrund, "prozesse_lesen", lambda: [
        prozess for prozess in echte_prozesse_lesen() if prozess.pid == pid
    ])
    stand = Hintergrund()
    name = f"Auftrag {73902 if weg == 'RUN' else 73901} · sleep"
    try:
        aufnahme = stand.abfragen()
        assert aufnahme.anzahl == 1
        assert [zeile.name for zeile in aufnahme.zeilen] == [name]
    finally:
        os.kill(pid, signal.SIGTERM)

    frist = time.monotonic() + 3
    while stand.abfragen().anzahl and time.monotonic() < frist:
        time.sleep(0.01)
    assert stand.anzahl == 0


@pytest.mark.skipif(sys.platform != "linux", reason="Linux-Prozessmarkierung")
def test_neue_claude_auftragsnummer_setzt_die_unterhaltung_fort(tmp_path, monkeypatch):
    import asyncio
    from unittest.mock import AsyncMock

    sitz = sitzung.Sitzung(types.SimpleNamespace(
        projekt=types.SimpleNamespace(pfad=tmp_path)))
    monkeypatch.setattr(sitzung, "_memory_hub_server", lambda: None)
    monkeypatch.setattr(sitzung, "freigaben_lesen", lambda: [])
    erster_klient = sitz.klient = AsyncMock()
    sitz._auftragsnummer = 73901
    sitz._sitzungs_id = "bisherige-unterhaltung"
    neuer_klient = AsyncMock()
    klient_erzeugen = Mock(return_value=neuer_klient)
    monkeypatch.setattr(sitzung, "ClaudeSDKClient", klient_erzeugen)

    async def ausfuehren():
        await sitz.auftrag_markieren(73901)
        erster_klient.disconnect.assert_not_awaited()
        await sitz.auftrag_markieren(73902)

    asyncio.run(ausfuehren())
    erster_klient.disconnect.assert_awaited_once()
    neuer_klient.connect.assert_awaited_once()
    optionen = klient_erzeugen.call_args.kwargs["options"]
    assert optionen.env == {"CWB_AUFTRAG": "73902"}
    assert optionen.resume == "bisherige-unterhaltung"


if __name__ == "__main__":
    unittest.main()
