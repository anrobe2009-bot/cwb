"""Tests der Claude-Limits aus dem Ratenlimit-Ereignis (gefälschte Ereignisse,
keine echten Fremdaufrufe, Datei im Temp-Ordner)."""

import json
import logging
from datetime import datetime, timedelta, timezone

import pytest

from core import claude_limits as cl
from core import kontingent_leser as kl

log = logging.getLogger("cwb.test_claude_limits")
Z = cl.ZEITZONE
JETZT = datetime(2026, 11, 24, 12, 0, tzinfo=Z)  # Dienstag


def _roh(typ="five_hour", status="allowed", auslastung=None, bis=None):
    bis = bis or JETZT + timedelta(hours=3)
    return {"status": status, "rate_limit_type": typ, "utilization": auslastung,
            "resets_at": bis.timestamp()}


def test_allowed_ohne_auslastung_wird_gemerkt_ohne_prozent(tmp_path):
    datei = tmp_path / "kontingent.json"
    assert cl.festhalten(_roh(), JETZT, datei)
    eintrag = json.loads(datei.read_text())["sdk"]["five_hour"]
    assert eintrag["quelle"] == "sdk" and eintrag["status"] == "allowed"
    assert eintrag["utilization"] is None
    assert eintrag["resets_at"] == "2026-11-24T15:00:00+01:00"
    assert eintrag["gemessen"] == "2026-11-24T12:00:00+01:00"
    assert set(eintrag) == {"quelle", "typ", "status", "utilization", "resets_at", "gemessen"}
    assert cl.weiche(eintrag, JETZT) == (None, "")
    assert cl.sitzung_stand(cl.laden(datei), JETZT)[0] is None  # nie geraten


def test_warnung_097_pausiert_bis_resets_at(tmp_path):
    datei = tmp_path / "k.json"
    cl.festhalten(_roh(status="allowed_warning", auslastung=0.97), JETZT, datei)
    bis, grund = cl.weiche(cl.laden(datei)["five_hour"], JETZT)
    assert bis == JETZT + timedelta(hours=3) and "Warnung" in grund
    assert cl.sitzung_stand(cl.laden(datei), JETZT)[0] == pytest.approx(97)


def test_auslastung_ab_090_pausiert_auch_bei_allowed():
    eintrag = cl.eintrag_bilden(_roh(auslastung=0.90), JETZT)
    assert cl.weiche(eintrag, JETZT)[0] is not None
    eintrag = cl.eintrag_bilden(_roh(auslastung=0.89), JETZT)
    assert cl.weiche(eintrag, JETZT) == (None, "")


def test_rejected_pause_bis_resets_at_und_nach_ablauf_frei():
    eintrag = cl.eintrag_bilden(_roh(status="rejected"), JETZT)
    assert cl.weiche(eintrag, JETZT)[0] == JETZT + timedelta(hours=3)
    assert cl.weiche(eintrag, JETZT + timedelta(hours=4)) == (None, "")


def test_seven_day_warnung_078_sperrt_nicht(tmp_path):
    datei = tmp_path / "k.json"
    bis = JETZT + timedelta(days=2)
    cl.festhalten(_roh("seven_day", "allowed_warning", 0.78, bis), JETZT, datei)
    fenster = cl.laden(datei)
    assert cl.weiche(fenster["seven_day"], JETZT) == (None, "")
    assert cl.pause_aus_datei(JETZT, datei) == (None, "")
    assert cl.woche_warnung(fenster, JETZT) == (True, pytest.approx(78))
    assert cl.warnung_text(78.0) == "Woche Warnung 78 %"
    stand = cl.woche_stand(fenster, {}, JETZT)
    assert stand.art == "gemessen" and stand.prozent == pytest.approx(78) and stand.reset == bis


def test_seven_day_092_sperrt_nicht_aber_warnt():
    eintrag = cl.eintrag_bilden(_roh("seven_day", "allowed", 0.92, JETZT + timedelta(days=2)), JETZT)
    assert cl.weiche(eintrag, JETZT) == (None, "")
    assert cl.woche_warnung({"seven_day": eintrag}, JETZT)[0] is True
    unter = cl.eintrag_bilden(_roh("seven_day", "allowed", 0.89, JETZT + timedelta(days=2)), JETZT)
    assert cl.woche_warnung({"seven_day": unter}, JETZT) == (False, None)


