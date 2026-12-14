"""Sicherungspunkt anlegen und in Wegwerf-Ordner wiederherstellen (Dateizahl, Pruefsummen).

Deckt die Faelle ab, in denen CWB frueher "Kein Sicherungspunkt moeglich" meldete:
Repo ohne Identitaet, nicht saubere Repos, Ordner ohne Repo, gescheitertes git."""
import hashlib
import subprocess
from pathlib import Path

import pytest

from core.sicherheit import GitNetz


def _summen(wurzel: Path) -> dict[str, str]:
    return {str(p.relative_to(wurzel)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(wurzel.rglob("*")) if p.is_file() and ".git" not in p.parts}


def _projekt(pfad: Path) -> Path:
    pfad.mkdir()
    (pfad / "a.txt").write_text("eins\n")
    (pfad / "unter").mkdir()
    (pfad / "unter" / "b.txt").write_text("zwei\n")
    return pfad


def _git_wiederherstellen(netz: GitNetz, punkt, ziel: Path) -> None:
    ziel.mkdir()
    archiv = subprocess.run(["git", "-C", str(netz.projekt), "archive", punkt.kennung],
                            capture_output=True, check=True).stdout
    subprocess.run(["tar", "-x", "-C", str(ziel)], input=archiv, check=True)


@pytest.fixture(autouse=True)
def _ohne_push(monkeypatch):
    monkeypatch.setattr(GitNetz, "_push_im_hintergrund", lambda self: None)


def test_ohne_repo_und_ohne_identitaet(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", "/dev/null")
    projekt = _projekt(tmp_path / "p")
    netz = GitNetz(projekt)
    punkt = netz.sicherungspunkt("Test ohne Repo")
    assert punkt is not None and not punkt.archiv
    ziel = tmp_path / "zurueck"
    _git_wiederherstellen(netz, punkt, ziel)
    assert _summen(ziel) == {k: v for k, v in _summen(projekt).items() if k != ".gitignore"} | \
        {k: v for k, v in _summen(ziel).items() if k == ".gitignore"}


def test_unsauberes_repo_mit_ungespeicherten_aenderungen(tmp_path, monkeypatch):
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", "/dev/null")
    projekt = _projekt(tmp_path / "p")
    netz = GitNetz(projekt)
    assert netz.einrichten()
    (projekt / "a.txt").write_text("geaendert\n")
    (projekt / "neu.txt").write_text("neu\n")
    punkt = netz.sicherungspunkt("Unsauber")
    assert punkt is not None and not punkt.war_sauber
    ziel = tmp_path / "zurueck"
    _git_wiederherstellen(netz, punkt, ziel)
    assert _summen(ziel) == _summen(projekt)


def test_rueckfall_archiv_ohne_git(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setattr(Path, "home", lambda: tmp_path / "home")
    projekt = _projekt(tmp_path / "p")
    (projekt / "node_modules").mkdir()
    (projekt / "node_modules" / "x.js").write_text("nein")
    netz = GitNetz(projekt)
    netz.verfuegbar = False
    punkt = netz.sicherungspunkt("Ohne git")
    assert punkt is not None and punkt.archiv and punkt.archiv.is_file()
    ziel = tmp_path / "zurueck"
    GitNetz.archiv_wiederherstellen(punkt.archiv, ziel)
    wieder = _summen(ziel / "p")
    erwartet = {k: v for k, v in _summen(projekt).items() if not k.startswith("node_modules")}
    assert wieder == erwartet


def test_rueckfall_nach_git_zeitueberschreitung(tmp_path, monkeypatch):
    monkeypatch.setattr(Path, "home", lambda: tmp_path / "home")
    projekt = _projekt(tmp_path / "p")
    netz = GitNetz(projekt)
    assert netz.einrichten()
    (projekt / "a.txt").write_text("anders\n")

    def kaputt(*a, **k):
        raise RuntimeError("Git-Aufruf gescheitert: timed out after 30 seconds")
    monkeypatch.setattr(netz, "_git", kaputt)
    monkeypatch.setattr(netz, "ist_repository", lambda: True)
    monkeypatch.setattr(netz, "hat_aenderungen", lambda: True)
    punkt = netz.sicherungspunkt("Zeitgrenze")
    assert punkt is not None and punkt.archiv


def test_misserfolg_nennt_grund_und_abhilfe(tmp_path, monkeypatch):
    projekt = _projekt(tmp_path / "p")
    netz = GitNetz(projekt)
    netz.verfuegbar = False
    monkeypatch.setattr("core.sicherheit.shutil.which", lambda n: None)
    assert netz.sicherungspunkt("x") is None
    assert "Abhilfe" in netz.letzter_grund and "zstd" in netz.letzter_grund
