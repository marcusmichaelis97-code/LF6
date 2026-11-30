"""Tests für den Rechenkern. Start: python -m pytest -q"""
import io
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

import rechenkern as rk

BEISPIEL = Path(__file__).resolve().parent.parent / "beispieldaten" / "verbrauch_2025_15min.csv"


@pytest.fixture(scope="module")
def last():
    if BEISPIEL.exists():
        s, _ = rk.lastprofil_aus_csv(BEISPIEL)
        return s
    return rk.lastprofil_generieren(2025)


def test_beispiel_csv_wird_gelesen(last):
    assert len(last) == 35040
    if BEISPIEL.exists():
        assert last.sum() == pytest.approx(4000, rel=1e-3)


def test_energieerhaltung_und_soc_grenzen(last):
    sp = rk.Speicher(kapazitaet_kwh=8, wirkungsgrad_prozent=90)
    e = rk.simulation(last, speicher=sp)
    b = e.bilanz
    # PV + Netz + Entladen = Last + Einspeisung + Laden (in jedem Schritt)
    links = b["pv"] + b["netzbezug"] + b["entladen"]
    rechts = b["last"] + b["einspeisung"] + b["laden"]
    assert np.allclose(links, rechts, atol=1e-9)
    # Speicherinhalt am Ende = Start + Laden*eta - Entladen/eta
    start = sp.kapazitaet_kwh * sp.soc_start_prozent / 100
    ende = start + (b["laden"] * sp.eta_laden).sum() - (b["entladen"] / sp.eta_entladen).sum()
    assert b["soc_kwh"].iloc[-1] == pytest.approx(ende, abs=1e-6)
    assert b["soc_kwh"].min() >= sp.kapazitaet_kwh * sp.soc_min_prozent / 100 - 1e-9
    assert b["soc_kwh"].max() <= sp.kapazitaet_kwh + 1e-9
    assert (b[["laden", "entladen", "einspeisung", "netzbezug"]] >= -1e-12).all().all()
    # nie gleichzeitig laden und entladen, Leistungsgrenze eingehalten
    assert ((b["laden"] > 0) & (b["entladen"] > 0)).sum() == 0
    assert b["laden"].max() <= sp.leistung_kw * 0.25 + 1e-9


def test_ohne_speicher_keine_batterieflüsse(last):
    e = rk.simulation(last, speicher=rk.Speicher(kapazitaet_kwh=0))
    assert e.bilanz["laden"].sum() == 0 and e.bilanz["entladen"].sum() == 0


def test_speicher_erhoeht_autarkie(last):
    a0 = rk.simulation(last, speicher=rk.Speicher(kapazitaet_kwh=0)).kennzahlen["autarkiegrad_prozent"]
    a10 = rk.simulation(last, speicher=rk.Speicher(kapazitaet_kwh=10)).kennzahlen["autarkiegrad_prozent"]
    assert a10 > a0


def test_spezifischer_ertrag_plausibel():
    w = rk.wetter_synthetisch(2025)
    assert w["ghi_w_m2"].sum() / 1000 == pytest.approx(sum(rk.Standort().globalstrahlung_monat), rel=0.03)
    sued = rk.pv_ertrag_stuendlich(w, rk.Anlage(leistung_kwp=1))["pv_kwh"].sum()
    ost = rk.pv_ertrag_stuendlich(w, rk.Anlage(leistung_kwp=1, azimut_grad=-90))["pv_kwh"].sum()
    nord = rk.pv_ertrag_stuendlich(w, rk.Anlage(leistung_kwp=1, azimut_grad=180))["pv_kwh"].sum()
    assert 850 < sued < 1100
    assert nord < ost < sued


def test_temperatur_senkt_ertrag():
    w = rk.wetter_synthetisch(2025)
    normal = rk.pv_ertrag_stuendlich(w, rk.Anlage(temp_koeff_prozent_pro_k=-0.35))["pv_kwh"].sum()
    warm = w.assign(temp_c=w["temp_c"] + 10)
    heiss = rk.pv_ertrag_stuendlich(warm, rk.Anlage(temp_koeff_prozent_pro_k=-0.35))["pv_kwh"].sum()
    assert heiss < normal


def test_ostanlage_erzeugt_morgens_mehr():
    w = rk.wetter_synthetisch(2025)
    ost = rk.pv_ertrag_stuendlich(w, rk.Anlage(azimut_grad=-90))["pv_kwh"]
    west = rk.pv_ertrag_stuendlich(w, rk.Anlage(azimut_grad=90))["pv_kwh"]
    morgens = ost.index.hour < 11
    assert ost[morgens].sum() > west[morgens].sum()


