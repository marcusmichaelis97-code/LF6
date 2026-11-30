"""
PV-Anlage mit Batteriespeicher – Simulation, Beratung & Dimensionierung
Technikerschule, Lernfeld LF10 (Python, Pandas, Streamlit)

Version 0.5 – geführter Ablauf in drei Schritten, Kosten-Nutzen-Grenzen, E-Auto-Vergleich
  1. Eingaben in Reitern: Standort & Verbrauch, Dach & Module, Speicher, Preise
  2. Vorschlag: die App rechnet viele Kombinationen aus PV-Leistung und Speichergröße
     durch, schlägt die beste nach dem gewählten Ziel vor und gibt Beratungshinweise
  3. Feinanpassung: mit Slidern in der Sidebar verändern und mit dem Vorschlag vergleichen

Start im Terminal (im Ordner webapp):  streamlit run app.py

Alle Rechenannahmen stehen im Rechenkern (Kennzeichnung "ANNAHME") und in
rechenkern/ANNAHMEN.md. Die Standardwerte werden direkt aus dem Rechenkern gelesen.
"""

import io
import math
import sys
from dataclasses import replace
from pathlib import Path

import altair as alt
import numpy as np
import pandas as pd
import streamlit as st

# Rechenkern liegt im Nachbarordner ../rechenkern
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "rechenkern"))
import rechenkern as rk  # noqa: E402

st.set_page_config(page_title="PV & Speicher Beratung", page_icon="☀️", layout="wide")

STD_ANLAGE, STD_SPEICHER, STD_KOSTEN, STD_ORT = rk.Anlage(), rk.Speicher(), rk.Kosten(), rk.Standort()
ss = st.session_state

# Eingaben über die Schritte hinweg behalten: Streamlit löscht den Wert eines Widgets,
# sobald es nicht mehr angezeigt wird. Durch erneutes Zuweisen bleibt er erhalten.
for _k in list(ss.keys()):
    if _k.startswith(("e_", "f_")):
        ss[_k] = ss[_k]
ss.setdefault("schritt", 1)


def std(key, wert):
    """Startwert für ein Widget mit key setzen (nur beim ersten Aufruf)."""
    ss.setdefault(key, wert)
    return key


def zahl(wert, stellen=0):
    """Zahl im deutschen Format: 1.234,5"""
    text = f"{wert:,.{stellen}f}"
    return text.replace(",", "X").replace(".", ",").replace("X", ".")


def gehe_zu(schritt):
    ss.schritt = schritt


# ---------------------------------------------------------------------------
# Gecachte Rechenschritte (Streamlit rechnet nur neu, wenn sich Eingaben ändern)
# ---------------------------------------------------------------------------
@st.cache_data(max_entries=3)
def csv_laden(datei_bytes: bytes):
    return rk.lastprofil_aus_csv(io.BytesIO(datei_bytes))


@st.cache_data(max_entries=10)
def last_generieren(grundlast, spitze, km, ladeleistung, ladebeginn):
    return rk.lastprofil_generieren(2025, grundlast, spitze, km, 18.0, ladeleistung, ladebeginn)


@st.cache_data(max_entries=20)
def simulieren(last, anlage, speicher, kosten, standort):
    return rk.simulation(last, anlage=anlage, speicher=speicher, kosten=kosten, standort=standort)


def raster(kwp_max, speicher_max):
    """Suchraster für die Optimierung: bis 30 Schritte PV, bis 16 Schritte Speicher."""
    kwp_schritt = max(1, math.ceil(kwp_max / 30))
    kwp_werte = list(range(kwp_schritt, int(kwp_max) + 1, kwp_schritt))
    if kwp_werte[-1] != kwp_max:
        kwp_werte.append(kwp_max)
    sp_schritt = max(1, math.ceil(speicher_max / 15))
    sp_werte = list(range(0, int(speicher_max) + 1, sp_schritt)) if speicher_max > 0 else [0]
    return kwp_werte, sp_werte


# max_entries begrenzt den Arbeitsspeicher: jede Bilanz ist rund 3 MB groß
@st.cache_data(show_spinner="Rechne alle Kombinationen aus PV-Leistung und Speichergröße durch …", max_entries=5)
def optimierung(last, anlage, speicher, kosten, standort, kwp_max, speicher_max):
    return rk.optimieren(last, anlage, speicher, kosten, standort, *raster(kwp_max, speicher_max))


@st.cache_data(max_entries=10)
def mit_e_auto(basis, km, ladekw, ladestart):
    return basis + rk.e_auto_last(basis.index, km, 18.0, ladekw, ladestart)


@st.cache_data(show_spinner="Rechne die optimale Anlage für verschiedene Fahrleistungen …", max_entries=5)
def e_auto_raster(basis, anlage, speicher, kosten, standort, kwp_max, speicher_max, ladekw, ladestart):
    # dasselbe Raster wie der Vorschlag, damit die Ergebnisse direkt vergleichbar sind.
    # Ohne Ziel gecacht: ein Wechsel des Ziels wählt nur neu aus und rechnet nicht neu.
    return rk.e_auto_raster(basis, [0, 5000, 10000, 15000, 20000, 30000], anlage, speicher, kosten,
                            standort, *raster(kwp_max, speicher_max), 18.0, ladekw, ladestart)


@st.cache_data(max_entries=50)
def grenzen_aktuell(last, anlage, speicher, kosten, standort, kwp_max, speicher_max):
    """Kosten-Nutzen-Grenze entlang einer Achse, die andere Größe bleibt wie eingestellt."""
    kwp_werte = sorted({*np.arange(1, kwp_max + 0.01, 1.0), anlage.leistung_kwp})
    sp_werte = sorted({*np.arange(0, speicher_max + 0.01, 1.0), speicher.kapazitaet_kwh})
    # beide Achsen in einem Durchlauf durch das Jahr
    tab = rk.bewerten(last, anlage, speicher, kosten, standort,
                      kwp_werte + [anlage.leistung_kwp] * len(sp_werte),
                      [speicher.kapazitaet_kwh] * len(kwp_werte) + sp_werte)
    t_kwp = tab.iloc[:len(kwp_werte)]
    t_sp = tab.iloc[len(kwp_werte):]
    return (rk.optimum_grenze(t_kwp, "kwp", speicher.kapazitaet_kwh),
            rk.optimum_grenze(t_sp, "speicher_kwh", anlage.leistung_kwp))


@st.cache_data(show_spinner=False, max_entries=10)
def ertragskarte(standort, temp_koeff):
    return rk.ertrag_nach_ausrichtung(standort, rk.Anlage(temp_koeff_prozent_pro_k=temp_koeff))


def ausrichtung_bewerten(karte, azimut, neigung):
    """Anteil am Bestwert für die eingestellte Ausrichtung (lineare Interpolation im Raster)."""
    tab = karte.pivot(index="neigung_grad", columns="azimut_grad", values="anteil_prozent")
    ertrag = karte.pivot(index="neigung_grad", columns="azimut_grad", values="spez_ertrag_kwh_kwp")
    def interp(t):
        je_neigung = np.array([np.interp(azimut, t.columns, zeile) for zeile in t.to_numpy()])
        return float(np.interp(neigung, t.index, je_neigung))
    return interp(tab), interp(ertrag)


