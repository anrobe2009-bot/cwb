"""Pfadweiser Rückbau mit nachgebildeter Git-Schnittstelle."""

from datetime import datetime
from types import SimpleNamespace
from unittest.mock import Mock, call

from core.sicherheit import GitNetz, Sicherungspunkt


def test_rueckbau_nimmt_alle_pfade_aus_git_und_ignoriert_landkarte(tmp_path):
    netz = GitNetz(tmp_path)
    punkt = Sicherungspunkt("basis", datetime.now(), "Test", True)
    diff_alt = "wissen/landkarte.md\0plan ohne Bericht.md\0"
    ausgaben = [
        "basis\n",
        "neu gestaged.md\0", diff_alt, "erneuert[1].md\0",
        "", "", "",                      # unversionierter Pfad, clean
        "", "neu gestaged.md\0", "",     # neue Datei im Index, restore
        "vorhanden", "", "",              # Datei im Sicherungspunkt, restore
        "", "wissen/landkarte.md\0", "",  # Abschlussprüfung
    ]
    netz._git = Mock(side_effect=[SimpleNamespace(stdout=stdout) for stdout in ausgaben])
    assert netz.auftrag_zurueckbauen(punkt)
    mutationen = [aufruf for aufruf in netz._git.call_args_list
                  if aufruf.args[0] in {"restore", "clean", "reset"}]
    assert mutationen == [
        call("clean", "-f", "--", ":(top,literal)erneuert[1].md"),
        call("restore", "--source=basis", "--staged", "--worktree", "--",
             ":(top,literal)neu gestaged.md"),
        call("restore", "--source=basis", "--staged", "--worktree", "--",
             ":(top,literal)plan ohne Bericht.md"),
    ]


def test_rueckbau_bei_geaendertem_head_haelt_an(tmp_path):
    netz = GitNetz(tmp_path)
    netz._git = Mock(return_value=SimpleNamespace(stdout="anderer-stand\n"))
    assert not netz.auftrag_zurueckbauen(Sicherungspunkt("basis", datetime.now(), "Test", True))
    netz._git.assert_called_once_with("rev-parse", "HEAD")
