"""
Unit-Tests für core/stammwissen.py und seine Einbindung.

Aufruf: python -m pytest core/test_stammwissen.py
"""

import io
import json
from pathlib import Path

import pytest

from core import bauer_extern, fremdbauer_anzeige
from core import auftragswerkzeuge as aw
from core import stammwissen as sw


@pytest.fixture
def projekt(tmp_path):
    ordner = tmp_path / "beispiel"
    (ordner / "wissen").mkdir(parents=True)
    (ordner / "CLAUDE.md").write_text(
        "# beispiel\n\n## Was das Projekt ist\nEine Probe-App.\n\n## Konventionen\n- Keine Inline-Styles\n",
        encoding="utf-8")
    (ordner / "wissen" / "tagebuch.md").write_text(
        "# Tagebuch\n- 2026-01-01 Knopf gebaut\n- 2026-01-02 [OFFEN] Ton prüfen\n", encoding="utf-8")
    (ordner / "wissen" / "offen.md").write_text(
        "# Offen\n- 2026-01-03 Farbe festlegen\n- 2026-01-04 Farbe festlegen\n", encoding="utf-8")
    return ordner


def block(**abschnitte):
    zeilen = [f"{name.replace('_', ' ')}: {wert}" for name, wert in abschnitte.items()]
    return "Fertig.\n\n<cwb-wissen>\n" + "\n".join(zeilen) + "\n</cwb-wissen>"


def ast(projekt):
    return sw.ast_datei(projekt).read_text(encoding="utf-8")


def test_uebernahme_verdichtet_altbestand(projekt):
    assert sw.einrichten(projekt)
    text = ast(projekt)
    for erwartet in ("Eine Probe-App.", "Knopf gebaut", "Ton prüfen", "Keine Inline-Styles"):
        assert erwartet in text
    assert text.count("Farbe festlegen") == 1
    assert "- beispiel: " in sw.stamm_datei().read_text(encoding="utf-8")


def test_uebernahme_nur_einmal(projekt):
    sw.einrichten(projekt)
    (projekt / "wissen" / "offen.md").write_text("- Neues\n", encoding="utf-8")
    sw.einrichten(projekt)
    assert "Neues" not in ast(projekt)


def test_startdatei_hat_vorrang(projekt):
    (projekt / "wissen" / "ast_start.md").write_text(
        "## Zuletzt\nHandstand\n## Als Nächstes\n- Eins\n", encoding="utf-8")
    sw.einrichten(projekt)
    assert "Handstand" in ast(projekt) and "Knopf gebaut" not in ast(projekt)


def test_vorspann_traegt_stamm_ast_verlauf_und_regel(projekt):
    text = sw.mit_vorspann(projekt, "Mach weiter")
    assert text.endswith("[AUFTRAG]\nMach weiter")
    for erwartet in ("# Stamm", "# Ast beispiel", str(sw.verlauf_datei(projekt)), "<cwb-wissen>"):
        assert erwartet in text


def test_block_ersetzt_abschnitt_und_bleibt_unsichtbar(projekt):
    sw.einrichten(projekt)
    sichtbar = sw.abschliessen(projekt, "Claude", "Baue", block(Zuletzt="Menü gebaut"), ["a.py"])
    assert sichtbar == "Fertig."
    text = ast(projekt)
    assert "Menü gebaut" in text and "Knopf gebaut" not in text
    assert "Eine Probe-App." in text
    assert "Menü gebaut" in sw.stamm_datei().read_text(encoding="utf-8")
    verlauf = sw.verlauf_datei(projekt).read_text(encoding="utf-8")
    assert "Auftrag: Baue" in verlauf and "a.py" in verlauf and "cwb-wissen" not in verlauf


