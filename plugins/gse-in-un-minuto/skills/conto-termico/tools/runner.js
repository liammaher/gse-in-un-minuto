// The filler's run, inside the page: one engine for the Claude browser pane and for tools/compila.py (Playwright).
// Install tools/inpage.js first, then run this file's text as `(<text>)()`: it adds window.CT3.runner.
//
//   CT3.runner.start("request", plan)   plan from tools/pane.py (or compila.py): {config, steps, building}
//   CT3.runner.start("building", plan)  the "Nuovo Edificio" form from plan.building
//   await CT3.runner.next(38000)        waits until the run needs someone or stops (or the time is up); its status
//   CT3.runner.answer("si", need.id)    answers what it needs, and it goes on. A confirm, a created or a rows need takes only an
//                                       answer carrying its own id (an answer sent twice must not answer the next one)
//   CT3.runner.start(mode, plan, {done, reloaded: true, committed})   after a full page load, which drops this engine:
//                                       `done` from the last status; `committed` true once the person's "si" or the real
//                                       click for a create or save was given. It re-walks the section the page reopened
//                                       (values already there, saved dialogs skipped) and never repeats such a save.
//   CT3.runner.resume(plan)             the same after a reload, from what the engine itself keeps in this tab (mode, done,
//                                       committed: step names only, never a value). Refuses when the last run had ended.
//   CT3.runner.again(plan)              after a stop, the page NOT reloaded (a fixed plan, a step the person did): goes on from what
//                                       this tab kept, as a fresh run. Not `start(..., {reloaded: true})` without a reload: a page
//                                       with no total to read (solar) is then taken as still loading and stops (live, F, 2026-12-02).
//   start(..., {pauseAfterCreate: true})   stops once (`created`) right after creating the request, before any other save:
//                                       check that it is on the right building (the pages don't name it), then answer "".
//   start(..., {formsChecked: ["TYPE vN MARK"]})   fills a form that changed since it was mapped, named as the stop named it: only after
//                                       the owner looked at it
//   CT3.runner.aim({must: true})        just before real keys or a real click: refocuses the field, or reads the button's place
//                                       again; throws unless `ready` (without `must` it only says so)
//   CT3.runner.aim({must: true, at: [x, y]})   the same, and throws unless the button is at the x, y the batch clicks: a batch
//                                       of several runs writes its clicks before their needs exist (N, 2026-12-08)
//   await CT3.runner.edits(description, {config, buildings}, {yes: true})   planned edits of one building, one after another
//                                       (tools/pane.py modifiche): opens the building, fills the first, answers its confirm with
//                                       the yes the person gave for all of them, and returns {edit, at, filled} at its click
//   await CT3.runner.editSaved()        after that real click: checks the save and the card, then opens the next edit the same
//                                       way; {done} after the last, {stop, ...} on anything unexpected (the chain then ends)
//   await CT3.runner.halt()             stop(), then waits for the run to have ended: use it before any other helper
//   CT3.runner.status()                 {state: running | waiting | stopped, need, log (new lines), done, why}
//
// It pauses where the page needs a person or real input (`need`):
//   confirm    a save the person approves first ("si"): creating the request, saving the building
//   type       the field is focused and its text selected: type `text` with REAL keys, then press `key` (if any)
//   click      one REAL click on `label` at `at` (the pane's screenshot frame, 800 px for a 1280 px page) or `css`
//   created    the request was just created and nothing else saved yet (only with pauseAfterCreate)
//   rows       the page already has rows this run did not save: the person checks them against the case ("ok" goes on);
//              `rows` holds the table's visible rows, GEN codes masked (CT3.rowTexts)
//   handoff    the person does `reason` on screen (the SR's codice fiscale, the bank details in the pane)
//   unplanned  the page is on a step the plan doesn't cover: the person moves on
// A `giro` plan (tools/piano.py) ends on Dettagli Soggetto with an `end`: its stop says the sweep is done, and nothing was created.
// Log lines are "step | label | outcome" and never carry a value; the caller still passes them through redact. It
// never ticks a declaration, never presses a button the guard refuses, and stops on Dichiarazioni or before the DSAN.
() => {
  const C = window.CT3;
  if (C && C.runner && C.runner.active && C.runner.active()) throw new Error("a run is going: stop it before installing the code again");
  if (!C) throw new Error("install tools/inpage.js first");
  class Stop extends Error {}
  const R = { state: "idle", need: null, log: [], read: 0, done: [], why: "", resolve: null, reject: null, waiters: [], halted: false, busy: false, asked: 0, rows: [], mode: "" };
  // stop() also ends a run that is going: it unwinds at its next pause or action, before it presses anything else.
  const alive = () => { if (R.halted) throw new Stop("stopped"); };
  const sec = async (s) => { await C.wait(s * 1000); alive(); };
  // What a reload needs, kept in this tab only: the mode, the finished steps' names, whether a create or save was given.
  const RUN_KEY = "ct3-run";
  const keep = () => { try { sessionStorage.setItem(RUN_KEY, JSON.stringify({ mode: R.mode, done: R.done, committed: R.committed, created: R.created, checked: R.checked,
    pauseAfterCreate: R.pauseAfterCreate, rows: R.rows, formsChecked: R.formsChecked, finished: R.finished, unknown: R.committed && !R.created })); } catch (_) { /* no storage */ } };
  const saved = () => { try { return JSON.parse(sessionStorage.getItem(RUN_KEY)); } catch (_) { return null; } };
  const q = (s) => `'${s}'`;
  let cfg = {};
  const log = (step, label, outcome) => { R.log.push(C.scrub(`${step} | ${label} | ${outcome}`)); };
  const LOAD = Math.random().toString(36).slice(2, 8);  // each load of the engine: an old answer can't fit a new need
  const isYes = (v) => /^s[iì]$/i.test(String(v).trim());
  // A short mark of what a dialog was given, kept in this tab: tells this run's own rows from others. Not the values.
  const mark = (a) => { let h = 5381; for (const ch of JSON.stringify([a.label, a.method, a.value, a.actions])) h = (h * 33 + ch.charCodeAt(0)) >>> 0; return h.toString(36); };
  const wake = () => { const w = R.waiters; R.waiters = []; w.forEach((f) => f()); };
  const ask = (need) => new Promise((resolve, reject) => {
    R.need = { ...need, id: `${LOAD}-${++R.asked}` }; R.state = "waiting"; wake(); R.reject = reject;
    R.resolve = (v) => { R.need = null; R.resolve = null; R.reject = null; R.state = "running"; resolve(v == null ? "" : String(v)); };
  });

  // --- the page's steps, as tools/portale.py reads them ---------------------------------------------------------
  const STATES = ["Completed", "In Progress", "Untouched", "Incomplete"];
  const stepList = () => C.steps().map((s) => { const st = STATES.find((x) => s.endsWith(` ${x}`));
    return st ? { label: s.slice(0, -st.length - 1), state: st } : null; }).filter(Boolean);
  // portale.plain: lower case, letters and digits only, single spaces. The same characters in both.
  const plain = (s) => String(s || "").replace(/[\u00ad\u200b-\u200f\u2060\ufeff]/g, "").toLowerCase().replace(/[^a-z0-9àèéìòù]+/g, " ").trim();
  const errorStep = () => { const cur = C.currentStep(); return /^(attenzione|errore?)\b/i.test(cur) ? cur : null; };
  // portale.may_press, with the lists the plan carries (tests keep them equal).
  const mayPress = (button, steps) => {
    const key = plain(button);
    if (Object.hasOwn(cfg.neverPress, key)) return cfg.neverPress[key];
    if (new RegExp(cfg.neverStems).test(key)) return "sending, signing, deleting, accepting or generating is the person's";
    if (!key.split(" ").some((w) => cfg.forward.includes(w)) && !key.includes("passo successivo")) return null;
    if (!steps.length) return null;
    const labels = steps.map((s) => plain(s.label)), now = [...new Set(steps.filter((s) => s.state === "In Progress").map((s) => plain(s.label)))];
    if (now.length !== 1) return "no single current step";
    const here = now[0], stop = cfg.stopSteps.map(plain), person = cfg.personSteps.map(plain);
    const shown = Object.fromEntries(steps.map((s) => [plain(s.label), s.label]));
    const isStop = (l) => l !== undefined && (stop.includes(l) || new RegExp(cfg.stopStems).test(l));
    if (isStop(here)) return `already on ${shown[here]}: stop`;
    if (person.includes(here)) return `${shown[here]} is the person's to complete`;
    if (/^(attenzione|errore?)( |$)/.test(here)) return `${shown[here]} is an error step: the person reads it`;
    const i = labels.indexOf(here);
    if (isStop(labels[i + 1])) return `the next step is ${shown[labels[i + 1]]}`;
    return null;
  };
  // portale.section_button: the first section whose planned steps are not all done, if its button shows.
  const sectionButton = (done, visible, planned) => {
    for (const [label, steps] of cfg.sections) {
      const wanted = steps.filter((s) => planned.includes(s));
      if (wanted.length && !wanted.every((s) => done.includes(s))) return visible.includes(label) ? label : null;
    }
    return null;
  };
  const hook = () => window.CT3_CREATION_PAGE;  // tests: stands in for the address
  const onCreationPage = () => (hook() !== undefined ? !!hook() : location.pathname.includes(cfg.creationPath));
  // The request exists only on its own pages; any other address may still create one, so it asks (never the reverse).
  const onDraft = () => (hook() !== undefined ? !hook() : location.pathname.includes(cfg.draftPath));
  const savedPage = () => window.CT3_SAVED_PAGE === true || location.href.includes(cfg.savedTo);
  const visibleButtons = () => C.all().filter((e) => (e.tagName === "BUTTON" || e.getAttribute("role") === "button") && C.visible(e)).map(C.text);
  const msgs = (re) => JSON.stringify(C.messages(re).slice(0, 5));
  // "maggiore della": a page's own refusal with no "Attenzione" (relamping's area over the building's, D, 2026-12-05: Avanti stayed, nothing said).
  const SAVE_MSGS = /Errore|Attenzione|ATTENZIONE|obbligatori|requisiti|maggiore della|Disconnected/;

  // --- actions (caso_pdc.Action as JSON) -------------------------------------------------------------------------
  const typeReal = async (a, o, key) => {
    if (!C.field(a.label, o)) return false;
    if (a.madeUp) throw new Stop(`${q(a.label)}: the made-up number did not stay in the field`);  // it never leaves the page
    C.focusField(a.label, o);
    await ask({ kind: "type", label: a.label, text: String(a.value), key });
    await sec(1);
    return C.matches(a.label, a.value, o);
  };
  const place = async (step, a, o) => {
    if (!C.field(a.label, o)) return false;
    C.focusField(a.label, o);
    await ask({ kind: "type", label: a.label, text: String(a.value), key: null });
    await sec(cfg.lookupWait);
    // portale.pick_suggestion: an exact match, never the first entry.
    const exact = C.suggestions().filter((s) => s.trim().toLowerCase() === String(a.value).trim().toLowerCase());
    if (exact.length !== 1) throw new Stop(`${step}: ${a.label}: ${exact.length} exact matches for the case's value: pick by hand`);
    await C.pickSuggestion(exact[0]);
    await sec(1);
    return C.matches(a.label, a.value, o);
  };
  // "@made-up:N" (a mapping building's foglio or particella in a pane plan): N digits starting with 9, drawn here and
  // kept here, never logged or returned (edificio.MADE_UP_IN_PAGE).
  // A new building run draws new numbers; a restarted one keeps them.
  R.madeUp = {};
  const resolve = (v) => { const m = /^@made-up:(\d)$/.exec(String(v));
    if (!m) return v; const n = Number(m[1]);
    return (R.madeUp[v] = R.madeUp[v] || "9" + Array.from({ length: n - 1 }, () => Math.floor(Math.random() * 10)).join("")); };
  // A form that changed since it was mapped is not filled, and what is open is not saved: a new rule or label could put a value in the
  // wrong place. `formsChecked` in start: the ones the owner has looked at, exactly as the stop names them ("type version mark").
  // The form a step (or its dialog) is made of must be there too: one that comes late is waited for, one replaced by another stops.
  const checkForms = async (step, so, dialog = false) => {
    if (!cfg.forms || !cfg.formOf) throw new Stop(`${step}: the plan does not say which forms it knows: print it again (pane.py plan)`);
    const expected = (dialog ? cfg.dialogFormOf : cfg.formOf)[step];
    // A page with no form at all is fine only when made up (a file, or a .test address): the portal's pages always have one.
    const madeUp = location.protocol === "file:" || !location.hostname || /(^|\.)test$/.test(location.hostname);
    if (expected && (C.forms().length || !madeUp)) {
      const there = () => C.shownForms(dialog).some((f) => expected.includes(f.type));
      for (let i = 0; i < 12 && !there(); i++) await sec(1);
      if (!there()) throw new Stop(`${step}: the form ${expected.join(" or ")} did not show (slow, or another one now): ${so}`);
    }
    const changed = C.changedForms(cfg.forms).filter((f) => !R.formsChecked.includes(f));
    if (changed.length) throw new Stop(`${step}: the portal's form changed since it was mapped: ${changed.join(", ")}: ${so}`);
    for (const f of R.formsChecked.filter((x) => C.changedForms(cfg.forms).includes(x) && !R.formsSaid.includes(x))) { R.formsSaid.push(f); log(step, f, "changed, accepted by the owner"); }
  };
  const fill = async (step, a0, inDialog) => {
    const a = { ...a0, value: resolve(a0.value), madeUp: /^@made-up:/.test(String(a0.value)) };
    // `components`: the choices a page's own component dropdown may be given (portale.COMPONENT_LISTS): inpage.js picks only those.
    // `n`: the n-th field with this label (II.A asks "prodotto nell'Unione Europea?" once per kind, and its roof and floor share their expense labels).
    const o = { star: true, editable: true, inDialog, num: !!a0.num, n: a0.nth || 0, contains: !!a0.contains, components: cfg.components || [] }, ro = { ...o, editable: false };
    const p = C.probe(a.label, ro);
    if (!p.found) {
      if (a.optional) return log(step, a.label, "not shown, skipped");
      throw new Stop(`${step}: no field ${q(a.label)} on the page`);
    }
    // A sweep's pick (a `giro`) is read back once and not kept for the recheck: the case's own pick of the same question comes after it.
    if (C.matches(a.label, a.value, ro)) { if (!a0.sweep) R.filled.push([a, ro]); return log(step, a.label, a0.sweep ? "swept: already holds it" : "already holds the case value"); }
    // The page keeps the answers that came with an earlier choice when it is changed (the hybrids' system, M): another one already there is the person's.
    if (a0.once && p.filled) throw new Stop(`${step}: ${q(a.label)} already holds another answer, and changing it keeps the earlier one's answers saved: the person decides`);
    if (!p.editable && a.optional) return log(step, a.label, "locked, left as the page has it");
    if (!p.editable) throw new Stop(`${step}: ${q(a.label)} is locked with a different value (a saved step?)`);
    let ok;
    if (a.kind === "pick") { try { await C.pickOption(a.label, a.value, o); } catch (_) { /* read back below */ } ok = C.matches(a.label, a.value, o); }
    else if (a.kind === "date" && a.method === "calendar") { try { await C.pickDate(a.label, a.value, o); } catch (_) { /* read back below */ } ok = C.matches(a.label, a.value, o); }
    else if (a.kind === "keys" || a.kind === "date") ok = await typeReal(a, o, a.kind === "date" ? "Escape" : "Tab");
    else if (a.kind === "place") ok = await place(step, a, o);
    else {
      C.setValue(a.label, a.value, o); ok = C.matches(a.label, a.value, o);
      if (!ok) ok = await typeReal(a, o, "Tab");  // some fields drop a script value (SCRIPT_TYPING_FAILS)
    }
    await sec(1);
    // Fields can move when the page reflows: read back again after the pause.
    if (!(ok && C.matches(a.label, a.value, o))) throw new Stop(`${step}: ${q(a.label)} does not show the case value after filling: check it on screen`);
    if (a0.sweep) return log(step, a.label, "swept: picked, read back");
    R.filled.push([a, ro]);
    log(step, a.label, "filled, read back");
  };
  // Right before a save: every value of this step (or dialog) read once more. A later answer can make the page change an
  // earlier field after it was read back.
  const recheck = (step, from = 0) => {
    for (const [i, [a, o]] of R.filled.entries()) if (i >= from && C.matches(a.label, a.value, o) !== true) {
      // At a hand-off the person may have put a value right themselves: theirs stays. What is filled after it is checked as always.
      if (R.handed && i < R.handedAt) { log(step, a.label, "changed on screen during the hand-off, left as it is"); continue; }
      throw new Stop(`${step}: ${q(a.label)} changed after it was filled: check it on screen`);
    }
  };
  const tick = async (step, a) => {
    if (!cfg.mayTick.includes(a.label)) throw new Stop(`${step}: the box ${q(a.label)} is the person's`);
    const box = C.fields().find((f) => f.label === a.label && f.el.type === "checkbox");
    if (box && box.el.checked === a.value) return log(step, a.label, a.value ? "already ticked" : "already unticked");
    const st = await C.tick(a.label, a.value);
    if (st !== a.value) throw new Stop(`${step}: the box ${q(a.label)} did not change`);

    log(step, a.label, a.value ? "ticked" : "unticked");
  };
  const dialog = async (step, a) => {
    const no = mayPress(a.label, stepList()) || mayPress(a.save, []);
    if (no) throw new Stop(`${step}: not opening ${a.label}: ${no}`);
    const key = `${step}|${mark(a)}|${a.nth || 0}`;
    // Without a count on the page (section 1's envelope records), only this run's own saves are known: one saved before a reload is not added again.
    if (!(a.skip_if && a.skip_if.length) && R.rows.includes(key)) return log(step, a.label, "saved earlier in this run, dialog skipped");
    // A draft this run did not create (a reopened one): the rows of a dialog with no count on the page (chargers, PV modules and their
    // inverters, envelope records) were saved by an earlier run, and its button would add them again (E, pass 18, 2026-12-08: a second
    // charger, module and inverter). Rows on the page before this run saved any in the step: the person checks them, and the step's
    // dialogs are skipped.
    if (!(a.skip_if && a.skip_if.length) && !R.created && !R.rows.some((k) => k.startsWith(`${step}|`))) {
      if (R.rowsOk.includes(step)) return log(step, a.label, "rows already there, confirmed by the person, dialog skipped");
      let menus = C.rowMenus();
      for (let i = 0; i < 5 && !menus; i++) { await sec(1); menus = C.rowMenus(); }
      if (menus) {
        const want = (R.steps && R.steps[step] || []).filter((x) => x.kind === "dialog").map((x) => x.label);
        const ok = await ask({ kind: "rows", label: a.label, expected: want, rows: C.rowTexts(), question: `[${step}] the reopened draft already has rows on this page (${a.label}). Check them against the case, opening each row: the case has ${want.length} here (${want.join(", ")}), each under the row it belongs to (a wall's insulation under the wall, not the floor). Type 'ok' if they match (this run adds none here): ` });
        if (String(ok).trim().toLowerCase() !== "ok") throw new Stop(`${step}: the rows already on the page are not confirmed: correct or delete them, then run again`);
        R.rowsOk.push(step);
        return log(step, a.label, "rows already there, confirmed by the person, dialog skipped");
      }
    }
    if (a.skip_if && a.skip_if.length) {
      const saved = await alreadySaved(step, a);
      if (saved && R.rows.includes(key)) return log(step, a.label, "rows already saved, dialog skipped");
      if (saved) {
        // Rows this run did not save: the same kW says nothing about the brand, the year or the fuel behind them.
        if (!R.rowsOk.includes(step)) {
          const ok = await ask({ kind: "rows", label: a.label, rows: C.rowTexts(), question: `[${step}] the page already has rows this run did not save (${a.label}). Check them against the case, opening each row: the table doesn't show every field (a boiler's year, a heat pump's efficiency); type 'ok' if they match: ` });
          if (String(ok).trim().toLowerCase() !== "ok") throw new Stop(`${step}: the rows already on the page are not confirmed: correct or delete them, then run again`);
          R.rowsOk.push(step);
        }
        return log(step, a.label, "rows already there, confirmed by the person, dialog skipped");
      }
    }
    if (C.modalOpen()) throw new Stop(`${step}: a dialog is still open before ${q(a.label)}`);
    const from = R.filled.length;
    try {
      if (a.method === "button") { const b = C.pageButton(a.label); if (!b) throw new Error(`no button ${a.label}`); b.click(); }
      else if (a.method === "nth") await C.rowMenu(a.value, a.label);  // the n-th row menu of the page (a roof's, for its details)
      else if (a.method === "item") await C.rowWithItem(a.value, a.label);  // the k-th row whose menu offers it (the Titolo II tables)
      else await C.oldRowMenu(a.value, a.label);
    } catch (e) { throw new Stop(`${step}: ${q(a.label)} did not open: ${String(e.message || e).slice(0, 120)}`); }
    await sec(3);
    if (!C.modalOpen()) throw new Stop(`${step}: the dialog ${q(a.label)} did not open`);
    await checkForms(step, "this dialog is not saved, close it", true);
    for (const inner of a.actions || []) await act(step, inner, true);
    recheck(step, from);
    const b = C.dialogButton(a.save);
    if (!b) throw new Stop(`${step}: no dialog button ${a.save}`);
    await checkForms(step, "this dialog is not saved, close it", true);
    alive(); b.click(); await sec(a.wait_s);
    R.filled.length = from;  // the dialog's fields are gone with it
    await C.closeSuccess(); await sec(1);
    for (let i = 0; i < 12 && C.modalOpen() && !C.messages(/Errore|obbligatori/).length; i++) { await sec(1); await C.closeSuccess(); }  // a slow save
    if (C.modalOpen()) throw new Stop(`${step}: the dialog ${q(a.label)} did not save: ${msgs(/Errore|Attenzione|ATTENZIONE|obbligatori|requisiti/)}`);
    R.rows.push(key); keep();
    log(step, a.label, "dialog saved");
  };
  // Whether the page already holds what this dialog would save. A heat pump: whether ITS old generator has one. A total: waits
  // for it to settle; when it can't be read, the table's own rows decide, and with rows and no total it stops.
  const alreadySaved = async (step, a) => {
    if (a.method === "menu") {
      // The cells' text can come after the rows' menus: the rows count only when they agree with the page's own count (when it
      // is shown), twice in a row.
      let last = "", same = 0;
      for (let i = 0; i < 12; i++) {
        const per = C.heatPumpsPerOld(), n = per ? per.reduce((x, y) => x + y, 0) : 0;
        const counted = C.probe(a.skip_if[0], { star: true }).filled;
        const agrees = per && C.rowsShown() && counted
          ? C.atLeast(a.skip_if[0], n, { star: true }) === true && C.atLeast(a.skip_if[0], n + 1, { star: true }) === false : !!per && C.rowsShown();
        // Without a count on the page (the water heaters') the rows alone decide: four readings the same, not two.
        same = agrees && last === per.join() ? same + 1 : 0;
        if (agrees && per.length > a.value && same >= (counted ? 1 : 3)) return per[a.value] > 0;
        last = agrees ? per.join() : ""; await sec(1);
      }
      const left = C.heatPumpsPerOld();
      throw new Stop(left && left.length <= a.value ? `${step}: ${q(a.label)}: the page shows ${left.length} old generators, the case has more`
        : `${step}: the rows and their count don't agree, so it can't tell whether ${q(a.label)} was saved: check the rows`);
    }
    // The total says which of this step's dialogs are saved: at least this one's threshold, or exactly what the ones before
    // it make (0 for the first). Anything else is a row of another case, or a total still loading.
    const [field, min, before] = a.skip_if;
    const total = () => { const p = C.probe(field, { star: true });
      if (!p.found) return "hidden";
      if (!p.filled) return C.rowMenus() ? "loading" : Number(before) === 0 ? "open" : "loading";
      if (C.atLeast(field, min, { star: true })) return "saved";
      if (!C.matches(field, before, { star: true, num: true })) return "other";
      return Number(before) === 0 && C.rowMenus() ? "loading" : "open"; };
    let now = total();
    for (let i = 0; i < 8; i++) { if (now === "saved" || (now === "open" && i >= (R.reloaded ? 3 : 1))) break; await sec(1); now = total(); }
    if (now === "saved") return true;
    if (now === "open" || (now === "hidden" && !R.reloaded && !C.rowMenus())) return false;
    // No total on the page (the solar collectors', F) and rows this run saved none of: a draft reopened; the person checks them.
    if (now === "hidden" && C.rowMenus() && !R.rows.some((k) => k.startsWith(`${step}|`))) return true;
    throw new Stop(now === "other" ? `${step}: the rows already on the page are not confirmed: ${q(field)} is not what this case makes: correct or delete them, then run again`
      : `${step}: the page does not show ${q(field)} yet, so it can't tell whether ${q(a.label)} was saved: check the rows`);
  };
  const expect = async (step, a, inDialog = false) => {
    const look = () => C.matches(a.label, a.value, { star: true, num: true, inDialog });
    let ok = look();
    for (let i = 0; i < 8 && ok !== true && inDialog; i++) { await sec(1); ok = look(); }  // a dialog's own values can come late
    // In a dialog it is the old generator it opened from: not seen, or another one, and nothing is saved.
    if (inDialog && ok !== true) throw new Stop(`${step}: the dialog is not open on the case's old generator (${q(a.label)}): not saved, close it`);
    if (ok === null) return log(step, a.label, "not shown, not checked");
    if (!ok) throw new Stop(`${step}: the page computed ${q(a.label)} differently from the case: check the rows and costs`);
    log(step, a.label, "computed as expected");
  };
  const filled = (step, a) => {
    const p = C.probe(a.label, { star: true });
    if (!p.found) return log(step, a.label, "not shown, not checked");
    if (!p.filled) throw new Stop(`${step}: the page did not fill ${q(a.label)}: pick the comune again from the suggestions`);
    log(step, a.label, "filled by the page");
  };
  const rows = (step, a) => {
    const linked = C.heatPumpRowsLinked();
    if (linked === null) return log(step, a.label, "table not shown, not checked");
    if (!linked.every(Boolean)) throw new Stop(`${step}: ${a.reason}`);
    const per = C.heatPumpsPerOld();
    if (per.some((n) => n > 1) || (a.value != null && linked.length !== Number(a.value)))
      throw new Stop(`${step}: ${a.reason} (${linked.length} new rows; per old generator: ${per.join(", ")})`);
    log(step, a.label, `${linked.length} new rows, each after its old generator`);
  };
  const check = (step, a) => {
    const shape = C.dataShape(a.label);
    if (shape !== null && String(shape) !== String(a.value)) throw new Stop(`${step}: ${a.reason}`);
    log(step, a.label, shape !== null ? "checked" : "not in the page data, not checked");
  };
  const press = async (step, a, handed = false) => {
    // The person can have moved on by themselves at a hand-off (the bank details, then their own "Avanti").
    for (let i = 0; i < 10 && handed && !C.currentStep(); i++) await sec(1);  // a page in between
    if (handed && !a.creates && C.currentStep() && C.currentStep() !== step) return log(step, a.label, "the person moved on");
    const guard = () => {
      const here = C.currentStep();
      if (here !== step) throw new Stop(`${step}: not pressing ${a.label}: the page is on ${q(here || "no single step")}`);
      const why = mayPress(a.label, stepList());
      if (why) throw new Stop(`${step}: not pressing ${a.label}: ${why}`);
    };
    guard();
    await checkForms(step, "this step is not saved");
    recheck(step);
    // The request is created only from the creation page (CREATION_PATH); on a reopened draft the same step sits on
    // `accesso-diretto`, locked, and its Avanti creates nothing: no question then.
    const creating = a.creates && !onDraft();
    if (creating) {
      const yes = await ask({ kind: "confirm", label: a.label, creates: true, question: "This 'Avanti' creates the request on GSE for this building. Type 'si' to go on: " });
      if (!isYes(yes)) throw new Stop(`${step}: the person did not confirm creating the request; nothing was saved`);
      guard(); await checkForms(step, "the request is not created"); recheck(step);  // the page may have changed while the question was open
      R.committed = true; keep();  // from here a reload can't tell whether GSE created it
    }
    // The page's own incentive, read before leaving it: going back to read it later reaches only a section's first page (live 2026-12-08).
    if (!creating) for (const [label, v] of C.incentives()) log(step, label, `reads ${v || "nothing"}`);
    for (let attempt = 0; attempt < 2; attempt++) {
      if (attempt) { await checkForms(step, "this step is not saved"); recheck(step); }  // the page drew itself again after the error
      guard();
      const b = C.pageButton(a.label);
      if (!b) throw new Stop(`${step}: no page button ${a.label}`);
      b.click(); await sec(a.wait_s);
      const failed = C.messages(new RegExp(cfg.transientError)).length > 0;
      // The server's error does not say whether it saved: a creation is never pressed again by itself.
      if (failed && creating) throw new Stop(`${step}: the portal answered with an error while creating the request: look at Visualizza Richieste before creating it again`);
      const back = C.buttons(cfg.transientRetry)[0];
      if (attempt === 0 && failed && back && C.currentStep() === step) { back.click(); await sec(2); continue; }
      break;
    }
    // A slow page: wait a little more before saying that it did not move (a creation is not pressed again).
    // Only the request's own page, showing another step, proves a creation: the address can change before the view does.
    const moved = () => (creating ? onDraft() && !!C.currentStep() && C.currentStep() !== step : C.currentStep() !== step);
    let waited = 0;
    for (; waited < (creating ? 30 : 5) && !moved() && !errorStep() && !C.messages(SAVE_MSGS).length; waited++) await sec(1);
    if (waited) await sec(3);  // the new page's buttons come after its step
    const err = errorStep();
    if (err) throw new Stop(`${step}: the portal went to ${err}: ${msgs()}`);
    if (!moved())
      throw new Stop(`${step}: 'Avanti' did not move on${creating ? " (it may have created the request: look at Visualizza Richieste)" : ""}: ${msgs(SAVE_MSGS)}`
        + (C.notices && C.notices().length ? `; the page says: ${JSON.stringify(C.notices().slice(0, 5))}` : ""));
    if (creating) { R.created = true; keep(); }
    log(step, a.label, "pressed, next step");
    if (creating && R.pauseAfterCreate) await ask({ kind: "created", label: a.label, question: "The request is created. Check that it is on the right building (Visualizza Richieste on its card), then press Enter: " });
    if (creating) { R.checked = true; keep(); }
  };
  // Whether the person's own part of a step is already on the page (re-saves of E and D, 2026-12-08): `ticked` boxes shown, every one
  // ticked (the charger's declarations: exactly three); or `count` answers under `label` all reading `answer` (the lamps' unlabelled
  // "*" dropdowns). Read only: a box is never ticked, an answer never picked here.
  const handedDone = (d) => {
    if (d.ticked) { const boxes = C.all().filter((e) => e.tagName === "INPUT" && e.type === "checkbox" && C.visible(e) && !C.insideModal(e));
      return boxes.length === d.ticked && boxes.every((b) => b.checked); }
    if (d.answer) { for (let n = 0; n < (d.count || 1); n++) { try { if (!C.matches(d.label, d.answer, { star: true, n })) return false; } catch (_) { return false; } } return true; }
    return false;
  };
  const handoff = async (step, a) => {
    const p = C.probe(a.label, { star: true });
    if (!p.found && a.optional) return log(step, a.label, "not shown, nothing to hand over");
    if (p.found && !p.editable && p.filled) return log(step, a.label, "locked and filled, nothing to hand over");
    if (a.done_if && handedDone(a.done_if)) return log(step, a.label, "already done by the person on this draft, nothing to hand over");
    log(step, a.label, "handed to the person");
    R.handed = true; R.handedAt = R.filled.length;
    await ask({ kind: "handoff", label: a.label, reason: a.reason, question: `[${step}] ${a.reason}. Press Enter when done: ` });
    // A field of its own still empty: asked again, never pressed past (D, 2026-12-05: the SR's codice fiscale typed in another window, then
    // "Avanti" refused). Whether it is filled, never what it holds; only while the page is still on this step (the person may have moved on).
    for (let again = 0; p.found && p.editable && C.currentStep() === step && !C.probe(a.label, { star: true }).filled; again++) {
      if (again === 2) throw new Stop(`${step}: ${q(a.label)} is still empty after the hand-off: the person types it in this page, then run again`);
      log(step, a.label, "still empty, handed again");
      await ask({ kind: "handoff", label: a.label, reason: a.reason, question: `[${step}] ${q(a.label)} is still empty on this page (typed in another window?). ${a.reason}. Press Enter when done: ` });
    }
  };
  const act = async (step, a, inDialog = false) => {
    alive();
    switch (a.kind) {
      case "wait": await sec(a.wait_s); return log(step, a.label, "waited");
      case "handoff": return handoff(step, a);
      case "tick": return tick(step, a);
      case "dialog": return dialog(step, a);
      case "check": return check(step, a);
      case "expect": return expect(step, a, inDialog);
      case "filled": return filled(step, a);
      case "rows": return rows(step, a);
      case "press": return press(step, a, R.handed);
      // A `giro` ends here, before the "Avanti" that would create the request: nothing pressed, nothing saved.
      case "end": recheck(step); log(step, a.label, "not pressed: the sweep ends here"); throw new Stop(`${step}: ${a.reason}`);
      default: return fill(step, a, inDialog);
    }
  };
  const asStop = (e) => (e instanceof Stop ? e.message : `unexpected: ${String(e && e.message || e).slice(0, 200)}`);

  // --- the runs ---------------------------------------------------------------------------------------------------
  const sectionsLeft = (planned) => cfg.sections.some(([, st]) => { const w = st.filter((s) => planned.includes(s)); return w.length && !w.every((s) => R.done.includes(s)); });
  const request = async (plan, maxTurns = 40) => {
    const steps = plan.steps || {}, planned = Object.keys(steps);
    R.steps = steps;  // (not kept: the rows question reads what the case expects on a page)
    let unknown = 0;
    for (let turn = 0; turn < maxTurns; turn++) {
      const here = C.currentStep();
      if (here === cfg.stopAt || cfg.personSteps.includes(here) || cfg.stopSteps.includes(here))
        return `stopped on ${here}: the person takes over (declarations, DSAN, signing and sending are theirs)`;
      if (errorStep()) return `stopped on an error step: ${msgs()}`;
      if (cfg.replayed.includes(here) && R.done.includes(here) && !onDraft())
        return "stopped: the creation page is showing, and this run had already passed it: look at Visualizza Richieste, then start again without those steps";
      if (cfg.replayed.includes(here) && R.done.includes(here)) {
        // After creation the page shows the creation steps again, locked: walk through them.
        R.filled = []; R.handed = false;
        try { await press(here, { kind: "press", label: "Avanti", wait_s: cfg.pageWait }); } catch (e) { return `stopped: ${asStop(e)}`; }
        continue;
      }
      if (cfg.sectionMenus.includes(here)) {
        let shown = visibleButtons(), label = sectionButton(R.done, shown, planned);
        for (let i = 0; i < cfg.pageWait && !label; i++) {  // the menu's buttons can come late
          if (!sectionsLeft(planned)) break;
          try { await sec(1); } catch (e) { return `stopped: ${asStop(e)}`; }
          shown = visibleButtons(); label = sectionButton(R.done, shown, planned);
        }
        if (!label) {  // its button is on a later menu: go through the section before it (its steps are saved, and walked again)
          const left = cfg.sections.findIndex(([, st]) => { const w = st.filter((s) => planned.includes(s)); return w.length && !w.every((s) => R.done.includes(s)); });
          const before = cfg.sections.slice(0, Math.max(left, 0)).map(([l]) => l).filter((l) => shown.includes(l)).pop();
          if (before && (R.opens[before] || 0) < 2) label = before;
        }
        if (label && !mayPress(label, stepList())) {
          try { await checkForms(here, "the section is not opened"); } catch (e) { return `stopped: ${asStop(e)}`; }
          // It opens at the section's first step: its finished steps are walked again (their values are there).
          const inIt = cfg.sections.find(([l]) => l === label)[1];
          R.done = R.done.filter((s) => !inIt.includes(s)); keep();
          R.opens[label] = (R.opens[label] || 0) + 1;
          C.buttons(label)[0].click(); await sec(cfg.pageWait + 2); log(here, label, "section opened"); unknown = 0; continue;
        }
      }
      if (steps[here] && !R.done.includes(here)) {
        unknown = 0;
        R.filled = []; R.handed = false;
        try { await checkForms(here, "nothing filled here"); for (const a of steps[here]) await act(here, a); } catch (e) { return `stopped: ${asStop(e)}`; }
        R.done.push(here); keep();
        continue;
      }
      // A step not in the plan (an info step, a menu with no planned section): the person moves on.
      unknown += 1;
      if (unknown > 2) return `stopped: still on ${q(here)}, which the plan does not cover`;
      await ask({ kind: "unplanned", step: here, question: `The page is on ${q(here || "a page without steps")}, not in the plan: open the next step or section yourself, then press Enter: ` });
    }
    return "stopped: too many turns";
  };
  const building = async (plan) => {
    const step = cfg.buildingStep;
    R.filled = [];
    if (!C.probe(cfg.buildingAnchor, { star: true }).found) return `stopped: not on the building form (no ${q(cfg.buildingAnchor)}): press 'Nuovo Edificio' first`;
    try { await checkForms(step, "nothing filled here"); for (const a of plan.building || []) await act(step, a); } catch (e) { return `stopped: ${asStop(e)}`; }
    const why = mayPress("Avanti", []);
    if (why) return `stopped: not pressing Avanti: ${why}`;
    const yes = await ask({ kind: "confirm", label: "Avanti", question: "This 'Avanti' saves the building on GSE. Type 'si' to go on: " });
    if (!isYes(yes)) return "stopped: the building form is filled, not saved";
    try { await checkForms(step, "the building is not saved"); recheck(step); } catch (e) { return `stopped: ${asStop(e)}`; }
    {
      const b = C.pageButton("Avanti");
      if (!b) return "stopped: no 'Avanti' on the building form";
      b.scrollIntoView({ block: "center" }); await sec(0.8);
      // A script click saved nothing here (REAL_CLICK_ONLY): one real click, from the pane or Playwright.
      const r = b.getBoundingClientRect();
      R.committed = true; keep();
      await ask({ kind: "click", label: "Avanti", at: C.frame(b), css: [Math.round(r.left + r.width / 2), Math.round(r.top + r.height / 2)], viewportOk: C.viewportOk() });
      await sec(cfg.saveWait);
    }
    // Never a second click by itself: an error does not say whether GSE saved. Only "back on Edifici" (live, buildings I and J)
    // means saved; "Attenzione" can be the duplicate-cadastre step or a failed save.
    const BUILDING_MSGS = /Errore|Attenzione|ATTENZIONE|obbligatori|Scegliere|Disconnected/;
    const formOpen = () => C.probe(cfg.buildingAnchor, { star: true }).found;
    for (let i = 0; i < 30 && !savedPage() && !errorStep() && !C.messages(BUILDING_MSGS).length; i++) await sec(1);
    if (savedPage() && !formOpen()) { R.committed = false; log(step, "Avanti", "pressed, building saved (back on Edifici)"); return "building saved"; }
    const check = "it may or may not be saved: check Edifici before filling it again";
    // The form looks for the same comune, foglio and particella before it saves (its definition, and live on K: nothing was saved).
    // Another sub of the same building raises it too: the person decides whether to go on.
    if (errorStep() && C.messages(/già stato inserito/).length) { R.committed = false;
      return "stopped: the portal already has a building with this comune, foglio and particella: nothing saved, the person decides on screen"; }
    if (errorStep()) return `stopped: the portal went to ${errorStep()} after 'Avanti': ${check}: ${msgs()}`;
    if (formOpen()) { if (C.messages(/obbligatori|Scegliere/).length) R.committed = false;  // the form refused it itself
      return `stopped: the building form is still showing after 'Avanti'${R.committed ? `: ${check}` : ""}: ${msgs(BUILDING_MSGS)}`; }
    return `stopped: the page left the building form but is not back on Edifici: ${check}: ${msgs(BUILDING_MSGS)}`;
  };

  // After a full page load: wait for the page (its totals come late, and the dialogs' skip reads them), refuse to repeat a
  // create or save whose outcome is unknown, and forget the steps of the section the page reopened. Returns a stop or "".
  const afterReload = async (mode, committed) => {
    if (mode === "building" && committed) return "stopped: the page reloaded after the 'Avanti' that saves the building: check Edifici before filling it again";
    const ready = () => (mode === "building" ? C.probe(cfg.buildingAnchor, { star: true }).found : !!C.currentStep());
    for (let i = 0; i < 30 && !ready(); i++) await sec(1);
    if (!ready()) return "stopped: the page reloaded and does not show the form: sign in again if it asks, reopen the draft, then run again";
    await sec(cfg.pageWait);
    if (mode === "building") return "";
    // Reloaded after the "si" and back on the request's own pages: it was created (and its building is still to check).
    if (committed && !R.created && onDraft()) { R.created = true; keep(); }
    if (onCreationPage()) {
      if (committed || R.created) return "stopped: the page reloaded after the 'Avanti' that creates the request: look at Visualizza Richieste before creating it again";
      R.done = R.done.filter((s) => !cfg.replayed.includes(s));
    }
    const section = cfg.sections.find(([, steps]) => steps.includes(C.currentStep()));
    if (section) R.done = R.done.filter((s) => !section[1].includes(s));
    return "";
  };

  const start = (mode, plan, { done = [], reloaded = false, committed = false, pauseAfterCreate = false, created = false, checked = false, rows = [], outcomeChecked = false, formsChecked = [] } = {}) => {
    if (R.state === "running" || R.state === "waiting") throw new Error("a run is going: answer or stop it first");
    if (R.busy) throw new Error("the stopped run is still ending: try again in a moment");
    const before = saved();
    if (before && before.unknown && before.mode === mode && !reloaded && !outcomeChecked)
      throw new Error("the last run ended without knowing whether GSE saved: check Edifici or Visualizza Richieste first, then start with {outcomeChecked: true}");
    cfg = plan.config;
    if (mode === "building" && !done.length) R.madeUp = {};
    Object.assign(R, { state: "running", need: null, log: [], read: 0, done: [...done], why: "", resolve: null, reject: null, reloaded,
      mode, committed, created, checked, rows: [...rows], rowsOk: [], opens: {}, filled: [], handed: false, pauseAfterCreate, finished: false, halted: false, busy: true, formsChecked: [...formsChecked], formsSaid: [] });
    window.CT3_HALTED = false;
    keep();
    const look = async () => { if (reloaded && R.created && pauseAfterCreate && !R.checked) {  // reloaded while that question was open
      await ask({ kind: "created", label: "Avanti", question: "The request is created. Check that it is on the right building (Visualizza Richieste on its card), then press Enter: " });
      R.checked = true; keep(); } return ""; };
    const go = async () => (reloaded && await afterReload(mode, committed)) || (await look()) || (mode === "building" ? building(plan) : request(plan));
    const end = (why) => { R.busy = false; window.CT3_HALTED = false; if (R.halted) return; R.why = C.scrub(why); R.state = "stopped"; R.finished = true; keep(); wake(); };
    go().then(end, (e) => end(`stopped: ${asStop(e)}`));
    return mode;
  };
  // After a full page load (the loader run first): goes on from what this tab kept.
  const resume = (plan) => {
    const s = saved();
    if (!s) throw new Error("no run kept in this tab: use start");
    if (s.finished) throw new Error("the last run had ended: use start");
    return start(s.mode, plan, { done: s.done, reloaded: true, committed: s.committed, created: s.created, checked: s.checked,
      pauseAfterCreate: s.pauseAfterCreate, rows: s.rows, formsChecked: s.formsChecked || [] });
  };
  // After a stop, on the same page (no reload): the kept run goes on, its saves remembered.
  const again = (plan) => {
    const s = saved();
    if (!s) throw new Error("no run kept in this tab: use start");
    return start(s.mode, plan, { done: s.done, committed: s.committed, created: s.created, checked: s.checked, rows: s.rows, formsChecked: s.formsChecked || [] });
  };
  const status = () => {
    const fresh = R.log.slice(R.read); R.read = R.log.length;
    // `hidden`: the pane is hidden (or the window in the background), so the page's timers crawl and the run slows to a
    // step a minute: the driver asks the person to show it.
    return { state: R.state, need: R.need, log: fresh, done: [...R.done], why: R.why, created: !!R.created, hidden: document.hidden };
  };
  // Waits until the run needs someone or stops, at most `ms`; long waits suit the pane's 45 s tool limit.
  // A call that times out takes its waiter back: left behind, it read the next lines of the log for nobody (live,
  // building I's pane run, 2026-11-29 night: a whole step's lines went missing from the next call).
  // At most 38 s: the tool's 45 s limit, with the call's own way there and back (live 2026-12-08, a hidden pane: two calls of 40 s timed out).
  const next = (ms = 38000) => new Promise((resolve) => {
    ms = Math.min(ms, 38000);
    if (R.state !== "running") return resolve(status());
    const w = () => { clearTimeout(t); resolve(status()); };
    const t = setTimeout(() => { R.waiters = R.waiters.filter((x) => x !== w); resolve(status()); }, ms);
    R.waiters.push(w);
  });
  const answer = (v, id) => {
    if (!R.resolve) throw new Error("the run is not waiting");
    if (id !== undefined ? id !== R.need.id : ["confirm", "created", "rows"].includes(R.need.kind)) throw new Error(`that answer is not for this ${R.need.kind} need (id ${R.need.id})`);
    R.resolve(v); return R.state;
  };
  // Stops a waiting run where it is (the person said no, or will finish by hand).
  // A run still working ends at its next pause or action (before it, stop() left it going and only said "stopped").
  const stop = (why = "stopped by the person") => {
    if (R.state !== "running" && R.state !== "waiting") return R.why;  // nothing to stop, and the kept run stays as it is
    const reject = R.reject;
    window.CT3_HALTED = R.busy;
    R.halted = true; R.why = why; R.state = "stopped"; R.need = null; R.resolve = null; R.reject = null; R.finished = true; keep(); wake();
    if (reject) reject(new Stop(why));
    return R.why;
  };
  // stop(), and wait until the run has unwound: before that the page's helpers end in "stopped" (CT3.wait), a plain pause doesn't.
  const halt = async (why) => { const said = stop(why);
    for (let i = 0; i < 200 && R.busy; i++) await new Promise((r) => setTimeout(r, 100));
    if (R.busy) throw new Error("the run has not ended yet");
    return said; };
  // Right before the real keys or the real click a `type` or `click` need asks for: focuses the field again, or reads the
  // button's place again (both can have moved since the need was raised: the pane hidden, resized, reflowed). `ready` false:
  // don't type or click. The agent calls it in the same batch, just before.
  // `must`: throws instead, so that a batch of the pane stops before its keys or its click (live, K).
  const aim = ({ must = false, at = null } = {}) => {
    const was = R.need && R.need.kind === "click" ? R.need.at : null, a = aimed();
    if (must && !a.ready) throw new Error(`not ready: ${JSON.stringify(a)}`);
    // A batch that chains runs clicks where an earlier run's button was: this one must be at that very place.
    if (must && at && (!a.at || Math.abs(a.at[0] - at[0]) > 2 || Math.abs(a.at[1] - at[1]) > 2)) throw new Error(`not at ${JSON.stringify(at)}: take a screenshot and aim again: ${JSON.stringify(a)}`);
    // The batch clicks where the last answer said: a button that moved since is aimed at again, after a new screenshot.
    if (must && was && a.at && (Math.abs(a.at[0] - was[0]) > 2 || Math.abs(a.at[1] - was[1]) > 2)) throw new Error(`the button moved: take a screenshot and aim again: ${JSON.stringify(a)}`);
    return a;
  };
  const aimed = () => {
    const n = R.need;
    if (!n || !["type", "click"].includes(n.kind)) return { ready: false, why: "the run is not waiting for keys or a click" };
    const viewportOk = C.viewportOk(), hidden = document.hidden;
    if (n.kind === "type") return { ready: viewportOk && C.focusField(n.label, { star: true, editable: true, inDialog: C.modalOpen() }), viewportOk, hidden };
    const b = C.pageButton(n.label);
    if (!b) return { ready: false, why: `no button ${n.label}`, viewportOk, hidden };
    b.scrollIntoView({ block: "center" });
    const r = b.getBoundingClientRect(), x = Math.round(r.left + r.width / 2), y = Math.round(r.top + r.height / 2);
    const inside = x > 0 && y > 0 && x < innerWidth && y < innerHeight;
    // What the click would really hit: a banner or a dialog can cover the button.
    let hit = inside ? document.elementFromPoint(x, y) : null;
    while (hit && hit.shadowRoot) { const deeper = hit.shadowRoot.elementFromPoint(x, y); if (!deeper || deeper === hit) break; hit = deeper; }
    let onIt = false; for (let e = hit; e; e = e.parentNode || e.host) if (e === b) { onIt = true; break; }
    n.at = C.frame(b); n.css = [x, y];
    return { ready: viewportOk && inside && onIt, covered: inside && !onIt, at: n.at, css: n.css, viewportOk, hidden };
  };
  // Planned edits of one made-up building, one after another (N, 2026-12-08: 34 saves of its form, one real click each). The person's
  // yes covers them all and is asked before (pane.py modifica); each save is still one real click by the agent, and the chain stops on
  // anything but a clean save: the form reopened editable, every field filled and read back or already right, back on Edifici, the
  // card there once.
  const E = { description: "", config: null, buildings: [], i: 0, ran: [] };
  const CLEAN = /already holds the case value|filled, read back/;
  const openEdit = async () => {
    if (E.i >= E.buildings.length) { const ran = E.ran; E.buildings = []; return { done: ran.length, ran }; }
    const o = await C.openBuilding(E.description);
    if (!o.editable) { E.buildings = []; return { stop: `edit ${E.i}: the building's form is locked (a request on it?)` }; }
    start("building", { config: E.config, steps: {}, building: E.buildings[E.i] });
    const c = await next(38000);
    const odd = c.log.filter((l) => !CLEAN.test(l));
    if (!c.need || c.need.kind !== "confirm" || odd.length) { E.buildings = []; return { stop: `edit ${E.i}: not at its save`, status: c, odd }; }
    answer("si", c.need.id);
    const k = await next(38000);
    if (!k.need || k.need.kind !== "click") { E.buildings = []; return { stop: `edit ${E.i}: no click after the yes`, status: k }; }
    return { edit: E.i, at: k.need.at, filled: c.log.filter((l) => /filled, read back/.test(l)).map((l) => l.split(" | ")[1]) };
  };
  const edits = async (description, { config, buildings }, { yes = false } = {}) => {
    if (yes !== true) throw new Error("ask the person for the edits' saves first, then pass {yes: true}");
    if (active()) throw new Error("a run is going: stop it first");
    if (!Array.isArray(buildings) || !buildings.length) throw new Error("no edits");
    Object.assign(E, { description, config, buildings, i: 0, ran: [] });
    if (!location.pathname.replace(/\/$/, "").endsWith("/dettaglio-edifici") || C.buildingCount(description) !== 1) await C.openEdifici();
    if (C.buildingCount(description) !== 1) { E.buildings = []; return { stop: `${C.buildingCount(description)} cards say ${description}` }; }
    return openEdit();
  };
  const editSaved = async () => {
    if (!E.buildings.length) throw new Error("no edits going: CT3.runner.edits first");
    if (!R.need || R.need.kind !== "click") { E.buildings = []; return { stop: `edit ${E.i}: not waiting for its click`, status: status() }; }
    answer("clicked", R.need.id);
    const s = await next(38000);
    if (s.state !== "stopped" || s.why !== "building saved") { E.buildings = []; return { stop: `edit ${E.i}: not saved`, status: s }; }
    const n = C.buildingCount(E.description);
    if (n !== 1) { E.buildings = []; return { stop: `after edit ${E.i}: ${n} cards say ${E.description}` }; }
    E.ran.push(E.i); E.i += 1;
    return openEdit();
  };
  const waiting = () => R.state === "waiting";  // unlike status(), leaves the log for next()
  const needId = () => (R.need ? R.need.id : null);
  const active = () => R.state === "running" || R.state === "waiting" || R.busy;
  C.runner = { start, active, needId, resume, again, saved, status, next, answer, aim, stop, halt, waiting, edits, editSaved, fullLog: () => [...R.log] };
  return Object.keys(C.runner);
}
