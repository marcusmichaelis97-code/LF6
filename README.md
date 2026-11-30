# LF6 – PV-Anlage mit Batteriespeicher

Schulprojekt (Technikerschule): Streamlit-Web-App zur Simulation und Dimensionierung von PV-Anlagen mit Batteriespeicher.

## Aufbau
- `webapp/` – Streamlit-App (`streamlit run app.py`), siehe `webapp/README.md`
- `rechenkern/` – Simulation und Kennzahlen, Tests (`pytest`), Annahmen in `ANNAHMEN.md`
- `beispieldaten/` – CSV-Format und Beispiel-Lastprofil (15 min, 1 Jahr)

## Schnellstart
```
pip install -r webapp/requirements.txt
cd webapp
streamlit run app.py
```
