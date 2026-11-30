"""
PV-Anlage mit Batteriespeicher – Simulation & Dimensionierung
Technikerschule, Lernfeld LF10 (Python, Pandas, Streamlit)

Version 0.3
  - Standort per Postleitzahl, eigene Preise (Gesamtpreis PV, Speicher, Sonstiges)
    und eigene Einspeisevergütung
  - Sidebar mit allen Anlagen-, Speicher- und Kostenparametern
  - Lastprofil per CSV-Upload oder Last-Generator (Grundlast, Spitzen, E-Auto)
  - Simulation mit dem Rechenkern (../rechenkern/rechenkern.py):
    synthetisches Wetterjahr, stündlicher PV-Ertrag, 15-Minuten-Bilanz mit Batterie
  - Kennzahlen-Kacheln, Energiefluss Tag und Jahr, Amortisationsverlauf

Start im Terminal (im Ordner webapp):  streamlit run app.py

Alle Rechenannahmen stehen im Rechenkern (Kennzeichnung "ANNAHME") und in
rechenkern/ANNAHMEN.md. Die Standardwerte der Sidebar werden direkt aus dem
Rechenkern gelesen, damit App und Rechenkern immer dieselben Werte nutzen.
"""

import sys
from pathlib import Path

import pandas as pd
import streamlit as st

# Rechenkern liegt im Nachbarordner ../rechenkern
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "rechenkern"))
import rechenkern as rk  # noqa: E402

st.set_page_config(page_title="PV & Speicher Simulation", page_icon="☀️", layout="wide")

# Standardwerte aus dem Rechenkern
STD_ANLAGE, STD_SPEICHER, STD_KOSTEN, STD_ORT = rk.Anlage(), rk.Speicher(), rk.Kosten(), rk.Standort()


def zahl(wert, stellen=0):
    """Zahl im deutschen Format: 1.234,5"""
    text = f"{wert:,.{stellen}f}"
    return text.replace(",", "X").replace(".", ",").replace("X", ".")


# ---------------------------------------------------------------------------
# Gecachte Rechenschritte (Streamlit rechnet nur neu, wenn sich Eingaben ändern)
# ---------------------------------------------------------------------------
@st.cache_data
def csv_laden(datei_bytes: bytes):
    import io
    return rk.lastprofil_aus_csv(io.BytesIO(datei_bytes))


@st.cache_data
def last_generieren(grundlast, spitze, km, ladeleistung, ladebeginn):
    return rk.lastprofil_generieren(2025, grundlast, spitze, km, 18.0, ladeleistung, ladebeginn)


@st.cache_data
def simulieren(last, anlage, speicher, kosten, standort):
    return rk.simulation(last, anlage=anlage, speicher=speicher, kosten=kosten, standort=standort)


# ---------------------------------------------------------------------------
# Sidebar: Parameter
# ---------------------------------------------------------------------------
sb = st.sidebar
sb.title("⚙️ Parameter")

sb.header("Standort")
plz = sb.text_input("Postleitzahl", "34117", max_chars=5,
                    help="Aus der PLZ werden Breiten- und Längengrad und die Sonneneinstrahlung abgeleitet.")
plz_fehler = None
try:
    standort = rk.standort_aus_plz(plz)
    sb.caption(f"📍 {standort.name} · {zahl(standort.breitengrad, 1)}° N, {zahl(standort.laengengrad, 1)}° O · "
               f"Globalstrahlung ca. {zahl(sum(standort.globalstrahlung_monat))} kWh/m² im Jahr")
except rk.EingabeFehler as e:
    plz_fehler = str(e)
    standort = STD_ORT
    sb.error(plz_fehler, icon="🚫")

sb.header("PV-Anlage")
pv_kwp = sb.number_input("PV-Leistung (kWp)", 0.5, 100.0, float(STD_ANLAGE.leistung_kwp), 0.5)
azimut = sb.slider("Ausrichtung / Azimut (°)", -180, 180, int(STD_ANLAGE.azimut_grad), 5,
                   help="0° = Süd, -90° = Ost, +90° = West")
