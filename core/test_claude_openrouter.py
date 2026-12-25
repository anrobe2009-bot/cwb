"""Claude-OpenRouter-Zugang, Startwechsel und USD-Grenzen mit Attrappen."""

import asyncio
import logging
import os
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

import pytest

from core import claude_openrouter as router
from core.test_sitzung_linux import instanz_erzeugen, sitzung_laden


ATTRAPPE = "sk-or-attrappe-geheim"
BAUEN = ("#CODE#\nBauauftrag: bauen\n"
         "Werkzeuge: Lesen im Projekt, Bauen und Testen\nBuild starten")
LEER = {"kontingent": {"quelle": "RateLimitEvent (Claude Agent SDK), status=rejected"}}
CODE = "Werkzeuge: Lesen im Projekt, Ändern im Projekt\nCode ändern"


@pytest.fixture
def budget(monkeypatch):
    async def direkt(funktion, *args):
        return funktion(*args)

    monkeypatch.setattr(router.asyncio, "to_thread", direkt)
    monkeypatch.setattr(router.bauer_extern, "_schluessel_lesen", lambda _: ATTRAPPE)
    return router.Budget({router.TAG_USD: 3})


def test_cli_optionen_und_ausgabe_ohne_schluessel_im_log(budget, caplog):
    sitzung = instanz_erzeugen(sitzung_laden())
    with patch("shutil.which", return_value="/attrappe/claude"):
        normal = sitzung._einstellungen()
        sitzung.openrouter = budget
        bezahlt = sitzung._einstellungen()

    assert bezahlt.cli_path == normal.cli_path
    assert bezahlt.settings == normal.settings
    assert bezahlt.disallowed_tools == normal.disallowed_tools
    assert bezahlt.hooks.keys() == normal.hooks.keys()
    assert bezahlt.can_use_tool == normal.can_use_tool
    assert bezahlt.env["ANTHROPIC_AUTH_TOKEN"] == ATTRAPPE
    assert bezahlt.env["ANTHROPIC_API_KEY"] == ""
    assert bezahlt.env["ANTHROPIC_BASE_URL"] == "https://openrouter.ai/api"
    assert bezahlt.env["ANTHROPIC_MODEL"] == router.STANDARD_MODELL
    assert ATTRAPPE not in os.environ.values()
    sitzung.fehlerstrom.aufnehmen.side_effect = logging.warning
    bezahlt.stderr("Ausgabe mit " + ATTRAPPE)
    sdk_logger = logging.getLogger("claude_agent_sdk.attrappe")
    with budget.sdk_log_schuetzen():
        sdk_logger.warning("HTTP-Fehler mit %s", ATTRAPPE)
    assert ATTRAPPE not in caplog.text
    assert caplog.text.count("[geschwärzt]") == 2


def test_ausweichregel():
    assert router.wechselgrund(BAUEN, LEER)
    for bedarf in ("installieren", "dienstneustart", "fehlersuche"):
        assert router.wechselgrund(BAUEN.replace("Bauauftrag: bauen", f"Bauauftrag: {bedarf}"),
                                   LEER)
    assert not router.wechselgrund(BAUEN, {"kontingent": {"quelle": "Fehlertext: overloaded"}})
    assert not router.wechselgrund(BAUEN, {"fehler": "Die Sitzung hat keine Antwort geliefert."})
    assert not router.wechselgrund(BAUEN, {"verbindungsfehler": True})
    assert not router.wechselgrund("#RUN#\nmake", LEER)
    assert not router.wechselgrund(CODE, LEER)
    assert not router.wechselgrund(BAUEN.replace("Bauauftrag: bauen\n", ""), LEER)
    assert not router.wechselgrund(BAUEN, {**LEER, "abgebrochen": True})
    assert not router.wechselgrund(BAUEN, {**LEER, "ausfuehrer": router.NAME})


def test_modellauswahl_mit_bisheriger_sonnet_einstellung():
    werte = {"claude_openrouter_modell": "anthropic/claude-sonnet-4.6"}
    assert router.modell(werte) == router.STANDARD_MODELL
    werte[router.STARTMODELL] = router.SONNET
    assert router.modell(werte) == "anthropic/claude-sonnet-4.6"
    for familie, (schluessel, _) in router.MODELLFELDER.items():
        with pytest.raises(ValueError, match=familie):
            router.modell({schluessel: "anthropic/claude-opus-4.6"}, familie)


def _antwort(gesamt, heute):
    return SimpleNamespace(status_code=200, json=lambda: {"data": {
        "usage": gesamt, "usage_daily": heute}})


