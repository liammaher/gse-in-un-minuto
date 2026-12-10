"""Heat pumps (III.A), hybrid systems (III.B), biomass generators (III.C), solar thermal (III.D), heat-pump water heaters (III.E) and the
connection to efficient district heating (III.F), and renewable micro-cogeneration (III.G, `microcogenerazione`) in accesso diretto; EV chargers (II.G, `colonnine`) and photovoltaics (II.H,
`fotovoltaico`) beside heat pumps on a tertiary building, from a case file to the list of actions a filler takes on the Portaltermico:
`pdc`, `ibrido`, `biomassa`, `solare`, `scaldacqua` and `teleriscaldamento` in the case. Solar and a water heater go with any of the others; two of
the four heating ones (heat pumps, hybrids, biomass, district heating) are not prepared in one request (v1). Two Titolo II pages with no dialog,
on a tertiary building, go with any of them or alone: efficient lighting (II.E, `relamping`) and building automation (II.F, `bacs`), with the
existing lighting of section 1 (`impianto_esistente.illuminazione`). The envelope's three, on a tertiary building too: insulation (II.A,
`involucro`: roof with its pitches and insulations, floor, wall), windows (II.B, `serramenti`) and shading on those new windows (II.C,
`schermature`), each from its row in section 1's envelope (`involucro_esistente`); II.A adds the APE & DE step. From the forms' definitions only: never run.

Nothing here opens a browser. `case_problems` says what the portal would refuse before anything is typed; `plan` turns the
case into actions step by step, each one already passed through the guard in `portale.py` (a refused action becomes a
hand-off to the person). `tools/compila.py` runs the plan in the person's own signed-in browser.

Scope (v1): the building already exists (the person presses "Nuova Richiesta" or "Riprendi Richiesta" on it), a private
Soggetto Responsabile ("Altro" or a business), one or more old generators replaced by electric heat pumps, no mandatario,
no ESCo. A water heater replaced by a heat-pump one is in section 1's list too. It stops on Dichiarazioni: the declarations, the DSAN, signing and sending are the person's.
Labels are the ones seen on screen (2026-11-28/29, v.2.10.17); required fields show a leading "*", which the runner adds or
drops as the page has it (the dialogs' dropdowns showed none). Run live once, in the browser pane, on a made-up request
(2026-11-29, night): every step up to Dichiarazioni filled and read back with these labels.
"""
import copy
import json
import re
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

from scelte import CHOICES, canonical
from portale import (ANSWER_ADDS, ANSWERS_KEPT_AFTER_A_CHANGE, COMPONENT_LISTS, HYBRID_BOTH_NAME_LISTS_KW, HYBRID_KIND_QUESTION, HYBRID_METERING_OVER_KW, HYBRID_SYSTEMS, HYBRID_TOTAL_KW, HYBRID_WITH_GAS, HYBRID_WITHOUT_GAS, hybrid_boiler_types, hybrid_denominations,
                     hybrid_heat_pump_types, hybrid_problems, limit_problems, microcog_problems, pv_power_problems, pv_register_problems, solar_problems, window_problems,
                     biomass_fuels, biomass_problems, CF_CHECK_WAIT_S, DIALOG_SAVE_WAIT_S, EXISTING_TOTALS, LISTS_REPLACED_WATER_HEATERS, OLD_ROW_COLUMN, PAGE_WAIT_S,
                     SAVE_WAIT_S, TOTALS_NOT_SHOWN, WATER_HEATER_TYPES,
                     cost_report_problems, date_entry_method, date_problems, delegate_step1_problems, iban_problems, intervention_problems,
                     fits_portal_decimals, may_fill, may_press, may_tick, normalise_iban, portal_decimal, routes_for, swift_problems,
                     water_heater_problems)
from portale import (BUSINESS_ASSIMILABILE, ESCO_CATEGORIES, ESCO_CERTIFICATIONS, ESCO_CONTRACT_TYPES, ON_BEHALF_KINDS, PA_ASSIMILABILE,
                     PRIVATO_ASSIMILABILE, esco_certification_problems, esco_contract_problems, esco_size_problems, has_mandate_question,
                     owner_sectors, spese_options)

ROUTE = "Accesso Diretto"
# Who is prepared (2026-12-09): a Soggetto Privato for itself, as owner or as holder ("Detentore/utilizzatore": the owner's block on Dettagli
# Soggetto), and the kinds that work for the owner (ESCO, energy community, self-consumption, art. 13 b and c), each with the owner's block.
# Not yet: a PA or an ETS as Soggetto Responsabile, and a kind working for the holder (step 1 checks the holder's codice fiscale against the
# Area Clienti, CheckAnagraficaDetentore: never walked). An owner that is a business or an economic ETS needs the Valutazione Preliminare
# first (RA §4.1): refused, as for a private business.
SUBJECTS_PREPARED = ("Soggetto Privato",) + ON_BEHALF_KINDS
HOLDER = "Detentore/utilizzatore dell'immobile"
# The owner's block on Dettagli Soggetto ("Dettagli Proprietario dell'Immobile", CT3StepIdentificazioneSoggetto v10). Its codice fiscale,
# ragione sociale and operatività are required ("*"), so the runner finds them before the Soggetto Responsabile's read-only copies;
# its "Partita IVA" is not, and the SR's own reads "Partita Iva". A private holder's block has no "Operatività".
OWNER_SECTOR_LABEL, OWNER_ASSIMILABILE_LABEL = "Il Proprietario è:", "Il Proprietario è assimilabile a:"
OWNER_ASSIMILABILE = {"Privato": PRIVATO_ASSIMILABILE, "Pubblica Amministrazione": PA_ASSIMILABILE}
ESCO_CERTIFICATE_QUESTION = "La ESCO possiede la certificazione UNI CEI 11352?"
# Scelta Interventi, an ESCo on a residential building (CT3Block1AD v2, "Criteri Ammissibilità ESCO per interventi in ambito residenziale").
ESCO_SIZE_LABELS = {"70 kW": "Il contratto di prestazione energetica o di servizio energia ha ad oggetto interventi di dimensioni superiori a 70 kW?",
                    "20 m2": "Il contratto di prestazione energetica o di servizio energia ha ad oggetto interventi di dimensioni superiori a 20 m2?"}
ESCO_SIZE_KEYS = {"70 kW": "oltre_70kw", "20 m2": "oltre_20m2"}
# Section 3's ESCO step (CT3Block3AD v4), before Dati Amministrativi. Two labels are cut short in the definition: matched by their opening words.
ESCO_STEP = "ESCO"
ESCO_DURATION_LABEL = ("La durata dell’accordo contrattuale, stipulato con il Soggetto Ammesso, rispetta quanto previsto dal Decreto, garantendo il "
                       "mantenimento dei")
ESCO_COST_DETAIL_LABEL = ("L’accordo contrattuale contiene un dettaglio dei costi sostenuti ripartiti per tipologia di spesa ammissibile e, al "
                          "contempo, una specificazione delle")
ESCO_NUMBERS = (("spese_ammissibili", "Totale spese ammissibili"), ("spese_non_ammissibili", "Totale spese non ammissibili"),
                ("servizi_pagati", "Corrispettivo per i servizi erogati pagati dal cliente"),
                ("incentivo_previsto", "Importo Incentivo Conto Termico previsto"), ("utile_previsto", "Utile d’impresa previsto"))
ESCO_REQUIRED = ("categoria", "certificazione", "numero_certificato", "ente_certificatore", "data_rilascio", "data_scadenza", "tipo_contratto",
                 "durata_ok", "mantenimento", "dettaglio_costi", *(k for k, _ in ESCO_NUMBERS))
HEAT_PUMP_BOX = "Pompe di calore"
WATER_HEATER_BOX = "Scaldacqua in PdC"
DISTRICT_BOX, BIOMASS_BOX, SOLAR_BOX = "Allaccio sistemi teleriscaldamento efficiente", "Generatori a biomassa", "Impianti solari termici"
HEAT_PUMP_STEP, WATER_HEATER_STEP, DISTRICT_STEP = "Intervento Pompe di Calore", "Intervento PDC per ACS", "Teleriscaldamento"
BIOMASS_STEP, SOLAR_STEP = "Intervento Biomasse", "Intervento Collettori Solari"
HYBRID_BOX, HYBRID_STEP = "Sistemi ibridi", "Intervento Ibridi"
LIGHTING_BOX, BACS_BOX = "Sistemi di illuminazione", "Tecnologie di building automation"
RELAMPING_STEP, BACS_STEP = "Intervento Relamping", "Intervento BACS"
NZEB_BOX, NZEB_STEP, APE_STEP = "Edifici ad energia quasi zero (NZEB)", "Intervento nZEB", "Intervento APE & DE"
ENVELOPE_STEP = "Anagrafica Involucro Esistente"
MICROCOG_BOX, MICROCOG_STEP = "Microcogenerazione a fonte rinnovabile", "Microcogenerazione"
CHARGER_BOX, CHARGER_STEP = "Colonnine di ricarica di veicoli elettrici", "Intervento Colonnine"
PV_BOX, PV_STEP = "Impianti solari fotovoltaici", "Intervento FTV"
ENVELOPE_WORKS_BOX, ENVELOPE_WORKS_STEP = "Involucro opaco", "Involucri"
WINDOWS_BOX, WINDOWS_STEP = "Chiusure Trasparenti", "Intervento Chiusure Trasparenti"
SHADING_BOX, SHADING_STEP = "Schermature", "Intervento Schermature"
# Scelta Interventi asks it with "Schermature" ticked and "Chiusure Trasparenti" not (CT3Block1AD v2, RequisitiSoddisfatti); NO shows "Le chiusure
# trasparenti non rispettano i requisiti per richiedere una schermatura" (Messaging1). Definition only.
SHADING_ALONE_QUESTION = ("Le chiusure trasparenti dell’edificio oggetto di intervento già soddisfano i requisiti di cui al decreto del Ministro "
                          "dello sviluppo economico 26 giugno 2015?")
HEAT_PUMP_KIND = "Pompe di calore elettriche"  # v1: electric only (a business is locked to it anyway)
HEAT_PUMP_KINDS = ("Pompe di calore elettriche", "Pompe di calore a gas", "Entrambe")  # Scelta Interventi (CT3Block1AD v2)


def is_gas_heat_pump(g):
    return str(g.get("alimentazione")).startswith("PdC a gas")


def heat_pump_kind(pumps):
    """Scelta Interventi's "Tipologia di pompe di calore", from the units: gas ones are refused further on (outside_coverage), but the page is
    answered as the case is, so the count sees the choice."""
    gas = [is_gas_heat_pump(g) for g in pumps if isinstance(g, dict)]
    return HEAT_PUMP_KINDS[2] if any(gas) and not all(gas) else HEAT_PUMP_KINDS[1] if gas and all(gas) else HEAT_PUMP_KIND


def hybrid_kind(units):
    """Scelta Interventi's "Tipologia di caldaia dei sistemi ibridi": without gas only when every unit has a biomass boiler and an electric heat
    pump (refused further on, outside_coverage)."""
    units = [g for g in units if isinstance(g, dict)]
    without = units and all(g.get("caldaia") == HYBRID_BIOMASS_BOILER and not is_gas_heat_pump(g) for g in units)
    return HYBRID_WITHOUT_GAS if without else HYBRID_WITH_GAS
IVA_OPTIONS = ("Soggetti per cui l'IVA rappresenta un costo per l'importo complessivo",
               "Soggetti per cui l'IVA non rappresenta un costo per l'importo complessivo")
PDC_TYPES = ("Aria/aria", "Acqua/aria", "Aria/acqua", "Acqua/acqua", "Aria/acqua a bassa temperatura",
             "Acqua/acqua a bassa temperatura", "Salamoia/aria", "Salamoia/acqua", "Salamoia/acqua a bassa temperatura")
EMISSION_TYPES = ("Ventilconvettori", "Pannelli radianti", "Radiatori", "Aerotermi", "Altro", "Split")
REGULATION_TYPES = ("Valvole termostatiche per singolo corpo scaldante",
                    "Altra regolazione di tipo modulante agente sulla portata del singolo corpo scaldante",
                    "Centraline o altro sistema di termoregolazione per singolo ambiente/locale",
                    "Regolazione automatica a bordo macchina")
# "Denominazione commerciale" of an Aria/aria: the list depends on the power (live, K: 12 kW the first, 12,01 kW the second).
DENOMINATIONS_SMALL, DENOMINATIONS_LARGE = ("Split/Multisplit", "Fixed double duct"), ("VRF/VRV", "Rooftop")
SMALL_AIR_KW = 12
USI_SPECIFICI = CHOICES["pdc.uso_energia"]
BIOMASS_FUELS_BOILER, BIOMASS_FUELS_STOVE = biomass_fuels("Caldaia"), biomass_fuels("Stufa")
WATER_HEATER_CLASSES, WATER_HEATER_KINDS = CHOICES["scaldacqua.generatori.*.classe"], CHOICES["scaldacqua.generatori.*.tipo"]
# What each hot-water choice adds on "Anagrafica Impianto Esistente", all optional on the page (live, K): case key -> label.
ACS_EXTRAS = {
    "Caldaia dedicata": (("acs_anno", "Anno di installazione"), ("acs_potenza_kw", "Potenza termica utile [kW]")),
    "Scaldacqua a gas": (("acs_anno", "Anno di installazione"), ("acs_potenza_kw", "Potenza termica utile [kW]")),
    "Scaldacqua elettrico": (("acs_numero", "Numero di scaldacqua presenti"), ("acs_potenza_elettrica_kw", "Potenza elettrica totale assorbita [kWe]")),
    "Altro": (("acs_altro", "Specificare Altro"),),
}
ACS_KEYS = ("acs_anno", "acs_potenza_kw", "acs_numero", "acs_potenza_elettrica_kw", "acs_altro")
# The steps this plan fills, in the order the portal shows them. "Accesso Diretto" (the menu between sections) and anything
# else not here is the person's to move past (its buttons are not mapped).
STEPS = ("Identificazione Soggetto", "Dettagli Soggetto", "Dati Richiedente", "Dati di contatto", "Scelta Interventi",
         ENVELOPE_STEP, "Anagrafica Impianto Esistente", ENVELOPE_WORKS_STEP, WINDOWS_STEP, SHADING_STEP, NZEB_STEP, RELAMPING_STEP, BACS_STEP, CHARGER_STEP, PV_STEP, HEAT_PUMP_STEP, HYBRID_STEP, BIOMASS_STEP, SOLAR_STEP, WATER_HEATER_STEP, DISTRICT_STEP, MICROCOG_STEP, APE_STEP, ESCO_STEP, "Dati Amministrativi")
STOP_AT = "Dichiarazioni"
OFFICE_QUESTION = "La sede amministrativa coincide con la sede legale?"


@dataclass
class Action:
    """One thing to do on a step. kind: pick | type | keys (real keystrokes) | place (real typing, then the exact suggestion)
    | date | tick | dialog | press | check | expect (a value the page computes, compared, never typed) | filled (a field the
    page fills itself) | rows (each new heat pump's row follows its old generator) | wait | handoff. `value` is never logged; `label` is what the page shows (without the leading "*")."""
    kind: str
    label: str = ""
    value: object = None
    method: str = ""  # date: "type" or "calendar"; dialog: how it opens ("button", "menu", "nth" row, or "item": the `value`-th row whose menu offers it)
    save: str = ""  # dialog: its save button
    actions: list = field(default_factory=list)  # dialog: what to do inside it
    wait_s: float = 0
    reason: str = ""  # handoff: what the person does and why
    bank: bool = False  # filled from the person's own bank data (may_fill bank_ok)
    creates: bool = False  # press: this "Avanti" creates the request on GSE: the person confirms first
    num: bool = False  # a number field: read back as a number, whatever its format (everything else is compared as text)
    optional: bool = False  # skip quietly when the page does not show the field
    contains: bool = False  # the label is the field's opening words (the definition cuts some labels short)
    sweep: bool = False  # pick: one option of a `giro`, picked and read back only (the case's own pick comes after it, and is the one rechecked)
    # dialog: (label, minimum, what it shows before this dialog) of a number the page computes from the saved rows (a count, a total power). When the page
    # already shows at least `minimum`, i.e. what it shows once THIS dialog is saved, the dialog is skipped: a rerun or a
    # reopened draft adds no duplicates, even when only some rows were saved (rows are saved in the case's order). On the
    # live run (2026-11-29, building I) an old row kept its empty "Generatore Pre-Intervento" after its heat pump was
    # saved, so the table alone can't tell which old generator already has one: the count can.
    skip_if: tuple = ()
    nth: int = 0  # dialog: its place among the step's (two equal boilers are two rows); pick or type: the nth field with this label on the page
    once: bool = False  # pick: a different answer already on the page stops the run (portale.ANSWERS_KEPT_AFTER_A_CHANGE)
    # handoff: how the runner sees the person's part already done on a reopened draft, then not asked again (read only):
    # {"ticked": n} n boxes shown, all ticked; {"label", "answer", "count"} that many answers under the label reading it.
    done_if: dict = field(default_factory=dict)


REPO = Path(__file__).resolve().parent.parent


def load_case(path):
    """A case file. A client's case never lives in this repo (only the made-up ones under tests/ do)."""
    path = Path(path).resolve()
    within = lambda top: any(p.exists() and p.samefile(top) for p in path.parents)  # noqa: E731  (the disk ignores case)
    if within(REPO) and not within(REPO / "tests"):
        raise SystemExit("A case file can't be inside the repo: keep it in the job's own folder.")
    return prepared(json.loads(path.read_text(encoding="utf-8-sig")))


def prepared(case):
    """A case as the tools use it: no blanks, the portal's own words, the same contact copied, tertiary or not."""
    if not isinstance(case, dict):
        raise SystemExit("A case file holds one object.")
    case = in_portal_words(without_blanks(case))
    amm, contatto = case.get("amministrativi"), case.get("contatto")
    if isinstance(amm, dict) and isinstance(amm.get("referente"), str) and re.fullmatch(r"(lo )?stess[oa]", amm["referente"].lower()):
        tech = contatto.get("referente") if isinstance(contatto, dict) else None
        amm["referente"] = dict(tech) if isinstance(tech, dict) else {}
        case["_stesso"] = True  # its blanks are the technical contact's, asked once
    b = case.get("edificio")
    ambito = b.get("ambito") if isinstance(b, dict) else case.get("ambito")
    if ambito in ("residenziale", "terziario"):
        case["edificio_terziario"] = ambito == "terziario"
    return case


def in_portal_words(node, path=""):
    """Choices in the portal's own spelling when only their form differs (scelte.canonical)."""
    if isinstance(node, dict):
        return {k: v if k == "fonti" or k.startswith("_") else in_portal_words(v, f"{path}.{k}" if path else k) for k, v in node.items()}
    if isinstance(node, list):
        return [in_portal_words(v, f"{path}.{i}") for i, v in enumerate(node)]
    return canonical(path, node)


def is_water_heater(generator):
    return generator.get("tipologia") in WATER_HEATER_TYPES


def _old(case):
    return [g for g in (case.get("impianto_esistente") or {}).get("generatori") or [] if isinstance(g, dict)]


def _says_something(node):
    if isinstance(node, dict):
        return any(_says_something(v) for v in node.values())
    if isinstance(node, list):
        return any(_says_something(v) for v in node)
    return node not in (None, "")


def replaced(case, water):
    """The old generators replaced: the water heaters, or the others (one whose type isn't known yet is neither)."""
    return [g for g in _old(case) if g.get("oggetto_di_intervento") == "SI" and g.get("tipologia") in CHOICES["impianto_esistente.generatori.*.tipologia"]
            and is_water_heater(g) == water]


def page_rows(case, water, step=None):
    """Where each of them is among the old rows of its page, in section 1's order; the ones that stay are on none. The water-heater page
    lists only the water heaters (J); the heat-pump page every replaced generator, water heaters included (J); the biomass page only the
    heating ones (F): `step`'s entry in portale.LISTS_REPLACED_WATER_HEATERS."""
    heaters_too = water or LISTS_REPLACED_WATER_HEATERS.get(step, True)
    shown = [g for g in _old(case) if g.get("oggetto_di_intervento") == "SI" and (is_water_heater(g) if water else heaters_too or not is_water_heater(g))]
    return [i for i, g in enumerate(shown) if is_water_heater(g) == water]


def has_water_heaters(case):
    """Whether the request has the heat-pump water heater: told by the case's `scaldacqua`, or by an old one replaced."""
    return _says_something(case.get("scaldacqua")) or bool(replaced(case, True))


def has_district_heating(case):
    """Whether the request has the connection to district heating (III.F): told by the case's `teleriscaldamento` only."""
    return _says_something(case.get("teleriscaldamento"))


def has_hybrids(case):
    """Whether the request has hybrid systems (III.B): told by the case's `ibrido` only."""
    return _says_something(case.get("ibrido"))


def has_biomass(case):
    """Whether the request has biomass generators (III.C): told by the case's `biomassa` only."""
    return _says_something(case.get("biomassa"))


def has_solar(case):
    """Whether the request has solar thermal (III.D): told by the case's `solare` only. It replaces no generator."""
    return _says_something(case.get("solare"))


def has_microcog(case):
    """Whether the request has renewable micro-cogeneration (III.G): told by the case's `microcogenerazione` only."""
    return _says_something(case.get("microcogenerazione"))


def has_chargers(case):
    """Whether the request has EV chargers (II.G): told by the case's `colonnine` only. Only with heat pumps (intervention_problems)."""
    return _says_something(case.get("colonnine"))


def has_pv(case):
    """Whether the request has photovoltaics (II.H): told by the case's `fotovoltaico` only. Only with heat pumps (intervention_problems)."""
    return _says_something(case.get("fotovoltaico"))


def has_relamping(case):
    """Whether the request has efficient lighting (II.E): told by the case's `relamping` only."""
    return _says_something(case.get("relamping"))


def has_bacs(case):
    """Whether the request has building automation (II.F): told by the case's `bacs` only."""
    return _says_something(case.get("bacs"))


def has_nzeb(case):
    """Whether the request is a nearly-zero-energy building (II.D): told by the case's `nzeb` only. It goes alone."""
    return _says_something(case.get("nzeb"))


def has_envelope_works(case):
    """Whether the request insulates the opaque envelope (II.A): told by the case's `involucro`."""
    return _says_something(case.get("involucro"))


def has_windows(case):
    """Whether it replaces windows (II.B): told by the case's `serramenti`."""
    return _says_something(case.get("serramenti"))


def has_shading(case):
    """Whether it installs shading (II.C): told by the case's `schermature`."""
    return _says_something(case.get("schermature"))


APE_DE_HEATING_KW = 200  # RA §9.16.1: III.A-G on a building heated with 200 kWt or more need the audit and the APE


def has_ape_de(case):
    """Whether section 2 ends with "Intervento APE & DE": the portal adds it by itself after nZEB (portale.AUTO_ADDED_STEPS), and II.A makes the
    audit and the APE compulsory (RA §9.16.1; in prenotazione insulation added the step by itself, in accesso diretto not seen yet).
    New biomass generators of 200 kW or more add it too (the server's `APExDE`): seen live on F, 2026-12-08, a 210 kW boiler with solar
    thermal and a water heater; the rule names every III.A-G intervention, the others not seen yet."""
    biomass_kw = sum(_num(g.get("potenza_kw")) or 0 for g in (case.get("biomassa") or {}).get("generatori") or [])
    return has_nzeb(case) or has_envelope_works(case) or (has_biomass(case) and biomass_kw >= APE_DE_HEATING_KW)


def needs_envelope(case):
    """(opaque, windows): which records section 1's "Anagrafica Involucro Esistente" requires (CT3Block1AD v2's warnings): roofs, floors and walls with
    II.A or nZEB, windows with II.B, II.C or nZEB."""
    nzeb = has_nzeb(case)
    return nzeb or has_envelope_works(case), nzeb or has_windows(case) or has_shading(case)


def has_heat_pumps(case):
    """Whether it has heat pumps: told by `pdc`, or by an old generator replaced that no other heating intervention takes (solar, lighting
    and BACS take none); a case that says nothing else is a heat pump's."""
    if _says_something(case.get("pdc")):
        return True
    other = has_district_heating(case) or has_biomass(case) or has_hybrids(case) or has_microcog(case) or has_nzeb(case)  # (nZEB renews the whole building, its plant too)
    return (bool(replaced(case, False)) and not other) or not (has_water_heaters(case) or other or has_solar(case) or has_relamping(case) or has_bacs(case)
                                                               or has_chargers(case) or has_pv(case) or has_envelope_works(case) or has_windows(case)
                                                               or has_shading(case))


def has_titolo_iii(case):
    """Whether any Titolo III intervention is in the request: section 1 then asks for the hot water (definition)."""
    return (has_heat_pumps(case) or has_hybrids(case) or has_water_heaters(case) or has_district_heating(case) or has_biomass(case) or has_solar(case)
            or has_microcog(case))


def without_blanks(node):
    """The case without its empty keys, so that the defaults and the optional fields apply as if never written. Places in a
    list stay where they are."""
    if isinstance(node, dict):
        return {str(k): w for k, v in node.items() if (w := without_blanks(v)) is not None and w != ""}
    if isinstance(node, list):
        return [without_blanks(v) for v in node]
    return node.strip() if isinstance(node, str) else node


# What `plan` writes when the case says nothing: (path, value, whether it applies). Every one ends up on GSE, so the summary
# shows it and the person can say otherwise (messaggi.assumptions); the plan uses the same values (tests keep them equal).
DEFAULTS = (
    ("tipo_operatore", "Soggetto Delegato"), ("soggetto.tipologia", "Soggetto Privato"),
    ("soggetto.chi_ha_pagato", "Soggetto proprietario dell'immobile"), ("soggetto.assimilabile", "Altro"),
    ("contatto.rappresentante_coincide", "SI"), ("contatto.canale", "raccomandata A/R"),
    ("impianto_esistente.tipologia_impianto", "Autonomo"), ("pdc.usi_specifici", "NO"),
)
WATER_DEFAULTS = (("prequalificato", "NO"),)
GENERATOR_DEFAULTS = (("prequalificato", "NO"), ("alimentazione", "PdC elettrica"), ("inverter", "SI"))


