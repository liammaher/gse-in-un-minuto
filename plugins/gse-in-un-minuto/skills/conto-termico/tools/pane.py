"""Running the filler in the Claude browser pane: the plan as JSON, the code to install in the page, and how to load it.

    .venv/bin/python tools/pane.py plan CASE.json [request|building|edit]   the JSON plan for CT3.runner.start (edit: a saved
                                                    building's form opened again, its identity left as it is)
    .venv/bin/python tools/pane.py bundle           one expression that installs inpage.js and runner.js, and stores
                                                    itself in the page's localStorage for the loader
    .venv/bin/python tools/pane.py session [DESCRIPTION|H]   the order of a pane session, for the agent: who does what, and
                                                    each expression to run (with the building's description filled in; a letter: that made-up building's)
    .venv/bin/python tools/pane.py plan CASE.json request --onto EARLIER.json   a later pass on the same draft: one expression setting only
                                                    the steps that differ from EARLIER's plan onto window.PLAN (else: send the whole plan)
    .venv/bin/python tools/pane.py ripasso DRAFT    a planned re-save (tools/piano.py): a draft reopened and saved again with other page values
    .venv/bin/python tools/pane.py giro          the planned sweeps of the creation page (tools/piano.py) on the spare: nothing saved
    .venv/bin/python tools/pane.py modifica DESCRIPTION   a planned building edit (tools/piano.py): a building with no request, saved again
    .venv/bin/python tools/pane.py modifiche [DESCRIPTION|N]   one expression for every planned edit in tests/fixtures/piano/, run one
                                                    after another by CT3.runner.edits (N's 34, 2026-12-08), and their cases in order
    .venv/bin/python tools/pane.py forms DRAFT SPARE [FORM ...]   reads the portal's forms again, saving nothing, and says which changed: DRAFT is
                                                    the description of a finished made-up draft, SPARE of a building with no request
    .venv/bin/python tools/pane.py dialogs DRAFT    the two dialogs `forms` can't open without saving: what to run, in order (ask first)
    .venv/bin/python tools/pane.py mapping DRAFT STEP [EARLIER STEP ...]   how a section-2 page not mapped yet is mapped on a made-up draft: what to run, in order
    .venv/bin/python tools/pane.py pages DRAFT      the same for the five other heat generators' dialogs, on a made-up draft that has those pages (M)
    .venv/bin/python tools/pane.py patch SHA256     when the loader says the stored code is another version (it prints its
                                                    sha256): a short expression that turns that version into this one,
                                                    checked by hash, instead of pasting the whole bundle
    .venv/bin/python tools/pane.py loader           a short expression: installs the stored bundle after checking its
                                                    sha256 against this version (paste the bundle again if it differs)

The same engine (tools/runner.js) runs in the pane, driven by the agent, and in compila.py's Playwright window. In the
pane the agent answers its `need`s: real typing with the pane's keys, one real click after a screenshot, and the
person's "si", codice fiscale and bank details asked in chat. The plan goes into the page through the chat, so in the
pane the bank fields and the client's codice fiscale are always the person's (full_plan turns them into hand-offs).
"""
import dataclasses
import difflib
import hashlib
import json
import subprocess
import sys
from pathlib import Path

from caso_pdc import STOP_AT, Action, case_problems, load_case, plan, prepared
from edificio import building_plan, building_problems, edit_plan
from messaggi import check
from portale import (KEEP_SPARE, COMPONENT_LISTS, SECTION_2_STEPS, AREA_CLIENTI, BUILDING_SAVED_TO, DIALOG_FORM_OF_STEP, DIALOG_OPENS, OTHER_HEAT_STEPS, FORM_OF_STEP, FORM_VERSIONS, SCREENSHOT_SHOWS, CREATION_PATH, DRAFT_PATH, FORWARD, LOGIN_NOTICE_BUTTON, MAY_TICK, NEVER_STEMS, PORTALTERMICO, STOP_STEMS, SSO, SSO_WAIT_S, VIEWPORT, PAGE_ALLOWS_EVAL, PAGE_ALLOWS_LOCAL_STORAGE, LOOKUP_WAIT_S, NEVER_PRESS, PAGE_WAIT_S, PERSON_STEPS,
                     REPLAYED_AFTER_CREATION, SAVE_WAIT_S, SECTION_BUTTONS, SECTION_MENU_STEPS, STOP_STEPS,
                     TRANSIENT_SAVE_ERROR, TRANSIENT_SAVE_RETRY, MADE_UP_BUILDINGS, PLANNED_BUILDINGS, made_up_description)

HERE = Path(__file__).resolve().parent
BUILDING_STEP = "Anagrafica Edifici"
BUILDING_ANCHOR = "Descrizione edificio"  # a field only the building form has
STORE_KEY = "ct3-code"  # localStorage key, on the Portaltermico's origin, holding the bundle

