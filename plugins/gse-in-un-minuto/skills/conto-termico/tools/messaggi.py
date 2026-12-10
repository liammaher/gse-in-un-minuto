"""What the professional reads before and after a compilation, in Italian (tu), from the case file. Nothing here opens a
browser, and no message carries a codice fiscale, an IBAN, a phone, an e-mail or a person's name.

    .venv/bin/python tools/messaggi.py modello                        an empty case file, every value to look for in the documents
    .venv/bin/python tools/messaggi.py controllo CASE.json            pronta | mancano | da correggere | non coperta (riepilogo: the same)
        --json                 the whole check: with «mancano», each question's key, options and heading (for clickable choices)
        --modulo=FILE.txt      with more than 8 questions, they go in FILE.txt to fill in (and its keys in FILE.chiavi.json)
    .venv/bin/python tools/messaggi.py dettagli CASE.json             every value that will be written (the summary's «dettagli»)
    .venv/bin/python tools/messaggi.py allegati CASE.json             the attachments to have ready, grouped
    .venv/bin/python tools/messaggi.py chiusura CASE.json STATO.json  after the run, from CT3.runner.status()

A case made from a client's documents carries `fonti`: {"pdc.scop"-style path or its start: the document's name, or "tecnico"}.
Same order as Impresa in un minuto: one message with everything that is missing, one short summary to confirm (what decides the
request, what is proposed, the rest counted behind «dettagli»), one closing message.
"""
import json
import re
import sys
from datetime import date, timedelta
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

from caso_pdc import (ACS_EXTRAS, ACS_KEYS, BIOMASS_DEFAULTS, BIOMASS_PAGE_DEFAULTS, FACTORY_MADE, HYBRID_DEFAULTS, HYBRID_PAGE_DEFAULTS, OPEN_FIREPLACE, SOLAR_COOLING_REQUIRED, SOLAR_DEFAULTS, SOLAR_METERING_OVER_M2, SOLAR_PAGE_DEFAULTS,
                      WATER_DEFAULTS, biomass_boilers, biomass_kw, has_biomass, has_hybrids, has_solar, hybrid_asks_metering, hybrid_kw, solar_area, solar_unit_keys,
                      has_district_heating, has_heat_pumps, has_microcog, has_chargers, has_pv, pv_cost, pv_kw, has_envelope_works, has_windows, has_shading, envelope_kinds,
                      envelope_area, window_area, ENVELOPE_REQUIREMENTS, CHARGER_POINTS_UP_TO_KW, has_water_heaters, is_water_heater, has_bacs, has_relamping, has_titolo_iii, has_nzeb, has_ape_de, needs_envelope, ENERGY_CLASSES, FLOOR_LABELS, ROOF_DETAIL_LABELS, ROOF_LABELS,
                      WALL_LABELS, WINDOW_LABELS, relamping_sides, DEFAULTS, EMISSION_TYPES, GENERATOR_DEFAULTS, IVA_OPTIONS, PDC_TYPES, STEPS, _d, _kw, case_problems,
                      denominations, has_contabilizzazione, has_regolazione, is_combustion, is_double_duct, load_case, minimums, needs_gwp, number,
                      outside_coverage, ESCO_REQUIRED, ESCO_SIZE_KEYS, HOLDER, OWNER_ASSIMILABILE, esco_size_asked, has_owner_block, is_esco, owner,
                      subject_kind)
from edificio import MADE_UP_PREFIX, building_problems
from portale import (has_mandate_question, ON_BEHALF_KINDS, HYBRID_SYSTEMS, REPLAYED_AFTER_CREATION, bacs_incentive, SOLAR_YEARS, hybrid_incentive, hybrid_kp_minimum, biomass_page_incentive, solar_dialog_incentive, solar_page_incentive, biomass_particulate_limit, biomass_unit_incentive, district_heating_incentive, has_iban, microcog_incentive, capped_by_heat_pump, pv_cmax, PV_STORAGE_CMAX,
                     redact, water_heater_incentive)
from scelte import CHOICES, DATES, NUMBERS, WHOLE, pattern, refused, wrong_form

# --- The heat pump's incentive (Regole Applicative §9.9.3, Tab. 3, 8 and 9; docs/regole-ct3.md 8.2 III.A) -----------------
# Building H, live 2026-11-29: 10 kW Aria/acqua, SCOP 4,10, 160 %, zone D, € 10.000 -> € 4.619,07; building with 25 kW on
# € 3.000 -> € 1.950, and 80 kW on € 30.000 -> € 19.500 (65 % of the eligible cost). Building K, live 2026-11-30, zone D, one
# 8 kW Aria/acqua plus: salamoia/aria, split, double duct, VRV of 20, 30, 40 and 195 kW: every figure to the cent.
QUF = {"A": 600, "B": 850, "C": 1100, "D": 1400, "E": 1700, "F": 1800}
COST_SHARE = Decimal("0.65")  # of the eligible cost
SINGLE_PAYMENT_MAX = 15000
MAKER_CERTIFICATE_OVER = 3500


def _ci(g):
    """€/kWht of heat for the generator's own power: up to 35 kW two years, over it five (the dialog's own formula, and live on K:
    30 kW + 8 kW is two small ones, 40 kW a large one)."""
    large = _kw(g) > 35
    if g["tipologia"] == "Aria/aria":
        return {"Split/Multisplit": "0.07", "Fixed double duct": "0.2"}.get(g["denominazione"], "0.055" if large else "0.15")
    if g["tipologia"].startswith("Aria/acqua"):
        return "0.06" if large else "0.15"
    return "0.06" if large else "0.16"


def pdc_incentive(generators, zona, spesa):
    """The page's "Incentivo" for a private person's electric heat pumps, or None when it can't be worked out. Each generator
    rounded to cents, then summed (live, K: 4.786,32 + 3.406,99 = 8.193,31), capped at 65 % of the eligible cost."""
    if zona not in QUF or any(minimums(g) is None for g in generators):
        return None
    if any(_kw(g) <= 0 or Decimal(str(g["cop" if is_double_duct(g) else "scop"])) <= 1 for g in generators):
        return None
    total = Decimal(0)
    for g in generators:
        least, least_cop = minimums(g)
        perf = Decimal(str(g["cop" if is_double_duct(g) else "scop"]))
        kp = perf / Decimal(least_cop) if is_double_duct(g) else Decimal(str(g["efficienza_stagionale"])) / least
        ei = _kw(g) * QUF[zona] * (1 - 1 / perf) * kp
        total += (ei * Decimal(_ci(g)) * (5 if _kw(g) > 35 else 2)).quantize(Decimal("0.01"), ROUND_HALF_UP)
    return min(total, Decimal(str(spesa)) * COST_SHARE).quantize(Decimal("0.01"), ROUND_HALF_UP)


def water_incentive(generators):
    """The page's "Incentivo" for a private person's heat-pump water heaters: 40 % of each one's expense, capped by class and store
    (live 2026-11-29: A+, 200 l, € 3.000 -> € 1.200,00)."""
    return sum((water_heater_incentive(g["spesa"], g["classe"], Decimal(str(g["accumulo_l"]))) for g in generators), Decimal(0))


def estimate(case):
    """What the portal should compute for the whole request, or None."""
    parts = []
    if has_heat_pumps(case):
        parts.append(pdc_incentive(case["pdc"]["generatori"], case.get("zona_climatica"), case["pdc"]["spesa_ammissibile"]) if _estimable(case) else None)
    if has_water_heaters(case):
        parts.append(water_incentive(case["scaldacqua"]["generatori"]) if _estimable(case) else None)
    if has_district_heating(case):
        parts.append(district_incentive(case["teleriscaldamento"]) if _estimable(case) else None)
    if has_hybrids(case):
        parts.append(hybrids_incentive(case) if _estimable(case) else None)
    if has_microcog(case):
        parts.append(microcog_case_incentive(case) if _estimable(case) else None)
    if has_chargers(case):
        parts.append(charger_incentive(case) if _estimable(case) else None)
    if has_pv(case):
        parts.append(pv_case_incentive(case) if _estimable(case) else None)
    if has_biomass(case):
        parts.append(biomass_incentive(case) if _estimable(case) else None)
    if has_solar(case):
        parts.append(solar_incentive(case) if _estimable(case) else None)
    if has_relamping(case):
        parts.append(relamping_incentive(case) if _estimable(case) else None)
    if has_bacs(case):
        parts.append(bacs_case_incentive(case) if _estimable(case) else None)
    if has_nzeb(case):
        parts.append(nzeb_incentive(case) if _estimable(case) else None)
    if has_envelope_works(case):
        parts.append(envelope_incentive(case) if _estimable(case) else None)
    if has_windows(case):
        parts.append(windows_incentive(case) if _estimable(case) else None)
    if has_shading(case):
        parts.append(shading_incentive(case) if _estimable(case) else None)
    if has_ape_de(case):
        parts.append(ape_de_incentive(case) if _estimable(case) else None)
    return None if None in parts else sum(parts)


# --- nZEB (RA §9.4.3) and the APE & DE costs (RA §9.16.1, Tab. 41), as CT3Block2AD v4 computes them; the nZEB figures matched by hand on a made-up
# draft (2026-11-29, zone D, 500 m²: € 400.000 -> € 260.000,00 with or without the EU bonus; € 1.000.000 -> € 487.500,00 made in the EU, € 422.500,00
# not), APE & DE's € 1.500 on 500 m² -> € 750,00.
NZEB_CAPS = {**{z: (1000, 2_500_000) for z in "ABC"}, **{z: (1300, 3_000_000) for z in "DEF"}}  # Cmax €/m², Imax €
NZEB_RATE = Decimal("0.65")
APE_RATE = Decimal("0.5")  # a private person's (100 % for a PA, never prepared)


def nzeb_incentive(case):
    """65 % (75 % made in the EU) of the unit cost at most Cmax times the area after the works, never over 65 % of the expense, at most Imax; None
    without the climate zone."""
    nz, zona = case["nzeb"], case.get("zona_climatica")
    if zona not in NZEB_CAPS:
        return None
    cmax, imax = NZEB_CAPS[zona]
    spesa, area = Decimal(str(nz["costo_totale"])), Decimal(str(nz["superficie_post_m2"]))
    rate = NZEB_RATE + (EU_BONUS if nz["prodotto_ue"] == "SI" else 0)
    return min(rate * min(spesa / area, cmax) * area, NZEB_RATE * spesa, Decimal(imax)).quantize(Decimal("0.01"), ROUND_HALF_UP)


def ape_de_cap(case):
    """(€/m², € at most) for the audit and the APE by the building's use and area (Tab. 41), or None without them."""
    b = case.get("edificio") if isinstance(case.get("edificio"), dict) else {}
    area = _building_area(case)
    if area is None or not b.get("uso_dpr_412"):
        return None
    if b["uso_dpr_412"] == "E.3":
        return Decimal("3.5"), 18_000
    if b["uso_dpr_412"] == "E.1(1)":
        return (Decimal("1.5") if area <= 1600 else Decimal(1)), 10_000
    return (Decimal("2.5") if area <= 2500 else Decimal(2)), 13_000


def ape_de_incentive(case):
    """50 % of the audit and APE costs, at most the unit cap times the building's area, at most the cap; None without the building's use and area."""
    cap = ape_de_cap(case)
    if cap is None:
        return None
    ape, area = case["ape_de"], _building_area(case)
    total = Decimal(str(ape["costo_diagnosi"])) + Decimal(str(ape["costo_ape"]))
    return min(APE_RATE * total, min(total / area, cap[0]) * area, Decimal(cap[1])).quantize(Decimal("0.01"), ROUND_HALF_UP)


# --- Titolo II without dialogs (RA §9.5.3 and §9.6.3, as the pages compute them: CT3Block2AD v3, v4 since 2026-12-05; both matched live on D) ---
RELAMPING_CAPS = {"A Led": (35, 140_000), "Ad alta efficienza": (15, 50_000)}  # Cmax €/m², Imax €
BACS_CMAX, BACS_IMAX = 60, 100_000
TITOLO_II_RATE, EU_BONUS = Decimal("0.4"), Decimal("0.1")  # (a private person's; 100 % for a public building, never prepared)


def _building_area(case):
    """The building's useful floor area, which both pages read from the building (read only): known only when the case makes the building."""
    a = _number(_get(case, "edificio.superficie_utile_m2"))
    return a if a and a > 0 else None


def relamping_incentive(case):
    """The relamping page's "Incentivo" for a private person, or None without the building's area: 40 % (50 % made in the EU) of the unit cost,
    at most Cmax, times the areas treated (together at most twice the building's), cut by the existing power × 0,5 / the new one when that is
    under 1, at most Imax. Live on D (2026-12-05): € 2.500,00 on € 5.000, LED made in the EU, 200 m² indoor and 50 m² outdoor on an 800 m² building,
    10 kW before and 3,5 after (no cut); the page's "Costo unitario (€/m2)" € 20,00. At 900 m² indoor (sum still under twice the building's) the
    figure stays and the page refuses "Avanti". An earlier € 1.000,00 on € 2.000 was never matched with its areas."""
    rel, light, building = case["relamping"], case["impianto_esistente"]["illuminazione"], _building_area(case)
    if building is None:
        return None
    indoor, outdoor = relamping_sides(rel)
    area = min(sum(Decimal(str(rel[k])) for k, on in (("superficie_interna_m2", indoor), ("superficie_esterna_m2", outdoor)) if on), 2 * building)
    cmax, imax = RELAMPING_CAPS[rel["tipologia"]]
    rate = TITOLO_II_RATE + (EU_BONUS if rel["prodotto_ue"] == "SI" else 0)
    whole = rate * min(Decimal(str(rel["costo_totale"])) / area, cmax) * area
    cut = min(Decimal(1), Decimal(str(light["esistente_kw"])) * Decimal("0.5") / Decimal(str(rel["potenza_kw"])))
    return min(whole * cut, Decimal(imax)).quantize(Decimal("0.01"), ROUND_HALF_UP)


def bacs_case_incentive(case):
    """The BACS page's "Incentivo" for a private person, or None without the building's area: 40 % (50 % made in the EU) of the cost per m² of the
    building, at most € 60/m², at most € 100.000 (portale.bacs_incentive; live: € 2.500 on 500 m² -> € 1.000,00, or € 1.250,00 made in the EU; on D's
    800 m², 2026-12-05: € 2.500 not made in the EU -> € 1.000,00, "Costo unitario" € 3,13). The page's cut by "PercentualeIncentivoBACS"
    (CT3Block2AD v4) is left out: never set for a private person seen so far."""
    bacs, building = case["bacs"], _building_area(case)
    if building is None:
        return None
    return min(bacs_incentive(bacs["costo_totale"], building, BACS_CMAX, eu_made=bacs["prodotto_ue"] == "SI"), Decimal(BACS_IMAX))


def hybrids_incentive(case):
    """The hybrids page's "Incentivo" for a private person, or None: each electric unit's figure (portale.hybrid_incentive: the heat pump's, times
    K, with the dialog's own Ci and its efficiency divisor, portale.hybrid_kp_minimum), summed, at most 65 % of the cost (the page's own MIN). Live
    on M: factory made, 10 kW Aria/acqua, SCOP 4, 160 %, boiler 24 kW, zone D, € 20.000 -> € 5.727,27."""
    hyb, zona = case["ibrido"], case.get("zona_climatica")
    if zona not in QUF:
        return None
    total = Decimal(0)
    for g in hyb["generatori"]:
        least = hybrid_kp_minimum(g["tipologia"], g["potenza_kw"], g["efficienza_stagionale"], g.get("denominazione"))
        if least is None or _kw(g) <= 0 or Decimal(str(g["scop"])) <= 1:
            return None
        total += hybrid_incentive(hyb["sistema"], _kw(g), QUF[zona], g["scop"], g["efficienza_stagionale"], least, _ci(g), Decimal(str(g["caldaia_kw"])), cost=10**12)
    return min(total, Decimal(str(hyb["costo_totale"])) * COST_SHARE).quantize(Decimal("0.01"), ROUND_HALF_UP)


def solar_incentive(case):
    """The solar page's "Incentivo" up to 50 m², or None: two years of each dialog's Ci × Qu × gross area, at most 65 % of the dialogs' expense
    (portale.solar_page_incentive). Live on M: 4 flat collectors of 2,5 m², Qcol 1.500, hot water only -> 2.100 a year, € 4.200,00 on € 20.000.
    Factory-made and concentrating systems: none (their figure's band reads another area; not seen)."""
    units = case["solare"]["collettori"]
    if any(g["tipologia"] in (FACTORY_MADE, "A concentrazione") for g in units) or sum(solar_area(g) for g in units) > 50:
        return None
    table = SOLAR_YEARS * sum(solar_dialog_incentive(g["utilizzo"], g["area_m2"], g["numero"], g["qcol"]) for g in units)
    return solar_page_incentive(table, [g["spesa"] for g in units])


def biomass_ce(g):
    """The particulate bonus Ce (RA §9.11.3; the dialog's FormulaAssociazioneLimitePercentualeParticolato): the cut below the dialog's own
    limit, up to 20 % 1, up to 50 % 1,2, over 1,5. Live: PP 3 on a pellet boiler (limit 10) 1,5; PP 9 on a pellet fireplace (15) 1,2."""
    limit = biomass_particulate_limit(g["tipologia"], g["alimentazione"], Decimal(str(g["potenza_kw"])))
    cut = 100 - Decimal(str(g["pp"])) / limit * 100
    return Decimal(1) if cut <= 20 else Decimal("1.2") if cut <= 50 else Decimal("1.5")


def biomass_incentive(case):
    """The biomass page's "Incentivo" up to 35 kW a unit, or None: the units' two years each (portale.biomass_unit_incentive), at most 65 % of
    the cost, less 20 % in a district-heating plant. Live: 25 kW pellet boiler, zone D, on € 12.200 -> € 6.300,00; with a 12 kW pellet
    fireplace on € 40.000 -> € 7.838,36. Over 35 kW the RA's other Ci and five years were never seen on the page."""
    bio, zona = case["biomassa"], case.get("zona_climatica")
    if zona not in QUF or any(Decimal(str(g["potenza_kw"])) > 35 for g in bio["generatori"]):
        return None
    units = sum((biomass_unit_incentive(g["tipologia"], Decimal(str(g["potenza_kw"])), QUF[zona], biomass_ce(g), g["alimentazione"])
                 for g in bio["generatori"]), Decimal(0))
    return biomass_page_incentive(units, bio["costo_totale"], district_heating=bio.get("centrale_teleriscaldamento") == "SI")


def district_incentive(district):
    """The district-heating page's "Incentivo" for a private person (RA §9.14.3, Tab. 19): 65 % of the cost per kW, capped by the
    substation's band (live on M, 2026-11-30: 20 kW, € 6.000 -> € 2.600,00)."""
    return district_heating_incentive(district["potenza_kw"], district["spesa_ammissibile"])


def microcog_case_incentive(case):
    """The micro-cogeneration page's "Incentivo" for a private person (RA §9.15.3): 65 % of the cost per kWe up to 5.000 €/kWe, times the units' kWe,
    at most 65 % of the expense and 100.000 € (definition only: no unit was saved)."""
    units = case["microcogenerazione"]["generatori"]
    return microcog_incentive(sum(Decimal(str(g["potenza_kwe"])) for g in units), sum(Decimal(str(g["spesa"])) for g in units))


# --- II.A, II.B, II.C (RA §9.1.3, §9.2.3, §9.3.3), as the pages compute them for a private person: the rate, 10 points more for what is made in the
# EU (CT3Block2AD v4's percentualeIntervento*), times the unit cost at most Cmax, times the area. Matched by hand on 2026-11-29 (zone D, with a heat
# pump): 100 m² of roof, floor and wall at € 5.000 each -> € 3.250 each (55 % + 10); 3 m² of windows at € 3.000 -> € 1.560 (800 €/m², 55 % + 10);
# 3 m² of movable shading at € 600 -> € 300 (40 % + 10).
ENVELOPE_CMAX = {("copertura", "Isolamento esterno"): 300, ("copertura", "Isolamento interno/intercapedine"): 150, ("copertura", "Copertura ventilata"): 350,
                 ("solaio", "Esterno"): 170, ("solaio", "Interno/Intercapedine"): 150,
                 ("parete", "Esterno"): 200, ("parete", "Interno/Intercapedine"): 100, ("parete", "Parete Ventilata"): 250}
ENVELOPE_IMAX, WINDOWS_IMAX = 1_000_000, 500_000
SHADING_CAPS = {"Sistemi fissi": (250, 90_000), "Sistemi mobili": (250, 90_000), "Sistemi automatici": (50, 10_000),
                "Sistemi di filtrazione solari selettive non riflettenti": (130, 30_000), "Sistemi di filtrazione solari selettive riflettenti": (80, 30_000)}


def _with_heating(case):
    """Whether a III.A, III.B, III.C or III.E intervention comes with it: the rate that raises II.A's, and II.B's with II.A."""
    return has_heat_pumps(case) or has_hybrids(case) or has_biomass(case) or has_water_heaters(case)


def _eu(rate, made_in_eu):
    return min(rate + (EU_BONUS if made_in_eu == "SI" else 0), Decimal(1))


def envelope_incentive(case):
    """II.A: 40 % (50 % in zones E and F, 55 % with a III.A, III.B, III.C or III.E), each kind +10 made in the EU, of its unit cost within Cmax by
    kind and insulation, times its area; at most € 1.000.000. None without the climate zone."""
    zona, inv = case.get("zona_climatica"), case["involucro"]
    if zona not in QUF:
        return None
    rate = Decimal("0.55") if _with_heating(case) else Decimal("0.5") if zona in "EF" else TITOLO_II_RATE
    total = Decimal(0)
    for key, _ in envelope_kinds(case):
        part = inv[key]
        area = envelope_area(part, key)
        total += _eu(rate, part["prodotto_ue"]) * min(Decimal(str(part["spesa"])) / area, Decimal(ENVELOPE_CMAX[(key, part["isolamento"])])) * area
    return min(total, Decimal(ENVELOPE_IMAX)).quantize(Decimal("0.01"), ROUND_HALF_UP)


def windows_incentive(case):
    """II.B: 40 % (55 % with II.A and a III.A, III.B, III.C or III.E), +10 made in the EU, of the unit cost within 700 €/m² (zones A-C) or 800 (D-F),
    times the windows' area; at most € 500.000. None without the climate zone."""
    zona, w = case.get("zona_climatica"), case["serramenti"]["nuovo"]
    if zona not in QUF:
        return None
    rate = Decimal("0.55") if has_envelope_works(case) and _with_heating(case) else TITOLO_II_RATE
    area = window_area(w)
    value = _eu(rate, w["prodotto_ue"]) * min(Decimal(str(w["spesa"])) / area, Decimal(700 if zona in "ABC" else 800)) * area
    return min(value, Decimal(WINDOWS_IMAX)).quantize(Decimal("0.01"), ROUND_HALF_UP)


def shading_incentive(case):
    """II.C: 40 %, +10 made in the EU, of the unit cost within the type's Cmax, times its area, at most the type's Imax. The automatic controls of a
    shading system ("meccanismi" SI: 50 €/m², € 10.000 more) are left out: how the page adds them was not seen."""
    g = case["schermature"]["nuova"]
    cmax, imax = SHADING_CAPS[g["tipologia"]]
    area = Decimal(str(g["estensione_m2"]))
    value = _eu(TITOLO_II_RATE, g["prodotto_ue"]) * min(Decimal(str(g["spesa"])) / area, Decimal(cmax)) * area
    return min(value, Decimal(imax)).quantize(Decimal("0.01"), ROUND_HALF_UP)


CHARGER_RATE = Decimal("0.30")
PV_REGISTER_RATES = {"NO": Decimal("0.20"), "Si, a quello di cui il comma 1, lettera a)": Decimal("0.25"),
                     "Si, a quello di cui il comma 1, lettera b)": Decimal("0.30"), "Si, a quello di cui il comma 1, lettera c)": Decimal("0.35")}


def _charger_cap(g):
    """RA §9.7.3: up to 22 kW by charging point (2.400 € single-phase, 8.400 € three-phase), up to 50 kW 1.200 €/kW, then 60.000 € up to 100 kW
    and 110.000 € above, per infrastructure."""
    kw = Decimal(str(g["potenza_kw"]))
    if kw <= CHARGER_POINTS_UP_TO_KW:
        return Decimal(str(g["punti"])) * (2400 if g["connessione"] == "Monofase" else 8400)
    return kw * 1200 if kw <= 50 else Decimal(60000) if kw <= 100 else Decimal(110000)


def charger_incentive(case):
    """The charger page's "Incentivo" for a private person: 30 % of each charger's expense within its cap (RA §9.7.3; the dialog's own formulas
    were not read), never above the heat pumps' (seen on building 2: € 1.950, the heat pump's). None without the heat pumps' estimate."""
    pumps = _heat_pump_estimate(case) if case.get("zona_climatica") else None
    if pumps is None:
        return None
    own = sum((CHARGER_RATE * min(Decimal(str(g["spesa"])), _charger_cap(g)) for g in case["colonnine"]["colonnine"]), Decimal(0))
    return capped_by_heat_pump(min(own, Decimal(str(case["colonnine"]["costo_totale"]))), pumps).quantize(Decimal("0.01"))


def pv_case_incentive(case):
    """The PV page's "Incentivo Totale" for a private person (CT3Block2AD v4): the register's rate (20 %, 25, 30, 35 % for none, a, b, c) × the unit cost
    within CMAX × kW, plus 20 % of the storage within 1.000 €/kWh, never above the heat pumps' (building 2: 20 kW on € 40.000 -> € 6.000, then the heat
    pump's € 1.950). In a comune under 15.000 inhabitants the page pays 100 %: not foreseen here. None without the heat pumps' estimate."""
    pumps = _heat_pump_estimate(case) if case.get("zona_climatica") else None
    if pumps is None:
        return None
    pv = case["fotovoltaico"]
    kw = pv_kw(pv)
    spend = sum((Decimal(str(m["spesa"])) for m in pv["moduli"]), Decimal(0))
    value = PV_REGISTER_RATES[pv["moduli"][0]["registro"]] * min((spend / kw).quantize(Decimal("0.01")), Decimal(pv_cmax(kw))) * kw
    if pv.get("accumulo") == "SI":
        kwh = Decimal(str(pv["capacita_accumulo_kwh"]))
        value += Decimal("0.20") * min(Decimal(str(pv["spesa_accumulo"])) / kwh, Decimal(PV_STORAGE_CMAX)) * kwh
    return capped_by_heat_pump(value, pumps).quantize(Decimal("0.01"))


# --- What a case must hold -------------------------------------------------------------------------------------------
def _get(case, path):
    for k in path.split("."):
        if isinstance(case, list):
            case = case[int(k)] if k.isdigit() and int(k) < len(case) else None
        elif isinstance(case, dict):
            case = case.get(k)
        else:
            return None
    return case


SAID = {"SI": "sì", "NO": "no"}  # the portal's SI and NO, as a person writes them


def _yes(*options):
    return " (" + " / ".join(SAID.get(o, o) for o in options) + ")"


# (path, question). Asked only when the value is missing; never a codice fiscale or an IBAN, which the person types.
BUILDING_QUESTIONS = (
    ("descrizione", "Come vuoi chiamare l'edificio nell'elenco del portale?"),
    ("regione", "In che regione è l'edificio?"), ("provincia", "In che provincia?"), ("comune", "In che comune?"),
    ("codice_comune", "Codice catastale del comune (visura)?"), ("cap", "CAP dell'edificio?"),
    ("indirizzo", "Indirizzo dell'edificio, senza il civico?"), ("civico", "Numero civico?"),
    ("stato_catastale", "L'immobile è accatastato?"), ("foglio", "Foglio (visura)?"), ("particella", "Particella (visura)?"),
    ("numero_sub", "Quanti subalterni?"), ("sub", "Quali subalterni? Se sono più di uno, separali con «;»."),
    ("categoria", "Categoria catastale (visura)?"), ("data_accatastamento", "Data di accatastamento (gg-mm-aaaa)?"),
    ("ambito", "L'edificio è in ambito residenziale o terziario?"),
    ("pa", "Il proprietario o chi usa l'immobile è una Pubblica Amministrazione o un ente del Terzo Settore non economico?"),
    ("comune_piccolo_o_pubblicistico", "L'immobile appartiene a un Comune con meno di 15.000 abitanti o è per attività pubblicistiche?"),
    ("relativo_a", "A che cosa è relativo l'intervento?"),
    ("impianto_piu_edifici", "L'impianto sostituito serve più edifici?"),
    ("uso_dpr_412", "Destinazione d'uso secondo il D.P.R. 412/93?"),
    ("anno_realizzazione", "Anno di costruzione, anche stimato?"), ("tipologia_edilizia", "Tipologia edilizia?"),
    ("superficie_utile_m2", "Superficie utile in m²?"), ("volume_netto_m3", "Volume netto riscaldato in m³?"),
)
# The owner's block (a kind working for the owner, or a private holder) and an ESCo's own questions: asked only when the page asks them
# (missing_items). The owner's codice fiscale and Partita IVA are not asked: the person types them on the portal, as the SR's.
OWNER_QUESTIONS = (("soggetto.proprietario.ragione_sociale", "Ragione sociale (o nome e cognome) del proprietario dell'immobile?"),
                   ("soggetto.proprietario.operativita", "Operatività del proprietario (testo libero: che cosa fa)?"),
                   ("soggetto.proprietario.settore", "Il proprietario dell'immobile è un privato, una Pubblica Amministrazione o un ente del Terzo Settore?"),
                   ("soggetto.proprietario.assimilabile", "A che cosa è assimilabile il proprietario?"))
