"""Bestückt das Windows-Paket und erzeugt WiX-Dateikomponenten."""

import argparse
import hashlib
import shutil
import xml.etree.ElementTree as ET
from pathlib import Path

from paket_pruefen import PROGRAMMDATEIEN, PROJEKT


WIX = "http://wixtoolset.org/schemas/v4/wxs"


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


def komponenten(paket: Path, ausgabe: Path) -> None:
    ET.register_namespace("", WIX)
    wurzel = ET.Element(f"{{{WIX}}}Wix")
    fragment = ET.SubElement(wurzel, f"{{{WIX}}}Fragment")
    gruppe = ET.SubElement(fragment, f"{{{WIX}}}ComponentGroup", Id="Paketdateien")
    ordner = {Path("."): ET.SubElement(fragment, f"{{{WIX}}}DirectoryRef", Id="INSTALLFOLDER")}

    for datei in sorted(paket.rglob("*")):
        relativ = datei.relative_to(paket)
        if not datei.is_file() or relativ.as_posix() == "cwb_starten_windows.exe":
            continue
        for eltern in reversed(relativ.parents):
            if eltern not in ordner:
                ordner_id = hashlib.sha256(eltern.as_posix().encode()).hexdigest()[:32]
                ordner[eltern] = ET.SubElement(
                    ordner[eltern.parent], f"{{{WIX}}}Directory",
                    Id=f"D_{ordner_id}", Name=eltern.name,
                )
        datei_id = hashlib.sha256(relativ.as_posix().encode()).hexdigest()[:32]
        komponente = ET.SubElement(
            ordner[relativ.parent], f"{{{WIX}}}Component",
            Id=f"C_{datei_id}", Guid="*", Bitness="always64",
        )
        ET.SubElement(
            komponente, f"{{{WIX}}}File", Id=f"F_{datei_id}",
            Source=str(datei.resolve()), KeyPath="yes",
        )
        ET.SubElement(gruppe, f"{{{WIX}}}ComponentRef", Id=f"C_{datei_id}")

    ET.indent(wurzel)
    ET.ElementTree(wurzel).write(ausgabe, encoding="utf-8", xml_declaration=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("schritt", choices=("vorbereiten", "komponenten"))
    parser.add_argument("paket", type=Path)
    parser.add_argument("ausgabe", type=Path)
    args = parser.parse_args()
    {"vorbereiten": vorbereiten, "komponenten": komponenten}[args.schritt](
        args.paket, args.ausgabe,
    )


if __name__ == "__main__":
    main()