def test_wirtschaftlichkeit_amortisation(last):
    e = rk.simulation(last)
    wi = e.wirtschaft
    assert 0.05 < wi["lcoe_eur_kwh"] < 0.4
    assert 5 < wi["amortisation_jahre"] < 20
    assert wi["amortisation_dynamisch_jahre"] > wi["amortisation_jahre"]
    # sehr teure Anlage amortisiert sich nicht
    teuer = rk.wirtschaftlichkeit(e.kennzahlen, rk.Anlage(), rk.Speicher(),
                                  rk.Kosten(invest_pv_eur_pro_kwp=20000))
    assert np.isnan(teuer["amortisation_jahre"])


def test_lastgenerator_e_auto():
    ohne = rk.lastprofil_generieren(2025, e_auto_km_pro_jahr=0)
    mit = rk.lastprofil_generieren(2025, e_auto_km_pro_jahr=15000, e_auto_verbrauch_kwh_100km=18)
    assert mit.sum() - ohne.sum() == pytest.approx(15000 * 0.18, rel=1e-6)
    assert len(ohne) == 35040


@pytest.mark.parametrize("inhalt, meldung", [
    ("zeit;wert\n2025-01-01 00:00;0,1\n", "fehlen"),
    ("zeitstempel,verbrauch_kwh\n2025-01-01 00:00,0.1\n", "Semikolon"),
    ("zeitstempel;verbrauch_kwh\n01.01.2025 00:00;0,1\n01.01.2025 00:15;0,1\n", "Zeitstempel"),
    ("zeitstempel;verbrauch_kwh\n2025-01-01 00:00;0,1\n2025-01-01 01:00;0,1\n2025-01-01 02:00;0,1\n", "15-Minuten"),
    ("", "CSV"),
])
def test_csv_fehler_haben_klare_meldung(inhalt, meldung):
    with pytest.raises(rk.EingabeFehler, match=meldung):
        rk.lastprofil_aus_csv(io.BytesIO(inhalt.encode()))


def test_csv_warnungen_luecken_und_negativ():
    zeilen = ["zeitstempel;verbrauch_kwh", "2025-01-01 00:00;0,1", "2025-01-01 00:15;-0,2",
              "2025-01-01 00:45;0,1", "2025-01-01 00:45;0,1", "2025-01-01 01:00;0,1"]
    s, w = rk.lastprofil_aus_csv(io.BytesIO("\n".join(zeilen).encode()))
    assert len(s) == 5 and (s >= 0).all()
    text = " ".join(w)
    assert "fehlen" in text and "negative" in text and "doppelte" in text


def test_parameterpruefung():
    with pytest.raises(rk.EingabeFehler, match="Neigung"):
        rk.pruefe_parameter(rk.Anlage(neigung_grad=120), rk.Speicher())
    with pytest.raises(rk.EingabeFehler, match="wirkungsgrad"):
        rk.pruefe_parameter(rk.Anlage(), rk.Speicher(wirkungsgrad_prozent=30))


def test_csv_einzelner_textwert_wird_aufgefuellt():
    zeilen = ["zeitstempel;verbrauch_kwh", "2025-01-01 00:00;0,1", "2025-01-01 00:15;abc", "2025-01-01 00:30;0,3"]
    s, w = rk.lastprofil_aus_csv(io.BytesIO("\n".join(zeilen).encode()))
    assert s.tolist() == pytest.approx([0.1, 0.2, 0.3])
    assert any("keine Zahl" in x for x in w)


def test_standort_aus_plz():
    kassel = rk.standort_aus_plz("34117")
    assert kassel.name == "Raum Kassel"
    assert sum(kassel.globalstrahlung_monat) == pytest.approx(sum(rk.Standort().globalstrahlung_monat), rel=0.01)
    muenchen = rk.standort_aus_plz(" 80331 ")
    kiel = rk.standort_aus_plz("24103")
    assert muenchen.breitengrad < 49 and kiel.breitengrad > 54
    assert sum(kiel.globalstrahlung_monat) < sum(kassel.globalstrahlung_monat) < sum(muenchen.globalstrahlung_monat)
    w_m = rk.wetter_synthetisch(2025, muenchen)
    w_k = rk.wetter_synthetisch(2025, kiel)
    e_m = rk.pv_ertrag_stuendlich(w_m, rk.Anlage(leistung_kwp=1), muenchen)["pv_kwh"].sum()
    e_k = rk.pv_ertrag_stuendlich(w_k, rk.Anlage(leistung_kwp=1), kiel)["pv_kwh"].sum()
    assert e_m > e_k


@pytest.mark.parametrize("plz, meldung", [("3411", "5 Ziffern"), ("abcde", "5 Ziffern"),
                                          ("05123", "nicht vergeben"), ("", "5 Ziffern")])
