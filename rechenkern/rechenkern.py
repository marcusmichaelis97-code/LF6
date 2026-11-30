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
from dataclasses import dataclass, field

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
    # ANNAHME: mittlere monatliche Globalstrahlung in kWh/m² (Jan..Dez), grob nach
    # DWD-Mittelwerten für Mitteldeutschland, Summe rund 1.040 kWh/m² im Jahr.
    globalstrahlung_monat: tuple = (20, 35, 75, 115, 150, 155, 160, 135, 95, 55, 25, 15)
    # ANNAHME: mittlere Lufttemperatur je Monat in °C (Jan..Dez)
    temperatur_monat: tuple = (0.5, 1.5, 5.0, 9.0, 13.5, 16.5, 18.5, 18.0, 14.0, 9.5, 5.0, 2.0)
    tagesgang_temperatur_k: float = 5.0   # ANNAHME: ±5 K zwischen Nacht und 15 Uhr
    albedo: float = 0.2                   # ANNAHME: Bodenreflexion (Wiese)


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


def einstrahlung_modulebene(wetter: pd.DataFrame, anlage: Anlage, standort: Standort) -> pd.Series:
    """Rechnet die Globalstrahlung auf die geneigte Modulebene um (W/m²).
    Aufteilung direkt/diffus nach Erbs, Umrechnung isotrop (Liu-Jordan)."""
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

    beta = np.radians(anlage.neigung_grad)
    gamma = np.radians(anlage.azimut_grad)
    sin_z = np.sqrt(1 - cos_z ** 2)
    cos_theta = cos_z * np.cos(beta) + sin_z * np.sin(beta) * np.cos(sonne["azimut_rad"].to_numpy() - gamma)

    poa = (dni * np.maximum(cos_theta, 0)
           + dhi * (1 + np.cos(beta)) / 2
           + ghi * standort.albedo * (1 - np.cos(beta)) / 2)
    return pd.Series(np.maximum(poa, 0), index=wetter.index, name="poa_w_m2")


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

    if e_auto_km_pro_jahr > 0 and e_auto_ladeleistung_kw > 0:
        tagesbedarf = e_auto_km_pro_jahr / 365 * e_auto_verbrauch_kwh_100km / 100
        ladedauer_h = tagesbedarf / e_auto_ladeleistung_kw
        seit_beginn = (h - 0.125 - e_auto_ladebeginn_h) % 24
        anteil = np.clip((ladedauer_h - seit_beginn) / VIERTELSTUNDE_H, 0, 1)
        p_kw = p_kw + e_auto_ladeleistung_kw * anteil

    return pd.Series(p_kw * VIERTELSTUNDE_H, index=zeit, name="last_kwh")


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

    for i in range(n):
        r = rest[i]
        if r > 0:
            l = min(r, p_max, (kap - soc) / eta_l)
            soc += l * eta_l
            laden[i] = l
        elif r < 0:
            e = min(-r, p_max, (soc - soc_min) * eta_e)
            e = max(e, 0.0)
            soc -= e / eta_e
            entladen[i] = e
        soc_verlauf[i] = soc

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
    invest_pv = anlage.leistung_kwp * kosten.invest_pv_eur_pro_kwp
    invest_sp = speicher.kapazitaet_kwh * kosten.invest_speicher_eur_pro_kwh
    invest = invest_pv + invest_sp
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
        "betriebskosten_eur_jahr": betrieb,
        "lcoe_eur_kwh": lcoe,
        "lcoe_nur_pv_eur_kwh": lcoe_nur_pv,
        "ersparnis_jahr1_eur": ersparnis[0],
        "amortisation_jahre": _amortisation(kumuliert, ersparnis),
        "amortisation_dynamisch_jahre": _amortisation(tabelle["kumuliert_abgezinst_eur"].to_numpy(),
                                                       ersparnis / abzins),
        "gewinn_nach_nutzungsdauer_eur": kumuliert[-1],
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

    if wetter is None:
        jahre = range(last_kwh.index[0].year, last_kwh.index[-1].year + 1)
        wetter = pd.concat([wetter_synthetisch(j, standort) for j in jahre])
    pv_h = pv_ertrag_stuendlich(wetter, anlage, standort)
    pv_15 = auf_viertelstunden(pv_h["pv_kwh"]).reindex(last_kwh.index)
    warnungen = []
    if pv_15.isna().any():
        warnungen.append("Für einen Teil der Zeitstempel gibt es keine Wetterdaten. Dort wird PV = 0 gesetzt.")
        pv_15 = pv_15.fillna(0)

    bilanz = energiebilanz(pv_15, last_kwh, speicher)
    kz = kennzahlen(bilanz, anlage, speicher)
    wi = wirtschaftlichkeit(kz, anlage, speicher, kosten)
    return Ergebnis(bilanz, pv_h, kz, wi, warnungen)
