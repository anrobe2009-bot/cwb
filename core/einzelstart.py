"""Gemeinsamer Linux-Einzelstart für CWB und CWB Chat."""

import json
import logging
import os
from pathlib import Path
import select
import subprocess
import sys

PROGRAMM = "CWB"
VERSIONSZUSATZ = ""
ANDERES_PROGRAMM = "CWB Chat"
ANDERER_ORDNER = "cwb_chat"
RUF = b"vorn\n"
ANTWORT = b"ok\n"

log = logging.getLogger("cwb.einzelstart")


def sperrpfad() -> Path:
    return Path.home() / ".local/share/cwb/hauptfenster.flock"


def rufname() -> str:
    if sys.platform == "win32":
        return "CWB_Hauptfenster_Ruf_" + os.environ.get("USERNAME", "")
    return str(sperrpfad().with_suffix(".ruf"))


def rufannahme(eltern, nach_vorn, name: str = ""):
    """Die laufende Instanz nimmt den Ruf eines zweiten Starts an. Nur
    aufrufen, wenn diese Instanz die Sperre haelt."""
    from PySide6.QtNetwork import QLocalServer

    name = name or rufname()
    server = QLocalServer(eltern)
    server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
    QLocalServer.removeServer(name)  # Rest eines abgestuerzten Prozesses

    def annehmen():
        while (leitung := server.nextPendingConnection()) is not None:
            leitung.readyRead.connect(lambda leitung=leitung: beantworten(leitung))
            leitung.disconnected.connect(leitung.deleteLater)
            beantworten(leitung)

    def beantworten(leitung):
        if not leitung.canReadLine() or bytes(leitung.readLine()) != RUF:
            return
        try:
            nach_vorn()
        except Exception:  # noqa: BLE001
            log.exception("Vorhandenes Fenster nicht nach vorn geholt")
            return
        leitung.write(ANTWORT)
        leitung.flush()

    server.newConnection.connect(annehmen)
    if not server.listen(name):
        log.error("Rufannahme nicht moeglich: %s", server.errorString())
    return server


def vorn_rufen(name: str = "", frist_ms: int = 3000) -> bool:
    """Bittet die laufende Instanz nach vorn. False, wenn sie nicht antwortet."""
    from PySide6.QtNetwork import QLocalSocket

    leitung = QLocalSocket()
    leitung.connectToServer(name or rufname())
    if not leitung.waitForConnected(frist_ms):
        log.warning("Laufende Instanz nicht erreichbar: %s", leitung.errorString())
        return False
    leitung.write(RUF)
    leitung.waitForBytesWritten(frist_ms)
    if not leitung.canReadLine() and not leitung.waitForReadyRead(frist_ms):
        log.warning("Laufende Instanz antwortet nicht")
        return False
    return bytes(leitung.readLine()) == ANTWORT


class Einzelstart:
    def __init__(self, pfad: Path, programm: str):
        self.pfad = pfad
        self.programm = programm
        self.datei = None

    def sperren(self) -> bool:
        if sys.platform == "win32":
            return True  # Windows startet ohne Linux-Sperre.
        import fcntl

        self.pfad.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(self.pfad, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
        datei = os.fdopen(fd, "r+", encoding="utf-8")
        try:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                return False
            datei.write(json.dumps(self._eigentuemer()))
            datei.truncate()
            datei.flush()
            self.datei = datei
            return True
        finally:
            if self.datei is not datei:
                datei.close()

    def _eigentuemer(self) -> dict:
        return {"pid": os.getpid(), "prozessgruppe": os.getpgrp(),
                "programm": self.programm}

    def inhaber(self) -> dict:
        try:
            werte = json.loads(self.pfad.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return werte if isinstance(werte, dict) else {}

    def nach_eigenem_ende_starten(self, befehl: list[str], ordner: Path) -> None:
        """Der Nachfolger wartet auf genau den in der Sperre eingetragenen Prozess."""
        if sys.platform == "win32":
            raise RuntimeError("Der Programmwechsel ist nur unter Linux verfügbar.")
        inhaber = self.inhaber()
        if self.datei is None or inhaber != self._eigentuemer():
            raise RuntimeError("Die gespeicherte CWB-Instanz konnte nicht bestätigt werden.")
        pidfd = os.pidfd_open(inhaber["pid"])
        try:
            subprocess.Popen(
                [sys.executable, str(Path(__file__).resolve()), str(pidfd), *befehl],
                cwd=ordner, start_new_session=True, pass_fds=(pidfd,),
            )
        finally:
            os.close(pidfd)


if __name__ == "__main__" and sys.platform != "win32":
    # Ein pidfd bleibt auch bei Wiederverwendung einer PID eindeutig.
    pidfd = int(sys.argv[1])
    waechter = select.poll()
    waechter.register(pidfd, select.POLLIN)
    waechter.poll()
    os.close(pidfd)
    os.execvp(sys.argv[2], sys.argv[2:])
