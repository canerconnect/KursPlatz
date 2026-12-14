# KursPlatz

<!-- portfolio-week: 2026-W51 -->

Zwei Personen möchten den letzten Platz im Pastakurs buchen. Was passiert,
wenn beide fast gleichzeitig auf „Buchen“ klicken? Diese lokale HTTP-API
bestätigt genau eine Reservierung. Die andere Anfrage erhält einen Konflikt.
Ein Doppelklick mit derselben Buchungskennung belegt nur einmal Plätze.

## In einer Minute ausprobieren

Du brauchst Python 3.12 oder 3.13 mit dem Standardmodul `sqlite3`.
Es gibt keine weiteren Pakete und keinen separaten Build.
Öffne im Projektordner ein Terminal. Unter Windows kannst du `python` durch
`py` ersetzen. Die Option `-B` verhindert Python-Cachedateien.

```sh
python -B demo.py
python -B -m unittest discover -s tests -v
```

Die Demo startet einen lokalen Server auf einem freien Port, sendet echte
HTTP-Anfragen und entfernt die temporäre Datenbank beim Beenden.
Alle Kurse und Buchungen sind erfunden.

```text
GET  /kurse     200 | PASTA 3/3 frei, TEE 4/4 frei
POST A-1        201 | PASTA 2 Plätze
POST A-1        200 | PASTA 2 Plätze
POST B-2        409 | zu_wenig_plaetze
POST C-3        201 | PASTA 1 Platz
GET  /kurse     200 | PASTA 0/3 frei, TEE 4/4 frei
```

Die erste Buchung belegt zwei Plätze. Die Wiederholung bestätigt dieselben
zwei Plätze. Für B-2 wären zwei weitere nötig, aber nur einer ist frei.
Diesen letzten Platz bekommt C-3. Der Teekurs bleibt unverändert.

## Lernziel und Anschluss an die Vorwoche

Im letzten veröffentlichten Projekt [LieferCheck](https://github.com/canerconnect/LieferCheck)
schützt eine SQLite-Transaktion den Import einer Lieferdatei. Hier arbeiten
mehrere HTTP-Anfragen mit getrennten Datenbankverbindungen. Zwei Anfragen
dürfen zusammen nie mehr Plätze reservieren, als ein Kurs anbietet.

1. In [speicher.py](speicher.py) reserviert `BEGIN IMMEDIATE` den Schreibzugriff
   **vor** der ersten Abfrage. So kann der zweite Schreiber die freie Anzahl
   erst prüfen, wenn der erste seine Transaktion beendet hat.
2. Die Buchungskennung macht Wiederholungen sicher (Idempotenz). Die API prüft
   zuerst, ob eine bestätigte Buchung schon existiert. Das funktioniert auch
   dann, wenn der Kurs inzwischen voll ist.
3. Die SQL-Sicht `angebot` berechnet die freien Plätze aus Kapazität und
   Buchungen. Der `LEFT JOIN` zeigt auch Kurse ohne Buchungen.
4. [kursplatz.py](kursplatz.py) übersetzt das Ergebnis in HTTP-Statuscodes.
   Der Client darf nach einem Verbindungsabbruch denselben Auftrag mit
   unveränderter Kennung wiederholen.

**Der entscheidende Test** heißt `test_letzter_platz_hat_genau_einen_gewinner`
in [tests/test_kursplatz.py](tests/test_kursplatz.py). Zwei Clients warten
an einer gemeinsamen Startlinie. Danach fordern beide den letzten Platz an.
Die Reihenfolge spielt keine Rolle. Erwartet werden einmal 201, einmal 409
und am Ende null freie Plätze. Ein zweiter Test simuliert den Doppelklick.

## Selbst buchen

Starte den Server im ersten Terminal. Er lauscht nur auf `127.0.0.1` und nutzt
die Datei `kurse.sqlite3` im aktuellen Verzeichnis. Beim ersten Start lädt er
[die beiden Kurse](beispiele/kurse.json). Beende ihn mit Strg+C.
Buchungen bleiben bei einem Neustart erhalten.

```sh
python -B kursplatz.py --port 8080
```

In einem zweiten Terminal im Projektordner kannst du mit curl die Kurse
abrufen und [dieselbe Buchung](beispiele/buchung.json) zweimal senden.
In Windows PowerShell verwende bei Bedarf `curl.exe`.

```sh
curl -sS http://127.0.0.1:8080/kurse
curl -sS -i -H "Content-Type: application/json" --data-binary "@beispiele/buchung.json" http://127.0.0.1:8080/buchungen
curl -sS -i -H "Content-Type: application/json" --data-binary "@beispiele/buchung.json" http://127.0.0.1:8080/buchungen
curl -sS http://127.0.0.1:8080/kurse
```

In einer frischen Datenbank liefert der erste POST den Status 201, der zweite
200. Der abschließende GET zeigt beim Pastakurs noch einen freien Platz.
Falls Port 8080 belegt ist, wähle in allen Aufrufen dieselbe andere Portnummer.

### Was ist eine gültige Buchung?

`POST /buchungen` erwartet genau diese drei Felder als JSON in UTF-8.

```json
{"kennung": "WEB-7", "kurs": "PASTA", "plaetze": 2}
```

Die Kennung gilt über alle Kurse hinweg. Beide Textfelder beginnen mit
einem Großbuchstaben (A–Z) oder einer Ziffer (0–9). Danach sind auch
Bindestriche erlaubt, insgesamt höchstens 32 Zeichen. Die Anzahl ist eine
ganze Zahl von 1 bis 20. Abgelehnte Anfragen speichern keine Buchung.

| Status | Bedeutung |
| --- | --- |
| 201 / 200 | Neu gebucht / identische Buchung erneut bestätigt |
| 400 | Ungültiges JSON, falsche Felder oder ungültige Werte |
| 404 | Kurs oder Pfad unbekannt |
| 409 | Zu wenige Plätze oder dieselbe Kennung mit anderen Daten |
| 413 / 415 | Mehr als 4096 Byte / falscher Medientyp |
| 503 | Datenbank länger als eine Sekunde belegt. Später mit derselben Kennung erneut versuchen. |

Dies ist ein lokales Lernprojekt ohne Anmeldung. Die API erwartet
`Content-Length` und unterstützt keine gestückelten Anfragen.
SQLite lässt hier immer nur einen Schreiber für die gesamte Datenbank zu.
Für die beiden Beispielkurse ist das überschaubar.

## Deine Erweiterung

Ergänze `GET /kurse?frei=1`. Buche im Test alle drei Plätze im Pastakurs.
Der neue Aufruf soll danach genau den Teekurs liefern. Prüfe zusätzlich,
dass `GET /kurse` weiterhin beide Kurse zeigt. Beginne mit dem Test und
ergänze dann die Auswahl in der Abfrage der SQL-Sicht.

## Herkunft und Tests

Die Ausgangsversion mit Code, Tests, Beispieldaten, Anleitung und
[GitHub Actions](.github/workflows/tests.yml) wurde mit KI erstellt.
Der Workflow prüft die Demo und die Integrationstests unter Python 3.12
und 3.13. Die Tests vergleichen auch die Demoausgabe mit dieser README.
