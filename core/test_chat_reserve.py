"""Tests der gemessenen Chat-Reserve mit gefälschten Messreihen."""

import csv
import logging
from datetime import datetime, timedelta

from core import chat_reserve as cr

log = logging.getLogger("cwb.test_chat_reserve")
Z = cr.ZEITZONE


def _t(tag, stunde, minute=0):
    return datetime(2026, 11, tag, stunde, minute, tzinfo=Z)


def _messer(tmp_path):
    return cr.ChatMesser(tmp_path / "m.csv")


def _reihe(messer, tag, start, schritte):
    """Messungen alle 15 Minuten ab 9 Uhr; Wert steigt um die Schritte."""
    wert = start
    messer.messen(_t(tag, 9), wert)
    for i, d in enumerate(schritte, 1):
        wert += d
        messer.messen(_t(tag, 9, 0) + timedelta(minutes=15 * i), wert)
    return wert


def test_chat_allein_zaehlt_anstieg(tmp_path):
    m = _messer(tmp_path)
    _reihe(m, 20, 10, [1, 0, 2])
    assert m.tageswerte() == {_t(20, 9).date(): 3}


def test_chat_plus_cwb_lauf_zaehlt_nur_chat(tmp_path):
    m = _messer(tmp_path)
    m.messen(_t(20, 9), 10)
    m.messen(_t(20, 9, 15), 12)       # Chat +2
    m.claude_lauf_markieren()
    m.messen(_t(20, 9, 30), 20)       # Lauf mit Claude: +8 zaehlt nicht
    m.messen(_t(20, 9, 45), 21)       # Chat +1
    assert m.tageswerte()[_t(20, 9).date()] == 3
    quellen = [z["quelle"] for z in csv.DictReader(open(tmp_path / "m.csv"))]
    assert cr.QUELLE_LAUF in quellen and quellen.count(cr.QUELLE_CHAT) == 2


def test_wochenwechsel_zaehlt_nicht(tmp_path):
    m = _messer(tmp_path)
    m.messen(_t(20, 9), 95)
    assert m.messen(_t(20, 10), 2) is None
    assert m.tageswerte() == {}


def test_zu_wenige_daten_startwert(tmp_path):
    m = _messer(tmp_path)
    _reihe(m, 20, 0, [9])             # nur ein Tag
    jetzt = _t(22, 12)
    assert m.gemessene_reserve(jetzt) is None
    assert cr.reserve_info({}, m, jetzt) == (5.0, "Startwert")


def test_heute_zaehlt_nicht_mit(tmp_path):
    m = _messer(tmp_path)
    _reihe(m, 20, 0, [4])
    _reihe(m, 21, 4, [4])
    assert m.gemessene_reserve(_t(21, 20)) is None   # nur ein abgeschlossener Tag


def test_median_aufgerundet_mindestens_fuenf(tmp_path):
    m = _messer(tmp_path)
    for tag, schritt in ((17, 3), (18, 8), (19, 9), (20, 10)):
        _reihe(m, tag, 0, [schritt])
    # Median(3, 8, 9, 10) = 8,5 -> 9
    assert cr.reserve_info({}, m, _t(21, 8)) == (9.0, "gemessen")
    klein = _messer(tmp_path / "k")
    for tag in (19, 20):
        _reihe(klein, tag, 0, [1])
    assert cr.reserve_info({}, klein, _t(21, 8)) == (5.0, "gemessen")


def test_nur_letzte_fuenf_tage(tmp_path):
    m = _messer(tmp_path)
    _reihe(m, 5, 0, [40])             # zu alt
    for tag in (18, 19):
        _reihe(m, tag, 0, [6])
    assert cr.reserve_info({}, m, _t(21, 8))[0] == 6.0


def test_manueller_wert_hat_vorrang(tmp_path):
    m = _messer(tmp_path)
    for tag in (19, 20):
        _reihe(m, tag, 0, [9])
    assert cr.reserve_info({"chat_reserve_punkte_pro_tag": 4}, m, _t(21, 8)) == (4.0, "fest")
    assert cr.reserve_info({"chat_reserve_punkte_pro_tag": 0}, m, _t(21, 8))[1] == "gemessen"


def test_statuszeile():
    assert cr.reserve_text(6.0, "gemessen") == "Chat-Reserve 6 Punkte, gemessen"
    assert cr.reserve_text(4.0, "fest") == "Chat-Reserve 4 Punkte, fest"
