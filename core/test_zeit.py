"""Tests für fehlende IANA-Zeitzonendaten."""

import unittest
from datetime import datetime
from unittest.mock import patch
from zoneinfo import ZoneInfoNotFoundError

from core import zeit


class ZeitzonenTest(unittest.TestCase):
    def test_fehlende_zeitzone_verwendet_systemzeit_und_warnt_einmal(self):
        for fehlertyp in (ZoneInfoNotFoundError, ImportError):
            with (
                self.subTest(fehlertyp=fehlertyp),
                patch.object(zeit, "_gemeldete_zonen", set()),
                patch.object(zeit, "ZoneInfo", side_effect=fehlertyp("tzdata")),
                self.assertLogs("cwb.zeit", level="WARNING") as protokoll,
            ):
                erwartet = datetime.now().astimezone().tzinfo
                self.assertEqual(zeit.zeitzone_laden("Europe/Berlin"), erwartet)
                self.assertEqual(zeit.zeitzone_laden("Europe/Berlin"), erwartet)
                self.assertEqual(len(protokoll.records), 1)