ESCO_QUESTIONS = (("soggetto.certificazione_uni_cei", "L'ESCO ha la certificazione UNI CEI 11352?"),
                  ("esco.oltre_70kw", "Il contratto dell'ESCO riguarda interventi oltre 70 kW?"),
                  ("esco.oltre_20m2", "Il contratto dell'ESCO riguarda solare termico oltre 20 m²?"),
                  ("esco.categoria", "Categoria dell'ESCO?"), ("esco.certificazione", "Chi ha la certificazione ESCO?"),
                  ("esco.numero_certificato", "Numero del certificato ESCO?"), ("esco.ente_certificatore", "Ente che ha rilasciato il certificato ESCO?"),
                  ("esco.data_rilascio", "Data di rilascio del certificato ESCO (gg-mm-aaaa)?"),
                  ("esco.data_scadenza", "Data di scadenza del certificato ESCO (gg-mm-aaaa)?"),
                  ("esco.tipo_contratto", "Tipo di contratto tra l'ESCO e il proprietario?"),
                  ("esco.durata_ok", "La durata del contratto rispetta il decreto (mantiene i requisiti per tutta la durata dell'incentivo)?"),
                  ("esco.inizio_contratto", "Data di inizio del contratto (gg-mm-aaaa)?"), ("esco.fine_contratto", "Data di fine del contratto (gg-mm-aaaa)?"),
                  ("esco.mantenimento", "L'amministrazione si fa carico del mantenimento dei requisiti (Decreto Crescita)?"),
                  ("esco.multi_edificio", "Il contratto riguarda più edifici?"),
                  ("esco.dettaglio_costi", "Il contratto ha il dettaglio dei costi per tipo di spesa ammissibile?"),
                  ("esco.spese_ammissibili", "Totale delle spese ammissibili dell'ESCO, in euro?"),
                  ("esco.spese_non_ammissibili", "Totale delle spese non ammissibili dell'ESCO, in euro?"),
                  ("esco.servizi_pagati", "Corrispettivo per i servizi pagato dal cliente all'ESCO, in euro?"),
                  ("esco.incentivo_previsto", "Incentivo Conto Termico previsto dall'ESCO, in euro?"),
                  ("esco.utile_previsto", "Utile d'impresa previsto dall'ESCO, in euro?"))
SUBJECT_TEMPLATE_PATHS = [p for p, _ in OWNER_QUESTIONS + ESCO_QUESTIONS]


def subject_missing(case):
    """(path, question) of the owner's block and the ESCO step, as the page asks them."""
    empty, out, o, e = (None, "", []), [], owner(case), case.get("esco") or {}
    if has_owner_block(case):
        for path, q in OWNER_QUESTIONS:
            k = path.rsplit(".", 1)[1]
            if (k == "operativita" and subject_kind(case) == "Soggetto Privato") or (k == "assimilabile" and o.get("settore") not in OWNER_ASSIMILABILE):
                continue
            if o.get(k) in empty:
                out.append((path, q))
    if is_esco(case):
        sizes = {ESCO_SIZE_KEYS[q] for q in esco_size_asked(case)}
        needed = {"certificazione_uni_cei", *sizes, *ESCO_REQUIRED, *(("inizio_contratto", "fine_contratto") if e.get("durata_ok") == "SI" else ())}
        for path, q in ESCO_QUESTIONS:
            k = path.rsplit(".", 1)[1]
            value = (case.get("soggetto") or {}).get(k) if path.startswith("soggetto.") else e.get(k)
            if k in needed and value in empty:
                out.append((path, q))
    return out


CASE_QUESTIONS = (
    ("contatto.data_nascita", "Data di nascita del Soggetto Responsabile, o del suo rappresentante legale (gg-mm-aaaa)?"),
    ("contatto.referente.nome", "Nome del referente tecnico della richiesta?"),
    ("contatto.referente.cognome", "Cognome del referente tecnico?"),
    ("contatto.referente.cellulare", "Cellulare del referente tecnico?"), ("contatto.referente.email", "Email del referente tecnico?"),
    ("impianto_esistente.terminali", "Terminali di emissione dell'impianto esistente?"),
    ("impianto_esistente.acs", "Come si produce oggi l'acqua calda sanitaria?"),
    ("pdc.fine_lavori", "Data di conclusione dell'intervento (gg-mm-aaaa)?"),
    ("pdc.ultimo_pagamento", "Data dell'ultimo pagamento (gg-mm-aaaa)?"),
    ("pdc.emissione", "Tipologia di emissione dopo l'intervento?"),
    ("pdc.temperatura", "Temperatura media del fluido, in °C?"),
    ("pdc.spesa_ammissibile", "Spesa ammissibile, in euro?"),
    ("pdc.costo_totale", "Costo totale dell'intervento, in euro?"),
    ("pdc.imponibile", "Imponibile delle fatture, in euro?"), ("pdc.iva", "IVA delle fatture, in euro?"),
    ("pdc.iva_costo", "L'IVA è un costo per il Soggetto Responsabile?"),
    ("pdc.causale_ok", "La causale dei bonifici rispetta i requisiti del decreto?"),
    ("amministrativi.referente.nome", "Nome del referente amministrativo?"),
    ("amministrativi.referente.cognome", "Cognome del referente amministrativo?"),
    ("amministrativi.referente.cellulare", "Cellulare del referente amministrativo?"),
    ("amministrativi.referente.email", "Email del referente amministrativo?"),
)
OLD_QUESTIONS = (
    ("oggetto_di_intervento", "è sostituito da questo intervento?"), ("tipologia", "che tipo di generatore è?"),
    ("alimentazione", "con che cosa è alimentato?"), ("potenza_utile_kw", "potenza termica utile in kW?"),
    ("anno", "anno di installazione?"),
)
NEW_QUESTIONS = (
    ("potenza_kw", "potenza termica utile in riscaldamento, in kW?"),
    ("tipologia", "tipologia?"), ("scop", "SCOP?"), ("cop", "COP?"),
    ("efficienza_stagionale", "efficienza energetica stagionale, in %?"),
    ("marca", "marca?"), ("modello", "modello?"),
)


WORKS = (("fine_lavori", "data di conclusione dell'intervento (gg-mm-aaaa)?"), ("ultimo_pagamento", "data dell'ultimo pagamento (gg-mm-aaaa)?"),
         ("costo_totale", "costo totale dell'intervento, in euro?"), ("imponibile", "imponibile delle fatture, in euro?"), ("iva", "IVA delle fatture, in euro?"),
         ("iva_costo", "l'IVA è un costo per il Soggetto Responsabile?"), ("causale_ok", "la causale dei bonifici rispetta i requisiti del decreto?"))
WATER_QUESTIONS = tuple((f"scaldacqua.{k}", f"Scaldacqua: {q}") for k, q in WORKS)
DISTRICT_OWN = (("data_allaccio", "data dell'allaccio alla rete (gg-mm-aaaa)?"),
                ("codice_rete", "codice della rete di teleriscaldamento efficiente (quello della qualifica GSE)?"),
                ("potenza_kw", "potenza nominale della sottostazione installata, in kW?"), ("spesa_ammissibile", "spesa ammissibile, in euro?"))
CHARGER_OWN = (("utenze", "il Soggetto Responsabile ha utenze in bassa o in media tensione?"), ("destinazione_pubblica", "la colonnina ha destinazione pubblica?"),
               ("pod", "codice POD del punto di prelievo (dalla bolletta)?"), ("pod_dedicato", "il POD serve solo la colonnina?"))
CHARGER_UNIT_QUESTIONS = (("connessione", "connessione monofase o trifase?"), ("prequalificato", "è nel Catalogo (apparecchio pre-qualificato)?"),
                          ("marca", "marca?"), ("modello", "modello?"), ("codice_prodotto", "codice prodotto?"),
                          ("potenza_kw", "potenza massima, in kW?"), ("spesa", "spesa ammissibile, in euro?"))
PV_OWN = (("autoconsumo", "l'impianto è in autoconsumo?"), ("accumulo", "c'è un sistema di accumulo?"),
          ("potenza_disponibile_kw", "potenza disponibile sul punto di prelievo, in kW?"),
          ("componenti_nuovi_ce", "moduli e inverter sono nuovi e con marcatura CE (Direttiva 2014/35/UE)?"))
PV_MODULE_QUESTIONS = (("registro", "i moduli sono iscritti al registro dell'art. 12 D.L. 181/2023?"), ("tipologia", "tipologia del modulo?"),
                       ("marca", "marca?"), ("modello", "modello?"), ("potenza_w", "potenza del singolo modulo, in W?"), ("numero", "quanti moduli?"),
                       ("resistenza_pa", "resistenza al carico, in Pa?"), ("spesa", "spesa ammissibile, in euro?"),
                       ("garanzia_90", "garanzia del 90 % di rendimento dopo 10 anni?"), ("coefficiente", "coefficiente di perdita di potenza con la temperatura, in %/°C?"))
PV_INVERTER_QUESTIONS = (("marca", "marca?"), ("modello", "modello?"), ("potenza_kw", "potenza, in kW?"), ("numero", "quanti inverter?"),
                         ("efficienza_97", "rendimento europeo garantito di almeno il 97 %?"))
PV_STORAGE_QUESTIONS = {"capacita_accumulo_kwh": "capacità dell'accumulo, in kWh?", "spesa_accumulo": "spesa ammissibile dell'accumulo, in euro?"}
MICROCOG_OWN = (("sostituzione_funzionale", "è una sostituzione funzionale (il generatore vecchio resta, solo di riserva)?"),
                ("usi_specifici", "c'è calore per processi industriali, artigianali, agricoli, piscine o centri benessere?"))
MICROCOG_PAGE_QUESTIONS = {"quota_altri_usi": "che quota dell'energia termica (da 0 a 100) va a usi diversi dal riscaldamento degli ambienti?",
                           "uso_energia": "per che cosa si usa l'energia termica?"}
MICROCOG_UNIT_QUESTIONS = (("potenza_kwe", "potenza elettrica nominale, in kWe?"), ("rinnovabile", "è alimentato a fonti rinnovabili?"),
                           ("alimentazione", "alimentazione (biomasse, biogas o bioliquidi)?"),
                           ("copertura", "l'energia termica copre climatizzazione e acqua calda?"), ("pes", "PES (risparmio di energia primaria), in %?"),
                           ("marca", "marca?"), ("modello", "modello?"), ("matricola", "matricola?"), ("spesa", "spesa ammissibile, in euro?"))
BIOMASS_OWN = (("emissione", "tipologia di emissione dopo l'intervento?"), ("temperatura", "temperatura media del fluido, in °C?"))
BIOMASS_QUESTIONS = tuple((f"biomassa.{k}", f"Biomassa: {q}") for k, q in WORKS[:2] + BIOMASS_OWN + WORKS[2:])
BIOMASS_UNIT_QUESTIONS = (("tipologia", "caldaia, stufa o termocamino?"), ("alimentazione", "con che cosa è alimentato?"),
                          ("tipo_alimentazione", "alimentazione manuale o automatica?"), ("potenza_kw", "potenza termica utile in riscaldamento, in kW?"),
                          ("rendimento", "rendimento termico utile, in %?"), ("pp", "emissioni di particolato primario (PP), in mg/Nm³?"),
                          ("marca", "marca?"), ("modello", "modello?"), ("matricola", "matricola?"),
                          ("certificazione", "ha la certificazione richiesta (per una caldaia UNI EN 303-5 classe 5; 5 stelle DM 186/2017)?"))
BIOMASS_MORE = {"accumulo_dm3_kw": "accumulo termico, in dm³ per kW (almeno 20 per una caldaia)?", "co": "emissioni di CO, in g/Nm³?",
                "cot": "emissioni di COT, in mg/Nm³?", "nox": "emissioni di NOx, in mg/Nm³?", "rifiuti": "usa la parte biodegradabile dei rifiuti?",
                "prequalificato": "è nel Catalogo?"}
BIOMASS_PAGE_QUESTIONS = {"usi_specifici": "c'è produzione di calore per processi o centri benessere?", "uso_energia": "per che cosa si usa quel calore?",
                          "quota_altri_usi": "che quota dell'energia termica va a usi diversi dal riscaldamento?",
                          "centrale_teleriscaldamento": "il generatore è in una centrale di teleriscaldamento?",
                          "strumenti_certificati": "ci sono strumenti di misura certificati da terzi?", "regolazione": "tipologia di regolazione?",
                          "contabilizzazione": "c'è la contabilizzazione del calore?"}
HYBRID_OWN = (("sistema", "che sistema è (factory made, bivalente, pompa di calore «add on»)?"),
              ("emissione", "tipologia di emissione dopo l'intervento?"), ("temperatura", "temperatura media del fluido, in °C?"))
HYBRID_QUESTIONS = tuple((f"ibrido.{k}", f"Sistema ibrido: {q}") for k, q in WORKS[:2] + HYBRID_OWN + WORKS[2:])
HYBRID_UNIT_QUESTIONS = (("potenza_kw", "potenza termica utile in riscaldamento della pompa di calore, in kW?"), ("tipologia", "tipologia della pompa di calore?"),
                         ("scop", "SCOP della pompa di calore?"), ("efficienza_stagionale", "efficienza energetica stagionale della pompa di calore, in %?"),
                         ("marca", "marca?"), ("modello", "modello?"), ("caldaia", "che caldaia a condensazione?"),
                         ("caldaia_kw", "potenza termica della caldaia, in kW?"), ("rendimento", "rendimento termico utile della caldaia, in %?"),
                         ("matricola", "matricola?"))
HYBRID_MORE = {"denominazione": "denominazione commerciale?", "gwp": "GWP del refrigerante?", "prequalificato": "è nel Catalogo?",
               "inverter": "ha l'inverter?", "alimentazione": "come è alimentata la pompa di calore?", "sistema_composto": "è un sistema composto?",
               "codice_esterna": "codice dell'unità esterna?", "codice_interna": "codice dell'unità interna?"}
HYBRID_PAGE_QUESTIONS = {"funzioni": "la pompa di calore assolve le funzioni del generatore sostituito?", "vincoli": "l'edificio è soggetto a vincoli architettonici?",
                         "usi_specifici": "c'è produzione di calore per usi specifici?", "uso_energia": "per che cosa si usa quel calore?",
                         "quota_altri_usi": "che quota dell'energia termica va a usi diversi dal riscaldamento?", "regolazione": "tipologia di regolazione?",
                         "contabilizzazione": "c'è la contabilizzazione del calore?"}
SOLAR_OWN = (("quota_oltre_minimi", "quota (%) di energia prodotta che supera i minimi del D.Lgs. 28/11?"),
             ("emissione", "tipologia di emissione?"), ("temperatura", "temperatura media del fluido, in °C?"))
SOLAR_QUESTIONS = tuple((f"solare.{k}", f"Solare termico: {q}") for k, q in WORKS[:2] + SOLAR_OWN + WORKS[2:])
SOLAR_UNIT_QUESTIONS = (("circolazione", "circolazione naturale o forzata?"), ("tipologia", "tipo di collettori (piani, sottovuoto, a tubi evacuati, a concentrazione, factory made)?"),
                        ("utilizzo", "per che cosa si usa il calore?"), ("installazione", "dove sono installati?"), ("marca", "marca?"), ("modello", "modello?"))
SOLAR_NUMBER_QUESTIONS = {"area_m2": "area lorda di un collettore, in m²?", "numero": "quanti collettori?", "qcol": "energia termica prodotta Qcol (Solar Keymark), in kWh?",
                          "qsol": "energia termica prodotta Qsol, in kWh?", "area_impianto_m2": "area lorda di un impianto factory made, in m²?",
                          "apertura_m2": "superficie di apertura dell'impianto, in m²?", "numero_impianti": "quanti impianti factory made?",
                          "ql": "energia termica prodotta QL, in MJ?", "collettori_per_impianto": "quanti collettori ha ciascun impianto?",
                          "accumulo_l": "capacità totale di accumulo, in litri?", "spesa": "spesa ammissibile, in euro?"}
SOLAR_MORE = {"solar_keymark": "i collettori sono certificati Solar Keymark?", "prequalificato": "sono nel Catalogo?",
              "solar_cooling": "c'è il solar cooling?"}
# With solar cooling SI (the block of the collector dialog); the optional ones are typed only when the case has them.
SOLAR_COOLING_QUESTIONS = (("accumulo_caldo_l", "accumuli termici di acqua calda, in litri?"), ("integrativo", "sistema di riscaldamento integrativo: caldaia o altro?"),
                           ("integrativo_altro", "quale altro sistema integrativo?"), ("potenza_termica_kw", "potenza termica, in kW?"),
                           ("macchina", "macchina frigorifera: ad assorbimento, adsorbimento, DEC o altro?"), ("potenza_frigorifera_kw", "potenza frigorifera, in kW?"),
                           ("volumi_aria", "volumi d'aria trattata (facoltativo)?"), ("accumulo_freddo_l", "accumuli freddo, in litri (facoltativo)?"),
                           ("macchina_modello", "modello della macchina frigorifera?"))
SOLAR_PAGE_QUESTIONS = {"usi_processo": "c'è calore per processi, piscine o centri benessere?", "rete": "l'impianto serve una rete di teleriscaldamento?",
                        "quota_altri_usi": "che quota dell'energia termica va a usi diversi dal riscaldamento?", "uso_energia": "per che cosa si usa quel calore?",
                        "regolazione": "tipologia di regolazione?", "contabilizzazione": "c'è la contabilizzazione del calore?"}
CHARGER_QUESTIONS = tuple((f"colonnine.{k}", f"Colonnine: {q}") for k, q in WORKS[:2] + CHARGER_OWN + WORKS[2:])
PV_QUESTIONS = tuple((f"fotovoltaico.{k}", f"Fotovoltaico: {q}") for k, q in WORKS[:2] + PV_OWN + WORKS[3:])  # (its total cost is the page's sum)
MICROCOG_QUESTIONS = tuple((f"microcogenerazione.{k}", f"Microcogenerazione: {q}") for k, q in WORKS[:2] + MICROCOG_OWN + WORKS[2:])
DISTRICT_QUESTIONS = tuple((f"teleriscaldamento.{k}", f"Teleriscaldamento: {q}") for k, q in WORKS[:2] + DISTRICT_OWN + WORKS[2:])
WATER_UNIT_QUESTIONS = (("classe", "classe di efficienza energetica?"), ("tipo", "split o monoblocco?"), ("potenza_kw", "potenza termica con aria a 20 °C, in kW?"),
                        ("accumulo_l", "capacità dell'accumulo, in litri?"), ("marca", "marca?"), ("modello", "modello?"), ("spesa", "spesa ammissibile, in euro?"))
LIGHTING_QUESTIONS = (("esistente_kw", "potenza totale dell'illuminazione esistente, in kW?"),
                      ("minima_kw", "potenza totale minima da norma (UNI EN 12464-1) con l'illuminazione esistente, in kW?"),
                      ("tipologia", "tipologia di illuminazione prevalente?"), ("altro", "quale tipologia («Altro»)?"))
RELAMPING_OWN = (("tipologia", "lampade a LED o ad alta efficienza?"), ("uso", "illuminazione d'interni, pertinenze esterne o entrambe?"),
                 ("potenza_kw", "potenza totale del nuovo sistema d'illuminazione, in kW?"), ("efficienza_lm_w", "efficienza luminosa minima delle lampade, in lm/W?"),
                 ("prodotto_ue", "le lampade sono prodotte nell'Unione Europea?"))
RELAMPING_QUESTIONS = tuple((f"relamping.{k}", f"Illuminazione: {q}") for k, q in WORKS[:2] + RELAMPING_OWN + WORKS[2:])
RELAMPING_SIDE_QUESTIONS = {"superficie_interna_m2": "superficie utile interna interessata, in m²?", "indice_resa_interna": "indice di resa cromatica delle lampade per interni?",
                            "superficie_esterna_m2": "superficie delle pertinenze esterne interessata, in m²?", "indice_resa_esterna": "indice di resa cromatica delle lampade per esterni?"}
BACS_OWN = (("classe_b", "le tecnologie installate raggiungono almeno la classe B della UNI EN ISO 52120-1?"),
            ("sistemi", "quale sistema riguarda l'intervento?"), ("prodotto_ue", "i componenti sono prodotti nell'Unione Europea?"))
BACS_QUESTIONS = tuple((f"bacs.{k}", f"Building automation: {q}") for k, q in WORKS[:2] + BACS_OWN + WORKS[2:])
NZEB_OWN = (("nzeb", "l'edificio, dopo i lavori, rispetta la classificazione di edificio a energia quasi zero?"),
            ("ape_nzeb", "l'APE dopo i lavori riporta la classificazione nZEB?"), ("demolizione", "l'edificio è demolito e ricostruito?"),
            ("prodotto_ue", "i componenti sono prodotti nell'Unione Europea?"),
            ("quota_acs_rinnovabile", "quota (%) del fabbisogno di acqua calda sanitaria coperta da fonte rinnovabile?"),
            ("quota_rinnovabile", "quota (%) del fabbisogno energetico coperta da fonte rinnovabile?"),
            ("superficie_post_m2", "superficie utile dopo l'intervento, in m²?"), ("volume_post_m3", "volume dopo l'intervento, in m³?"))
NZEB_QUESTIONS = tuple((f"nzeb.{k}", f"nZEB: {q}") for k, q in WORKS[:2] + NZEB_OWN + (("costo_totale", "spesa ammissibile sostenuta, in euro?"),) + WORKS[3:])
APE_QUESTIONS = tuple((f"ape_de.{k}", f"Diagnosi e APE: {q}") for k, q in (
    ("diagnosi_pre", "è stata fatta la diagnosi energetica prima dei lavori?"), ("ape_post", "è stato redatto l'APE dopo i lavori?"),
    ("epgl_ante", "EPgl prima dei lavori, in kWh/m²?"), ("classe_ante", "classe energetica prima dei lavori?"),
    ("epgl_post", "EPgl dopo i lavori, in kWh/m²?"), ("classe_post", "classe energetica dopo i lavori?"),
    ("costo_diagnosi", "costo della diagnosi energetica, in euro?"), ("costo_ape", "costo dell'APE, in euro?")) + WORKS[3:])
ENVELOPE_ASK = {"coperture": "Coperture esistenti: per ciascuna, tipologia (a falde, piana, altro), se è oggetto di intervento, e i dettagli (spessore in cm, "
                             "superficie in m², trasmittanza prima dei lavori in W/m²K)?",
                "solai": "Solai esistenti: per ciascuno, contro-terra o interpiano, tipologia, se è oggetto di intervento, spessore, superficie, trasmittanza?",
                "pareti": "Pareti esistenti: per ciascuna, orientamento, tipologia, se separa dall'esterno o da locali non climatizzati, se è oggetto di intervento, "
                          "spessore, superficie, trasmittanza?",
                "chiusure": "Chiusure trasparenti esistenti: per ciascun tipo, quante, larghezza e altezza in cm, telaio, vetro, trasmittanza, se sono oggetto di intervento?"}
ENVELOPE_OWN = (("requisito", "requisito: trasmittanza dei singoli componenti nei limiti, o EPi almeno dimezzato?"),)
ENVELOPE_QUESTIONS = tuple((f"involucro.{k}", f"Isolamento: {q}") for k, q in WORKS[:2] + ENVELOPE_OWN + WORKS[2:])
ENVELOPE_EPI = {"epi_ante": "EPi prima dei lavori?", "epi_post": "EPi dopo i lavori?"}
ENVELOPE_NAMES = {"copertura": "copertura", "solaio": "solaio", "parete": "parete"}
ENVELOPE_KIND_QUESTIONS = {
    "copertura": (("prodotto_ue", "i componenti sono prodotti nell'Unione Europea?"), ("isolamento", "isolamento esterno, interno/intercapedine o copertura ventilata?"),
                  ("estensione", "si interviene sull'intera copertura o in parte?"), ("spesa", "spesa ammissibile, in euro?")),
    "solaio": (("prodotto_ue", "i componenti sono prodotti nell'Unione Europea?"), ("tipo_pavimento", "tipologia del solaio?"),
               ("estensione", "si interviene sull'intero solaio o in parte?"), ("isolamento", "isolamento interno/intercapedine o esterno?"),
               ("spessore_cm", "spessore dopo i lavori, in cm?"), ("superficie_m2", "superficie isolata, in m²?"),
               ("trasmittanza", "trasmittanza dopo i lavori, in W/m²K?"), ("spesa", "spesa ammissibile, in euro?")),
    "parete": (("prodotto_ue", "i componenti sono prodotti nell'Unione Europea?"), ("tipologia", "tipologia della parete?"),
               ("estensione", "si interviene sull'intera parete o in parte?"), ("isolamento", "isolamento interno/intercapedine, esterno o parete ventilata?"),
               ("orientamento", "orientamento della parete?"), ("spessore_cm", "spessore dopo i lavori, in cm?"), ("superficie_m2", "superficie isolata, in m²?"),
               ("trasmittanza", "trasmittanza dopo i lavori, in W/m²K?"), ("spesa", "spesa ammissibile, in euro?"))}
PITCH_QUESTIONS = (("spessore_cm", "spessore dopo i lavori, in cm?"), ("superficie_m2", "superficie isolata, in m²?"), ("trasmittanza", "trasmittanza dopo i lavori, in W/m²K?"))
INSULATION_QUESTIONS = (("materiale", "materiale isolante?"), ("spessore_cm", "spessore dell'isolante, in cm?"),
                        ("conducibilita", "conducibilità termica dalla scheda tecnica, in W/mK?"), ("marca", "marca?"), ("modello", "modello?"),
                        ("trasmittanza", "trasmittanza dopo i lavori, in W/m²K?"))
WINDOWS_OWN = (("congiunta", "valvole termostatiche o termoregolazione installate insieme ai serramenti, o già presenti?"),)
WINDOWS_QUESTIONS = tuple((f"serramenti.{k}", f"Serramenti: {q}") for k, q in WORKS[:2] + WINDOWS_OWN + WORKS[2:])
WINDOW_UNIT_QUESTIONS = (("altezza_cm", "altezza del nuovo serramento, in cm?"), ("larghezza_cm", "larghezza, in cm?"), ("numero", "quanti serramenti sostituiti?"),
                         ("telaio", "tipologia del telaio?"), ("vetro", "tipologia del vetro?"), ("caratteristiche", "altre caratteristiche (basso emissivo, argon...)?"),
                         ("trasmittanza", "trasmittanza termica, in W/m²K?"), ("prodotto_ue", "è prodotto nell'Unione Europea?"), ("marca", "marca?"),
                         ("modello", "modello?"), ("spesa", "spesa ammissibile, in euro?"))
SHADING_QUESTIONS = tuple((f"schermature.{k}", f"Schermature: {q}") for k, q in WORKS)
SHADING_UNIT_QUESTIONS = (("tipologia", "che sistema (fisso, mobile, automatico, filtri solari)?"), ("estensione_m2", "superficie della schermatura, in m²?"),
                          ("orientamento", "orientamento (da est-sud-est a ovest)?"), ("classe", "classe di prestazione (almeno 4)?"),
                          ("gtot", "fattore solare gtot (al massimo 0,35)?"), ("prodotto_ue", "è prodotta nell'Unione Europea?"),
                          ("meccanismi", "ci sono meccanismi automatici di regolazione?"), ("marca", "marca?"), ("modello", "modello?"),
                          ("spesa", "spesa ammissibile, in euro?"))
REFERENTE = ("nome", "cognome", "cellulare", "email")
LONG_LIST = 12  # longer lists (categoria catastale, D.P.R. 412) aren't spelled out in a question


def _options(path):
    options = CHOICES.get(pattern(path), ())
    return tuple(options) if 0 < len(options) <= LONG_LIST else ()


def missing_items(case):
    """(path, question) for what the case doesn't hold yet, in the portal's order."""
    return [(p, q + (_yes(*o) if o else "")) for p, q, o in _missing(case)]