neigung = sb.slider("Neigung (°)", 0, 90, int(STD_ANLAGE.neigung_grad), 1)
temp_koeff = sb.number_input("Temperaturkoeffizient (%/K)", -1.0, 0.0,
                             float(STD_ANLAGE.temp_koeff_prozent_pro_k), 0.01,
                             help="Typisch für kristalline Module: -0,30 bis -0,45 %/K")

sb.header("Batteriespeicher")
speicher_kwh = sb.number_input("Speicherkapazität (kWh)", 0.0, 100.0,
                               float(STD_SPEICHER.kapazitaet_kwh), 0.5,
                               help="0 = Anlage ohne Speicher")
wirkungsgrad = sb.slider("Speicherwirkungsgrad (%)", 50, 100,
                         int(STD_SPEICHER.wirkungsgrad_prozent), 1,
                         help="Rundlauf-Wirkungsgrad (Laden + Entladen)")

sb.header("Preise")
strompreis_ct = sb.number_input("Strompreis (ct/kWh)", 1.0, 100.0,
                                float(STD_KOSTEN.strompreis_eur_kwh * 100), 0.5)
einspeisung_ct = sb.number_input("Einspeisevergütung (ct/kWh)", 0.0, 50.0,
                                 float(STD_KOSTEN.einspeiseverguetung_eur_kwh * 100), 0.01,
                                 help="Steht im Bescheid des Netzbetreibers. 7,70 ct/kWh = EEG-Satz für "
                                      "Teileinspeisung bis 10 kWp, Inbetriebnahme ab 1.8.2026")
preisart = sb.radio("Anschaffungspreis eingeben als", ["Gesamtpreis laut Angebot (€)", "Richtwert pro kWp / kWh"],
                    help="Gesamtpreis: Beträge aus dem eigenen Angebot. Richtwert: Preis wird aus der Größe berechnet.")
richt_pv = pv_kwp * STD_KOSTEN.invest_pv_eur_pro_kwp
richt_sp = speicher_kwh * STD_KOSTEN.invest_speicher_eur_pro_kwh
if preisart.startswith("Gesamtpreis"):
    preis_pv = sb.number_input("Preis PV-Anlage (€)", 0, 1_000_000,
                               int(STD_ANLAGE.leistung_kwp * STD_KOSTEN.invest_pv_eur_pro_kwp), 100,
                               help=f"Module, Wechselrichter, Montage. Richtwert für {zahl(pv_kwp, 1)} kWp: "
                                    f"{zahl(richt_pv)} €")
    preis_sp = sb.number_input("Preis Speicher (€)", 0, 500_000,
                               int(STD_SPEICHER.kapazitaet_kwh * STD_KOSTEN.invest_speicher_eur_pro_kwh), 100,
                               help=f"Richtwert für {zahl(speicher_kwh, 1)} kWh: {zahl(richt_sp)} €",
                               disabled=speicher_kwh == 0)
    if speicher_kwh == 0:
        preis_sp = 0
    invest_pv, invest_sp = STD_KOSTEN.invest_pv_eur_pro_kwp, STD_KOSTEN.invest_speicher_eur_pro_kwh
    sb.caption(f"Das sind {zahl(preis_pv / pv_kwp)} €/kWp"
               + (f" und {zahl(preis_sp / speicher_kwh)} €/kWh Speicher." if speicher_kwh > 0 else "."))
else:
    preis_pv = preis_sp = None
    invest_pv = sb.number_input("Preis PV (€/kWp)", 0, 5000, int(STD_KOSTEN.invest_pv_eur_pro_kwp), 50,
                                help="schlüsselfertig inkl. Montage, Marktmitte 2026")
    invest_sp = sb.number_input("Preis Speicher (€/kWh)", 0, 3000,
                                int(STD_KOSTEN.invest_speicher_eur_pro_kwh), 50, help="Marktmitte 2026")
sonstiges = sb.number_input("Sonstige Kosten (€)", 0, 100_000, int(STD_KOSTEN.sonstige_kosten_eur), 100,
                            help="Zum Beispiel Zählerschrank, Gerüst, Wallbox, Anmeldung")

