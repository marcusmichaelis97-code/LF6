"""
Rechenkern für die PV- und Batteriespeicher-Simulation (LF10 Web-App).

Reines Python mit NumPy und Pandas, ohne Streamlit. Die App ruft nur diese
Funktionen auf, dadurch lässt sich der Kern einzeln testen.

Ablauf
------
1. wetter_synthetisch()        stündliche Einstrahlung (W/m²) und Lufttemperatur (°C)
2. pv_ertrag_stuendlich()      stündliche PV-Erzeugung mit Ausrichtung, Neigung, Temperatur
3. auf_viertelstunden()        PV-Erzeugung auf das 15-Minuten-Raster bringen
4. lastprofil_aus_csv()        Verbrauch aus der CSV (siehe beispieldaten/CSV-Format.md)
   lastprofil_generieren()     oder Verbrauch aus Grundlast, Spitzen und E-Auto erzeugen
5. energiebilanz()             chronologische 15-Minuten-Bilanz mit Batterie und Verlusten
6. kennzahlen()                Autarkiegrad, Eigenverbrauchsquote, Vollzyklen ...
7. wirtschaftlichkeit()        Stromgestehungskosten und Amortisation
simulation() fasst die Schritte 1 bis 7 in einem Aufruf zusammen.

Alle Annahmen sind im Code mit "ANNAHME" markiert und in ANNAHMEN.md gesammelt.

Konventionen
------------
* Zeit: MEZ (UTC+1) ohne Sommerzeit, Zeitstempel = Beginn des Intervalls.
* Azimut der Module: 0° = Süd, -90° = Ost, +90° = West (wie PVGIS).
* Neigung: 0° = waagerecht, 90° = senkrecht.
* Energien in kWh je Intervall, Leistungen in kW.
"""

from __future__ import annotations

import io
from dataclasses import dataclass, field, replace

import numpy as np
import pandas as pd

VIERTELSTUNDE_H = 0.25          # Länge eines Zeitschritts in Stunden
UTC_OFFSET_H = 1                # MEZ


class EingabeFehler(ValueError):
    """Fehler mit einer verständlichen deutschen Meldung für die App (st.error)."""


# ---------------------------------------------------------------------------
# Parameter
# ---------------------------------------------------------------------------

@dataclass
class Standort:
    breitengrad: float = 51.0     # ANNAHME: Mitte Deutschlands (Raum Kassel)
    laengengrad: float = 9.5
    name: str = "Raum Kassel"
    # ANNAHME: mittlere monatliche Globalstrahlung in kWh/m² (Jan..Dez), grob nach
    # DWD-Mittelwerten für Mitteldeutschland, Summe rund 1.040 kWh/m² im Jahr.
    globalstrahlung_monat: tuple = (20, 35, 75, 115, 150, 155, 160, 135, 95, 55, 25, 15)
    # ANNAHME: mittlere Lufttemperatur je Monat in °C (Jan..Dez)
    temperatur_monat: tuple = (0.5, 1.5, 5.0, 9.0, 13.5, 16.5, 18.5, 18.0, 14.0, 9.5, 5.0, 2.0)
    tagesgang_temperatur_k: float = 5.0   # ANNAHME: ±5 K zwischen Nacht und 15 Uhr
    albedo: float = 0.2                   # ANNAHME: Bodenreflexion (Wiese)


# ANNAHME: Standort aus den ersten zwei Ziffern der PLZ (Leitregion). Koordinaten der
# jeweils größten Stadt der Region, genau genug für die Sonneneinstrahlung (±50 km).
PLZ_REGIONEN = {
    "01": ("Dresden", 51.05, 13.74), "02": ("Bautzen/Görlitz", 51.18, 14.43),
    "03": ("Cottbus", 51.76, 14.33), "04": ("Leipzig", 51.34, 12.37),
    "06": ("Halle (Saale)", 51.48, 11.97), "07": ("Gera/Jena", 50.88, 12.08),
    "08": ("Zwickau/Plauen", 50.72, 12.49), "09": ("Chemnitz", 50.83, 12.92),
    "10": ("Berlin", 52.52, 13.40), "12": ("Berlin", 52.45, 13.45), "13": ("Berlin", 52.57, 13.35),
    "14": ("Potsdam", 52.40, 13.06), "15": ("Frankfurt (Oder)", 52.35, 14.55),
    "16": ("Eberswalde/Oranienburg", 52.83, 13.82), "17": ("Neubrandenburg", 53.56, 13.26),
    "18": ("Rostock", 54.09, 12.13), "19": ("Schwerin", 53.63, 11.41),
    "20": ("Hamburg", 53.55, 10.00), "21": ("Lüneburg/Hamburg-Harburg", 53.25, 10.41),
    "22": ("Hamburg", 53.60, 10.05), "23": ("Lübeck", 53.87, 10.69), "24": ("Kiel", 54.32, 10.13),
    "25": ("Westküste Schleswig-Holstein", 54.20, 9.20), "26": ("Oldenburg/Ostfriesland", 53.30, 7.80),
    "27": ("Bremerhaven/Cuxhaven", 53.54, 8.58), "28": ("Bremen", 53.08, 8.80),
    "29": ("Celle", 52.62, 10.08), "30": ("Hannover", 52.37, 9.73), "31": ("Hildesheim", 52.15, 9.95),
    "32": ("Herford/Minden", 52.12, 8.67), "33": ("Bielefeld/Paderborn", 51.95, 8.60),
    "34": ("Kassel", 51.32, 9.50), "35": ("Gießen/Marburg", 50.58, 8.68), "36": ("Fulda", 50.55, 9.68),
    "37": ("Göttingen", 51.54, 9.93), "38": ("Braunschweig", 52.27, 10.52),
    "39": ("Magdeburg", 52.13, 11.63), "40": ("Düsseldorf", 51.23, 6.78),
    "41": ("Mönchengladbach", 51.19, 6.44), "42": ("Wuppertal", 51.26, 7.15),
    "44": ("Dortmund", 51.51, 7.47), "45": ("Essen", 51.46, 7.01), "46": ("Oberhausen/Bocholt", 51.60, 6.80),
    "47": ("Duisburg/Krefeld", 51.40, 6.65), "48": ("Münster", 51.96, 7.63), "49": ("Osnabrück", 52.28, 8.05),
    "50": ("Köln", 50.94, 6.96), "51": ("Köln/Bergisch Gladbach", 50.99, 7.13), "52": ("Aachen", 50.78, 6.08),
    "53": ("Bonn", 50.73, 7.10), "54": ("Trier", 49.75, 6.64), "55": ("Mainz/Bad Kreuznach", 49.90, 7.90),
    "56": ("Koblenz", 50.36, 7.59), "57": ("Siegen", 50.87, 8.02), "58": ("Hagen", 51.36, 7.47),
    "59": ("Hamm/Arnsberg", 51.60, 7.90), "60": ("Frankfurt am Main", 50.11, 8.68),
    "61": ("Bad Homburg/Friedberg", 50.30, 8.70), "63": ("Offenbach/Aschaffenburg", 50.00, 9.00),
    "64": ("Darmstadt", 49.87, 8.65), "65": ("Wiesbaden", 50.08, 8.24), "66": ("Saarbrücken", 49.24, 7.00),
    "67": ("Ludwigshafen/Kaiserslautern", 49.45, 7.90), "68": ("Mannheim", 49.49, 8.47),
    "69": ("Heidelberg", 49.40, 8.69), "70": ("Stuttgart", 48.78, 9.18),
    "71": ("Ludwigsburg/Böblingen", 48.80, 9.10), "72": ("Tübingen/Reutlingen", 48.50, 9.10),
    "73": ("Esslingen/Göppingen", 48.70, 9.65), "74": ("Heilbronn", 49.14, 9.22), "75": ("Pforzheim", 48.89, 8.70),
    "76": ("Karlsruhe", 49.01, 8.40), "77": ("Offenburg", 48.47, 7.94),
    "78": ("Villingen-Schwenningen/Konstanz", 47.90, 8.60), "79": ("Freiburg im Breisgau", 47.99, 7.85),
    "80": ("München", 48.14, 11.58), "81": ("München", 48.12, 11.60), "82": ("Starnberg/Garmisch", 47.80, 11.20),
    "83": ("Rosenheim", 47.86, 12.12), "84": ("Landshut", 48.54, 12.15), "85": ("Ingolstadt/Freising", 48.60, 11.50),
    "86": ("Augsburg", 48.37, 10.90), "87": ("Kempten", 47.73, 10.31), "88": ("Ravensburg/Friedrichshafen", 47.78, 9.61),
    "89": ("Ulm", 48.40, 9.99), "90": ("Nürnberg", 49.45, 11.08), "91": ("Erlangen/Ansbach", 49.50, 10.80),
    "92": ("Amberg/Weiden", 49.50, 12.00), "93": ("Regensburg", 49.01, 12.10), "94": ("Passau", 48.57, 13.43),
    "95": ("Bayreuth/Hof", 50.00, 11.70), "96": ("Bamberg/Coburg", 49.95, 10.90), "97": ("Würzburg", 49.79, 9.95),
    "98": ("Suhl", 50.61, 10.69), "99": ("Erfurt", 50.98, 11.03),
}