def test_kostenbremse_je_auftrag(monkeypatch, budget):
    get = Mock(side_effect=[_antwort("4.1", "1"), _antwort("5.1", "2")])
    monkeypatch.setattr(router.requests, "get", get)

    async def pruefen():
        assert await budget.pruefen(sofort=True) == ""
        assert "Auftragslimit" in await budget.pruefen(sofort=True)
        assert budget.kosten == Decimal("1")
        assert "Auftragslimit" in await budget.pruefen()

    asyncio.run(pruefen())
    assert get.call_count == 2
    assert get.call_args.args == ("https://openrouter.ai/api/v1/key",)
    assert get.call_args.kwargs["headers"] == {"Authorization": f"Bearer {ATTRAPPE}"}


def test_tageslimit_genau_an_der_grenze(monkeypatch, budget):
    monkeypatch.setattr(router.requests, "get", Mock(return_value=_antwort(21, 3)))
    assert "Tageslimit" in asyncio.run(budget.pruefen(sofort=True))
    assert budget.kosten == 0
    assert budget.tagesverbrauch["verbrauch"] == Decimal("3")


@pytest.mark.parametrize("werte, text", [
    ({}, BAUEN),
    ({router.BETRIEBSART: router.EILMODUS}, CODE),
])
def test_arbeitsfaden_sperrt_openrouter_vor_dem_budget(monkeypatch, werte, text):
    pytest.importorskip("PySide6")
    from core import faden

    monkeypatch.setattr(faden, "einstellungen_lesen", lambda: werte)
    budget = Mock()
    monkeypatch.setattr(router, "Budget", budget)
    bilanz = asyncio.run(faden.SitzungsFaden._openrouter_auftrag(
        SimpleNamespace(), text, [], 5808))
    assert "Eilmodus" in bilanz["fehler"]
    budget.assert_not_called()


@pytest.mark.parametrize("tag", [None, 7])
def test_tageslimit_stoppt_vor_dem_cli_start(monkeypatch, budget, tag):
    pytest.importorskip("PySide6")
    from core import faden

    werte = {router.BETRIEBSART: router.EILMODUS}
    if tag is not None:
        werte[router.TAG_USD] = tag
    limit = tag or 2
    monkeypatch.setattr(faden, "einstellungen_lesen", lambda: werte)
    monkeypatch.setattr(router.requests, "get", Mock(return_value=_antwort(21, limit)))
    sitzung = Mock()
    monkeypatch.setattr(faden, "Sitzung", sitzung)

    bilanz = asyncio.run(faden.SitzungsFaden._openrouter_auftrag(
        SimpleNamespace(), BAUEN, [], 5808))

    assert "Tageslimit" in bilanz["fehler"]
    assert bilanz["tagesverbrauch_openrouter"]["verbrauch"] == Decimal(limit)
    assert bilanz["tagesverbrauch_openrouter"]["limit"] == Decimal(limit)
    sitzung.assert_not_called()


def test_eilmodus_stoppt_bei_drei_usd_je_auftrag(monkeypatch, budget):
    eilbudget = router.Budget({router.BETRIEBSART: router.EILMODUS, router.TAG_USD: 5})
    monkeypatch.setattr(router.requests, "get", Mock(side_effect=[
        _antwort(21, 0), _antwort(23, 2), _antwort(24, 3)]))

    async def pruefen():
        assert await eilbudget.pruefen(sofort=True) == ""
        assert await eilbudget.pruefen(sofort=True) == ""
        assert "Auftragslimit" in await eilbudget.pruefen(sofort=True)

    asyncio.run(pruefen())
    assert eilbudget.kosten == Decimal(3)
    assert eilbudget.umgebung()["ANTHROPIC_DEFAULT_OPUS_MODEL"] == router.STANDARD_MODELL


def test_kostenfehler_enthaelt_keine_zugangsdaten(monkeypatch, budget, caplog):
    get = Mock(side_effect=router.requests.RequestException(ATTRAPPE))
    monkeypatch.setattr(router.requests, "get", get)
    fehler = asyncio.run(budget.pruefen(sofort=True))
    assert fehler
    assert ATTRAPPE not in fehler + caplog.text
    assert budget.kosten is None

def test_laufende_cli_wird_bei_kostenlimit_unterbrochen(monkeypatch, budget):
    monkeypatch.setattr(router, "ABSTAND", 0)
    monkeypatch.setattr(router.requests, "get", Mock(side_effect=[
        _antwort("4", "1"), _antwort("5.01", "2.01")]))
    sitzung = instanz_erzeugen(sitzung_laden())
    sitzung.openrouter = budget
    sitzung._abbruch = False

    async def strom():
        await asyncio.Future()
        yield

    sitzung.klient = SimpleNamespace(receive_response=strom, interrupt=AsyncMock())

    async def ausfuehren():
        assert await budget.pruefen(sofort=True) == ""
        assert [nachricht async for nachricht in sitzung._antwortstrom([])] == []

    asyncio.run(ausfuehren())
    sitzung.klient.interrupt.assert_awaited_once()
    assert "Auftragslimit" in budget.fehler


