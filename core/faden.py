"""
CWB - Code Workbench
Arbeitsfaden: haelt die Sitzung, damit das Fenster nie haengt.

Die Sitzung arbeitet asynchron und kann Minuten brauchen. Liefe sie im
Fenster, waere die Oberflaeche waehrenddessen taub. Darum laeuft sie in einem
eigenen Faden und meldet sich ausschliesslich ueber Qt-Signale zurueck.

Dieses Modul kennt kein Fenster und keine Gestaltung.
"""

import asyncio
import logging
import queue
import threading
from pathlib import Path

from PySide6.QtCore import QThread, Signal

try:
    from . import claude_openrouter, rollen, sicherheit
    from .hintergrund import REGISTER
    from .revolver import bauer_aus_grund
    from .pfade import einstellungen_lesen
    from .grundlagen import LOG_DATEI  # noqa: F401  (richtet das Log ein)
    from .sicherheit import Projekt, Wache
    from .sitzung import Sitzung
except ImportError:
    import claude_openrouter
    import rollen
    import sicherheit
    from hintergrund import REGISTER
    from revolver import bauer_aus_grund
    from pfade import einstellungen_lesen
    from grundlagen import LOG_DATEI  # noqa: F401
    from sicherheit import Projekt, Wache
    from sitzung import Sitzung

log = logging.getLogger("cwb.faden")