def standort_aus_plz(plz) -> Standort:
    """Standort (Koordinaten und Globalstrahlung) aus einer deutschen Postleitzahl.

    ANNAHME: Die Globalstrahlung ändert sich mit dem Ort vereinfacht linear:
    -3 % je Breitengrad nach Norden und +0,5 % je Längengrad nach Osten, bezogen auf
    Kassel (51° N, 9,5° O). Das ergibt grob die DWD-Karte: Kiel rund 930, Berlin rund
    1.010, Freiburg und München rund 1.120 kWh/m² im Jahr. Die Monatstemperaturen
    bleiben gleich.
    """
    text = str(plz).strip()
    if not (len(text) == 5 and text.isdigit()):
        raise EingabeFehler("Bitte eine deutsche Postleitzahl mit genau 5 Ziffern eingeben, z. B. 34117.")
    region = PLZ_REGIONEN.get(text[:2])
    if region is None:
        raise EingabeFehler(f"Die Postleitzahl {text} gibt es nicht (Bereich {text[:2]}xxx ist nicht vergeben).")
    name, breite, laenge = region
    basis = Standort()
    faktor = 1 - 0.03 * (breite - basis.breitengrad) + 0.005 * (laenge - basis.laengengrad)
    return Standort(breitengrad=breite, laengengrad=laenge, name=f"Raum {name}",
                    globalstrahlung_monat=tuple(round(g * faktor, 1) for g in basis.globalstrahlung_monat))


@dataclass
class Anlage:
    leistung_kwp: float = 10.0
    azimut_grad: float = 0.0              # 0 = Süd
    neigung_grad: float = 30.0
    temp_koeff_prozent_pro_k: float = -0.35   # Leistungs-Temperaturkoeffizient
    noct_grad: float = 45.0               # ANNAHME: typische NOCT kristalliner Module
    systemverluste_prozent: float = 14.0  # ANNAHME: Wechselrichter, Kabel, Verschmutzung


@dataclass
class Speicher:
    kapazitaet_kwh: float = 10.0          # nutzbare Brutto-Kapazität
    wirkungsgrad_prozent: float = 90.0    # Rundlauf-Wirkungsgrad (Laden + Entladen)
    # ANNAHME: maximale Lade-/Entladeleistung = 0,5 C, also halbe Kapazität je Stunde
    max_leistung_kw: float | None = None
    soc_min_prozent: float = 10.0         # ANNAHME: Tiefentladeschutz
    soc_start_prozent: float = 10.0       # ANNAHME: Speicher startet leer (am Minimum)

    @property
    def eta_laden(self) -> float:
        # ANNAHME: Verluste je zur Hälfte auf Laden und Entladen verteilt (Wurzel)
        return float(np.sqrt(self.wirkungsgrad_prozent / 100))

    @property
    def eta_entladen(self) -> float:
        return self.eta_laden

    @property
    def leistung_kw(self) -> float:
        if self.max_leistung_kw is not None:
            return self.max_leistung_kw
        return 0.5 * self.kapazitaet_kwh


@dataclass
class Kosten:
    strompreis_eur_kwh: float = 0.37          # ANNAHME: Ø Haushaltsstrom 2026 laut BDEW (Aug. 2026)
    einspeiseverguetung_eur_kwh: float = 0.077  # ANNAHME: EEG Teileinspeisung bis 10 kWp, Inbetriebnahme ab 1.8.2026
    invest_pv_eur_pro_kwp: float = 1300.0     # ANNAHME: Marktmitte 2026 (1.000-1.600 €/kWp), schlüsselfertig
    invest_speicher_eur_pro_kwh: float = 400.0  # ANNAHME: Marktmitte 2026 (300-500 €/kWh), installiert
    # Eigene Angebotspreise: Wenn gesetzt, ersetzen sie die Richtwerte pro kWp bzw. kWh.
    preis_pv_gesamt_eur: float | None = None
    preis_speicher_gesamt_eur: float | None = None
    sonstige_kosten_eur: float = 0.0          # z. B. Zählerschrank, Gerüst, Wallbox
    betriebskosten_prozent_pro_jahr: float = 1.5  # ANNAHME: vom Invest (Versicherung, Wartung)
    nutzungsdauer_jahre: int = 20
    zinssatz_prozent: float = 3.0             # ANNAHME: Kalkulationszins für LCOE
    strompreissteigerung_prozent: float = 2.0  # ANNAHME
    degradation_prozent_pro_jahr: float = 0.5  # ANNAHME: Modulalterung


# ---------------------------------------------------------------------------
# Eingabeprüfung
# ---------------------------------------------------------------------------

def pruefe_parameter(anlage: Anlage, speicher: Speicher, kosten: Kosten | None = None) -> None:
    """Wirft EingabeFehler mit einer verständlichen Meldung, wenn ein Wert nicht passt."""
    fehler = []
    if not 0 < anlage.leistung_kwp <= 1000:
        fehler.append("Die PV-Leistung muss größer als 0 und höchstens 1.000 kWp sein.")
    if not -180 <= anlage.azimut_grad <= 180:
        fehler.append("Der Azimut muss zwischen -180° und +180° liegen (0° = Süd, -90° = Ost, +90° = West).")
    if not 0 <= anlage.neigung_grad <= 90:
        fehler.append("Die Neigung muss zwischen 0° (waagerecht) und 90° (senkrecht) liegen.")
    if not -1.0 <= anlage.temp_koeff_prozent_pro_k <= 0:
        fehler.append("Der Temperaturkoeffizient liegt üblich zwischen -1,0 und 0 %/K (z. B. -0,35).")
    if not 0 <= anlage.systemverluste_prozent < 100:
        fehler.append("Die Systemverluste müssen zwischen 0 und 100 % liegen.")
    if speicher.kapazitaet_kwh < 0:
        fehler.append("Die Speicherkapazität darf nicht negativ sein.")
    if not 50 <= speicher.wirkungsgrad_prozent <= 100:
        fehler.append("Der Speicherwirkungsgrad muss zwischen 50 und 100 % liegen.")
    if not 0 <= speicher.soc_min_prozent < 100:
        fehler.append("Der minimale Ladestand muss zwischen 0 und 100 % liegen.")
    if speicher.max_leistung_kw is not None and speicher.max_leistung_kw < 0:
        fehler.append("Die Speicherleistung darf nicht negativ sein.")
    if kosten is not None:
        if kosten.strompreis_eur_kwh <= 0:
            fehler.append("Der Strompreis muss größer als 0 sein.")
        if kosten.nutzungsdauer_jahre < 1:
            fehler.append("Die Nutzungsdauer muss mindestens 1 Jahr sein.")
        if kosten.einspeiseverguetung_eur_kwh < 0:
            fehler.append("Die Einspeisevergütung darf nicht negativ sein.")
        for wert, text in ((kosten.preis_pv_gesamt_eur, "Der Preis der PV-Anlage"),
                           (kosten.preis_speicher_gesamt_eur, "Der Preis des Speichers"),
                           (kosten.sonstige_kosten_eur, "Die sonstigen Kosten")):
            if wert is not None and wert < 0:
                fehler.append(f"{text} darf nicht negativ sein.")
        if kosten.preis_pv_gesamt_eur is not None and kosten.preis_pv_gesamt_eur == 0:
            fehler.append("Der Preis der PV-Anlage muss größer als 0 € sein.")
    if fehler:
        raise EingabeFehler("\n".join(fehler))


# ---------------------------------------------------------------------------
# 1. Sonnenstand und Wetter
# ---------------------------------------------------------------------------

