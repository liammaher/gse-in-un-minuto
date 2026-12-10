"""What the portal offers for each choice in a case, and how a number is written: portal labels only (seen live or in the
forms' definitions, v.2.10.17). A label that isn't here would stop the compilation in the browser, after the person's yes.

Paths as in a case file; "*" stands for a place in a list.
"""
import re
from datetime import date, datetime
from decimal import Decimal

from portale import (CATEGORIES_RESIDENZIALE, CATEGORIES_TERZIARIO, COMPONENT_LISTS, DIMENSIONE_IMPRESA, ESCO_CATEGORIES, ESCO_CERTIFICATIONS,
                     ESCO_CONTRACT_TYPES, HYBRID_SYSTEMS, OWNER_SECTORS, PA_ASSIMILABILE, PRIVATO_ASSIMILABILE, SUBJECT_KINDS, TIPO_OPERATORE,
                     fits_portal_decimals, hybrid_boiler_types, hybrid_heat_pump_types, spese_options)

YN = ("SI", "NO")
CHOICES = {
    "tipo_operatore": TIPO_OPERATORE, "soggetto.tipologia": SUBJECT_KINDS, "soggetto.assimilabile": PRIVATO_ASSIMILABILE,
    "soggetto.chi_ha_pagato": tuple(dict.fromkeys(o for k in SUBJECT_KINDS for o in spese_options(k))),
    # The owner's block on Dettagli Soggetto (a kind working for the owner, or a private holder), and an ESCo's own questions.
    "soggetto.proprietario.settore": OWNER_SECTORS, "soggetto.proprietario.assimilabile": tuple(dict.fromkeys(PA_ASSIMILABILE + PRIVATO_ASSIMILABILE)),
    "soggetto.certificazione_uni_cei": ("SI", "NO"),
    "esco.oltre_70kw": ("SI", "NO"), "esco.oltre_20m2": ("SI", "NO"), "esco.categoria": ESCO_CATEGORIES, "esco.certificazione": ESCO_CERTIFICATIONS,
    "esco.tipo_contratto": ESCO_CONTRACT_TYPES, "esco.durata_ok": ("SI", "NO"), "esco.mantenimento": ("SI", "NO"),
    "esco.multi_edificio": ("SI", "NO"), "esco.dettaglio_costi": ("SI", "NO"),
    "contatto.rappresentante_coincide": YN, "amministrativi.mandato": YN, "contatto.canale": ("PEC", "raccomandata A/R"),
    "soggetto.dimensione": DIMENSIONE_IMPRESA, "zona_climatica": tuple("ABCDEF"), "ambito": ("residenziale", "terziario"),
    "edificio.pa": YN, "edificio.comune_piccolo_o_pubblicistico": YN, "edificio.impianto_piu_edifici": YN,
    "edificio.ambito": ("residenziale", "terziario"),
    "edificio.categoria": tuple(dict.fromkeys(CATEGORIES_RESIDENZIALE + CATEGORIES_TERZIARIO)),
    "edificio.stato_catastale": ("Immobile accatastato", "Immobile destinato alla difesa nazionale non iscritto al catasto"),
    "edificio.relativo_a": ("Singola unità immobiliare", "Intero edificio", "Intero edificio in agglomerato di più edifici con unica centrale termica",
                            "Serra", "Edificio multiblocco edilizia pubblica popolare",
                            "Interventi su uno o più edificio e/o case isolate e impianto generazione centralizzato di potenza minima superiore a 1000 kWt"),
    "edificio.uso_dpr_412": ("Altro", "E.1(1)", "E.1(2)", "E.1(3)", "E.2", "E.3", "E.4(1)", "E.4(2)", "E.4(3)", "E.5", "E.6(1)", "E.6(2)", "E.6(3)", "E.7", "E.8"),
    "edificio.tipologia_edilizia": ("Edificio multipiano in linea", "Edificio multipiano a torre", "Edificio isolato monofamiliare",
                                    "Edificio isolato multifamiliare", "Edificio industriale/artigianale/commerciale", "Fabbricato rurale",
                                    "Unità immobiliare in edificio multipiano in linea", "Unità immobiliare in edificio multipiano a torre", "Altro"),
    "impianto_esistente.tipologia_impianto": ("Autonomo", "Centralizzato più edifici",
                                              "Centralizzato più unità immobiliari (appartamenti, singoli uffici)"),
    "impianto_esistente.terminali": ("Radiatori", "Ventilconvettori /split", "Termoconvettori", "Pavimento radiante", "Soffitto radiante",
                                     "Parete radiante", "Strisce radianti", "Bocchette aria", "Altro"),
    "impianto_esistente.acs": ("Stesso generatore del riscaldamento ambiente", "Caldaia dedicata", "Scaldacqua elettrico", "Altro",
                               "non presente", "Scaldacqua a gas"),
    "impianto_esistente.generatori.*.oggetto_di_intervento": YN,
    "impianto_esistente.generatori.*.tipologia": (
        "Generatore a combustione - tipo stufa o termocamino", "Generatore a combustione - tipo caldaia",
        "Generatore a combustione - tipo camino aperto", "Pompa di calore a compressione", "Pompa di calore ad assorbimento/adsorbimento",
        "Teleriscaldamento", "Cogenerazione", "Riscaldatori ad infrarossi", "Generatore d'aria calda", "Altro", "Scaldacqua elettrici", "Scaldacqua a gas"),
    "impianto_esistente.generatori.*.alimentazione": ("Gas naturale", "Gasolio", "Gpl", "Olio combustibile", "Carbone", "Biomasse",
                                                      "Biocombustibile", "Biogas", "Energia elettrica", "Recupero Termico"),
    "pdc.usi_specifici": YN, "pdc.causale_ok": YN, "pdc.contabilizzazione": YN,
    "pdc.uso_energia": ("Processi industriali", "Processi artigianali", "Processi agricoli", "Riscaldamento piscine", "Riscaldamento componenti dei centri benessere"),
    "pdc.emissione": ("Ventilconvettori", "Pannelli radianti", "Radiatori", "Aerotermi", "Altro", "Split"),
    "pdc.regolazione": ("Valvole termostatiche per singolo corpo scaldante",
                        "Altra regolazione di tipo modulante agente sulla portata del singolo corpo scaldante",
                        "Centraline o altro sistema di termoregolazione per singolo ambiente/locale", "Regolazione automatica a bordo macchina"),
    "pdc.iva_costo": ("Soggetti per cui l'IVA rappresenta un costo per l'importo complessivo",
                      "Soggetti per cui l'IVA non rappresenta un costo per l'importo complessivo"),
    "scaldacqua.iva_costo": ("Soggetti per cui l'IVA rappresenta un costo per l'importo complessivo",
                             "Soggetti per cui l'IVA non rappresenta un costo per l'importo complessivo"), "scaldacqua.causale_ok": YN,
    "biomassa.iva_costo": ("Soggetti per cui l'IVA rappresenta un costo per l'importo complessivo",
                           "Soggetti per cui l'IVA non rappresenta un costo per l'importo complessivo"), "biomassa.causale_ok": YN,
    "biomassa.usi_specifici": YN, "biomassa.centrale_teleriscaldamento": YN, "biomassa.strumenti_certificati": YN, "biomassa.contabilizzazione": YN,
    "biomassa.uso_energia": ("Processi industriali", "Processi artigianali", "Processi agricoli", "Riscaldamento piscine", "Riscaldamento componenti dei centri benessere"),
    "biomassa.emissione": ("Split", "Ventilconvettori", "Pannelli radianti", "Radiatori", "Aerotermi", "Altro"),
    "biomassa.regolazione": ("Valvole termostatiche per singolo corpo scaldante",
                             "Altra regolazione di tipo modulante agente sulla portata del singolo corpo scaldante",
                             "Centraline o altro sistema di termoregolazione per singolo ambiente/locale", "Regolazione automatica a bordo macchina"),
    "biomassa.generatori.*.prequalificato": YN, "biomassa.generatori.*.tipologia": ("Caldaia", "Stufa", "Termocamino"),
    "biomassa.generatori.*.alimentazione": ("Legna (ciocchi o tondelli)", "Cippato", "Pellet", "Sansa di oliva disoleata",
                                            "Biomassa di tipo no food (gusci di noci e nocciole, tutoli, vinacce, ecc.)",
                                            "Biomassa di tipo food (semi di cereali, ecc.)", "Altre biomasse combustibili"),
    "biomassa.generatori.*.rifiuti": YN, "biomassa.generatori.*.tipo_alimentazione": ("Manuale", "Automatica"), "biomassa.generatori.*.certificazione": YN,
    "solare.iva_costo": ("Soggetti per cui l'IVA rappresenta un costo per l'importo complessivo",
                         "Soggetti per cui l'IVA non rappresenta un costo per l'importo complessivo"), "solare.causale_ok": YN,
    "solare.usi_processo": YN, "solare.rete": YN, "solare.contabilizzazione": YN,
    "solare.uso_energia": ("Processi industriali", "Processi artigianali", "Processi agricoli", "Riscaldamento piscine", "Riscaldamento componenti dei centri benessere"),
    "solare.emissione": ("Ventilconvettori", "Pannelli radianti", "Radiatori", "Aerotermi", "Altro", "Split"),
    "solare.regolazione": ("Valvole termostatiche per singolo corpo scaldante",
                           "Altra regolazione di tipo modulante agente sulla portata del singolo corpo scaldante",
                           "Centraline o altro sistema di termoregolazione per singolo ambiente/locale", "Regolazione automatica a bordo macchina"),
    "solare.collettori.*.prequalificato": YN, "solare.collettori.*.solar_keymark": YN, "solare.collettori.*.solar_cooling": YN,
    "solare.collettori.*.circolazione": ("Circolazione naturale", "Circolazione forzata"),
    "solare.collettori.*.tipologia": ("Impianti solari termici factory made", "Piani", "Sottovuoto", "A concentrazione", "A tubi evacuati"),
    "solare.collettori.*.utilizzo": ("Solo acqua calda sanitaria", "Acqua calda sanitaria e riscaldamento", "Solo riscaldamento", "Calore di processo a bassa temperatura",
                                     "Calore di processo a media temperatura", "Teleriscaldamento", "Solar cooling a bassa temperatura", "Solar cooling a media temperatura"),
    "solare.collettori.*.integrativo": ("Caldaia", "Altro"), "solare.collettori.*.macchina": ("Assorbimento", "Adsorbimento", "DEC", "altro (specificare altro)"),
    "solare.collettori.*.installazione": ("Tetto piano", "Tetto a falde", "Facciata", "A terra", "Altro"),
    # Hybrids (III.B): the page's own component (portale.COMPONENT_LISTS), then its dialog's lists (CT3InterventoIbridiADModal v14).
    "ibrido.sistema": HYBRID_SYSTEMS, "ibrido.funzioni": COMPONENT_LISTS["Intervento Ibridi"]["La pompa di calore assolve alle funzioni in carico al generatore sostituito?"][0],
    "ibrido.vincoli": YN, "ibrido.usi_specifici": YN, "ibrido.causale_ok": YN, "ibrido.contabilizzazione": YN,
    "ibrido.uso_energia": COMPONENT_LISTS["Intervento Ibridi"]["Indicare l'uso dell'energia termica"][0],
    "ibrido.iva_costo": ("Soggetti per cui l'IVA rappresenta un costo per l'importo complessivo",
                         "Soggetti per cui l'IVA non rappresenta un costo per l'importo complessivo"),
    "ibrido.emissione": ("Ventilconvettori", "Pannelli radianti", "Radiatori", "Aerotermi", "Altro", "Split"),
    "ibrido.regolazione": ("Valvole termostatiche per singolo corpo scaldante",
                           "Altra regolazione di tipo modulante agente sulla portata del singolo corpo scaldante",
                           "Centraline o altro sistema di termoregolazione per singolo ambiente/locale", "Regolazione automatica a bordo macchina"),
    "ibrido.generatori.*.prequalificato": YN, "ibrido.generatori.*.inverter": YN, "ibrido.generatori.*.sistema_composto": YN,
    "ibrido.generatori.*.tipologia": hybrid_heat_pump_types(HYBRID_SYSTEMS[0]),
    "ibrido.generatori.*.denominazione": ("Split/Multisplit", "VRF/VRV", "Rooftop"),
    "ibrido.generatori.*.alimentazione": ("PdC elettrica", "PdC a gas", "PdC a gas ad assorbimento", "PdC a gas a motore endotermico"),
    "ibrido.generatori.*.caldaia": hybrid_boiler_types(HYBRID_SYSTEMS[0]),
    "teleriscaldamento.iva_costo": ("Soggetti per cui l'IVA rappresenta un costo per l'importo complessivo",
                                    "Soggetti per cui l'IVA non rappresenta un costo per l'importo complessivo"), "teleriscaldamento.causale_ok": YN,
    # Titolo II without dialogs (CT3Block1AD v2's lighting block, CT3Block2AD v3's two pages, unchanged in v4; filled live on D, 2026-12-05).
    "impianto_esistente.illuminazione.tipologia": ("ad incandescenza alogene", "fluorescenti lineari", "fluorescenti compatte", "a vapori di mercurio ad alta pressione",
                                                   "a ioduri metallici", "a vapori di sodio a bassa pressione", "a vapori di sodio ad alta pressione", "ad induzione", "LED", "Altro"),
    "relamping.tipologia": ("A Led", "Ad alta efficienza"), "relamping.uso": ("illuminazione d'interni", "pertinenze esterne", "Entrambi (interno/esterno)"),
    "relamping.prodotto_ue": YN, "relamping.causale_ok": YN,
    "relamping.iva_costo": ("Soggetti per cui l'IVA rappresenta un costo per l'importo complessivo",
                            "Soggetti per cui l'IVA non rappresenta un costo per l'importo complessivo"),
    "bacs.classe_b": YN, "bacs.prodotto_ue": YN, "bacs.causale_ok": YN,
    "bacs.sistemi": ("sistema di climatizzazione invernale", "sistema di raffrescamento", "sistema di produzione di acs", "sistema di ventilazione",
                     "sistema di illuminazione", "altro(specificare)"),
    "bacs.iva_costo": ("Soggetti per cui l'IVA rappresenta un costo per l'importo complessivo",
                       "Soggetti per cui l'IVA non rappresenta un costo per l'importo complessivo"),
    # Section 1's envelope records (CT3Anagrafica{Coperture,Solaio,Parete,Chiusura}Modal v5, read 2026-11-29) and II.D nZEB with its APE & DE step
    # (CT3Block2AD v4). Not filled on screen by the filler yet.
    "involucro_esistente.piu_tipologie_copertura": YN,
    "involucro_esistente.coperture.*.oggetto_di_intervento": YN, "involucro_esistente.coperture.*.tipologia": ("A falde", "Piana", "Altro"),
    "involucro_esistente.solai.*.oggetto_di_intervento": YN, "involucro_esistente.solai.*.tipologia_solaio": ("Solaio contro-terra", "Solaio interpiano"),
    "involucro_esistente.solai.*.tipo": ("Solaio in legno", "Solaio in cls con travetti", "Solaio continuo in cemento armato",
                                         "Solaio su travi in acciaio e pannelli armati in cls", "Altro"),
    "involucro_esistente.pareti.*.oggetto_di_intervento": YN,
    "involucro_esistente.pareti.*.orientamento": ("Nord", "N-N-E", "Nord-Est", "E-N-E", "Est", "E-S-E", "Sud-Est", "S-S-E", "Sud", "S-S-O", "Sud-Ovest", "O-S-O",
                                                  "Ovest", "O-N-O", "Nord-Ovest", "N-N-O"),
    "involucro_esistente.pareti.*.tipologia": ("Muratura in pietra", "Muratura in pietra con rivestimento", "Muratura in mattoni", "Muratura in mattoni con intercapedine",
                                               "Muratura in mattoni con facciata ventilata", "Pannelli strutturali armati", "Murature a blocchi di cls",
                                               "Stutture prefabbricate", "Strutture in legno", "Strutture in acciaio", "Altro"),  # (sic, "Stutture")
    "involucro_esistente.pareti.*.separazione": ("Ambiente esterno", "Locale interno non climatizzato"),
    "involucro_esistente.chiusure.*.oggetto_di_intervento": YN, "involucro_esistente.chiusure.*.intervento": ("Serramenti", "Schermature", "Entrambi"),
    "involucro_esistente.chiusure.*.telaio": ("Legno", "Legno-alluminio", "Alluminio senza taglio termico", "Alluminio con taglio termico", "PVC", "Altro", "Misto"),
    "involucro_esistente.chiusure.*.vetro": ("Vetro singolo", "Vetro doppio", "Vetro triplo", "Misto"),
    "nzeb.nzeb": YN, "nzeb.demolizione": YN, "nzeb.ape_nzeb": YN, "nzeb.prodotto_ue": YN, "nzeb.causale_ok": YN, "nzeb.iva_costo": ("Soggetti per cui l'IVA rappresenta un costo per l'importo complessivo", "Soggetti per cui l'IVA non rappresenta un costo per l'importo complessivo"),
    "ape_de.diagnosi_pre": YN, "ape_de.ape_post": YN, "ape_de.causale_ok": YN, "ape_de.iva_costo": ("Soggetti per cui l'IVA rappresenta un costo per l'importo complessivo", "Soggetti per cui l'IVA non rappresenta un costo per l'importo complessivo"),
    # II.A, II.B, II.C (CT3Block2AD v4's pages, the accesso-diretto dialogs read on 2026-11-29). A post-works floor's or wall's "Altro" opens no field to say
    # which: not offered here. Not filled on screen by the filler yet.
    "involucro.requisito": ("Rispetto valori trasmittanza termica U per singolo componente edilizio",
                            "Miglioramento dell'indice di prestazione energetica (EPi) almeno del 50% rispetto al valore precedente"),
    "involucro.copertura.prodotto_ue": YN, "involucro.solaio.prodotto_ue": YN, "involucro.parete.prodotto_ue": YN, "involucro.causale_ok": YN,
    "involucro.iva_costo": ("Soggetti per cui l'IVA rappresenta un costo per l'importo complessivo", "Soggetti per cui l'IVA non rappresenta un costo per l'importo complessivo"),
    "involucro.copertura.isolamento": ("Isolamento esterno", "Isolamento interno/intercapedine", "Copertura ventilata"),
    "involucro.copertura.estensione": ("Intervento su intera struttura", "Intervento parziale struttura"),
    "involucro.solaio.estensione": ("Intervento su intera struttura", "Intervento parziale struttura"),
    "involucro.parete.estensione": ("Intervento su intera struttura", "Intervento parziale struttura"),
    "involucro.solaio.isolamento": ("Interno/Intercapedine", "Esterno"), "involucro.parete.isolamento": ("Interno/Intercapedine", "Esterno", "Parete Ventilata"),
    "involucro.solaio.tipo_pavimento": ("Solaio in legno", "Solaio in cls con travetti", "Solaio continuo in cemento armato",
                                       "Solaio su travi in acciaio e pannelli armati in cls"),
    "involucro.parete.tipologia": ("Muratura in pietra", "Muratura in pietra con rivestimento", "Muratura in mattoni", "Muratura in mattoni con intercapedine",
                                   "Muratura in mattoni con facciata ventilata", "Pannelli strutturali armati", "Murature a blocchi di cls",
                                   "Stutture prefabbricate", "Strutture in legno", "Strutture in acciaio"),  # (sic, "Stutture")
    "involucro.parete.orientamento": ("Nord", "N-N-E", "Nord-Est", "E-N-E", "Est", "E-S-E", "Sud-Est", "S-S-E", "Sud", "S-S-O", "Sud-Ovest", "O-S-O",
                                      "Ovest", "O-N-O", "Nord-Ovest", "N-N-O"),
    "involucro.copertura.isolanti.*.materiale": ("Lana di roccia", "EPS", "XPS", "Fibra di legno", "Lana di vetro", "Argilla espansa", "Vermiculite",
                                                 "Poliuretano espanso", "Perlite", "Sughero", "Polistirolo", "Altro"),
    "involucro.parete.isolanti.*.materiale": ("Lana di roccia", "EPS", "XPS", "Fibra di legno", "Lana di vetro", "Argilla espansa", "Vermiculite",
                                              "Poliuretano espanso", "Perlite", "Sughero", "Polistirolo", "Altro"),
    "serramenti.congiunta": YN, "serramenti.causale_ok": YN, "serramenti.iva_costo": ("Soggetti per cui l'IVA rappresenta un costo per l'importo complessivo", "Soggetti per cui l'IVA non rappresenta un costo per l'importo complessivo"),
    "serramenti.nuovo.telaio": ("Legno", "Legno-alluminio", "Alluminio METALLO INTERO o METALLO NO TAGLIO TERMICO", "Alluminio con taglio termico", "PVC", "Altro"),
    "serramenti.nuovo.vetro": ("Vetro singolo", "Vetro doppio", "Vetro triplo", "Altro"),
    "serramenti.nuovo.caratteristiche": ("Basso emissivo", "Basso emissivo + Argon", "Selettivo/filtro solare", "Con Argon", "Altro"),
    "serramenti.nuovo.prodotto_ue": YN,
    "schermature.causale_ok": YN, "schermature.chiusure_conformi": YN, "schermature.iva_costo": ("Soggetti per cui l'IVA rappresenta un costo per l'importo complessivo", "Soggetti per cui l'IVA non rappresenta un costo per l'importo complessivo"),
    "schermature.nuova.tipologia": ("Sistemi fissi", "Sistemi mobili", "Sistemi automatici", "Sistemi di filtrazione solari selettive non riflettenti",
                                    "Sistemi di filtrazione solari selettive riflettenti"),
    "schermature.nuova.orientamento": ("EST SUD EST", "SUD EST", "SUD SUD EST", "SUD", "SUD SUD OVEST", "SUD OVEST", "OVEST SUD OVEST", "OVEST"),
    "schermature.nuova.prodotto_ue": YN, "schermature.nuova.meccanismi": YN,
    # III.G (CT3Block2AD v4 "Microcogenerazione", CT3InterventoMicroCogADModal v5, read on M): the "Altro" fuel opens no field to say which, so
    # case_problems refuses it.
    "microcogenerazione.sostituzione_funzionale": YN, "microcogenerazione.usi_specifici": YN, "microcogenerazione.causale_ok": YN,
    "microcogenerazione.uso_energia": ("Processi industriali", "Processi artigianali", "Processi agricoli", "Riscaldamento piscine",
                                       "Riscaldamento componenti dei centri benessere"),
    "microcogenerazione.iva_costo": ("Soggetti per cui l'IVA rappresenta un costo per l'importo complessivo", "Soggetti per cui l'IVA non rappresenta un costo per l'importo complessivo"),
    "microcogenerazione.generatori.*.rinnovabile": YN, "microcogenerazione.generatori.*.copertura": YN,
    "microcogenerazione.generatori.*.alimentazione": ("Biomasse", "Biogas", "Bioliquidi", "Altro (specificare altro max 30 caratteri)"),
    # II.G and II.H (CT3Block2AD v4; CT3InterventoColonnineADModal v8, CT3InterventoHFTVADModalModuli v4, …ModalInverter v5; read 2026-11-29). The
    # register's b) and c) are written as a) was read (only a) was seen whole); module type "Altro (30 caratteri)" opens a field never seen.
    "colonnine.utenze": ("Bassa tensione", "Media tensione"), "colonnine.destinazione_pubblica": YN, "colonnine.pod_dedicato": YN, "colonnine.causale_ok": YN,
    "colonnine.iva_costo": ("Soggetti per cui l'IVA rappresenta un costo per l'importo complessivo", "Soggetti per cui l'IVA non rappresenta un costo per l'importo complessivo"),
    "colonnine.colonnine.*.connessione": ("Monofase", "Trifase"), "colonnine.colonnine.*.prequalificato": YN,
    "fotovoltaico.autoconsumo": YN, "fotovoltaico.accumulo": YN, "fotovoltaico.componenti_nuovi_ce": YN, "fotovoltaico.causale_ok": YN,
    "fotovoltaico.iva_costo": ("Soggetti per cui l'IVA rappresenta un costo per l'importo complessivo", "Soggetti per cui l'IVA non rappresenta un costo per l'importo complessivo"),
    "fotovoltaico.moduli.*.registro": ("NO", "Si, a quello di cui il comma 1, lettera a)", "Si, a quello di cui il comma 1, lettera b)",
                                       "Si, a quello di cui il comma 1, lettera c)"),
    "fotovoltaico.moduli.*.tipologia": ("Monocristallini", "Policristallini", "Film Sottile", "Altro (30 caratteri)"),
    "fotovoltaico.moduli.*.garanzia_90": YN, "fotovoltaico.moduli.*.inverter.*.efficienza_97": YN,
    "scaldacqua.generatori.*.prequalificato": YN, "scaldacqua.generatori.*.classe": ("A", "A+", "A++", "A+++"),
    "scaldacqua.generatori.*.tipo": ("Split (con unità esterna)", "Monoblocco"),
    "pdc.generatori.*.prequalificato": YN, "pdc.generatori.*.inverter": YN,
    "pdc.generatori.*.alimentazione": ("PdC elettrica", "PdC a gas", "PdC a gas ad assorbimento", "PdC a gas a motore endotermico"),
    "pdc.generatori.*.denominazione": ("Split/Multisplit", "Fixed double duct", "VRF/VRV", "Rooftop"),
    "pdc.generatori.*.tipologia": ("Aria/aria", "Acqua/aria", "Aria/acqua", "Acqua/acqua", "Aria/acqua a bassa temperatura",
                                   "Acqua/acqua a bassa temperatura", "Salamoia/aria", "Salamoia/acqua", "Salamoia/acqua a bassa temperatura"),
}
# path -> (above, up to): a value outside is a slip (a comma lost, a unit changed), not a real one.
NUMBERS = {
    "scaldacqua.costo_totale": (0, 10_000_000), "scaldacqua.imponibile": (0, 10_000_000), "scaldacqua.iva": (Decimal("-0.01"), 10_000_000),
    "scaldacqua.generatori.*.potenza_kw": (0, 2000), "scaldacqua.generatori.*.accumulo_l": (0, 100_000), "scaldacqua.generatori.*.spesa": (0, 10_000_000),
    "edificio.superficie_utile_m2": (0, 1_000_000), "edificio.volume_netto_m3": (0, 5_000_000),
    "impianto_esistente.generatori.*.potenza_utile_kw": (0, 5000), "impianto_esistente.generatori.*.potenza_nominale_kw": (0, 5000),
    "pdc.temperatura": (10, 100), "pdc.spesa_ammissibile": (0, 10_000_000), "pdc.costo_totale": (0, 10_000_000),
    "pdc.imponibile": (0, 10_000_000), "pdc.iva": (Decimal("-0.01"), 10_000_000), "pdc.generatori.*.potenza_kw": (0, 2000),
    "pdc.generatori.*.scop": (1, 10), "pdc.generatori.*.cop": (1, 10),
    "biomassa.temperatura": (10, 100), "biomassa.costo_totale": (0, 10_000_000), "biomassa.imponibile": (0, 10_000_000), "biomassa.iva": (Decimal("-0.01"), 10_000_000),
    "biomassa.generatori.*.potenza_kw": (0, 2000), "biomassa.generatori.*.rendimento": (50, 100), "biomassa.generatori.*.accumulo_dm3_kw": (0, 1000),
    "biomassa.generatori.*.pp": (Decimal("-0.01"), 1000), "biomassa.generatori.*.co": (Decimal("-0.01"), 10_000), "biomassa.generatori.*.cot": (Decimal("-0.01"), 10_000),
    "biomassa.generatori.*.nox": (Decimal("-0.01"), 10_000),
    "solare.quota_oltre_minimi": (Decimal("-0.01"), 1000), "solare.temperatura": (10, 200), "solare.costo_totale": (0, 10_000_000),
    "solare.imponibile": (0, 10_000_000), "solare.iva": (Decimal("-0.01"), 10_000_000),
    **{f"solare.collettori.*.{k}": (0, 100_000) for k in ("area_m2", "apertura_m2", "area_impianto_m2", "accumulo_l", "accumulo_caldo_l", "accumulo_freddo_l")},
    **{f"solare.collettori.*.{k}": (0, 1_000_000) for k in ("potenza_termica_kw", "potenza_frigorifera_kw", "volumi_aria")},
    **{f"solare.collettori.*.{k}": (0, 10_000_000) for k in ("qcol", "qsol", "ql", "spesa")},
    "ibrido.temperatura": (10, 100), "ibrido.costo_totale": (0, 10_000_000), "ibrido.imponibile": (0, 10_000_000), "ibrido.iva": (Decimal("-0.01"), 10_000_000),
    "ibrido.generatori.*.potenza_kw": (0, 2000), "ibrido.generatori.*.scop": (1, 10), "ibrido.generatori.*.efficienza_stagionale": (50, 500),
    "ibrido.generatori.*.gwp": (Decimal("-0.01"), 5000), "ibrido.generatori.*.caldaia_kw": (0, 5000), "ibrido.generatori.*.rendimento": (50, 120),
    # A substation of 0 or 5000 kW said nothing in the dialog (M): the bounds are the code's, as the others'.
    "teleriscaldamento.potenza_kw": (0, 5000), "teleriscaldamento.spesa_ammissibile": (0, 10_000_000), "teleriscaldamento.costo_totale": (0, 10_000_000),
    "teleriscaldamento.imponibile": (0, 10_000_000), "teleriscaldamento.iva": (Decimal("-0.01"), 10_000_000),
    "impianto_esistente.illuminazione.esistente_kw": (0, 100_000), "impianto_esistente.illuminazione.minima_kw": (0, 100_000),
    "relamping.superficie_interna_m2": (0, 1_000_000), "relamping.superficie_esterna_m2": (0, 2_000_000), "relamping.potenza_kw": (0, 100_000),
    "relamping.indice_resa_interna": (0, 100), "relamping.indice_resa_esterna": (0, 100), "relamping.efficienza_lm_w": (0, 300),
    "relamping.costo_totale": (0, 10_000_000), "relamping.imponibile": (0, 10_000_000), "relamping.iva": (Decimal("-0.01"), 10_000_000),
    "bacs.costo_totale": (0, 10_000_000), "bacs.imponibile": (0, 10_000_000), "bacs.iva": (Decimal("-0.01"), 10_000_000),
    **{f"involucro_esistente.{kind}.*.{k}": rng for kind in ("solai", "pareti", "coperture.*.dettagli")
       for k, rng in (("spessore_cm", (0, 1000)), ("superficie_m2", (0, 1_000_000)), ("trasmittanza", (0, 10)))},
    "involucro_esistente.chiusure.*.larghezza_cm": (0, 10_000), "involucro_esistente.chiusure.*.altezza_cm": (0, 10_000), "involucro_esistente.chiusure.*.trasmittanza": (0, 10),
    "nzeb.quota_acs_rinnovabile": (Decimal("-0.01"), 100), "nzeb.quota_rinnovabile": (Decimal("-0.01"), 100), "nzeb.superficie_post_m2": (0, 1_000_000),
    "nzeb.volume_post_m3": (0, 5_000_000), "nzeb.costo_totale": (0, 100_000_000), "nzeb.imponibile": (0, 100_000_000), "nzeb.iva": (Decimal("-0.01"), 100_000_000),
    "ape_de.epgl_ante": (0, 10_000), "ape_de.epgl_post": (0, 10_000), "ape_de.costo_diagnosi": (0, 1_000_000), "ape_de.costo_ape": (0, 1_000_000),
    "ape_de.imponibile": (0, 2_000_000), "ape_de.iva": (Decimal("-0.01"), 2_000_000),
    "involucro.epi_ante": (0, 10_000), "involucro.epi_post": (0, 10_000), "involucro.costo_totale": (0, 100_000_000), "involucro.imponibile": (0, 100_000_000),
    "involucro.iva": (Decimal("-0.01"), 100_000_000),
    **{f"involucro.{k}.{n}": (0, 1_000_000) for k in ("solaio", "parete") for n in ("spessore_cm", "superficie_m2")},
    **{f"involucro.{k}.{n}": (0, 10) for k in ("solaio", "parete") for n in ("trasmittanza",)},
    **{f"involucro.{k}.spesa": (0, 100_000_000) for k in ("copertura", "solaio", "parete")},
    "involucro.copertura.falde.*.spessore_cm": (0, 1000), "involucro.copertura.falde.*.superficie_m2": (0, 1_000_000), "involucro.copertura.falde.*.trasmittanza": (0, 10),
    **{f"involucro.{k}.isolanti.*.{n}": r for k in ("copertura", "parete") for n, r in (("spessore_cm", (0, 1000)), ("trasmittanza", (0, 10)))},
    "serramenti.nuovo.altezza_cm": (0, 10_000), "serramenti.nuovo.larghezza_cm": (0, 10_000), "serramenti.nuovo.trasmittanza": (0, 10),
    "serramenti.nuovo.spesa": (0, 10_000_000), "serramenti.costo_totale": (0, 10_000_000), "serramenti.imponibile": (0, 10_000_000), "serramenti.iva": (Decimal("-0.01"), 10_000_000),
    "schermature.nuova.estensione_m2": (0, 1_000_000), "schermature.nuova.gtot": (0, 1), "schermature.nuova.spesa": (0, 10_000_000),
    "schermature.costo_totale": (0, 10_000_000), "schermature.imponibile": (0, 10_000_000), "schermature.iva": (Decimal("-0.01"), 10_000_000),
    "microcogenerazione.costo_totale": (0, 10_000_000), "microcogenerazione.imponibile": (0, 10_000_000), "microcogenerazione.iva": (Decimal("-0.01"), 10_000_000),
    "microcogenerazione.generatori.*.potenza_kwe": (0, 1000), "microcogenerazione.generatori.*.pes": (-100, 100),
    "microcogenerazione.generatori.*.spesa": (0, 10_000_000),
    "colonnine.costo_totale": (0, 10_000_000), "colonnine.imponibile": (0, 10_000_000), "colonnine.iva": (Decimal("-0.01"), 10_000_000),
    "colonnine.colonnine.*.potenza_kw": (0, 10_000), "colonnine.colonnine.*.spesa": (0, 10_000_000),
    "fotovoltaico.potenza_disponibile_kw": (0, 100_000), "fotovoltaico.capacita_accumulo_kwh": (0, 100_000), "fotovoltaico.spesa_accumulo": (0, 10_000_000),
    "fotovoltaico.imponibile": (0, 10_000_000), "fotovoltaico.iva": (Decimal("-0.01"), 10_000_000),
    "fotovoltaico.moduli.*.potenza_w": (0, 5000), "fotovoltaico.moduli.*.resistenza_pa": (0, 100_000), "fotovoltaico.moduli.*.spesa": (0, 10_000_000),
    "fotovoltaico.moduli.*.coefficiente": (-5, 5), "fotovoltaico.moduli.*.inverter.*.potenza_kw": (0, 10_000),
    "impianto_esistente.acs_potenza_kw": (0, 5000), "impianto_esistente.acs_potenza_elettrica_kw": (0, 5000), "pdc.generatori.*.efficienza_stagionale": (50, 500), "pdc.generatori.*.gwp": (Decimal("-0.01"), 5000),
}
WHOLE = {"edificio.numero_edifici": (1, 5), "pdc.quota_altri_usi": (0, 100), "ibrido.quota_altri_usi": (0, 100), "biomassa.quota_altri_usi": (0, 100), "solare.quota_altri_usi": (0, 100), "microcogenerazione.quota_altri_usi": (0, 100), "colonnine.colonnine.*.punti": (1, 999), "fotovoltaico.moduli.*.numero": (1, 999_999),
         "fotovoltaico.moduli.*.inverter.*.numero": (1, 9999),
         "solare.collettori.*.numero": (1, 99_999), "solare.collettori.*.numero_impianti": (1, 99_999), "solare.collettori.*.collettori_per_impianto": (1, 999), "impianto_esistente.acs_anno": (1850, None), "impianto_esistente.acs_numero": (1, 999),
         "edificio.numero_sub": (1, 999), "involucro_esistente.chiusure.*.numero": (1, 99_999), "serramenti.nuovo.numero": (1, 99_999), "schermature.nuova.classe": (0, 5), "edificio.anno_realizzazione": (1000, None), "impianto_esistente.generatori.*.anno": (1850, None)}  # None: this year
