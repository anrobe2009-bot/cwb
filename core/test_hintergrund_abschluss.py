"""Auftragsabschluss mit nachgebildeten Linux-Prozessen, Logs und Monitoren."""

import os
import shutil
import signal
import sys
from datetime import datetime
from pathlib import Path
from unittest.mock import Mock, call

import pytest

from core import hintergrund as hg

pytestmark = pytest.mark.skipif(sys.platform != "linux", reason="Linux-Prozessgruppen")
JETZT = 10_000
PID = 999_001


@pytest.fixture
def umgebung(tmp_path, monkeypatch):
    proc = tmp_path / "proc"
    proc.mkdir()
    (proc / "uptime").write_text("1000.00 0.00")
    logdatei = tmp_path / "cwb_fehler.log"
    register = hg.Hintergrundregister(proc, logdatei)
    monkeypatch.setattr(hg, "time", lambda: JETZT)
    monkeypatch.setattr(hg, "einstellungen_lesen", dict)
    signale = Mock()
    monkeypatch.setattr(os, "killpg", signale)
    return proc, logdatei, register, signale


def prozess(proc, lauf, *argv, pid=PID, gruppe=None, sitzung=None, start=280, log=None, elter=1):
    pfad = proc / str(pid)
    pfad.mkdir()
    tick = start * os.sysconf("SC_CLK_TCK")
    felder = ["S", str(elter), str(gruppe or pid), str(sitzung or gruppe or pid),
              *(["0"] * 15), str(tick)]
    (pfad / "stat").write_text(f"{pid} (Prozess (Test)) " + " ".join(felder))
    markierung = hg.auftragsmarkierung(lauf)
    (pfad / "environ").write_bytes(b"\0".join(
        os.fsencode(f"{name}={wert}") for name, wert in markierung.items()
    ))
    (pfad / "cmdline").write_bytes(b"\0".join(map(os.fsencode, argv)) + b"\0")
    if log is not None:
        (pfad / "fd").mkdir()
        (pfad / "fd" / "1").symlink_to(log)
    return pfad


def codex_start(proc, register):
    lauf = register.beginnen(5486)
    wurzel = prozess(proc, lauf, "codex", elter=os.getpid())
    register.ausfuehrer_erfassen(lauf, PID)
    return lauf, wurzel


def test_beendete_codex_infrastruktur_braucht_keine_exit_zeile(umgebung, monkeypatch):
    proc, _, register, signale = umgebung
    lauf, wurzel = codex_start(proc, register)
    elter = PID
    kinder = []
    for pid, name in enumerate(
        ("codex-code-mode-host", "codex-linux-sandbox", "bwrap", "python3"), PID + 1,
    ):
        kinder.append(prozess(proc, lauf, name, pid=pid, elter=elter,
                               sitzung=elter if name == "python3" else pid))
        elter = pid
    assert len(register.abfragen()) == 4
    for pfad in [wurzel, *kinder]:
        shutil.rmtree(pfad)
    warten = Mock()
    monkeypatch.setattr(hg, "sleep", warten)
    assert register.abschliessen(lauf) == []
    warten.assert_called_once_with(1)
    signale.assert_not_called()


@pytest.mark.parametrize("argv", [
    ("tail", "-f", "auftrag.log"),  # nohup ersetzt sich per exec durch tail.
    ("java", "org.gradle.launcher.daemon.bootstrap.GradleDaemon"),
    ("bwrap",),  # Der Name allein belegt keine Zugehörigkeit zur Infrastruktur.
])
def test_abgekoppelter_auftragsjob_bleibt_offen(umgebung, monkeypatch, argv):
    proc, _, register, signale = umgebung
    lauf, wurzel = codex_start(proc, register)
    job = prozess(proc, lauf, *argv, pid=PID + 1)
    assert register.abfragen()[0].pid == PID + 1
    shutil.rmtree(wurzel)
    wartezeiten = []
    monkeypatch.setattr(hg, "monotonic", lambda: sum(wartezeiten))
    monkeypatch.setattr(hg, "sleep", wartezeiten.append)
    signale.side_effect = lambda gruppe, sig: shutil.rmtree(job)
    [offen] = register.abschliessen(lauf)
    assert "Prozessgruppe nach Wartezeit abgebrochen" in offen
    assert argv[0] in offen
    assert wartezeiten == [1] * 10
    signale.assert_called_once_with(PID + 1, signal.SIGTERM)


