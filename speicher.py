"""SQLite-Speicher für Kurse und verbindliche Reservierungen."""

import json
import sqlite3
from contextlib import closing, contextmanager
from pathlib import Path

BEISPIELE = Path(__file__).parent / "beispiele" / "kurse.json"


class Konflikt(Exception):
    """Der Buchungswunsch widerspricht dem gespeicherten Stand."""


class KursUnbekannt(Exception):
    """Zu diesem Kürzel gibt es keinen Kurs."""


def verbinden(datei):
    db = sqlite3.connect(datei, timeout=1.0, isolation_level=None)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    return db


@contextmanager
def schreibzugriff(datei):
    # Die Schreibsperre muss schon vor der ersten Abfrage gelten.
    with closing(verbinden(datei)) as db:
        with db:  # Commit bei Erfolg, Rollback bei einer Ausnahme.
            db.execute("BEGIN IMMEDIATE")
            yield db


def einrichten(datei):
    with schreibzugriff(datei) as db:
        db.execute("""
            CREATE TABLE IF NOT EXISTS kurse (
                kurs TEXT PRIMARY KEY NOT NULL,
                titel TEXT NOT NULL,
                kapazitaet INTEGER NOT NULL CHECK (kapazitaet > 0)
            )
        """)
        db.execute("""
            CREATE TABLE IF NOT EXISTS buchungen (
                kennung TEXT PRIMARY KEY NOT NULL,
                kurs TEXT NOT NULL REFERENCES kurse(kurs),
                plaetze INTEGER NOT NULL CHECK (plaetze BETWEEN 1 AND 20)
            )
        """)
        db.execute("CREATE INDEX IF NOT EXISTS pro_kurs ON buchungen(kurs)")
        db.execute("""
            CREATE VIEW IF NOT EXISTS angebot AS
            SELECT k.kurs, k.titel, k.kapazitaet,
                   k.kapazitaet - COALESCE(SUM(b.plaetze), 0) AS frei
            FROM kurse AS k LEFT JOIN buchungen AS b ON k.kurs = b.kurs
            GROUP BY k.kurs, k.titel, k.kapazitaet
        """)
        if not db.execute("SELECT 1 FROM kurse LIMIT 1").fetchone():
            db.executemany("""
                INSERT INTO kurse VALUES (:kurs, :titel, :kapazitaet)
            """, json.loads(BEISPIELE.read_text(encoding="utf-8")))


def angebot(datei):
    with closing(verbinden(datei)) as db:
        return [dict(row) for row in db.execute("SELECT * FROM angebot ORDER BY kurs")]


def buchen(datei, kennung, kurs, plaetze):
    """True bei neuer Buchung, False bei identischer Wiederholung."""
    with schreibzugriff(datei) as db:
        # Zuerst Wiederholungen erkennen. Auch ein voller Kurs darf die
        # Bestätigung einer bereits gebuchten Anfrage erneut liefern.
        alt = db.execute(
            "SELECT kurs, plaetze FROM buchungen WHERE kennung = ?", (kennung,)
        ).fetchone()
        if alt is not None:
            if (alt["kurs"], alt["plaetze"]) != (kurs, plaetze):
                raise Konflikt("kennung_belegt")
            return False

        stand = db.execute(
            "SELECT frei FROM angebot WHERE kurs = ?", (kurs,)
        ).fetchone()
        if stand is None:
            raise KursUnbekannt(kurs)
        if stand["frei"] < plaetze:
            raise Konflikt("zu_wenig_plaetze")

        db.execute(
            "INSERT INTO buchungen (kennung, kurs, plaetze) VALUES (?, ?, ?)",
            (kennung, kurs, plaetze),
        )
        return True
