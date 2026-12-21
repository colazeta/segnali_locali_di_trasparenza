# Portale PIAO da dicembre 2026

Il catalogo pubblico usa ricerca-piao-ajax.jsp. Il percorso precedente /api/piao ha restituito HTTP 404 il 21 dicembre. Eseguire su una cartella di lavoro pulita, con Python 3.12, curl e Poppler.

```sh
pip install -e ".[dev]"
python scripts/build_municipality_registry.py
python scripts/piao_portal.py
python scripts/piao_pilot.py
```

La raccolta utilizza la tipologia «Comuni e loro Consorzi e Associazioni» con pagine da 100 record. Controlla dimensioni, ID, totali e ripetizione della prima pagina. Gli ID sono interni al nuovo portale. Non unire direttamente le vecchie edizioni. I risultati contengono il nome dell'ente e non espongono sistematicamente il codice IPA. La corrispondenza è esatta sul nome univoco nella categoria dell'anagrafica del portale, poi sul codice IPA nel registro ISTAT. Per le omonimie si controlla l'ID del record nei risultati filtrati per IPA. Le righe fuori registro o irrisolte restano nel catalogo. Non osservato non significa omissione.

La data esposta come pubblicazione è distinta da approvazione e osservazione UTC della pagina. La differenza in giorni non è una misura del ritardo normativo. L'impronta delle chiavi è indipendente dall'ordine degli allegati e non identifica i byte dei file.

La popolazione POSAS al 1 gennaio 2026 è riportata ai confini correnti aggregando Castegnero e Nanto, Montalto Pavese e Lirio e mappando i codici sardi cambiati per nome esatto nella regione. La riconciliazione richiede che ogni riga totale POSAS sia utilizzata una volta sola. Nuovi cambi territoriali richiedono revisione.

Il pilota usa cinque comuni per ciascuna delle 20 combinazioni di ripartizione geografica e classi di residenti (meno di 5.000, 5.000–14.999, 15.000–49.999, almeno 50.000). L'ordine è determinato da SHA-256 con seme fisso e codice ISTAT. Sono eleggibili enti univoci con PIAO 2026–2028 pubblicato nel 2026, versione numericamente più alta e documento principale PDF. Non sostituire i casi con testo insufficiente. Sono ammessi titoli tematici con numerazione locale diversa. Il confine finale è la pagina della successiva intestazione, che non viene inclusa nel testo. Gli intervalli sono candidati da verificare. I tre indicatori lessicali riguardano il testo estratto, non l'attuazione delle misure.

Il workflow portal-2026 produce artefatti separati con conservazione di 90 giorni. L'esecuzione manuale può includere il pilota. Non scrive sulle release o sul sito. La compatibilità con lo storico e le pagine pubbliche richiede una migrazione distinta. Il percorso legacy resta disponibile per riproducibilità.
