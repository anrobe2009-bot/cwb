"""Tests für die Anzeige der Fremdbauer (Ereignisse, Kürzung, Start-/Fertigzeile, Schlüssel)."""

import json
import logging
from datetime import datetime

import pytest

try:
    from . import fremdbauer_anzeige as fa
except ImportError:  # direkter Aufruf aus core/
    import fremdbauer_anzeige as fa


def _ereignis(typ, **item):
    return json.dumps({"type": typ, "item": item})


def test_modelltext_und_denkschritt():
    assert fa.ereignis_uebersetzen(_ereignis("item.completed", type="agent_message", text="Hallo")) \
        == ("antwort", "text", "Hallo")
    assert fa.ereignis_uebersetzen(_ereignis("item.completed", type="reasoning", text="Prüfe."))[0] \
        == "denkt"


def test_befehl_start_und_fehlercode():
    art, kennung, text = fa.ereignis_uebersetzen(
        _ereignis("item.started", type="command_execution", command="ls -l\npwd"))
    assert (art, kennung) == ("fuehrt_aus", "befehl")
    assert text == "führt aus: ls -l ↵ pwd"
    art, kennung, text = fa.ereignis_uebersetzen(
        _ereignis("item.completed", type="command_execution", status="completed", exit_code=2))
    assert (art, kennung) == ("hinweis", "werkzeug") and "Code 2" in text
    assert fa.ereignis_uebersetzen(
        _ereignis("item.completed", type="command_execution", status="completed", exit_code=0)
    ) == ("", "", "")


def test_datei_geaendert_nennt_pfade():
    art, kennung, text = fa.ereignis_uebersetzen(_ereignis(
        "item.completed", type="file_change", status="completed",
        changes=[{"path": "a.py", "kind": "update"}, {"path": "b.txt", "kind": "add"}]))
    assert (art, kennung) == ("schreibt", "datei")
    assert text == "a.py (geändert), b.txt (neu)"


def test_plan_und_fehler_aus_ereignis():
    _, kennung, text = fa.ereignis_uebersetzen(_ereignis(
        "item.completed", type="todo_list",
        items=[{"text": "Lesen", "completed": True}, {"text": "Schreiben", "completed": False}]))
    assert kennung == "plan" and text == "[x] Lesen; [ ] Schreiben"
    art, _, text = fa.ereignis_uebersetzen(json.dumps({"type": "turn.failed",
                                                       "error": {"message": "Modell weg"}}))
    assert art == "fehler" and text == "Modell weg"



def test_vorlaeufige_cli_meldung_ist_hinweis():
    assert fa.ereignis_uebersetzen(json.dumps({
        "type": "error", "message": "Verbindung unterbrochen, erneuter Versuch",
    })) == ("hinweis", "text", "Verbindung unterbrochen, erneuter Versuch")


def test_kaputte_und_fremde_zeilen():
    assert fa.ereignis_uebersetzen('{"type": "item.comp') is None  # abgeschnitten
    assert fa.ereignis_uebersetzen("kein json") is None
    assert fa.ereignis_uebersetzen("[1, 2]") is None
    assert fa.ereignis_uebersetzen('{"type": "turn.started"}') == ("", "", "")
    assert fa.ereignis_uebersetzen('{"type": "item.completed", "item": 5}') == ("", "", "")


def test_kuerzung_nennt_zeichenzahl_und_protokolliert_volltext(caplog):
    lang = "x" * 5000
    with caplog.at_level(logging.INFO, logger="cwb.fremdbauer_anzeige"):
        _, _, text = fa.ereignis_uebersetzen(
            _ereignis("item.completed", type="agent_message", text=lang))
    assert text.endswith("gekürzt, 5000 Zeichen")
    assert len(text) < 700
    assert lang in caplog.text
    assert fa.kuerzen("kurz") == "kurz"