def test_seven_day_rejected_sperrt_bis_resets_at():
    bis = JETZT + timedelta(days=2)
    eintrag = cl.eintrag_bilden(_roh("seven_day", "rejected", None, bis), JETZT)
    assert cl.weiche(eintrag, JETZT) == (bis, "Woche: Limit erreicht")
    assert cl.weiche(eintrag, bis + timedelta(minutes=1)) == (None, "")
    assert cl.woche_warnung({"seven_day": eintrag}, JETZT) == (False, None)  # sperrt schon
    # Modellbezogener Wochen-Typ zählt wie die Woche
    opus = cl.eintrag_bilden(_roh("seven_day_opus", "rejected", None, bis), JETZT)
    assert cl.weiche(opus, JETZT)[0] == bis
    warn = cl.eintrag_bilden(_roh("seven_day_opus", "allowed_warning", 0.8, bis), JETZT)
    assert cl.weiche(warn, JETZT) == (None, "")


def test_warnung_ohne_zahl_und_abgelaufene_warnung():
    eintrag = cl.eintrag_bilden(_roh("seven_day", "allowed_warning", None, JETZT + timedelta(days=1)), JETZT)
    assert cl.woche_warnung({"seven_day": eintrag}, JETZT) == (True, None)
    assert cl.warnung_text(None) == "Woche Warnung"
    assert cl.woche_warnung({"seven_day": eintrag}, JETZT + timedelta(days=2)) == (False, None)


def test_tagesbudget_bei_warnung_ohne_puffer():
    stand = cl.WocheStand(80.0, datetime(2026, 11, 26, 10, 0, tzinfo=Z), "gemessen")
    normal = cl.tagesbudget(stand, JETZT)
    warn = cl.tagesbudget(stand, JETZT, warnung=True)
    assert normal == pytest.approx(20 / 2 + 5) and warn == pytest.approx(20 / 2)
    geschaetzt = cl.woche_stand({}, {}, JETZT)
    assert cl.tagesbudget(geschaetzt, JETZT) == pytest.approx((100 - geschaetzt.prozent) / 2 + 5)


def test_plan_bei_wochenwarnung_ohne_puffer():
    from core import revolver as rv
    jetzt = datetime(2026, 11, 24, 12, 0)
    reset = datetime(2026, 11, 26, 10, 0)
    soll = rv.woche_soll_aus_reset(jetzt, reset)
    ist = soll + 2     # innerhalb Soll + 5 - Reserve 3, aber über Soll ohne Puffer
    assert rv.claude_darf_nach_plan(ist, 10, jetzt, reset, reserve=0)[0]
    assert not rv.claude_darf_nach_plan(ist, 10, jetzt, reset, puffer=0, reserve=0)[0]


def test_datei_mit_fremdfeldern_wird_nicht_beschrieben(tmp_path):
    datei = tmp_path / "k.json"
    datei.write_text(json.dumps({"api_key": "geheim", "codex": {}}))
    assert cl.festhalten(_roh(), JETZT, datei) is False
    assert json.loads(datei.read_text()) == {"api_key": "geheim", "codex": {}}


def test_modelltypen_landen_im_wochenfenster(tmp_path):
    datei = tmp_path / "k.json"
    cl.festhalten(_roh("seven_day_opus", "allowed", 0.5, JETZT + timedelta(days=2)), JETZT, datei)
    assert cl.laden(datei)["seven_day"]["typ"] == "seven_day_opus"


def test_pause_aus_datei_nimmt_die_spaeteste(tmp_path):
    datei = tmp_path / "k.json"
    cl.festhalten(_roh(status="rejected"), JETZT, datei)
    cl.festhalten(_roh("seven_day", "rejected", None, JETZT + timedelta(days=1)), JETZT, datei)
    bis, grund = cl.pause_aus_datei(JETZT, datei)
    assert bis == (JETZT + timedelta(days=1)).astimezone().replace(tzinfo=None)
    assert grund.startswith("Woche")