def sonnenstand(zeit: pd.DatetimeIndex, standort: Standort, mitte_intervall_h: float = 0.5) -> pd.DataFrame:
    """Sonnenstand nach Spencer (1971). Gibt cos(Zenit), Sonnenazimut (0 = Süd, West positiv)
    und die extraterrestrische Strahlung senkrecht zur Sonne (W/m²) zurück.

    mitte_intervall_h: der Sonnenstand wird in der Mitte des Intervalls berechnet
    (bei Stundenwerten 0,5 h nach dem Zeitstempel).
    """
    tag = zeit.dayofyear.to_numpy()
    stunde = zeit.hour.to_numpy() + zeit.minute.to_numpy() / 60 + mitte_intervall_h
    b = 2 * np.pi * (tag - 1) / 365
    zeitgleichung_min = 229.18 * (0.000075 + 0.001868 * np.cos(b) - 0.032077 * np.sin(b)
                                  - 0.014615 * np.cos(2 * b) - 0.040849 * np.sin(2 * b))
    deklination = (0.006918 - 0.399912 * np.cos(b) + 0.070257 * np.sin(b)
                   - 0.006758 * np.cos(2 * b) + 0.000907 * np.sin(2 * b)
                   - 0.002697 * np.cos(3 * b) + 0.00148 * np.sin(3 * b))
    sonnenzeit = stunde + (4 * (standort.laengengrad - 15 * UTC_OFFSET_H) + zeitgleichung_min) / 60
    stundenwinkel = np.radians(15 * (sonnenzeit - 12))
    phi = np.radians(standort.breitengrad)

    cos_z = np.sin(phi) * np.sin(deklination) + np.cos(phi) * np.cos(deklination) * np.cos(stundenwinkel)
    cos_z = np.clip(cos_z, -1, 1)
    sin_z = np.sqrt(1 - cos_z ** 2)
    with np.errstate(invalid="ignore", divide="ignore"):
        cos_az = (cos_z * np.sin(phi) - np.sin(deklination)) / (sin_z * np.cos(phi))
    azimut = np.sign(stundenwinkel) * np.arccos(np.clip(np.nan_to_num(cos_az), -1, 1))
    e0 = 1367 * (1 + 0.033 * np.cos(2 * np.pi * tag / 365))
    return pd.DataFrame({"cos_zenit": cos_z, "azimut_rad": azimut, "e0_w_m2": e0}, index=zeit)


def wetter_synthetisch(jahr: int, standort: Standort | None = None, seed: int = 1) -> pd.DataFrame:
    """Erzeugt ein stündliches Wetterjahr (Globalstrahlung, Lufttemperatur).

    ANNAHME: Es liegen keine Messdaten vor. Daher wird ein Klarhimmel-Modell (Haurwitz)
    je Monat so skaliert, dass die Monatssummen der Globalstrahlung aus `standort`
    erreicht werden. Zufällige Tagesfaktoren (Seed, also reproduzierbar) erzeugen
    sonnige und bewölkte Tage. Die Temperatur folgt dem Monatsmittel plus Tagesgang.
    """
    standort = standort or Standort()
    zeit = pd.date_range(f"{jahr}-01-01", f"{jahr}-12-31 23:00", freq="h")
    sonne = sonnenstand(zeit, standort)
    cos_z = sonne["cos_zenit"].to_numpy()

    klarhimmel = np.where(cos_z > 0, 1098 * cos_z * np.exp(-0.057 / np.maximum(cos_z, 1e-3)), 0.0)

    rng = np.random.default_rng(seed)
    tage = zeit.normalize()
    tag_nr = (tage - tage[0]).days.to_numpy()
    tagesfaktor_roh = rng.uniform(0.15, 1.6, size=tag_nr.max() + 1)   # ANNAHME: Schwankung Tag zu Tag
    faktor = tagesfaktor_roh[tag_nr]

    ghi = np.zeros(len(zeit))
    monat = zeit.month.to_numpy()
    for m in range(1, 13):
        maske = monat == m
        roh = klarhimmel[maske] * faktor[maske]
        ziel_wh = standort.globalstrahlung_monat[m - 1] * 1000
        werte = roh * ziel_wh / roh.sum()
        # nicht heller als der klare Himmel, danach einmal nachskalieren
        werte = np.minimum(werte, klarhimmel[maske])
        werte = np.minimum(werte * ziel_wh / werte.sum(), klarhimmel[maske])
        ghi[maske] = werte

    # Temperatur: Monatsmittel zur Monatsmitte, dazwischen linear, plus Tagesgang (Maximum 15 Uhr)
    monatsmitte = np.array([15, 45, 74, 105, 135, 166, 196, 227, 258, 288, 319, 349])
    tag = zeit.dayofyear.to_numpy()
    t_mittel = np.interp(tag, monatsmitte, standort.temperatur_monat, period=365)
    stunde = zeit.hour.to_numpy() + 0.5
    temp = t_mittel + standort.tagesgang_temperatur_k * np.cos(2 * np.pi * (stunde - 15) / 24)

    return pd.DataFrame({"ghi_w_m2": ghi, "temp_c": temp}, index=zeit)


# ---------------------------------------------------------------------------
# 2. PV-Ertrag stündlich
# ---------------------------------------------------------------------------

def _diffusanteil_erbs(kt: np.ndarray) -> np.ndarray:
    """Diffusanteil der Globalstrahlung nach Erbs et al. (1982)."""
    return np.where(
        kt <= 0.22, 1 - 0.09 * kt,
        np.where(kt <= 0.8,
                 0.9511 - 0.1604 * kt + 4.388 * kt ** 2 - 16.638 * kt ** 3 + 12.336 * kt ** 4,
                 0.165))


def _strahlungsanteile(wetter: pd.DataFrame, standort: Standort) -> dict:
    """Sonnenstand und Aufteilung direkt/diffus nach Erbs. Hängt nicht von der
    Modulausrichtung ab und wird deshalb nur einmal je Wetter berechnet."""
    sonne = sonnenstand(wetter.index, standort)
    cos_z = sonne["cos_zenit"].to_numpy()
    ghi = wetter["ghi_w_m2"].to_numpy()
    e0h = sonne["e0_w_m2"].to_numpy() * np.maximum(cos_z, 0)

    with np.errstate(invalid="ignore", divide="ignore"):
        kt = np.clip(np.where(e0h > 0, ghi / e0h, 0), 0, 1)
    dhi = _diffusanteil_erbs(kt) * ghi
    sonne_hoch_genug = cos_z > 0.087            # Zenit < 85°, sonst nur diffus
    dni = np.where(sonne_hoch_genug, (ghi - dhi) / np.maximum(cos_z, 0.087), 0)
    dhi = np.where(sonne_hoch_genug, dhi, ghi)
    return {"cos_z": cos_z, "sin_z": np.sqrt(1 - cos_z ** 2), "azimut": sonne["azimut_rad"].to_numpy(),
            "ghi": ghi, "dni": dni, "dhi": dhi, "albedo": standort.albedo}


def _poa(anteile: dict, neigung_grad: float, azimut_grad: float) -> np.ndarray:
    """Einstrahlung auf die Modulebene (W/m²), isotrop nach Liu-Jordan."""
    beta, gamma = np.radians(neigung_grad), np.radians(azimut_grad)
    cos_theta = (anteile["cos_z"] * np.cos(beta)
                 + anteile["sin_z"] * np.sin(beta) * np.cos(anteile["azimut"] - gamma))
    poa = (anteile["dni"] * np.maximum(cos_theta, 0)
           + anteile["dhi"] * (1 + np.cos(beta)) / 2
           + anteile["ghi"] * anteile["albedo"] * (1 - np.cos(beta)) / 2)
    return np.maximum(poa, 0)


def einstrahlung_modulebene(wetter: pd.DataFrame, anlage: Anlage, standort: Standort) -> pd.Series:
    """Rechnet die Globalstrahlung auf die geneigte Modulebene um (W/m²).
    Aufteilung direkt/diffus nach Erbs, Umrechnung isotrop (Liu-Jordan)."""
    poa = _poa(_strahlungsanteile(wetter, standort), anlage.neigung_grad, anlage.azimut_grad)
    return pd.Series(poa, index=wetter.index, name="poa_w_m2")


def _pv_kw(poa: np.ndarray, temp_c: np.ndarray, anlage: Anlage) -> np.ndarray:
    """PV-Leistung aus Modulebenen-Einstrahlung und Lufttemperatur (NOCT-Modell)."""
    t_zelle = temp_c + (anlage.noct_grad - 20) / 800 * poa
    temp_faktor = 1 + anlage.temp_koeff_prozent_pro_k / 100 * (t_zelle - 25)
    return np.maximum(anlage.leistung_kwp * poa / 1000 * temp_faktor
                      * (1 - anlage.systemverluste_prozent / 100), 0)


def pv_ertrag_stuendlich(wetter: pd.DataFrame, anlage: Anlage, standort: Standort | None = None) -> pd.DataFrame:
    """Stündliche PV-Erzeugung in kWh (= mittlere Leistung in kW über die Stunde).

    P = kWp * E_Modul/1000 W/m² * (1 + TK * (T_Zelle - 25 °C)) * (1 - Systemverluste)
    T_Zelle = T_Luft + (NOCT - 20) / 800 * E_Modul   (NOCT-Modell)
    """
    standort = standort or Standort()
    poa = einstrahlung_modulebene(wetter, anlage, standort)
    t_zelle = wetter["temp_c"] + (anlage.noct_grad - 20) / 800 * poa
    temp_faktor = 1 + anlage.temp_koeff_prozent_pro_k / 100 * (t_zelle - 25)
    p_kw = (anlage.leistung_kwp * poa / 1000 * temp_faktor
            * (1 - anlage.systemverluste_prozent / 100)).clip(lower=0)
    return pd.DataFrame({"poa_w_m2": poa, "t_zelle_c": t_zelle, "pv_kwh": p_kw})