def _d(s):
    return datetime.strptime(s, "%d-%m-%Y").date()


EPI_ROUTE_REGISTERED_BEFORE = date(1993, 10, 26)  # II.A's EPi route: buildings registered at the catasto before this day only


def number(value):
    """A number as typed into the portal: integers plain, decimals with a comma ("3,50" shows as 3,50).
    Number fields keep 2 decimals (portale.fits_portal_decimals). Not yet confirmed by a script run on every number field:
    the runner reads each one back."""
    d = Decimal(str(value))
    if d == d.to_integral_value():
        return str(int(d))
    return portal_decimal(d)  # more than two decimals are refused before (decimal_problems)


def decimal_problems(case):
    """Numbers with more decimals than the portal's fields keep, which would be rounded on the way."""
    out = []
    pdc, water = (case.get("pdc") or {}), (case.get("scaldacqua") or {})
    values = [(k, water.get(k)) for k in ("costo_totale", "imponibile", "iva")]
    values += [(k, g.get(k)) for g in water.get("generatori", []) for k in ("potenza_kw", "accumulo_l", "spesa")]
    values += [(k, pdc.get(k)) for k in ("temperatura", "spesa_ammissibile", "costo_totale", "imponibile", "iva", "quota_altri_usi")]
    values += [(k, case.get("impianto_esistente", {}).get(k)) for k in ("acs_potenza_kw", "acs_potenza_elettrica_kw")]
    values += [(k, g.get(k)) for g in pdc.get("generatori", []) for k in ("potenza_kw", "scop", "cop", "efficienza_stagionale", "gwp")]
    values += [(k, g.get(k)) for g in case.get("impianto_esistente", {}).get("generatori", []) for k in ("potenza_utile_kw", "potenza_nominale_kw")]
    district = case.get("teleriscaldamento") or {}
    values += [(k, district.get(k)) for k in ("potenza_kw", "spesa_ammissibile", "costo_totale", "imponibile", "iva")]
    bio = case.get("biomassa") or {}
    values += [(k, bio.get(k)) for k in ("temperatura", "costo_totale", "imponibile", "iva")]
    values += [(k, g.get(k)) for g in bio.get("generatori") or [] if isinstance(g, dict) for k in BIOMASS_NUMBERS]
    hyb = case.get("ibrido") or {}
    values += [(k, hyb.get(k)) for k in ("temperatura", "costo_totale", "imponibile", "iva")]
    values += [(k, g.get(k)) for g in hyb.get("generatori") or [] if isinstance(g, dict) for k in HYBRID_NUMBERS]
    sun = case.get("solare") or {}
    values += [(k, sun.get(k)) for k in ("quota_oltre_minimi", "temperatura", "costo_totale", "imponibile", "iva")]
    values += [(k, g.get(k)) for g in sun.get("collettori") or [] if isinstance(g, dict) for k in SOLAR_NUMBERS]
    light = (case.get("impianto_esistente") or {}).get("illuminazione") or {}
    values += [(k, light.get(k)) for k in ("esistente_kw", "minima_kw") if isinstance(light, dict)]
    rel, bacs = (case.get("relamping") or {}), (case.get("bacs") or {})
    values += [(k, rel.get(k)) for k in RELAMPING_NUMBERS + ("costo_totale", "imponibile", "iva")]
    values += [(k, bacs.get(k)) for k in ("costo_totale", "imponibile", "iva")]
    for k, v in values:
        try:
            if v is not None and not fits_portal_decimals(v):
                out.append(f"{k}: the portal keeps two decimals")
        except (ArithmeticError, ValueError):
            out.append(f"{k}: not a number")
    return out


def is_combustion(generator):
    """Whether the old generator's dialog asks for the nominal power (definition and live: shown and required for these)."""
    return str(generator.get("tipologia", "")).startswith("Generatore a combustione")


# Answers that open required fields the plan does not fill (the forms' definitions): the request would stop half way, after
# saving. (path, whether the value is one, what it is in Italian)
def subject_kind(case):
    return (case.get("soggetto") or {}).get("tipologia", "Soggetto Privato")


def who_paid(case):
    """"Seleziona chi ha sostenuto le spese": the case's, or the owner's choice for this kind."""
    return (case.get("soggetto") or {}).get("chi_ha_pagato") or spese_options(subject_kind(case))[0]


def owner(case):
    """The owner's block ({} when the page doesn't ask it)."""
    o = (case.get("soggetto") or {}).get("proprietario")
    return o if isinstance(o, dict) else {}


def has_owner_block(case):
    """Dettagli Soggetto asks the owner: a kind working for the owner, or a private holder (seen on G and F)."""
    kind = subject_kind(case)
    return (kind in ON_BEHALF_KINDS and "proprietario" in who_paid(case)) or (kind == "Soggetto Privato" and who_paid(case) == HOLDER)


def is_esco(case):
    return subject_kind(case) == "ESCO"


def chosen_boxes(case):
    """The boxes ticked on Scelta Interventi."""
    return [b for b, on in ((HEAT_PUMP_BOX, has_heat_pumps(case)), (HYBRID_BOX, has_hybrids(case)), (WATER_HEATER_BOX, has_water_heaters(case)),
                            (DISTRICT_BOX, has_district_heating(case)), (BIOMASS_BOX, has_biomass(case)), (SOLAR_BOX, has_solar(case)),
                            (LIGHTING_BOX, has_relamping(case)), (BACS_BOX, has_bacs(case)), (NZEB_BOX, has_nzeb(case)),
                            (MICROCOG_BOX, has_microcog(case)), (CHARGER_BOX, has_chargers(case)), (PV_BOX, has_pv(case)),
                            (ENVELOPE_WORKS_BOX, has_envelope_works(case)), (WINDOWS_BOX, has_windows(case)), (SHADING_BOX, has_shading(case))) if on]


def esco_size_asked(case):
    """The ESCo size questions Scelta Interventi asks this case ("70 kW", "20 m2"): residential building only (portale.esco_size_questions).
    Residential as the rest of the plan takes it: a building not said to be tertiary."""
    if not is_esco(case) or case.get("edificio_terziario", False):
        return []
    from portale import ESCO_70KW_INTERVENTIONS
    boxes = chosen_boxes(case)
    return ["70 kW"] * bool(set(boxes) & set(ESCO_70KW_INTERVENTIONS)) + ["20 m2"] * (SOLAR_BOX in boxes)


def subject_problems(case):
    """What Dettagli Soggetto, Scelta Interventi's ESCo questions and the ESCO step would refuse, or miss, for this subject."""
    out, subj, kind, o = [], case.get("soggetto") or {}, subject_kind(case), owner(case)
    if kind not in SUBJECTS_PREPARED:
        return out  # outside_coverage says why
    if who_paid(case) not in spese_options(kind):
        out.append(f"who paid: not one of the portal's choices for {kind}")
    if has_owner_block(case):
        sector = o.get("settore")
        if sector not in owner_sectors(kind):
            out.append(f"the owner's sector: one of {', '.join(owner_sectors(kind))}")
        elif sector in OWNER_ASSIMILABILE and o.get("assimilabile") not in OWNER_ASSIMILABILE[sector]:
            out.append("the owner needs what it is assimilabile a")
        if not o.get("ragione_sociale"):
            out.append("the owner needs a ragione sociale (or name)")
        if kind != "Soggetto Privato" and not o.get("operativita"):
            out.append("the owner needs its operatività")
    if is_esco(case):
        e = case.get("esco") or {}
        if subj.get("certificazione_uni_cei") != "SI":
            out.append("an ESCo needs its UNI CEI 11352 certificate (NO: «La scelta non rispetta i requisiti del DM»)")
        for q in esco_size_asked(case):
            if e.get(ESCO_SIZE_KEYS[q]) not in ("SI", "NO"):
                out.append(f"ESCo on a residential building: say whether the contract is over {q}")
        out += [f"ESCo, residential: {p} (below {q} the ESCo can only be the mandatario)" for q in esco_size_asked(case)
                for p in esco_size_problems({q: e.get(ESCO_SIZE_KEYS[q])})]
        missing = [k for k in ESCO_REQUIRED if e.get(k) in (None, "")]
        if e.get("durata_ok") == "SI":
            missing += [k for k in ("inizio_contratto", "fine_contratto") if not e.get(k)]
        if missing:
            out.append(f"the ESCO step needs {', '.join(missing)}")
        else:
            out += esco_certification_problems(e["categoria"], e["certificazione"], as_the_portal_does=False)
            # (the incentive the page sums is compared with the estimate by messaggi; here the step's own balance)
            out += [p for p in esco_contract_problems(e["incentivo_previsto"], e["incentivo_previsto"], e["servizi_pagati"], e["spese_ammissibili"],
                                                      e["spese_non_ammissibili"], e["utile_previsto"], e["durata_ok"], e["mantenimento"],
                                                      e["dettaglio_costi"])]
            try:
                if _d(e["data_scadenza"]) <= _d(e["data_rilascio"]):
                    out.append("the ESCo certificate expires before it was issued")
                if e.get("durata_ok") == "SI" and _d(e["fine_contratto"]) <= _d(e["inizio_contratto"]):
                    out.append("the ESCo contract ends before it starts")
            except (TypeError, ValueError):
                out.append("ESCO step: dates as DD-MM-YYYY")
    if not has_mandate_question(kind) and (case.get("amministrativi") or {}).get("mandato") == "SI":
        out.append(f"no mandato all'incasso for {kind} (RA §12.3.1): the page doesn't ask it")
    return out


# A `giro` (tools/piano.py): the creation page filled as for the case, each option in `_giro` picked and read back on Dettagli Soggetto, and
# its "Avanti", the one that creates the request, not pressed: nothing saved (as on G, the spare, 2026-11-29). Options of these questions only.
GIRO_KEY = "_giro"
GIRO_LABELS = {"soggetto.proprietario.settore": OWNER_SECTOR_LABEL, "soggetto.proprietario.assimilabile": OWNER_ASSIMILABILE_LABEL,
               "soggetto.certificazione_uni_cei": ESCO_CERTIFICATE_QUESTION}
GIRO_END = "the sweep is done: this 'Avanti' would create the request, and is not pressed; nothing was saved. Leave the page"


def _owner_sector_of(value):
    return next(s for s, options in OWNER_ASSIMILABILE.items() if value in options)


def giro_problems(case):
    """What a `_giro` would pick that the page does not offer this subject, or that the filler refuses: [] if none."""
    if GIRO_KEY not in case:
        return []
    out = []
    kind, owner_sectors_ok = subject_kind(case), owner_sectors(subject_kind(case))
    for path, value in case[GIRO_KEY]:
        if path not in GIRO_LABELS:
            out.append(f"sweep: {path} is not a question of Dettagli Soggetto that a sweep picks")
            continue
        if path == "soggetto.certificazione_uni_cei":
            if not is_esco(case):
                out.append("sweep: the UNI CEI 11352 question is an ESCO's")
            elif value != "SI":
                out.append(f"sweep: UNI CEI 11352 {value} is refused (an ESCO needs it)")
            continue
        if not has_owner_block(case):
            out.append(f"sweep: {path}: this subject has no owner's block")
            continue
        sector = value if path.endswith("settore") else _owner_sector_of(value) if any(value in v for v in OWNER_ASSIMILABILE.values()) else None
        if sector is None or sector not in owner_sectors_ok:
            out.append(f"sweep: {value} is not offered to the owner of a {kind}")
            continue
        trial = copy.deepcopy(case)
        trial.pop(GIRO_KEY)
        o = trial["soggetto"].setdefault("proprietario", {})
        o["settore"] = sector
        if path.endswith("assimilabile"):
            o["assimilabile"] = value
        elif sector in OWNER_ASSIMILABILE and o.get("assimilabile") not in OWNER_ASSIMILABILE[sector]:
            o["assimilabile"] = {"Privato": "Altro", "Pubblica Amministrazione": "Altro PA"}[sector]
        elif sector not in OWNER_ASSIMILABILE:
            o.pop("assimilabile", None)
        if outside_coverage(trial):
            out.append(f"sweep: {value} is refused: {outside_coverage(trial)[0]}")
    return out


def _giro(steps, case):
    """The creation steps only, the sweep's picks before the case's own (an owner's "assimilabile a" after its sector), and an end in
    place of the creating "Avanti"."""
    picks, sector = [], None
    for path, value in case[GIRO_KEY]:
        if path == "soggetto.proprietario.assimilabile" and _owner_sector_of(value) != sector:
            sector = _owner_sector_of(value)
            picks.append(Action("pick", OWNER_SECTOR_LABEL, sector, sweep=True))
        if path == "soggetto.proprietario.settore":
            sector = value
        picks.append(Action("pick", GIRO_LABELS[path], value, sweep=True))
    s = steps["Dettagli Soggetto"]
    if picks:
        at = next((i for i, a in enumerate(s) if a.kind == "pick" and a.label in GIRO_LABELS.values()), None)
        if at is None:
            raise ValueError("sweep: this subject's page has none of the questions swept")
        s[at:at] = picks
    s[-1] = Action("end", "Avanti", reason=GIRO_END)
    return {"Identificazione Soggetto": steps["Identificazione Soggetto"], "Dettagli Soggetto": s}


def outside_coverage(case):
    """Why this case is not prepared at all (Italian, for the professional), whatever else it holds or lacks."""
    def get(path):
        node = case
        for k in path.split("."):
            node = node.get(k) if isinstance(node, dict) else None
        return node
    checks = (
        ("soggetto.tipologia", lambda v: v not in SUBJECTS_PREPARED, "il Soggetto Responsabile è una Pubblica Amministrazione o un ente del Terzo Settore: per ora non preparo queste richieste"),
        ("soggetto.assimilabile", lambda v: v != "Altro", "il Soggetto Responsabile è un'impresa (serve la valutazione preliminare prima dei lavori)"),
        ("soggetto.chi_ha_pagato", lambda v: "detentore" in v.lower() and v != HOLDER,
         "il soggetto lavora per conto del detentore: il portale verifica il codice fiscale del detentore in Area Clienti, e non l'ho mai provato"),
        ("soggetto.proprietario.settore", lambda v: v == "Ente Terzo Settore Economico",
         "il proprietario è un ente del Terzo Settore economico (serve la valutazione preliminare prima dei lavori)"),
        ("soggetto.proprietario.assimilabile", lambda v: v in BUSINESS_ASSIMILABILE,
         "il proprietario è un'impresa (serve la valutazione preliminare prima dei lavori)"),
        ("contatto.rappresentante_coincide", lambda v: v != "SI", "il rappresentante legale non è quello dell'Area Clienti"),
        ("edificio.pa", lambda v: v != "NO", "l'edificio è di una Pubblica Amministrazione o di un ente del Terzo Settore non economico"),
        ("edificio.comune_piccolo_o_pubblicistico", lambda v: v != "NO", "l'immobile è di un piccolo Comune o per attività pubblicistiche"),
        ("edificio.categoria", lambda v: bool(re.fullmatch(r"[Ff]/?\d+", str(v))), "un immobile di categoria F non è ammesso"),
        ("edificio.stato_catastale", lambda v: v != "Immobile accatastato", "l'immobile non è accatastato"),
        ("edificio.relativo_a", lambda v: v not in ("Intero edificio", "Singola unità immobiliare"), "l'intervento non riguarda un solo edificio o una sola unità"),
    )
    # A label the portal doesn't have is a slip for the code to put right first (scelte.wrong_form), not a reason to refuse.
    known = lambda path, v: path == "edificio.categoria" or path not in CHOICES or v in CHOICES[path]  # noqa: E731
    out = [text for path, wrong, text in checks if get(path) not in (None, "") and known(path, get(path)) and wrong(get(path))]
    pumps = [g for g in get("pdc.generatori") or [] if isinstance(g, dict)]
    heaters = [g for g in get("scaldacqua.generatori") or [] if isinstance(g, dict)]
    if any(str(g.get("alimentazione")).startswith("PdC a gas") for g in pumps):
        out.append("una pompa di calore non è elettrica")
    hybrids = [g for g in get("ibrido.generatori") or [] if isinstance(g, dict)]
    if any(str(g.get("alimentazione")).startswith("PdC a gas") for g in hybrids):
        out.append("la pompa di calore di un sistema ibrido non è elettrica: per ora preparo solo quelle elettriche")
    if get("ibrido.sistema") == HYBRID_SYSTEMS[2]:
        out.append("una pompa di calore «add on»: la caldaia esistente resta, e come il portale la vuole tra i generatori esistenti non l'ho mai visto")
    if any(g.get("tipologia") == "Aria/aria" and _num(g.get("potenza_kw")) == HYBRID_BOTH_NAME_LISTS_KW for g in hybrids):
        out.append("una pompa di calore aria/aria di esattamente 12 kW in un sistema ibrido: il portale chiede due denominazioni commerciali, e non l'ho mai visto")
    if any(g.get("caldaia") == HYBRID_BIOMASS_BOILER for g in hybrids):
        out.append("un sistema ibrido con caldaia a biomassa: per ora preparo solo quelli con caldaia a gas (l'altra scelta del portale non l'ho mai vista)")
    # Counted only once every old generator has its type and its SI or NO: until then it is a question, not a refusal.
    known = all(g.get("oggetto_di_intervento") in ("SI", "NO") and g.get("tipologia") in CHOICES["impianto_esistente.generatori.*.tipologia"] for g in _old(case))
    if known and replaced(case, False) and pumps and len(pumps) != len(replaced(case, False)):
        out.append("le pompe di calore non sono tante quanti i generatori sostituiti")
    if known and replaced(case, True) and heaters and len(heaters) != len(replaced(case, True)):
        out.append("gli scaldacqua nuovi non sono tanti quanti quelli sostituiti")
    heating = [name for key, name in (("pdc", "pompe di calore"), ("ibrido", "sistemi ibridi"), ("biomassa", "generatori a biomassa"), ("teleriscaldamento", "teleriscaldamento"),
                                               ("microcogenerazione", "microcogenerazione"))
               if _says_something(get(key))]
    if len(heating) > 1:
        out.append(f"{' e '.join(heating)} nella stessa richiesta: per ora preparo un solo intervento sul riscaldamento (più lo scaldacqua)")
    if len([g for g in get("solare.collettori") or [] if isinstance(g, dict)]) > 1:
        out.append("più di un tipo di collettore solare: per ora ne preparo uno solo (anche di più pannelli uguali)")
    light = get("impianto_esistente.illuminazione") if isinstance(get("impianto_esistente.illuminazione"), dict) else {}
    if (has_relamping(case) or has_bacs(case)) and light.get("tipologia") == "Altro" and get("impianto_esistente.acs") == "Altro" and has_titolo_iii(case):
        out.append("illuminazione esistente «Altro» e acqua calda «Altro» insieme: la pagina mostra due «Specificare Altro» e per ora non so distinguerli")
    if has_district_heating(case):
        # One substation, on the one heating generator it replaces: several old ones on its page were never seen saved.
        if known and len(replaced(case, False)) > 1:
            out.append("il teleriscaldamento sostituisce più di un generatore di calore: per ora ne preparo uno solo")
    return out


# When the page shows these fields (definition): the plan, the questions and the summary all go by the same.
def has_regolazione(pdc):
    return bool(pdc.get("regolazione")) and Decimal(str(pdc["temperatura"])) > 45


def has_contabilizzazione(pdc):
    return bool(pdc.get("contabilizzazione")) and sum(Decimal(str(g["potenza_kw"])) for g in pdc["generatori"]) > 200


def _air(g):
    return g.get("tipologia") == "Aria/aria"


def is_double_duct(g):
    """A "Fixed double duct": the dialog asks its COP, and neither Alimentazione nor the seasonal efficiency (live, K)."""
    return _air(g) and g.get("denominazione") == "Fixed double duct"


def _kw(g):
    try:
        return Decimal(str(g.get("potenza_kw")))
    except ArithmeticError:
        return Decimal(0)


def needs_gwp(g):
    """When the dialog shows "*GWP": an aria/aria split or double duct, a salamoia/aria up to 12 kW (live, K)."""
    return (_air(g) and g.get("denominazione") in DENOMINATIONS_SMALL) or (g.get("tipologia") == "Salamoia/aria" and 0 < _kw(g) <= SMALL_AIR_KW)


def denominations(g):
    """What "Denominazione commerciale" offers an Aria/aria of this power (both lists while the power isn't known)."""
    if g.get("potenza_kw") in (None, ""):
        return DENOMINATIONS_SMALL + DENOMINATIONS_LARGE
    return DENOMINATIONS_SMALL if _kw(g) <= SMALL_AIR_KW else DENOMINATIONS_LARGE


def minimums(g):
    """(minimum seasonal efficiency %, minimum SCOP, or COP for a double duct) the dialog checks before it saves: below them it
    shows "non rispetta i requisiti" and stays open (live, K: SCOP 2 was not saved). Its own formulas, CT3InterventoPdcADModal
    v16, electric only. None when the type, the name or the GWP isn't there yet."""
    t, name = g.get("tipologia"), g.get("denominazione")
    if needs_gwp(g) and g.get("gwp") is None:
        return None
    dirty = needs_gwp(g) and Decimal(str(g["gwp"])) > 150
    if t == "Aria/aria":
        return {"Split/Multisplit": (149, "3.8") if dirty else (134, "3.42"), "Fixed double duct": (None, "2.6" if dirty else "2.34"),
                "VRF/VRV": (137, "3.5"), "Rooftop": (125, "3.2")}.get(name)
    if t == "Salamoia/aria":
        return (137, "3.625") if _kw(g) > SMALL_AIR_KW else (149, "3.8") if dirty else (134, "3.42")
    return {"Aria/acqua": (110, "2.825"), "Aria/acqua a bassa temperatura": (125, "3.2"), "Acqua/aria": (137, "3.625"),
            "Acqua/acqua": (110, "2.95"), "Acqua/acqua a bassa temperatura": (125, "3.325"),
            "Salamoia/acqua": (110, "2.825"), "Salamoia/acqua a bassa temperatura": (125, "3.2")}.get(t)


def below_minimum(generators):
    """Which heat pumps (1-based) the dialog would refuse to save: under the minimum efficiency, SCOP or COP of their type."""
    out = []
    for i, g in enumerate(generators, 1):
        rule = minimums(g)
        try:
            low = rule and (any(g.get(k) not in (None, "") and Decimal(str(g[k])) < Decimal(str(m)) for k, m in
                                (("efficienza_stagionale", rule[0]), ("cop" if is_double_duct(g) else "scop", rule[1])) if m is not None and not (k == "efficienza_stagionale" and is_double_duct(g))))
        except ArithmeticError:
            low = False
        if low:
            out.append(i)
    return out


def case_problems(case, today=None):
    """What the portal (or the decree) would refuse in this case, before anything is typed ([] if none)."""
    today = today or date.today()
    out = []
    subj, pdc = case.get("soggetto", {}), (case.get("pdc") or {})
    tipo = case.get("tipo_operatore", "Soggetto Delegato")
    out += [f"Identificazione Soggetto: {p}" for p in delegate_step1_problems(tipo, case.get("sr_codice_fiscale") or "x")]
    o = owner(case)
    if ROUTE not in routes_for(subject_kind(case), subj.get("assimilabile", ""), o.get("settore", ""), o.get("assimilabile", "")):
        out.append(f"{ROUTE} is not offered to this subject")
    if subject_kind(case) not in SUBJECTS_PREPARED:
        out.append("subject kind not prepared yet: a PA or an ETS")
    out += subject_problems(case) + giro_problems(case)
    if subj.get("assimilabile") in ("Azienda agricola", "Impresa operante nel settore forestale", "Impresa") \
            and not subj.get("dimensione"):
        out.append("a business needs Dimensione Impresa")
    out += decimal_problems(case)
    boxes = [b for b, on in ((HEAT_PUMP_BOX, has_heat_pumps(case)), (HYBRID_BOX, has_hybrids(case)), (WATER_HEATER_BOX, has_water_heaters(case)),
                             (DISTRICT_BOX, has_district_heating(case)), (BIOMASS_BOX, has_biomass(case)), (SOLAR_BOX, has_solar(case)),
                             (LIGHTING_BOX, has_relamping(case)), (BACS_BOX, has_bacs(case)), (NZEB_BOX, has_nzeb(case)),
                             (MICROCOG_BOX, has_microcog(case)), (CHARGER_BOX, has_chargers(case)), (PV_BOX, has_pv(case)),
                             (ENVELOPE_WORKS_BOX, has_envelope_works(case)), (WINDOWS_BOX, has_windows(case)), (SHADING_BOX, has_shading(case))) if on]
    out += intervention_problems(boxes, tertiary=case.get("edificio_terziario", False))
    old = _old(case)
    if any(is_combustion(g) and g.get("potenza_nominale_kw") is None for g in old):
        out.append("a combustion generator needs potenza_nominale_kw (al focolare)")
    if not old:
        out.append("Anagrafica Impianto Esistente: Aggiungere almeno un climatizzatore")
    if has_water_heaters(case):
        out += water_heater_case_problems(case, today)
    if has_district_heating(case):
        out += district_case_problems(case, today)
    if has_hybrids(case):
        out += hybrid_case_problems(case, today)
    if has_microcog(case):
        out += microcog_case_problems(case, today)
    if has_chargers(case):
        out += charger_case_problems(case, today)
    if has_pv(case):
        out += pv_case_problems(case, today)
    if has_envelope_works(case):
        out += envelope_works_case_problems(case, today)
    if has_windows(case):
        out += windows_case_problems(case, today)
    if has_shading(case):
        out += shading_case_problems(case, today)
    if has_biomass(case):
        out += biomass_case_problems(case, today)
    if has_solar(case):
        out += solar_case_problems(case, today)
    if has_relamping(case) or has_bacs(case):
        out += lighting_problems(case)
    if has_relamping(case):
        out += relamping_case_problems(case, today)
    if has_bacs(case):
        out += bacs_case_problems(case, today)
    if has_nzeb(case):
        out += lighting_problems(case) + nzeb_case_problems(case, today)
    if has_ape_de(case):
        out += ape_case_problems(case)
    out += envelope_problems(case)
    if not has_heat_pumps(case):
        return out + _contact_and_bank_problems(case)
    gone = replaced(case, False)
    new = pdc.get("generatori", [])
    if not gone:
        out.append("no existing generator is 'oggetto di intervento' SI: the heat pump page has no row to open")
    if len(new) != len(gone):
        out.append("one new heat pump per replaced generator (each opens from the old one's row)")
    for g in new:
        if g.get("tipologia") not in PDC_TYPES:
            out.append(f"Tipologia pompa di calore not offered: {g.get('tipologia')!r}")
        if g.get("alimentazione", "PdC elettrica") != "PdC elettrica":
            out.append("v1 covers electric heat pumps only")
        if g.get("tipologia") == "Aria/aria" and not g.get("denominazione"):
            out.append("Aria/aria needs Denominazione commerciale")
        if _air(g) and g.get("denominazione") and g["denominazione"] not in denominations(g):
            out.append(f"Denominazione not offered at this power: {g['denominazione']!r}")
        if needs_gwp(g) and g.get("gwp") is None:
            out.append("this heat pump needs GWP")
        if is_double_duct(g) and g.get("cop") is None:
            out.append("a double duct needs COP")
        if not is_double_duct(g) and (g.get("scop") is None or g.get("efficienza_stagionale") is None):
            out.append("a heat pump needs SCOP and Efficienza stagionale")
        if g.get("potenza_kw") is not None and _kw(g) >= 2000:
            out.append("a heat pump's power must stay under 2000 kW")
    if below_minimum(new):
        out.append("below the portal's minimum efficiency: heat pump " + ", ".join(map(str, below_minimum(new))))
    if pdc.get("usi_specifici", "NO") == "SI":
        if pdc.get("uso_energia") not in USI_SPECIFICI:
            out.append("usi specifici SI: 'Indicare l'uso dell'energia termica' is required")
        if not re.fullmatch(r"100|\d{1,2}", str(pdc.get("quota_altri_usi"))):
            out.append("usi specifici SI: 'Quota energia termica' is a whole number, 0 to 100 (Massimo 100)")
    out += _works_problems(pdc, today)
    if pdc.get("emissione") not in EMISSION_TYPES:
        out.append(f"Tipologia emissione not offered: {pdc.get('emissione')!r}")
    if Decimal(str(pdc.get("temperatura", 0))) > 45 and pdc.get("regolazione") not in REGULATION_TYPES:
        out.append("fluid over 45 °C: Tipologia regolazione is required")
    if sum(Decimal(str(g.get("potenza_kw", 0))) for g in new) > 200 and pdc.get("contabilizzazione") not in ("SI", "NO"):
        out.append("over 200 kW: Contabilizzazione is required")
    return out + _contact_and_bank_problems(case)