def test_andere_schluessel_der_datei_bleiben(tmp_path):
    datei = tmp_path / "k.json"
    datei.write_text(json.dumps({"codex": {"woche_prozent": 33}, "quelle": "browser"}))
    cl.festhalten(_roh(), JETZT, datei)
    inhalt = json.loads(datei.read_text())
    assert inhalt["codex"] == {"woche_prozent": 33} and inhalt["quelle"] == "browser"


@pytest.mark.parametrize("roh", [
    None, "kaputt", {}, {"status": "allowed"}, {"rate_limit_type": "five_hour"},
    {"status": "boese", "rate_limit_type": "five_hour"},
    {"status": "allowed", "rate_limit_type": "monat"},
])
def test_kaputte_zeile_wird_ignoriert(tmp_path, roh):
    datei = tmp_path / "k.json"
    assert cl.festhalten(roh, JETZT, datei) is False
    assert not datei.exists()


def test_kaputte_einzelfelder_werden_none(tmp_path):
    eintrag = cl.eintrag_bilden({"status": "allowed", "rate_limit_type": "five_hour",
                                 "utilization": "viel", "resets_at": "gestern"}, JETZT)
    assert eintrag["utilization"] is None and eintrag["resets_at"] is None
    assert cl.eintrag_bilden(_roh(auslastung=1.7), JETZT)["utilization"] is None
    assert cl.weiche(eintrag, JETZT) == (None, "")


def test_kaputte_datei_wird_nicht_ueberschrieben(tmp_path):
    datei = tmp_path / "k.json"
    datei.write_text("{kaputt")
    assert cl.festhalten(_roh(), JETZT, datei) is False
    assert datei.read_text() == "{kaputt" and cl.laden(datei) == {}


# ------------------------------------------------------------------ Woche

def test_wochenbeginn_donnerstag_10_uhr_berlin():
    assert cl.wochenbeginn(JETZT) == datetime(2026, 11, 19, 10, 0, tzinfo=Z)
    donnerstag_9 = datetime(2026, 11, 26, 9, 0, tzinfo=Z)
    assert cl.wochenbeginn(donnerstag_9) == datetime(2026, 11, 19, 10, 0, tzinfo=Z)
    assert cl.wochenbeginn(datetime(2026, 11, 26, 10, 0, tzinfo=Z)).day == 26


def test_soll_prozent_nach_uhr():
    # Dienstag 12:00 = 5 Tage 2 Stunden = 122 Stunden seit Donnerstag 10:00
    assert cl.woche_soll(JETZT) == pytest.approx(122 / 168 * 100)
    assert cl.woche_soll(datetime(2026, 11, 26, 10, 0, tzinfo=Z)) == pytest.approx(0)
    # UTC-Eingabe ergibt dasselbe wie Berlin
    assert cl.woche_soll(JETZT.astimezone(timezone.utc)) == pytest.approx(122 / 168 * 100)


def test_soll_ueber_sommerzeitwechsel_zaehlt_echte_stunden():
    beginn = datetime(2026, 10, 22, 10, 0, tzinfo=Z)         # Do vor dem Wechsel (+02:00)
    jetzt = datetime(2026, 10, 27, 10, 0, tzinfo=Z)          # Di danach (+01:00)
    assert cl.wochenbeginn(jetzt) == beginn
    assert cl.woche_soll(jetzt) == pytest.approx(121 / 168 * 100)  # 5 Tage + 1 h Zeitumstellung
    fruehjahr = datetime(2026, 3, 30, 10, 0, tzinfo=Z)
    assert cl.woche_soll(fruehjahr) == pytest.approx(95 / 168 * 100)


def test_woche_geschaetzt_wenn_nichts_gemessen():
    stand = cl.woche_stand({}, {}, JETZT)
    assert stand.art == "geschaetzt" and not stand.gemessen
    assert stand.prozent == pytest.approx(122 / 168 * 100)
    assert stand.reset == datetime(2026, 11, 26, 10, 0, tzinfo=Z)
    assert cl.stand_text(stand) == "Woche geschätzt 73 %"
    # allowed ohne utilization liefert keinen Messwert
    fenster = {"seven_day": cl.eintrag_bilden(_roh("seven_day"), JETZT)}
    assert cl.woche_stand(fenster, {}, JETZT).art == "geschaetzt"


