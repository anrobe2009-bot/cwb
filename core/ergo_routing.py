"""Ergänzt das Anbieter-Routing im Responses-Request der Codex-CLI."""

import hmac
import http.client
import json
import secrets
import threading
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


def _anfrage_mit_routing(daten):
    anfrage = json.loads(daten)
    if not isinstance(anfrage, dict):
        raise ValueError("JSON-Objekt erwartet")
    anfrage["provider"] = {"require_parameters": True}
    return json.dumps(anfrage).encode("utf-8")


@contextmanager
def ergo_routing(schluessel):
    """Gibt URL und temporären Zugriffstoken für einen einzelnen Bauerlauf aus."""
    token = secrets.token_urlsafe(32)
    berechtigung = f"Bearer {token}".encode("ascii")

    class Anfrage(BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            # Keine HTTP-Header oder Inhalte protokollieren.
            pass

        def do_POST(self):
            if self.path != "/api/v1/responses":
                self.send_error(404)
                return
            if not hmac.compare_digest(
                    self.headers.get("Authorization", "").encode("latin-1"), berechtigung):
                self.send_error(401)
                return
            try:
                laenge = int(self.headers.get("Content-Length", "0"))
                if not 0 < laenge <= 64 * 1024 * 1024:
                    raise ValueError("Ungültige Länge")
                self.connection.settimeout(30)
                daten = _anfrage_mit_routing(self.rfile.read(laenge))
            except (ValueError, OSError):
                self.send_error(400)
                return

            verbindung = http.client.HTTPSConnection("openrouter.ai", timeout=120)
            try:
                verbindung.request("POST", self.path, daten, {
                    "Authorization": f"Bearer {schluessel}",
                    "Content-Type": "application/json",
                    "Accept": self.headers.get("Accept", "*/*"),
                })
                antwort = verbindung.getresponse()
            except (http.client.HTTPException, OSError):
                verbindung.close()
                self.send_error(502, "OpenRouter-Antwort nicht erreichbar")
                return
            try:
                self.send_response(antwort.status)
                for name in ("Content-Type", "Retry-After"):
                    wert = antwort.getheader(name)
                    if wert is not None:
                        self.send_header(name, wert)
                self.end_headers()
                # HTTP/1.0 begrenzt die Antwort durch das Schließen der Verbindung.
                # read1 gibt auch kleine SSE-Ereignisse sofort weiter.
                while paket := antwort.read1(65536):
                    self.wfile.write(paket)
            except (http.client.HTTPException, OSError):
                pass
            finally:
                verbindung.close()

    with ThreadingHTTPServer(("127.0.0.1", 0), Anfrage) as server:
        faden = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.1},
                                 daemon=True)
        faden.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}/api/v1", token
        finally:
            server.shutdown()
            faden.join()