@pytest.mark.parametrize("endet_nach", [3, None])
def test_codex_kind_wird_nach_auslaufzeit_bewertet(umgebung, monkeypatch, endet_nach):
    proc, _, register, signale = umgebung
    lauf, wurzel = codex_start(proc, register)
    kind = prozess(proc, lauf, "codex-code-mode-host", pid=PID + 1, elter=PID)
    register.ausfuehrer_erfassen(lauf, PID)
    shutil.rmtree(wurzel)
    wartezeiten = []

    def warten(dauer):
        wartezeiten.append(dauer)
        if sum(wartezeiten) == endet_nach:
            shutil.rmtree(kind)

    monkeypatch.setattr(hg, "monotonic", lambda: sum(wartezeiten))
    monkeypatch.setattr(hg, "sleep", warten)
    # Die auftragsfremde Prozessgruppe darf nicht signalisiert werden.
    fremd = prozess(proc, None, "fremd", pid=PID + 2, gruppe=PID + 1)
    if endet_nach is not None:
        shutil.rmtree(fremd)
    offen = register.abschliessen(lauf)
    assert wartezeiten == [1] * (endet_nach or 10)
    assert bool(offen) is (endet_nach is None)
    if offen:
        assert "Prozessgruppe läuft" in offen[0]
    signale.assert_not_called()


def test_abgekoppelter_sandbox_enkel_braucht_exit_auch_nach_natuerlichem_ende(
    umgebung, monkeypatch, tmp_path,
):
    proc, _, register, signale = umgebung
    lauf, wurzel = codex_start(proc, register)
    wrapper = prozess(proc, lauf, "bwrap", pid=PID + 1, elter=PID)
    logdatei = tmp_path / "nohup.log"
    logdatei.write_text("Auftragsausgabe\n")
    job = prozess(proc, lauf, "tail", "-f", "auftrag.log", pid=PID + 2,
                  elter=PID + 1, log=logdatei)
    assert len(register.abfragen()) == 2
    shutil.rmtree(wurzel)
    shutil.rmtree(wrapper)
    wartezeiten = []

    def warten(dauer):
        wartezeiten.append(dauer)
        if len(wartezeiten) == 1:
            statdatei = job / "stat"
            statdatei.write_text(statdatei.read_text().replace(f" S {PID + 1} ", " S 1 ", 1))
        else:
            shutil.rmtree(job)

    monkeypatch.setattr(hg, "monotonic", lambda: sum(wartezeiten))
    monkeypatch.setattr(hg, "sleep", warten)
    offen = register.abschliessen(lauf)
    assert wartezeiten == [1, 1]
    assert len(offen) == 1 and "tail" in offen[0] and "EXIT= fehlt" in offen[0]
    signale.assert_not_called()


def test_gruppe_und_monitor_sind_dem_startlauf_zugeordnet(umgebung):
    proc, _, register, signale = umgebung
    erster = register.beginnen(5373)
    zweiter = register.beginnen(5373)
    prozess(proc, erster, "cp")
    prozess(proc, zweiter, "sleep", pid=PID + 1)
    register.monitor_gestartet(erster, "task-1", "Kopie überwachen")
    register.monitor_gestartet(zweiter, "task-2", "Zweiter Lauf")
    a, b = register.abfragen()
    assert (a.nummer, a.gruppe, a.auftragslauf) == ("5373", PID, erster.kennung)
    assert (b.nummer, b.gruppe, b.auftragslauf) == ("5373", PID + 1, zweiter.kennung)
    shutil.rmtree(proc / str(PID))
    offen = register.abschliessen(erster)
    assert len(offen) == 2
    assert any("task-1" in eintrag for eintrag in offen)
    assert any("EXIT= fehlt" in eintrag for eintrag in offen)
    assert all("task-2" not in eintrag for eintrag in offen)
    assert [p.pid for p in register.abfragen()] == [PID + 1]
    signale.assert_not_called()