def ausrichtung_text(anteil):
    if anteil >= 97:
        return "sehr gut"
    if anteil >= 90:
        return "gut"
    if anteil >= 80:
        return "mittel"
    return "ungünstig"


def ertragskarte_diagramm(karte, azimut, neigung):
    """Wärmebild: Ertrag in % vom Bestwert je Azimut und Neigung, Kreuz = eigene Ausrichtung."""
    d = karte.copy()
    d["Richtung"] = d["azimut_grad"].map(rk.himmelsrichtung)
    basis = alt.Chart(d).encode(
        x=alt.X("azimut_grad:O", title="Ausrichtung (Azimut in °, 0 = Süd, -90 = Ost, +90 = West)",
                axis=alt.Axis(labelAngle=0, values=[-180, -135, -90, -45, 0, 45, 90, 135, 180],
                              labelExpr="datum.value == 0 ? 'Süd 0' : datum.value == -90 ? 'Ost -90' : "
                                        "datum.value == 90 ? 'West 90' : abs(datum.value) == 180 ? 'Nord' : "
                                        "datum.value == -45 ? 'SO' : datum.value == 45 ? 'SW' : "
                                        "datum.value == -135 ? 'NO' : 'NW'")),
        y=alt.Y("neigung_grad:O", title="Neigung (°)", sort="descending"))
    kacheln = basis.mark_rect().encode(
        color=alt.Color("anteil_prozent:Q", title="% vom Bestwert",
                        scale=alt.Scale(domain=[40, 70, 85, 95, 100],
                                        range=["#d64545", "#f08c3a", "#f2c94c", "#9bd17a", "#2e9e5b"])),
        tooltip=[alt.Tooltip("Richtung:N"), alt.Tooltip("azimut_grad:Q", title="Azimut (°)"),
                 alt.Tooltip("neigung_grad:Q", title="Neigung (°)"),
                 alt.Tooltip("spez_ertrag_kwh_kwp:Q", title="Ertrag (kWh/kWp)", format=".0f"),
                 alt.Tooltip("anteil_prozent:Q", title="% vom Bestwert", format=".0f")])
    zahlen = basis.mark_text(fontSize=9).encode(
        text=alt.Text("anteil_prozent:Q", format=".0f"),
        color=alt.value("#1f1f1f"))
    # eigene Ausrichtung auf das nächste Rasterfeld setzen
    az = karte["azimut_grad"].unique()
    ng = karte["neigung_grad"].unique()
    eigen = pd.DataFrame({"azimut_grad": [az[np.abs(az - azimut).argmin()]],
                          "neigung_grad": [ng[np.abs(ng - neigung).argmin()]]})
    markierung = alt.Chart(eigen).mark_rect(fill=None, stroke="#000", strokeWidth=3).encode(
        x="azimut_grad:O", y="neigung_grad:O")
    return (kacheln + zahlen + markierung).properties(height=340)


# ---------------------------------------------------------------------------
# Diagramme: feste Ansicht ohne Verschieben und Scroll-Zoom (Altair ohne .interactive()).
# Zum Vergrößern gibt es dort, wo es sinnvoll ist, einen Bereichs-Slider.
# ---------------------------------------------------------------------------
# Feste Farben, damit dieselbe Größe in jedem Diagramm gleich aussieht
FARBEN = {"PV-Erzeugung": "#f2a900", "PV direkt": "#f2a900", "Verbrauch": "#34495e",
          "Batterie laden": "#2e9e5b", "Batterie entladen": "#7fcf9b", "aus Batterie": "#2e9e5b",
          "Einspeisung": "#3a7bd5", "Netzbezug": "#d64545", "aus dem Netz": "#d64545"}


def _farbe(spalten):
    """Farbskala: bekannte Reihen fest, sonst Streamlit-Standard."""
    spalten = list(spalten)
    if all(s in FARBEN for s in spalten):
        return alt.Scale(domain=spalten, range=[FARBEN[s] for s in spalten])
    return alt.Scale(domain=spalten)


def _lang(df_breit, x_name):
    d = df_breit.copy()
    d.index.name = x_name
    return d.reset_index().melt(id_vars=x_name, var_name="Reihe", value_name="Wert")


def linien(df_breit, x_titel, y_titel, x_typ="Q", x_format=None, hoehe=300, punkte=False):
    """Liniendiagramm aus einer breiten Tabelle (Index = x, Spalten = Reihen)."""
    d = _lang(df_breit, "x")
    achse = alt.Axis(format=x_format, labelAngle=0) if x_format else alt.Axis(labelAngle=0)
    tt_x = alt.Tooltip("x:T", title=x_titel, format=x_format) if x_typ == "T" else alt.Tooltip("x:Q", title=x_titel)
    return alt.Chart(d).mark_line(point=punkte).encode(
        x=alt.X(f"x:{x_typ}", title=x_titel, axis=achse),
        y=alt.Y("Wert:Q", title=y_titel),
        color=alt.Color("Reihe:N", title=None, scale=_farbe(df_breit.columns), legend=alt.Legend(orient="bottom")),
        tooltip=[tt_x, alt.Tooltip("Reihe:N", title="Reihe"), alt.Tooltip("Wert:Q", title=y_titel, format=",.1f")],
    ).properties(height=hoehe)


def balken(df_breit, x_titel, y_titel, gestapelt=True, hoehe=300):
    """Balkendiagramm (Index = Kategorie, z. B. Monat), gestapelt oder nebeneinander."""
    d = _lang(df_breit, "x")
    d["Reihenfolge"] = d["Reihe"].map({s: i for i, s in enumerate(df_breit.columns)})
    kodierung = dict(
        x=alt.X("x:O", title=x_titel, sort=list(df_breit.index), axis=alt.Axis(labelAngle=0)),
        y=alt.Y("Wert:Q", title=y_titel, stack="zero" if gestapelt else None),
        color=alt.Color("Reihe:N", title=None, scale=_farbe(df_breit.columns), legend=alt.Legend(orient="bottom")),
        order=alt.Order("Reihenfolge:Q"),
        tooltip=[alt.Tooltip("x:O", title=x_titel), alt.Tooltip("Reihe:N", title="Reihe"),
                 alt.Tooltip("Wert:Q", title=y_titel, format=",.0f")])
    if not gestapelt:
        kodierung["xOffset"] = alt.XOffset("Reihe:N", sort=list(df_breit.columns))
    return alt.Chart(d).mark_bar().encode(**kodierung).properties(height=hoehe)


def grenz_diagramm(g, achse, titel_x, einheit, markierung):
    """Balken: zusätzlicher Gewinn je weiterer Einheit. Grün lohnt sich, rot nicht mehr."""
    d = g.dropna(subset=["zusatzgewinn_pro_einheit_eur"]).copy()
    d["Bewertung"] = np.where(d["zusatzgewinn_pro_einheit_eur"] >= 0, "lohnt sich", "lohnt sich nicht mehr")
    basis = alt.Chart(d).encode(x=alt.X(f"{achse}:Q", title=titel_x))
    balken = basis.mark_bar(size=14).encode(
        y=alt.Y("zusatzgewinn_pro_einheit_eur:Q", title=f"Zusatzgewinn pro {einheit} (€)"),
        color=alt.Color("Bewertung:N", scale=alt.Scale(domain=["lohnt sich", "lohnt sich nicht mehr"],
                                                         range=["#2e9e5b", "#d64545"]),
                        legend=alt.Legend(title=None, orient="bottom")),
        tooltip=[alt.Tooltip(f"{achse}:Q", title=titel_x),
                 alt.Tooltip("zusatzgewinn_pro_einheit_eur:Q", title="Zusatzgewinn (€)", format=",.0f"),
                 alt.Tooltip("autarkiegrad_prozent:Q", title="Autarkie (%)", format=".1f")])
    linie = alt.Chart(pd.DataFrame({"x": [markierung]})).mark_rule(strokeDash=[6, 4], color="#888").encode(x="x:Q")
    return (balken + linie).properties(height=260)


