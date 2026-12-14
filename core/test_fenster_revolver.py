"""Übt die Auto-Auftragskette mit echten Qt-Fäden und lokalen Nachbildungen."""

from datetime import datetime, timedelta
from io import StringIO
from threading import get_ident
from time import monotonic, sleep
from types import SimpleNamespace
from unittest.mock import Mock, call

import pytest
from PySide6.QtGui import QCloseEvent
from PySide6.QtWidgets import QApplication, QMainWindow

from core import fenster
from core.bauer_extern import bauer_ausfuehren
from core.bauer_extern import Ergebnis
from core.revolver import Revolver


class _Werkbank(fenster.Werkbank):
    def __init__(self):
        QMainWindow.__init__(self)


class _Uhr(datetime):
    zeit = datetime(2026, 11, 19, 11)

    @classmethod
    def now(cls):
        return cls.zeit


def _warten(app, bedingung):
    ende = monotonic() + 3
    while not bedingung():
        assert monotonic() < ende, "Kein Auftragsabschluss"
        app.processEvents()
        sleep(0.002)


@pytest.fixture
def lauf(monkeypatch, tmp_path):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication([])
    bank = _Werkbank()
    bank.projekt = SimpleNamespace(pfad=tmp_path, name="Testprojekt")
    sitzung = SimpleNamespace(modell_name="claude-sonnet-5", limit_woche=None,
                              limit_funf_stunden=None, wache=SimpleNamespace())
    bank.faden = Mock(sitzung=sitzung)
    bank.nur_lesen = False
    bank._bauer_faden = None
    bank._schliesst = False
    bank._auto_claude_wechsel = None
    bank._terminal_faden = None
    bank._bild_faden = None
    bank.leitstand_faden = None
    bank._bruecke_berichte = []
    bank._nachtberichte = []
    bank.wechselt = False
    bank._kontingent_info = None
    bank.modell = "sonnet"
    bank.modelle = []
    bank._modell_erschoepft = fenster.modellwechsel.ErschoepftMerker()
    bank._kontingent_versucht = set()
    bank._kontingent_wechsel_hinweise = []
    bank._aktuelle_bilder = []
    bank._laufender_quelle = "Test"
    bank._laufender_zeit = None
    bank._warteschlange = []
    bank._fehlschlaege_eingang_folge = 0
    for name in (
        "_statusleiste_aktualisieren", "_ausgabe_leeren", "_verlauf_anhaengen",
        "_status_zeigen", "_taetigkeit_zeigen", "_zustand_zeigen", "_warteschlange_zeigen",
        "_kontingent_anzeige_aktualisieren", "_kontingent_uhr", "_naechsten_starten",
        "_leitstand_nach_auftrag", "_bruecke_bericht_hochladen", "sprecher", "zeit_anzeige",
        "_auftrags_uhr", "balken", "ausgabekopf", "_bericht_datei_speichern", "_bruecke_stoppen",
    ):
        setattr(bank, name, Mock())
    bank._bericht_datei_speichern.return_value = None
    ablauf = []
    auftraege = []
    limits = set()
    ausfaelle = {}
    freigaben = {}
    hauptfaden = get_ident()
    datei = tmp_path / "halb-gebaut"

    def sicherungspunkt(text):
        assert get_ident() != hauptfaden
        assert not datei.exists()
        punkt = object()
        ablauf.append(("punkt", punkt))
        return punkt

    def zuruecksetzen(punkt):
        datei.unlink()
        ablauf.append(("rückbau", punkt))
        return True

    def ausfuehren(bauer, pfad, text, abbruch, *, bei_start, bei_anzeige=None):
        assert get_ident() != hauptfaden
        assert pfad == tmp_path
        bei_start()
        ablauf.append(("bauer", bauer))
        auftraege.append((bauer, text))
        if bauer in limits:
            datei.touch()
            return Ergebnis("Interne Limitmeldung", 1, 1, "HTTP 429", limit=True,
                            freigabe=freigaben.get(bauer))
        if bauer in ausfaelle:
            datei.touch()
            return ausfaelle[bauer]
        return Ergebnis("Auftrag erledigt", 0, 1)

    netz = Mock(sicherungspunkt=sicherungspunkt, auftrag_zurueckbauen=Mock(side_effect=zuruecksetzen),
                geaenderte_dateien=Mock(return_value=[]),
                hat_aenderungen=datei.exists)
    sitzung.wache.netz = netz
    chat = Mock(return_value=True)
    revolver = Revolver()
    monkeypatch.setattr(fenster, "_revolver", revolver)
    monkeypatch.setattr(fenster, "_leser", Mock(
        werte=Mock(return_value=SimpleNamespace(werte=None)),
        claude_pause=Mock(return_value=(None, "")),
        claude_woche_warnung=Mock(return_value=(False, None)),
        codex_text=Mock(return_value="")))
    monkeypatch.setattr(fenster, "_revolver_protokoll", Mock())
    monkeypatch.setattr(fenster, "datetime", _Uhr)
    monkeypatch.setattr(_Uhr, "zeit", datetime(2026, 11, 19, 11))
    monkeypatch.setattr(fenster, "GitNetz", Mock(return_value=netz))
    monkeypatch.setattr(fenster.bauer_extern, "verfuegbare_bauer", lambda: fenster.BAUER_NAMEN)
    monkeypatch.setattr(fenster.bauer_extern, "bauer_ausfuehren", ausfuehren)
    monkeypatch.setattr(fenster.zielfenster, "chat_einfuegen", chat)
    monkeypatch.setattr(fenster, "einstellungen_lesen",
                        lambda: {"bruecke_aktiv": False, "leitstand_aktiv": False, "kontingent_zeitplan_aktiv": True})
    monkeypatch.setattr(fenster, "such_effizienz_prozent", lambda: 0)
    monkeypatch.setattr(fenster, "fenster_geometrie_merken", Mock())
    abschliessen = Mock()
    monkeypatch.setattr(fenster, "abschliessen", abschliessen)
    yield SimpleNamespace(app=app, bank=bank, limits=limits, ausfaelle=ausfaelle, freigaben=freigaben, ablauf=ablauf, revolver=revolver,
                          chat=chat, datei=datei, netz=netz, abschliessen=abschliessen,
                          auftraege=auftraege)
    if bank._bauer_faden is not None:
        bank._bauer_faden.not_aus()
        bank._bauer_faden.wait(3000)
    app.processEvents()