# What runner.js reads from portale.py: one source for both runners.
CONFIG = {
    "stopAt": STOP_AT, "neverStems": NEVER_STEMS, "stopStems": STOP_STEMS, "forward": list(FORWARD), "mayTick": sorted(MAY_TICK), "draftPath": DRAFT_PATH, "personSteps": sorted(PERSON_STEPS), "stopSteps": sorted(STOP_STEPS),
    "replayed": list(REPLAYED_AFTER_CREATION), "sectionMenus": list(SECTION_MENU_STEPS),
    "sections": [[label, list(steps)] for label, steps in SECTION_BUTTONS], "creationPath": CREATION_PATH,
    "transientError": TRANSIENT_SAVE_ERROR, "transientRetry": TRANSIENT_SAVE_RETRY, "neverPress": dict(NEVER_PRESS),
    "pageWait": PAGE_WAIT_S, "saveWait": SAVE_WAIT_S, "lookupWait": LOOKUP_WAIT_S, "savedTo": BUILDING_SAVED_TO,
    "forms": {k: list(v) for k, v in FORM_VERSIONS.items()},
    "formOf": {k: list(v) for k, v in FORM_OF_STEP.items()}, "dialogFormOf": {k: [v] for k, v in DIALOG_FORM_OF_STEP.items()},
    "buildingStep": BUILDING_STEP, "buildingAnchor": BUILDING_ANCHOR,
    "components": sorted({o for questions in COMPONENT_LISTS.values() for options, _ in questions.values() for o in options}),
}


_DEFAULTS = {f.name: (f.default if f.default is not dataclasses.MISSING else f.default_factory())
             for f in dataclasses.fields(Action) if f.name != "kind"}


def as_json(actions):
    """Actions as JSON, leaving out fields at their default (the plan is pasted into the pane: keep it short)."""
    def one(a):
        d = {"kind": a.kind}
        for k, default in _DEFAULTS.items():
            v = getattr(a, k)
            if k == "actions":
                v = one_list(v)
            elif isinstance(v, tuple):
                v = list(v)
            if v != (list(default) if isinstance(default, tuple) else default):
                d[k] = v
        return d

    def one_list(xs):
        return [one(x) for x in xs]
    return one_list(actions)


def _no_bank(a):
    """In the pane, a bank field is the person's: its value would otherwise travel through the chat."""
    if a.bank:
        return Action("handoff", a.label, reason="type the bank details (IBAN estero?, IBAN, SWIFT) yourself")
    if a.kind == "dialog":
        a.actions = [_no_bank(x) for x in a.actions]
    return a


def _one_bank_handoff(actions):
    out, handed = [], False
    for a in actions:
        if a.kind == "handoff" and a.reason.startswith("type the bank details"):
            if handed:
                continue
            handed = True
        out.append(a)
    return out


def full_plan(case, pane=False):
    """{"config", "steps", "building"} for CT3.runner.start. `pane`: bank fields become one hand-off."""
    if pane:  # nor the client's codice fiscale or P.IVA: without them the plan hands that field to the person
        case = {k: v for k, v in case.items() if k not in ("sr_codice_fiscale", "sr_partita_iva")}
    steps = plan(case)
    if pane:
        steps = {k: _one_bank_handoff([_no_bank(a) for a in v]) for k, v in steps.items()}
    building = building_plan(case["edificio"], in_page=pane) if case.get("edificio") else None
    return {"config": CONFIG, "steps": {k: as_json(v) for k, v in steps.items()},
            "building": as_json(building) if building else None}


def _source(name):
    return (HERE / name).read_text(encoding="utf-8")


def bundle(source=_source):
    """One expression: installs inpage.js and runner.js, and keeps itself in localStorage for `loader`."""
    # Full-line comments are left out: they are in the files, and the bundle is pasted into the page once.
    strip = lambda f: "\n".join(l for l in source(f).splitlines()  # noqa: E731
                                 if not l.lstrip().startswith("//")).strip()
    inpage, runner = strip("inpage.js"), strip("runner.js")
    body = f"({inpage})();\n({runner})();"
    return body


def stored_text(source=_source):
    """What the page keeps in localStorage and the loader evaluates: the bundle as a function's source, called."""
    return f"(() => {{\n{bundle(source)}\n}})()"


