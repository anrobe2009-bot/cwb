"""Bildschirmwechsel und Startgrenzen ohne laufenden Fenstermanager."""

import pytest

from core.bildschirm import einpassen, startbereich


@pytest.mark.parametrize("breite,hoehe", [(1280, 720), (1024, 768), (800, 600)])
@pytest.mark.parametrize("skalierung", [1, 1.25, 1.5])
@pytest.mark.parametrize("position", [(0, 0), (-3000, -90), (400, -70), (5000, 1000)])
def test_startgrenze(breite, hoehe, skalierung, position):
    b, h = int(breite / skalierung), int(hoehe / skalierung) - 40
    flaeche = (0, 40, b, h)
    x, y, w, z = einpassen(flaeche, (*position, 2400, 1400))
    assert 320 <= w <= b * 0.9 and 240 <= z <= h * 0.9
    assert 0 <= x <= b - w and 40 <= y <= 40 + h - z


def test_monitorwechsel():
    haupt = (0, 0, 1280, 720)
    links = (-1024, -48, 1024, 768)
    monitore = [haupt, links]
    gespeichert = (-750, -80, 800, 500)
    assert startbereich(monitore, gespeichert) == links
    assert einpassen(links, gespeichert) == (-800, -48, 800, 500)
    assert startbereich(monitore, (3000, 0, 700, 500)) == haupt
    assert einpassen(haupt, gespeichert, zentrieren=True) == (240, 110, 800, 500)
    assert einpassen(links, (-900, 0, 600, 400)) == (-900, 0, 600, 400)
