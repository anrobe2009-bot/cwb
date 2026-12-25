"""Prüft die Sanduhr im Ausgabekopf mit dem echten Qt-Timer."""

import os
from multiprocessing import get_context
import subprocess
import sys
from time import monotonic, sleep

import pytest
from PySide6.QtTest import QSignalSpy

from core import hintergrund
from core.test_fenster_schalter import werkbank


def _abgekoppelt_starten(pidsender):
    with pidsender:
        prozess = subprocess.Popen(
            ["sleep", "12"], cwd="/tmp", env={**os.environ, "CWB_AUFTRAG": "5177"},
            start_new_session=True, stdout=subprocess.DEVNULL,
        )
        pidsender.send(prozess.pid)


@pytest.mark.skipif(sys.platform != "linux", reason="Linux-Prozesserkennung")
def test_sanduhr_folgt_abgekoppeltem_prozess_nach_auftragsende(request, monkeypatch):
    # Andere markierte Prozesse können gleichzeitig für denselben Benutzer laufen.
    prozesse_lesen = hintergrund.prozesse_lesen
    monkeypatch.setattr(hintergrund, "prozesse_lesen", lambda: [
        prozess for prozess in prozesse_lesen() if prozess.name == "Auftrag 5177 · sleep"
    ])
    bank, app = request.getfixturevalue("werkbank")
    sanduhr = bank.hintergrundanzeige
    bank.show()
    takte = QSignalSpy(bank._sanduhr_uhr.timeout)
    assert 0 < bank._sanduhr_uhr.interval() <= 500
    assert sanduhr.sanduhr_schritt == 0

    def warte_auf(anzahl):
        text = f"⌛ Hintergrund: {anzahl}"
        ende = monotonic() + 6
        while sanduhr.text() != text and monotonic() < ende:
            app.processEvents()
            sleep(0.02)  # Der Linux-Leser muss zeitgleich Python ausführen können.
        assert sanduhr.text() == text

    # Der Starter endet, während sleep außerhalb des Projektordners weiterläuft.
    prozesse = get_context("spawn")
    empfang, sender = prozesse.Pipe(duplex=False)
    starter = prozesse.Process(target=_abgekoppelt_starten, args=(sender,))
    starter.start()
    pid = None
    try:
        assert empfang.poll(4)
        pid = empfang.recv()
        starter.join(timeout=3)
        assert starter.exitcode == 0
        bank._auftrag_laeuft = False
        warte_auf(1)
        assert sanduhr.accessibleName() == "Hintergrund: 1, aktiv"
        vorher = sanduhr.sanduhr_schritt
        assert takte.wait(1000)
        assert sanduhr.sanduhr_schritt != vorher
    finally:
        empfang.close()
        sender.close()
        if starter.is_alive():
            starter.terminate()
            starter.join(timeout=2)
        if pid is not None:
            try:
                os.kill(pid, 15)
            except ProcessLookupError:
                pass

    warte_auf(0)
    assert sanduhr.accessibleName() == "Hintergrund: 0, aus"
    assert sanduhr.sanduhr_schritt == 0


def test_warteschlange_aktiviert_hintergrund_nicht(werkbank):
    bank, _ = werkbank
    bank._warteschlange = [("Text", [], None, 5178, None, None, None,
                           "Eingabe", None, None, "")]
    bank._warteschlange_zeigen()
    assert bank.ausgabekopf.warteanzeige.text() == "Warteschlange 1"
    assert bank.hintergrundanzeige.accessibleName() == "Hintergrund: 0, aus"
    assert bank.hintergrundanzeige.sanduhr_schritt == 0