DATES = ("edificio.data_accatastamento", "contatto.data_nascita", "pdc.fine_lavori", "pdc.ultimo_pagamento", "scaldacqua.fine_lavori", "scaldacqua.ultimo_pagamento",
         "ibrido.fine_lavori", "ibrido.ultimo_pagamento", "biomassa.fine_lavori", "biomassa.ultimo_pagamento", "solare.fine_lavori", "solare.ultimo_pagamento", "teleriscaldamento.fine_lavori", "teleriscaldamento.ultimo_pagamento", "teleriscaldamento.data_allaccio",
         "relamping.fine_lavori", "relamping.ultimo_pagamento", "bacs.fine_lavori", "bacs.ultimo_pagamento", "nzeb.fine_lavori", "nzeb.ultimo_pagamento", "involucro.fine_lavori", "involucro.ultimo_pagamento", "serramenti.fine_lavori", "serramenti.ultimo_pagamento",
         "schermature.fine_lavori", "schermature.ultimo_pagamento",
         "microcogenerazione.fine_lavori", "microcogenerazione.ultimo_pagamento",
         "colonnine.fine_lavori", "colonnine.ultimo_pagamento", "fotovoltaico.fine_lavori", "fotovoltaico.ultimo_pagamento")
EMAILS = ("contatto.referente.email", "amministrativi.referente.email", "contatto.pec")
LETTERS = ("edificio.regione", "edificio.provincia", "edificio.comune", "contatto.referente.nome", "contatto.referente.cognome",
           "amministrativi.referente.nome", "amministrativi.referente.cognome")
