"""Werkzeugzettel, Ausführerprofile und Vertrauenskonten."""

import asyncio
import csv
import json
import shutil
import subprocess
import sys
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from core import auftragswerkzeuge as aw, bauer_extern, revolver


def _profil(aufruf):
    return {aufruf[i + 1].partition("=")[0]: aufruf[i + 1].partition("=")[2]
            for i, eintrag in enumerate(aufruf) if eintrag == "-c"}


def test_standard_und_kombination_im_auftragskopf():
    assert aw.lesen("Datei ändern.") == aw.STANDARD
    text = "Ausführer: Codex. Rechte=voll.\nWerkzeuge: Lesen im Projekt, Bauen und Testen"
    assert aw.lesen(text) == {aw.LESEN, aw.BAUEN}
    assert aw.lesen(aw.KONTINGENT_VORSPANN + text) == aw.lesen(text)
    assert aw.lesen("\n" * 6 + "Werkzeuge: Außerhalb des Projekts") == aw.STANDARD


@pytest.mark.parametrize("text", ["Werkzeuge:", "Werkzeuge: Schreib überall",
                                  "Werkzeuge: Lesen im Projekt\nWerkzeuge: Bauen und Testen"])
def test_ungueltiger_zettel_startet_keinen_bauer(text, tmp_path):
    starter = Mock()
    assert bauer_extern.bauer_ausfuehren("codex", tmp_path, text, starter=starter).grund
    starter.assert_not_called()


@pytest.mark.parametrize("stufe,rechte,netz,aussen", [
    ("eng", "voll", False, False),
    ("mittel", "voll", True, False),
    ("weit", "normal", False, False),
    ("weit", "voll", True, True),
])
def test_codex_schneidet_zettel_rechte_und_vertrauen(stufe, rechte, netz, aussen, tmp_path):
    zettel = aw.Werkzeugzettel(frozenset(aw.ZETTEL), stufe)
    profil = _profil(bauer_extern.befehl_bauen(None, tmp_path, tmp_path / "out", rechte, zettel))
    assert profil["permissions.cwb_auftrag.network.enabled"] == str(netz).lower()
    dateien = profil["permissions.cwb_auftrag.filesystem"]
    assert ('":root"="write"' in dateien) is aussen
    assert f'{json.dumps(str(tmp_path), ensure_ascii=False)}="write"' in dateien


@pytest.mark.skipif(sys.platform != "linux" or not shutil.which("codex"),
                    reason="Benötigt die installierte Codex-Sandbox für Linux.")
def test_codex_sandbox_blockiert_schreiben_neben_dem_projekt(tmp_path):
    projekt = tmp_path / "projekt"
    projekt.mkdir()
    app_home = tmp_path / "codex-home"
    app_home.mkdir()
    extern = tmp_path / "extern"
    extern.write_text("unverändert", encoding="utf-8")
    zettel = aw.Werkzeugzettel(aw.STANDARD, "weit")
    aufruf = bauer_extern.befehl_bauen(None, projekt, tmp_path / "out", "voll", zettel)
    optionen = [wert for i in range(len(aufruf) - 1) if aufruf[i] == "-c"
                for wert in aufruf[i:i + 2]]
    basis = [shutil.which(aufruf[0]), *optionen, "sandbox"]
    env = {"CODEX_HOME": str(app_home), "PATH": "/usr/bin:/bin", "TMPDIR": str(tmp_path)}
    innerhalb = projekt / "erlaubt"
    erlaubt = subprocess.run([*basis, "/usr/bin/touch", str(innerhalb)], cwd=projekt,
                              env=env, capture_output=True, timeout=15)
    assert erlaubt.returncode == 0, erlaubt.stderr.decode()
    assert innerhalb.is_file()
    subprocess.run([*basis, "/bin/sh", "-c", 'printf geändert > "$1"', "sh", str(extern)],
                   cwd=projekt, env=env, capture_output=True, timeout=15)
    assert extern.read_text(encoding="utf-8") == "unverändert"