def _starten(lauf, name="Auto"):
    lauf.bank._auftrag_starten(f"# Ausführer: {name}\nBaue etwas in test.py", [], bruecke_nummer=7,
                              block_nummer=3, eingang_datei="Auftragsdatei")


def _anbieter(lauf):
    return [wert for art, wert in lauf.ablauf if art == "bauer"]


def _abschluss(lauf, zustand):
    _warten(lauf.app, lambda: lauf.chat.called)
    lauf.chat.assert_called_once_with(f"CWB: Auftrag 3 {zustand} (Testprojekt)")
    lauf.abschliessen.assert_called_once_with("Auftragsdatei")
    lauf.bank._bruecke_bericht_hochladen.assert_called_once_with(7, lauf.bank._letzter_bericht)
    lauf.bank._naechsten_starten.assert_called_once()


@pytest.mark.parametrize(("zeile", "name"), [("# Ausführer: dEePsEeK", "deepseek"),
                                             ("Ausfuehrer: aUtO", "auto")])
def test_ausfuehrer_erkennen(zeile, name):
    assert fenster.ausfuehrer_erkennen(zeile + "\nAuftrag") == name


def test_auto_beginnt_mit_codex(lauf):
    _starten(lauf)
    _abschluss(lauf, "fertig")
    assert _anbieter(lauf) == ["codex"]
    assert lauf.bank._letzter_bericht.startswith("Ausführer: Codex (Auto)\n")


@pytest.mark.parametrize("kontingent", [{}, {"limit_funf_stunden": {"utilization": 0.90}},
                                         {"limit_woche": {"utilization": 0.10}}])