def _works_problems(part, today):
    """Dates, costs and transfers of one intervention (`pdc` or `scaldacqua`): each page asks its own."""
    out = []
    try:
        out += date_problems(_d(part["fine_lavori"]), _d(part["ultimo_pagamento"]), today)
        if _d(part["fine_lavori"]) > today:
            out.append("Data Conclusione intervento is in the future: the works must be finished")
        if _d(part["ultimo_pagamento"]) > today:
            out.append("the last payment is in the future: accesso diretto needs its proof")
    except (KeyError, ValueError):
        out.append("dates: fine_lavori and ultimo_pagamento as dd-mm-yyyy")
    if part.get("iva_costo") not in IVA_OPTIONS:
        out.append("Rendicontazione costi: choose one of the two IVA options")
    if part.get("iva_costo") == IVA_OPTIONS[0] and all(k in part for k in ("costo_totale", "imponibile", "iva")):
        # (every page checks Imponibile + IVA against the total only when IVA is a cost: the formulas, CT3Block2AD v4)
        out += cost_report_problems(part["costo_totale"], part["imponibile"], part["iva"])
    if part.get("causale_ok") != "SI":
        out.append("the transfer wording must meet the decree (causale SI), or the request fails")
    return out


def water_heater_case_problems(case, today):
    """What the water-heater page would refuse (III.E)."""
    water = (case.get("scaldacqua") or {})
    new, gone = water.get("generatori", []), replaced(case, True)
    out = water_heater_problems(_old(case))
    if len(new) != len(gone):
        out.append("one new water heater per replaced one (each opens from the old one's row)")
    for g in new:
        if g.get("classe") not in WATER_HEATER_CLASSES:
            out.append(f"water heater class not offered: {g.get('classe')!r}")
        if g.get("tipo") not in WATER_HEATER_KINDS:
            out.append(f"water heater kind not offered: {g.get('tipo')!r}")
    return out + _works_problems(water, today)


def district_case_problems(case, today):
    """What the district-heating page or its dialog would refuse (III.F): one substation, on the generator it replaces."""
    district = case.get("teleriscaldamento") or {}
    out = []
    if not replaced(case, False):
        out.append("district heating replaces the winter heating: no heating generator is 'oggetto di intervento' SI")
    try:
        if _d(district["data_allaccio"]) > today:
            out.append("the district heating connection date is after today")
    except (KeyError, ValueError):
        out.append("dates: data_allaccio as dd-mm-yyyy")
    if not str(district.get("codice_rete") or "").strip():
        out.append("district heating needs the network's code (Codice della rete)")
    try:
        if Decimal(str(district.get("potenza_kw"))) <= 0:
            raise ArithmeticError
    except ArithmeticError:
        out.append("district heating needs the substation's power in kW, above 0")
    return out + _works_problems(district, today)


# --- Micro-cogeneration (III.G): CT3Block2AD v4 "Microcogenerazione", CT3InterventoMicroCogADModal v5; page and dialog read on M (2026-11-30),
# nothing saved. One unit per replaced heating generator, from its row, as a hybrid's. Never run by the filler.
MICROCOG_LABELS = {
    "sostituzione": "È stata effettuata una sostituzione funzionale?",
    "usi": "L'intervento prevede la produzione di calore per usi industriali, artigianali, agricoli o per il riscaldamento di piscine e centri benessere?",
    "quota": "Quota parte di energia termica destinata ad usi differenti dal riscaldamento degli ambienti", "uso": "Indicare l'uso dell'energia termica",
    "potenza_kwe": "Potenza elettrica nominale del generatore installato (kWe)", "rinnovabile": "Il generatore è alimento a fonti rinnovabili?",  # (sic)
    "alimentazione": "Alimentazione", "copertura": "L’energia termica copre climatizzazione e acqua calda?",  # (a curly apostrophe)
    "pes": "PES (%)", "marca": "Marca", "modello": "Modello", "matricola": "Matricola", "spesa": "Spesa ammissibile"}
MICROCOG_FUELS = ("Biomasse", "Biogas", "Bioliquidi")  # the dialog's fourth, "Altro (specificare altro max 30 caratteri)", opens no field to say which (M)
MICROCOG_MAX_KWE = 50  # over it: "non rientra nella definizione di microcogeneratore" (M); the RA asks under 50


def microcog_case_problems(case, today):
    """What the micro-cogeneration page or its dialog would refuse (III.G): its warnings (portale.microcog_problems, each seen on M), one unit
    per replaced heating generator, the dialog's lists, and the page's share and use, which GSE asks after a functional replacement."""
    cog = case.get("microcogenerazione") or {}
    new, gone = [g for g in cog.get("generatori") or [] if isinstance(g, dict)], replaced(case, False)
    out = []
    if not gone:
        out.append("micro-cogeneration opens from an old heating generator's row: no heating generator is 'oggetto di intervento' SI")
    if not new:
        out.append("micro-cogeneration: Inserire almeno un generatore!")
    elif len(new) != len(gone):
        out.append("one micro-cogenerator per replaced heating generator (each opens from the old one's row)")
    for k in ("sostituzione_funzionale", "usi_specifici"):
        if cog.get(k) not in ("SI", "NO"):
            out.append(f"micro-cogeneration: {k} is SI or NO")
    if cog.get("sostituzione_funzionale") == "SI":
        if cog.get("uso_energia") not in USI_SPECIFICI:
            out.append("micro-cogeneration, sostituzione funzionale SI: 'Indicare l'uso dell'energia termica' is required")
        if not re.fullmatch(r"100|\d{1,2}", str(cog.get("quota_altri_usi"))):
            out.append("micro-cogeneration, sostituzione funzionale SI: 'Quota parte di energia termica' is a whole number, 0 to 100")
    for g in new:
        kwe, pes = _num(g.get("potenza_kwe")), _num(g.get("pes"))
        if kwe is None or kwe <= 0 or pes is None:
            out.append("a micro-cogenerator needs its electric power (kWe, above 0) and its PES (%)")
            continue
        if g.get("alimentazione") not in MICROCOG_FUELS:
            out.append(f"micro-cogenerator fuel: {g.get('alimentazione')!r} (Biomasse, Biogas or Bioliquidi: 'Altro' opens no field to say which)")
        for k in ("marca", "modello", "matricola"):
            if not str(g.get(k) or "").strip():
                out.append(f"a micro-cogenerator needs {k}")
        if not _positive(g.get("spesa")):
            out.append("a micro-cogenerator needs its eligible expense (spesa, above 0)")
        out += [f"micro-cogeneration dialog: {m}" for m in microcog_problems(kwe, g.get("rinnovabile"), g.get("copertura"), pes)]
        if g.get("rinnovabile") not in ("SI", "NO") or g.get("copertura") not in ("SI", "NO"):
            out.append("a micro-cogenerator: rinnovabile and copertura are SI or NO")
    return out + _works_problems(cog, today)


def _microcog_dialog(g, old):
    """One unit, in the dialog's order (CT3InterventoMicroCogADModal v5), below the old generator it opened from (locked, its own "Alimentazione"
    too, as the hybrid's)."""
    L = MICROCOG_LABELS
    return _old_shown(old) + [
        Action("type", L["potenza_kwe"], number(g["potenza_kwe"]), num=True),
        Action("pick", L["rinnovabile"], g["rinnovabile"]), Action("pick", L["alimentazione"], g["alimentazione"]),
        Action("pick", L["copertura"], g["copertura"]), Action("type", L["pes"], number(g["pes"]), num=True),
        Action("type", L["marca"], str(g["marca"]).strip()), Action("type", L["modello"], str(g["modello"]).strip()),
        Action("type", L["matricola"], str(g["matricola"]).strip()), Action("type", L["spesa"], number(g["spesa"]), num=True)]


def _microcog_page(cog, gone, rows):
    """III.G: the dates, the two questions (a functional replacement opens the share and the use, GSE's slip: portale), one unit per replaced
    generator from its row's "Nuovo Generatore Post-Intervento", then the costs. No count of the rows on the page (definition): the rows decide a
    rerun. Its "Potenza totale post intervento" is the units' kWe; its "Incentivo" is the server's, the summary gives the estimate."""
    cal, L = date_entry_method("section 2"), MICROCOG_LABELS
    s = [Action("date", "Data Conclusione intervento", cog["fine_lavori"], method=cal),
         Action("date", "Data effettuazione ultimo pagamento", cog["ultimo_pagamento"], method=cal),
         Action("pick", L["sostituzione"], cog["sostituzione_funzionale"]), Action("pick", L["usi"], cog["usi_specifici"])]
    if cog["sostituzione_funzionale"] == "SI":
        s += [Action("type", L["quota"], number(cog["quota_altri_usi"]), num=True), Action("pick", L["uso"], cog["uso_energia"])]
    for i, g in enumerate(cog["generatori"]):
        s.append(Action("dialog", "Nuovo Generatore Post-Intervento", value=rows[i], method="menu", save="Salva", actions=_microcog_dialog(g, gone[i]),
                        wait_s=DIALOG_SAVE_WAIT_S, skip_if=("Numero di generatori in sostituzione", str(i + 1))))
    return s + [
        Action("rows", OLD_ROW_COLUMN, value=len(cog["generatori"]), reason="a new micro-cogenerator's row does not name the old generator above it: "
               "check which old generator each dialog went to"),
        Action("expect", "Potenza totale post intervento", number(sum(Decimal(str(g["potenza_kwe"])) for g in cog["generatori"]))),
        Action("type", "Costo totale dell'intervento di sostituzione di generatori termici", number(cog["costo_totale"]), num=True),
        Action("pick", "Selezionare una tra le due seguenti opzioni:", cog["iva_costo"]),
        Action("type", "Imponibile", number(cog["imponibile"]), num=True), Action("type", "IVA", number(cog["iva"]), num=True),
        Action("pick", "La causale dei bonifici/mandati rispetta i requisiti del DM?", cog["causale_ok"]),
        Action("expect", "Totale", number(cog["costo_totale"])),
        Action("press", "Avanti", wait_s=SAVE_WAIT_S)]


# --- Hybrids (III.B): CT3Block2AD v3 "Intervento Ibridi", its own component's questions (portale.COMPONENT_LISTS) and CT3InterventoIbridiADModal
# v14; a factory made one saved by hand on M (2026-11-30). One unit per replaced heating generator, from its row, as a heat pump's. Electric heat pump
# and gas boiler only (outside_coverage). Never run by the filler.
HYBRID_NUMBERS = ("potenza_kw", "scop", "efficienza_stagionale", "gwp", "caldaia_kw", "rendimento")
HYBRID_BIOMASS_BOILER = hybrid_boiler_types(HYBRID_SYSTEMS[0])[1]
HYBRID_DEFAULTS = (("prequalificato", "NO"), ("alimentazione", "PdC elettrica"), ("inverter", "SI"))
HYBRID_PAGE_DEFAULTS = (("usi_specifici", "NO"),)
# The page's questions, as its component asks them, in its order; the share is its own number field (ANSWER_ADDS).
_HYBRID_QUESTIONS = tuple(COMPONENT_LISTS[HYBRID_STEP])
HYBRID_LABELS = {"sistema": _HYBRID_QUESTIONS[0], "funzioni": _HYBRID_QUESTIONS[1], "vincoli": _HYBRID_QUESTIONS[2], "usi": _HYBRID_QUESTIONS[3],
                 "uso": _HYBRID_QUESTIONS[4], "quota": ANSWER_ADDS[HYBRID_STEP][_HYBRID_QUESTIONS[3]]["SI"][0],
                 "prequalificato": "Il Generatore di Calore installato rientra nella lista degli apparecchi pre-qualificati?",
                 "potenza": "Potenza termica utile riscaldamento della PdC (kWt)", "caldaia": "Tipologia caldaia", "caldaia_kw": "Potenza termica Caldaia (kWt)",
                 "rendimento": "Rendimento termico utile"}
HYBRID_FUNCTIONS = COMPONENT_LISTS[HYBRID_STEP][HYBRID_LABELS["funzioni"]][0]


def hybrid_units(case):
    return [g for g in (case.get("ibrido") or {}).get("generatori") or [] if isinstance(g, dict)]


def hybrid_kw(case):
    """The heat pumps' power."""
    return sum((_num(g.get("potenza_kw")) or Decimal(0)) for g in hybrid_units(case))


def hybrid_asks_metering(case):
    """Whether the case must say "Contabilizzazione": over 200 kW of heat pump and boiler together (portale.HYBRID_METERING_OVER_KW: the page's own
    sum was never seen, so the larger reading)."""
    return hybrid_kw(case) + sum((_num(g.get("caldaia_kw")) or Decimal(0)) for g in hybrid_units(case)) > HYBRID_METERING_OVER_KW


def hybrid_case_problems(case, today):
    """What the hybrids page or its dialog would refuse (portale.hybrid_problems, the heat pump's minimums), and the dialog's own lists."""
    hyb = case.get("ibrido") or {}
    new, gone = hybrid_units(case), replaced(case, False)
    system, uses = hyb.get("sistema"), hyb.get("usi_specifici", "NO")
    out = []
    if not gone:
        out.append("a hybrid replaces the winter heating: no heating generator is 'oggetto di intervento' SI")
    if len(new) != len(gone):
        out.append("one new hybrid per replaced heating generator (each opens from the old one's row)")
    if system not in HYBRID_SYSTEMS:
        out.append(f"hybrid system not offered: {system!r}")
        return out + _works_problems(hyb, today)
    if system == HYBRID_SYSTEMS[1] and hyb.get("funzioni") not in HYBRID_FUNCTIONS:
        out.append("a bivalent hybrid: say whether the heat pump takes over the old generator's job (funzioni)")
    if system == HYBRID_SYSTEMS[2] and hyb.get("vincoli") not in ("SI", "NO"):
        out.append("an add-on heat pump: say whether the building is under architectural constraints (vincoli)")
    for g in new:
        kw, boiler_kw, eff = _num(g.get("potenza_kw")), _num(g.get("caldaia_kw")), _num(g.get("rendimento"))
        if g.get("tipologia") not in hybrid_heat_pump_types(system, uses):
            out.append(f"hybrid heat pump type not offered for this system: {g.get('tipologia')!r}")
            continue
        if kw is None or kw <= 0 or boiler_kw is None or boiler_kw <= 0 or eff is None:
            out.append("a hybrid needs the heat pump's power, the boiler's power and the boiler's efficiency")
            continue
        if kw >= 2000:
            out.append("a heat pump's power must stay under 2000 kW")
        if _air(g) and g.get("denominazione") not in hybrid_denominations(kw):
            out.append(f"hybrid Denominazione not offered at this power: {g.get('denominazione')!r}")
        if needs_gwp(g) and g.get("gwp") is None:
            out.append("this heat pump needs GWP")
        if g.get("scop") is None or g.get("efficienza_stagionale") is None:
            out.append("a heat pump needs SCOP and Efficienza stagionale")
        if g.get("caldaia") not in hybrid_boiler_types(system):
            out.append(f"hybrid boiler not offered for this system: {g.get('caldaia')!r}")
            continue
        # The dialog's own: a factory made heat pump over half its boiler, a boiler's efficiency under the minimum (these block "Salva").
        out += [f"hybrid dialog: {m}" for m in hybrid_problems(system, heat_pump_kw=kw, boiler_kw=boiler_kw, boiler=g["caldaia"], boiler_efficiency=eff)]
    if below_minimum(new):
        out.append("below the portal's minimum efficiency: hybrid heat pump " + ", ".join(map(str, below_minimum(new))))
    # The page's own (a bivalent one whose heat pump does not take over the old generator's job).
    out += [f"hybrid page: {m}" for m in hybrid_problems(system, functions=hyb.get("funzioni"))]
    if uses == "SI":
        if hyb.get("uso_energia") not in USI_SPECIFICI:
            out.append("usi specifici SI: 'Indicare l'uso dell'energia termica' is required")
        if not re.fullmatch(r"100|\d{1,2}", str(hyb.get("quota_altri_usi"))):
            out.append("usi specifici SI: 'Quota energia termica' is a whole number, 0 to 100 (Massimo 100)")
    if hyb.get("emissione") not in EMISSION_TYPES:
        out.append(f"Tipologia emissione not offered: {hyb.get('emissione')!r}")
    if _num(hyb.get("temperatura")) is None:
        out.append("hybrid: the fluid's temperature is required")
    elif _num(hyb["temperatura"]) > 45 and hyb.get("regolazione") not in REGULATION_TYPES:
        out.append("fluid over 45 °C: Tipologia regolazione is required")
    if hybrid_asks_metering(case) and hyb.get("contabilizzazione") not in ("SI", "NO"):
        out.append("over 200 kW: Contabilizzazione is required")
    return out + _works_problems(hyb, today)


# --- Biomass (III.C): CT3Block2AD v3 "Intervento Biomasse", CT3InterventoBiomasseADModal v11; saved by hand on drafts 2 and M ---------
BIOMASS_TYPES = ("Caldaia", "Stufa", "Termocamino")
BIOMASS_FEEDS = ("Manuale", "Automatica")
BIOMASS_NUMBERS = ("potenza_kw", "rendimento", "accumulo_dm3_kw", "pp", "co", "cot", "nox")
# RA §9.11: what a biomass generator may replace (natural gas and LPG only with a boiler, PP under 1: biomass_problems).
BIOMASS_REPLACES = ("Biomasse", "Carbone", "Olio combustibile", "Gasolio", "Gas naturale", "Gpl")
BIOMASS_DEFAULTS = (("prequalificato", "NO"), ("rifiuti", "NO"))
BIOMASS_PAGE_DEFAULTS = (("usi_specifici", "NO"), ("centrale_teleriscaldamento", "NO"))
OPEN_FIREPLACE = "Generatore a combustione - tipo camino aperto"


def _num(v):
    try:
        return Decimal(str(v))
    except ArithmeticError:
        return None


def biomass_boilers(case):
    return [g for g in (case.get("biomassa") or {}).get("generatori") or [] if isinstance(g, dict) and g.get("tipologia") == "Caldaia"]


def biomass_kw(case):
    return sum((_num(g.get("potenza_kw")) or Decimal(0)) for g in (case.get("biomassa") or {}).get("generatori") or [] if isinstance(g, dict))


def biomass_case_problems(case, today):
    """What the biomass page or its dialog would refuse, and what the decree refuses that the dialog lets through (portale.biomass_problems)."""
    bio = case.get("biomassa") or {}
    new, gone = [g for g in bio.get("generatori") or [] if isinstance(g, dict)], replaced(case, False)
    out = []
    if not gone:
        out.append("biomass replaces the winter heating: no heating generator is 'oggetto di intervento' SI")
    if len(new) != len(gone):
        out.append("one new biomass generator per replaced heating generator (each opens from the old one's row)")
    for i, g in enumerate(new):
        old = gone[i] if i < len(gone) else {}
        kind, kw, eff = g.get("tipologia"), _num(g.get("potenza_kw")), _num(g.get("rendimento"))
        if kind not in BIOMASS_TYPES:
            out.append(f"biomass generator type not offered: {kind!r}")
            continue
        if kw is None or kw <= 0 or eff is None:
            out.append("a biomass generator needs its power and efficiency")
            continue
        if old.get("alimentazione") not in BIOMASS_REPLACES:
            out.append("biomass replaces a generator on biomass, coal, fuel oil or diesel (gas or LPG only with a boiler)")
        if g.get("certificazione") != "SI":
            out.append("a biomass generator needs its certification (certificazione SI)")
        buffer = _num(g.get("accumulo_dm3_kw")) if g.get("accumulo_dm3_kw") not in (None, "") else None
        found = biomass_problems(kind, old.get("alimentazione"), kw, eff, buffer=buffer, particulate=_num(g.get("pp")),
                                 certified=g.get("certificazione", "SI"), biodegradable_waste=g.get("rifiuti", "NO"),
                                 feed_fuel=g.get("alimentazione", ""), replaced_type=old.get("tipologia", ""))
        out += [f"biomass dialog: {m}" for m in found if "certificazione" not in m and m != "non sono rispetti i requisiti del DM"]
        if kind == "Caldaia" and kw <= 500 and eff < 87 + kw.log10():  # RA §9.11.1 (a); the dialog's own check isn't shown
            out.append("a biomass boiler's efficiency is under 87 + log(Pn)")
        if kw > 500 and any(g.get(k) in (None, "") for k in ("co", "cot", "nox")):
            out.append("over 500 kW a biomass boiler needs CO, COT and NOx")
        if g.get("pp") in (None, ""):
            out.append("a biomass generator needs its primary particulate (PP)")
        allowed = BIOMASS_FUELS_BOILER if kind == "Caldaia" else BIOMASS_FUELS_STOVE
        if g.get("alimentazione") not in allowed:
            out.append(f"biomass fuel not offered for a {kind}: {g.get('alimentazione')!r}")
        if g.get("tipo_alimentazione") not in BIOMASS_FEEDS:
            out.append("a biomass generator needs Tipologia Alimentazione (Manuale or Automatica)")
    if bio.get("usi_specifici", "NO") == "SI":
        if bio.get("uso_energia") not in USI_SPECIFICI:
            out.append("usi specifici SI: 'Indicare l'uso dell'energia termica' is required")
        if not re.fullmatch(r"100|\d{1,2}", str(bio.get("quota_altri_usi"))):
            out.append("usi specifici SI: 'Quota energia termica' is a whole number, 0 to 100 (Massimo 100)")
    if bio.get("centrale_teleriscaldamento", "NO") == "SI":
        if bio.get("strumenti_certificati") != "SI":
            out.append("a district heating plant needs certified meters (strumenti_certificati SI)")
        if any(g.get("tipologia") != "Caldaia" for g in new):
            out.append("in a district heating plant only boilers")
    if biomass_boilers(case):
        if bio.get("emissione") not in EMISSION_TYPES:
            out.append(f"Tipologia emissione not offered: {bio.get('emissione')!r}")
        if _num(bio.get("temperatura")) is None:
            out.append("biomass with a boiler: the fluid's temperature is required")
        elif _num(bio["temperatura"]) > 45 and bio.get("regolazione") not in REGULATION_TYPES:
            out.append("fluid over 45 °C: Tipologia regolazione is required")
    if biomass_kw(case) > 2000:
        out.append("the biomass plant's total power must stay at 2000 kW at most")
    if biomass_kw(case) > 200 and bio.get("contabilizzazione") != "SI":
        out.append("over 200 kW the heat metering is required (Contabilizzazione SI)")
    if bio.get("iva_costo") == IVA_OPTIONS[1] and all(_num(bio.get(k)) is not None for k in ("costo_totale", "imponibile")) \
            and _num(bio["costo_totale"]) != _num(bio["imponibile"]):  # FormulaImponibile, seen live on F (2026-12-08)
        out.append("IVA not a cost: the biomass page wants the total cost equal to Imponibile "
                   "(L'imponibile non corrisponde ai costi dei singoli interventi dichiarati)")
    return out + _works_problems(bio, today)


