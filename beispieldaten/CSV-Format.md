# CSV-Format für Verbrauchsdaten (PV- und Batterie-App)

## Format

| Eigenschaft | Festlegung |
|---|---|
| Trennzeichen | Semikolon `;` (wie im LF10-Skript für deutsches Excel) |
| Dezimalzeichen | Komma `,` |
| Kodierung | UTF-8 |
| Kopfzeile | `zeitstempel;verbrauch_kwh` |
| Spalte `zeitstempel` | `JJJJ-MM-TT HH:MM`, **Beginn** des 15-Minuten-Intervalls |
| Spalte `verbrauch_kwh` | Energie in kWh im jeweiligen Intervall (nicht Leistung in kW) |
| Raster | lückenlos alle 15 Minuten, 35.040 Zeilen (Nicht-Schaltjahr) bzw. 35.136 (Schaltjahr) |
| Zeitzone | durchgehend MEZ (UTC+1) **ohne** Sommerzeitumstellung, damit es keine doppelten oder fehlenden Stunden gibt |

Beispiel:

```
zeitstempel;verbrauch_kwh
2025-01-01 00:00;0,0355
2025-01-01 00:15;0,026
```

Umrechnung: Leistung in kW = `verbrauch_kwh * 4`.

## Einlesen mit Pandas

```python
df = pd.read_csv(datei, sep=";", decimal=",", parse_dates=["zeitstempel"], index_col="zeitstempel")
stuendlich = df["verbrauch_kwh"].resample("h").sum()   # kWh pro Stunde
```

Prüfungen für Warnhinweise in der App: Spaltennamen vorhanden, Werte numerisch und nicht negativ, keine doppelten Zeitstempel, 15-Minuten-Raster ohne Lücken.

## Beispieldatei `verbrauch_2025_15min.csv`

Synthetisches Lastprofil, erzeugt mit `erzeuge_beispiel.py` (Zufalls-Seed 42, also reproduzierbar).

**Annahmen (bitte prüfen):**
- Haushalt mit 4 Personen, Einfamilienhaus, **4.000 kWh/Jahr**, ohne Wärmepumpe und ohne E-Auto (das E-Auto kommt laut Anforderungen über den Slider im Last-Generator dazu).
- Jahr 2025, bundesweite Feiertage werden wie Sonntage behandelt.
- Werktag: Morgenspitze ca. 6:30 bis 8 Uhr, Mittag, Hauptspitze 18 bis 20 Uhr. Wochenende: später aufstehen, mehr Mittagsverbrauch.
- Winter rund 35 % mehr Verbrauch als Sommer (Licht, längere Abende).
- Grundlast rund 110 W (Standby, Router) plus Kühlschrank-Takt.
- Zufällige Geräteeinsätze (Herd, Waschmaschine, Trockner, Spülmaschine, Wasserkocher, Staubsauger) erzeugen realistische Spitzen bis gut 5 kW.

**Kennwerte der Datei:** 35.040 Zeilen, Summe 4.000,0 kWh, Monatswerte von 281 kWh (Juni) bis 389 kWh (Dez./Jan.), Leistung zwischen 0,05 und 5,4 kW.
