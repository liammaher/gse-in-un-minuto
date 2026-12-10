"""What the live GSE portal taught us (2026-11-28/29), as data and checks a script can use.

Nothing here opens a browser. A script that drives the Portaltermico asks `may_fill` before typing, `may_press`
before clicking, and `error_step` after each page; it writes nothing to disk without `redact`.
"""
import re
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

# --- Getting in ---------------------------------------------------------------------------------------------

AREA_CLIENTI = "https://areaclienti.gse.it/nac"
# Opened in a new tab while signed in to the Area Clienti, it signs in to the Portaltermico. It lands on
# gseorg1.my.site.com/s/ and needs about 20 seconds before PORTALTERMICO opens signed in. With an expired
# Area Clienti session it stays blank.
SSO = "https://auth.gse.it/oamfed/idp/initiatesso?providerid=SALESFORCE_PROD_SP"
SSO_WAIT_S = 20
# The Area Clienti login page opens under an "Avviso di servizio" dialog (service notices); its button is "Capito". The
# person closes it and signs in.
LOGIN_NOTICE_BUTTON = "Capito"
PORTALTERMICO = "https://gseorg1.my.site.com/contotermico/s/"
# Opened without SSO, the Portaltermico shows a Salesforce "Log in" page: the person must come in through SSO.
PORTALTERMICO_LOGIN = "/contotermico/s/login/"
# Once signed in through SSO, the Portaltermico's own addresses open signed in when typed or reloaded (dettaglio-edifici,
# a full navigation, 2026-11-29 night, browser pane): SSO is needed once per session, not per page.
SIGNED_IN_ADDRESSES_OPEN_DIRECTLY = True
# The Portaltermico's origin lets a script use localStorage and eval (checked live, 2026-11-29 night): tools/pane.py keeps
# the in-page code there and its loader reinstalls it, hash-checked, after a full page load (which drops window.CT3).
PAGE_ALLOWS_LOCAL_STORAGE = True
PAGE_ALLOWS_EVAL = True

# Pages take up to about 10 seconds, with blank moments and a spinner; "Avanti" on a section-2 intervention page
# took up to 15 (2026-11-29). A dialog's "Salva"/"Avanti" took about 6.
PAGE_WAIT_S = 10
SAVE_WAIT_S = 15
DIALOG_SAVE_WAIT_S = 6
# The menus need a wide window; clicks by position were reliable only at this size.
VIEWPORT = {"width": 1280, "height": 900}
# The browser pane: screenshots can freeze on an old frame; resizing to 1280×901 and back repaints it. After a resize, take a
# fresh screenshot before clicking by coordinate (the pane refuses otherwise). Read positions from the page, not from a
# screenshot, when in doubt.
VIEWPORT_REPAINT = {"width": 1280, "height": 901}

# Area Clienti pages that sent us back to Home when opened by address: reach them through the menu.
AREA_CLIENTI_MENU_ONLY = {
    "/practices/requests": "Richieste e Contratti",
    "/payments/received/settlements": "Pagamenti > Pagamenti in entrata",
    "/payments/toDo/invoiceToPaid": "Pagamenti > Pagamenti in uscita",
}

# Portaltermico pages, under PORTALTERMICO. The ones marked by id take IdEdificio, IdCT3 or c__IdCT3 and par1:
# never record those.
PAGES = {
    "home": "",
    "edifici": "dettaglio-edifici",
    "nuovo_edificio": "nuovo-edificio",  # also the locked building detail, by id
    "richieste": "elenco-richieste",  # by id
    "nuova_richiesta": "nuova-richiesta",  # by id
    "menu_richiesta": "accesso-diretto",  # by id
    "sezione_1": "accesso-diretto-richiedente",  # by id
    "sezione_2": "accesso-diretto-interventi",  # by id
    "sezione_3": "accesso-diretto-documentazione",  # by id
    "prenotazione_menu": "accesso-prenotazione",  # by id
    "prenotazione_sezione_1": "accesso-prenotazione-richiedente",  # by id
    "prenotazione_sezione_2": "accesso-prenotazione-interventi",  # by id
    "prenotazione_sezione_3": "accesso-prenotazione-documentazione",  # by id
    "diagnosi_energetiche": "diagnosi-energetiche",  # by id: the whole request on one page
    "valutazione_preliminare": "valutazione-preliminare",  # by id: the whole request on one page
    "cambia_operatore": "cambia-operatore",
}

# Where "Avanti" on "Dettagli Soggetto" lands for each route, and the OmniScript behind it (version seen 2026-11-29).
# Accesso diretto and prenotazione open a menu of three sections; the two valutazioni keep every step on one page.
ROUTE_CONTAINERS = {
    "Accesso Diretto": ("accesso-diretto", "CT3ContainerAccessoDiretto v2"),  # v1 until 2026-12-04
    "Accesso a Prenotazione": ("accesso-prenotazione", "CT3ContainerAccessoPrenotazione v1"),
    "Valutazione Diagnosi Energetiche": ("diagnosi-energetiche", "CT3ContainerDiagnosiEnergetica v4"),
    "Valutazione Preliminare Imprese": ("valutazione-preliminare", "CT3ContainerValutazionePreliminare v2"),
}
# The step sidebar of the one-page routes, as seen live. Diagnosi: no envelope step even with "Involucro opaco" ticked;
# Dati Amministrativi asks the IBAN (unless a mandatario is set). Preliminare: no interventions, no Dati Amministrativi
# and no IBAN, so the only stop is DSAN generation right after Dati Progetto. On both, "Dati Richiedente" is read-only
# (inherited from the Area Clienti) and needs only "Avanti". The diagnosi's interventions only say what the audit covers.
# The preliminare has no interventions, so its "Anagrafica Impianto Esistente" shows every block (terminals, hot
# water, lighting); on the diagnosi they follow the interventions ticked.
ROUTE_STEPS = {
    "Valutazione Diagnosi Energetiche": (
        "Identificazione Soggetto", "Dettagli Soggetto", "Dati Richiedente", "Dati di contatto", "Scelta Interventi",
        "DE", "Anagrafica Impianto Esistente", "Dati Amministrativi", "Tabella Incentivi",
        "Generazione DSAN da firmare", "Allegati", "Riepilogo"),
    "Valutazione Preliminare Imprese": (
        "Identificazione Soggetto", "Dettagli Soggetto", "Dati Richiedente", "Dati di contatto",
        "Anagrafica Impianto Esistente", "Dati Progetto", "Generazione DSAN da firmare", "Allegati", "Riepilogo"),
}
# "Edifici" lists the newest building first. Find a building's card by its Codice Edificio (comune-foglio-particella,
# shown on the card) before pressing its "Nuova Richiesta", never by position.
# An unsent CT3 draft is not listed in the Area Clienti's "Richieste e Contratti": find it under the building, on the
# Portaltermico ("Visualizza Richieste", then "Riprendi").

# A building takes one open request: "Nuova Richiesta" on a building that has one stops on "Attenzione!" (error_step),
# and the building's own data stay locked until that request is gone. The two creation steps (Identificazione
# Soggetto, Dettagli Soggetto with the route) lock once saved: choose subject and route before the first "Avanti".
CREATION_STEPS_LOCK = ("Identificazione Soggetto", "Dettagli Soggetto")

# Identificazione Soggetto: "Tipo Operatore", then for a Soggetto Responsabile its kind. A PA answers "Seleziona chi
# ha sostenuto le spese" and "assimilabile a" on this step; a Soggetto Privato answers who paid here and "assimilabile
# a" (with "Dimensione Impresa" for an Impresa) on Dettagli Soggetto, next to the route.
TIPO_OPERATORE = ("Soggetto Delegato", "Soggetto Responsabile")
SUBJECT_KINDS = ("Soggetto Privato", "Pubblica Amministrazione", "Ente Terzo Settore Economico",
                 "Ente Terzo Settore NON Economico", "ESCO", "Comunità energetica", "Configurazioni di autoconsumo",
                 "Soggetto pubblico art.13 comma 1 lettera b", "Soggetto privato art.13 comma 1 lettera c")
CHI_HA_PAGATO = ("Soggetto proprietario dell'immobile", "Detentore/utilizzatore dell'immobile")

# Routes offered on "Dettagli Soggetto", by the Soggetto Responsabile's kind (seen 2026-11-29 with a private
# Operatore: the portal did not check the declared kind against the Area Clienti). Prenotazione opened a draft even
# though GSE's news of 10-04-2026 says only accesso diretto reopened. The short table below covers the first cases
# seen; `routes_for` (further down) follows the page's own five formulas for every kind and owner.
ROUTES_BY_SUBJECT = {
    "Pubblica Amministrazione": ("Accesso Diretto", "Accesso a Prenotazione", "Valutazione Diagnosi Energetiche"),
    "Impresa": ("Accesso Diretto", "Valutazione Preliminare Imprese"),  # also asks "Dimensione Impresa"
    "Altro": ("Accesso Diretto",),
}
# "Impresa" is one answer to "Il Soggetto Responsabile è assimilabile a:" for a Soggetto Privato, asked on Dettagli
# Soggetto. A PA answers the same question on Identificazione Soggetto, from its own list (PA_ASSIMILABILE).
PRIVATO_ASSIMILABILE = ("Azienda agricola", "Impresa operante nel settore forestale", "Impresa", "Altro")
DIMENSIONE_IMPRESA = ("Piccola", "Media", "Grande")
PA_ASSIMILABILE = (
    "Comuni ≤ 15.000 abitanti", "15.000 abitanti<Comuni≤30.000 abitanti",
    "Ex Istituto Autonomo Case Popolari (ex-IACP)", "Cooperative di abitanti", "Società in house",
    "Società cooperative sociali", "Consorzi o associazioni di PA", "Enti pubblici economici",
    "Autorità di sistema portuale", "Enti elenco ISTAT", "Concessionari", "Uffici speciali per la ricostruzione",
    "Province", "Regioni", "Pubbliche amministrazioni centrali", "Comuni >30.000 abitanti", "Altro PA")

# The empty first entry of a dropdown: "-- Clear --" on pages, "-- Nessun valore --" in dialogs. Never a value.
DROPDOWN_BLANKS = {"-- Clear --", "-- Nessun valore --"}

# The step sidebar sits right of this x (at 1280 px wide): a click there on a completed step jumps back to it. Clicks on
# "blank space" (needed before some checkboxes and dropdowns) must stay left of it.
SIDEBAR_LEFT_EDGE_PX = 950

# Row tables (envelope, windows, shading, chargers, generators) open OmniScript dialogs named "...Modal": their
# definition is readable with tools/definition.js only while the dialog is open. Each ends on a "Successo" box to close.
DIALOG_SCRIPT_SUFFIX = "Modal"
# Saving a dialog: "Salva" (post-works roof, floor, wall, insulation, window, shading) or "Avanti" (pitch, PV module,
# section-1 dialogs). The insulation's "Salva" was seen live on building 1 (2026-12-08). The "Successo" box then closes with this button. A closed dialog's script can stay in the page:
# read a definition only while `.slds-modal.slds-fade-in-open` is there.
DIALOG_SAVE_BUTTONS = ("Salva", "Avanti")
DIALOG_CLOSE_BUTTON = "Chiudi"
# After "Nuovo Impianto" (CT3AnagraficaClimatizzatoreModal v5) no visible element was labelled "Chiudi"; the box's
# "X" at its top right closed it (2026-11-29). On the filler's live run (2026-11-29, night) the same X carried the title
# "Chiudi" (class slds-modal__close): inpage.js closeSuccess tries the title, then the class.
# A tall dialog scrolls inside itself (.slds-modal__content), not the page: bring a field into view before typing.

# Accesso diretto, section 2: how each Titolo II dialog opens (seen 2026-11-29). "row" items sit in a row's
# "Mostra azioni" menu. That menu can open upwards over its own button, so a second click on the button picks the
# last item: click once, wait, then click the item.
DIALOG_OPENERS = {
    "copertura post": ("row of the old roof", "Nuova Copertura Post-Intervento"),
    "falda": ("row of the new roof", "Nuova Falda"),
    "isolante": ("row of the new roof or wall", "Nuovo Isolante"),
    "solaio post": ("row of the old floor", "Nuovo Solaio Post-Intervento"),
    "parete post": ("row of the old wall", "Nuova Parete Post-Intervento"),
    "serramento": ("row of the old window", "Nuovo Serramento"),
    "schermatura": ("row of the new window", "Nuova Schermatura"),
    "colonnina": ("button", "Nuova Colonnina"),
    "modulo fotovoltaico": ("button", "Nuovo Modulo Fotovoltaico"),
    "inverter": ("row of a PV module", "Nuovo Inverter"),
    "generatore": ("row of the old generator", "Nuovo Generatore Post-Intervento"),
    "impianto esistente": ("button", "Nuovo Impianto"),  # Anagrafica Impianto Esistente, every route
    # Titolo III heat generation (seen 2026-11-29). The biomass item has no "Nuovo".
    "biomassa": ("row of the old generator", "Generatore Post-Intervento"),
    "collettore solare": ("button", "Nuovo Collettore"),
    "scaldacqua pdc": ("row of the old water heater", "Nuovo Generatore Post-Intervento"),
    "finanziamento": ("button", "Nuovo"),  # Cumulabilità, "altri finanziamenti" SI; row menu "Show More"
    # Reopening a saved row: its menu has "Modifica" and "Elimina" (collector, module); closing with the X saves nothing.
    "modifica": ("row of a saved element", "Modifica"),
}
# The button that saves each dialog, where it is not "Salva" (seen 2026-11-29).
DIALOG_SAVE_BUTTON = {"colonnina": "Avanti", "collettore solare": "Avanti", "falda": "Avanti", "isolante": "Avanti",
                      "modulo fotovoltaico": "Avanti", "inverter": "Avanti", "impianto esistente": "Avanti"}
# The dialog's own button is the one inside ".slds-modal": the page's "Avanti" stays visible behind it and would save the
# page instead (tools/inpage.js `dialogButton`). Row-menu items ("Nuovo Inverter", "Modifica") are role="menuitem": a
# script click on the item's link worked even while screenshots showed no menu (2026-11-29).
# The water heater a heat-pump water heater replaces must already be in section 1's "Anagrafica Impianto Esistente"
# (type "Scaldacqua elettrici" or "Scaldacqua a gas", "oggetto di intervento" SI); the page lists only those. Choosing
# "Scaldacqua elettrico" as hot-water production there adds "Numero di scaldacqua presenti" and "Potenza elettrica totale
# assorbita [kWe]".
WATER_HEATER_TYPES = ("Scaldacqua elettrici", "Scaldacqua a gas")


def water_heater_problems(existing_generators):
    """Before ticking "Scaldacqua in PdC": section 1 must hold a water heater that is "oggetto di intervento" SI, or the
    page has no row to open the dialog from. `existing_generators` is [{"tipologia": …, "oggetto_di_intervento": …}]."""
    if any(g.get("tipologia") in WATER_HEATER_TYPES and g.get("oggetto_di_intervento") == "SI" for g in existing_generators):
        return []
    return ["add the old water heater in Anagrafica Impianto Esistente (oggetto di intervento SI) first"]


# "Anagrafica Impianto Esistente" refuses to go on with no generator: "Aggiungere almeno un climatizzatore" (seen with BACS
# alone, 2026-11-29). Its lighting block shows with lighting or BACS ticked.
EXISTING_SYSTEM_NEEDS_GENERATOR = "Aggiungere almeno un climatizzatore"

# Section 2 steps the portal adds by itself: saving the nZEB page added "Intervento APE & DE" in accesso diretto
# (2026-11-29); in prenotazione insulation did the same (the audit is compulsory).
AUTO_ADDED_STEPS = {"Edifici ad energia quasi zero (NZEB)": "Intervento APE & DE",
                    "Involucro opaco": "Intervento APE & DE"}


def arrow_presses(options, choice, current=None):
    """ArrowDown presses that pick `choice` once a click has focused the dropdown, then Enter.

    `options` is the list as shown, blank entry first ("-- Clear --" or "-- Nessun valore --"), which counts as 0.
    The highlight starts on the dropdown's current value, not on the blank (seen 2026-11-29: from "Teleriscaldamento"
    one press went to "Cogenerazione"), so pass `current` when the field already holds a value. A negative result means
    ArrowUp. Presses sent in a burst were partly lost inside a dialog: prefer `PICK_OPTION_EVENTS`.
    """
    if choice in DROPDOWN_BLANKS:
        raise ValueError("the blank entry is never a value")
    if choice not in options:
        raise ValueError(f"not offered: {choice!r}")
    options = list(options)
    if not (options and options[0] in DROPDOWN_BLANKS):
        options = [None] + options
    start = options.index(current) if current in options else 0
    return options.index(choice) - start


# The way of picking a dropdown choice that held every time (2026-11-29, pages and dialogs): click the input (a script
# click is enough), wait about half a second, then dispatch these events, in order, on the visible element with
# role="option" whose text is the choice. A plain option.click() emptied the field instead.
PICK_OPTION_EVENTS = ("pointerdown", "mousedown", "pointerup", "mouseup", "click")

# The Portaltermico is one Salesforce page: earlier pages' components stay in the DOM, hidden. A script that took the
# first "Riprendi Richiesta" it found reopened another building's draft (2026-11-29). Act only on elements with a
# non-zero size, and pick a card's button by its distance from the card's own text (Codice Edificio or description).
# Dialogs: several ".slds-modal.slds-fade-in-open" can exist at once, all but one hidden; the open one is the visible one.
# Some dialogs (Cumulabilità's funding row) render their fields outside the modal element: search the whole page.


# Setting a field's value by script (native value setter, then input, change and blur events) is fast, and the portal
# kept it for most text and number fields of pages and row dialogs in sections 1 and 2 (checked by reopening a saved
# dialog, 2026-11-29). It did NOT register in these places: type them for real (click, select all, type, Tab), and read
# back a value that depends on them (a total, the card on the buildings list).
SCRIPT_TYPING_FAILS = (
    "date picker",  # the value shows, then is dropped: type dd-mm-yyyy and Escape
    "place name",  # Regione, Provincia, Comune: no suggestions appear without real keystrokes
    "Descrizione edificio",  # saved blank, while the building's other script-typed fields were kept
    "Cumulabilità",  # "Costi totali non ammissibili": the investment total did not move
    "funding row",  # Cumulabilità's "Nuovo" dialog: name and amounts lost, the row showed its record id
    "Codice Destinatario",  # Dati Amministrativi: the field read back empty straight after
)
# Buttons a script click did not press: use a real click (the page saved nothing otherwise).
REAL_CLICK_ONLY = ("Avanti on the building form",)
# A script click (element.click()) DID press these (2026-11-29; building I's run added "Nuovo Edificio" and the menu link):
SCRIPT_CLICK_PRESSES = (
    "Avanti on the creation steps", "Avanti on every section page", "Avanti on the ESCO step",
    "Avanti on Dati Amministrativi", "Avanti on Cumulabilità", "Avanti on Dichiarazioni",
    "Nuovo Edificio", "Nuova Richiesta", "Visualizza Richieste", "Riprendi Richiesta", "Nuovo … buttons",
    "section buttons", "row-menu links", "dialog buttons", "the Successo X",
    "the site's menu links (Edifici: an <a> whose text is 'Edifici'; inpage.js stays installed)",
)


CARD_REACH_PX = 200  # a card's own buttons are within about 60 px, the next card's about 350 away (building J)


def card_button(anchor_top, buttons):
    """The button that belongs to a card: the one nearest, vertically, to the card's own text (its Codice Edificio or
    description). `buttons` is [(top, button), ...] for the VISIBLE buttons with the wanted label; hidden copies from
    earlier pages must already be left out. Positions in the same unit as `anchor_top`."""
    near = [b for b in buttons if abs(b[0] - anchor_top) <= CARD_REACH_PX]
    if not near:
        raise ValueError("no visible button on that card")
    return min(near, key=lambda b: abs(b[0] - anchor_top))[1]


def needs_real_typing(where):
    """True if a script-set value is known to be dropped in this place (see SCRIPT_TYPING_FAILS)."""
    return any(w.lower() in (where or "").lower() for w in SCRIPT_TYPING_FAILS)


# A save can come back as a red box titled after the server action ("CT3salvaAnagrafica") with "Disconnected or
# Canceled" and the buttons "Go Back" and "Continue" (2026-11-29). "Go Back", then "Avanti" again, saved it.
TRANSIENT_SAVE_ERROR = "Disconnected or Canceled"
TRANSIENT_SAVE_RETRY = "Go Back"

# --- What never leaves the page -----------------------------------------------------------------------------