@pytest.mark.parametrize("antwort", [
    "Fertig.",
    "Fertig.\n<cwb-wissen>\nZuletzt: halb",
    "Fertig.\n<cwb-wissen>\nUnsinn ohne Abschnitt\n</cwb-wissen>",
    "Fertig.\n<cwb-wissen>\nZuletzt: …\n</cwb-wissen>",
])
def test_fehlender_oder_kaputter_block(projekt, antwort):
    sw.einrichten(projekt)
    vorher = ast(projekt)
    assert sw.abschliessen(projekt, "Codex", "Probe", antwort) == "Fertig."
    assert ast(projekt) == vorher
    assert "Auftrag: Probe" in sw.verlauf_datei(projekt).read_text(encoding="utf-8")


def test_fehlgeschlagener_auftrag_aendert_nichts(projekt):
    sw.einrichten(projekt)
    vorher = ast(projekt)
    sw.abschliessen(projekt, "Claude", "x", block(Zuletzt="falsch"), stand="Fehler")
    assert ast(projekt) == vorher


def test_block_im_fliesstext_bleibt_stehen():
    text = "Das Format heißt `<cwb-wissen>` und steht am Ende."
    assert sw.trennen(text) == (text, "")


def test_aktionszeile_bleibt_letzte_zeile():
    sichtbar, _ = sw.trennen(block(Zuletzt="x") + "\nAKTION: testen")
    assert sichtbar.splitlines()[-1] == "AKTION: testen"


def test_grenzen_werden_erzwungen(projekt, tmp_path):
    riesig = "\n".join(f"- Punkt {n} " + "x" * 80 for n in range(200))
    for nummer in range(60):
        ordner = tmp_path / f"projekt_{nummer}"
        ordner.mkdir()
        sw.block_uebernehmen(ordner, f"Zuletzt: {'y' * 300}")
    sw.block_uebernehmen(projekt, f"Zuletzt:\n{riesig}")
    assert len(ast(projekt)) <= sw.AST_MAX
    assert all(f"## {titel}" in ast(projekt) for titel in sw.ABSCHNITTE)
    assert len(sw.stamm_erneuern()) <= sw.STAMM_MAX


# Zusammengesetzt, damit der Export-Scanner die Attrappen nicht für echte Werte hält.
@pytest.mark.parametrize("geheim", [
    "Pass" "wort: Hund#2026",
    "das kenn" "wort ist abc12345",
    "API_" "KEY=abcd1234efgh",
    '"tok' 'en": "a1b2c3d4e5"',
    "s" "k-ant-api03-ABCDEFGHIJKLMNOP",
    "gh" "p_" + "a1" * 18,
    "https://" "nutzer:geheim" "@" "example.org/x",
    "Authorization: Bear" "er abcdefghijklmnop1234",
])
def test_keine_zugangsdaten_im_wissen(projekt, geheim):
    sw.einrichten(projekt)
    sw.abschliessen(projekt, "Claude", f"Nimm {geheim}",
                    block(Zuletzt=f"gesetzt: {geheim}") + f"\n{geheim}")
    alles = "".join(p.read_text(encoding="utf-8") for p in sw.ordner().rglob("*.md"))
    wert = geheim.replace('"', "").split()[-1].split("=")[-1]
    if geheim.startswith("https"):
        wert = "geheim@"
    assert wert not in alles


@pytest.mark.parametrize("harmlos", [
    "Der Schlüssel ist ungültig.",
    "Offen: Token Laufzeit prüfen",
    "Das Passwort: wird nie gespeichert",
])
def test_harmlose_zeilen_bleiben(harmlos):
    assert sw.bereinigen(harmlos) == harmlos


def test_leere_vorlage_ohne_eigene_inhalte(tmp_path):
    ordner = tmp_path / "neu"
    ordner.mkdir()
    sw.einrichten(ordner)
    stamm = sw.stamm_datei().read_text(encoding="utf-8")
    assert sw.UEBERALL_VORLAGE in stamm
    for verboten in ("der Nutzer", "beispielprojekt", "@"):
        assert verboten not in stamm + ast(ordner) + sw.UEBERALL_VORLAGE