def test_plz_fehler(plz, meldung):
    with pytest.raises(rk.EingabeFehler, match=meldung):
        rk.standort_aus_plz(plz)


def test_alle_plz_regionen_in_deutschland():
    for name, breite, laenge in rk.PLZ_REGIONEN.values():
        assert 47.2 < breite < 55.1 and 5.8 < laenge < 15.1, name


def test_eigene_gesamtpreise(last):
    e = rk.simulation(last)
    kosten = rk.Kosten(preis_pv_gesamt_eur=11000, preis_speicher_gesamt_eur=5000,
                       sonstige_kosten_eur=1500, einspeiseverguetung_eur_kwh=0.06)
    wi = rk.wirtschaftlichkeit(e.kennzahlen, rk.Anlage(), rk.Speicher(), kosten)
    assert wi["invest_pv_eur"] == 11000 and wi["invest_speicher_eur"] == 5000
    assert wi["invest_sonstiges_eur"] == 1500 and wi["invest_eur"] == 17500
    # Ohne Gesamtpreise gelten die Richtwerte, sonstige Kosten 0
    std = e.wirtschaft
    assert std["invest_eur"] == pytest.approx(10 * 1300 + 10 * 400)
    assert std["invest_sonstiges_eur"] == 0
    # niedrigere Einspeisevergütung -> weniger Ersparnis
    weniger = rk.wirtschaftlichkeit(e.kennzahlen, rk.Anlage(), rk.Speicher(),
                                    rk.Kosten(einspeiseverguetung_eur_kwh=0.0))
    assert weniger["ersparnis_jahr1_eur"] < std["ersparnis_jahr1_eur"]


def test_negative_preise_werden_abgelehnt():
    with pytest.raises(rk.EingabeFehler, match="Speichers"):
        rk.pruefe_parameter(rk.Anlage(), rk.Speicher(), rk.Kosten(preis_speicher_gesamt_eur=-1))
    with pytest.raises(rk.EingabeFehler, match="Einspeisevergütung"):
        rk.pruefe_parameter(rk.Anlage(), rk.Speicher(), rk.Kosten(einspeiseverguetung_eur_kwh=-0.01))


@pytest.fixture(scope="module")
def optitabelle(last):
    return rk.optimieren(last, kwp_werte=[2, 6, 10, 14], speicher_werte=[0, 4, 8, 12])


def test_optimierung_raster_und_konsistenz(last, optitabelle):
    assert len(optitabelle) == 16
    # eine Zeile muss genau einer Einzelsimulation entsprechen
    z = optitabelle[(optitabelle.kwp == 10) & (optitabelle.speicher_kwh == 8)].iloc[0]
    e = rk.simulation(last, anlage=rk.Anlage(leistung_kwp=10), speicher=rk.Speicher(kapazitaet_kwh=8))
    assert z["autarkiegrad_prozent"] == pytest.approx(e.kennzahlen["autarkiegrad_prozent"], rel=1e-9)
    assert z["kapitalwert_eur"] == pytest.approx(e.wirtschaft["kapitalwert_eur"], rel=1e-9)
    assert z["amortisation_jahre"] == pytest.approx(e.wirtschaft["amortisation_jahre"], rel=1e-9)
    assert z["lcoe_eur_kwh"] == pytest.approx(e.wirtschaft["lcoe_eur_kwh"], rel=1e-9)
    assert z["eigenverbrauchsquote_prozent"] == pytest.approx(e.kennzahlen["eigenverbrauchsquote_prozent"], rel=1e-9)


def test_bewerten_paare_gleich_wie_raster(last, optitabelle):
    b = rk.bewerten(last, rk.Anlage(), rk.Speicher(), rk.Kosten(), rk.Standort(), [2, 14, 6], [12, 0, 4])
    for _, z in b.iterrows():
        o = optitabelle[(optitabelle.kwp == z.kwp) & (optitabelle.speicher_kwh == z.speicher_kwh)].iloc[0]
        assert z["kapitalwert_eur"] == pytest.approx(o["kapitalwert_eur"], rel=1e-9)


def test_e_auto_raster_gleich_wie_einzeln(last):
    raster = rk.e_auto_raster(last, [0, 20000], rk.Anlage(), rk.Speicher(), rk.Kosten(), rk.Standort(),
                              [4, 8], [0, 6], ladebeginn_h=12)
    mit_auto = last + rk.e_auto_last(last.index, 20000, 18.0, 11.0, 12)
    einzeln = rk.optimieren(mit_auto, kwp_werte=[4, 8], speicher_werte=[0, 6])
    teil = raster[raster.km_pro_jahr == 20000].reset_index(drop=True)
    assert np.allclose(teil["kapitalwert_eur"], einzeln["kapitalwert_eur"], rtol=1e-9)