def _sha256(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def earlier_text(sha256, last=30):
    """The stored text of an earlier commit with this sha256, or None."""
    git = lambda *a: subprocess.run(["git", "-C", str(HERE.parent), *a], capture_output=True, text=True)  # noqa: E731
    revs = git("log", f"-{last}", "--format=%H", "HEAD", "--", "tools/inpage.js", "tools/runner.js").stdout.split()
    for rev in revs:
        found = {f: git("show", f"{rev}:tools/{f}") for f in ("inpage.js", "runner.js")}
        if any(p.returncode for p in found.values()):
            continue  # runner.js is younger than inpage.js
        text = stored_text(lambda f: found[f].stdout)
        if _sha256(text) == sha256:
            return text
    return None


def patch_expression(old):
    """Turns the stored code `old` into this version in the page, line by line, and stores it only if its sha256 is this
    version's (live 2026-11-30: 3 kB instead of 35). Run `loader` after it."""
    a, b = old.split("\n"), stored_text().split("\n")
    ops = [[i1, i2 - i1, b[j1:j2]] for tag, i1, i2, j1, j2 in
           difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes() if tag != "equal"]
    return (f"(async () => {{ const a = (localStorage.getItem({json.dumps(STORE_KEY)}) || '').split('\\n'); for (const "
            f"[i, n, x] of {json.dumps(ops[::-1], ensure_ascii=False)}) a.splice(i, n, ...x); const t = a.join('\\n'); "
            f"const h = [...new Uint8Array(await crypto.subtle.digest('SHA-256', new TextEncoder().encode(t)))].map((b) => "
            f"b.toString(16).padStart(2, '0')).join(''); if (h !== '{bundle_sha256()}') return 'the patch does not fit: paste "
            f"the bundle'; localStorage.setItem({json.dumps(STORE_KEY)}, t); return 'stored: run the loader'; }})()")


def bundle_sha256():
    return _sha256(stored_text())


def store_expression():
    """The bundle, run once and kept in the page's localStorage (the Portaltermico's origin) for the loader. The code is
    pasted as plain lines (no escaping, readable): the page stores the function's own source, which is stored_text()."""
    return (f"(() => {{ const f = () => {{\n{bundle()}\n}}; try {{ localStorage.setItem({json.dumps(STORE_KEY)}, "
            f"'(' + f.toString() + ')()'); }} catch (_) {{}} f(); return Object.keys(window.CT3).length; }})()")


def loader():
    """Installs the stored bundle if its sha256 is this version's. Print it from the same version as the bundle: a loader
    printed before the bundle changed refuses it (seen 2026-11-29). Relies on PAGE_ALLOWS_LOCAL_STORAGE and
    PAGE_ALLOWS_EVAL; says so when the page refuses eval."""
    assert PAGE_ALLOWS_LOCAL_STORAGE and PAGE_ALLOWS_EVAL, "the loader needs both: paste the bundle instead"
    return (f"(async () => {{ const t = localStorage.getItem({json.dumps(STORE_KEY)}); if (!t) return 'no stored code: run "
            f"the bundle once'; const h = [...new Uint8Array(await crypto.subtle.digest('SHA-256', new TextEncoder()"
            f".encode(t)))].map((b) => b.toString(16).padStart(2, '0')).join(''); if (h !== '{bundle_sha256()}') return "
            f"'stored code is another version: patch it or run the bundle again; its sha256: ' + h; try {{ (0, eval)(t); }} catch (e) {{ return "
            f"'the page refused eval: paste the bundle instead (' + String(e).slice(0, 80) + ')'; }} return 'installed: ' + "
            f"Object.keys(window.CT3.runner).join(','); }})()")


def session_steps(description="DESCRIPTION"):
    """The order of a pane session as it worked on 2026-11-30: (who, what, expression or address). "agent" does it alone;
    "person" does it on screen; "ask" waits for the person's yes in chat before the next line."""
    d = json.dumps(description, ensure_ascii=False)
    size = f"{VIEWPORT['width']}x{VIEWPORT['height']}"
    shows = "; ".join(f"{k}: {v}" for k, v in SCREENSHOT_SHOWS.items())
    return [
        ("agent", "open the Area Clienti in the pane", AREA_CLIENTI),
        ("person", f"close the notice ({LOGIN_NOTICE_BUTTON}), sign in with SPID, say so; keep the pane visible", ""),
        ("agent", f"no screenshots but the small one before a real click: they bring into the chat what the page shows ({shows})", ""),
        ("agent", f"set the viewport to {size}, at the start of EVERY turn (a new tab: navigate first, then set it)", ""),
        ("agent", f"open the single sign-on address and wait {SSO_WAIT_S} s", SSO),
        ("agent", "open the Portaltermico", PORTALTERMICO),
        ("agent", "run `pane.py loader`; on another version, `pane.py patch SHA256` (or the bundle), then the loader", ""),
        ("agent", "open the buildings list, check the description is not there yet (a made-up building reused, portale.free_made_up_buildings: "
                  "there once, and the building steps are skipped up to its request, as on F)", f"[await CT3.openEdifici(), CT3.buildingCount({d})]"),
        ("agent", "a made-up building reused (`portale.made_up_description` gives its card text): check it takes a request (`portale.takes_new_request`: "
                  "reopen 0, a deleted draft stays listed), then back to the list", f"[await CT3.openRequests({d}), await CT3.openEdifici()]"),
        ("agent", "open the building form", "await CT3.newBuilding()"),
        ("ask", "saving the building, by buttons, BEFORE starting its run (a run started before the yes was refused by the permission check, 2026-12-02); "
                "then its confirm need is answered with", "CT3.runner.answer('si', ID)"),
        ("agent", "start the building run with `pane.py plan CASE building`", "CT3.runner.start('building', PLAN)"),
        ("agent", "poll; for a `type` need: aim, real keys, its key, answer", "await CT3.runner.next(38000)"),
        ("agent", "in one batch: aim (it stops the batch when not ready), keys, the need's key, answer with its id and next", "CT3.runner.aim({must: true})"),
        ("agent", "screenshot, then in one batch: aim (it stops the batch if the button moved: screenshot and aim again), ONE real click at the need's `at`, answer 'clicked'", "CT3.runner.aim({must: true})"),
        ("agent", "on the list, the card is there once; open its request", f"[CT3.buildingCount({d}), await CT3.newRequest({d})]"),
        ("ask", "creating the request, and the later saves up to the bank hand-off, by buttons, BEFORE starting the run, naming where it stops; "
                "then its confirm need is answered with", "CT3.runner.answer('si', ID)"),
        ("agent", "start the request run with `pane.py plan CASE request`", "CT3.runner.start('request', PLAN, {pauseAfterCreate: true})"),
        ("person", "the plan's hand-offs as they come: as Soggetto Delegato, the Soggetto Responsabile's codice fiscale (and Partita IVA) on "
                   "Identificazione Soggetto, typed in the Browser pane's own page, not in another window (D, 2026-12-05: the run asks again while the "
                   "field is empty). Never typed by the agent, even when asked: a government identifier (2026-12-02); then the hand-off's need",
         "CT3.runner.answer('', HANDOFF_ID)"),
        ("agent", "at the `created` pause, in this tab", "await CT3.rememberRequest()"),
        ("agent", f"in a second tab: navigate to the Portaltermico, set the viewport to {size} (at the pane's own width 'Edifici did not open'), the loader",
         f"await CT3.createdOn({d})"),
        ("agent", "`same` true: close the second tab and go on; false: stop", "CT3.runner.answer('', ID)"),
        ("agent", "after any full load: the loader, then", "CT3.runner.resume(PLAN)"),
        ("agent", "after a stop with the page not reloaded (a fixed plan, or the person did the step): only then, never start with reloaded", "CT3.runner.again(PLAN)"),
        ("person", "the bank details (IBAN estero?, IBAN, SWIFT), and anything else handed over", ""),
        ("agent", "a mapping draft gets no IBAN: at the bank hand-off stop the run. Each page's Incentivo is in the run's log (\"STEP | Incentivo | "
                  "reads …\"), read before its Avanti: going back reaches only a section's first page (2026-12-08)", "CT3.runner.stop()"),
    ]


_SHARED = 7  # session_steps' opening lines: the pane, the sign-in, the viewport, single sign-on, the Portaltermico, the loader
_NEEDS = ("poll;", "in one batch:", "screenshot, then", "after any full load", "after a stop")


def _need_lines():
    return [s for s in session_steps() if s[1].startswith(_NEEDS)]


def ripasso_steps(description="DRAFT"):
    """A planned `ripasso` (tools/piano.py) as (who, what, run): the draft on this building reopened, and the runner walks sections 1 and 2
    (and 3 up to the bank hand-off) with the pass's case. Its rows, boxes and once-only answers are the draft's own (the planner checks), so
    the runner only rewrites editable fields; each "Avanti" saves the step again."""
    d = json.dumps(description, ensure_ascii=False)
    first_label, first_steps = SECTION_BUTTONS[0]
    return [
        *session_steps(description)[:_SHARED],
        ("agent", "the draft is there: its card, and a request to reopen (`reopen` 1)", f"[await CT3.openEdifici(), CT3.buildingCount({d}), await CT3.openRequests({d})]"),
        ("ask", "re-saving this draft with the pass's values, by buttons, BEFORE starting: each 'Avanti' of sections 1, 2 and 3 up to the bank "
                "hand-off saves the draft again (nothing created, nothing deleted), naming the draft and the pass's case", ""),
        ("agent", "after each full load", _set_config()),
        ("agent", "reopen the draft on section 1 (a job: about 45 s on F, 2026-12-10), then poll CT3.finished('draft') in calls under 40 s "
                  "(a pane call times out at 45 s)", _reopen(description, first_label, first_steps[0])),
        ("agent", "start the pass with `pane.py plan CASE request` (a later pass on the same draft: `pane.py plan CASE request --onto EARLIER`, "
                  "only the steps that changed): the creation steps are done", f"CT3.runner.start('request', PLAN, {json.dumps({'done': list(REPLAYED_AFTER_CREATION)})})"),
        ("person", "a `rows` need: the rows are the draft's own (the planner kept them); the question lists the dialogs the case has on that page: "
                   "open each row against them, each under its own row (building 1: a wall's insulation had gone under the floor), then 'ok'; "
                   "the need's `rows` lists the table's visible rows, GEN codes masked (CT3.rowTexts), to read against the case; "
                   "never answered for the person", "CT3.runner.answer('ok', ID)"),
        *_need_lines(),
        ("person", "the hand-offs as in a new run: the Soggetto Responsabile's codice fiscale if asked, never typed by the agent", "CT3.runner.answer('', HANDOFF_ID)"),
        ("agent", "at the bank hand-off: stop. Each page's Incentivo is in the log, read before its Avanti", "CT3.runner.stop()"),
        ("agent", "another pass on this draft: its plan `--onto` the last one, then reopen the draft again from its card and start as above", ""),
        ("agent", "the pass ran: `piano.py ran DAY CASE` (it moves the case to the live ones, its _nota saying where and when), then "
                  "`conteggio.py --write` and `piano.py --write`", ""),
    ]


def giro_steps(description=None):
    """Planned `giro` runs (tools/piano.py) as (who, what, run): on the spare building, the creation page filled for each run's subject, each
    swept option picked and read back on Dettagli Soggetto, and the run ending before the "Avanti" that creates the request. Nothing is saved:
    Identificazione Soggetto's "Avanti" only checks the codice fiscale against the Area Clienti. The spare never takes a request."""
    d = json.dumps(description or made_up_description(KEEP_SPARE), ensure_ascii=False)
    return [
        *session_steps(description)[:_SHARED],
        ("agent", "the spare building has no request to reopen (`reopen` 0; it never takes one)", f"[await CT3.openEdifici(), CT3.buildingCount({d}), await CT3.openRequests({d})]"),
        ("agent", "nothing here is saved, so no yes is asked; if a page says otherwise (a request number, 'Riprendi Richiesta' on the spare), stop and say so", ""),
        ("agent", "for each `giro` case in order: back to the list, then the creation page", f"[await CT3.openEdifici(), await CT3.newRequest({d})]"),
        ("agent", "start it with `pane.py plan CASE request`", "CT3.runner.start('request', PLAN)"),
        ("person", "the Soggetto Responsabile's codice fiscale on Identificazione Soggetto, typed in the pane's page; never by the agent", "CT3.runner.answer('', HANDOFF_ID)"),
        *_need_lines(),
        ("agent", "the run stops on Dettagli Soggetto saying the sweep is done: every line 'swept: picked, read back' is a choice run; any other stop: "
                  "the case did not run. Leave the page without 'Avanti' (back to the list, the next line)", ""),
        ("agent", "after the last: the spare still has no request (`reopen` 0)", f"[await CT3.openEdifici(), await CT3.openRequests({d})]"),
        ("agent", "the runs that ended on the sweep: `piano.py ran DAY CASE ...`, then `conteggio.py --write` and `piano.py --write`", ""),
    ]


EDITS_PER_BATCH = 7  # a pane batch has a time budget: the eighth edit's click did not run (N, 2026-12-08)


def edit_cases(fixtures=None, description=None):
    """The planned `modifica` cases in order (tools/piano.py): (path, case)."""
    from piano import FIXTURES
    out = []
    for path in sorted((fixtures or FIXTURES).glob("*.json")):
        case = json.loads(path.read_text(encoding="utf-8"))
        if case.get("_piano", {}).get("tipo") == "modifica" and (description is None or case["edificio"]["descrizione"] == description):
            out.append((path, case))
    return out


def edits_expression(description, cases):
    """One expression that hands every edit's plan to CT3.runner.edits, the person's yes having been asked first (`modifica_steps`)."""
    plans = []
    for _, case in cases:
        case = prepared(case)
        if case_problems(case) or building_problems(case["edificio"]):
            raise ValueError(f"a planned edit has problems: {case_problems(case) + building_problems(case['edificio'])}")
        plans.append(as_json(edit_plan(case["edificio"])))
    data = {"config": CONFIG, "buildings": plans}
    return (f"await CT3.runner.edits({json.dumps(description, ensure_ascii=False)}, "
            f"{json.dumps(data, ensure_ascii=False, separators=(',', ':'))}, {{yes: true}})")


def modifica_steps(description="PROVA MAPPATURA N", creates=False):
    """The planned `modifica` runs (tools/piano.py) as (who, what, run): a made-up building with no request, its form opened again from
    "Azioni" > "Dettaglio Edificio" and saved with other answers, one edit after another (CT3.runner.edits). Never on a building that holds
    a request (its form is locked), nor on the spare G. When the plan's first `modifica` is the building's creation, that one goes first as
    in `session_steps`, up to its card on Edifici, then stop (no request); both yeses are asked together (N, 2026-12-08)."""
    d = json.dumps(description, ensure_ascii=False)
    batch = f"screenshot (small), `CT3.runner.aim({{must: true, at: [X, Y]}})` with the X, Y the batch clicks, ONE real click there, " \
            f"`await CT3.runner.editSaved()`; up to {EDITS_PER_BATCH} edits a batch. aim's `at` stops the batch when this edit's 'Avanti' " \
            "is not where the batch clicks; editSaved stops the chain on anything but 'building saved', the card there once and every " \
            "field 'filled, read back' or 'already holds the case value'"
    return [
        *session_steps(description)[:_SHARED],
        ("agent", "the building is there once and takes a new request (`portale.takes_new_request`: no request on it, so its form is editable)",
         f"[await CT3.openEdifici(), CT3.buildingCount({d}), await CT3.openRequests({d}), await CT3.openEdifici()]"),
        ("ask", "by buttons, BEFORE the first save, one question each: " + ("creating the building (the plan's first `modifica`, `pane.py session` "
                "up to its card on Edifici), and " if creates else "") + "the edits' saves: each 'Avanti' saves the building again; name how many", ""),
        ("agent", "every planned edit at once, from `pane.py modifiche`: it opens the first edit's form, fills it, answers its confirm with "
                  "the yes above and returns `{edit, at, filled}`", f"await CT3.runner.edits({d}, {{config, buildings}}, {{yes: true}})"),
        ("agent", "then in batches: " + batch, "CT3.runner.aim({must: true, at: [X, Y]})"),
        ("agent", "a `stop` from editSaved or edits: read it; a `type` or other need goes as in `session_steps`, then `editSaved()` after its click",
         "await CT3.runner.editSaved()"),
        ("agent", "after `{done}`: the card there once; `piano.py ran DAY CASE ...` for the edits that ran, then `conteggio.py --write` and "
                  "`piano.py --write`", f"CT3.buildingCount({d})"),
    ]


def forms_expression(draft, spare, forms_checked=()):
    """Reads every form that opens without saving and compares it with the mapped ones (portale.FORM_VERSIONS): start it, then poll
    CT3.job('forms'). `changed` should be empty; `stopped` says where it went no further (a changed
    form's "Avanti" is pressed only once the owner looked: `forms_checked`, as the run's formsChecked); `notRead` are the dialogs that need a step saved again."""
    first = [[label, steps[0]] for label, steps in SECTION_BUTTONS]
    args = {"draft": draft, "spare": spare, "sections": first, "known": {k: list(v) for k, v in FORM_VERSIONS.items()}, "formsChecked": list(forms_checked)}
    return f"CT3.start('forms', () => CT3.readForms({json.dumps(args, ensure_ascii=False)}))"


def _press_walk(steps, done):
    """A run that only presses "Avanti" on these steps (the engine's checks before each). `_set_config` first, once per page load: the
    config is 5 kB and would be pasted at each step."""
    plan_ = {s: [{"kind": "press", "label": "Avanti", "wait_s": 15}] for s in steps}
    return f"CT3.runner.start('request', {{config: CT3_CONFIG, steps: {json.dumps(plan_, ensure_ascii=False)}}}, {json.dumps({'done': done}, ensure_ascii=False)})"


def _set_config():
    return f"window.CT3_CONFIG = {json.dumps(CONFIG, ensure_ascii=False)}; 'set'"


def _reopen(draft, label, step):
    return (f"CT3.start('draft', async () => {{ await CT3.reopenDraft({json.dumps(draft, ensure_ascii=False)}, {{known: CT3_CONFIG.forms}}); "
            f"return CT3.openSection({json.dumps(label, ensure_ascii=False)}, {json.dumps(step)}); }})")


def _keep(step):
    return f"CT3.keepDialog({json.dumps(DIALOG_FORM_OF_STEP[step])}, {json.dumps(DIALOG_OPENS[step])})"


_MARKS = ("Every mark, against portale.FORM_VERSIONS; then JSON.stringify(CT3_FORMS) for conteggio.py import.", "Object.entries(CT3_FORMS).map(([k, v]) => [k, v.fp])")


def dialog_forms_steps(draft):
    """The two dialogs `forms` can't open without saving: (what, run) in order. Ask first: each "Avanti" saves the draft's own values again
    (the plan only presses it, fills nothing). Made-up drafts only, one with a water heater."""
    (one, in_one), (two, in_two) = [(label, list(steps)) for label, steps in SECTION_BUTTONS[:2]]
    in_two = ["Intervento Pompe di Calore", "Intervento PDC per ACS"]  # the draft's two pages (one with a water heater), whatever else the filler fills
    created = list(REPLAYED_AFTER_CREATION)
    return [
        ("Ask: three 'Avanti' in section 1 and one in section 2 save the draft's own values again.", ""),
        ("After each full load.", _set_config()),
        ("After `forms` (CT3_FORMS then holds the other seven).", _reopen(draft, one, in_one[0])),
        (f"Stops asking on {in_one[-1]} (unplanned): then CT3.runner.halt().", _press_walk(in_one[:-1], created)),
        ("", _keep(in_one[-1])),
        ("", _reopen(draft, two, in_two[0])),
        (f"Stops asking on {in_two[1]}: then CT3.runner.halt().", _press_walk(in_two[:1], created + in_one)),
        ("", _keep(in_two[1])),
        _MARKS,
    ]


def page_forms_steps(draft):
    """The dialogs of the five other heat generators: (what, run) in order, on a made-up draft with all five pages, saved up to the last (M).
    Ask first: each "Avanti" saves a page's own values again. Nothing is filled, the last page is not saved."""
    (_, in_one), (two, _) = SECTION_BUTTONS[:2]
    done, out = [*REPLAYED_AFTER_CREATION, *in_one], []
    out.append((f"Ask: {len(OTHER_HEAT_STEPS) - 1} 'Avanti' in section 2 save the draft's own values again.", ""))
    out.append(("After each full load.", _set_config()))
    out.append(("", "window.CT3_FORMS = {}; " + _reopen(draft, two, OTHER_HEAT_STEPS[0])))
    for i, step in enumerate(OTHER_HEAT_STEPS):
        out.append((step, f"await CT3.runner.halt(); await {_keep(step)}"))
        if step != OTHER_HEAT_STEPS[-1]:
            out.append((f"Poll CT3.runner.next(38000) until it asks on {OTHER_HEAT_STEPS[i + 1]}.", _press_walk([step], done + list(OTHER_HEAT_STEPS[:i]))))
    return [*out, _MARKS]


def mapping_steps(draft, step, opens, earlier=()):
    """Mapping one section-2 page as it was done on M (2026-11-30): (what, run). `earlier`: the draft's section-2 pages before it, in order (each
    "Avanti" saves them again). Made-up draft, the owner's yes first: trying answers writes on the page, and the last "Avanti" saves what it holds then."""
    if step not in SECTION_2_STEPS or any(e not in SECTION_2_STEPS for e in earlier):
        raise ValueError(f"not steps of section 2: {[x for x in (*earlier, step) if x not in SECTION_2_STEPS]}")
    before = [*REPLAYED_AFTER_CREATION, *SECTION_BUTTONS[0][1]]
    walk = [(f"{e}: its own values saved again; poll CT3.runner.next(38000) until it asks on the next page, then CT3.runner.halt().", _press_walk([e], before + list(earlier[:i])))
            for i, e in enumerate(earlier)]
    form = DIALOG_FORM_OF_STEP.get(step, "FORM")
    j = lambda x: json.dumps(x, ensure_ascii=False)  # noqa: E731
    return [
        ("A building: reuse one (portale.free_made_up_buildings) before asking to save another.", ""),
        ("Section 1, \"Scelta Interventi\": one box at a time, only MAY_TICK ones; what each adds.", "await CT3.adds(() => CT3.tick(BOX, true))"),
        ("After each full load.", _set_config()),
        ("The draft (a job: it takes over 35 s), then CT3.finished('draft').", _reopen(draft, SECTION_BUTTONS[1][0], (*earlier, step)[0])),
        *walk,
        ("The page: its fields (a component's own dropdowns come last, without a star), messages, each row's menu.",
         "[CT3.keepForms(), CT3.changedForms(CT3_CONFIG.forms), CT3.fieldStates(), CT3.messages(), CT3.rowMenus() ? await CT3.rowMenuItems(0) : []]"),
        ("Each dropdown of the page, one at a time (change ONE answer at a time: two together can't be told apart).", "CT3.start('t', () => CT3.tryAnswers(LABEL)); await CT3.finished('t')"),
        ("The dialog, left open; every old generator of another kind, since the old one decides warnings.", f"CT3.start('d', () => CT3.openDialog({j(form)}, {j(opens)})); await CT3.finished('d')"),
        ("Its dropdowns and numbers; its mark after each stays the same.", "CT3.start('t', () => CT3.tryAnswers(LABEL, {star: true, editable: true, inDialog: true})); await CT3.finished('t')"),
        ("Close it unsaved; save one only where the page needs a row (CT3.fillAll(ACTIONS, true), its own button in portale.DIALOG_SAVES, CT3.closeSuccess).", "await CT3.closeDialog()"),
        ("Work out the incentive first, then compare it with the page's.", "CT3.value('Incentivo')"),
        ("First put back every answer to keep: the last tried stay picked, and \"Avanti\" saves the hidden ones too. Better: a full load, and fill once.", ""),
        ("The page's values with CT3.fillAll, then its \"Avanti\"; on 'unplanned': CT3.runner.halt().", _press_walk([step], before + list(earlier))),
        ("Definitions to disk: the answer is over the limit and goes to a file; then conteggio.py import FILE.", "JSON.stringify(CT3_FORMS)"),
        ("After a full load, walk it again: the same marks, also from a saved row's \"Modifica\" (CT3.newRowMenu).", ""),
    ]


def onto_expression(new, old):
    """A later pass on the draft already in the page: only the steps whose actions differ from the earlier plan's, set onto
    window.PLAN (F's ESCO re-saves, 2026-12-10: 19 KB in full, one step changed). None when the config or the step list differs:
    then the whole plan goes in again."""
    if new["config"] != old["config"] or list(new["steps"]) != list(old["steps"]) or new.get("building") != old.get("building"):
        return None
    changed = {k: v for k, v in new["steps"].items() if v != old["steps"][k]}
    return (f"Object.assign(PLAN.steps, {json.dumps(changed, ensure_ascii=False, separators=(',', ':'))}); "
            f"'changed: ' + {json.dumps(', '.join(changed) or 'nothing', ensure_ascii=False)}")


def request_plan(case, part="request"):
    """The JSON plan `pane.py plan` prints, or the problems that stop it."""
    if "fonti" in case and (state := check(case)["stato"]) != "pronta":  # a client's case: only once it is ready
        return None, [f"The case is not ready ({state}): run tools/messaggi.py controllo first."]
    problems = case_problems(case) + (building_problems(case["edificio"]) if case.get("edificio") else [])
    if problems:
        return None, ["The case has problems; fix them first:\n- " + "\n- ".join(problems)]
    if part == "edit" and not case.get("edificio"):
        return None, ["The case has no edificio to edit."]
    full = full_plan(case, pane=True)
    return {"config": full["config"], "steps": full["steps"] if part == "request" else {},
            "building": full["building"] if part == "building" else as_json(edit_plan(case["edificio"])) if part == "edit" else None}, []


def main(argv):
    if len(argv) < 2 or argv[1] not in ("plan", "bundle", "loader", "patch", "session", "ripasso", "modifica", "giro", "modifiche", "sha", "forms", "dialogs", "pages", "mapping") or (argv[1] in ("plan", "patch") and len(argv) < 3) or (argv[1] == "forms" and len(argv) < 4) or (argv[1] in ("dialogs", "pages") and len(argv) < 3) or (argv[1] == "mapping" and len(argv) < 4):
        print(__doc__)
        return 2
    if argv[1] == "plan":
        args = argv[2:]
        onto = None
        if "--onto" in args:  # `plan CASE request --onto EARLIER`: only what changed since EARLIER's plan, already in the page
            i = args.index("--onto")
            if i + 1 >= len(args):
                print(__doc__)
                return 2
            onto, args = args[i + 1], args[:i] + args[i + 2:]
        part = args[1] if len(args) > 1 else "request"  # request | building | edit
        out, problems = request_plan(load_case(args[0]), part)
        if problems:
            print("\n".join(problems), file=sys.stderr)
            return 1
        if onto:
            old, problems = request_plan(load_case(onto), part)
            if problems:
                print(f"{onto}: " + "\n".join(problems), file=sys.stderr)
                return 1
            expr = onto_expression(out, old)
            if expr is None:
                print("The two plans differ in more than their steps' values: send the whole plan.", file=sys.stderr)
                return 1
            print(expr)
            return 0
        print(json.dumps(out, ensure_ascii=False, separators=(",", ":")))
    elif argv[1] == "forms":
        print(forms_expression(argv[2], argv[3], argv[4:]))
    elif argv[1] in ("dialogs", "pages", "mapping"):
        steps = mapping_steps(argv[2], argv[3], DIALOG_OPENS.get(argv[3], {"button": "BUTTON"}), argv[4:]) if argv[1] == "mapping" else \
            (dialog_forms_steps if argv[1] == "dialogs" else page_forms_steps)(argv[2])
        for i, (what, run) in enumerate(steps, 1):
            print(f"{i}. {what}" + (f"\n     {run}" if run else ""))
    elif argv[1] == "session":
        described = [made_up_description(a) if a in (*MADE_UP_BUILDINGS, *PLANNED_BUILDINGS) else a for a in argv[2:3]]  # `session H`: H's card
        for i, (who, what, run) in enumerate(session_steps(*described), 1):
            print(f"{i}. [{who}] {what}" + (f"\n     {run}" if run else ""))
    elif argv[1] in ("ripasso", "modifica"):
        described = made_up_description(argv[2]) if len(argv) > 2 and argv[2] in (*MADE_UP_BUILDINGS, *PLANNED_BUILDINGS) else (argv[2] if len(argv) > 2 else None)
        steps = (ripasso_steps if argv[1] == "ripasso" else modifica_steps)(*([described] if described else []))
        for i, (who, what, run) in enumerate(steps, 1):
            print(f"{i}. [{who}] {what}" + (f"\n     {run}" if run else ""))
    elif argv[1] == "giro":
        for i, (who, what, run) in enumerate(giro_steps(), 1):
            print(f"{i}. [{who}] {what}" + (f"\n     {run}" if run else ""))
    elif argv[1] == "modifiche":
        described = made_up_description(argv[2]) if len(argv) > 2 and argv[2] in (*MADE_UP_BUILDINGS, *PLANNED_BUILDINGS) else \
            (argv[2] if len(argv) > 2 else made_up_description(PLANNED_BUILDINGS[0]))
        cases = edit_cases(description=described)
        from piano import SWEEP_BUILDING, created
        if cases and described == made_up_description(SWEEP_BUILDING) and not created(SWEEP_BUILDING):
            print(f"{cases[0][0].name} creates the building: `pane.py session {SWEEP_BUILDING}` first, then `piano.py ran`", file=sys.stderr)
            cases = cases[1:]  # the creation goes through the building form's own run (session_steps), not an edit
        if not cases:
            print(f"No planned edit of {described} in tests/fixtures/piano/.", file=sys.stderr)
            return 1
        print("\n".join(path.name for path, _ in cases), file=sys.stderr)
        print(edits_expression(described, cases))
    elif argv[1] == "patch":
        old = earlier_text(argv[2])
        if old is None:
            print("No earlier version of this repo has that sha256: paste the bundle.", file=sys.stderr)
            return 1
        print(patch_expression(old))
    elif argv[1] == "bundle":
        print(store_expression())
    elif argv[1] == "loader":
        print(loader())
    else:
        print(bundle_sha256())
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