def test_gemessener_wert_nach_ablauf_wird_wieder_geschaetzt():
    eintrag = cl.eintrag_bilden(_roh("seven_day", "allowed", 0.4, JETZT + timedelta(hours=1)), JETZT)
    assert cl.woche_stand({"seven_day": eintrag}, {}, JETZT).art == "gemessen"
    spaeter = JETZT + timedelta(hours=2)
    assert cl.woche_stand({"seven_day": eintrag}, {}, spaeter).art == "geschaetzt"


def test_manueller_wert_hat_vorrang_und_wird_nach_24_stunden_veraltet():
    werte = {"claude_woche_manuell": 40, "claude_woche_manuell_zeit": JETZT.isoformat()}
    messung = {"seven_day": cl.eintrag_bilden(_roh("seven_day", "allowed", 0.7, JETZT + timedelta(days=3)), JETZT)}
    stand = cl.woche_stand(messung, werte, JETZT + timedelta(hours=23))
    assert (stand.art, stand.prozent) == ("manuell", 40)
    spaeter = JETZT + timedelta(hours=25)
    # veraltet: frische Messung gewinnt, ohne Messung bleibt er mit Kennzeichnung
    assert cl.woche_stand(messung, werte, spaeter).art == "gemessen"
    alt = cl.woche_stand({}, werte, spaeter)
    assert (alt.art, alt.prozent) == ("manuell_veraltet", 40)
    assert "veraltet" in cl.stand_text(alt)
    assert cl.woche_stand({}, {"claude_woche_manuell": 40}, JETZT).art == "manuell_veraltet"
    assert cl.woche_stand({}, {"claude_woche_manuell": 0}, JETZT).art == "geschaetzt"


# ------------------------------------------------------------------ Leser

def _leser(fenster, werte=None, uhr=None):
    return kl.KontingentLeser(uhr=uhr or (lambda: JETZT), fenster_quelle=lambda: fenster,
                              werte_quelle=lambda: werte or {})


def test_leser_ohne_ereignis_schaetzt_und_kennzeichnet():
    leser = _leser({})
    m = leser.claude_lesen()
    assert m.werte.woche_art == "geschaetzt" and m.werte.sitzung_prozent is None
    assert m.gemessen is None            # nie als gemessen ausgegeben
    assert leser.claude_text() == "Woche geschätzt 73 %"
    assert leser.claude_pause() == (None, "")
    assert leser.fehlertext() == ""


def test_leser_wochenwarnung_nur_statuszeile_keine_pause():
    bis = JETZT + timedelta(days=2)
    fenster = {"seven_day": cl.eintrag_bilden(_roh("seven_day", "allowed_warning", 0.78, bis), JETZT)}
    leser = _leser(fenster)
    leser.claude_lesen()
    assert leser.claude_pause() == (None, "")
    assert leser.claude_woche_warnung()[0] is True
    assert leser.claude_text() == "Woche Warnung 78 %"


def test_leser_warnung_gibt_pause_und_rueckkehrzeit():
    fenster = {"five_hour": cl.eintrag_bilden(_roh(status="allowed_warning", auslastung=0.97), JETZT)}
    leser = _leser(fenster)
    m = leser.claude_lesen()
    assert m.werte.sitzung_prozent == pytest.approx(97)
    bis, grund = leser.claude_pause()
    assert bis == (JETZT + timedelta(hours=3)).astimezone().replace(tzinfo=None)


def test_leser_gemessene_woche_hat_messzeit():
    fenster = {"seven_day": cl.eintrag_bilden(_roh("seven_day", "allowed", 0.5, JETZT + timedelta(days=2)), JETZT)}
    m = _leser(fenster).claude_lesen()
    assert m.werte.woche_art == "gemessen" and m.werte.woche_prozent == pytest.approx(50)
    assert m.gemessen == JETZT


def test_leser_fehler_in_quelle_meldet_grund_statt_zu_raten():
    def kaputt():
        raise ValueError("kaputt")
    leser = kl.KontingentLeser(uhr=lambda: JETZT, fenster_quelle=kaputt)
    m = leser.claude_lesen()
    assert m.werte is None and "unerwarteter Fehler" in leser.fehlertext()


def test_kein_browser_mehr_im_leser():
    assert not hasattr(kl, "seitentext_holen") and not hasattr(kl, "anmeldefenster_oeffnen")
    assert not hasattr(kl.KontingentLeser, "konten_anmelden")