def test_limit_baut_zurueck_sperrt_und_wechselt(lauf, kontingent):
    for name, wert in kontingent.items():
        setattr(lauf.bank.faden.sitzung, name, wert)
    lauf.limits.add("codex")
    _starten(lauf)
    if not kontingent:
        _warten(lauf.app, lambda: lauf.bank.faden.auftrag_geben.called)
        lauf.bank.faden.auftrag_geben.assert_called_once_with("# Ausführer: Auto\nBaue etwas in test.py", [])
        lauf.chat.assert_not_called()
        lauf.abschliessen.assert_not_called()
        assert lauf.bank._auftrag_laeuft
        lauf.bank._fertig({"antwort": "Auftrag erledigt"})
        assert _anbieter(lauf) == ["codex"]
        name = "Claude"
        assert "Claude" in lauf.bank._letzter_bericht
    else:
        _warten(lauf.app, lambda: lauf.chat.called)
        lauf.bank.faden.auftrag_geben.assert_not_called()
        assert _anbieter(lauf) == ["codex", "kimi"]
        name = "Kimi"
        assert "kostet pro Nutzung" in lauf.bank._letzter_bericht
    _abschluss(lauf, "fertig")
    punkt = lauf.ablauf[0][1]
    assert lauf.ablauf[:3] == [("punkt", punkt), ("bauer", "codex"), ("rückbau", punkt)]
    assert lauf.revolver.ist_gesperrt("Codex", _Uhr.now())
    assert lauf.bank._letzter_bericht.splitlines()[:2] == [
        f"Ausführer: {name} (Auto)",
        f"Patrone gewechselt: Codex -> {name} (Grund Limit erreicht)",
    ]
    anzeige = call("Kimi") if kontingent else call("Sonnet 5", "Sonnet")
    leerlauf = call("Kein Bauer aktiv")
    assert lauf.bank.ausgabekopf.modell_zeigen.call_args_list == [
        call("Codex"), leerlauf, anzeige, leerlauf,
    ]


@pytest.mark.parametrize("name", ["Kimi", "MiniMax", "DeepSeek"])
def test_fester_anbieter_bei_limit_ohne_wechsel(lauf, name):
    lauf.limits.add(name.lower())
    _starten(lauf, name)
    _abschluss(lauf, "FEHLER")
    assert _anbieter(lauf) == [name.lower()]
    lauf.bank.faden.auftrag_geben.assert_not_called()
    lauf.netz.auftrag_zurueckbauen.assert_not_called()
    assert not lauf.revolver.ist_gesperrt(name, _Uhr.now())
    assert lauf.bank._letzter_bericht == (
        f"Ausführer: {name}\n\n{name} Limit erreicht, Auftrag nicht ausgeführt"
    )


def _wartet_neuversuch(lauf, name="Auto"):
    _warten(lauf.app, lambda: lauf.bank._kontingent_uhr.start.called)
    lauf.bank._kontingent_uhr.start.assert_called_once_with(600 * 1000)
    lauf.chat.assert_called_once_with("CWB: Auftrag 3 WARTET (Testprojekt)")
    lauf.abschliessen.assert_not_called()
    lauf.bank._naechsten_starten.assert_not_called()
    info = lauf.bank._kontingent_info
    assert info["text"] == f"# Ausführer: {name}\nBaue etwas in test.py"
    assert info["eingang_datei"] == "Auftragsdatei"
    assert not lauf.bank._auftrag_laeuft


def test_alle_leer_kein_umlauf_wartet_und_versucht_neu(lauf, monkeypatch):
    lauf.bank.faden.sitzung.limit_funf_stunden = {"utilization": 0.95}
    lauf.limits.update(fenster.BAUER_NAMEN)
    _starten(lauf)
    _wartet_neuversuch(lauf)
    assert _anbieter(lauf) == ["codex", "kimi", "minimax", "deepseek"]
    lauf.bank.faden.auftrag_geben.assert_not_called()
    assert lauf.netz.auftrag_zurueckbauen.call_count == 4
    assert lauf.bank.faden.sitzung.wache.letzter_punkt is lauf.ablauf[-1][1]
    assert not lauf.datei.exists()
    gesagt = [c.args[0] for c in lauf.bank.sprecher.sprich.call_args_list]
    assert "Alle Patronen leer, ich versuche es alle 10 Minuten." in gesagt


def test_bereits_alle_gesperrt_wartet(lauf):
    for name in (*fenster.BAUER_NAMEN.values(), "Claude"):
        lauf.revolver.sperre_setzen(name, _Uhr.now())
    _starten(lauf)
    _wartet_neuversuch(lauf)
    assert not lauf.ablauf
    lauf.bank.faden.auftrag_geben.assert_not_called()


def test_rueckbaufehler_stoppt_kette(lauf):
    lauf.limits.add("codex")
    lauf.netz.auftrag_zurueckbauen.side_effect = RuntimeError("Test-Rückbau fehlgeschlagen")
    _starten(lauf)
    _abschluss(lauf, "FEHLER")
    assert _anbieter(lauf) == ["codex"]
    assert lauf.revolver.ist_gesperrt("Codex", _Uhr.now())
    assert "Rückbau fehlgeschlagen" in lauf.bank._letzter_bericht


