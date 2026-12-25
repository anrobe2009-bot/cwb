"""
CWB - Code Workbench
Tests zu core/sitzung.py: Ein Zwischenstand (Hintergrundaufgabe laeuft, "ich
lese gleich") darf den Auftrag nicht abschliessen. Der Strom wird mit einem
nachgebildeten Klienten gespeist, ohne echte SDK-Verbindung.

Aufruf: python -m unittest core.test_sitzung_zwischenstand -v
"""

import asyncio
import logging
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, Mock, patch

from claude_agent_sdk import AssistantMessage, ResultMessage, TextBlock

try:
    from . import sitzung
except ImportError:
    import sitzung


def assistent(text):
    return AssistantMessage(content=[TextBlock(text=text)], model="test")


def ergebnis(fehler=False):
    return ResultMessage(subtype="success", duration_ms=1, duration_api_ms=1,
                         is_error=fehler, num_turns=1, session_id="s")


class NachgebildeterKlient:
    """Liefert Nachrichten aus einer Warteschlange; wie das SDK endet
    receive_response() nach jeder ResultMessage."""

    def __init__(self):
        self.strom = asyncio.Queue()
        self.anfragen = []
        self.antworten = {}  # Auftragstext -> Nachrichten, die query() einspeist
        self.rest_beim_query = []

    def einspeisen(self, *nachrichten):
        for nachricht in nachrichten:
            self.strom.put_nowait(nachricht)

    async def query(self, text, session_id="default"):
        self.rest_beim_query.append(self.strom.qsize())
        self.anfragen.append(text)
        for nachricht in self.antworten.get(text, []):
            self.strom.put_nowait(nachricht)

    async def receive_response(self):
        while True:
            nachricht = await self.strom.get()
            yield nachricht
            if isinstance(nachricht, ResultMessage):
                return

    async def interrupt(self):
        pass


def sitzung_bauen(klient):
    wache = Mock()
    wache.nur_lesen = False
    wache.auftrag_bilanz.return_value = []
    objekt = sitzung.Sitzung(wache)
    objekt.klient = klient
    objekt.fehlerstrom = Mock()
    objekt.fehlerstrom.ergaenzt.side_effect = lambda text: text
    objekt._protokoll_schreiben = Mock()
    objekt._neu_verbinden = AsyncMock()
    objekt._melde = Mock()
    return objekt