# Page text joins neighbouring elements without spaces ("CT3-…Bozza", "Codice Fiscale…Partita", live "PROVAModalità"), so no
# pattern here relies on a word boundary. IdFundingRequest joins IdCT3 on the prenotazione and diagnosi pages (2026-11-29).
_ID_PARAMS = re.compile(r"""((?:c__)?(?:IdEdificio|IdCT3|IdFundingRequest|par1|recordId)["']?\s*(?:=|:|%3D)\s*["']?)[^&#\s"'%<,}]+""", re.I)
_RECORD_PATH = re.compile(r"(/(?:detail|r)/)[A-Za-z0-9]{15,18}")
# Every section page prints "N° pratica: CT3-…", and "Visualizza Richieste" shows it as a title.
_REQUEST_CODE = re.compile(r"CT3[\s ]*[-–‑][\s ]*\d[\d-]{3,}", re.I)
# The building's code, comune-foglio-particella: the duplicate warning ("il seguente edificio è già stato inserito …") prints it.
# Only where it is one: an invoice ("F001-2026-12") or a model ("R290-8-230") has the same shape. The warning is cut whole, up to its
# next sentence, whatever joins or separates the code.
_CADASTRE = re.compile(r"(già stato inserito)(?!\s*\[codice edificio\]).*?(?=Verificare|$)", re.I | re.S)
_CADASTRE_LABEL = re.compile(r"(Codice\s+Edificio\s*:?\s*)[A-Z]\d{3}(?:\s*[-–‑]\s*[0-9A-Z/]{1,10}){2,3}", re.I)
_GENERATOR = re.compile(r"GEN[\s ]*[-–‑][\s ]*\d{3,}", re.I)
# An IBAN is a country's two letters, two digits and that country's own length (ISO 13616), whatever separates them; a code or a
# measure ("DN25 rame 1500", "WP12 2023 0456") has no such country. The check digits are not asked for: a mistyped one goes too.
IBAN_LENGTHS = {"AD": 24, "AE": 23, "AL": 28, "AT": 20, "BA": 20, "BE": 16, "BG": 22, "CH": 21, "CY": 28, "CZ": 24, "DE": 22, "DK": 18, "EE": 20,
                "ES": 24, "FI": 18, "FR": 27, "GB": 22, "GE": 22, "GI": 23, "GR": 27, "HR": 21, "HU": 28, "IE": 22, "IL": 23, "IS": 26, "IT": 27,
                "LI": 21, "LT": 20, "LU": 20, "LV": 21, "MC": 27, "MD": 24, "ME": 22, "MK": 19, "MT": 31, "NL": 18, "NO": 15, "PL": 28, "PT": 25,
                "RO": 24, "RS": 22, "SA": 24, "SE": 24, "SI": 19, "SK": 24, "SM": 27, "TN": 24, "TR": 26, "UA": 29, "VA": 22, "XK": 20}
_IBAN = re.compile("|".join(f"{c}[\\s.-]?\\d[\\s.-]?\\d(?:[\\s.-]?[A-Z0-9]){{{n - 4}}}" for c, n in IBAN_LENGTHS.items()), re.I)
# A codice fiscale (persona fisica), omocodia included: page messages quoted in a filler's stop reasons could carry one.
_CF = re.compile(r"[A-Z]{6}[0-9LMNPQRSTUV]{2}[ABCDEHLMPRST][0-9LMNPQRSTUV]{2}[A-Z][0-9LMNPQRSTUV]{3}[A-Z]", re.I)
_PIVA = re.compile(r"(?<!\d)\d{11}(?!\d)")
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_SWIFT = re.compile(r"((?<![A-Za-z])(?:[Ss][Ww][Ii][Ff][Tt]|[Bb][Ii][Cc])(?:\s*[Cc]ode)?\)?\s*[:=]?\s*)[A-Z]{6}[A-Z0-9]{2}(?:[A-Z0-9]{3})?(?![A-Za-z0-9])")
# "Cambia Operatore" names the Operatore in use: "Stai operando per conto di <name>" (seen 2026-11-29, night).
# The name runs to the end of the line, the next tag or "Modalità"; a message after it stays only when it clearly is one.
# The buildings list words it otherwise (live, 2026-11-30): "Stai operando per conto dell'operatore <name> e visualizzando gli edifici
# creati con l'operatore <name>".
_OPERATOR_NAME = re.compile(r"((?:dell|l)['’]operatore)\s+(?!in uso|…).*?(?=\s+e\s+visualizzando|\n|<|$)", re.I)
_OPERATING_FOR = re.compile(r"(Stai\s+operando\s+per\s+conto\s+di)\s*(?:<[^>]*>\s*)*[^\n<]*?(?=Modalità|\n|<|\.\s+(?=Errore|Attenzione|Il campo)|$)", re.I)


def _mod97(iban):
    v = re.sub(r"[\s-]", "", iban).upper()
    return bool(re.fullmatch(r"[A-Z]{2}\d{2}[A-Z0-9]{11,30}", v)) and 2 <= int(v[2:4]) <= 98 \
        and int("".join(str(int(c, 36)) for c in v[4:] + v[:4])) % 97 == 1


def _iban_or_text(m):
    """"[IBAN]" for a match written together, in groups, or with its check digits right; ordinary words that only happen to
    have the length stay."""
    t = m.group(0)
    v = re.sub(r"[\s.-]", "", t)
    digits = sum(c.isdigit() for c in v)
    groups = re.fullmatch(r"[A-Za-z]{2}[\s.-]?\d{2}(?:[\s.-]?[A-Za-z][\s.-]?\d{5}[\s.-]?\d{5}[\s.-]?\w{12}|(?:[\s.-]\w{4})+(?:[\s.-]\w{1,3})?)", t)
    return "[IBAN]" if digits >= 8 and (v == t or groups or _mod97(v)) else t


def has_iban(text):
    """Whether a text holds an IBAN whose check digits are right, whatever separates its characters."""
    up = text.upper()
    return any(_mod97(re.sub(r"[\s.-]", "", m.group(0))) and not up[m.end():m.end() + 1].isalnum() and not (m.start() and up[m.start() - 1].isalnum())
               for m in _IBAN.finditer(up))


def redact(text):
    """The text with request and generator codes, record ids, IBANs, SWIFTs, codici fiscali, partite IVA, e-mails and the
    Operatore's name replaced. Names and phone numbers have no shape to go by: nothing that holds them is passed here."""
    if re.search(r"Stai\s+operando\s+per\s+conto", text, re.I):
        text = _OPERATOR_NAME.sub(r"\1 …", text)
    text = _OPERATING_FOR.sub(r"\1 …", text)
    text = _IBAN.sub(_iban_or_text, text)
    text = _CF.sub("[CF]", text)
    text = _ID_PARAMS.sub(r"\1…", text)
    text = _RECORD_PATH.sub(r"\1…", text)
    text = _REQUEST_CODE.sub("CT3-…", text)
    text = _GENERATOR.sub("GEN-…", text)
    text = _CADASTRE.sub(r"\1 [codice edificio] ", text)
    text = _CADASTRE_LABEL.sub(r"\1[codice edificio]", text)
    text = _SWIFT.sub(r"\1[SWIFT]", text)
    text = _EMAIL.sub("[email]", text)
    return _PIVA.sub("[P.IVA]", text)


def redact_data(data):
    """Every string of a structure redacted (before it becomes JSON: redacting the JSON itself could break it)."""
    if isinstance(data, dict):
        return {redact(str(k)): redact_data(v) for k, v in data.items()}
    if isinstance(data, (list, tuple)):
        return [redact_data(v) for v in data]
    return redact(data) if isinstance(data, str) else data


# --- What the tool never does -------------------------------------------------------------------------------

# Fields only the person fills, always: declarations, the DSAN code, credentials. By OmniScript element name
# (tools/definition.js) or by visible label. The diagnosi and preliminare routes call the DSAN code "Codice Richiesta".
_NEVER_FILL_NAMES = re.compile(r"dichiarazione\d|dsan|passw|^pin$|^otp$|userid|username", re.I)
_NEVER_FILL_LABELS = re.compile(r"(?:^| )(?:dsan|codice richiesta|password|pin|otp|userid|user id|nome utente|codice di verifica|"
                                r"codice monouso|codice di sicurezza|codice temporaneo)(?: |$)")
# Bank fields ("IBAN estero?", IBAN, SWIFT/BIC; element names IBAN_EST__c, IBAN__c, Text1 under BlockIBAN_EST, Swift_Code__c,
# Swift_Code_EST). The production filler may fill them (decided by the software's owner, 2026-11-29), but only when the
# caller says so with bank_ok=True, i.e. the IBAN comes from the person's own case data, unchanged, and passed
# iban_problems / swift_problems. Never invented, never guessed, never written to a log or file (redact strips it).
_BANK_NAMES = re.compile(r"iban|swift|\bbic\b|_bic_", re.I)
_BANK_LABELS = re.compile(r"(?:^| )(?:iban|i b a n|bic|swift\w*|coordinate bancarie)(?: |$)")


def plain(text):
    """Lower case, letters and digits only, single spaces: how labels and buttons are compared (runner.js `plain` is the same)."""
    text = re.sub("[\u00ad\u200b-\u200f\u2060\ufeff]", "", text or "")  # invisible characters would split a word
    return re.sub(r"[^a-z0-9àèéìòù]+", " ", text.lower()).strip()


def is_bank_field(name="", label=""):
    """True for "IBAN estero?", the IBAN and the SWIFT/BIC fields."""
    return bool(_BANK_NAMES.search(name or "") or _BANK_LABELS.search(plain(label)))


def may_fill(name="", label="", bank_ok=False):
    """None if the tool may type into this field, else why not.

    `bank_ok`: the caller is filling the person's own bank details from their case data (see is_bank_field). Without it
    bank fields stay the person's. Declarations, the DSAN code and credentials are refused whatever is passed."""
    if _NEVER_FILL_NAMES.search(name or "") or _NEVER_FILL_LABELS.search(plain(label)):
        return "the person fills this field: declarations, DSAN code and credentials are theirs"
    if is_bank_field(name, label) and not bank_ok:
        return "bank details: fill them only from the person's own data, with bank_ok=True after iban_problems() is []"
    return None


# A declaration to accept is an OmniScript "Disclosure" element: a text and a tick box. They sit on the Dichiarazioni
# step and also inside intervention pages (the accesso-diretto charger page has three, under "Si prega di accettare
# tutte le dichiarazioni", seen 2026-11-29).
# The boxes the tool ticks are the interventions'; every other box is taken for a declaration (in the page a declaration is a
# plain checkbox, often with no label of its own).


def may_tick(element_type="", label=""):
    """None if the tool may tick this box, else why not."""
    if (element_type or "").strip().lower() != "disclosure" and (label or "").strip().lstrip("*").strip() in MAY_TICK:
        return None
    return "not an intervention's box: the person ticks it (declarations are theirs)"


# Buttons the tool never presses, whatever the page.
NEVER_PRESS = {
    "invia": "sending is the person's",
    "invia richiesta": "sending is the person's",
    "download pdf": "the signed request is the person's",
    "elimina richiesta": "deleting needs the account owner's word",
    "modifica richiesta": "it reopens frozen data and makes a new DSAN",
    "registra operatore": "registering an Operatore needs the account owner's word",
    "confermo": "confirming is the person's",
    "accetta": "accepting terms is the person's",
    "accetta tutti": "accepting terms is the person's",
}

# Any other button whose words start like these (plain(): lower case, no accents lost, no punctuation): sending, signing, deleting,
# accepting, generating, paying, registering, downloading. Kept as one pattern, used as it is by runner.js.
NEVER_STEMS = ("(?:^| )(?:ri)?(?:invi[aoe]|inviare|inoltra|trasmett|trasmission|firm[aoe]|firmare|sottoscriv|elimin|cancella|rimuov|conferm|accett|"
               "acconsent|autorizz|dichiar|finalizz|presenta|(?:genera|generare|generazione|paga|paghiamo|pagare)(?: |$)|scaric|download|registra|"
               "password|annulla richiesta|modifica la richiesta|dsan|submit|send|sign|delete|remove|accept|confirm|agree|pay)")
# The buttons that go on to the next step: the step check applies to all of them.
FORWARD = ("avanti", "next", "continue", "continua", "prosegui", "procedi")
# A step whose name holds these is a stop step even if the portal words it differently (GSE's guide: "Generazione DSAN").
STOP_STEMS = "(?:^| )(?:dsan|generazione documenti)(?: |$)"

# Steps the tool must not enter: "Avanti" into one of them generates the DSAN or leads past it.
STOP_STEPS = {"Avviso Generazione Documenti", "Generazione DSAN da firmare", "Allegati", "Riepilogo"}
# Steps the person completes (ticking the declarations); the tool may read them, never tick or leave them.
PERSON_STEPS = {"Dichiarazioni", "Requisiti"}


def current_step(steps):
    """The label of the step in progress, from the inventory's "steps"."""
    return next((s["label"] for s in steps if s.get("state") == "In Progress"), None)


def error_step(steps):
    """The current step if it is an error the script stopped on (e.g. "Attenzione!" for a second request)."""
    step = current_step(steps) or ""
    return step if re.match(r"(attenzione|errore?)( |$)", plain(step)) else None


def may_press(button, steps=(), person_done=False):
    """None if the tool may press this button on a page with these steps, else why not.

    `person_done`: the person has completed the step they own (ticked the declarations themselves) and said to go
    on. Only then may the tool press "Avanti" to save it (2026-11-29). It never lifts STOP_STEPS.
    """
    key = plain(button)
    if key in NEVER_PRESS:
        return NEVER_PRESS[key]
    if re.search(NEVER_STEMS, key):
        return "sending, signing, deleting, accepting or generating is the person's"
    if not any(word in FORWARD for word in key.split()) and "passo successivo" not in key:
        return None
    if not steps:
        return None
    labels = [plain(s["label"]) for s in steps]
    now = list(dict.fromkeys(plain(s["label"]) for s in steps if s.get("state") == "In Progress"))
    if len(now) != 1:
        return "no single current step"
    here = now[0]
    stop, person = {plain(s) for s in STOP_STEPS}, {plain(s) for s in PERSON_STEPS}

    shown = {plain(s["label"]): s["label"] for s in steps}

    def is_stop(label):
        return label in stop or bool(re.search(STOP_STEMS, label))
    if is_stop(here):
        return f"already on {shown[here]}: stop"
    if here in person and not person_done:
        return f"{shown[here]} is the person's to complete"
    if re.match(r"(attenzione|errore?)( |$)", here):
        return f"{shown[here]} is an error step: the person reads it"
    later = labels[labels.index(here) + 1:]
    if later and is_stop(later[0]):
        return f"the next step is {shown[later[0]]}"
    return None


# --- Typing values the way the portal takes them ----------------------------------------------------------


def portal_date(day):
    """dd-mm-yyyy, as shown and typed (see the typing notes below for when typing a date works)."""
    if not isinstance(day, date):
        raise TypeError("a datetime.date")
    return day.strftime("%d-%m-%Y")


def portal_decimal(value, places=2):
    """A decimal comma, as the fields show it: 3.5 -> "3,50".

    Number fields keep 2 decimals: a typed 0,035 (an insulant's conductivity) was shown as 0,03. Check a value
    needing more before typing it.
    """
    q = Decimal(str(value)).quantize(Decimal(1).scaleb(-places), ROUND_HALF_UP)
    return f"{q:f}".replace(".", ",")


def fits_portal_decimals(value, places=2):
    """True if the value survives a number field unchanged (fields keep 2 decimals)."""
    d = Decimal(str(value))
    if not d.is_finite() or abs(d) >= Decimal(10) ** 20:
        return False
    return d == d.quantize(Decimal(1).scaleb(-places))


# How typing behaves (seen 2026-11-28/29). A filler types, waits TYPE_SETTLE_S, and reads the field back.
TYPE_SETTLE_S = 2
# - A field typed straight after a field that triggers a lookup loses its text: the building form's "Foglio", right
#   after the comune's cadastral code, was lost every time. Retype after a pause.
RETYPE_AFTER = {"Foglio": "codice comune catastale"}
# Waiting this long after leaving the cadastral code (Tab) let "Foglio" and "Particella" keep what was typed (buildings F
# and G, 2026-11-29).
LOOKUP_WAIT_S = 3
# - Typing into a field that already holds text appends: a year became "20052005". Select all before typing.
# - Dates: typing dd-mm-yyyy, then Escape to close the calendar, held on 2026-11-29 in "Data accatastamento", "Data di
#   nascita" and the preliminare's two "Data presunta" fields. On section-2 intervention pages it did NOT: the field came
#   back empty, and two dates typed in a row ran into one field (see DATE_ENTRY). An earlier typed date was refused, its error line moving
#   every field below, so read the field back and fall back to the calendar. The calendar's year list ignored typing.
#   A date before a field's minDate shows "Non è possibile selezionare questa data. Data minima selezionabile …".
# - Answers that open fields (a combustion generator adds nominal power, "Intero edificio" adds "numero scale",
#   indoor lighting adds the colour-rendering index) move the fields below: find a field again after each choice.
# - A field at its length limit shows "Hai raggiunto il numero massimo di caratteri consentiti" (CAP at 5 digits): a
#   notice, not an error. Read the value back rather than treating the red text as a refusal.
# - A number field can start at "0,00" (the audit's cost): select all before typing, as above.
# - Tab stops on help icons ("… Help") between fields: click each field rather than tabbing.


def pick_suggestion(suggestions, wanted):
    """The suggestion to click for a place name: an exact match, never the first entry.

    Regione, provincia and comune come from a suggestion list; typing "Roma" did not put plain "ROMA" first.
    """
    exact = [s for s in suggestions if s.strip().casefold() == wanted.strip().casefold()]
    if len(exact) != 1:
        raise ValueError(f"{len(exact)} exact matches for {wanted!r}: pick by hand")
    return exact[0]


# --- Choices the portal refuses (seen live or in the definitions) -------------------------------------------

TITOLO_II = ("Involucro opaco", "Chiusure Trasparenti", "Schermature", "Edifici ad energia quasi zero (NZEB)",
             "Sistemi di illuminazione", "Tecnologie di building automation",
             "Colonnine di ricarica di veicoli elettrici", "Impianti solari fotovoltaici")


def intervention_problems(chosen, tertiary):
    """Why the "Scelta Interventi" boxes would be refused: [] if they are fine.

    Titolo II needs a building in "ambito terziario" (a residential one refuses it); nZEB goes alone, with no other box
    of either Titolo ("Se si seleziona l'intervento Edifici ad energia quasi zero non si possono selezionare altri
    interventi.", seen with biomass, solar and water heater ticked, 2026-11-29); chargers and PV need a heat pump (tick
    it first or their boxes stay off). Unticking an intervention later removes its page; the others keep their values,
    and so do the envelope records of section 1.
    """
    chosen = set(chosen)
    out = []
    if chosen & set(TITOLO_II) and not tertiary:
        out.append("Titolo II needs a tertiary building")
    nzeb = "Edifici ad energia quasi zero (NZEB)"
    if nzeb in chosen and len(chosen) > 1:
        out.append("nZEB cannot be combined with any other intervention")
    for needs_pdc in ("Colonnine di ricarica di veicoli elettrici", "Impianti solari fotovoltaici"):
        if needs_pdc in chosen and "Pompe di calore" not in chosen:
            out.append(f"{needs_pdc} needs Pompe di calore")
    return out


# Anagrafica Involucro Esistente asks for at least one roof, floor, wall and window when envelope works are chosen
# (four warnings until each exists), and each roof needs at least one "Dettaglio Copertura".
ENVELOPE_RECORDS = ("Copertura", "Solaio", "Parete", "Chiusura")


def date_problems(end, last_payment, today):
    """Accesso diretto: why the works-end and last-payment dates would be refused ([] if fine).

    From the page definition (CT3Block2AD v3): DATEDIFF(today, end) > 90 and DATEDIFF(last payment, end) > 120 raise
    the two errors, and the end date's calendar stops at today + 90 days. Taken as distances in days.
    """
    out = []
    if abs((today - end).days) > 90:
        out.append("works end more than 90 days from the request")
    if abs((last_payment - end).days) > 120:
        out.append("works end more than 120 days from the last payment")
    return out


def cost_report_problems(total, imponibile, iva):
    """"Rendicontazione costi": Imponibile + IVA must equal the page's total cost ("Il totale non corrisponde...")."""
    return [] if Decimal(str(imponibile)) + Decimal(str(iva)) == Decimal(str(total)) else ["Imponibile + IVA ≠ total cost"]


# Limits a value must meet, by dialog or page (live and from the dialogs' definitions, 2026-11-29). Each entry:
# field -> (test, message). A filler checks the case file against these before typing; the portal shows the same
# messages or warnings. Unit costs over GSE's caps are not refused: the portal warns and uses the cap.
LIMITS = {
    "relamping": {"power_ratio": (lambda v: v < 0.5, "new power / regulatory minimum must be < 0,5")},
    "colonnina": {"power_kw": (lambda v: v >= 7.4, "La potenza minima deve essere maggiore o uguale a 7,4 kW")},
    "schermatura": {
        "performance_class": (lambda v: v > 3, "class must be above 3"),
        "gtot": (lambda v: v <= 0.35, "Il fattore solare (gtot) deve essere ≤ 0,35"),
    },
    "modulo fotovoltaico": {
        "load_resistance_pa": (lambda v: v >= 5400, "Valore minimo ammesso pari a 5.400"),
        "temp_coefficient": (lambda v: v >= -0.37, "Valore minimo ammesso -0,37"),
    },
    "inverter": {"efficiency_97": (lambda v: v is True, "European efficiency must be at least 97%")},
}
CAPS = {  # where the portal switches to the capped cost (from the dialogs' formulas)
    "colonnina_eur_per_kw": 1200,
    "colonnina_eur_per_point_single_phase": 2400,
    "colonnina_eur_per_point_three_phase": 8400,
    "colonnina_infrastructure_50_100_kw": 60000,
    "colonnina_infrastructure_over_100_kw": 110000,
}


