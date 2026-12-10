// Helpers for acting on a Portaltermico page (Salesforce OmniStudio), as they worked by hand on 2026-11-29.
// Playwright: page.evaluate(<this file>) installs window.CT3 and returns the names of its helpers.
// In a browser pane: run the file's text once per page load. The helpers survive the OmniScript's own step changes
// and the site's menu links (one Salesforce page), but not a full navigation (location.href, a typed address): install
// them again after one.
//
// They never return a field's value unless asked for that field by label (`value`), and the caller decides what may be
// read: the guard in tools/portale.py (may_fill, may_tick, may_press) still runs before every action.
() => {
  // A second copy under a run that is going would leave that run out of stop()'s reach (2026-11-30, review).
  if (window.CT3 && window.CT3.runner && window.CT3.runner.active && window.CT3.runner.active())
    throw new Error("a run is going: stop it before installing the code again");
  // After CT3.runner.stop() every wait ends in an error until the run has unwound, so that a helper in the middle of several
  // clicks (a calendar, a dropdown) makes no more of them.
  const wait = async (ms) => { await new Promise((r) => setTimeout(r, ms * (window.CT3_WAIT_SCALE || 1))); if (window.CT3_HALTED) throw new Error("stopped"); };
  // Every element, through shadow roots (Lightning components keep their inputs in them).
  const all = (root = document, out = []) => {
    for (const el of root.querySelectorAll("*")) { out.push(el); if (el.shadowRoot) all(el.shadowRoot, out); }
    return out;
  };
  // Earlier steps stay in the DOM, hidden: act only on elements with a size.
  const visible = (el) => { const r = el.getBoundingClientRect(); return r.width > 0 && r.height > 0 && getComputedStyle(el).visibility !== "hidden"; };
  const text = (el) => (el.textContent || "").replace(/\s+/g, " ").trim();
  // The portal's components refuse getElementById ("Disallowed method … on ShadowRoot", live, M): querySelector works.
  const byId = (el, id) => (id ? el.getRootNode().querySelector(`[id="${CSS.escape(id)}"]`) : null);
  const labelOf = (el) => {
    const by = (el.getAttribute("aria-labelledby") || "").split(/\s+/).filter(Boolean)
      .map((id) => { const e = byId(el, id); return e ? text(e) : ""; }).join(" ").trim();
    return by || el.getAttribute("aria-label") || [...(el.labels || [])].map(text).join(" ").trim() || el.getAttribute("placeholder") || "";
  };
  const fields = () => all().filter((e) => ["INPUT", "TEXTAREA", "SELECT"].includes(e.tagName)
      && !["hidden", "submit", "button"].includes((e.type || "").toLowerCase()))
    .filter((e) => visible(e) || (["checkbox", "radio"].includes(e.type)  // a 1-pixel or clipped box: its label or parent shows
      && ([...(e.labels || [])].some(visible) || (e.parentElement && visible(e.parentElement)))))
    .map((e) => ({ el: e, label: labelOf(e) }));
  // Match the label EXACTLY by default ("*Nome", "Sub"): a substring match picked "Dichiarare il numero dei Sub presenti"
  // for "Sub", and the contact step has two "*Nome". Pass {contains: true} for long labels, n for the n-th match.
  // Inside the open dialog, across shadow roots (Element.closest stops at a shadow root).
  const insideModal = (el) => { for (let n = el; n; n = n.parentNode || n.host) { if (n.classList && n.classList.contains("slds-modal")) return true; } return false; };
  const modalOpen = () => all().some((e) => e.classList && e.classList.contains("slds-modal") && visible(e));
  // Options for a filler: `star` tries "*label" (a required field) before "label"; `editable` skips read-only copies (the
  // contact step has a locked "Nome" and a required "*Nome"); `inDialog` prefers the open dialog's fields (some dialogs
  // render outside the modal element: then the whole page is searched).
  const field = (label, { contains = false, n = 0, star = false, editable = false, inDialog = false } = {}) => {
    // A field's label, never the field itself (live 2026-12-08: value(field) failed deep inside on "toLowerCase").
    if (typeof label !== "string") throw new Error(`a field is found by its label (a string), not by ${typeof label}`);
    for (const name of star && !label.startsWith("*") ? [`*${label}`, label] : [label]) {
      const open = fields();
      const exact = contains || open.some((f) => f.label === name);  // else the same words in another case ("SWIFT Code", "Swift Code")
      let hits = open.filter((f) => (contains ? f.label.toLowerCase().includes(name.toLowerCase())
          : exact ? f.label === name : f.label.toLowerCase() === name.toLowerCase())
        && !f.el.disabled && !(editable && ((f.el.readOnly && f.el.getAttribute("role") !== "combobox") || f.el.getAttribute("aria-readonly") === "true"
          || f.el.getAttribute("aria-disabled") === "true")));
      if (inDialog && modalOpen()) { const inside = hits.filter((f) => insideModal(f.el)); if (inside.length) hits = inside; }
      if (hits[n]) return hits[n].el;
    }
    return null;
  };
  // Whether a field shows the expected value, compared in the page (only true/false leaves it). Text compares as text, outer
  // spaces and case aside: a CAP "00044", a phone or a model "35.10" is not a number. With `num` (the plan marks the number
  // fields) "10.000,00", "10.000" and "10000" are the same number: a dot before three digits is the portal's thousands mark.
  const asNumber = (s) => { const t = String(s).replace(/\s|€/g, ""); if (!/^-?[\d.,]+$/.test(t)) return null;
    const v = t.includes(",") ? t.replace(/\./g, "").replace(",", ".") : /^-?\d{1,3}(\.\d{3})+$/.test(t) ? t.replace(/\./g, "") : t;
    const x = Number(v); return v !== "" && Number.isFinite(x) ? x : null; };
  const same = (shown, expected, num = false) => {
    if (num) { const a = asNumber(shown), b = asNumber(expected); return a !== null && b !== null && Math.abs(a - b) < 0.005; }
    const t = (s) => String(s).replace(/\s+/g, " ").trim().toLowerCase();
    return t(shown) === t(expected); };
  // A component's own dropdown (below) when no field has the label: compared by the choice it shows.
  const matches = (label, expected, opts) => { const el = field(label, opts); if (el) return same(el.value, expected, !!(opts && opts.num));
    const own = ownList(label, opts); return own ? same(listValue(own), expected) : null; };
  // Whether a number the page computes (a count, a total power) is at least `min`: true/false, null when not shown. A
  // dialog is skipped when the page already shows what it would once that dialog is saved (caso_pdc Action.skip_if).
  // An empty field says nothing either (null): its total may still be loading.
  const atLeast = (label, min, opts) => { const el = field(label, opts); if (!el || !String(el.value).trim()) return null;
    const a = asNumber(el.value), b = asNumber(min); return a !== null && b !== null ? a >= b - 0.005 : null; };
  // Focus a field and select its text, by script, so that real keystrokes (the browser pane's `type`, Playwright's
  // keyboard) land in it without a click by position. Used for the building's description, place names and date on
  // building I (2026-11-29, browser pane): every one took the typed text. Returns whether it has the focus.
  const focusField = (label, opts) => { const el = need(label, opts); el.scrollIntoView({ block: "center" }); el.focus();
    if (el.select) el.select(); return el.getRootNode().activeElement === el || document.activeElement === el; };
  // A table cell's text, also when it sits in a shadow root (the heat-pump table's cells do: leaf text read empty).
  const cellText = (e) => `${e.shadowRoot ? e.shadowRoot.textContent : ""}${e.textContent || ""}`.replace(/\s+/g, " ").trim();
  // The text under `column` on each row that has a "Mostra azioni" menu, in page order (the smallest element in the cell).
  const rowCells = (column) => {
    const header = all().find((e) => visible(e) && e.children.length === 0 && text(e) === column);
    if (!header) return null;
    const h = header.getBoundingClientRect();
    const menus = all().filter((e) => (e.tagName === "BUTTON" || e.getAttribute("role") === "button") && visible(e)
      && /Mostra azioni/i.test(`${text(e)} ${e.getAttribute("title") || ""} ${e.getAttribute("aria-label") || ""}`));
    return menus.map((b) => { const r = b.getBoundingClientRect(), y = r.top + r.height / 2;
      const hits = all().filter((e) => { if (!visible(e) || e === header || e === b || b.contains(e) || e.contains(b)) return false;
        const c = e.getBoundingClientRect(); return c.top < y && c.bottom > y && c.left >= h.left - 4 && c.right <= h.right + 40 && cellText(e); })
        .sort((a, c) => { const ra = a.getBoundingClientRect(), rc = c.getBoundingClientRect(); return ra.width * ra.height - rc.width * rc.height; });
      return hits.length ? cellText(hits[0]) : ""; });
  };
  // For each new heat pump's row (a filled "Generatore Pre-Intervento"): whether it names the old row above it (the nearest
  // earlier row with that cell empty). Live, each saved heat pump's row went right under its old generator (building I).
  // Only true/false leaves the page; null when the table is not shown.
  const heatPumpRowsLinked = (numberColumn = "Numero Generatore", preColumn = "Generatore Pre-Intervento") => {
    const nums = rowCells(numberColumn), pres = rowCells(preColumn);
    if (!nums || !pres) return null;
    return pres.map((p, i) => { if (!p) return null; let j = i - 1; while (j >= 0 && pres[j]) j--; return j >= 0 && p === nums[j]; })
      .filter((x) => x !== null);
  };
  // How many new rows each old generator has, in the page's order (an old row has an empty "Generatore Pre-Intervento"); null
  // when the table is not shown. Two equal heat pumps on one generator pass every total: only this tells (2026-11-30, review).
  const heatPumpsPerOld = (preColumn = "Generatore Pre-Intervento") => {
    const pres = rowCells(preColumn);
    if (!pres) return null;
    return pres.reduce((out, p) => { if (!p) out.push(0); else if (out.length) out[out.length - 1] += 1; return out; }, []);
  };
  // Whether every row of the table shows its number: before that the other cells say nothing either.
  const rowsShown = (numberColumn = "Numero Generatore") => { const n = rowCells(numberColumn); return !!n && n.length > 0 && n.every(Boolean); };
  // The visible table rows' text, GEN codes masked (as portale.redact): what a `rows` question asks the person to check, read
  // without a screenshot (F's ESCO re-saves, 2026-12-10, read them with a helper typed in the chat).
  const rowTexts = () => all().filter((e) => e.tagName === "TR" && visible(e) && /Mostra azioni/i.test(cellText(e)))
    .map((e) => [...e.children].map(cellText).filter((t) => t && !/^Mostra azioni$/i.test(t)).join(" ")
      .replace(/GEN[\s\u00a0]*[-–‑][\s\u00a0]*\d{3,}/gi, "GEN-…"));
  const rowMenus = () => all().filter((e) => (e.tagName === "BUTTON" || e.getAttribute("role") === "button") && visible(e)
    && /Mostra azioni/i.test(`${text(e)} ${e.getAttribute("title") || ""} ${e.getAttribute("aria-label") || ""}`)).length;
  // What a filler needs to know about a field without its value. A dropdown is a read-only input with role="combobox", so
  // `editable` is true for it even on a replayed, locked step (Tipo Operatore after "Riprendi Richiesta", building I): the
  // filler compares the value first (`matches`) and only then looks at `editable`.
  const probe = (label, opts) => { const el = field(label, opts);
    if (!el) { const own = ownList(label, opts); return own ? { found: true, editable: !own.disabled, filled: !!listValue(own), type: "list" } : { found: false }; }
    return { found: true, editable: !(el.readOnly && el.getAttribute("role") !== "combobox"), filled: !!el.value, type: el.type }; };
  const need = (label, opts) => { const el = field(label, opts); if (!el) throw new Error(`no visible field ${label}`); return el; };
  // Centre of an element in the screenshot frame (800 px wide for a 1280 px page): x 0,625. Read it right before a
  // real click: a reflow moved fields twice.
  const frame = (el, scale = 0.625) => { const r = el.getBoundingClientRect(); return [Math.round((r.left + r.width / 2) * scale), Math.round((r.top + r.height / 2) * scale)]; };
  // Text and number fields: native setter, then input, change, blur. NOT for dates, place names, "Descrizione edificio",
  // "Codice Destinatario" or Cumulabilità (tools/portale.py SCRIPT_TYPING_FAILS).
  const setValue = (label, value, opts) => {
    const el = need(label, opts);
    const proto = el.tagName === "TEXTAREA" ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
    Object.getOwnPropertyDescriptor(proto, "value").set.call(el, value);
    for (const t of ["input", "change", "blur"]) el.dispatchEvent(new Event(t, { bubbles: true, composed: true }));
    return el.value;
  };
  const value = (label, opts) => need(label, opts).value;
  // Every "Incentivo…" field the page shows, in its order, as [label, value]: the portal's own figure, to compare with the estimate. The PV page
  // shows three "Incentivo" (live, E, 2026-12-08: the capped one, likely the PV's own and the storage's), so the order is kept.
  const incentives = () => fields().filter((f) => /^\*?Incentivo\b/i.test(f.label) && visible(f.el)).map((f) => [f.label, f.el.value]);
  const openOptions = () => all().filter((o) => o.getAttribute("role") === "option" && visible(o));
  const fire = (el) => { for (const t of ["pointerdown", "mousedown", "pointerup", "mouseup", "click"]) el.dispatchEvent(new MouseEvent(t, { bubbles: true, composed: true })); };
  // A custom component's own dropdown is a <button role="combobox"> (the hybrids page: the system installed, the specific uses, M,
  // 2026-11-30): not an input, so `field` never finds it, and its label has no star. Its options' text sits in shadow roots and a plain
  // click picks one. `fieldStates`, `adds` and `tryAnswers` take it, and `listOptions`/`pickList` by hand. When no field has the label,
  // `probe`, `matches`, `options` and `pickOption` take it too, so the engine fills, rechecks and reads it back as any dropdown; a pick
  // only of a choice the forms' definitions or portale.COMPONENT_LISTS hold (`opts.components`, or CT3_CONFIG's), never one from the account.
  const BLANK = /^--\s?(Clear|Nessun valore|Nessuno)\s?--$/;
  // The button's own text is its value: never part of its label, wherever the label comes from.
  const listLabel = (el) => {
    const by = (el.getAttribute("aria-labelledby") || "").split(/\s+/).filter(Boolean)
      .map((id) => { const e = byId(el, id); return e && !e.contains(el) && !el.contains(e) ? text(e) : ""; }).join(" ").trim();
    const around = (label) => { const copy = label.cloneNode(true); copy.querySelectorAll("button, input, select").forEach((x) => x.remove()); return text(copy); };
    const full = by || el.getAttribute("aria-label") || [...(el.labels || [])].map(around).join(" ").trim(), shown = cellText(el);
    const bare = full.replace(/\s*[-–,:]?\s*Current Selection:?.*$/i, "").trim();
    return shown && !BLANK.test(shown) && bare !== shown && bare.endsWith(shown) ? bare.slice(0, -shown.length).replace(/[\s:,–-]+$/, "") : bare; };
  const lists = () => all().filter((e) => e.tagName === "BUTTON" && e.getAttribute("role") === "combobox" && visible(e))
    .map((el) => ({ el, label: listLabel(el) }));
  const listValue = (el) => { const shown = cellText(el); return !shown || BLANK.test(shown) ? "" : shown; };
  // The one visible component dropdown with this label, for the engine (inside the open dialog first, as `field`); null when there is
  // none, and an error when two could be meant (the engine never guesses which). A page's own field of that name, locked or not, comes first.
  const ownList = (label, { inDialog = false } = {}) => { const name = label.replace(/^\*/, "");
    if (fields().some((f) => f.label.replace(/^\*/, "") === name)) return null;
    let hits = lists().filter((x) => x.label.replace(/^\*/, "") === name);
    if (inDialog && modalOpen()) { const inside = hits.filter((x) => insideModal(x.el)); if (inside.length) hits = inside; }
    if (hits.length > 1) throw new Error(`${hits.length} component dropdowns ${label}`);
    return hits.length ? hits[0].el : null; };
  // With `inDialog` (the engine's), the open dialog's own first, as `ownList`: what is read and what is picked are the same one.
  const list = (label, { inDialog = false } = {}) => { const name = label.replace(/^\*/, "");
    let hits = lists().filter((x) => x.label.replace(/^\*/, "") === name);
    if (inDialog && modalOpen()) { const inside = hits.filter((x) => insideModal(x.el)); if (inside.length) hits = inside; }
    if (hits.length !== 1) throw new Error(`${hits.length} component dropdowns ${label}`);
    if (hits[0].el.disabled) throw new Error(`${label} is locked`);
    return hits[0].el; };
  // Its own options only: another dropdown left open has the same SI and NO. The box it names, or a component that holds it alone.
  const listBox = (el) => { const root = el.getRootNode(), box = byId(el, el.getAttribute("aria-controls"));
    if (!box && (root === document || all(root).filter((e) => e.getAttribute("role") === "combobox").length > 1)) throw new Error("a component dropdown with no box of its own");
    return all(box || root).filter((o) => o.getAttribute("role") === "option" && visible(o)); };
  const openList = async (label, opts) => { const el = list(label, opts); el.scrollIntoView({ block: "center" });
    if (listBox(el).length) { el.click(); await wait(500); }  // left open: the next click would close it
    el.click(); await wait(900);
    if (!listBox(el).length) throw new Error(`${label} did not open`);
    return el; };
  const closeList = async (el) => { if (listBox(el).length) { el.click(); await wait(500); } };
  const listOptions = async (label, opts) => { const el = await openList(label, opts), found = listBox(el).map(cellText); await closeList(el); return ownChoices(found); };
  const pickList = async (label, choice, opts) => {
    const el = await openList(label, opts), opt = listBox(el).find((o) => cellText(o) === choice);
    if (!opt) { await closeList(el); throw new Error(`no option ${choice} for ${label}`); }
    opt.click(); await wait(1500);
    if (cellText(list(label, opts)) !== choice) throw new Error(`${label} does not show ${choice} after the pick`);
    return choice;
  };
  // Dropdown: click the input, wait, then pointer and mouse events on the visible option (a plain option.click()
  // emptied the field). If the option is not there, the previous dropdown was still open and this click closed it:
  // try once more.
  // A component's own dropdown (no field with the label): only a choice the forms or COMPONENT_LISTS hold, then pickList.
  const pickOption = async (label, choice, opts) => {
    if (!field(label, opts) && ownList(label, opts)) {
      if (!knownChoices(opts).has(choice)) throw new Error(`${choice} is not a choice of the forms or of portale.COMPONENT_LISTS: not picked`);
      return pickList(label, choice, opts);
    }
    for (let attempt = 0; attempt < 2; attempt++) {
      const el = need(label, opts); el.scrollIntoView({ block: "center" }); el.click(); await wait(600);
      const opt = openOptions().find((o) => text(o) === choice);
      if (opt) { fire(opt); await wait(900); return need(label, opts).value; }
      await wait(500);
    }
    throw new Error(`no option ${choice} for ${label}`);
  };
  // Place names (Regione, Provincia, Comune on the building form): after REAL typing a list of role="option" suggestions
  // shows; a script pick of the exact one (PICK_OPTION_EVENTS) set it on building H. `suggestions` returns the visible
  // texts (place names, nothing personal), `pickSuggestion` fires the events on the one whose text is `choice`.
  const suggestions = () => openOptions().map(text);
  const pickSuggestion = async (choice) => {
    const opt = openOptions().find((o) => text(o) === choice);
    if (!opt) throw new Error(`no suggestion ${choice}`);
    fire(opt); await wait(900); return true;
  };
  // Only choices the forms' own definitions hold (and blanks): three lists come from the account (PEC, e-invoicing codes) and can name
  // someone. The others are counted, never given.
  const knownChoices = (opts) => new Set([...formDefs().flatMap((d) => formElements(d).flatMap((e) => e.o)), ...((window.CT3_CONFIG || {}).components || []),
    ...((opts && opts.components) || [])]);
  const ownChoices = (found) => {
    // (and the components' questions seen on screen, portale.COMPONENT_LISTS, from pane.py's config.)
    const known = knownChoices();
    if (!known.size && (location.protocol === "about:" || location.protocol === "file:" || /(^|\.)test$/.test(location.hostname))) return found;  // a made-up page
    const own = found.map((c) => (c.trim() ? c : "--Clear--")).filter((c) => BLANK.test(c) || known.has(c)), other = found.length - own.length;
    return other ? [...own, `${other} not in the form`] : own;
  };
  // The choices of a dropdown (blank entry included); a second click closes it (Escape did not).
  const options = async (label, opts) => {
    if (!field(label, opts) && ownList(label, opts)) return listOptions(label, opts);
    const el = need(label, opts); el.scrollIntoView({ block: "center" }); el.click(); await wait(600);
    const found = openOptions().map(text); el.click(); await wait(300); return ownChoices(found);
  };
  // Checkbox: the input is a 1-pixel box; click its label. An intervention box sometimes changed only after a click
  // elsewhere first.
  const tick = async (label, want = true) => {
    for (let i = 0; i < 3; i++) {
      const f = fields().find((x) => x.label === label && x.el.type === "checkbox");
      if (!f) throw new Error(`no checkbox ${label}`);
      if (f.el.checked === want) return want;
      ((f.el.labels && f.el.labels[0]) || f.el.parentElement).click(); await wait(1200);
      if (fields().find((x) => x.label === label).el.checked !== want) { document.body.click(); await wait(500); }
    }
    return fields().find((x) => x.label === label).el.checked;
  };
  const MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
    "November", "December"];
  // Date: open the calendar, set its year list, step months with its buttons, then events on the day cell. On
  // intervention pages a typed date followed by Escape came back EMPTY, and two typed dates ran into one field when
  // the first calendar covered the second; clicking a day by screen position missed by one column. This held for every
  // date tried, past and future.
  const pickDate = async (label, ddmmyyyy, opts) => {
    const [d, m, y] = ddmmyyyy.split("-").map(Number);
    const el = need(label, opts); el.scrollIntoView({ block: "center" });
    // Re-read the calendar after every change: it can be drawn anew.
    const calendar = () => all().find((e) => e.matches && e.matches(".slds-datepicker") && visible(e));
    for (let k = 0; k < 2 && !calendar(); k++) {  // a click can close a calendar left open: click again
      el.click(); el.focus(); await wait(700);
    }
    if (!calendar()) throw new Error(`no calendar for ${label}`);
    const year = calendar().querySelector("select");
    if (year && year.value !== String(y)) {
      Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, "value").set.call(year, String(y));
      year.dispatchEvent(new Event("change", { bubbles: true, composed: true })); await wait(400);
    }
    for (let k = 0; k < 24; k++) {
      const picker = calendar();
      const shown = MONTHS.findIndex((mm) => text(picker).includes(mm));
      if (shown === m - 1) break;
      const dir = shown < m - 1 ? "Next Month" : "Previous Month";
      const b = [...picker.querySelectorAll("button")].find((x) => ((x.getAttribute("title") || "") + text(x)).includes(dir));
      if (!b) throw new Error("no month button"); b.click(); await wait(300);
    }
    const cell = [...calendar().querySelectorAll("td")].find((td) => !td.classList.contains("slds-day_adjacent-month") && text(td) === String(d));
    if (!cell) throw new Error(`no day ${d}`);
    fire(cell.querySelector("span") || cell); await wait(700);
    document.body.click(); await wait(300);
    return need(label, opts).value;
  };
  // A dropdown that shows an answer yet stays invalid ("Il campo è obbligatorio") after a reopen or a failed save: its
  // c-combobox kept a custom error that re-picking did not clear (2026-11-29, "IBAN estero?" on the diagnosi draft). Clear
  // the error on the component and its input, only when the field holds an answer; the server still checks on save.
  // Returns whether the component is now valid.
  const clearStaleError = (label, opts) => {
    const el = need(label, opts);
    if (!el.value) throw new Error(`${label} is empty: answer it, don't clear its error`);
    const host = el.getRootNode().host;
    for (const c of [host, el]) { try { if (c && c.setCustomValidity) c.setCustomValidity(""); } catch (_) {} }
    return host && host.checkValidity ? host.checkValidity() : el.checkValidity();
  };
  // The pane can change width on its own (577 and 800-px layouts seen): screenshot coordinates from frame() are wrong then,
  // and a stray real click once hit the request number, which copies itself to the clipboard. Check before real clicks.
  const viewportOk = (width = 1280) => innerWidth === width;
  const buttons = (label) => all().filter((e) => (e.tagName === "BUTTON" || e.getAttribute("role") === "button") && visible(e) && text(e) === label);
  // A dialog's own button ("Avanti", "Salva"): the one inside .slds-modal. The page's "Avanti" stays visible behind the
  // dialog and saves the page instead.
  const dialogButton = (label) => buttons(label).find((b) => b.closest(".slds-modal"));
  // The page's button: outside any dialog, the last one when several are visible.
  const pageButton = (label) => buttons(label).filter((b) => !b.closest(".slds-modal")).pop();
  // A row menu ("Mostra azioni") item: the menu can open upwards and screenshots showed nothing while it was in the
  // DOM; a script click on the item's link worked every time.
  // The n-th visible row menu button ("Mostra azioni") of a table, then one of its items.
  const rowMenu = async (n, item) => {
    rowItem(item);
    const b = all().filter((e) => (e.tagName === "BUTTON" || e.getAttribute("role") === "button") && visible(e)
      && /Mostra azioni/i.test(`${text(e)} ${e.getAttribute("title") || ""} ${e.getAttribute("aria-label") || ""}`))[n];
    if (!b) throw new Error(`no row menu ${n}`);
    // On the portal a row's items sit inside its own lightning-button-menu (II.A, 2026-12-08): the item is taken from that row's menu only.
    const menu = b.getRootNode().host, own = menu && /^LIGHTNING-BUTTON-MENU$/.test(menu.tagName);
    const offered = () => all().find((e) => e.getAttribute("role") === "menuitem" && visible(e) && text(e) === item
      && (!own || menu.contains(e.getRootNode().host || e)));
    for (let i = 0; i < 3 && !offered(); i++) { b.click(); await wait(1500); }  // (a swallowed click: see rowMenuItems)
    if (!own) return menuItem(item);
    const it = offered();
    if (!it) throw new Error(`no menu item ${item}`);
    (it.querySelector("a") || it).click(); await wait(6000);
  };
  // The k-th row, in page order, whose menu offers `item`, then that item. The Titolo II tables (envelope, windows, shading) open each dialog
  // from a row of one kind, old or new, and where the new rows go was never seen: each menu is opened and closed to read it, nothing pressed.
  const rowWithItem = async (k, item) => {
    rowItem(item);
    const count = all().filter((e) => (e.tagName === "BUTTON" || e.getAttribute("role") === "button") && visible(e)
      && /Mostra azioni/i.test(`${text(e)} ${e.getAttribute("title") || ""} ${e.getAttribute("aria-label") || ""}`)).length;
    for (let n = 0, seen = 0; n < count; n++) {
      if (!(await rowMenuItems(n)).includes(item)) continue;
      if (seen++ === k) return rowMenu(n, item);
    }
    throw new Error(`no row ${k} offers ${item}`);
  };
  // The heat-pump page's table gives each saved heat pump its own row and "Mostra azioni" (2026-11-29, live run): open the
  // n-th OLD generator's menu, i.e. a row whose cell under `column` is empty. Cells are read by position under the column
  // header (their text sits in shadow roots); only "empty"/"not empty" is used, never the text.
  const oldRowMenu = async (n, item, column = "Generatore Pre-Intervento") => {
    rowItem(item);
    const header = all().find((e) => visible(e) && e.children.length === 0 && text(e) === column);
    if (!header) throw new Error(`no column ${column}`);
    const h = header.getBoundingClientRect();
    const menus = all().filter((e) => (e.tagName === "BUTTON" || e.getAttribute("role") === "button") && visible(e)
      && /Mostra azioni/i.test(`${text(e)} ${e.getAttribute("title") || ""} ${e.getAttribute("aria-label") || ""}`));
    const old = menus.filter((b) => {
      const r = b.getBoundingClientRect(), y = r.top + r.height / 2;
      return !all().some((e) => { if (!visible(e) || e === header || e === b || b.contains(e) || e.contains(b)) return false;
        const c = e.getBoundingClientRect();
        return c.top < y && c.bottom > y && c.left >= h.left - 4 && c.right <= h.right + 40
          && /\S/.test(`${e.shadowRoot ? e.shadowRoot.textContent : ""}${e.textContent || ""}`); });
    });
    const b = old[n];
    if (!b) throw new Error(`no old row ${n} (${old.length} of ${menus.length} rows have an empty ${column})`);
    b.click(); await wait(1500);
    await menuItem(item);
  };
  // The i-th NEW row's menu (a filled "Generatore Pre-Intervento"), e.g. "Modifica": it reopens the saved unit with its values, and
  // its "Salva" replaces it (K, every type; J, the water heater). `of`: how many new rows the page must have. The cells' text can come
  // after the rows, and one still empty would move the count to another unit: the rows must say the same four times in a row.
  const newRowMenu = async (i, of, column = "Generatore Pre-Intervento") => {
    let places = [], last = "", same = 0;
    for (let n = 0; n < 12 && same < 3; n++) {
      if (n) await wait(1000);
      places = (rowCells(column) || []).map((cell, at) => (cell ? at : -1)).filter((at) => at >= 0);
      same = rowsShown() && places.length === of && last === places.join() ? same + 1 : 0; last = places.join();
    }
    if (same < 3) throw new Error(`the page does not show ${of} new rows (${places.length})`);
    if (places[i] === undefined) throw new Error(`no new row ${i} (${places.length} on the page)`);
    await rowMenu(places[i], "Modifica");
  };
  // Closes the open dialog with its X: nothing in it is saved (K, L, J: read and closed a dozen times). Throws if it stays open.
  const closeDialog = async () => {
    const x = all().filter((e) => e.tagName === "BUTTON" && visible(e) && insideModal(e))
      .find((e) => /chiudi|close/i.test(`${e.getAttribute("title") || ""}${e.getAttribute("aria-label") || ""}`) || e.classList.contains("slds-modal__close"));
    if (!x) throw new Error("no X on the open dialog");
    x.click(); await wait(3000);
    if (modalOpen()) throw new Error("the dialog did not close");
    return true;
  };
  // Only what opens a dialog ("Modifica", "Nuovo Generatore Post-Intervento"): never "Elimina". The biomass row's item has no "Nuovo".
  const ROW_ITEMS = ["Generatore Post-Intervento"];
  const rowItem = (label) => { if (!ROW_ITEMS.includes(label) && !/^(Modifica|Nuov[oa] [A-Z][\w -]*)$/.test(label)) throw new Error(`${label} is the person's: not pressed`); };
  // What a row's menu offers (labels only), opened and closed again, nothing pressed: how a page's own item is found out. Only what
  // came with this menu: another one open could name a person.
  const rowMenuItems = async (n) => {
    const b = all().filter((e) => (e.tagName === "BUTTON" || e.getAttribute("role") === "button") && visible(e)
      && /Mostra azioni/i.test(`${text(e)} ${e.getAttribute("title") || ""} ${e.getAttribute("aria-label") || ""}`))[n];
    if (!b) throw new Error(`no row menu ${n}`);
    const shown = () => all().filter((e) => e.getAttribute("role") === "menuitem" && visible(e));
    if (b.getAttribute("aria-expanded") === "true") { b.click(); await wait(800); }
    let before = shown();
    b.click(); await wait(1500);
    // It was open and said nothing of it: that click closed it.
    if (shown().every((e) => before.includes(e)) && shown().length < before.length) { before = shown(); b.click(); await wait(1500); }
    // A Lightning button menu can swallow a click (live, II.A's floor row, 2026-12-08: open said nothing, the next click opened it, and the one
    // after did not close it): go by what is shown, a click at a time, never by the count of clicks.
    const mine = () => shown().filter((e) => !before.includes(e));
    for (let i = 0; i < 2 && !mine().length; i++) { b.click(); await wait(1500); }
    const items = mine().map((e) => scrub(text(e)));
    for (let i = 0; i < 3 && mine().length; i++) { b.click(); await wait(800 * (i + 1)); }
    if (mine().length) throw new Error("the row's menu did not close");
    return items;
  };
  const menuItem = async (label) => {
    rowItem(label);
    const it = all().find((e) => e.getAttribute("role") === "menuitem" && visible(e) && text(e) === label);
    if (!it) throw new Error(`no menu item ${label}`);
    (it.querySelector("a") || it).click(); await wait(6000);
  };
  // The "Successo" box after a dialog's save: close it with its "Chiudi" (X) button.
  const closeSuccess = async () => {
    const ok = all().some((e) => visible(e) && /Successo/.test(text(e)) && text(e).length < 200);
    // After "Nuovo Impianto" nothing was labelled "Chiudi" and the box's X closed it (2026-11-29): fall back to the SLDS
    // close button.
    // Never the X of a dialog that still shows fields: closing it would drop what it holds and look like a save.
    const modalOf = (el) => { for (let n = el; n; n = n.parentNode || n.host) { if (n.classList && n.classList.contains("slds-modal")) return n; } return null; };
    const formOpen = (el) => { const m = modalOf(el); return !!m && all(m).some((f) => ["INPUT", "TEXTAREA", "SELECT"].includes(f.tagName) && visible(f)); };
    const closers = all().filter((e) => e.tagName === "BUTTON" && visible(e) && !formOpen(e));
    const x = closers.find((e) => /chiudi|close/i.test(`${e.getAttribute("title") || ""}${e.getAttribute("aria-label") || ""}`))
      || closers.find((e) => e.classList.contains("slds-modal__close"));
    if (ok && x) { x.click(); await wait(2000); }
    return ok;
  };
  // Visible short texts matching a pattern (warnings, errors). Long containers matched too and once returned 186 kB:
  // keep leaves and short texts only.
  // Some short texts carry a person's name: "Cambia Operatore" says "Stai operando per conto di <Operatore in use>" in its
  // Info line (2026-11-29, a message search returned it). Cut the name before anything leaves the page; tools/portale.py
  // `redact` does the same on anything saved.
  // Identifiers too (codice fiscale, IBAN, request number, eleven digits): the pane's messages go to the chat unredacted.
  // The buildings list words it "per conto dell'operatore <name> e visualizzando gli edifici creati con l'operatore <name>".
  const scrub = (s) => (/Stai\s+operando\s+per\s+conto/i.test(s) ? String(s).replace(/((?:dell|l)['’]operatore)\s+(?!in uso|…)[^\n<]*?(?=\s+e\s+visualizzando|[\n<]|$)/gi, "$1 …") : String(s)).replace(/(Stai operando per conto di)\s*[^\n<]*?(?=Modalità|[\n<]|\.\s+(?=Errore|Attenzione|Il campo)|$)/gi, "$1 …")
    .replace(/[\w.+-]+@[\w-]+(?:\.[\w-]+)+/g, "[e-mail]")
    .replace(/IT\s?\d{2}(?:[\s-]?[A-Z0-9]){23}/gi, "[IBAN]")
    .replace(/[A-Z]{6}[0-9LMNPQRSTUV]{2}[ABCDEHLMPRST][0-9LMNPQRSTUV]{2}[A-Z][0-9LMNPQRSTUV]{3}[A-Z]/gi, "[CF]")
    .replace(/CT3\s*[-–‑]\s*\d[\d-]{3,}/gi, "CT3-…")
    // The building's code: the duplicate warning up to its next sentence, or a text that is nothing else.
    .replace(/(già stato inserito)(?!\s*\[codice edificio\])[\s\S]*?(?=Verificare|$)/gi, "$1 [codice edificio] ")
    .replace(/^\s*[A-Z]\d{3}(?:\s*[-–‑]\s*[0-9A-Z\/]{1,10}){2,3}\s*$/i, "[codice edificio]").replace(/(^|\D)\d{11}(?!\d)/g, "$1[P.IVA]");
  // The sidebar lists steps that may never come ("Attenzione! Untouched" on every new request): those are not messages.
  const insideSidebar = (el) => { for (let n = el; n; n = n.parentNode || n.host) { if (n.classList && n.classList.contains("slds-progress__item")) return true; } return false; };
  const wrapsSidebar = (el) => [...all(el), ...(el.shadowRoot ? all(el.shadowRoot) : [])].some((n) => n.classList && n.classList.contains("slds-progress__item"));
  // ("Info" as a word: the page's footer says "Sicurezza Informatica", live, K.)
  const messages = (pattern = /Attenzione|ATTENZIONE|Errore|requisiti del DM|Info(?![a-z])/) => [...new Set(all()
    .filter((e) => visible(e) && !insideSidebar(e) && e.children.length <= 3 && pattern.test(text(e)) && text(e).length < 400
      && !/\?$/.test(text(e)) && !/-- (Clear|Nessun valore) --/.test(text(e)) && !wrapsSidebar(e)).map((e) => scrub(text(e))))];
  // The page's own notices: the visible text of its OmniScript "Messaging" blocks (slds-scoped-notification), whatever they say. A
  // Requirement shown there can be all that stops "Avanti" (II.A's EPi route on a building registered from 26/10/1993: building 1,
  // 2026-12-08), and `messages` only takes errors by their words. Hidden ones (the page keeps every message in the DOM) are left out.
  const notices = () => [...new Set(all().filter((e) => e.classList && e.classList.contains("slds-scoped-notification") && visible(e) && !insideSidebar(e))
    .map((e) => scrub(text(e)).replace(/\s+/g, " ").trim()).filter((t) => t && t.length < 400))];
  // The visible fields as [label, "ro"|"edit", "filled"|"empty"]: what a step shows, never what it holds (the delegate's
  // and the SR's blocks are filled from the Area Clienti with names, codici fiscali and e-mail).
  const fieldStates = () => fields().filter((f) => visible(f.el))
    .map((f) => [f.label, f.el.disabled || f.el.readOnly ? "ro" : "edit", f.el.value ? "filled" : "empty"])
    .concat(lists().map(({ el, label }) => [label, el.disabled ? "ro" : "edit", !cellText(el) || BLANK.test(cellText(el)) ? "empty" : "filled"]));
  // Mapping: what an answer adds to a page or takes away, by label, and the short messages it brings (building K, 2026-11-30):
  // await CT3.adds(() => CT3.pickOption("Tipologia edilizia", "Altro", {star: true})); `cleared`: the messages it took away. Never a value: a message is given only when it is
  // a text of the form's own definition, the others are counted.
  const formTexts = () => { const out = []; const walk = (o) => { if (!o || typeof o !== "object") return;
      for (const [k, v] of Object.entries(o)) { if (typeof v === "string" && ["label", "text", "errorMessage", "HTMLTemplate", "helpText"].includes(k)) out.push(plainText(v)); else if (k !== "response") walk(v); } };
    for (const d of formDefs()) walk(d.children); return out.filter((t) => t.length > 2); };
  const adds = async (answer) => {
    const before = fieldStates().map((x) => x[0]), said = new Set(messages(/./)); let error;
    try { await answer(); } catch (e) { error = scrub(String(e)); }
    await wait(1200);
    const after = fieldStates().map((x) => x[0]), gone = [...before];
    const added = after.filter((l) => { const i = gone.indexOf(l); if (i < 0) return true; gone.splice(i, 1); return false; });
    const now = new Set(messages(/./)), isLabel = (t) => [...before, ...after].some((l) => l === t || l === `*${t}`);
    const fresh = [...now].filter((t) => !said.has(t) && t.length < 250 && !isLabel(t)), left = [...said].filter((t) => !now.has(t) && t.length < 250 && !isLabel(t));
    // The page joins a warning's parts ("AttenzioneIl PES…", live, M): compared without spaces, and a text inside another is the same one.
    const tight = (t) => t.replace(/\s+/g, ""), own = formTexts().map(tight), isOwn = (t) => own.some((x) => x === tight(t) || (x.includes(tight(t)) && t.length > 8));
    const once = (list) => list.filter((t, i) => !list.some((o, j) => j !== i && tight(o).includes(tight(t)) && (tight(o) !== tight(t) || j < i)));
    const known = fresh.filter(isOwn);
    return { added, gone, error, messages: once(known).slice(0, 6), cleared: once(left.filter(isOwn)).slice(0, 6), otherTexts: fresh.length - known.length };
  };
  // Every choice of one dropdown in turn, with what each adds and takes away: {choice: adds}. Each is against the choice before it
  // (the first against what was there), and the last one stays picked: it writes on the page, and presses no button that saves. Mapping
  // only: never on a person's step or a bank field. A choice that did not stay says so in its `error`.
  const tryAnswers = async (label, opts = { star: true }) => {
    const here = currentStep();
    if (!here || PERSON_STEPS.includes(here) || STOP_STEPS.includes(here)) throw new Error(`${here || "no single step"}: its answers are not tried`);
    const hit = field(label, opts);
    if (/iban|swift|banc|mandat/i.test(`${label} ${hit ? labelOf(hit) : ""}`)) throw new Error(`${label} is the person's: its answers are not tried`);
    const plainLabel = (x) => x.replace(/^\*/, ""), own = !hit && !fields().some((f) => plainLabel(f.label) === plainLabel(label));
    const out = {}, left = /^\d+ not in the form$/;
    for (const choice of own ? await listOptions(label) : await options(label, opts)) if (left.test(choice)) out[choice] = "not tried";
      else if (!BLANK.test(choice)) out[choice] = await adds(async () => { const got = own ? await pickList(label, choice) : await pickOption(label, choice, opts);
        if (!same(got, choice)) throw new Error(`${choice} did not stay`); });
    return out;
  };
  // Whether every visible field with this label holds the same non-empty value (e.g. the delegate's and the SR's
  // "Codice Fiscale" on Dettagli Soggetto, to tell a delegate filing for itself). Only true/false leaves the page.
  const sameValues = (label) => {
    const v = fields().filter((f) => visible(f.el) && f.label === label).map((f) => f.el.value);
    return v.length > 1 && !!v[0] && v.every((x) => x === v[0]);
  };
  // Earlier pages stay in the DOM, hidden, sidebars included: only the visible one counts (all of them when none has a size, as
  // on a narrow page). Two different current steps can't be told apart: no step then, and nothing is pressed.
  const steps = () => { const found = all().filter((s) => s.matches && s.matches(".slds-progress__item .slds-assistive-text"));
    const shown = found.filter((s) => visible(s.closest(".slds-progress__item")));
    return (shown.length ? shown : found).map(text); };
  const currentStep = () => { const now = [...new Set(steps().filter((s) => / In Progress$/.test(s)))];
    return now.length === 1 ? now[0].replace(/ In Progress$/, "") : ""; };
  // Steps "Avanti" must never leave or enter, as tools/portale.py STOP_STEPS and PERSON_STEPS (tests keep them equal).
  const STOP_STEPS = ["Avviso Generazione Documenti", "Generazione DSAN da firmare", "Allegati", "Riepilogo"];
  const PERSON_STEPS = ["Dichiarazioni", "Requisiti"];
  // Reopening a draft lands on its first step; walk its saved steps with the page's "Avanti" up to `target`. Stops, and
  // says why, when a step does not move (a field came back empty, e.g. the diagnosi's birth date), when the next step would
  // be a stop step, or on a person's step. Each "Avanti" saves the step again. `only`: the steps it may be pressed on; `check`: throws
  // when it must not be pressed.
  const walkTo = async (target, { maxSteps = 12, waitMs = 9000, only = null, check = () => {} } = {}) => {
    const log = [];
    for (let i = 0; i < maxSteps; i++) {
      const here = currentStep(); log.push(here);
      if (here === target) return { reached: true, log };
      if (!here || /^(attenzione|errore?)\b/i.test(here)) return { reached: false, log, stop: here || "no single current step" };
      const labels = steps().map((s) => s.replace(/ (Completed|In Progress|Untouched|Incomplete)$/, ""));
      const next = labels[labels.indexOf(here) + 1];
      if (STOP_STEPS.includes(here) || STOP_STEPS.includes(next) || PERSON_STEPS.includes(here)) return { reached: false, log, stop: here };
      if (only && !only.includes(here)) return { reached: false, log, stop: here };
      check();
      const b = pageButton("Avanti"); if (!b) return { reached: false, log, stop: "no Avanti" };
      b.click(); await wait(waitMs);
      if (currentStep() === here) return { reached: false, log, stuck: here, messages: messages(/Errore|Attenzione|ATTENZIONE|obbligatori|Disconnected/) };
    }
    return { reached: false, log };
  };
  // --- The forms' own definitions (OmniStudio jsonDef): labels, options, rules and formulas, never a value -----------------
  // What each form on the page is made of, in order; the same on every draft, step and answer (checked on J, K and L). A changed one
  // gives another fingerprint: the run stops before filling it (runner.js). These three take their options from the account.
  const ACCOUNT_OPTIONS = ["CodiceDestinatario__c", "IndirizzoPEC__c", "CodiceUnivocoUfficio"];
  const plainText = (s) => { const t = document.createElement("textarea"); t.innerHTML = String(s ?? "").replace(/<[^>]*>/g, " "); return t.value.replace(/\s+/g, " ").trim(); };
  const showRule = (g) => (g.rules || []).map((r) => (r.group ? `(${showRule(r.group)})` : `${r.field}${r.condition || "="}${r.data}`)).join(g.operator === "OR" ? " | " : " & ");
  // Every form on the page, two of one type included (an earlier one can stay in the DOM).
  const formHosts = () => { const found = [];
    for (const e of all()) if (/^(c-|forcegenerated-)/i.test(e.tagName)) { let d; try { d = e.jsonDef; } catch (_) { /* not a form */ }
      if (d && d.bpType && d.children) found.push([e, d]); }
    return found; };
  const formDefs = () => [...new Set(formHosts().map(([, d]) => d))];
  // Besides label, options and rules: what else decides what may be written (limits, formats, the check's own rule).
  const LIMITS = ["min", "max", "minLength", "maxLength", "minDate", "maxDate", "dateFormat", "mask", "step", "conditionType", "showInputPattern"];
  // `under`: also the blocks' and steps' own conditions each element is inside of (left out of the mark).
  const formElements = (def, under = false) => { const out = []; const walk = (list, step, inside, depth) => { for (const e of list || []) {
      if (e.eleArray) { walk(e.eleArray, step, inside, depth); continue; }
      if (!e.type) continue;
      const p = e.propSetMap || {}, at = e.type === "Step" ? (plainText(p.label) || e.name) : step;
      out.push({ st: at, t: e.type, n: e.name, l: plainText(p.label), r: !!p.required,
        o: ACCOUNT_OPTIONS.includes(e.name) ? [] : (p.options || []).map((x) => plainText(x.value || x.name)).filter(Boolean),
        c: ACCOUNT_OPTIONS.includes(e.name) ? "" : (p.options || []).map((x) => x.name ?? "").join("|"), d: depth,
        k: LIMITS.filter((x) => ["string", "number", "boolean"].includes(typeof p[x]) && p[x] !== "").map((x) => `${x}=${p[x]}`).join(";"),
        v: p.validateExpression && p.validateExpression.group ? showRule(p.validateExpression.group) : "",
        s: p.show && p.show.group ? showRule(p.show.group) : "", p: typeof p.pattern === "string" ? p.pattern : "",
        m: (p.messages || []).map((x) => plainText(x.text)).filter(Boolean), x: /^formula$/i.test(e.type) ? String(p.expression || "").replace(/\s+/g, " ").trim() : "", ...(under ? { w: inside } : {}) });
      const own = p.show && p.show.group ? showRule(p.show.group) : "";
      walk(e.children, at, own ? [...inside, own] : inside, depth + 1);
    } }; walk(def.children, "", [], 0); return out; };
  // A short mark of a text (53 bits): to notice a change, not to resist one made on purpose.
  const mark53 = (text) => { let a = 0xdeadbeef, b = 0x41c6ce57;
    for (let i = 0; i < text.length; i++) { const c = text.charCodeAt(i); a = Math.imul(a ^ c, 2654435761); b = Math.imul(b ^ c, 1597334677); }
    a = Math.imul(a ^ (a >>> 16), 2246822507) ^ Math.imul(b ^ (b >>> 13), 3266489909);
    b = Math.imul(b ^ (b >>> 16), 2246822507) ^ Math.imul(a ^ (a >>> 13), 3266489909);
    return (4294967296 * (2097151 & b) + (a >>> 0)).toString(36); };
  // Worked out again each time: a definition can be changed in place, or be read before it is complete.
  const markOf = (def) => mark53(JSON.stringify(formElements(def)));
  const asForm = (def) => ({ type: def.bpType, version: Number(def.bpVersion), mark: markOf(def) });
  const forms = () => formDefs().map(asForm);
  // The forms on screen (an earlier page's can stay in the DOM, hidden); for a dialog, the ones inside it when there is any (live, K: the
  // form's element is visible, and the dialog's sits inside .slds-modal).
  const shownForms = (dialog = false) => {
    const shown = formHosts().filter(([e]) => visible(e) || all(e).some(visible) || (e.shadowRoot && all(e.shadowRoot).some(visible)));
    const inside = dialog ? shown.filter(([e]) => insideModal(e)) : [];
    return [...new Set((inside.length ? inside : shown).map(([, d]) => d))].map(asForm);
  };
  // The forms on the page that are known ({type: [version, mark]}) and not as they were.
  const changedForms = (known) => forms().filter((f) => Object.hasOwn(known || {}, f.type) && (known[f.type][0] !== f.version || known[f.type][1] !== f.mark))
    .map((f) => `${f.type} v${f.version} ${f.mark}`);
  // Every form seen so far with its elements, for tools/conteggio.py: run it on each page, then read window.CT3_FORMS once (the browser
  // pane saves a long answer to a file instead of putting it in the chat).
  const keepForms = () => { const kept = (window.CT3_FORMS = window.CT3_FORMS || {});
    for (const def of formDefs()) kept[`${def.bpType} v${def.bpVersion}`] = { fp: markOf(def), elements: formElements(def, true) };
    return Object.entries(kept).map(([k, v]) => [k, v.fp, v.elements.length]); };
  // The SHAPE of the OmniScript's data under the first key named `name` (anywhere in the tree): SI/NO and true/false kept,
  // other text as text(length), numbers as number. Tells a stale widget from a real refusal without reading values.
  const dataShape = (name) => {
    let data; for (const el of all()) { if (/^c-/i.test(el.tagName)) { try { const j = el.jsonData; if (j && typeof j === "object") { data = j; break; } } catch (_) {} } }
    if (!data) return null;
    const find = (o) => { if (!o || typeof o !== "object") return undefined; if (name in o) return o[name]; for (const v of Object.values(o)) { const r = find(v); if (r !== undefined) return r; } return undefined; };
    const shape = (v) => v == null ? null : Array.isArray(v) ? v.map(shape) : typeof v === "object" ? Object.fromEntries(Object.entries(v).map(([k, x]) => [k, shape(x)]))
      : typeof v === "boolean" || /^(SI|NO|true|false)$/.test(String(v)) ? String(v) : typeof v === "number" ? "number" : `text(${String(v).length})`;
    return shape(find(data));
  };
  // A card's button: the visible one nearest, vertically, to the card's own text (hidden copies of other pages exist).
  const cardButton = (anchorText, label) => {
    const anchors = all().filter((e) => visible(e) && e.children.length === 0 && text(e) === anchorText);
    if (!anchors.length) throw new Error(`no card ${anchorText}`);
    // Live (10 buildings) each description was on the list once. Two cards with the same text can't be told apart: the wrong
    // one would get the request.
    if (anchors.length > 1) throw new Error(`${anchors.length} cards say ${anchorText}: the person opens the right one`);
    const top = anchors[0].getBoundingClientRect().top;
    const b = buttons(label).map((e) => [Math.abs(e.getBoundingClientRect().top - top), e]).sort((x, y) => x[0] - y[0])[0];
    // Live, a card's own buttons sit within about 60 px of its text and the next card's about 350 px away.
    if (!b || b[0] > 200) throw new Error(`no ${label} on the card ${anchorText}`);
    return b[1];
  };
  // --- Moving between the site's pages (building J, 2026-11-30): menu links and card buttons, pressed by script, keep the
  // page's code installed. Each waits for what the next page shows, and returns states, never ids, numbers or names.
  const until = async (ok, seconds = 30) => { for (let i = 0; i < seconds; i++) { if (ok()) return true; await wait(1000); } return !!ok(); };
  const at = (path) => location.pathname.replace(/\/$/, "").endsWith(`/${path}`);
  // The menu shows its links in capitals on the Home page ("EDIFICI"): compare without case.
  const menuLink = (label) => { const same = (e) => visible(e) && text(e).toLowerCase() === label.toLowerCase();
    return all().find((e) => e.tagName === "A" && same(e)) || all().filter((e) => e.children.length === 0 && same(e)).pop(); };
  const openEdifici = async () => {
    const link = menuLink("Edifici"); if (!link) throw new Error(`no menu link Edifici (the page is ${innerWidth} px wide: the menu needs 1280)`);
    link.click();
    // A new pane tab at the pane's own width finds the link but the click opens nothing (live, F's second tab, 2026-12-02): set 1280 first.
    if (!await until(() => at("dettaglio-edifici") && buttons("Nuovo Edificio").length)) throw new Error(`Edifici did not open (the page is ${innerWidth} px wide: the menu needs 1280)`);
    await wait(3000);  // the cards come after the page's own button
    return { cards: buttons("Nuova Richiesta").length };
  };
  // How many cards on the list carry exactly this description (a client's description stays in the page).
  const buildingCount = (description) => all().filter((e) => visible(e) && e.children.length === 0 && text(e) === description).length;
  const newBuilding = async (anchor = "Descrizione edificio") => {
    const b = buttons("Nuovo Edificio")[0]; if (!b) throw new Error("open Edifici first");
    b.click();
    if (!await until(() => at("nuovo-edificio") && field(anchor, { star: true }))) throw new Error("the building form did not open");
    await wait(2000); return { form: true };
  };
  // "Nuova Richiesta" on one card, up to the first creation step; nothing is saved. On a building with an open request the
  // current step is "Attenzione!".
  const newRequest = async (description) => {
    // From another page (the request list openRequests left open, live 2026-12-08) the card is not there: Edifici first.
    if (!at("dettaglio-edifici") || !buildingCount(description)) await openEdifici();
    cardButton(description, "Nuova Richiesta").click();
    if (!await until(() => at("nuova-richiesta") && currentStep())) throw new Error("the creation page did not open");
    await wait(2000); return { step: currentStep() };
  };
  // "Visualizza Richieste" on one card: how many drafts it lists (by "Riprendi Richiesta": each card
  // shows "Bozza" twice, live), whether one is a draft, and the routes, never a request number.
  const openRequests = async (description) => {
    cardButton(description, "Visualizza Richieste").click();
    if (!await until(() => at("elenco-richieste"))) throw new Error("the request list did not open");
    await until(() => buttons("Riprendi Richiesta").length, 15);
    return requestList();
  };
  const ROUTES = ["Accesso Diretto", "Accesso a Prenotazione", "Valutazione Preliminare Imprese", "Valutazione Diagnosi Energetiche"];
  // "Dettaglio Edificio" from a card's "Azioni": the building's form, editable when it has no open request (J after its draft was
  // deleted) and locked otherwise. Saving it is the real click on "Avanti", the person's yes first.
  const openBuilding = async (description) => {
    cardButton(description, "Azioni").click(); await wait(2000);
    const item = all().filter((e) => visible(e) && text(e) === "Dettaglio Edificio").pop();
    if (!item) throw new Error("no Dettaglio Edificio in the card's menu");
    (item.closest("a,button,[role=menuitem]") || item).click();
    if (!await until(() => at("nuovo-edificio") && field("Descrizione edificio", { star: true }))) throw new Error("the building did not open");
    await wait(3000);
    if (matches("Descrizione edificio", description, { star: true }) !== true) throw new Error("another building opened");
    return { editable: probe("Descrizione edificio", { star: true }).editable && !!pageButton("Avanti") };
  };
  // The comune's code on a card (its building code starts with it; the code sits about 90 px from the description): to make sure of
  // the building before anything is changed on it. Never the rest of the code.
  const cardComune = (description) => {
    const anchors = all().filter((e) => visible(e) && e.children.length === 0 && text(e) === description);
    if (anchors.length !== 1) throw new Error(`${anchors.length} cards say ${description}`);
    const top = anchors[0].getBoundingClientRect().top;
    const near = all().filter((e) => visible(e) && e.children.length === 0 && /^[A-Z]\d{3}\s?-\s?\S+\s?-\s?\S+$/.test(text(e)))
      .map((e) => [Math.abs(e.getBoundingClientRect().top - top), text(e)]).sort((x, y) => x[0] - y[0])[0];
    if (!near || near[0] > 150) throw new Error(`no building code on the card ${description}`);
    return near[1].slice(0, 4);
  };
  const requestList = () => {
    const leaves = all().filter((e) => visible(e) && e.children.length === 0).map(text);
    // Each request says its state twice; a deleted draft stays listed, without buttons.
    return { reopen: buttons("Riprendi Richiesta").length, bozza: leaves.includes("Bozza"), deleted: leaves.filter((t) => t === "Eliminata").length / 2,
      routes: ROUTES.filter((r) => leaves.includes(r)) };
  };
  // A saved accesso-diretto draft, reopened up to its menu of sections (on a finished one all three buttons show): "Riprendi
  // Richiesta", then the two replayed creation steps, which create nothing (K, J, 2026-11-30). Only when the building has one draft. Its
  // "Avanti" is pressed on those two steps only, and never on a form that changed (`known`, less the ones the owner accepted in `formsChecked`).
  const REPLAYED_STEPS = ["Identificazione Soggetto", "Dettagli Soggetto"];
  const reopenDraft = async (description, { known = {}, formsChecked = [] } = {}) => {
    await openEdifici();
    const list = await openRequests(description);
    if (list.reopen !== 1) throw new Error(`${list.reopen} drafts to reopen on ${description}`);
    buttons("Riprendi Richiesta")[0].click();
    if (!await until(() => location.pathname.includes("/accesso-diretto") && currentStep())) throw new Error("the draft did not open");
    await wait(4000);
    const check = () => { const changed = changedForms(known).filter((f) => !formsChecked.includes(f));
      if (changed.length) throw new Error(`form changed since it was mapped, not moved on from: ${changed.join(", ")}`);
      if (!at("accesso-diretto")) throw new Error("not on the draft's own page"); };
    const walked = await walkTo("Accesso Diretto", { maxSteps: 3, only: REPLAYED_STEPS, check });
    if (!walked.reached) throw new Error(`the draft stopped on ${walked.stuck || walked.stop || walked.log.pop()}, not on its menu`);
    return walked;
  };
  // One of the buttons that open a section, from a menu step; `step` is the first one it must show. Nothing is saved.
  const SECTION_LABELS = ["Dati richiedente e di contatto, scelta interventi e anagrafica parti edilizie esistenti", "Inserimento Interventi",
    "Dati amministrativi, cumulabilità e documentazione"];
  // The buttons are only on the request's own menu page ("Accesso Diretto"), not on a section's pages (live 2026-12-08, from Dati
  // Richiedente: 0 buttons). Without `step`, any step the section opens on will do (it opened on Involucri and was refused as "not undefined").
  const openSection = async (label, step) => {
    if (!SECTION_LABELS.includes(label)) throw new Error(`${label} is not a section's button: not pressed`);
    const found = buttons(label);
    if (found.length !== 1) throw new Error(`${found.length} buttons ${label} here (${currentStep() || "no step"}): open the request's own menu page first`);
    found[0].click();
    const opened = () => (step === undefined ? !!currentStep() && !found[0].isConnected : currentStep() === step);
    if (!await until(opened)) throw new Error(`the section opened on ${currentStep() || "no step"}, not on ${step === undefined ? "a step of its own" : step}`);
    await wait(4000); return currentStep();
  };
  // The browser's "Back", which reopens the page before with the code still installed and nothing saved (K, L, J): `step` is the one
  // that page opens on (section 3 -> section 2's first; a section -> the draft's first, "Identificazione Soggetto", live on K).
  // On a request created in this tab (1, 2, E, 2026-12-08) section 3 went back to section 2's first page and that one to "Dati Richiedente":
  // never to a later page of a section. So a page's figures are read before its "Avanti" (incentives(), logged by the runner), not by going back.
  const backTo = async (step) => {
    if (currentStep() === step) throw new Error(`already on ${step}: going back could not be told from staying`);
    history.back();
    await until(() => currentStep() === step, 25);
    await wait(4000);
    if (currentStep() !== step) throw new Error(`back on ${currentStep() || "no step"}, not on ${step}`);
    return step;
  };
  // Right after a creation, in a second tab: is the request of the first tab listed under this building? (rememberRequest there first)
  const createdOn = async (description) => {
    await openEdifici();
    const list = await openRequests(description);
    await wait(2000);
    return { ...list, same: await isRememberedRequest() };
  };
  // A dialog's form, read and nothing saved: opens it (a page button, or an old row's menu), waits for its form, keeps it, closes it with the X.
  const DIALOG_BUTTONS = ["Nuovo Impianto", "Nuovo Collettore"];
  const oldRows = () => (heatPumpsPerOld() || []).length;
  // Opens one and leaves it open, to try its answers (tryAnswers, adds); closeDialog closes it unsaved.
  const openDialog = async (type, { button, row, menu }) => {
    if (modalOpen()) throw new Error("a dialog is already open");
    if (button) {
      if (!DIALOG_BUTTONS.includes(button)) throw new Error(`${button} does not open a dialog to read: not pressed`);
      const b = pageButton(button); if (!b) throw new Error(`no button ${button}`); b.scrollIntoView({ block: "center" }); b.click(); }
    else { await until(() => oldRows() > row, 10); await oldRowMenu(row, menu); }
    const find = () => shownForms(true).find((f) => f.type === type);
    await until(find, 15);
    const form = find();
    await wait(2000);
    if (form) { keepForms(); return form; }
    if (modalOpen()) await closeDialog();
    throw new Error(`${type} did not show`);
  };
  const keepDialog = async (type, opens) => { const form = await openDialog(type, opens); await closeDialog(); return form; };
  // Every form this account can open without saving anything, for conteggio.py and against `known` (portale.FORM_VERSIONS): the
  // building form, the creation page of `spare` (a building with no request), and the sections of `draft` (a finished made-up draft)
  // with the dialog of section 2's first old row. About a minute and a half: run it as a job. The dialogs of section 1 and of later
  // pages need their steps saved again: not here. Stops at a form that changed (its own "Avanti" is not pressed) and says where.
  const HEAT_PUMP_FORM = "CT3InterventoPdcADModal";
  const readForms = async ({ draft, spare, sections, known = {}, formsChecked = [] }) => {
    window.CT3_FORMS = {};
    let stopped;
    try {
      await openEdifici(); await newBuilding(); keepForms();
      if (spare) { await openEdifici(); const r = await newRequest(spare);
        if (r.step !== "Identificazione Soggetto") throw new Error(`${spare} has a request: the creation page shows ${r.step}`);
        keepForms(); }
      for (const [label, step] of sections) {
        // The draft's own form is kept before its "Avanti" is thought of.
        try { await reopenDraft(draft, { known, formsChecked }); } finally { keepForms(); }
        await openSection(label, step); keepForms();
        if (oldRows()) await keepDialog(HEAT_PUMP_FORM, { row: 0, menu: "Nuovo Generatore Post-Intervento" });
      }
      await openEdifici();
    } catch (e) { stopped = scrub(String(e.message || e)); }
    const read = Object.entries(window.CT3_FORMS).map(([k, v]) => { const m = /^(.*) v(\d+)$/.exec(k); return { type: m[1], version: Number(m[2]), mark: v.fp }; });
    return { ...(stopped ? { stopped } : {}), read, changed: read.filter((f) => known[f.type] && (known[f.type][0] !== f.version || known[f.type][1] !== f.mark)).map((f) => f.type),
      notRead: Object.keys(known).filter((t) => !read.some((f) => f.type === t)) };
  };
  // Whether another tab shows the same request, without its number leaving the page: the first tab remembers the number's
  // hash (localStorage, shared by the tabs of the site), the second compares and forgets it. Used to check that a request
  // just created is the one listed under its building: the request's own pages don't name the building (building J).
  const REQUEST_KEY = "ct3-request";
  // A building can list more than one: a deleted draft stays there as "Eliminata" (live, J).
  const requestHashes = async () => {
    const found = [...new Set(all().filter((e) => visible(e) && e.children.length === 0).map(text).join(" ").match(/\bCT3\s?-\s?\d{4,}\b/g) || [])];
    return Promise.all(found.map(async (f) => [...new Uint8Array(await crypto.subtle.digest("SHA-256", new TextEncoder().encode(f.replace(/\s/g, ""))))]
      .map((b) => b.toString(16).padStart(2, "0")).join("")));
  };
  const rememberRequest = async () => { const here = await requestHashes();
    if (here.length !== 1) throw new Error(`${here.length} request numbers on this page`);
    localStorage.setItem(REQUEST_KEY, here[0]); return true; };
  const isRememberedRequest = async () => { const kept = localStorage.getItem(REQUEST_KEY); localStorage.removeItem(REQUEST_KEY);
    if (!kept) throw new Error("no request remembered: run rememberRequest in the other tab first");
    const here = await requestHashes();
    if (!here.length) throw new Error("0 request numbers on this page");
    return here.includes(kept); };
  // Long work: while the browser pane is hidden the page runs as a background page, its timers slow to about one a
  // minute, and a script that waits past the tool's 45 s limit is cut off (its work goes on, its answer is lost). Start
  // the work as a job, keep its answer on window, and poll `job(name)`.
  // A plan step run inside the page (the browser pane has no Playwright): the same rules as tools/compila.py Runner.fill.
  // `actions` are caso_pdc Actions as JSON ({kind, label, value, method, optional}); pick, type and calendar dates are
  // done here, and `expect` (a computed value) compared; anything else is reported for the agent or the person. One outcome per action, never a value. Used for the
  // first live run (2026-11-29).
  // In the browser pane, "keys", "place" and typed dates are not done here: the agent calls focusField, types with the pane's
  // real keys, then pickSuggestion for a place (building I). "filled" (a field the page fills) and "rows" (heatPumpRowsLinked)
  // are checked here.
  const fillAll = async (actions, inDialog = false) => {
    const out = [];
    for (const a of actions) {
      const o = { star: true, editable: true, inDialog, num: !!a.num }, ro = { ...o, editable: false };
      if (a.kind === "filled") { const p = probe(a.label, ro); out.push([a.label, !p.found ? "not shown" : p.filled ? "filled by the page" : "EMPTY"]); if (p.found && !p.filled) break; continue; }
      if (a.kind === "rows") { const r = heatPumpRowsLinked(); out.push([a.label, r === null ? "not shown" : r.every(Boolean) ? "each new row follows its old generator" : "ROWS NOT LINKED"]); if (r && !r.every(Boolean)) break; continue; }
      if (a.kind === "expect") { const m = matches(a.label, a.value, ro); out.push([a.label, m === null ? "not shown" : m ? "computed as expected" : "COMPUTED DIFFERENTLY"]); if (m === false) break; continue; }
      if (!["pick", "type", "date"].includes(a.kind) || (a.kind === "date" && a.method !== "calendar")) { out.push([a.label, `not done here: ${a.kind}`]); continue; }
      const p = probe(a.label, ro);
      if (!p.found) { out.push([a.label, a.optional ? "not shown, skipped" : "NO FIELD"]); if (!a.optional) break; continue; }
      if (matches(a.label, a.value, ro)) { out.push([a.label, "already holds"]); continue; }
      if (!p.editable) { out.push([a.label, a.optional ? "locked, left" : "LOCKED, different"]); if (!a.optional) break; continue; }
      try {
        if (a.kind === "pick") await pickOption(a.label, a.value, o);
        else if (a.kind === "date") await pickDate(a.label, a.value, o);
        else setValue(a.label, a.value, o);
      } catch (e) { out.push([a.label, `ERROR ${String(e).slice(0, 120)}`]); break; }
      await wait(1000);
      const ok = matches(a.label, a.value, o);
      out.push([a.label, ok ? "filled, read back" : "DIFFERS after filling"]);
      if (!ok) break;
    }
    return out;
  };
  const jobs = (window.CT3_JOBS = window.CT3_JOBS || {});
  const start = (name, fn) => { jobs[name] = { done: false }; fn().then((r) => { jobs[name] = { done: true, result: r }; }, (e) => { jobs[name] = { done: true, error: String(e) }; }); return name; };
  const job = (name) => jobs[name];
  // Waits for a job less than the browser tool's 45 s: its answer, or {done: false} to ask again.
  const finished = async (name, seconds = 40) => {
    if (!jobs[name]) throw new Error(`no job ${name} (a full load drops them)`);
    const scale = window.CT3_WAIT_SCALE || 1, end = Date.now() + seconds * 1000 * scale;  // a slowed page's timers come late: the clock decides
    while (!jobs[name].done && Date.now() < end) await new Promise((r) => setTimeout(r, 1000 * scale));
    return jobs[name]; };
  window.CT3 = { wait, all, visible, text, cellText, labelOf, fields, field, insideModal, modalOpen, same, matches, atLeast, focusField, heatPumpRowsLinked, heatPumpsPerOld, rowsShown, rowTexts, rowMenus, probe, rowMenu, rowWithItem, oldRowMenu, frame, setValue, value, pickOption, options, tick,
    pickDate, suggestions, pickSuggestion, clearStaleError, viewportOk, buttons, dialogButton, pageButton, menuItem, rowMenuItems, newRowMenu, closeDialog, closeSuccess, scrub, messages, notices,
    fieldStates, incentives, adds, listOptions, pickList, tryAnswers, sameValues, steps, currentStep, walkTo, forms, shownForms, changedForms, keepForms, dataShape, cardButton, until, menuLink, openEdifici, buildingCount, newBuilding, newRequest, openRequests, requestList, openBuilding, cardComune, reopenDraft, openSection, backTo, createdOn, openDialog, keepDialog, readForms, rememberRequest, isRememberedRequest, fillAll, start, job, finished };
  return Object.keys(window.CT3);
}
