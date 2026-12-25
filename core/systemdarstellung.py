"""Uebernimmt Schriftgroesse und hohen Kontrast aus den Systemeinstellungen
(DIN EN 301 549, 11.7). Gelesen wird beim Programmstart."""

import ast
import logging
import re
import subprocess
import sys

log = logging.getLogger("cwb.systemdarstellung")

FAKTOR_GROSS = 2.0
# Voreingestellte Oberflaechenschrift in Punkt.
_BASIS_PUNKT = {"win32": 9.0}.get(sys.platform, 11.0)
_REGEL = re.compile(r"([^{}]+)\{([^{}]*)\}")
_FARBE = re.compile(r"#(?:[0-9a-fA-F]{6}|[0-9a-fA-F]{3})\b")


def _gsettings(schema: str, schluessel: str) -> str:
    try:
        lauf = subprocess.run(["gsettings", "get", schema, schluessel],
                              capture_output=True, text=True, timeout=3)
    except (OSError, subprocess.TimeoutExpired) as fehler:
        log.warning("Systemeinstellung %s nicht lesbar: %s", schluessel, fehler)
        return ""
    return lauf.stdout.strip() if lauf.returncode == 0 else ""


def _windows_textgroesse() -> float:
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Accessibility") as ordner:
            return winreg.QueryValueEx(ordner, "TextScaleFactor")[0] / 100
    except (ImportError, OSError):
        return 1.0


def _windows_kontrast() -> bool:
    try:
        import ctypes
        from ctypes import wintypes

        class Kontrast(ctypes.Structure):
            _fields_ = [("cbSize", wintypes.UINT), ("dwFlags", wintypes.DWORD),
                        ("lpszDefaultScheme", wintypes.LPWSTR)]

        wert = Kontrast(cbSize=ctypes.sizeof(Kontrast))
        ok = ctypes.windll.user32.SystemParametersInfoW(
            0x42, wert.cbSize, ctypes.byref(wert), 0)
        return bool(ok and wert.dwFlags & 1)
    except (ImportError, AttributeError, OSError) as fehler:
        log.warning("Windows-Kontrast nicht lesbar: %s", fehler)
        return False


def hoher_kontrast() -> bool:
    if sys.platform == "win32":
        return _windows_kontrast()
    if _gsettings("org.gnome.desktop.a11y.interface", "high-contrast") == "true":
        return True
    return "HighContrast" in _gsettings("org.gnome.desktop.interface", "gtk-theme")


def schriftfaktor(anwendung) -> float:
    """Faktor gegenueber der Voreinstellung, nie kleiner als 1."""
    try:
        if sys.platform == "win32":
            faktor = (max(1.0, anwendung.font().pointSizeF() / _BASIS_PUNKT)
                      * _windows_textgroesse())
        else:
            faktor = 1.0
            name = _gsettings("org.gnome.desktop.interface", "font-name")
            if name:
                groesse = float(ast.literal_eval(name).split()[-1])
                faktor = max(1.0, groesse / _BASIS_PUNKT)
            wunsch = float(_gsettings("org.gnome.desktop.interface",
                                      "text-scaling-factor") or 1.0)
            # Unter X11 steckt die Textskalierung meist schon in den Punktmassen.
            schirm = anwendung.primaryScreen()
            enthalten = schirm.logicalDotsPerInch() / 96 if schirm else 1.0
            faktor *= max(1.0, wunsch / max(1.0, enthalten))
    except (ValueError, SyntaxError, IndexError, AttributeError) as fehler:
        log.warning("Systemschrift nicht lesbar: %s", fehler)
        return 1.0
    return max(1.0, min(FAKTOR_GROSS, faktor))


def _helligkeit(farbe: str) -> float:
    roh = farbe[1:]
    if len(roh) == 3:
        roh = "".join(z * 2 for z in roh)
    werte = [int(roh[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    r, g, b = [w / 12.92 if w <= 0.04045 else ((w + 0.055) / 1.055) ** 2.4 for w in werte]
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def hochkontrast(stil: str, hell: bool = False) -> str:
    """Zieht alle Farben eines Stilblatts auf Schwarz und Weiss; Raender
    heben sich vom Grund ab, der Fokusrahmen behaelt eine eigene Farbe."""
    rand = "#000000" if hell else "#ffffff"
    fokus = "#0000cd" if hell else "#ffff00"

    def regel(treffer: re.Match) -> str:
        auswahl, rumpf = treffer.group(1), treffer.group(2)
        gesperrt = ":disabled" in auswahl
        grund, schrift = ("#ffffff", "#000000") if hell else ("#000000", "#ffffff")
        werte = {}
        zeilen = []
        for zeile in rumpf.split(";"):
            name = zeile.partition(":")[0].strip().lower()
            if name.startswith("border"):
                zeile = _FARBE.sub(fokus if ":focus" in auswahl else rand, zeile)
            elif gesperrt:
                # Mittelgrau bleibt auf Schwarz und auf Weiss lesbar.
                zeile = _FARBE.sub("#767676" if name == "color" else grund, zeile)
            else:
                zeile = _FARBE.sub(
                    lambda f: "#ffffff" if _helligkeit(f.group()) > 0.18 else "#000000", zeile)
            if name in ("color", "background-color"):
                werte[name] = (len(zeilen), zeile.partition(":")[2].strip())
            zeilen.append(zeile)
        # Nie Schrift und Grund in derselben Farbe.
        if len(werte) == 2 and werte["color"][1] == werte["background-color"][1]:
            stelle, farbe = werte["background-color"]
            zeilen[stelle] = _FARBE.sub(
                "#000000" if farbe == "#ffffff" else "#ffffff", zeilen[stelle])
        return f"{auswahl}{{{';'.join(zeilen)}}}"

    return _REGEL.sub(regel, re.sub(r"/\*.*?\*/", "", stil, flags=re.S))