def limit_problems(dialog, values):
    """Messages for the values that break LIMITS[dialog]; unknown fields are ignored."""
    return [msg for field, (ok, msg) in LIMITS.get(dialog, {}).items() if field in values and not ok(values[field])]


def window_problems(old, new):
    """The new window may not be larger than the one it replaces, nor replace more windows than section 1 holds."""
    out = []
    if new["height_cm"] > old["height_cm"] or new["width_cm"] > old["width_cm"]:
        out.append("Il nuovo serramento non deve avere altezza e larghezza maggiore di quello sostituito.")
    if new["count"] > old["count"]:
        out.append("il numero di chiusure sostituite supera quello inserito nell'involucro esistente")
    return out


def pv_register_problems(modules_registers):
    """All PV modules on no register or on the same one (DL 181/2023, art. 12)."""
    return [] if len(set(modules_registers)) <= 1 else ["E' stato selezionato un registro differente"]


# --- Businesses in accesso diretto (CT3Block1AD v2, seen 2026-11-29 on a made-up "Impresa" request) ------------------

# "Impresa" for the checks below: the SR, owner or holder is an "Ente Terzo Settore Economico", or "assimilabile a" one of:
BUSINESS_ASSIMILABILE = ("Azienda agricola", "Impresa operante nel settore forestale", "Impresa")
TITOLO_III = ("Pompe di calore", "Sistemi ibridi", "Generatori a biomassa", "Impianti solari termici", "Scaldacqua in PdC",
              "Allaccio sistemi teleriscaldamento efficiente", "Microcogenerazione a fonte rinnovabile")
# II.A's "Tipo Intervento realizzato" (CT3Block2AD v4): a multi-select, taken as one box per kind under its option's label (never seen on screen).
ENVELOPE_WORK_BOXES = ("Coperture", "Isolamento solai (pavimenti)", "Isolamento pareti perimetrali")
MAY_TICK = frozenset(TITOLO_II + TITOLO_III + ENVELOPE_WORK_BOXES)  # the only boxes the tool ticks (may_tick, runner.js tick)
# A business's heat pumps are locked to electric, and its hybrids to the kind without gas boilers or gas heat pumps.
BUSINESS_HEAT_PUMP_TYPE = "Pompe di calore elettriche"
BUSINESS_HYBRID_TYPE = "Sistemi ibridi che non integrano caldaie a gas e/o pompe di calore a gas"  # definition only


def business_energy_problems(chosen, epi_ante=None, epi_post=None, zone_a=None, zone_c=None,
                             improved_40=None, epgl_ante=None, epgl_post=None):
    """What Scelta Interventi shows a business with at least one Titolo II box ticked ([] if fine).

    The blocks "Criteri Ammissibilità Imprese" (Epi ante, Epi post) and "Localizzazione degli interventi" appear only then.
    Reduction = 100 − post / ante × 100: at least 10 % for one Titolo II intervention alone, 20 % for several, or for one
    with any Titolo III. The two assisted-area questions share one label (help: art. 107(3) lettera a / lettera c) and
    can't both be SI. "miglioramento ... di almeno il 40 %" SI adds EPgl,tot ex ante and ex post. All seen live.
    """
    chosen = set(chosen)
    titolo_ii = len(chosen & set(TITOLO_II))
    if not titolo_ii:
        return []
    out = []
    if epi_ante and epi_post is not None:
        reduction = 100 - Decimal(str(epi_post)) / Decimal(str(epi_ante)) * 100
        needed = 10 if titolo_ii == 1 and not chosen & set(TITOLO_III) else 20
        if reduction < needed:
            out.append(f"L'energia primaria non è stata ridotta del {needed}%")
    if zone_a == "SI" and zone_c == "SI":
        out.append("Non è possibile selezionare due zone assistite contemporaneamente")
    if improved_40 == "SI" and epgl_ante and epgl_post is not None:
        if 100 - Decimal(str(epgl_post)) / Decimal(str(epgl_ante)) * 100 < 40:
            out.append("ATTENZIONE: l'energia primaria non è stata ridotta del 40%")
    return out


# Section 3's "Cumulabilità" step: the server skips it (skipStepCumulabilita) for a private subject not "assimilabile a" a
# business (seen: no step for "Altro"; step present for "Impresa"). The definition's formulas cover PA / ETS non economico
# and businesses. It comes after Dati Amministrativi, so the IBAN (the person's) is typed before it can be seen.
# An ESCo working for a private "Altro" owner had no Cumulabilità either (sidebar, 2026-11-29); other ESCo owners not seen.
def has_cumulabilita(subject_kind, assimilabile=""):
    """Whether section 3 lists "Cumulabilità" for this Soggetto Responsabile (accesso diretto)."""
    if subject_kind in ("Pubblica Amministrazione", "Ente Terzo Settore NON Economico", "Ente Terzo Settore Economico"):
        return True
    return subject_kind == "Soggetto Privato" and assimilabile in BUSINESS_ASSIMILABILE


def cumulabilita_recalculated(incentive, eligible, funded_share, max_intensity):
    """A business's "Incentivo Conto Termico ... ricalcolato" for one Titolo: MIN(incentive, (max intensity − funded share
    / eligible costs) × eligible costs). Seen: 1.250 incentive, 2.500 eligible, 500 funded, 0,65 -> 1.125,00. A funding row
    that is not State aid ("E' un incentivo/finanziamento statale?" NO) shows "Le risorse non sono cumulabili"."""
    incentive, eligible, funded = (Decimal(str(v)) for v in (incentive, eligible, funded_share))
    capped = (Decimal(str(max_intensity)) - funded / eligible) * eligible
    return min(incentive, capped).quantize(Decimal("0.01"))


# A funding row in Cumulabilità ("altri finanziamenti" SI > "Nuovo"): the register the COR code is on.
COR_REGISTERS = ("SIAN", "RNA")


def funding_problems(rows, eligible, incentive, max_intensity):
    """What Cumulabilità shows for a business's funding rows ([] if fine). Each row: {"statale": "SI"/"NO", "nome",
    "importo", "cor", "registro", "quota"} (quota = share covering eligible costs of the Titolo).

    Seen live: a non-State row shows "Le risorse non sono cumulabili"; a row saved without amounts shows "Attenzione! Campi
    obbligatori." and, as the share is then 0 %, "ATTENZIONE! Importo dei finanziamenti superiore a quello delle spese
    indicate." (the definition shows it when the share is <= 0 or > 100 %). Definition: a negative recalculated incentive
    shows "... supera la percentuale massima incentivabile delle spese ammissibili"."""
    out = []
    for row in rows:
        if row.get("statale") == "NO":
            out.append("Le risorse non sono cumulabili")
        if not all(row.get(k) not in (None, "") for k in ("nome", "importo", "cor", "registro", "quota")):
            out.append("Attenzione! Campi obbligatori.")
        elif row.get("registro") not in COR_REGISTERS:
            out.append(f"registro must be one of {COR_REGISTERS}")
    if rows:
        share = sum(Decimal(str(r.get("quota") or 0)) for r in rows) / Decimal(str(eligible)) * 100
        if share <= 0 or share > 100:
            out.append("ATTENZIONE! Importo dei finanziamenti superiore a quello delle spese indicate.")
        elif cumulabilita_recalculated(incentive, eligible, share * Decimal(str(eligible)) / 100, max_intensity) < 0:
            out.append("ATTENZIONE! Il totale della percentuale della quota parte dei finanziamenti utilizzati supera la "
                       "percentuale massima incentivabile delle spese ammissibili")
    return out


# --- Titolo III and II.D incentives, as the pages compute them (definitions read and checked live, 2026-11-29) ---------

def biomass_problems(generator_type, replaced_fuel, power_kw, efficiency_pct, buffer=None, particulate=None,
                     certified="SI", biodegradable_waste="NO", feed_fuel="", replaced_type=""):
    """What the biomass dialog (CT3InterventoBiomasseADModal v11) warns of, for the case's values ([] if none), and the one thing the decree
    asks that the dialog lets through: a boiler with no buffer (M: "accumulo termico" NO showed no warning; its message needs the number).
    `replaced_type` is the old generator's type from section 1 (a Termocamino may only replace an open fireplace or a
    stove/fireplace)."""
    out = []
    gas = replaced_fuel in ("Gas naturale", "Gpl")
    stove = generator_type in ("Stufa", "Termocamino")
    if generator_type == "Termocamino" and replaced_type and replaced_type not in (
            "Generatore a combustione - tipo camino aperto", "Generatore a combustione - tipo stufa o termocamino"):
        out.append("L'istanza di incentivazione non rispetta i requisiti minimi previsti dal D.M. in quanto il generatore "
                   "sostituito non risulta essere un camino o termocamino")
    if gas and stove:
        out.append('In casi di sostituzione di generatori alimentati a GPL o gas naturale è possibile installare solamente '
                   'generatori di tipologia "Caldaia"')
    if power_kw >= 2000:
        out.append("Il valore deve essere inferiore a 2000 kWt")
    if stove and power_kw > 35:
        out.append("Il valore deve essere inferiore a 35 kWt")
    if (generator_type == "Caldaia" and 500 < power_kw < 2000 and efficiency_pct < 92) or (stove and efficiency_pct <= 85):
        out.append("Il valore inserito non rispetta i requisiti del DM!")
    if generator_type == "Caldaia" and buffer is None:
        out.append("è necessario installare un sistema di accumulo termico ... non inferiore a 20 dm3/kWt")
    elif generator_type == "Caldaia" and power_kw <= 500 and buffer < 20:
        out.append("L'accumulo Termico deve essere maggiore di 20 dm³/kW")
    if particulate is not None:
        if gas and particulate >= 1:
            out.append("le emissioni di particolato devono essere inferiori a 1 mg/Nm3")
        if particulate > biomass_particulate_limit(generator_type, feed_fuel, power_kw):
            out.append("il valore di emissioni Particolato Primario inserito non rispetta i requisiti del DM")
    if certified == "NO":
        out.append("non sono rispetti i requisiti del DM")
    if biodegradable_waste == "SI":
        out.append("tale scelta non rispetta i requisiti del DM, pertanto non sarà possibile accedere all'incentivo")
    return out


def biomass_particulate_limit(generator_type, feed_fuel, power_kw):
    """Primary particulate limit (mg/Nm³) in the dialog's formulas: over 500 kW 10; boiler 10 on pellet or wood chips,
    else 15; stove or fireplace 15 on pellet, else 25."""
    if power_kw > 500:
        return 10
    if generator_type == "Caldaia":
        return 10 if feed_fuel in ("Pellet", "Cippato") else 15
    return 15 if feed_fuel == "Pellet" else 25


def biomass_page_incentive(component_incentive, cost, public=False, district_heating=False):
    """Biomass page: MIN(the generator table's own figure, cost × 0,65 [1 public]), × 0,8 in a district-heating plant.
    Seen: table 6.300 (25 kW pellet boiler, zone D, PP 0,90), cost 12.200 -> 6.300,00."""
    value = min(Decimal(str(component_incentive)), Decimal(str(cost)) * (1 if public else Decimal("0.65")))
    return (value * (Decimal("0.8") if district_heating else 1)).quantize(Decimal("0.01"))


# Solar thermal Ci (€/kWh) by use and gross area bands <= 12, <= 50, <= 200, <= 500, > 500 m2 (CT3CollettoriSolariModal v7).
SOLAR_CI = {
    "hot water": (Decimal("0.35"), Decimal("0.32"), Decimal("0.13"), Decimal("0.12"), Decimal("0.11")),
    "hot water and heating": (Decimal("0.36"), Decimal("0.33"), Decimal("0.13"), Decimal("0.12"), Decimal("0.11")),
    "medium temperature or concentrating": (Decimal("0.38"), Decimal("0.35"), Decimal("0.13"), Decimal("0.12"),
                                            Decimal("0.11")),
    "solar cooling": (Decimal("0.43"), Decimal("0.40"), Decimal("0.17"), Decimal("0.15"), Decimal("0.14")),
}
# Uses as the dialog lists them, mapped to SOLAR_CI.
SOLAR_USES = {
    "Solo acqua calda sanitaria": "hot water",
    "Acqua calda sanitaria e riscaldamento": "hot water and heating", "Solo riscaldamento": "hot water and heating",
    "Calore di processo a bassa temperatura": "hot water and heating", "Teleriscaldamento": "hot water and heating",
    "Calore di processo a media temperatura": "medium temperature or concentrating",
    "Solar cooling a bassa temperatura": "solar cooling", "Solar cooling a media temperatura": "solar cooling",
}


def solar_dialog_incentive(use, collector_area_m2, collectors, qcol_kwh):
    """The collector dialog's Ci × Qu × gross area, Qu = Qcol / one collector's area (flat, vacuum, evacuated tube)."""
    area, qcol = Decimal(str(collector_area_m2)), Decimal(str(qcol_kwh))
    gross = area * collectors
    band = next(i for i, top in enumerate((12, 50, 200, 500, None)) if top is None or gross <= top)
    return (SOLAR_CI[SOLAR_USES[use]][band] * (qcol / area) * gross).quantize(Decimal("0.01"))


def solar_problems(prequalified="SI", solar_keymark=None, solar_cooling="NO", gross_area_m2=None,
                   cooling_power_kw=None, heat_metering=None):
    """What the collector dialog and the solar page refuse ([] if fine). Not pre-qualified asks Solar Keymark; NO shows
    "Il collettore solare prefabbricato non è certificato." (seen). Solar cooling: gross area / cooling power must be
    over 2 and at most 2,75 (seen 2026-11-29: 10 m2 / 10 kW = 1,00 refused, 10 / 4 = 2,50 passed; SI also narrows
    "Utilizzo" to the two solar-cooling uses and adds SOLAR_COOLING_FIELDS). Over 100 m2 the page asks for heat metering;
    NO fails the DM (definition)."""
    out = []
    if prequalified == "NO" and solar_keymark == "NO":
        out.append("Il collettore solare prefabbricato non è certificato.")
    if solar_cooling == "SI" and gross_area_m2 and cooling_power_kw:
        ratio = (Decimal(str(gross_area_m2)) / Decimal(str(cooling_power_kw))).quantize(Decimal("0.01"))
        if not Decimal(2) < ratio <= Decimal("2.75"):
            out.append("Il sistema non rispetta i requisiti del DM")
    if gross_area_m2 and gross_area_m2 > 100 and heat_metering == "NO":
        out.append("Attenzione il valore inserito non rispetta i requisiti del DM")
    return out


SOLAR_YEARS = 2  # up to 50 m² (RA: five over it, not seen)


def solar_page_incentive(table_sum, dialog_expenses, rate=Decimal("0.65")):
    """Solar page: MIN(collector table's sum, sum of the dialogs' "Spesa ammissibile prevista" × 0,65). The cap uses the
    dialogs' expense, not the page's cost block. Seen: 6.000 in the dialog -> 3.900,00 before the cost block was filled.

    The table's sum comes from the SERVER (TotaleIncentivoSolariRif/NonRif, capped at IMaxMeccanismi): up to 50 m² it is SOLAR_YEARS
    times the dialog's figure (M, 2026-11-30: 2.100 a year, expense raised to 20.000 -> 4.200,00). The 2026-11-29 cases showed the
    cap (12.000 -> 7.800, under 2 × 4.800). Pass `table_sum=None` for the cap alone."""
    cap = sum(Decimal(str(e)) for e in dialog_expenses) * rate
    if table_sum is None:
        return cap.quantize(Decimal("0.01"))
    return min(Decimal(str(table_sum)), cap).quantize(Decimal("0.01"))


def water_heater_incentive(expense, energy_class, store_litres, public=False):
    """Heat-pump water heater (CT3InterventoPDCxACSADModal v7): expense × 0,4 (1 public), capped at 500 (class A, <= 150 l),
    1.100 (A, > 150 l), 700 (above A, <= 150 l), 1.500 (above A, > 150 l). Seen: A+, 200 l, 3.000 -> 1.200,00."""
    value = Decimal(str(expense)) * (1 if public else Decimal("0.4"))
    small = store_litres <= 150
    cap = (500 if small else 1100) if energy_class == "A" else (700 if small else 1500)
    return min(value, Decimal(cap)).quantize(Decimal("0.01"))


def nzeb_incentive(expense, area_post_m2, cmax_per_m2, eu_made=False, public=False, imax=None):
    """II.D nZEB page: rate 0,65 (+0,10 EU-made; 1 public) × MIN(unit cost, CMax) × area, but never above 0,65 × expense
    unless public, and not above IMax. CMax comes from the server: 1.300 €/m2 seen (zone D, tertiary, private).
    Seen on 500 m2: 400.000 -> 260.000,00 with or without the EU bonus; 1.000.000 -> 487.500,00 (EU) / 422.500,00."""
    expense, area, cmax = Decimal(str(expense)), Decimal(str(area_post_m2)), Decimal(str(cmax_per_m2))
    rate = Decimal(1) if public else Decimal("0.65") + (Decimal("0.10") if eu_made else 0)
    value = rate * min(expense / area, cmax) * area
    if not public:
        value = min(value, Decimal("0.65") * expense)
    if imax is not None:
        value = min(value, Decimal(str(imax)))
    return value.quantize(Decimal("0.01"))


def nzeb_volume_problems(volume_pre, volume_post):
    """Post-works gross volume over +25 % of the pre-works one fails the DM (seen at 2.000 on 1.500; 1.875 passes)."""
    if Decimal(str(volume_post)) > Decimal(str(volume_pre)) * Decimal("1.25"):
        return ["l'incremento volumetrico è maggiore del 25%"]
    return []


def bacs_incentive(expense, area_m2, cmax_per_m2, eu_made=False, public=False):
    """II.F BACS page: rate 0,4 (0,5 EU-made; 1 public) × MIN(unit cost, CMax) × area. Seen on 500 m2: 2.500 -> 1.000,00
    (EU NO) and 1.250,00 (EU SI); 100.000 -> 15.000,00 (CMax 60 €/m2, or an IMax of 15.000: one area can't tell)."""
    expense, area, cmax = Decimal(str(expense)), Decimal(str(area_m2)), Decimal(str(cmax_per_m2))
    rate = Decimal(1) if public else (Decimal("0.5") if eu_made else Decimal("0.4"))
    return (rate * min(expense / area, cmax) * area).quantize(Decimal("0.01"))


# --- The building form (CT3StepAnagraficaEdifici v8, seen 2026-11-29) --------------------------------------------

def sub_problems(declared, subs):
    """"Dichiarare il numero dei Sub presenti" against "Sub" (several separated by ";").

    0 is refused ("Inserire solo numeri positivi"), and a count that differs from the Sub listed shows "Attenzione il
    numero di Sub inseriti (separati da ";") deve corrispondere a quelli dichiarati".
    """
    listed = [s for s in (subs or "").split(";") if s.strip()]
    problems = []
    if declared < 1:
        problems.append("Inserire solo numeri positivi")
    if len(listed) != declared:
        problems.append("il numero di Sub inseriti deve corrispondere a quelli dichiarati")
    return problems


# A building whose owner or user is not a PA gets "L'intervento è realizzato su un edificio appartenente all'":
# ambito residenziale or ambito terziario. Choosing it empties "Categoria" and narrows its list: pick the ambito,
# then the category again. A PA building gets instead "L'immobile è un edificio pubblico adibito a uso scolastico o
# edificio di strutture ospedaliere del servizio sanitario nazionale?" (SI/NO). Both get "Indicare numero scale".
CATEGORIES_TERZIARIO = ("A10", "B1", "B2", "B3", "B4", "B5", "B6", "B7", "B8", "C1", "C2", "C3", "C4", "C5",
                        "D1", "D2", "D3", "D4", "D5", "D6", "D7", "D8", "D10", "E1", "E3", "E5", "E7", "E8", "E9")


# "ambito residenziale" offers only these (seen 2026-11-29, building F); "Destinazione d'uso" still lists every E.x.
CATEGORIES_RESIDENZIALE = ("A1", "A2", "A3", "A4", "A5", "A6", "A7", "A11")


def category_problems(ambito, categoria):
    """A category the ambito's list does not offer."""
    allowed = {"terziario": CATEGORIES_TERZIARIO, "residenziale": CATEGORIES_RESIDENZIALE}.get(ambito)
    if allowed and categoria not in allowed:
        return [f"{categoria} is not offered for ambito {ambito}"]
    return []


# --- Valutazione Diagnosi Energetiche: the "DE" step's formulas ------------------------------------------------