@pytest.mark.parametrize("geheim", [
    "sk-or-v1-abcdef1234567890", "Bearer abcdef123456.xyz",
    "OPENROUTER_API_KEY=abcdef123456", "password: hunter2geheim",
])
def test_kein_schluesselleck_in_anzeige_und_protokoll(geheim, caplog):
    text = f"Rückgabe {geheim} ende " + "y" * 800
    with caplog.at_level(logging.INFO, logger="cwb.fremdbauer_anzeige"):
        _, _, angezeigt = fa.ereignis_uebersetzen(
            _ereignis("item.completed", type="agent_message", text=text))
    kern = geheim.split("=")[-1].split()[-1]
    assert kern not in angezeigt and kern not in caplog.text
    assert "ende" in angezeigt


def test_kennzeichnung_mit_uhrzeit_und_ausfuehrer():
    jetzt = datetime(2026, 11, 25, 14, 3, 12)
    assert fa.kennzeichnen("Kimi", "datei", "a.py (neu)", jetzt) \
        == "14:03:12 Kimi · Datei geändert: a.py (neu)"
    assert fa.kennzeichnen("Kimi", "fehler", "Kaputt", jetzt) == "14:03:12 Kimi · Kaputt"


def test_start_und_fertigzeile():
    jetzt = datetime(2026, 11, 25, 9, 0, 5)
    assert fa.startzeile(4770, "Kimi", "CWB", jetzt) \
        == "Auftrag 4770 gestartet, Ausführer Kimi, Projekt CWB, 09:00:05"
    assert fa.startzeile(None, "Claude", "p", jetzt).startswith("Auftrag gestartet")
    assert fa.fertigzeile(4770, "Codex", 125, True) \
        == "Auftrag 4770 fertig, Ausführer Codex, Laufzeit 2 min 5 s, Ergebnis ok"
    assert fa.fertigzeile(4770, "Codex", 7, False).endswith("Laufzeit 7 s, Ergebnis Fehler")
    assert fa.fertigzeile(1, "X", 1, False, abgebrochen=True).endswith("Ergebnis abgebrochen")


def test_fenster_uebersetzung_kennzeichnet_neue_arten_und_laesst_alte_unveraendert():
    try:
        from . import fenster
    except ImportError:
        import fenster
    datei = _ereignis("item.completed", type="file_change", status="completed",
                      changes=[{"path": "a.py", "kind": "update"}])
    art, text = fenster.bauer_anzeigezeile(datei, "Codex")
    assert art == "schreibt" and text.endswith("Codex · Datei geändert: a.py (geändert)")
    # Bestehendes Format bleibt: Modelltext und Befehl ohne Zusatz.
    assert fenster.bauer_anzeigezeile(
        _ereignis("item.completed", type="agent_message", text="Fertig."), "Kimi") \
        == ("antwort", "Fertig.")
    # Klartext: Schlüssel werden auch hier geschwärzt, kaputtes JSON bleibt Klartext.
    assert "abcdef123456" not in fenster.bauer_anzeigezeile(
        "Fehler: OPENROUTER_API_KEY=abcdef123456", "Kimi")[1]
    assert fenster.bauer_anzeigezeile('{"type": "item.comp', "Kimi")[0] == "antwort"