# ---------------------------------------------------------------------------
# Eingaben aus Schritt 1 einsammeln und prüfen
# ---------------------------------------------------------------------------
def eingaben_lesen():
    """Baut aus den gespeicherten Eingaben die Objekte für den Rechenkern.
    Wirft rk.EingabeFehler mit einer verständlichen Meldung."""
    standort = rk.standort_aus_plz(ss.e_plz)

    if ss.e_quelle == "CSV-Datei":
        if "csv_bytes" not in ss:
            raise rk.EingabeFehler("Bitte im Reiter „Standort & Verbrauch“ eine CSV-Datei hochladen "
                                   "oder den Last-Generator wählen.")
        basis, warnungen = csv_laden(ss.csv_bytes)
    else:
        basis = last_generieren(ss.e_grund, ss.e_spitze, 0, ss.e_ladekw, ss.e_ladestart)
        warnungen = []
    ss.basis_last = basis          # Verbrauch ohne E-Auto, für Vergleich und Feinanpassung
    last = mit_e_auto(basis, ss.e_km, ss.e_ladekw, ss.e_ladestart)

    anlage = rk.Anlage(leistung_kwp=ss.e_ang_kwp if ss.e_preisart == "Angebot" else STD_ANLAGE.leistung_kwp,
                       azimut_grad=ss.e_azimut, neigung_grad=ss.e_neigung,
                       temp_koeff_prozent_pro_k=ss.e_tk)
    speicher = rk.Speicher(kapazitaet_kwh=ss.e_ang_kwh if ss.e_preisart == "Angebot" else 0.0,
                           wirkungsgrad_prozent=ss.e_wirkungsgrad)
    kosten = rk.Kosten(strompreis_eur_kwh=ss.e_strompreis / 100,
                       einspeiseverguetung_eur_kwh=ss.e_einspeisung / 100,
                       sonstige_kosten_eur=ss.e_sonstiges,
                       betriebskosten_prozent_pro_jahr=ss.e_betrieb,
                       strompreissteigerung_prozent=ss.e_steigerung,
                       nutzungsdauer_jahre=int(ss.e_dauer), zinssatz_prozent=ss.e_zins)
    if ss.e_preisart == "Angebot":
        if ss.e_ang_kwp <= 0 or ss.e_ang_pv_preis <= 0:
            raise rk.EingabeFehler("Bitte im Reiter „Preise“ Leistung und Preis aus dem PV-Angebot eingeben.")
        kosten = replace(kosten, preis_pv_gesamt_eur=ss.e_ang_pv_preis,
                         preis_speicher_gesamt_eur=ss.e_ang_sp_preis if ss.e_ang_kwh > 0 else None)
    else:
        kosten = replace(kosten, invest_pv_eur_pro_kwp=ss.e_preis_kwp, invest_speicher_eur_pro_kwh=ss.e_preis_kwh)
    rk.pruefe_parameter(anlage, speicher, kosten)
    # Für Optimierung und Feinanpassung: Preise pro kWp / kWh (Angebot wird linear umgerechnet)
    kosten = rk.preise_pro_einheit(anlage, speicher, kosten)
    return standort, last, warnungen, anlage, speicher, kosten


def schrittanzeige():
    namen = ["① Eingaben", "② Vorschlag", "③ Feinanpassung"]
    teile = [f"**{n}**" if i + 1 == ss.schritt else n for i, n in enumerate(namen)]
    st.markdown(" → ".join(teile))


st.title("☀️ PV-Anlage mit Batteriespeicher")
schrittanzeige()