def de_incentive(uso, superficie, costo, categoria="", cooperativa=False):
    """(unit cost, incentive) as the DE step computes them, rounded to cents.

    Unit cost = cost / useful area. The €/m² cap: 3,5 for E.3; 1,5 for E.1(1) up to 1.600 m² outside B1/B3; 1 for
    E.1(1) over 1.600 m² in B1/B3; otherwise 2,5 up to 2.500 m², 2 above. The euro cap: 18.000 for E.3, 10.000 for
    those two E.1(1) cases, 13.000 otherwise. Incentive = min(cost, area × min(unit cost, €/m² cap), euro cap), with
    the cost halved for "Cooperative di abitanti" and "Società cooperative sociali". Seen live: 1.500 € on 500 m²
    of E.2 gives 3,00 €/m² and 1.250 €.
    """
    superficie, costo = Decimal(str(superficie)), Decimal(str(costo))
    b1_b3 = categoria in ("B1", "B3")
    if uso == "E.3":
        cap_m2, cap = Decimal("3.5"), Decimal(18000)
    elif uso == "E.1(1)" and superficie <= 1600 and not b1_b3:
        cap_m2, cap = Decimal("1.5"), Decimal(10000)
    elif uso == "E.1(1)" and superficie > 1600 and b1_b3:
        cap_m2, cap = Decimal(1), Decimal(10000)
    else:
        cap_m2, cap = (Decimal("2.5") if superficie <= 2500 else Decimal(2)), Decimal(13000)
    unit = (costo / superficie).quantize(Decimal("0.01"))
    computed = (unit if unit < cap_m2 else cap_m2) * superficie
    share = Decimal("0.5") if cooperativa else Decimal(1)
    return unit, min(share * costo, computed, cap).quantize(Decimal("0.01"))


# --- Dati Amministrativi (diagnosi and prenotazione) --------------------------------------------------------------

# "Split Payment" is read-only, from the Area Clienti. The IBAN comes only from the person's own data (may_fill bank_ok).

def einvoicing_problems(codice_destinatario="", pec="", fepa=False, codice_univoco_ufficio=""):
    """E-invoicing: a public body (FEPA) gives the "Codice Univoco Ufficio"; anyone else at most one of Codice
    Destinatario and PEC ("è possibile inserire un solo valore tra Codice destinatario e PEC")."""
    if fepa:
        return [] if codice_univoco_ufficio else ["Codice Univoco Ufficio: Il campo è obbligatorio"]
    if codice_destinatario and pec:
        return ["è possibile inserire un solo valore tra Codice destinatario e PEC"]
    return []


# --- Valutazione Preliminare Imprese: "Dati Progetto" ----------------------------------------------------------

# Both "Tipologia d'aiuto" (eligible and non-eligible costs) are required even when no public funding is declared;
# "SI" adds the two "Importi Aiuti di Stato". Choices of each:
TIPOLOGIA_AIUTO = ("Sovvenzione", "Prestito", "Garanzia", "Anticipo rimborsabile", "Apporto di capitale", "Altro")


def vp_project_problems(eligible, non_eligible, public_funding, aid_eligible=None, aid_non_eligible=None,
                        aid_type_eligible=None, aid_type_non_eligible=None, aid_other=""):
    """What "Dati Progetto" refuses before "Avanti": both costs, both aid types (an "Altro" needs its text), and the
    two State-aid amounts when public funding is "SI". Their total is computed: eligible + non eligible."""
    problems = []
    if eligible is None or non_eligible is None:
        problems.append("Costi ammissibili and Costi non ammissibili are required")
    for name, kind in (("ammissibili", aid_type_eligible), ("non ammissibili", aid_type_non_eligible)):
        if kind not in TIPOLOGIA_AIUTO:
            problems.append(f"Tipologia d'aiuto ({name}) is required")
        elif kind == "Altro" and not aid_other.strip():
            problems.append(f"Specificare Altro ({name}) is required")
    if public_funding == "SI" and (aid_eligible is None or aid_non_eligible is None):
        problems.append("Importi Aiuti di Stato are required when public funding is SI")
    return problems


def vp_date_problems(start, end, today):
    """The two "Data presunta" fields have minDate TODAY; nothing in the form compares them with each other."""
    return [f"{name}: Data minima selezionabile {portal_date(today)}"
            for name, day in (("Inizio Lavori", start), ("Fine Lavori", end)) if day < today]


# --- Made-up data for mapping drafts -------------------------------------------------------------------------

# The made-up tertiary buildings used for mapping (2026-11-29): comune with a unique name (its cadastral code is
# public), foglio and particella numbers no real property has. Never a real address or person.
MAPPING_BUILDING = {
    "descrizione": "PROVA MAPPATURA",
    "regione": "LAZIO", "provincia": "ROMA", "comune": "FRASCATI", "codice_comune": "D773",
    # Foglio and particella: high numbers no real property has (4 and 5 digits starting with 9), a new pair per
    # building since comune-foglio-particella makes the Codice Edificio. The pairs used are not recorded here.
    "ambito": "terziario", "categoria": "A10", "uso_dpr_412": "E.2",
    "stato_catastale": "Immobile accatastato",
    # One subalterno, "1": 0 is refused (sub_problems). "Indicare numero scale": "1".
    "numero_sub": 1, "sub": "1", "numero_scale": "1",
}
# The variants used: a PA building (PA owner "SI", not a small comune, not a school or hospital, A10 / E.2) for the
# diagnosi route; a business building (PA "NO", ambito terziario, C1 / E.5, "Edificio industriale/artigianale/
# commerciale") for the preliminare route.
# "Stato Catastale Immobile" also offers "Immobile destinato alla difesa nazionale non iscritto al catasto", which
# drops the cadastral fields: not used.
MAPPING_BUSINESS_BUILDING = {**MAPPING_BUILDING, "categoria": "C1", "uso_dpr_412": "E.5"}
# The rest of the building form, as filled for building E (2026-11-29). The address is made up; zone, degree days and
# altitude come from the comune. Description, regione, provincia and comune need real typing (SCRIPT_TYPING_FAILS).
# A building with no request opens editable from "Azioni" > "Dettaglio Edificio", and "Avanti" saves the change.
MAPPING_BUILDING_FORM = {
    "pa": "NO", "comune_piccolo_o_pubblicistico": "NO",
    "cap": "00044", "indirizzo": "VIA PROVA MAPPATURA", "civico": "1",
    "relativo_a": "Intero edificio", "impianto_piu_edifici": "NO",
    "data_accatastamento": "01-01-1980", "anno_realizzazione": "1980",
    "tipologia_edilizia": "Edificio industriale/artigianale/commerciale",
    "superficie_utile_m2": 500, "volume_netto_m3": 1500,
}
# How each building-form field took its value on building H (2026-11-29, night, browser pane), in the order used. "script":
# inpage.js setValue / pickOption, read back; "keys": real keystrokes (click, select all, type); "keys+suggestion": real
# typing, then a script pick of the exact role="option" suggestion (PLACE_SUGGESTION_SCRIPT_PICK); "keys+escape": a typed
# date, then Escape; "wait": LOOKUP_WAIT_S after the cadastral code before Foglio and Particella (both then kept a script
# value). "Avanti" took a real click (REAL_CLICK_ONLY) and saved; the list showed the new building first.
BUILDING_FORM_ENTRY = (
    ("Il Proprietario o utilizzatore dell'immobile è una Pubblica Amministrazione o un Ente del Terzo Settore non economico?",
     "script"),
    ("L'immobile è di un Comune con meno di 15.000 abitanti o è finalizzato ad attività pubblicistiche?", "script"),
    ("L'intervento è relativo a:", "script"),
    ("L’intervento è relativo alla sostituzione di un impianto di climatizzazione che riguarda più edifici?", "script"),
    ("Numero di edifici", "script"),  # appears after "più edifici" SI, 5 at most
    ("Stato Catastale Immobile", "script"),
    ("L'intervento è realizzato su un edificio appartenente all':", "script"),  # appears after PA "NO"
    ("Categoria", "script"), ("Destinazione d'uso ai sensi del D.P.R.412/93 e s.m.i", "script"),
    ("Tipologia edilizia", "script"), ("Specificare Altro", "script"),  # the second appears with "Altro"
    ("CAP", "script"), ("Indirizzo", "script"), ("Numero Civico", "script"),
    ("Indicare numero scale (numero/lettere etc.)", "script"),  # appears with "Intero edificio"
    ("Dichiarare il numero dei Sub presenti", "script"), ("Sub", "script"),
    ("Anno di realizzazione (anche stimato)", "script"), ("Superficie utile (mq)", "script"),
    ("Volume netto riscaldato (m3)", "script"),  # shown back as "500,00" and "1.500,00"
    ("Codice Catastale Comune", "script"), ("", "wait"), ("Foglio", "script"), ("Particella", "script"),
    ("Descrizione edificio", "keys"),
    ("Regione", "keys+suggestion"), ("Provincia", "keys+suggestion"), ("Comune", "keys+suggestion"),
    ("Data accatastamento", "keys+escape"),
)


def building_entry_method(label):
    """How to enter a building-form field (BUILDING_FORM_ENTRY), "script" when not listed; labels without the "*"."""
    return next((m for lbl, m in BUILDING_FORM_ENTRY if lbl == label.lstrip("*")), "script")


# The business request on it: private Operatore as "Soggetto Privato", owner, "assimilabile a" Impresa, accesso diretto.
MAPPING_BUSINESS_SUBJECT = {
    "tipo_operatore": "Soggetto Responsabile", "tipologia": "Soggetto Privato",
    "chi_ha_pagato": "Soggetto proprietario dell'immobile", "assimilabile": "Impresa", "dimensione": "Piccola",
    "accesso": "Accesso Diretto",
}
# Business questions with one Titolo II intervention (BACS): values that pass every check of business_energy_problems.
MAPPING_BUSINESS_ENERGY = {"epi_ante": 100, "epi_post": 90, "zone_a": "SI", "zone_c": "NO",
                           "improved_40": "SI", "epgl_ante": 200, "epgl_post": 100}
# Titolo III heat generation on the accesso-diretto draft (zone D), each dialog saved and its incentive checked.
MAPPING_HEAT_GENERATION = {
    "biomassa": {"prequalificato": "NO", "tipologia": "Caldaia", "alimentazione": "Pellet", "rifiuti": "NO",
                 "alimentazione_tipo": "Automatica", "potenza_kw": 25, "rendimento_pct": 92, "accumulo": "SI",
                 "accumulo_dm3_kw": 25, "particolato": 0.9, "marca": "PROVA", "modello": "PROVA-1", "matricola": "0001",
                 "certificazione": "SI", "camini_aperti": "NO", "costo": 12200},
    "collettori": {"prequalificato": "NO", "solar_keymark": "SI", "circolazione": "Circolazione forzata",
                   "tipo": "Piani", "solar_cooling": "NO", "utilizzo": "Solo acqua calda sanitaria", "area_m2": 2.5,
                   "numero": 4, "qcol_kwh": 1500, "accumulo_l": 300, "installazione": "Tetto a falde", "spesa": 6000,
                   "marca": "PROVA", "modello": "PROVA-SOL"},
    "scaldacqua_pdc": {"esistente": {"tipologia": "Scaldacqua elettrici", "oggetto_di_intervento": "SI",
                                     "alimentazione": "Energia elettrica", "potenza_utile_kw": 2, "anno": 2010},
                       "prequalificato": "NO", "classe": "A+", "tipo": "Monoblocco", "potenza_kw": 1.8,
                       "accumulo_l": 200, "marca": "PROVA", "modello": "PROVA-ACS", "spesa": 3000},
    # Dates on every page: end of works and last payment, within 90 and 120 days.
    "date": {"fine_lavori": "15-11-2026", "ultimo_pagamento": "20-11-2026"},
}
# "Dati Amministrativi" before the bank fields: a made-up administrative contact and no mandate. "IBAN estero?", the IBAN
# and the SWIFT come only from the person's own data (may_fill with bank_ok); mapping drafts never get a made-up IBAN.
# E-invoicing is optional for a private subject.
MAPPING_ADMIN = {
    "referente": {"nome": "MARIO", "cognome": "PROVA", "cellulare": "3330000000", "email": "prova@example.com"},
    "mandato": "NO",
}
# Contact step ("Dati di contatto"): the legal representative's birth date is asked even when it "coincide con Area
# Clienti"; a made-up referente tecnico; "raccomandata A/R" as channel needs no PEC address.
MAPPING_CONTACT = {
    "data_nascita": "01-01-1990",
    "referente": {"nome": "MARIO", "cognome": "PROVA", "cellulare": "3330000000", "email": "prova@example.com"},
    "canale": "raccomandata A/R",
}
# "Anagrafica Impianto Esistente": one existing generator through "Nuovo Impianto" (gas boiler, to be replaced), then
# the blocks the page shows. Its "Successo" box closes with the "X".
MAPPING_EXISTING_SYSTEM = {
    "tipologia_impianto": "Autonomo",
    "generatore": {"tipologia": "Generatore a combustione - tipo caldaia", "oggetto_di_intervento": "SI",
                   "alimentazione": "Gas naturale", "potenza_nominale_kw": 55, "potenza_utile_kw": 50, "anno": 2000},
    "terminali": "Radiatori", "acs": "Stesso generatore del riscaldamento ambiente",
    "illuminazione": {"esistente_kw": 10, "minima_kw": 8, "tipologia": "fluorescenti lineari"},
}


# --- Subjects, ESCo and PV (seen 2026-11-29, evening: ESCo draft on residential building F, every other subject kind
# walked on building G without saving, PV on the accesso-diretto draft) ---------------------------------------------------

# The creation page's script is "CT3StepIdentificazioneSoggetto" v10. "Avanti" on Identificazione Soggetto saves nothing
# (it only checks codici fiscali typed there); the request is created by "Avanti" on Dettagli Soggetto
# (CT3SalvaIdentificazioneSoggetto). So every subject kind can be looked at, with "Indietro" in between, before that one
# press: walk them all first, then create. A building with a request can't open "Nuova Richiesta" again (error_step).
CREATION_SCRIPT = "CT3StepIdentificazioneSoggetto v10"
CREATION_SAVED_BY_AVANTI_ON = "Dettagli Soggetto"
CREATION_BACK_BUTTON = "Indietro"

# Kinds that act for someone else: their "chi ha sostenuto le spese" reads "<kind> che opera per conto del proprietario /
# del detentore/utilizzatore dell'immobile".
ON_BEHALF_KINDS = ("ESCO", "Comunità energetica", "Configurazioni di autoconsumo",
                   "Soggetto pubblico art.13 comma 1 lettera b", "Soggetto privato art.13 comma 1 lettera c")
# "Il Proprietario è:" (and "Il detentore/utilizzatore è:"); the two art. 13 kinds offer only the PA.
OWNER_SECTORS = ("Privato", "Pubblica Amministrazione", "Ente Terzo Settore Economico",
                 "Ente del Terzo Settore NON Economico")
ART13_KINDS = ("Soggetto pubblico art.13 comma 1 lettera b", "Soggetto privato art.13 comma 1 lettera c")


def spese_options(kind):
    """The choices of "Seleziona chi ha sostenuto le spese per la realizzazione dell'intervento" for a kind (seen)."""
    if kind in ON_BEHALF_KINDS:
        return (f"{kind} che opera per conto del proprietario dell'immobile",
                f"{kind} che opera per conto del detentore/utilizzatore dell'immobile")
    return CHI_HA_PAGATO


def holder_cf_checked(kind, spese):
    """True when Identificazione Soggetto asks the holder's codice fiscale and checks it against the Area Clienti
    (CheckAnagraficaDetentore): every ON_BEHALF kind working for the holder. A made-up CF stops on "Attenzione!" there, so
    those variants need a real registered subject. The OWNER's codice fiscale asked on Dettagli Soggetto has no pattern
    and no check (a made-up "00000000000" was saved)."""
    return kind in ON_BEHALF_KINDS and "detentore" in (spese or "")


def owner_sectors(kind):
    """What "Il Proprietario è:" offers on Dettagli Soggetto for this kind (seen)."""
    return ("Pubblica Amministrazione",) if kind in ART13_KINDS else OWNER_SECTORS


def routes_for(kind, assimilabile="", owner_sector="", owner_assimilabile=""):
    """The "Tipologia Accesso" choices on Dettagli Soggetto, from the page's five Scenario formulas (seen for every kind).

    `assimilabile`: a Soggetto Privato's own answer; `owner_sector` / `owner_assimilabile`: the owner (or holder) declared
    by an ESCO, energy community or self-consumption subject. An ETS Economico's owner does not change its routes. The
    list shown before the owner is chosen is not final (an energy community shows Prenotazione until "Privato" is picked).
    """
    pa_like = ("Pubblica Amministrazione", "Ente del Terzo Settore NON Economico")
    business = lambda a: a not in ("", None, "Altro")  # noqa: E731
    s1 = kind in ("Pubblica Amministrazione", "Ente Terzo Settore NON Economico")
    s2 = kind == "ESCO" and owner_sector in pa_like
    s2bis = (kind in ("Comunità energetica", "Configurazioni di autoconsumo")
             and owner_sector not in ("Privato", "Ente Terzo Settore Economico")) or kind in ART13_KINDS
    s3 = not s1 and (business(assimilabile) if kind == "Soggetto Privato" else
                     kind in ("ESCO", "Comunità energetica", "Configurazioni di autoconsumo")
                     and owner_sector == "Privato" and business(owner_assimilabile))
    s3bis = kind not in ("Pubblica Amministrazione", "Ente Terzo Settore NON Economico", "Soggetto Privato") and (
        kind == "Ente Terzo Settore Economico" or owner_sector == "Ente Terzo Settore Economico")
    if s1:
        return ("Accesso Diretto", "Accesso a Prenotazione", "Valutazione Diagnosi Energetiche")
    if s2 or s2bis:
        return ("Accesso Diretto", "Accesso a Prenotazione")
    if s3:
        return ("Accesso Diretto", "Valutazione Preliminare Imprese")
    if s3bis:
        return ("Accesso Diretto", "Valutazione Preliminare Imprese", "Accesso a Prenotazione")
    return ("Accesso Diretto",)


def has_mandate_question(kind, building_pa=False):
    """Whether Dati Amministrativi asks the mandate question (EscludiMandatario: ESCO, art. 13 c, a PA on a building
    flagged PA). Without it the IBAN block always shows. Seen for ESCO."""
    return not (kind in ("ESCO", "Soggetto privato art.13 comma 1 lettera c")
                or (kind == "Pubblica Amministrazione" and building_pa))


# ESCo on a residential building: section 1's "Criteri Ammissibilità ESCO per interventi in ambito residenziale".
# The 70 kW question comes with these Titolo III boxes; the definition spells district heating "teleriscadalmento", so
# "Allaccio sistemi teleriscaldamento efficiente" never brings it (definition, 2026-11-29).
ESCO_70KW_INTERVENTIONS = ("Pompe di calore", "Sistemi ibridi", "Generatori a biomassa", "Scaldacqua in PdC",
                           "Microcogenerazione a fonte rinnovabile")
ESCO_SIZE_ERROR = "ATTENZIONE: La scelta non rispetta i requisiti del DM"


def esco_size_questions(kind, categoria, chosen):
    """Which size questions section 1 asks an ESCo: "70 kW" with a generator above, "20 m2" with solar thermal; only on a
    residential category (A1-A7, A11). Seen with a heat pump and solar thermal."""
    if kind != "ESCO" or categoria not in CATEGORIES_RESIDENZIALE:
        return []
    out = []
    if set(chosen) & set(ESCO_70KW_INTERVENTIONS):
        out.append("70 kW")
    if "Impianti solari termici" in chosen:
        out.append("20 m2")
    return out


def esco_size_problems(answers):
    """`answers` {"70 kW": "SI"/"NO", "20 m2": ...}: NO shows ESCO_SIZE_ERROR and "Avanti" stays on the step (seen)."""
    return [ESCO_SIZE_ERROR for a in answers.values() if a == "NO"]


# Section 3, step "ESCO" (before Dati Amministrativi, so it is reached without an IBAN).
ESCO_CATEGORIES = ("persone giuridiche", "consorzi stabili", "ATI", "società di scopo")
ESCO_CERTIFICATIONS = ("SI, la società mandataria", "SI, la consorziata che opera nella gestione del contratto",
                       "SI, la società che opera nella gestione del contratto", "NO")
# The certification each category needs (CheckCertificazioneESCO).
ESCO_CERTIFICATION_FOR = {"ATI": "SI, la società mandataria",
                          "consorzi stabili": "SI, la consorziata che opera nella gestione del contratto",
                          "società di scopo": "SI, la società che opera nella gestione del contratto"}
ESCO_CERTIFICATION_ERROR = "Attenzione non sono rispetti i requisiti del DM"


def esco_certification_problems(category, certification, as_the_portal_does=True):
    """CheckCertificazioneESCO. NO always fails; ATI and società di scopo need their own "SI, …". The formula checks
    "consorzio stabile" while the option reads "consorzi stabili", so the portal never warns a consorzio (seen): pass
    as_the_portal_does=False to apply the rule as meant."""
    if certification == "NO":
        return [ESCO_CERTIFICATION_ERROR]
    if category == "consorzi stabili" and as_the_portal_does:
        return []
    needed = ESCO_CERTIFICATION_FOR.get(category)
    return [ESCO_CERTIFICATION_ERROR] if needed and certification != needed else []


# Contract type: the definition offers only "Servizio Energia" when the owner or holder is private, but it compares with
# lowercase "privato" and both showed for owner "Privato" (seen). Pick "Servizio Energia" for a private owner anyway.
ESCO_CONTRACT_TYPES = ("EPC", "Servizio Energia")


