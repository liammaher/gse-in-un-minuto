# Security

GSE in un minuto fills the GSE's Portaltermico from a client's documents. A flaw here can expose someone's identity or
bank data, so please report it privately.

## How to report

Use GitHub's private vulnerability reporting:
[Security tab, "Report a vulnerability"](https://github.com/liammaher/gse-in-un-minuto/security/advisories/new).
Please don't open a public issue for a vulnerability, and don't put real personal data in a report: made-up values show
the problem just as well.

This is a free, volunteer-run project. There is no bounty and no guaranteed response time, but every report is read.

## What counts

- Any way for the plugin to type a credential, the client's codice fiscale or bank details into the portal, or to tick
  a declaration, generate the DSAN, sign or send.
- A job's values reaching a bug report (`report.py`), a log or anything the plugin writes outside the job's folder.
- The release: the marketplace entry or the plugin's files not matching the tagged release.

## What doesn't

- An attacker who already controls your computer or your GSE account.
- The Portaltermico itself: report that to the GSE.
- What you choose to paste into a conversation.

## Supported versions

The latest release only.
