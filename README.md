# Uniemens Agricoli (DMAG-INPS)

Programma Windows per creare i flussi **Uniemens / PosAgri** (ex DMAG) degli operai agricoli OTD e OTI.

- Importa i dati dalle **buste paga InfoPaghe** (PDF del Libro Unico) e dalle **ricevute INPS** di invio denuncia.
- Scarica da solo dal sito INPS **schema XSD e allegato tecnico** aggiornati e ne ricava le codifiche PosAgri.
- Valida ogni flusso sullo schema ufficiale prima di salvarlo.
- Si **aggiorna da solo** dalle Release di questo repository.

## Scaricare il programma
Ultima versione: sezione **Releases** → `UniemensAgri.exe`.

## Pubblicare una nuova versione
1. Aumentare `VERSIONE` in `main.py` e aggiornare `LEGGIMI.txt`.
2. Commit su `main`, poi creare il tag uguale alla versione (es. `v1.4`).
3. La GitHub Action compila l'exe su Windows e crea la Release; i programmi installati la propongono all'avvio.

Istruzioni d'uso: vedere `LEGGIMI.txt`.