def _missing(case):
    """(path, question, the portal's options when they are few) for what the case doesn't hold yet."""
    empty = (None, "", [])
    out = []
    ask = lambda path, q: out.append((path, q, _options(path)))  # noqa: E731
    b = case.get("edificio")
    if b is not None:
        made_up = str(b.get("descrizione", "")).startswith(MADE_UP_PREFIX) and b.get("foglio") in empty and b.get("particella") in empty
        for k, q in BUILDING_QUESTIONS:
            if b.get(k) in empty and not (made_up and k in ("foglio", "particella")):
                ask(f"edificio.{k}", q)
    elif "ambito" not in case and "edificio_terziario" not in case:
        ask("ambito", "L'edificio, già sul portale, è in ambito residenziale o terziario?")
    if b is not None:
        if b.get("impianto_piu_edifici") == "SI" and b.get("numero_edifici") in empty:
            ask("edificio.numero_edifici", "Quanti edifici serve l'impianto (il portale ne accetta al massimo 5)?")
        if b.get("tipologia_edilizia") == "Altro" and b.get("tipologia_altro") in empty:
            ask("edificio.tipologia_altro", "Tipologia edilizia «Altro»: quale?")
        if b.get("relativo_a") == "Intero edificio" and b.get("numero_scale") in empty:
            ask("edificio.numero_scale", "Quante scale ha l'edificio (numeri o lettere)?")
    whole = {"contatto.referente": "Referente tecnico della richiesta: nome, cognome, cellulare ed email?",
             "amministrativi.referente": "Referente amministrativo: lo stesso, o un altro (nome, cognome, cellulare ed email)?"}
    none_of = {g for g in whole if not (g == "amministrativi.referente" and case.get("_stesso")) and all(_get(case, f"{g}.{k}") in empty for k in REFERENTE)}
    pumps, heaters, district, bio, sun = has_heat_pumps(case), has_water_heaters(case), has_district_heating(case), has_biomass(case), has_solar(case)
    boilers = bool(biomass_boilers(case))
    hybrid, relamp, bacs, nzeb, cog = has_hybrids(case), has_relamping(case), has_bacs(case), has_nzeb(case), has_microcog(case)
    for p, q in CASE_QUESTIONS + (WATER_QUESTIONS if heaters else ()) + (DISTRICT_QUESTIONS if district else ()) + (HYBRID_QUESTIONS if hybrid else ()) \
            + (BIOMASS_QUESTIONS if bio else ()) + (SOLAR_QUESTIONS if sun else ()) + (RELAMPING_QUESTIONS if relamp else ()) + (BACS_QUESTIONS if bacs else ()) \
            + (NZEB_QUESTIONS if nzeb else ()) + (APE_QUESTIONS if has_ape_de(case) else ()) + (MICROCOG_QUESTIONS if cog else ()) \
            + (CHARGER_QUESTIONS if has_chargers(case) else ()) + (PV_QUESTIONS if has_pv(case) else ()) + (ENVELOPE_QUESTIONS if has_envelope_works(case) else ()) \
            + (WINDOWS_QUESTIONS if has_windows(case) else ()) + (SHADING_QUESTIONS if has_shading(case) else ()):
        group = p.rsplit(".", 1)[0]
        if (not pumps and p.startswith("pdc.")) or (p == "impianto_esistente.terminali" and not (pumps or hybrid or district or bio or sun or nzeb or cog
                                                                                                 or has_windows(case) or has_shading(case))):
            continue  # (the terminals show for any heating intervention, and nZEB)
        if p == "impianto_esistente.acs" and not (has_titolo_iii(case) or nzeb):
            continue  # (the hot water only with a Titolo III intervention or nZEB)
        if p in ("biomassa.emissione", "biomassa.temperatura") and not boilers:
            continue  # (shown only with a boiler)
        if group in none_of:
            if p.endswith(".nome"):  # four questions in one
                ask(group, whole[group])
        elif _get(case, p) in empty and not (group == "amministrativi.referente" and case.get("_stesso")):
            ask(p, q)
    old = _get(case, "impianto_esistente.generatori") or []
    if not old:
        ask("impianto_esistente.generatori", "Quali generatori ci sono oggi (tipo, alimentazione, potenza utile, anno, sostituito o no)?")
    for i, g in enumerate(old):
        for k, q in OLD_QUESTIONS:
            if g.get(k) in empty:
                ask(f"impianto_esistente.generatori.{i}.{k}", f"Generatore esistente {i + 1}: {q}")
        if is_combustion(g) and g.get("potenza_nominale_kw") in empty:
            ask(f"impianto_esistente.generatori.{i}.potenza_nominale_kw", f"Generatore esistente {i + 1}: potenza termica nominale (al focolare) in kW?")
    if old and all(is_water_heater(g) for g in old):  # RA §9.13.1: in a building with a heating system
        ask("impianto_esistente.generatori", "Con che cosa si riscalda l'edificio (il generatore che resta: tipo, alimentazione, potenza utile, anno)?")
    opaque, windows = needs_envelope(case)
    for kind, on in (("coperture", opaque), ("solai", opaque), ("pareti", opaque), ("chiusure", windows)):
        if on and not _get(case, f"involucro_esistente.{kind}"):
            ask(f"involucro_esistente.{kind}", ENVELOPE_ASK[kind])
    if opaque and _get(case, "involucro_esistente.piu_tipologie_copertura") in empty:
        ask("involucro_esistente.piu_tipologie_copertura", "La copertura ha più tipologie costruttive?")
    if relamp or bacs or nzeb:
        light = _get(case, "impianto_esistente.illuminazione") or {}
        for k, q in LIGHTING_QUESTIONS:
            if light.get(k) in empty and (k != "altro" or light.get("tipologia") == "Altro"):
                ask(f"impianto_esistente.illuminazione.{k}", f"Illuminazione esistente: {q}")
    if relamp:
        rel = case.get("relamping") or {}
        for k, on in zip(("superficie_interna_m2", "indice_resa_interna", "superficie_esterna_m2", "indice_resa_esterna"), [x for x in relamping_sides(rel) for _ in (0, 1)]):
            if on and rel.get(k) in empty:
                ask(f"relamping.{k}", f"Illuminazione: {RELAMPING_SIDE_QUESTIONS[k]}")
    if hybrid:
        _hybrid_missing(case, ask)
    units = _get(case, "biomassa.generatori") or []
    if bio and not units:
        ask("biomassa.generatori", "Quali generatori a biomassa sono stati installati (caldaia, stufa o termocamino, combustibile, potenza, rendimento, PP, marca, modello, matricola)?")
    for i, g in enumerate(units):
        for k, q in BIOMASS_UNIT_QUESTIONS:
            if g.get(k) in empty:
                ask(f"biomassa.generatori.{i}.{k}", f"Generatore a biomassa {i + 1}: {q}")
        if g.get("tipologia") == "Caldaia" and g.get("accumulo_dm3_kw") in empty:
            ask(f"biomassa.generatori.{i}.accumulo_dm3_kw", f"Generatore a biomassa {i + 1}: {BIOMASS_MORE['accumulo_dm3_kw']}")
        if (_number(g.get("potenza_kw")) or 0) > 500:
            for k in ("co", "cot", "nox"):
                if g.get(k) in empty:
                    ask(f"biomassa.generatori.{i}.{k}", f"Generatore a biomassa {i + 1}: {BIOMASS_MORE[k]}")
    b_page = case.get("biomassa") or {}
    if bio:
        try:
            if boilers and Decimal(str(b_page.get("temperatura"))) > 45 and b_page.get("regolazione") in empty:
                ask("biomassa.regolazione", "Biomassa: fluido oltre 45 °C, che regolazione c'è?")
        except ArithmeticError:
            pass
        if biomass_kw(case) > 200 and b_page.get("contabilizzazione") in empty:
            ask("biomassa.contabilizzazione", "Biomassa: oltre 200 kW, c'è la contabilizzazione del calore?")
        if b_page.get("usi_specifici") == "SI":
            if b_page.get("uso_energia") in empty:
                ask("biomassa.uso_energia", "Biomassa: per che cosa si usa il calore di processo?")
            if b_page.get("quota_altri_usi") in empty:
                ask("biomassa.quota_altri_usi", "Biomassa: che quota dell'energia termica (da 0 a 100) va a usi diversi dal riscaldamento degli ambienti?")
        if b_page.get("centrale_teleriscaldamento") == "SI" and b_page.get("strumenti_certificati") in empty:
            ask("biomassa.strumenti_certificati", "Biomassa in una centrale di teleriscaldamento: ci sono strumenti di misura certificati da terzi?")
    panels = _get(case, "solare.collettori") or []
    if sun and not panels:
        ask("solare.collettori", "Quali collettori solari sono stati installati (tipo, numero, area di un collettore, Qcol, accumulo, uso, installazione, spesa, marca, modello)?")
    for i, g in enumerate(panels):
        for k, q in SOLAR_UNIT_QUESTIONS:
            if g.get(k) in empty:
                ask(f"solare.collettori.{i}.{k}", f"Collettori solari: {q}")
        for k in solar_unit_keys(g) if g.get("tipologia") not in empty else ("area_m2", "numero", "qcol", "accumulo_l", "spesa"):
            if g.get(k) in empty:
                ask(f"solare.collettori.{i}.{k}", f"Collettori solari: {SOLAR_NUMBER_QUESTIONS[k]}")
        if g.get("prequalificato", "NO") == "NO" and g.get("solar_keymark") in empty:
            ask(f"solare.collettori.{i}.solar_keymark", f"Collettori solari: {SOLAR_MORE['solar_keymark']}")
        if g.get("solar_cooling") == "SI":
            for k, q in SOLAR_COOLING_QUESTIONS:
                if k in SOLAR_COOLING_REQUIRED and g.get(k) in empty:
                    ask(f"solare.collettori.{i}.{k}", f"Solar cooling: {q}")
    s_page = case.get("solare") or {}
    if sun:
        try:
            if Decimal(str(s_page.get("temperatura"))) > 45 and s_page.get("regolazione") in empty:
                ask("solare.regolazione", "Solare termico: fluido oltre 45 °C, che regolazione c'è?")
        except ArithmeticError:
            pass
        if sum((solar_area(g) or 0) for g in panels) > SOLAR_METERING_OVER_M2 and s_page.get("contabilizzazione") in empty:
            ask("solare.contabilizzazione", "Solare termico: oltre 100 m², c'è la contabilizzazione del calore?")
        if "SI" in (s_page.get("usi_processo"), s_page.get("rete")) and s_page.get("quota_altri_usi") in empty:
            ask("solare.quota_altri_usi", "Solare termico: che quota dell'energia termica (da 0 a 100) va a usi diversi dal riscaldamento degli ambienti?")
        if s_page.get("usi_processo") == "SI" and s_page.get("uso_energia") in empty:
            ask("solare.uso_energia", "Solare termico: per che cosa si usa il calore di processo?")
    if has_envelope_works(case):
        _envelope_works_missing(case, ask)
    for part, unit, questions, what in (("serramenti", "nuovo", WINDOW_UNIT_QUESTIONS, "Nuovo serramento"), ("schermature", "nuova", SHADING_UNIT_QUESTIONS, "Schermatura")):
        if (has_windows(case) if part == "serramenti" else has_shading(case)):
            rec = _get(case, f"{part}.{unit}") or {}
            for k, q in questions:
                if not isinstance(rec, dict) or rec.get(k) in empty:
                    ask(f"{part}.{unit}.{k}", f"{what}: {q}")
    if has_shading(case) and not has_windows(case) and _get(case, "schermature.chiusure_conformi") in empty:
        ask("schermature.chiusure_conformi", "Schermature senza sostituire i serramenti: le chiusure trasparenti esistenti rispettano già il DM 26 giugno 2015?")
    chargers = _get(case, "colonnine.colonnine") or []
    if has_chargers(case) and not chargers:
        ask("colonnine.colonnine", "Quali colonnine sono state installate (connessione, potenza, punti di ricarica, marca, modello, codice prodotto, spesa)?")
    for i, g in enumerate(chargers):
        for k, q in CHARGER_UNIT_QUESTIONS:
            if g.get(k) in empty:
                ask(f"colonnine.colonnine.{i}.{k}", f"Colonnina {i + 1}: {q}")
        if (_number(g.get("potenza_kw")) or 0) <= CHARGER_POINTS_UP_TO_KW and g.get("punti") in empty:
            ask(f"colonnine.colonnine.{i}.punti", f"Colonnina {i + 1}: quanti punti di ricarica (fino a 22 kW)?")
    modules = _get(case, "fotovoltaico.moduli") or []
    if has_pv(case) and not modules:
        ask("fotovoltaico.moduli", "Quali moduli fotovoltaici e inverter sono stati installati (tipo, potenza, numero, marca, modello, spesa; per l'inverter potenza e numero)?")
    for i, m in enumerate(modules):
        for k, q in PV_MODULE_QUESTIONS:
            if m.get(k) in empty:
                ask(f"fotovoltaico.moduli.{i}.{k}", f"Moduli fotovoltaici {i + 1}: {q}")
        if not m.get("inverter"):
            ask(f"fotovoltaico.moduli.{i}.inverter", f"Moduli fotovoltaici {i + 1}: quali inverter (marca, modello, potenza, numero)?")
        for j, v in enumerate(m.get("inverter") or []):
            for k, q in PV_INVERTER_QUESTIONS:
                if v.get(k) in empty:
                    ask(f"fotovoltaico.moduli.{i}.inverter.{j}.{k}", f"Inverter {j + 1} dei moduli {i + 1}: {q}")
    if has_pv(case) and _get(case, "fotovoltaico.accumulo") == "SI":
        for k, q in PV_STORAGE_QUESTIONS.items():
            if _get(case, f"fotovoltaico.{k}") in empty:
                ask(f"fotovoltaico.{k}", f"Fotovoltaico: {q}")
    cogs = _get(case, "microcogenerazione.generatori") or []
    if cog and not cogs:
        ask("microcogenerazione.generatori", "Quali microcogeneratori sono stati installati (potenza in kWe, alimentazione, PES, marca, modello, matricola, spesa)?")
    for i, g in enumerate(cogs):
        for k, q in MICROCOG_UNIT_QUESTIONS:
            if g.get(k) in empty:
                ask(f"microcogenerazione.generatori.{i}.{k}", f"Microcogeneratore {i + 1}: {q}")
    if cog and _get(case, "microcogenerazione.sostituzione_funzionale") == "SI":  # (GSE asks them after this answer, not after the process heat: portale)
        for k, q in MICROCOG_PAGE_QUESTIONS.items():
            if _get(case, f"microcogenerazione.{k}") in empty:
                ask(f"microcogenerazione.{k}", f"Microcogenerazione (il portale lo chiede con la sostituzione funzionale): {q}")
    water = _get(case, "scaldacqua.generatori") or []
    if heaters and not water:
        ask("scaldacqua.generatori", "Quali scaldacqua a pompa di calore sono stati installati (classe, split o monoblocco, potenza, litri, marca, modello, spesa)?")
    for i, g in enumerate(water):
        for k, q in WATER_UNIT_QUESTIONS:
            if g.get(k) in empty:
                ask(f"scaldacqua.generatori.{i}.{k}", f"Scaldacqua {i + 1}: {q}")
    new = _get(case, "pdc.generatori") or []
    if not new and pumps:
        ask("pdc.generatori", "Quali pompe di calore sono state installate (potenza, tipologia, SCOP, efficienza stagionale, marca, modello)?")
    for i, g in enumerate(new):
        at = f"pdc.generatori.{i}"
        not_shown = ("scop", "efficienza_stagionale") if is_double_duct(g) else ("cop",)
        for k, q in NEW_QUESTIONS:
            if g.get(k) in empty and k not in not_shown:
                ask(f"{at}.{k}", f"Pompa di calore {i + 1}: {q}")
        if g.get("tipologia") == "Aria/aria" and g.get("denominazione") in empty:
            out.append((f"{at}.denominazione", f"Pompa di calore {i + 1}: denominazione commerciale?", tuple(denominations(g))))
        if needs_gwp(g) and g.get("gwp") is None:
            ask(f"{at}.gwp", f"Pompa di calore {i + 1}: GWP del refrigerante?")
    pdc = case.get("pdc", {})
    try:
        if Decimal(str(pdc.get("temperatura"))) > 45 and pdc.get("regolazione") in empty:
            ask("pdc.regolazione", "Fluido oltre 45 °C: che regolazione c'è?")
        if sum(Decimal(str(g.get("potenza_kw") or 0)) for g in new) > 200 and pdc.get("contabilizzazione") in empty:
            ask("pdc.contabilizzazione", "Oltre 200 kW: c'è la contabilizzazione del calore?")
    except ArithmeticError:
        pass
    if pdc.get("usi_specifici") == "SI":
        if pdc.get("uso_energia") in empty:
            ask("pdc.uso_energia", "Usi specifici: per che cosa si usa quel calore?")
        if pdc.get("quota_altri_usi") in empty:
            ask("pdc.quota_altri_usi", "Usi specifici: che quota dell'energia termica (da 0 a 100) va a usi diversi dal riscaldamento degli ambienti?")
    if _get(case, "soggetto.assimilabile") in ("Azienda agricola", "Impresa operante nel settore forestale", "Impresa") \
            and _get(case, "soggetto.dimensione") in empty:
        ask("soggetto.dimensione", "Dimensione dell'impresa?")
    for path, q in subject_missing(case):
        ask(path, q)
    if _get(case, "contatto.canale") == "PEC" and _get(case, "contatto.pec") in empty:
        ask("contatto.pec", "Indirizzo PEC per le comunicazioni?")
    # Two documents that disagree: the case holds no value, and the question says what each one shows.
    seen = {p: "" if p.startswith(PRIVATE_PATHS) else f": {_no_names(case, redact(str(t))).rstrip('.')}" for p, t in (case.get("_conflitti") or {}).items()
            if _get(case, p) in empty and not _told(case, p)}
    out = [(p, "".join([q] + [f" I documenti non sono d'accordo{t}." for c, t in seen.items() if c == p or c.startswith(p + ".")]), o) for p, q, o in out]
    asked = {p for p, _, _ in out}
    out += [(p, f"{_question_for(p)} I documenti non sono d'accordo{t}.", _options(p)) for p, t in seen.items()
            if p not in asked and not any(p.startswith(a + ".") for a in asked)]
    return out


def _envelope_works_missing(case, ask):
    """II.A: the EPi route's two values, then each kind insulated: its own questions, a roof's pitches, a roof's or a wall's insulations."""
    empty = (None, "")
    inv = case.get("involucro") or {}
    if inv.get("requisito") == ENVELOPE_REQUIREMENTS[1]:
        for k, q in ENVELOPE_EPI.items():
            if inv.get(k) in empty:
                ask(f"involucro.{k}", f"Isolamento: {q}")
    kinds = [k for k, _ in envelope_kinds(case)]
    if not kinds:
        ask("involucro.copertura", "Isolamento: che cosa è isolato (copertura, solaio, pareti), con che isolante, quanti m² e a che spesa?")
    for key in kinds:
        part = inv[key]
        for k, q in ENVELOPE_KIND_QUESTIONS[key]:
            if part.get(k) in empty:
                ask(f"involucro.{key}.{k}", f"Isolamento della {key if key != 'solaio' else 'soletta del solaio'}: {q}".replace("della soletta del solaio", "del solaio"))
        if key == "copertura":
            pitches = part.get("falde") or []
            if not pitches:
                ask("involucro.copertura.falde", "Isolamento della copertura: le falde isolate (spessore, superficie, trasmittanza dopo i lavori)?")
            for i, f in enumerate(pitches):
                for k, q in PITCH_QUESTIONS:
                    if not isinstance(f, dict) or f.get(k) in empty:
                        ask(f"involucro.copertura.falde.{i}.{k}", f"Falda {i + 1}: {q}")
        for i, iso in enumerate(part.get("isolanti") or [] if key != "solaio" else []):
            for k, q in INSULATION_QUESTIONS:
                if not isinstance(iso, dict) or iso.get(k) in empty:
                    ask(f"involucro.{key}.isolanti.{i}.{k}", f"Isolante {i + 1} della {key}: {q}")
            if isinstance(iso, dict) and iso.get("materiale") == "Altro" and iso.get("altro") in empty:
                ask(f"involucro.{key}.isolanti.{i}.altro", f"Isolante {i + 1} della {key}: quale materiale, se «Altro»?")


def _hybrid_missing(case, ask):
    """The hybrid's own questions: the page's (by system), then each unit's (one per replaced heating generator, the heat pump and its boiler)."""
    empty = (None, "", [])
    hyb = case.get("ibrido") or {}
    system = hyb.get("sistema")
    if system == HYBRID_SYSTEMS[1] and hyb.get("funzioni") in empty:
        ask("ibrido.funzioni", "Sistema ibrido bivalente: la pompa di calore assolve le funzioni del generatore sostituito?")
    if system == HYBRID_SYSTEMS[2] and hyb.get("vincoli") in empty:
        ask("ibrido.vincoli", "Pompa di calore «add on»: l'edificio è soggetto a vincoli architettonici?")
    if hyb.get("usi_specifici") == "SI":
        if hyb.get("uso_energia") in empty:
            ask("ibrido.uso_energia", "Sistema ibrido: per che cosa si usa il calore per usi specifici?")
        if hyb.get("quota_altri_usi") in empty:
            ask("ibrido.quota_altri_usi", "Sistema ibrido: che quota dell'energia termica (da 0 a 100) va a usi diversi dal riscaldamento degli ambienti?")
    try:
        if Decimal(str(hyb.get("temperatura"))) > 45 and hyb.get("regolazione") in empty:
            ask("ibrido.regolazione", "Sistema ibrido: fluido oltre 45 °C, che regolazione c'è?")
    except ArithmeticError:
        pass
    if hybrid_asks_metering(case) and hyb.get("contabilizzazione") in empty:
        ask("ibrido.contabilizzazione", "Sistema ibrido: oltre 200 kW tra pompa di calore e caldaia, c'è la contabilizzazione del calore?")
    units = _get(case, "ibrido.generatori") or []
    if not units:
        ask("ibrido.generatori", "Quali sistemi ibridi sono stati installati (pompa di calore: potenza, tipologia, SCOP, efficienza stagionale, marca, modello; "
                                 "caldaia: tipo, potenza, rendimento, matricola)?")
    for i, g in enumerate(units):
        for k, q in HYBRID_UNIT_QUESTIONS:
            if g.get(k) in empty:
                ask(f"ibrido.generatori.{i}.{k}", f"Sistema ibrido {i + 1}: {q}")
        if g.get("tipologia") == "Aria/aria" and g.get("denominazione") in empty:
            ask(f"ibrido.generatori.{i}.denominazione", f"Sistema ibrido {i + 1}: {HYBRID_MORE['denominazione']}")
        if needs_gwp(g) and g.get("gwp") is None:
            ask(f"ibrido.generatori.{i}.gwp", f"Sistema ibrido {i + 1}: {HYBRID_MORE['gwp']}")


def _told(case, path):
    """Whether the tecnico answered for this value (a null one too: an optional value they leave empty)."""
    return str(source_of(case, path) or "").strip().lower() == "tecnico"


def _no_names(case, text):
    """A contact's name and surname cut from a reason or a disagreement, where a document's words may carry them."""
    for group in ("contatto.referente", "amministrativi.referente"):
        for k in ("nome", "cognome"):
            v = _get(case, f"{group}.{k}")
            if isinstance(v, str) and len(v) > 2:
                text = re.sub(rf"(?<!\w){re.escape(v)}(?!\w)", "…", text, flags=re.I)
    return text


def missing(case):
    return [q for _, q in missing_items(case)]


def for_the_code(case, today=None):
    """What Claude must fix by itself before any message: labels the portal doesn't have, numbers and dates in another form,
    a conflict that still has a value. In English: never shown to the professional."""
    out = shape_problems(case)
    if out:
        return out
    out = [w for p in _leaves(_body(case)) if (w := wrong_form(p, _get(case, p), today)) and not refused(p, _get(case, p), source_of(case, p) or "", today)]
    known = {pattern(p) for p in _leaves(template(), every=True)}
    for p in case.get("_conflitti") or {}:
        if pattern(p) not in known:
            out.append(f"_conflitti: {p} is not a path of the case")
        elif _get(case, ".".join(p.split(".")[:-1])) is None and p.split(".")[-2:-1] and p.split(".")[-2].isdigit():
            out.append(f"_conflitti: {p}: the case has no such row")
        elif _get(case, p) not in (None, "") and not _told(case, p):
            out.append(f"{p}: in _conflitti and with a value: leave it null to be asked, or, once the tecnico has answered, give it the source \"tecnico\"")
    out += [f"fonti: {p} is in the sources but not in the case" for p in case.get("fonti") or {} if _get(case, p) in (None, "", [], {})
            and not (p in (case.get("_conflitti") or {}) and _told(case, p)) and not (p.startswith("amministrativi.referente") and case.get("_stesso"))]
    if out:
        return out
    return out


def _number(v):
    try:
        n = Decimal(str(v))
        return n if n.is_finite() else None
    except ArithmeticError:
        return None


def not_accepted(case, today=None):
    """What the professional must hear: true or given values the portal doesn't take (Italian)."""
    out = [t for p in _leaves(_body(case)) if (t := refused(p, _get(case, p), source_of(case, p) or "", today))]
    a, b = _get(case, "pdc.spesa_ammissibile"), _get(case, "pdc.costo_totale")
    a, b = _number(a), _number(b)  # (a value in another form is said above)
    if a is not None and b is not None and a > b:
        out.append("La spesa ammissibile supera il costo totale.")
    c = _get(case, "scaldacqua.costo_totale")
    spent = [n for g in _get(case, "scaldacqua.generatori") or [] if (n := _number(g.get("spesa"))) is not None]
    if _number(c) is not None and sum(spent) > _number(c):
        out.append("Scaldacqua: la spesa ammissibile supera il costo totale.")
    a, b = _number(_get(case, "teleriscaldamento.spesa_ammissibile")), _number(_get(case, "teleriscaldamento.costo_totale"))
    if a is not None and b is not None and a > b:
        out.append("Teleriscaldamento: la spesa ammissibile supera il costo totale.")
    spent = [n for g in _get(case, "colonnine.colonnine") or [] if isinstance(g, dict) and (n := _number(g.get("spesa"))) is not None]
    if _number(_get(case, "colonnine.costo_totale")) is not None and sum(spent) > _number(_get(case, "colonnine.costo_totale")):
        out.append("Colonnine: la spesa ammissibile supera il costo totale.")
    spent = [n for g in _get(case, "microcogenerazione.generatori") or [] if isinstance(g, dict) and (n := _number(g.get("spesa"))) is not None]
    if _number(_get(case, "microcogenerazione.costo_totale")) is not None and sum(spent) > _number(_get(case, "microcogenerazione.costo_totale")):
        out.append("Microcogenerazione: la spesa ammissibile supera il costo totale.")
    for part, unit in (("serramenti", "nuovo"), ("schermature", "nuova")):
        a, b = _number(_get(case, f"{part}.{unit}.spesa")), _number(_get(case, f"{part}.costo_totale"))
        if a is not None and b is not None and a > b:
            out.append(f"{part.capitalize()}: la spesa ammissibile supera il costo totale.")
    for i, g in enumerate(_get(case, "pdc.generatori") or [], 1):
        if g.get("prequalificato") == "SI" and (_number(g.get("potenza_kw")) or 0) > 35:
            out.append(f"Pompa di calore {i}: il Catalogo arriva a 35 kW (Regole Applicative §6.5).")
    for i, g in enumerate(_get(case, "ibrido.generatori") or [], 1):
        if isinstance(g, dict) and g.get("prequalificato") == "SI" and (_number(g.get("potenza_kw")) or 0) > 35:
            out.append(f"Sistema ibrido {i}: il Catalogo arriva a 35 kW (Regole Applicative §6.5).")
    e = case.get("esco") if is_esco(case) else None
    if isinstance(e, dict) and _number(e.get("incentivo_previsto")) is not None:
        try:
            total = estimate(case)
        except (KeyError, TypeError, ArithmeticError, ValueError):
            total = None
        if total is not None and _number(e["incentivo_previsto"]) != Decimal(str(total)):
            out.append(f"ESCO: l'incentivo previsto ({euro(e['incentivo_previsto'])}) non coincide con quello che il portale calcolerà ({euro(total)}): "
                       "il portale lo segnala.")
    return list(dict.fromkeys(out))


# Keys a case may hold besides the template's (compila.py's, or worked out).
EXTRA_KEYS = {"": {"fonti", "edificio_terziario", "sr_codice_fiscale", "sr_partita_iva", "richiedente"}, "amministrativi": {"banca"},
              "soggetto.proprietario": {"codice_fiscale", "partita_iva"}}  # (made-up cases only: kept_out takes them out of one from documents)


def _body(case):
    return {k: v for k, v in case.items() if k != "fonti" and not k.startswith("_") and k not in EXTRA_KEYS[""]}


def shape_problems(case):
    """Where the case hasn't the template's shape (an object, a list of objects, one plain value): anything else could crash a
    check or be typed as it is."""
    out = []

    def walk(node, model, path):
        at = path or "the case"
        if isinstance(model, dict):
            if not isinstance(node, dict):
                out.append(f"{at}: must be an object")
                return
            for k, v in node.items():
                p = f"{path}.{k}" if path else k
                if k.startswith("_") or k in EXTRA_KEYS.get(path, ()) or v in (None, ""):
                    continue
                if k not in model:
                    out.append(f"{p}: not a key of the case")
                else:
                    walk(v, model[k], p)
        elif isinstance(model, list):
            if not isinstance(node, list) or not node:
                out.append(f"{at}: must be a list with at least one object, or null")
                return
            for i, v in enumerate(node):
                walk(v, model[0], f"{path}.{i}")
        elif isinstance(node, (dict, list, bool)) or (isinstance(node, float) and node != node):
            out.append(f"{at}: must be one plain value")
    walk(case, {k: v for k, v in template().items()}, "")
    for k, kind in (("edificio_terziario", bool), ("richiedente", dict)):
        if case.get(k) not in (None, "") and not isinstance(case[k], kind):
            out.append(f"{k}: must be a {kind.__name__}")
    if "fonti" in case and case.get("richiedente"):
        out.append("richiedente: comes from the Area Clienti, leave it out")
    if isinstance(case.get("amministrativi"), dict) and case["amministrativi"].get("banca") not in (None, "") and not isinstance(case["amministrativi"]["banca"], dict):
        out.append("amministrativi.banca: must be an object")
    for k in ("fonti", "_conflitti"):
        v = case.get(k)
        if v is not None and not (isinstance(v, dict) and all(isinstance(x, str) and x.strip() for x in v.values())):
            out.append(f"{k}: an object of path: text")
    return out


