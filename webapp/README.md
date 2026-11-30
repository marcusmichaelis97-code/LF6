# PV & Batteriespeicher – Streamlit-App (Version 0.2)

## Starten
```
pip install -r requirements.txt
cd webapp
streamlit run app.py
```
Die App lädt den Rechenkern aus dem Nachbarordner `../rechenkern`. Zum Testen `../beispieldaten/verbrauch_2025_15min.csv` hochladen oder den Last-Generator wählen.

## Was die App kann
- Sidebar: PV-Leistung, Azimut, Neigung, Temperaturkoeffizient, Speicherkapazität, Speicherwirkungsgrad, Strompreis, weitere Kostenannahmen (aufklappbar), Last-Generator (Grundlast, Spitzenlast, E-Auto km/Jahr, Ladeleistung, Ladebeginn)
- Lastprofil per CSV-Upload (Prüfung und Warnhinweise durch den Rechenkern) oder Last-Generator
- Simulation: synthetisches Wetterjahr für 51° N / 9,5° O, stündlicher PV-Ertrag, 15-Minuten-Energiebilanz mit Batterie und Verlusten
- Kennzahlen-Kacheln: Autarkiegrad, Eigenverbrauchsquote, Stromgestehungskosten, Amortisation, PV-Ertrag, Netzbezug, Einspeisung, Investition, Ersparnis, Vollzyklen, Speicherverluste
- Diagramme: Tagesverlauf mit Datumsauswahl und Batterie-Ladestand, Monatsbilanz, Amortisationsverlauf, Datentabelle mit CSV-Download

## Annahmen
Alle Standardwerte (Wetter, Kosten 2026, Verluste) kommen direkt aus dem Rechenkern, siehe `../rechenkern/ANNAHMEN.md`.
