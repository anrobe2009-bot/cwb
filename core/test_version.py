"""CWB - Code Workbench
Test: Versionsnummer steht nur in core/pfade.py und hat das Format x.y.z."""
import logging
import re
import unittest

from core import pfade

log = logging.getLogger(__name__)


class VersionTest(unittest.TestCase):
    def test_version_ist_aktuell(self):
        self.assertEqual(pfade.VERSION, "1.19.1")

    def test_format(self):
        self.assertRegex(pfade.VERSION, r"^\d+\.\d+\.\d+$")


if __name__ == "__main__":
    unittest.main()
