# PV & Batteriespeicher – Streamlit-App (Version 0.3)

## Starten
```
pip install -r requirements.txt
cd webapp
streamlit run app.py
```
Die App lädt den Rechenkern aus dem Nachbarordner `../rechenkern`. Zum Testen `../beispieldaten/verbrauch_2025_15min.csv` hochladen oder den Last-Generator wählen.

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