def esco_contract_years(start, end):
    """"Durata contrattuale": |days| / 365, rounded (01-01-2026 to 01-01-2036 -> 10, seen)."""
    return abs(round((end - start).days / 365))


def esco_expected_profit(fees_paid_by_client, incentive, eligible, non_eligible):
    """"Utile d'impresa previsto" the page expects: fees + incentive − (eligible + non-eligible costs)."""
    return Decimal(str(fees_paid_by_client)) + Decimal(str(incentive)) - Decimal(str(eligible)) - Decimal(str(non_eligible))


def esco_contract_problems(request_incentive, expected_incentive, fees_paid_by_client, eligible, non_eligible,
                           expected_profit, duration_ok="SI", maintenance="SI", cost_detail="SI"):
    """The ESCO step's messages ([] if none). `request_incentive` is the sum of the section-2 pages' incentives (GrantNew:
    19.500 + 7.800 = 27.300 seen). The two ⚠️ warnings show while fields are empty and do not block "Avanti"."""
    out = []
    if maintenance == "NO":
        out.append("Attenzione la durata non rispetta i requisiti del DM")
    if cost_detail == "NO" or duration_ok == "NO":  # duration NO: no message seen, but the definition's rule fails it
        out.append("ATTENZIONE: tale scelta non rispetta i requisiti del DM, pertanto non sarà possibile accedere "
                   "all'incentivo")
    if Decimal(str(expected_incentive)) != Decimal(str(request_incentive)):
        out.append("⚠️ Attenzione L'incentivo stimato non coincide con quello realmente percepibile")
    margin = esco_expected_profit(fees_paid_by_client, request_incentive, eligible, non_eligible)
    if margin <= 0:
        out.append("⚠️ Attenzione Tale scelta non rispetta i requisiti del DM, pertanto non sarà possibile accedere "
                   "all'incentivo.")
    if margin != Decimal(str(expected_profit)):
        out.append("⚠️ Attenzione Il bilancio fra le spese sostenute e le entrate dell'azienda ... non è allineato con "
                   "l'utile.")
    return out


# --- Photovoltaic (II.H) in accesso diretto: page formulas (CT3Block2AD v3), matched live 2026-11-29 ----------------------

PV_CMAX_BANDS = ((20, 1500), (200, 1200), (600, 1100), (1000, 1050))  # total kW up to -> €/kW
PV_STORAGE_CMAX = 1000  # €/kWh
PV_RATE = Decimal("0.20")  # 1 when the page's isLimite100SDA is true
PV_MODULE_WITHOUT_INVERTER = "Attenzione! I seguenti inverter non sono collegati ad un modulo fotovoltaico:"


def pv_cmax(total_kw):
    """CMAX_FTV: 1.500 €/kW up to 20 kW, 1.200 to 200, 1.100 to 600, 1.050 to 1.000, else 0."""
    return next((cmax for top, cmax in PV_CMAX_BANDS if total_kw <= top), 0)


def pv_incentive(kw, spend, total_kw=None, storage_kwh=0, storage_spend=0, full=False):
    """One register band's PV incentive plus storage: rate × MIN(spend / kW, CMAX) × kW. Seen: 20 kW on 40.000 (2.000
    €/kW, no register) -> 0,20 × 1.500 × 20 = 6.000,00."""
    rate = Decimal(1) if full else PV_RATE
    kw, spend = Decimal(str(kw)), Decimal(str(spend))
    cmax = Decimal(pv_cmax(total_kw if total_kw is not None else kw))
    value = rate * min((spend / kw).quantize(Decimal("0.01")), cmax) * kw
    if storage_kwh:
        kwh = Decimal(str(storage_kwh))
        value += rate * min(Decimal(str(storage_spend)) / kwh, Decimal(PV_STORAGE_CMAX)) * kwh
    return value.quantize(Decimal("0.01"))


# The PV page's own incentive fields besides the capped "Incentivo" (E's re-saves, 2026-12-08: 20 kW on 40.000 and 10 kWh on 5.000 read
# € 6.000,00 and € 1.000,00; with no storage the second read € 0,00): `pv_incentive_parts` gives each.
PV_INCENTIVE_FIELDS = ("Incentivo FTV", "Incentivo Accumulo")


def pv_incentive_parts(kw, spend, total_kw=None, storage_kwh=0, storage_spend=0, full=False):
    """{"Incentivo FTV": the modules' part, "Incentivo Accumulo": the storage's} as the page shows them; their sum is `pv_incentive`."""
    ftv = pv_incentive(kw, spend, total_kw, full=full)
    return dict(zip(PV_INCENTIVE_FIELDS, (ftv, pv_incentive(kw, spend, total_kw, storage_kwh, storage_spend, full) - ftv)))


def pv_power_problems(total_kw, available_kw):
    """formulaErrorPotenzaTotaleImpianto: the PV total must be 2–1.000 kW (also shown while no module exists, seen) and
    not above "Potenza disponibile sul punto di prelievo"."""
    if total_kw < 2 or total_kw > 1000:
        return ["Attenzione, la potenza inserita non rispetta i requisiti del DM!"]
    if total_kw > available_kw:
        return ["Attenzione, la potenza inserita supera quella del punto di prelievo!"]
    return []


# "IncentivoRicalcolatoPDC" is an info step after the heat-pump page when the CHARGER's ("Col") or the PV's incentive
# exceeds the heat pump's. The server decides (UpdateIncetivoColFTV): PV 6.000 against a heat pump of 1.950, private
# "Altro", saved twice, did NOT raise it (IncentivoRicalcolatoFTV false). Expect it only from the server's flag.
RECALCULATED_PDC_TEXTS = (
    "L'incentivo Colonnine supera in valore quello delle Pompe di calore, pertanto verrà modificato automaticamente.",
    "L'incentivo FTV supera in valore quello delle Pompe di calore, pertanto verrà modificato automaticamente.")

# Heat pump dialog in accesso diretto, version seen 2026-11-29. Its efficiency field is "SCOP" for an electric unit and
# "SPER" for a gas one.
PDC_DIALOG_SCRIPT = "CT3InterventoPdcADModal v16"


def pdc_efficiency_label(alimentazione):
    """The efficiency field's label after "Alimentazione" ("PdC elettrica" -> "SCOP")."""
    return "SCOP" if "elettric" in (alimentazione or "").lower() else "SPER"


SOLAR_COOLING_FIELDS = ("Accumuli termici di acqua calda (litri)", "Tipologia di Sistema di riscaldamento integrativo",
                        "Potenza termica", "Macchina frigorifera utilizzata", "Potenza frigorifera",
                        "Volumi aria trattata", "Accumuli freddo (litri)")

# --- How to enter values, by place (2026-11-29) ----------------------------------------------------------------------

# Dates. Building form (Data accatastamento): type dd-mm-yyyy, then Escape (worked again on building H). Section 1's "Data
# di nascita": typing worked on 2026-11-29 but NOT on the filler's live run in the browser pane (twice empty); the
# calendar set it at once, so a filler uses the calendar there. Section-2
# intervention pages and the ESCO step: the calendar (tools/inpage.js `pickDate`: year list, month buttons, events on
# the day cell). A click on a day by screen position missed by one column once.
DATE_ENTRY = {"building form": "type", "section 1": "calendar", "valutazione preliminare": "type",
              "section 2": "calendar", "ESCO": "calendar"}


def date_entry_method(where):
    """"type" or "calendar" for a date field in this place; the calendar when unsure (it always worked)."""
    return DATE_ENTRY.get(where, "calendar")


# Place-name suggestions appear about this many px (800-wide frame) under their input; click near the left edge of the
# first row (x about 45), then read the field back.
SUGGESTION_BELOW_INPUT_PX = 21
SUGGESTION_X_PX = 45

# The browser pane: a script given to the page must answer within this; longer work runs as a job on window (inpage.js
# `start` / `job`). While the pane is hidden the page is a background page and its timers slow to about one a minute:
# walking six subject kinds took about seven minutes instead of one.
IN_PAGE_SCRIPT_LIMIT_S = 45
# A script's answer over roughly 100 k characters is cut and saved aside (a whole creation-step definition is about 54 kB;
# a careless message search once returned 186 kB, an error search 155 kB): return short texts, slice long ones.
IN_PAGE_RESULT_LIMIT_CHARS = 100_000
# The person may press "Avanti" themselves (they did after typing the IBAN, 2026-11-29): read the step list again before
# acting instead of assuming the page is where the tool left it.
# A full navigation (location.href, a typed address) drops whatever was installed on window; the site's own menu links
# and the OmniScript's steps keep it. Reach pages through the menu ("EDIFICI", cards' buttons) and install inpage.js
# again after any full load.

# A pane that changes width loses its emulated 1280×900 size: set VIEWPORT again before clicking by position.

# --- Made-up recipes for the subject walk, the ESCo draft and PV (2026-11-29) ----------------------------------------

# Residential building F: the ESCo size questions need a residential category.
MAPPING_RESIDENTIAL_BUILDING = {**MAPPING_BUILDING, "ambito": "residenziale", "categoria": "A2", "uso_dpr_412": "E.1(1)"}
MAPPING_RESIDENTIAL_BUILDING_FORM = {**MAPPING_BUILDING_FORM, "tipologia_edilizia": "Edificio isolato multifamiliare"}
# ESCO for the owner: the owner's codice fiscale is not checked; "Operatività" is free text (the SR's own reads
# "Persona Fisica"). Owner Privato / Altro gives Accesso Diretto only (routes_for).
MAPPING_ESCO_SUBJECT = {
    "tipo_operatore": "Soggetto Responsabile", "tipologia": "ESCO",
    "chi_ha_pagato": "ESCO che opera per conto del proprietario dell'immobile",
    "certificazione_uni_cei_11352": "SI",
    "titolare": {"codice_fiscale": "00000000000", "ragione_sociale": "PROVA MAPPATURA ESCO SRL", "operativita": "PROVA"},
    "proprietario_e": "Privato", "assimilabile": "Altro", "accesso": "Accesso Diretto",
}
MAPPING_ESCO_SIZE = {"70 kW": "SI", "20 m2": "SI"}
# The ESCO step, consistent with a request whose pages total 27.300 (heat pump 19.500 + solar 7.800).
MAPPING_ESCO_STEP = {
    "categoria": "persone giuridiche", "certificazione": "SI, la società che opera nella gestione del contratto",
    "numero_certificato": "PROVA-0001", "ente_certificatore": "PROVA",
    "data_rilascio": "01-01-2025", "data_scadenza": "01-01-2028",
    "tipo_contratto": "Servizio Energia", "durata_ok": "SI", "mantenimento": "SI",
    "inizio_contratto": "01-01-2026", "fine_contratto": "01-01-2036", "multi_edificio": "NO", "dettaglio_costi": "SI",
    "spese_ammissibili": 42000, "spese_non_ammissibili": 5000, "servizi_pagati": 30000,
    "incentivo_previsto": 27300, "utile_previsto": 10300,
}
# PV without a charger, with a heat pump (tertiary building): page questions, one module row and one inverter row.
MAPPING_PV = {
    "autoconsumo": "SI", "accumulo": "NO", "potenza_disponibile_kw": 50, "componenti_nuovi_ce": "SI",
    "modulo": {"registro": "NO", "tipologia": "Monocristallini", "marca": "PROVA", "modello": "PROVA-FTV", "w": 400,
               "numero": 50, "resistenza_pa": 5400, "spesa": 40000, "garanzia_90": "SI", "coefficiente": -0.30},
    "inverter": {"marca": "PROVA", "modello": "PROVA-INV", "kw": 20, "numero": 1, "efficienza_97": "SI"},
    "costi": {"imponibile": 33000, "iva": 7000},
}


# --- Section 3 after the IBAN (seen 2026-11-29, late: ESCO, prenotazione and diagnosi drafts, IBAN typed by the person) --

# Dichiarazioni: the same five boxes for every subject and route seen (private, ESCO, PA prenotazione); a sixth only with an
# air-conditioning replacement. Before they are ticked the step shows this error; "Avanti" stays put.
DECLARATIONS_ERROR = "Attenzione: è necessario accettare tutte le dichiarazioni."

# Tabella Incentivi (custom c-ct3-incentivi-table). Its rows were NOT in the page's text: read it on screen.
INCENTIVE_TABLE_COLUMNS = {
    "Accesso Diretto": ("Intervento", "Incentivo Originario", "Incentivo Aggiornato"),
    "Accesso a Prenotazione": ("Intervento", "Incentivo Originario", "Incentivo Aggiornato", "Acconto", "Intermedia",
                               "Saldo"),
    "Valutazione Diagnosi Energetiche": ("Intervento", "Incentivo Originario", "Incentivo Aggiornato"),
}


def gse_fee(gross_incentive):
    """"Contributo a favore GSE art. 18 DM": 1 % of the gross incentive, at most 250, plus 22 % IVA (net, IVA, total).
    Seen: 27.300 -> 250 + 55 = 305; 24.625 -> 246,25 + 54,18 = 300,43; 1.250 -> 12,50 + 2,75 = 15,25. (An earlier draft
    whose pages had no costs showed 305: not explained.)"""
    cent = Decimal("0.01")
    net = min(Decimal(str(gross_incentive)) / 100, Decimal(250)).quantize(cent, rounding="ROUND_HALF_UP")
    iva = (net * Decimal("0.22")).quantize(cent, rounding="ROUND_HALF_UP")
    return net, iva, net + iva


def net_incentive(gross_incentive):
    """"Incentivo totale netto" = gross − GSE's fee, with the fee's IVA taken UNROUNDED and only the result rounded
    (24.625 − 246,25 − 54,175 = 24.324,58 shown, not 24.324,57). On the diagnosi route the fee is on the full incentive."""
    gross = Decimal(str(gross_incentive))
    net = gse_fee(gross)[0]
    return (gross - net - net * Decimal("0.22")).quantize(Decimal("0.01"), rounding="ROUND_HALF_UP")


# Valutazione Diagnosi Energetiche: "Incentivo lordo erogabile" is half the audit's incentive (1.250 -> 625, seen).
DIAGNOSI_FIRST_SHARE = Decimal("0.5")

# Dati Amministrativi, bank block: filled from the person's own data only (may_fill bank_ok=True, iban_problems first).
# The page's rules, from the diagnosi definition:
IBAN_RULES = {
    "NO": {"iban": "required, must start with IT", "swift": "optional"},
    "SI": {"iban": "required, A-Z and 0-9 only, 16 to 34 characters, must NOT start with IT ('Formato IBAN errato.')",
           "swift": "required, exactly 11 letters or digits (add XXX at the end of an 8-character code)"},
}


def normalise_iban(iban):
    """Upper case, no spaces: how the field takes it (its pattern is ^[A-Z0-9]+$ on the foreign branch)."""
    return re.sub(r"\s+", "", iban or "").upper()


def iban_problems(iban, estero):
    """Why the page (or GSE's later PagoPA "Check IBAN") would refuse this IBAN ([] if none). `estero` is the answer to
    "IBAN estero?" ("SI"/"NO"). Checks: letters and digits only; 16–34 characters ("Formato IBAN errato."); NO needs an
    Italian IBAN (starts IT, 27 characters), SI one that does not start IT (CheckIBAN_IT / CheckIBAN_EST, diagnosi
    definition); and the ISO 13616 check digits (mod 97), which catches a mistyped digit before GSE does."""
    v = normalise_iban(iban)
    out = []
    if not v:
        return ["IBAN: Il campo è obbligatorio"]
    if estero not in ("SI", "NO"):
        return ['"IBAN estero?" is SI or NO']
    if not re.fullmatch(r"[A-Z0-9]+", v):
        out.append("Formato IBAN errato.")
    if not 16 <= len(v) <= 34:
        out.append("Attenzione: La lunghezza dell'IBAN è errata!")
    if estero == "NO" and (not v.startswith("IT") or len(v) != 27):
        out.append("an Italian IBAN (IBAN estero NO) starts with IT and has 27 characters")
    if estero == "SI" and v.startswith("IT"):
        out.append("IBAN estero SI: the IBAN must not start with IT")
    if re.fullmatch(r"[A-Z]{2}\d{2}[A-Z0-9]+", v):
        digits = "".join(str(int(c, 36)) for c in v[4:] + v[:4])
        if int(digits) % 97 != 1 or not 2 <= int(v[2:4]) <= 98:
            out.append("the IBAN's check digits do not match: a character is wrong")
    else:
        out.append("an IBAN starts with two letters and two digits")
    return out


def swift_problems(swift, estero):
    """SWIFT/BIC: required with IBAN estero SI, exactly 11 letters or digits (an 8-character code gets "XXX" added, as the
    page's own message says); optional with NO (definition)."""
    v = re.sub(r"\s+", "", swift or "").upper()
    if estero not in ("SI", "NO"):
        return ['"IBAN estero?" is SI or NO']
    if not v:
        return ["Swift Code: Il campo è obbligatorio"] if estero == "SI" else []
    if not re.fullmatch(r"[A-Z0-9]{8}|[A-Z0-9]{11}", v):
        return ["Attenzione, lo Swift Code deve avere lunghezza pari a 11 caratteri. Aggiungere eventualmente come ultime "
                "3 cifre \"XXX\""]
    return [] if len(v) == 11 or estero != "SI" else ["an 8-character SWIFT needs \"XXX\" at the end (11 characters)"]


# Filling the bank block (production filler, bank_ok=True). Not yet run by the tool on the live portal: the person typed
# every IBAN so far. Expected to work as for other fields, but read back and stop on any difference:
#  1. "IBAN estero?": pickOption (inpage.js). It shows/hides the IT or foreign block; read the block's fields again.
#  2. IBAN (and SWIFT on the foreign branch): setValue the normalised value, then compare value() with it; if a stale
#     "Il campo è obbligatorio" stays under a field holding the right value, clearStaleError.
#  3. Never echo, log or save the value: report only "filled" / "differs" and pass any text through redact().
BANK_FILL_STEPS = ("IBAN estero?", "IBAN", "Swift Code")


# On a reopened draft the "IBAN estero?" dropdown can keep a stale "Il campo è obbligatorio" while showing SI and while the
# OmniScript data holds SI with every check passing. Re-picking did not clear it; setCustomValidity('') on the c-combobox
# did, and "Avanti" saved (tools/inpage.js `clearStaleError`). Only after the person's own answer is in the data.
# To tell a stale widget from a real refusal, read the SHAPE of the OmniScript's data (the c- element's jsonData: SI/NO, a
# check formula's true/false, a text's length), never the bank values themselves.
STALE_REQUIRED_ERROR = "Errore: Il campo è obbligatorio"

# "Codice Destinatario" and "Indirizzo PEC" (e-invoicing) were dropdowns with no choices on this private account, on every
# route: leave them empty.

# Dati Amministrativi, PA on prenotazione: "si avvale di una ESCO" SI adds a "Dati ESCO" step, the ESCO's codice fiscale
# and P.IVA (checked against the Area Clienti), and whether GSE pays the reserved sums to the ESCO (SI: a percentage).
PA_ESCO_FIELDS = ("Il Soggetto Responsabile desidera che le somme prenotate a proprio favore, anche parzialmente, siano "
                  "erogate dal GSE alla ESCO firmataria del contratto?", "Codice Fiscale ESCO", "Partita IVA ESCO")
# Diagnosi: "La sede amministrativa coincide con la sede legale?" NO adds these, all required (place names need typing).
SEDE_AMMINISTRATIVA_FIELDS = ("Regione", "Provincia", "Comune", "Indirizzo", "Civico", "CAP")

# Cumulabilità for a PA (prenotazione). "Risorse che NON concorrono al cumulo" SI asks these; the PA's funding row ("altri
# finanziamenti" SI > "Nuovo") has no COR code and no register, unlike a business's (COR_REGISTERS), and its "statale" NO
# showed no "non cumulabili" warning.
PA_RISORSE_FIELDS = ("Quota risorse proprie", "Quota Fondi di garanzia, fondi di rotazione e contributi in conto interesse",
                     "E' un incentivo/finanziamento statale che non riguarda le spese ammissibili cosi come dichiarate "
                     "nel Portale")
PA_FUNDING_ROW_FIELDS = ("Nome del finanziamento", "E' un incentivo/finanziamento statale?", "Importo totale del finanziamento",
                         "Quota parte dell'importo del finanziamento erogato a copertura delle spese AMMISSIBILI")


def cumulabilita_percentage(incentive, eligible):
    """"Percentuale Incentivo Conto termico 3.0 (%)": incentive / eligible costs (non-eligible costs only raise "Valore
    totale dell'investimento"). Seen: 24.625 / 48.200 -> 51,09."""
    return (Decimal(str(incentive)) / Decimal(str(eligible)) * 100).quantize(Decimal("0.01"), ROUND_HALF_UP)


# Reopening a draft ("Riprendi Richiesta") and walking its saved steps: on the diagnosi route the legal representative's
# "Data di nascita" came back EMPTY and "Avanti" stopped on Dati di contatto. Pick it again (calendar).
# On accesso diretto (building I, 2026-11-29, night) every saved step came back with its values, the birth date included,
# and "Avanti" moved through each one up to Dati Amministrativi. A step left without "Avanti" comes back empty
# (UNSAVED_STEP_COMES_BACK_EMPTY).
EMPTY_AFTER_RIPRENDI = {"Valutazione Diagnosi Energetiche": ("Data di nascita",), "Accesso Diretto": ()}
UNSAVED_STEP_COMES_BACK_EMPTY = True