def auf_viertelstunden(stundenwerte: pd.Series) -> pd.Series:
    """Verteilt stündliche Energie gleichmäßig auf vier Viertelstunden.
    ANNAHME: Leistung innerhalb einer Stunde konstant."""
    index = pd.date_range(stundenwerte.index[0], periods=len(stundenwerte) * 4, freq="15min")
    return pd.Series(np.repeat(stundenwerte.to_numpy() / 4, 4), index=index, name=stundenwerte.name)


# ---------------------------------------------------------------------------
# 4. Lastprofil
# ---------------------------------------------------------------------------

def lastprofil_aus_csv(datei) -> tuple[pd.Series, list[str]]:
    """Liest die Verbrauchs-CSV (Format: beispieldaten/CSV-Format.md).

    `datei` darf ein Pfad, ein Dateiobjekt oder das Objekt aus st.file_uploader sein.
    Gibt (verbrauch_kwh je 15 min, Liste mit Warnungen) zurück. Schwere Fehler
    werfen EingabeFehler mit verständlicher Meldung.
    """
    warnungen: list[str] = []
    try:
        if hasattr(datei, "read"):
            roh = datei.read()
            text = roh.decode("utf-8-sig") if isinstance(roh, bytes) else roh
            df = pd.read_csv(io.StringIO(text), sep=";", decimal=",")
        else:
            df = pd.read_csv(datei, sep=";", decimal=",", encoding="utf-8-sig")
    except UnicodeDecodeError:
        raise EingabeFehler("Die Datei ist nicht UTF-8-kodiert. Bitte als 'CSV UTF-8' speichern.")
    except Exception as e:  # leere oder kaputte Datei
        raise EingabeFehler(f"Die Datei konnte nicht als CSV gelesen werden ({e}).")

    df.columns = [str(c).strip().lower() for c in df.columns]
    if len(df.columns) == 1 and "," in df.columns[0]:
        raise EingabeFehler("Die Datei nutzt Komma als Trennzeichen. Erwartet wird Semikolon (;), "
                            "z. B. 'CSV (Trennzeichen-getrennt)' aus deutschem Excel.")
    fehlend = {"zeitstempel", "verbrauch_kwh"} - set(df.columns)
    if fehlend:
        raise EingabeFehler(f"Spalte(n) {', '.join(sorted(fehlend))} fehlen. "
                            "Die Kopfzeile muss lauten: zeitstempel;verbrauch_kwh")

    zeit = pd.to_datetime(df["zeitstempel"], format="%Y-%m-%d %H:%M", errors="coerce")
    if zeit.isna().any():
        zeile = int(zeit.isna().to_numpy().argmax()) + 2
        raise EingabeFehler(f"Ungültiger Zeitstempel in Zeile {zeile}. Erwartet: JJJJ-MM-TT HH:MM")
    spalte = df["verbrauch_kwh"]
    if not pd.api.types.is_numeric_dtype(spalte):
        # ein einzelner Text-Wert macht die ganze Spalte zu Text, "0,1" dann selbst umwandeln
        spalte = spalte.astype(str).str.strip().str.replace(",", ".", regex=False)
    werte = pd.to_numeric(spalte, errors="coerce")
    if werte.isna().all():
        raise EingabeFehler("Die Spalte verbrauch_kwh enthält keine Zahlen. Dezimalzeichen muss Komma sein.")

    s = pd.Series(werte.to_numpy(), index=pd.DatetimeIndex(zeit), name="last_kwh").sort_index()

    if s.index.duplicated().any():
        n = int(s.index.duplicated().sum())
        warnungen.append(f"{n} doppelte Zeitstempel gefunden (Sommerzeit?). Es wird jeweils der erste Wert verwendet.")
        s = s[~s.index.duplicated(keep="first")]
    if s.isna().any():
        warnungen.append(f"{int(s.isna().sum())} Werte sind keine Zahl und wurden linear aufgefüllt.")
    if (s < 0).any():
        warnungen.append(f"{int((s < 0).sum())} negative Werte wurden auf 0 gesetzt.")
        s = s.clip(lower=0)

    abstand = s.index.to_series().diff().dropna()
    if len(abstand) == 0:
        raise EingabeFehler("Die Datei enthält zu wenige Zeilen.")
    if abstand.mode().iloc[0] != pd.Timedelta("15min"):
        raise EingabeFehler(f"Erwartet werden 15-Minuten-Werte, die Datei hat aber den Abstand {abstand.mode().iloc[0]}.")

    voll = pd.date_range(s.index[0], s.index[-1], freq="15min")
    if len(voll) != len(s) or not s.index.equals(voll):
        luecken = len(voll.difference(s.index))
        if luecken:
            warnungen.append(f"{luecken} Viertelstunden fehlen und wurden linear aufgefüllt.")
        s = s.reindex(voll)
    s = s.interpolate(limit_direction="both")

    if (s * 4 > 50).any():
        warnungen.append("Einzelne Werte entsprechen über 50 kW Leistung. Sind die Werte wirklich kWh je 15 Minuten (nicht kW oder Wh)?")
    tage = len(s) / 96
    if tage < 365:
        warnungen.append(f"Die Datei umfasst nur {tage:.0f} Tage. Jahreswerte werden hochgerechnet.")
    return s, warnungen


def lastprofil_generieren(jahr: int = 2025,
                          grundlast_kw: float = 0.15,
                          spitzenlast_kw: float = 1.5,
                          e_auto_km_pro_jahr: float = 0.0,
                          e_auto_verbrauch_kwh_100km: float = 18.0,
                          e_auto_ladeleistung_kw: float = 11.0,
                          e_auto_ladebeginn_h: float = 18.0) -> pd.Series:
    """Interaktiver Last-Generator für die Slider (Grundlast, Spitzen, E-Auto).

    ANNAHMEN: drei Tagesspitzen (7 Uhr 60 %, 12 Uhr 80 %, 19 Uhr 100 % der Spitzenlast)
    mit je etwa einer Stunde Breite; Winter 15 % mehr, Sommer 15 % weniger als im Mittel;
    das E-Auto lädt jeden Tag ab `e_auto_ladebeginn_h` mit voller Ladeleistung, bis die
    Tagesmenge (km/365 * Verbrauch) geladen ist.
    """
    zeit = pd.date_range(f"{jahr}-01-01", f"{jahr}-12-31 23:45", freq="15min")
    h = zeit.hour.to_numpy() + zeit.minute.to_numpy() / 60 + 0.125
    tag = zeit.dayofyear.to_numpy()

    spitzen = sum(g * np.exp(-0.5 * ((h - t) / 0.6) ** 2) for t, g in ((7, 0.6), (12, 0.8), (19, 1.0)))
    saison = 1 + 0.15 * np.cos(2 * np.pi * (tag - 15) / 365)
    p_kw = (grundlast_kw + spitzenlast_kw * spitzen) * saison

    basis = pd.Series(p_kw * VIERTELSTUNDE_H, index=zeit, name="last_kwh")
    return basis + e_auto_last(zeit, e_auto_km_pro_jahr, e_auto_verbrauch_kwh_100km,
                               e_auto_ladeleistung_kw, e_auto_ladebeginn_h)


def e_auto_last(zeit: pd.DatetimeIndex, km_pro_jahr: float, verbrauch_kwh_100km: float = 18.0,
                ladeleistung_kw: float = 11.0, ladebeginn_h: float = 18.0) -> pd.Series:
    """Ladeenergie des E-Autos je 15 Minuten (kWh) für beliebige Zeitstempel.
    Kann auch zu einer CSV-Last addiert werden.

    ANNAHME: Das Auto lädt jeden Tag ab `ladebeginn_h` mit voller Ladeleistung, bis die
    Tagesmenge (km/365 * Verbrauch) geladen ist. Keine Ladeverluste, kein PV-Überschussladen.
    """
    if km_pro_jahr <= 0 or ladeleistung_kw <= 0:
        return pd.Series(0.0, index=zeit, name="last_kwh")
    h = zeit.hour.to_numpy() + zeit.minute.to_numpy() / 60
    tagesbedarf = km_pro_jahr / 365 * verbrauch_kwh_100km / 100
    ladedauer_h = tagesbedarf / ladeleistung_kw
    seit_beginn = (h - ladebeginn_h) % 24
    anteil = np.clip((ladedauer_h - seit_beginn) / VIERTELSTUNDE_H, 0, 1)
    return pd.Series(ladeleistung_kw * anteil * VIERTELSTUNDE_H, index=zeit, name="last_kwh")


# ---------------------------------------------------------------------------
# 5. Energiebilanz mit Batterie
# ---------------------------------------------------------------------------