@pytest.mark.parametrize("schliessen", [False, True])
def test_abbruch_bei_bereits_emittiertem_limit(lauf, schliessen):
    lauf.limits.add("codex")
    _starten(lauf)
    # Das Ergebnis wartet nach Fadenende noch in der Qt-Ereigniswarteschlange.
    assert lauf.bank._bauer_faden.wait(3000)
    if schliessen:
        lauf.bank.closeEvent(QCloseEvent())
        lauf.bank.faden.beenden.assert_called_once()
    else:
        lauf.bank._not_aus()
    _abschluss(lauf, "abgebrochen")
    assert _anbieter(lauf) == ["codex"]
    lauf.bank.faden.auftrag_geben.assert_not_called()
    assert lauf.bank.ausgabekopf.modell_zeigen.call_args == call("Kein Bauer aktiv")


def _claude_limit(lauf, freigabe=None, *, punkt_vorhanden=True):
    from core.sitzung import _kontingent_aus_limit

    punkt = object() if punkt_vorhanden else None
    lauf.datei.touch()
    kontingent = _kontingent_aus_limit(SimpleNamespace(
        status="rejected", rate_limit_type="five_hour",
        resets_at=freigabe.timestamp() if freigabe else None))
    lauf.bank._fertig({"kontingent": kontingent, "sicherungspunkt": punkt})
    return punkt


def test_claude_kontingent_im_auto_lauf_geht_an_naechste_patrone(lauf):
    lauf.revolver.sperre_setzen("Codex", _Uhr.now())
    _starten(lauf)
    lauf.bank.faden.auftrag_geben.assert_called_once()
    punkt = _claude_limit(lauf)
    lauf.netz.auftrag_zurueckbauen.assert_called_once_with(punkt)
    assert not lauf.datei.exists()
    _abschluss(lauf, "fertig")
    assert _anbieter(lauf) == ["kimi"]
    assert "Patrone gewechselt: Claude -> Kimi (Grund Kontingent)" in lauf.bank._letzter_bericht
    # Claude bleibt bis zur Ersatz-Rueckkehrzeit als leer gemerkt.
    assert lauf.revolver.ist_gesperrt("Claude", _Uhr.now())
    assert not lauf.revolver.ist_gesperrt("Claude", _Uhr.now() + timedelta(minutes=31))


def test_konfigurierte_reihenfolge_gilt_fuer_auto(lauf, monkeypatch):
    monkeypatch.setattr(fenster, "einstellungen_lesen", lambda: {
        "bruecke_aktiv": False, "leitstand_aktiv": False,
        "revolver_reihenfolge": ["DeepSeek", "Codex"], "revolver_aus": ["Codex"]})
    _starten(lauf)
    _abschluss(lauf, "fertig")
    assert _anbieter(lauf) == ["deepseek"]


def test_gemerkte_leere_claude_startet_naechsten_auftrag_extern(lauf):
    lauf.revolver.sperre_bis("Claude", _Uhr.now() + timedelta(hours=1))
    lauf.bank._auftrag_starten("Baue etwas ohne Ausführerzeile", [], bruecke_nummer=7,
                              block_nummer=3, eingang_datei="Auftragsdatei")
    _abschluss(lauf, "fertig")
    assert _anbieter(lauf) == ["codex"]
    lauf.bank.faden.auftrag_geben.assert_not_called()


def test_gemerkte_leere_claude_mit_bildern_bleibt_bei_claude(lauf):
    lauf.revolver.sperre_bis("Claude", _Uhr.now() + timedelta(hours=1))
    assert not fenster._claude_gemerkt_leer([object()])


def test_nach_rueckkehrzeit_beginnt_wieder_claude(lauf):
    lauf.revolver.sperre_bis("Claude", _Uhr.now() - timedelta(minutes=1))
    assert not fenster._claude_gemerkt_leer([])


def test_schalter_aus_ignoriert_gemerkte_leere(lauf, monkeypatch):
    lauf.revolver.sperre_bis("Claude", _Uhr.now() + timedelta(hours=1))
    monkeypatch.setattr(fenster, "einstellungen_lesen", lambda: {
        "bruecke_aktiv": False, "leitstand_aktiv": False,
        "kontingent_ausweichen_extern": False})
    assert not fenster._claude_gemerkt_leer([])