# ===========================================================================
# Schritt 1: Eingaben in Reitern
# ===========================================================================
def schritt_1():
    st.caption("Gib zuerst deine Daten ein. Danach schlägt die App eine passende Anlagengröße vor.")
    t_ort, t_dach, t_speicher, t_preise = st.tabs(
        ["📍 Standort & Verbrauch", "🏠 Dach & Module", "🔋 Speicher", "💶 Preise"])

    with t_ort:
        st.text_input("Postleitzahl", max_chars=5, key=std("e_plz", "34117"),
                      help="Aus der PLZ werden Koordinaten und Sonneneinstrahlung abgeleitet.")
        try:
            ort = rk.standort_aus_plz(ss.e_plz)
            st.caption(f"📍 {ort.name} · {zahl(ort.breitengrad, 1)}° N, {zahl(ort.laengengrad, 1)}° O · "
                       f"Globalstrahlung ca. {zahl(sum(ort.globalstrahlung_monat))} kWh/m² im Jahr")
        except rk.EingabeFehler as e:
            st.error(str(e), icon="🚫")

        st.radio("Woher kommt der Stromverbrauch?", ["CSV-Datei", "Last-Generator"], horizontal=True,
                 key=std("e_quelle", "CSV-Datei"),
                 help="CSV: gemessene Viertelstundenwerte. Last-Generator: Verbrauch aus Grundlast, "
                      "Spitzen und E-Auto zusammenstellen.")
        if ss.e_quelle == "CSV-Datei":
            with st.expander("ℹ️ Welches Format muss die CSV haben?"):
                st.markdown("- Kopfzeile `zeitstempel;verbrauch_kwh`\n"
                            "- Trennzeichen Semikolon `;`, Dezimalkomma\n"
                            "- `zeitstempel` im Format JJJJ-MM-TT HH:MM (Beginn des Intervalls)\n"
                            "- `verbrauch_kwh` = Energie je 15 Minuten in kWh\n"
                            "- lückenlos im 15-Minuten-Raster, durchgehend MEZ ohne Sommerzeit")
                st.code("zeitstempel;verbrauch_kwh\n2025-01-01 00:00;0,0355\n2025-01-01 00:15;0,026",
                        language="text")
            datei = st.file_uploader("Lastprofil als CSV hochladen", type=["csv"])
            if datei is not None:
                ss.csv_bytes, ss.csv_name = datei.getvalue(), datei.name
            if "csv_bytes" in ss:
                try:
                    last, warnungen = csv_laden(ss.csv_bytes)
                    st.success(f"**{ss.csv_name}**: {zahl(len(last))} Viertelstundenwerte, "
                               f"{zahl(last.sum())} kWh.", icon="✅")
                    for w in warnungen:
                        st.warning(w, icon="⚠️")
                except rk.EingabeFehler as e:
                    st.error(f"**Die Datei kann nicht verwendet werden.** {e}", icon="🚫")
            else:
                st.info("Eine Beispieldatei liegt unter beispieldaten/verbrauch_2025_15min.csv.")
        else:
            c1, c2 = st.columns(2)
            c1.slider("Grundlast (kW)", 0.0, 2.0, step=0.05, key=std("e_grund", 0.15),
                      help="Dauerverbrauch, z. B. Kühlschrank, Router, Standby")
            c2.slider("Spitzenlast (kW)", 0.0, 10.0, step=0.1, key=std("e_spitze", 1.5),
                      help="Höhe der Abendspitze, morgens 60 % und mittags 80 % davon")
            last = last_generieren(ss.e_grund, ss.e_spitze, 0, 11.0, 18)
            st.success(f"Haushaltsverbrauch aus dem Last-Generator: {zahl(last.sum())} kWh im Jahr.", icon="✅")

        st.markdown("**🚗 E-Auto**" + (" (zusätzlich zur CSV)" if ss.e_quelle == "CSV-Datei" else ""))
        c1, c2, c3 = st.columns(3)
        c1.slider("Fahrleistung (km/Jahr)", 0, 40000, step=1000, key=std("e_km", 0),
                  help="0 = kein E-Auto. Verbrauch 18 kWh/100 km")
        c2.select_slider("Ladeleistung (kW)", [3.7, 7.4, 11.0, 22.0], key=std("e_ladekw", 11.0))
        c3.slider("Ladebeginn (Uhr)", 0, 23, step=1, key=std("e_ladestart", 18),
                  help="18 Uhr = Laden nach der Arbeit, 12 Uhr = Laden mit Solarstrom")
        if ss.e_km > 0:
            st.caption(f"Das E-Auto braucht rund {zahl(ss.e_km * 0.18)} kWh im Jahr. Annahme: Die CSV "
                       "enthält noch kein E-Auto." if ss.e_quelle == "CSV-Datei" else
                       f"Das E-Auto braucht rund {zahl(ss.e_km * 0.18)} kWh im Jahr.")

    with t_dach:
        c1, c2 = st.columns(2)
        c1.slider("Ausrichtung / Azimut (°)", -180, 180, step=5, key=std("e_azimut", int(STD_ANLAGE.azimut_grad)),
                  help="0° = Süd, -90° = Ost, +90° = West")
        c1.slider("Neigung (°)", 0, 90, step=1, key=std("e_neigung", int(STD_ANLAGE.neigung_grad)))
        c2.number_input("Maximal mögliche PV-Leistung auf dem Dach (kWp)", 1, 100, step=1,
                        key=std("e_kwp_max", 30),
                        help="Grenze für den Vorschlag. Heutige Module mit 430 bis 450 Wp brauchen etwa "
                             "4,5 m² Dachfläche je kWp, ein Einfamilienhaus-Dach schafft oft 15 bis 30 kWp.")
        c2.caption(f"Das entspricht etwa {zahl(ss.e_kwp_max * 4.5)} m² nutzbarer Dachfläche.")
        c2.number_input("Temperaturkoeffizient (%/K)", -1.0, 0.0, step=0.01,
                        key=std("e_tk", float(STD_ANLAGE.temp_koeff_prozent_pro_k)),
                        help="Steht im Datenblatt der Module. Typisch -0,30 bis -0,45 %/K")

        st.markdown("#### 🧭 Wie wichtig sind Ausrichtung und Neigung?")
        try:
            ort = rk.standort_aus_plz(ss.e_plz)
        except rk.EingabeFehler:
            ort = STD_ORT
        karte = ertragskarte(ort, float(ss.e_tk))
        anteil, ertrag = ausrichtung_bewerten(karte, ss.e_azimut, ss.e_neigung)
        bester = karte.loc[karte["anteil_prozent"].idxmax()]
        m = st.columns(3)
        m[0].metric("Deine Ausrichtung", f"{rk.himmelsrichtung(ss.e_azimut)}, {ss.e_neigung}°",
                    ausrichtung_text(anteil), delta_color="off")
        m[1].metric("Ertrag pro kWp", f"{zahl(ertrag)} kWh/Jahr",
                    f"{zahl(anteil, 0)} % vom Bestwert", delta_color="off")
        m[2].metric("Weniger als optimal (bei 10 kWp)", f"{zahl((bester['spez_ertrag_kwh_kwp'] - ertrag) * 10)} kWh/Jahr",
                    help=f"Bestwert in {ort.name}: {rk.himmelsrichtung(bester['azimut_grad'])}, "
                         f"{zahl(bester['neigung_grad'])}° mit {zahl(bester['spez_ertrag_kwh_kwp'])} kWh/kWp")
        st.altair_chart(ertragskarte_diagramm(karte, ss.e_azimut, ss.e_neigung), width="stretch")
        st.caption("Jedes Feld zeigt den Jahresertrag in Prozent der besten Ausrichtung am Standort. Das schwarze "
                   "Kästchen ist deine Einstellung. Süd mit 20 bis 40° ist am besten. Ost und West liefern etwa "
                   "10 bis 15 % weniger, dafür mehr Strom morgens und abends, wenn oft mehr verbraucht wird. "
                   "Nordseiten und sehr steile Flächen verlieren deutlich.")

    with t_speicher:
        c1, c2 = st.columns(2)
        c1.number_input("Größter Speicher, der in Frage kommt (kWh)", 0, 100, step=1, key=std("e_sp_max", 30),
                        help="Obergrenze für den Vorschlag. 0 = ohne Speicher planen")
        c2.slider("Speicherwirkungsgrad (%)", 50, 100, step=1,
                  key=std("e_wirkungsgrad", int(STD_SPEICHER.wirkungsgrad_prozent)),
                  help="Rundlauf-Wirkungsgrad (Laden + Entladen), steht im Datenblatt")

    with t_preise:
        c1, c2 = st.columns(2)
        c1.number_input("Strompreis (ct/kWh)", 1.0, 100.0, step=0.5,
                        key=std("e_strompreis", float(STD_KOSTEN.strompreis_eur_kwh * 100)),
                        help="Steht auf der Stromrechnung (Arbeitspreis brutto)")
        c2.number_input("Einspeisevergütung (ct/kWh)", 0.0, 50.0, step=0.01,
                        key=std("e_einspeisung", float(STD_KOSTEN.einspeiseverguetung_eur_kwh * 100)),
                        help="7,70 ct/kWh = EEG-Satz für Teileinspeisung bis 10 kWp, Inbetriebnahme ab 1.8.2026")
        st.radio("Anschaffungspreis", ["Angebot", "Richtwert"], horizontal=True, key=std("e_preisart", "Angebot"),
                 format_func=lambda x: {"Angebot": "Ich habe ein Angebot",
                                        "Richtwert": "Richtwert pro kWp / kWh (Marktmitte 2026)"}[x])
        if ss.e_preisart == "Angebot":
            st.caption("Aus dem Angebot wird der Preis pro kWp bzw. kWh berechnet. So kann die App auch "
                       "andere Größen bewerten (Annahme: Preis wächst linear mit der Größe).")
            c1, c2 = st.columns(2)
            c1.number_input("Angebot PV: Leistung (kWp)", 0.0, 100.0, step=0.5,
                            key=std("e_ang_kwp", float(STD_ANLAGE.leistung_kwp)))
            c2.number_input("Angebot PV: Preis (€)", 0, 1_000_000, step=100,
                            key=std("e_ang_pv_preis", int(STD_ANLAGE.leistung_kwp * STD_KOSTEN.invest_pv_eur_pro_kwp)),
                            help="Module, Wechselrichter, Montage")
            c1.number_input("Angebot Speicher: Kapazität (kWh)", 0.0, 100.0, step=0.5,
                            key=std("e_ang_kwh", float(STD_SPEICHER.kapazitaet_kwh)),
                            help="0 = Angebot ohne Speicher, dann gilt der Richtwert")
            c2.number_input("Angebot Speicher: Preis (€)", 0, 500_000, step=100,
                            key=std("e_ang_sp_preis",
                                    int(STD_SPEICHER.kapazitaet_kwh * STD_KOSTEN.invest_speicher_eur_pro_kwh)))
            if ss.e_ang_kwp > 0:
                text = f"Das sind {zahl(ss.e_ang_pv_preis / ss.e_ang_kwp)} €/kWp"
                if ss.e_ang_kwh > 0:
                    text += f" und {zahl(ss.e_ang_sp_preis / ss.e_ang_kwh)} €/kWh Speicher"
                st.caption(text + ".")
        else:
            c1, c2 = st.columns(2)
            c1.number_input("Preis PV (€/kWp)", 0, 5000, step=50,
                            key=std("e_preis_kwp", int(STD_KOSTEN.invest_pv_eur_pro_kwp)),
                            help="schlüsselfertig inkl. Montage, Marktmitte 2026: 1.000–1.600 €/kWp")
            c2.number_input("Preis Speicher (€/kWh)", 0, 3000, step=50,
                            key=std("e_preis_kwh", int(STD_KOSTEN.invest_speicher_eur_pro_kwh)),
                            help="Marktmitte 2026: 300–500 €/kWh")
        st.number_input("Sonstige Kosten (€)", 0, 100_000, step=100, key=std("e_sonstiges", 0),
                        help="Zum Beispiel Zählerschrank, Gerüst, Wallbox, Anmeldung")
        with st.expander("Weitere Annahmen für die Wirtschaftlichkeit"):
            c1, c2 = st.columns(2)
            c1.number_input("Betriebskosten (% vom Invest pro Jahr)", 0.0, 10.0, step=0.1,
                            key=std("e_betrieb", float(STD_KOSTEN.betriebskosten_prozent_pro_jahr)))
            c1.number_input("Strompreissteigerung (% pro Jahr)", -5.0, 10.0, step=0.5,
                            key=std("e_steigerung", float(STD_KOSTEN.strompreissteigerung_prozent)))
            c2.number_input("Nutzungsdauer (Jahre)", 1, 40, step=1, key=std("e_dauer", int(STD_KOSTEN.nutzungsdauer_jahre)))
            c2.number_input("Kalkulationszins (%)", 0.0, 15.0, step=0.5, key=std("e_zins", float(STD_KOSTEN.zinssatz_prozent)))

    st.divider()
    if st.button("Weiter: Vorschlag berechnen ➜", type="primary"):
        try:
            eingaben_lesen()
            gehe_zu(2)
            st.rerun()
        except rk.EingabeFehler as e:
            st.error(f"**Bitte Eingaben prüfen:** {e}", icon="🚫")