# --- Solar thermal (III.D): CT3Block2AD v3 "Intervento Collettori Solari", CT3CollettoriSolariModal v7; saved by hand on drafts 2 and M ------
SOLAR_KINDS = ("Impianti solari termici factory made", "Piani", "Sottovuoto", "A concentrazione", "A tubi evacuati")
FACTORY_MADE = SOLAR_KINDS[0]
SOLAR_USES_OFFERED = ("Solo acqua calda sanitaria", "Acqua calda sanitaria e riscaldamento", "Solo riscaldamento", "Calore di processo a bassa temperatura",
                      "Calore di processo a media temperatura", "Teleriscaldamento")  # "solar cooling" NO
SOLAR_COOLING_USES = ("Solar cooling a bassa temperatura", "Solar cooling a media temperatura")  # SI: "Utilizzo" offers only these
# Solar cooling SI (CT3CollettoriSolariModal v7; seen 2026-11-29, not saved): a block after the collector's own fields. It repeats the collector's
# "Area lorda singolo collettore (m2)", "Numero totale di collettori" (not for factory made) and "Modello" (required), so the plan types the second
# copy (Action.nth). Its "Marca" is optional and unstarred while the collector's is starred: a lookup by label can't reach it, so it is left empty.
SOLAR_COOLING_LABELS = {"accumulo_caldo_l": "Accumuli termici di acqua calda (litri)", "integrativo": "Tipologia di Sistema di riscaldamento integrativo",
                        "integrativo_altro": "Specificare altro", "potenza_termica_kw": "Potenza termica", "macchina": "Macchina frigorifera utilizzata",
                        "potenza_frigorifera_kw": "Potenza frigorifera", "volumi_aria": "Volumi aria trattata", "accumulo_freddo_l": "Accumuli freddo (litri)",
                        "macchina_modello": "Modello"}
SOLAR_COOLING_REQUIRED = ("accumulo_caldo_l", "integrativo", "potenza_termica_kw", "macchina", "potenza_frigorifera_kw", "macchina_modello")
SOLAR_NUMBERS = ("area_m2", "numero", "qcol", "qsol", "area_impianto_m2", "apertura_m2", "numero_impianti", "ql", "collettori_per_impianto", "accumulo_l", "spesa")
SOLAR_DEFAULTS = (("prequalificato", "NO"),)
SOLAR_PAGE_DEFAULTS = (("usi_processo", "NO"), ("rete", "NO"))
SOLAR_MAX_M2, SOLAR_METERING_OVER_M2 = 2500, 100  # RA §9.12


def solar_unit_keys(g):
    """The numbers its dialog asks, by collector kind (the definition's show rules)."""
    if g.get("tipologia") == FACTORY_MADE:
        return ("area_impianto_m2", "apertura_m2", "numero_impianti", "ql", "collettori_per_impianto", "qcol", "accumulo_l", "spesa")
    return ("area_m2", "numero") + (("qsol",) if g.get("tipologia") == "A concentrazione" else ()) + ("qcol", "accumulo_l", "spesa")


def solar_area(g):
    """The dialog's "Superficie solare lorda impianto (m2)": one collector's gross area times their number (a factory-made system's times the
    systems)."""
    a, n = (("area_impianto_m2", "numero_impianti") if g.get("tipologia") == FACTORY_MADE else ("area_m2", "numero"))
    try:
        return Decimal(str(g[a])) * Decimal(str(g[n]))
    except (KeyError, ArithmeticError):
        return None


def solar_cooling_problems(g):
    """A collector with solar cooling: the block's required answers, and the decree's ratio the dialog checks (portale.solar_problems)."""
    out = [f"solar cooling: {k} is required" for k in SOLAR_COOLING_REQUIRED if g.get(k) in (None, "")]
    if g.get("integrativo") not in (None, "") and g.get("integrativo") not in CHOICES["solare.collettori.*.integrativo"]:
        out.append(f"solar cooling: integrativo not offered: {g.get('integrativo')!r}")
    if g.get("macchina") not in (None, "") and g.get("macchina") not in CHOICES["solare.collettori.*.macchina"]:
        out.append(f"solar cooling: macchina not offered: {g.get('macchina')!r}")
    for k in ("accumulo_caldo_l", "potenza_termica_kw", "potenza_frigorifera_kw", "volumi_aria", "accumulo_freddo_l"):
        if g.get(k) not in (None, "") and (_num(g[k]) is None or _num(g[k]) < 0):
            out.append(f"solar cooling: {k} must be a number")
    if _positive(g.get("potenza_frigorifera_kw")) and solar_area(g):
        out += [f"solar cooling: {p}" for p in solar_problems(solar_cooling="SI", gross_area_m2=solar_area(g), cooling_power_kw=_num(g["potenza_frigorifera_kw"]))]
    return out


def solar_case_problems(case, today):
    """What the solar page or its dialog would refuse, and the decree's limits it lets through (RA §9.12)."""
    sun = case.get("solare") or {}
    units = [g for g in sun.get("collettori") or [] if isinstance(g, dict)]
    out = []
    if not units:
        out.append("solar needs its collectors (Nuovo Collettore: 'Inserire almeno un generatore!')")
    if replaced(case, False) and not (_says_something(case.get("pdc")) or has_hybrids(case) or has_biomass(case) or has_district_heating(case)):
        out.append("solar replaces no generator: a heating generator is 'oggetto di intervento' SI with nothing that replaces it")
    for g in units:
        if g.get("tipologia") not in SOLAR_KINDS:
            out.append(f"solar collector type not offered: {g.get('tipologia')!r}")
            continue
        cooling = g.get("solar_cooling", "NO") == "SI"
        if g.get("utilizzo") not in (SOLAR_COOLING_USES if cooling else SOLAR_USES_OFFERED):
            out.append(f"solar use not offered{' with solar cooling' if cooling else ''}: {g.get('utilizzo')!r}")
        if cooling:
            out += solar_cooling_problems(g)
        if g.get("circolazione") not in ("Circolazione naturale", "Circolazione forzata"):
            out.append("solar needs Tipologia impianto solare (natural or forced circulation)")
        if g.get("prequalificato", "NO") == "NO" and g.get("solar_keymark") != "SI":
            out.append("Il collettore solare prefabbricato non è certificato.")  # (the dialog's own words, when Solar Keymark is NO)
        missing = [k for k in solar_unit_keys(g) if _num(g.get(k)) is None or _num(g.get(k)) < 0]
        if missing:
            out.append("solar collector numbers missing: " + ", ".join(missing))
        if g.get("installazione") not in ("Tetto piano", "Tetto a falde", "Facciata", "A terra", "Altro"):
            out.append("solar needs Tipo di installazione")
    area = sum((solar_area(g) or Decimal(0)) for g in units)
    if area > SOLAR_MAX_M2:
        out.append("solar's gross area is over 2500 m²")
    if area > SOLAR_METERING_OVER_M2 and sun.get("contabilizzazione") != "SI":
        out.append("over 100 m² of solar the heat metering is required (Contabilizzazione SI)")
    if _num(sun.get("quota_oltre_minimi")) is None:
        out.append("solar needs the share over the D.Lgs. 28/11 minimums (quota_oltre_minimi)")
    if "SI" in (sun.get("usi_processo", "NO"), sun.get("rete", "NO")):
        if not re.fullmatch(r"100|\d{1,2}", str(sun.get("quota_altri_usi"))):
            out.append("usi specifici SI: 'Quota energia termica' is a whole number, 0 to 100 (Massimo 100)")
        if sun.get("usi_processo") == "SI" and sun.get("uso_energia") not in USI_SPECIFICI:
            out.append("usi specifici SI: 'Indicare l'uso dell'energia termica' is required")
    if sun.get("emissione") not in EMISSION_TYPES:
        out.append(f"Tipologia emissione not offered: {sun.get('emissione')!r}")
    if _num(sun.get("temperatura")) is None:
        out.append("solar: the fluid's temperature is required")
    elif _num(sun["temperatura"]) > 45 and sun.get("regolazione") not in REGULATION_TYPES:
        out.append("fluid over 45 °C: Tipologia regolazione is required")
    return out + _works_problems(sun, today)


# --- Titolo II without dialogs: lighting (II.E) and building automation (II.F), CT3Block2AD "Intervento Relamping" and "Intervento BACS" (v3, v4
# since 2026-12-05), with section 1's "Sistema di illuminazione" (CT3Block1AD v2, shown with either of them, or nZEB). Seen on a made-up draft
# (2026-11-29); filled live on made-up D (2026-12-05): every label below filled and read back as it stands, the two read-only powers as expected.
# A tertiary building only (intervention_problems); a residential one refuses every Titolo II box.
LIGHTING_TYPES = CHOICES["impianto_esistente.illuminazione.tipologia"]
LIGHTING_LABELS = {"esistente_kw": "Potenza totale del sistema d'illuminazione esistente (kW)",
                   "minima_kw": "Potenza totale minima da norma adottando il sistema d'illuminazione esistente (kW)",  # with "(kW)" here, live
                   "tipologia": "Tipologia di illuminazione prevalente", "altro": "Specificare Altro"}
RELAMPING_KINDS, RELAMPING_USES = CHOICES["relamping.tipologia"], CHOICES["relamping.uso"]
RELAMPING_NUMBERS = ("superficie_interna_m2", "superficie_esterna_m2", "potenza_kw", "indice_resa_interna", "indice_resa_esterna", "efficienza_lm_w")
RELAMPING_LABELS = {
    "tipologia": "Tipologia", "uso": "Uso",
    "superficie_interna_m2": "Superficie utile interna soggetta ad intervento (m2)",
    "superficie_esterna_m2": "Superficie utile pertinenze esterne soggetta ad intervento (m2)",
    "pre": "Potenza totale del sistema d'illuminazione esistente prima dell'intervento (kW)",  # read only, from section 1
    "minima": "Potenza totale minima da norma adottando il sistema d'illuminazione esistente",  # read only, no "(kW)": definition and live (D)
    "potenza_kw": "Potenza totale del nuovo sistema d'illuminazione (kW)",
    "indice_resa_interna": "Indice resa cromatica lampade ad uso interno", "indice_resa_esterna": "Indice resa cromatica lampade ad uso esterno",
    "efficienza_lm_w": "Efficienza luminosa minima (lm/W)",
    "prodotto_ue": "Il componente utilzzato è prodotto nell'Unione Europea?",  # (sic)
}
# The lamps' compliance questions are SI/NO dropdowns, all required, with no label of their own (the page labels each "*"), their text in the block
# above: found by label they can't be, so the person answers them (NO is a refusal). As read live on D (2026-12-05), each element's key and its text;
# the third shows only when "Uso" takes in the outdoor areas. Picked by position (CT3.pickOption('*', 'SI', {n})) they read back: on the owner's
# word, the agent answered them on that made-up draft.
RELAMPING_COMPLIANCE = "Requisiti delle lampade"
RELAMPING_COMPLIANCE_QUESTIONS = {
    "certificazioneFotometricaSicurezzaCE": "Le lampade sono certificate da laboratori accreditati anche per quanto riguarda le caratteristiche fotometriche "
    "(solido fotometrico, resa cromatica, flusso luminoso, efficienza), nonché per la loro conformità ai criteri di sicurezza e di compatibilità "
    "elettromagnetica previsti dalle norme tecniche vigenti e recanti la marcatura CE?",
    "conformitaRegolamentiUeUniCei": "I sistemi di illuminazione rispettano i requisiti minimi definiti dai regolamenti UE 2017/1369 e dai regolamenti "
    "comunitari emanati ai sensi della direttiva 2009/125/CE e successive modifiche di cui alla Direttiva 2012/27/UE i requisiti normativi d'impianto "
    "previsti dalle norme UNI e CEI vigenti?",
    "conformitaInquinamentoLuminosoSicurezza": "I sistemi di illuminazione esterni o emittenti verso l'esterno sono realizzati in conformità alla normativa "
    "sull'inquinamento luminoso e sulla sicurezza",
}
RELAMPING_MAX_RATIO = Decimal("0.5")  # new power / minimum by the norm: over it "Attenzione il rapporto ... deve essere inferiore a 0,5" (formula: > 0.5)
BACS_SYSTEMS = CHOICES["bacs.sistemi"]
BACS_LABELS = {"classe_b": "Le tecnologie installate afferiscono almeno alla classe B della Norma UNI EN ISO 52120-1 e successive modifiche o integrazioni?",
               "sistemi": "L'intervento ha interessato i seguenti sistemi?",
               "prodotto_ue": "il componente utilzzato è prodotto nell'Unione Europea?"}  # (sic, lower-case "il")
EXPENSE = "Spesa prevista per l'intervento (€)"  # both pages' cost: the case's `costo_totale`, as the other pages'


def relamping_sides(rel):
    """(indoor, outdoor): which areas and colour-rendering indices the page asks for this use."""
    use = rel.get("uso")
    return use in (RELAMPING_USES[0], RELAMPING_USES[2]), use in (RELAMPING_USES[1], RELAMPING_USES[2])


def _positive(v):
    n = _num(v)
    return n is not None and n > 0


def lighting_problems(case):
    """Section 1's "Sistema di illuminazione": all three required."""
    light = (case.get("impianto_esistente") or {}).get("illuminazione")
    light = light if isinstance(light, dict) else {}
    out = [f"Anagrafica Impianto Esistente: the existing lighting needs {k} (kW, above 0)" for k in ("esistente_kw", "minima_kw") if not _positive(light.get(k))]
    if light.get("tipologia") not in LIGHTING_TYPES:
        out.append(f"Tipologia di illuminazione prevalente not offered: {light.get('tipologia')!r}")
    elif light["tipologia"] == "Altro" and not str(light.get("altro") or "").strip():
        out.append("the existing lighting is 'Altro': say what it is (Specificare Altro)")
    return out


def relamping_case_problems(case, today):
    """What the relamping page would refuse (II.E): the decree's minimums as the page checks them, and the costs."""
    rel = case.get("relamping") or {}
    light = (case.get("impianto_esistente") or {}).get("illuminazione")
    light = light if isinstance(light, dict) else {}
    out = []
    if rel.get("tipologia") not in RELAMPING_KINDS:
        out.append(f"relamping: Tipologia not offered: {rel.get('tipologia')!r}")
    if rel.get("uso") not in RELAMPING_USES:
        out.append(f"relamping: Uso not offered: {rel.get('uso')!r}")
    indoor, outdoor = relamping_sides(rel)
    for side, area, index, floor in ((indoor, "superficie_interna_m2", "indice_resa_interna", 80), (outdoor, "superficie_esterna_m2", "indice_resa_esterna", 60)):
        if not side:
            continue
        if not _positive(rel.get(area)):
            out.append(f"relamping needs {area} (m², above 0)")
        if _num(rel.get(index)) is None:
            out.append(f"relamping needs {index}")
        elif _num(rel[index]) <= floor:
            out.append(f"relamping: {index} must be above {floor} (Il valore inserito non rispetta i requisiti del Decreto)")
    building = _num((case.get("edificio") or {}).get("superficie_utile_m2")) if isinstance(case.get("edificio"), dict) else None
    if indoor and building and _positive(rel.get("superficie_interna_m2")) and _num(rel["superficie_interna_m2"]) > building:
        out.append("relamping: the indoor area treated is larger than the building's (Superficie utile calpestabile)")
    if _num(rel.get("efficienza_lm_w")) is None:
        out.append("relamping needs efficienza_lm_w")
    elif _num(rel["efficienza_lm_w"]) < 80:
        out.append("relamping: luminous efficacy under 80 lm/W (Il valore inserito non rispetta i requisiti del Decreto)")
    if rel.get("prodotto_ue") not in ("SI", "NO"):
        out.append("relamping: say whether the lamps are made in the EU (prodotto_ue SI or NO)")
    if not _positive(rel.get("potenza_kw")):
        out.append("relamping needs the new system's power, potenza_kw (above 0)")
    elif _positive(light.get("minima_kw")) and _num(rel["potenza_kw"]) / _num(light["minima_kw"]) > RELAMPING_MAX_RATIO:
        out.append("relamping: new power / minimum power by the norm must not be over 0,5")
    return out + _works_problems(rel, today)


def bacs_case_problems(case, today):
    """What the BACS page would refuse (II.F): class B, the systems, the costs."""
    bacs = case.get("bacs") or {}
    out = []
    if bacs.get("classe_b") != "SI":
        out.append("BACS: the technologies must reach class B of UNI EN ISO 52120-1 (Non è possibile procedere con il valore selezionato)")
    if bacs.get("sistemi") not in BACS_SYSTEMS:
        out.append(f"BACS: L'intervento ha interessato i seguenti sistemi? not offered: {bacs.get('sistemi')!r}")
    if bacs.get("prodotto_ue") not in ("SI", "NO"):
        out.append("BACS: say whether the components are made in the EU (prodotto_ue SI or NO)")
    return out + _works_problems(bacs, today)


# --- Section 1's "Anagrafica Involucro Esistente" (CT3Block1AD v2, component GestioneInvolucro): the existing roofs, floors, walls and windows,
# each through its own dialog (CT3Anagrafica{Coperture,Solaio,Parete,Chiusura}Modal v5, CT3DettaglioCoperturaModal v5; labels in
# ../reference/inventari/gse-ct3-def-dialoghi-involucro.txt). Envelope works or nZEB need at least one roof (each with at least one
# "Dettaglio Copertura"), one floor and one wall; windows, shading or nZEB at least one window. The dialogs were opened and read on
# 2026-11-29; the filler has never filled them on screen: offline until a live run.
ENVELOPE_DIALOGS = {"copertura": "Nuova Copertura", "dettaglio": "Nuovo Dettaglio Copertura", "solaio": "Nuovo Solaio", "parete": "Nuova Parete",
                    "chiusura": "Nuova Chiusura"}
ENVELOPE_SAVE = "Avanti"  # section-1 dialogs save with "Avanti" (portale.DIALOG_SAVE_BUTTONS)
SEVERAL_ROOF_KINDS = "Sono presenti più tipologie costruttive nel sistema di copertura?"
ROOF_LABELS = {"oggetto_di_intervento": "La copertura sarà oggetto di intervento?", "tipologia": "Tipologia di copertura", "altro": "Altro"}
ROOF_DETAIL_LABELS = {"spessore_cm": "Spessore totale (cm)", "superficie_m2": "Estensione della superficie (m2)",
                      "trasmittanza": "Valore di trasmittanza pre-intervento (W/m2K)"}
FLOOR_LABELS = {"oggetto_di_intervento": "Il solaio sarà oggetto di intervento?", "tipologia_solaio": "Tipologia Solaio",
                "tipo": "Indicare tipologia di solaio", "altro": "Altro", **ROOF_DETAIL_LABELS}
WALL_LABELS = {"oggetto_di_intervento": "La parete sarà oggetto di intervento?", "orientamento": "Orientamento Parete", "tipologia": "Tipologia di Parete",
               "altro": "Altro", "separazione": "E' un elemento di separazione con l'ambiente esterno o con locali interni non climatizzati?", **ROOF_DETAIL_LABELS}
WINDOW_LABELS = {"numero": "Numero chiusure trasparenti", "oggetto_di_intervento": "La chiusura trasparente sarà oggetto di intervento?",
                 "intervento": "A quale intervento sarà soggetto?", "larghezza_cm": "Larghezza (cm)", "altezza_cm": "Altezza (cm)",
                 "telaio": "Tipologia telaio", "altro": "Altro", "vetro": "Tipologia vetro", "trasmittanza": "Valore di trasmittanza pre-intervento (W/m2K)"}
ENVELOPE_NUMBERS = ("spessore_cm", "superficie_m2", "trasmittanza")


def _records(case, kind):
    env = case.get("involucro_esistente") or {}
    return [r for r in env.get(kind) or [] if isinstance(r, dict)]


def envelope_problems(case):
    """What "Anagrafica Involucro Esistente" would refuse ([] when the case needs no envelope)."""
    opaque, windows = needs_envelope(case)
    env = case.get("involucro_esistente") or {}
    out = []

    def one(where, rec, labels, numbers, choices):
        for k in numbers:
            if not _positive(rec.get(k)):
                out.append(f"{where}: {labels[k]} is required (above 0)")
        for k, path in choices:
            if rec.get(k) not in CHOICES[path]:
                out.append(f"{where}: {labels[k]} not offered: {rec.get(k)!r}")
        if any(rec.get(k) == "Altro" for k, _ in choices) and not str(rec.get("altro") or "").strip():
            out.append(f"{where}: 'Altro' needs its description")
    if opaque:
        roofs = _records(case, "coperture")
        if not roofs:
            out.append("Anagrafica Involucro Esistente: per proseguire è necessario aggiungere almeno una copertura")
        if env.get("piu_tipologie_copertura") not in ("SI", "NO"):
            out.append(f"Anagrafica Involucro Esistente: {SEVERAL_ROOF_KINDS} SI or NO")
        elif env["piu_tipologie_copertura"] == "NO" and len(roofs) > 1:
            out.append("Non è possibile inserire più di una copertura se non sono presenti più tipologie costruttive nel sistema di copertura.")
        for i, r in enumerate(roofs, 1):
            one(f"copertura {i}", r, ROOF_LABELS, (), (("oggetto_di_intervento", "involucro_esistente.coperture.*.oggetto_di_intervento"),
                                                     ("tipologia", "involucro_esistente.coperture.*.tipologia")))
            details = [d for d in r.get("dettagli") or [] if isinstance(d, dict)]
            if not details:
                out.append(f"copertura {i}: è necessario inserire almeno un dettaglio copertura")
            for j, d in enumerate(details, 1):
                one(f"copertura {i}, dettaglio {j}", d, ROOF_DETAIL_LABELS, ENVELOPE_NUMBERS, ())
        floors, walls = _records(case, "solai"), _records(case, "pareti")
        if not floors:
            out.append("Anagrafica Involucro Esistente: per proseguire è necessario aggiungere almeno un solaio")
        if not walls:
            out.append("Anagrafica Involucro Esistente: per proseguire è necessario aggiungere almeno una parete")
        for i, f in enumerate(floors, 1):
            one(f"solaio {i}", f, FLOOR_LABELS, ENVELOPE_NUMBERS, tuple((k, f"involucro_esistente.solai.*.{k}") for k in ("oggetto_di_intervento", "tipologia_solaio", "tipo")))
        for i, w in enumerate(walls, 1):
            one(f"parete {i}", w, WALL_LABELS, ENVELOPE_NUMBERS,
                tuple((k, f"involucro_esistente.pareti.*.{k}") for k in ("oggetto_di_intervento", "orientamento", "tipologia", "separazione")))
    if windows:
        wins = _records(case, "chiusure")
        if not wins:
            out.append("Anagrafica Involucro Esistente: per proseguire è necessario aggiungere almeno una chiusura trasparente")
        for i, w in enumerate(wins, 1):
            one(f"chiusura {i}", w, WINDOW_LABELS, ("numero", "larghezza_cm", "altezza_cm", "trasmittanza"),
                tuple((k, f"involucro_esistente.chiusure.*.{k}") for k in ("oggetto_di_intervento", "telaio", "vetro")))
            if w.get("oggetto_di_intervento") == "SI" and w.get("intervento") not in CHOICES["involucro_esistente.chiusure.*.intervento"]:
                out.append(f"chiusura {i}: {WINDOW_LABELS['intervento']} not offered: {w.get('intervento')!r}")
            if _positive(w.get("numero")) and _num(w["numero"]) != int(_num(w["numero"])):
                out.append(f"chiusura {i}: the number of windows is a whole number")
    return out


# --- II.D nZEB (CT3Block2AD v4 "Intervento nZEB") and the "Intervento APE & DE" step the portal adds after it. Seen and saved by hand on a
# made-up draft (2026-11-29, zone D, 500 m², 1.500 m³); labels from the definition. Offline until a live run.
NZEB_LABELS = {
    "nzeb": "L'edificio, così come ristrutturato/riqualificato, rispetta la classificazione di \"edificio a energia quasi zero\"",
    "demolizione": "L'edificio oggetto d'intervento è soggetto a demolizione e ricostruzione?",
    "ape_nzeb": "L'Attestato di Prestazione Energetica (APE) riporta la classificazione di \"edificio a energia quasi zero\"?",
    "prodotto_ue": "Il componente utilzzato è prodotto nell'Unione Europea?",  # (sic)
    "quota_acs_rinnovabile": "Percentuale di copertura del fabbisogno di Acqua Calda Sanitaria da fonte rinnovabile",
    "quota_rinnovabile": "Percentuale di copertura del fabbisogno energetico da fonte rinnovabile",
    "superficie_pre": "Superficie utile immobile pre-intervento (m2)",  # read only, the building's
    "superficie_post_m2": "Superficie utile immobile post-intervento (m2)",
    "volume_pre": "Volume pre-intervento (m3)",  # read only, the building's
    "volume_post_m3": "Volume post-intervento (m3)",
    "costo_totale": "Spesa ammissibile sostenuta",
    "costo_unitario": "Costo unitario (€/m2)",
}
NZEB_MAX_VOLUME_GROWTH = Decimal("1.25")  # errorVolume: post > pre × 1,25 (seen: 2.000 on 1.500 refused, 1.875 passes)
APE_LABELS = {
    "diagnosi_pre": "È stata eseguita la Diagnosi Energetica PRE - INTERVENTO?",
    "ape_post": "È stato redatto l'Attestato di Prestazione Energetica (APE) POST - INTERVENTO?",
    "epgl_ante": "Valore dell'Epgl ante operam (kWh/m2)", "classe_ante": "Valore della classe energetica ante operam",
    "epgl_post": "Valore dell'Epgl post operam (kWh/m2)", "classe_post": "Valore della classe energetica post operam",
    "costo_diagnosi": "Costo Diagnosi Energetica", "costo_ape": "Costo APE", "costo_totale": "Costo totale dell'intervento",
}
ENERGY_CLASSES = ("A4", "A3", "A2", "A1", "B", "C", "D", "E", "F", "G")  # free text on the page; the APE's own classes, so a slip shows here


def _building_number(case, key):
    b = case.get("edificio")
    return _num(b.get(key)) if isinstance(b, dict) else None