@pytest.mark.parametrize("exitzeile", ["", "EXIT=0\n", "EXIT=1\n"])
def test_verschwundener_prozess_braucht_bestaetigten_status(umgebung, tmp_path, exitzeile):
    proc, _, register, signale = umgebung
    lauf = register.beginnen(5373)
    log = tmp_path / "hg_rel_b.log"
    log.write_text("Kopie\n")
    pfad = prozess(proc, lauf, "cp", log=log)
    register.monitor_gestartet(lauf, "task-1", "Kopie")
    register.monitor_beendet(lauf, "task-1")
    anzeige = hg.Hintergrund(register)
    assert anzeige.abfragen().anzahl == 1
    shutil.rmtree(pfad)
    log.write_text("Kopie\n" + exitzeile)
    offen = register.abschliessen(lauf)
    assert bool(offen) is (not exitzeile)
    if offen:
        assert "EXIT= fehlt" in offen[0]
    assert anzeige.abfragen() == hg.Anzeigestand()
    signale.assert_not_called()


@pytest.mark.parametrize("bleibt_nach_term", [False, True])
def test_eigene_prozessgruppe_wird_kontrolliert_abgebrochen(
    umgebung, monkeypatch, caplog, bleibt_nach_term
):
    proc, _, register, signale = umgebung
    lauf = register.beginnen(5373)
    elter = prozess(proc, lauf, "bash")
    kind = prozess(proc, lauf, "cp", pid=PID + 1, gruppe=PID)

    def signal_senden(gruppe, sig):
        assert gruppe == PID
        if sig == signal.SIGKILL or not bleibt_nach_term:
            shutil.rmtree(elter)
            shutil.rmtree(kind)

    signale.side_effect = signal_senden
    uhr = iter(range(100))
    monkeypatch.setattr(hg, "monotonic", lambda: next(uhr))
    assert hg.Hintergrund(register).abfragen().anzahl == 2
    with caplog.at_level("INFO", logger="cwb.hintergrund"):
        assert register.abschluss_hinweis(lauf) == (
            "CWB hat 2 Hintergrundprozess(e) am Auftragsende beendet.\n"
            "- bash (bash)\n- cp (cp)")
        assert register.abschluss_hinweis(lauf) == ""
    erwartet = [call(PID, signal.SIGTERM)]
    if bleibt_nach_term:
        erwartet.append(call(PID, signal.SIGKILL))
    assert signale.call_args_list == erwartet
    assert "Abbruch bestätigt" in caplog.text
    assert hg.Hintergrund(register).abfragen().zeilen == ()


def test_muster_behalten_und_egal_melden_nur_unbekannte(umgebung, monkeypatch, caplog):
    proc, _, register, signale = umgebung
    monkeypatch.setattr(hg, "einstellungen_lesen", lambda: {
        hg.BEHALTEN: ["  Server[DEV] ", "", None],
        hg.EGAL: ["SERVER[DEV]", "GRADLEDAEMON", "tail"],
    })
    lauf = register.beginnen(5642, "Auftrag\n Hintergrund behalten: Tail -F\n")
    server = prozess(proc, lauf, "node", "server[dev]", pid=PID + 1)
    tail = prozess(proc, lauf, "tail", "-f", "log", pid=PID + 2)
    gradle = prozess(proc, lauf, "java", "org.gradle.launcher.daemon.bootstrap.GradleDaemon", pid=PID + 3)
    unbekannt = prozess(proc, lauf, "/usr/bin/node", "serverd", "--password", "geheimer Wert")
    signale.side_effect = lambda gruppe, sig: shutil.rmtree(proc / str(gruppe))

    assert register.abschluss_hinweis(lauf) == (
        "CWB hat 1 Hintergrundprozess(e) am Auftragsende beendet.\n"
        "- node (/usr/bin/node serverd --password=[entfernt])"
    )
    assert signale.call_args_list == [call(PID, signal.SIGTERM), call(PID + 3, signal.SIGTERM)]
    assert server.exists() and tail.exists()
    assert not gradle.exists() and not unbekannt.exists()
    assert register.hinweisprozesse(lauf) == ()
    assert "java" not in caplog.text


@pytest.mark.parametrize("endung", ["service", "scope"])
def test_systemd_user_einheiten_bleiben_still(umgebung, endung):
    proc, _, register, signale = umgebung
    lauf = register.beginnen(5642)
    dienst = prozess(proc, lauf, "sleep", "60")
    (dienst / "cgroup").write_text(
        f"0::/user.slice/user-1000.slice/user@1000.service/app.slice/run-test.{endung}\n")
    assert register.abfragen() == []
    assert register.abschluss_hinweis(lauf) == ""
    signale.assert_not_called()
    assert dienst.exists()


