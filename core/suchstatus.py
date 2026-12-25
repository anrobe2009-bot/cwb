"""Neutrale Anzeige für einfache Suchbefehle und Dienststatusabfragen."""

import re
import shlex

_SHELL = re.compile(r"^(?:(?:/[^\s]+/)?(?:ba|da|z)?sh)\s+-(?:l?c|cl)\s+")
_SHELL_ZEICHEN = frozenset(";&|<>()")
_FEHLER = re.compile(
    r"timed? out|timeout|zeitgrenze|permission denied|access denied|operation not permitted|"
    r"segmentation fault|traceback|command not found|sandbox|invalid option|"
    r"failed to connect|(?:^|\n)(?:grep|rg|find|pgrep):", re.IGNORECASE)
_FEHLT = re.compile(r"no such file|nicht vorhanden|nicht gefunden|does not exist",
                    re.IGNORECASE)


def _argumente(befehl: str) -> list[str]:
    if "\n" in befehl or "\r" in befehl or "`" in befehl or "$(" in befehl:
        return []
    try:
        lexer = shlex.shlex(befehl, posix=True, punctuation_chars=True)
        lexer.whitespace_split = True
        lexer.commenters = ""
        teile = list(lexer)
    except ValueError:
        return []
    if any(teil and all(c in _SHELL_ZEICHEN for c in teil) for teil in teile):
        return []
    return teile


def suchstatus(befehl: str, code: int, ausgabe: str = "") -> str:
    if type(code) is not int or code not in (1, 3, 4) or (code == 1 and _FEHLER.search(ausgabe)):
        return ""
    befehl = befehl.strip()
    if _SHELL.match(befehl):
        huelle = _argumente(befehl)
        if len(huelle) != 3:
            return ""
        befehl = huelle[2]
    teile = _argumente(befehl)
    if not teile:
        return ""
    name = teile[0].rsplit("/", 1)[-1]
    if code in (3, 4):
        argumente = teile[2:] if teile[1:2] == ["--user"] else teile[1:]
        if name == "systemctl" and code == 3 and argumente[:1] in (
                ["status"], ["is-active"], ["is-enabled"]):
            return "Dienst läuft nicht"
        if name == "systemctl" and code == 4 and argumente[:1] in (["is-active"], ["is-enabled"]):
            return "Dienst nicht vorhanden"
        return ""
    if name in {"pgrep", "rg", "grep", "find"}:
        return "keine Treffer"
    if name == "test" or (name == "[" and teile[-1] == "]"):
        return "nicht vorhanden" if any(t in {"-e", "-f", "-d", "-L", "-s"} for t in teile[1:]) else "keine Treffer"
    if name == "ls" and _FEHLT.search(ausgabe):
        return "nicht vorhanden"
    if name == "systemctl" and teile[1:2] == ["status"]:
        return "nicht vorhanden"
    return ""