def test_limit_mit_freigabezeit_sperrt_bis_dahin(lauf):
    # Claude zu voll (Sitzung 95 %), damit Kimi als naechste Patrone uebernimmt.
    lauf.bank.faden.sitzung.limit_funf_stunden = {"utilization": 0.95}
    lauf.limits.add("codex")
    lauf.freigaben["codex"] = _Uhr.now() + timedelta(hours=2)
    _starten(lauf)
    _abschluss(lauf, "fertig")
    assert _anbieter(lauf) == ["codex", "kimi"]
    assert lauf.revolver.sperre_ende("Codex") == _Uhr.now() + timedelta(hours=2, minutes=2)


def _schalter(monkeypatch):
    werte = {
        "bruecke_aktiv": False, "leitstand_aktiv": False,
        "revolver_reihenfolge": ["MiniMax", "DeepSeek", "Codex", "Claude", "Kimi"],
        "revolver_aus": ["MiniMax", "DeepSeek"],
    }
    monkeypatch.setattr(fenster, "einstellungen_lesen", lambda: dict(werte))
    return werte


@pytest.mark.parametrize("name", ["MiniMax", "DeepSeek"])
def test_feste_ausgeschaltete_patronen_erzeugen_fehlerbericht(lauf, monkeypatch, name):
    _schalter(monkeypatch)
    _starten(lauf, name)
    _abschluss(lauf, "FEHLER")
    assert lauf.ablauf == []
    assert f"Bauer ausgeschaltet: {name}" in lauf.bank._letzter_bericht
    lauf.bank.faden.auftrag_geben.assert_not_called()


def test_fest_verlangtes_ausgeschaltetes_claude(lauf, monkeypatch):
    _schalter(monkeypatch)["revolver_aus"].append("Claude")
    _starten(lauf, "Claude")
    _abschluss(lauf, "FEHLER")
    assert "Bauer ausgeschaltet: Claude" in lauf.bank._letzter_bericht
    lauf.bank.faden.auftrag_geben.assert_not_called()
    assert lauf.ablauf == []


def test_auto_liest_aenderung_zwischen_auftraegen(lauf, monkeypatch, tmp_path):
    from core import pfade

    werte = _schalter(monkeypatch)
    monkeypatch.setattr(pfade, "EINSTELLUNGEN_DATEI", tmp_path / "einstellungen.json")
    monkeypatch.setattr(fenster, "einstellungen_lesen", pfade.einstellungen_lesen)
    werte["revolver_aus"] = []
    assert pfade.einstellungen_schreiben(werte)
    _starten(lauf)
    _abschluss(lauf, "fertig")
    werte["revolver_aus"] = ["MiniMax", "DeepSeek"]
    assert pfade.einstellungen_schreiben(werte)
    _starten(lauf)
    _warten(lauf.app, lambda: not lauf.bank._auftrag_laeuft)
    assert _anbieter(lauf) == ["minimax", "codex"]


def test_auto_liest_aenderung_beim_wechsel_nach_limit(lauf, monkeypatch):
    werte = _schalter(monkeypatch)
    werte["revolver_aus"] = []
    werte["revolver_reihenfolge"].insert(0, "Codex")
    lauf.limits.add("codex")
    _starten(lauf)
    # Das Worker-Ergebnis wird erst beim nächsten Qt-Ereignis verarbeitet.
    werte["revolver_aus"] = ["MiniMax", "DeepSeek", "Claude"]
    _abschluss(lauf, "fertig")
    assert _anbieter(lauf) == ["codex", "kimi"]


@pytest.mark.parametrize("wahl", ["Auto", None])
def test_claude_notfall_ueberspringt_abgeschaltete_bauer(lauf, monkeypatch, wahl):
    werte = _schalter(monkeypatch)
    werte["revolver_reihenfolge"].insert(0, "Claude")
    text = f"# Ausführer: {wahl}\nBaue etwas in test.py" if wahl else "Baue etwas in test.py"
    lauf.bank._auftrag_starten(text, [], bruecke_nummer=7, block_nummer=3,
                              eingang_datei="Auftragsdatei")
    lauf.bank.faden.auftrag_geben.assert_called_once()
    _claude_limit(lauf)
    _abschluss(lauf, "fertig")
    assert _anbieter(lauf) == ["codex"]


