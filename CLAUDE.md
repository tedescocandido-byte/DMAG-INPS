# DMAG-INPS – Uniemens Agricoli

Programma Windows (Python + Tkinter, distribuito come `UniemensAgri.exe` con PyInstaller)
per generare i flussi Uniemens con la sezione `<PosAgri>` (ex DMAG) per gli operai agricoli
OTD/OTI. L'utente è un consulente del lavoro: risposte, interfaccia e messaggi sempre in **italiano**.

## Struttura
- `main.py` – interfaccia (schede Denuncia mensile, Aziende, Lavoratori, Studio, Aggiornamenti INPS). Contiene `VERSIONE`.
- `flusso.py` – costruzione XML PosAgri, controlli di merito, validazione XSD (importi in unità di euro).
- `inps_update.py` – scarica da solo dal sito INPS schema XSD, allegato tecnico, documento tecnico, codici contratto (legge i link dalla pagina "Trasmissione UNIEMENS per datori di lavoro di aziende private").
- `inps_codici.py` – estrae le codifiche dell'Appendice I (PosAgri) dall'allegato tecnico PDF usando le coordinate del testo.
- `importa_buste.py` – legge i cedolini InfoPaghe (Libro Unico, modello IPWLU03): giornate, imponibile "Ctr Inps", date, livello, OTD/OTI. La "Matricola INPS" della busta è il **codice aziendale**, NON il CIDA.
- `importa_ricevute.py` – legge le ricevute INPS "Aziende Agricole Ricevuta invio Denuncia Mensile": CIDA, zona tariffaria, ISTAT, codice contratto, RTG, flag SI/NO. Le colonne della tabella lavoratore sono lette dinamicamente: area/livello/categoria vanno importate dalla ricevuta quando presenti (richiesta esplicita dell'utente).
- `aggiorna_programma.py` – auto-aggiornamento dell'exe dalle Release GitHub di questo repository.
- `risorse/` – schema XSD e codifiche incluse (fallback se il sito INPS non risponde).
- `archivio.py` – dati in `%APPDATA%\UniemensAgri\dati.json`.

## Regole
- Ogni modifica al programma: aumentare `VERSIONE` in `main.py`, aggiornare `LEGGIMI.txt`, eseguire `python -m unittest discover -s tests`.
- Rilascio: push su `main` con `VERSIONE` aumentata → la GitHub Action compila l'exe su Windows, crea il tag `vVERSIONE` e pubblica la Release (da cui l'exe si aggiorna da solo). Non serve creare tag a mano.
- Non committare buste paga, ricevute o altri documenti con dati personali reali: nei test usare solo dati inventati.
- Il flusso generato deve sempre superare lo schema XSD ufficiale.