def test_befehl_in_cwbs_eigener_user_einheit_bleibt_auftragsprozess(umgebung):
    proc, _, register, signale = umgebung
    lauf = register.beginnen(5642)
    cwb = prozess(proc, None, "cwb", pid=os.getpid())
    kind = prozess(proc, lauf, "sleep", "60")
    for pfad in (cwb, kind):
        (pfad / "cgroup").write_text(
            "0::/user.slice/user-1000.slice/user@1000.service/app.slice/cwb.scope\n")
    signale.side_effect = lambda gruppe, sig: shutil.rmtree(kind)
    assert "sleep (sleep 60)" in register.abschluss_hinweis(lauf)
    signale.assert_called_once_with(PID, signal.SIGTERM)


def test_behalten_in_gleicher_gruppe_verhindert_nur_signale_an_passenden_prozess(
    umgebung, monkeypatch,
):
    proc, _, register, signale = umgebung
    lauf = register.beginnen(5642, "Hintergrund behalten: worker")
    wrapper = prozess(proc, lauf, "timeout", "60")
    kind = prozess(proc, lauf, "worker", pid=PID + 1, gruppe=PID, elter=PID)
    pidfd_open = Mock()
    monkeypatch.setattr(os, "pidfd_open", pidfd_open)
    monkeypatch.setattr(hg.signal, "pidfd_send_signal",
                        Mock(side_effect=lambda *_: shutil.rmtree(wrapper)))
    # os.close nicht global ersetzen: die Aufnahmen lesen aus echten Dateien.
    with open(os.devnull) as datei:
        pidfd_open.side_effect = lambda _: os.dup(datei.fileno())
        assert "timeout (timeout 60)" in register.abschluss_hinweis(lauf)
    pidfd_open.assert_called_once_with(PID)
    hg.signal.pidfd_send_signal.assert_called_once()
    assert hg.signal.pidfd_send_signal.call_args.args[1] == signal.SIGKILL
    signale.assert_not_called()
    assert kind.exists() and register.abfragen() == []


def test_behalten_muster_schuetzt_cwb_infrastruktur_nicht(umgebung, monkeypatch):
    proc, _, register, signale = umgebung
    monkeypatch.setattr(hg, "einstellungen_lesen", lambda: {hg.BEHALTEN: ["codex", "python"]})
    lauf, wurzel = codex_start(proc, register)
    host = prozess(proc, lauf, "codex-code-mode-host", pid=PID + 1, elter=PID, sitzung=PID)
    kind = prozess(proc, lauf, "python", pid=PID + 2, gruppe=PID + 1, elter=PID + 1, sitzung=PID)
    register.ausfuehrer_erfassen(lauf, PID)
    shutil.rmtree(wurzel)
    signale.side_effect = lambda *_: (shutil.rmtree(host), shutil.rmtree(kind))
    monkeypatch.setattr(hg, "monotonic", Mock(side_effect=range(100)))
    monkeypatch.setattr(hg, "sleep", Mock())

    assert "CWB hat 2 Hintergrundprozess(e)" in register.abschluss_hinweis(lauf)
    signale.assert_called_once_with(PID + 1, signal.SIGTERM)


def test_fremder_lauf_wird_trotz_passendem_muster_nicht_eingestuft(umgebung):
    proc, _, register, signale = umgebung
    erster = register.beginnen(5642, "Hintergrund behalten: sleep")
    anderer = register.beginnen(5642)
    fremd = prozess(proc, anderer, "sleep", "60")
    assert register.abschluss_hinweis(erster) == ""
    assert register.abfragen()[0].auftragslauf == anderer.kennung
    signale.assert_not_called()
    assert fremd.exists()


def test_auftragszeilen_entfernt_nur_die_metadaten():
    befehl, muster = hg.auftrag_aufteilen(
        "echo 'Hintergrund behalten: test'\r\nHintergrund behalten: a.*[b]\r\n"
        "Hintergrund behalten: \nHintergrund behalten: xyz\nwait")
    assert befehl == "echo 'Hintergrund behalten: test'\r\nwait"
    assert muster == ["a.*[b]", "xyz"]