def energiebilanz(pv_kwh: pd.Series, last_kwh: pd.Series, speicher: Speicher) -> pd.DataFrame:
    """Chronologische Energiebilanz in 15-Minuten-Schritten.

    Regel (eigenverbrauchsoptimiert): PV deckt zuerst die Last, Überschuss lädt die
    Batterie, der Rest geht ins Netz. Fehlt Energie, entlädt erst die Batterie, dann
    kommt der Rest aus dem Netz. Die Batterie lädt nie aus dem Netz.

    Spalten (alle kWh je Intervall, außer soc):
      pv, last, direktverbrauch, laden (AC-seitig), entladen (AC-seitig),
      einspeisung, netzbezug, verlust_speicher, soc_kwh, soc_prozent
    """
    if not pv_kwh.index.equals(last_kwh.index):
        raise EingabeFehler("PV- und Lastzeitreihe haben nicht dieselben Zeitstempel.")
    pv = pv_kwh.to_numpy(dtype=float)
    last = last_kwh.to_numpy(dtype=float)
    n = len(pv)

    kap = speicher.kapazitaet_kwh
    soc_min = kap * speicher.soc_min_prozent / 100
    soc = max(kap * speicher.soc_start_prozent / 100, soc_min)
    p_max = speicher.leistung_kw * VIERTELSTUNDE_H        # kWh je Schritt
    eta_l, eta_e = speicher.eta_laden, speicher.eta_entladen

    laden = np.zeros(n)
    entladen = np.zeros(n)
    soc_verlauf = np.zeros(n)
    direkt = np.minimum(pv, last)
    rest = pv - last                                      # >0 Überschuss, <0 Bedarf

    if kap > 0:
        # Python-Listen statt NumPy-Einzelzugriffe: etwa doppelt so schnell in der Schleife
        rest_l = rest.tolist()
        laden_l, entladen_l, soc_l = [0.0] * n, [0.0] * n, [0.0] * n
        for i in range(n):
            r = rest_l[i]
            if r > 0:
                l = min(r, p_max, (kap - soc) / eta_l)
                soc += l * eta_l
                laden_l[i] = l
            elif r < 0:
                e = min(-r, p_max, (soc - soc_min) * eta_e)
                if e > 0:
                    soc -= e / eta_e
                    entladen_l[i] = e
            soc_l[i] = soc
        laden, entladen, soc_verlauf = np.array(laden_l), np.array(entladen_l), np.array(soc_l)

    einspeisung = np.maximum(rest, 0) - laden
    netzbezug = np.maximum(-rest, 0) - entladen
    verlust = laden * (1 - eta_l) + entladen * (1 / eta_e - 1)

    return pd.DataFrame({
        "pv": pv, "last": last, "direktverbrauch": direkt,
        "laden": laden, "entladen": entladen,
        "einspeisung": einspeisung, "netzbezug": netzbezug,
        "verlust_speicher": verlust,
        "soc_kwh": soc_verlauf,
        "soc_prozent": soc_verlauf / kap * 100 if kap > 0 else np.zeros(n),
    }, index=pv_kwh.index)


# ---------------------------------------------------------------------------
# 6. Kennzahlen
# ---------------------------------------------------------------------------

def kennzahlen(bilanz: pd.DataFrame, anlage: Anlage, speicher: Speicher) -> dict:
    """Energie-Kennzahlen, auf ein Jahr hochgerechnet, falls die Daten kürzer sind.

    Autarkiegrad        = (Last - Netzbezug) / Last
    Eigenverbrauchsquote = (PV - Einspeisung) / PV
      (Speicherverluste zählen als selbst verbraucht, so rechnet auch die HTW Berlin)
    """
    jahresfaktor = 8760 / (len(bilanz) * VIERTELSTUNDE_H)   # ANNAHME: lineare Hochrechnung
    s = bilanz.sum() * jahresfaktor
    pv, last = s["pv"], s["last"]
    return {
        "pv_kwh": pv,
        "last_kwh": last,
        "direktverbrauch_kwh": s["direktverbrauch"],
        "batterie_entladen_kwh": s["entladen"],
        "einspeisung_kwh": s["einspeisung"],
        "netzbezug_kwh": s["netzbezug"],
        "verlust_speicher_kwh": s["verlust_speicher"],
        "eigenverbrauch_kwh": pv - s["einspeisung"],
        "autarkiegrad_prozent": (last - s["netzbezug"]) / last * 100 if last > 0 else 0.0,
        "eigenverbrauchsquote_prozent": (pv - s["einspeisung"]) / pv * 100 if pv > 0 else 0.0,
        "spez_ertrag_kwh_kwp": pv / anlage.leistung_kwp,
        "vollzyklen": s["entladen"] / speicher.kapazitaet_kwh if speicher.kapazitaet_kwh > 0 else 0.0,
        "jahresfaktor": jahresfaktor,
    }


# ---------------------------------------------------------------------------
# 7. Wirtschaftlichkeit
# ---------------------------------------------------------------------------

def wirtschaftlichkeit(kz: dict, anlage: Anlage, speicher: Speicher, kosten: Kosten) -> dict:
    """Stromgestehungskosten (LCOE) und Amortisation.

    LCOE = (Invest + Summe Betriebskosten_t/(1+i)^t) / Summe PV-Erzeugung_t/(1+i)^t
    Ersparnis_t = (Last - Netzbezug)_t * Strompreis_t + Einspeisung_t * Vergütung - Betriebskosten
    Amortisation = Jahr, in dem die kumulierte Ersparnis den Invest erreicht (linear interpoliert).

    ANNAHMEN: kein Batterietausch in der Nutzungsdauer, Degradation mindert PV-Erzeugung,
    Eigenverbrauch und Einspeisung im gleichen Verhältnis, Vergütung konstant (EEG 20 Jahre).
    """
    invest_pv = (kosten.preis_pv_gesamt_eur if kosten.preis_pv_gesamt_eur is not None
                 else anlage.leistung_kwp * kosten.invest_pv_eur_pro_kwp)
    invest_sp = (kosten.preis_speicher_gesamt_eur if kosten.preis_speicher_gesamt_eur is not None
                 else speicher.kapazitaet_kwh * kosten.invest_speicher_eur_pro_kwh)
    invest_sonst = kosten.sonstige_kosten_eur
    invest = invest_pv + invest_sp + invest_sonst
    betrieb = invest * kosten.betriebskosten_prozent_pro_jahr / 100

    jahre = np.arange(1, kosten.nutzungsdauer_jahre + 1)
    alterung = (1 - kosten.degradation_prozent_pro_jahr / 100) ** (jahre - 1)
    abzins = (1 + kosten.zinssatz_prozent / 100) ** jahre
    preis = kosten.strompreis_eur_kwh * (1 + kosten.strompreissteigerung_prozent / 100) ** (jahre - 1)

    pv_t = kz["pv_kwh"] * alterung
    lcoe = (invest + (betrieb / abzins).sum()) / (pv_t / abzins).sum() if kz["pv_kwh"] > 0 else np.nan
    lcoe_nur_pv = ((invest_pv + (invest_pv * kosten.betriebskosten_prozent_pro_jahr / 100 / abzins).sum())
                   / (pv_t / abzins).sum()) if kz["pv_kwh"] > 0 else np.nan

    vermiedener_bezug = (kz["last_kwh"] - kz["netzbezug_kwh"]) * alterung
    ersparnis = (vermiedener_bezug * preis
                 + kz["einspeisung_kwh"] * alterung * kosten.einspeiseverguetung_eur_kwh
                 - betrieb)
    kumuliert = np.cumsum(ersparnis) - invest

    def _amortisation(kum: np.ndarray, jahreswerte: np.ndarray) -> float:
        if kum[-1] < 0:
            return np.nan                    # amortisiert sich nicht in der Nutzungsdauer
        k = int(np.argmax(kum >= 0))
        vorher = kum[k - 1] if k > 0 else -invest
        return k + (-vorher) / jahreswerte[k]

    tabelle = pd.DataFrame({
        "jahr": jahre,
        "strompreis_eur_kwh": preis,
        "ersparnis_eur": ersparnis,
        "kumuliert_eur": kumuliert,
        "kumuliert_abgezinst_eur": np.cumsum(ersparnis / abzins) - invest,
    }).set_index("jahr")

    return {
        "invest_eur": invest,
        "invest_pv_eur": invest_pv,
        "invest_speicher_eur": invest_sp,
        "invest_sonstiges_eur": invest_sonst,
        "betriebskosten_eur_jahr": betrieb,
        "lcoe_eur_kwh": lcoe,
        "lcoe_nur_pv_eur_kwh": lcoe_nur_pv,
        "ersparnis_jahr1_eur": ersparnis[0],
        "amortisation_jahre": _amortisation(kumuliert, ersparnis),
        "amortisation_dynamisch_jahre": _amortisation(tabelle["kumuliert_abgezinst_eur"].to_numpy(),
                                                       ersparnis / abzins),
        "gewinn_nach_nutzungsdauer_eur": kumuliert[-1],
        "kapitalwert_eur": tabelle["kumuliert_abgezinst_eur"].iloc[-1],
        "tabelle": tabelle,
    }


# ---------------------------------------------------------------------------
# Alles in einem Aufruf
# ---------------------------------------------------------------------------

