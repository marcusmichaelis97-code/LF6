"""Beispiel: Simulation mit der Beispiel-CSV. Start: python beispiel.py"""
from pathlib import Path
import rechenkern as rk

csv = Path(__file__).resolve().parent.parent / "beispieldaten" / "verbrauch_2025_15min.csv"
last, warnungen = rk.lastprofil_aus_csv(csv)
for w in warnungen:
    print("Warnung:", w)

e = rk.simulation(last,
                  anlage=rk.Anlage(leistung_kwp=10, azimut_grad=0, neigung_grad=30),
                  speicher=rk.Speicher(kapazitaet_kwh=10, wirkungsgrad_prozent=90),
                  kosten=rk.Kosten(strompreis_eur_kwh=0.37))
k, wi = e.kennzahlen, e.wirtschaft
print(f"PV-Ertrag:            {k['pv_kwh']:8.0f} kWh  ({k['spez_ertrag_kwh_kwp']:.0f} kWh/kWp)")
print(f"Verbrauch:            {k['last_kwh']:8.0f} kWh")
print(f"Netzbezug:            {k['netzbezug_kwh']:8.0f} kWh")
print(f"Einspeisung:          {k['einspeisung_kwh']:8.0f} kWh")
print(f"Speicherverluste:     {k['verlust_speicher_kwh']:8.0f} kWh  ({k['vollzyklen']:.0f} Vollzyklen)")
print(f"Autarkiegrad:         {k['autarkiegrad_prozent']:8.1f} %")
print(f"Eigenverbrauchsquote: {k['eigenverbrauchsquote_prozent']:8.1f} %")
print(f"Investition:          {wi['invest_eur']:8.0f} €")
print(f"Stromgestehungskosten:{wi['lcoe_eur_kwh']*100:8.1f} ct/kWh (nur PV: {wi['lcoe_nur_pv_eur_kwh']*100:.1f} ct/kWh)")
print(f"Ersparnis im 1. Jahr: {wi['ersparnis_jahr1_eur']:8.0f} €")
print(f"Amortisation:         {wi['amortisation_jahre']:8.1f} Jahre (abgezinst {wi['amortisation_dynamisch_jahre']:.1f})")
