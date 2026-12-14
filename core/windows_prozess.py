"""Start und Abbruch von Windows-Kindprozessen."""

import logging
import os
import subprocess
import sys
from pathlib import Path

log = logging.getLogger("cwb.windows_prozess")


def eigener_prozessbaum() -> dict:
    if sys.platform != "win32" and os.name != "nt":
        return {"start_new_session": True}
    return {
        "creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
        | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x00000200)
    }


def baum_beenden(pid: int) -> bool:
    if type(pid) is not int or pid <= 0:
        return False
    system = Path(os.environ.get("SystemRoot", r"C:\Windows"))
    try:
        ergebnis = subprocess.run(
            [str(system / "System32" / "taskkill.exe"), "/PID", str(pid), "/T", "/F"],
            capture_output=True,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000),
            timeout=5,
        )
        return ergebnis.returncode == 0
    except (OSError, subprocess.TimeoutExpired) as fehler:
        log.warning("Prozessbaum (PID %d) nicht beendbar: %s", pid, fehler)
        return False


def prozess_beenden(prozess) -> None:
    if not baum_beenden(prozess.pid) and prozess.poll() is None:
        try:
            prozess.kill()
        except OSError as fehler:
            log.warning("Prozess (PID %d) nicht beendbar: %s", prozess.pid, fehler)
