# Validazione documentale del pilota

Il flusso mensile del primo giorno alle 08:11 UTC e l'esecuzione manuale con pilot e attachments elaborano l'intero insieme di allegati delle versioni campionate. Il censimento del lunedì resta separato. Il campione può cambiare se cambia il catalogo. Confrontare sempre ID e impronte prima di riutilizzare correzioni.

In un ambiente pulito, dopo i comandi di PORTALE_2026.md, installare Tesseract con il modello italiano, Poppler e le dipendenze Python pymupdf, asn1crypto, xlrd e python-calamine. Eseguire python scripts/pilot_evidence.py. La cache locale è valida solo per la stessa esecuzione e lo stesso ordine del catalogo. Su Actions il checkout è nuovo a ogni esecuzione.

La procedura legge PDF, contenitori CMS anche annidati, fogli di calcolo e file interni agli ZIP. Non certifica la validità delle firme. Rileva le risposte di errore nel corpo dei download e riprova la codifica dei segni più. Esegue OCR sui PDF principali con poco testo o bassa quota alfabetica e sui PDF allegati sotto 200 caratteri. Usa un secondo rendering se l'OCR non produce testo. Ripetizioni del PDF principale possono riutilizzare il testo OCR. Allegati misti, tabelle, scansioni parziali e layout complessi richiedono revisione.

Gli output verifica_principali.csv e verifica_allegati.csv distinguono l'indizio dal riscontro umano. Il segnale positivo richiede due famiglie lessicali, almeno una tra rischi, processi e misure. Non dimostra pertinenza, completezza, esecuzione delle misure o conformità. Gli allegati sono classificati per file esterno, aggregando fogli e membri dello stesso archivio. Riesaminare anche i negativi. I testi estratti restano sul runner. Non viene effettuato alcun deploy dei documenti o delle classificazioni.