def test_externer_bauer_bekommt_wissen_und_darf_nur_lesen(projekt, monkeypatch, tmp_path):
    empfangen = []

    class Eingabe(io.StringIO):
        def close(self):
            empfangen.append(self.getvalue())

    class Prozess:
        pid = 1
        returncode = 0

        def __init__(self, befehl, **_optionen):
            empfangen.append(befehl)
            self.stdin = Eingabe()
            self.stdout = io.StringIO('{"type":"turn.completed"}\n')
            Path(befehl[befehl.index("-o") + 1]).write_text("Gut.", encoding="utf-8")

        def poll(self):
            return 0

    monkeypatch.setattr(bauer_extern, "einstellungen_lesen", lambda: {})
    monkeypatch.setattr(bauer_extern, "bauer_aus_grund", lambda *_: "")
    bauer_extern.bauer_ausfuehren("codex", projekt, "Prüfe das", starter=Prozess)
    befehl = next(e for e in empfangen if isinstance(e, list))
    eingabe = next(e for e in empfangen if isinstance(e, str))
    assert "# Ast beispiel" in eingabe and eingabe.endswith("Prüfe das")
    regel = next(a for a in befehl if a.startswith("permissions.cwb_auftrag.filesystem="))
    assert f'{json.dumps(str(sw.ordner()))}="read"' in regel


def test_live_anzeige_blendet_block_aus():
    zeile = json.dumps({"type": "item.completed",
                        "item": {"type": "agent_message", "text": block(Zuletzt="geheimer Stand")}})
    _, _, text = fremdbauer_anzeige.ereignis_uebersetzen(zeile)
    assert text == "Fertig."


def test_ausserhalb_bleibt_ausserhalb(projekt):
    sw.einrichten(projekt)
    assert sw.liegt_im_wissen(sw.verlauf_datei(projekt), projekt)
    assert not sw.liegt_im_wissen(sw.ordner() / ".." / "x", projekt)
    assert aw.ausserhalb(projekt, str(sw.verlauf_datei(projekt)))


def test_claude_sitzung_gibt_wissen_mit_und_blendet_block_aus(projekt, monkeypatch):
    import asyncio

    from core import sitzung
    from core.test_sitzung_zwischenstand import (NachgebildeterKlient, assistent, ergebnis,
                                                 sitzung_bauen)

    monkeypatch.setattr(sitzung, "einstellungen_lesen", lambda: {})
    monkeypatch.setattr(sitzung, "STROM_VORAB_SEKUNDEN", 0.05)
    monkeypatch.setattr(sitzung.claude_limits, "reserve_freigabe", lambda _: (True, "", ()))
    monkeypatch.setattr(sitzung.rollen, "auftragsgrund", lambda *_: "")
    klient = NachgebildeterKlient()

    async def query(text, session_id="default"):
        klient.anfragen.append(text)
        klient.einspeisen(assistent(block(Zuletzt="Sitzung geprüft")), ergebnis())

    klient.query = query
    objekt = sitzung_bauen(klient)
    objekt.wache.projekt.pfad = projekt
    gezeigt = []
    objekt.bei_text = gezeigt.append

    async def zweimal():
        return await objekt.auftrag("Eins"), await objekt.auftrag("Zwei")

    erste, zweite = asyncio.run(asyncio.wait_for(zweimal(), 20))

    assert len(klient.anfragen) == 2  # kein zusätzlicher Modellaufruf
    for anfrage in klient.anfragen:
        assert anfrage.startswith("[STAMMWISSEN]")
    assert "Sitzung geprüft" in klient.anfragen[1]
    assert gezeigt == ["Fertig.", "Fertig."]
    assert erste["antwort"] == zweite["antwort"] == "Fertig."
    assert "Sitzung geprüft" in ast(projekt)