# The page's request number ("N° richiesta: CT3-…") copies itself to the clipboard when clicked. A real click from a stale
# coordinate (the pane had changed width) landed there: check the page width (inpage.js `viewportOk`) before real clicks.


# --- Soggetto Delegato (seen 2026-11-29, night, with only the account owner's own Operatore) -----------------------------

# Identificazione Soggetto, Tipo Operatore "Soggetto Delegato": the delegate's own block, locked, then the SR's two fields.
# The page spells the P.IVA "Partiva IVA" (both blocks). On Dettagli Soggetto the delegate's block is "Dettagli Soggetto
# Delegato" (DELEGATE_DETAILS_FIELDS), read only, above the SR's (Ragione Sociale, Codice Fiscale, Partita Iva,
# Operatività, Tipologia Giuridica), both filled from the Area Clienti: read their states, never their values
# (inpage.js `fieldStates`).
DELEGATE_STEP1_FIELDS = {"delegato": ("Codice Fiscale", "Partiva IVA"),  # locked
                         "responsabile": ("*Codice Fiscale", "Partiva IVA")}  # the SR's, typed (no pattern)
DELEGATE_DETAILS_FIELDS = ("Codice Fiscale", "Partiva Iva", "Ragione Sociale", "Email")
REQUIRED_ERROR = "Errore: Il campo è obbligatorio"
# "Avanti" on step 1 with the SR's codice fiscale typed runs Check_AnagraficaResponsabile against the Area Clienti (about
# 10 s with the pane visible). Failing it inserts an "Attenzione!" step (ErrorIntegrazioni) before Dettagli Soggetto, with
# only "Indietro"; "Indietro" returns to step 1 with every answer kept. The same step serves the holder and ESCo checks.
CF_CHECK_WAIT_S = 12
SR_CHECK_ERROR = ("La verifica con Area Clienti di uno dei codici fiscali e/o partita IVA inserite non è andata a buon "
                  "fine. Si prega di ricontrollare i dati per proseguire.")
SR_CHECK_BACK_BUTTON = "Indietro"
# The SR's block on Dettagli Soggetto, read only, filled from the Area Clienti record of the codice fiscale typed on step 1
# (for a Responsabile, of the Operatore in use). With one's own codice fiscale as SR it holds the same person as the
# delegate's block: compare in the page (inpage.js `sameValues`), never read the values out.
# The same five, read only, also make up Dettagli Soggetto for a Soggetto Responsabile filing for itself (building I).
SR_DETAILS_FIELDS = ("Ragione Sociale", "Codice Fiscale", "Partita Iva", "Operatività", "Tipologia Giuridica")
# After the failed check, "Indietro" returned to step 1 with every answer kept (Tipo Operatore, both CF fields, Tipologia,
# who paid): correct the codice fiscale and press "Avanti" again, nothing to re-pick.
SR_CHECK_KEEPS_ANSWERS = True
# The creation page's other "Attenzione!" steps (definition): the Area Clienti call failing at load, and CT3CheckBlock,
# which runs after "Avanti" on Dettagli Soggetto, before the save.
AREA_CLIENTI_ERROR = "Si è verificato un errore, si prega di riprovare."
BLOCK_STABILE_ERRORS = ("Edificio non presente", "Codice Edificio non presente",
                        'Per il seguente edificio sono presenti richieste in stato diverso da "Annullata" ed "Eliminata" '
                        "pertanto non sarà possibile procedere.")
# Seen only in the definition: step 1 while operating for another Operatore (par1 set by Cambia Operatore) refuses
# "Soggetto Responsabile"; Dettagli Soggetto refuses a delegate naming an SR the building was not created for.
ERROR_PAR1_RESPONSABILE = ('Non è possibile dichiararsi "Soggetto Responsabile" poichè si sta operando come soggetto '
                           'delegato')
ERROR_RICHIESTA_DELEGATO = ("Non è possibile inserire una richiesta per il soggetto sopra indicato poichè l'edificio è "
                            "stato creato per conto di un altro soggetto responsabile.")
# A made-up codice fiscale that belongs to nobody (CF shape, day 00), used once with the owner's OK to see SR_CHECK_ERROR.
# Real clients' codici fiscali are typed by the person, never by the tool in a mapping session.
MAPPING_INVALID_CF = "AAAAAA00A00A000A"


def delegate_step1_problems(tipo_operatore, sr_cf="", operating_for_other=False):
    """What Identificazione Soggetto refuses before calling the Area Clienti ([] if fine): the SR's codice fiscale is
    required for a delegate, and while operating for another Operatore (after Cambia Operatore) one can't be the SR."""
    if tipo_operatore == "Soggetto Responsabile" and operating_for_other:
        return [ERROR_PAR1_RESPONSABILE]
    if tipo_operatore == "Soggetto Delegato" and not (sr_cf or "").strip():
        return [REQUIRED_ERROR]
    return []


def delegate_building_refused(tipo_operatore, sr, login, building_for):
    """CheckRespErrorTOT on Dettagli Soggetto: True when the request would stop on ERROR_RICHIESTA_DELEGATO. `sr` is the SR
    typed on step 1, `login` the Operatore signed in, `building_for` whom the building was created for (any comparable ids).
    A delegate should create the building while operating for the client (Cambia Operatore), or create it again."""
    return tipo_operatore == "Soggetto Delegato" and sr != login and building_for not in (sr, login)


# The formula behind ERROR_RICHIESTA_DELEGATO is computed in the page from server-set ids (ExtIdAccountResponsabile,
# ExtIdAccountLogin, resResponsabile:gblId). Read its value before pressing "Avanti" on Dettagli Soggetto with inpage.js
# `dataShape(DELEGATE_PRECHECK)`: "false" seen with one's own codice fiscale on one's own building. "true" means the
# Validation will stop the step: go to Cambia Operatore instead.
DELEGATE_PRECHECK = "CheckRespErrorTOT"

# A made-up delegate request for mapping: the SR's codice fiscale is never in the recipe; the person types it.
# A delegate is offered the same "assimilabile a" and routes as a Responsabile of that kind (routes_for, seen with Altro
# and Impresa).
MAPPING_DELEGATE_SUBJECT = {
    "tipo_operatore": "Soggetto Delegato", "sr_codice_fiscale": None,  # typed by the person
    "tipologia": "Soggetto Privato", "chi_ha_pagato": "Soggetto proprietario dell'immobile",
    "assimilabile": "Altro", "accesso": "Accesso Diretto",
}

# Cambia Operatore (`PAGES["cambia_operatore"]`): an Info line "Stai operando per conto di <name>" (redact cuts the name),
# a one-row-select table with these columns, and no button. Rows appear only for Soggetti Responsabili who delegated
# this Operatore (none seen yet); "Home" resets the choice.
CAMBIA_OPERATORE_INFO = "Stai operando per conto di"
CAMBIA_OPERATORE_COLUMNS = ("Ragione Sociale", "Partita Iva")

# Reading a definition: a whole creation step's is about 54 kB (399 elements on CT3StepIdentificazioneSoggetto v10).
# Keep it on the page (window.CT3_DEF = (<definition.js>)()) and query slices of it by name or text, each answer short
# (IN_PAGE_RESULT_LIMIT_CHARS). Set Values' contents are not exported by definition.js, so a check's inputs set by the
# server (the ids above) show only by name.
DEFINITION_ON_WINDOW = "CT3_DEF"


# --- The first filler's live run (2026-11-29, night: made-up building H, made-up heat-pump request, browser pane) ----------

# After "Avanti" on Dettagli Soggetto creates the request, the page moves to `accesso-diretto` and shows Identificazione
# Soggetto and Dettagli Soggetto AGAIN, locked, before the section menu: "Avanti" walks through them (no second creation).
# Each later section starts by showing its own earlier steps (section 1 lists "Identificazione Soggetto" untouched).
REPLAYED_AFTER_CREATION = ("Identificazione Soggetto", "Dettagli Soggetto")
# The request is created only from this page ("Nuova Richiesta"); afterwards and on "Riprendi Richiesta" the creation steps
# sit on `accesso-diretto`, locked.
CREATION_PATH = "/nuova-richiesta"
DRAFT_PATH = "/accesso-diretto"  # a request that exists: its menu page and every section page start like this
# The buttons that open each section, in order. Section 1's opens from the menu step "Accesso Diretto"; sections 2 and 3
# from the last step of the previous section, "Interventi", which also shows the earlier sections' buttons: press the one
# for the first section not yet done. A script click pressed each (site navigation: inpage.js stayed installed).
SECTION_BUTTONS = (
    ("Dati richiedente e di contatto, scelta interventi e anagrafica parti edilizie esistenti",
     ("Dati Richiedente", "Dati di contatto", "Scelta Interventi", "Anagrafica Impianto Esistente")),
    # The pages the filler fills: Titolo III's in the portal's order, then Titolo II's two (on the portal they come before the heat pumps; listed last
    # because a section opens on its first page here, pane.forms_expression).
    ("Inserimento Interventi", ("Intervento Pompe di Calore", "Intervento Ibridi", "Intervento Biomasse", "Intervento Collettori Solari", "Intervento PDC per ACS", "Teleriscaldamento",
                                "Intervento Relamping", "Intervento BACS")),
    ("Dati amministrativi, cumulabilità e documentazione", ("Dati Amministrativi",)),
)
SECTION_MENU_STEPS = ("Accesso Diretto", "Interventi", "Menu")


def section_button(done_steps, visible_buttons, planned_steps=None):
    """On a section menu: the button for the first section whose planned steps are not all done, if it is visible."""
    for label, steps in SECTION_BUTTONS:
        wanted = [s for s in steps if planned_steps is None or s in planned_steps]
        if wanted and not all(s in done_steps for s in wanted):
            return label if label in visible_buttons else None
    return None


# Numbers as the fields show them after a script value: "500" -> "500,00", "1500" -> "1.500,00", "4,10" -> "4,10", "160"
# -> "160" (no decimals on some fields), and computed amounts as "€ 4 619,07" (a space between thousands). Compare as
# numbers (inpage.js `same`), never as text. Typing "4,10" with a comma was accepted.
NUMBER_DISPLAY_SEEN = {"500": "500,00", "1500": "1.500,00", "4,10": "4,10", "10": "10,00", "160": "160"}
# Computed amounts come in four shapes, page by page (K, L, J, building 2): "€ 10 304,8" (one decimal), "€ 650" (none), "€ 1 950,00"
# and "1.200,00" (no sign). Compare them as numbers (inpage.js `matches` with num), never as text.
AMOUNT_DISPLAYS_SEEN = ("€ 10 304,8", "€ 650", "€ 1 950,00", "1.200,00")
# Labels: required text and number fields show a leading "*"; in the "Nuovo Impianto" and heat-pump dialogs the DROPDOWNS
# showed no "*" although required. Look a label up with and without it (inpage.js field {star: true}).
# Heat-pump page: its old-generator table has the columns "Numero Generatore", "Generatore Pre-Intervento",
# "Alimentazione". Saving a new heat pump adds its own row (pre-intervento = the old generator) with its own "Mostra azioni":
# open "Nuovo Generatore Post-Intervento" from a row whose pre-intervento cell is EMPTY (inpage.js `oldRowMenu`).
OLD_ROW_COLUMN = "Generatore Pre-Intervento"
# Which section-2 pages list a replaced WATER HEATER among the old rows a new unit opens from (`caso_pdc.page_rows`): the heat pump's does (J);
# the biomass page does not (F, 2026-12-02: one row, the oil boiler, the water heater listed before it in section 1 left out; the same three
# columns). District heating is not seen: taken as the heat pump's, and if it is not, the runner stops before any dialog ("the page shows 1
# old generators, the case has more"). The water-heater page lists only the water heaters (J, F).
LISTS_REPLACED_WATER_HEATERS = {"Intervento Pompe di Calore": True, "Intervento Biomasse": False, "Teleriscaldamento": True}
LISTS_REPLACED_WATER_HEATERS_SEEN = ("Intervento Pompe di Calore", "Intervento Biomasse")
OLD_ROW_COLUMNS = ("Numero Generatore", "Generatore Pre-Intervento", "Alimentazione")  # heat pumps (K), biomass (F)
# The solar page's table holds the new collectors only, no old rows (F, before the first collector: the header alone, no "Mostra azioni").
SOLAR_TABLE_COLUMNS = ("Collettore in oggetto", "Marca", "Modello")
# Totals a page's definition holds that the page does not show, even with its units saved (F, 2026-12-02): never expected by a plan. The
# biomass one is a formula of the definition (`PotImpiantoTot` = %PotImpianto%, no show rule); the solar one has no label at all. The
# biomass page showed "Totale" and "Incentivo" (6.300,00 on 12.200,00, the estimate to the cent).
TOTALS_NOT_SHOWN = {"Intervento Biomasse": ("Potenza termica totale del nuovo impianto installato (kWt)",), "Intervento Collettori Solari": ("SuperficieTotale",)}
# The hybrids page does show it, locked, once its unit is saved (H, 2026-12-02): the heat pumps' kW alone (10 with a 24 kW boiler), not the
# boilers'. Its "Totale" and "Incentivo" (€ 5.727,27 on € 20.000, the estimate to the cent) matched; "Numero di generatori in sostituzione" is not
# on the page (the rows decide a rerun, as planned). One old generator, one row: whether a replaced water heater is listed is still not seen.
HYBRID_TOTAL_KW = ("Potenza termica totale del nuovo impianto installato (kWt)", "heat pumps only")
# Whether a section-2 page shows "Numero di generatori in sostituzione", the count its rows are checked against before a dialog is skipped on a
# rerun. Without it the rows alone decide, read the same several times (runner.js alreadySaved). Heat pumps: shown (K); water heaters, biomass
# (F) and hybrids (H): not shown. District heating: not seen.
ROW_COUNT_LABEL = "Numero di generatori in sostituzione"
ROW_COUNT_SHOWN = {"Intervento Pompe di Calore": True, "Intervento PDC per ACS": False, "Intervento Biomasse": False, "Intervento Ibridi": False}
# Seen live: a 10 kW air/water electric heat pump (SCOP 4,10, seasonal efficiency 160 %) replacing a 24 kW gas boiler, zone
# D, 500 m2, 10.000 € eligible: the page computed "Incentivo" € 4.619,07.
# Building form (building H): after real typing in Regione / Provincia / Comune, a SCRIPT pick of the exact suggestion
# (role="option", PICK_OPTION_EVENTS) set it and cleared "Scegliere ... dai risultati suggeriti"; no click by position
# needed. Number fields there are text fields showing "1.500,00".
PLACE_SUGGESTION_SCRIPT_PICK = True
# In the browser pane, a click at inpage.js `frame()` coordinates missed a date field after the pane had changed width and
# been reset: prefer script actions (setValue, pickOption, pickDate) there, and take a screenshot before any real click.

# --- Second live run of the heat-pump plan (2026-11-29, night, browser pane, made-up building I) -----------------------
# A new building made from MAPPING_BUILDING + MAPPING_BUILDING_FORM (tools/edificio.py, BUILDING_FORM_ENTRY order), then a
# request as Soggetto Responsabile (no codice fiscale to type), two gas boilers (24 and 18 kW) replaced by two electric heat
# pumps (10 and 8 kW), stopped on Dati Amministrativi before the bank block, then reopened with "Riprendi Richiesta".

# Real keystrokes in the browser pane without a click by position: focus and select the field by script (inpage.js
# `focusField`), then the pane's `type`. It took the description, regione, provincia, comune and "Data accatastamento"
# (typed, then Escape). After typing, each place showed exactly ONE suggestion (the exact name), picked by script.
PANE_REAL_TYPING = "focusField, then type"
PLACE_SUGGESTIONS_SEEN = {"Regione": 1, "Provincia": 1, "Comune": 1}
# Picking the comune filled "Zona Climatica" and "Gradi Giorno"; until then provincia and comune showed "Scegliere la
# provincia/il comune dai risultati suggeriti".
# Saving the building (one real click on "Avanti", REAL_CLICK_ONLY) went straight back to Edifici with no message; the new
# card shows its description, and `card_button` on it found "Nuova Richiesta" and "Visualizza Richieste".
BUILDING_SAVED_TO = "dettaglio-edifici"
# Fields the page fills once the comune is picked from the suggestions (seen filled on building I; Altitudine not checked).
# Empty after the comune means the pick did not register: pick it again.
FILLED_BY_COMUNE = ("Zona Climatica", "Gradi Giorno")
# Script clicks that pressed (2026-11-29, night): "Nuovo Edificio", "Nuova Richiesta", "Visualizza Richieste", "Riprendi
# Richiesta", the section buttons, the site's "Edifici" menu link (inpage.js stays installed), dialog buttons.
# Dati di contatto: "Il Rappresentante legale coincide con quanto presente in Area Clienti?" came already answered "SI".
REPRESENTATIVE_DEFAULT = "SI"
# "Anagrafica Impianto Esistente" shows two computed totals; the nominal one's label carries "(al focolare)" (26 + 20 -> 46,
# useful 24 + 18 -> 42, both matched).
# The nominal total leaves out a water heater (it has no nominal power) and counts the generators that stay (J: 26 + 12 = 38; useful
# 24 + 2 + 10 = 36).
EXISTING_TOTALS = ("Totale potenza termica utile dell'impianto",
                   "Totale potenza termica nominale dell'impianto (al focolare)")
# Heat-pump page with two old generators: each saved heat pump's row is inserted right UNDER its old generator, which keeps
# an empty "Generatore Pre-Intervento" (row menus: old, new, old, new). So the i-th old row stays the i-th (oldRowMenu(i)),
# and only the page's count says which old generators already have a heat pump (caso_pdc Action.skip_if, inpage atLeast).
HEAT_PUMP_ROW_ORDER = ("old", "new", "old", "new")
# The table's cell texts sit in shadow roots: comparing leaf elements' text read every cell as empty. inpage.js
# `heatPumpRowsLinked` reads them through the shadow roots and says, for each new row, whether its "Generatore
# Pre-Intervento" is the "Numero Generatore" of the old row above it (true/false only; generator numbers never leave).
HEAT_PUMP_NUMBER_COLUMN = "Numero Generatore"
# With two heat pumps (18 kW, € 18.000, private "Altro") the page saved straight to "Interventi": no IncentivoRicalcolatoPDC.
# Section pages: the sidebar can list a step that does not apply ("Identificazione Soggetto Untouched" above "Dati
# Richiedente"); `currentStep` was right throughout.
# In the browser pane, a script "Avanti" on a request page was held by the session's permission check until the account's
# owner said in chat to go ahead: ask before the first press that saves, not at each one.


# --- The pane runner creating a building and a request by itself (2026-11-30, browser pane, made-up building J) ---------
# tools/runner.js filled "Nuovo Edificio" and, after the person's yes and one real click, saw it saved; then "Nuova
# Richiesta" on J's card, both creation steps, the creating "Avanti" (another yes), sections 1 and 2 and Dati
# Amministrativi up to the bank hand-off (no IBAN, "Avanti" not pressed)..

# The creating "Avanti" moves from /nuova-richiesta to /accesso-diretto within the same page: the engine stays installed and
# goes on by itself through the replayed steps.
CREATION_KEEPS_ENGINE = True
# Neither the creation pages nor the new request's pages showed the building's description or kept it in their data, so the
# only look at WHICH building got the request is "Visualizza Richieste" on its card: runner.js pauseAfterCreate stops for
# it, and inpage.js rememberRequest / isRememberedRequest compare the request number across two tabs without reading it.
REQUEST_PAGES_NAME_THE_BUILDING = False
# Each description is on the Edifici list once; its card's buttons sit within about 60 px of it, the next card's about 350 px
# away. cardButton refuses a description that is on the list twice.
CARD_SPACING_PX = {"own button": 60, "next card": 350}
# A full page reload in section 2, right after the first heat pump's dialog was saved, reopened the SAME step ("Intervento
# Pompe di Calore"; the section's first) with that row and its totals kept and the page's unsaved fields (dates, uses, costs)
# empty. The engine, installed again, filled those, skipped the saved dialog and added only the second heat pump. A reload
# in a LATER step of a section (section 1 has several) is still assumed, not seen. None was tried around a save.
RELOAD_REOPENED_AT = {"Inserimento Interventi": "Intervento Pompe di Calore",
                      # K, 2026-11-30: reloaded on "Anagrafica Impianto Esistente" after its first dialog, with three steps saved.
                      "Dati richiedente e di contatto, scelta interventi e anagrafica parti edilizie esistenti": "Dati Richiedente"}