class ZwischenstandTest(unittest.TestCase):
    def setUp(self):
        for name, wert in (("STROM_VORAB_SEKUNDEN", 0.05),
                           ("ZWISCHENSTAND_TAKT_SEKUNDEN", 0.02)):
            muster = patch.object(sitzung, name, wert)
            muster.start()
            self.addCleanup(muster.stop)
        einst = patch.object(sitzung, "einstellungen_lesen", return_value={})
        einst.start()
        self.addCleanup(einst.stop)

    def _lauf(self, coro):
        return asyncio.run(asyncio.wait_for(coro, 20))

    def test_claude_schalter_wird_vor_query_neu_gelesen(self):
        klient = NachgebildeterKlient()
        s = sitzung_bauen(klient)
        with patch.object(sitzung, "einstellungen_lesen",
                          side_effect=[{}, {"revolver_aus": ["Claude"]}]):
            bilanz = self._lauf(s.auftrag("A"))
        self.assertEqual(bilanz["fehler"], "Bauer ausgeschaltet: Claude")
        self.assertEqual(klient.anfragen, [])
        self.assertFalse(s.laeuft)

    def test_neue_kontingentmessung_stoppt_sdk_aufruf(self):
        klient = NachgebildeterKlient()
        s = sitzung_bauen(klient)
        jetzt = datetime.now(timezone.utc)
        messung = {"utilization": .95, "gemessen": jetzt.isoformat(),
                   "resets_at": (jetzt + timedelta(hours=1)).isoformat()}
        sdk_stand = {}

        async def vorab_leeren():
            sdk_stand["five_hour"] = messung
            return True

        with patch.object(s, "_strom_vorab_leeren", side_effect=vorab_leeren), \
                patch.object(sitzung.claude_limits, "laden", return_value=sdk_stand):
            bilanz = self._lauf(s.auftrag("A"))
        self.assertIn("5 Stunden bei 95 % (Grenze 95 %)", bilanz["kontingent_reserve"])
        self.assertEqual(klient.anfragen, [])
        self.assertFalse(s.laeuft)

    def test_zwischenstand_schliesst_auftrag_nicht_ab_und_b_bekommt_nicht_as_antwort(self):
        klient = NachgebildeterKlient()
        s = sitzung_bauen(klient)
        klient.antworten["A"] = [assistent("Tests laufen im Hintergrund, ich lese gleich"),
                                 ergebnis()]
        klient.antworten["B"] = [assistent("Antwort B"), ergebnis()]

        async def ablauf():
            async def spaeter():
                await asyncio.sleep(0.2)
                klient.einspeisen(assistent("Endbericht A"), ergebnis())
            nachlauf = asyncio.create_task(spaeter())
            bilanz_a = await s.auftrag("A")
            # A ist erst nach dem Endbericht zurueck - der Strom ist leer.
            self.assertTrue(nachlauf.done())
            bilanz_b = await s.auftrag("B")
            return bilanz_a, bilanz_b

        bilanz_a, bilanz_b = self._lauf(ablauf())
        self.assertEqual(bilanz_a["antwort"], "Endbericht A")
        self.assertNotIn("zwischenstand", bilanz_a)
        self.assertEqual(bilanz_b["antwort"], "Antwort B")
        self.assertEqual(len(klient.anfragen), 2)
        self.assertEqual(klient.rest_beim_query, [0, 0])

    def test_zwei_zwischenstaende_hintereinander(self):
        klient = NachgebildeterKlient()
        s = sitzung_bauen(klient)
        klient.antworten["A"] = [assistent("Tests laufen im Hintergrund"), ergebnis()]

        async def ablauf():
            async def spaeter():
                await asyncio.sleep(0.1)
                klient.einspeisen(assistent("Es laeuft noch im Hintergrund"), ergebnis())
                await asyncio.sleep(0.1)
                klient.einspeisen(assistent("Endbericht A"), ergebnis())
            nachlauf = asyncio.create_task(spaeter())
            bilanz = await s.auftrag("A")
            self.assertTrue(nachlauf.done())
            return bilanz

        self.assertEqual(self._lauf(ablauf())["antwort"], "Endbericht A")

    def test_ohne_hintergrund_endet_der_auftrag_sofort(self):
        klient = NachgebildeterKlient()
        s = sitzung_bauen(klient)
        klient.antworten["A"] = [assistent("Fertig."), ergebnis()]
        bilanz = self._lauf(s.auftrag("A"))
        self.assertEqual(bilanz["antwort"], "Fertig.")
        self.assertNotIn("zwischenstand", bilanz)

    def test_zeitgrenze_ohne_abschliessendes_ergebnis_ist_fehler(self):
        klient = NachgebildeterKlient()
        s = sitzung_bauen(klient)
        klient.antworten["A"] = [assistent("Tests laufen im Hintergrund, ich lese gleich"),
                                 ergebnis()]
        with patch.object(sitzung, "ZWISCHENSTAND_GRENZE_SEKUNDEN", 0.2):
            bilanz = self._lauf(s.auftrag("A"))
        self.assertTrue(bilanz["zwischenstand"])
        self.assertNotIn("hintergrund_warnung", bilanz)
        self.assertIn("Tests laufen", bilanz["antwort"])
        self.assertEqual(bilanz["fehler"], "Zeitgrenze erreicht, abschließendes Auftragsergebnis fehlt.")
        s._neu_verbinden.assert_awaited()

    def test_not_aus_beendet_das_warten(self):
        klient = NachgebildeterKlient()
        s = sitzung_bauen(klient)
        klient.antworten["A"] = [assistent("Tests laufen im Hintergrund"), ergebnis()]

        async def ablauf():
            async def abbrechen():
                await asyncio.sleep(0.1)
                s._abbruch = True
            asyncio.create_task(abbrechen())
            return await s.auftrag("A")

        bilanz = self._lauf(ablauf())
        self.assertTrue(bilanz["abgebrochen"])

    def test_rest_im_strom_wird_vor_dem_query_verworfen_und_geloggt(self):
        klient = NachgebildeterKlient()
        s = sitzung_bauen(klient)
        klient.einspeisen(assistent("Altlast mit Inhalt"), ergebnis())
        klient.antworten["B"] = [assistent("Antwort B"), ergebnis()]
        with self.assertLogs(sitzung.log, level="WARNING") as ausgabe:
            bilanz = self._lauf(s.auftrag("B"))
        self.assertEqual(bilanz["antwort"], "Antwort B")
        text = " ".join(ausgabe.output)
        self.assertIn("Rest im Strom", text)
        self.assertIn("Zeichen", text)
        self.assertNotIn("Altlast mit Inhalt", text)

    def test_fehlerhafte_ergebnismeldung_wartet_nicht(self):
        klient = NachgebildeterKlient()
        s = sitzung_bauen(klient)
        klient.antworten["A"] = [assistent("Laeuft im Hintergrund"), ergebnis(fehler=True)]
        bilanz = self._lauf(s.auftrag("A"))
        self.assertNotIn("zwischenstand", bilanz)


if __name__ == "__main__":
    unittest.main()
