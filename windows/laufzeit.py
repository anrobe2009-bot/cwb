"""Bestückt das Windows-Paket."""

import argparse
import shutil
from pathlib import Path

from paket_pruefen import PROGRAMMDATEIEN, PROJEKT


def vorbereiten(paket: Path, anforderungen: Path) -> None:
    for name in sorted(PROGRAMMDATEIEN):
        ziel = paket / name
        ziel.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(PROJEKT / name, ziel)
    anforderungen.mkdir()
    for name in ("requirements.txt", "requirements-windows.txt"):
        inhalt = (PROJEKT / name).read_text(encoding="utf-8")
        (anforderungen / name).write_text(
            inhalt.replace("PySide6>=6.6", "PySide6-Essentials>=6.6"),
            encoding="utf-8",
        )
    # Der isolierte Interpreter ignoriert PYTHONPATH. '..' ist der Programmordner.
    (paket / "python/python312._pth").write_text(
        "python312.zip\n.\n..\nimport site\n", encoding="ascii",
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("schritt", choices=("vorbereiten",))
    parser.add_argument("paket", type=Path)
    parser.add_argument("ausgabe", type=Path)
    args = parser.parse_args()
    vorbereiten(args.paket, args.ausgabe)


if __name__ == "__main__":
    main()
