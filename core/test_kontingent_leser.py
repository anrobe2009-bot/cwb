"""Tests der Kontingent-Rechnung des Revolvers (Plan, Reserve, Rückkehrzeit)."""

import logging
from datetime import datetime, timedelta

import pytest

from core import kontingent_leser as kl
from core import revolver as rv

log = logging.getLogger("cwb.test_kontingent_leser")
Z = kl.ZEITZONE
JETZT = datetime(2026, 11, 24, 12, 0, tzinfo=Z)  # Dienstag


def test_tagesbudget_und_resttage():
    reset = datetime(2026, 11, 26, 10, 0)
    jetzt = datetime(2026, 11, 24, 12, 0)  # 1,92 Tage -> 2 Resttage
    assert rv.resttage(jetzt, reset) == 2
    assert rv.tagesbudget(30, jetzt, reset) == pytest.approx(70 / 2 + 5)
    assert rv.resttage(reset, reset) == 1


def test_plan_mit_reserve():
    reset = datetime(2026, 11, 26, 10, 0)
    jetzt = datetime(2026, 11, 24, 12, 0)
    soll = rv.woche_soll_aus_reset(jetzt, reset)  # ~72,6
    grenze = soll + 5 - 3
    assert rv.claude_darf_nach_plan(grenze - 0.1, 10, jetzt, reset, reserve=3)[0]
    assert not rv.claude_darf_nach_plan(grenze + 0.1, 10, jetzt, reset, reserve=3)[0]
    # Reserve zaehlt zusaetzlich zur Sitzungsgrenze 90
    assert rv.claude_darf_nach_plan(0, 86.9, jetzt, reset, reserve=3)[0]
    assert rv.claude_darf_nach_plan(0, 87.0, jetzt, reset, reserve=3) == (False, "Sitzung fast voll")


def test_chat_reserve_einstellung():
    assert rv.chat_reserve({}) == 5.0
    assert rv.chat_reserve({"chat_reserve_punkte_pro_tag": 6}) == 6.0
    assert rv.chat_reserve({"chat_reserve_punkte_pro_tag": "x"}) == 5.0


def test_rueckkehrzeit_prioritaet():
    jetzt = datetime(2026, 11, 24, 12, 0)
    assert rv.rueckkehrzeit(jetzt, "limit, try again in 2 hours") == jetzt + timedelta(hours=2)
    leser = datetime(2026, 11, 24, 17, 30)
    assert rv.rueckkehrzeit(jetzt, "", leser) == leser
    assert rv.rueckkehrzeit(jetzt, "", datetime(2026, 11, 24, 11, 0)) == jetzt + timedelta(minutes=30)
    assert rv.rueckkehrzeit(jetzt) == jetzt + timedelta(minutes=30)
    assert rv.rueckkehr_text(leser) == "Claude wieder ab 17:30"


def test_codex_nach_hinten_bei_null_prozent():
    r = rv.Revolver()
    jetzt = datetime(2026, 11, 24, 12, 0)
    assert r.anbieter_reihe(jetzt) == ["Claude", "Codex", "Ergo", "Kimi", "DeepSeek"]
    r.codex_woche_leer = True
    assert r.anbieter_reihe(jetzt) == ["Claude", "Ergo", "Kimi", "DeepSeek", "Codex"]
    r.codex_woche_leer = False
    assert r.anbieter_reihe(jetzt) == ["Claude", "Codex", "Ergo", "Kimi", "DeepSeek"]
