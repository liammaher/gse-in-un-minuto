#!/usr/bin/env python3
"""A problem report for GSE in un minuto's developers, as a link to the repository's bug form filled in.

  report.py REPORT.json [--values CASO.json ...]

REPORT.json: {"title", "cosa", "atteso", "output", "dove"}, written by Claude in Italian. "dove" is one of DOVE. The
plugin's version and the computer's system are added here. Prints the link (one line), or each problem and exits 1.

Nothing is sent: the tecnico opens the link, reads the text on GitHub and submits it. A report never carries a job's
data, so it is refused when it holds a value of a --values file (the job's caso.json, any depth), or anything shaped
like a codice fiscale, partita IVA, IBAN, e-mail or phone number. The home folder in a path becomes "~". A value whose
every word is in the skill's own texts (SKILL.md, regole-ct3.md: "Conto", "Termico", "caldaia") is anyone's word, not
the job's.
"""

import argparse
import json
import platform
import re
import sys
from pathlib import Path
from urllib.parse import quote, urlencode

FORM = "https://github.com/liammaher/gse-in-un-minuto/issues/new"
TEMPLATE = "qualcosa-non-funziona.yml"
SKILL = Path(__file__).resolve().parent
PLUGIN_JSON = SKILL.parents[1] / ".claude-plugin" / "plugin.json"
DOVE = ("Claude desktop, Cowork", "Claude desktop, Code", "Claude Code nel terminale")
TEXTS = ("title", "cosa", "atteso", "output")
MAX_URL = 6000  # GitHub answers 414 past its limit; well under it, so a browser and a proxy take it too

SHAPES = {
    "un codice fiscale": r"\b[A-Z]{6}[0-9LMNPQRSTUV]{2}[A-Z][0-9LMNPQRSTUV]{2}[A-Z][0-9LMNPQRSTUV]{3}[A-Z]\b",
    "una partita IVA": r"\b\d{11}\b",
    "un IBAN": r"\b[A-Z]{2}\d{2}[ ]?(?:[A-Z0-9]{4}[ ]?){2,7}[A-Z0-9]{1,4}\b",
    "un indirizzo e-mail": r"[\w.+-]+@[\w-]+\.[\w.-]+",
    "un numero di telefono": r"(?<!\d)(?:\+39[ ]?)?3\d{2}[ ]?\d{6,7}(?!\d)",
}
# A value under these keys is a label of the portal anyone may name ("SI", "Aria/acqua"), not the job's own.
PUBLIC_KEYS = {"tipologia", "alimentazione", "categoria", "settore", "assimilabile", "zona_climatica", "prequalificato",
               "oggetto_di_intervento", "stato_catastale", "relativo_a", "ambito", "uso_energia"}


def words(text):
    return set(re.findall(r"\w+", text.casefold()))


def public_words():
    """Every word of the skill's own texts, which a report may well use."""
    out = set()
    for f in (SKILL / "SKILL.md", SKILL / "regole-ct3.md"):
        try:
            out |= words(f.read_text(encoding="utf-8"))
        except OSError:
            continue
    return out


def leaves(node, key=""):
    if isinstance(node, dict):
        for k, v in node.items():
            yield from leaves(v, k)
    elif isinstance(node, list):
        for v in node:
            yield from leaves(v, key)
    else:
        yield key, node


def private_values(paths):
    """The job's values a report must not hold: strings and numbers of 4 characters or more, other than a portal label
    or words the skill's own texts use."""
    public = public_words()
    out = set()
    for p in paths:
        try:
            data = json.loads(Path(p).read_text(encoding="utf-8-sig"))
        except (OSError, ValueError):
            continue
        for key, v in leaves({k: v for k, v in data.items() if not str(k).startswith("_come")}):
            if isinstance(v, bool) or v is None or key in PUBLIC_KEYS:
                continue
            v = str(v).strip()
            if len(v) >= 4 and words(v) - public:
                out.add(v)
    return out


def problems(report, values):
    found = []
    for key in TEXTS:
        text = report.get(key, "")
        for name, shape in SHAPES.items():
            if re.search(shape, text):
                found.append(f"{key}: contiene {name}")
        low = text.casefold()
        for v in sorted(values):
            if re.search(r"(?<!\w)" + re.escape(v.casefold()) + r"(?!\w)", low):
                found.append(f"{key}: contiene un valore del lavoro ({len(v)} caratteri)")
    return found


def system():
    mac = platform.mac_ver()[0]
    if mac:
        return f"macOS {mac}, {platform.machine()}"
    if sys.platform == "win32":
        return f"Windows {platform.release()}, {platform.machine()}"
    return f"{platform.system()} {platform.release()}, {platform.machine()}"


def version():
    try:
        return "gse-in-un-minuto " + json.loads(PLUGIN_JSON.read_text(encoding="utf-8"))["version"]
    except (OSError, ValueError, KeyError):
        return "gse-in-un-minuto (versione sconosciuta)"


def link(report):
    fields = {"template": TEMPLATE, "title": "[Bug] " + report["title"], "cosa": report["cosa"],
              "atteso": report.get("atteso", ""), "dove": report["dove"], "versione": version(),
              "sistema": system(), "output": report.get("output", "")}
    url = lambda: FORM + "?" + urlencode({k: v for k, v in fields.items() if v}, quote_via=quote)  # noqa: E731
    for key in ("output", "cosa"):  # the error output first, then the account, cut where the limit falls
        if len(url()) <= MAX_URL:
            break
        whole, lo, hi = fields[key], 0, len(fields[key])
        while lo < hi:  # the longest start of it that fits
            mid = (lo + hi + 1) // 2
            fields[key] = whole[:mid].rstrip() + " [...]"
            lo, hi = (mid, hi) if len(url()) <= MAX_URL else (lo, mid - 1)
        fields[key] = whole[:lo].rstrip() + " [...]" if lo else ""
    return url()


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("report")
    ap.add_argument("--values", action="append", default=[], help="a job's caso.json (repeatable)")
    a = ap.parse_args(argv)
    report = json.loads(Path(a.report).read_text(encoding="utf-8-sig"))
    home = str(Path.home())
    for key in TEXTS:
        report[key] = str(report.get(key) or "").replace(home, "~").strip()
    bad = [f"manca {k}" for k in ("title", "cosa") if not report[k]]
    if report.get("dove") not in DOVE:
        bad.append(f"dove: una di {', '.join(DOVE)}")
    bad += problems(report, private_values(a.values))
    if bad:
        print("\n".join(bad))
        return 1
    print(link(report))
    return 0


if __name__ == "__main__":
    sys.exit(main())