@pytest.mark.parametrize("werkzeug, erlaubt", [("Read", True), ("Grep", True), ("Write", False),
                                               ("Edit", False)])
def test_sitzung_wissen_nur_lesbar(projekt, werkzeug, erlaubt):
    import asyncio
    from unittest.mock import Mock

    from core import sitzung

    sw.einrichten(projekt)
    wache = Mock()
    wache.nur_lesen = False
    wache.projekt.pfad = projekt
    objekt = sitzung.Sitzung(wache)
    objekt._werkzeuge = aw.Werkzeugzettel(aw.STANDARD, "normal")
    objekt._melde = Mock()
    daten = {"tool_name": werkzeug,
             "tool_input": {"file_path": str(sw.verlauf_datei(projekt))}}
    urteil = asyncio.run(objekt._werkzeug_hook(daten, "1", None))
    assert (urteil == {}) is erlaubt


def test_alle_bekannten_projekte_bekommen_einen_ast(projekt, tmp_path):
    from types import SimpleNamespace

    zweites = tmp_path / "zweites"
    zweites.mkdir()
    sw.alle_einrichten([SimpleNamespace(pfad=projekt), SimpleNamespace(pfad=zweites),
                        SimpleNamespace(pfad=tmp_path / "fehlt")])
    stamm = sw.stamm_datei().read_text(encoding="utf-8")
    assert "- beispiel: " in stamm and "- zweites: " in stamm and "- fehlt: " not in stamm


def test_alle_abschnitte_uebergross_bleiben_ausser_zuletzt(projekt, caplog):
    riesig = "\n".join(f"- Punkt {n} " + "x" * 80 for n in range(200))
    assert sw.block_uebernehmen(projekt, "\n".join(f"{t}:\n{riesig}" for t in sw.ABSCHNITTE))
    assert sw._abschnitte_lesen(ast(projekt)) == {
        t: "–" if t == "Zuletzt" else riesig for t in sw.ABSCHNITTE}
    assert "HINWEIS" in caplog.text


def test_spamkiller_nach_auftrag_und_chat(projekt):
    steckbrief = ("Ort: Testprojekt\nGebaut mit Python\n" + "x" * 640 +
                  "\nKANN\nKonten\n" + "Nachrichten prüfen. " * 135 +
                  "\nAufbau\nBestandteile: Filter und Oberfläche")
    (projekt / sw.STARTDATEI).write_text("Worum es geht:\n" + steckbrief, encoding="utf-8")
    assert sw.einrichten(projekt)
    assert sw.chat_notiz_ablegen(projekt.name, "Testnotiz", 123)
    neu = "- Heute " + "a" * 200
    alt = "- Gestern " + "b" * 500
    sw.abschliessen(projekt, "Test", "Probe", block(
        Zuletzt=f"{neu}\n{alt}\n- Vorgestern", Als_Nächstes="Prüfen", Nicht_falsch_machen="Regel"))
    assert len(ast(projekt)) <= sw.AST_MAX
    assert sw._abschnitte_lesen(ast(projekt)) == {
        "Worum es geht": steckbrief, "Zuletzt": neu,
        "Als Nächstes": "Prüfen", "Nicht falsch machen": "Regel"}
    assert steckbrief in sw.vorspann(projekt)
    assert "Testnotiz" in sw.vorspann(projekt)


def test_steckbrief_allein_ueber_grenze(projekt, caplog):
    steckbrief = "KANN\nKonten\n" + "x" * sw.AST_MAX + "\nAufbau\nBestandteile: Filter"
    assert sw.block_uebernehmen(projekt, "Worum es geht:\n" + steckbrief)
    assert "HINWEIS" in caplog.text
    assert sw.block_uebernehmen(projekt, "Zuletzt: Neu")
    assert steckbrief in ast(projekt)
    assert sw.ast_lesen(projekt) == ast(projekt)
    assert steckbrief in sw.vorspann(projekt)
