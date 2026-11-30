# Erzeugt ein synthetisches 15-Minuten-Lastprofil (4-Personen-Haushalt, 4000 kWh/Jahr)
import numpy as np, pandas as pd
rng = np.random.default_rng(42)
JAHR, ZIEL_KWH = 2025, 4000.0
idx = pd.date_range(f"{JAHR}-01-01 00:00", f"{JAHR}-12-31 23:45", freq="15min")
n = len(idx); h = idx.hour + idx.minute/60; doy = idx.dayofyear.values
feiertage = pd.to_datetime([f"{JAHR}-{d}" for d in ["01-01","04-18","04-21","05-01","05-29","06-09","10-03","12-25","12-26"]])
datum = idx.normalize()
typ = np.where(idx.dayofweek==6, 2, np.where(idx.dayofweek==5, 1, 0))
typ[datum.isin(feiertage)] = 2
# Tagesprofile in kW (Aktivitaet), Werktag / Samstag / Sonntag
def prof(h, wake, morning, noon, evening):
    g = lambda m,s,a: a*np.exp(-0.5*((h-m)/s)**2)
    return g(wake+0.7,0.8,morning) + g(12.5,1.2,noon) + g(19.0,1.8,evening) + g(14.5,3.5,0.08)*(noon>0.2)
akt = np.select([typ==0, typ==1, typ==2],
    [prof(h,6.3,0.45,0.15,0.75), prof(h,7.8,0.40,0.40,0.70), prof(h,8.3,0.40,0.55,0.65)])
# Saison: Winter mehr (Licht, laengere Abende)
saison = 1 + 0.22*np.cos(2*np.pi*(doy-15)/365)
licht = np.where((h>=16)|(h<7), 0.12*np.clip(np.cos(2*np.pi*(doy-355)/365),0,1)*((h>=16)&(h<23.5)), 0)
grund = 0.11 + 0.03*rng.standard_normal(n).clip(-2,2)            # Standby, Router etc.
kuehl = 0.045*(1+0.3*np.cos(2*np.pi*(doy-200)/365))*(rng.random(n)<0.45)  # Kompressortakt
leistung = grund + kuehl + (akt*saison + licht)*np.exp(0.35*rng.standard_normal(n))
# Grosse Einzelgeraete als Ereignisse (kW, Dauer in 15-min Slots, Startfenster, Haeufigkeit/Tag)
ger = [("Herd/Backofen",2.0,3,(11,13),0.55),("Herd abends",1.8,2,(17.5,19.5),0.6),
       ("Waschmaschine",1.9,2,(9,20),0.45),("Trockner",2.2,4,(10,21),0.2),
       ("Spuelmaschine",1.8,2,(19.5,22),0.6),("Wasserkocher",2.0,1,(6,22),1.2),("Staubsauger",1.2,2,(9,18),0.25)]
tage = pd.date_range(f"{JAHR}-01-01", periods=365, freq="D")
for name,kw,dauer,(a,b),f in ger:
    for t,tag in enumerate(tage):
        for _ in range(rng.poisson(f)):
            start = int((t*96) + rng.uniform(a,b)*4)
            leistung[start:start+dauer] += kw*rng.uniform(0.6,1.0)
kwh = leistung*0.25
kwh *= ZIEL_KWH/kwh.sum()
df = pd.DataFrame({"zeitstempel": idx.strftime("%Y-%m-%d %H:%M"), "verbrauch_kwh": kwh.round(4)})
df.to_csv("verbrauch_2025_15min.csv", sep=";", decimal=",", index=False)
s = pd.Series(kwh, idx)
print(n, round(s.sum(),1), "max kW", round(s.max()*4,2), "min kW", round(s.min()*4,3))
print((s.resample("MS").sum()).round(0).to_string())
print("Tagesprofil Werktag kW:", (s[typ==0].groupby(s[typ==0].index.hour).mean()*4).round(2).tolist())