with sb.expander("Weitere Kostenannahmen"):
    betrieb = st.number_input("Betriebskosten (% vom Invest pro Jahr)", 0.0, 10.0,
                              float(STD_KOSTEN.betriebskosten_prozent_pro_jahr), 0.1)
    steigerung = st.number_input("Strompreissteigerung (% pro Jahr)", -5.0, 10.0,
                                 float(STD_KOSTEN.strompreissteigerung_prozent), 0.5)
    dauer = st.number_input("Nutzungsdauer (Jahre)", 1, 40, int(STD_KOSTEN.nutzungsdauer_jahre), 1)
    zins = st.number_input("Kalkulationszins (%)", 0.0, 15.0, float(STD_KOSTEN.zinssatz_prozent), 0.5)

sb.header("Last-Generator")
grundlast = sb.slider("Grundlast (kW)", 0.0, 2.0, 0.15, 0.05)
spitzenlast = sb.slider("Spitzenlast (kW)", 0.0, 10.0, 1.5, 0.1,
                        help="Höhe der Abendspitze, morgens 60 % und mittags 80 % davon")
eauto_km = sb.slider("E-Auto Fahrleistung (km/Jahr)", 0, 40000, 0, 1000,
                     help="0 = kein E-Auto. Verbrauch 18 kWh/100 km")
eauto_kw = sb.select_slider("E-Auto Ladeleistung (kW)", [3.7, 7.4, 11.0, 22.0], 11.0)
eauto_start = sb.slider("E-Auto Ladebeginn (Uhr)", 0, 23, 18, 1,
                        help="18 Uhr = Laden nach der Arbeit, 12 Uhr = Laden mit Solarstrom")

anlage = rk.Anlage(leistung_kwp=pv_kwp, azimut_grad=azimut, neigung_grad=neigung,
                   temp_koeff_prozent_pro_k=temp_koeff)
speicher = rk.Speicher(kapazitaet_kwh=speicher_kwh, wirkungsgrad_prozent=wirkungsgrad)
kosten = rk.Kosten(strompreis_eur_kwh=strompreis_ct / 100,
                   einspeiseverguetung_eur_kwh=einspeisung_ct / 100,
                   invest_pv_eur_pro_kwp=invest_pv, invest_speicher_eur_pro_kwh=invest_sp,
                   preis_pv_gesamt_eur=preis_pv, preis_speicher_gesamt_eur=preis_sp,
                   sonstige_kosten_eur=sonstiges,
                   betriebskosten_prozent_pro_jahr=betrieb, nutzungsdauer_jahre=int(dauer),
                   zinssatz_prozent=zins, strompreissteigerung_prozent=steigerung)

# ---------------------------------------------------------------------------
# Hauptbereich: Lastprofil wählen
# ---------------------------------------------------------------------------
st.title("☀️ PV-Anlage mit Batteriespeicher")
st.caption(f"Simulation & Dimensionierung · Standort {standort.name} ({zahl(standort.breitengrad, 1)}° N, "
           f"{zahl(standort.laengengrad, 1)}° O) · synthetisches Wetterjahr")
if plz_fehler:
    st.warning(f"Postleitzahl ungültig, gerechnet wird mit dem Standardstandort {STD_ORT.name}. {plz_fehler}",
               icon="⚠️")

if speicher_kwh > 3 * pv_kwp:
    st.warning("Der Speicher ist sehr groß im Verhältnis zur PV-Leistung "
               "(Faustregel: etwa 1 kWh pro kWp).", icon="⚠️")

quelle = st.radio("Woher kommt das Lastprofil?",
                  ["CSV-Datei hochladen", "Last-Generator (Slider in der Sidebar)"], horizontal=True)