def test_vorschlag_ziele(optitabelle):
    w = rk.vorschlag_waehlen(optitabelle, "kapitalwert")
    a = rk.vorschlag_waehlen(optitabelle, "ausgewogen")
    u = rk.vorschlag_waehlen(optitabelle, "autarkie")
    assert w["kapitalwert_eur"] == optitabelle["kapitalwert_eur"].max()
    assert a["kapitalwert_eur"] >= rk.ANTEIL_AUSGEWOGEN * w["kapitalwert_eur"] - 1e-9
    assert w["autarkiegrad_prozent"] <= a["autarkiegrad_prozent"] <= u["autarkiegrad_prozent"]
    assert u["kapitalwert_eur"] >= 0
    with pytest.raises(rk.EingabeFehler):
        rk.vorschlag_waehlen(optitabelle, "gibtsnicht")


def test_beratung_liefert_hinweise(optitabelle):
    v = rk.vorschlag_waehlen(optitabelle, "autarkie")
    hinweise = rk.beratung(optitabelle, v, 4000)
    assert hinweise and all(isinstance(h, str) for h in hinweise)
    teuer = optitabelle.assign(kapitalwert_eur=-1.0)
    assert "lohnt sich keine" in rk.beratung(teuer, teuer.iloc[0], 4000)[0]


def test_angebot_wird_pro_einheit_umgerechnet():
    k = rk.preise_pro_einheit(rk.Anlage(leistung_kwp=8), rk.Speicher(kapazitaet_kwh=5),
                              rk.Kosten(preis_pv_gesamt_eur=12000, preis_speicher_gesamt_eur=3000))
    assert k.invest_pv_eur_pro_kwp == 1500 and k.invest_speicher_eur_pro_kwh == 600
    assert k.preis_pv_gesamt_eur is None and k.preis_speicher_gesamt_eur is None


def test_e_auto_last_passt_zu_generator():
    ohne = rk.lastprofil_generieren(2025, e_auto_km_pro_jahr=0)
    mit = rk.lastprofil_generieren(2025, e_auto_km_pro_jahr=10000, e_auto_ladebeginn_h=18)
    auto = rk.e_auto_last(ohne.index, 10000, 18.0, 11.0, 18)
    assert np.allclose(mit, ohne + auto)
    assert auto.sum() == pytest.approx(1800, rel=1e-6)
    # Laden beginnt um 18 Uhr, mittags nichts
    assert auto[auto.index.hour == 12].sum() == 0
    assert rk.e_auto_last(ohne.index, 0).sum() == 0


def test_grenznutzen_und_optimum(optitabelle):
    g = rk.grenznutzen(optitabelle, "kwp", 4)
    assert list(g["kwp"]) == [2, 6, 10, 14]
    opt = rk.optimum_grenze(optitabelle, "kwp", 4)
    # bis zum Optimum ist der Zusatzgewinn positiv, danach negativ
    nach = g[g["kwp"] > opt]["zusatzgewinn_pro_einheit_eur"]
    vor = g[(g["kwp"] <= opt)]["zusatzgewinn_pro_einheit_eur"].dropna()
    assert (nach < 0).all() and (vor > 0).all()
    # Rasterwert wird auf den nächsten vorhandenen Wert gerundet
    assert rk.optimum_grenze(optitabelle, "kwp", 4.4) == opt


def test_mehr_autofahren_vergroessert_optimum(last):
    v = rk.e_auto_vergleich(last, [0, 30000], rk.Anlage(), rk.Speicher(), rk.Kosten(), rk.Standort(),
                            [2, 6, 10, 14, 18], [0, 6, 12], ladebeginn_h=12)
    assert v["kwp"].iloc[1] > v["kwp"].iloc[0]
    assert v["verbrauch_kwh"].iloc[1] - v["verbrauch_kwh"].iloc[0] == pytest.approx(5400, rel=1e-3)


def test_ertrag_nach_ausrichtung():
    k = rk.ertrag_nach_ausrichtung(azimut_werte=[-90, 0, 90, 180], neigung_werte=[0, 30, 90])
    bester = k.loc[k["anteil_prozent"].idxmax()]
    assert bester["azimut_grad"] == 0 and bester["neigung_grad"] == 30
    wert = lambda az, ng: k[(k.azimut_grad == az) & (k.neigung_grad == ng)]["anteil_prozent"].iloc[0]
    assert wert(180, 30) < wert(-90, 30) < 100
    assert wert(0, 0) == pytest.approx(wert(180, 0))   # waagerecht: Richtung egal
    assert rk.himmelsrichtung(0) == "Süd" and rk.himmelsrichtung(-90) == "Ost" and rk.himmelsrichtung(180) == "Nord"