def test_verstoss_senkt_nur_richtiges_konto_und_protokolliert(tmp_path, monkeypatch):
    konfig = tmp_path / "einstellungen.json"
    konfig.write_text('{"vertrauen_ergo":"weit","vertrauen_kimi":"mittel"}', encoding="utf-8")
    monkeypatch.setattr(aw.pfade, "EINSTELLUNGEN_DATEI", konfig)
    protokoll = aw.RevolverProtokoll(tmp_path)
    monkeypatch.setattr(aw, "PROTOKOLL", protokoll)
    zettel = aw.Werkzeugzettel(aw.STANDARD, "weit")
    assert aw.verstoss(5481, "Ergo", "Netz blockiert") == "mittel"
    assert aw.verstoss(5481, "Ergo", "Dateizugriff blockiert") == "eng"
    assert aw.verstoss(5481, "Ergo", "Dateizugriff blockiert") == "eng"
    assert aw.pfade.einstellungen_lesen() == {"vertrauen_ergo": "eng", "vertrauen_kimi": "mittel"}
    assert zettel.zettel == aw.STANDARD
    assert aw.stufe({}, "DeepSeek") == "eng"
    with protokoll.datei.open(encoding="utf-8", newline="") as datei:
        _, *zeilen = csv.reader(datei)
    assert all(zeile[0] and zeile[1:4] == ["5481", "Ergo", "Verstoß"] for zeile in zeilen)
    assert zeilen[0][4] == "Vertrauen von weit auf mittel gesenkt wegen Netz blockiert"


def test_claude_hook_verweigert_netz_und_symlink_nach_draussen(tmp_path, monkeypatch):
    from core import sitzung

    projekt = tmp_path / "projekt"
    projekt.mkdir()
    (projekt / "link").symlink_to(tmp_path / "extern")
    wache = SimpleNamespace(projekt=SimpleNamespace(pfad=projekt), nur_lesen=False)
    klient = sitzung.Sitzung(wache)
    klient._werkzeug_abrechnung = True
    klient._auftragsnummer = 5481
    konto = Mock()
    monkeypatch.setattr(aw, "verstoss", konto)
    protokoll = Mock()
    monkeypatch.setattr(aw, "PROTOKOLL", protokoll)

    def pruefen(name, **eingabe):
        daten = {"tool_name": name, "tool_input": eingabe}
        return asyncio.run(klient._werkzeug_hook(daten, None, None))

    assert pruefen("Write", file_path="innen.txt") == {}
    assert pruefen("Write", file_path="link")["hookSpecificOutput"]["permissionDecision"] == "deny"
    assert pruefen("WebFetch", url="https://example.invalid")["hookSpecificOutput"]["permissionDecision"] == "deny"
    klient._werkzeuge = aw.Werkzeugzettel(frozenset({aw.LESEN}), "weit")
    assert pruefen("Bash", command="pytest")["hookSpecificOutput"]["permissionDecision"] == "deny"
    # Verweigert und nicht ausgeführt = STILL: keine Ansage, nur Sammelzeile.
    assert not klient.schritte
    assert len(klient._bilanz.ereignisse) == 3
    konto.assert_not_called()
    assert [aufruf.args[:3] for aufruf in protokoll.schreiben.call_args_list] == [
        (5481, "Claude", "Abgewiesen"),
        (5481, "Claude", "Abgewiesen"),
        (5481, "Claude", "Abgewiesen"),
    ]
    einstellungen = json.loads(klient._einstellungen().settings)
    assert einstellungen["sandbox"]["network"]["strictAllowlist"]
    assert einstellungen["sandbox"]["network"]["allowedDomains"] == []
    assert not einstellungen["sandbox"]["allowUnsandboxedCommands"]


@pytest.mark.parametrize("werte,sandbox_aus", [
    ({}, False),
    ({"claude_sandbox_aus": False}, False),
    ({"claude_sandbox_aus": "true"}, False),
    ({"claude_sandbox_aus": 1}, False),
    ({"claude_sandbox_aus": True}, True),
])
def test_claude_sandbox_aus(werte, sandbox_aus, tmp_path, monkeypatch):
    from core import sitzung

    konfig = tmp_path / "einstellungen.json"
    konfig.write_text(json.dumps(werte), encoding="utf-8")
    monkeypatch.setattr(aw.pfade, "EINSTELLUNGEN_DATEI", konfig)
    wache = SimpleNamespace(projekt=SimpleNamespace(pfad=tmp_path), nur_lesen=False)
    klient = sitzung.Sitzung(wache)

    optionen = klient._einstellungen()
    sandbox = json.loads(optionen.settings)["sandbox"]
    plattform_unterstuetzt = sys.platform.startswith("linux") or sys.platform == "darwin"
    assert sandbox["enabled"] is (plattform_unterstuetzt and not sandbox_aus)
    assert sandbox["failIfUnavailable"] is (not sandbox_aus)
    assert klient._werkzeug_hook in optionen.hooks["PreToolUse"][0].hooks

    grund = revolver.geeignetheit_grund(
        "Claude", "Werkzeuge: Bauen und Testen", aw.pfade.einstellungen_lesen(),
        claude_modell="claude-sonnet-5",
    )
    assert grund == ("" if sandbox_aus else "Claude Sonnet: Bash-Sandbox startet nicht (seccomp).")