@pytest.mark.parametrize("bedarf, zusatz, auswahl, erstes_ergebnis, erste_kosten, familien", [
    ("bauen", "", None, {}, "0.1", [router.HAIKU]),
    ("installieren", "", None, {}, "0.1", [router.HAIKU]),
    ("dienstneustart", "", None, {}, "0.1", [router.HAIKU]),
    ("bauen", "", router.SONNET, {}, "0.2", [router.SONNET]),
    ("fehlersuche", "", None, {"fehler": "Weiterhin defekt"}, "0.2", [router.SONNET]),
    ("bauen", "Untersuche die Fehlerursache.", None, {}, "0.2", [router.SONNET]),
    ("bauen", "", None, {"fehler": "Build fehlgeschlagen"}, "0.1", [router.HAIKU, router.SONNET]),
    ("bauen", "", None, {"bilanz": {"wichtig": 1}}, "0.1", [router.HAIKU, router.SONNET]),
    ("bauen", "", None, {"abgebrochen": True, "fehler": "Build fehlgeschlagen"}, "0.1", [router.HAIKU]),
    ("bauen", "", None, {"fehler": "Build fehlgeschlagen"}, "3", [router.HAIKU]),
])
def test_modellwechsel_und_kosten(monkeypatch, budget, bedarf, zusatz, auswahl,
                                 erstes_ergebnis, erste_kosten, familien):
    pytest.importorskip("PySide6")
    from core import faden

    werte = {router.BETRIEBSART: router.EILMODUS, router.STARTMODELL: auswahl, router.TAG_USD: 5}
    monkeypatch.setattr(faden, "einstellungen_lesen", lambda: werte)
    erste_kosten = Decimal(erste_kosten)
    kosten_zwei = Decimal("0.3")
    get = Mock(side_effect=[
        _antwort(21, 0), _antwort(21 + erste_kosten, erste_kosten),
        _antwort(21 + erste_kosten + kosten_zwei, erste_kosten + kosten_zwei)])
    monkeypatch.setattr(router.requests, "get", get)
    sitzungen = []

    def sitzung(*args, modell, openrouter, **kwargs):
        assert modell == openrouter.umgebung()["ANTHROPIC_DEFAULT_OPUS_MODEL"]
        ergebnis = erstes_ergebnis if not sitzungen else {"antwort": "Build fertig"}
        versuch = SimpleNamespace(
            _abbruch=False, modell=modell, budget=openrouter,
            auftrag_markieren=AsyncMock(), auftrag=AsyncMock(return_value=ergebnis),
            trennen=AsyncMock())
        sitzungen.append(versuch)
        return versuch

    monkeypatch.setattr(faden, "Sitzung", sitzung)
    register = Mock()
    register.abschluss_hinweis.return_value = ""
    monkeypatch.setattr(faden, "REGISTER", register)
    arbeitsfaden = SimpleNamespace(
        sitzung=SimpleNamespace(wache=None, bei_ereignis=None, bei_text=None, bei_verbrauch=None),
        _rueckfrage=None, openrouter_start_da=Mock())
    text = BAUEN.replace("Bauauftrag: bauen", f"Bauauftrag: {bedarf}") + "\n" + zusatz
    bilanz = asyncio.run(faden.SitzungsFaden._openrouter_auftrag(arbeitsfaden, text, [], 5808))

    modelle = [router.modell(werte, familie) for familie in familien]
    assert [versuch.modell for versuch in sitzungen] == modelle
    assert bilanz["openrouter_modell"] == modelle[-1]
    kosten = [erste_kosten, kosten_zwei][:len(modelle)]
    assert bilanz["openrouter_kosten_je_modell"] == dict(zip(modelle, kosten))
    assert bilanz["kosten_usd"] == sum(kosten)
    assert get.call_count == len(modelle) + 1
    assert arbeitsfaden._openrouter_sitzung is None
    if len(modelle) == 2:
        assert sitzungen[0].budget is sitzungen[1].budget
        assert bilanz["antwort"] == "Build fertig"
        assert not bilanz.get("fehler")
        assert bilanz["openrouter_modellwechsel"]
    if erste_kosten >= 3:
        assert "Auftragslimit" in bilanz["fehler"]
