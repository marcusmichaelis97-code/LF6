# Rechenkern PV + Batterie: Annahmen und Aufbau

Dateien: `rechenkern.py` (der Kern) und `test_rechenkern.py` (34 Tests, `python -m pytest -q`).
Nur NumPy und Pandas, kein Streamlit. Die App ruft `simulation()` oder die Einzelschritte auf.
Fehleingaben lösen `EingabeFehler` mit deutscher Meldung aus (für `st.error`), Kleinigkeiten in der CSV kommen als Warnungsliste zurück (für `st.warning`).

## Rechenweg

1. **Wetter** (`wetter_synthetisch`): Sonnenstand nach Spencer, Klarhimmel-Modell nach Haurwitz, je Monat auf mittlere Globalstrahlung skaliert, zufällige Tagesfaktoren (Seed 1) für sonnige und trübe Tage. Temperatur: Monatsmittel plus Tagesgang ±5 K.
2. **PV stündlich** (`pv_ertrag_stuendlich`): Aufteilung in direkt und diffus nach Erbs, Umrechnung auf die Modulebene isotrop (Liu-Jordan) mit Bodenreflexion. Zelltemperatur mit NOCT-Modell, Leistung mit Temperaturkoeffizient, dann Systemverluste.
3. **15 Minuten** (`auf_viertelstunden`): Stundenenergie wird auf vier Viertelstunden verteilt.
4. **Last**: `lastprofil_aus_csv` (Format laut `beispieldaten/CSV-Format.md`) oder `lastprofil_generieren` (Grundlast, Spitzen). Das E-Auto kommt immer mit `e_auto_last` dazu.
5. **Energiebilanz** (`energiebilanz`): chronologisch je Viertelstunde. PV deckt zuerst die Last, Überschuss lädt die Batterie, Rest wird eingespeist. Bei Bedarf entlädt erst die Batterie, dann Netzbezug.
6. **Kennzahlen**: Autarkiegrad = (Last − Netzbezug) / Last. Eigenverbrauchsquote = (PV − Einspeisung) / PV.
7. **Wirtschaftlichkeit** (`wirtschaftlichkeit` für eine Anlage, `_wirtschaft_vektor` für viele, beide mit derselben Formel): LCOE = (Invest + abgezinste Betriebskosten) / abgezinste PV-Erzeugung. Amortisation statisch und abgezinst, aus jährlicher Ersparnis (vermiedener Netzbezug × Strompreis + Einspeisung × Vergütung − Betriebskosten).

8. **Optimierung** (`optimieren`, `vorschlag_waehlen`, `beratung`): Rastersuche über PV-Leistung (Standard 1–20 kWp) und Speichergröße (0–15 kWh). Die PV-Erzeugung wird einmal für 1 kWp gerechnet und skaliert. Die 15-Minuten-Bilanz läuft für alle Kombinationen gleichzeitig: Jeder Zeitschritt rechnet alle Speicher als NumPy-Vektor; Kombinationen ohne Speicher brauchen gar keine Schleife, und nachts entfällt das Laden. 480 Kombinationen dauern so etwa 0,3 Sekunden statt 6 Sekunden, mit identischen Ergebnissen (Test gegen die Einzelrechnung).

9. **Kosten-Nutzen-Grenze** (`grenznutzen`, `optimum_grenze`): zusätzlicher Gewinn je weiterer kWp bzw. kWh, die andere Größe bleibt fest. Wird er negativ, ist das Optimum überschritten.
10. **E-Auto** (`e_auto_last`, `e_auto_raster`, `e_auto_auswahl`): Ladelast wird zum Verbrauch addiert (auch zur CSV). `e_auto_raster` rechnet alle Fahrleistungen von 0 bis 30.000 km in einem Durchlauf, `e_auto_auswahl` wählt je Fahrleistung die beste Anlage.

11. **Ausrichtung** (`ertrag_nach_ausrichtung`): spezifischer Jahresertrag für Azimut −180° bis 180° (15°-Schritte) und Neigung 0° bis 90° (10°-Schritte), in Prozent vom Bestwert am Standort. Das isotrope Himmelsmodell unterschätzt die Verluste nach Norden etwas (Nordseite 30° ≈ 74 %, PVGIS zeigt eher 60 bis 65 %).

## Annahmen (bitte prüfen, im Code mit `ANNAHME` markiert)