def test_externe_sandboxmeldung_erkennt_netzversuch(tmp_path):
    zettel = aw.Werkzeugzettel(aw.STANDARD, "weit")
    zeile = json.dumps({"type": "item.completed", "item": {
        "type": "command_execution", "id": "item_1", "exit_code": 6,
        "aggregated_output": "curl: (6) Could not resolve host: example.invalid",
    }})
    assert bauer_extern._werkzeugverstoss(zeile, zettel, "voll", tmp_path) == (
        "item_1", "Netzzugriff von der Sandbox blockiert", False)


@pytest.mark.parametrize("werte, erwartet", [
    ({}, "mittel"),
    ({"vertrauen_fest": []}, "mittel"),
    ({"vertrauen_fest": "claude"}, "mittel"),
    ({"vertrauen_fest": {"claude": True}}, "mittel"),
    ({"vertrauen_fest": True}, "mittel"),
    ({"claude_vertrauen_fest": True}, "mittel"),
    ({"vertrauen_fest": ["CLAUDE", "kimi", 1, None]}, "weit"),
])
def test_vertrauen_fest(werte, erwartet, tmp_path, monkeypatch):
    konfig = tmp_path / "einstellungen.json"
    konfig.write_text(json.dumps({**werte, "vertrauen_claude": "weit",
                                  "vertrauen_codex": "weit"}), encoding="utf-8")
    monkeypatch.setattr(aw.pfade, "EINSTELLUNGEN_DATEI", konfig)
    monkeypatch.setattr(aw, "PROTOKOLL", aw.RevolverProtokoll(tmp_path))

    absenkungen = []
    grund = "Hintergrundaufgabe trotz Verbot gestartet"
    assert aw.verstoss(5481, "Claude", grund, absenkungen=absenkungen) == erwartet
    assert aw.stufe(aw.pfade.einstellungen_lesen(), "Claude") == erwartet
    # Stufe fest: Verstoß ohne Folge ist STILL und steht nicht im Bericht.
    assert absenkungen == ([] if erwartet == "weit" else [
        f"Vertrauen von weit auf mittel gesenkt wegen {grund}",
    ])
    with aw.PROTOKOLL.datei.open(encoding="utf-8", newline="") as datei:
        _, zeile = csv.reader(datei)
    assert zeile[1:4] == ["5481", "Claude", "Verstoß"]
    assert grund in zeile[4]
    assert aw.verstoss(5481, "Codex", "Dateiänderung ohne wirksame Freigabe") == "mittel"


def test_fest_setzen_schreibt_nur_die_liste(tmp_path, monkeypatch):
    konfig = tmp_path / "einstellungen.json"
    konfig.write_text('{"vertrauen_fest": ["CLAUDE"], "vertrauen_codex": "weit"}',
                      encoding="utf-8")
    monkeypatch.setattr(aw.pfade, "EINSTELLUNGEN_DATEI", konfig)
    lesen, schreiben = aw.pfade.einstellungen_lesen, aw.pfade.einstellungen_schreiben

    assert aw.fest_setzen("Codex", True, lesen, schreiben)
    assert lesen()["vertrauen_fest"] == ["claude", "codex"]
    assert aw.fest_setzen("Claude", False, lesen, schreiben)
    assert lesen() == {"vertrauen_fest": ["codex"], "vertrauen_codex": "weit"}


@pytest.mark.parametrize("fest", [False, True])
def test_claude_zeigt_vertrauensmeldung(fest, tmp_path, monkeypatch):
    from core import sitzung

    konfig = tmp_path / "einstellungen.json"
    konfig.write_text(json.dumps({"vertrauen_claude": "weit",
                                  "vertrauen_fest": ["claude"] if fest else []}),
                      encoding="utf-8")
    monkeypatch.setattr(aw.pfade, "EINSTELLUNGEN_DATEI", konfig)
    monkeypatch.setattr(aw, "PROTOKOLL", aw.RevolverProtokoll(tmp_path))

    klient = sitzung.Sitzung(SimpleNamespace(projekt=SimpleNamespace(pfad=tmp_path)))
    klient._werkzeug_abrechnung = True
    klient._werkzeugverstoss("Hintergrundaufgabe trotz Verbot gestartet")

    meldung = ("Vertrauen von weit auf mittel gesenkt wegen "
               "Hintergrundaufgabe trotz Verbot gestartet")
    if fest:
        assert klient._vertrauensabsenkungen == []
        assert not klient.schritte
        return
    assert klient._vertrauensabsenkungen == [meldung]
    # Nichts live: die Absenkung steht als wichtige Meldung im Ereignisprotokoll.
    assert not klient.schritte
    assert klient._bilanz.ereignisse[-1].text == meldung
    assert klient._bilanz.auswerten()["wichtig"] == 1
