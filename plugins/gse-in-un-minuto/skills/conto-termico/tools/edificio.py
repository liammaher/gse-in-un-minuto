"""The building form ("Anagrafica Edifici", CT3StepAnagraficaEdifici v8) from a case's "edificio", as actions.

Nothing here opens a browser. `building_problems` says what the form would refuse; `building_plan` lists the fields in the
order and with the entry method that held on building H (portale.BUILDING_FORM_ENTRY): script values and picks for most,
real keystrokes for the description, real typing plus an exact suggestion for regione, provincia and comune, a typed date
with Escape, and a pause after the cadastral code. Saving is one real click on "Avanti" (REAL_CLICK_ONLY), which the person
confirms first: it writes the building to GSE.

Scope (v1): a building whose owner or user is not a PA (the form then asks residential or tertiary), "Immobile accatastato".
"""
import random
import re

from caso_pdc import Action, _guarded, number
from portale import (BUILDING_FORM_ENTRY, FILLED_BY_COMUNE, LOOKUP_WAIT_S, category_problems, date_entry_method,
                     fits_portal_decimals, sub_problems)

# Form label (without "*") -> (case key, action kind). Kinds as in caso_pdc.Action, plus "place" (real typing, then the
# exact suggestion) and "wait". Labels and order are BUILDING_FORM_ENTRY's.
_FIELDS = {
    "Il Proprietario o utilizzatore dell'immobile è una Pubblica Amministrazione o un Ente del Terzo Settore non economico?":
        ("pa", "pick"),
    "L'immobile è di un Comune con meno di 15.000 abitanti o è finalizzato ad attività pubblicistiche?":
        ("comune_piccolo_o_pubblicistico", "pick"),
    "L'intervento è relativo a:": ("relativo_a", "pick"),
    "L’intervento è relativo alla sostituzione di un impianto di climatizzazione che riguarda più edifici?":
        ("impianto_piu_edifici", "pick"),
    "Numero di edifici": ("numero_edifici", "type"), "Specificare Altro": ("tipologia_altro", "type"),
    "Stato Catastale Immobile": ("stato_catastale", "pick"),
    "L'intervento è realizzato su un edificio appartenente all':": ("ambito", "pick"),
    "Categoria": ("categoria", "pick"),
    "Destinazione d'uso ai sensi del D.P.R.412/93 e s.m.i": ("uso_dpr_412", "pick"),
    "Tipologia edilizia": ("tipologia_edilizia", "pick"),
    "CAP": ("cap", "type"), "Indirizzo": ("indirizzo", "type"), "Numero Civico": ("civico", "type"),
    "Indicare numero scale (numero/lettere etc.)": ("numero_scale", "type"),
    "Dichiarare il numero dei Sub presenti": ("numero_sub", "type"), "Sub": ("sub", "type"),
    "Anno di realizzazione (anche stimato)": ("anno_realizzazione", "type"),
    "Superficie utile (mq)": ("superficie_utile_m2", "type"), "Volume netto riscaldato (m3)": ("volume_netto_m3", "type"),
    "Codice Catastale Comune": ("codice_comune", "type"),
    "Foglio": ("foglio", "type"), "Particella": ("particella", "type"),
    "Descrizione edificio": ("descrizione", "keys"),
    "Regione": ("regione", "place"), "Provincia": ("provincia", "place"), "Comune": ("comune", "place"),
    "Data accatastamento": ("data_accatastamento", "date"),
}
_METHOD_KIND = {"script": None, "keys": "keys", "keys+suggestion": "place", "keys+escape": "date", "wait": "wait"}
NUMERIC = ("numero_edifici", "numero_sub", "anno_realizzazione", "superficie_utile_m2", "volume_netto_m3")  # number fields (definition)
REQUIRED = ("pa", "comune_piccolo_o_pubblicistico", "relativo_a", "impianto_piu_edifici", "stato_catastale", "ambito",
            "categoria", "uso_dpr_412", "tipologia_edilizia", "cap", "indirizzo", "civico", "numero_sub", "sub",
            "anno_realizzazione", "superficie_utile_m2", "volume_netto_m3", "codice_comune", "descrizione", "regione",
            "provincia", "comune", "data_accatastamento")
MAX_BUILDINGS = 5  # "Il numero massimo di edifici è 5" (live, 2026-11-30)
# What the form takes: letters and a slash too, at most 10 and 5 characters ("Particella has the maximum length of 5.", live).
CADASTRE = {"foglio": r"(?=.*[1-9A-Za-z])0*[0-9A-Za-z/]{1,10}", "particella": r"(?=.*[1-9A-Za-z])0*[0-9A-Za-z/]{1,5}"}
CADASTRE_MAX = {"foglio": 10, "particella": 5}
# A mapping building: its description starts like this, and its foglio and particella are made up on the spot.
MADE_UP_PREFIX = "PROVA MAPPATURA"
# In a pane plan (which travels through the chat) the made-up numbers are drawn inside the page instead: runner.js turns
# "@made-up:N" into N digits starting with 9 and never lets them out (as on building I, by hand).
MADE_UP_IN_PAGE = {"foglio": "@made-up:4", "particella": "@made-up:5"}


def made_up_cadastre(rng=random):
    """A foglio (4 digits) and particella (5 digits), both starting with 9, that no real property has. Made up for each new
    mapping building and never written anywhere: comune-foglio-particella is the building's code."""
    return str(rng.randint(9000, 9999)), str(rng.randint(90000, 99999))