@pytest.mark.parametrize("fall", ["natürlich beendet", "nur Monitor", "Signal ohne Ende"])
def test_abschluss_ohne_bestaetigte_prozessbeendigung_bleibt_still(umgebung, monkeypatch, fall):
    proc, _, register, signale = umgebung
    lauf = register.beginnen(5373)
    if fall == "nur Monitor":
        register.monitor_gestartet(lauf, "task", "Kopie überwachen")
    else:
        pfad = prozess(proc, lauf, "bash")
        assert register.abfragen()[0].pid == PID
        if fall == "natürlich beendet":
            shutil.rmtree(pfad)
    uhr = iter(range(100))
    monkeypatch.setattr(hg, "monotonic", lambda: next(uhr))

    assert register.abschluss_hinweis(lauf) == ""
    if fall == "Signal ohne Ende":
        assert signale.call_args_list == [call(PID, signal.SIGTERM), call(PID, signal.SIGKILL)]
    else:
        signale.assert_not_called()


def test_gemischte_gruppe_wird_nicht_signalisiert(umgebung):
    proc, _, register, signale = umgebung
    lauf = register.beginnen(5373)
    prozess(proc, lauf, "cp")
    prozess(proc, None, "fremd", pid=PID + 1, gruppe=PID)
    assert any("Prozessgruppe läuft" in eintrag for eintrag in register.abschliessen(lauf))
    signale.assert_not_called()


def test_gemeinsame_dienste_gehoeren_keinem_auftrag(umgebung):
    proc, _, register, signale = umgebung
    lauf = register.beginnen(5373)
    prozess(proc, lauf, "adb", "-L", "tcp:5037", "fork-server", "server")
    prozess(proc, lauf, "rclone", "mount", "gdrive:", "/mnt/drive", pid=PID + 1)
    prozess(proc, lauf, "java", "org.jitsi.jicofo.Main", pid=PID + 2)
    prozess(proc, lauf, "adb", "devices", pid=PID + 3)
    assert [p.pid for p in register.abfragen()] == [PID + 3]
    shutil.rmtree(proc / str(PID + 3))
    assert sum("EXIT= fehlt" in befund for befund in register.abschliessen(lauf)) == 1
    signale.assert_not_called()


def test_start_bereinigt_nur_alte_bestaetigte_abschluesse(umgebung):
    proc, logdatei, register, signale = umgebung

    def abschlusseintrag(nummer, alter):
        zeit = datetime.fromtimestamp(JETZT - alter).isoformat(sep=" ", timespec="milliseconds")
        return (f"{zeit} | INFO     | cwb.fenster | Auftrag {nummer} fertig, "
                "Ausführer Claude, Laufzeit 10 s, Ergebnis ok\n")

    logdatei.with_suffix(".log.3").write_text(abschlusseintrag(5373, 3800))
    logdatei.write_text(abschlusseintrag(5374, 3600))
    # Die alten Prozesse begannen tatsächlich vor dem protokollierten Abschluss.
    (proc / "uptime").write_text("8000.00 0.00")
    for nummer in (5373, 5374, 5375):
        prozess(proc, nummer, "sleep", pid=PID + nummer)
    assert [p.nummer for p in register.abfragen()] == ["5374", "5375"]
    logdatei.write_text(abschlusseintrag(5374, 3800))
    assert [p.nummer for p in register.abfragen()] == ["5374", "5375"]
    assert [p.nummer for p in hg.Hintergrundregister(proc, logdatei).abfragen()] == ["5375"]
    signale.assert_not_called()


def test_eigene_prozessgruppe_verschwindet_auch_unter_linux(monkeypatch, tmp_path):
    import subprocess

    register = hg.Hintergrundregister()
    lauf = register.beginnen(5373)
    # Der Starter endet zuerst. Nur das eindeutig markierte Kind bleibt zurück.
    pid = int(subprocess.check_output(
        ["/bin/bash", "-c",
         "setsid sleep 20 </dev/null >/dev/null 2>&1 & pid=$!; "
         'while [[ $(cat "/proc/$pid/comm") != sleep ]]; do :; done; echo "$pid"'],
        env={**os.environ, **hg.auftragsmarkierung(lauf)}, cwd=tmp_path, timeout=5,
    ))
    signale = Mock(wraps=os.killpg)
    monkeypatch.setattr(os, "killpg", signale)
    try:
        assert [p.pid for p in register.abfragen() if p.auftragslauf == lauf.kennung] == [pid]
        assert register.abschliessen(lauf) == []
        signale.assert_called_once_with(pid, signal.SIGTERM)
        assert not any(p.auftragslauf == lauf.kennung for p in register.abfragen())
    finally:
        # Ausschließlich das von diesem Test gestartete Kind nachbereinigen.
        if any(p.pid == pid and p.auftragslauf == lauf.kennung for p in register.abfragen()):
            try:
                os.kill(pid, signal.SIGTERM)
            except ProcessLookupError:
                pass


