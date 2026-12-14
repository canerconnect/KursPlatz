"""Lokale HTTP-API der fiktiven Kochschule."""

import argparse
import json
import re
import sqlite3
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import speicher


def ohne_doppelten_schluessel(paare):
    daten = dict(paare)
    if len(daten) != len(paare):
        raise ValueError("JSON-Schlüssel mehrfach vorhanden")
    return daten


def buchung_lesen(inhalt):
    daten = json.loads(inhalt.decode("utf-8"), object_pairs_hook=ohne_doppelten_schluessel)
    if type(daten) is not dict or set(daten) != {"kennung", "kurs", "plaetze"}:
        raise ValueError("Falsche Felder")
    for wert in (daten["kennung"], daten["kurs"]):
        if not isinstance(wert, str) or not re.fullmatch(r"[A-Z0-9][A-Z0-9-]{0,31}", wert):
            raise ValueError("Ungültige Kennung")
    # bool ist in Python eine Unterklasse von int. JSON true ist keine Platzanzahl.
    if type(daten["plaetze"]) is not int or not 1 <= daten["plaetze"] <= 20:
        raise ValueError("Ungültige Platzanzahl")
    return daten


class Anfrage(BaseHTTPRequestHandler):
    timeout = 5

    def log_message(self, format, *args):
        # Die Demo zeigt nur das Ergebnis, keine Zugriffsprotokolle.
        pass

    def antwort(self, status, daten):
        inhalt = (json.dumps(daten, ensure_ascii=False) + "\n").encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(inhalt)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(inhalt)

    def datenbankfehler(self, fehler):
        if getattr(fehler, "sqlite_errorcode", None) == sqlite3.SQLITE_BUSY:
            self.antwort(503, {"fehler": "datenbank_belegt"})
        else:
            self.antwort(500, {"fehler": "datenbankfehler"})

    def do_GET(self):
        if self.path != "/kurse":
            return self.antwort(404, {"fehler": "pfad_unbekannt"})
        try:
            self.antwort(200, speicher.angebot(self.server.datei))
        except sqlite3.Error as fehler:
            self.datenbankfehler(fehler)

    def do_POST(self):
        if self.path != "/buchungen":
            return self.antwort(404, {"fehler": "pfad_unbekannt"})
        if self.headers.get_content_type() != "application/json":
            return self.antwort(415, {"fehler": "json_erwartet"})
        laengen = self.headers.get_all("Content-Length", [])
        if "Transfer-Encoding" in self.headers or len(laengen) != 1:
            return self.antwort(400, {"fehler": "laenge_erwartet"})
        if not re.fullmatch(r"[0-9]{1,9}", laengen[0]):
            return self.antwort(400, {"fehler": "laenge_ungueltig"})
        laenge = int(laengen[0])
        if laenge > 4096:
            return self.antwort(413, {"fehler": "inhalt_zu_gross"})

        try:
            inhalt = self.rfile.read(laenge)
            if len(inhalt) != laenge:
                raise ValueError("Unvollständige Anfrage")
            daten = buchung_lesen(inhalt)
            neu = speicher.buchen(self.server.datei, **daten)
        except TimeoutError:
            self.antwort(408, {"fehler": "zeit_abgelaufen"})
        except (ValueError, RecursionError):
            self.antwort(400, {"fehler": "buchung_ungueltig"})
        except speicher.KursUnbekannt:
            self.antwort(404, {"fehler": "kurs_unbekannt"})
        except speicher.Konflikt as fehler:
            self.antwort(409, {"fehler": str(fehler)})
        except sqlite3.Error as fehler:
            self.datenbankfehler(fehler)
        else:
            self.antwort(201 if neu else 200, daten)


def server(datei, port=0):
    speicher.einrichten(datei)
    httpd = ThreadingHTTPServer(("127.0.0.1", port), Anfrage)
    httpd.datei = datei
    return httpd


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8080)
    args = parser.parse_args()
    with server("kurse.sqlite3", args.port) as httpd:
        print(f"Kurse unter http://127.0.0.1:{httpd.server_port}/kurse", flush=True)
        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            pass