@pytest.mark.parametrize("wahl", ["Auto", "MiniMax"])
def test_wiederaufnahme_waehlt_mit_aktueller_einstellung(lauf, monkeypatch, tmp_path, wahl):
    from core import eingangsordner

    _schalter(monkeypatch)
    bank = lauf.bank
    bank._auftrag_laeuft = False
    bank._holt_vorgemerkten = True
    bank._sparmodus_aktiv = False
    bank.bilder = []
    bank.eingabe = Mock()
    monkeypatch.setattr(bank, "_dublette_abgewiesen", lambda *args: False)
    monkeypatch.setattr(bank, "_block_verarbeiten",
                        lambda art, text, **kw: (text, True, True, 3))
    monkeypatch.setattr(eingangsordner, "EINGANG_ORDNER", tmp_path / "eingang")
    datei = eingangsordner.ablegen(
        "bruecke", f"#CODE#\n# Ausführer: {wahl}\nBaue etwas in test.py", "Testprojekt", 7)
    unterbrochen = eingangsordner.laeuft_ordner() / datei.name
    datei.rename(unterbrochen)
    monkeypatch.setattr(fenster, "abschliessen", eingangsordner.abschliessen)

    assert eingangsordner.wieder_aufnehmen(
        fenster.markierung_erkennen, "Testprojekt", bank._eingang_auftrag) == (1, 0, 0)
    _warten(lauf.app, lambda: lauf.chat.called)
    assert _anbieter(lauf) == (["codex"] if wahl == "Auto" else [])
    assert not unterbrochen.exists()
    erwartet = "Ausführer: Codex (Auto)" if wahl == "Auto" else "Bauer ausgeschaltet: MiniMax"
    assert erwartet in bank._letzter_bericht


def test_code_eins_und_zeitgrenze_wechseln_nur_einmal_je_patrone(lauf, monkeypatch):
    _schalter(monkeypatch)["revolver_aus"] = ["Claude"]
    lauf.ausfaelle["minimax"] = Ergebnis("", 1, 377, "minimax endete mit Code 1 ohne Antwort.")
    lauf.ausfaelle["deepseek"] = Ergebnis("", -15, 1200, "Zeitgrenze überschritten.")
    _starten(lauf)
    _abschluss(lauf, "fertig")
    assert _anbieter(lauf) == ["minimax", "deepseek", "codex"]
    assert lauf.netz.auftrag_zurueckbauen.call_count == 2
    assert "Patrone gewechselt: MiniMax -> DeepSeek (Grund Ausfall Code 1)" in lauf.bank._letzter_bericht
    assert "Patrone gewechselt: DeepSeek -> Codex (Grund Ausfall Zeitgrenze)" in lauf.bank._letzter_bericht
    for name in ("MiniMax", "DeepSeek"):
        assert lauf.revolver.ist_gestoert(name, _Uhr.now() + timedelta(minutes=29))
        assert not lauf.revolver.ist_gestoert(name, _Uhr.now() + timedelta(minutes=30))
        assert not lauf.revolver.ist_gesperrt(name, _Uhr.now())


def test_alle_ausgefallen_meldet_ursachen_einmal(lauf, monkeypatch):
    werte = _schalter(monkeypatch)
    werte["revolver_aus"] = ["Claude"]
    lauf.ausfaelle.update(dict.fromkeys(fenster.BAUER_NAMEN, Ergebnis("", 1, 377)))
    lauf.ausfaelle["deepseek"] = Ergebnis("", 0, 18)
    _starten(lauf)
    _abschluss(lauf, "FEHLER")
    assert _anbieter(lauf) == ["minimax", "deepseek", "codex", "kimi"]
    bericht = lauf.bank._letzter_bericht
    for name in ("MiniMax", "Codex", "Kimi"):
        assert f"- {name}: Ausfall Code 1" in bericht
    assert "- DeepSeek: Ausfall ohne Antwort" in bericht
    lauf.bank._kontingent_uhr.start.assert_not_called()


