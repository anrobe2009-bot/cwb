"""Übt die Auto-Auftragskette mit echten Qt-Fäden und lokalen Nachbildungen."""

import json
from datetime import datetime, timedelta
from io import StringIO
from threading import get_ident
from time import monotonic, sleep
from types import SimpleNamespace
from unittest.mock import Mock, call

import pytest
from PySide6.QtGui import QCloseEvent
from PySide6.QtWidgets import QApplication, QMainWindow

from core import fenster, grundlagen
from core.bauer_extern import bauer_ausfuehren
from core.bauer_extern import Ergebnis
from core.kontingent_leser import KontingentLeser
from core.revolver import Revolver
from core.test_fenster_schalter import werkbank


class _Werkbank(fenster.Werkbank):
    def __init__(self):
        QMainWindow.__init__(self)
        self._kopf_schrift_merker = None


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
    bank._wartende_auftraege = []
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
    vertraege = []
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

    def ausfuehren(bauer, pfad, text, abbruch, *, bei_start, bei_anzeige=None, auftragsnummer=None,
                   vertrauen_hoechstens=None, hintergrund_abschliessen=None,
                   hintergrund_erfassen=None):
        assert get_ident() != hauptfaden
        assert pfad == tmp_path
        bei_start()
        ablauf.append(("bauer", bauer))
        auftraege.append((bauer, text))
        vertraege.append((bauer, vertrauen_hoechstens))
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
    # Der nachgebildete Bauer startet keinen Prozess.
    monkeypatch.setattr(fenster, "auftragsmarkierung", lambda nummer: {})
    monkeypatch.setattr(fenster.bauer_extern, "verfuegbare_bauer", lambda: fenster.BAUER_NAMEN)
    monkeypatch.setattr(fenster.bauer_extern, "bauer_ausfuehren", ausfuehren)
    monkeypatch.setattr(fenster.zielfenster, "chat_einfuegen", chat)
    monkeypatch.setattr(fenster, "einstellungen_lesen",
                        lambda: {"bruecke_aktiv": False, "leitstand_aktiv": False,
                     "ausfallwechsel_automatisch": False})
    monkeypatch.setattr(
        fenster, "ausfallwechsel_lesen",
        lambda werte=None: (werte if werte is not None else fenster.einstellungen_lesen()).get(
            "ausfallwechsel_automatisch", True))
    monkeypatch.setattr(fenster, "such_effizienz_prozent", lambda: 0)
    monkeypatch.setattr(fenster, "fenster_geometrie_merken", Mock())
    abschliessen = Mock()
    monkeypatch.setattr(fenster, "abschliessen", abschliessen)
    yield SimpleNamespace(app=app, bank=bank, limits=limits, ausfaelle=ausfaelle, freigaben=freigaben, ablauf=ablauf, revolver=revolver,
                          chat=chat, datei=datei, netz=netz, abschliessen=abschliessen,
                          auftraege=auftraege, vertraege=vertraege)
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


@pytest.mark.parametrize(("modell", "anzeige", "familie"), [
    ("claude-opus-5", "Opus 5", "Opus"),
    ("claude-sonnet-5", "Sonnet 5", "Sonnet"),
    ("claude-haiku-4-5", "Haiku 4.5", "Haiku"),
])
def test_auto_beginnt_mit_claude(lauf, modell, anzeige, familie):
    lauf.bank.faden.sitzung.modell_name = modell
    _starten(lauf)
    auftrag = "# Ausführer: Auto\nBaue etwas in test.py"
    lauf.bank.faden.auftrag_geben.assert_called_once_with(auftrag, [], auftragsnummer=7)
    assert lauf.ablauf == []
    lauf.bank.ausgabekopf.modell_zeigen.assert_called_once_with(anzeige, familie)
    lauf.chat.assert_not_called()
    lauf.abschliessen.assert_not_called()
    assert lauf.bank._auftrag_laeuft
    lauf.bank._fertig({"antwort": "Auftrag erledigt"})
    _abschluss(lauf, "fertig")
    assert lauf.bank._letzter_bericht.startswith("Ausführer: Claude (Auto)\n")


@pytest.mark.parametrize(("typ", "auslastung"), [("five_hour", 1), ("seven_day", 1)])
def test_limit_baut_zurueck_sperrt_und_wechselt(lauf, claude_datei, typ, auslastung):
    _reserve_messen(typ, auslastung)
    lauf.limits.add("codex")
    _starten(lauf)
    _abschluss(lauf, "fertig")
    lauf.bank.faden.auftrag_geben.assert_not_called()
    assert _anbieter(lauf) == ["codex", "ergo"]
    assert "kostet pro Nutzung" in lauf.bank._letzter_bericht
    punkt = lauf.ablauf[0][1]
    assert lauf.ablauf[:3] == [("punkt", punkt), ("bauer", "codex"), ("rückbau", punkt)]
    assert lauf.revolver.ist_gesperrt("Codex", _Uhr.now())
    assert lauf.bank._letzter_bericht.splitlines()[:2] == [
        "Ausführer: Ergo (Auto)",
        "Patrone gewechselt: Codex -> Ergo (Grund Limit erreicht)",
    ]
    leerlauf = call("Kein Bauer aktiv")
    assert lauf.bank.ausgabekopf.modell_zeigen.call_args_list == [
        call("Codex"), leerlauf, call("Ergo"), leerlauf,
    ]