# --- Where each value comes from ----------------------------------------------------------------------------------------
# What the plan writes when the case says nothing (caso_pdc.DEFAULTS), as the professional reads it.
ASSUMED_IT = {
    "tipo_operatore": "presenti come Soggetto Delegato", "soggetto.tipologia": "il Soggetto Responsabile è un privato",
    "soggetto.chi_ha_pagato": "ha pagato il proprietario dell'immobile", "soggetto.assimilabile": "il Soggetto Responsabile è assimilabile ad «Altro» (non un'impresa)",
    "contatto.rappresentante_coincide": "il rappresentante legale è quello dell'Area Clienti", "contatto.canale": "comunicazioni per raccomandata A/R",
    "impianto_esistente.tipologia_impianto": "l'impianto esistente è autonomo", "pdc.usi_specifici": "nessuna produzione di calore per usi specifici",
    "prequalificato": "la pompa di calore {n} non è nel Catalogo", "alimentazione": "la pompa di calore {n} è elettrica",
    "inverter": "la pompa di calore {n} ha l'inverter",
}


def assumptions(case):
    """What will be written without the case saying so: each goes on GSE, so the person sees it first."""
    kind = subject_kind(case)
    out = []
    for p, _ in DEFAULTS:
        if _get(case, p) not in (None, "") or (p.startswith("pdc.") and not has_heat_pumps(case)):
            continue
        if p == "soggetto.assimilabile" and kind != "Soggetto Privato":
            continue  # (only a private SR is asked it)
        out.append(f"{kind} lavora per conto del proprietario dell'immobile" if p == "soggetto.chi_ha_pagato" and kind in ON_BEHALF_KINDS else ASSUMED_IT[p])
    for i, g in enumerate(_get(case, "scaldacqua.generatori") or [], 1):
        out += [f"lo scaldacqua {i} non è nel Catalogo" for k, _ in WATER_DEFAULTS if g.get(k) in (None, "")]
    if has_solar(case):
        said = {"usi_processo": "solare: nessun calore per processi, piscine o centri benessere", "rete": "solare: non serve una rete di teleriscaldamento"}
        out += [said[k] for k, _ in SOLAR_PAGE_DEFAULTS if _get(case, f"solare.{k}") in (None, "")]
        out += ["solare: nessun solar cooling"]
        out += ["i collettori solari non sono nel Catalogo" for g in _get(case, "solare.collettori") or [] for k, _ in SOLAR_DEFAULTS if g.get(k) in (None, "")]
    if has_hybrids(case):
        out += ["sistema ibrido: nessuna produzione di calore per usi specifici" for k, _ in HYBRID_PAGE_DEFAULTS if _get(case, f"ibrido.{k}") in (None, "")]
        for i, g in enumerate(_get(case, "ibrido.generatori") or [], 1):
            said = {"prequalificato": f"il sistema ibrido {i} non è nel Catalogo", "alimentazione": f"la pompa di calore del sistema ibrido {i} è elettrica",
                    "inverter": f"la pompa di calore del sistema ibrido {i} ha l'inverter"}
            out += [said[k] for k, _ in HYBRID_DEFAULTS if g.get(k) in (None, "")]
    if has_biomass(case):
        said = {"usi_specifici": "biomassa: nessun calore di processo", "centrale_teleriscaldamento": "biomassa: non in una centrale di teleriscaldamento"}
        out += [said[k] for k, _ in BIOMASS_PAGE_DEFAULTS if _get(case, f"biomassa.{k}") in (None, "")]
        for i, g in enumerate(_get(case, "biomassa.generatori") or [], 1):
            said = {"prequalificato": f"il generatore a biomassa {i} non è nel Catalogo", "rifiuti": f"il generatore a biomassa {i} non usa rifiuti"}
            out += [said[k] for k, _ in BIOMASS_DEFAULTS if g.get(k) in (None, "")]
    for i, g in enumerate(_get(case, "pdc.generatori") or [], 1):
        out += [ASSUMED_IT[k].format(n=i) for k, _ in GENERATOR_DEFAULTS if g.get(k) in (None, "") and not (k == "alimentazione" and is_double_duct(g))]
    if _get(case, "amministrativi.mandato") == "SI":
        out.append("mandato irrevocabile all'incasso: codice fiscale e Partita IVA del mandatario li scrivi tu (deve essere registrato nell'Area Clienti), "
                   "e il suo IBAN nel passo «Dati Mandatario», dove mi fermo")
    elif has_mandate_question(subject_kind(case)):  # (an ESCO and a private art. 13 c are not asked it)
        out.append("nessun mandato irrevocabile all'incasso")
    return out


def _leaves(node, path="", every=False):
    if isinstance(node, dict):
        for k, v in node.items():
            yield from _leaves(v, f"{path}.{k}" if path else k, every)
    elif isinstance(node, list):
        for i, v in enumerate(node):
            yield from _leaves(v, f"{path}.{i}", every)
    elif every or node not in (None, ""):
        yield path


def unsourced(case):
    """Values with no document and not told by the person, when the case keeps its `fonti` ([] for a made-up one)."""
    if "fonti" not in case:
        return []
    return [p for p in _leaves(_body(case)) if not source_of(case, p)]


def source_of(case, path):
    """The source of a value: its own path's, else the longest start of it."""
    parts = path.split(".")
    sources = case.get("fonti") or {}
    return next((sources[".".join(parts[:n])] for n in range(len(parts), 0, -1) if sources.get(".".join(parts[:n]))), None)


PRIVATE_PATHS = ("contatto.", "amministrativi.")


def _label(path):
    q = _question_for(path)
    return re.sub(r" \([^)]*\)$", "", q.rstrip("?")).rstrip("?")


# Asked only to confirm a value whose source is not known (they are assumed, or optional, when absent).
OTHER_QUESTIONS = {
    **{p: q[0].lower() + q[1:] for p, q in OWNER_QUESTIONS + ESCO_QUESTIONS},
    "tipo_operatore": "presenti come Soggetto Delegato o come Soggetto Responsabile?", "soggetto.tipologia": "che tipo di soggetto è il Soggetto Responsabile?",
    "soggetto.chi_ha_pagato": "chi ha sostenuto le spese?", "soggetto.assimilabile": "a che cosa è assimilabile il Soggetto Responsabile?",
    "soggetto.dimensione": "dimensione dell'impresa?", "contatto.rappresentante_coincide": "il rappresentante legale è quello dell'Area Clienti?",
    "contatto.canale": "canale per le comunicazioni?", "contatto.pec": "indirizzo PEC?", "edificio_terziario": "l'edificio è terziario?",
    "schermature.chiusure_conformi": "schermature senza sostituire i serramenti: le chiusure trasparenti esistenti rispettano già il DM 26 giugno 2015?",
    "amministrativi.mandato": "c'è un mandato irrevocabile all'incasso a favore di un mandatario (per esempio l'installatore)?",
    "ambito": "ambito residenziale o terziario?", "zona_climatica": "zona climatica?", "impianto_esistente.tipologia_impianto": "l'impianto esistente è autonomo?",
    "pdc.usi_specifici": "c'è produzione di calore per usi specifici?", "pdc.regolazione": "tipologia di regolazione?", "pdc.contabilizzazione": "c'è la contabilizzazione?",
    "numero_scale": "quante scale ha l'edificio?", "numero_edifici": "quanti edifici serve l'impianto?", "tipologia_altro": "tipologia edilizia, quale?", "potenza_nominale_kw": "potenza al focolare in kW?", "prequalificato": "è nel Catalogo?",
    "alimentazione": "come è alimentata?", "inverter": "ha l'inverter?", "denominazione": "denominazione commerciale?", "gwp": "GWP del refrigerante?",
    "acs_anno": "acqua calda: anno di installazione?", "acs_potenza_kw": "acqua calda: potenza termica utile in kW?", "acs_numero": "acqua calda: quanti scaldacqua?",
    "acs_potenza_elettrica_kw": "acqua calda: potenza elettrica assorbita in kW?", "acs_altro": "acqua calda: come si produce?",
    "pdc.uso_energia": "per che cosa si usa il calore per usi specifici?", "pdc.quota_altri_usi": "che quota dell'energia termica va a usi diversi dal riscaldamento?",
    "codice_esterna": "codice dell'unità esterna?", "codice_interna": "codice dell'unità interna?",
}


def deduced(case):
    """Values worked out from a document rather than read in it (source "dedotto: why"): shown in the summary to confirm."""
    out = {}
    for p in _leaves(_body(case)):
        m = re.match(r"\s*dedott[oa]\b[\s:,-]*(.*)", source_of(case, p) or "", re.I | re.S)
        if m:  # the same reason once, with its values together; no contact's value
            what = _label(p) if p.startswith(PRIVATE_PATHS) else f"{_label(p)}: {_get(case, p)}"
            why = "" if p.startswith(PRIVATE_PATHS) else _no_names(case, redact(m.group(1).strip()))
            out.setdefault(why or "da un documento", []).append(what)
    return [f"{'; '.join(v)} (perché: {why})" for why, v in out.items()]


def settled(case):
    """Values two documents disagreed on and the tecnico settled."""
    return [f"{_label(p)}: {_get(case, p)} ({_no_names(case, redact(t))})" for p, t in (case.get("_conflitti") or {}).items()
            if _get(case, p) not in (None, "") and not p.startswith(PRIVATE_PATHS)]


def _question_for(path):
    parts = path.split(".")
    last = parts[-1]
    if path in OTHER_QUESTIONS:
        return OTHER_QUESTIONS[path]
    if parts[:2] == ["impianto_esistente", "illuminazione"]:
        return f"illuminazione esistente: {dict(LIGHTING_QUESTIONS).get(last, 'il valore è giusto?')}"
    if parts[0] == "relamping":
        return f"illuminazione: {dict(WORKS + RELAMPING_OWN).get(last) or RELAMPING_SIDE_QUESTIONS.get(last, 'il valore è giusto?')}"
    if parts[0] == "bacs":
        return f"building automation: {dict(WORKS + BACS_OWN).get(last, 'il valore è giusto?')}"
    if parts[0] == "nzeb":
        return f"nZEB: {dict(WORKS[:2] + NZEB_OWN + (('costo_totale', 'spesa ammissibile sostenuta, in euro?'),) + WORKS[3:]).get(last, 'il valore è giusto?')}"
    if parts[0] == "ape_de":
        return f"diagnosi e APE: {dict((p.split('.')[1], q.split(': ', 1)[1]) for p, q in APE_QUESTIONS).get(last, 'il valore è giusto?')}"
    if parts[0] == "involucro_esistente":
        if last == "piu_tipologie_copertura":
            return "la copertura ha più tipologie costruttive?"
        names = {"coperture": ("copertura", ROOF_LABELS), "solai": ("solaio", FLOOR_LABELS), "pareti": ("parete", WALL_LABELS), "chiusure": ("chiusure trasparenti", WINDOW_LABELS)}
        name, labels = names.get(parts[1], (parts[1], {}))
        where = f"{name} {int(parts[2]) + 1}" if len(parts) > 3 and parts[2].isdigit() else name
        if "dettagli" in parts:
            where, labels = f"{where}, dettaglio {int(parts[4]) + 1}" if len(parts) > 5 and parts[4].isdigit() else where, ROOF_DETAIL_LABELS
        if last == "altro":
            return f"{where}: quale tipologia («Altro»)?"
        label = labels.get(last)
        return f"{where}: {label[0].lower() + label[1:].rstrip('?')}?" if label else f"{where}: il valore è giusto?"
    tables = {"edificio": BUILDING_QUESTIONS, "impianto_esistente": OLD_QUESTIONS, "pdc": NEW_QUESTIONS}
    for p, q in CASE_QUESTIONS:
        if p == path:
            return q
    for k, q in tables.get(parts[0], ()):
        if k == last:
            n = next((int(x) + 1 for x in parts if x.isdigit()), None)
            return q if n is None else f"{'generatore esistente' if parts[0] == 'impianto_esistente' else 'pompa di calore'} {n}: {q}"
    n = next((int(x) + 1 for x in parts if x.isdigit()), None)
    if parts[0] == "solare":
        if n is not None:
            return f"collettori solari: {dict(SOLAR_UNIT_QUESTIONS).get(last) or SOLAR_NUMBER_QUESTIONS.get(last) or SOLAR_MORE.get(last) or dict(SOLAR_COOLING_QUESTIONS).get(last, 'il valore è giusto?')}"
        return f"solare termico: {dict(WORKS + SOLAR_OWN).get(last) or SOLAR_PAGE_QUESTIONS.get(last, 'il valore è giusto?')}"
    if parts[0] == "ibrido":
        if n is not None:
            return f"sistema ibrido {n}: {dict(HYBRID_UNIT_QUESTIONS).get(last) or HYBRID_MORE.get(last, 'il valore è giusto?')}"
        return f"sistema ibrido: {dict(WORKS + HYBRID_OWN).get(last) or HYBRID_PAGE_QUESTIONS.get(last, 'il valore è giusto?')}"
    if parts[0] == "biomassa":
        if n is not None:
            return f"generatore a biomassa {n}: {dict(BIOMASS_UNIT_QUESTIONS).get(last) or BIOMASS_MORE.get(last, 'il valore è giusto?')}"
        return f"biomassa: {dict(WORKS + BIOMASS_OWN).get(last) or BIOMASS_PAGE_QUESTIONS.get(last, 'il valore è giusto?')}"
    if parts[0] == "involucro":
        if len(parts) == 2:
            return f"isolamento: {dict(WORKS + ENVELOPE_OWN).get(last) or ENVELOPE_EPI.get(last, 'il valore è giusto?')}"
        if "falde" in parts:
            return f"falda {n}: {dict(PITCH_QUESTIONS).get(last, 'il valore è giusto?')}" if n else "le falde della copertura isolata?"
        if "isolanti" in parts:
            return f"isolante {n} della {parts[1]}: {(dict(INSULATION_QUESTIONS) | {'altro': 'quale materiale, se «Altro»?'}).get(last, 'il valore è giusto?')}" if n else f"gli isolanti della {parts[1]}?"
        return f"isolamento ({parts[1]}): {dict(ENVELOPE_KIND_QUESTIONS.get(parts[1], ())).get(last, 'il valore è giusto?')}"
    if parts[0] in ("serramenti", "schermature"):
        what, unit, own = ("serramenti", WINDOW_UNIT_QUESTIONS, WORKS + WINDOWS_OWN) if parts[0] == "serramenti" else ("schermature", SHADING_UNIT_QUESTIONS, WORKS)
        return f"{what}: {dict(unit if len(parts) > 2 else own).get(last, 'il valore è giusto?')}"
    if parts[0] == "colonnine":
        if n is not None:
            return f"colonnina {n}: {dict(CHARGER_UNIT_QUESTIONS).get(last) or ('quanti punti di ricarica?' if last == 'punti' else 'il valore è giusto?')}"
        return f"colonnine: {dict(WORKS + CHARGER_OWN).get(last, 'il valore è giusto?')}"
    if parts[0] == "fotovoltaico":
        if "inverter" in parts[:-1]:
            return f"inverter: {dict(PV_INVERTER_QUESTIONS).get(last, 'il valore è giusto?')}"
        if n is not None:
            return f"moduli fotovoltaici {n}: {dict(PV_MODULE_QUESTIONS).get(last, 'il valore è giusto?')}"
        return f"fotovoltaico: {dict(WORKS + PV_OWN).get(last) or PV_STORAGE_QUESTIONS.get(last, 'il valore è giusto?')}"
    if parts[0] == "microcogenerazione":
        if n is not None:
            return f"microcogeneratore {n}: {dict(MICROCOG_UNIT_QUESTIONS).get(last, 'il valore è giusto?')}"
        return f"microcogenerazione: {dict(WORKS + MICROCOG_OWN).get(last) or MICROCOG_PAGE_QUESTIONS.get(last, 'il valore è giusto?')}"
    if parts[0] == "teleriscaldamento":
        return f"teleriscaldamento: {dict(WORKS + DISTRICT_OWN).get(last, 'il valore è giusto?')}"
    if parts[0] == "scaldacqua":
        table = dict(WATER_UNIT_QUESTIONS if n is not None else WORKS)
        return f"scaldacqua{f' {n}' if n is not None else ''}: {table.get(last, OTHER_QUESTIONS.get(last, 'il valore è giusto?'))}"
    what = OTHER_QUESTIONS.get(last, f"il valore «{last.replace('_', ' ')}» è giusto?")
    return what if n is None else f"{'generatore esistente' if parts[0] == 'impianto_esistente' else 'pompa di calore'} {n}: {what}"


# Never in a client's case file: the person types them on the portal.
KEPT_OUT = ("sr_codice_fiscale", "sr_partita_iva", "banca")
# The owner's, on Dettagli Soggetto (a kind working for the owner, a private holder): the person types them, as the SR's.
KEPT_OUT_PATHS = ("soggetto.proprietario.codice_fiscale", "soggetto.proprietario.partita_iva")


def kept_out(case):
    """Codici fiscali and bank details found in a case made from documents (by key, or by shape in any value)."""
    if "fonti" not in case:
        return []
    out = [k for k in KEPT_OUT if case.get(k) or _get(case, f"amministrativi.{k}")] + [p for p in KEPT_OUT_PATHS if _get(case, p) not in (None, "")]
    digit = "[0-9LMNPQRSTUV]"
    cf = re.compile(f"[A-Z]{{6}}{digit}{{2}}[ABCDEHLMPRST]{digit}{{2}}[A-Z]{digit}{{3}}[A-Z](?![A-Z0-9])")
    cf_spaced = re.compile(f"(?<![A-Z0-9])[A-Z]{{3}} ?[A-Z]{{3}} ?{digit}{{2}} ?[ABCDEHLMPRST] ?{digit}{{2}} ?[A-Z] ?{digit}{{3}} ?[A-Z](?![A-Z0-9])")
    def strings(node, path):
        if isinstance(node, dict):
            for k, v in node.items():
                yield from strings(v, f"{path}.{k}" if path else str(k))
        elif isinstance(node, list):
            for v in node:
                yield from strings(v, path)
        elif node not in (None, ""):
            yield path, str(node).upper()
    for path, text in strings({k: v for k, v in case.items() if k != "_come_si_scrive"}, ""):
        for shown in (text,):
            if path.startswith("fonti.") and re.fullmatch(r"\S+\.(PDF|XML|P7M|JPE?G|PNG|DOCX?|TXT)(\.P7M)?", shown):
                continue  # a file's own name ("IT…_00001.xml.p7m")
            if cf.search(shown) or cf_spaced.search(shown):
                out.append(f"{path.split('.')[0]}: a codice fiscale")
            if has_iban(shown):
                out.append(f"{path.split('.')[0]}: an IBAN")
            if not any(x in path for x in ("cellulare", "codice_esterna", "codice_interna", "modello")) and any(_piva(m) for m in re.findall(r"(?<!\d)\d{11}(?!\d)", shown)):
                out.append(f"{path.split('.')[0]}: a partita IVA")
    return list(dict.fromkeys(out))


def _piva(v):
    """Whether eleven digits are a partita IVA (its check digit holds; eleven zeros is the made-up one)."""
    odd = sum(int(c) for c in v[0:10:2])
    even = sum((2 * int(c) - 9 if int(c) > 4 else 2 * int(c)) for c in v[1:10:2])
    return (10 - (odd + even) % 10) % 10 == int(v[10])


def template():
    """An empty case: the keys to fill from the documents, the source of each in `fonti`."""
    out = {"fonti": {}, "ambito": None, "edificio": {k: None for k, _ in BUILDING_QUESTIONS} | {"numero_scale": None, "numero_edifici": None, "tipologia_altro": None}, "zona_climatica": None}
    for p in [p for p, _ in DEFAULTS] + [p for p, _ in CASE_QUESTIONS + WATER_QUESTIONS + DISTRICT_QUESTIONS + HYBRID_QUESTIONS + BIOMASS_QUESTIONS + SOLAR_QUESTIONS + RELAMPING_QUESTIONS + BACS_QUESTIONS + NZEB_QUESTIONS + APE_QUESTIONS + MICROCOG_QUESTIONS + CHARGER_QUESTIONS + PV_QUESTIONS + ENVELOPE_QUESTIONS + WINDOWS_QUESTIONS + SHADING_QUESTIONS] + ["soggetto.dimensione", "contatto.pec", "pdc.regolazione", "pdc.contabilizzazione", "pdc.uso_energia", "pdc.quota_altri_usi",
                                                                             *(f"impianto_esistente.{k}" for k in ACS_KEYS)]:
        *head, last = p.split(".")
        t = out
        for k in head:
            t = t.setdefault(k, {})
        t[last] = None
    for p in SUBJECT_TEMPLATE_PATHS:
        *head, last = p.split(".")
        node = out
        for k in head:
            node = node.setdefault(k, {})
        node[last] = None
    out["_conflitti"] = {}
    out["impianto_esistente"]["generatori"] = [{k: None for k, _ in OLD_QUESTIONS} | {"potenza_nominale_kw": None}]
    out["impianto_esistente"]["illuminazione"] = {k: None for k, _ in LIGHTING_QUESTIONS}
    out["relamping"].update({k: None for k in RELAMPING_SIDE_QUESTIONS})
    layer = {"spessore_cm": None, "superficie_m2": None, "trasmittanza": None}
    out["involucro_esistente"] = {"piu_tipologie_copertura": None,
                                  "coperture": [{"oggetto_di_intervento": None, "tipologia": None, "altro": None, "dettagli": [dict(layer)]}],
                                  "solai": [{"oggetto_di_intervento": None, "tipologia_solaio": None, "tipo": None, "altro": None, **layer}],
                                  "pareti": [{"oggetto_di_intervento": None, "orientamento": None, "tipologia": None, "altro": None, "separazione": None, **layer}],
                                  "chiusure": [{"numero": None, "oggetto_di_intervento": None, "intervento": None, "larghezza_cm": None, "altezza_cm": None,
                                                "telaio": None, "altro": None, "vetro": None, "trasmittanza": None}]}
    out["pdc"]["generatori"] = [{k: None for k, _ in NEW_QUESTIONS} | {k: None for k, _ in GENERATOR_DEFAULTS}
                                | {"denominazione": None, "gwp": None, "codice_esterna": None, "codice_interna": None}]
    out["biomassa"].update({k: None for k in ("usi_specifici", "uso_energia", "quota_altri_usi", "centrale_teleriscaldamento", "strumenti_certificati",
                                              "regolazione", "contabilizzazione")})
    out["ibrido"].update({k: None for k in HYBRID_PAGE_QUESTIONS})
    out["ibrido"]["generatori"] = [{k: None for k, _ in HYBRID_UNIT_QUESTIONS} | {k: None for k in HYBRID_MORE}]
    out["solare"].update({k: None for k in SOLAR_PAGE_QUESTIONS})
    out["solare"]["collettori"] = [{k: None for k, _ in SOLAR_UNIT_QUESTIONS} | {k: None for k in SOLAR_NUMBER_QUESTIONS} | {k: None for k in SOLAR_MORE}
                                   | {k: None for k, _ in SOLAR_COOLING_QUESTIONS}]
    out["schermature"]["chiusure_conformi"] = None
    out.setdefault("amministrativi", {})["mandato"] = None
    out["biomassa"]["generatori"] = [{k: None for k, _ in BIOMASS_UNIT_QUESTIONS} | {k: None for k in BIOMASS_MORE}]
    out["scaldacqua"]["generatori"] = [{k: None for k, _ in WATER_UNIT_QUESTIONS} | {k: None for k, _ in WATER_DEFAULTS}]
    out["colonnine"]["colonnine"] = [{k: None for k, _ in CHARGER_UNIT_QUESTIONS} | {"punti": None}]
    out["fotovoltaico"].update({k: None for k in PV_STORAGE_QUESTIONS})
    out["fotovoltaico"]["moduli"] = [{k: None for k, _ in PV_MODULE_QUESTIONS} | {"inverter": [{k: None for k, _ in PV_INVERTER_QUESTIONS}]}]
    out["microcogenerazione"].update({k: None for k in MICROCOG_PAGE_QUESTIONS})
    out["involucro"].update({k: None for k in ENVELOPE_EPI})
    insulation = [{k: None for k, _ in INSULATION_QUESTIONS} | {"altro": None}]
    out["involucro"]["copertura"] = {k: None for k, _ in ENVELOPE_KIND_QUESTIONS["copertura"]} | {"falde": [{k: None for k, _ in PITCH_QUESTIONS}],
                                                                                                   "isolanti": insulation}
    out["involucro"]["solaio"] = {k: None for k, _ in ENVELOPE_KIND_QUESTIONS["solaio"]}
    out["involucro"]["parete"] = {k: None for k, _ in ENVELOPE_KIND_QUESTIONS["parete"]} | {"isolanti": [dict(insulation[0])]}
    out["serramenti"]["nuovo"] = {k: None for k, _ in WINDOW_UNIT_QUESTIONS}
    out["schermature"]["nuova"] = {k: None for k, _ in SHADING_UNIT_QUESTIONS}
    out["microcogenerazione"]["generatori"] = [{k: None for k, _ in MICROCOG_UNIT_QUESTIONS}]
    out["_come_si_scrive"] = {"scelte": {p: list(v) for p, v in CHOICES.items()}, "numeri (9090.91)": list(NUMBERS), "numeri interi": list(WHOLE),
                              "date (gg-mm-aaaa)": list(DATES), "amministrativi.referente": "nome, cognome, cellulare, email, oppure la parola stesso",
                              "ambito": "solo se l'edificio è già sul portale (edificio: null)", "potenza_nominale_kw": "al focolare, solo per un generatore a combustione",
                              "pdc, ibrido, biomassa, solare, scaldacqua, teleriscaldamento": "le pompe di calore, i sistemi ibridi, i generatori a biomassa, il solare termico, gli scaldacqua a pompa di calore, "
                                                                                      "il teleriscaldamento: quello che il lavoro non ha resta tutto null",
                              "solare": "una sola voce in collettori (anche di più pannelli uguali: numero); factory made: area_impianto_m2, apertura_m2, numero_impianti, ql, "
                                        "collettori_per_impianto al posto di area_m2 e numero; qsol solo a concentrazione. Non sostituisce generatori: quelli esistenti restano NO",
                              "biomassa": "un generatore nuovo per ogni generatore di calore sostituito, nello stesso ordine; accumulo_dm3_kw null se non c'è accumulo; "
                                          "co, cot, nox solo oltre 500 kW; emissione e temperatura solo con una caldaia. Non insieme a pompe di calore o teleriscaldamento",
                              "ibrido": "un sistema nuovo (pompa di calore elettrica e caldaia a gas a condensazione) per ogni generatore di calore sostituito, nello "
                                        "stesso ordine; funzioni solo per un bivalente; denominazione per una aria/aria, gwp quando il portale lo chiede. "
                                        "Non insieme a pompe di calore, biomassa o teleriscaldamento",
                              "scaldacqua": "lo scaldacqua vecchio va tra i generatori esistenti (Scaldacqua elettrici o a gas, sostituito SI), con quello che riscalda l'edificio",
                              "teleriscaldamento": "l'allaccio a una rete efficiente al posto del generatore di calore (uno solo, sostituito SI); "
                                                   "una sottostazione: potenza_kw e spesa_ammissibile. Non insieme alle pompe di calore",
                              "microcogenerazione": "un microcogeneratore a fonte rinnovabile (sotto 50 kWe, PES oltre il 20 %) per ogni generatore di calore sostituito, "
                                                    "nello stesso ordine; quota_altri_usi e uso_energia solo con la sostituzione funzionale SI (così le chiede il portale). "
                                                    "Non insieme ad altri interventi sul riscaldamento",
                              "colonnine, fotovoltaico": "colonnine di ricarica e fotovoltaico (Titolo II): solo su un edificio terziario e solo insieme alle pompe "
                                                         "di calore; punti solo per una colonnina fino a 22 kW; ogni voce di moduli ha i suoi inverter; "
                                                         "capacita_accumulo_kwh e spesa_accumulo solo con l'accumulo. Il costo totale del fotovoltaico lo somma il portale",
                              "involucro, serramenti, schermature": "isolamento di coperture, solai e pareti, sostituzione dei serramenti, schermature (Titolo II): "
                                                                    "solo su un edificio terziario. In questa versione una sola copertura, un solo solaio, una sola parete e "
                                                                    "un solo tipo di chiusura trasparente in involucro_esistente (oggetto di intervento SI); quello che non si "
                                                                    "isola resta null. La copertura ha le sue falde e i suoi isolanti, la parete i suoi isolanti; costo_totale è la "
                                                                    "somma delle spese. Le schermature vanno sui serramenti nuovi (chiusura «Entrambi»). epi_ante ed epi_post solo "
                                                                    "con il requisito dell'EPi",
                              "relamping, bacs": "l'illuminazione efficiente e la building automation (Titolo II): solo su un edificio terziario, da soli o con gli altri; "
                                                 "costo_totale è la «Spesa prevista per l'intervento». Con uno dei due serve impianto_esistente.illuminazione; "
                                                 "i generatori esistenti restano (sostituito NO) se non c'è anche un intervento sul riscaldamento",
                              "relamping": "superficie_interna_m2 e indice_resa_interna per gli interni, superficie_esterna_m2 e indice_resa_esterna per le pertinenze esterne, "
                                           "entrambi con «Entrambi (interno/esterno)»",
                              "_conflitti": "percorso: che cosa dice ciascun documento, per esempio pdc.generatori.0.potenza_kw",
                              "senza domanda se null": ["soggetto.*, contatto.canale, contatto.rappresentante_coincide, pdc.usi_specifici, prequalificato, inverter: presi per scontati e mostrati",
                                                        "regolazione, contabilizzazione, denominazione, gwp, uso_energia, quota_altri_usi: chiesti solo quando servono",
                                                        "cop: solo per un «Fixed double duct», al posto di scop ed efficienza_stagionale",
                                                        "codice_esterna, codice_interna, zona_climatica, acs_*: facoltativi (acs_*: solo quelli della voce scelta per l'acqua calda)",
                                                        "impianto_esistente.illuminazione.altro: solo con la tipologia «Altro»"]}
    return out