@pytest.mark.parametrize(("probe", "teile"), [
    ("ghp_KUNSTanfang4711\n  KUNSTrest4712", ("KUNSTanfang4711", "KUNSTrest4712")),
    ("github_pat_KUNSTpat4713", ("KUNSTpat4713",)),
    ("gh\np_KUNSTbruch47\nKUNSTbruch48", ("KUNSTbruch47", "KUNSTbruch48")),
    ("pass\\\n  word=KUNSTfeld47\nKUNSTfeld48", ("KUNSTfeld47", "KUNSTfeld48")),
    ("Bear\\ner KUNSTheader47", ("KUNSTheader47",)),
    ('{"token": "KUNSTjson47\\nKUNSTjson48"}', ("KUNSTjson47", "KUNSTjson48")),
    (r'{"to\u006ben": "KUNSTescape47\nKUNSTescape48"}',
     ("KUNSTescape47", "KUNSTescape48")),
    ('{"password": {"value": ["KUNSTliste47", "KUNSTliste48"]}}',
     ("KUNSTliste47", "KUNSTliste48")),
    ('password="KUNSTwort47 mit Leerzeichen\nKUNSTwort48"', ("KUNSTwort47", "KUNSTwort48")),
    ("TOKEN=KUNSTenv47\\\n  KUNSTenv48", ("KUNSTenv47", "KUNSTenv48")),
    ("Authorization: Bearer KUNSTauth47\nKUNSTauth48", ("KUNSTauth47", "KUNSTauth48")),
    ("https://name:KUNSTurl47\nKUNSTurl48@localhost/a?x=KUNSTurl49",
     ("KUNSTurl47", "KUNSTurl48", "KUNSTurl49")),
    ("https://example.invalid/a?access%5Ftoken=KUNSTurl50#KUNSTurl51",
     ("KUNSTurl50", "KUNSTurl51")),
    ("https://example.invalid/a?token=KUNSTurl52\nKUNSTurl53", ("KUNSTurl52", "KUNSTurl53")),
    ("https://example.invalid/KUNSTpfad54\n?sig=KUNSTurl55", ("KUNSTpfad54", "KUNSTurl55")),
    ("-----BEGIN PRIVATE KEY-----\nKUNSTpem47\nKUNSTpem48\n-----END PRIVATE KEY-----",
     ("KUNSTpem47", "KUNSTpem48")),
])
def test_formate_vor_kuerzung_und_protokoll(probe, teile, caplog):
    from core import fenster

    # Der Wert überlappt die Kürzungsgrenze, der Volltext enthält alle Teile.
    lang = "x" * 570 + "\n\n" + probe + "\n\n" + "y" * 800
    with caplog.at_level(logging.INFO, logger="cwb.fremdbauer_anzeige"):
        _, angezeigt = fenster.bauer_anzeigezeile(
            _ereignis("item.completed", type="agent_message", text=lang), "Codex")
    assert "gekürzt" in angezeigt
    assert "Volltext" in caplog.text
    klartext = fenster.bauer_anzeigezeile(probe, "Kimi")[1]
    for teil in teile:
        assert teil not in angezeigt and teil not in caplog.text and teil not in klartext


@pytest.mark.parametrize("status", ["failed", "completed"])
@pytest.mark.parametrize("code", ["KUNSTcode4711", True, {"token": "KUNSTcode4711"}])
def test_fehlercode_akzeptiert_nur_integer(status, code):
    art, _, text = fa.ereignis_uebersetzen(_ereignis(
        "item.completed", type="command_execution", status=status, exit_code=code))
    assert (art, text) == (("hinweis", "Werkzeugaufruf fehlgeschlagen.")
                           if status == "failed" else ("", ""))


@pytest.mark.parametrize(("art", "feld", "text"), [
    ("file_change", "changes", "Dateien"), ("todo_list", "items", "leer"),
])
@pytest.mark.parametrize("wert", [47, {"token": "KUNSTliste4711"}, [True, {"text": 47, "path": 47}]])
def test_ungueltige_listenfelder(art, feld, text, wert):
    assert fa.ereignis_uebersetzen(_ereignis(
        "item.completed", type=art, **{feld: wert}))[2] == text


def test_live_reader_zeigt_keine_klartext_folgezeile():
    from unittest.mock import Mock

    from core import fenster

    faden = fenster.BauerFaden("codex", None, "Test", False)
    anzeige, lebenszeichen = Mock(), Mock()
    faden.anzeige_da.connect(anzeige)
    faden.lebenszeichen_da.connect(lebenszeichen)
    faden._anzeige_melden("TOKEN=KUNSTphysical47")
    faden._anzeige_melden("KUNSTphysical48")
    faden._anzeige_melden(_ereignis("item.completed", type="agent_message", text="Fertig."))
    anzeige.assert_called_once_with("Codex", "antwort", "Fertig.")
    assert lebenszeichen.call_count == 3


def test_bauer_lauf_gibt_ungueltigen_exitcode_nicht_weiter(tmp_path):
    from threading import Event
    from unittest.mock import Mock

    from core import fenster

    ausgabe = fenster.bauer_extern.Ergebnis(grund="Aufruf fehlgeschlagen.",
                                           exitcode="KUNSTabschlusscode47")
    ergebnis = fenster.bauer_lauf(
        "kimi", tmp_path, "Test", Event(), netz_klasse=Mock(),
        verfuegbar=lambda: ["kimi"], ausfuehren=lambda *_: ausgabe, auto=True)
    assert not ergebnis["ok"]
    assert "Aufruf fehlgeschlagen" in ergebnis["bericht"]
    assert "KUNSTabschlusscode47" not in ergebnis["bericht"]


