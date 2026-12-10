# GSE in un minuto

Prepara sul Portaltermico del GSE la bozza di una richiesta del Conto Termico 3.0 (accesso diretto, lavori conclusi), dai documenti del tuo cliente. Si ferma
dove comincia la tua parte: il codice fiscale del cliente, i dati bancari, le dichiarazioni, la DSAN, gli allegati, la
firma e l'invio. Claude non spunta mai una dichiarazione, non firma e non invia. Gratuito e open source.

> **Per chi queste richieste le presenta già.** GSE in un minuto compila: non è una consulenza e non decide al posto
> tuo. Claude può sbagliare, e il controllo finale è tuo. Se non sai riconoscere un errore in una richiesta del Conto
> Termico, non usarlo. È uno strumento indipendente: non è del GSE, né collegato al GSE.

## Cosa copre, e cosa no

Per ora solo il **Conto Termico 3.0 (accesso diretto, lavori conclusi)**, con questi interventi:

- III.A pompe di calore elettriche
- III.B sistemi ibridi «factory made» e bivalenti, con pompa di calore elettrica e caldaia a gas
- III.C generatori a biomassa (caldaie, stufe, termocamini)
- III.D collettori solari termici, anche con solar cooling
- III.E scaldacqua a pompa di calore
- III.F allaccio al teleriscaldamento
- III.G microcogenerazione da fonti rinnovabili
- II.A isolamento di coperture, pavimenti e pareti
- II.B sostituzione di serramenti
- II.C schermature solari
- II.D trasformazione in edificio a energia quasi zero (nZEB)
- II.E illuminazione efficiente
- II.F building automation (BACS)
- II.G colonnine di ricarica, insieme a una pompa di calore
- II.H fotovoltaico e accumulo, insieme a una pompa di calore

Per il Soggetto Responsabile: un soggetto privato per sé, proprietario o detentore; oppure una ESCO, una comunità energetica, una configurazione di autoconsumo o un soggetto dell'art. 13 che lavora per conto del proprietario.

Non copre: una Pubblica Amministrazione o un ente del Terzo Settore come Soggetto Responsabile; un'impresa (serve la valutazione preliminare prima dei lavori); l'accesso a prenotazione e la valutazione delle diagnosi energetiche; chi lavora per conto del detentore; gli altri servizi del GSE (Conto Energia, ritiro dedicato, comunità energetiche, certificati bianchi e gli altri). Per un caso fuori da questi Claude ti dice subito che non è coperto, e perché, e non apre
nulla.

**Coperto** vuol dire: ogni scelta che GSE in un minuto compila è stata compilata sul Portaltermico vero, con edifici e
dati inventati, rileggendo ogni valore e l'incentivo calcolato dal portale. Nessuna richiesta reale è ancora stata
inviata con GSE in un minuto. Il dettaglio, scelta per scelta, è
[nell'elenco delle scelte provate](https://github.com/liammaher/gse-in-un-minuto/blob/main/ready.md).

## Installazione

Nell'app Claude per computer, senza terminale:

1. Apri **Personalizzazione** (Customize) e la scheda **Plugin**.
2. Clicca **Aggiungi** (Add), poi **Aggiungi marketplace** (Add marketplace) e **Aggiungi da un repository**
   (Add from a repository), scrivi `liammaher/gse-in-un-minuto` nella casella, scegline la voce nell'elenco sotto e
   clicca **Sincronizza** (Sync).
3. Cerca **gse in un minuto** nella casella di ricerca dei plugin e clicca **+** (Add).
4. Per aggiornarlo (GSE in un minuto cambia quando cambia il portale): **Aggiungi** → **Gestisci marketplace**
   (Manage marketplaces) → **⋯** accanto a gse-in-un-minuto → **Verifica aggiornamenti** (Check for updates). Fallo
   ogni tanto e prima di una richiesta importante.

Tra parentesi i nomi dell'app in inglese. Con Claude Code nel terminale basta una riga:

```
/plugin install gse-in-un-minuto --marketplace liammaher/gse-in-un-minuto
```

Serve Python 3 sul computer: su un Mac che non lo ha, alla prima richiesta
macOS propone di installare gli strumenti per sviluppatori di Apple, che lo contengono; accetta. Su Windows installalo
da python.org.

## Come si usa

1. Metti i documenti di ogni lavoro in una cartella: visura, schede tecniche, foto delle targhe, libretto d'impianto,
   fatture, bonifici, dichiarazione di conformità, asseverazioni. Apri nell'app quella cartella. I documenti non si
   toccano: Claude non li sposta e non li rinomina; i suoi file di lavoro stanno in una sottocartella,
   «gse-in-un-minuto», che puoi cancellare a lavoro finito.
2. Scrivi una riga: «Prepara il Conto Termico per la pompa di calore dei Rossi». Se vuoi solo sapere cosa legge Claude
   dai documenti e cosa manca, senza aprire il portale, scrivi «solo un controllo».
3. Claude risponde con un solo messaggio: cosa ha letto e cosa manca. Le domande con poche risposte possibili le
   scegli con un clic; se mancano più di otto dati, li trovi in un file da compilare. Poi un riepilogo breve da confermare
   con un «sì»: quello che decide la richiesta, con il documento da cui viene, e quello che Claude propone. Il resto lo
   leggi scrivendo «dettagli».
4. Accedi con SPID nel browser dell'app (non in Chrome) e scrivi a Claude «fatto». Prima di salvare l'edificio e prima
   di creare la richiesta Claude ti chiede un «sì». Quando il portale chiede il codice fiscale del cliente o l'IBAN, li
   scrivi tu e poi scrivi «fatto».
5. Quando la bozza è pronta, Claude ti scrive cosa controllare e cosa resta a te sul portale: le dichiarazioni, la DSAN,
   gli allegati, la firma e l'invio. L'elenco degli allegati da avere pronti te lo dà se scrivi «allegati».

## Dove vanno i dati dei tuoi clienti

Claude legge i documenti nella conversazione: i loro dati (anche codici fiscali e IBAN scritti nei documenti) passano
dall'app Claude, e quelli che servono vanno sul portale del GSE. Codice fiscale del cliente, dati bancari, SPID e
password non li scrive mai Claude. Sul tuo computer restano solo i file di lavoro nella sottocartella «gse-in-un-minuto» del
lavoro. Sei titolare del trattamento dei dati dei tuoi clienti: valuta tu se e come usare l'app Claude per questo, e
nelle impostazioni dell'app spegni «Aiuta a migliorare Claude» se non vuoi che le conversazioni siano usate per
addestrare i modelli.

## Prima di usarlo

- GSE in un minuto non è del GSE e non è approvato dal GSE: il nome del GSE indica solo il portale su cui lavora.
- Compila una bozza: non è una consulenza tecnica, fiscale o legale. Le regole citate vengono dalle Regole Applicative
  del Conto Termico 3.0, con il loro riferimento; ciò che non viene da lì, Claude lo dice.
- Ogni tecnico usa il proprio accesso al GSE. Le credenziali non si condividono, e Claude non le vede.

Qualcosa non funziona? Claude ti propone un link a una segnalazione già scritta, senza i dati del lavoro: la leggi e la
invii tu. Oppure apri una segnalazione su https://github.com/liammaher/gse-in-un-minuto/issues.
