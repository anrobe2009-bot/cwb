"""Fenstermaße in logischen Qt-Koordinaten, auch bei negativen Monitorpositionen."""


def startbereich(flaechen, gespeichert=None):
    """Wähle die größte Überschneidung, sonst den ersten (primären) Monitor."""
    def schnitt(flaeche):
        x, y, b, h = flaeche
        links, oben, breite, hoehe = gespeichert
        return (max(0, min(x + b, links + breite) - max(x, links))
                * max(0, min(y + h, oben + hoehe) - max(y, oben)))

    if gespeichert is None:
        return flaechen[0]
    return max(flaechen, key=schnitt)


def einpassen(flaeche, wunsch, prozent=90, zentrieren=False):
    """Begrenze den gesamten Rahmen einschließlich Titelleiste."""
    links, oben, breite, hoehe = flaeche
    x, y, b, h = wunsch
    b = min(b, breite * prozent // 100)
    h = min(h, hoehe * prozent // 100)
    if zentrieren:
        x = links + (breite - b) // 2
        y = oben + (hoehe - h) // 2
    return (max(links, min(x, links + breite - b)),
            max(oben, min(y, oben + hoehe - h)), b, h)