def test_projektname_vor_startanzeige_und_log_geschwaerzt(caplog):
    from types import SimpleNamespace
    from unittest.mock import Mock

    from core import fenster

    bank = Mock()
    bank.projekt = SimpleNamespace(name="ghp_KUNSTprojekt47")
    with caplog.at_level(logging.INFO, logger=fenster.log.name):
        fenster.Werkbank._start_fertig_zeile(bank, "start", "Kimi", 47)
    zeile, art = bank._verlauf_anhaengen.call_args.args
    assert art == "hinweis" and zeile in caplog.text
    assert "KUNSTprojekt47" not in zeile


@pytest.mark.parametrize("als_zip", [False, True])
def test_abschluss_schwaerzt_antwort_bericht_und_upload(als_zip, tmp_path, monkeypatch, caplog):
    import threading
    import zipfile
    from types import SimpleNamespace
    from unittest.mock import Mock

    from core import fenster

    monkeypatch.setattr(fenster, "einstellungen_lesen", lambda: {"bericht_als_zip": als_zip})
    monkeypatch.setattr(fenster, "_fertigmeldung_starten", Mock())
    ausgabe = 'Antwort ghp_KUNSTabschluss47\nKUNSTabschluss48\n\nFertig.'
    netz = Mock()
    netz.geaenderte_dateien.return_value = ["sk-KUNSTpfad49.txt", "a.py"]
    ergebnis = fenster.bauer_lauf(
        "kimi", tmp_path, "Test", threading.Event(), netz_klasse=lambda _: netz,
        verfuegbar=lambda: ["kimi"],
        ausfuehren=lambda *_: fenster.bauer_extern.Ergebnis(ausgabe, 0, 1))
    assert ergebnis["ok"]
    assert "Fertig." in ergebnis["antwort"] and "a.py" in ergebnis["bericht"]
    for teil in ("KUNSTabschluss47", "KUNSTabschluss48", "KUNSTpfad49"):
        assert teil not in ergebnis["antwort"] and teil not in ergebnis["bericht"]

    bank = Mock()
    bank.projekt = SimpleNamespace(pfad=tmp_path)
    bank._bauer_kontext = {"bauer": "kimi", "bruecke_nummer": 47}
    bank._schliesst = False
    if als_zip:
        bank._bauer_kontext["wechsel"] = ["Wechsel", "TOKEN=KUNSTwechsel52"]
    bank._bauer_faden = None
    bank._bericht_datei_speichern.side_effect = lambda: fenster.Werkbank._bericht_datei_speichern(bank)
    # Auch ein roh angeliefertes Ergebnis muss vor der Ablage geschwärzt werden.
    ergebnis["bericht"] += '\n' + r'{"pass\u0077ord": "KUNSTablage50"}'
    ergebnis["antwort"] += "\nBearer KUNSTanzeige51"
    fenster.Werkbank._bauer_fertig(bank, ergebnis)
    pfad = bank._letzter_bericht_pfad
    if als_zip:
        with zipfile.ZipFile(pfad) as archiv:
            gespeichert = archiv.read(archiv.namelist()[0]).decode("utf-8")
    else:
        gespeichert = pfad.read_text(encoding="utf-8")
    assert "Fertig." in gespeichert and "KUNSTablage50" not in gespeichert
    if als_zip:
        assert "Wechsel" in gespeichert and "KUNSTwechsel52" not in gespeichert
    bank._bruecke_bericht_hochladen.assert_called_once_with(47, gespeichert)
    assert "KUNSTanzeige51" not in str(bank._verlauf_anhaengen.call_args_list)
    assert "KUNST" not in caplog.text


@pytest.fixture(autouse=True)
def _chat_zustellung_einschalten(monkeypatch):
    from core import fenster

    monkeypatch.setattr(fenster, "_chat_zustellung_aktiv", lambda: True)