@pytest.mark.parametrize("text", [
    "UI-Umbau in test.py und stil.qss",
    "Kompose-/UI-Umbau in test.py",
    "Bearbeite 5 Dateien in test.py",
    "Ändere a.kt, b.kt und c.kt",
    "Dateiumfang noch unbekannt",
])
def test_qualitaetsschutz_wartet_auf_claude(lauf, monkeypatch, text):
    werte = _schalter(monkeypatch)
    werte["revolver_aus"] = ["Codex", "Kimi"]
    lauf.revolver.sperre_bis("Claude", _Uhr.now() + timedelta(minutes=5))
    lauf.bank.faden.sitzung.limit_funf_stunden = {"utilization": 0.95}
    auftrag = f"# Ausführer: Auto\n{text}"
    lauf.bank._auftrag_starten(auftrag, [], bruecke_nummer=7, block_nummer=3,
                              eingang_datei="Auftragsdatei")
    _warten(lauf.app, lambda: lauf.chat.called)
    lauf.chat.assert_called_once_with("CWB: Auftrag 3 WARTET (Testprojekt)")
    lauf.bank._kontingent_uhr.start.assert_called_once_with(600000)
    assert "Qualitätsschutz auf Claude" in lauf.bank._status_zeigen.call_args.args[0]
    assert _anbieter(lauf) == []
    _Uhr.zeit += timedelta(minutes=10)
    lauf.bank._kontingent_fortsetzen()
    lauf.bank.faden.auftrag_geben.assert_called_once_with(auftrag, [])


def test_qualitaetsschutz_einstellbar(lauf, monkeypatch):
    werte = _schalter(monkeypatch)
    werte["revolver_aus"] = []
    werte["revolver_nur_klein"] = ["MiniMax"]
    lauf.bank._auftrag_starten("# Ausführer: Auto\nUI-Umbau", [])
    _warten(lauf.app, lambda: not lauf.bank._auftrag_laeuft)
    assert _anbieter(lauf) == ["deepseek"]


def test_feste_patrone_wechselt_bei_ausfall(lauf, monkeypatch):
    _schalter(monkeypatch)["revolver_aus"] = ["Claude"]
    lauf.ausfaelle["codex"] = Ergebnis("", 1, 377)
    _starten(lauf, "Codex")
    _abschluss(lauf, "fertig")
    assert _anbieter(lauf) == ["codex", "kimi"]
    assert lauf.netz.auftrag_zurueckbauen.call_count == 1


def test_ausfall_und_spaeterer_neuversuch_wiederholen_keine_patrone(lauf, monkeypatch):
    _schalter(monkeypatch)["revolver_aus"] = ["MiniMax", "DeepSeek", "Claude"]
    lauf.ausfaelle["codex"] = Ergebnis("", 1, 377)
    lauf.revolver.stoerung_setzen("Kimi", _Uhr.now() - timedelta(minutes=29))
    _starten(lauf)
    _wartet_neuversuch(lauf)
    assert _anbieter(lauf) == ["codex"]
    _Uhr.zeit += timedelta(minutes=31)
    lauf.bank._kontingent_fortsetzen()
    _warten(lauf.app, lambda: not lauf.bank._auftrag_laeuft)
    assert _anbieter(lauf) == ["codex", "kimi"]


def test_fester_codex_wechselt_mit_identischem_auftrag_und_kehrt_zurueck(lauf, monkeypatch):
    freigabe = _Uhr.now() + timedelta(hours=1)
    simuliert = fenster.bauer_extern.bauer_ausfuehren

    def codex_mit_limit(bauer, pfad, text, abbruch, **kwargs):
        lauf.auftraege.append((bauer, text))
        lauf.datei.touch()
        prozess = SimpleNamespace(
            stdin=StringIO(), stdout=StringIO(
                "You've hit your limit. Try again in 1 hour."),
            poll=lambda: 1, returncode=1)
        return bauer_ausfuehren(bauer, pfad, text, abbruch,
                                starter=Mock(return_value=prozess), **kwargs)

    monkeypatch.setattr(fenster.bauer_extern, "datetime", _Uhr)
    monkeypatch.setattr(fenster.bauer_extern, "einstellungen_lesen", dict)
    monkeypatch.setattr(fenster.bauer_extern, "bauer_ausfuehren", codex_mit_limit)
    _starten(lauf, "Codex")
    _warten(lauf.app, lambda: lauf.bank.faden.auftrag_geben.called)
    text = "# Ausführer: Codex\nBaue etwas in test.py"
    lauf.bank.faden.auftrag_geben.assert_called_once_with(text, [])
    assert lauf.auftraege == [("codex", text)]
    assert not lauf.datei.exists()
    lauf.bank._fertig({"antwort": "Auftrag erledigt"})
    _abschluss(lauf, "fertig")

    monkeypatch.setattr(fenster.bauer_extern, "bauer_ausfuehren", simuliert)
    monkeypatch.setattr(_Uhr, "zeit", freigabe + timedelta(minutes=2))
    _starten(lauf, "Codex")
    _warten(lauf.app, lambda: not lauf.bank._auftrag_laeuft)
    assert lauf.auftraege == [("codex", text), ("codex", text)]