@dataclass
class Ergebnis:
    bilanz: pd.DataFrame            # 15-Minuten-Werte
    pv_stuendlich: pd.DataFrame     # Einstrahlung, Zelltemperatur, PV-Ertrag je Stunde
    kennzahlen: dict
    wirtschaft: dict
    warnungen: list = field(default_factory=list)


def simulation(last_kwh: pd.Series,
               anlage: Anlage | None = None,
               speicher: Speicher | None = None,
               kosten: Kosten | None = None,
               standort: Standort | None = None,
               wetter: pd.DataFrame | None = None) -> Ergebnis:
    """Komplette Simulation für ein Lastprofil im 15-Minuten-Raster.
    Ohne `wetter` wird je Jahr des Lastprofils ein synthetisches Wetterjahr erzeugt."""
    anlage, speicher = anlage or Anlage(), speicher or Speicher()
    kosten, standort = kosten or Kosten(), standort or Standort()
    pruefe_parameter(anlage, speicher, kosten)

    pv_h, pv_15, warnungen = _pv_fuer_last(last_kwh, anlage, standort, wetter)
    bilanz = energiebilanz(pv_15, last_kwh, speicher)
    kz = kennzahlen(bilanz, anlage, speicher)
    wi = wirtschaftlichkeit(kz, anlage, speicher, kosten)
    return Ergebnis(bilanz, pv_h, kz, wi, warnungen)


def _pv_fuer_last(last_kwh: pd.Series, anlage: Anlage, standort: Standort,
                  wetter: pd.DataFrame | None = None):
    """PV-Erzeugung stündlich und passend zu den Zeitstempeln des Lastprofils."""
    if wetter is None:
        jahre = range(last_kwh.index[0].year, last_kwh.index[-1].year + 1)
        wetter = pd.concat([wetter_synthetisch(j, standort) for j in jahre])
    pv_h = pv_ertrag_stuendlich(wetter, anlage, standort)
    pv_15 = auf_viertelstunden(pv_h["pv_kwh"]).reindex(last_kwh.index)
    warnungen = []
    if pv_15.isna().any():
        warnungen.append("Für einen Teil der Zeitstempel gibt es keine Wetterdaten. Dort wird PV = 0 gesetzt.")
        pv_15 = pv_15.fillna(0)
    return pv_h, pv_15, warnungen


# ---------------------------------------------------------------------------
# 8. Optimierung der Anlagengröße
# ---------------------------------------------------------------------------

OPTIMIERUNGSZIELE = {
    "kapitalwert": "Wirtschaftlich: größter Gewinn über die Nutzungsdauer",
    "ausgewogen": "Ausgewogen: mehr Unabhängigkeit bei fast gleichem Gewinn",
    "autarkie": "Unabhängig: höchste Autarkie, solange sich die Anlage noch lohnt",
}
ANTEIL_AUSGEWOGEN = 0.8   # ANNAHME: "ausgewogen" darf 20 % des größten Gewinns kosten


def preise_pro_einheit(anlage: Anlage, speicher: Speicher, kosten: Kosten) -> Kosten:
    """Rechnet Gesamtpreise aus einem Angebot in Preise pro kWp bzw. kWh um.

    ANNAHME: Der Preis wächst linear mit der Größe. Ein Angebot über 13.000 € für
    10 kWp gilt also als 1.300 €/kWp, auch für 6 oder 14 kWp. Die sonstigen Kosten
    bleiben fest. Ohne Gesamtpreis bleiben die Richtwerte unverändert.
    """
    pv = kosten.invest_pv_eur_pro_kwp
    sp = kosten.invest_speicher_eur_pro_kwh
    if kosten.preis_pv_gesamt_eur is not None and anlage.leistung_kwp > 0:
        pv = kosten.preis_pv_gesamt_eur / anlage.leistung_kwp
    if kosten.preis_speicher_gesamt_eur is not None and speicher.kapazitaet_kwh > 0:
        sp = kosten.preis_speicher_gesamt_eur / speicher.kapazitaet_kwh
    return replace(kosten, invest_pv_eur_pro_kwp=pv, invest_speicher_eur_pro_kwh=sp,
                   preis_pv_gesamt_eur=None, preis_speicher_gesamt_eur=None)


def optimieren(last_kwh: pd.Series,
               anlage: Anlage | None = None,
               speicher: Speicher | None = None,
               kosten: Kosten | None = None,
               standort: Standort | None = None,
               kwp_werte=None,
               speicher_werte=None,
               fortschritt=None) -> pd.DataFrame:
    """Rechnet alle Kombinationen aus PV-Leistung und Speichergröße durch (Rastersuche).

    Ausrichtung, Neigung, Wirkungsgrad und Preise kommen aus den übergebenen Objekten.
    Preise müssen pro kWp bzw. kWh vorliegen (siehe preise_pro_einheit).
    Standardraster: 1 bis 20 kWp in 1-kWp-Schritten, 0 bis 15 kWh in 1-kWh-Schritten.
    `fortschritt(anteil)` wird nach jeder Zeile aufgerufen (für st.progress).

    Gibt eine Tabelle mit einer Zeile je Kombination zurück. Den Vorschlag wählt
    vorschlag_waehlen().
    """
    anlage, speicher = anlage or Anlage(), speicher or Speicher()
    kosten, standort = kosten or Kosten(), standort or Standort()
    pruefe_parameter(anlage, speicher, kosten)
    kwp_werte = np.arange(1, 21) if kwp_werte is None else np.asarray(kwp_werte, dtype=float)
    speicher_werte = np.arange(0, 16) if speicher_werte is None else np.asarray(speicher_werte, dtype=float)
    if len(kwp_werte) == 0 or (kwp_werte <= 0).any():
        raise EingabeFehler("Für die Optimierung wird mindestens eine PV-Leistung größer als 0 kWp gebraucht.")

    # PV-Erzeugung ist proportional zur Leistung: einmal für 1 kWp rechnen, dann skalieren
    _, pv_1kwp, _ = _pv_fuer_last(last_kwh, replace(anlage, leistung_kwp=1.0), standort)

    # alle Kombinationen gleichzeitig: ein Zeitschritt für alle Speicher auf einmal (NumPy-Vektoren)
    kwp = np.repeat(kwp_werte, len(speicher_werte)).astype(float)
    kap = np.tile(speicher_werte, len(kwp_werte)).astype(float)
    return _bewerten(pv_1kwp.to_numpy(dtype=float), last_kwh.to_numpy(dtype=float)[:, None],
                     np.zeros(len(kwp), dtype=int), kwp, kap, speicher, kosten, fortschritt)


def bewerten(last_kwh: pd.Series, anlage: Anlage, speicher: Speicher, kosten: Kosten, standort: Standort,
             kwp_liste, speicher_liste) -> pd.DataFrame:
    """Wie optimieren(), aber für frei gewählte Paare (kwp_liste[i], speicher_liste[i]) statt eines Rasters.
    Praktisch, um nur entlang einer Achse zu rechnen (Kosten-Nutzen-Grenze)."""
    pruefe_parameter(anlage, speicher, kosten)
    _, pv_1kwp, _ = _pv_fuer_last(last_kwh, replace(anlage, leistung_kwp=1.0), standort)
    kwp = np.asarray(kwp_liste, dtype=float)
    kap = np.asarray(speicher_liste, dtype=float)
    return _bewerten(pv_1kwp.to_numpy(dtype=float), last_kwh.to_numpy(dtype=float)[:, None],
                     np.zeros(len(kwp), dtype=int), kwp, kap, speicher, kosten)


def _bewerten(pv_1kwp, lasten, gruppe, kwp, kap, speicher: Speicher, kosten: Kosten, fortschritt=None) -> pd.DataFrame:
    """Kennzahlen und Wirtschaftlichkeit für viele Kombinationen. `lasten` hat eine Spalte je
    Lastprofil, `gruppe` sagt, welches Lastprofil zu welcher Kombination gehört."""
    leistung = (np.full_like(kap, speicher.max_leistung_kw) if speicher.max_leistung_kw is not None
                else 0.5 * kap)
    s = _bilanz_summen(pv_1kwp, lasten, gruppe, kwp, kap, leistung, speicher, fortschritt)

    jahresfaktor = 8760 / (len(lasten) * VIERTELSTUNDE_H)
    pv = s["pv"] * jahresfaktor
    last = s["last"] * jahresfaktor
    netz = s["netzbezug"] * jahresfaktor
    einsp = s["einspeisung"] * jahresfaktor
    w = _wirtschaft_vektor(pv, last, netz, einsp, kwp, kap, kosten)
    with np.errstate(invalid="ignore", divide="ignore"):
        return pd.DataFrame({
            "kwp": kwp, "speicher_kwh": kap,
            "autarkiegrad_prozent": np.where(last > 0, (last - netz) / last * 100, 0.0),
            "eigenverbrauchsquote_prozent": np.where(pv > 0, (pv - einsp) / pv * 100, 0.0),
            "invest_eur": w["invest"],
            "lcoe_eur_kwh": w["lcoe"],
            "ersparnis_jahr1_eur": w["ersparnis1"],
            "amortisation_jahre": w["amortisation"],
            "kapitalwert_eur": w["kapitalwert"],
        })