# case_problems and building_problems speak English (for the code); this is what the professional reads. First match wins.
# "copertura": the case is outside what is prepared; "correggere": a value is wrong.
PROBLEMS_IT = (
    # (the specific ones first: a generic entry below, "whole number", would catch some of them)
    (r"II\.A: insulate at least one", "correggere", "Per l'isolamento serve almeno una tra copertura, pavimento e pareti."),
    (r"II\.A: requirement not offered", "correggere", "Per l'isolamento scegli il requisito: trasmittanza dei singoli componenti, o EPi almeno dimezzato."),
    (r"II\.A: the EPi route needs", "correggere", "Con il requisito dell'EPi servono l'EPi prima e dopo i lavori."),
    (r"II\.A: EPi must at least halve", "correggere", "Con il requisito dell'EPi, l'EPi dopo i lavori deve essere al massimo la metà di quello prima."),
    (r"II\.A: the EPi route is refused by the portal", "copertura", "Il portale oggi non accetta il requisito dell'EPi: controlla il rapporto "
                                                                    "al contrario del decreto e blocca un EPi dimezzato. Per l'isolamento usa la "
                                                                    "trasmittanza dei singoli componenti."),
    (r"II\.A \w+: v1 fills one|II\.A \w+: section 1's", "copertura",
     "Per l'isolamento preparo una sola copertura, un solo pavimento e una sola parete dell'involucro esistente, ognuno «oggetto di intervento»."),
    (r"II\.[BC]: v1 fills one|II\.[BC]: section 1's", "copertura",
     "Per serramenti e schermature preparo una sola chiusura trasparente dell'involucro esistente, oggetto di intervento per i serramenti "
     "(o per entrambi, con le schermature)."),
    (r"Inserire almeno una copertura", "correggere", "Alla copertura nuova manca almeno una falda (spessore, superficie, trasmittanza)."),
    (r"II\.A .*falda \d+: \w+ is required", "correggere", "A una falda della copertura mancano spessore, superficie o trasmittanza."),
    (r"II\.A .*isolante \d+: insulating material", "correggere", "Il materiale di un isolante non è tra quelli del portale."),
    (r"II\.A .*isolante \d+: 'Altro'", "correggere", "Con il materiale «Altro» serve dire quale."),
    (r"II\.A .*isolante \d+: (an insulation needs|\w+ is required)", "correggere", "A un isolante mancano spessore, conducibilità, trasmittanza, marca o modello."),
    (r"II\.A \w+: its eligible expense", "correggere", "A copertura, pavimento o parete manca la spesa ammissibile."),
    (r"II\.A \w+: \w+ is required", "correggere", "A copertura, pavimento o parete mancano spessore, superficie o trasmittanza dopo i lavori."),
    (r"II\.A \w+: \w+ not offered", "correggere", "Per copertura, pavimento o parete c'è una risposta che il portale non offre (tipo, isolamento, estensione, orientamento, UE)."),
    (r"II\.A \w+: Il valore inserito non rispetta", "correggere",
     "Una trasmittanza dopo i lavori supera il limite del decreto per la zona climatica (il 30 % in più con isolamento interno o in intercapedine): "
     "il portale la rifiuta."),
    (r"II\.A: costo_totale is", "correggere", "Il costo totale dell'isolamento deve essere la somma delle spese di copertura, pavimento e pareti."),
    (r"II\.B: L'intervento non rispetta", "correggere",
     "I serramenti vanno sostituiti insieme a valvole termostatiche o termoregolazione (o queste devono esserci già): altrimenti il decreto non è rispettato."),
    (r"II\.B: Il nuovo serramento non", "correggere", "Il serramento nuovo non può essere più alto o più largo di quello sostituito."),
    (r"II\.B: il numero di chiusure", "correggere", "I serramenti nuovi non possono essere più di quelli dell'involucro esistente."),
    (r"II\.B: il valore inserito non rispetta", "correggere", "La trasmittanza del serramento nuovo supera il limite del decreto per la zona climatica: il portale la rifiuta."),
    (r"II\.B: costo_totale is", "correggere", "Il costo totale dei serramenti deve essere la spesa ammissibile del serramento nuovo."),
    (r"II\.B: (the window needs|\w+ is required|\w+ not offered)", "correggere",
     "Al serramento nuovo manca qualcosa: misure, numero, telaio, vetro, caratteristiche, trasmittanza, UE, marca, modello o spesa."),
    (r"II\.C: Le chiusure trasparenti non rispettano", "correggere",
     "Senza sostituire i serramenti, le schermature sono ammesse solo se le chiusure trasparenti esistenti rispettano già il DM 26 giugno 2015: "
     "con «NO» il portale blocca la richiesta."),
    (r"II\.C: v1 fills shading", "copertura", "Le schermature le preparo solo sui serramenti nuovi, insieme alla loro sostituzione."),
    (r"II\.C: class must", "correggere", "La schermatura deve essere di classe 3 o superiore (il portale chiede più di 3)."),
    (r"II\.C: Il fattore solare", "correggere", "Il fattore solare gtot della schermatura deve essere al massimo 0,35."),
    (r"II\.C: costo_totale is", "correggere", "Il costo totale delle schermature deve essere la spesa ammissibile della schermatura."),
    (r"II\.C: (the shading needs|\w+ is required|\w+ not offered)", "correggere",
     "Alla schermatura manca qualcosa: tipo, superficie, orientamento, classe, gtot, meccanismi, UE, marca, modello o spesa."),
    (r"micro-cogeneration opens from", "correggere", "La microcogenerazione si apre dalla riga di un generatore di calore sostituito: nessuno risulta sostituito."),
    (r"Inserire almeno un generatore", "correggere", "Manca il microcogeneratore installato."),
    (r"one micro-cogenerator per replaced", "correggere", "I microcogeneratori devono essere tanti quanti i generatori di calore sostituiti."),
    (r"micro-cogeneration: \w+ is SI or NO|rinnovabile and copertura", "correggere", "Per la microcogenerazione serve un SI o un NO a ogni domanda."),
    (r"sostituzione funzionale SI: 'Indicare", "correggere", "Con la sostituzione funzionale il portale chiede per che cosa si usa l'energia termica."),
    (r"sostituzione funzionale SI: 'Quota", "correggere", "Con la sostituzione funzionale il portale chiede la quota di energia per altri usi: un numero intero da 0 a 100."),
    (r"electric power \(kWe", "correggere", "A un microcogeneratore mancano la potenza elettrica (kWe) o il PES."),
    (r"micro-cogenerator fuel", "correggere", "Il microcogeneratore va alimentato a biomasse, biogas o bioliquidi: con «Altro» il portale non chiede quale."),
    (r"a micro-cogenerator needs (marca|modello|matricola)", "correggere", "A un microcogeneratore mancano marca, modello o matricola."),
    (r"micro-cogenerator needs its eligible expense", "correggere", "A un microcogeneratore manca la spesa ammissibile."),
    (r"microcogeneratore di cui il DM", "correggere", "Un microcogeneratore deve stare entro i 50 kWe: il portale lo segnala."),
    (r"fonti rinnovabili\)", "correggere", "Il microcogeneratore deve essere alimentato a fonti rinnovabili: altrimenti il decreto non è rispettato."),
    (r"climatizzazione e acqua calda\)", "correggere", "L'energia termica del microcogeneratore deve coprire climatizzazione e acqua calda: altrimenti il decreto non è rispettato."),
    (r"PES deve essere", "correggere", "Il PES deve superare il 20 %: il portale rifiuta 20 e accetta 21 (le Regole chiedono il 10 %)."),
    (r"chargers: the supply is", "correggere", "Le colonnine: il Soggetto Responsabile ha utenze in bassa o in media tensione?"),
    (r"chargers: \w+ is SI or NO", "correggere", "Per le colonnine serve un SI o un NO a ogni domanda (destinazione pubblica, POD dedicato)."),
    (r"Codice POD is IT", "correggere", "Il codice POD è IT, tre cifre, E, otto cifre: si legge sulla bolletta dell'energia elettrica."),
    (r"Inserire almeno una colonnina", "correggere", "Manca la colonnina installata."),
    (r"a charger needs its connection", "correggere", "Per una colonnina servono il tipo di connessione (monofase o trifase) e se è nel Catalogo."),
    (r"maggiore o uguale a 7,4 kW", "correggere", "Una colonnina deve avere almeno 7,4 kW: il portale non la salva."),
    (r"number of charging points", "correggere", "Per una colonnina fino a 22 kW serve il numero dei punti di ricarica."),
    (r"a charger needs (marca|modello|codice_prodotto)", "correggere", "A una colonnina mancano marca, modello o codice prodotto."),
    (r"a charger needs its eligible expense", "correggere", "A una colonnina manca la spesa ammissibile."),
    (r"PV: self-consumption must be SI", "correggere", "Il fotovoltaico va realizzato in autoconsumo: altrimenti il decreto non è rispettato."),
    (r"PV: new CE-marked", "correggere", "Moduli e inverter devono essere nuovi e con marcatura CE: altrimenti il decreto non è rispettato."),
    (r"PV: accumulo is SI or NO", "correggere", "Per il fotovoltaico serve dire se c'è un sistema di accumulo."),
    (r"PV with storage needs", "correggere", "Con l'accumulo servono la sua capacità in kWh e la sua spesa ammissibile."),
    (r"power available at the supply point", "correggere", "Serve la potenza disponibile sul punto di prelievo, in kW."),
    (r"senza inserire moduli", "correggere", "Mancano i moduli fotovoltaici installati."),
    (r"register or type not offered", "correggere", "Un modulo fotovoltaico: registro o tipologia non sono tra quelli del portale («Altro» apre un campo che non ho mai visto)."),
    (r"a PV module needs its power", "correggere", "A un modulo fotovoltaico mancano la potenza in W, il numero o la spesa ammissibile."),
    (r"module's number is a whole number", "correggere", "Il numero dei moduli è un numero intero."),
    (r"a PV module needs (marca|modello)", "correggere", "A un modulo fotovoltaico mancano marca o modello."),
    (r"pari a 5\.400", "correggere", "La resistenza al carico dei moduli deve essere almeno 5.400 Pa."),
    (r"ammesso -0,37", "correggere", "Il coefficiente di perdita di potenza con la temperatura non può essere sotto -0,37 %/°C."),
    (r"90 % output warranty", "correggere", "I moduli devono avere la garanzia del 90 % di rendimento dopo 10 anni: altrimenti il decreto non è rispettato."),
    (r"every module needs its inverter", "correggere", "Ogni modulo fotovoltaico ha bisogno del suo inverter."),
    (r"a PV inverter needs", "correggere", "A un inverter mancano marca, modello, potenza in kW o numero."),
    (r"97 % European efficiency", "correggere", "Gli inverter devono avere il rendimento europeo garantito di almeno il 97 %: altrimenti il decreto non è rispettato."),
    (r"registro differente", "correggere", "I moduli devono essere tutti sullo stesso registro (art. 12 D.L. 181/2023), o nessuno."),
    (r"non rispetta i requisiti del DM!", "correggere", "La potenza del fotovoltaico deve stare tra 2 e 1.000 kW."),
    (r"supera quella del punto di prelievo", "correggere", "La potenza del fotovoltaico supera quella disponibile sul punto di prelievo."),
    (r"needs Pompe di calore", "correggere", "Colonnine e fotovoltaico si chiedono solo insieme alle pompe di calore."),
    (r"is not offered to this subject", "copertura", "Per questo soggetto il portale non offre l'accesso diretto."),
    (r"subject kind not prepared yet", "copertura", "Per ora non preparo richieste di una Pubblica Amministrazione o di un ente del Terzo Settore."),
    (r"who paid: not one of the portal's choices", "correggere", "«Chi ha sostenuto le spese» non è tra le scelte del portale per questo soggetto."),
    (r"the owner's sector", "correggere", "Il proprietario dell'immobile deve essere un privato, una Pubblica Amministrazione o un ente del Terzo Settore (per l'art. 13 solo una PA)."),
    (r"the owner needs what it is assimilabile", "correggere", "Serve dire a che cosa è assimilabile il proprietario dell'immobile."),
    (r"the owner needs a ragione sociale", "correggere", "Serve la ragione sociale (o nome e cognome) del proprietario dell'immobile."),
    (r"the owner needs its operatività", "correggere", "Serve l'operatività del proprietario dell'immobile."),
    (r"UNI CEI 11352", "correggere", "Senza la certificazione UNI CEI 11352 un'ESCO non può chiedere l'incentivo."),
    (r"ESCo on a residential building: say", "correggere", "Per un'ESCO su un edificio residenziale serve dire se il contratto supera 70 kW (o 20 m² di solare)."),
    (r"ESCo, residential: .*below", "correggere", "Su un edificio residenziale un'ESCO chiede l'incentivo solo oltre 70 kW (o 20 m² di solare termico): "
                                                   "sotto, può essere solo il mandatario all'incasso."),
    (r"the ESCO step needs", "correggere", "Mancano dati del contratto o del certificato dell'ESCO."),
    (r"Attenzione non sono rispetti i requisiti del DM", "correggere", "La certificazione ESCO non corrisponde alla categoria dell'ESCO (un'ATI la vuole della mandataria, "
                                                                     "un consorzio della consorziata, una società di scopo della società che gestisce il contratto)."),
    (r"Attenzione la durata non rispetta", "correggere", "Se l'amministrazione non si fa carico del mantenimento dei requisiti, il portale non accetta il contratto."),
    (r"tale scelta non rispetta i requisiti del DM, pertanto", "correggere", "Il contratto dell'ESCO deve rispettare la durata del decreto e avere il dettaglio dei costi."),
    (r"Tale scelta non rispetta i requisiti del DM, pertanto", "correggere", "Con questi importi l'ESCO non ha utile: il portale lo segnala come contrario al decreto."),
    (r"bilancio fra le spese", "correggere", "L'utile previsto dell'ESCO deve essere corrispettivo + incentivo − spese ammissibili − spese non ammissibili."),
    (r"certificate expires before", "correggere", "Il certificato ESCO scade prima della data di rilascio."),
    (r"contract ends before it starts", "correggere", "Il contratto dell'ESCO finisce prima di cominciare."),
    (r"ESCO step: dates", "correggere", "Le date del certificato e del contratto ESCO vanno scritte gg-mm-aaaa."),
    (r"no mandato all'incasso for", "correggere", "Per questo soggetto il mandato all'incasso non è ammesso (Regole Applicative §12.3.1)."),
    (r"electric heat pumps only", "copertura", "Per ora preparo solo pompe di calore elettriche."),
    (r"owner or user is not a PA", "copertura", "Per ora non preparo edifici di una Pubblica Amministrazione o di un ente del Terzo Settore non economico."),
    (r"'Immobile accatastato' only", "copertura", "Per ora preparo solo immobili già accatastati."),
    (r"SR's codice fiscale|Il campo è obbligatorio$", "correggere", "Serve il codice fiscale del Soggetto Responsabile: lo scrivi tu sul portale."),
    (r"more than 90 days from the request", "correggere", "Sono passati più di 90 giorni dalla fine dei lavori: il portale non accetta la richiesta."),
    (r"more than 120 days from the last payment", "correggere", "Tra la fine dei lavori e l'ultimo pagamento ci sono più di 120 giorni."),
    (r"Titolo II needs a tertiary building", "correggere", "Gli interventi del Titolo II (isolamento, serramenti, schermature, illuminazione, "
                                                          "building automation, nZEB, colonnine, fotovoltaico) si chiedono solo per un edificio in ambito terziario: su uno residenziale il portale non li accetta."),
    (r"the existing lighting needs", "correggere", "Servono le due potenze dell'illuminazione esistente, in kW: quella totale e quella minima da norma."),
    (r"Tipologia di illuminazione prevalente not offered", "correggere", "La tipologia dell'illuminazione esistente non è tra quelle del portale."),
    (r"the existing lighting is 'Altro'", "correggere", "Illuminazione esistente «Altro»: serve dire quale."),
    (r"relamping: Tipologia not offered", "correggere", "Le lampade nuove sono «A Led» o «Ad alta efficienza»."),
    (r"relamping: Uso not offered", "correggere", "L'illuminazione è d'interni, di pertinenze esterne o di entrambe."),
    (r"relamping needs superficie", "correggere", "Per l'illuminazione servono le superfici interessate, in m² (interna, esterna o tutte e due, secondo l'uso)."),
    (r"relamping needs indice_resa", "correggere", "Serve l'indice di resa cromatica delle lampade nuove (per interni, per esterni o tutti e due)."),
    (r"indice_resa_interna must be above", "correggere", "Le lampade per interni devono avere una resa cromatica oltre 80: il portale le rifiuta."),
    (r"indice_resa_esterna must be above", "correggere", "Le lampade per esterni devono avere una resa cromatica oltre 60: il portale le rifiuta."),
    (r"indoor area treated is larger", "correggere", "La superficie interna interessata supera la superficie utile dell'edificio."),
    (r"relamping needs efficienza", "correggere", "Serve l'efficienza luminosa delle lampade nuove, in lm/W."),
    (r"luminous efficacy under 80", "correggere", "Le lampade nuove devono avere almeno 80 lm/W: il portale le rifiuta."),
    (r"relamping: say whether the lamps", "correggere", "Serve dire se le lampade sono prodotte nell'Unione Europea."),
    (r"relamping needs the new system's power", "correggere", "Serve la potenza totale del nuovo sistema d'illuminazione, in kW."),
    (r"minimum power by the norm", "correggere", "La nuova potenza supera la metà della potenza minima da norma con l'illuminazione esistente: il portale non va avanti."),
    (r"BACS: the technologies must reach class B", "correggere", "La building automation deve raggiungere almeno la classe B della UNI EN ISO 52120-1: il portale non va avanti."),
    (r"BACS: L'intervento ha interessato", "correggere", "Il sistema su cui interviene la building automation non è tra quelli del portale."),
    (r"BACS: say whether the components", "correggere", "Serve dire se i componenti della building automation sono prodotti nell'Unione Europea."),
    # Section 1's envelope records, nZEB and APE & DE.
    (r"aggiungere almeno una copertura", "correggere", "Per l'nZEB servono le coperture esistenti (almeno una, con i suoi dettagli: spessore, superficie, trasmittanza)."),
    (r"aggiungere almeno un solaio", "correggere", "Per l'nZEB servono i solai esistenti (almeno uno)."),
    (r"aggiungere almeno una parete", "correggere", "Per l'nZEB servono le pareti esistenti (almeno una)."),
    (r"aggiungere almeno una chiusura trasparente", "correggere", "Servono le chiusure trasparenti esistenti (almeno una: finestre, porte finestre)."),
    (r"più tipologie costruttive nel sistema di copertura\? SI or NO", "correggere", "Serve dire se la copertura ha più tipologie costruttive."),
    (r"più di una copertura se non sono presenti", "correggere", "Più di una copertura solo se ci sono più tipologie costruttive: il portale non va avanti."),
    (r"almeno un dettaglio copertura", "correggere", "Ogni copertura vuole almeno un dettaglio: spessore, superficie e trasmittanza."),
    (r"^(copertura|solaio|parete|chiusura) \d+.*required", "correggere", "Mancano spessore, superficie o trasmittanza (o misure e numero delle finestre) di un elemento dell'involucro esistente."),
    (r"^(copertura|solaio|parete|chiusura) \d+.*not offered", "correggere", "Un elemento dell'involucro esistente ha una tipologia che il portale non offre."),
    (r"^(copertura|solaio|parete|chiusura) \d+: 'Altro'", "correggere", "Un elemento dell'involucro esistente è «Altro»: serve dire quale."),
    (r"the number of windows is a whole number", "correggere", "Il numero di chiusure trasparenti è un numero intero."),
    (r"nZEB cannot be combined", "copertura", "L'nZEB va da solo: il portale non accetta altri interventi nella stessa richiesta."),
    (r"nZEB: .* must be SI", "correggere", "Per l'nZEB l'edificio deve rispettare la classificazione di edificio a energia quasi zero, e l'APE deve riportarla: il portale non va avanti."),
    (r"nZEB: demolition and reconstruction", "copertura", "Demolizione e ricostruzione: per un nZEB solo per un edificio della Pubblica Amministrazione."),
    (r"nZEB: (demolizione|prodotto_ue) SI or NO", "correggere", "Serve dire se l'edificio è demolito e ricostruito, e se i componenti sono prodotti nell'Unione Europea."),
    (r"nZEB needs quota", "correggere", "Servono le quote (%) di acqua calda sanitaria e di fabbisogno energetico coperte da fonte rinnovabile."),
    (r"nZEB needs (superficie|volume)", "correggere", "Servono la superficie utile e il volume dell'edificio dopo l'intervento."),
    (r"incremento volumetrico è maggiore del 25", "correggere", "Il volume dopo l'intervento supera di oltre il 25 % quello di prima: il portale non va avanti."),
    (r"nZEB needs the expense", "correggere", "Serve la spesa ammissibile sostenuta per l'nZEB."),
    (r"APE & DE: .* must be SI", "correggere", "Servono sia la diagnosi energetica prima dei lavori sia l'APE dopo: senza, il portale non va avanti."),
    (r"APE & DE needs epgl", "correggere", "Servono gli EPgl prima e dopo l'intervento, in kWh/m²."),
    (r"APE & DE: classe_.* is not an energy class", "correggere", "Le classi energetiche prima e dopo vanno scritte come nell'APE (A4, A3, A2, A1, B, C, D, E, F, G)."),
    (r"APE & DE needs costo", "correggere", "Servono il costo della diagnosi energetica e quello dell'APE."),
    (r"APE & DE, Rendicontazione costi", "correggere", "Diagnosi e APE: serve dire se l'IVA è un costo."),
    (r"APE & DE: Imponibile \+ IVA", "correggere", "Diagnosi e APE: imponibile più IVA non fa la somma dei due costi."),
    (r"APE & DE: the transfer wording", "correggere", "Diagnosi e APE: la causale dei bonifici deve rispettare il D.M., o la richiesta non passa."),
    (r"solar needs its collectors", "correggere", "Mancano i collettori solari."),
    (r"solar replaces no generator", "correggere", "Il solare termico non sostituisce generatori: un generatore esistente risulta sostituito, ma nessun intervento lo sostituisce."),
    (r"solar collector type not offered", "correggere", "Il tipo di collettori non è tra quelli del portale."),
    (r"solar use not offered with solar cooling", "correggere", "Con il solar cooling l'uso del calore è «Solar cooling a bassa temperatura» o «a media temperatura»."),
    (r"solar use not offered", "correggere", "L'uso del calore solare non è tra quelli del portale."),
    (r"solar cooling: \w+ is required", "correggere",
     "Al solar cooling manca qualcosa: accumuli di acqua calda, sistema integrativo, potenza termica, macchina frigorifera, potenza frigorifera o modello della macchina."),
    (r"solar cooling: (integrativo|macchina) not offered", "correggere", "Il sistema integrativo o la macchina frigorifera del solar cooling non sono tra quelli del portale."),
    (r"solar cooling: \w+ must be a number", "correggere", "Un numero del solar cooling (litri, kW, volumi d'aria) non è un numero valido."),
    (r"solar cooling: Il sistema non rispetta", "correggere",
     "Con il solar cooling l'area lorda dei collettori divisa per la potenza frigorifera deve stare tra 2 (escluso) e 2,75 m²/kW: il portale rifiuta il collettore."),
    (r"Tipologia impianto solare", "correggere", "Serve dire se l'impianto solare è a circolazione naturale o forzata."),
    (r"prefabbricato non è certificato", "correggere", "I collettori non sono nel Catalogo e non hanno il Solar Keymark: il portale non li salva."),
    (r"solar collector numbers missing", "correggere", "Mancano numeri dei collettori solari (aree, quantità, energia, accumulo o spesa)."),
    (r"Tipo di installazione", "correggere", "Serve dire dove sono installati i collettori."),
    (r"over 2500 m²", "correggere", "Il solare termico non può superare 2.500 m² lordi."),
    (r"over 100 m² of solar", "correggere", "Oltre 100 m² di solare serve la contabilizzazione del calore."),
    (r"D.Lgs. 28/11 minimums", "correggere", "Serve la quota di energia solare oltre i minimi del D.Lgs. 28/11."),
    (r"solar: the fluid's temperature", "correggere", "Per il solare serve la temperatura media del fluido."),
    (r"a hybrid replaces the winter heating", "correggere", "Il sistema ibrido sostituisce il riscaldamento: il generatore di calore esistente deve risultare sostituito."),
    (r"one new hybrid per", "correggere", "I sistemi ibridi nuovi devono essere tanti quanti i generatori di calore sostituiti."),
    (r"hybrid system not offered", "correggere", "Il sistema ibrido è «Sistemi ibridi factory made», «Sistemi ibridi bivalenti» o «Pompe di calore “add on”»."),
    (r"a bivalent hybrid: say", "correggere", "Per un sistema bivalente serve dire se la pompa di calore assolve le funzioni del generatore sostituito."),
    (r"an add-on heat pump: say", "correggere", "Per una pompa di calore «add on» serve dire se l'edificio è soggetto a vincoli architettonici."),
    (r"hybrid heat pump type not offered", "correggere", "Il portale non offre questa tipologia di pompa di calore per questo sistema ibrido (una «add on» solo aria/acqua o "
                                                         "acqua/acqua, o aria/aria con usi specifici)."),
    (r"hybrid needs the heat pump's power", "correggere", "A un sistema ibrido mancano la potenza della pompa di calore, la potenza della caldaia o il suo rendimento."),
    (r"hybrid Denominazione not offered", "correggere", "La denominazione commerciale non va con la potenza: fino a 12 kW il portale offre Split/Multisplit, oltre VRF/VRV e Rooftop."),
    (r"hybrid boiler not offered", "correggere", "La caldaia del sistema ibrido è a condensazione, a gas (o a biomassa, tranne che con una «add on»)."),
    (r"hybrid: the fluid's temperature", "correggere", "Per il sistema ibrido serve la temperatura media del fluido."),
    (r"biomass replaces the winter heating", "correggere", "La biomassa sostituisce il riscaldamento: il generatore di calore esistente deve risultare sostituito."),
    (r"one new biomass generator per", "correggere", "I generatori a biomassa nuovi devono essere tanti quanti i generatori di calore sostituiti."),
    (r"biomass replaces a generator on", "correggere", "Un generatore a biomassa può sostituire solo un generatore a biomassa, carbone, olio combustibile o gasolio (a gas o GPL solo con una caldaia)."),
    (r"biomass generator needs its certification", "correggere", "Il generatore a biomassa deve avere la certificazione richiesta dal decreto: senza, il portale lo rifiuta."),
    (r"under 87 \+ log", "correggere", "Il rendimento della caldaia a biomassa è sotto il minimo del decreto (87 + log della potenza)."),
    (r"CO, COT and NOx", "correggere", "Oltre 500 kW servono le emissioni di CO, COT e NOx."),
    (r"primary particulate", "correggere", "Serve il particolato primario (PP) del generatore a biomassa."),
    (r"biomass fuel not offered", "correggere", "Il combustibile non va con il tipo di generatore: stufe e termocamini solo legna o pellet."),
    (r"biomass generator type not offered", "correggere", "Un generatore a biomassa è una caldaia, una stufa o un termocamino."),
    (r"power and efficiency", "correggere", "A un generatore a biomassa mancano la potenza o il rendimento."),
    (r"Tipologia Alimentazione", "correggere", "Serve dire se l'alimentazione del generatore a biomassa è manuale o automatica."),
    (r"certified meters", "correggere", "In una centrale di teleriscaldamento servono strumenti di misura certificati da terzi: senza, il decreto non è rispettato."),
    (r"only boilers", "correggere", "In una centrale di teleriscaldamento si incentivano solo caldaie a biomassa."),
    (r"fluid's temperature", "correggere", "Con una caldaia a biomassa serve la temperatura media del fluido."),
    (r"plant's total power", "correggere", "La potenza totale a biomassa non può superare 2.000 kW."),
    (r"heat metering is required", "correggere", "Oltre 200 kW serve la contabilizzazione del calore."),
    (r"connection date is after today", "correggere", "La data di allaccio al teleriscaldamento è nel futuro."),
    (r"data_allaccio", "correggere", "La data di allaccio al teleriscaldamento va scritta gg-mm-aaaa."),
    (r"district heating replaces the winter heating", "correggere", "Il teleriscaldamento sostituisce il riscaldamento: il generatore di calore esistente deve risultare sostituito."),
    (r"network's code", "correggere", "Per il teleriscaldamento serve il codice della rete."),
    (r"substation's power", "correggere", "Serve la potenza nominale della sottostazione, in kW."),
    (r"last payment is in the future", "correggere", "L'ultimo pagamento è nel futuro: serve la prova di pagamento."),
    (r"in the future", "correggere", "La data di fine lavori è nel futuro: i lavori devono essere finiti."),
    (r"two decimals|not a number", "correggere", "Un numero ha più di due decimali: il portale li taglia."),
    (r"potenza_nominale_kw", "correggere", "Per un generatore a combustione serve la potenza al focolare."),
    (r"Quota energia termica", "correggere", "La quota di energia per altri usi è un numero intero da 0 a 100."),
    (r"whole number|Sub: separated", "correggere", "I subalterni vanno separati con «;», ciascuno una volta, e il loro numero è intero."),
    (r"dates: ", "correggere", "Le date di fine lavori e dell'ultimo pagamento vanno scritte gg-mm-aaaa."),
    (r"Imponibile \+ IVA", "correggere", "Imponibile più IVA non danno il costo totale."),
    (r"IVA options", "correggere", "Scegli se l'IVA è un costo per il Soggetto Responsabile" + _yes(*IVA_OPTIONS) + "."),
    (r"Tipologia emissione", "correggere", "La tipologia di emissione non è tra quelle del portale" + _yes(*EMISSION_TYPES) + "."),
    (r"Tipologia regolazione", "correggere", "Con il fluido oltre 45 °C serve la tipologia di regolazione."),
    (r"Contabilizzazione is required", "correggere", "Oltre 200 kW serve dire se c'è la contabilizzazione."),
    (r"Tipologia pompa di calore not offered", "correggere", "La tipologia di una pompa di calore non è tra quelle del portale" + _yes(*PDC_TYPES) + "."),
    (r"Denominazione commerciale", "correggere", "Una pompa di calore aria/aria ha bisogno della denominazione commerciale."),
    (r"Denominazione not offered", "correggere", "La denominazione commerciale non va con la potenza: fino a 12 kW il portale offre Split/Multisplit e Fixed double duct, oltre VRF/VRV e Rooftop."),
    (r"needs GWP", "correggere", "Una pompa di calore ha bisogno del GWP del refrigerante."),
    (r"needs COP", "correggere", "Un Fixed double duct ha bisogno del COP."),
    (r"needs SCOP", "correggere", "A una pompa di calore mancano SCOP o efficienza stagionale."),
    (r"under 2000 kW", "correggere", "Una pompa di calore deve stare sotto i 2.000 kW."),
    (r"below the portal's minimum", "correggere", "Una pompa di calore è sotto i minimi del decreto per efficienza, SCOP o COP: il portale non la salva. Controlla la scheda tecnica."),
    (r"uso dell'energia", "correggere", "Con usi specifici serve dire per che cosa si usa il calore."),
    (r"Aggiungere almeno un climatizzatore", "correggere", "Manca l'impianto esistente: almeno un generatore."),
    (r"'oggetto di intervento' SI", "correggere", "Nessun generatore esistente risulta sostituito: almeno uno deve esserlo."),
    (r"one new heat pump per replaced", "correggere", "Le pompe di calore nuove devono essere tante quanti i generatori sostituiti."),
    (r"water heater class", "correggere", "La classe di uno scaldacqua non è tra quelle del portale (A / A+ / A++ / A+++)."),
    (r"water heater kind", "correggere", "Uno scaldacqua è «Split (con unità esterna)» o «Monoblocco»."),
    (r"add the old water heater|one new water heater", "correggere", "Gli scaldacqua nuovi devono essere tanti quanti quelli vecchi sostituiti, elencati tra i generatori esistenti."),
    (r"causale SI", "correggere", "La causale dei bonifici non rispetta il decreto: così la richiesta viene respinta. Non compilo."),
    (r"PEC needs", "correggere", "Per le comunicazioni via PEC serve l'indirizzo PEC."),
    (r"Dimensione Impresa", "correggere", "Per un'impresa serve la dimensione."),
    (r"^IBAN:|^SWIFT:", "correggere", "I dati bancari del caso non passano i controlli: li scrivi tu sul portale."),
    (r"is missing", "correggere", "Manca un dato dell'edificio."),
    (r"not offered for ambito", "correggere", "La categoria catastale non è tra quelle del portale per questo ambito."),
    (r"numeri positivi", "correggere", "Il numero di subalterni deve essere almeno 1."),
    (r"numero di Sub inseriti", "correggere", "I subalterni elencati non sono tanti quanti quelli dichiarati."),
    (r"numero scale", "correggere", "Per l'intero edificio serve il numero delle scale."),
    (r"CAP: ", "correggere", "Il CAP ha 5 cifre."),
    (r"Codice Catastale Comune", "correggere", "Il codice catastale del comune è una lettera e 3 cifre."),
    (r"Data accatastamento", "correggere", "La data di accatastamento va scritta gg-mm-aaaa."),
    (r"digits or letters", "correggere", "Il foglio ha al massimo 10 caratteri e la particella 5: cifre e lettere."),
    (r"Numero di edifici", "correggere", "Se l'impianto serve più edifici serve il loro numero, da 1 a 5 (il portale non ne accetta di più)."),
    (r"Specificare Altro", "correggere", "Con la tipologia edilizia «Altro» serve dire quale."),
)
OTHER_PROBLEM = ("correggere", "C'è un valore che il portale non accetterebbe.")