# ===========================================================================
# Schritt 2: Vorschlag mit Beratung
# ===========================================================================
def kennzahlen_vorschlag(v):
    k = st.columns(4)
    k[0].metric("PV-Leistung", f"{zahl(v['kwp'], 1)} kWp")
    k[1].metric("Speicher", "kein Speicher" if v["speicher_kwh"] == 0 else f"{zahl(v['speicher_kwh'], 1)} kWh")
    k[2].metric("Autarkiegrad", f"{zahl(v['autarkiegrad_prozent'], 1)} %")
    k[3].metric("Amortisation", "nicht erreicht" if pd.isna(v["amortisation_jahre"])
                else f"{zahl(v['amortisation_jahre'], 1)} Jahre")
    k = st.columns(4)
    k[0].metric("Investition", f"{zahl(v['invest_eur'])} €")
    k[1].metric("Gewinn über Nutzungsdauer", f"{zahl(v['kapitalwert_eur'])} €",
                help="Kapitalwert: alle Ersparnisse abgezinst minus Investition")
    k[2].metric("Ersparnis 1. Jahr", f"{zahl(v['ersparnis_jahr1_eur'])} €")
    k[3].metric("Eigenverbrauchsquote", f"{zahl(v['eigenverbrauchsquote_prozent'], 1)} %")