PHONES = ("contatto.referente.cellulare", "amministrativi.referente.cellulare")


def pattern(path):
    return ".".join("*" if p.isdigit() else p for p in path.split("."))


def canonical(path, value):
    """The portal's own spelling when only the form differs (case, spaces, "A/2" for "A2"); else the value as it is."""
    if path == "edificio.codice_comune" and isinstance(value, str):
        return value.upper()
    options = CHOICES.get(pattern(path))
    if not options or not isinstance(value, str):
        return value
    key = lambda s: re.sub(r"\s+", " ", s).strip().lower()  # noqa: E731
    v = key(value)
    if path == "edificio.categoria":
        m = re.fullmatch(r"([a-e])\s*/?\s*0?(\d{1,2})", v)
        v = f"{m.group(1)}{m.group(2)}" if m else v
    return next((o for o in options if key(o) == v), value)


def refused(path, value, source="", today=None):
    """A value in the right form that the portal doesn't take, or that can't be right though the person gave it: what to tell
    them (Italian), or None. Nothing here is for the code to fix."""
    p = pattern(path)
    text = str(value)
    if p == "edificio.categoria" and re.fullmatch(r"[A-E]\d{1,2}", text) and value not in CHOICES[p]:
        return f"La categoria {text} non è tra quelle che il portale offre."
    if p == "edificio.numero_sub" and text == "0":
        return "Il numero di subalterni deve essere almeno 1."
    if p in NUMBERS and re.fullmatch(r"-?\d+\.\d{3,}", text) and not isinstance(value, bool) and not (isinstance(value, str) and source.strip().lower() != "tecnico"):
        return f"Il valore {text.replace('.', ',')} ha più di due decimali: il portale li taglia."
    if source.strip().lower() == "tecnico" and (p in NUMBERS or p in WHOLE or p in DATES or p in EMAILS or p in PHONES) and wrong_form(path, value, today):
        return "Un valore che mi hai dato non sembra possibile" + (f": {text}." if p not in EMAILS + PHONES else " (un contatto).")
    return None