# "Elimina Richiesta" (live, J, pressed with the owner's word): a box says "Sei sicuro di voler eliminare la richiesta: …? Cliccando su
# "conferma" la richiesta sarà eliminata. L'azione è irreversibile.", with "Conferma" and an X. After it, Edifici; the list keeps the
# request as "Eliminata" with no buttons; the building opens editable, saves, and takes a new request.
DELETED_STATE = "Eliminata"
# Both its buttons take a script click (ten drafts, at the owner's explicit word for each: K's and J's on 2026-12-08): the guard refuses them all the
# same. What was checked before each: one card with that exact description, a code of the test comune on it (the code's text is
# about 90 px from the description), one draft to reopen, and the number in the box equal to the one on the page.
DELETE_STAYS_REFUSED = ("Elimina Richiesta", "Conferma")
# The charger's (and PV's) incentive can't exceed the heat pump's: capped on their page ("L'incentivo riconosciuto non puo essere
# maggiore…"). When the heat pump's changes, theirs follow only after the page is loaded again. No recalculated-incentive step came up.
# A reloaded section 1 shows its steps "Untouched", yet each comes back with what it had saved; the dialog's row is there.
# The browser's own "Back" from section 3 reopened the heat-pump page with the code still installed, nothing saved; leaving a
# page with unsaved fields through the menu asked nothing. On a finished draft the menu step shows all three section buttons.
BROWSER_BACK_KEEPS_CODE = True
RELOAD_KEEPS = {"saved dialog rows": True, "unsaved fields of the page": False}
# The sidebar of a new request lists "Attenzione! Untouched": a step, not a message (inpage.js messages leaves it out).
SIDEBAR_LISTS_ERROR_STEP = True
# The building form's only field left empty was "Sezione": not required here.
BUILDING_EMPTY_OK = ("Sezione",)
# The pane went hidden for part of the run: scripts, real keystrokes after focusField and the place suggestions all still
# worked (the speed was not measured). A second pane tab of the same session can be read while the first one's run waits.
# A new pane tab is blank: navigate it before setting its viewport.
PANE_NEW_TAB_ORDER = ("navigate", "resize")
PANE_HIDDEN_STILL_RUNS = True

# Pages as they opened on 2026-11-30. The SSO address lands on gseorg1.my.site.com/s/ (title "Home"); the Area Clienti after
# sign-in is /nac/home, and before it /nac shows auth.gse.it (the sign-in page).
SSO_LANDS_ON = "https://gseorg1.my.site.com/s/"
AREA_CLIENTI_SIGNED_IN_PATH = "/nac/home"
AREA_CLIENTI_SIGN_IN_HOST = "auth.gse.it"
# A second pane tab on the Portaltermico opened signed in, with the same localStorage. The code kept there on 2026-11-29 was
# still there after a new sign-in the next day (so the loader may find an older version: pane.py patch). sessionStorage
# survived the full reload of the tab (runner.js resume relies on it).
SECOND_TAB_SIGNED_IN = True
LOCAL_STORAGE_SURVIVES_SIGN_IN = True
SESSION_STORAGE_SURVIVES_RELOAD = True
# Menu links: "EDIFICI", "CAMBIA OPERATORE", "SUPPORTO" in capitals on the Home page (inpage.js menuLink ignores case).
MENU_LINKS_CASE_VARIES = True
# The building form opens with these filled by the page before anything is typed.
BUILDING_PREFILLED = ("Codice Edificio", "Volume netto riscaldato/Superficie Utile")
# A new request's first step shows only "*Tipo Operatore"; the rest comes as it is answered.
CREATION_FIRST_FIELDS = ("*Tipo Operatore",)
# The request list of a building: its buttons, and the texts of an unsent accesso-diretto draft.
REQUEST_LIST_BUTTONS = ("Riprendi Richiesta", "Elimina Richiesta")
REQUEST_LIST_DRAFT_TEXTS = ("Bozza", "Accesso Diretto")
# Sidebars seen (accesso diretto, private "Altro", heat pump), in order. Section pages list their menu first, "Untouched"
# even while a later step is current; section 3 ends with a step that has no name.
SIDEBARS_SEEN = {
    "nuova-richiesta": ("Identificazione Soggetto", "Dettagli Soggetto", "Attenzione!"),
    "accesso-diretto": ("Identificazione Soggetto", "Dettagli Soggetto", "Accesso Diretto"),
    "accesso-diretto-interventi": ("Menu", "Intervento Pompe di Calore", "Interventi"),
    # with a water heater, and with charger, PV, heat pump and solar (one step per box ticked, in this order)
    "accesso-diretto-interventi, scaldacqua": ("Menu", "Intervento Pompe di Calore", "Intervento PDC per ACS", "Interventi"),
    "accesso-diretto-interventi, colonnine": ("Menu", "Intervento Colonnine", "Intervento FTV", "Intervento Pompe di Calore",
                                              "Intervento Collettori Solari", "Interventi"),
    "accesso-diretto-interventi, altri generatori": ("Menu", "Intervento Ibridi", "Intervento Biomasse", "Intervento Collettori Solari",
                                                     "Teleriscaldamento", "Microcogenerazione", "Interventi"),  # M
    "accesso-diretto-documentazione": ("Menu", "Dati Amministrativi", "Dichiarazioni", "Tabella Incentivi",
                                       "Generazione DSAN da firmare", "Allegati", "Riepilogo", ""),
}
# Dati Amministrativi: the IBAN field is not on the page until "IBAN estero?" is answered (BANK_FILL_STEPS order).
FIELDS_SHOWN_AFTER = {"IBAN": "IBAN estero?"}
# "Nuova Richiesta" on a building with an open request: a step "Attenzione!" is put FIRST and is current (the usual two
# creation steps follow, "Untouched"), with this message and a "Next" button. Seen again 2026-11-30 (building J).
SECOND_REQUEST_STEP = "Attenzione!"
SECOND_REQUEST_MESSAGE = ('Per il seguente edificio sono presenti richieste in stato diverso da "Annullata" ed "Eliminata" '
                          "pertanto non sarà possibile procedere.")
# Each draft's card on the request list shows "Bozza" twice: count drafts by "Riprendi Richiesta".
BOZZA_SHOWN_PER_DRAFT = 2

# --- The pane session of 2026-11-30 (buildings K, L, J) ---------------------------------------------------------------
# What a screenshot of these pages shows goes into the chat, uncut: the request number on every section page, the generators' codes in
# the tables, the building's code and the Operatore's name on the buildings list. Read the page through inpage.js (states, counts,
# true/false) and take one only for a real click, small (scale 0.4 is enough to unlock it) and scrolled to the button.
SCREENSHOT_SHOWS = {"section pages": "request number", "generator tables": "GEN codes", "buildings list": "Operatore's name, building codes",
                    "building form": "building code"}
# One sign-in lasted the whole session (13:28 to 15:12, with use all along): no second SPID, no expiry.
SESSION_LASTED_MINUTES = 104
# A hidden pane: the agent can show it itself (the app's show_pane, "preview"), then set the viewport again. What the person sees there
# while it is hidden to the agent (a box they opened) may not be on the page the agent reads: look again before acting on it.
PANE_CAN_BE_SHOWN_BY_AGENT = True
# The pane scrolled back to the top between the form's last field and its "Avanti": `aim` scrolls to the button again.
PANE_SCROLL_RESETS = True
# An answer longer than the pane's limit (about 25,000 tokens) is saved whole to a file instead of the chat: 1,3 MB of definitions came
# out that way in one call. Only for what holds no value (definitions); a narrow pane hides the site's menu (openEdifici says so).
PANE_LONG_ANSWERS_GO_TO_A_FILE = True
# After CT3.runner.stop() the next CT3.wait can end in "stopped" until the run has unwound: pause with a plain setTimeout, check
# CT3.runner.active() is false, then go on.
STOP_THEN_PLAIN_PAUSE = True
# Needs of one run are numbered in order (…-3, …-4): several `type` needs fit in one batch when each aim first checks
# CT3.runner.needId(). Parallel next() calls bring nothing: they answer together with the same need.
NEED_IDS_IN_ORDER = True
# The building form keeps everything after "Indietro" from the duplicate warning: a building run started again there types only what
# differs. Editing a building already there (its request deleted) raised no duplicate warning against itself.
BUILDING_FORM_KEPT_AFTER_BACK = True
# A saved heat pump or water heater opens again from its OWN row's "Modifica", with every value there; "Salva" replaces it and the page's
# count, power and incentive follow at once. On the heat-pump page the old water heater's row stays without a new one, and "Avanti"
# goes on all the same.
SAVED_UNIT_REOPENS_WITH = "Modifica"
# The charger (accesso diretto): the page filled on building 2 (the three declarations were the owner's). The incentive is the lower of
# its own and the heat pump's; the points field shows up to 22 kW, under "N°punti di ricarica in connessione trifase con Potenza …".
MAPPING_CHARGER = {"utenze": "Bassa tensione", "destinazione_pubblica": "NO", "pod": "IT000E00000000", "pod_dedicato": "SI",
                   "connessione": "Trifase", "prequalificato": "NO", "marca": "PROVA", "modello": "PROVA-COL", "codice_prodotto": "PROVA",
                   "potenza_kw": 22, "punti": 2, "spesa": 10000}


def capped_by_heat_pump(incentive, heat_pump_incentive):
    """What the charger's page, and PV's "Incentivo Totale", show: never above the heat pump's (building 2: 6.000 of PV -> 1.950, then
    650 once the heat pump was 650 and the page loaded again)."""
    return min(Decimal(str(incentive)), Decimal(str(heat_pump_incentive)))


# --- The forms, as they were mapped ------------------------------------------------------------------------------------
# Script -> (version, inpage.js `forms` mark): read on 2026-11-30 on three drafts and several steps, always the same. The run stops on
# one that changed (runner.js checkForms). To update: look at what changed, map it, then take the new mark from CT3.forms().
# 2026-12-05 (D, live): the container v1 -> v2, CT3Block2AD v3 -> v4 and CT3Block3AD v4 with a new mark, all for one check the portal now
# makes on a draft (`checkDateInterventi`): a request can't be sent more than 90 days after an intervention ended (DRAFT_DATE_CHECK). Block2AD
# v4 also cuts BACS's "Incentivo" when "PercentualeIncentivoBACS" is set (was "PercentualeIncentivo"); no label, field or choice changed.
FORM_VERSIONS = {
    "CT3StepAnagraficaEdifici": (8, "1tbly3znez5"), "CT3StepIdentificazioneSoggetto": (10, "2c1ermnfwu0"),
    "CT3ContainerAccessoDiretto": (2, "l73snxj79k"), "CT3Block1AD": (2, "1zdximn4vu6"), "CT3Block2AD": (4, "40ovhb8c8y"),
    "CT3Block3AD": (4, "p4jpcchj5b"), "CT3AnagraficaClimatizzatoreModal": (5, "1g53zckr500"),
    "CT3InterventoPdcADModal": (16, "1pza46hjqc0"), "CT3InterventoPDCxACSADModal": (7, "2br6nlgb0te"),
    # The other Titolo III dialogs (M, 2026-11-30): the filler opens none of them.
    "CT3InterventoIbridiADModal": (14, "2bjgy70qemh"), "CT3InterventoBiomasseADModal": (11, "267rht6w8vu"), "CT3CollettoriSolariModal": (7, "gr5vbngv3a"),
    "CT3InterventoTELEADModal": (3, "trsq0vv2gs"), "CT3InterventoMicroCogADModal": (5, "1g3szuxjn03"),
}
# Which form each step of the plan is made of (the creation steps: on the creation page, or shown again on the draft), and its dialogs.
_SECTION_FORMS = ("CT3Block1AD", "CT3Block2AD", "CT3Block3AD")
FORM_OF_STEP = {step: (form,) for (_, steps), form in zip(SECTION_BUTTONS, _SECTION_FORMS) for step in steps}
FORM_OF_STEP |= {step: ("CT3StepIdentificazioneSoggetto", "CT3ContainerAccessoDiretto") for step in REPLAYED_AFTER_CREATION}
FORM_OF_STEP |= {"Anagrafica Edifici": ("CT3StepAnagraficaEdifici",)}
# The pages of the other heat generators, in the portal's order (all five ticked together on M: none refused); not filled.
OTHER_HEAT_STEPS = ("Intervento Ibridi", "Intervento Biomasse", "Intervento Collettori Solari", "Teleriscaldamento", "Microcogenerazione")
SECTION_2_STEPS = tuple(dict.fromkeys((*SECTION_BUTTONS[1][1], *OTHER_HEAT_STEPS, "Involucri", "Intervento Chiusure Trasparenti", "Intervento Schermature", "Intervento nZEB",
                                        "Intervento Relamping", "Intervento BACS", "Intervento Colonnine", "Intervento FTV", "Intervento APE & DE")))
FORM_OF_STEP |= {step: ("CT3Block2AD",) for step in SECTION_2_STEPS}  # (the Titolo II pages too: their own dialogs are not in FORM_VERSIONS)
FORM_OF_STEP |= {"Anagrafica Involucro Esistente": ("CT3Block1AD",)}
DIALOG_FORM_OF_STEP = {"Anagrafica Impianto Esistente": "CT3AnagraficaClimatizzatoreModal", "Intervento Pompe di Calore": "CT3InterventoPdcADModal",
                       "Intervento PDC per ACS": "CT3InterventoPDCxACSADModal", "Intervento Ibridi": "CT3InterventoIbridiADModal",
                       "Intervento Biomasse": "CT3InterventoBiomasseADModal", "Intervento Collettori Solari": "CT3CollettoriSolariModal",
                       "Teleriscaldamento": "CT3InterventoTELEADModal", "Microcogenerazione": "CT3InterventoMicroCogADModal"}
# How inpage.js keepDialog opens each: a page button, or the first old generator's row menu.
_NEW_ROW = {"row": 0, "menu": "Nuovo Generatore Post-Intervento"}
DIALOG_OPENS = {step: _NEW_ROW for step in DIALOG_FORM_OF_STEP} | {
    "Anagrafica Impianto Esistente": {"button": "Nuovo Impianto"}, "Intervento Biomasse": {"row": 0, "menu": "Generatore Post-Intervento"},
    "Intervento Collettori Solari": {"button": "Nuovo Collettore"}}
# The questions the hybrids page asks in its own component (ct3InterventoIbridi), not in the form's definition: button dropdowns
# (inpage.js `listOptions`), seen on M. {question: (choices, the answer it opens after, or None)}.
COMPONENT_LISTS = {"Intervento Ibridi": {
    "Quale dei seguenti sistemi è stato installato?": (("Sistemi ibridi factory made", "Sistemi ibridi bivalenti", "Pompe di calore “add on”"), None),
    "La pompa di calore assolve alle funzioni in carico al generatore sostituito?": (("NO", "Si, solo riscaldamento", "Si, riscaldamento e ACS"), "Sistemi ibridi bivalenti"),
    "L'edificio oggetto di intervento è soggetto a vincoli architettonici?": (("SI", "NO"), "Pompe di calore “add on”"),
    "Produzione di calore per usi specifici": (("SI", "NO"), None),
    "Indicare l'uso dell'energia termica": (("Processi industriali", "Processi artigianali", "Processi agricoli", "Riscaldamento piscine",
                                             "Riscaldamento componenti dei centri benessere"), "SI"),
}}


# --- The other heat generators of a home, seen on made-up home M (2026-11-30; not filled) --------------------------------
# All five boxes ticked together, none refused. Each page but the solar one lists EVERY replaced generator with its "Mostra azioni", also
# one already replaced on another page (the gas boiler behind a saved hybrid): nothing there stops it from being used twice.
# The pages' tables are the heat pump's (old row, new row under it, "Generatore Pre-Intervento"): oldRowMenu, newRowMenu, heatPumpsPerOld
# and heatPumpRowsLinked hold on them. The solar table has only new rows ("Modifica", "Elimina").
# The biomass page shows "Emissione e Regolazione" only once a boiler (Caldaia) is saved: with a fireplace alone it never came.
BIOMASS_EMISSION_WITH = "Caldaia"
# The hybrids page's "Avanti" saves hidden answers too (a system tried and left); picking alone saves nothing (M, after a full reload). So a page
# that already holds another answer to these is not changed by the filler: changing it would leave the earlier answers saved (runner.js `once`).
ANSWERS_KEPT_AFTER_A_CHANGE = {"Intervento Ibridi": ("Quale dei seguenti sistemi è stato installato?",)}
# GSE's slips, live: microcogeneration asks the share and the use after "sostituzione funzionale" SI, not after "usi industriali" SI; its
# PES must be OVER 20 (20 says "deve essere pari almeno al 20", and the RA asks 10); a boiler with no buffer ("È presente un accumulo termico?"
# NO) warns of nothing in the biomass dialog, whose warning needs the buffer's number; the hybrids' power warns at exactly 2000.
# The figures below are a private "Altro"'s: the pages also have an optional percentage for businesses, in none of them.
# Solar: the page's "usi industriali" SI asks only the use, its network SI only the share; a share of 150 % says nothing.
MICROCOG_PES_OVER = 20
HYBRID_SYSTEMS = tuple(COMPONENT_LISTS["Intervento Ibridi"]["Quale dei seguenti sistemi è stato installato?"][0])
# Ticking "Sistemi ibridi" asks the kind of hybrid (Scelta Interventi). M took the first, with a gas boiler, and its pages were saved; the second was
# picked and put back, its pages never seen. A private "Altro" with a gas boiler and an electric heat pump is the first.
HYBRID_KIND_QUESTION = "Tipologia di caldaia dei sistemi ibridi"
HYBRID_WITH_GAS = "Sistemi ibridi che integrano caldaie a gas e/o pompe di calore a gas"
HYBRID_WITHOUT_GAS = "Sistemi ibridi che non integrano caldaie a gas e/o pompe di calore a gas"  # (definition; a biomass boiler with an electric heat pump)


def hybrid_kp_minimum(heat_pump_type, kw, efficiency, denomination=None):
    """The seasonal efficiency the hybrid dialog's incentive divides by (minEcodesignEle, electric): the heat pump's own minimum, except up to 12 kW
    on Aria/aria and Salamoia/aria, where the form goes by the efficiency itself (over 150: 149, else 134), not by the GWP as its own check does
    (calcolaMin_Ibridi). Definition only: the unit saved on M was Aria/acqua (110). None for a type it does not know."""
    kw, efficiency = Decimal(str(kw)), Decimal(str(efficiency))
    if heat_pump_type in ("Aria/aria", "Salamoia/aria") and kw <= 12:
        return 149 if efficiency > 150 else 134
    if heat_pump_type == "Aria/aria":
        return 125 if denomination == "Rooftop" else 137
    return {"Salamoia/aria": 137, "Acqua/aria": 137, "Aria/acqua": 110, "Acqua/acqua": 110, "Salamoia/acqua": 110, "Aria/acqua a bassa temperatura": 125,
            "Acqua/acqua a bassa temperatura": 125, "Salamoia/acqua a bassa temperatura": 125}.get(heat_pump_type)


def hybrid_heat_pump_types(system, other_uses="NO"):
    """The heat pump types the hybrid dialog offers (seen for every system): all nine, but add-on only two, and only Aria/aria
    when the page's specific uses are SI, whatever its constraints answer (four combinations, M). The RA (§9.10.1.3) allows Aria/aria only
    with architectural constraints: GSE's form asks the other question, so such a case can't be picked as the RA describes it."""
    if system == HYBRID_SYSTEMS[2]:
        return ("Aria/aria",) if other_uses == "SI" else ("Aria/acqua", "Acqua/acqua")
    return ("Aria/aria", "Acqua/aria", "Aria/acqua", "Acqua/acqua", "Aria/acqua a bassa temperatura", "Acqua/acqua a bassa temperatura",
            "Salamoia/aria", "Salamoia/acqua", "Salamoia/acqua a bassa temperatura")


def hybrid_boiler_types(system):
    """The boilers the dialog offers (seen, private "Altro"): an add-on only the gas one."""
    gas, biomass = "Caldaia a condensazione a gas", "Caldaia a condensazione a biomassa"
    return (gas,) if system == HYBRID_SYSTEMS[2] else (gas, biomass)


def hybrid_problems(system, functions=None, heat_pump_kw=None, boiler_kw=None, boiler=None, boiler_efficiency=None):
    """Refused on the hybrids page or in its dialog, of these ([] says nothing of the SCOP, SPER and efficiency minimums, checked there too).
    Seen: bivalent that doesn't take over the old generator's job, a factory made one whose heat pump is over half of its boiler. The boiler's
    minimums: definition."""
    out = []
    if boiler_efficiency is not None and (boiler is None or heat_pump_kw is None):
        raise ValueError("the boiler's minimum depends on its kind and on the heat pump's power")
    if system == HYBRID_SYSTEMS[1] and functions == "NO":
        out.append("Attenzione non sono rispettati i requisiti del DM")
    if system == HYBRID_SYSTEMS[0] and heat_pump_kw and boiler_kw and Decimal(str(heat_pump_kw)) / Decimal(str(boiler_kw)) > Decimal("0.5"):
        out.append("Il valore inserito non rispetta i requisiti del DM!")
    if boiler_efficiency is not None:  # the form's formulas go by the heat pump's power
        gas = boiler == "Caldaia a condensazione a gas"
        least = (98 if heat_pump_kw > 400 else 90) if gas else (92 if heat_pump_kw > 500 else None)
        if least is not None and boiler_efficiency <= least:
            out.append("Il valore inserito non rispetta i requisiti del DM!")
    return out