def _bilanz_summen(pv_1kwp: np.ndarray, lasten: np.ndarray, gruppe: np.ndarray, kwp: np.ndarray,
                   kap: np.ndarray, leistung_kw: np.ndarray, speicher: Speicher, fortschritt=None) -> dict:
    """Jahressummen der Energiebilanz für viele Kombinationen gleichzeitig.

    Gleiche Regeln wie energiebilanz(), aber jeder Zeitschritt rechnet alle Kombinationen
    als Vektor. So sind 480 Kombinationen etwa so schnell wie 30 Einzelrechnungen.
    """
    eta_l, eta_e = speicher.eta_laden, speicher.eta_entladen
    soc_min = kap * speicher.soc_min_prozent / 100
    soc = np.maximum(kap * speicher.soc_start_prozent / 100, soc_min)
    p_max = leistung_kw * VIERTELSTUNDE_H
    platz_faktor = 1 / eta_l
    sum_laden = np.zeros_like(kap)
    sum_entladen = np.zeros_like(kap)
    lad = np.empty_like(kap)
    ent = np.empty_like(kap)
    rest = np.empty_like(kap)
    n = len(lasten)
    schritt = max(1, n // 50)
    eine_last = lasten.shape[1] == 1
    last_einzeln = lasten[:, 0]
    for i in range(n):
        np.multiply(kwp, pv_1kwp[i], out=rest)
        rest -= last_einzeln[i] if eine_last else lasten[i, gruppe]
        # laden: min(Überschuss, Leistung, freier Platz); bei Bedarf ist rest < 0 -> 0
        np.subtract(kap, soc, out=lad)
        lad *= platz_faktor
        np.minimum(lad, rest, out=lad)
        np.minimum(lad, p_max, out=lad)
        np.maximum(lad, 0, out=lad)
        # entladen: min(Bedarf, Leistung, nutzbarer Inhalt); bei Überschuss ist -rest < 0 -> 0
        np.subtract(soc, soc_min, out=ent)
        ent *= eta_e
        np.minimum(ent, -rest, out=ent)
        np.minimum(ent, p_max, out=ent)
        np.maximum(ent, 0, out=ent)
        soc += lad * eta_l - ent / eta_e
        sum_laden += lad
        sum_entladen += ent
        if fortschritt is not None and i % schritt == 0:
            fortschritt(i / n)

    # Summen ohne Speicher je PV-Leistung (Überschuss und Bedarf), dann Speicherflüsse abziehen
    ueberschuss, bedarf = np.zeros_like(kap), np.zeros_like(kap)
    for g in np.unique(gruppe):
        for k in np.unique(kwp[gruppe == g]):
            maske = (kwp == k) & (gruppe == g)
            r = pv_1kwp * k - lasten[:, g]
            ueberschuss[maske] = np.maximum(r, 0).sum()
            bedarf[maske] = np.maximum(-r, 0).sum()
    if fortschritt is not None:
        fortschritt(1.0)
    return {"pv": pv_1kwp.sum() * kwp, "last": lasten.sum(axis=0)[gruppe],
            "einspeisung": ueberschuss - sum_laden, "netzbezug": bedarf - sum_entladen,
            "laden": sum_laden, "entladen": sum_entladen}


def _wirtschaft_vektor(pv, last, netz, einsp, kwp, kap, kosten: Kosten) -> dict:
    """Wie wirtschaftlichkeit(), aber für viele Kombinationen auf einmal (Spalten = Kombinationen)."""
    invest = (kwp * kosten.invest_pv_eur_pro_kwp + kap * kosten.invest_speicher_eur_pro_kwh
              + kosten.sonstige_kosten_eur)
    betrieb = invest * kosten.betriebskosten_prozent_pro_jahr / 100
    jahre = np.arange(1, kosten.nutzungsdauer_jahre + 1)[:, None]
    alterung = (1 - kosten.degradation_prozent_pro_jahr / 100) ** (jahre - 1)
    abzins = (1 + kosten.zinssatz_prozent / 100) ** jahre
    preis = kosten.strompreis_eur_kwh * (1 + kosten.strompreissteigerung_prozent / 100) ** (jahre - 1)

    with np.errstate(invalid="ignore", divide="ignore"):
        lcoe = np.where(pv > 0, (invest + (betrieb / abzins).sum(0)) / (pv * alterung / abzins).sum(0), np.nan)
    ersparnis = ((last - netz) * alterung * preis + einsp * alterung * kosten.einspeiseverguetung_eur_kwh
                 - betrieb)
    kum = np.cumsum(ersparnis, axis=0) - invest
    kum_abg = np.cumsum(ersparnis / abzins, axis=0) - invest

    def amortisation(kum, jahreswerte):
        k = np.argmax(kum >= 0, axis=0)
        spalten = np.arange(kum.shape[1])
        vorher = np.where(k > 0, kum[np.maximum(k - 1, 0), spalten], -invest)
        with np.errstate(invalid="ignore", divide="ignore"):
            wert = k + (-vorher) / jahreswerte[k, spalten]
        return np.where(kum[-1] >= 0, wert, np.nan)

    return {"invest": invest, "lcoe": lcoe, "ersparnis1": ersparnis[0],
            "amortisation": amortisation(kum, ersparnis), "kapitalwert": kum_abg[-1]}


def vorschlag_waehlen(tabelle: pd.DataFrame, ziel: str = "kapitalwert") -> pd.Series:
    """Wählt aus der Optimierungstabelle die beste Kombination.

    ANNAHMEN zur Auswahl:
    * kapitalwert:   größter Kapitalwert (Ersparnis über die Nutzungsdauer, abgezinst, minus Invest)
    * ausgewogen:    höchster Autarkiegrad unter allen Kombinationen mit mindestens 80 % des
                     größten Kapitalwerts
    * autarkie:      höchster Autarkiegrad unter allen Kombinationen mit Kapitalwert >= 0
    Bei Gleichstand der Autarkie (±0,5 %-Punkte) gewinnt der größere Kapitalwert.
    "Schnellste Amortisation" ist bewusst kein Ziel: Sie führt immer zur kleinsten Anlage
    (1 kWp ohne Speicher), weil die ersten kWh fast ganz selbst verbraucht werden.
    Lohnt sich keine Kombination, wird die mit dem größten Kapitalwert vorgeschlagen.
    """
    if ziel not in OPTIMIERUNGSZIELE:
        raise EingabeFehler(f"Unbekanntes Optimierungsziel '{ziel}'.")
    t = tabelle
    if ziel in ("ausgewogen", "autarkie"):
        bester = t["kapitalwert_eur"].max()
        grenze = 0.0 if ziel == "autarkie" or bester <= 0 else ANTEIL_AUSGEWOGEN * bester
        t = t[t["kapitalwert_eur"] >= grenze]
        if not t.empty:
            t = t[t["autarkiegrad_prozent"] >= t["autarkiegrad_prozent"].max() - 0.5]
    if t.empty:
        t = tabelle
    return t.loc[t["kapitalwert_eur"].idxmax()]


def beratung(tabelle: pd.DataFrame, vorschlag: pd.Series, last_kwh_jahr: float) -> list[str]:
    """Verständliche Beratungshinweise zum Vorschlag (regelbasiert, ANNAHMEN in den Regeln)."""
    hinweise = []
    kwp, kap = vorschlag["kwp"], vorschlag["speicher_kwh"]
    gleich_kwp = tabelle[tabelle["kwp"] == kwp].set_index("speicher_kwh")

    if vorschlag["kapitalwert_eur"] < 0:
        hinweise.append("Mit diesen Preisen lohnt sich keine der geprüften Anlagen. Prüfe Strompreis, "
                        "Anschaffungspreis und Einspeisevergütung.")
        return hinweise

    # Speicher lohnt sich?
    if 0 in gleich_kwp.index:
        ohne = gleich_kwp.loc[0]
        if kap > 0:
            plus_autarkie = vorschlag["autarkiegrad_prozent"] - ohne["autarkiegrad_prozent"]
            plus_geld = vorschlag["kapitalwert_eur"] - ohne["kapitalwert_eur"]
            text = "mehr" if plus_geld >= 0 else "weniger"
            hinweise.append(f"Der Speicher mit {kap:.0f} kWh erhöht die Autarkie um {plus_autarkie:.0f} "
                            f"Prozentpunkte und bringt über die Nutzungsdauer rund {abs(plus_geld):,.0f} € "
                            f"{text} als die gleiche Anlage ohne Speicher.".replace(",", "."))
        else:
            hinweise.append("Ein Speicher lohnt sich mit diesen Preisen nicht. Die Anlage ohne Speicher "
                            "bringt mehr Gewinn.")

    # ANNAHME Faustregel: etwa 1 kWh Speicher je 1.000 kWh Jahresverbrauch und je 1 kWp
    faustregel = last_kwh_jahr / 1000
    if kap > 1.5 * faustregel + 1:
        hinweise.append(f"Der Speicher ist größer als die Faustregel (rund {faustregel:.0f} kWh bei "
                        f"{last_kwh_jahr:,.0f} kWh Verbrauch). Er wird im Winter selten voll.".replace(",", "."))

    # Rand des Suchbereichs erreicht
    if kwp >= tabelle["kwp"].max():
        hinweise.append(f"Der Vorschlag liegt an der Obergrenze von {kwp:.0f} kWp. Wenn das Dach mehr "
                        "Fläche hat, könnte eine größere Anlage noch besser sein.")
    if kap >= tabelle["speicher_kwh"].max() and kap > 0:
        hinweise.append(f"Der Vorschlag liegt an der Obergrenze von {kap:.0f} kWh Speicher. Wenn ein größerer "
                        "Speicher in Frage kommt, die Grenze im Reiter „Speicher“ erhöhen.")

    if vorschlag["eigenverbrauchsquote_prozent"] < 30:
        hinweise.append("Weniger als 30 % des Solarstroms wird selbst genutzt. Geräte wie Waschmaschine, "
                        "Spülmaschine oder das E-Auto mittags zu betreiben, steigert die Ersparnis.")
    if vorschlag["amortisation_jahre"] == vorschlag["amortisation_jahre"]:  # nicht NaN
        hinweise.append(f"Die Anlage hat sich nach etwa {vorschlag['amortisation_jahre']:.0f} Jahren bezahlt "
                        "gemacht. Danach ist die Ersparnis Gewinn.")
    return hinweise


def grenznutzen(tabelle: pd.DataFrame, achse: str = "kwp", fest: float | None = None) -> pd.DataFrame:
    """Zusätzlicher Gewinn je zusätzlicher kWp (achse="kwp") bzw. kWh Speicher
    (achse="speicher_kwh"), während die andere Größe auf `fest` bleibt.

    Ist der Wert negativ, kostet die nächste kWp/kWh mehr, als sie über die Nutzungsdauer
    einspart: Das Kosten-Nutzen-Optimum ist überschritten.
    """
    andere = "speicher_kwh" if achse == "kwp" else "kwp"
    if fest is None:
        fest = tabelle.loc[tabelle["kapitalwert_eur"].idxmax(), andere]
    # nächstgelegenen Rasterwert nehmen
    werte = tabelle[andere].unique()
    fest = werte[np.abs(werte - fest).argmin()]
    t = tabelle[tabelle[andere] == fest].sort_values(achse)
    schritt = t[achse].diff()
    zusatz = t["kapitalwert_eur"].diff() / schritt
    return pd.DataFrame({achse: t[achse].to_numpy(),
                         "kapitalwert_eur": t["kapitalwert_eur"].to_numpy(),
                         "zusatzgewinn_pro_einheit_eur": zusatz.to_numpy(),
                         "autarkiegrad_prozent": t["autarkiegrad_prozent"].to_numpy()})


def optimum_grenze(tabelle: pd.DataFrame, achse: str, fest: float) -> float:
    """Größe auf `achse`, ab der sich jede weitere Einheit nicht mehr lohnt
    (Maximum des Kapitalwerts bei fester anderer Größe)."""
    g = grenznutzen(tabelle, achse, fest)
    return float(g.loc[g["kapitalwert_eur"].idxmax(), achse])


def e_auto_vergleich(last_ohne_auto: pd.Series, km_werte, anlage: Anlage, speicher: Speicher,
                     kosten: Kosten, standort: Standort, kwp_werte, speicher_werte,
                     ziel: str = "kapitalwert", verbrauch_kwh_100km: float = 18.0,
                     ladeleistung_kw: float = 11.0, ladebeginn_h: float = 18.0) -> pd.DataFrame:
    """Optimale Anlage für verschiedene Fahrleistungen des E-Autos."""
    tab = e_auto_raster(last_ohne_auto, km_werte, anlage, speicher, kosten, standort, kwp_werte,
                        speicher_werte, verbrauch_kwh_100km, ladeleistung_kw, ladebeginn_h)
    return e_auto_auswahl(tab, ziel)


def e_auto_raster(last_ohne_auto: pd.Series, km_werte, anlage: Anlage, speicher: Speicher, kosten: Kosten,
                  standort: Standort, kwp_werte, speicher_werte, verbrauch_kwh_100km: float = 18.0,
                  ladeleistung_kw: float = 11.0, ladebeginn_h: float = 18.0) -> pd.DataFrame:
    """Optimierungsraster für mehrere Fahrleistungen in einem einzigen Durchlauf durch das Jahr.
    Spalte `km_pro_jahr` trennt die Fahrleistungen. Das Ziel wählt danach e_auto_auswahl()."""
    pruefe_parameter(anlage, speicher, kosten)
    _, pv_1kwp, _ = _pv_fuer_last(last_ohne_auto, replace(anlage, leistung_kwp=1.0), standort)
    lasten = np.column_stack([
        (last_ohne_auto + e_auto_last(last_ohne_auto.index, km, verbrauch_kwh_100km,
                                      ladeleistung_kw, ladebeginn_h)).to_numpy(dtype=float)
        for km in km_werte])
    kwp_werte = np.asarray(kwp_werte, dtype=float)
    speicher_werte = np.asarray(speicher_werte, dtype=float)
    je_km = len(kwp_werte) * len(speicher_werte)
    gruppe = np.repeat(np.arange(len(km_werte)), je_km)
    kwp = np.tile(np.repeat(kwp_werte, len(speicher_werte)), len(km_werte))
    kap = np.tile(speicher_werte, len(kwp_werte) * len(km_werte))
    tab = _bewerten(pv_1kwp.to_numpy(dtype=float), lasten, gruppe, kwp, kap, speicher, kosten)
    tab.insert(0, "km_pro_jahr", np.asarray(km_werte, dtype=float)[gruppe])
    tab.insert(1, "verbrauch_kwh", lasten.sum(axis=0)[gruppe] * 35040 / len(lasten))
    return tab


def e_auto_auswahl(raster_tabelle: pd.DataFrame, ziel: str = "kapitalwert") -> pd.DataFrame:
    """Je Fahrleistung den Vorschlag nach `ziel` aus e_auto_raster() wählen."""
    zeilen = []
    for km, t in raster_tabelle.groupby("km_pro_jahr", sort=True):
        v = vorschlag_waehlen(t.drop(columns=["km_pro_jahr", "verbrauch_kwh"]), ziel)
        zeilen.append({"km_pro_jahr": km, "verbrauch_kwh": t["verbrauch_kwh"].iloc[0], **v.to_dict()})
    return pd.DataFrame(zeilen)


# ---------------------------------------------------------------------------
# 9. Einfluss von Ausrichtung und Neigung
# ---------------------------------------------------------------------------

def ertrag_nach_ausrichtung(standort: Standort | None = None, anlage: Anlage | None = None,
                            azimut_werte=None, neigung_werte=None, jahr: int = 2025) -> pd.DataFrame:
    """Spezifischer Jahresertrag (kWh/kWp) für viele Kombinationen aus Azimut und Neigung.

    Spalte `anteil_prozent` = Ertrag im Verhältnis zur besten Kombination am Standort.
    Damit lässt sich zeigen, wie stark Ausrichtung und Neigung den Ertrag beeinflussen.
    """
    standort, anlage = standort or Standort(), anlage or Anlage()
    azimut_werte = np.arange(-180, 181, 15) if azimut_werte is None else azimut_werte
    neigung_werte = np.arange(0, 91, 10) if neigung_werte is None else neigung_werte
    wetter = wetter_synthetisch(jahr, standort)
    anteile = _strahlungsanteile(wetter, standort)        # nur einmal, gilt für alle Ausrichtungen
    temp = wetter["temp_c"].to_numpy()
    a1 = replace(anlage, leistung_kwp=1.0)
    zeilen = []
    for az in azimut_werte:
        for ng in neigung_werte:
            zeilen.append({"azimut_grad": float(az), "neigung_grad": float(ng),
                           "spez_ertrag_kwh_kwp": float(_pv_kw(_poa(anteile, ng, az), temp, a1).sum())})
    t = pd.DataFrame(zeilen)
    t["anteil_prozent"] = t["spez_ertrag_kwh_kwp"] / t["spez_ertrag_kwh_kwp"].max() * 100
    return t


def himmelsrichtung(azimut_grad: float) -> str:
    """Azimut (0 = Süd, -90 = Ost, +90 = West) als Himmelsrichtung."""
    namen = ["Nord", "Nordost", "Ost", "Südost", "Süd", "Südwest", "West", "Nordwest", "Nord"]
    return namen[int(round((azimut_grad + 180) / 45))]