class SitzungsFaden(QThread):
    """Führt die asynchrone Sitzung in einem eigenen Faden."""

    # zustand, ansage, detail, pfad, taetigkeit, ablehnung, hinweis
    ereignis_da = Signal(str, str, str, str, str, bool, bool)
    text_da = Signal(str)
    fertig_da = Signal(dict)
    openrouter_start_da = Signal(dict)
    frage_da = Signal(str, str)
    bereit_da = Signal()
    verbrauch_da = Signal(dict)
    # Die vom Abo wirklich waehlbaren Modelle, sobald die Verbindung steht
    modelle_da = Signal(list)
    # Block 70, Teil B: der tatsaechlich aufgeloeste Modellname der gerade
    # (neu) verbundenen Sitzung (Sitzung.modell_name, z.B. "claude-sonnet-5") -
    # bei jeder Verbindung und jedem Modellwechsel, nicht nur beim allerersten
    # Aufbau.
    modell_verbunden_da = Signal(str)

    def __init__(self, projekt: Projekt, modell: str = ""):
        super().__init__()
        self.projekt = projekt
        self.modell = modell or ""
        self.auftraege: queue.Queue = queue.Queue()
        self.sitzung: Sitzung | None = None
        self._openrouter_sitzung: Sitzung | None = None
        self._schleife: asyncio.AbstractEventLoop | None = None
        self._antwort = threading.Event()
        self._antwort_wert = False
        self.nur_lesen = False

    # -- vom Fenster gerufen ------------------------------------------------

    def auftrag_geben(self, text: str, bilder: list[Path], auftragsnummer: int | str = "lokal") -> None:
        self.auftraege.put(("auftrag", text, bilder, auftragsnummer))

    def openrouter_auftrag_geben(self, text: str, bilder: list[Path], auftragsnummer) -> None:
        self.auftraege.put(("claude-openrouter", text, bilder, auftragsnummer))

    def not_aus(self) -> None:
        sitzung = self._openrouter_sitzung or self.sitzung
        if self._schleife and sitzung:
            asyncio.run_coroutine_threadsafe(sitzung.not_aus(), self._schleife)

    def beenden(self) -> None:
        self.auftraege.put(("ende", "", [], None))

    def modell_setzen(self, wert: str) -> None:
        """Legt ein anderes Modell fest. Der Wechsel laeuft im Arbeitsfaden,
        weil er die Sitzung trennt und neu verbindet; gemeldet wird er ueber
        'modelle_da' und 'bereit_da'."""
        self.modell = wert or ""
        self.auftraege.put(("modell", self.modell, [], None))

    def frage_beantworten(self, ja: bool) -> None:
        self._antwort_wert = ja
        self._antwort.set()

    def nur_lesen_setzen(self, an: bool) -> None:
        """Merkt den Zustand und reicht ihn an die Sitzung weiter, sobald es
        eine gibt. Ein einzelner Wahrheitswert, darum ohne Schleifenumweg."""
        self.nur_lesen = bool(an)
        sitzung = self._openrouter_sitzung or self.sitzung
        if sitzung is not None:
            try:
                sitzung.nur_lesen_setzen(self.nur_lesen)
            except Exception as fehler:  # noqa: BLE001
                log.exception("Nur-Lesen-Modus nicht gesetzt: %s", fehler)

    # -- innerhalb des Fadens ----------------------------------------------

    async def _rueckfrage(self, satz: str, kurz_satz: str) -> bool:
        self._antwort.clear()
        self.frage_da.emit(satz, kurz_satz)
        await asyncio.get_running_loop().run_in_executor(None, self._antwort.wait)
        return self._antwort_wert

    def run(self) -> None:
        self._schleife = asyncio.new_event_loop()
        asyncio.set_event_loop(self._schleife)
        try:
            self._schleife.run_until_complete(self._arbeiten())
        except Exception as fehler:  # noqa: BLE001
            log.exception("Arbeitsfaden abgestürzt: %s", fehler)
            self.ereignis_da.emit(
                "fehler", "Arbeitsfaden abgestürzt", str(fehler), "", "", False, False
            )
        finally:
            self._schleife.close()

    async def _arbeiten(self) -> None:
        self.sitzung = Sitzung(
            Wache.oeffnen(self.projekt),
            bei_ereignis=lambda e: self.ereignis_da.emit(
                e.zustand.value, e.ansage, e.detail, e.pfad, e.taetigkeit, e.ablehnung,
                e.hinweis,
            ),
            bei_text=lambda t: self.text_da.emit(t),
            bei_rueckfrage=self._rueckfrage,
            bei_verbrauch=lambda v: self.verbrauch_da.emit(v),
            modell=self.modell,
        )
        self.sitzung.nur_lesen_setzen(self.nur_lesen)
        try:
            await self.sitzung.verbinden()
        except Exception:
            log.warning("Claude-Startverbindung fehlgeschlagen. Arbeitsfaden bleibt bereit.")
        self.modelle_da.emit(list(self.sitzung.modelle))
        if self.sitzung.modell_name:
            self.modell_verbunden_da.emit(self.sitzung.modell_name)
        self.bereit_da.emit()

        # Block 649: Hinweis fuer den Bericht des naechsten Auftrags, wenn der
        # unmittelbar davor eingereihte Modellwechsel (core/fenster.py,
        # "#MODELL#"-Zeile) gescheitert ist - die Warteschlange verarbeitet
        # "modell" und "auftrag" streng der Reihe nach, darum reicht ein
        # lokaler Zwischenspeicher statt eines eigenen Signals.
        modell_fehler_hinweis = ""
        while True:
            art, text, bilder, auftragsnummer = await asyncio.get_running_loop().run_in_executor(
                None, self.auftraege.get
            )
            if art == "ende":
                break
            if art == "modell":
                ziel = text
                try:
                    await self.sitzung.modell_wechseln(ziel)
                    modell_fehler_hinweis = ""
                except Exception as fehler:  # noqa: BLE001
                    log.exception("Modellwechsel gescheitert: %s", fehler)
                    modell_fehler_hinweis = (
                        f"Modellwechsel auf {ziel} fehlgeschlagen, "
                        f"weiter mit vorherigem Modell."
                    )
                    self.ereignis_da.emit(
                        "fehler", "Modell konnte nicht gewechselt werden",
                        str(fehler), "", "", False, False
                    )
                # self.modell hier immer mit der Sitzung abgleichen (Erfolg
                # oder nach dem Zurueckfallen bei Fehlschlag), sonst stuende
                # beim naechsten Verbindungsaufbau das nicht erreichte Modell.
                self.modell = self.sitzung.modell or ""
                self.modelle_da.emit(list(self.sitzung.modelle))
                self.modell_verbunden_da.emit(self.sitzung.modell_name)
                self.bereit_da.emit()
                continue
            if art == "claude-openrouter":
                self.fertig_da.emit(await self._openrouter_auftrag(text, bilder, auftragsnummer))
                continue
            grund = bauer_aus_grund("Claude", einstellungen_lesen())
            if grund:
                modell_fehler_hinweis = ""
                self.fertig_da.emit({"antwort": "", "geaendert": [], "fehler": grund,
                                     "abgebrochen": False, "schritte": 0})
                continue
            lauf = REGISTER.beginnen(auftragsnummer, text)
            auftrag_begonnen = False
            try:
                await self.sitzung.auftrag_markieren(lauf)
                if self.sitzung.klient is None:
                    await self.sitzung.verbinden()
                    if self.sitzung.klient is not None:
                        self.modelle_da.emit(list(self.sitzung.modelle))
                        self.modell_verbunden_da.emit(self.sitzung.modell_name)
                self.ereignis_da.emit("denkt", "Auftrag laeuft", text[:120], "", "", False, False)
                auftrag_begonnen = True
                bilanz = await self.sitzung.auftrag(text, bilder)
                if modell_fehler_hinweis:
                    bilanz["modell_hinweis"] = modell_fehler_hinweis
                    modell_fehler_hinweis = ""
            except Exception as fehler:  # noqa: BLE001
                log.exception("Auftrag gescheitert: %s", fehler)
                bilanz = {"antwort": "", "geaendert": [], "fehler": str(fehler),
                          "abgebrochen": False, "schritte": 0,
                          "verbindungsfehler": not auftrag_begonnen}
            bilanz["hintergrund_beendet"] = await asyncio.to_thread(REGISTER.abschluss_hinweis, lauf)
            self.fertig_da.emit(bilanz)

        await self.sitzung.trennen()

    async def _openrouter_auftrag(self, text, bilder, auftragsnummer) -> dict:
        bilanz = {"ausfuehrer": claude_openrouter.NAME, "kosten_usd": None}
        werte = einstellungen_lesen()
        if (claude_openrouter.betriebsart(werte) != claude_openrouter.EILMODUS
                or not claude_openrouter.kostenpflichtiger_bauauftrag(text)):
            return {**bilanz, "fehler": "Claude über OpenRouter ist im Eilmodus für Bauaufträge verfügbar."}
        familie = (claude_openrouter.SONNET if claude_openrouter.fehlersuche(text)
                   else claude_openrouter.startmodell(werte))
        try:
            budget = claude_openrouter.Budget(werte, familie)
        except ValueError as fehler:
            return {**bilanz, "fehler": str(fehler)}

        if await budget.pruefen(sofort=True):
            return {**bilanz, "openrouter_modell": budget.modell, "fehler": budget.fehler,
                    "tagesverbrauch_openrouter": budget.tagesverbrauch}

        kosten_je_modell = {}
        geaendert = []
        hintergrund = []
        aktionsberichte = []
        modellwechsel = ""
        auftrag = text
        if familie == claude_openrouter.HAIKU:
            auftrag += ("\n\nFühre die vorgesehenen Skripte aus und lies die nötigen Logs. "
                        "Bei einem Fehlschlag melde den Befehl und das Ergebnis und beende "
                        "den Versuch, damit Sonnet die Fehlersuche übernehmen kann.")

        messungen = []
        while True:
            grund = rollen.auftragsgrund(getattr(getattr(self, "projekt", None), "pfad", None),
                                         auftrag, claude_openrouter.NAME, budget.modell)
            if grund:
                ergebnis = {"fehler": grund, "rollenablehnung": grund,
                            "werkzeug_aufgerufen": bool(aktionsberichte or geaendert
                                                       or messungen)}
                break
            vorher = budget.kosten
            ergebnis = await SitzungsFaden._openrouter_versuch(
                self, auftrag, bilder, auftragsnummer, budget)
            kosten_je_modell[budget.modell] = (
                budget.kosten - vorher if budget.kostenstand_gueltig else None)
            geaendert.extend(ergebnis.get("geaendert") or ())
            aktionsberichte.extend(ergebnis.get("aktionsberichte") or ())
            if ergebnis.get("hintergrund_beendet"):
                hintergrund.append(ergebnis["hintergrund_beendet"])
            if (familie == claude_openrouter.SONNET or budget.fehler
                    or ergebnis.get("abgebrochen") or not (
                        ergebnis.get("fehler") or ergebnis.get("kontingent")
                        or (ergebnis.get("bilanz") or {}).get("wichtig"))):
                break

            try:
                sonnet = claude_openrouter.modell(werte, claude_openrouter.SONNET)
            except ValueError as fehler:
                ergebnis["fehler"] = str(fehler)
                break
            if "qualitaet" in ergebnis and not ergebnis.get("kontingent"):
                messungen.append(ergebnis)
            familie = claude_openrouter.SONNET
            modellwechsel = f"Nach Fehlschlag mit {budget.modell} übernimmt {sonnet}."
            budget.modell = sonnet
            auftrag = (text + "\n\nEin erster Versuch mit Haiku ist fehlgeschlagen. Prüfe "
                       "den aktuellen Stand und setze dort mit der Fehlersuche fort. "
                       "Bereits erfolgreiche Schritte nur bei Bedarf wiederholen.")
            hinweise = ergebnis.get("werkzeughinweise") or ()
            for hinweis in (ergebnis.get("fehler"), *hinweise, *aktionsberichte,
                            ergebnis.get("antwort")):
                if hinweis:
                    auftrag += "\n" + str(hinweis)

        return {**bilanz, **ergebnis, "openrouter_modell": budget.modell,
                "kosten_usd": budget.kosten if budget.kostenstand_gueltig else None,
                "openrouter_kosten_je_modell": kosten_je_modell,
                "openrouter_modellwechsel": modellwechsel,
                "qualitaet_vorversuche": messungen,
                "geaendert": list(dict.fromkeys(geaendert)),
                "aktionsberichte": aktionsberichte,
                "hintergrund_beendet": "\n".join(hintergrund),
                "tagesverbrauch_openrouter": budget.tagesverbrauch}

    async def _openrouter_versuch(self, text, bilder, auftragsnummer, budget) -> dict:
        bilanz = {}
        melder = sicherheit.LESEFEHLER_MELDER
        sitzung = Sitzung(
            self.sitzung.wache,
            bei_ereignis=self.sitzung.bei_ereignis,
            bei_text=self.sitzung.bei_text,
            bei_rueckfrage=self._rueckfrage,
            bei_verbrauch=self.sitzung.bei_verbrauch,
            modell=budget.modell,
            openrouter=budget,
        )
        self._openrouter_sitzung = sitzung
        lauf = None
        try:
            with budget.sdk_log_schuetzen():
                try:
                    lauf = REGISTER.beginnen(auftragsnummer, text)
                    self.openrouter_start_da.emit(budget.tagesverbrauch)
                    await sitzung.auftrag_markieren(lauf)
                    if not sitzung._abbruch:
                        bilanz.update(await sitzung.auftrag(text, bilder))
                except Exception as fehler:
                    meldung = budget.schwaerzen(str(fehler))
                    log.error("Claude über OpenRouter fehlgeschlagen: %s", meldung)
                    bilanz["fehler"] = meldung
                finally:
                    await sitzung.trennen()
            if lauf is not None:
                bilanz["hintergrund_beendet"] = await asyncio.to_thread(REGISTER.abschluss_hinweis, lauf)
            if await budget.pruefen(sofort=True):
                bilanz["fehler"] = budget.fehler
            if sitzung._abbruch:
                bilanz["abgebrochen"] = True
            return bilanz
        finally:
            self._openrouter_sitzung = None
            sicherheit.LESEFEHLER_MELDER = melder