def schritt_2():
    try:
        standort, last, warnungen, anlage, speicher, kosten = eingaben_lesen()
    except rk.EingabeFehler as e:
        st.error(f"**Bitte Eingaben prüfen:** {e}", icon="🚫")
        st.button("⬅ Zurück zu den Eingaben", on_click=gehe_zu, args=(1,))
        return
    for w in warnungen:
        st.warning(w, icon="⚠️")

    tabelle = optimierung(last, anlage, speicher, kosten, standort, int(ss.e_kwp_max), int(ss.e_sp_max))
    st.header("💡 Vorschlag für deine Anlage")
    st.caption(f"{standort.name} · Verbrauch {zahl(last.sum())} kWh im Jahr · "
               f"{len(tabelle)} Kombinationen bis {ss.e_kwp_max} kWp und {ss.e_sp_max} kWh durchgerechnet")
    ziel = st.radio("Was ist dir am wichtigsten?", list(rk.OPTIMIERUNGSZIELE), key=std("e_ziel", "kapitalwert"),
                    format_func=rk.OPTIMIERUNGSZIELE.get)
    v = rk.vorschlag_waehlen(tabelle, ziel)
    kennzahlen_vorschlag(v)

    st.subheader("🗣️ Beratung")
    hinweise = rk.beratung(tabelle, v, float(last.sum()) * (35040 / len(last)))
    karte = ertragskarte(standort, float(ss.e_tk))
    anteil, ertrag = ausrichtung_bewerten(karte, ss.e_azimut, ss.e_neigung)
    richtung = f"{rk.himmelsrichtung(ss.e_azimut)} mit {ss.e_neigung}° Neigung"
    if anteil < 95:
        hinweise.insert(0, f"Die Ausrichtung ({richtung}) bringt {zahl(anteil)} % des bestmöglichen Ertrags. "
                           f"Bei {zahl(v['kwp'])} kWp sind das rund "
                           f"{zahl((karte['spez_ertrag_kwh_kwp'].max() - ertrag) * v['kwp'])} kWh weniger im Jahr. Wenn möglich, "
                           "eine besser ausgerichtete Dachfläche nutzen oder Ost und West kombinieren.")
    else:
        hinweise.insert(0, f"Die Ausrichtung ({richtung}) ist {ausrichtung_text(anteil)}: "
                           f"{zahl(anteil)} % des bestmöglichen Ertrags.")
    st.info("\n".join(f"- {h}" for h in hinweise))

    st.subheader("So hängt der Gewinn von der Größe ab")
    sp_auswahl = sorted({tabelle["speicher_kwh"].min(), v["speicher_kwh"],
                         *tabelle["speicher_kwh"].quantile([0.33, 0.66, 1.0], interpolation="nearest")})
    sicht = tabelle[tabelle["speicher_kwh"].isin(sp_auswahl)]
    c1, c2 = st.columns(2)
    with c1:
        st.altair_chart(linien(sicht.pivot(index="kwp", columns="speicher_kwh", values="kapitalwert_eur")
                               .rename(columns=lambda s: f"{s:g} kWh Speicher"),
                               "PV-Leistung (kWp)", "Gewinn über Nutzungsdauer (€)"), width="stretch")
    with c2:
        st.altair_chart(linien(sicht.pivot(index="kwp", columns="speicher_kwh", values="autarkiegrad_prozent")
                               .rename(columns=lambda s: f"{s:g} kWh Speicher"),
                               "PV-Leistung (kWp)", "Autarkiegrad (%)"), width="stretch")
    st.subheader("📉 Wo ist das Kosten-Nutzen-Optimum überschritten?")
    st.caption("Jeder Balken zeigt, wie viel Gewinn über die Nutzungsdauer die nächste kWp bzw. kWh noch "
               "zusätzlich bringt. Rote Balken heißen: Sie kostet mehr, als sie einspart.")
    g_kwp = rk.grenznutzen(tabelle, "kwp", v["speicher_kwh"])
    g_sp = rk.grenznutzen(tabelle, "speicher_kwh", v["kwp"])
    opt_kwp = float(g_kwp.loc[g_kwp["kapitalwert_eur"].idxmax(), "kwp"])
    opt_sp = float(g_sp.loc[g_sp["kapitalwert_eur"].idxmax(), "speicher_kwh"])
    c1, c2 = st.columns(2)
    with c1:
        st.altair_chart(grenz_diagramm(g_kwp, "kwp", "PV-Leistung (kWp)", "kWp", v["kwp"]),
                        width="stretch")
        st.markdown(f"Bei {zahl(v['speicher_kwh'])} kWh Speicher lohnt sich PV **bis {zahl(opt_kwp)} kWp**.")
    with c2:
        if len(g_sp) > 1:
            st.altair_chart(grenz_diagramm(g_sp, "speicher_kwh", "Speicher (kWh)", "kWh", v["speicher_kwh"]),
                            width="stretch")
            st.markdown(f"Bei {zahl(v['kwp'])} kWp lohnt sich ein Speicher **bis {zahl(opt_sp)} kWh**.")
    if v["kwp"] > opt_kwp or v["speicher_kwh"] > opt_sp:
        bester = tabelle.loc[tabelle["kapitalwert_eur"].idxmax()]
        st.info(f"Dein Vorschlag liegt über dem wirtschaftlichen Optimum ({zahl(bester['kwp'])} kWp, "
                f"{zahl(bester['speicher_kwh'])} kWh). Die zusätzliche Unabhängigkeit "
                f"(+{zahl(v['autarkiegrad_prozent'] - bester['autarkiegrad_prozent'], 1)} %-Punkte Autarkie) "
                f"kostet rund {zahl(bester['kapitalwert_eur'] - v['kapitalwert_eur'])} € Gewinn.", icon="⚖️")
    st.caption("Die gestrichelte Linie markiert den Vorschlag.")

    st.subheader("🚗 Was ändert sich, wenn du mehr Auto fährst?")
    st.caption(f"Für 0 bis 30.000 km im Jahr wird die beste Anlage neu gesucht (Ladebeginn {ss.e_ladestart} Uhr, "
               "gleiches Raster wie der Vorschlag). Zum Vergleich: dasselbe mit Laden ab 12 Uhr, also mit Solarstrom.")
    if st.toggle("E-Auto-Vergleich anzeigen (dauert wenige Sekunden)", key=std("e_auto_vergleich", False)):
        basis = ss.basis_last
        abends = rk.e_auto_auswahl(e_auto_raster(basis, anlage, speicher, kosten, standort, int(ss.e_kwp_max),
                                                 int(ss.e_sp_max), ss.e_ladekw, ss.e_ladestart), ziel)
        mittags = rk.e_auto_auswahl(e_auto_raster(basis, anlage, speicher, kosten, standort, int(ss.e_kwp_max),
                                                  int(ss.e_sp_max), ss.e_ladekw, 12), ziel)
        c1, c2 = st.columns(2)
        with c1:
            st.altair_chart(linien(pd.DataFrame({f"Laden ab {ss.e_ladestart} Uhr": abends.set_index("km_pro_jahr")["kwp"],
                                                 "Laden ab 12 Uhr": mittags.set_index("km_pro_jahr")["kwp"]}),
                                   "Fahrleistung (km/Jahr)", "Beste PV-Leistung (kWp)", punkte=True), width="stretch")
        with c2:
            st.altair_chart(linien(pd.DataFrame({f"Laden ab {ss.e_ladestart} Uhr":
                                                 abends.set_index("km_pro_jahr")["kapitalwert_eur"],
                                                 "Laden ab 12 Uhr": mittags.set_index("km_pro_jahr")["kapitalwert_eur"]}),
                                   "Fahrleistung (km/Jahr)", "Gewinn über Nutzungsdauer (€)", punkte=True),
                            width="stretch")
        zu_klein = abends[(abends["kwp"] > v["kwp"]) | (abends["speicher_kwh"] > v["speicher_kwh"])]
        if not zu_klein.empty:
            km = zu_klein["km_pro_jahr"].iloc[0]
            st.info(f"Ab etwa **{zahl(km)} km im Jahr** wäre eine größere Anlage als der Vorschlag sinnvoll "
                    f"({zahl(zu_klein['kwp'].iloc[0])} kWp, {zahl(zu_klein['speicher_kwh'].iloc[0])} kWh).", icon="🚗")
        bei_max = mittags["kapitalwert_eur"].iloc[-1] - abends["kapitalwert_eur"].iloc[-1]
        if bei_max > 0:
            st.info(f"Wer bei 30.000 km tagsüber mit Solarstrom lädt, hat rund **{zahl(bei_max)} € mehr Gewinn** "
                    "über die Nutzungsdauer als beim Laden am Abend.", icon="☀️")
        tabelle_auto = abends[["km_pro_jahr", "verbrauch_kwh", "kwp", "speicher_kwh",
                               "autarkiegrad_prozent", "kapitalwert_eur", "amortisation_jahre"]].rename(columns={
            "km_pro_jahr": "km/Jahr", "verbrauch_kwh": "Verbrauch (kWh)", "kwp": "PV (kWp)",
            "speicher_kwh": "Speicher (kWh)", "autarkiegrad_prozent": "Autarkie (%)",
            "kapitalwert_eur": "Gewinn (€)", "amortisation_jahre": "Amortisation (Jahre)"})
        st.dataframe(tabelle_auto.round(1), hide_index=True)

    with st.expander("Alle durchgerechneten Kombinationen"):
        st.dataframe(tabelle.round(2), hide_index=True)

    c1, c2 = st.columns([1, 3])
    c1.button("⬅ Eingaben ändern", on_click=gehe_zu, args=(1,))

    def uebernehmen():
        ss.vorschlag = v.to_dict()
        ss.f_kwp, ss.f_speicher = float(v["kwp"]), float(v["speicher_kwh"])
        ss.f_azimut, ss.f_neigung = int(ss.e_azimut), int(ss.e_neigung)
        ss.f_strompreis = float(ss.e_strompreis)
        ss.f_km, ss.f_ladestart = int(ss.e_km), int(ss.e_ladestart)
        gehe_zu(3)
    c2.button("Vorschlag übernehmen und anpassen ➜", type="primary", on_click=uebernehmen)