def wrong_form(path, value, today=None):
    """Why this value can't be used as written (for the code's eyes), or None: a label the portal doesn't offer, a number, a date,
    a year, an e-mail or a phone that can't be one."""
    today = today or date.today()
    p = pattern(path)
    if not isinstance(value, (str, int, float)) or isinstance(value, bool):
        return f"{path}: {type(value).__name__}: write one plain value"
    if p in CHOICES:
        return None if value in CHOICES[p] else f"{path}: {value!r} is not one of the portal's labels: {' | '.join(CHOICES[p])}"
    if p in NUMBERS:
        # As text "10.000" could be ten or ten thousand: two decimals at most. (A JSON number can't be that.)
        if not re.fullmatch(r"-?\d+(\.\d{1,2})?" if isinstance(value, str) else r"-?\d+(\.\d+)?", str(value)):
            return f"{path}: {value!r}: write a plain number with a dot for decimals (9090.91), no thousands separator"
        if len(str(value)) > 15:
            return f"{path}: {str(value)[:15]}… can't be right"
        if not fits_portal_decimals(value):
            return f"{path}: {value!r}: the portal keeps two decimals"
        low, high = NUMBERS[p]
        return None if low < Decimal(str(value)) <= high else f"{path}: {value!r} can't be right (above {low}, up to {high})"
    if p in WHOLE:
        low, high = WHOLE[p]
        ok = re.fullmatch(r"\d{1,6}", str(value)) and low <= int(value) <= (high or today.year)
        return None if ok else f"{path}: {value!r}: a whole number, {low} to {high or today.year}"
    if p in DATES:
        try:
            if not re.fullmatch(r"\d{2}-\d{2}-\d{4}", str(value)):
                raise ValueError
            day = datetime.strptime(str(value), "%d-%m-%Y").date()
        except ValueError:
            return f"{path}: {value!r}: a real day, written gg-mm-aaaa"
        # (the works' end and the last payment in the future are the professional's to know: case_problems says it)
        if p in DATES[:2] and not date(1700, 1, 1) <= day <= today:
            return f"{path}: {value!r}: not a past date"
        return None
    if p in EMAILS:
        return None if re.fullmatch(r"[\w.+'-]+@[\w-]+(\.[\w-]+)+", str(value)) else f"{path}: not an e-mail address"
    if p in PHONES:
        return None if re.fullmatch(r"\+?\d{9,15}", re.sub(r"[\s./()-]", "", str(value))) else f"{path}: not a phone number"
    if p in LETTERS:
        return None if re.fullmatch(r"[^\W\d_][^\d_]*", str(value)) else f"{path}: a name is letters"
    if p in ("edificio.foglio", "edificio.particella"):
        from edificio import CADASTRE  # (edificio imports caso_pdc, which imports this file)
        return None if re.fullmatch(CADASTRE[p.split(".")[1]], str(value)) else f"{path}: digits or letters, not zero, 10 (foglio) or 5 (particella) at most"
    if p == "edificio.sub" and "," in str(value):
        return f"{path}: separate them with ';'"
    return None
