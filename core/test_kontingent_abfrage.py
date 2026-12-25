"""Simulierter Takt, ohne externe Prozesse oder Anbieterzugriff."""

import json
import subprocess
from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from core import claude_limits as cl, codex_limits as cx
from core import kontingent_abfrage as ab, kontingent_leser as kl

JETZT = datetime(2026, 12, 15, 12, 19, tzinfo=kl.ZEITZONE)
LIMITS = {"five_hour": {"utilization": 6, "resets_at": "2026-12-15T12:20:00Z"},
          "seven_day": {"utilization": 52, "resets_at": "2026-12-17T10:00:00+01:00"}}


def test_nur_steueranfrage(monkeypatch):
    antwort = {"type": "control_response", "response": {
        "request_id": "cwb-usage", "subtype": "success", "response": {"rate_limits": LIMITS}}}
    lauf = Mock(return_value=SimpleNamespace(stdout=json.dumps(antwort)))
    monkeypatch.setattr(ab.subprocess, "run", lauf)
    assert ab.claude() == LIMITS
    assert json.loads(lauf.call_args.kwargs["input"]) == {
        "type": "control_request", "request_id": "cwb-usage",
        "request": {"subtype": "get_usage", "skip_behaviors": True}}
    lauf.side_effect = subprocess.TimeoutExpired("claude", 20)
    with pytest.raises(ab.Messfehler, match="20 Sekunden"):
        ab.claude()


def test_takt_fehler_und_erholung(monkeypatch, tmp_path):
    pfad = tmp_path / "kontingent.json"
    monkeypatch.setattr(cl, "datei", lambda: pfad)
    sekunden = 0
    monkeypatch.setattr(kl, "time", SimpleNamespace(monotonic=lambda: sekunden))
    fehler = ab.Messfehler("Die Quelle antwortet nicht.")
    claude = Mock(side_effect=[LIMITS, fehler, LIMITS])
    router = Mock(side_effect=[{"verbrauch": 1}, fehler, {"verbrauch": 2}])
    monkeypatch.setattr(ab, "claude", claude)
    monkeypatch.setattr(ab, "openrouter", router)
    reset = JETZT + timedelta(hours=2)
    codex = Mock(return_value=cx.CodexStand(
        JETZT, cx.Fenster(66, reset, False), cx.Fenster(42, reset, False)))
    leser = kl.KontingentLeser(uhr=lambda: JETZT + timedelta(seconds=sekunden),
                                codex_quelle=codex)
    def warten(dauer):
        nonlocal sekunden
        assert dauer == 60
        if sekunden == 300:
            assert leser.router.gemessen == JETZT
            assert leser.router.fehler == str(fehler)
            assert leser.abfragefehler["seven_day"] == str(fehler)
            a, b = cl.reserve_freigabe({}, leser._uhr())[2]
            assert a.gemessen == b.gemessen == JETZT
            assert a.reset.astimezone(kl.ZEITZONE).hour == 13
            assert (a.auslastung, b.auslastung) == (.06, .52)
        sekunden += dauer
        if sekunden > 600:
            leser.stoppen()
    monkeypatch.setattr(leser._lauf, "wait", warten)
    monkeypatch.setattr(kl.threading, "Thread", lambda target, **kw: SimpleNamespace(start=target))
    leser.starten()
    assert codex.call_count == 11
    assert claude.call_count == router.call_count == 3
    assert not leser.abfragefehler and not leser.router.fehler
    assert leser.router.gemessen == JETZT + timedelta(minutes=10)
    assert leser.werte("claude").gemessen == leser.router.gemessen
    assert leser.werte("claude").werte.woche_prozent == 52
    assert "66 % verbraucht, 34 % übrig" in leser.codex_anzeige()
    assert "42 % verbraucht, 58 % übrig" in leser.codex_anzeige()


def test_teilantwort_und_sdk_sperre(monkeypatch, tmp_path):
    monkeypatch.setattr(cl, "datei", lambda: tmp_path / "kontingent.json")
    reset = JETZT + timedelta(hours=1)
    assert cl.festhalten({"rate_limit_type": "five_hour", "status": "rejected",
                          "resets_at": reset.timestamp()}, JETZT)
    cl.verbrauch_speichern(LIMITS, JETZT)
    spaeter = JETZT + timedelta(minutes=5)
    cl.verbrauch_speichern(dict(LIMITS, seven_day={"utilization": 101}), spaeter)
    a, b = cl.reserve_freigabe({}, spaeter)[2]
    assert (a.gemessen, b.gemessen) == (spaeter, JETZT)
    assert cl.sdk_ablehnung(spaeter) == cl.lokal_naiv(reset)