# ===========================================================================
# Schritt 3: Feinanpassung mit Slidern
# ===========================================================================
def schritt_3():
    try:
        standort, last, warnungen, anlage, speicher, kosten = eingaben_lesen()
    except rk.EingabeFehler as e:
        st.error(f"**Bitte Eingaben prüfen:** {e}", icon="🚫")
        st.button("⬅ Zurück zu den Eingaben", on_click=gehe_zu, args=(1,))
        return
    if "vorschlag" not in ss:
        gehe_zu(2)
        st.rerun()
    v = ss.vorschlag

    sb = st.sidebar
    sb.title("🎚️ Feinanpassung")
    sb.caption(f"Vorschlag: {zahl(v['kwp'], 1)} kWp, {zahl(v['speicher_kwh'], 1)} kWh. "
               "Die Kacheln zeigen die Abweichung zum Vorschlag.")
    kwp_max = float(max(ss.e_kwp_max, v["kwp"]))
    sb.slider("PV-Leistung (kWp)", 0.5, kwp_max, step=0.5, key="f_kwp")
    sb.slider("Speicherkapazität (kWh)", 0.0, float(max(ss.e_sp_max, v["speicher_kwh"], 30)), step=0.5,
              key="f_speicher")
    sb.slider("Ausrichtung / Azimut (°)", -180, 180, step=5, key="f_azimut", help="0° = Süd, -90° = Ost, +90° = West")
    sb.slider("Neigung (°)", 0, 90, step=1, key="f_neigung")
    f_anteil, _ = ausrichtung_bewerten(ertragskarte(standort, float(ss.e_tk)), ss.f_azimut, ss.f_neigung)
    sb.caption(f"🧭 {rk.himmelsrichtung(ss.f_azimut)}, {ss.f_neigung}°: {zahl(f_anteil)} % vom Bestwert "
               f"({ausrichtung_text(f_anteil)})")
    sb.slider("Strompreis (ct/kWh)", 10.0, 70.0, step=0.5, key="f_strompreis",
              help="Was wäre, wenn der Strom teurer oder billiger wird?")
    ss.setdefault("f_km", int(ss.e_km))
    ss.setdefault("f_ladestart", int(ss.e_ladestart))
    sb.slider("E-Auto Fahrleistung (km/Jahr)", 0, 40000, step=1000, key="f_km")
    sb.slider("E-Auto Ladebeginn (Uhr)", 0, 23, step=1, key="f_ladestart",
              help="12 Uhr = Laden mit Solarstrom")
    sb.divider()
    sb.button("⬅ Zurück zum Vorschlag", on_click=gehe_zu, args=(2,), width="stretch")
    sb.button("⬅⬅ Eingaben ändern", on_click=gehe_zu, args=(1,), width="stretch")

    a = replace(anlage, leistung_kwp=ss.f_kwp, azimut_grad=ss.f_azimut, neigung_grad=ss.f_neigung)
    s = replace(speicher, kapazitaet_kwh=ss.f_speicher)
    k = replace(kosten, strompreis_eur_kwh=ss.f_strompreis / 100)
    last = mit_e_auto(ss.basis_last, ss.f_km, ss.e_ladekw, ss.f_ladestart)
    try:
        erg = simulieren(last, a, s, k, standort)
    except rk.EingabeFehler as e:
        st.error(f"**Bitte Eingaben prüfen:** {e}", icon="🚫")
        return
    for w in warnungen + erg.warnungen:
        st.warning(w, icon="⚠️")

    st.caption(f"{standort.name} ({zahl(standort.breitengrad, 1)}° N, {zahl(standort.laengengrad, 1)}° O) · "
               "synthetisches Wetterjahr")
    if ss.f_speicher > 3 * ss.f_kwp:
        st.warning("Der Speicher ist sehr groß im Verhältnis zur PV-Leistung "
                   "(Faustregel: etwa 1 kWh pro kWp).", icon="⚠️")

    kz, wi, bilanz = erg.kennzahlen, erg.wirtschaft, erg.bilanz
    if kz["jahresfaktor"] > 1.01:
        st.info(f"Die Daten umfassen weniger als ein Jahr. Jahreswerte sind mit Faktor "
                f"{zahl(kz['jahresfaktor'], 2)} hochgerechnet.")

    def delta(wert, alt, stellen=1, einheit=""):
        if pd.isna(wert) or pd.isna(alt) or abs(wert - alt) < 10 ** -stellen / 2:
            return None
        return f"{'+' if wert > alt else '−'}{zahl(abs(wert - alt), stellen)}{einheit}"

    st.header("📊 Kennzahlen (pro Jahr)")
    c = st.columns(4)
    c[0].metric("Autarkiegrad", f"{zahl(kz['autarkiegrad_prozent'], 1)} %",
                delta(kz["autarkiegrad_prozent"], v["autarkiegrad_prozent"], 1, " %-Pkt."),
                help="Anteil des Verbrauchs, der nicht aus dem Netz kommt")
    c[1].metric("Eigenverbrauchsquote", f"{zahl(kz['eigenverbrauchsquote_prozent'], 1)} %",
                delta(kz["eigenverbrauchsquote_prozent"], v["eigenverbrauchsquote_prozent"], 1, " %-Pkt."),
                help="Anteil des Solarstroms, der nicht eingespeist wird")
    c[2].metric("Stromgestehungskosten", f"{zahl(wi['lcoe_eur_kwh'] * 100, 1)} ct/kWh",
                delta(wi["lcoe_eur_kwh"] * 100, v["lcoe_eur_kwh"] * 100, 1, " ct"), delta_color="inverse",
                help=f"PV und Speicher zusammen. Nur PV: {zahl(wi['lcoe_nur_pv_eur_kwh'] * 100, 1)} ct/kWh")
    amort = wi["amortisation_jahre"]
    c[3].metric("Amortisation", "nicht erreicht" if pd.isna(amort) else f"{zahl(amort, 1)} Jahre",
                delta(amort, v["amortisation_jahre"], 1, " Jahre"), delta_color="inverse",
                help="Statisch, mit Strompreissteigerung. Abgezinst: "
                     + ("nicht erreicht" if pd.isna(wi["amortisation_dynamisch_jahre"])
                        else f"{zahl(wi['amortisation_dynamisch_jahre'], 1)} Jahre"))
    c = st.columns(4)
    c[0].metric("Investition", f"{zahl(wi['invest_eur'])} €", delta(wi["invest_eur"], v["invest_eur"], 0, " €"),
                delta_color="inverse",
                help=f"PV {zahl(wi['invest_pv_eur'])} € · Speicher {zahl(wi['invest_speicher_eur'])} € · "
                     f"Sonstiges {zahl(wi['invest_sonstiges_eur'])} €")
    c[1].metric("Gewinn über Nutzungsdauer", f"{zahl(wi['kapitalwert_eur'])} €",
                delta(wi["kapitalwert_eur"], v["kapitalwert_eur"], 0, " €"),
                help="Kapitalwert: alle Ersparnisse abgezinst minus Investition")
    c[2].metric("Ersparnis 1. Jahr", f"{zahl(wi['ersparnis_jahr1_eur'])} €",
                delta(wi["ersparnis_jahr1_eur"], v["ersparnis_jahr1_eur"], 0, " €"))
    c[3].metric("PV-Ertrag", f"{zahl(kz['pv_kwh'])} kWh", help=f"{zahl(kz['spez_ertrag_kwh_kwp'])} kWh pro kWp")
    c = st.columns(4)
    c[0].metric("Verbrauch", f"{zahl(kz['last_kwh'])} kWh")
    c[1].metric("Netzbezug", f"{zahl(kz['netzbezug_kwh'])} kWh")
    c[2].metric("Einspeisung", f"{zahl(kz['einspeisung_kwh'])} kWh")
    c[3].metric("Speicher-Vollzyklen", f"{zahl(kz['vollzyklen'])}",
                help=f"Speicherverluste {zahl(kz['verlust_speicher_kwh'])} kWh im Jahr")

    grenze_kwp, grenze_sp = grenzen_aktuell(last, a, s, k, standort,
                                            float(max(ss.e_kwp_max, ss.f_kwp)), float(max(ss.e_sp_max, ss.f_speicher)))
    if ss.f_kwp > grenze_kwp + 0.01:
        st.warning(f"**Kosten-Nutzen-Optimum überschritten:** Bei {zahl(ss.f_speicher, 1)} kWh Speicher lohnt sich "
                   f"PV bis {zahl(grenze_kwp, 1)} kWp. Jede weitere kWp kostet mehr, als sie einspart.", icon="📉")
    if ss.f_speicher > grenze_sp + 0.01:
        st.warning(f"**Kosten-Nutzen-Optimum überschritten:** Bei {zahl(ss.f_kwp, 1)} kWp lohnt sich ein Speicher "
                   f"bis {zahl(grenze_sp, 1)} kWh. Jede weitere kWh kostet mehr, als sie einspart.", icon="📉")
    if ss.f_kwp < grenze_kwp - 0.01 or ss.f_speicher < grenze_sp - 0.01:
        st.info(f"**Noch unter dem Optimum:** Bis {zahl(grenze_kwp, 1)} kWp PV und {zahl(grenze_sp, 1)} kWh "
                "Speicher bringt jede weitere Einheit mehr Ersparnis, als sie kostet.", icon="📈")
    elif ss.f_kwp <= grenze_kwp + 0.01 and ss.f_speicher <= grenze_sp + 0.01:
        st.success(f"Genau im Kosten-Nutzen-Optimum: {zahl(grenze_kwp, 1)} kWp und {zahl(grenze_sp, 1)} kWh.",
                   icon="✅")

    diagramme(bilanz, wi, ss.f_speicher)


