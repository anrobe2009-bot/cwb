"""Gemeinsames Tagesbudget für alle OpenRouter-Aufrufe eines Schlüssels."""
from decimal import Decimal, InvalidOperation

import requests

TAG_USD = "openrouter_tag_usd"
ABSTAND = 2
LIMIT = "OpenRouter ist für heute gesperrt, weil das Tageslimit erreicht ist."
FEHLER = "OpenRouter-Kosten konnten nicht geprüft werden."


def tageslimit(werte):
    try:
        wert = Decimal(str(werte.get(TAG_USD, 2)))
        if wert.is_finite() and wert > 0:
            return wert
    except InvalidOperation:
        pass
    return Decimal(2)


def verbrauch(token):
    antwort = requests.get("https://openrouter.ai/api/v1/key",
                           headers={"Authorization": f"Bearer {token}"},
                           timeout=4, allow_redirects=False)
    if antwort.status_code != 200:
        raise ValueError(FEHLER)
    daten = antwort.json()["data"]
    werte = tuple(Decimal(str(daten[feld])) for feld in ("usage", "usage_daily"))
    if any(not wert.is_finite() or wert < 0 for wert in werte):
        raise ValueError(FEHLER)
    return werte


def pruefen(token, grenze):
    try:
        _, heute = verbrauch(token)
    except (requests.RequestException, ValueError, KeyError, TypeError, InvalidOperation):
        return FEHLER
    return LIMIT if heute >= grenze else ""
