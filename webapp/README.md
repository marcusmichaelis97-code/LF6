# PV & Batteriespeicher – Streamlit-App (Version 0.6)

## Starten
```
pip install -r requirements.txt
cd webapp
streamlit run app.py
```
Die App lädt den Rechenkern aus dem Nachbarordner `../rechenkern`. Zum Testen `../beispieldaten/verbrauch_2025_15min.csv` hochladen oder den Last-Generator wählen.

## Ablauf in drei Schritten
1. **Eingaben** in Reitern: Standort & Verbrauch (PLZ, CSV oder Last-Generator), Dach & Module (Ausrichtung, Neigung, maximale kWp, Standard 30 kWp; Ertragskarte zeigt den Ertrag jeder Ausrichtung in % vom Bestwert), Speicher (größte sinnvolle Größe, Wirkungsgrad), Preise (Strompreis, Einspeisevergütung, Angebot oder Richtwert, sonstige Kosten)
2. **Vorschlag**: Die App rechnet alle Kombinationen aus PV-Leistung und Speichergröße durch und schlägt je nach Ziel (wirtschaftlich, ausgewogen, unabhängig) die beste vor, mit Beratungshinweisen und Diagrammen. Ein Balkendiagramm zeigt, ab welcher kWp bzw. kWh sich jede weitere Einheit nicht mehr lohnt; ein E-Auto-Vergleich zeigt die beste Anlage für 0 bis 30.000 km (Laden abends und mittags)
3. **Feinanpassung**: Slider in der Sidebar (kWp, Speicher, Ausrichtung, Neigung, Strompreis, E-Auto km und Ladebeginn); die Kacheln zeigen die Abweichung zum Vorschlag, ein Hinweis meldet, wenn das Kosten-Nutzen-Optimum überschritten ist

## Was die App kann
- Standort per Postleitzahl (Koordinaten und Sonneneinstrahlung der Region)
- Preise selbst eingeben: Strompreis, Einspeisevergütung, Gesamtpreis PV-Anlage und Speicher laut Angebot (oder Richtwert pro kWp/kWh), sonstige Kosten
- Sidebar: PV-Leistung, Azimut, Neigung, Temperaturkoeffizient, Speicherkapazität, Speicherwirkungsgrad, Strompreis, weitere Kostenannahmen (aufklappbar), Last-Generator (Grundlast, Spitzenlast, E-Auto km/Jahr, Ladeleistung, Ladebeginn)
- Lastprofil per CSV-Upload (Prüfung und Warnhinweise durch den Rechenkern) oder Last-Generator
- Simulation: synthetisches Wetterjahr für den Standort der eingegebenen PLZ, stündlicher PV-Ertrag, 15-Minuten-Energiebilanz mit Batterie und Verlusten
- Kennzahlen-Kacheln: Autarkiegrad, Eigenverbrauchsquote, Stromgestehungskosten, Amortisation, PV-Ertrag, Netzbezug, Einspeisung, Investition, Ersparnis, Vollzyklen, Speicherverluste
- Diagramme: Tagesverlauf mit Datumsauswahl und Batterie-Ladestand, Monatsbilanz, Amortisationsverlauf, Datentabelle mit CSV-Download

## Annahmen
Alle Standardwerte (Wetter, Kosten 2026, Verluste) kommen direkt aus dem Rechenkern, siehe `../rechenkern/ANNAHMEN.md`.