def in_italian(problem):
    if problem.startswith("biomass dialog: "):  # the dialog's own words (portale.biomass_problems)
        return "correggere", "Il portale non salverebbe un generatore a biomassa: «" + problem.split(": ", 1)[1].rstrip(".") + "»."
    if problem.startswith("hybrid dialog: "):  # (portale.hybrid_problems: the heat pump over half the boiler, the boiler's efficiency)
        return "correggere", ("Il portale non salverebbe il sistema ibrido: «" + problem.split(": ", 1)[1].rstrip(".!") + "» (una factory made ha la pompa di calore "
                              "al massimo metà della caldaia; la caldaia a gas rende più del 90 %, del 98 % con una pompa di calore oltre 400 kW).")
    if problem.startswith("hybrid page: "):
        return "correggere", ("Il portale dice «" + problem.split(": ", 1)[1] + "»: in un sistema bivalente la pompa di calore deve assolvere le funzioni del "
                              "generatore sostituito.")
    for pattern, kind, text in PROBLEMS_IT:
        if re.search(pattern, problem):
            return kind, text
    return OTHER_PROBLEM


def _problems(case, today):
    found = case_problems(case, today)
    if case.get("edificio"):
        found = found + building_problems(case["edificio"])
    # The SR's codice fiscale is the person's on screen; a bank problem only means they type it (it never blocks).
    found = [p for p in found if not re.match(r"(IBAN|SWIFT):", p)]
    if "in the future" in " ".join(found):  # 90 days from a date still to come would be said wrongly
        found = [p for p in found if "90 days" not in p]
    out = []
    for p in found:
        t = in_italian(p)
        if t not in out:
            out.append(t)
    return out


def _bullets(lines):
    return "\n".join(f"- {x}" for x in lines)


def check(case, today=None):
    """{"stato", "messaggio"}: not covered first (nothing else matters), then what is missing, then what is wrong."""
    today = today or date.today()
    if not isinstance(case, dict):
        return {"stato": "da sistemare", "messaggio": "FOR CLAUDE, not for the professional: the case must be an object."}
    fix = [f"take out of the case: {k} (the person types it on the portal)" for k in kept_out(case)] if not shape_problems(case) else []
    outside = outside_coverage(case) if not fix and not shape_problems(case) else []
    if outside:
        return {"stato": "non coperta", "messaggio": refusal(outside)}
    fix = fix or for_the_code(case, today)
    if fix:
        return {"stato": "da sistemare", "messaggio": "FOR CLAUDE, not for the professional. Fix these, then run again:\n" + _bullets(fix)}
    ask = missing(case)
    ask += [f"Da confermare, non l'ho trovato in un documento: {q}" for q in map(_question_for, unsourced(case))]
    wrong = not_accepted(case, today)
    if ask:
        return {"stato": "mancano", "messaggio": f"Mi {'manca una cosa' if len(ask) == 1 else f'mancano {len(ask)} cose'}. Rispondimi in un solo messaggio:\n"
                + _bullets(ask) + ("\n\nE c'è da correggere:\n" + _bullets(wrong) if wrong else ""),
                "domande": questions(case), "da_correggere": wrong}
    problems = [] if wrong else _problems(case, today)  # complete and in the right form: nothing is caught here
    wrong = wrong or [t for _, t in problems]
    if wrong:
        return {"stato": "da correggere", "messaggio": "Prima di compilare c'è da correggere:\n" + _bullets(wrong)}
    return {"stato": "pronta", "messaggio": card(case, today), "dettagli": summary(case, today)}


# --- The refusal, the questions, the form --------------------------------------------------------------------------
# A refusal the rules make (accesso diretto doesn't take it), not one of GSE in un minuto's own limits.
BY_THE_RULES = ("valutazione preliminare", "non è ammesso")


def refusal(reasons):
    """The exact case, whose limit it is, and what is left to do."""
    ours = [r for r in reasons if not any(w in r for w in BY_THE_RULES)]
    tail = ("Non è un limite del portale: è un caso che non ho ancora provato. Puoi compilarla tu sul Portaltermico." if ours else
            "Lo dicono le regole del Conto Termico: in accesso diretto, a lavori conclusi, il GSE non la accetta.")
    return "Questa richiesta non posso prepararla:\n" + _bullets(reasons) + "\n" + tail + " Non ho salvato nulla."


# A short heading for each question with clickable options (at most 12 characters), by the part of the request it is about.
HEADINGS = {"edificio": "Edificio", "ambito": "Edificio", "edificio_terziario": "Edificio", "zona_climatica": "Edificio", "soggetto": "Soggetto",
            "tipo_operatore": "Soggetto", "contatto": "Contatti", "amministrativi": "Pagamenti", "impianto_esistente": "Impianto",
            "involucro_esistente": "Involucro", "pdc": "Pompa calore", "ibrido": "Ibrido", "biomassa": "Biomassa", "solare": "Solare",
            "scaldacqua": "Scaldacqua", "teleriscaldamento": "Teleriscald.", "microcogenerazione": "Microcogen.", "colonnine": "Colonnine",
            "fotovoltaico": "Fotovoltaico", "relamping": "Illuminaz.", "bacs": "Automazione", "nzeb": "nZEB", "ape_de": "Diagnosi APE",
            "involucro": "Isolamento", "serramenti": "Serramenti", "schermature": "Schermature", "esco": "ESCO"}


def questions(case):
    """What is missing, as data: each question, its key, the portal's options (few: «sì»/«no» as a person says them) and a heading."""
    out = [{"chiave": p, "domanda": q, "opzioni": [{"etichetta": SAID.get(o, o).capitalize(), "valore": o} for o in opts],
            "intestazione": HEADINGS.get(p.split(".")[0], "Richiesta")} for p, q, opts in _missing(case)]
    out += [{"chiave": p, "domanda": f"Da confermare, non l'ho trovato in un documento: {_question_for(p)}", "opzioni": [], "intestazione": "Da confermare"}
            for p in unsourced(case)]
    return out


FORM_OVER = 8  # more questions than this go in a file to fill in, never in the chat


def form(case):
    """(the text of the file to fill in, {line number: key}): a numbered line for each question, a «=» to write after."""
    lines, keys, part = [], {}, None
    for n, q in enumerate(questions(case), 1):
        if q["intestazione"] != part:
            part = q["intestazione"]
            lines += ["", part]
        options = " (" + " / ".join(o["etichetta"].lower() if o["valore"] in SAID else o["etichetta"] for o in q["opzioni"]) + ")" if q["opzioni"] else ""
        lines.append(f"{n}. {q['domanda']}{options} = ")
        keys[str(n)] = q["chiave"]
    head = ["Dati da compilare per il Conto Termico 3.0",
            "Scrivi il valore dopo il «=» di ogni riga, salva il file e scrivimi «fatto».",
            "Le date come gg-mm-aaaa; per una scelta, copia una delle voci tra parentesi. Una riga che non sai, lasciala vuota."]
    return "\n".join(head + lines) + "\n", keys


def form_message(n, name="dati-da-compilare.txt"):
    return (f"Mi mancano {n} dati che non stanno nei documenti. Li ho messi in un file da compilare, «{name}», nella sottocartella "
            "gse-in-un-minuto della cartella del lavoro: scrivi il valore dopo il «=» di ogni riga, salvalo e scrivimi «fatto».")


# --- The summary to confirm: what decides the request, what I propose, the rest counted ------------------------------
def _documents(case, key):
    """The documents a part's values come from (never «tecnico» or a deduction), at most two."""
    found = []
    for p in _leaves(case.get(key), key):
        src = str(source_of(case, p) or "").strip()
        src = re.sub(r"(\.(pdf|p7m|xml|jpe?g|png|docx?|txt|eml))+$", "", src, flags=re.I).replace("_", " ").strip()  # a document, never a file name
        if src and src.lower() != "tecnico" and not re.match(r"dedott[oa]\b", src, re.I) and src not in found:
            found.append(src)
    return found


def _from(case, key):
    docs = _documents(case, key)
    return f" (da {' e '.join(docs[:2])}{' e altri' if len(docs) > 2 else ''})" if docs else ""


def card(case, today=None):
    """The summary to confirm, short so that it is read: the facts that decide the request with their documents, what I propose,
    the rest counted. summary() is every value, for «dettagli»."""
    today = today or date.today()
    b = case.get("edificio")
    facts = [f"edificio nuovo: {b['indirizzo']} {b['civico']}, {b['comune']} ({b['provincia']}), categoria {b['categoria']}, "
             f"{number(b['superficie_utile_m2'])} m²{_from(case, 'edificio')}"] if b else []
    facts += [line.split("; ")[0] + _from(case, key) for key, line in _headlines(case)]  # (what follows «;» is said after the run)
    if has_ape_de(case):
        facts.append("diagnosi energetica e APE" + _from(case, "ape_de"))
    sourced = "fonti" in case
    mine = ["documenti discordi, vale la tua risposta: " + x for x in settled(case)] + ["dedotto: " + x for x in deduced(case)] \
        + ["do per scontato: " + x for x in assumptions(case)]
    values = list(_leaves(_body(case)))
    told = sum(1 for p in values if _told(case, p))
    count = f"Il resto ({len(values)} risposte" + (f": {len(values) - told} dai documenti, {told} dalle tue)" if sourced and told else
                                                    ": dai documenti)" if sourced else ")")
    left = (deadline(case) - today).days
    estimate_line = _estimate_line(case)
    parts = ["Ho tutto. Ecco cosa salvo sul GSE.",
             ("Dai tuoi documenti:" if sourced else "In breve:") + "\n" + _bullets(facts)]
    if mine:
        parts.append("Da controllare (le propongo io):\n" + _bullets(mine))
    parts.append(count + ". Scrivi «dettagli» per leggerle.")
    parts.append(estimate_line[0].upper() + estimate_line[1:] + ".\n"
                 + f"Da inviare entro il {deadline(case):%d-%m-%Y} ({'oggi' if left == 0 else 'tra 1 giorno' if left == 1 else f'tra {left} giorni'}).")
    parts.append(_saves(case) + "\nScrivi «sì» e apro il portale; se una risposta va cambiata, dimmelo.")
    return si_no("\n\n".join(parts))


def _saves(case):
    role_self = case.get("tipo_operatore", "Soggetto Delegato") == "Soggetto Responsabile"
    return (("Salvo sul GSE l'edificio, poi la bozza della richiesta" if case.get("edificio") else "Salvo sul GSE la bozza della richiesta")
            + ": prima di ogni creazione te lo chiedo, e non invio nulla. "
            + ("I dati bancari li scrivi tu." if role_self else "Codice fiscale del cliente e dati bancari li scrivi tu."))


def si_no(text):
    """The portal's SI and NO as a person writes them, where they stand as a value (never inside a name or a code)."""
    return re.sub(r"(?<=[:(\s])(SI|NO)(?=[;,.)\s]|$)", lambda m: SAID[m.group(1)], text)


# --- Before: the summary --------------------------------------------------------------------------------------------
def euro(v):
    s = f"{Decimal(str(v)).quantize(Decimal('0.01'), ROUND_HALF_UP):,.2f}"
    return "€ " + s.replace(",", "X").replace(".", ",").replace("X", ".")


def deadline(case):
    """The last day for an accesso diretto: 90 days after the works ended (RA §5.2), the first to end when there are two."""
    return min(_d(part["fine_lavori"]) for part in _parts(case)) + timedelta(days=90)


def _parts(case):
    return [case[k] for k, on in (("pdc", has_heat_pumps(case)), ("ibrido", has_hybrids(case)), ("biomassa", has_biomass(case)), ("solare", has_solar(case)), ("scaldacqua", has_water_heaters(case)),
                                  ("teleriscaldamento", has_district_heating(case)), ("microcogenerazione", has_microcog(case)), ("colonnine", has_chargers(case)), ("fotovoltaico", has_pv(case)), ("relamping", has_relamping(case)), ("bacs", has_bacs(case)),
                                  ("nzeb", has_nzeb(case)), ("involucro", has_envelope_works(case)), ("serramenti", has_windows(case)),
                                  ("schermature", has_shading(case))) if on]


def _estimate_line(case):
    zona = case.get("zona_climatica")
    if not zona and (has_heat_pumps(case) or has_hybrids(case) or has_biomass(case)):
        return "incentivo: lo calcola il portale (per una mia stima serve la zona climatica)"
    if (has_nzeb(case) or has_envelope_works(case) or has_windows(case)) and not zona:
        return "incentivo: lo calcola il portale (per una mia stima serve la zona climatica)"
    if (has_relamping(case) or has_bacs(case) or has_ape_de(case)) and _building_area(case) is None and _estimable(case):
        return "incentivo: lo calcola il portale (per una mia stima serve la superficie utile dell'edificio)"
    est = estimate(case)
    if est is None:
        return "incentivo: lo calcola il portale (per questo caso non ho una mia stima)"
    why = ([f"zona climatica {zona}, Regole Applicative §9.9.3"] if has_heat_pumps(case) else []) + ([f"zona climatica {zona}, sistemi ibridi §9.10.3"] if has_hybrids(case) else []) \
        + (["scaldacqua §9.13.3"] if has_water_heaters(case) else []) \
        + (["teleriscaldamento §9.14.3"] if has_district_heating(case) else []) + (["microcogenerazione §9.15.3"] if has_microcog(case) else []) \
        + (["colonnine §9.7.3"] if has_chargers(case) else []) + (["fotovoltaico §9.8.3"] if has_pv(case) else []) + ([f"zona climatica {zona}, biomassa §9.11.3"] if has_biomass(case) else []) \
        + (["solare termico §9.12.3"] if has_solar(case) else []) + (["illuminazione §9.5.3"] if has_relamping(case) else []) \
        + (["building automation §9.6.3"] if has_bacs(case) else []) + ([f"zona climatica {zona}, nZEB §9.4.3"] if has_nzeb(case) else []) \
        + ([f"zona climatica {zona}, isolamento §9.1.3"] if has_envelope_works(case) else []) + ([f"zona climatica {zona}, serramenti §9.2.3"] if has_windows(case) else []) \
        + (["schermature §9.3.3"] if has_shading(case) else []) \
        + (["diagnosi e APE §9.16.1"] if has_ape_de(case) else [])
    return f"incentivo: circa {euro(est)} (mia stima, {', '.join(why)}; vale quello del portale)"


def _heat_pump_estimate(case):
    """The heat pumps' own: the maker's certificate goes by that (RA §9.9.4)."""
    return pdc_incentive(case["pdc"]["generatori"], case.get("zona_climatica"), case["pdc"]["spesa_ammissibile"]) if has_heat_pumps(case) and _estimable(case) else None


def _estimable(case):
    """A private person, or a subject working for one ("Altro"): the rates GSE applies to a private beneficiary (an ESCo for a private owner on F
    matched them, 2026-11-29). A PA or ETS owner gets others, never computed here. "Usi specifici" changes nothing in the page's figure, before or
    after saving (live, K and L)."""
    if has_owner_block(case) and subject_kind(case) != "Soggetto Privato":
        return _get(case, "soggetto.proprietario.settore") == "Privato" and _get(case, "soggetto.proprietario.assimilabile") in (None, "Altro")
    return _get(case, "soggetto.assimilabile") in (None, "Altro")


def _works_lines(part, eligible):
    return [f"fine lavori {part['fine_lavori']}, ultimo pagamento {part['ultimo_pagamento']}",
            f"costo {euro(part['costo_totale'])} (imponibile {euro(part['imponibile'])}, IVA {euro(part['iva'])}), ammissibile {euro(eligible)}",
            f"l'IVA {'è' if part['iva_costo'] == IVA_OPTIONS[0] else 'non è'} un costo; causale dei bonifici conforme al decreto: {part['causale_ok']}"]


