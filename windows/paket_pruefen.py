"""Prüft die Pfade im entpackten CWB-Paket oder im entsprechenden ZIP."""

import argparse
import re
from pathlib import Path
from zipfile import ZipFile


PROJEKT = Path(__file__).resolve().parents[1]
PROGRAMMDATEIEN = {
    "README.md", "LICENSE", "DRITTLIZENZEN.md", "BARRIEREFREIHEIT.md", "VERSION",
    "docs/ANLEITUNG.md", "einstellungen.beispiel.json", "bilder/haken.svg",
    *(f"bilder/{name}.svg" for name in (
        "haken_weiss", "schalter_an", "schalter_aus", "pfeil_hoch", "pfeil_runter", "reiter_allgemein",
        "reiter_vorlesen", "reiter_ki", "reiter_projekte", "reiter_sicherheit", "reiter_erweitert")),
    "einstellungen.qss", "stil.qss", "verlauf.css", "waechter.qss",
}
PROGRAMMDATEIEN.update(
    datei.relative_to(PROJEKT).as_posix()
    for ordner in ("core", "memory_hub", "index")
    for datei in (PROJEKT / ordner).glob("*.py")
    if datei.is_file() and not datei.is_symlink() and not datei.name.startswith("test_")
)
ERWARTET = PROGRAMMDATEIEN | {
    "cwb_starten_windows.exe",
    "python/python.exe", "python/pythonw.exe", "python/python312.dll",
    "python/python312.zip", "python/python312._pth", "python/LICENSE.txt",
    *(
        f"python/Lib/site-packages/{datei}"
        for datei in (
            "PySide6/QtWidgets.pyd", "PySide6/plugins/platforms/qwindows.dll",
            "claude_agent_sdk/__init__.py", "edge_tts/__init__.py",
            "requests/__init__.py", "tzdata/__init__.py",
            "tzdata/zoneinfo/__init__.py", "tzdata/zoneinfo/Europe/__init__.py",
            "tzdata/zoneinfo/Europe/Berlin",
            "win32/win32clipboard.pyd",
            "win32com/client/__init__.py", "pywin32.pth",
        )
    ),
}
GESPERRT = re.compile(
    r"^(?:\.env(?:\..*)?|config\.json|schluessel\.key|"
    r"einstellungen(?!\.beispiel\.json$).*\.json|"
    r"\.sicherung|\.cwb(?:_sicherung)?|\.git|\.venv|venv|"
    r"(?:tokens|cookies)(?:\.(?:json|txt|dat))?|"
    r"(?:chromadb|sentence[_-]transformers|transformers|torch|torchgen|functorch|pytorch|"
    r"pyside6[_-]addons)(?:[-_.].*)?|"
    r".*\.(?:db3?|sqlite3?)(?:[-.].*)?|.*\.(?:key|pem|pfx|p12)|"
    r"credentials\.json)$",
    re.IGNORECASE,
)
TESTDATEIEN = re.compile(r"tests?|testing|test_.*|.*_test\.py", re.IGNORECASE)
BYTECODE = re.compile(r"__pycache__|.*\.pyc", re.IGNORECASE)
SITE_PACKAGES = "python/lib/site-packages/"
# Requests benötigt das CA-Bundle von certifi für HTTPS.
CA_BUNDLE = SITE_PACKAGES + "certifi/cacert.pem"
MSI_ZIEL = "C:/Program Files/CWB/"


def pruefe(paket: Path) -> list[str]:
    if paket.is_dir():
        eintraege = [
            (pfad.relative_to(paket).as_posix(), pfad.is_file(), pfad.is_symlink())
            for pfad in paket.rglob("*")
        ]
    else:
        with ZipFile(paket) as archiv:
            # zipfile kann Backslashes in filename unter Windows bereits ersetzt haben.
            eintraege = [
                (
                    info.orig_filename,
                    not info.orig_filename.endswith("/"),
                    info.external_attr >> 28 == 0xA,
                )
                for info in archiv.infolist()
            ]

    fehler = []
    vorhanden = set()
    gesehen = set()
    for originalname, ist_datei, ist_link in eintraege:
        name = originalname.replace("\\", "/").removesuffix("/")
        teile = name.split("/")
        normalisiert = name.casefold()
        if (
            ist_link or any(teil in {"", ".", ".."} for teil in teile)
            or "\\" in originalname or ":" in name or normalisiert in gesehen
        ):
            fehler.append(f"Unsicherer oder doppelter Pfad: {name}")
        gesehen.add(normalisiert)
        if (
            (not (ist_datei and normalisiert == CA_BUNDLE)
             and any(GESPERRT.fullmatch(teil) for teil in teile))
            or (teile[0].casefold() != "python"
                and any(TESTDATEIEN.fullmatch(teil) for teil in teile))
            or (not normalisiert.startswith(SITE_PACKAGES)
                and any(BYTECODE.fullmatch(teil) for teil in teile))
        ):
            fehler.append(f"Verbotener Eintrag: {name}")
        # MAX_PATH zählt unter Windows UTF-16-Codeeinheiten inklusive Nullzeichen.
        if len((MSI_ZIEL + name).encode("utf-16-le")) // 2 >= 260:
            fehler.append(f"Installationspfad zu lang: {name}")
        if ist_datei:
            vorhanden.add(name)
            if name not in ERWARTET and teile[0] != "python":
                fehler.append(f"Unerwartete Programmdatei: {name}")

    fehler.extend(f"Fehlt: {name}" for name in sorted(ERWARTET - vorhanden))
    return fehler


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("paket", type=Path)
    args = parser.parse_args()
    fehler = pruefe(args.paket)
    if fehler:
        parser.exit(1, "\n".join(fehler) + "\n")
    print(f"Paketinhalt geprüft: {args.paket}")


if __name__ == "__main__":
    main()
