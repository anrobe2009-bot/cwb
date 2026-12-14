import logging
import runpy
import sys
from pathlib import Path
from types import ModuleType
from unittest.mock import patch

import pytest

from core import datenordner


@pytest.mark.parametrize(
    ("vorgabe", "alt_vorhanden", "quelle"),
    [
        (True, True, "CWB_INDEX_ORDNER"),
        (False, True, "Standard-Datenordner"),
        (False, False, "Standard-Datenordner"),
    ],
)
def test_chroma_ordner(tmp_path, monkeypatch, caplog, vorgabe, alt_vorhanden, quelle):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "xdg"))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "appdata"))
    monkeypatch.delenv("CWB_INDEX_ORDNER", raising=False)
    monkeypatch.setattr(sys, "path", sys.path.copy())

    alt = tmp_path / ".local" / "share" / "CWB" / "index" / "chroma_db"
    if alt_vorhanden:
        alt.mkdir(parents=True)
    standard = datenordner.index_datenordner()
    erwartet = standard / "chroma_db"
    if vorgabe:
        erwartet = tmp_path / "eigener-index"
        monkeypatch.setenv("CWB_INDEX_ORDNER", str(erwartet))

    # Die Pfadwahl laeuft beim Laden, ohne Chroma-Client oder Embedding-Modell.
    embeddings = ModuleType("chromadb.utils.embedding_functions")
    embeddings.SentenceTransformerEmbeddingFunction = object
    monkeypatch.setitem(sys.modules, "chromadb", ModuleType("chromadb"))
    monkeypatch.setitem(sys.modules, embeddings.__name__, embeddings)

    caplog.set_level(logging.INFO)
    with patch.object(datenordner, "daten_umziehen"), patch(
        "logging.handlers.RotatingFileHandler", return_value=logging.NullHandler()
    ) as log_handler:
        try:
            indexer = runpy.run_path(str(Path(__file__).with_name("indexer.py")))
        finally:
            logging.getLogger().removeHandler(log_handler.return_value)

    assert indexer["_CHROMA_DIR"] == erwartet
    assert indexer["_MANIFEST_DIR"] == standard / "manifeste"
    assert indexer["_LOCK_DATEI"] == standard / ".sperre"
    meldungen = [
        eintrag.getMessage()
        for eintrag in caplog.records
        if eintrag.name == "cwb.index.indexer"
    ]
    assert meldungen == [f"Chroma-Datenbank ({quelle}): {erwartet}"]