def nzeb_case_problems(case, today):
    """What the nZEB page would refuse (II.D): every requirement answered SI, the shares, the areas and the volume, the costs."""
    nz = case.get("nzeb") or {}
    out = []
    for k in ("nzeb", "ape_nzeb"):
        if nz.get(k) != "SI":
            out.append(f"nZEB: {NZEB_LABELS[k]} must be SI (the building is not an nZEB otherwise)")
    for k in ("demolizione", "prodotto_ue"):
        if nz.get(k) not in ("SI", "NO"):
            out.append(f"nZEB: {k} SI or NO")
    if nz.get("demolizione") == "SI":  # RA §9.4.1: only a public administration's building may be demolished and rebuilt
        out.append("nZEB: demolition and reconstruction is for a public administration's building only")
    for k in ("quota_acs_rinnovabile", "quota_rinnovabile"):
        if _num(nz.get(k)) is None or not 0 <= _num(nz[k]) <= 100:
            out.append(f"nZEB needs {k}, a percentage from 0 to 100")
    for k in ("superficie_post_m2", "volume_post_m3"):
        if not _positive(nz.get(k)):
            out.append(f"nZEB needs {k} (above 0)")
    pre = _building_number(case, "volume_netto_m3")  # the page's "Volume pre-intervento", from the building (1.500 seen)
    if pre and _positive(nz.get("volume_post_m3")) and _num(nz["volume_post_m3"]) > pre * NZEB_MAX_VOLUME_GROWTH:
        out.append("nZEB: l'incremento volumetrico è maggiore del 25% (L'istanza di incentivazione non rispetta i requisiti minimi previsti dal D.M.)")
    if not _positive(nz.get("costo_totale")):
        out.append("nZEB needs the expense, costo_totale (Spesa ammissibile sostenuta, above 0)")
    return out + _works_problems(nz, today)


def ape_case_problems(case):
    """What "Intervento APE & DE" would refuse: the audit before and the APE after are both required ("non rispetta i requisiti minimi"),
    the Epgl values and classes, the two costs and their report."""
    ape = case.get("ape_de") or {}
    out = [f"APE & DE: {APE_LABELS[k]} must be SI (L'istanza di incentivazione non rispetta i requisiti minimi previsti dal D.M.)"
           for k in ("diagnosi_pre", "ape_post") if ape.get(k) != "SI"]
    out += [f"APE & DE needs {k} (kWh/m², above 0)" for k in ("epgl_ante", "epgl_post") if not _positive(ape.get(k))]
    out += [f"APE & DE: {k} is not an energy class ({', '.join(ENERGY_CLASSES)}): {ape.get(k)!r}" for k in ("classe_ante", "classe_post")
            if str(ape.get(k) or "").strip().upper() not in ENERGY_CLASSES]
    out += [f"APE & DE needs {k} (above 0)" for k in ("costo_diagnosi", "costo_ape") if not _positive(ape.get(k))]
    if ape.get("iva_costo") not in IVA_OPTIONS:
        out.append("APE & DE, Rendicontazione costi: choose one of the two IVA options")
    if all(_positive(ape.get(k)) for k in ("costo_diagnosi", "costo_ape")) and all(k in ape for k in ("imponibile", "iva")):
        out += [f"APE & DE: {p}" for p in cost_report_problems(_num(ape["costo_diagnosi"]) + _num(ape["costo_ape"]), ape["imponibile"], ape["iva"])]
    if ape.get("causale_ok") != "SI":
        out.append("APE & DE: the transfer wording must meet the decree (causale SI), or the request fails")
    return out


# --- EV chargers (II.G): CT3Block2AD v4 "Intervento Colonnine" and CT3InterventoColonnineADModal v8 (labels read on 2026-11-29; the page filled on
# building 2 up to its three declarations, which are the person's; one charger saved). Never filled by the filler.
CHARGER_LABELS = {"utenze": "Il Soggetto Responsabile è titolare di utenze in:", "pubblica": "L'infrastruttura di ricarica installata ha destinazione pubblica?",
                  "pod": "Codice POD", "pod_dedicato": "Il POD avrà un uso dedicato alla sola colonnina?",
                  "connessione": "Tipo di Connessione", "prequalificato": "Apparecchio Pre-Qualificato", "marca": "Marca", "modello": "Modello",
                  "codice_prodotto": "Codice Prodotto", "potenza_kw": "Potenza massima infrastruttura di ricarica [kW]",
                  "punti": "N°punti di ricarica in connessione {} con Potenza inferiore a 22 kW", "spesa": "Spesa ammissibile sostenuta"}
CHARGER_DECLARATIONS = "Si prega di accettare tutte le dichiarazioni."  # the info line above the three boxes (smart; mode 3 or 4; DM 37/2008)
CHARGER_MIN_KW, CHARGER_POINTS_UP_TO_KW = Decimal("7.4"), 22
CHARGER_VOLTAGES, CHARGER_CONNECTIONS = ("Bassa tensione", "Media tensione"), ("Monofase", "Trifase")
POD = re.compile(r"IT\d{3}E\d{8}")  # the supply point's code on the electricity bill


def _chargers(case):
    return [g for g in (case.get("colonnine") or {}).get("colonnine") or [] if isinstance(g, dict)]


def charger_case_problems(case, today):
    """What the charger page or its dialog would refuse (II.G); the three declarations are the person's, ticked on the page."""
    col = case.get("colonnine") or {}
    out = []
    if col.get("utenze") not in CHARGER_VOLTAGES:
        out.append(f"chargers: the supply is Bassa tensione or Media tensione, not {col.get('utenze')!r}")
    for k in ("destinazione_pubblica", "pod_dedicato"):
        if col.get(k) not in ("SI", "NO"):
            out.append(f"chargers: {k} is SI or NO")
    if not POD.fullmatch(re.sub(r"\s", "", str(col.get("pod") or "")).upper()):
        out.append("chargers: Codice POD is IT, three digits, E, eight digits (from the electricity bill)")
    units = _chargers(case)
    if not units:
        out.append("chargers: Inserire almeno una colonnina!")
    for g in units:
        kw = _num(g.get("potenza_kw"))
        if g.get("connessione") not in CHARGER_CONNECTIONS or g.get("prequalificato") not in ("SI", "NO"):
            out.append("a charger needs its connection (Monofase or Trifase) and whether it is pre-qualified (SI or NO)")
        if kw is None or kw < CHARGER_MIN_KW:
            out.append("charger: La potenza minima deve essere maggiore o uguale a 7,4 kW")
        elif kw <= CHARGER_POINTS_UP_TO_KW and not re.fullmatch(r"[1-9]\d{0,2}", str(g.get("punti"))):
            out.append("a charger up to 22 kW needs its number of charging points (a whole number)")
        for k in ("marca", "modello", "codice_prodotto"):
            if not str(g.get(k) or "").strip():
                out.append(f"a charger needs {k}")
        if not _positive(g.get("spesa")):
            out.append("a charger needs its eligible expense (spesa, above 0)")
    return out + _works_problems(col, today)


def _charger_page(col):
    """II.G: dates, the supply, the three declarations (the person's: a hand-off), public use, POD, one dialog per charger from "Nuova Colonnina"
    (saved with "Avanti"), then the costs. Its "Incentivo" is the server's, never above the heat pump's (portale.capped_by_heat_pump)."""
    cal, L = date_entry_method("section 2"), CHARGER_LABELS
    s = [Action("date", "Data Conclusione intervento", col["fine_lavori"], method=cal),
         Action("date", "Data effettuazione ultimo pagamento", col["ultimo_pagamento"], method=cal),
         Action("pick", L["utenze"], col["utenze"]),
         Action("handoff", CHARGER_DECLARATIONS, reason="tick the three declarations on the charger (smart device; mode 3 or 4, CEI EN 61851; DM 37/2008 "
                "conformity): they are the person's to make", done_if={"ticked": 3}),
         Action("pick", L["pubblica"], col["destinazione_pubblica"]),
         Action("type", L["pod"], re.sub(r"\s", "", str(col["pod"])).upper()),
         Action("pick", L["pod_dedicato"], col["pod_dedicato"])]
    for i, g in enumerate(_chargers({"colonnine": col})):
        inner = [Action("pick", L["connessione"], g["connessione"]), Action("pick", L["prequalificato"], g["prequalificato"]),
                 Action("type", L["marca"], str(g["marca"]).strip()), Action("type", L["modello"], str(g["modello"]).strip()),
                 Action("type", L["codice_prodotto"], str(g["codice_prodotto"]).strip()),
                 Action("type", L["potenza_kw"], number(g["potenza_kw"]), num=True)]
        if Decimal(str(g["potenza_kw"])) <= CHARGER_POINTS_UP_TO_KW:
            inner.append(Action("type", L["punti"].format(g["connessione"].lower()), str(g["punti"]), num=True))
        inner.append(Action("type", L["spesa"], number(g["spesa"]), num=True))
        s.append(Action("dialog", "Nuova Colonnina", method="button", save="Avanti", actions=inner, wait_s=DIALOG_SAVE_WAIT_S, nth=i))
    return s + [
        Action("type", "Costo totale dell'intervento", number(col["costo_totale"]), num=True),
        Action("pick", "Selezionare una tra le due seguenti opzioni:", col["iva_costo"]),
        Action("type", "Imponibile", number(col["imponibile"]), num=True), Action("type", "IVA", number(col["iva"]), num=True),
        Action("pick", "La causale dei bonifici/mandati rispetta i requisiti del DM?", col["causale_ok"]),
        Action("expect", "Totale", number(col["costo_totale"])),
        Action("press", "Avanti", wait_s=SAVE_WAIT_S)]


# --- Photovoltaics (II.H): CT3Block2AD v4 "Intervento FTV", CT3InterventoHFTVADModalModuli v4 and …ModalInverter v5 (read 2026-11-29; on building 2
# the page and one module were saved, 20 kW on € 40.000 -> € 6.000, the inverter dialog read and closed). Never filled by the filler.
PV_LABELS = {"autoconsumo": "L'impianto è realizzato in assetto di autoconsumo", "accumulo": "E' stato installato un sistema di accumulo",
             "disponibile": "Potenza disponibile sul punto di prelievo su cui viene connesso l'impianto FTV",
             "ce": "I moduli fotovoltaici e gli inverter costituenti l’impianto sono esclusivamente di nuova costruzione, dotati di marcatura CE in conformità alla Direttiva 2014/35/UE",
             "kwh": "Capacità del sistema di accumulo (kWh)", "spesa_accumulo": "Spesa ammissibile sostenuta"}
PV_MODULE_LABELS = {"registro": "I moduli fotovoltaici sono iscritti al registro di cui all'articolo 12 del decreto-legge 9 dicembre 2023, n. 181?",
                    "tipologia": "Tipologia di Modulo", "modello": "Modello", "marca": "Marca", "potenza_w": "Potenza del singolo Modulo (W)",
                    "numero": "Numero Moduli installati", "resistenza_pa": "Resistenza al carico (PA)", "spesa": "Spesa ammissibile sostenuta",
                    "garanzia_90": "Dispongono di garanzia di rendimento minimo pari almeno al 90% dopo i primi 10 anni di vita",
                    "coefficiente": "Coefficiente di perdita di potenza con la temperatura (%/°C)"}
PV_INVERTER_LABELS = {"marca": "Marca", "modello": "Modello", "potenza_kw": "Potenza Inverter (kW)", "numero": "Numero Inverter installati",
                      "efficienza_97": "Gli inverter dispongono di garanzia di rendimento europeo pari ad almeno il 97%?"}
PV_MODULE_TYPES = ("Monocristallini", "Policristallini", "Film Sottile")  # (the fourth, "Altro (30 caratteri)", opens a field never seen)
PV_MIN_LOAD_PA, PV_MIN_COEFFICIENT = 5400, Decimal("-0.37")


def _modules(pv):
    return [m for m in (pv or {}).get("moduli") or [] if isinstance(m, dict)]


def pv_kw(pv):
    """"Potenza totale impianto FTV (kW)": the modules' W × number, in kW, two decimals (the page's own rounding)."""
    return (sum((Decimal(str(m["potenza_w"])) * Decimal(str(m["numero"])) for m in _modules(pv)), Decimal(0)) / 1000).quantize(Decimal("0.01"))


def pv_cost(pv):
    """"Costo totale dell'intervento FTV": computed by the page, the modules' expense plus the storage's."""
    return sum((Decimal(str(m["spesa"])) for m in _modules(pv)), Decimal(0)) + (Decimal(str(pv.get("spesa_accumulo") or 0)) if pv.get("accumulo") == "SI" else 0)


def pv_case_problems(case, today):
    """What the PV page or its dialogs would refuse (II.H): the requirements (autoconsumo, new CE parts, 90 % and 97 % warranties, 5.400 Pa,
    -0,37 %/°C), every module on the same register, an inverter on every module, the power 2–1.000 kW within the supply point's."""
    pv = case.get("fotovoltaico") or {}
    out = []
    for k, what in (("autoconsumo", "self-consumption"), ("componenti_nuovi_ce", "new CE-marked modules and inverters")):
        if pv.get(k) != "SI":
            out.append(f"PV: {what} must be SI (Non sono rispettati i requisiti del DM)")
    if pv.get("accumulo") not in ("SI", "NO"):
        out.append("PV: accumulo is SI or NO")
    elif pv.get("accumulo") == "SI" and not (_positive(pv.get("capacita_accumulo_kwh")) and _positive(pv.get("spesa_accumulo"))):
        out.append("PV with storage needs its capacity (kWh) and its eligible expense")
    if not _positive(pv.get("potenza_disponibile_kw")):
        out.append("PV needs the power available at the supply point (kW, above 0)")
    modules = _modules(pv)
    if not modules:
        out.append("PV: Impossibile procedere senza inserire moduli")
        return out + _works_problems(pv, today)
    complete = True
    for m in modules:
        if m.get("registro") not in CHOICES["fotovoltaico.moduli.*.registro"] or m.get("tipologia") not in PV_MODULE_TYPES:
            out.append(f"PV module: register or type not offered: {m.get('registro')!r}, {m.get('tipologia')!r}")
        if not all(_positive(m.get(k)) for k in ("potenza_w", "numero", "spesa")):
            out.append("a PV module needs its power (W), its number and its eligible expense")
            complete = False
        if not re.fullmatch(r"[1-9]\d{0,5}", str(m.get("numero"))):
            out.append("a PV module's number is a whole number")
            complete = False
        for k in ("marca", "modello"):
            if not str(m.get(k) or "").strip():
                out.append(f"a PV module needs {k}")
        if _num(m.get("resistenza_pa")) is None or _num(m["resistenza_pa"]) < PV_MIN_LOAD_PA:
            out.append("PV module: Valore minimo ammesso pari a 5.400 (Resistenza al carico)")
        if _num(m.get("coefficiente")) is None or _num(m["coefficiente"]) < PV_MIN_COEFFICIENT:
            out.append("PV module: Valore minimo ammesso -0,37 (Coefficiente di perdita di potenza)")
        if m.get("garanzia_90") != "SI":
            out.append("PV module: the 90 % output warranty after 10 years must be SI (Non sono rispettati i requisiti del DM)")
        inverters = [v for v in m.get("inverter") or [] if isinstance(v, dict)]
        if not inverters:
            out.append("PV: I seguenti inverter non sono collegati ad un modulo fotovoltaico (every module needs its inverter)")
        for v in inverters:
            if not (_positive(v.get("potenza_kw")) and re.fullmatch(r"[1-9]\d{0,3}", str(v.get("numero"))) and str(v.get("marca") or "").strip()
                    and str(v.get("modello") or "").strip()):
                out.append("a PV inverter needs its brand, model, power (kW) and number")
            if v.get("efficienza_97") != "SI":
                out.append("PV inverter: the 97 % European efficiency must be SI (Non sono rispettati i requisiti del DM)")
    out += [f"PV: {p}" for p in pv_register_problems([m.get("registro") for m in modules])]
    if complete and _positive(pv.get("potenza_disponibile_kw")):
        out += [f"PV: {p}" for p in pv_power_problems(pv_kw(pv), Decimal(str(pv["potenza_disponibile_kw"])))]
    if complete:  # (the page's own total, not typed)
        pv = {**pv, "costo_totale": pv_cost(pv)}
    return out + _works_problems(pv, today)


def _pv_page(pv):
    """II.H: dates, the four questions, every module from "Nuovo Modulo Fotovoltaico", then each module's inverters from its own row menu, from the
    last module back to the first (an inverter's row should not move an earlier module's menu: not seen), the storage, then the costs (no total
    cost to type: the page adds the expenses). Its "Incentivo Totale" is the server's, never above the heat pump's."""
    cal, L, M, V = date_entry_method("section 2"), PV_LABELS, PV_MODULE_LABELS, PV_INVERTER_LABELS
    s = [Action("date", "Data Conclusione intervento", pv["fine_lavori"], method=cal),
         Action("date", "Data effettuazione ultimo pagamento", pv["ultimo_pagamento"], method=cal),
         Action("pick", L["autoconsumo"], pv["autoconsumo"]), Action("pick", L["accumulo"], pv["accumulo"]),
         Action("type", L["disponibile"], number(pv["potenza_disponibile_kw"]), num=True), Action("pick", L["ce"], pv["componenti_nuovi_ce"])]
    modules, n = _modules(pv), 0
    for m in modules:
        inner = [Action("pick", M["registro"], m["registro"]), Action("pick", M["tipologia"], m["tipologia"]),
                 Action("type", M["modello"], str(m["modello"]).strip()), Action("type", M["marca"], str(m["marca"]).strip()),
                 Action("type", M["potenza_w"], number(m["potenza_w"]), num=True), Action("type", M["numero"], str(m["numero"]), num=True),
                 Action("type", M["resistenza_pa"], number(m["resistenza_pa"]), num=True), Action("type", M["spesa"], number(m["spesa"]), num=True),
                 Action("pick", M["garanzia_90"], m["garanzia_90"]), Action("type", M["coefficiente"], number(m["coefficiente"]), num=True)]
        s.append(Action("dialog", "Nuovo Modulo Fotovoltaico", method="button", save="Avanti", actions=inner, wait_s=DIALOG_SAVE_WAIT_S, nth=n))
        n += 1
    for i in reversed(range(len(modules))):
        for v in modules[i]["inverter"]:
            inner = [Action("type", V["marca"], str(v["marca"]).strip()), Action("type", V["modello"], str(v["modello"]).strip()),
                     Action("type", V["potenza_kw"], number(v["potenza_kw"]), num=True), Action("type", V["numero"], str(v["numero"]), num=True),
                     Action("pick", V["efficienza_97"], v["efficienza_97"])]
            s.append(Action("dialog", "Nuovo Inverter", method="nth", value=i, save="Avanti", actions=inner, wait_s=DIALOG_SAVE_WAIT_S, nth=n))
            n += 1
    s.append(Action("expect", "Potenza totale impianto FTV (kW)", number(pv_kw(pv))))
    if pv["accumulo"] == "SI":
        s += [Action("type", L["kwh"], number(pv["capacita_accumulo_kwh"]), num=True), Action("type", L["spesa_accumulo"], number(pv["spesa_accumulo"]), num=True)]
    return s + [
        Action("expect", "Costo totale dell'intervento FTV", number(pv_cost(pv))),
        Action("pick", "Selezionare una tra le due seguenti opzioni", pv["iva_costo"]),  # (no colon on this page, as district heating's)
        Action("type", "Imponibile", number(pv["imponibile"]), num=True), Action("type", "IVA", number(pv["iva"]), num=True),
        Action("pick", "La causale dei bonifici/mandati rispetta i requisiti del DM?", pv["causale_ok"]),
        Action("expect", "Totale", number(pv_cost(pv))),
        Action("press", "Avanti", wait_s=SAVE_WAIT_S)]


# --- II.A envelope insulation ("Involucri"), II.B windows ("Intervento Chiusure Trasparenti"), II.C shading ("Intervento Schermature"): CT3Block2AD v4's
# pages and the accesso-diretto dialogs read on 2026-11-29 (../reference/inventari/gse-ct3-def-dialoghi-involucro.txt); the pages were saved by hand
# that day. Each dialog opens from a table row's menu: the k-th row whose menu offers its item (runner.js "item"), as where the new rows go was
# never seen. v1: one roof, floor, wall and window in section 1, so each table has one row of each kind to open from. Offline until a live run.
ENVELOPE_KINDS = (("copertura", "Coperture", "coperture"), ("solaio", "Isolamento solai (pavimenti)", "solai"), ("parete", "Isolamento pareti perimetrali", "pareti"))
EU_LABEL = "Il componente utilzzato è prodotto nell'Unione Europea?"  # (sic) one per kind on II.A, same label
ENVELOPE_REQUIREMENTS = CHOICES["involucro.requisito"]  # the second (EPi at least halved) asks EPi before and after
ENVELOPE_LABELS = {"requisito": "Rispetto dei valori di trasmittanza", "epi_ante": "Epi ante", "epi_post": "Epi Post",
                   "costo": "Costo totale dell'intervento di sostituzione di superfici opache"}
ROOF_POST_LABELS = {"isolamento": "Tipologia Isolamento", "estensione": "Indicare se si interviene sull'intera copertura o parzialmente"}
PITCH_LABELS = {"spessore_cm": "Spessore copertura (cm)", "superficie_m2": "Estensione della superficie della copertura oggetto dell'intervento (m2)",
                "trasmittanza": "Valore di trasmittanza post-intervento (W/m2K)"}
INSULATION_LABELS = {"materiale": "Tipologia del materiale isolante", "altro": "Specificare Altro", "spessore_cm": "Spessore del materiale isolante utilizzato (cm)",
                     "conducibilita": "Conducibilità termica riportata sulla scheda tecnica del materiale isolante (W/mK)", "marca": "Marca", "modello": "Modello",
                     "trasmittanza": "Valore di trasmittanza post-intervento (W/m2K)"}
FLOOR_POST_LABELS = {"tipo_pavimento": "Tipologia di pavimento", "estensione": "Indicare se si interviene sull'intero solaio o parzialmente",
                     "spessore_cm": "Spessore solaio (cm)", "isolamento": "Tipologia di isolamento",
                     "superficie_m2": "Estensione della superficie oggetto dell'intervento (m2)", "trasmittanza": "Valore di trasmittanza post-intervento"}
WALL_POST_LABELS = {"tipologia": "Tipologia di Parete", "estensione": "Indicare se si interviene sull'intera parete o parzialmente", "spessore_cm": "Spessore parete (cm)",
                    "isolamento": "Tipologia di isolamento", "superficie_m2": "Estensione della superficie oggetto dell'intervento (m2)",
                    "orientamento": "Orientamento Parete", "trasmittanza": "Valore di trasmittanza post-intervento"}
# Where each dialog opens: the old roof, floor or wall's row; the new roof's (pitches, insulation) and the new wall's (insulation).
ENVELOPE_OPENERS = {"copertura": "Nuova Copertura Post-Intervento", "falda": "Nuova Falda", "isolante": "Nuovo Isolante",
                    "solaio": "Nuovo Solaio Post-Intervento", "parete": "Nuova Parete Post-Intervento"}
# The page's expense of each kind, under its insulation's label (shown once a dialog of that insulation is saved): the roof's and the floor's share two.
ENVELOPE_SPEND = {("copertura", "Isolamento esterno"): "Spesa ammissibile sostenuta per isolamento esterno [€]",
                  ("copertura", "Isolamento interno/intercapedine"): "Spesa ammissibile sostenuta Isolamento interno/intercapedine [€]",
                  ("copertura", "Copertura ventilata"): "Spesa ammissibile sostenuta isolamento Copertura ventilata [€]",
                  ("solaio", "Esterno"): "Spesa ammissibile sostenuta per isolamento esterno [€]",
                  ("solaio", "Interno/Intercapedine"): "Spesa ammissibile sostenuta Isolamento interno/intercapedine [€]",
                  ("parete", "Interno/Intercapedine"): "Spesa ammissibile sostenuta pareti interne", ("parete", "Esterno"): "Spesa ammissibile sostenuta pareti esterne",
                  ("parete", "Parete Ventilata"): "Spesa ammissibile sostenuta pareti ventilate"}
ENVELOPE_TOTALS = {"copertura": "Spesa ammissibile totale per isolamento delle coperture [€]", "solaio": "Spesa ammissibile totale per isolamento dei solai [€]",
                   "parete": "Spesa ammissibile totale per isolamento delle pareti [€]"}
WINDOW_WORKS_LABELS = {"congiunta": "Sono state installate congiuntamente dei sistemi di termoregolazione o valvole termostatiche, ovvero erano già presenti al "
                                    "momento dell'intervento?",
                       "altezza_cm": "Altezza Serramento(cm)", "larghezza_cm": "Larghezza Serramento(cm)", "numero": "Numero chiusure trasparenti o assimilate sostituite",
                       "telaio": "Tipologia Telaio", "vetro": "Tipologia Vetro", "caratteristiche": "Altre caratteristiche chiusure",
                       "trasmittanza": "Trasmittanza termica chiusura", "prodotto_ue": EU_LABEL, "marca": "Marca", "modello": "Modello",
                       "spesa": "Spesa ammissibile sostenuta", "area": "Estensione della superficie totale chiusure trasparenti oggetto di intervento"}
# The old window, shown locked at the top of the dialog under the new window's own labels (which come pre-filled with the old size): live on 1, 2026-12-08.
OLD_WINDOW_SHOWN = {"altezza_cm": "Altezza Serramento(cm)", "larghezza_cm": "Larghezza Serramento(cm)"}
SHADING_LABELS = {"tipologia": "Tipologia di sistema schermante e/o ombreggiamento", "estensione_m2": "Estensione del sistema schermatura (m2)",
                  "orientamento": "Orientamento sistema schermante e/o ombreggiamento", "classe": "Classe prestazione della schermatura solare",
                  "gtot": "Fattore solare (gtot)", "prodotto_ue": EU_LABEL,
                  "meccanismi": "Sono stati installati meccanismi automatici di regolazione e controllo delle schermature",
                  "marca": "Marca", "modello": "Modello", "spesa": "Spesa ammissibile sostenuta",
                  "area": "Estensione totale del sistema schermante e/o ombreggiamento"}