def test_ausgabemonitor_endet_bei_offener_pipe():
    from threading import Event, Thread

    leser, schreiber = os.pipe()
    stopp = Event()
    signal_gelesen = Event()
    zeilen = []

    def lesen():
        with os.fdopen(leser, encoding="utf-8") as strom:
            for zeile in hg.monitor_zeilen(strom, stopp):
                zeilen.append(zeile)
                signal_gelesen.set()

    monitor = Thread(target=lesen, daemon=True)
    monitor.start()
    try:
        os.write(schreiber, "Ausgabe ä\r\n".encode())
        assert signal_gelesen.wait(timeout=2)
        stopp.set()
        monitor.join(timeout=2)
        assert not monitor.is_alive()
        assert zeilen == ["Ausgabe ä\n"]
    finally:
        os.close(schreiber)
        monitor.join(timeout=2)


@pytest.mark.parametrize("aenderung", ["weg", "neue Gruppe", "PID wiederverwendet"])
def test_veralteter_stand_verschwindet_beim_anzeigen(umgebung, aenderung):
    proc, _, register, _ = umgebung
    lauf = register.beginnen(5502)
    pfad = prozess(proc, lauf, "git")
    anzeige = hg.Hintergrund(register)
    assert register.hinweisprozesse(lauf)
    stand = anzeige.abfragen()
    assert stand.anzahl == 1
    shutil.rmtree(pfad)
    if aenderung == "neue Gruppe":
        prozess(proc, lauf, "git", gruppe=PID + 1)
    elif aenderung == "PID wiederverwendet":
        prozess(proc, lauf, "git", start=281)
    assert anzeige.anzeigestand(stand) == hg.Anzeigestand()


@pytest.mark.parametrize("vererbte_laufkennung", [False, True])
def test_sanduhr_testmarkierung_5177_folgt_dem_lebenden_sleep(umgebung, vererbte_laufkennung):
    proc, logdatei, register, signale = umgebung
    lauf = register.beginnen(5502)
    ende = datetime.fromtimestamp(JETZT - 3700).isoformat(sep=" ", timespec="milliseconds")
    logdatei.write_text(f"{ende} | INFO | cwb.fenster | Auftrag 5177 fertig, "
                        "Ausführer Codex, Laufzeit 10 s, Ergebnis ok\n")
    for pid in (PID, PID + 1):
        # Der Sanduhrtest setzt CWB_AUFTRAG neu und übernimmt die Elternumgebung.
        pfad = prozess(proc, 5177, "sleep", "12", pid=pid)
        if vererbte_laufkennung:
            with (pfad / "environ").open("ab") as umgebung_datei:
                umgebung_datei.write(f"\0CWB_AUFTRAGSLAUF={lauf.kennung}\0".encode())
        [eintrag] = register.abfragen()
        assert (eintrag.name, eintrag.pid, eintrag.gruppe, eintrag.auftragslauf) == (
            "Auftrag 5177 · sleep", pid, pid, lauf.kennung if vererbte_laufkennung else "",
        )
        assert not register.hinweisprozesse(lauf)
        shutil.rmtree(pfad)
        assert register.abfragen() == []
    assert register.abschliessen(lauf) == []
    signale.assert_not_called()


def test_kurzlebiger_codex_helfer_ohne_wrapper_hat_nur_historischen_befund(umgebung, monkeypatch):
    proc, _, register, signale = umgebung
    lauf, wurzel = codex_start(proc, register)
    helfer = prozess(proc, lauf, "bash", pid=PID + 1, elter=PID, sitzung=PID)
    register.ausfuehrer_erfassen(lauf, PID)
    assert [p.pid for p in register.abfragen()] == [PID + 1]
    shutil.rmtree(helfer)
    shutil.rmtree(wurzel)
    warten = Mock()
    monkeypatch.setattr(hg, "sleep", warten)
    [befund] = register.abschliessen(lauf)
    assert "EXIT= fehlt" in befund
    warten.assert_called_once_with(1)
    assert not register.hinweisprozesse(lauf)
    signale.assert_not_called()