def summary(case, today=None):
    """What will be written on GSE, for one "sì". No names, contacts, codici fiscali or bank details."""
    today = today or date.today()
    pdc, imp, pumps, heaters = case.get("pdc", {}), case["impianto_esistente"], has_heat_pumps(case), has_water_heaters(case)
    district, bio, sun, hybrid = has_district_heating(case), has_biomass(case), has_solar(case), has_hybrids(case)
    relamp, bacs, nzeb, cog = has_relamping(case), has_bacs(case), has_nzeb(case), has_microcog(case)
    get = lambda p: _get(case, p)  # noqa: E731
    out = []
    b = case.get("edificio")
    if b:
        cadastre = f"foglio {b['foglio']}, particella {b['particella']}, " if b.get("foglio") and b.get("particella") else ""
        stairs = f", scale {b['numero_scale']}" if b.get("numero_scale") and b["relativo_a"] == "Intero edificio" else ""
        out.append(("Edificio nuovo", [
            f"«{b['descrizione']}», {b['indirizzo']} {b['civico']}, {b['cap']} {b['comune']} ({b['provincia']}, {b['regione']}, codice {b['codice_comune']})",
            f"{b['stato_catastale']}: {cadastre}{b['numero_sub']} sub ({b['sub']}), categoria {b['categoria']}, dal {b['data_accatastamento']}",
            f"uso {b['uso_dpr_412']}, ambito {b['ambito']}, {b['tipologia_edilizia']}{' (' + str(b['tipologia_altro']) + ')' if b['tipologia_edilizia'] == 'Altro' else ''}, {b['relativo_a']}{stairs}, del {b['anno_realizzazione']}, "
            f"{number(b['superficie_utile_m2'])} m², {number(b['volume_netto_m3'])} m³",
            f"Pubblica Amministrazione o Terzo Settore: {b['pa']}", f"piccolo Comune o attività pubblicistiche: {b['comune_piccolo_o_pubblicistico']}",
            f"impianto di più edifici: {b['impianto_piu_edifici']}" + (f" ({b['numero_edifici']})" if b["impianto_piu_edifici"] == "SI" else "")]))
    role = "per te" if case.get("tipo_operatore", "Soggetto Delegato") == "Soggetto Responsabile" else "come Soggetto Delegato"
    said = [f"{label}: {get(p)}" for p, label in (("soggetto.tipologia", "soggetto"), ("soggetto.chi_ha_pagato", "spese"), ("soggetto.assimilabile", "assimilabile a"),
                                                  ("contatto.rappresentante_coincide", "rappresentante come in Area Clienti"), ("contatto.canale", "comunicazioni")) if get(p)]
    what = " e ".join([x for x, on in (("pompe di calore elettriche", pumps), ("sistemi ibridi", hybrid), ("scaldacqua a pompa di calore", heaters),
                                       ("generatori a biomassa", bio), ("solare termico", sun), ("allaccio al teleriscaldamento efficiente", district),
                                       ("microcogenerazione a fonte rinnovabile", cog), ("colonnine di ricarica", has_chargers(case)),
                                       ("fotovoltaico", has_pv(case)), ("illuminazione efficiente", relamp), ("building automation", bacs), ("edificio a energia quasi zero (nZEB)", nzeb)) if on])
    out.append(("Richiesta", [f"accesso diretto, {what}, {role}", *said]))
    if has_owner_block(case):  # (no codice fiscale or Partita IVA: the person's)
        o = owner(case)
        out.append(("Proprietario dell'immobile", [", ".join(x for x in (o.get("ragione_sociale"), o.get("operativita"), o.get("settore"),
                                                                         o.get("assimilabile") and f"assimilabile a {o['assimilabile']}") if x)]))
    if is_esco(case) and isinstance(case.get("esco"), dict):
        e = case["esco"]
        lines = [f"{e['categoria']}, certificazione «{e['certificazione']}», n. {e['numero_certificato']} ({e['ente_certificatore']}), "
                 f"dal {e['data_rilascio']} al {e['data_scadenza']}",
                 f"contratto {e['tipo_contratto']}" + (f" dal {e['inizio_contratto']} al {e['fine_contratto']}" if e.get("durata_ok") == "SI" else "")
                 + f"; mantenimento dei requisiti: {e['mantenimento']}; dettaglio dei costi: {e['dettaglio_costi']}"
                 + (f"; più edifici: {e['multi_edificio']}" if e.get("multi_edificio") else ""),
                 f"spese ammissibili {euro(e['spese_ammissibili'])}, non ammissibili {euro(e['spese_non_ammissibili'])}, corrispettivo dal cliente "
                 f"{euro(e['servizi_pagati'])}, incentivo previsto {euro(e['incentivo_previsto'])}, utile previsto {euro(e['utile_previsto'])}"]
        lines += [f"oltre {q.replace('m2', 'm²')}: {e.get(ESCO_SIZE_KEYS[q])}" for q in esco_size_asked(case)]
        out.append(("ESCO", lines))
    olds = []
    for g in imp["generatori"]:
        burner = f" ({number(g['potenza_nominale_kw'])} al focolare)" if is_combustion(g) and g.get("potenza_nominale_kw") is not None else ""
        olds.append(f"{'sostituito' if g['oggetto_di_intervento'] == 'SI' else 'resta'}: {g['tipologia']}, {g['alimentazione']}, "
                    f"{number(g['potenza_utile_kw'])} kW utili{burner}, del {g['anno']}")
    kind = f"{imp['tipologia_impianto']}; " if imp.get("tipologia_impianto") else ""
    water_line = f"acqua calda: {imp['acs']}" + "".join(f", {lbl[0].lower()}{lbl[1:]}: {imp[k]}" for k, lbl in ACS_EXTRAS.get(imp["acs"], ()) if imp.get(k) not in (None, "")) \
        if has_titolo_iii(case) or nzeb else ""
    heating_line = f"{kind}{'terminali ' + imp['terminali'] + '; ' if pumps or hybrid or district or bio or sun or nzeb or cog else ''}{water_line}".rstrip("; ")
    if heating_line and heating_line == imp.get("tipologia_impianto"):  # (lighting or BACS alone: no terminals, no hot water)
        heating_line = f"impianto {heating_line.lower()}"
    lights = []
    if relamp or bacs or nzeb:
        light = imp["illuminazione"]
        lights.append(f"illuminazione: {light['tipologia']}" + (f" ({light['altro']})" if light["tipologia"] == "Altro" else "")
                      + f", {number(light['esistente_kw'])} kW, minima da norma {number(light['minima_kw'])} kW")
    out.append(("Impianto esistente", olds + ([heating_line] if heating_line else []) + lights))
    if any(needs_envelope(case)):
        out.append(("Involucro esistente", _envelope_lines(case)))
    news = []
    for g in pdc.get("generatori", []) if pumps else []:
        more = (f", {g['denominazione']}" if g["tipologia"] == "Aria/aria" else "") + (f", GWP {number(g['gwp'])}" if needs_gwp(g) else "")
        more += "".join(f", {label} {g[k]}" for k, label in (("inverter", "inverter"), ("prequalificato", "nel Catalogo"),
                                                           ("codice_esterna", "unità esterna"), ("codice_interna", "unità interna")) if g.get(k))
        news.append(f"marca {g['marca']}, modello {g['modello']}, {g['tipologia']}, {number(g['potenza_kw'])} kW, "
                    + (f"COP {number(g['cop'])}" if is_double_duct(g) else f"SCOP {number(g['scop'])}, efficienza {number(g['efficienza_stagionale'])} %") + more)
    if pumps:
        extra = (f", regolazione: {pdc['regolazione']}" if has_regolazione(pdc) else "") + (f", contabilizzazione: {pdc['contabilizzazione']}" if has_contabilizzazione(pdc) else "") \
        + (f", usi specifici: {pdc['usi_specifici']}" if pdc.get("usi_specifici") else "") \
        + (f" ({pdc['uso_energia']}, {pdc['quota_altri_usi']} % ad altri usi)" if pdc.get("usi_specifici") == "SI" else "")
        out.append(("Pompe di calore", news + [f"emissione {pdc['emissione']}, fluido a {number(pdc['temperatura'])} °C{extra}"]))
        out.append(("Date e costi" + (" delle pompe di calore" if heaters or relamp or bacs or has_chargers(case) or has_pv(case) else ""), _works_lines(pdc, pdc["spesa_ammissibile"])))
    if hybrid:
        out += _hybrid_summary(case, heaters or relamp or bacs)
    if bio:
        b_page = case["biomassa"]
        units = []
        for g in b_page["generatori"]:
            units.append(f"marca {g['marca']}, modello {g['modello']}, matricola {g['matricola']}: {g['tipologia']} a {g['alimentazione']} ({g['tipo_alimentazione'].lower()}), "
                         f"{number(g['potenza_kw'])} kW, rendimento {number(g['rendimento'])} %, PP {number(g['pp'])} mg/Nm³"
                         + (f", accumulo {number(g['accumulo_dm3_kw'])} dm³/kW" if g.get("accumulo_dm3_kw") not in (None, "") else ", senza accumulo")
                         + "".join(f", {k.upper()} {number(g[k])}" for k in ("co", "cot", "nox") if g.get(k) not in (None, ""))
                         + f", certificazione {g['certificazione']}" + (f", nel Catalogo {g['prequalificato']}" if g.get("prequalificato") else ""))
        page = []
        if biomass_boilers(case):
            page.append(f"emissione {b_page['emissione']}, fluido a {number(b_page['temperatura'])} °C"
                        + (f", regolazione: {b_page['regolazione']}" if Decimal(str(b_page["temperatura"])) > 45 else ""))
        page.append(f"calore di processo: {b_page.get('usi_specifici', 'NO')}" + (f" ({b_page['uso_energia']}, {b_page['quota_altri_usi']} % ad altri usi)" if b_page.get("usi_specifici") == "SI" else "")
                    + f"; in una centrale di teleriscaldamento: {b_page.get('centrale_teleriscaldamento', 'NO')}"
                    + (f"; contabilizzazione: {b_page['contabilizzazione']}" if biomass_kw(case) > 200 else ""))
        out.append(("Generatori a biomassa", units + page))
        out.append(("Date e costi" + (" della biomassa" if heaters or relamp or bacs else ""), _works_lines(b_page, b_page["costo_totale"])))
    if sun:
        s_page = case["solare"]
        lines = []
        for g in s_page["collettori"]:
            size = (f"{number(g['numero_impianti'])} impianti da {number(g['area_impianto_m2'])} m² (apertura {number(g['apertura_m2'])} m², {number(g['collettori_per_impianto'])} collettori ciascuno), QL {number(g['ql'])}"
                    if g["tipologia"] == FACTORY_MADE else f"{number(g['numero'])} collettori da {number(g['area_m2'])} m²" + (f", Qsol {number(g['qsol'])}" if g.get("qsol") not in (None, "") else ""))
            lines.append(f"marca {g['marca']}, modello {g['modello']}: {g['tipologia']}, {g['circolazione'].lower()}, {size}, {number(solar_area(g))} m² lordi, Qcol {number(g['qcol'])}, "
                         f"accumulo {number(g['accumulo_l'])} litri, {g['utilizzo'].lower()}, {g['installazione'].lower()}, ammissibile {euro(g['spesa'])}"
                         + (f", Solar Keymark {g['solar_keymark']}" if g.get("solar_keymark") else "") + (f", nel Catalogo {g['prequalificato']}" if g.get("prequalificato") else ""))
        lines.append(f"oltre i minimi del D.Lgs. 28/11: {number(s_page['quota_oltre_minimi'])} %; emissione {s_page['emissione']}, fluido a {number(s_page['temperatura'])} °C"
                     + (f", regolazione: {s_page['regolazione']}" if Decimal(str(s_page["temperatura"])) > 45 else "")
                     + (f"; contabilizzazione: {s_page['contabilizzazione']}" if sum(solar_area(g) for g in s_page["collettori"]) > SOLAR_METERING_OVER_M2 else ""))
        lines.append(f"processi, piscine o centri benessere: {s_page.get('usi_processo', 'NO')}; rete di teleriscaldamento: {s_page.get('rete', 'NO')}"
                     + (f"; {s_page['quota_altri_usi']} % ad altri usi" if "SI" in (s_page.get("usi_processo"), s_page.get("rete")) else "")
                     + (f" ({s_page['uso_energia']})" if s_page.get("usi_processo") == "SI" else ""))
        out.append(("Solare termico", lines))
        out.append(("Date e costi" + (" del solare" if pumps or bio or district or heaters or hybrid or relamp or bacs else ""),
                    _works_lines(s_page, sum(Decimal(str(g["spesa"])) for g in s_page["collettori"]))))
    if heaters:
        water = case["scaldacqua"]
        out.append(("Scaldacqua a pompa di calore", [
            f"marca {g['marca']}, modello {g['modello']}, classe {g['classe']}, {g['tipo']}, {number(g['potenza_kw'])} kW, {number(g['accumulo_l'])} litri, "
            f"ammissibile {euro(g['spesa'])}" + (f", nel Catalogo {g['prequalificato']}" if g.get("prequalificato") else "") for g in water["generatori"]]))
        out.append(("Date e costi" + (" degli scaldacqua" if pumps or district or bio or relamp or bacs else ""), _works_lines(water, sum(Decimal(str(g["spesa"])) for g in water["generatori"]))))
    if district:
        tele = case["teleriscaldamento"]
        out.append(("Teleriscaldamento", [f"allaccio del {tele['data_allaccio']}, rete {tele['codice_rete']}",
                                          f"sottostazione di {number(tele['potenza_kw'])} kW, al posto di: {_district_replaces(case)}"]))
        out.append(("Date e costi" + (" del teleriscaldamento" if heaters or relamp or bacs else ""), _works_lines(tele, tele["spesa_ammissibile"])))
    if cog:
        mc = case["microcogenerazione"]
        units = [f"marca {g['marca']}, modello {g['modello']}, matricola {g['matricola']}: {number(g['potenza_kwe'])} kWe a {g['alimentazione'].lower()}, PES {number(g['pes'])} %, "
                 f"fonti rinnovabili {g['rinnovabile']}, copre climatizzazione e acqua calda {g['copertura']}, ammissibile {euro(g['spesa'])}, "
                 + ("accanto a (resta di riserva)" if mc["sostituzione_funzionale"] == "SI" else "al posto di") + f": {r}"
                 for g, r in zip(mc["generatori"], _replaced_lines(case))]
        page = (f"sostituzione funzionale: {mc['sostituzione_funzionale']}; calore per processi, piscine o centri benessere: {mc['usi_specifici']}"
                + (f"; {mc['quota_altri_usi']} % ad altri usi ({mc['uso_energia']})" if mc["sostituzione_funzionale"] == "SI" else ""))
        out.append(("Microcogenerazione", units + [page]))
        out.append(("Date e costi" + (" della microcogenerazione" if heaters or relamp or bacs or sun else ""),
                    _works_lines(mc, sum(Decimal(str(g["spesa"])) for g in mc["generatori"]))))
    many = len(_parts(case)) > 1
    if has_chargers(case):
        col = case["colonnine"]
        units = [f"marca {g['marca']}, modello {g['modello']}, codice {g['codice_prodotto']}: {number(g['potenza_kw'])} kW, {g['connessione'].lower()}"
                 + (f", {g['punti']} punti di ricarica" if Decimal(str(g["potenza_kw"])) <= CHARGER_POINTS_UP_TO_KW else "")
                 + f", nel Catalogo {g['prequalificato']}, ammissibile {euro(g['spesa'])}" for g in col["colonnine"]]
        out.append(("Colonnine di ricarica", units + [f"utenze in {col['utenze'].lower()}; destinazione pubblica: {col['destinazione_pubblica']}; POD {col['pod']}, "
                                                      f"dedicato alla sola colonnina: {col['pod_dedicato']}",
                                                      "le tre dichiarazioni sulla colonnina (smart, modo 3 o 4, conformità D.M. 37/08) le spunti tu sul portale"]))
        out.append(("Date e costi delle colonnine", _works_lines(col, sum(Decimal(str(g["spesa"])) for g in col["colonnine"]))))
    if has_pv(case):
        pv = case["fotovoltaico"]
        lines = []
        for m in pv["moduli"]:
            lines.append(f"{number(m['numero'])} moduli {m['tipologia'].lower()} da {number(m['potenza_w'])} W, marca {m['marca']}, modello {m['modello']}: registro {m['registro']}, "
                         f"{number(m['resistenza_pa'])} Pa, coefficiente {number(m['coefficiente'])} %/°C, garanzia 90 % {m['garanzia_90']}, ammissibile {euro(m['spesa'])}")
            lines += [f"inverter: {number(v['numero'])} × marca {v['marca']}, modello {v['modello']}, {number(v['potenza_kw'])} kW, rendimento 97 % {v['efficienza_97']}"
                      for v in m["inverter"]]
        lines.append(f"potenza totale {number(pv_kw(pv))} kW su {number(pv['potenza_disponibile_kw'])} kW disponibili al punto di prelievo; autoconsumo: {pv['autoconsumo']}; "
                     f"componenti nuovi con marcatura CE: {pv['componenti_nuovi_ce']}; accumulo: {pv['accumulo']}"
                     + (f" ({number(pv['capacita_accumulo_kwh'])} kWh, ammissibile {euro(pv['spesa_accumulo'])})" if pv["accumulo"] == "SI" else ""))
        out.append(("Fotovoltaico", lines))
        out.append(("Date e costi del fotovoltaico", _works_lines({**pv, "costo_totale": pv_cost(pv)}, pv_cost(pv))))
    if relamp:
        rel = case["relamping"]
        indoor, outdoor = relamping_sides(rel)
        areas = [f"{number(rel[k])} m² {w}" for k, w, on in (("superficie_interna_m2", "interni", indoor), ("superficie_esterna_m2", "di pertinenze esterne", outdoor)) if on]
        cri = [f"{w} {number(rel[k])}" for k, w, on in (("indice_resa_interna", "interni", indoor), ("indice_resa_esterna", "esterni", outdoor)) if on]
        out.append(("Illuminazione", [f"{rel['tipologia']}, {rel['uso']}: {' e '.join(areas)}",
                                      f"nuova potenza {number(rel['potenza_kw'])} kW; resa cromatica {', '.join(cri)}; efficienza {number(rel['efficienza_lm_w'])} lm/W; "
                                      f"prodotte nell'Unione Europea: {rel['prodotto_ue']}",
                                      "i requisiti delle lampade (certificazioni, regolamenti UE" + (", inquinamento luminoso" if outdoor else "")
                                      + ") li confermi tu sul portale, durante la compilazione: io non li scrivo"]))
        out.append(("Date e costi" + (" dell'illuminazione" if many else ""), _works_lines(rel, rel["costo_totale"])))
    if bacs:
        auto = case["bacs"]
        out.append(("Building automation", [f"classe B della UNI EN ISO 52120-1: {auto['classe_b']}; sistema: {auto['sistemi']}; prodotta nell'Unione Europea: {auto['prodotto_ue']}"]))
        out.append(("Date e costi" + (" della building automation" if many else ""), _works_lines(auto, auto["costo_totale"])))
    if has_envelope_works(case):
        out += _envelope_works_summary(case)
    if has_windows(case):
        ser = case["serramenti"]
        w = ser["nuovo"]
        out.append(("Serramenti", [f"{number(w['numero'])} serramenti nuovi da {number(w['larghezza_cm'])} × {number(w['altezza_cm'])} cm ({number(window_area(w))} m²), "
                                   f"telaio {w['telaio'].lower()}, {w['vetro'].lower()}, {w['caratteristiche'].lower()}, U {number(w['trasmittanza'])} W/m²K",
                                   f"marca {w['marca']}, modello {w['modello']}, prodotti nell'Unione Europea: {w['prodotto_ue']}, ammissibile {euro(w['spesa'])}",
                                   f"valvole termostatiche o termoregolazione installate insieme, o già presenti: {ser['congiunta']}"]))
        out.append(("Date e costi dei serramenti", _works_lines(ser, w["spesa"])))
    if has_shading(case):
        sh = case["schermature"]
        g = sh["nuova"]
        out.append(("Schermature", [f"{g['tipologia']}, {number(g['estensione_m2'])} m² verso {g['orientamento'].lower()}, classe {number(g['classe'])}, gtot {number(g['gtot'])}, "
                                    f"meccanismi automatici: {g['meccanismi']}",
                                    f"marca {g['marca']}, modello {g['modello']}, prodotte nell'Unione Europea: {g['prodotto_ue']}, ammissibile {euro(g['spesa'])}, "
                                    "sui serramenti nuovi"]))
        out.append(("Date e costi delle schermature", _works_lines(sh, g["spesa"])))
    if nzeb:
        nz = case["nzeb"]
        out.append(("nZEB", [f"edificio a energia quasi zero: {nz['nzeb']}; APE con classificazione nZEB: {nz['ape_nzeb']}; demolizione e ricostruzione: {nz['demolizione']}; "
                             f"componenti prodotti nell'Unione Europea: {nz['prodotto_ue']}",
                             f"da fonte rinnovabile: {number(nz['quota_acs_rinnovabile'])} % dell'acqua calda, {number(nz['quota_rinnovabile'])} % del fabbisogno",
                             f"dopo i lavori: {number(nz['superficie_post_m2'])} m², {number(nz['volume_post_m3'])} m³"]))
        out.append(("Date e costi", _works_lines(nz, nz["costo_totale"])))
    if has_ape_de(case):
        ape = case["ape_de"]
        total = Decimal(str(ape["costo_diagnosi"])) + Decimal(str(ape["costo_ape"]))
        out.append(("Diagnosi energetica e APE", [
            f"diagnosi prima dei lavori: {ape['diagnosi_pre']}; APE dopo: {ape['ape_post']}",
            f"EPgl {number(ape['epgl_ante'])} kWh/m², classe {str(ape['classe_ante']).upper()} prima; {number(ape['epgl_post'])} kWh/m², classe {str(ape['classe_post']).upper()} dopo",
            f"costi: diagnosi {euro(ape['costo_diagnosi'])}, APE {euro(ape['costo_ape'])}, in tutto {euro(total)} (imponibile {euro(ape['imponibile'])}, IVA {euro(ape['iva'])})",
            f"l'IVA {'è' if ape['iva_costo'] == IVA_OPTIONS[0] else 'non è'} un costo; causale dei bonifici conforme al decreto: {ape['causale_ok']}"]))
    out[-1][1].append(_estimate_line(case))
    left = (deadline(case) - today).days
    out[-1][1].append(f"da inviare entro il {deadline(case):%d-%m-%Y}, 90 giorni dalla fine dei lavori ({'oggi' if left == 0 else 'tra 1 giorno' if left == 1 else f'tra {left} giorni'})")
    ask = []
    if settled(case):
        ask += ["documenti discordi, vale la tua risposta: " + x for x in settled(case)]
    ask += ["dedotto: " + x for x in deduced(case)]
    ask += ["do per scontato: " + x for x in assumptions(case)]
    out.append(("Da confermare", ask))
    text = "\n\n".join(f"{title}\n{_bullets(lines)}" for title, lines in out)
    return si_no(text + "\n\nI contatti e la data di nascita vanno come me li hai dati. " + _saves(case)
                 + "\nScrivi «sì» e apro il portale; se una risposta va cambiata, dimmelo.")


def _envelope_works_summary(case):
    """II.A: the requirement, each kind with its pitches and insulations, then dates and costs."""
    inv = case["involucro"]
    epi = inv["requisito"] == ENVELOPE_REQUIREMENTS[1]
    lines = [f"requisito: {'EPi almeno dimezzato' if epi else 'trasmittanza dei singoli componenti nei limiti'}"
             + (f" (EPi da {number(inv['epi_ante'])} a {number(inv['epi_post'])})" if epi else "")]
    layer = lambda r: f"{number(r['superficie_m2'])} m², {number(r['spessore_cm'])} cm, U {number(r['trasmittanza'])} W/m²K"  # noqa: E731
    for key, _ in envelope_kinds(case):
        part = inv[key]
        head = {"copertura": "copertura", "solaio": f"solaio ({part.get('tipo_pavimento', '').lower()})",
                "parete": f"parete a {str(part.get('orientamento', '')).lower()} ({str(part.get('tipologia', '')).lower()})"}[key]
        body = "; ".join(layer(f) for f in part["falde"]) if key == "copertura" else layer(part)
        lines.append(f"{head}: {part['isolamento'].lower()}, {part['estensione'].lower()}: {body}; prodotto nell'Unione Europea: {part['prodotto_ue']}, "
                     f"ammissibile {euro(part['spesa'])}")
        lines += [f"isolante della {key}: {iso['altro'] if iso['materiale'] == 'Altro' else iso['materiale']}, {number(iso['spessore_cm'])} cm, "
                  f"λ {str(iso['conducibilita']).replace('.', ',')} W/mK (il portale ne tiene 2 decimali), marca {iso['marca']}, modello {iso['modello']}, U {number(iso['trasmittanza'])} W/m²K"
                  for iso in (part.get("isolanti") or [] if key != "solaio" else [])]
    return [("Isolamento", lines), ("Date e costi dell'isolamento", _works_lines(inv, inv["costo_totale"]))]


def _hybrid_summary(case, heaters):
    hyb = case["ibrido"]
    units = []
    for g in hyb["generatori"]:
        more = (f", {g['denominazione']}" if g["tipologia"] == "Aria/aria" else "") + (f", GWP {number(g['gwp'])}" if needs_gwp(g) else "")
        more += "".join(f", {label} {g[k]}" for k, label in (("inverter", "inverter"), ("prequalificato", "nel Catalogo"), ("sistema_composto", "sistema composto"),
                                                           ("codice_esterna", "unità esterna"), ("codice_interna", "unità interna")) if g.get(k))
        units.append(f"pompa di calore: marca {g['marca']}, modello {g['modello']}, {g['tipologia']}, {number(g['potenza_kw'])} kW, "
                     f"SCOP {number(g['scop'])}, efficienza {number(g['efficienza_stagionale'])} %{more}; "
                     f"caldaia: {g['caldaia'].lower()}, {number(g['caldaia_kw'])} kW, rendimento {number(g['rendimento'])} %, matricola {g['matricola']}")
    which = {HYBRID_SYSTEMS[1]: f"; la pompa di calore assolve le funzioni del generatore sostituito: {hyb.get('funzioni')}",
             HYBRID_SYSTEMS[2]: f"; vincoli architettonici: {hyb.get('vincoli')}"}.get(hyb["sistema"], "")
    page = [f"{hyb['sistema']}{which}",
            f"emissione {hyb['emissione']}, fluido a {number(hyb['temperatura'])} °C" + (f", regolazione: {hyb['regolazione']}" if Decimal(str(hyb["temperatura"])) > 45 else "")
            + (f", contabilizzazione: {hyb['contabilizzazione']}" if hyb.get("contabilizzazione") else ""),
            f"usi specifici: {hyb.get('usi_specifici', 'NO')}" + (f" ({hyb['uso_energia']}, {hyb['quota_altri_usi']} % ad altri usi)" if hyb.get("usi_specifici") == "SI" else "")]
    return [("Sistemi ibridi", page + units), ("Date e costi" + (" dei sistemi ibridi" if heaters else ""), _works_lines(hyb, hyb["costo_totale"]))]


def _replaced_lines(case):
    """The heating generators replaced, in section 1's order: each unit of a page that opens from their rows goes to one."""
    return [f"{g['tipologia']}, {g['alimentazione']}, {number(g['potenza_utile_kw'])} kW utili" for g in case["impianto_esistente"]["generatori"]
            if g.get("oggetto_di_intervento") == "SI" and not is_water_heater(g)]


def _district_replaces(case):
    g = next(g for g in case["impianto_esistente"]["generatori"] if g.get("oggetto_di_intervento") == "SI" and not is_water_heater(g))
    return f"{g['tipologia']}, {g['alimentazione']}, {number(g['potenza_utile_kw'])} kW utili"


# --- After: the closing message ---------------------------------------------------------------------------------------
def attachments(case, incentive=None):
    """What to have ready for Allegati (RA §6.1, §9.9.4, §9.13.4). Thresholds on the heat pumps' power."""
    out = _common_attachments(case)
    if has_heat_pumps(case):
        out += _heat_pump_attachments(case, incentive)
    if has_water_heaters(case):
        out.append("un unico PDF di foto dello scaldacqua: vecchio e nuovo, in dettaglio e d'insieme, e la targa del nuovo")
        off_list = [g for g in case["scaldacqua"]["generatori"] if g.get("prequalificato") != "SI"]
        if any(Decimal(str(g["potenza_kw"])) > 35 for g in off_list):
            out.append("l'asseverazione dello scaldacqua (oltre 35 kW)")
        if off_list and water_incentive(case["scaldacqua"]["generatori"]) > MAKER_CERTIFICATE_OVER:
            out.append("la certificazione del produttore degli scaldacqua (incentivo oltre 3.500 euro)")
    if has_hybrids(case):
        out += _hybrid_attachments(case)
    if has_biomass(case):
        out += _biomass_attachments(case)
    if has_solar(case):
        out += _solar_attachments(case)
    if has_relamping(case):
        out += _relamping_attachments(case)
    if has_bacs(case):  # RA §9.6.4
        out += ["l'asseverazione del tecnico per la building automation",
                "la relazione di progetto firmata: configurazione prima e dopo, i servizi controllati in classe B con schemi e dispositivi, le schede di controllo "
                "secondo la guida CEI 205-18",
                "un unico PDF di foto: impianto d'insieme prima e dopo, dettaglio dei dispositivi",
                "da conservare, non da caricare: schede tecniche dei componenti e delle funzioni di controllo, titolo autorizzativo se serve, libretto di manutenzione"]
    if has_nzeb(case):  # RA §9.4.4: the one Titolo II intervention whose audit, APE and permit are uploaded
        out += ["l'asseverazione del tecnico per l'nZEB",
                "la relazione di progetto firmata: struttura originaria (riferimenti catastali con planimetria e visura), impianti e consumi prima; eventuali "
                "variazioni catastali; soluzioni scelte e verifiche nZEB (D.M. 26-6-2015 §3.4, D.Lgs. 199/21 art. 26); stratigrafie, ponti termici, elaborati grafici, "
                "schemi d'impianto",
                "un unico PDF di foto per tipo di intervento: prima, durante e dopo; le targhe degli impianti a fonte rinnovabile",
                "la diagnosi energetica prima dei lavori, con il progetto, firmata e timbrata",
                "l'APE dopo i lavori con la classificazione nZEB",
                "il titolo autorizzativo, se serve",
                "da conservare, non da caricare: le schede tecniche degli isolanti e dei sistemi che rendono l'edificio nZEB"]
        if _number(_get(case, "nzeb.volume_post_m3")) and _number(_get(case, "edificio.volume_netto_m3")) \
                and _number(_get(case, "nzeb.volume_post_m3")) > _number(_get(case, "edificio.volume_netto_m3")):
            out.append("la tabella di superfici e volumi netti e lordi prima e dopo, con le piante e i prospetti (il volume aumenta)")
    if has_envelope_works(case):  # RA §9.1.4: the audit and the APE are compulsory, but kept
        out += ["l'asseverazione del tecnico per l'isolamento",
                "la relazione tecnica di progetto firmata e timbrata: superfici prima e dopo, ponti termici prima e dopo, stratigrafie (materiali, spessori, "
                "trasmittanze) prima e dopo, elaborati grafici delle superfici",
                "un unico PDF di foto: insieme prima; struttura prima, con un metro; isolante in posa prima dell'intonaco; pannello con un metro; insieme durante "
                "e dopo i lavori; dettaglio dopo, con un metro",
                "da conservare, non da caricare: la diagnosi energetica prima dei lavori e l'APE dopo (obbligatori), le schede tecniche degli isolanti, "
                "il titolo autorizzativo se serve"]
    if has_windows(case):  # RA §9.2.4
        out += ["l'asseverazione del tecnico per i serramenti",
                "la relazione tecnica illustrativa del progettista: trasmittanze e superfici prima e dopo",
                "un unico PDF di foto: facciate prima, durante e dopo i lavori, e le valvole termostatiche o la termoregolazione (segna i serramenti "
                "sostituiti se la facciata non è tutta rifatta)",
                "da conservare, non da caricare: le schede tecniche di ciascun serramento (trasmittanza) e delle valvole, il titolo autorizzativo se serve"]
    if has_shading(case):  # RA §9.3.4
        out += ["l'asseverazione del tecnico per le schermature",
                "la relazione di progetto firmata: descrizione, serramento di riferimento prima, prestazione della schermatura dopo, elaborati grafici e "
                "una tabella per facciata con orientamento, sistemi, superfici e prestazioni",
                "un unico PDF di foto: facciate prima, durante e dopo; dettagli dei sistemi e dei meccanismi automatici; almeno 3 foto dei serramenti sostituiti",
                "la certificazione del produttore: classe 3 o superiore (o gtot per i filtri), con la trasmittanza del vetro di riferimento",
                "da conservare, non da caricare: le schede tecniche delle schermature e dei meccanismi, il titolo autorizzativo se serve"]
    eu = [_get(case, f"{k}.prodotto_ue") for k, on in (("relamping", has_relamping(case)), ("bacs", has_bacs(case)), ("nzeb", has_nzeb(case)),
                                                      ("serramenti.nuovo", has_windows(case)), ("schermature.nuova", has_shading(case))) if on]
    eu += [_get(case, f"involucro.{k}.prodotto_ue") for k, _ in envelope_kinds(case)] if has_envelope_works(case) else []
    if "SI" in eu:  # RA §4.2
        out.append("la prova che i componenti sono prodotti nell'Unione Europea (certificato di origine non preferenziale della Camera di Commercio, o IVO/BOI, "
                   "con l'ISO 9001 del produttore; per un prodotto italiano, fino al 31-12-2026, la DSAN del produttore, Allegato B)")
    if has_chargers(case):  # RA §9.7.4
        col = case["colonnine"]
        out.append("l'asseverazione del tecnico per le colonnine" + ("" if all(g.get("prequalificato") == "SI" for g in col["colonnine"])
                                                                     else ", con la certificazione del produttore sui requisiti minimi"))
        out += ["la visura catastale dell'edificio (e, per una pertinenza o un parcheggio adiacente, la prova che appartiene all'edificio e lo serve)",
                "un unico PDF di foto: il sito prima e dopo, l'infrastruttura, i punti di ricarica con le loro targhe, e la pompa di calore abbinata"]
        if col.get("destinazione_pubblica") == "SI":
            out.append("la registrazione della colonnina sulla Piattaforma Unica Nazionale (PUN, D.M. 106/2023): è pubblica")
        out.append("da conservare, non da caricare: dichiarazione di conformità D.M. 37/08 con marca e modello, schede tecniche, documenti di connessione del "
                   "gestore di rete, titolo autorizzativo se serve")
    if has_pv(case):  # RA §9.8.4
        big = pv_kw(case["fotovoltaico"]) > 20
        out += ["l'asseverazione del tecnico per il fotovoltaico e la certificazione del produttore sui requisiti minimi",
                "il modello unico inviato per la connessione, o il preventivo del gestore di rete accettato",
                "la relazione di calcolo del fabbisogno elettrico e del suo equivalente termico, con bollette e fatture di un anno solare intero",
                "il report PVGIS in PDF (tutte le pagine) per il sito e la potenza di picco",
                "le bollette elettriche di un anno solare intero, intestate al Soggetto Ammesso (e le fatture dei combustibili, se ci sono consumi termici)",
                "l'elenco dei numeri di serie di moduli e inverter",
                "un unico PDF di foto: dettaglio e targa dei moduli, accumulo, campo durante e dopo i lavori, e la pompa di calore abbinata"]
        if big:
            out.append("la relazione di progetto firmata con lo schema unifilare as-built (oltre 20 kW)")
        if any(m.get("registro") != "NO" for m in case["fotovoltaico"]["moduli"]):
            out.append("la prova dell'iscrizione dei moduli al registro dell'art. 12 D.L. 181/2023")
        out.append("da conservare, non da caricare: verbali di attivazione e dei contatori, schede tecniche, libretto, garanzie, certificato di collaudo, "
                   + ("licenza di officina elettrica o codice ditta" if big else "relazione di progetto con gli schemi e regolamento di esercizio")
                   + ", titolo autorizzativo se serve")
    if has_microcog(case):  # RA §9.15.4; what is kept comes from p. 136
        functional = _get(case, "microcogenerazione.sostituzione_funzionale") == "SI"
        out += ["l'asseverazione del tecnico per la microcogenerazione, con la stima dell'energia dai carichi termici ed elettrici e il PES (di ciascuna unità)",
                "la certificazione del produttore (prestazioni, requisiti, nessuna dissipazione del calore né funzionamento modulante)",
                "la scheda tecnica del microcogeneratore"]
        if functional:
            out.append("la relazione tecnica di progetto con gli schemi: il generatore vecchio resta di riserva e serve le stesse utenze")
        out += ["un unico PDF di foto: targhe, generatori vecchi e nuovi, centrale termica prima e dopo, valvole termostatiche",
                "da conservare, non da caricare: libretto, dichiarazione di conformità (D.M. 37/08), modello unico per la microcogenerazione, titolo autorizzativo, "
                "schemi termico ed elettrico completi, eventuale licenza di officina elettrica, codice CENSIMP e registro regionale dove ci sono"
                + ("" if functional else ", certificato di smaltimento del vecchio generatore")]
    if has_district_heating(case):  # RA §9.14.4; the certificate of connection and of disposal are kept, not uploaded
        out += ["l'asseverazione del tecnico per l'allaccio al teleriscaldamento",
                "un unico PDF di foto: targhe dei generatori vecchi e degli scambiatori nuovi, generatori vecchi, sottostazione d'utenza, centrale termica prima e dopo",
                "il contratto di allaccio firmato con il gestore della rete",
                "da conservare, non da caricare: il certificato di allaccio e quello di smaltimento del vecchio generatore"]
    return out