WINDOW_PARTS = ("altezza_cm", "larghezza_cm", "numero")
# The decree's highest U after the works, W/m²K, by climate zone (RA §9.1.1, §9.2.1): the dialogs say "il valore inserito non rispetta i limiti del
# Decreto". Insulated from inside or in the cavity, II.A's limits are 30 % higher.
U_MAX = {"copertura": dict(zip("ABCDEF", ("0.27", "0.27", "0.27", "0.22", "0.20", "0.19"))),
         "solaio": dict(zip("ABCDEF", ("0.40", "0.40", "0.30", "0.28", "0.25", "0.23"))),
         "parete": dict(zip("ABCDEF", ("0.38", "0.38", "0.30", "0.26", "0.23", "0.22"))),
         "serramento": dict(zip("ABCDEF", ("2.60", "2.60", "1.75", "1.67", "1.30", "1.00")))}
INSIDE = ("Isolamento interno/intercapedine", "Interno/Intercapedine")


def u_max(kind, zona, insulation=""):
    """The highest U after the works, or None without the zone."""
    if zona not in U_MAX[kind]:
        return None
    return Decimal(U_MAX[kind][zona]) * (Decimal("1.3") if insulation in INSIDE else 1)


def envelope_kinds(case):
    """[(key, box)] of the opaque elements the case insulates, in the page's order."""
    inv = case.get("involucro") or {}
    return [(k, box) for k, box, _ in ENVELOPE_KINDS if _says_something(inv.get(k))]


def envelope_area(part, key):
    """The m² insulated: a roof's pitches together, a floor's or a wall's own."""
    if key == "copertura":
        return sum((Decimal(str(f["superficie_m2"])) for f in part.get("falde") or []), Decimal(0))
    return Decimal(str(part["superficie_m2"]))


def window_area(w):
    """The windows' m² (number × height × width): the page's "Estensione della superficie totale" (live: 2 of 150 × 100 cm -> 3 m²)."""
    return Decimal(str(w["numero"])) * Decimal(str(w["altezza_cm"])) * Decimal(str(w["larghezza_cm"])) / 10000


def _required(where, rec, keys, out):
    for k in keys:
        if not _positive(rec.get(k)):
            out.append(f"{where}: {k} is required (above 0)")


def _named(where, rec, out, what="an item"):
    for k in ("marca", "modello"):
        if not str(rec.get(k) or "").strip():
            out.append(f"{where}: {what} needs {k}")


def _one_record(case, kind, where, works=None):
    """v1: section 1 lists one record of this kind, oggetto di intervento SI (and, for a window, for these works): the table's one row to open from."""
    recs = _records(case, kind)
    if len(recs) != 1:
        return [f"{where}: v1 fills one {kind} record in section 1 (the dialog opens from its row)"]
    r = recs[0]
    if r.get("oggetto_di_intervento") != "SI" or (works and r.get("intervento") not in works):
        return [f"{where}: section 1's {kind} record must be oggetto di intervento SI" + (f", for {' or '.join(works)}" if works else "")]
    return []


def envelope_works_case_problems(case, today):
    """What the II.A page or its dialogs would refuse."""
    inv = case.get("involucro") or {}
    kinds = [k for k, _ in envelope_kinds(case)]
    out = [] if kinds else ["II.A: insulate at least one of roof, floor, wall"]
    if inv.get("requisito") not in ENVELOPE_REQUIREMENTS:
        out.append(f"II.A: requirement not offered: {inv.get('requisito')!r}")
    elif inv["requisito"] == ENVELOPE_REQUIREMENTS[1]:
        if not (_positive(inv.get("epi_ante")) and _positive(inv.get("epi_post"))):
            out.append("II.A: the EPi route needs epi_ante and epi_post (above 0)")
        elif _num(inv["epi_post"]) * 2 > _num(inv["epi_ante"]):
            out.append("II.A: EPi must at least halve")
        # The page offers the EPi route only to a building registered at the catasto before 26/10/1993 (CT3Block2AD v4, isSelezionabile50;
        # its message reads "antecedente" the other way round). Building 1, registered later, was refused it live (2026-12-08, pass 40).
        when = (case.get("edificio") or {}).get("data_accatastamento")
        if when and re.fullmatch(r"\d{2}-\d{2}-\d{4}", str(when)) and _d(when) >= EPI_ROUTE_REGISTERED_BEFORE:
            out.append("II.A: the EPi route is only for a building registered at the catasto before 26/10/1993: use the U values")
        # A portal defect: the page's check is EpiAnte / EpiPost <= 0.5 (CT3Block2AD v4: formula RapportoEpi_INVOLUCRI, validation
        # Messaging1 "Il valore inserito non rispetta i limiti del Decreto."), the reverse of the decree's "EPi at least halved". Seen live on N
        # (registered 1980, 2026-12-09): 120 -> 50 blocked "Avanti", 50 -> 120 cleared the message. No real case can save this route.
        out.append("II.A: the EPi route is refused by the portal itself (it checks EPi ante / EPi post <= 0.5, the reverse of the decree): use the U values")
    spend = Decimal(0)
    for key in kinds:
        part, where = inv[key], f"II.A {key}"
        out += _one_record(case, dict((k, r) for k, _, r in ENVELOPE_KINDS)[key], where)
        for k in ("prodotto_ue", "isolamento", "estensione") + (("tipo_pavimento",) if key == "solaio" else ("tipologia", "orientamento") if key == "parete" else ()):
            if part.get(k) not in CHOICES[f"involucro.{key}.{k}"]:
                out.append(f"{where}: {k} not offered: {part.get(k)!r}")
        if key == "copertura":
            pitches = [f for f in part.get("falde") or [] if isinstance(f, dict)]
            if not pitches:
                out.append(f"{where}: Inserire almeno una copertura e associa una falda per ogni nuova copertura!")
            for j, f in enumerate(pitches, 1):
                _required(f"{where}, falda {j}", f, ("spessore_cm", "superficie_m2", "trasmittanza"), out)
        else:
            _required(where, part, ("spessore_cm", "superficie_m2", "trasmittanza"), out)
        for j, iso in enumerate([i for i in part.get("isolanti") or [] if isinstance(i, dict)] if key != "solaio" else [], 1):
            w = f"{where}, isolante {j}"
            if iso.get("materiale") not in CHOICES[f"involucro.{key}.isolanti.*.materiale"]:
                out.append(f"{w}: insulating material not offered: {iso.get('materiale')!r}")
            elif iso["materiale"] == "Altro" and not str(iso.get("altro") or "").strip():
                out.append(f"{w}: 'Altro' needs its description")
            _required(w, iso, ("spessore_cm", "conducibilita", "trasmittanza"), out)
            _named(w, iso, out, "an insulation")
        limit = u_max(key, case.get("zona_climatica"), part.get("isolamento"))
        values = [x.get("trasmittanza") for x in ((part.get("falde") or []) if key == "copertura" else [part]) + list(part.get("isolanti") or [])
                  if isinstance(x, dict)]
        if limit is not None and inv.get("requisito") == ENVELOPE_REQUIREMENTS[0] and any(_positive(v) and _num(v) > limit for v in values):
            out.append(f"{where}: Il valore inserito non rispetta i limiti del Decreto (U after the works over {limit} W/m2K)")
        if _positive(part.get("spesa")):
            spend += Decimal(str(part["spesa"]))
        else:
            out.append(f"{where}: its eligible expense is required (above 0)")
    if kinds and _positive(inv.get("costo_totale")) and Decimal(str(inv["costo_totale"])) != spend:
        out.append("II.A: costo_totale is the kinds' expenses together (Costo totale dell'intervento di sostituzione di superfici opache)")
    return out + _works_problems(inv, today)


def windows_case_problems(case, today):
    """What the II.B page or its dialog would refuse: the new window no larger, nor more of them, than the old one (portale.window_problems)."""
    ser = case.get("serramenti") or {}
    new = ser.get("nuovo") if isinstance(ser.get("nuovo"), dict) else {}
    out = _one_record(case, "chiusure", "II.B", ("Serramenti", "Entrambi"))
    if ser.get("congiunta") != "SI":
        out.append("II.B: L'intervento non rispetta i requisiti del Decreto (thermostatic valves or controls, installed with the windows or already there)")
    _required("II.B", new, WINDOW_PARTS + ("trasmittanza", "spesa"), out)
    for k in ("telaio", "vetro", "caratteristiche", "prodotto_ue"):
        if new.get(k) not in CHOICES[f"serramenti.nuovo.{k}"]:
            out.append(f"II.B: {k} not offered: {new.get(k)!r}")
    _named("II.B", new, out, "the window")
    old = _records(case, "chiusure")
    if len(old) == 1 and all(_positive(new.get(k)) and _positive(old[0].get(k)) for k in WINDOW_PARTS):
        out += [f"II.B: {p}" for p in window_problems({"height_cm": _num(old[0]["altezza_cm"]), "width_cm": _num(old[0]["larghezza_cm"]), "count": _num(old[0]["numero"])},
                                                      {"height_cm": _num(new["altezza_cm"]), "width_cm": _num(new["larghezza_cm"]), "count": _num(new["numero"])})]
    if _positive(new.get("numero")) and _num(new["numero"]) != int(_num(new["numero"])):
        out.append("II.B: the number of windows is a whole number")
    limit = u_max("serramento", case.get("zona_climatica"))
    if limit is not None and _positive(new.get("trasmittanza")) and _num(new["trasmittanza"]) > limit:
        out.append(f"II.B: il valore inserito non rispetta i limiti del Decreto (U over {limit} W/m2K)")
    if _positive(new.get("spesa")) and _positive(ser.get("costo_totale")) and Decimal(str(ser["costo_totale"])) != Decimal(str(new["spesa"])):
        out.append("II.B: costo_totale is the window's eligible expense (Il totale non corrisponde ai costi dei singoli interventi dichiarati)")
    return out + _works_problems(ser, today)


def shading_case_problems(case, today):
    """What the II.C page or its dialog would refuse: class above 3, gtot at most 0,35 (portale.LIMITS)."""
    sh = case.get("schermature") or {}
    new = sh.get("nuova") if isinstance(sh.get("nuova"), dict) else {}
    out = _one_record(case, "chiusure", "II.C", ("Entrambi",))
    if not has_windows(case):
        if sh.get("chiusure_conformi") == "NO":
            out.append("II.C: Le chiusure trasparenti non rispettano i requisiti per richiedere una schermatura")
        else:
            out.append("II.C: v1 fills shading on the new window of II.B (Nuova Schermatura is on its row)")
    for k in ("tipologia", "orientamento", "prodotto_ue", "meccanismi"):
        if new.get(k) not in CHOICES[f"schermature.nuova.{k}"]:
            out.append(f"II.C: {k} not offered: {new.get(k)!r}")
    _required("II.C", new, ("estensione_m2", "classe", "gtot", "spesa"), out)
    if _positive(new.get("classe")) and _positive(new.get("gtot")):
        out += [f"II.C: {p}" for p in limit_problems("schermatura", {"performance_class": _num(new["classe"]), "gtot": _num(new["gtot"])})]
    _named("II.C", new, out, "the shading")
    if _positive(new.get("spesa")) and _positive(sh.get("costo_totale")) and Decimal(str(sh["costo_totale"])) != Decimal(str(new["spesa"])):
        out.append("II.C: costo_totale is the shading's eligible expense (Il totale non corrisponde ai costi dei singoli interventi dichiarati)")
    return out + _works_problems(sh, today)


def _contact_and_bank_problems(case):
    out = []
    contatto = case.get("contatto", {})
    if contatto.get("canale") == "PEC" and not contatto.get("pec"):
        out.append("Canale di comunicazione PEC needs the PEC address")
    banca = case.get("amministrativi", {}).get("banca")
    if banca:
        out += [f"IBAN: {p}" for p in iban_problems(banca.get("iban"), banca.get("iban_estero", "NO"))]
        out += [f"SWIFT: {p}" for p in swift_problems(banca.get("swift"), banca.get("iban_estero", "NO"))]
    return out


def _guarded(a):
    """The action if the guard allows it, else a hand-off naming what the person does."""
    if a.kind in ("pick", "type", "keys", "date", "place"):
        why = may_fill(label=a.label, bank_ok=a.bank)
    elif a.kind == "tick":
        why = may_tick(label=a.label)
    elif a.kind == "press":
        why = may_press(a.label)
    elif a.kind == "dialog":
        why = may_press(a.label) or may_press(a.save)
    else:
        why = None
    if why:
        return Action("handoff", a.label, reason=f"{a.label}: {why}")
    if a.kind == "dialog":
        a.actions = [_guarded(x) for x in a.actions]
    return a


def plan(case):
    """{step label: [Action, ...]} for the steps in STEPS. Run `case_problems` first: plan does not check the case."""
    subj, pdc, contatto = case.get("soggetto", {}), (case.get("pdc") or {}), case.get("contatto", {})
    pumps, heaters, district, bio, sun = has_heat_pumps(case), has_water_heaters(case), has_district_heating(case), has_biomass(case), has_solar(case)
    hybrid, relamp, bacs, nzeb, cog = has_hybrids(case), has_relamping(case), has_bacs(case), has_nzeb(case), has_microcog(case)
    tipo = case.get("tipo_operatore", "Soggetto Delegato")
    steps = {}

    s = [Action("pick", "Tipo Operatore", tipo)]
    if tipo == "Soggetto Delegato":
        if case.get("sr_codice_fiscale"):
            s.append(Action("type", "Codice Fiscale", case["sr_codice_fiscale"]))  # the SR's ("*Codice Fiscale")
        else:
            s.append(Action("handoff", "Codice Fiscale", reason="type the Soggetto Responsabile's codice fiscale "
                            "(and Partiva IVA if they have one)"))
        if case.get("sr_partita_iva"):
            s.append(Action("type", "Partiva IVA", case["sr_partita_iva"], optional=True))
    s += [Action("pick", "Tipologia di Soggetto Responsabile", subj.get("tipologia", "Soggetto Privato")),
          Action("pick", "Seleziona chi ha sostenuto le spese per la realizzazione dell'intervento", who_paid(case)),
          Action("press", "Avanti", wait_s=CF_CHECK_WAIT_S)]
    steps["Identificazione Soggetto"] = s

    s = []
    if subject_kind(case) == "Soggetto Privato":  # (the other kinds prepared have no such question: SoggettoPrivatoResponsabileAssimilabile)
        s.append(Action("pick", "Il Soggetto Responsabile è assimilabile a:", subj.get("assimilabile", "Altro")))
        if subj.get("dimensione") and subj.get("assimilabile", "Altro") != "Altro":
            s.append(Action("pick", "Dimensione Impresa", subj["dimensione"]))
    if is_esco(case):
        s.append(Action("pick", ESCO_CERTIFICATE_QUESTION, subj.get("certificazione_uni_cei", "SI")))
    if has_owner_block(case):
        s += _owner_block(case)
    s += [Action("pick", "Tipologia Accesso", ROUTE),
          Action("check", "CheckRespErrorTOT", "false", reason="the building was created for another Soggetto "
                 "Responsabile: go to Cambia Operatore (ERROR_RICHIESTA_DELEGATO)"),
          Action("press", "Avanti", wait_s=SAVE_WAIT_S, creates=True)]
    steps["Dettagli Soggetto"] = s
    if GIRO_KEY in case:  # (even with nothing to sweep: the run still ends before creating)
        return _giro(steps, case)

    s = []
    # Dati Richiedente comes from the Area Clienti; on the live run every field was locked, PEC included: a case PEC is only
    # typed where the page leaves it editable.
    if case.get("richiedente", {}).get("pec"):
        s.append(Action("type", "PEC", case["richiedente"]["pec"], optional=True))  # only when the page lets it be typed
    s.append(Action("press", "Avanti", wait_s=PAGE_WAIT_S))
    steps["Dati Richiedente"] = s

    s = [Action("pick", "Il Rappresentante legale coincide con quanto presente in Area Clienti?",
                contatto.get("rappresentante_coincide", "SI"), optional=True)]
    if contatto.get("data_nascita"):
        s.append(Action("date", "Data di nascita", contatto["data_nascita"], method=date_entry_method("section 1")))
    ref = contatto.get("referente", {})
    s += [Action("type", lbl, ref.get(k)) for lbl, k in
          (("Nome", "nome"), ("Cognome", "cognome"), ("Cellulare", "cellulare"), ("Email", "email")) if ref.get(k)]
    s.append(Action("pick", "Canale di comunicazione", contatto.get("canale", "raccomandata A/R")))
    if contatto.get("canale") == "PEC":
        s.append(Action("type", "PEC", contatto["pec"]))
    s.append(Action("press", "Avanti", wait_s=PAGE_WAIT_S))
    steps["Dati di contatto"] = s

    s = [Action("tick", HEAT_PUMP_BOX, True), Action("pick", "Tipologia di pompe di calore", heat_pump_kind(pdc.get("generatori") or []))] if pumps else []
    # (the kind of hybrid: with a gas boiler is the only one seen and the only one prepared, outside_coverage)
    s += [Action("tick", HYBRID_BOX, True), Action("pick", HYBRID_KIND_QUESTION, hybrid_kind((case.get("ibrido") or {}).get("generatori") or []))] if hybrid else []
    s += [Action("tick", WATER_HEATER_BOX, True)] if heaters else []
    s += [Action("tick", DISTRICT_BOX, True)] if district else []
    s += [Action("tick", BIOMASS_BOX, True)] if bio else []
    s += [Action("tick", SOLAR_BOX, True)] if sun else []
    s += [Action("tick", LIGHTING_BOX, True)] if relamp else []
    s += [Action("tick", BACS_BOX, True)] if bacs else []
    s += [Action("tick", ENVELOPE_WORKS_BOX, True)] if has_envelope_works(case) else []
    s += [Action("tick", WINDOWS_BOX, True)] if has_windows(case) else []
    s += [Action("tick", SHADING_BOX, True)] if has_shading(case) else []
    if has_shading(case) and not has_windows(case) and (case.get("schermature") or {}).get("chiusure_conformi") in ("SI", "NO"):
        s.append(Action("pick", SHADING_ALONE_QUESTION, case["schermature"]["chiusure_conformi"]))
    s += [Action("tick", NZEB_BOX, True)] if nzeb else []
    s += [Action("tick", MICROCOG_BOX, True)] if cog else []
    # (chargers and PV after the heat pumps' box: their boxes stay off until it is ticked, portale.intervention_problems)
    s += [Action("tick", CHARGER_BOX, True)] if has_chargers(case) else []
    s += [Action("tick", PV_BOX, True)] if has_pv(case) else []
    esco = case.get("esco") or {}
    s += [Action("pick", ESCO_SIZE_LABELS[q], esco.get(ESCO_SIZE_KEYS[q])) for q in esco_size_asked(case)]
    steps["Scelta Interventi"] = s + [Action("press", "Avanti", wait_s=PAGE_WAIT_S)]

    if any(needs_envelope(case)):
        steps[ENVELOPE_STEP] = _envelope_page(case)

    imp = case["impianto_esistente"]
    s = [Action("pick", "Tipologia Impianto", imp.get("tipologia_impianto", "Autonomo"))]
    utile_so_far = Decimal(0)
    for g in imp["generatori"]:
        before = number(utile_so_far)
        utile_so_far += Decimal(str(g["potenza_utile_kw"]))
        inner = [Action("pick", "Il generatore sarà oggetto di intervento?", g["oggetto_di_intervento"]),
                 Action("pick", "Tipologia di generatore di calore", g["tipologia"]),
                 Action("pick", "Alimentazione", g["alimentazione"])]
        if is_combustion(g):
            inner.append(Action("type", "Potenza termica nominale (al focolare) [kW]", number(g["potenza_nominale_kw"]), num=True))
        inner += [Action("type", "Potenza termica utile [kW]", number(g["potenza_utile_kw"]), num=True),
                  Action("type", "Anno di installazione/allaccio", str(g["anno"]), num=True)]
        s.append(Action("dialog", "Nuovo Impianto", nth=len(s), method="button", save="Avanti", actions=inner,
                        wait_s=DIALOG_SAVE_WAIT_S,
                        skip_if=("Totale potenza termica utile dell'impianto", number(utile_so_far), before)))
    # What the page sums from the saved dialogs (live, building I: 24 + 18 -> 42 useful, 26 + 20 -> 46 nominal).
    s.append(Action("expect", EXISTING_TOTALS[0], number(utile_so_far)))
    if all(is_combustion(g) or is_water_heater(g) for g in imp["generatori"]) and any(map(is_combustion, imp["generatori"])):
        s.append(Action("expect", EXISTING_TOTALS[1],
                        number(sum(Decimal(str(g["potenza_nominale_kw"])) for g in imp["generatori"] if is_combustion(g)))))
    # (the definition shows the terminals for any heating intervention, not for a water heater alone)
    # (and nZEB, windows and shading: Terminali_di_emissione__c's rule in CT3Block1AD v2)
    s += [Action("pick", "Terminali di emissione", imp["terminali"])] if pumps or hybrid or district or bio or sun or nzeb or cog or has_windows(case) or has_shading(case) else []
    # (the hot water only with a Titolo III intervention or nZEB, definition: lighting or BACS alone don't ask it)
    if has_titolo_iii(case) or nzeb:
        s += [Action("pick", "Produzione di acqua calda sanitaria", imp["acs"])]
        s += [Action("type", lbl, imp[k] if k == "acs_altro" else number(imp[k]) if k != "acs_anno" else str(imp[k]), num=k != "acs_altro", optional=True)
              for k, lbl in ACS_EXTRAS.get(imp["acs"], ()) if imp.get(k) not in (None, "")]
    if relamp or bacs or nzeb:
        s += _lighting_block(imp["illuminazione"])
    s += [Action("press", "Avanti", wait_s=PAGE_WAIT_S)]
    steps["Anagrafica Impianto Esistente"] = s

    if has_envelope_works(case):
        steps[ENVELOPE_WORKS_STEP] = _envelope_works_page(case)
    if has_windows(case):
        steps[WINDOWS_STEP] = _windows_page(case)
    if has_shading(case):
        steps[SHADING_STEP] = _shading_page(case)
    if nzeb:
        steps[NZEB_STEP] = _nzeb_page(case["nzeb"], case.get("edificio"))
    if relamp:
        steps[RELAMPING_STEP] = _relamping_page(case["relamping"], imp["illuminazione"])
    if bacs:
        steps[BACS_STEP] = _bacs_page(case["bacs"])
    if has_chargers(case):
        steps[CHARGER_STEP] = _charger_page(case["colonnine"])
    if has_pv(case):
        steps[PV_STEP] = _pv_page(case["fotovoltaico"])
    if pumps:
        steps[HEAT_PUMP_STEP] = _heat_pump_page(pdc, replaced(case, False), page_rows(case, False, HEAT_PUMP_STEP))
    if hybrid:
        steps[HYBRID_STEP] = _hybrid_page(case["ibrido"], replaced(case, False), page_rows(case, False, HYBRID_STEP))
    if bio:
        steps[BIOMASS_STEP] = _biomass_page(case["biomassa"], replaced(case, False), page_rows(case, False, BIOMASS_STEP))
    if sun:
        steps[SOLAR_STEP] = _solar_page(case["solare"])
    if heaters:
        steps[WATER_HEATER_STEP] = _water_heater_page(case["scaldacqua"], replaced(case, True))
    if district:
        steps[DISTRICT_STEP] = _district_heating_page(case["teleriscaldamento"], replaced(case, False)[0], page_rows(case, False, DISTRICT_STEP)[0])
    if cog:
        steps[MICROCOG_STEP] = _microcog_page(case["microcogenerazione"], replaced(case, False), page_rows(case, False, MICROCOG_STEP))
    if has_ape_de(case):
        steps[APE_STEP] = _ape_page(case["ape_de"])
    if is_esco(case):
        steps[ESCO_STEP] = _esco_page(case["esco"])
    steps["Dati Amministrativi"] = _administrative_page(case)
    return {k: [_guarded(a) for a in v] for k, v in steps.items()}


def _owner_block(case):
    """"Dettagli Proprietario dell'Immobile" on Dettagli Soggetto, in the page's order. The owner's codice fiscale has no pattern and no Area
    Clienti check (a made-up "00000000000" saved, F): typed from the case, else the person's."""
    o = owner(case)
    s = [Action("type", "Codice Fiscale", o["codice_fiscale"]) if o.get("codice_fiscale") else
         Action("handoff", "Codice Fiscale", reason="type the owner's codice fiscale (and Partita IVA if it has one)")]
    if o.get("partita_iva"):
        s.append(Action("type", "Partita IVA", o["partita_iva"], optional=True))
    s.append(Action("type", "Ragione Sociale", o.get("ragione_sociale")))
    if subject_kind(case) != "Soggetto Privato":  # (a private holder's block has none)
        s.append(Action("type", "Operatività", o.get("operativita")))
    s.append(Action("pick", OWNER_SECTOR_LABEL, o.get("settore")))
    if o.get("settore") in OWNER_ASSIMILABILE:
        s.append(Action("pick", OWNER_ASSIMILABILE_LABEL, o.get("assimilabile")))
    return s