def hybrid_incentive(system, kw, hours, scop, efficiency, min_efficiency, ci, boiler_kw, cost):
    """The hybrids page's "Incentivo" for one electric unit: the heat pump's formula times K (1,25 factory made; else 1,1 with a boiler over
    35 kW, 1 without), two years up to 35 kW and five over, capped at 65 % of the cost. Seen: factory made, 10 kW Aria/acqua, SCOP 4, 160 %
    (minimum 110), zone D, Ci 0,15, boiler 24 kW -> € 5.727,27. Rounded half up, as the form's ROUND."""
    k = Decimal("1.25") if system == HYBRID_SYSTEMS[0] else Decimal("1.1") if boiler_kw > 35 else Decimal(1)
    d = lambda x: Decimal(str(x))  # noqa: E731
    ei = d(kw) * hours * (1 - 1 / d(scop)) * d(efficiency) / d(min_efficiency)
    cent = Decimal("0.01")
    return min((ei * d(ci) * k * (5 if kw > 35 else 2)).quantize(cent, ROUND_HALF_UP), d(cost) * Decimal("0.65")).quantize(cent, ROUND_HALF_UP)


def biomass_unit_incentive(generator_type, kw, hours, ce, fuel="Pellet"):
    """One biomass unit's figure up to 35 kW, two years (RA §9.11.3: boilers Pn·hr·Ci·Ce, stoves and fireplaces 3,35·ln(Pn)·hr·Ci·Ce; Ci 0,06,
    on pellet 0,055, on wood 0,045). Seen in zone D: 25 kW pellet boiler, Ce 1,5 -> 6.300,00; 12 kW pellet fireplace, Ce 1,2 (PP 9 against
    15) -> 1.538,36; the page sums them (7.838,36 on € 40.000). Wood: RA only. Over 35 kW (other Ci, five years): not seen, not given."""
    d = lambda x: Decimal(str(x))  # noqa: E731
    if kw > 35:
        raise ValueError("over 35 kW: not seen")
    if generator_type == "Caldaia":
        year = d(kw) * hours * Decimal("0.06") * d(ce)
    else:
        year = Decimal("3.35") * d(kw).ln() * hours * Decimal("0.055" if fuel == "Pellet" else "0.045") * d(ce)
    return (2 * year).quantize(Decimal("0.01"))


def district_heating_incentive(kw, expense, rate=Decimal("0.65")):
    """The Teleriscaldamento page: rate × min(unit cost, CMAX) × the substation's kW, capped (200/160/130 €/kW and 6.500/15.000/30.000 € up to
    50, up to 150, over). Seen: 20 kW, € 6.000 (300 €/kW) -> 2.600,00. The other bands: definition."""
    kw, expense = Decimal(str(kw)), Decimal(str(expense))
    cmax, imax = (200, 6500) if kw <= 50 else (160, 15000) if kw <= 150 else (130, 30000)
    return min(rate * min(expense / kw, cmax) * kw, Decimal(imax)).quantize(Decimal("0.01"))


def microcog_problems(kwe, renewable, covers_heating_and_hot_water, pes):
    """The microcogeneration dialog's warnings ([] if fine), each seen: over 50 kWe, not renewable, not covering both, PES 20 or less."""
    out = []
    if kwe > 50:
        out.append("Il generatore installato non rientra nella definizione di microcogeneratore di cui il DM")
    if renewable == "NO":
        out.append("Non sono rispettati i requisiti del DM (fonti rinnovabili)")
    if covers_heating_and_hot_water == "NO":
        out.append("Non sono rispettati i requisiti del DM (climatizzazione e acqua calda)")
    if pes <= MICROCOG_PES_OVER:
        out.append("Il PES deve essere pari almeno al 20%")
    return out


def microcog_incentive(kwe, expense, rate=Decimal("0.65")):
    """Definition only (no unit was saved): rate × min(unit cost, 5.000 €/kWe) × kWe, at most the rate of the expense and 100.000."""
    kwe, expense = Decimal(str(kwe)), Decimal(str(expense))
    return min(rate * min(expense / kwe, 5000) * kwe, rate * expense, Decimal(100000)).quantize(Decimal("0.01"))


# What each answer opens on these pages and dialogs, as tried on M: {scope: {question: {choice: (fields that come,)}}}; a choice that adds nothing
# has an empty tuple, one not tried is absent. Labels without the star. Scopes as in conteggio.py ("|dialog").
_USES = ("Quota parte di energia termica destinata ad usi differenti dal riscaldamento degli ambienti", "Indicare l'uso dell'energia termica")
_HOT = {"Temperatura media del fluido termovettore (°C)": {"60": ("Tipologia regolazione",), "40": ()}}
_COOLING = ("Accumuli termici di acqua calda (litri)", "Tipologia di Sistema di riscaldamento integrativo", "Potenza termica",
            "Macchina frigorifera utilizzata", "Potenza frigorifera", "Area lorda singolo collettore (m2)", "Numero totale di collettori",
            "Volumi aria trattata", "Marca", "Modello", "Accumuli freddo (litri)", "Rapporto Superficie con Potenza frigo")
_FACTORY_MADE = ("Area lorda impianto solare factory made", "Superficie di apertura impianto solare factory made",
                 "Numero totale di impianti solari factory made", "Energia termica prodotta QL", "Numero di collettori del sistema Factory made")
ANSWER_ADDS = {
    "Scelta Interventi": {"Sistemi ibridi": {"tick": ("Tipologia di caldaia dei sistemi ibridi",)}, "Generatori a biomassa": {"tick": ()},
                          "Impianti solari termici": {"tick": ()}, "Allaccio sistemi teleriscaldamento efficiente": {"tick": ()},
                          "Microcogenerazione a fonte rinnovabile": {"tick": ()}},
    "Intervento Ibridi": {
        "Quale dei seguenti sistemi è stato installato?": {
            "Sistemi ibridi factory made": (), "Sistemi ibridi bivalenti": ("La pompa di calore assolve alle funzioni in carico al generatore sostituito?",),
            "Pompe di calore “add on”": ("L'edificio oggetto di intervento è soggetto a vincoli architettonici?",)},
        "Produzione di calore per usi specifici": {"SI": _USES, "NO": ()}, **_HOT},
    "Intervento Ibridi|dialog": {
        "Sistema Composto": {"SI": (), "NO": ()},
        "Il Generatore di Calore installato rientra nella lista degli apparecchi pre-qualificati?": {"SI": (), "NO": ()},
        "Tipologia pompa di calore": {"Aria/aria": ("Denominazione commerciale",), "Aria/acqua": (), "Acqua/acqua": ()},
        "Alimentazione": {"PdC elettrica": ("SCOP",), "PdC a gas": ("SPER",), "PdC a gas ad assorbimento": ("SPER",), "PdC a gas a motore endotermico": ("SPER",)},
        "Denominazione commerciale": {"Split/Multisplit": ("GWP",), "VRF/VRV": (), "Rooftop": ()},
        "Tipologia caldaia": {"Caldaia a condensazione a gas": (), "Caldaia a condensazione a biomassa": ()}},
    "Intervento Biomasse": {
        "l'intervento è volto alla produzione di calore per processi industriali, artigianali, agricoli o di componenti dei centri benessere?": {"SI": _USES, "NO": ()},
        "il nuovo generatore è installato presso centrali termiche a servizio di impianti di teleriscaldamento?": {
            "SI": ("sono stati installati strumenti di misura, certificati da soggetto terzo ed accessibili ai controlli?",), "NO": ()},
        "Temperatura media del fluido termovettore (°C)": {"60": ("Tipologia Regolazione",), "40": ()}},  # a capital R here only
    "Intervento Biomasse|dialog": {
        "Tipologia di generatore": {"Caldaia": ("Alimentazione",), "Stufa": ("Alimentazione",), "Termocamino": ("Alimentazione",)},
        "È presente un accumulo termico?": {"SI": ("Accumulo termico (dm³/kW)",), "NO": ()},
        "Potenza termica utile riscaldamento (kWt)": {"600": ("Livelli di emissione di CO (g/Nm³)", "Livelli di emissione di COT (mg/Nm³)",
                                                              "Livelli di emissione di NOx (mg/Nm³)"), "25": ()},
        "Tipologia Alimentazione": {"Manuale": (), "Automatica": ()}, "Sostituisce camini aperti?": {"SI": (), "NO": ()}},
    "Intervento Collettori Solari": {
        "L'intervento prevede la produzione di calore per usi industriali, artigianali, agricoli o per il riscaldamento di piscine e centri benessere?": {"SI": _USES[1:], "NO": ()},
        "L'impianto asserve una rete di teleriscaldamento o teleraffrescamento?": {"SI": _USES[:1], "NO": ()}, **_HOT},
    "Intervento Collettori Solari|dialog": {
        "Il collettore è presente nella lista degli apparecchi pre-qualificati?": {"SI": (), "NO": ("I collettori solari prefabbricati sono certificati Solar Keymark?",)},
        "Tipologia impianto solare": {"Circolazione naturale": (), "Circolazione forzata": ()},
        "Tipologia di collettori/impianto solare termico installato": {
            "Impianti solari termici factory made": _FACTORY_MADE, "Piani": _COOLING[5:7], "Sottovuoto": _COOLING[5:7],
            "A concentrazione": (*_COOLING[5:7], "Energia termica prodotta Qsol"), "A tubi evacuati": _COOLING[5:7]},
        "L'impianto è abbinato a sistema di solar cooling?": {"SI": ("Utilizzo", *_COOLING), "NO": ("Utilizzo",)},
        "Tipologia di Sistema di riscaldamento integrativo": {"Altro": ("Specificare altro",), "Caldaia": ()},
        "Tipo di installazione": {x: () for x in ("Tetto piano", "Tetto a falde", "Facciata", "A terra", "Altro")}},
    "Microcogenerazione": {
        "È stata effettuata una sostituzione funzionale?": {"SI": _USES, "NO": ()},
        "L'intervento prevede la produzione di calore per usi industriali, artigianali, agricoli o per il riscaldamento di piscine e centri benessere?": {"SI": (), "NO": ()}},
    "Microcogenerazione|dialog": {
        "Il generatore è alimento a fonti rinnovabili?": {"SI": (), "NO": ()},
        "Alimentazione": {x: () for x in ("Biomasse", "Biogas", "Bioliquidi", "Altro (specificare altro max 30 caratteri)")},
        "L’energia termica copre climatizzazione e acqua calda?": {"SI": (), "NO": ()}},
}
# Each dialog's own saving button; all end on the "Successo" box that closeSuccess closes (microcogeneration's: shown, not pressed).
DIALOG_SAVES = {"CT3InterventoIbridiADModal": "Salva", "CT3InterventoBiomasseADModal": "Salva", "CT3CollettoriSolariModal": "Avanti",
                "CT3InterventoTELEADModal": "Salva", "CT3InterventoMicroCogADModal": "Salva"}
# The same question, worded by page: the total cost, the VAT choice (no colon on Teleriscaldamento), the emission type.
_REPLACING = "Costo totale dell'intervento di sostituzione di generatori termici"
PAGE_LABELS = {
    "Intervento Ibridi": {"costo": _REPLACING, "iva": "Selezionare una tra le due seguenti opzioni:", "emissione": "Tipologia emissione"},
    "Intervento Biomasse": {"costo": _REPLACING, "iva": "Selezionare una tra le due seguenti opzioni:", "emissione": "Tipologia Emissione"},
    "Intervento Collettori Solari": {"costo": "Costo totale dell'intervento", "iva": "Selezionare una tra le due seguenti opzioni:", "emissione": "Tipologia emissione"},
    "Teleriscaldamento": {"costo": "Costo totale dell'intervento", "iva": "Selezionare una tra le due seguenti opzioni", "emissione": None},
    "Microcogenerazione": {"costo": _REPLACING, "iva": "Selezionare una tra le due seguenti opzioni:", "emissione": None},
}
# What a page asks to have a row before "Avanti": the message while it has none (the others show nothing until "Avanti").
NO_ROW_MESSAGE = {"Intervento Biomasse": "ATTENZIONE: Aggiungere almeno un nuovo generatore"}
# The old generators M was given in section 1 (kW nominal, useful), all accepted by "Nuovo Impianto", and the made-up units that saved.
MAPPING_OTHER_HEAT = {
    "esistenti": (("caldaia", "Gas naturale", 26, 24, 2005), ("caldaia", "Gasolio", 30, 28, 2003),
                  ("stufa o termocamino", "Biomasse", 10, 8, 2001), ("camino aperto", "Biomasse", 12, 6, 1995)),
    "ibrido": {"riga": 0, "sistema": HYBRID_SYSTEMS[0], "usi_specifici": "NO", "potenza_kw": 10, "tipologia": "Aria/acqua", "alimentazione": "PdC elettrica",
               "scop": 4, "efficienza": 160, "inverter": "SI", "caldaia": "Caldaia a condensazione a gas", "caldaia_kw": 24, "rendimento": 95,
               "costo": 20000, "incentivo": "5727.27"},
    "biomassa": ({"riga": 3, "tipologia": "Termocamino", "alimentazione": "Pellet", "potenza_kw": 12, "rendimento": 90, "pp": 9, "ce": "1.2", "accumulo": "NO"},
                 {"riga": 1, "tipologia": "Caldaia", "alimentazione": "Pellet", "potenza_kw": 25, "rendimento": 92, "pp": 3, "ce": "1.5", "accumulo_dm3_kw": 25}),
    "biomassa_pagina": {"costo": 40000, "incentivo": "7838.36"},
    "teleriscaldamento": {"riga": 1, "potenza_kw": 20, "spesa": 6000, "incentivo": "2600.00"},
    "date": {"fine_lavori": "15-11-2026", "ultimo_pagamento": "20-11-2026", "allaccio": "10-11-2026"},
}


def biomass_fuels(generator_type):
    """The fuels the biomass dialog offers (seen)."""
    logs = ("Legna (ciocchi o tondelli)", "Pellet")
    return logs if generator_type != "Caldaia" else (logs[0], "Cippato", logs[1], "Sansa di oliva disoleata",
                                                     "Biomassa di tipo no food (gusci di noci e nocciole, tutoli, vinacce, ecc.)",
                                                     "Biomassa di tipo food (semi di cereali, ecc.)", "Altre biomasse combustibili")


# At exactly 12 kW an Aria/aria hybrid's dialog shows both "Denominazione commerciale" lists, both required (Sub12 "<= 12", Sup12 ">= 12";
# definition, not seen): one of them stays empty and "Salva" fails. The heat pump's own dialog splits at 12 / 12,01 (live, K).
HYBRID_BOTH_NAME_LISTS_KW = 12
# The page asks "Contabilizzazione" over 200 kW of "PotenzaTotaleGen_IBRIDI", a sum its component makes: whether the boilers are in it was never
# seen. The filler asks it over 200 kW of heat pump and boiler together and fills it wherever the page shows it.
HYBRID_METERING_OVER_KW = 200


def hybrid_denominations(kw):
    """Aria/aria in the hybrid dialog: no double duct, unlike the heat pump's. 12 kW itself: both lists (HYBRID_BOTH_NAME_LISTS_KW)."""
    return ("Split/Multisplit",) if kw <= 12 else ("VRF/VRV", "Rooftop")


def biomass_shows_emission(generator_types):
    """Whether the biomass page shows "Emissione e Regolazione" for these saved units (seen with a fireplace alone, and with a boiler too)."""
    return BIOMASS_EMISSION_WITH in generator_types


# The made-up buildings on the account, each opened and read (2026-12-01): residential or not, and whether a draft holds them (its form locked). A
# building whose draft was deleted is editable and takes a new request: M was saved while F, residential too, was free. F holds the biomass,
# solar and water-heater draft since 2026-12-02 (deleted 2026-12-09, at the owner's word; since then F holds the same interventions for an ESCo
# working for a private owner, saved up to the bank hand-off) (the list showed 14 cards that day, one more than these). Look here (and on the
# list) before asking to save another. C belongs to a PA. "2" is "… 2 - accesso diretto", "1" "… - uffici fittizi".
_FREE, _HELD = {"residential": False, "draft": False}, {"residential": False, "draft": True}
MADE_UP_BUILDINGS = {"G": _FREE, "C": {**_FREE, "pa": True}, **{x: _HELD for x in ("1", "2", "E", "I")}, "D": _HELD, "F": {**_HELD, "residential": True},
                     "H": _HELD, "J": _HELD, "K": _HELD, "L": {**_HELD, "residential": True}, "M": {**_HELD, "residential": True}, "N": _HELD}
# N (tertiary, registered at the catasto in 1980) holds since 2026-12-09 the draft of envelope insulation on the U values, APE & DE and a pellet
# Termocamino in place of an open fireplace, saved up to the bank hand-off: its building form is locked, so a new `modifica` needs that draft deleted.
# Building 1's draft also holds an insulation under its new floor (EPS, the wall's, misplaced by the filler's old row count; pass 40 added the
# wall's own, 2026-12-08): the case has no floor insulation, so a re-save's rows question there shows one row more than the case.
# 1, 2, E and I hold the drafts of 2026-12-08's runs (envelope, windows and shading; nZEB; a heat pump with chargers and PV; micro-cogeneration),
# each saved up to the bank hand-off. All four are in Frascati (D773, zone D). No made-up building is free now but the spare: a new run needs a
# draft deleted first, at the owner's word. K and J held the heat-pump drafts of 2026-11-30, deleted on 2026-12-08 (by script, the owner's word
# for those two): K now holds district heating, J a bivalent hybrid, both saved up to the bank hand-off. A building's deleted drafts stay
# listed (J shows two).
# D holds the lighting and BACS draft since 2026-12-05 (saved up to the bank hand-off; its earlier draft had been deleted, still listed). Its
# useful floor area, as its section-2 pages show it read only: 800 m² (MADE_UP_AREAS).
MADE_UP_AREAS = {"D": 800}
# H holds the hybrid draft since 2026-12-02 (its 2026-11-29 heat-pump draft had been deleted): a residential building is not needed for
# Titolo III, the hybrid ran on H as on a residential one.
# The 90-day rule (RA §5.2, `messaggi.last_day`) is the portal's own check on a draft since 2026-12-05: a block on each section's form, shown when
# `erroreDateInterventi` is true, says this, and section 3 then has a step of its own ("StepErrorDateInterventi").
DRAFT_DATE_CHECK = ("checkDateInterventi", "Non è possibile inviare una richiesta oltre il termine di 90 giorni dalla data di conclusione di uno o più interventi.")
KEEP_SPARE = "G"  # no request ever: readForms opens the creation page on it
# Each made-up building's "Descrizione Edificio" on its card, as read on Edifici (2026-12-02): what CT3.newRequest / openRequests take.
MADE_UP_DESCRIPTION_EXCEPTIONS = {"1": "PROVA MAPPATURA - uffici fittizi", "2": "PROVA MAPPATURA 2 - accesso diretto"}


# Made-up buildings a plan will create, not on the portal yet (tools/piano.py): N, the building-form sweep, created by its first `modifica`.
# Once created it moves into MADE_UP_BUILDINGS (with no draft: it never takes a request while the sweep goes on). N was created, swept (35 saves,
# 2026-12-08) and took a request on 2026-12-09: it is in MADE_UP_BUILDINGS too, held.
PLANNED_BUILDINGS = ("N",)


def made_up_description(key):
    """The card text of a made-up building (`MADE_UP_BUILDINGS`, or one a plan creates: PLANNED_BUILDINGS); anything else, the card that
    is not ours included, is refused."""
    if key not in MADE_UP_BUILDINGS and key not in PLANNED_BUILDINGS:
        raise ValueError(f"{key!r} is not a made-up building: its card is never touched")
    return MADE_UP_DESCRIPTION_EXCEPTIONS.get(key, f"PROVA MAPPATURA {key}")


# A building takes a new request when its "Visualizza Richieste" (CT3.openRequests) has nothing to reopen: a deleted draft stays listed, without
# buttons (H, 2026-12-02: reopen 0, deleted 1, then a new request created; after it reopen 1, bozza true).
def takes_new_request(request_list):
    return request_list.get("reopen", 0) == 0 and not request_list.get("bozza")


BUILDING_CARDS_SEEN = 15  # on Edifici, 2026-12-09 (14 on 2026-12-02, before N): one more than MADE_UP_BUILDINGS, not opened (look before taking it for a made-up one)


def free_made_up_buildings(residential):
    """Made-up buildings that can take a new private owner's request, the spare one left alone."""
    return sorted(x for x, b in MADE_UP_BUILDINGS.items() if b["residential"] == residential and not b["draft"] and not b.get("pa") and x != KEEP_SPARE)


# The pane, M's session: `tabs_context` calls it hidden while the page says it isn't (document.hidden false) and works; the page's own answer counts.
PANE_HIDDEN_BY_THE_PAGE = "document.hidden"
# The portal's components refuse getElementById on their shadow roots; querySelector works (tests refuse it too).
SHADOW_ROOT_REFUSES = ("getElementById",)
# A dialog can carry a list of phases of its own ("Fasi", Teleriscaldamento): currentStep still says the page's step.
DIALOG_WITH_ITS_OWN_STEPS = "CT3InterventoTELEADModal"