def test_fester_claude_wechselt_mit_identischem_auftrag_und_kehrt_zurueck(lauf, monkeypatch):
    freigabe = _Uhr.now() + timedelta(hours=1)
    _starten(lauf, "Claude")
    punkt = _claude_limit(lauf, freigabe)
    _abschluss(lauf, "fertig")
    text = "# Ausführer: Claude\nBaue etwas in test.py"
    lauf.netz.auftrag_zurueckbauen.assert_called_once_with(punkt)
    assert lauf.auftraege == [("kimi", text)]
    assert lauf.revolver.sperre_ende("Claude") == freigabe

    lauf.bank.faden.sitzung.limit_funf_stunden = {
        "utilization": 1, "resets_at": freigabe.timestamp()}
    fenster._leser.werte.return_value = SimpleNamespace(werte=SimpleNamespace(
        sitzung_prozent=100, sitzung_reset=freigabe,
        woche_prozent=100, woche_reset=freigabe, woche_art="gemessen",
    ))
    monkeypatch.setattr(_Uhr, "zeit", freigabe)
    _starten(lauf, "Claude")
    assert lauf.bank.faden.auftrag_geben.call_args_list == [call(text, []), call(text, [])]
    assert lauf.bank._claude_freigabe(_Uhr.now())


def test_codex_verwendet_bekannten_wochenreset_ohne_zeit_in_limitmeldung(lauf):
    freigabe = _Uhr.now() + timedelta(hours=5)
    fenster._leser.codex_text.return_value = "Codex wieder ab 16:00"
    fenster._leser.werte.side_effect = lambda dienst: SimpleNamespace(
        werte=SimpleNamespace(woche=SimpleNamespace(reset=freigabe))
        if dienst == "codex" else None)
    lauf.limits.add("codex")
    _starten(lauf, "Codex")
    _warten(lauf.app, lambda: lauf.bank.faden.auftrag_geben.called)
    assert lauf.revolver.ist_gesperrt("Codex", freigabe - timedelta(seconds=1))
    assert not lauf.revolver.ist_gesperrt("Codex", freigabe)


def test_claude_fehlertext_ohne_sdk_ereignis_erkennbar():
    assert fenster.modellwechsel.ist_limit_text("You've hit your limit · resets 3pm")


def test_claude_ohne_sicherungspunkt_stoppt_kette(lauf):
    _starten(lauf, "Claude")
    _claude_limit(lauf, punkt_vorhanden=False)
    _abschluss(lauf, "FEHLER")
    assert not lauf.auftraege
    assert "Rückbau fehlgeschlagen" in lauf.bank._letzter_bericht


def test_erschoepfte_kette_meldet_wartezustand_nach_allen_fuenf_anbietern(lauf, monkeypatch):
    lauf.limits.update(fenster.BAUER_NAMEN)
    _starten(lauf, "Codex")
    _warten(lauf.app, lambda: lauf.bank.faden.auftrag_geben.called)
    _claude_limit(lauf)
    _wartet_neuversuch(lauf, "Codex")
    text = "# Ausführer: Codex\nBaue etwas in test.py"
    assert lauf.auftraege == [(name, text) for name in ("codex", "kimi", "minimax", "deepseek")]
    assert lauf.netz.auftrag_zurueckbauen.call_count == 5
    assert not lauf.datei.exists()

    lauf.limits.clear()
    monkeypatch.setattr(_Uhr, "zeit", lauf.revolver.sperre_ende("Codex"))
    monkeypatch.setattr(lauf.bank, "_naechstes_fremdes_projekt", lambda: None)
    lauf.bank._kontingent_fortsetzen()
    _warten(lauf.app, lambda: not lauf.bank._auftrag_laeuft)
    assert lauf.auftraege[-1] == ("codex", text)
    assert lauf.bank._kontingent_info is None


@pytest.fixture(autouse=True)
def _chat_zustellung_einschalten(monkeypatch):
    from core import fenster

    monkeypatch.setattr(fenster, "_chat_zustellung_aktiv", lambda: True)
