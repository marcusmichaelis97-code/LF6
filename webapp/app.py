"""
PV-Anlage mit Batteriespeicher – Simulation, Beratung & Dimensionierung
Technikerschule, Lernfeld LF10 (Python, Pandas, Streamlit)

Version 0.4 – geführter Ablauf in drei Schritten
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
@st.cache_data
def csv_laden(datei_bytes: bytes):
    return rk.lastprofil_aus_csv(io.BytesIO(datei_bytes))


@st.cache_data
def last_generieren(grundlast, spitze, km, ladeleistung, ladebeginn):
    return rk.lastprofil_generieren(2025, grundlast, spitze, km, 18.0, ladeleistung, ladebeginn)


@st.cache_data
def simulieren(last, anlage, speicher, kosten, standort):
    return rk.simulation(last, anlage=anlage, speicher=speicher, kosten=kosten, standort=standort)


@st.cache_data(show_spinner="Rechne alle Kombinationen aus PV-Leistung und Speichergröße durch …")
def optimierung(last, anlage, speicher, kosten, standort, kwp_max, speicher_max):
    kwp_schritt = max(1, math.ceil(kwp_max / 20))
    sp_schritt = max(1, math.ceil(speicher_max / 15))
    kwp_werte = list(range(kwp_schritt, int(kwp_max) + 1, kwp_schritt))
    if kwp_werte[-1] != kwp_max:
        kwp_werte.append(kwp_max)
    sp_werte = list(range(0, int(speicher_max) + 1, sp_schritt)) if speicher_max > 0 else [0]
    return rk.optimieren(last, anlage, speicher, kosten, standort, kwp_werte, sp_werte)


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
        last, warnungen = csv_laden(ss.csv_bytes)
    else:
        last = last_generieren(ss.e_grund, ss.e_spitze, ss.e_km, ss.e_ladekw, ss.e_ladestart)
        warnungen = []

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
            c1.slider("Spitzenlast (kW)", 0.0, 10.0, step=0.1, key=std("e_spitze", 1.5),
                      help="Höhe der Abendspitze, morgens 60 % und mittags 80 % davon")
            c2.slider("E-Auto Fahrleistung (km/Jahr)", 0, 40000, step=1000, key=std("e_km", 0),
                      help="0 = kein E-Auto. Verbrauch 18 kWh/100 km")
            c2.select_slider("E-Auto Ladeleistung (kW)", [3.7, 7.4, 11.0, 22.0], key=std("e_ladekw", 11.0))
            c2.slider("E-Auto Ladebeginn (Uhr)", 0, 23, step=1, key=std("e_ladestart", 18),
                      help="18 Uhr = Laden nach der Arbeit, 12 Uhr = Laden mit Solarstrom")
            last = last_generieren(ss.e_grund, ss.e_spitze, ss.e_km, ss.e_ladekw, ss.e_ladestart)
            st.success(f"Verbrauch aus dem Last-Generator: {zahl(last.sum())} kWh im Jahr.", icon="✅")

    with t_dach:
        c1, c2 = st.columns(2)
        c1.slider("Ausrichtung / Azimut (°)", -180, 180, step=5, key=std("e_azimut", int(STD_ANLAGE.azimut_grad)),
                  help="0° = Süd, -90° = Ost, +90° = West")
        c1.slider("Neigung (°)", 0, 90, step=1, key=std("e_neigung", int(STD_ANLAGE.neigung_grad)))
        c2.number_input("Maximal mögliche PV-Leistung auf dem Dach (kWp)", 1, 100, step=1,
                        key=std("e_kwp_max", 15),
                        help="Grenze für den Vorschlag. Faustregel: etwa 1 kWp je 5 m² nutzbarer Dachfläche.")
        c2.number_input("Temperaturkoeffizient (%/K)", -1.0, 0.0, step=0.01,
                        key=std("e_tk", float(STD_ANLAGE.temp_koeff_prozent_pro_k)),
                        help="Steht im Datenblatt der Module. Typisch -0,30 bis -0,45 %/K")

    with t_speicher:
        c1, c2 = st.columns(2)
        c1.number_input("Größter Speicher, der in Frage kommt (kWh)", 0, 50, step=1, key=std("e_sp_max", 15),
                        help="0 = ohne Speicher planen")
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
    st.info("\n".join(f"- {h}" for h in rk.beratung(tabelle, v, float(last.sum()) * (35040 / len(last)))))

    st.subheader("So hängt der Gewinn von der Größe ab")
    sp_auswahl = sorted({tabelle["speicher_kwh"].min(), v["speicher_kwh"],
                         *tabelle["speicher_kwh"].quantile([0.33, 0.66, 1.0], interpolation="nearest")})
    sicht = tabelle[tabelle["speicher_kwh"].isin(sp_auswahl)]
    c1, c2 = st.columns(2)
    with c1:
        st.line_chart(sicht.pivot(index="kwp", columns="speicher_kwh", values="kapitalwert_eur")
                      .rename(columns=lambda s: f"{s:g} kWh Speicher"),
                      x_label="PV-Leistung (kWp)", y_label="Gewinn über Nutzungsdauer (€)")
    with c2:
        st.line_chart(sicht.pivot(index="kwp", columns="speicher_kwh", values="autarkiegrad_prozent")
                      .rename(columns=lambda s: f"{s:g} kWh Speicher"),
                      x_label="PV-Leistung (kWp)", y_label="Autarkiegrad (%)")
    with st.expander("Alle durchgerechneten Kombinationen"):
        st.dataframe(tabelle.round(2), hide_index=True)

    c1, c2 = st.columns([1, 3])
    c1.button("⬅ Eingaben ändern", on_click=gehe_zu, args=(1,))

    def uebernehmen():
        ss.vorschlag = v.to_dict()
        ss.f_kwp, ss.f_speicher = float(v["kwp"]), float(v["speicher_kwh"])
        ss.f_azimut, ss.f_neigung = int(ss.e_azimut), int(ss.e_neigung)
        ss.f_strompreis = float(ss.e_strompreis)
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
    sb.slider("Speicherkapazität (kWh)", 0.0, float(max(ss.e_sp_max, v["speicher_kwh"], 1)), step=0.5,
              key="f_speicher")
    sb.slider("Ausrichtung / Azimut (°)", -180, 180, step=5, key="f_azimut", help="0° = Süd, -90° = Ost, +90° = West")
    sb.slider("Neigung (°)", 0, 90, step=1, key="f_neigung")
    sb.slider("Strompreis (ct/kWh)", 10.0, 70.0, step=0.5, key="f_strompreis",
              help="Was wäre, wenn der Strom teurer oder billiger wird?")
    sb.divider()
    sb.button("⬅ Zurück zum Vorschlag", on_click=gehe_zu, args=(2,), use_container_width=True)
    sb.button("⬅⬅ Eingaben ändern", on_click=gehe_zu, args=(1,), use_container_width=True)

    a = replace(anlage, leistung_kwp=ss.f_kwp, azimut_grad=ss.f_azimut, neigung_grad=ss.f_neigung)
    s = replace(speicher, kapazitaet_kwh=ss.f_speicher)
    k = replace(kosten, strompreis_eur_kwh=ss.f_strompreis / 100)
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


# ---------------------------------------------------------------------------
# Ablauf
# ---------------------------------------------------------------------------
{1: schritt_1, 2: schritt_2, 3: schritt_3}[ss.schritt]()