def diagramme(bilanz, wi, speicher_kwh):
    st.header("⚡ Energiefluss")
    tab_tag, tab_jahr, tab_geld, tab_daten = st.tabs(
        ["Tagesverlauf", "Jahresbilanz", "Amortisation", "Daten"])

    with tab_tag:
        tage = pd.Series(bilanz.index.normalize().unique())
        standard_tag = tage[tage.dt.month == 6].iloc[0] if (tage.dt.month == 6).any() else tage.iloc[0]
        tag = st.date_input("Tag auswählen", standard_tag.date(),
                            min_value=tage.iloc[0].date(), max_value=tage.iloc[-1].date())
        von, bis = st.slider("Ausschnitt vergrößern (Uhr)", 0, 24, (0, 24), step=1,
                             help="Zieh die beiden Punkte zusammen, um einen Teil des Tages größer zu sehen.")
        tb = bilanz.loc[str(tag)]
        tb = tb[(tb.index.hour >= von) & (tb.index.hour < bis)] if bis > von else tb.iloc[0:0]
        if tb.empty:
            st.warning("Für diesen Tag gibt es keine Daten.")
        else:
            leistung = (tb[["pv", "last", "laden", "entladen", "einspeisung", "netzbezug"]] * 4).rename(
                columns={"pv": "PV-Erzeugung", "last": "Verbrauch", "laden": "Batterie laden",
                         "entladen": "Batterie entladen", "einspeisung": "Einspeisung",
                         "netzbezug": "Netzbezug"})
            st.altair_chart(linien(leistung, "Uhrzeit", "Leistung (kW)", x_typ="T", x_format="%H:%M"),
                            width="stretch")
            if speicher_kwh > 0:
                soc = tb["soc_prozent"].rename("Ladestand").rename_axis("x").reset_index()
                st.altair_chart(alt.Chart(soc).mark_area(opacity=0.6, line=True).encode(
                    x=alt.X("x:T", title="Uhrzeit", axis=alt.Axis(format="%H:%M", labelAngle=0)),
                    y=alt.Y("Ladestand:Q", title="Ladestand Batterie (%)", scale=alt.Scale(domain=[0, 100])),
                    tooltip=[alt.Tooltip("x:T", title="Uhrzeit", format="%H:%M"),
                             alt.Tooltip("Ladestand:Q", format=".0f")]).properties(height=200),
                    width="stretch")
            s = tb.sum()
            st.caption(f"Tagessumme: PV {zahl(s['pv'], 1)} kWh · Verbrauch {zahl(s['last'], 1)} kWh · "
                       f"Netzbezug {zahl(s['netzbezug'], 1)} kWh · Einspeisung {zahl(s['einspeisung'], 1)} kWh")

    with tab_jahr:
        monat = bilanz[["pv", "last", "direktverbrauch", "entladen", "netzbezug", "einspeisung"]] \
            .resample("MS").sum()
        monat.index = monat.index.strftime("%m/%Y")
        st.subheader("Woher kommt der Strom?")
        st.altair_chart(balken(monat[["direktverbrauch", "entladen", "netzbezug"]].rename(
            columns={"direktverbrauch": "PV direkt", "entladen": "aus Batterie", "netzbezug": "aus dem Netz"}),
            "Monat", "kWh pro Monat"), width="stretch")
        st.subheader("PV-Erzeugung und Verbrauch")
        st.altair_chart(balken(monat[["pv", "last"]].rename(columns={"pv": "PV-Erzeugung", "last": "Verbrauch"}),
                               "Monat", "kWh pro Monat", gestapelt=False), width="stretch")

    with tab_geld:
        tabelle = wi["tabelle"]
        verlauf = linien(tabelle[["kumuliert_eur", "kumuliert_abgezinst_eur"]].rename(
            columns={"kumuliert_eur": "kumuliert", "kumuliert_abgezinst_eur": "kumuliert, abgezinst"}),
            "Jahr", "Überschuss (€)", punkte=True)
        null = alt.Chart(pd.DataFrame({"y": [0]})).mark_rule(color="#888", strokeDash=[6, 4]).encode(y="y:Q")
        st.altair_chart(verlauf + null, width="stretch")
        st.caption("Die Anlage hat sich amortisiert, sobald die Linie über 0 € steigt.")
        st.dataframe(tabelle.round(2))

    with tab_daten:
        st.dataframe(bilanz.head(500))
        st.write(bilanz.describe())
        # Die CSV wird erst beim Klick erzeugt (Funktion statt fertiger Daten). Vorher kostete das
        # bei jeder Slider-Bewegung über eine Sekunde.
        st.download_button("Ergebnis als CSV herunterladen",
                           lambda: bilanz.to_csv(sep=";", decimal=",", date_format="%Y-%m-%d %H:%M",
                                                 float_format="%.4f").encode("utf-8-sig"),
                           file_name="simulation_15min.csv", mime="text/csv", on_click="ignore")


# ---------------------------------------------------------------------------
# Ablauf
# ---------------------------------------------------------------------------
{1: schritt_1, 2: schritt_2, 3: schritt_3}[ss.schritt]()