def _esco_page(e):
    """Section 3's ESCO step (CT3Block3AD v4), saved by hand on F (2026-11-29); before Dati Amministrativi, so no IBAN is needed to reach it."""
    when = date_entry_method("ESCO")
    s = [Action("pick", "Categoria di appartenenza del Soggetto Responsabile", e["categoria"]),
         Action("pick", "Si è in possesso della certificazione ESCO?", e["certificazione"]),
         Action("type", "N. certificato", e["numero_certificato"]), Action("type", "Ente certificatore", e["ente_certificatore"]),
         Action("date", "Data Rilascio", e["data_rilascio"], method=when), Action("date", "Data di Scadenza", e["data_scadenza"], method=when),
         Action("pick", "Che tipo di contratto è stato sotteso con il Soggetto Ammesso", e["tipo_contratto"]),
         Action("pick", ESCO_DURATION_LABEL, e["durata_ok"], contains=True)]
    if e["durata_ok"] == "SI":
        s += [Action("date", "Data inizio contratto", e["inizio_contratto"], method=when), Action("date", "Data fine contratto", e["fine_contratto"], method=when)]
    s.append(Action("pick", "L'amministrazione si fa carico del mantenimento dei requisiti (c.d. Decreto Crescita)?", e["mantenimento"]))
    if e.get("multi_edificio"):
        s.append(Action("pick", "L’accordo contrattuale è riferito a più edifici?", e["multi_edificio"]))
    s.append(Action("pick", ESCO_COST_DETAIL_LABEL, e["dettaglio_costi"], contains=True))
    s += [Action("type", label, number(e[k]), num=True) for k, label in ESCO_NUMBERS]
    return s + [Action("press", "Avanti", wait_s=SAVE_WAIT_S)]


def _old_shown(old):
    """The dialog shows the old generator it opened from: its power must be the case's, or the dialog opened on the wrong row."""
    return [Action("expect", "Potenza termica utile", number(old["potenza_utile_kw"]))]


def _heat_pump_page(pdc, gone, rows):
    cal = date_entry_method("section 2")
    s = [Action("date", "Data Conclusione intervento", pdc["fine_lavori"], method=cal),
         Action("date", "Data effettuazione ultimo pagamento", pdc["ultimo_pagamento"], method=cal),
         Action("pick", "Produzione di calore per usi specifici", pdc.get("usi_specifici", "NO"))]
    if pdc.get("usi_specifici") == "SI":  # both required; the share is a whole number up to 100 (live, K)
        s += [Action("type", "Quota energia termica per usi diversi dal riscaldamento ambienti", number(pdc["quota_altri_usi"]), num=True),
              Action("pick", "Indicare l'uso dell'energia termica", pdc["uso_energia"])]
    for i, g in enumerate(pdc["generatori"]):
        inner = _old_shown(gone[i]) + [Action("pick", "Il Generatore di Calore installato rientra nella lista degli apparecchi pre-qualificati?",
                        g.get("prequalificato", "NO")),
                 Action("type", "Potenza termica utile riscaldamento della PdC (kWt)", number(g["potenza_kw"]), num=True),
                 Action("pick", "Tipologia pompa di calore", g["tipologia"])]
        if g.get("denominazione") and g["tipologia"] == "Aria/aria":
            inner.append(Action("pick", "Denominazione commerciale", g["denominazione"]))
        # Alimentazione before the efficiency: the field reads "*SPER" until "PdC elettrica" turns it into "*SCOP" (live). A double
        # duct shows neither it nor the seasonal efficiency, and asks the COP.
        if not is_double_duct(g):
            inner.append(Action("pick", "Alimentazione", g.get("alimentazione", "PdC elettrica")))
        if g.get("gwp") is not None and needs_gwp(g):  # (a data sheet always states one)
            inner.append(Action("type", "GWP", number(g["gwp"]), num=True))
        inner += [Action("type", "COP", number(g["cop"]), num=True)] if is_double_duct(g) else [
            Action("type", "SCOP", number(g["scop"]), num=True),
            Action("type", "Efficienza energetica stagionale", number(g["efficienza_stagionale"]), num=True)]
        inner += [Action("pick", "È presente un Variatore di velocità (inverter)?", g.get("inverter", "SI")),
                  Action("type", "Marca", g["marca"]), Action("type", "Modello", g["modello"])]
        for lbl, k in (("Codice identificativo unità esterna", "codice_esterna"),
                       ("Codice identificativo unità interna", "codice_interna")):
            if g.get(k):
                inner.append(Action("type", lbl, g[k]))
        # Opens from the row menu ("Mostra azioni") of the i-th OLD generator: each saved heat pump adds its own row and menu
        # right under its old generator, and the old row keeps an empty "Generatore Pre-Intervento" (live, two generators,
        # building I: menus old, new, old, new), so the runner counts only rows with that cell empty and the i-th old row
        # stays the i-th.
        s.append(Action("dialog", "Nuovo Generatore Post-Intervento", value=rows[i], method="menu", save="Salva",
                        actions=inner, wait_s=DIALOG_SAVE_WAIT_S,
                        skip_if=("Numero di generatori in sostituzione", str(i + 1))))
    # What the page computes from the dialogs (live run 2026-11-29: 1 and 10 after one 10 kW heat pump): a mismatch means a
    # dialog went to the wrong row or did not save.
    s += [Action("rows", OLD_ROW_COLUMN, value=len(pdc["generatori"]), reason="a new heat pump's row does not name the old generator above it: check "
                 "which old generator each dialog went to"),
          Action("expect", "Numero di generatori in sostituzione", str(len(pdc["generatori"]))),
          Action("expect", "Potenza termica totale", number(sum(Decimal(str(g["potenza_kw"])) for g in pdc["generatori"])))]
    s += [Action("pick", "Tipologia emissione", pdc["emissione"]),
          Action("type", "Temperatura media del fluido termovettore (°C)", number(pdc["temperatura"]), num=True)]
    if has_regolazione(pdc):
        s.append(Action("pick", "Tipologia regolazione", pdc["regolazione"]))
    if has_contabilizzazione(pdc):
        # The definition shows it over 200 kW; live (K, 203 kW saved, page reloaded) it never appeared: filled where shown.
        s.append(Action("pick", "Contabilizzazione", pdc["contabilizzazione"], optional=True))
    s += [Action("type", "Spesa ammissibile prevista", number(pdc["spesa_ammissibile"]), num=True),
          Action("type", "Costo totale dell'intervento di sostituzione di generatori termici", number(pdc["costo_totale"]), num=True),
          Action("pick", "Selezionare una tra le due seguenti opzioni:", pdc["iva_costo"]),
          Action("type", "Imponibile", number(pdc["imponibile"]), num=True),
          Action("type", "IVA", number(pdc["iva"]), num=True),
          Action("pick", "La causale dei bonifici/mandati rispetta i requisiti del DM?", pdc["causale_ok"]),
          Action("expect", "Totale", number(pdc["costo_totale"])),  # Imponibile + IVA, computed ("10.000,00" seen)
          Action("press", "Avanti", wait_s=SAVE_WAIT_S)]
    return s


def _water_heater_page(water, gone):
    """III.E: the old water heater's row opens the dialog, as the old generator's does for a heat pump."""
    cal = date_entry_method("section 2")
    s = [Action("date", "Data Conclusione intervento", water["fine_lavori"], method=cal),
         Action("date", "Data effettuazione ultimo pagamento", water["ultimo_pagamento"], method=cal)]
    for i, g in enumerate(water["generatori"]):
        inner = _old_shown(gone[i]) + [Action("pick", "La Pompa di Calore installata rientra nella lista degli apparecchi pre-qualificati?", g.get("prequalificato", "NO")),
                 Action("pick", "classe di efficienza energetica di prodotto maturata secondo il Regolamento Europeo 812/2013", g["classe"]),
                 Action("pick", "Tipologia dello scaldacqua", g["tipo"]),
                 Action("type", "Potenza termica (aria a 20 °C)", number(g["potenza_kw"]), num=True),
                 Action("type", "Capacità accumulo (litri)", number(g["accumulo_l"]), num=True),
                 Action("type", "Marca", g["marca"]), Action("type", "Modello", g["modello"]),
                 Action("type", "Spesa ammissibile sostenuta", number(g["spesa"]), num=True)]
        # No count field on this page: the rows alone say whether this old one's new one is there.
        s.append(Action("dialog", "Nuovo Generatore Post-Intervento", value=i, method="menu", save="Salva", actions=inner,
                        wait_s=DIALOG_SAVE_WAIT_S, skip_if=("Numero di generatori in sostituzione", str(i + 1))))
    return s + [
        Action("rows", OLD_ROW_COLUMN, value=len(water["generatori"]), reason="a new water heater's row does not name the old one above it: check "
               "which old one each dialog went to"),
        Action("type", "Costo totale dell'intervento", number(water["costo_totale"]), num=True),
        Action("pick", "Selezionare una tra le due seguenti opzioni:", water["iva_costo"]),
        Action("type", "Imponibile", number(water["imponibile"]), num=True), Action("type", "IVA", number(water["iva"]), num=True),
        Action("pick", "La causale dei bonifici/mandati rispetta i requisiti del DM?", water["causale_ok"]),
        Action("expect", "Totale", number(water["costo_totale"])),
        Action("press", "Avanti", wait_s=SAVE_WAIT_S)]


# The district-heating page and its dialog (CT3Block2AD v3, CT3InterventoTELEADModal v3; saved on made-up home M, 2026-11-30).
SUBSTATION_KW = "Potenza nominale della sottostazione del teleriscaldamento installata (kW)"


def _district_heating_page(district, gone, row):
    """III.F: the dates, the connection and the network's code, then one substation from the replaced generator's row menu (as a
    heat pump's: every replaced generator is listed, so `row` is its place among them), then the shared costs. The page has no count
    of new rows: the rows alone say whether it is saved. Its "Incentivo" is the server's; the summary gives the estimate."""
    cal = date_entry_method("section 2")
    inner = _old_shown(gone) + [Action("type", SUBSTATION_KW, number(district["potenza_kw"]), num=True),
                                Action("type", "Spesa ammissibile", number(district["spesa_ammissibile"]), num=True)]
    return [
        Action("date", "Data Conclusione intervento", district["fine_lavori"], method=cal),
        Action("date", "Data effettuazione ultimo pagamento", district["ultimo_pagamento"], method=cal),
        Action("date", "Data allaccio sistema di teleriscaldamento efficiente", district["data_allaccio"], method=cal),
        Action("type", "Codice della rete di teleriscaldamento efficiente", str(district["codice_rete"]).strip()),
        Action("dialog", "Nuovo Generatore Post-Intervento", value=row, method="menu", save="Salva", actions=inner,
               wait_s=DIALOG_SAVE_WAIT_S, skip_if=("Numero di generatori in sostituzione", "1")),
        Action("rows", OLD_ROW_COLUMN, value=1, reason="the substation's row does not name the old generator above it: check which old "
               "generator the dialog went to"),
        Action("expect", "Potenza totale post intervento", number(district["potenza_kw"])),
        Action("type", "Costo totale dell'intervento", number(district["costo_totale"]), num=True),
        Action("pick", "Selezionare una tra le due seguenti opzioni", district["iva_costo"]),  # (no colon on this page)
        Action("type", "Imponibile", number(district["imponibile"]), num=True), Action("type", "IVA", number(district["iva"]), num=True),
        Action("pick", "La causale dei bonifici/mandati rispetta i requisiti del DM?", district["causale_ok"]),
        Action("expect", "Totale", number(district["costo_totale"])),
        Action("press", "Avanti", wait_s=SAVE_WAIT_S)]


def _hybrid_dialog(g, old):
    """One unit: the heat pump, then the boiler, in the dialog's order (CT3InterventoIbridiADModal v14). "Alimentazione" before the SCOP: the field
    shows only once "PdC elettrica" is picked; the old generator's own "Alimentazione" above it is locked. "Sistema Composto" (not required, adds
    nothing, M) only when the case says it."""
    a = _old_shown(old)
    if g.get("sistema_composto"):
        a.append(Action("pick", "Sistema Composto", g["sistema_composto"], optional=True))
    a += [Action("pick", HYBRID_LABELS["prequalificato"], g.get("prequalificato", "NO")),
          Action("type", HYBRID_LABELS["potenza"], number(g["potenza_kw"]), num=True),
          Action("pick", "Tipologia pompa di calore", g["tipologia"])]
    if _air(g):
        a.append(Action("pick", "Denominazione commerciale", g["denominazione"]))
    a.append(Action("pick", "Alimentazione", g.get("alimentazione", "PdC elettrica")))
    if g.get("gwp") is not None and needs_gwp(g):
        a.append(Action("type", "GWP", number(g["gwp"]), num=True))
    a += [Action("type", "SCOP", number(g["scop"]), num=True),
          Action("type", "Efficienza energetica stagionale", number(g["efficienza_stagionale"]), num=True),
          Action("pick", "È presente un Variatore di velocità (inverter)?", g.get("inverter", "SI")),
          Action("type", "Marca", g["marca"]), Action("type", "Modello", g["modello"])]
    for lbl, k in (("Codice identificativo unità esterna", "codice_esterna"), ("Codice identificativo unità interna", "codice_interna")):
        if g.get(k):
            a.append(Action("type", lbl, g[k]))
    return a + [Action("pick", HYBRID_LABELS["caldaia"], g["caldaia"]),
                Action("type", HYBRID_LABELS["caldaia_kw"], number(g["caldaia_kw"]), num=True),
                Action("type", "Matricola", g["matricola"]),
                Action("type", HYBRID_LABELS["rendimento"], number(g["rendimento"]), num=True)]


def _hybrid_page(hyb, gone, rows):
    """III.B: the dates, the questions of the page's own component (button dropdowns: inpage.js picks them like any other, only with the choices of
    portale.COMPONENT_LISTS), one unit per replaced generator from its row's "Nuovo Generatore Post-Intervento" (every replaced generator is listed,
    M), then emission and the costs. The system is picked once: the page's "Avanti" also saves the answers of a system tried and left (M). No count
    of the rows is on the page (H): the rows decide a rerun. Its locked power total is the heat pumps' kW alone (portale.HYBRID_TOTAL_KW, H), checked
    once the units are saved. Its "Incentivo" is the server's; the summary gives the estimate (they matched on H)."""
    cal = date_entry_method("section 2")
    s = [Action("date", "Data Conclusione intervento", hyb["fine_lavori"], method=cal),
         Action("date", "Data effettuazione ultimo pagamento", hyb["ultimo_pagamento"], method=cal),
         Action("pick", HYBRID_LABELS["sistema"], hyb["sistema"], once=HYBRID_LABELS["sistema"] in ANSWERS_KEPT_AFTER_A_CHANGE[HYBRID_STEP])]
    if hyb["sistema"] == HYBRID_SYSTEMS[1]:
        s.append(Action("pick", HYBRID_LABELS["funzioni"], hyb["funzioni"]))
    if hyb["sistema"] == HYBRID_SYSTEMS[2]:
        s.append(Action("pick", HYBRID_LABELS["vincoli"], hyb["vincoli"]))
    s.append(Action("pick", HYBRID_LABELS["usi"], hyb.get("usi_specifici", "NO")))
    if hyb.get("usi_specifici") == "SI":
        s += [Action("type", HYBRID_LABELS["quota"], number(hyb["quota_altri_usi"]), num=True),
              Action("pick", HYBRID_LABELS["uso"], hyb["uso_energia"])]
    for i, g in enumerate(hyb["generatori"]):
        s.append(Action("dialog", "Nuovo Generatore Post-Intervento", value=rows[i], method="menu", save="Salva", actions=_hybrid_dialog(g, gone[i]),
                        wait_s=DIALOG_SAVE_WAIT_S, skip_if=("Numero di generatori in sostituzione", str(i + 1))))
    s += [Action("rows", OLD_ROW_COLUMN, value=len(hyb["generatori"]), reason="a new hybrid's row does not name the old generator above it: "
                 "check which old generator each dialog went to"),
          Action("expect", HYBRID_TOTAL_KW[0], number(sum(Decimal(str(g["potenza_kw"])) for g in hyb["generatori"]))),
          Action("pick", "Tipologia emissione", hyb["emissione"]),
          Action("type", "Temperatura media del fluido termovettore (°C)", number(hyb["temperatura"]), num=True)]
    if Decimal(str(hyb["temperatura"])) > 45:
        s.append(Action("pick", "Tipologia regolazione", hyb["regolazione"]))
    if hyb.get("contabilizzazione"):  # wherever the page shows it (portale.HYBRID_METERING_OVER_KW; never seen on screen, as the heat pump's)
        s.append(Action("pick", "Contabilizzazione", hyb["contabilizzazione"], optional=True))
    return s + [
        Action("type", "Costo totale dell'intervento di sostituzione di generatori termici", number(hyb["costo_totale"]), num=True),
        Action("pick", "Selezionare una tra le due seguenti opzioni:", hyb["iva_costo"]),
        Action("type", "Imponibile", number(hyb["imponibile"]), num=True), Action("type", "IVA", number(hyb["iva"]), num=True),
        Action("pick", "La causale dei bonifici/mandati rispetta i requisiti del DM?", hyb["causale_ok"]),
        Action("expect", "Totale", number(hyb["costo_totale"])),
        Action("press", "Avanti", wait_s=SAVE_WAIT_S)]


BIOMASS_LABELS = {
    "usi": "l'intervento è volto alla produzione di calore per processi industriali, artigianali, agricoli o di componenti dei centri benessere?",
    "quota": "Quota parte di energia termica destinata ad usi differenti dal riscaldamento degli ambienti",
    "centrale": "il nuovo generatore è installato presso centrali termiche a servizio di impianti di teleriscaldamento?",
    "strumenti": "sono stati installati strumenti di misura, certificati da soggetto terzo ed accessibili ai controlli?",
    "contabilizzazione": "Sono stati installati i sistemi di contabilizzazione del calore obbligatori per impianti con potenza termica utile superiore a 200kW?",
    "prequalificato": "Il Generatore biomassa in oggetto installata rientra nella lista degli apparecchi pre-qualificati?",
    "rifiuti": "Il generatore utilizza la parte biodegradabile dei rifiuti industriali o urbani?",
    "totale": "Potenza termica totale del nuovo impianto installato (kWt)",
}


def _biomass_dialog(g, old):
    """One unit: its fields in the dialog's order. The fuel list is the type's own ("Alimentazione" twice in the form, one shown)."""
    kw = Decimal(str(g["potenza_kw"]))
    a = _old_shown(old) + [Action("pick", BIOMASS_LABELS["prequalificato"], g.get("prequalificato", "NO")),
                           Action("pick", "Tipologia di generatore", g["tipologia"]), Action("pick", "Alimentazione", g["alimentazione"]),
                           Action("pick", BIOMASS_LABELS["rifiuti"], g.get("rifiuti", "NO")),
                           Action("pick", "Tipologia Alimentazione", g["tipo_alimentazione"]),
                           Action("type", "Potenza termica utile riscaldamento (kWt)", number(g["potenza_kw"]), num=True),
                           Action("type", "Rendimento termico utile (%)", number(g["rendimento"]), num=True)]
    buffer = g.get("accumulo_dm3_kw") not in (None, "")
    a.append(Action("pick", "È presente un accumulo termico?", "SI" if buffer else "NO"))
    if buffer:
        a.append(Action("type", "Accumulo termico (dm³/kW)", number(g["accumulo_dm3_kw"]), num=True))
    a.append(Action("type", "Livelli di emissione particolato primario (PP) (mg/Nm³)", number(g["pp"]), num=True))
    if kw > 500:
        a += [Action("type", "Livelli di emissione di CO (g/Nm³)", number(g["co"]), num=True),
              Action("type", "Livelli di emissione di COT (mg/Nm³)", number(g["cot"]), num=True),
              Action("type", "Livelli di emissione di NOx (mg/Nm³)", number(g["nox"]), num=True)]
    a += [Action("type", "Marca", g["marca"]), Action("type", "Modello", g["modello"]), Action("type", "Matricola", g["matricola"]),
          Action("pick", "Il generatore possiede una certificazione?", g["certificazione"]),
          # Asked of every unit; the answer is the old generator's own type (section 1).
          Action("pick", "Sostituisce camini aperti?", "SI" if old.get("tipologia") == OPEN_FIREPLACE else "NO")]
    return a


def _biomass_page(bio, gone, rows):
    """III.C: one unit per replaced generator, from its row's "Generatore Post-Intervento" (only the replaced heating generators are listed,
    unlike the heat-pump page: a replaced water heater is not, live on F; no count on the page, the rows decide a rerun). "Emissione e Regolazione" shows only once a boiler is saved (M)."""
    cal = date_entry_method("section 2")
    s = [Action("date", "Data Conclusione intervento", bio["fine_lavori"], method=cal),
         Action("date", "Data effettuazione ultimo pagamento", bio["ultimo_pagamento"], method=cal),
         Action("pick", BIOMASS_LABELS["usi"], bio.get("usi_specifici", "NO"))]
    if bio.get("usi_specifici") == "SI":
        s += [Action("type", BIOMASS_LABELS["quota"], number(bio["quota_altri_usi"]), num=True),
              Action("pick", "Indicare l'uso dell'energia termica", bio["uso_energia"])]
    s.append(Action("pick", BIOMASS_LABELS["centrale"], bio.get("centrale_teleriscaldamento", "NO")))
    if bio.get("centrale_teleriscaldamento") == "SI":
        s.append(Action("pick", BIOMASS_LABELS["strumenti"], bio["strumenti_certificati"]))
    for i, g in enumerate(bio["generatori"]):
        s.append(Action("dialog", "Generatore Post-Intervento", value=rows[i], method="menu", save="Salva", actions=_biomass_dialog(g, gone[i]),
                        wait_s=DIALOG_SAVE_WAIT_S, skip_if=("Numero di generatori in sostituzione", str(i + 1))))
    total = sum(Decimal(str(g["potenza_kw"])) for g in bio["generatori"])
    s += [Action("rows", OLD_ROW_COLUMN, value=len(bio["generatori"]), reason="a new biomass generator's row does not name the old generator above it: "
                 "check which old generator each dialog went to")]
    if BIOMASS_LABELS["totale"] not in TOTALS_NOT_SHOWN.get(BIOMASS_STEP, ()):  # (not shown live, F: nothing to read back)
        s.append(Action("expect", BIOMASS_LABELS["totale"], number(total)))
    if any(g["tipologia"] == "Caldaia" for g in bio["generatori"]):
        s += [Action("pick", "Tipologia Emissione", bio["emissione"]),
              Action("type", "Temperatura media del fluido termovettore (°C)", number(bio["temperatura"]), num=True)]
        if Decimal(str(bio["temperatura"])) > 45:
            s.append(Action("pick", "Tipologia Regolazione", bio["regolazione"]))
    if total > 200:  # (definition; never seen on screen, as the heat pump's)
        s.append(Action("pick", BIOMASS_LABELS["contabilizzazione"], bio["contabilizzazione"], optional=True))
    return s + [
        Action("type", "Costo totale dell'intervento di sostituzione di generatori termici", number(bio["costo_totale"]), num=True),
        Action("pick", "Selezionare una tra le due seguenti opzioni:", bio["iva_costo"]),
        Action("type", "Imponibile", number(bio["imponibile"]), num=True), Action("type", "IVA", number(bio["iva"]), num=True),
        Action("pick", "La causale dei bonifici/mandati rispetta i requisiti del DM?", bio["causale_ok"]),
        Action("expect", "Totale", number(Decimal(str(bio["imponibile"])) + Decimal(str(bio["iva"])))),  # TotaleBiomasse: Imponibile + IVA
        Action("press", "Avanti", wait_s=SAVE_WAIT_S)]


SOLAR_LABELS = {
    "quota": "Quota (%) di energia prodotta dai nuovi impianti che supera i limiti minimi richiesti dal D.Lgs. 28/11.",
    "processo": "L'intervento prevede la produzione di calore per usi industriali, artigianali, agricoli o per il riscaldamento di piscine e centri benessere?",
    "rete": "L'impianto asserve una rete di teleriscaldamento o teleraffrescamento?",
    "altri_usi": "Quota parte di energia termica destinata ad usi differenti dal riscaldamento degli ambienti",
    "contabilizzazione": "Sono stati installati i sistemi di contabilizzazione del calore obbligatori per impianti con superficie maggiore di 100 m2?",
    "prequalificato": "Il collettore è presente nella lista degli apparecchi pre-qualificati?",
    "keymark": "I collettori solari prefabbricati sono certificati Solar Keymark?",
}
# The dialog's number fields by case key, in its order (CT3CollettoriSolariModal v7).
SOLAR_FIELDS = {"area_impianto_m2": "Area lorda impianto solare factory made", "apertura_m2": "Superficie di apertura impianto solare factory made",
                "numero_impianti": "Numero totale di impianti solari factory made", "ql": "Energia termica prodotta QL",
                "qsol": "Energia termica prodotta Qsol", "area_m2": "Area lorda singolo collettore (m2)", "numero": "Numero totale di collettori",
                "collettori_per_impianto": "Numero di collettori del sistema Factory made", "qcol": "Energia termica prodotta Qcol",
                "accumulo_l": "Capacità totale di accumulo"}
# The page's total of the collectors' area: a formula with no label of its own, so the rows decide a rerun (with rows already there and
# no total, the runner stops and the person checks them). One collector entry per request for now (outside_coverage).
SOLAR_TOTAL = "SuperficieTotale"


def _solar_dialog(g):
    a = [Action("pick", SOLAR_LABELS["prequalificato"], g.get("prequalificato", "NO"))]
    if g.get("prequalificato", "NO") == "NO":
        a.append(Action("pick", SOLAR_LABELS["keymark"], g["solar_keymark"]))
    a += [Action("pick", "Tipologia impianto solare", g["circolazione"]),
          Action("pick", "Tipologia di collettori/impianto solare termico installato", g["tipologia"]),
          Action("pick", "L'impianto è abbinato a sistema di solar cooling?", g.get("solar_cooling", "NO")),
          Action("pick", "Utilizzo", g["utilizzo"])]
    order = ("area_impianto_m2", "apertura_m2", "numero_impianti", "ql", "qsol", "area_m2", "numero", "collettori_per_impianto", "qcol", "accumulo_l")
    a += [Action("type", SOLAR_FIELDS[k], number(g[k]), num=True) for k in order if k in solar_unit_keys(g)]
    a += [Action("pick", "Tipo di installazione", g["installazione"]),
          Action("type", "Spesa ammissibile prevista", number(g["spesa"]), num=True),
          Action("type", "Marca", g["marca"]), Action("type", "Modello", g["modello"])]
    return a + (_solar_cooling_block(g) if g.get("solar_cooling") == "SI" else [])


