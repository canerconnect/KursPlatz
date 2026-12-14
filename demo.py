"""Eine Buchungsrunde über echte HTTP-Verbindungen ohne bleibende Daten."""

import json
from contextlib import closing, contextmanager
from http.client import HTTPConnection
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread

from kursplatz import server


@contextmanager
def lokal(datei):
    with server(datei) as httpd:
        thread = Thread(target=httpd.serve_forever, kwargs={"poll_interval": 0.02})
        thread.start()
        try:
            yield httpd.server_address
        finally:
            httpd.shutdown()
            thread.join()


def anfrage(adresse, methode, pfad, inhalt=None, typ="application/json"):
    with closing(HTTPConnection(*adresse, timeout=5)) as client:
        client.request(methode, pfad, body=inhalt, headers={"Content-Type": typ})
        antwort = client.getresponse()
        return antwort.status, json.load(antwort)


def reservieren(adresse, kennung, plaetze, kurs="PASTA"):
    daten = {"kennung": kennung, "kurs": kurs, "plaetze": plaetze}
    return anfrage(adresse, "POST", "/buchungen", json.dumps(daten).encode())


def stand(adresse):
    status, kurse = anfrage(adresse, "GET", "/kurse")
    zeilen = [f"{k['kurs']} {k['frei']}/{k['kapazitaet']} frei" for k in kurse]
    print(f"GET  /kurse     {status} | {', '.join(zeilen)}")


def demo():
    with TemporaryDirectory() as ordner, lokal(Path(ordner) / "demo.sqlite3") as adresse:
        stand(adresse)
        for kennung, anzahl in [("A-1", 2), ("A-1", 2), ("B-2", 2), ("C-3", 1)]:
            status, daten = reservieren(adresse, kennung, anzahl)
            if "fehler" in daten:
                ergebnis = daten["fehler"]
            else:
                menge = daten["plaetze"]
                einheit = "Platz" if menge == 1 else "Plätze"
                ergebnis = f"{daten['kurs']} {menge} {einheit}"
            print(f"POST {kennung}        {status} | {ergebnis}")
        stand(adresse)


if __name__ == "__main__":
    demo()