def _envelope_lines(case):
    """Section 1's envelope records, one line each."""
    env, out = case["involucro_esistente"], []
    opaque, windows = needs_envelope(case)
    what = lambda r, k="tipologia": r["altro"] if r.get(k) == "Altro" else r[k]  # noqa: E731
    layer = lambda r: f"{number(r['spessore_cm'])} cm, {number(r['superficie_m2'])} m², U {number(r['trasmittanza'])} W/m²K"  # noqa: E731
    done = lambda r: "oggetto di intervento" if r["oggetto_di_intervento"] == "SI" else "resta"  # noqa: E731
    if opaque:
        out.append(f"più tipologie costruttive nella copertura: {env['piu_tipologie_copertura']}")
        for i, r in enumerate(env["coperture"], 1):
            out.append(f"copertura {i} ({done(r)}): {what(r)}; " + "; ".join(layer(d) for d in r["dettagli"]))
        out += [f"solaio {i} ({done(r)}): {r['tipologia_solaio']}, {what(r, 'tipo')}, {layer(r)}" for i, r in enumerate(env["solai"], 1)]
        out += [f"parete {i} ({done(r)}): {r['orientamento']}, {what(r)}, verso {r['separazione'].lower()}, {layer(r)}" for i, r in enumerate(env["pareti"], 1)]
    if windows:
        out += [f"chiusure {i} ({done(r)}{', ' + r['intervento'].lower() if r['oggetto_di_intervento'] == 'SI' else ''}): {number(r['numero'])} da "
                f"{number(r['larghezza_cm'])} × {number(r['altezza_cm'])} cm, telaio {what(r, 'telaio').lower()}, {r['vetro'].lower()}, U {number(r['trasmittanza'])} W/m²K"
                for i, r in enumerate(env["chiusure"], 1)]
    return out


def _relamping_attachments(case):
    """RA §9.5.4: the lighting calculations only for the indoor part, the proof of the outdoor areas only for them."""
    indoor, outdoor = relamping_sides(case["relamping"])
    out = ["l'asseverazione del tecnico per l'illuminazione",
           "la relazione di progetto firmata: zone e superfici con le planimetrie, l'impianto con lo schema elettrico, i corpi illuminanti prima e dopo (numero, "
           "marca, modello, flusso, resa cromatica, efficienza, potenza)" + (", i calcoli illuminotecnici per zona (UNI EN 12464-1)" if indoor else ""),
           "la tabella riassuntiva dei corpi illuminanti sostituiti e installati, per locale" + (" o area esterna" if outdoor else ""),
           "un unico PDF di foto: d'insieme e di dettaglio prima e dopo (con i dati di targa), lavori in corso",
           "le schede tecniche dei componenti, prima e dopo"]
    if outdoor:
        out.append("i documenti che provano che l'area esterna è pertinenza dell'edificio")
    out.append("da conservare, non da caricare: titolo autorizzativo se serve, progetto illuminotecnico se c'è, verifiche illuminotecniche prima e dopo con la "
               "tabella riassuntiva, certificato di collaudo dell'impianto e certificato illuminotecnico")
    return out


def _solar_attachments(case):
    """RA §9.12.4: by the gross area; no 3.500 euro threshold for the maker's certificate here."""
    units, sun = case["solare"]["collettori"], case["solare"]
    area = sum(solar_area(g) for g in units)
    out = []
    if area > 50:
        out.append("l'asseverazione (oltre 50 m²), con la certificazione del produttore, il Solar Keymark e il suo Summary Report")
    elif not all(g.get("prequalificato") == "SI" for g in units):
        out.append("la certificazione del produttore con il Solar Keymark valido e il suo Summary Report (rese dei collettori)")
    if area >= 50:
        out.append("la relazione tecnica di progetto con gli schemi (da 50 m²)")
    if "SI" in (sun.get("usi_processo"), sun.get("rete")) and any(_number(g.get("accumulo_l")) == 0 for g in units):
        out.append("la relazione tecnica che giustifica l'assenza di accumulo")
    out.append("un unico PDF di almeno 6 foto: dettaglio del pannello, targa del collettore o del sistema, dettaglio dell'accumulo, campo in costruzione, "
               "campo finito, valvole termostatiche se richieste")
    out.append("da conservare, non da caricare: schede tecniche (se non nel Catalogo), garanzie di collettori e accumuli (almeno 5 anni) e accessori (2 anni)"
               + (", relazione di progetto (da 12 m²)" if 12 <= area < 50 else ""))
    return out


def _hybrid_attachments(case):
    """RA §9.10.4: a factory made one goes by its boiler's power (the condensing group), a bivalent one always needs the asseverazione; then what
    is kept."""
    hyb = case["ibrido"]
    units, factory = hyb["generatori"], hyb["sistema"] == HYBRID_SYSTEMS[0]
    catalogo = all(g.get("prequalificato") == "SI" for g in units)
    est = hybrids_incentive(case) if _estimable(case) else None
    over = "" if est is None and catalogo else ", se l'incentivo supera 3.500 euro" if est is None else " (incentivo oltre 3.500 euro)"
    maker = not catalogo and (est is None or est > MAKER_CERTIFICATE_OVER)
    out = []
    if not factory or any(Decimal(str(g["caldaia_kw"])) > 35 for g in units):
        why = "un sistema bivalente la richiede sempre" if not factory else "caldaia oltre 35 kW"
        out.append(f"l'asseverazione ({why})" + (f", e la certificazione del produttore{over}" if maker else ""))
    elif maker:
        out.append(f"la certificazione del produttore{over}")
    if max(_kw(g) for g in units) >= 100:
        out.append("la relazione tecnica di progetto con gli schemi funzionali (da 100 kW)")
    photos = ["targhe dei generatori vecchi e nuovi (ogni unità)", "generatori vecchi e nuovi", "centrale termica prima e dopo"]
    if not factory:
        photos.append("i dispositivi di regolazione o interfaccia tra pompa di calore e caldaia")
    out.append("un unico PDF di almeno 7 foto: " + ", ".join(photos + ["valvole termostatiche o regolazione modulante"]))
    out.append("da conservare, non da caricare: scheda tecnica e certificazione del produttore (se non nel Catalogo), certificato di smaltimento del vecchio "
               "generatore, dichiarazione di conformità e libretto" + (", la dichiarazione di compatibilità della pompa di calore con la caldaia" if not factory else "")
               + (", relazione di progetto (da 35 kW)" if 35 <= max(_kw(g) for g in units) < 100 else ""))
    return out


def _biomass_attachments(case):
    """RA §9.11.4: what goes up and, last, what is kept. Thresholds on each unit's power."""
    units = case["biomassa"]["generatori"]
    kws = [Decimal(str(g["potenza_kw"])) for g in units]
    est = biomass_incentive(case)
    catalogo = all(g.get("prequalificato") == "SI" for g in units)
    out = []
    if any(k <= 500 for k in kws):
        out.append("la certificazione ambientale del generatore a biomassa (DM 186/2017)")
    if max(kws) > 35:
        out.append("l'asseverazione (oltre 35 kW), e la certificazione del produttore con le emissioni se l'incentivo supera 3.500 euro")
    elif not catalogo and (est is None or est > MAKER_CERTIFICATE_OVER):
        out.append("la certificazione del produttore con le emissioni" + (", se l'incentivo supera 3.500 euro" if est is None else " (incentivo oltre 3.500 euro)"))
    if max(kws) >= 100:
        out.append("la relazione tecnica di progetto con gli schemi funzionali (da 100 kW)")
    photos = ["targhe e generatori vecchi e nuovi", "centrale termica prima e dopo", "valvole termostatiche"]
    if any(g["tipologia"] == "Caldaia" for g in units):
        photos.append("l'accumulo termico")
    if any(g.get("tipologia") == OPEN_FIREPLACE for g in case["impianto_esistente"]["generatori"] if g.get("oggetto_di_intervento") == "SI"):
        photos.append("la canna fumaria del camino aperto chiusa per sempre (o la tua dichiarazione della sua potenza, se non ha targa)")
    out.append("un unico PDF di foto: " + ", ".join(photos))
    out.append("da conservare, non da caricare: fatture del combustibile (per il pellet con classe e certificazione), manutenzione almeno ogni 2 anni di "
               "generatore e canna fumaria, certificato di smaltimento del vecchio generatore")
    return out


def _common_attachments(case):
    out = ["la richiesta generata dal portale, firmata, con il documento d'identità",
           "fatture e prove di pagamento (stesso totale del costo dichiarato, causale con «D.M. 7 agosto 2025»)"]
    if case.get("tipo_operatore", "Soggetto Delegato") == "Soggetto Delegato":
        out.append("la delega (Modello 5) firmata, con i documenti d'identità di chi delega e di chi è delegato")
    if case.get("edificio_terziario"):
        out.append("la visura catastale (edificio terziario)")
    return out


def _heat_pump_attachments(case, incentive):
    pdc = case["pdc"]
    powers = [Decimal(str(g["potenza_kw"])) for g in pdc["generatori"]]
    catalogo = all(g.get("prequalificato") == "SI" for g in pdc["generatori"])
    out = ["un unico PDF di foto: targhe e generatori vecchi e nuovi, centrale termica prima e dopo, valvole o regolazione"]
    if max(powers) > 35 and not catalogo:
        out.append("l'asseverazione (oltre 35 kW), e la certificazione del produttore se l'incentivo supera 3.500 euro")
    elif not catalogo and (incentive is None or incentive > MAKER_CERTIFICATE_OVER):
        out.append("la certificazione del produttore" + (", se l'incentivo supera 3.500 euro" if incentive is None else " (incentivo oltre 3.500 euro)"))
    if max(powers) >= 100:
        out.append("la relazione tecnica di progetto con gli schemi funzionali (da 100 kW)")
    out.append("se la pompa di calore fa anche acqua calda sanitaria, processo o piscine: la relazione di progetto che mostra il riscaldamento prevalente")
    if any("pompa di calore" in str(g.get("tipologia", "")).lower() for g in case["impianto_esistente"]["generatori"] if g.get("oggetto_di_intervento") == "SI"):
        out.append("la targa o i documenti che mostrano la potenza in riscaldamento della vecchia pompa di calore")
    return out


# A stop's own reason is English, for the code; the professional reads these. First match wins.
STOPS_IT = (
    # Seen live on D (2026-12-05): a hand-off typed in another window, and relamping's area over the building's (the page's own words, no "Attenzione").
    (r"still empty after the hand-off", "Un campo che tocca a te è ancora vuoto in questa pagina (forse l'hai scritto in un'altra finestra): scrivilo qui, "
     "poi riprendiamo. Non ho premuto «Avanti»."),
    (r"maggiore della Superficie utile calpestabile", "La superficie dell'intervento di illuminazione supera la superficie utile dell'edificio: il portale non va "
     "avanti. Correggi la superficie interna e riprendiamo."),
    (r"did not show \(slow.*close it", "La finestra non ha mostrato il modulo che conosco (può essere lenta, o cambiata): non l'ho salvata, chiudila con la X. "
     "Quello che era già salvato resta; i campi della pagina non sono ancora salvati. Riprova; se succede ancora, va riguardata."),
    (r"did not show \(slow.*not (saved|created|opened)", "La pagina non mostra più il modulo che conosco (può essere lenta, o cambiata): questo passaggio non l'ho salvato ora; "
     "quello che era già salvato resta. Riprova; se succede ancora, va riguardata."),
    (r"did not show \(slow", "La pagina non ha mostrato il modulo che conosco (può essere lenta, o cambiata): non ho scritto nulla qui. Riprova; se succede ancora, va riguardata."),
    (r"form changed since it was mapped.*close it", "Il portale ha cambiato questa finestra da quando l'ho imparata: non l'ho salvata, chiudila con la X. I campi della pagina "
     "sono scritti ma non salvati; le righe salvate prima restano. Va riguardata prima di compilare."),
    (r"form changed since it was mapped.*not (saved|created|opened)", "Il portale ha cambiato questo modulo da quando l'ho imparato: i campi possono essere scritti a schermo, ma questo passaggio "
     "non l'ho salvato ora; quello che era già salvato (anche le finestre di questo passaggio) resta. Va riguardato prima di compilare."),
    (r"plan does not say which forms", "La compilazione va preparata di nuovo: è di una versione precedente dello strumento."),
    (r"form changed since it was mapped", "Il portale ha cambiato questo modulo da quando l'ho imparato: non ho scritto nulla qui. Va riguardato prima di compilare."),
    (r"while creating the request|may have created the request|had already passed it", "Non so se il GSE ha creato la richiesta: guarda in «Visualizza Richieste» se c'è già, prima di crearla di nuovo."),
    (r"already has a building", "Il portale dice che un edificio con lo stesso foglio e la stessa particella c'è già (può essere un altro subalterno): non ha ancora salvato nulla. "
     "Se è un edificio già tuo, torna «Indietro» e usa quello; se è un'altra unità, premi «Avanti» tu."),
    (r"check Edifici", "Non so se il GSE ha salvato l'edificio: guarda in «Edifici» se c'è già, prima di rifarlo."),
    (r"after the 'Avanti' that creates", "La pagina si è ricaricata mentre creava la richiesta: guarda in «Visualizza Richieste» se c'è già, prima di crearla di nuovo."),
    (r"after the 'Avanti' that saves the building", "La pagina si è ricaricata mentre salvava l'edificio: guarda in «Edifici» se c'è già."),
    (r"did not confirm creating|filled, not saved", "Non hai confermato: non ho salvato nulla in questo passaggio."),
    (r"sign in", "Dopo il ricaricamento la pagina non mostra il modulo: se te lo chiede accedi di nuovo, riapri la bozza e scrivimi «fatto»."),
    (r"rows already on the page are not confirmed", "Ci sono righe già salvate che non corrispondono al lavoro: correggile o cancellale tu sul portale."),
    (r"can't tell whether", "Non si vede se una riga è già salvata: controlla la tabella."),
    (r"changed after it was filled|does not show the case value|made-up number", "Un campo non mostra più il valore del lavoro: controllalo a schermo."),
    (r"no field|no page button|no dialog button|did not open|dialog is still open", "La pagina non è come me l'aspettavo: manca un campo, un pulsante o una finestra."),
    (r"did not change|is the person's", "C'è una casella che devi spuntare tu."),
    (r"did not fill", "Il portale non ha preso il comune: va scelto di nuovo dall'elenco."),
    (r"not on the building form|does not cover", "Il portale è su una pagina che non conosco: aprimi tu il passaggio giusto."),
    (r"old generators, the case has more", "Sul portale ci sono meno generatori esistenti di quelli del lavoro: controlla la tabella."),
    (r"still showing after 'Avanti'", "Il portale non ha salvato l'edificio: leggi il messaggio a schermo."),
    (r"not back on Edifici", "Non so se il GSE ha salvato l'edificio: guarda in «Edifici» se c'è già, prima di rifarlo."),
    (r"not pressing|not opening", "Il portale è passato a un altro passaggio: non ho premuto nulla."),
    (r"another Soggetto Responsabile", "L'edificio risulta creato per un altro Soggetto Responsabile: passa da «Cambia Operatore»."),
    (r"exact matches", "Il portale non propone il comune (o la regione, o la provincia) esatto: va scelto a mano."),
    (r"computed .* differently", "Un totale calcolato dal portale non torna con il caso: controlla le righe e i costi."),
    (r"already holds another answer", "Sul portale c'è già un'altra risposta a questa domanda: se la cambiassi, il portale terrebbe salvate anche le risposte "
     "di prima. Non l'ho cambiata: decidi tu se correggerla a mano o rifare la bozza."),
    (r"locked with a different value", "Un campo già salvato ha un valore diverso dal caso, e il portale non lo lascia cambiare."),
    (r"not open on the case's old generator", "La finestra si è aperta su un generatore esistente che non è quello del lavoro: non ho salvato. Chiudila con la X e controlla i generatori esistenti."),
    (r"Intervento PDC per ACS: .*(?:does not name|per old generator)", "Uno scaldacqua risulta collegato a quello sbagliato: controlla la tabella."),
    (r"does not name|per old generator", "Una pompa di calore risulta collegata al generatore sbagliato: controlla la tabella."),
    (r"error step|went to", "Il portale ha mostrato un errore: leggi il messaggio a schermo."),
    (r"did not move on|did not save", "Il portale non ha salvato il passaggio: leggi il messaggio a schermo."),
    (r"stopped by the person", "Ti sei fermato tu."),
)
STOP_OTHER = "La compilazione si è fermata: guarda il passaggio aperto sul portale."
STEP_AT = re.compile(r"^stopped: ([^:]+):")


def _headlines(case):
    """(part, one line) for each intervention: what it is, how big, its cost and its end; the closing's and the summary's."""
    look = []
    if has_heat_pumps(case):
        pdc = case["pdc"]
        look += [("pdc", f"pompa di calore: {len(pdc['generatori'])} in sostituzione, {number(sum(Decimal(str(g['potenza_kw'])) for g in pdc['generatori']))} kW in totale, "
                         f"costo {euro(pdc['costo_totale'])}, fine lavori {pdc['fine_lavori']}")]
    if has_water_heaters(case):
        water = case["scaldacqua"]
        look += [("scaldacqua", f"scaldacqua: {len(water['generatori'])} in sostituzione, costo {euro(water['costo_totale'])}, fine lavori {water['fine_lavori']}")]
    if has_hybrids(case):
        hyb = case["ibrido"]
        look += [("ibrido", f"sistemi ibridi: {len(hyb['generatori'])} in sostituzione ({hyb['sistema']}), {number(hybrid_kw(case))} kW di pompa di calore, "
                 f"costo {euro(hyb['costo_totale'])}, fine lavori {hyb['fine_lavori']}")]
    if has_biomass(case):
        b_page = case["biomassa"]
        look += [("biomassa", f"biomassa: {len(b_page['generatori'])} in sostituzione, {number(biomass_kw(case))} kW in totale, costo {euro(b_page['costo_totale'])}, fine lavori {b_page['fine_lavori']}")]
    if has_solar(case):
        s_page = case["solare"]
        look += [("solare", f"solare termico: {number(sum(solar_area(g) for g in s_page['collettori']))} m² lordi, costo {euro(s_page['costo_totale'])}, fine lavori {s_page['fine_lavori']}")]
    if has_district_heating(case):
        tele = case["teleriscaldamento"]
        look += [("teleriscaldamento", f"teleriscaldamento: sottostazione di {number(tele['potenza_kw'])} kW, costo {euro(tele['costo_totale'])}, fine lavori {tele['fine_lavori']}")]
    if has_relamping(case):
        rel = case["relamping"]
        look += [("relamping", f"illuminazione: {rel['tipologia']}, {rel['uso']}, {number(rel['potenza_kw'])} kW, costo {euro(rel['costo_totale'])}, fine lavori {rel['fine_lavori']}; "
                 "i requisiti delle lampade che hai scritto tu")]
    if has_chargers(case):
        col = case["colonnine"]
        look += [("colonnine", f"colonnine: {len(col['colonnine'])}, costo {euro(col['costo_totale'])}, fine lavori {col['fine_lavori']}; le tre dichiarazioni spuntate da te")]
    if has_pv(case):
        pv = case["fotovoltaico"]
        look += [("fotovoltaico", f"fotovoltaico: {number(pv_kw(pv))} kW, costo {euro(pv_cost(pv))}, fine lavori {pv['fine_lavori']}")]
    if has_envelope_works(case):
        inv = case["involucro"]
        look += [("involucro", f"isolamento: {', '.join(k for k, _ in envelope_kinds(case))}, costo {euro(inv['costo_totale'])}, fine lavori {inv['fine_lavori']}")]
    if has_windows(case):
        ser = case["serramenti"]
        look += [("serramenti", f"serramenti: {number(ser['nuovo']['numero'])}, costo {euro(ser['costo_totale'])}, fine lavori {ser['fine_lavori']}")]
    if has_shading(case):
        sh = case["schermature"]
        look += [("schermature", f"schermature: {number(sh['nuova']['estensione_m2'])} m², costo {euro(sh['costo_totale'])}, fine lavori {sh['fine_lavori']}")]
    if has_microcog(case):
        mc = case["microcogenerazione"]
        look += [("microcogenerazione", f"microcogenerazione: {number(sum(Decimal(str(g['potenza_kwe'])) for g in mc['generatori']))} kWe, costo {euro(mc['costo_totale'])}, fine lavori {mc['fine_lavori']}")]
    if has_bacs(case):
        auto = case["bacs"]
        look += [("bacs", f"building automation: {auto['sistemi']}, costo {euro(auto['costo_totale'])}, fine lavori {auto['fine_lavori']}")]
    if has_nzeb(case):
        nz = case["nzeb"]
        look += [("nzeb", f"edificio a energia quasi zero (nZEB): costo {euro(nz['costo_totale'])}, fine lavori {nz['fine_lavori']}")]
    return look


def closing(case, status, today=None):
    """After a run, from CT3.runner.status(): what is done, what to check, what is left to the person."""
    need, why, done = status.get("need") or {}, status.get("why") or "", status.get("done") or []
    at_bank = (need.get("kind") == "handoff" and need.get("label") in ("IBAN", "IBAN estero?")) or re.search(r"bank hand-off", why)
    at_declarations = why.startswith("stopped on Dichiarazioni")
    if why == "building saved":
        return "L'edificio è salvato sul GSE. La richiesta non è ancora iniziata."
    if re.match(r"stopped on (Requisiti|Avviso Generazione|Generazione DSAN|Allegati|Riepilogo)", why):
        return "La bozza è già oltre le dichiarazioni: da qui è tutto tuo. Io non ho premuto né inviato nulla."
    if not (at_bank or at_declarations):
        if status.get("state") != "stopped" and need.get("kind") != "created":
            return "La compilazione è ancora in corso."
        step = STEP_AT.match(why)
        text = next((t for p, t in STOPS_IT if re.search(p, why)), STOP_OTHER)
        where = f" al passaggio «{step.group(1)}»" if step and step.group(1) in (*STEPS, "Anagrafica Edifici") else ""
        # The first creation step saves nothing; the second one creates the request.
        kept = [s for s in done if s not in REPLAYED_AFTER_CREATION]
        made = status.get("created") or "Dettagli Soggetto" in done
        saved = ("La richiesta esiste già come bozza sul GSE. " if made else "") + (f"Passaggi salvati: {', '.join(kept)}." if kept else
                                                                                   "In questa compilazione non risultano altri passaggi salvati." if made else "Nessun passaggio della richiesta risulta salvato.")
        if need.get("kind") == "created":
            return f"La richiesta è stata creata: controlla in «Visualizza Richieste» che sia sull'edificio giusto, poi scrivimi «fatto». {saved} Non ho inviato nulla."
        return f"La bozza non è finita: mi sono fermato{where}.\n{text}\n{saved} Non ho inviato nulla."
    est = estimate(case) if case.get("zona_climatica") or not has_heat_pumps(case) else None
    look = [x for _, x in _headlines(case)]
    look.append(f"l'incentivo calcolato dal portale (mia stima: circa {euro(est)})" if est is not None else "l'incentivo calcolato dal portale")
    left = []
    if at_bank:
        left.append("in «Dati Amministrativi»: IBAN estero sì o no, IBAN (e SWIFT se estero), poi «Avanti»")
    left += ["leggi e accetta le dichiarazioni", "controlla la Tabella Incentivi",
             "genera la richiesta, firmala e inserisci il «Codice DSAN»", "carica gli allegati", "rileggi il riepilogo e invia"]
    return ("La bozza è compilata" + (" fino ai dati bancari" if at_bank else " fino alle dichiarazioni") + ". Ogni valore che ho scritto è stato riletto; le righe che c'erano già le hai confermate tu. Non è stata inviata.\n\n"
            "Controlla sul portale:\n" + _bullets(look) + "\n\nResta a te:\n" + "\n".join(f"{i}. {x}" for i, x in enumerate(left, 1))
            + "\n\n" + attachments_line(case)
            + f"\n\nInvia entro il {deadline(case):%d-%m-%Y} (90 giorni dalla fine dei lavori).")


def _sections(case):
    """The Regole Applicative's paragraphs on the attachments of this request."""
    return ["§" + n for n in ["6.1"] + [n for n, on in (("9.1.4", has_envelope_works(case)), ("9.2.4", has_windows(case)), ("9.3.4", has_shading(case)), ("9.4.4", has_nzeb(case)),
                                      ("9.5.4", has_relamping(case)), ("9.6.4", has_bacs(case)), ("9.7.4", has_chargers(case)), ("9.8.4", has_pv(case)),
                                      ("9.9.4", has_heat_pumps(case)), ("9.10.4", has_hybrids(case)), ("9.11.4", has_biomass(case)), ("9.12.4", has_solar(case)),
                                      ("9.13.4", has_water_heaters(case)), ("9.14.4", has_district_heating(case)), ("9.15.4", has_microcog(case))) if on]]


def _and(items):
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " e " + items[-1]


PHOTOS = "un unico PDF di foto"
KEEP = "da conservare, non da caricare: "


def attachment_groups(case):
    """(to upload, photos, to keep): attachments() once each, the photos and what is only kept apart."""
    seen = list(dict.fromkeys(attachments(case, _heat_pump_estimate(case))))
    if any(x.startswith("la visura catastale dell'edificio") for x in seen):
        seen = [x for x in seen if x != "la visura catastale (edificio terziario)"]  # (the chargers' says more)
    photos = [x for x in seen if x.startswith(PHOTOS)]
    kept = [x[len(KEEP):] for x in seen if x.startswith(KEEP)]
    return [x for x in seen if x not in photos and not x.startswith(KEEP)], photos, kept


def attachments_line(case):
    upload, photos, kept = attachment_groups(case)
    return (f"Allegati: {len(upload) + len(photos)} da caricare{', più documenti da conservare' if kept else ''} (Regole Applicative {_and(_sections(case))}). "
            "Scrivi «allegati» e te li elenco.")


def attachments_text(case):
    """The list behind «allegati»: what to upload, the photos, what to keep."""
    upload, photos, kept = attachment_groups(case)
    text = f"Allegati da avere pronti (Regole Applicative {_and(_sections(case))}).\n\nDa caricare:\n" + _bullets(upload)
    if photos:
        text += "\n\nFoto, " + ("un unico PDF:" if len(photos) == 1 else "un unico PDF per ciascun intervento:") + "\n" + _bullets(
            x[len(PHOTOS):].lstrip(" :").replace("dello scaldacqua: ", "scaldacqua: ", 1) or x for x in photos)
    if kept:
        text += "\n\nDa conservare, non da caricare:\n" + _bullets(kept)
    return text


def main(argv):
    if argv[1:] == ["modello"]:
        print(json.dumps(template(), ensure_ascii=False, indent=2))
        return 0
    args = [a for a in argv[1:] if not a.startswith("--")]
    flags = dict(a[2:].partition("=")[::2] for a in argv[1:] if a.startswith("--"))
    if not args or args[0] not in ("controllo", "riepilogo", "dettagli", "allegati", "chiusura") or len(args) < (3 if args[0] == "chiusura" else 2):
        print(__doc__)
        return 2
    argv = [argv[0], *args]
    case = load_case(argv[2])
    if argv[1] in ("controllo", "riepilogo", "dettagli", "allegati"):  # the details and the attachments only of a case that is ready
        r = check(case)
        if r["stato"] == "pronta" and argv[1] in ("dettagli", "allegati"):
            r["messaggio"] = r["dettagli"] if argv[1] == "dettagli" else attachments_text(case)
        if r["stato"] == "mancano" and flags.get("modulo") and len(r["domande"]) > FORM_OVER:
            text, keys = form(case)
            Path(flags["modulo"]).write_text(text, encoding="utf-8")
            Path(flags["modulo"]).with_suffix(".chiavi.json").write_text(json.dumps(keys, ensure_ascii=False, indent=1), encoding="utf-8")
            r["messaggio"] = form_message(len(r["domande"]), Path(flags["modulo"]).name) + (
                "\n\nE c'è da correggere:\n" + _bullets(r["da_correggere"]) if r["da_correggere"] else "")
            r["modulo"] = flags["modulo"]
        if "json" in flags:
            print(json.dumps(r, ensure_ascii=False, indent=1))
        else:
            print(r["messaggio"], file=sys.stderr if r["stato"] == "da sistemare" else sys.stdout)
        return {"pronta": 0, "da sistemare": 3}.get(r["stato"], 1)
    print(closing(case, json.loads(Path(argv[3]).read_text(encoding="utf-8"))))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
