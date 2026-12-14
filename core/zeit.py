"""IANA-Zeitzonen mit einem Rückfall auf die lokale Systemzeit."""

import logging
from datetime import datetime, tzinfo
from threading import Lock
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

log = logging.getLogger("cwb.zeit")
_gemeldete_zonen: set[str] = set()
_sperre = Lock()


def zeitzone_laden(name: str) -> tzinfo:
    """Lädt eine IANA-Zone oder verwendet den aktuellen lokalen UTC-Versatz."""
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ImportError) as fehler:
        ersatz = datetime.now().astimezone().tzinfo
        with _sperre:
            erstmals = name not in _gemeldete_zonen
            _gemeldete_zonen.add(name)
        if erstmals:
            log.warning("Zeitzone %s fehlt (%s). Verwende lokale Systemzeit (%s).",
                        name, fehler, ersatz)
        return ersatz