last = None
if quelle == "CSV-Datei hochladen":
    with st.expander("ℹ️ Welches Format muss die CSV haben?"):
        st.markdown("- Kopfzeile `zeitstempel;verbrauch_kwh`\n"
                    "- Trennzeichen Semikolon `;`, Dezimalkomma\n"
                    "- `zeitstempel` im Format JJJJ-MM-TT HH:MM (Beginn des Intervalls)\n"
                    "- `verbrauch_kwh` = Energie je 15 Minuten in kWh\n"
                    "- lückenlos im 15-Minuten-Raster, durchgehend MEZ ohne Sommerzeit")
        st.code("zeitstempel;verbrauch_kwh\n2025-01-01 00:00;0,0355\n2025-01-01 00:15;0,026",
                language="text")
    datei = st.file_uploader("Lastprofil als CSV hochladen", type=["csv"])
    if datei is None:
        st.info("Bitte eine CSV-Datei hochladen oder oben den Last-Generator wählen. "
                "Eine Beispieldatei liegt unter beispieldaten/verbrauch_2025_15min.csv.")
    else:
        try:
            last, warnungen = csv_laden(datei.getvalue())
            st.success(f"Datei **{datei.name}** eingelesen: {zahl(len(last))} Viertelstundenwerte.",
                       icon="✅")
            for w in warnungen:
                st.warning(w, icon="⚠️")
        except rk.EingabeFehler as e:
            st.error(f"**Die Datei kann nicht verwendet werden.** {e}", icon="🚫")
else:
    last = last_generieren(grundlast, spitzenlast, eauto_km, eauto_kw, eauto_start)
    st.success(f"Lastprofil aus dem Last-Generator erzeugt: {zahl(last.sum())} kWh im Jahr.",
               icon="✅")

if last is None:
    st.stop()

# ---------------------------------------------------------------------------
# Simulation
# ---------------------------------------------------------------------------
try:
    erg = simulieren(last, anlage, speicher, kosten, standort)
except rk.EingabeFehler as e:
    st.error(f"**Bitte Eingaben prüfen:** {e}", icon="🚫")
    st.stop()
for w in erg.warnungen:
    st.warning(w, icon="⚠️")

kz, wi, bilanz = erg.kennzahlen, erg.wirtschaft, erg.bilanz
if kz["jahresfaktor"] > 1.01:
    st.info(f"Die Daten umfassen weniger als ein Jahr. Jahreswerte sind mit Faktor "
            f"{zahl(kz['jahresfaktor'], 2)} hochgerechnet.")

# Kennzahlen-Kacheln
st.header("📊 Kennzahlen (pro Jahr)")
k = st.columns(4)
k[0].metric("Autarkiegrad", f"{zahl(kz['autarkiegrad_prozent'], 1)} %",
            help="Anteil des Verbrauchs, der nicht aus dem Netz kommt")
k[1].metric("Eigenverbrauchsquote", f"{zahl(kz['eigenverbrauchsquote_prozent'], 1)} %",
            help="Anteil des Solarstroms, der nicht eingespeist wird")
k[2].metric("Stromgestehungskosten", f"{zahl(wi['lcoe_eur_kwh'] * 100, 1)} ct/kWh",
            help=f"PV und Speicher zusammen. Nur PV: {zahl(wi['lcoe_nur_pv_eur_kwh'] * 100, 1)} ct/kWh")
amort = wi["amortisation_jahre"]
k[3].metric("Amortisation", "nicht erreicht" if pd.isna(amort) else f"{zahl(amort, 1)} Jahre",
            help="Statisch, mit Strompreissteigerung. Abgezinst: "
                 + ("nicht erreicht" if pd.isna(wi["amortisation_dynamisch_jahre"])
                    else f"{zahl(wi['amortisation_dynamisch_jahre'], 1)} Jahre"))

k = st.columns(4)
k[0].metric("PV-Ertrag", f"{zahl(kz['pv_kwh'])} kWh",
            help=f"{zahl(kz['spez_ertrag_kwh_kwp'])} kWh pro kWp")
k[1].metric("Verbrauch", f"{zahl(kz['last_kwh'])} kWh")
k[2].metric("Netzbezug", f"{zahl(kz['netzbezug_kwh'])} kWh")
k[3].metric("Einspeisung", f"{zahl(kz['einspeisung_kwh'])} kWh")