| Thema | Annahme | Standardwert |
|---|---|---|
| Wetterdaten | Keine Messdaten, synthetisches Wetterjahr | Standort 51° N, 9,5° O (Mitte Deutschlands) |
| Standort per PLZ | `standort_aus_plz()`: erste zwei Ziffern (Leitregion) → Koordinaten der größten Stadt der Region | z. B. 34117 → Raum Kassel |
| Strahlung je Standort | Monatswerte von Kassel, −3 % je Breitengrad nach Norden, +0,5 % je Längengrad nach Osten | Kiel ≈ 935, Berlin ≈ 1.010, München ≈ 1.135 kWh/m² |
| Globalstrahlung | Monatssummen grob nach DWD | 1.035 kWh/m² im Jahr |
| Temperatur | Monatsmittel plus Tagesgang | ±5 K, Maximum 15 Uhr |
| Zeit | MEZ ohne Sommerzeit, Zeitstempel = Intervallbeginn | wie CSV-Format |
| Azimut | 0° = Süd, −90° = Ost, +90° = West | 0° |
| Modul | NOCT 45 °C, Temperaturkoeffizient | −0,35 %/K |
| Systemverluste | Wechselrichter, Kabel, Verschmutzung pauschal | 14 % |
| Albedo | Wiese | 0,2 |
| PV in 15 min | Leistung innerhalb der Stunde konstant | |
| Speicherwirkungsgrad | Eingabe = Rundlauf, je Wurzel auf Laden und Entladen | 90 % (→ 94,9 % je Richtung) |
| Speicherleistung | 0,5 C (z. B. 5 kW bei 10 kWh) | einstellbar |
| Ladestand | Minimum 10 %, Start leer, keine Selbstentladung, keine Alterung | |
| Batterie-Strategie | lädt nur aus PV, nie aus dem Netz | |
| Hochrechnung | kürzere Daten linear auf 1 Jahr | |
| Strompreis | Ø Haushalt 2026 laut BDEW-Strompreisanalyse Aug. 2026 | 0,37 €/kWh, +2 % pro Jahr |
| Einspeisevergütung | EEG Teileinspeisung bis 10 kWp, Inbetriebnahme ab 1.8.2026 (Bundesnetzagentur), konstant 20 Jahre | 7,70 ct/kWh |
| Investition | Marktmitte 2026: PV 1.000–1.600 €/kWp, Speicher 300–500 €/kWh (brutto, installiert) | 1.300 €/kWp, 400 €/kWh |
| Eigene Preise | `Kosten.invest_pv_eur_pro_kwp`, `invest_speicher_eur_pro_kwh` ersetzen die Richtwerte, `sonstige_kosten_eur` kommt dazu (zählt zur Investition und zu den Betriebskosten) | Richtwerte, 0 € |
| Betriebskosten | vom Invest | 1,5 % pro Jahr |
| Nutzungsdauer, Zins | kein Batterietausch | 20 Jahre, 3 % |
| Degradation | | 0,5 % pro Jahr |
| Preise bei anderer Größe | Die App rechnet ein Angebot linear in €/kWp bzw. €/kWh um, sonstige Kosten bleiben fest | |
| Ziel „Wirtschaftlich“ | größter Kapitalwert (abgezinste Ersparnis minus Invest) | |
| Ziel „Ausgewogen“ | höchste Autarkie mit mindestens 80 % des größten Kapitalwerts | |
| Ziel „Unabhängig“ | höchste Autarkie mit Kapitalwert ≥ 0 | |
| Kein Ziel „schnellste Amortisation“ | führt immer zur kleinsten Anlage, daher nicht angeboten | |
| Beratung | Regeln: Nutzen des Speichers, Faustregel 1 kWh Speicher je 1.000 kWh Verbrauch, Obergrenze erreicht, Eigenverbrauch < 30 % | |
| E-Auto zur CSV | Die CSV enthält noch kein E-Auto, die Ladelast wird addiert. Keine Ladeverluste, kein Überschussladen | 18 kWh/100 km |
| Last-Generator | Spitzen 7, 12, 19 Uhr (60/80/100 %), Winter +15 %; E-Auto (`e_auto_last`) lädt täglich ab Ladebeginn mit voller Leistung | Grundlast 0,15 kW, Spitze 1,5 kW, 18 kWh/100 km, 11 kW ab 18 Uhr |

## Ergebnis mit der Beispiel-CSV (4.000 kWh, 10 kWp Süd 30°)

| Speicher | Autarkie | Eigenverbrauch | Vollzyklen | LCOE | Amortisation | Kapitalwert |
|---|---|---|---|---|---|---|
| 0 kWh | 41 % | 18 % | 0 | 12,0 ct/kWh | 12,5 Jahre | 2.849 € |
| 5 kWh | 72 % | 33 % | 247 | 13,8 ct/kWh | 10,7 Jahre | 6.642 € |
| 10 kWh | 80 % | 36 % | 156 | 15,7 ct/kWh | 11,5 Jahre | 5.813 € |

Spezifischer Ertrag 929 kWh/kWp (Ost oder West je rund 820). Rechenzeit für ein Jahr unter 0,1 s.

## Quellen für die Marktwerte 2026 (Stand Nov. 2026)

- Einspeisevergütung: [ADAC, Einspeisevergütung 2026](https://www.adac.de/rund-ums-haus/energie/spartipps/einspeiseverguetung-pv-anlagen), Werte der Bundesnetzagentur
- Strompreis: [cleanthinking.de](https://www.cleanthinking.de/strompreis-zusammensetzung/) nach BDEW-Strompreisanalyse Aug. 2026 (Neukundentarife; Bestandsverträge eher um 40 ct/kWh)
- PV- und Speicherpreise: [home&smart, Preisentwicklung Photovoltaik 2026](https://www.homeandsmart.de/preisentwicklung-photovoltaik-2026-990892) (Ratgeberwerte, keine Primärquelle)
