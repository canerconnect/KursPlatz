"""Integrationstests mit jeweils eigener Datenbank und lokalem TCP-Port."""

import json
import sqlite3
import subprocess
import sys
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier

from demo import anfrage, lokal, reservieren

ROOT = Path(__file__).resolve().parents[1]


def freie_plaetze(adresse):
    status, kurse = anfrage(adresse, "GET", "/kurse")
    if status != 200:
        raise AssertionError((status, kurse))
    return {zeile["kurs"]: zeile["frei"] for zeile in kurse}


def parallel(adresse, links, rechts):
    """Zwei unabhängige Clients starten ohne festgelegte Reihenfolge."""
    start = Barrier(2, timeout=5)

    def versuch(kennung):
        start.wait()
        return reservieren(adresse, kennung, 1)

    with ThreadPoolExecutor(max_workers=2) as pool:
        return list(pool.map(versuch, [links, rechts]))


class Buchungen(unittest.TestCase):
    def setUp(self):
        ordner = self.enterContext(TemporaryDirectory())
        self.datei = Path(ordner) / "kurse.sqlite3"
        self.adresse = self.enterContext(lokal(self.datei))

    def test_beispieldatei_und_zweiter_kurs(self):
        daten = (ROOT / "beispiele/buchung.json").read_bytes()
        self.assertEqual(anfrage(self.adresse, "POST", "/buchungen", daten),
                         (201, json.loads(daten)))
        self.assertEqual(reservieren(self.adresse, "WEB-8", 4, "TEE")[0], 201)
        self.assertEqual(freie_plaetze(self.adresse), {"PASTA": 1, "TEE": 0})

    def test_gleiche_buchung_bei_vollem_kurs(self):
        status, original = reservieren(self.adresse, "ABC", 3)
        self.assertEqual(status, 201)
        self.assertEqual(reservieren(self.adresse, "ABC", 3), (200, original))
        self.assertEqual(freie_plaetze(self.adresse)["PASTA"], 0)

    def test_geaenderter_inhalt_bei_gleicher_kennung(self):
        reservieren(self.adresse, "ABC", 1)
        for kurs, plaetze in [("TEE", 1), ("PASTA", 2)]:
            with self.subTest(kurs=kurs):
                self.assertEqual(reservieren(self.adresse, "ABC", plaetze, kurs),
                                 (409, {"fehler": "kennung_belegt"}))
        self.assertEqual(freie_plaetze(self.adresse), {"PASTA": 2, "TEE": 4})

    def test_abgelehnte_buchung_verbraucht_keine_kennung(self):
        self.assertEqual(reservieren(self.adresse, "PLAN", 4),
                         (409, {"fehler": "zu_wenig_plaetze"}))
        self.assertEqual(reservieren(self.adresse, "PLAN", 3)[0], 201)

    def test_unbekannter_kurs_und_pfad(self):
        self.assertEqual(reservieren(self.adresse, "ABC", 1, "KAFFEE"),
                         (404, {"fehler": "kurs_unbekannt"}))
        self.assertEqual(anfrage(self.adresse, "GET", "/falsch")[0], 404)

    def test_falsche_werte(self):
        for anzahl in [True, 0, -1, 21, "1", 1.0, None]:
            with self.subTest(anzahl=anzahl):
                self.assertEqual(reservieren(self.adresse, "ABC", anzahl)[0], 400)
        for kennung in ["", "-START", "a", "A B", "B" * 33, 99]:
            with self.subTest(kennung=kennung):
                self.assertEqual(reservieren(self.adresse, kennung, 1)[0], 400)
        self.assertEqual(freie_plaetze(self.adresse)["PASTA"], 3)

    def test_fehlerhafte_nachrichten(self):
        for inhalt in [b"\xff", b"{", b"[]", b'{"kurs":"TEE"}',
                       b'{"kurs":"TEE","kennung":"B","plaetze":1,"extra":2}',
                       b'{"kurs":"TEE","kennung":"B","plaetze":1,"plaetze":2}']:
            with self.subTest(inhalt=inhalt):
                self.assertEqual(anfrage(self.adresse, "POST", "/buchungen", inhalt)[0], 400)
        self.assertEqual(anfrage(self.adresse, "POST", "/buchungen", b"{}", "text/plain")[0], 415)
        self.assertEqual(anfrage(self.adresse, "POST", "/buchungen", b" " * 4097)[0], 413)
        self.assertEqual(freie_plaetze(self.adresse)["TEE"], 4)

    def test_letzter_platz_hat_genau_einen_gewinner(self):
        self.assertEqual(reservieren(self.adresse, "VORAB", 2)[0], 201)
        ergebnisse = parallel(self.adresse, "LINKS", "RECHTS")
        self.assertCountEqual([status for status, _ in ergebnisse], [201, 409])
        self.assertIn((409, {"fehler": "zu_wenig_plaetze"}), ergebnisse)
        self.assertEqual(freie_plaetze(self.adresse)["PASTA"], 0)

    def test_paralleler_doppelklick(self):
        links, rechts = parallel(self.adresse, "KLICK", "KLICK")
        self.assertCountEqual([links[0], rechts[0]], [201, 200])
        self.assertEqual(links[1], rechts[1])
        self.assertEqual(freie_plaetze(self.adresse)["PASTA"], 2)

    def test_datenbank_belegt_danach_erneut_versuchen(self):
        with closing(sqlite3.connect(self.datei)) as db:
            db.execute("BEGIN IMMEDIATE")
            self.assertEqual(reservieren(self.adresse, "SPAETER", 1),
                             (503, {"fehler": "datenbank_belegt"}))
            db.rollback()
        self.assertEqual(reservieren(self.adresse, "SPAETER", 1)[0], 201)
        self.assertEqual(freie_plaetze(self.adresse)["PASTA"], 2)


class Betrieb(unittest.TestCase):
    def test_neustart_erhaelt_buchung(self):
        with TemporaryDirectory() as ordner:
            datei = Path(ordner) / "kurse.sqlite3"
            with lokal(datei) as adresse:
                self.assertEqual(reservieren(adresse, "BLEIBT", 2)[0], 201)
            with lokal(datei) as adresse:
                self.assertEqual(reservieren(adresse, "BLEIBT", 2)[0], 200)
                self.assertEqual(freie_plaetze(adresse), {"PASTA": 1, "TEE": 4})

    def test_demo_wie_in_der_readme(self):
        text = (ROOT / "README.md").read_text(encoding="utf-8")
        erwartet = text.split("```text\n", 1)[1].split("```", 1)[0]
        with TemporaryDirectory() as ordner:
            lauf = subprocess.run(
                [sys.executable, "-B", "-X", "utf8", str(ROOT / "demo.py")],
                cwd=ordner, check=True, capture_output=True, encoding="utf-8", timeout=15,
            )
            self.assertEqual(lauf.stdout, erwartet)
            self.assertEqual(list(Path(ordner).iterdir()), [])