k = st.columns(4)
k[0].metric("Investition", f"{zahl(wi['invest_eur'])} €",
            help=f"PV {zahl(wi['invest_pv_eur'])} € · Speicher {zahl(wi['invest_speicher_eur'])} € · "
                 f"Sonstiges {zahl(wi['invest_sonstiges_eur'])} €")
k[1].metric("Ersparnis 1. Jahr", f"{zahl(wi['ersparnis_jahr1_eur'])} €")
k[2].metric("Speicher-Vollzyklen", f"{zahl(kz['vollzyklen'])}")
k[3].metric("Speicherverluste", f"{zahl(kz['verlust_speicher_kwh'])} kWh")

# ---------------------------------------------------------------------------
# Diagramme
# ---------------------------------------------------------------------------
st.header("⚡ Energiefluss")
tab_tag, tab_jahr, tab_geld, tab_daten = st.tabs(
    ["Tagesverlauf", "Jahresbilanz", "Amortisation", "Daten"])

with tab_tag:
    tage = pd.Series(bilanz.index.normalize().unique())
    standard_tag = tage[tage.dt.month == 6].iloc[0] if (tage.dt.month == 6).any() else tage.iloc[0]
    tag = st.date_input("Tag auswählen", standard_tag.date(),
                        min_value=tage.iloc[0].date(), max_value=tage.iloc[-1].date())
    tb = bilanz.loc[str(tag)]
    if tb.empty:
        st.warning("Für diesen Tag gibt es keine Daten.")
    else:
        leistung = (tb[["pv", "last", "laden", "entladen", "einspeisung", "netzbezug"]] * 4).rename(
            columns={"pv": "PV-Erzeugung", "last": "Verbrauch", "laden": "Batterie laden",
                     "entladen": "Batterie entladen", "einspeisung": "Einspeisung",
                     "netzbezug": "Netzbezug"})
        st.line_chart(leistung, y_label="Leistung (kW)")
        if speicher_kwh > 0:
            st.area_chart(tb["soc_prozent"].rename("Ladestand"), y_label="Ladestand Batterie (%)",
                          height=200)
        s = tb.sum()
        st.caption(f"Tagessumme: PV {zahl(s['pv'], 1)} kWh · Verbrauch {zahl(s['last'], 1)} kWh · "
                   f"Netzbezug {zahl(s['netzbezug'], 1)} kWh · Einspeisung {zahl(s['einspeisung'], 1)} kWh")

with tab_jahr:
    monat = bilanz[["pv", "last", "direktverbrauch", "entladen", "netzbezug", "einspeisung"]] \
        .resample("MS").sum()
    monat.index = monat.index.strftime("%m/%Y")
    st.subheader("Woher kommt der Strom?")
    st.bar_chart(monat[["direktverbrauch", "entladen", "netzbezug"]].rename(
        columns={"direktverbrauch": "PV direkt", "entladen": "aus Batterie",
                 "netzbezug": "aus dem Netz"}), y_label="kWh pro Monat")
    st.subheader("PV-Erzeugung und Verbrauch")
    st.bar_chart(monat[["pv", "last"]].rename(columns={"pv": "PV-Erzeugung", "last": "Verbrauch"}),
                 y_label="kWh pro Monat", stack=False)

with tab_geld:
    tabelle = wi["tabelle"]
    st.line_chart(tabelle[["kumuliert_eur", "kumuliert_abgezinst_eur"]].rename(
        columns={"kumuliert_eur": "kumuliert", "kumuliert_abgezinst_eur": "kumuliert, abgezinst"}),
        x_label="Jahr", y_label="Überschuss (€)")
    st.caption("Die Anlage hat sich amortisiert, sobald die Linie über 0 € steigt.")
    st.dataframe(tabelle.round(2))

with tab_daten:
    st.dataframe(bilanz.head(500))
    st.write(bilanz.describe())
    st.download_button("Ergebnis als CSV herunterladen",
                       bilanz.to_csv(sep=";", decimal=",").encode("utf-8-sig"),
                       file_name="simulation_15min.csv", mime="text/csv")