def building_problems(b):
    """What the building form would refuse in this case's "edificio" ([] if none)."""
    out = []
    if b.get("pa") not in (None, "", "NO"):
        out.append("v1 covers a building whose owner or user is not a PA")
    if b.get("stato_catastale") not in (None, "", "Immobile accatastato"):
        out.append("v1 covers 'Immobile accatastato' only")
    missing = [f"edificio: {k} is missing" for k in REQUIRED if b.get(k) in (None, "")]
    if missing:
        return out + missing
    out += category_problems(b["ambito"], b["categoria"])
    subs = [s.strip() for s in str(b["sub"]).split(";")]
    if not re.fullmatch(r"\d+", str(b["numero_sub"])):
        out.append("numero di Sub: a whole number")
    else:
        out += sub_problems(int(b["numero_sub"]), str(b["sub"]))
    if len(set(subs)) != len(subs) or any(not re.fullmatch(r"[A-Za-z0-9/]+", s) for s in subs):
        out.append("Sub: separated by ';', each once")
    for k in ("superficie_utile_m2", "volume_netto_m3"):
        if not fits_portal_decimals(b[k]):
            out.append(f"{k}: the portal keeps two decimals")
    if b["relativo_a"] == "Intero edificio" and not b.get("numero_scale"):
        out.append("'Intero edificio' asks 'Indicare numero scale'")
    if b["impianto_piu_edifici"] == "SI" and not re.fullmatch(r"[1-5]", str(b.get("numero_edifici"))):
        out.append("'impianto più edifici' SI asks 'Numero di edifici', 1 to 5")
    if b["tipologia_edilizia"] == "Altro" and not b.get("tipologia_altro"):
        out.append("tipologia edilizia 'Altro' asks 'Specificare Altro'")
    if not re.fullmatch(r"\d{5}", str(b["cap"])):
        out.append("CAP: 5 digits")
    if not re.fullmatch(r"[A-Z]\d{3}", str(b["codice_comune"])):
        out.append("Codice Catastale Comune: a letter and 3 digits (e.g. D773)")
    if not re.fullmatch(r"\d{2}-\d{2}-\d{4}", str(b["data_accatastamento"])):
        out.append("Data accatastamento: dd-mm-yyyy")
    made_up = str(b["descrizione"]).startswith(MADE_UP_PREFIX) and not (b.get("foglio") or b.get("particella"))
    for k in ("foglio", "particella"):
        if b.get(k) in (None, ""):
            if not made_up:
                out.append(f"edificio: {k} is missing")
        elif not re.fullmatch(CADASTRE[k], str(b[k])):
            out.append(f"{k}: digits or letters, {'10' if k == 'foglio' else '5'} characters at most")
    return out


# What identifies a saved building: an edit leaves these as the page has them (the cadastre was drawn in the page and kept nowhere).
IDENTITY = ("descrizione", "regione", "provincia", "comune", "codice_comune", "foglio", "particella")


def edit_plan(b):
    """[Action, ...] for a saved building's form opened again ("Dettaglio Edificio", no request on it): every field but its identity
    (IDENTITY) and the lookups that follow it. Fields already holding the case's value are left by the runner; "Avanti" saves the rest."""
    keep = {label for label, (key, _) in _FIELDS.items() if key not in IDENTITY}
    return [a for a in building_plan({**b, "foglio": "-", "particella": "-"}, in_page=True) if a.label in keep]


def building_plan(b, rng=random, in_page=False):
    """[Action, ...] for the building form, in BUILDING_FORM_ENTRY order, each through the guard. Run building_problems
    first. A mapping building without foglio and particella gets made-up ones (made_up_cadastre), kept only in the plan;
    `in_page` (a pane plan) leaves them to be drawn in the page (MADE_UP_IN_PAGE)."""
    b = dict(b)
    if str(b.get("descrizione", "")).startswith(MADE_UP_PREFIX) and not (b.get("foglio") or b.get("particella")):
        if in_page:
            b.update(MADE_UP_IN_PAGE)
        else:
            b["foglio"], b["particella"] = made_up_cadastre(rng)
    out = []
    for label, method in BUILDING_FORM_ENTRY:
        if method == "wait":
            out.append(Action("wait", "lookup after the cadastral code", wait_s=LOOKUP_WAIT_S))
            continue
        key, kind = _FIELDS[label]
        value = b.get(key)
        if value in (None, ""):
            continue
        kind = _METHOD_KIND[method] or kind
        if key == "ambito":
            value = f"ambito {value}"  # the choices read "ambito residenziale", "ambito terziario"
        elif key in NUMERIC and kind == "type":
            value = number(value)
        if key == "numero_edifici" and b["impianto_piu_edifici"] != "SI" or key == "tipologia_altro" and b["tipologia_edilizia"] != "Altro":
            continue
        if key in CADASTRE_MAX and not str(value).startswith("@") and len(str(value)) > CADASTRE_MAX[key]:
            value = str(value).lstrip("0")  # zeros in front that the field has no room for
        # "numero scale" shows only with "Intero edificio"; the residential/tertiary question only for a non-PA owner.
        optional = key in ("numero_scale",)
        out.append(Action(kind, label, str(value), method=date_entry_method("building form") if kind == "date" else "",
                          optional=optional, num=key in NUMERIC))
        if label == "Comune":  # the comune's pick fills these (building I); empty means the pick did not register
            out += [Action("filled", f) for f in FILLED_BY_COMUNE]
    return [_guarded(a) for a in out]