@pytest.mark.parametrize("name", ["Ergo", "Kimi", "MiniMax", "DeepSeek"])
def test_fester_anbieter_bei_limit_ohne_wechsel(lauf, name):
    lauf.limits.add(name.lower())
    _starten(lauf, name)
    _abschluss(lauf, "FEHLER")
    assert _anbieter(lauf) == [name.lower()]
    lauf.bank.faden.auftrag_geben.assert_not_called()
    lauf.netz.auftrag_zurueckbauen.assert_called_once_with(lauf.ablauf[0][1])
    assert not lauf.datei.exists()
    assert not lauf.revolver.ist_gesperrt(name, _Uhr.now())
    assert lauf.bank._letzter_bericht == (
        f"Ausführer: {name}\n"
        "Werkzeuge: Lesen im Projekt, Ändern im Projekt, Bauen und Testen\n"
        f"Vertrauensstufe: eng\n\n{name} ausdrücklich gewählt. "
        f"{name}-Kontingent erschöpft. Auftrag abgebrochen."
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


def test_alle_leer_kein_umlauf_wartet_und_versucht_neu(lauf, claude_datei):
    _reserve_messen("five_hour", 1)
    lauf.limits.update(fenster.BAUER_NAMEN)
    _starten(lauf)
    _wartet_neuversuch(lauf)
    assert _anbieter(lauf) == ["codex", "ergo", "kimi", "deepseek"]
    lauf.bank.faden.auftrag_geben.assert_not_called()
    assert lauf.netz.auftrag_zurueckbauen.call_count == 4
    assert lauf.bank.faden.sitzung.wache.letzter_punkt is lauf.ablauf[-1][1]
    assert not lauf.datei.exists()
    gesagt = [c.args[0] for c in lauf.bank.sprecher.sprich.call_args_list]
    assert ("Alle Patronen leer, ich versuche es alle 10 Minuten."
            " Es gibt den Knopf „Kontingent-Sperre aufheben“.") in gesagt


def test_bereits_alle_gesperrt_wartet(lauf):
    for name in (*fenster.BAUER_NAMEN.values(), "Claude"):
        lauf.revolver.sperre_setzen(name, _Uhr.now())
    _starten(lauf)
    _wartet_neuversuch(lauf)
    assert not lauf.ablauf
    lauf.bank.faden.auftrag_geben.assert_not_called()


def test_rueckbaufehler_stoppt_kette(lauf):
    lauf.revolver.sperre_setzen("Claude", _Uhr.now())
    lauf.limits.add("codex")
    lauf.netz.auftrag_zurueckbauen.side_effect = RuntimeError("Test-Rückbau fehlgeschlagen")
    _starten(lauf)
    _abschluss(lauf, "FEHLER")
    assert _anbieter(lauf) == ["codex"]
    assert lauf.revolver.ist_gesperrt("Codex", _Uhr.now())
    assert "Rückbau fehlgeschlagen" in lauf.bank._letzter_bericht


@pytest.mark.parametrize("schliessen", [False, True])
def test_abbruch_bei_bereits_emittiertem_limit(lauf, schliessen):
    lauf.revolver.sperre_setzen("Claude", _Uhr.now())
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
    _starten(lauf)
    lauf.bank.faden.auftrag_geben.assert_called_once()
    punkt = _claude_limit(lauf)
    lauf.netz.auftrag_zurueckbauen.assert_called_once_with(punkt)
    assert not lauf.datei.exists()
    _abschluss(lauf, "fertig")
    assert _anbieter(lauf) == ["codex"]
    assert "Patrone gewechselt: Claude -> Codex (Grund Kontingent)" in lauf.bank._letzter_bericht
    # Claude bleibt bis zur Ersatz-Rueckkehrzeit als leer gemerkt.
    assert lauf.revolver.ist_gesperrt("Claude", _Uhr.now())
    assert not lauf.revolver.ist_gesperrt("Claude", _Uhr.now() + timedelta(minutes=31))


def test_konfigurierte_reihenfolge_gilt_fuer_auto(lauf, monkeypatch):
    for abo in ("Claude", "Codex"):
        lauf.revolver.sperre_setzen(abo, _Uhr.now())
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


def test_limit_mit_freigabezeit_sperrt_bis_dahin(lauf, claude_datei):
    # Claude leer (Sitzung 100 %), damit Ergo als naechste Patrone uebernimmt.
    _reserve_messen("five_hour", 1)
    lauf.limits.add("codex")
    lauf.freigaben["codex"] = _Uhr.now() + timedelta(hours=2)
    _starten(lauf)
    _abschluss(lauf, "fertig")
    assert _anbieter(lauf) == ["codex", "ergo"]
    assert lauf.revolver.sperre_ende("Codex") == _Uhr.now() + timedelta(hours=2, minutes=2)


def _schalter(monkeypatch):
    werte = {
        "bruecke_aktiv": False, "leitstand_aktiv": False,
        "revolver_reihenfolge": ["Ergo", "DeepSeek", "Codex", "Claude", "Kimi"],
        "revolver_aus": ["Ergo", "DeepSeek"],
        "ausfallwechsel_automatisch": False,
    }
    monkeypatch.setattr(fenster, "einstellungen_lesen", lambda: dict(werte))
    return werte


@pytest.mark.parametrize("name", ["Ergo", "DeepSeek"])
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
    for abo in ("Claude", "Codex"):
        lauf.revolver.sperre_setzen(abo, _Uhr.now())
    from core import pfade

    werte = _schalter(monkeypatch)
    monkeypatch.setattr(pfade, "EINSTELLUNGEN_DATEI", tmp_path / "einstellungen.json")
    monkeypatch.setattr(fenster, "einstellungen_lesen", pfade.einstellungen_lesen)
    werte["revolver_aus"] = []
    assert pfade.einstellungen_schreiben(werte)
    _starten(lauf)
    _abschluss(lauf, "fertig")
    lauf.revolver.entsperren("Codex")
    werte["revolver_aus"] = ["Ergo", "DeepSeek"]
    assert pfade.einstellungen_schreiben(werte)
    _starten(lauf)
    _warten(lauf.app, lambda: not lauf.bank._auftrag_laeuft)
    assert _anbieter(lauf) == ["ergo", "codex"]


def test_auto_liest_aenderung_beim_wechsel_nach_limit(lauf, monkeypatch):
    lauf.revolver.sperre_bis("Claude", _Uhr.now() + timedelta(hours=3))
    werte = _schalter(monkeypatch)
    werte["revolver_aus"] = []
    werte["revolver_reihenfolge"].insert(0, "Codex")
    lauf.limits.add("codex")
    _starten(lauf)
    # Das Worker-Ergebnis wird erst beim nächsten Qt-Ereignis verarbeitet.
    werte["revolver_aus"] = ["Ergo", "DeepSeek", "Claude"]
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


@pytest.mark.parametrize("wahl", ["Auto", "Ergo"])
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
    erwartet = "Ausführer: Codex (Auto)" if wahl == "Auto" else "Bauer ausgeschaltet: Ergo"
    assert erwartet in bank._letzter_bericht


def test_code_eins_und_zeitgrenze_wechseln_nur_einmal_je_patrone(lauf, monkeypatch):
    for abo in ("Claude", "Codex"):
        lauf.revolver.sperre_setzen(abo, _Uhr.now())
    _schalter(monkeypatch)["revolver_aus"] = ["Claude"]
    lauf.ausfaelle["ergo"] = Ergebnis("", 1, 4, "ergo endete mit Code 1 ohne Antwort.")
    lauf.ausfaelle["deepseek"] = Ergebnis("", -15, 4, "Zeitgrenze überschritten.")
    _starten(lauf)
    _abschluss(lauf, "fertig")
    assert _anbieter(lauf) == ["ergo", "deepseek", "kimi"]
    assert lauf.netz.auftrag_zurueckbauen.call_count == 2
    assert "Patrone gewechselt: Ergo -> DeepSeek (Grund Ausfall Code 1)" in lauf.bank._letzter_bericht
    assert "Patrone gewechselt: DeepSeek -> Kimi (Grund Ausfall Zeitgrenze)" in lauf.bank._letzter_bericht
    for name in ("Ergo", "DeepSeek"):
        assert lauf.revolver.ist_gestoert(name, _Uhr.now() + timedelta(minutes=29))
        assert not lauf.revolver.ist_gestoert(name, _Uhr.now() + timedelta(minutes=30))
        assert not lauf.revolver.ist_gesperrt(name, _Uhr.now())


def test_alle_ausgefallen_meldet_ursachen_einmal(lauf, monkeypatch):
    for abo in ("Claude", "Codex"):
        lauf.revolver.sperre_setzen(abo, _Uhr.now())
    werte = _schalter(monkeypatch)
    werte["revolver_aus"] = ["Claude"]
    lauf.ausfaelle.update(dict.fromkeys(fenster.BAUER_NAMEN, Ergebnis("", 1, 4)))
    lauf.ausfaelle["deepseek"] = Ergebnis("", 0, 4)
    _starten(lauf)
    _abschluss(lauf, "FEHLER")
    assert _anbieter(lauf) == ["ergo", "deepseek", "kimi"]
    bericht = lauf.bank._letzter_bericht
    for name in ("Ergo", "Kimi"):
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
    lauf.bank.faden.auftrag_geben.assert_called_once_with(auftrag, [], auftragsnummer=7)


def test_qualitaetsschutz_einstellbar(lauf, monkeypatch):
    for abo in ("Claude", "Codex"):
        lauf.revolver.sperre_setzen(abo, _Uhr.now())
    werte = _schalter(monkeypatch)
    werte["revolver_aus"] = []
    werte["revolver_nur_klein"] = ["Ergo"]
    lauf.bank._auftrag_starten("# Ausführer: Auto\nUI-Umbau", [])
    _warten(lauf.app, lambda: not lauf.bank._auftrag_laeuft)
    assert _anbieter(lauf) == ["deepseek"]


def test_feste_patrone_bleibt_bei_ausfall_fest(lauf):
    lauf.ausfaelle["codex"] = Ergebnis("", 1, 4)
    _starten(lauf, "Codex")
    _abschluss(lauf, "FEHLER")
    assert _anbieter(lauf) == ["codex"]
    lauf.bank.faden.auftrag_geben.assert_not_called()
    lauf.netz.auftrag_zurueckbauen.assert_not_called()
    assert "Codex ausdrücklich gewählt." in lauf.bank._letzter_bericht


def test_ausfall_und_spaeterer_neuversuch_wiederholen_keine_patrone(lauf, monkeypatch):
    for abo in ("Claude", "Codex"):
        lauf.revolver.sperre_setzen(abo, _Uhr.now())
    _schalter(monkeypatch)["revolver_aus"] = ["DeepSeek", "Claude"]
    lauf.ausfaelle["ergo"] = Ergebnis("", 1, 4)
    lauf.revolver.stoerung_setzen("Kimi", _Uhr.now() - timedelta(minutes=29))
    _starten(lauf)
    _wartet_neuversuch(lauf)
    assert _anbieter(lauf) == ["ergo"]
    _Uhr.zeit += timedelta(minutes=2)
    lauf.bank._kontingent_fortsetzen()
    _warten(lauf.app, lambda: not lauf.bank._auftrag_laeuft)
    assert _anbieter(lauf) == ["ergo", "kimi"]


def test_fester_codex_wartet_und_setzt_identischen_auftrag_fort(lauf, monkeypatch):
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
    _warten(lauf.app, lambda: lauf.bank._kontingent_uhr.start.called)
    text = "# Ausführer: Codex\nBaue etwas in test.py"
    lauf.bank.faden.auftrag_geben.assert_not_called()
    assert lauf.auftraege == [("codex", text)]
    lauf.netz.auftrag_zurueckbauen.assert_called_once()
    assert not lauf.datei.exists()
    assert lauf.bank._kontingent_info["warte_ausfuehrer"] == "Codex"

    monkeypatch.setattr(fenster.bauer_extern, "bauer_ausfuehren", simuliert)
    monkeypatch.setattr(_Uhr, "zeit", freigabe + timedelta(minutes=2))
    monkeypatch.setattr(lauf.bank, "_naechstes_fremdes_projekt", lambda: None)
    lauf.bank._kontingent_fortsetzen()
    _warten(lauf.app, lambda: not lauf.bank._auftrag_laeuft)
    assert lauf.auftraege == [("codex", text), ("codex", text)]


def test_fester_claude_wartet_und_setzt_identischen_auftrag_fort(lauf, monkeypatch):
    freigabe = _Uhr.now() + timedelta(hours=1)
    _starten(lauf, "Claude")
    punkt = _claude_limit(lauf, freigabe)
    assert lauf.bank._kontingent_info["warte_ausfuehrer"] == "Claude"
    text = "# Ausführer: Claude\nBaue etwas in test.py"
    lauf.netz.auftrag_zurueckbauen.assert_called_once_with(punkt)
    assert lauf.auftraege == []
    assert lauf.revolver.sperre_ende("Claude") == freigabe

    lauf.bank.faden.sitzung.limit_funf_stunden = {
        "utilization": 1, "resets_at": freigabe.timestamp()}
    fenster._leser.werte.return_value = SimpleNamespace(werte=SimpleNamespace(
        sitzung_prozent=100, sitzung_reset=freigabe,
        woche_prozent=100, woche_reset=freigabe, woche_art="gemessen",
    ))
    monkeypatch.setattr(_Uhr, "zeit", freigabe)
    monkeypatch.setattr(lauf.bank, "_naechstes_fremdes_projekt", lambda: None)
    lauf.bank._kontingent_fortsetzen()
    assert lauf.bank.faden.auftrag_geben.call_args_list == [
        call(text, [], auftragsnummer=7), call(text, [], auftragsnummer=7),
    ]
    assert lauf.bank._claude_freigabe(_Uhr.now())


def test_codex_verwendet_bekannten_wochenreset_ohne_zeit_in_limitmeldung(lauf):
    freigabe = _Uhr.now() + timedelta(hours=5)
    lauf.revolver.sperre_setzen("Claude", _Uhr.now())
    fenster._leser.werte.side_effect = lambda dienst: SimpleNamespace(
        werte=SimpleNamespace(woche=SimpleNamespace(reset=freigabe))
        if dienst == "codex" else None)
    # Den Wochenstand erst nach dem Start melden, genau wie der Leser nach dem Lauf.
    fenster._leser.codex_text.side_effect = lambda: (
        "Codex wieder ab 16:00" if lauf.auftraege else "")
    lauf.limits.add("codex")
    _starten(lauf)
    _abschluss(lauf, "fertig")
    assert _anbieter(lauf) == ["codex", "ergo"]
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


@pytest.mark.parametrize("altbestand", [False, True])
def test_erschoepfte_kette_meldet_wartezustand_nach_allen_fuenf_anbietern(
        lauf, monkeypatch, altbestand):
    if altbestand:
        monkeypatch.setattr(fenster, "einstellungen_lesen", lambda: {
            "bruecke_aktiv": False, "leitstand_aktiv": False,
            "revolver_reihenfolge": ["Codex", "Claude", "Kimi", "Ergo", "DeepSeek"],
            "ausfallwechsel_automatisch": False,
        })
    lauf.limits.update(fenster.BAUER_NAMEN)
    _starten(lauf)
    text = "# Ausführer: Auto\nBaue etwas in test.py"
    lauf.bank.faden.auftrag_geben.assert_called_once_with(text, [], auftragsnummer=7)
    assert lauf.auftraege == []
    _claude_limit(lauf)
    _wartet_neuversuch(lauf)
    assert lauf.auftraege == [(name, text) for name in ("codex", "ergo", "kimi", "deepseek")]
    assert lauf.netz.auftrag_zurueckbauen.call_count == 5
    assert not lauf.datei.exists()

    lauf.limits.clear()
    monkeypatch.setattr(_Uhr, "zeit", lauf.revolver.sperre_ende("Codex"))
    monkeypatch.setattr(lauf.bank, "_naechstes_fremdes_projekt", lambda: None)
    lauf.bank._kontingent_fortsetzen()
    assert lauf.bank.faden.auftrag_geben.call_args_list == [
        call(text, [], auftragsnummer=7), call(text, [], auftragsnummer=7),
    ]
    lauf.bank._fertig({"antwort": "Auftrag erledigt"})
    assert not lauf.bank._auftrag_laeuft
    assert _anbieter(lauf) == ["codex", "ergo", "kimi", "deepseek"]
    assert lauf.bank._kontingent_info is None


@pytest.fixture
def ausfuehrer_lauf(lauf):
    lauf.bank._modell_eigenauftrag_rest = 0
    lauf.bank._modell_angesagt = None
    return lauf


@pytest.fixture
def claude_datei(monkeypatch, tmp_path):
    pfad = tmp_path / "kontingent.json"
    monkeypatch.setattr(fenster.claude_limits, "datei", lambda: pfad)
    uhr = lambda: _Uhr.now().astimezone()
    monkeypatch.setattr(fenster, "jetzt_berlin", uhr)
    leser = KontingentLeser(uhr=uhr)
    monkeypatch.setattr(fenster, "_leser", leser)
    return pfad


def _sdk_messen(alter, status="rejected"):
    assert fenster.claude_limits.festhalten({
        "rate_limit_type": "five_hour",
        "status": status,
        "resets_at": (_Uhr.now() + timedelta(hours=1)).timestamp(),
    }, jetzt=(_Uhr.now() - alter).astimezone())


def test_kontingent_entsperrknopf_loescht_dateieintrag_und_speichersperre(
        werkbank, claude_datei, monkeypatch):
    bank, _ = werkbank
    revolver = Revolver()
    monkeypatch.setattr(fenster, "_revolver", revolver)
    monkeypatch.setattr(_Uhr, "zeit", datetime(2026, 11, 19, 11))
    _sdk_messen(timedelta(minutes=1))
    inhalt = json.loads(claude_datei.read_text())
    inhalt["sdk"]["seven_day"] = {"status": "allowed"}
    inhalt["codex"] = {"quelle": "Codex"}
    claude_datei.write_text(json.dumps(inhalt))
    fenster._leser.claude_lesen()
    revolver.claude_dateisperre_abgleichen(_Uhr.now() + timedelta(hours=1), _Uhr.now())
    revolver.sperre_bis("Codex", _Uhr.now() + timedelta(hours=2))
    bank._kontingent_info = {"warte_ausfuehrer": "Claude"}
    bank._auftrag_laeuft = False
    bank._kontingent_uhr = Mock()
    knopf = bank.kontingent_entsperren
    assert knopf.text() == "KONTINGENT-SPERRE AUFHEBEN"
    assert knopf.accessibleName() == "Kontingent-Sperre aufheben"
    knopf.click()
    del inhalt["sdk"]["five_hour"]
    assert json.loads(claude_datei.read_text()) == inhalt
    assert revolver.sperre_ende("Claude") is None
    assert revolver.sperre_ende("Codex") == _Uhr.now() + timedelta(hours=2)
    assert fenster._leser.claude_pause() == (None, "")
    bank._kontingent_uhr.start.assert_called_once_with(0)
    bank.sprecher.sprich.assert_called_once_with(
        "Kontingent-Sperre aufgehoben. Der nächste Auftrag versucht es wieder mit Claude.",
        art="immer",
    )


def test_ausfuehrer_claude_startet_nach_30_minuten_alter_dateisperre(
        ausfuehrer_lauf, claude_datei, monkeypatch):
    lauf = ausfuehrer_lauf
    _sdk_messen(timedelta(minutes=1))
    assert fenster.Werkbank._feste_startfreigabe("Claude", "")[1] is not None
    monkeypatch.setattr(_Uhr, "zeit", _Uhr.now() + timedelta(minutes=30))
    _starten(lauf, "Claude")
    lauf.bank.faden.auftrag_geben.assert_called_once()
    lauf.bank._kontingent_uhr.start.assert_not_called()
    assert lauf.auftraege == []
    assert lauf.revolver.sperre_ende("Claude") is None


def test_ausfuehrer_claude_wartet_bei_frischer_dateisperre(ausfuehrer_lauf, claude_datei):
    lauf = ausfuehrer_lauf
    _sdk_messen(timedelta(minutes=30))
    _starten(lauf, "Claude")
    lauf.bank.faden.auftrag_geben.assert_not_called()
    lauf.bank._kontingent_uhr.start.assert_called_once_with(3_600_000)
    assert lauf.auftraege == []
    lauf.bank.sprecher.sprich.assert_called_with(
        "Claude ausdrücklich gewählt. Claude-Kontingent erschöpft. Auftrag wartet bis 12:00."
        " Es gibt den Knopf „Kontingent-Sperre aufheben“.", art="fehler")


def test_ausfuehrer_claude_neuere_messung_hebt_dateisperre_auf(ausfuehrer_lauf, claude_datei):
    lauf = ausfuehrer_lauf
    _sdk_messen(timedelta(minutes=1))
    assert fenster.Werkbank._feste_startfreigabe("Claude", "")[1] is not None
    _sdk_messen(timedelta(), status="allowed")
    assert fenster._leser.claude_pause()[0] is not None
    _starten(lauf, "Claude")
    lauf.bank.faden.auftrag_geben.assert_called_once()
    lauf.bank._kontingent_uhr.start.assert_not_called()
    assert lauf.revolver.sperre_ende("Claude") is None
    assert lauf.auftraege == []


def test_ausfuehrer_claude_wartet_nach_erneuter_ablehnung(ausfuehrer_lauf, claude_datei):
    lauf = ausfuehrer_lauf
    _sdk_messen(timedelta(minutes=31))
    _starten(lauf, "Claude")
    lauf.bank.faden.auftrag_geben.assert_called_once()
    lauf.bank._kontingent_uhr.start.assert_not_called()
    _sdk_messen(timedelta())
    freigabe = _Uhr.now() + timedelta(hours=1)
    punkt = _claude_limit(lauf, freigabe)
    lauf.netz.auftrag_zurueckbauen.assert_called_once_with(punkt)
    lauf.bank._kontingent_uhr.start.assert_called_once_with(3_600_000)
    assert lauf.revolver.sperre_ende("Claude") == freigabe
    assert lauf.auftraege == []


@pytest.mark.parametrize("name", ["Claude", "Codex"])
def test_ausfuehrer_fest_gesperrt_wartet_und_setzt_gleich_fort(ausfuehrer_lauf, monkeypatch, name):
    lauf = ausfuehrer_lauf
    bis = _Uhr.now() + timedelta(hours=1)
    lauf.revolver.sperre_bis(name, bis)
    _starten(lauf, name)
    satz = f"{name} ausdrücklich gewählt. {name}-Kontingent erschöpft. Auftrag wartet bis 12:00."
    hinweis = " Es gibt den Knopf „Kontingent-Sperre aufheben“." if name == "Claude" else ""
    lauf.bank.sprecher.sprich.assert_called_with(satz + hinweis, art="fehler")
    assert lauf.bank._letzter_bericht == satz
    lauf.bank._kontingent_uhr.start.assert_called_once_with(3_600_000)
    assert lauf.auftraege == []
    lauf.bank.faden.auftrag_geben.assert_not_called()
    lauf.abschliessen.assert_not_called()
    monkeypatch.setattr(lauf.bank, "_naechstes_fremdes_projekt", lambda: None)
    monkeypatch.setattr(_Uhr, "zeit", bis)
    lauf.bank._kontingent_fortsetzen()
    if name == "Claude":
        lauf.bank.faden.auftrag_geben.assert_called_once()
        assert lauf.auftraege == []
    else:
        _warten(lauf.app, lambda: not lauf.bank._auftrag_laeuft)
        assert _anbieter(lauf) == ["codex"]
        assert lauf.bank._letzter_bericht.startswith("Ausführer: Codex\n")
        assert "Modell: " not in lauf.bank._letzter_bericht


def test_ausfuehrer_auto_ueberspringt_claude_sperre(ausfuehrer_lauf):
    lauf = ausfuehrer_lauf
    lauf.revolver.sperre_bis("Claude", _Uhr.now() + timedelta(hours=1))
    _starten(lauf)
    _abschluss(lauf, "fertig")
    assert _anbieter(lauf) == ["codex"]
    assert lauf.bank._letzter_bericht.startswith("Ausführer: Codex (Auto)\n")
    lauf.bank.faden.auftrag_geben.assert_not_called()


def test_ausfuehrer_ohne_kopfzeile_kein_auto_zusatz(ausfuehrer_lauf):
    lauf = ausfuehrer_lauf
    lauf.revolver.sperre_bis("Claude", _Uhr.now() + timedelta(hours=1))
    lauf.bank._auftrag_starten("Baue etwas in test.py", [])
    _warten(lauf.app, lambda: not lauf.bank._auftrag_laeuft)
    assert _anbieter(lauf) == ["codex"]
    assert lauf.bank._letzter_bericht.startswith("Ausführer: Codex\n")


def test_ausfuehrer_claude_limit_mitten_im_lauf(ausfuehrer_lauf):
    lauf = ausfuehrer_lauf
    _starten(lauf, "Claude")
    bis = _Uhr.now() + timedelta(hours=1)
    punkt = _claude_limit(lauf, bis)
    lauf.netz.auftrag_zurueckbauen.assert_called_once_with(punkt)
    assert lauf.auftraege == []
    assert lauf.bank._letzter_bericht == (
        "Claude ausdrücklich gewählt. Claude-Kontingent erschöpft. Auftrag wartet bis 12:00."
    )
    lauf.bank.sprecher.sprich.assert_called_with(
        lauf.bank._letzter_bericht + " Es gibt den Knopf „Kontingent-Sperre aufheben“.",
        art="fehler")


@pytest.mark.parametrize("freigabe", [False, True])
def test_ausfuehrer_codex_limit_mitten_im_lauf(ausfuehrer_lauf, freigabe):
    lauf = ausfuehrer_lauf
    lauf.limits.add("codex")
    if freigabe:
        lauf.freigaben["codex"] = _Uhr.now() + timedelta(hours=1)
    _starten(lauf, "Codex")
    _warten(lauf.app, lambda: not lauf.bank._auftrag_laeuft)
    assert _anbieter(lauf) == ["codex"]
    lauf.bank.faden.auftrag_geben.assert_not_called()
    satz = ("Codex ausdrücklich gewählt. Codex-Kontingent erschöpft. "
            + ("Auftrag wartet bis 12:00." if freigabe else "Auftrag abgebrochen."))
    assert lauf.bank._letzter_bericht.endswith(satz)
    lauf.bank.sprecher.sprich.assert_called_with(satz, art="fehler")
    assert lauf.bank._kontingent_uhr.start.called == freigabe


def test_ausfuehrer_codex_spricht_kein_claude_modell(ausfuehrer_lauf):
    lauf = ausfuehrer_lauf
    _starten(lauf, "Codex")
    lauf.bank._modell_verbunden("claude-sonnet-5")
    lauf.bank.sprecher.sprich.assert_not_called()
    _abschluss(lauf, "fertig")
    lauf.bank.sprecher.sprich.assert_any_call("Codex arbeitet.", art="auftrag")
    assert "Modell:" not in lauf.bank._letzter_bericht


def test_ausfuehrer_farben_und_balkentext(ausgaberahmen, tmp_path):
    farbe = fenster.farbe_fuer_ausfuehrer
    assert {farbe(name) for name in ("Claude", "Anthropic", "Opus", "claude-sonnet-5", "Haiku")} == {
        "#3b82f6"
    }
    assert farbe("Codex") == farbe("OpenAI") == "#22c55e"
    assert farbe("Kimi") == "#fb923c"
    assert farbe("MiniMax") == "#a78bfa"
    assert farbe("Ergo") == "#2dd4bf"
    assert farbe("DeepSeek") == "#facc15"
    assert farbe("Unbekannt") == "#9ca3af"

    bank, app = ausgaberahmen
    grundlagen.stil_laden(app)
    balken = bank.balken
    balken.auftrag_begonnen("code", 3, None)
    balken.ausfuehrer_setzen("Codex")
    assert "Codex" in balken.text.text()
    # Der Ausgaberahmen trägt die Ausführerfarbe, der Balken den Namen.
    bank.ausgabekopf.lebenszeichen_starten("Codex", tmp_path)
    rahmen = bank.ausgaberahmen
    assert rahmen.grab().toImage().pixelColor(rahmen.width() // 2, 0).name() == farbe("Codex")
    bank.ausgabekopf.lebenszeichen_stoppen()


@pytest.fixture
def ausgaberahmen(werkbank, monkeypatch, request):
    bank, app = werkbank
    bank._kopf_schrift_merker = None
    monkeypatch.setattr(grundlagen, "_roh_stil", "")
    monkeypatch.setattr(grundlagen, "_letzter_faktor", None)
    ursprungsstil = app.styleSheet()
    request.addfinalizer(lambda: app.setStyleSheet(ursprungsstil))
    return bank, app


def test_ausgaberahmen_zeigt_arbeitsfarbe_und_leerlauf(ausgaberahmen, tmp_path):
    bank, app = ausgaberahmen
    grundlagen.stil_laden(app)
    bank.show()
    bank.verlauf.setFocus()
    app.processEvents()
    assert bank.verlauf.hasFocus()
    rahmen = bank.ausgaberahmen

    def kantenfarben(bild):
        mitte_x, mitte_y = bild.width() // 2, bild.height() // 2
        kanten = [(0, mitte_y), (bild.width() - 1, mitte_y),
                  (mitte_x, 0), (mitte_x, bild.height() - 1)]
        return [bild.pixelColor(x, y).name() for x, y in kanten]

    leer = kantenfarben(rahmen.grab().toImage())
    for name in ("Claude", "Opus", "Codex", "Kimi", "MiniMax", "Ergo", "DeepSeek", "Unbekannt"):
        bank.ausgabekopf.lebenszeichen_starten(name, tmp_path)
        farbe = fenster.farbe_fuer_ausfuehrer(name)
        assert kantenfarben(rahmen.grab().toImage()) == [farbe] * 4
        assert farbe not in leer
        verlauf = bank.verlauf.grab().toImage()
        assert verlauf.pixelColor(verlauf.width() // 2, 1).name() == "#ffcc33"

    bank.ausgabekopf.lebenszeichen_stoppen()
    assert kantenfarben(rahmen.grab().toImage()) == leer


def test_ausgaberahmen_verwendet_breitenkonstante_und_gemeinsame_farbe(
        ausgaberahmen, monkeypatch, tmp_path):
    bank, app = ausgaberahmen
    assert grundlagen.AUSGABERAHMEN_BREITE == 6
    monkeypatch.setattr(grundlagen, "AUSGABERAHMEN_BREITE", 9)
    monkeypatch.setitem(grundlagen._AUSFUEHRER_FARBEN, "codex", "#123456")
    grundlagen.stil_laden(app)
    grundlagen.stil_anwenden(1.4)
    bank.show()
    app.processEvents()
    bank.ausgabekopf.lebenszeichen_starten("Codex", tmp_path)

    rahmen = bank.ausgaberahmen
    breite = grundlagen.AUSGABERAHMEN_BREITE
    assert bank.verlauf.geometry() == rahmen.rect().adjusted(breite, breite, -breite, -breite)
    bild = rahmen.grab().toImage()
    mitte = rahmen.width() // 2
    assert bild.pixelColor(mitte, breite - 1).name() == "#123456"
    assert bild.pixelColor(mitte, breite).name() != "#123456"
    bank.ausgabekopf.lebenszeichen_stoppen()


def test_ausfuehrer_minimax_ausfall_bricht_ohne_wechsel_ab(ausfuehrer_lauf):
    lauf = ausfuehrer_lauf
    lauf.ausfaelle["minimax"] = Ergebnis("", 2, 1, "Dienst ausgefallen")
    _starten(lauf, "MiniMax")
    _abschluss(lauf, "FEHLER")
    assert _anbieter(lauf) == ["minimax"]
    lauf.bank.faden.auftrag_geben.assert_not_called()
    satz = "MiniMax ausdrücklich gewählt. Dienst ausgefallen. Auftrag abgebrochen."
    assert lauf.bank._letzter_bericht == (
        "Ausführer: MiniMax\n"
        "Werkzeuge: Lesen im Projekt, Ändern im Projekt, Bauen und Testen\n"
        f"Vertrauensstufe: eng\n\n{satz}"
    )
    lauf.bank.sprecher.sprich.assert_called_with(satz, art="fehler")


def test_minimax_bleibt_ausdruecklich_waehlbar(lauf):
    _starten(lauf, "MiniMax")
    _abschluss(lauf, "fertig")
    assert _anbieter(lauf) == ["minimax"]
    assert "MiniMax" not in lauf.revolver.reihenfolge
    assert "MiniMax" in lauf.revolver.ausgeschaltet


@pytest.mark.parametrize("text, anbieter", [
    ("Ändere a.py und b.py", ["ergo"]),
    ("Ändere a.py, b.py und c.py", ["kimi"]),
    ("Kopfzeile: Art=REVIEW\nPrüfe a.py", ["kimi"]),
    ("Kopfzeile: Art=FIXER\nÄndere a.py", ["kimi"]),
])
def test_auto_ergo_nur_als_bauer_fuer_kleine_auftraege(lauf, monkeypatch, text, anbieter):
    for abo in ("Claude", "Codex"):
        lauf.revolver.sperre_setzen(abo, _Uhr.now())
    werte = _schalter(monkeypatch)
    werte["revolver_aus"] = ["DeepSeek"]
    werte["revolver_nur_klein"] = []
    lauf.bank._auftrag_starten(f"# Ausführer: Auto\n{text}", [])
    _warten(lauf.app, lambda: not lauf.bank._auftrag_laeuft)
    assert _anbieter(lauf) == anbieter


def test_ausfuehrer_claude_bericht_nennt_modell_des_laufs(ausfuehrer_lauf):
    lauf = ausfuehrer_lauf
    _starten(lauf, "Claude")
    lauf.bank._modell_verbunden("claude-opus-5")
    # Der Arbeitsfaden kann beim Aufbau des Berichts schon zurückgeschaltet haben.
    lauf.bank._fertig({"antwort": "Auftrag erledigt"})
    assert "Modell: Opus 5" in lauf.bank._letzter_bericht
    lauf.bank.sprecher.sprich.assert_any_call(
        "Achtung, verbunden mit Opus 5 statt Sonnet 5.", art="immer")



def test_ausfuehrer_claude_abgestuerzter_faden(ausfuehrer_lauf):
    lauf = ausfuehrer_lauf
    _starten(lauf, "Claude")
    lauf.bank._claude_faden_beendet()
    _abschluss(lauf, "FEHLER")
    assert lauf.auftraege == []
    satz = "Claude ausdrücklich gewählt. Claude-Arbeitsfaden ausgefallen. Auftrag abgebrochen."
    assert satz in lauf.bank._letzter_bericht
    lauf.bank.sprecher.sprich.assert_called_with(satz, art="fehler")


def _reserve_messen(typ="seven_day", auslastung=.90):
    assert fenster.claude_limits.festhalten({
        "rate_limit_type": typ,
        "status": "allowed",
        "utilization": auslastung,
        "resets_at": (_Uhr.now() + timedelta(days=1)).timestamp(),
    }, jetzt=_Uhr.now().astimezone())


@pytest.mark.parametrize("eilmodus", [False, True])
@pytest.mark.parametrize("zustand", ["frei", "reserve", "leer"])
def test_openrouter_wahl_umgeht_kontingentbedingung_nicht(
        ausfuehrer_lauf, claude_datei, monkeypatch, zustand, eilmodus):
    lauf = ausfuehrer_lauf
    werte = _schalter(monkeypatch)
    if eilmodus:
        werte[fenster.claude_openrouter.BETRIEBSART] = fenster.claude_openrouter.EILMODUS
    if zustand == "reserve":
        _reserve_messen()
    elif zustand == "leer":
        _sdk_messen(timedelta(minutes=1))
    lauf.bank.faden.isFinished.return_value = False
    text = ("Ausführer: claude-openrouter\n"
            "Werkzeuge: Lesen im Projekt, Bauen und Testen\n"
            "Bauauftrag: installieren\nInstalliere das Paket.")
    lauf.bank._auftrag_starten(text, [], block_nummer=3)
    if zustand == "leer" and eilmodus:
        lauf.bank.faden.openrouter_auftrag_geben.assert_called_once_with(text, [], 3)
        lauf.bank.faden.auftrag_geben.assert_not_called()
    else:
        lauf.bank.faden.openrouter_auftrag_geben.assert_not_called()
        if zustand == "frei":
            lauf.bank.faden.auftrag_geben.assert_called_once()


@pytest.mark.parametrize("eilmodus", [False, True])
def test_bauauftrag_wechselt_nach_claude_ablehnung(
        ausfuehrer_lauf, claude_datei, monkeypatch, eilmodus):
    lauf = ausfuehrer_lauf
    werte = fenster.einstellungen_lesen()
    monkeypatch.setattr(fenster, "einstellungen_lesen", lambda: dict(werte))
    if eilmodus:
        werte[fenster.claude_openrouter.BETRIEBSART] = fenster.claude_openrouter.EILMODUS
    lauf.bank.faden.isFinished.return_value = False
    text = ("Werkzeuge: Lesen im Projekt, Bauen und Testen\n"
            "Bauauftrag: dienstneustart\nStarte den Dienst neu.")
    lauf.bank._auftrag_starten(text, [], block_nummer=3)
    lauf.bank.faden.auftrag_geben.assert_called_once()
    _claude_limit(lauf)
    _warten(lauf.app, lambda: not lauf.bank._auftrag_laeuft)
    assert _anbieter(lauf) == ["codex"]
    lauf.bank.faden.openrouter_auftrag_geben.assert_not_called()


def test_normalbetrieb_bauauftrag_kehrt_nach_sdk_pause_zu_claude_zurueck(
        ausfuehrer_lauf, claude_datei, monkeypatch):
    lauf = ausfuehrer_lauf
    _sdk_messen(timedelta(minutes=1))
    lauf.bank.faden.isFinished.return_value = False
    text = ("Werkzeuge: Lesen im Projekt, Bauen und Testen\n"
            "Bauauftrag: bauen\nBaue das Paket.")
    lauf.bank._auftrag_starten(text, [], block_nummer=3)
    _warten(lauf.app, lambda: not lauf.bank._auftrag_laeuft)
    assert _anbieter(lauf) == ["codex"]
    lauf.bank.faden.auftrag_geben.assert_not_called()

    monkeypatch.setattr(_Uhr, "zeit", _Uhr.now() + timedelta(hours=2))
    lauf.bank._auftrag_starten(text, [], block_nummer=4)
    lauf.bank.faden.auftrag_geben.assert_called_once()
    lauf.bank.faden.openrouter_auftrag_geben.assert_not_called()


@pytest.mark.parametrize("auto", [False, True])
def test_reserve_weicht_bei_standard_und_auto_aus(ausfuehrer_lauf, claude_datei, auto):
    lauf = ausfuehrer_lauf
    _reserve_messen()
    if auto:
        _starten(lauf)
    else:
        lauf.bank._auftrag_starten("Baue etwas in test.py", [], block_nummer=3)
    _warten(lauf.app, lambda: not lauf.bank._auftrag_laeuft)
    lauf.bank.faden.auftrag_geben.assert_not_called()
    assert _anbieter(lauf) == ["codex"]


def test_reserve_fest_gewaehlt_wartet_auf_klick(ausfuehrer_lauf, claude_datei, monkeypatch):
    lauf = ausfuehrer_lauf
    _reserve_messen()
    _starten(lauf, "Claude")
    lauf.bank.faden.auftrag_geben.assert_not_called()
    lauf.bank._kontingent_uhr.start.assert_not_called()
    assert not lauf.auftraege
    assert "Woche bei 90 % (Grenze 90 %)" in lauf.bank._kontingent_info["warte_grund"]
    lauf.bank._kontingent_sperre_aufheben()
    lauf.bank._kontingent_uhr.start.assert_called_once_with(0)
    monkeypatch.setattr(lauf.bank, "_naechstes_fremdes_projekt", lambda: None)
    lauf.bank._kontingent_fortsetzen()
    lauf.bank.faden.auftrag_geben.assert_called_once()


def test_reserve_gilt_beim_nachreichen(ausfuehrer_lauf, claude_datei, monkeypatch):
    lauf = ausfuehrer_lauf
    faden = lauf.bank.faden
    monkeypatch.setattr(lauf.bank, "faden", None)
    lauf.bank._auftrag_starten("Baue etwas in test.py", [], block_nummer=3)
    assert lauf.bank._wartende_auftraege
    _reserve_messen()
    monkeypatch.setattr(lauf.bank, "faden", faden)
    lauf.bank._wartende_absenden()
    _warten(lauf.app, lambda: not lauf.bank._auftrag_laeuft)
    faden.auftrag_geben.assert_not_called()
    assert _anbieter(lauf) == ["codex"]


def test_reserve_gilt_bei_weitergabe(ausfuehrer_lauf, claude_datei, monkeypatch):
    lauf = ausfuehrer_lauf
    lauf.bank.faden.sitzung.modell_name = "claude-opus-5"
    werte = {
        "revolver_reihenfolge": ["Codex", "Claude", "Ergo", "Kimi", "DeepSeek"],
        "bruecke_aktiv": False, "leitstand_aktiv": False,
    }
    monkeypatch.setattr(fenster, "einstellungen_lesen", lambda: werte)
    _reserve_messen()
    lauf.limits.add("codex")
    _starten(lauf)
    _warten(lauf.app, lambda: not lauf.bank._auftrag_laeuft)
    lauf.bank.faden.auftrag_geben.assert_not_called()
    assert _anbieter(lauf) == ["codex"]
    assert lauf.bank._kontingent_info is not None


def test_reserve_gilt_beim_neuversuch_nur_mit_claude(ausfuehrer_lauf, claude_datei, monkeypatch):
    lauf = ausfuehrer_lauf
    werte = _schalter(monkeypatch)
    werte["revolver_aus"] = ["Codex", "Kimi"]
    text = "# Ausführer: Auto\nUI-Umbau in test.py und stil.qss"
    _reserve_messen()
    lauf.bank._auftrag_starten(text, [], block_nummer=3)
    assert lauf.bank._kontingent_info["revolver"][1]
    lauf.bank._kontingent_fortsetzen()
    lauf.bank.faden.auftrag_geben.assert_not_called()
    monkeypatch.setattr(_Uhr, "zeit", _Uhr.now() + timedelta(minutes=31))
    lauf.bank._kontingent_fortsetzen()
    lauf.bank.faden.auftrag_geben.assert_called_once_with(text, [], auftragsnummer=3)


@pytest.mark.parametrize("ausfuehrer", ["Auto", "Claude", None])
def test_spaete_reservesperre_wird_im_hauptfenster_behandelt(
        ausfuehrer_lauf, claude_datei, ausfuehrer):
    lauf = ausfuehrer_lauf
    if ausfuehrer is None:
        lauf.bank._auftrag_starten("Baue etwas in test.py", [], block_nummer=3)
    else:
        _starten(lauf, ausfuehrer)
    lauf.bank.faden.auftrag_geben.assert_called_once()
    _reserve_messen()
    grund = "Woche bei 90 % (Grenze 90 %)"
    lauf.bank._fertig({"kontingent_reserve": grund})
    if ausfuehrer == "Claude":
        assert grund in lauf.bank._kontingent_info["warte_grund"]
        lauf.bank._kontingent_uhr.start.assert_not_called()
        assert not lauf.auftraege
    else:
        _warten(lauf.app, lambda: not lauf.bank._auftrag_laeuft)
        assert _anbieter(lauf) == ["codex"]
    lauf.bank.faden.auftrag_geben.assert_called_once()


def _ausfall_ein(lauf, monkeypatch, reihe=("Codex", "Kimi", "Claude", "Ergo", "DeepSeek")):
    werte = _schalter(monkeypatch)
    werte.update(revolver_reihenfolge=list(reihe),
                 revolver_aus=[name for name in lauf.revolver.reihenfolge if name not in reihe],
                 ausfallwechsel_automatisch=True)
    return werte


@pytest.mark.parametrize("fehler", [
    Ergebnis("", 1, 4, "codex endete mit Code 1 ohne Antwort."),
    Ergebnis("usage limit reached", 1, 4, "HTTP 429", limit=True),
    Ergebnis("", 1, 4, "401 Unauthorized"),
    Ergebnis("", None, 4, "Dienst nicht erreichbar"),
    Ergebnis("", -15, 4, "Zeitgrenze überschritten."),
    Ergebnis("", -15, 16, "Start-Zeitüberschreitung."),
])
def test_fester_codex_startausfall_allein_erlaubt_kein_kimi(lauf, monkeypatch, fehler):
    _ausfall_ein(lauf, monkeypatch)
    lauf.ausfaelle["codex"] = fehler
    _starten(lauf, "Codex")
    _abschluss(lauf, "FEHLER")
    assert _anbieter(lauf) == ["codex"]
    assert "Kimi" not in lauf.bank._letzter_bericht


def test_codex_limit_bei_leerem_claude_wechselt_sichtbar_an_kimi(lauf, monkeypatch):
    _ausfall_ein(lauf, monkeypatch)
    lauf.revolver.sperre_setzen("Claude", _Uhr.now())
    lauf.limits.add("codex")
    _starten(lauf, "Codex")
    _abschluss(lauf, "fertig")
    assert _anbieter(lauf) == ["codex", "kimi"]
    assert lauf.auftraege[0][1] == lauf.auftraege[1][1]
    assert lauf.bank._letzter_bericht.startswith("Ausführer: Kimi\nPatrone gewechselt: Codex -> Kimi")
    assert "Gewechselt von Codex zu Kimi, Grund:" in lauf.bank._letzter_bericht
    lauf.bank.sprecher.sprich.assert_any_call(
        "Codex nicht verfügbar, Auftrag geht an Kimi.", art="immer")


def test_auto_start_überspringt_claude_sonnet_bei_bauen(lauf, monkeypatch):
    _ausfall_ein(lauf, monkeypatch, ("Claude", "Kimi"))
    _starten(lauf)
    lauf.bank.faden.auftrag_geben.assert_not_called()
    _wartet_neuversuch(lauf)
    assert _anbieter(lauf) == []


@pytest.mark.parametrize("wahl", ["Codex", "Auto"])
@pytest.mark.parametrize("fehler", [
    Ergebnis("", 1, 16, "codex endete mit Code 1 ohne Antwort."),
    Ergebnis("usage limit reached", 1, 16, "HTTP 429", limit=True),
])
def test_spater_fehler_wechselt_nicht_mitten_im_lauf(lauf, monkeypatch, fehler, wahl):
    _ausfall_ein(lauf, monkeypatch)
    lauf.ausfaelle["codex"] = fehler
    _starten(lauf, wahl)
    _abschluss(lauf, "FEHLER")
    assert _anbieter(lauf) == ["codex"]
    lauf.netz.auftrag_zurueckbauen.assert_not_called()
    if wahl == "Codex":
        assert "Codex ausdrücklich gewählt" in lauf.bank._letzter_bericht


def test_alle_gesperrt_warten_mit_grund_und_reset_je_ausfuehrer(lauf, monkeypatch):
    _ausfall_ein(lauf, monkeypatch, ("Codex", "Kimi"))
    bis_codex = _Uhr.now() + timedelta(hours=2)
    bis_kimi = _Uhr.now() + timedelta(hours=1)
    lauf.revolver.sperre_bis("Codex", bis_codex)
    lauf.revolver.sperre_bis("Kimi", bis_kimi)
    _starten(lauf, "Codex")
    _warten(lauf.app, lambda: lauf.chat.called)
    assert _anbieter(lauf) == []
    status = lauf.bank._status_zeigen.call_args.args[0]
    assert "Codex:" in status and "Kimi:" in status
    assert f"Reset {bis_codex:%d.%m. %H:%M}" in status
    assert f"Reset {bis_kimi:%d.%m. %H:%M}" in status
    lauf.bank._kontingent_uhr.start.assert_called_once_with(3_600_000)


def test_auto_wartetext_nennt_claude_reserve(lauf, monkeypatch, claude_datei):
    _ausfall_ein(lauf, monkeypatch, ("Claude", "Codex", "Kimi"))
    _reserve_messen()
    lauf.revolver.sperre_bis("Codex", _Uhr.now() + timedelta(hours=2))
    lauf.revolver.sperre_bis("Kimi", _Uhr.now() + timedelta(hours=1))
    _starten(lauf)
    _warten(lauf.app, lambda: lauf.chat.called)
    assert "Claude: Woche bei 90 % (Grenze 90 %)" in lauf.bank._status_zeigen.call_args.args[0]


def test_wartender_auftrag_wird_vor_dem_original_reset_neu_zugeteilt(lauf, monkeypatch):
    lauf.revolver.sperre_bis("Claude", _Uhr.now() + timedelta(hours=3))
    _ausfall_ein(lauf, monkeypatch, ("Codex", "Kimi"))
    lauf.revolver.sperre_bis("Codex", _Uhr.now() + timedelta(hours=2))
    lauf.revolver.sperre_bis("Kimi", _Uhr.now() + timedelta(hours=1))
    _starten(lauf, "Codex")
    _warten(lauf.app, lambda: lauf.chat.called)
    lauf.chat.reset_mock()
    lauf.bank._kontingent_uhr.start.assert_called_once_with(3_600_000)
    monkeypatch.setattr(_Uhr, "zeit", lauf.revolver.sperre_ende("Kimi"))
    monkeypatch.setattr(lauf.bank, "_naechstes_fremdes_projekt", lambda: None)
    lauf.bank._kontingent_fortsetzen()
    _abschluss(lauf, "fertig")
    assert _anbieter(lauf) == ["kimi"]
    assert lauf.revolver.ist_gesperrt("Codex", _Uhr.now())


def test_gesperrter_fester_ausfuehrer_geht_vor_dem_start_weiter(lauf, monkeypatch):
    lauf.revolver.sperre_bis("Claude", _Uhr.now() + timedelta(hours=3))
    _ausfall_ein(lauf, monkeypatch, ("Codex", "Kimi"))
    lauf.revolver.sperre_bis("Codex", _Uhr.now() + timedelta(hours=2))
    _starten(lauf, "Codex")
    _abschluss(lauf, "fertig")
    assert _anbieter(lauf) == ["kimi"]
    assert "Patrone gewechselt: Codex -> Kimi" in lauf.bank._letzter_bericht


def test_einziger_gesperrter_fester_ausfuehrer_wartet_und_startet_nach_reset(
        lauf, monkeypatch):
    _ausfall_ein(lauf, monkeypatch, ("Codex",))
    bis = _Uhr.now() + timedelta(hours=2)
    lauf.revolver.sperre_bis("Codex", bis)
    _starten(lauf, "Codex")
    _warten(lauf.app, lambda: lauf.chat.called)
    lauf.chat.assert_called_once_with("CWB: Auftrag 3 WARTET (Testprojekt)")
    assert _anbieter(lauf) == []
    assert f"Reset {bis:%d.%m. %H:%M}" in lauf.bank._status_zeigen.call_args.args[0]
    lauf.bank._kontingent_uhr.start.assert_called_once_with(7_200_000)

    lauf.chat.reset_mock()
    monkeypatch.setattr(_Uhr, "zeit", bis)
    monkeypatch.setattr(lauf.bank, "_naechstes_fremdes_projekt", lambda: None)
    lauf.bank._kontingent_fortsetzen()
    _abschluss(lauf, "fertig")
    assert _anbieter(lauf) == ["codex"]


def test_nur_ungeeignete_restkandidaten_brechen_statt_zu_warten_ab(lauf, monkeypatch):
    _ausfall_ein(lauf, monkeypatch, ("Codex", "Claude"))
    lauf.ausfaelle["codex"] = Ergebnis("", 1, 4, "Code 1 ohne Antwort")
    _starten(lauf, "Codex")
    _abschluss(lauf, "FEHLER")
    assert _anbieter(lauf) == ["codex"]
    assert "Bash-Sandbox" in lauf.bank._letzter_bericht
    lauf.bank._kontingent_uhr.start.assert_not_called()


def test_ersatz_behaelt_werkzeugzettel_und_vertrauen_des_originals_als_obergrenze(
        lauf, monkeypatch):
    lauf.revolver.sperre_bis("Claude", _Uhr.now() + timedelta(hours=3))
    werte = _ausfall_ein(lauf, monkeypatch)
    werte.update(vertrauen_codex="eng", vertrauen_kimi="weit")
    lauf.ausfaelle["codex"] = Ergebnis("Usage limit reached", 1, 4, limit=True)
    _starten(lauf, "Codex")
    _abschluss(lauf, "fertig")
    assert lauf.vertraege == [("codex", "eng"), ("kimi", "eng")]
    assert "Vertrauensstufe: eng" in lauf.bank._letzter_bericht
    assert lauf.auftraege[0][1] == lauf.auftraege[1][1]


def test_claude_mit_defekter_bash_sandbox_wird_als_ersatz_uebersprungen(lauf, monkeypatch):
    _ausfall_ein(lauf, monkeypatch, ("Codex", "Claude", "Kimi"))
    lauf.ausfaelle["codex"] = Ergebnis("", 1, 4, "Code 1 ohne Antwort")
    _starten(lauf, "Codex")
    _abschluss(lauf, "FEHLER")
    assert _anbieter(lauf) == ["codex"]
    lauf.bank.faden.auftrag_geben.assert_not_called()


def test_claude_reserve_bleibt_beim_wechsel_erhalten(lauf, monkeypatch, claude_datei):
    _ausfall_ein(lauf, monkeypatch, ("Claude", "Codex", "Kimi"))
    _reserve_messen()
    _starten(lauf, "Claude")
    _abschluss(lauf, "fertig")
    assert _anbieter(lauf) == ["codex"]
    lauf.bank.faden.auftrag_geben.assert_not_called()
    assert "Woche bei 90 % (Grenze 90 %)" in lauf.bank._letzter_bericht


def test_spates_claude_limit_wechselt_nicht_mitten_im_lauf(lauf, monkeypatch, claude_datei):
    _ausfall_ein(lauf, monkeypatch, ("Claude", "Kimi"))
    text = ("# Ausführer: Claude\nWerkzeuge: Lesen im Projekt, Ändern im Projekt\n"
            "Ändere test.py")
    lauf.bank._auftrag_starten(text, [], bruecke_nummer=7, block_nummer=3,
                              eingang_datei="Auftragsdatei")
    monkeypatch.setattr(_Uhr, "zeit", _Uhr.now() + timedelta(seconds=16))
    _claude_limit(lauf, _Uhr.now() + timedelta(hours=1))
    assert _anbieter(lauf) == []
    assert "Auftrag wartet" in lauf.bank._letzter_bericht
    lauf.bank.faden.auftrag_geben.assert_called_once()


def test_spates_claude_limit_im_auto_wechselt_nicht(lauf, monkeypatch, claude_datei):
    _ausfall_ein(lauf, monkeypatch, ("Claude", "Kimi"))
    text = ("# Ausführer: Auto\nWerkzeuge: Lesen im Projekt, Ändern im Projekt\n"
            "Ändere test.py")
    lauf.bank._auftrag_starten(text, [], bruecke_nummer=7, block_nummer=3,
                              eingang_datei="Auftragsdatei")
    monkeypatch.setattr(_Uhr, "zeit", _Uhr.now() + timedelta(seconds=16))
    _claude_limit(lauf, _Uhr.now() + timedelta(hours=1))
    _abschluss(lauf, "FEHLER")
    assert _anbieter(lauf) == []
    lauf.netz.auftrag_zurueckbauen.assert_not_called()


def test_frueh_scheiternder_claude_ersatz_behaelt_wechselhistorie(lauf, monkeypatch):
    _ausfall_ein(lauf, monkeypatch, ("Codex", "Claude", "Kimi"))
    lauf.ausfaelle["codex"] = Ergebnis("", 1, 4, "Code 1 ohne Antwort")
    text = ("# Ausführer: Codex\nWerkzeuge: Lesen im Projekt, Ändern im Projekt\n"
            "Oberfläche in fenster.py anpassen")
    lauf.bank._auftrag_starten(text, [], bruecke_nummer=7, block_nummer=3,
                              eingang_datei="Auftragsdatei")
    _warten(lauf.app, lambda: lauf.bank.faden.auftrag_geben.called)
    lauf.bank._fertig({"fehler": "401 Unauthorized"})
    _abschluss(lauf, "FEHLER")
    assert _anbieter(lauf) == ["codex"]
    assert "Patrone gewechselt: Codex -> Claude" in lauf.bank._letzter_bericht
    assert "Patrone gewechselt: Claude -> Kimi" not in lauf.bank._letzter_bericht


def test_oberflaechenarbeit_bevorzugt_claude_als_ersatz(lauf, monkeypatch):
    _ausfall_ein(lauf, monkeypatch, ("Codex", "Ergo", "Claude", "Kimi"))
    lauf.ausfaelle["codex"] = Ergebnis("", 1, 4, "Code 1 ohne Antwort")
    text = ("# Ausführer: Codex. Rechte=voll.\n"
            "Werkzeuge: Lesen im Projekt, Ändern im Projekt\n"
            "Oberfläche in fenster.py und stil.qss anpassen")
    lauf.bank._auftrag_starten(text, [], bruecke_nummer=7, block_nummer=3,
                              eingang_datei="Auftragsdatei")
    _warten(lauf.app, lambda: lauf.bank.faden.auftrag_geben.called)
    lauf.bank._fertig({"antwort": "Oberfläche fertig"})
    _abschluss(lauf, "fertig")
    assert _anbieter(lauf) == ["codex"]


def test_oberflaechenarbeit_meldet_hinweis_wenn_claude_ungeeignet(lauf, monkeypatch):
    lauf.revolver.sperre_bis("Claude", _Uhr.now() + timedelta(hours=3))
    _ausfall_ein(lauf, monkeypatch, ("Codex", "Claude", "Ergo", "Kimi"))
    lauf.ausfaelle["codex"] = Ergebnis("Usage limit reached", 1, 4, limit=True)
    text = "# Ausführer: Codex\nOberfläche in fenster.py anpassen und testen"
    lauf.bank._auftrag_starten(text, [], bruecke_nummer=7, block_nummer=3,
                              eingang_datei="Auftragsdatei")
    _abschluss(lauf, "fertig")
    assert _anbieter(lauf) == ["codex", "ergo"]
    assert "Oberflächen-Arbeit:" in lauf.bank._letzter_bericht
    assert "Daher Ergo" in lauf.bank._letzter_bericht


def test_alle_frueh_ausgefallen_brechen_nach_je_einem_versuch_ab(lauf, monkeypatch):
    _ausfall_ein(lauf, monkeypatch, ("Codex", "Kimi"))
    lauf.ausfaelle["codex"] = Ergebnis("", 1, 4, "Code 1 ohne Antwort")
    lauf.ausfaelle["kimi"] = Ergebnis("", 1, 3, "Code 1 ohne Antwort")
    _starten(lauf, "Codex")
    _abschluss(lauf, "FEHLER")
    assert _anbieter(lauf) == ["codex"]
    assert "- Codex: Ausfall Code 1" in lauf.bank._letzter_bericht
    assert "- Kimi: Ausfall Code 1" not in lauf.bank._letzter_bericht
    lauf.bank._kontingent_uhr.start.assert_not_called()


def test_rollensperre_leitet_expliziten_ausfuehrer_weiter_auch_ohne_ausfallwechsel(ausfuehrer_lauf):
    lauf = ausfuehrer_lauf
    fenster.rollen.verwalten(lauf.bank.projekt.pfad, {"aktion": "setzen", "rollen": {"bauen": ["Codex"]}})
    _starten(lauf, "Claude")
    _abschluss(lauf, "fertig")
    assert _anbieter(lauf) == ["codex"]
    lauf.bank.faden.auftrag_geben.assert_not_called()


def test_qualitaetssperre_wird_bei_automatischer_rollenwahl_beachtet(ausfuehrer_lauf, monkeypatch):
    monkeypatch.setattr(fenster.rollen.pfade, "einstellungen_lesen", lambda: {})
    lauf = ausfuehrer_lauf
    for abo in ("Claude", "Codex"):
        lauf.revolver.sperre_setzen(abo, _Uhr.now())
    projekt = lauf.bank.projekt.pfad
    fenster.rollen.verwalten(projekt, {"aktion": "setzen", "rollen": {"bauen": ["Codex", "Kimi"]}})
    for i in range(3):
        fenster.rollen.erfassen(projekt, "bauen", "Codex", "Codex", {"tests": False}, str(i))
    _starten(lauf)
    _abschluss(lauf, "fertig")
    assert _anbieter(lauf) == ["kimi"]


@pytest.mark.parametrize("claude,codex", [(False, False), (True, False), (False, True), (True, True)])
def test_bezahlte_reserve_braucht_beide_leeren_abos(lauf, monkeypatch, claude, codex):
    werte = _schalter(monkeypatch)
    werte["revolver_aus"] = []
    for name, leer in (("Claude", claude), ("Codex", codex)):
        if leer:
            lauf.revolver.sperre_setzen(name, _Uhr.now())
    for nach in (None, "Codex", "Claude"):
        reihe, _, _ = lauf.bank._revolver_auswahl({"original": "Ändere a.py"}, nach)
        if claude and codex:
            assert set(reihe) == {"Ergo", "Kimi", "DeepSeek"}
        else:
            assert set(reihe) == {n for n, leer in (("Claude", claude), ("Codex", codex)) if not leer}


@pytest.mark.parametrize("prozent", [95, 100])
def test_codex_warnschwelle_ist_kein_leeres_abo(lauf, prozent):
    lauf.revolver.sperre_setzen("Claude", _Uhr.now())
    lauf.revolver.codex_woche_leer = True
    woche = SimpleNamespace(prozent=prozent, abgeleitet=False, reset=_Uhr.now() + timedelta(hours=1))
    fenster._leser.werte.return_value = SimpleNamespace(werte=SimpleNamespace(woche=woche))
    reihe, _, _ = lauf.bank._revolver_auswahl({"original": "Ändere a.py"})
    assert reihe == (["Codex"] if prozent == 95 else ["Ergo", "Kimi", "DeepSeek"])


def test_tageslimit_steht_im_verlauf_ohne_weitergabe(lauf):
    grund = fenster.bauer_extern.openrouter_kosten.LIMIT
    lauf.ausfaelle["kimi"] = Ergebnis(grund=grund)
    _starten(lauf, "Kimi")
    _abschluss(lauf, "FEHLER")
    assert _anbieter(lauf) == ["kimi"]
    lauf.bank._verlauf_anhaengen.assert_any_call(grund, "hinweis")


@pytest.fixture(autouse=True)
def _chat_zustellung_einschalten(monkeypatch):
    from core import fenster

    monkeypatch.setattr(fenster, "_chat_zustellung_aktiv", lambda: True)
