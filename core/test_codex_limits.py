"""Tests der Codex-Limits aus gefälschten rollout-Dateien (nie echte ~/.codex-Dateien)."""

import json
import logging
from datetime import datetime, timedelta, timezone

import pytest

from core import codex_limits as cl
from core import kontingent_leser as kl
from core import revolver as rv

log = logging.getLogger("cwb.test_codex_limits")
Z = cl.ZEITZONE
JETZT = datetime(2026, 11, 24, 12, 0, tzinfo=Z)


def _ts(zeit):
    return int(zeit.timestamp())


def _zeile(messung, fuenf, woche, typ="token_count"):
    """fuenf/woche = (Prozent, Rücksetzzeit)."""
    return json.dumps({
        "timestamp": messung.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z"),
        "type": "event_msg",
        "payload": {"type": typ, "info": None, "rate_limits": {
            "limit_id": "codex",
            "primary": {"used_percent": fuenf[0], "window_minutes": 300,
                        "resets_at": _ts(fuenf[1])},
            "secondary": {"used_percent": woche[0], "window_minutes": 10080,
                          "resets_at": _ts(woche[1])}}}})


def _datei(wurzel, zeilen, name="rollout-2026-11-24T09-00-00-abc.jsonl", tag="24"):
    ordner = wurzel / "2026" / "11" / tag
    ordner.mkdir(parents=True, exist_ok=True)
    (ordner / name).write_text("\n".join(zeilen) + "\n", encoding="utf-8")


def test_aktueller_eintrag_ist_mindestwert(tmp_path):
    messung = JETZT - timedelta(minutes=20)
    _datei(tmp_path, [_zeile(messung, (4.0, JETZT + timedelta(hours=3)),
                             (60.0, JETZT + timedelta(days=2)))])
    stand = cl.lesen(tmp_path, JETZT)
    assert stand.gemessen == messung and not stand.alt(JETZT)
    assert stand.fuenf.prozent == 4.0 and not stand.fuenf.abgeleitet
    assert stand.woche.prozent == 60.0 and "Mindestwert" in stand.woche.quelle()
    assert stand.woche.reset == JETZT + timedelta(days=2)
    assert stand.woche.reset.tzinfo == Z
    assert not cl.woche_leer(stand, JETZT)


def test_resets_at_vergangen_gilt_als_null_abgeleitet(tmp_path):
    messung = JETZT - timedelta(days=3)
    _datei(tmp_path, [_zeile(messung, (4.0, JETZT - timedelta(days=2, hours=20)),
                             (97.0, JETZT - timedelta(hours=1)))])
    stand = cl.lesen(tmp_path, JETZT)
    assert stand.fuenf.prozent == 0 and stand.fuenf.abgeleitet
    assert stand.woche.prozent == 0 and "abgeleitet aus Rücksetzzeit" in stand.woche.quelle()
    assert stand.alt(JETZT) and not cl.woche_leer(stand, JETZT)


def test_wochenlimit_97_prozent_ist_leer_bis_reset(tmp_path):
    reset = JETZT + timedelta(hours=4, minutes=28)
    _datei(tmp_path, [_zeile(JETZT - timedelta(hours=1), (4.0, JETZT + timedelta(hours=2)),
                             (97.0, reset))])
    stand = cl.lesen(tmp_path, JETZT)
    assert cl.woche_leer(stand, JETZT)
    assert not cl.woche_leer(stand, reset + timedelta(minutes=1))  # danach wieder frei
    r = rv.Revolver()
    r.codex_woche_leer = True
    assert r.anbieter_reihe(JETZT.replace(tzinfo=None))[-1] == "Codex"
    assert rv.codex_rueckkehr_text(reset) == "Codex wieder ab 16:28"


def test_grenze_95_prozent(tmp_path):
    _datei(tmp_path, [_zeile(JETZT, (1.0, JETZT + timedelta(hours=1)),
                             (94.9, JETZT + timedelta(days=1)))])
    assert not cl.woche_leer(cl.lesen(tmp_path, JETZT), JETZT)
    _datei(tmp_path, [_zeile(JETZT, (1.0, JETZT + timedelta(hours=1)),
                             (95.0, JETZT + timedelta(days=1)))])
    assert cl.woche_leer(cl.lesen(tmp_path, JETZT), JETZT)


def test_keine_datei_vorhanden(tmp_path):
    with pytest.raises(cl.CodexFehler, match="Keine Codex-Sitzungsdateien"):
        cl.lesen(tmp_path / "gibt_es_nicht", JETZT)
    with pytest.raises(cl.CodexFehler, match="Keine Codex-Sitzungsdateien"):
        cl.lesen(tmp_path, JETZT)


def test_kaputte_zeile_wird_uebersprungen(tmp_path):
    gut = _zeile(JETZT - timedelta(minutes=5), (10.0, JETZT + timedelta(hours=1)),
                 (20.0, JETZT + timedelta(days=1)))
    kaputt = '{"timestamp": "2026-11-24T10:00:00.000Z", "payload": {"rate_limits": {"prim'
    _datei(tmp_path, [gut, kaputt, "kein json rate_limits", ""])
    assert cl.lesen(tmp_path, JETZT).woche.prozent == 20.0


def test_nur_kaputte_zeilen_ohne_messung(tmp_path):
    _datei(tmp_path, ['{"rate_limits": kaputt', _zeile(
        JETZT, (1.0, JETZT), (1.0, JETZT), typ="agent_message")])
    with pytest.raises(cl.CodexFehler, match="keine Limit-Messung"):
        cl.lesen(tmp_path, JETZT)


def test_juengste_zeile_der_juengsten_datei_gewinnt(tmp_path):
    alt = _zeile(JETZT - timedelta(hours=5), (1.0, JETZT + timedelta(hours=1)),
                 (10.0, JETZT + timedelta(days=1)))
    neu1 = _zeile(JETZT - timedelta(hours=2), (2.0, JETZT + timedelta(hours=1)),
                  (30.0, JETZT + timedelta(days=1)))
    neu2 = _zeile(JETZT - timedelta(hours=1), (3.0, JETZT + timedelta(hours=1)),
                  (40.0, JETZT + timedelta(days=1)))
    _datei(tmp_path, [alt], name="rollout-2026-11-23T08-00-00-a.jsonl", tag="23")
    _datei(tmp_path, [neu1, neu2])
    assert cl.lesen(tmp_path, JETZT).woche.prozent == 40.0


def test_leser_haelt_codex_ohne_browser_und_ohne_anmeldefehler(tmp_path):
    _datei(tmp_path, [_zeile(JETZT - timedelta(minutes=1), (4.0, JETZT + timedelta(hours=1)),
                             (97.0, JETZT + timedelta(hours=5)))])
    leser = kl.KontingentLeser(
        uhr=lambda: JETZT,
        codex_quelle=lambda jetzt: cl.lesen(tmp_path, jetzt))
    m = leser.codex_lesen()
    assert not m.fehler
    assert leser.codex_text() == f"Codex wieder ab {JETZT + timedelta(hours=5):%H:%M}"
    assert "angemeldet" not in leser.fehlertext()


def test_leser_codex_fehler_meldet_nie_nicht_angemeldet(tmp_path):
    leser = kl.KontingentLeser(uhr=lambda: JETZT,
                               codex_quelle=lambda jetzt: cl.lesen(tmp_path, jetzt))
    m = leser.codex_lesen()
    assert m.werte is None and "Codex-Sitzungsdateien" in m.fehler
    assert "angemeldet" not in m.fehler.lower() and "angemeldet" not in leser.fehlertext()
    assert leser.codex_text() == ""