def _solar_cooling_block(g):
    """The solar-cooling block, in the definition's order. The collector's area and number again (the same values) and the cooling machine's
    model: the second field with that label on the page."""
    L, a = SOLAR_COOLING_LABELS, []
    a += [Action("type", L["accumulo_caldo_l"], number(g["accumulo_caldo_l"]), num=True), Action("pick", L["integrativo"], g["integrativo"])]
    if g["integrativo"] == "Altro" and g.get("integrativo_altro"):
        a.append(Action("type", L["integrativo_altro"], g["integrativo_altro"]))
    a += [Action("type", L["potenza_termica_kw"], number(g["potenza_termica_kw"]), num=True), Action("pick", L["macchina"], g["macchina"]),
          Action("type", L["potenza_frigorifera_kw"], number(g["potenza_frigorifera_kw"]), num=True)]
    if g.get("tipologia") != FACTORY_MADE:
        a += [Action("type", SOLAR_FIELDS["area_m2"], number(g["area_m2"]), num=True, nth=1),
              Action("type", SOLAR_FIELDS["numero"], number(g["numero"]), num=True, nth=1)]
    if g.get("volumi_aria") not in (None, ""):
        a.append(Action("type", L["volumi_aria"], number(g["volumi_aria"]), num=True))
    a.append(Action("type", L["macchina_modello"], g["macchina_modello"], nth=1))
    if g.get("accumulo_freddo_l") not in (None, ""):
        a.append(Action("type", L["accumulo_freddo_l"], number(g["accumulo_freddo_l"]), num=True))
    return a


def _solar_page(sun):
    """III.D: the page's own answers, then one collector entry from the "Nuovo Collettore" button (saved with "Avanti"; no old rows), then
    emission, temperature and the costs."""
    cal = date_entry_method("section 2")
    s = [Action("date", "Data Conclusione intervento", sun["fine_lavori"], method=cal),
         Action("date", "Data effettuazione ultimo pagamento", sun["ultimo_pagamento"], method=cal),
         Action("type", SOLAR_LABELS["quota"], number(sun["quota_oltre_minimi"]), num=True),
         Action("pick", SOLAR_LABELS["processo"], sun.get("usi_processo", "NO")),
         Action("pick", SOLAR_LABELS["rete"], sun.get("rete", "NO"))]
    if "SI" in (sun.get("usi_processo"), sun.get("rete")):
        # The definition shows it for either answer SI; live on F (2026-12-08) usi_processo SI with rete NO hid it: optional then.
        s.append(Action("type", SOLAR_LABELS["altri_usi"], number(sun["quota_altri_usi"]), num=True, optional=sun.get("rete") != "SI"))
    if sun.get("usi_processo") == "SI":
        s.append(Action("pick", "Indicare l'uso dell'energia termica", sun["uso_energia"]))
    area = Decimal(0)
    for i, g in enumerate(sun["collettori"]):
        before = number(area)
        area += solar_area(g)
        s.append(Action("dialog", "Nuovo Collettore", nth=i, method="button", save="Avanti", actions=_solar_dialog(g), wait_s=DIALOG_SAVE_WAIT_S,
                        skip_if=(SOLAR_TOTAL, number(area), before)))
    s += [Action("pick", "Tipologia emissione", sun["emissione"]),
          Action("type", "Temperatura media del fluido termovettore (°C)", number(sun["temperatura"]), num=True)]
    if Decimal(str(sun["temperatura"])) > 45:
        s.append(Action("pick", "Tipologia regolazione", sun["regolazione"]))
    if area > SOLAR_METERING_OVER_M2:  # (definition; not seen on screen)
        s.append(Action("pick", SOLAR_LABELS["contabilizzazione"], sun["contabilizzazione"], optional=True))
    return s + [
        Action("type", "Costo totale dell'intervento", number(sun["costo_totale"]), num=True),
        Action("pick", "Selezionare una tra le due seguenti opzioni:", sun["iva_costo"]),
        Action("type", "Imponibile", number(sun["imponibile"]), num=True), Action("type", "IVA", number(sun["iva"]), num=True),
        Action("pick", "La causale dei bonifici/mandati rispetta i requisiti del DM?", sun["causale_ok"]),
        Action("expect", "Totale", number(sun["costo_totale"])),
        Action("press", "Avanti", wait_s=SAVE_WAIT_S)]


def _lighting_block(light):
    """Section 1's "Sistema di illuminazione" (CT3Block1AD v2), after the hot water."""
    s = [Action("type", LIGHTING_LABELS[k], number(light[k]), num=True) for k in ("esistente_kw", "minima_kw")]
    s.append(Action("pick", LIGHTING_LABELS["tipologia"], light["tipologia"]))
    if light["tipologia"] == "Altro":
        s.append(Action("type", LIGHTING_LABELS["altro"], light["altro"]))
    return s


def _costs(part):
    """A Titolo II page's expense and "Rendicontazione costi": the IVA choice, Imponibile, IVA, the transfers; the page sums "Totale"."""
    return [Action("type", EXPENSE, number(part["costo_totale"]), num=True),
            Action("pick", "Selezionare una tra le due seguenti opzioni:", part["iva_costo"]),
            Action("type", "Imponibile", number(part["imponibile"]), num=True), Action("type", "IVA", number(part["iva"]), num=True),
            Action("pick", "La causale dei bonifici/mandati rispetta i requisiti del DM?", part["causale_ok"]),
            Action("expect", "Totale", number(part["costo_totale"])),
            Action("press", "Avanti", wait_s=SAVE_WAIT_S)]


def _relamping_page(rel, light):
    """II.E: dates, kind and use, the areas the use asks for, section 1's powers (shown, compared), the new power, the indices, the efficacy,
    EU-made; the compliance questions are the person's (RELAMPING_COMPLIANCE); then the costs."""
    cal = date_entry_method("section 2")
    indoor, outdoor = relamping_sides(rel)
    s = [Action("date", "Data Conclusione intervento", rel["fine_lavori"], method=cal),
         Action("date", "Data effettuazione ultimo pagamento", rel["ultimo_pagamento"], method=cal),
         Action("pick", RELAMPING_LABELS["tipologia"], rel["tipologia"]), Action("pick", RELAMPING_LABELS["uso"], rel["uso"])]
    s += [Action("type", RELAMPING_LABELS[k], number(rel[k]), num=True) for k, on in (("superficie_interna_m2", indoor), ("superficie_esterna_m2", outdoor)) if on]
    s += [Action("expect", RELAMPING_LABELS["pre"], number(light["esistente_kw"])), Action("expect", RELAMPING_LABELS["minima"], number(light["minima_kw"])),
          Action("type", RELAMPING_LABELS["potenza_kw"], number(rel["potenza_kw"]), num=True)]
    s += [Action("type", RELAMPING_LABELS[k], number(rel[k]), num=True) for k, on in (("indice_resa_interna", indoor), ("indice_resa_esterna", outdoor)) if on]
    s += [Action("type", RELAMPING_LABELS["efficienza_lm_w"], number(rel["efficienza_lm_w"]), num=True),
          Action("pick", RELAMPING_LABELS["prodotto_ue"], rel["prodotto_ue"]),
          Action("handoff", RELAMPING_COMPLIANCE, reason="answer the lamps' compliance questions (certified photometric data, safety and CE marking; EU 2017/1369 "
                 "and the related rules" + ("; light pollution, for the outdoor areas" if outdoor else "") + "): they have no label of their own, and NO stops the request",
                 done_if={"label": "*", "answer": "SI", "count": 3 if outdoor else 2})]
    return s + _costs(rel)


def _bacs_page(bacs):
    """II.F: dates, class B, the systems it covers, EU-made, then the costs. The building's area is the page's own (read only)."""
    cal = date_entry_method("section 2")
    return [Action("date", "Data Conclusione intervento", bacs["fine_lavori"], method=cal),
            Action("date", "Data effettuazione ultimo pagamento", bacs["ultimo_pagamento"], method=cal),
            Action("pick", BACS_LABELS["classe_b"], bacs["classe_b"]), Action("pick", BACS_LABELS["sistemi"], bacs["sistemi"]),
            Action("pick", BACS_LABELS["prodotto_ue"], bacs["prodotto_ue"])] + _costs(bacs)


def _envelope_page(case):
    """Section 1's "Anagrafica Involucro Esistente": the roof question, then one dialog per record. Roofs first, each followed by its details
    (from its row menu, "Mostra azioni": with one roof it is the page's first, as no other table has rows yet), then floors, walls, windows.
    A record saved earlier in the same run is not added again (runner.js); on a draft the run did not create, rows already there are the
    person's to check and the page's dialogs are skipped (runner.js, after E's pass 18, 2026-12-08)."""
    opaque, windows = needs_envelope(case)
    env = case["involucro_esistente"]
    s, n = [], 0

    def dialog(key, inner, method="button", value=None):
        nonlocal n
        s.append(Action("dialog", ENVELOPE_DIALOGS[key], value=value, method=method, save=ENVELOPE_SAVE, actions=inner, wait_s=DIALOG_SAVE_WAIT_S, nth=n))
        n += 1

    def fields(rec, labels, picks, numbers):
        out = [Action("pick", labels[k], rec[k]) for k in picks if rec.get(k) not in (None, "")]
        if any(rec.get(k) == "Altro" for k in picks):
            out.append(Action("type", labels["altro"], rec["altro"]))
        return out + [Action("type", labels[k], number(rec[k]), num=True) for k in numbers]
    if opaque:
        s.append(Action("pick", SEVERAL_ROOF_KINDS, env["piu_tipologie_copertura"]))
        for i, roof in enumerate(_records(case, "coperture")):
            dialog("copertura", fields(roof, ROOF_LABELS, ("oggetto_di_intervento", "tipologia"), ()))
            for d in roof["dettagli"]:
                dialog("dettaglio", fields(d, ROOF_DETAIL_LABELS, (), ENVELOPE_NUMBERS), method="nth", value=i)
        for f in _records(case, "solai"):
            dialog("solaio", fields(f, FLOOR_LABELS, ("oggetto_di_intervento", "tipologia_solaio", "tipo"), ENVELOPE_NUMBERS))
        for w in _records(case, "pareti"):
            dialog("parete", fields(w, WALL_LABELS, ("oggetto_di_intervento", "orientamento", "tipologia", "separazione"), ENVELOPE_NUMBERS))
    if windows:
        for w in _records(case, "chiusure"):
            inner = [Action("type", WINDOW_LABELS["numero"], number(w["numero"]), num=True)]
            inner += fields(w, WINDOW_LABELS, ("oggetto_di_intervento", "intervento") if w["oggetto_di_intervento"] == "SI" else ("oggetto_di_intervento",),
                            ("larghezza_cm", "altezza_cm"))
            inner += fields(w, WINDOW_LABELS, ("telaio", "vetro"), ("trasmittanza",))
            dialog("chiusura", inner)
    return s + [Action("press", "Avanti", wait_s=PAGE_WAIT_S)]


def _nzeb_page(nz, building):
    """II.D: dates, the four requirements, the renewable shares, the building's area and volume before (shown, from the building) and after,
    the expense and its unit cost (computed), then the costs' report. No "Spesa prevista": the expense is "Spesa ammissibile sostenuta"."""
    cal = date_entry_method("section 2")
    s = [Action("date", "Data Conclusione intervento", nz["fine_lavori"], method=cal),
         Action("date", "Data effettuazione ultimo pagamento", nz["ultimo_pagamento"], method=cal)]
    s += [Action("pick", NZEB_LABELS[k], nz[k]) for k in ("nzeb", "demolizione", "ape_nzeb", "prodotto_ue")]
    s += [Action("type", NZEB_LABELS[k], number(nz[k]), num=True) for k in ("quota_acs_rinnovabile", "quota_rinnovabile")]
    b = building if isinstance(building, dict) else {}
    if b.get("superficie_utile_m2") is not None:
        s.append(Action("expect", NZEB_LABELS["superficie_pre"], number(b["superficie_utile_m2"])))
    s.append(Action("type", NZEB_LABELS["superficie_post_m2"], number(nz["superficie_post_m2"]), num=True))
    if b.get("volume_netto_m3") is not None:
        s.append(Action("expect", NZEB_LABELS["volume_pre"], number(b["volume_netto_m3"])))
    s += [Action("type", NZEB_LABELS["volume_post_m3"], number(nz["volume_post_m3"]), num=True),
          Action("type", NZEB_LABELS["costo_totale"], number(nz["costo_totale"]), num=True),
          Action("expect", NZEB_LABELS["costo_unitario"], number((Decimal(str(nz["costo_totale"])) / Decimal(str(nz["superficie_post_m2"]))).quantize(Decimal("0.01")))),
          Action("pick", "Selezionare una tra le due seguenti opzioni:", nz["iva_costo"]),
          Action("type", "Imponibile", number(nz["imponibile"]), num=True), Action("type", "IVA", number(nz["iva"]), num=True),
          Action("pick", "La causale dei bonifici/mandati rispetta i requisiti del DM?", nz["causale_ok"]),
          Action("expect", "Totale", number(nz["costo_totale"])),
          Action("press", "Avanti", wait_s=SAVE_WAIT_S)]
    return s


def _ape_page(ape):
    """"Intervento APE & DE": the audit and the APE (both SI), Epgl and class before and after (the class is free text), the two costs,
    their total (computed), the report. The use, area and unit/building are the building's, shown."""
    total = Decimal(str(ape["costo_diagnosi"])) + Decimal(str(ape["costo_ape"]))
    return [Action("pick", APE_LABELS["diagnosi_pre"], ape["diagnosi_pre"]), Action("pick", APE_LABELS["ape_post"], ape["ape_post"]),
            Action("type", APE_LABELS["epgl_ante"], number(ape["epgl_ante"]), num=True),
            Action("type", APE_LABELS["classe_ante"], str(ape["classe_ante"]).strip().upper()),
            Action("type", APE_LABELS["epgl_post"], number(ape["epgl_post"]), num=True),
            Action("type", APE_LABELS["classe_post"], str(ape["classe_post"]).strip().upper()),
            Action("type", APE_LABELS["costo_diagnosi"], number(ape["costo_diagnosi"]), num=True),
            Action("type", APE_LABELS["costo_ape"], number(ape["costo_ape"]), num=True),
            Action("expect", APE_LABELS["costo_totale"], number(total)),
            Action("pick", "Selezionare una tra le due seguenti opzioni:", ape["iva_costo"]),
            Action("type", "Imponibile", number(ape["imponibile"]), num=True), Action("type", "IVA", number(ape["iva"]), num=True),
            Action("pick", "La causale dei bonifici/mandati rispetta i requisiti del DM?", ape["causale_ok"]),
            Action("press", "Avanti", wait_s=SAVE_WAIT_S)]


def _report(part, total):
    """A Titolo II page's "Rendicontazione costi": the IVA choice, Imponibile and IVA, the transfers, the total (computed)."""
    return [Action("pick", "Selezionare una tra le due seguenti opzioni:", part["iva_costo"]),
            Action("type", "Imponibile", number(part["imponibile"]), num=True), Action("type", "IVA", number(part["iva"]), num=True),
            Action("pick", "La causale dei bonifici/mandati rispetta i requisiti del DM?", part["causale_ok"]),
            Action("expect", "Totale", number(total)),
            Action("press", "Avanti", wait_s=SAVE_WAIT_S)]


def _envelope_works_page(case):
    """II.A: dates, the requirement (EPi before and after on its second route), each kind ticked and its EU question (one per kind, one label, in the
    page's order); each kind's post-works record from its old row: the roof, then its pitches and insulations from the new roof's row; the floor;
    the wall, then its insulations from the new wall's row. Then each kind's expense under its insulation's label, the totals (computed), the report."""
    inv = case["involucro"]
    cal = date_entry_method("section 2")
    kinds = [k for k, _ in envelope_kinds(case)]
    s = [Action("date", "Data Conclusione intervento", inv["fine_lavori"], method=cal),
         Action("date", "Data effettuazione ultimo pagamento", inv["ultimo_pagamento"], method=cal),
         Action("pick", ENVELOPE_LABELS["requisito"], inv["requisito"])]
    if inv["requisito"] == ENVELOPE_REQUIREMENTS[1]:
        s += [Action("type", ENVELOPE_LABELS[k], number(inv[k]), num=True) for k in ("epi_ante", "epi_post")]
    s += [Action("tick", box, True) for _, box in envelope_kinds(case)]
    s += [Action("pick", EU_LABEL, inv[k]["prodotto_ue"], nth=i) for i, k in enumerate(kinds)]
    n = 0

    def dialog(key, row, save, inner):
        nonlocal n
        s.append(Action("dialog", ENVELOPE_OPENERS[key], value=row, method="item", save=save, actions=inner, wait_s=DIALOG_SAVE_WAIT_S, nth=n))
        n += 1

    def fields(rec, labels, *keys):
        return [Action("pick", labels[k], rec[k]) if k in ("isolamento", "estensione", "tipo_pavimento", "tipologia", "orientamento")
                else Action("type", labels[k], number(rec[k]), num=True) for k in keys]

    def insulations(isos, row):
        for iso in isos:
            inner = [Action("pick", INSULATION_LABELS["materiale"], iso["materiale"])]
            inner += [Action("type", INSULATION_LABELS["altro"], iso["altro"])] if iso["materiale"] == "Altro" else []
            inner += [Action("type", INSULATION_LABELS[k], number(iso[k]), num=True) for k in ("spessore_cm", "conducibilita")]
            inner += [Action("type", INSULATION_LABELS[k], iso[k]) for k in ("marca", "modello")]
            dialog("isolante", row, "Salva", inner + [Action("type", INSULATION_LABELS["trasmittanza"], number(iso["trasmittanza"]), num=True)])
    if "copertura" in kinds:
        roof = inv["copertura"]
        dialog("copertura", 0, "Salva", fields(roof, ROOF_POST_LABELS, "isolamento", "estensione"))
        for f in roof["falde"]:
            dialog("falda", 0, "Avanti", fields(f, PITCH_LABELS, "spessore_cm", "superficie_m2", "trasmittanza"))
        insulations(roof.get("isolanti") or [], 0)
    if "solaio" in kinds:
        dialog("solaio", 0, "Salva", fields(inv["solaio"], FLOOR_POST_LABELS, "tipo_pavimento", "estensione", "spessore_cm", "isolamento", "superficie_m2", "trasmittanza"))
    if "parete" in kinds:
        dialog("parete", 0, "Salva", fields(inv["parete"], WALL_POST_LABELS, "tipologia", "estensione", "spessore_cm", "isolamento", "superficie_m2", "orientamento",
                                            "trasmittanza"))
        # The new roof's row and the new floor's offer "Nuovo Isolante" too, above the wall's (building 1, 2026-12-08: with a roof and a floor
        # the wall's insulation is the third such row; counted as the second, it went to the floor).
        insulations(inv["parete"].get("isolanti") or [], sum(k in kinds for k in ("copertura", "solaio")))
    seen = {}
    for k in kinds:
        label = ENVELOPE_SPEND[(k, inv[k]["isolamento"])]
        s.append(Action("type", label, number(inv[k]["spesa"]), num=True, nth=seen.get(label, 0)))
        seen[label] = seen.get(label, 0) + 1
    s += [Action("expect", ENVELOPE_TOTALS[k], number(inv[k]["spesa"])) for k in kinds]
    return s + [Action("expect", ENVELOPE_LABELS["costo"], number(inv["costo_totale"]))] + _report(inv, inv["costo_totale"])


def _windows_page(case):
    """II.B: dates, the thermostatic valves' question, the new window from the old one's row (the old one's size shown: the right row), then the
    area and expense the page computes, and the report."""
    ser, old = case["serramenti"], _records(case, "chiusure")[0]
    w, cal = ser["nuovo"], date_entry_method("section 2")
    inner = [Action("expect", OLD_WINDOW_SHOWN[k], number(old[k])) for k in ("altezza_cm", "larghezza_cm")]
    inner += [Action("type", WINDOW_WORKS_LABELS[k], number(w[k]), num=True) for k in WINDOW_PARTS]
    inner += [Action("pick", WINDOW_WORKS_LABELS[k], w[k]) for k in ("telaio", "vetro", "caratteristiche")]
    inner += [Action("type", WINDOW_WORKS_LABELS["trasmittanza"], number(w["trasmittanza"]), num=True), Action("pick", EU_LABEL, w["prodotto_ue"]),
              Action("type", "Marca", w["marca"]), Action("type", "Modello", w["modello"]), Action("type", WINDOW_WORKS_LABELS["spesa"], number(w["spesa"]), num=True)]
    return [Action("date", "Data Conclusione intervento", ser["fine_lavori"], method=cal),
            Action("date", "Data effettuazione ultimo pagamento", ser["ultimo_pagamento"], method=cal),
            Action("pick", WINDOW_WORKS_LABELS["congiunta"], ser["congiunta"]),
            Action("dialog", "Nuovo Serramento", value=0, method="item", save="Salva", actions=inner, wait_s=DIALOG_SAVE_WAIT_S),
            Action("expect", WINDOW_WORKS_LABELS["area"], number(window_area(w).quantize(Decimal("0.01")))),
            Action("expect", WINDOW_WORKS_LABELS["spesa"], number(w["spesa"]))] + _report(ser, ser["costo_totale"])


def _shading_page(case):
    """II.C: dates, the shading from the new window's row (II.B's), then the area and expense the page computes, and the report."""
    sh, cal = case["schermature"], date_entry_method("section 2")
    g = sh["nuova"]
    inner = [Action("pick", SHADING_LABELS["tipologia"], g["tipologia"]), Action("type", SHADING_LABELS["estensione_m2"], number(g["estensione_m2"]), num=True),
             Action("pick", SHADING_LABELS["orientamento"], g["orientamento"]),
             Action("type", SHADING_LABELS["classe"], number(g["classe"]), num=True), Action("type", SHADING_LABELS["gtot"], number(g["gtot"]), num=True),
             Action("pick", EU_LABEL, g["prodotto_ue"]), Action("pick", SHADING_LABELS["meccanismi"], g["meccanismi"]),
             Action("type", "Marca", g["marca"]), Action("type", "Modello", g["modello"]), Action("type", SHADING_LABELS["spesa"], number(g["spesa"]), num=True)]
    return [Action("date", "Data Conclusione intervento", sh["fine_lavori"], method=cal),
            Action("date", "Data effettuazione ultimo pagamento", sh["ultimo_pagamento"], method=cal),
            Action("dialog", "Nuova Schermatura", value=0, method="item", save="Salva", actions=inner, wait_s=DIALOG_SAVE_WAIT_S),
            Action("expect", SHADING_LABELS["area"], number(g["estensione_m2"])),
            Action("expect", SHADING_LABELS["spesa"], number(g["spesa"]))] + _report(sh, sh["costo_totale"])


def _administrative_page(case):
    amm = case.get("amministrativi", {})
    ref = amm.get("referente", {})
    s = [Action("type", lbl, ref.get(k)) for lbl, k in
         (("Nome", "nome"), ("Cognome", "cognome"), ("Cellulare", "cellulare"), ("Email", "email")) if ref.get(k)]
    kind = case.get("soggetto", {}).get("tipologia", "")
    # No mandate question for an ESCO or art. 13 c (EscludiMandatario; not shown on F's ESCO draft, 2026-12-09 and three
    # re-saves on 2026-12-10): the plan doesn't ask it there.
    mandate = (amm.get("mandato") or "NO") if has_mandate_question(kind) else "NO"
    if has_mandate_question(kind):
        s.append(Action("pick", "Il Soggetto Responsabile desidera conferire a favore del Mandatario mandato irrevocabile ai "
                        "sensi dell'art. 1723, 2° comma, c.c.?", mandate, optional=True))
    # Only for a Soggetto Responsabile that is not a "Persona Fisica" (a condominium, an association): required there; NO adds an
    # address. Read in the form (CheckSedeAmmistrativa). It follows the Area Clienti's Operatore, not the subject kind declared on
    # Identificazione Soggetto: an ESCO declared by a "Persona Fisica" Operatore was not asked (F, 2026-12-09 and three re-saves on
    # 2026-12-10). Never seen with a non-natural-person Operatore: the person answers it when it shows.
    s.append(Action("handoff", OFFICE_QUESTION, optional=True, reason="answer whether the administrative office is the registered one (and its "
                    "address if not): asked when the Soggetto Responsabile is not a natural person"))
    if mandate == "SI":
        # SI swaps "Dati Bancari" for the mandatario's codice fiscale and Partita IVA (seen, not saved); GSE checks them against the Area Clienti
        # (callAreaClientiMandatorio, ErrorMandatario) and the next step, "Dati Mandatario", asks the mandatario's IBAN: all the person's.
        s += [Action("handoff", "Codice Fiscale Mandatario", reason="type the mandatario's codice fiscale: GSE checks that the mandatario is registered "
                     "in the Area Clienti"),
              Action("handoff", "Partita IVA Mandatario", reason="type the mandatario's Partita IVA"),
              Action("press", "Avanti", wait_s=SAVE_WAIT_S)]
        return s
    banca = amm.get("banca")
    if banca and not iban_problems(banca.get("iban"), banca.get("iban_estero", "NO")) \
            and not swift_problems(banca.get("swift"), banca.get("iban_estero", "NO")):
        s += [Action("pick", "IBAN estero?", banca.get("iban_estero", "NO"), bank=True),
              Action("type", "IBAN", normalise_iban(banca["iban"]), bank=True)]
        if banca.get("swift"):
            s.append(Action("type", "Swift Code", banca["swift"].replace(" ", "").upper(), bank=True,
                            optional=banca.get("iban_estero", "NO") == "NO"))
    else:
        s.append(Action("handoff", "IBAN", reason="type the bank details (IBAN estero?, IBAN, SWIFT): the case has none "
                        "that pass the checks"))
    s.append(Action("press", "Avanti", wait_s=SAVE_WAIT_S))
    return s
