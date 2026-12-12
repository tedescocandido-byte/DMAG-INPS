"""Importazione dei dati anagrafici dalle ricevute INPS "Aziende Agricole Ricevuta invio
Denuncia Mensile" (RicPosAgri...pdf).

Dalla ricevuta si ricavano i dati che le buste paga non riportano:
 - azienda: CIDA, codice aziendale, codice ISTAT, zona tariffaria, dichiarazioni SI/NO;
 - lavoratore: zona tariffaria, codice contratto (TC), codice ISTAT del fondo,
   retribuzione teorica giornaliera (RTG), tipo manodopera.
Le denunce mensili non vengono toccate.
"""
import re
import tkinter as tk
from collections import Counter
from tkinter import filedialog, messagebox, ttk

MESI = {m: i for i, m in enumerate(["gennaio", "febbraio", "marzo", "aprile", "maggio", "giugno", "luglio",
                                     "agosto", "settembre", "ottobre", "novembre", "dicembre"], 1)}
CF = r"(?:[A-Z]{6}\d{2}[A-Z]\d{2}[A-Z][0-9A-Z]{3}[A-Z]|\d{11})"
COLONNE_LAV = ["MESE", "ZT", "TC", "TR", "Istat", "GG", "Retr(€)", "RTG(€)"]


def _campi(riga):
    return [x.strip() for x in re.split(r"\s{2,}", riga.strip()) if x.strip()]


def _per_colonne(intestazione, riga, nomi):
    """Assegna i valori di `riga` alla colonna di `intestazione` più vicina (per posizione)."""
    centri = {}
    for n in nomi:
        i = intestazione.find(n)
        if i >= 0:
            centri[n] = i + len(n) / 2
    out = {n: "" for n in nomi}
    for m in re.finditer(r"\S+", riga):
        c = (m.start() + m.end()) / 2
        n = min(centri, key=lambda k: abs(centri[k] - c))
        out[n] = (out[n] + " " + m.group()).strip()
    return out


# nomi delle colonne della ricevuta -> chiavi interne (anche colonne non presenti in tutte le ricevute)
ALIAS = {
    "zt": "zona_tariffaria", "zona": "zona_tariffaria",
    "tc": "codice_contratto", "tr": "codice_retribuzione", "istat": "istat",
    "gg": "giornate", "retr(€)": "retribuzione", "retr": "retribuzione",
    "rtg(€)": "rtg", "rtg": "rtg",
    "area": "area", "ar": "area",
    "liv": "livello", "livello": "livello", "liv.": "livello",
    "cat": "categoria", "cat.": "categoria", "categoria": "categoria", "cc": "categoria",
    "agio": "cod_agio", "codagio": "cod_agio", "ca": "cod_agio",
    "pt": "codice_part_time",
}


def _norm(nome):
    return ALIAS.get(nome.lower(), nome.lower())


def leggi_testo(testo):
    righe = testo.splitlines()
    r = {"lavoratori": [], "flag": [], "avvisi": []}
    anno = None
    for i, riga in enumerate(righe):
        s = riga.strip()
        if s.startswith("CF/PI AZIENDA") and i + 1 < len(righe):
            v = _campi(righe[i + 1])
            if len(v) >= 2 and re.fullmatch(CF, v[0]):
                r["cf"], r["cida"] = v[0], v[1]
                r["denominazione"] = v[2] if len(v) > 2 else ""
                ma = re.search(r"(\d{4})", " ".join(v[3:]))
                anno = ma.group(1) if ma else None
                r["mese_azienda"] = v[-1].lower() if v else ""
        elif "COMUNE RESIDENZA" in s and "ISTAT" in s and i + 1 < len(righe):
            m = re.search(r"(\d{6})\s*$", righe[i + 1])
            r["istat_comune"] = m.group(1) if m else ""
        elif s.startswith("TIPO DITTA") and i + 1 < len(righe):
            nomi = ["TIPO DITTA", "TIPO MANODOPERA", "TIPO DICHIARAZIONE", "CODICE AZIENDALE", "COD. AUT. TFR"]
            v = _per_colonne(riga, righe[i + 1], nomi)
            r["tipo_ditta"] = v["TIPO DITTA"]
            r["tipo_manodopera"] = v["TIPO MANODOPERA"][:1]
            r["tipo_dichiarazione"] = v["TIPO DICHIARAZIONE"]
            r["codice_aziendale"] = v["CODICE AZIENDALE"]
        elif re.search(r"\bSI\b\s+\bNO\b\s*$", riga) and "flag_colonne" not in r:
            r["flag_colonne"] = (riga.rfind("SI"), riga.rfind("NO"))
        elif s == "X" or re.search(r"\s{3,}X\s*$", riga):
            if "flag_colonne" in r:
                x = riga.rfind("X")
                si, no = r["flag_colonne"]
                r["flag"].append("S" if abs(x - si) <= abs(x - no) else "N")
        m = re.match(r"^\s*DATI LAVORATORE:\s*(" + CF + r")", riga)
        if m:
            r["lavoratori"].append({"cf": m.group(1), "cognome": "", "nome": "", "righe": []})
            continue
        if r["lavoratori"]:
            lav = r["lavoratori"][-1]
            if s.startswith("COGNOME") and "NOME" in s and i + 1 < len(righe):
                v = _per_colonne(riga, righe[i + 1], ["COGNOME", "NOME"])
                lav["cognome"], lav["nome"] = v["COGNOME"], v["NOME"]
            elif s.startswith("MESE") and "ZT" in s and "TC" in s:
                nomi = re.findall(r"\S+", riga)          # colonne effettivamente presenti
                j = i + 1
                while j < len(righe) and righe[j].strip():
                    v = _per_colonne(riga, righe[j], nomi)
                    mese = MESI.get(v.get("MESE", "").lower())
                    if not mese:
                        break
                    dati = {_norm(k): x for k, x in v.items()}
                    dati["anno_mese"] = f"{anno}-{mese:02d}" if anno else ""
                    lav["righe"].append(dati)
                    j += 1
    if "cf" not in r:
        return None
    return r


def leggi_pdf(percorso):
    import pypdf
    p = pypdf.PdfReader(percorso)
    testo = "\n".join(pg.extract_text(extraction_mode="layout") or "" for pg in p.pages)
    if "Ricevuta invio Denuncia Mensile" not in testo and "DATI AZIENDA" not in testo:
        return None
    r = leggi_testo(testo)
    if r:
        r["file"] = percorso
    return r


FLAG_AZIENDA = ("flag_aut_ris_pre_int", "dich_benefici_contributivi", "dich_tratt_quota_lav",
                "piu_di_50_dipendenti")
NOMI_AZIENDA = {"ragione_sociale": "ragione sociale", "cida": "CIDA", "codice_aziendale": "codice aziendale",
                "zona_tariffaria": "zona tariffaria", "codice_istat_fondo": "ISTAT fondo",
                "codice_contratto": "tipo contratto", "codice_retribuzione": "tipo retribuzione",
                "flag_aut_ris_pre_int": "dich. contributi integrativi",
                "dich_benefici_contributivi": "autocert. benefici contributivi",
                "dich_tratt_quota_lav": "dich. trattenuta quota lavoratori",
                "piu_di_50_dipendenti": "più di 50 dipendenti"}


def _piu_frequente(r, chiave):
    c = Counter(x.get(chiave) for l in r["lavoratori"] for x in l["righe"] if x.get(chiave))
    return c.most_common(1)[0][0] if c else ""


def applica_azienda(archivio, r):
    """Crea o aggiorna l'azienda con i dati della ricevuta: anagrafica, CIDA, codice aziendale,
    zona tariffaria, ISTAT, tipo contratto, tipo retribuzione e le 4 dichiarazioni SI/NO.
    Restituisce (azienda, righe di riepilogo)."""
    from archivio import AZIENDA_DEFAULT
    log = []
    az = next((a for a in archivio.dati["aziende"] if a["cf"].upper() == r["cf"]), None)
    if not az:
        az = dict(AZIENDA_DEFAULT, cf=r["cf"], ragione_sociale=r.get("denominazione", ""))
        log.append(f"Azienda creata: {az['ragione_sociale']}")
    prima = dict(az)
    if r.get("denominazione") and not az.get("ragione_sociale"):
        az["ragione_sociale"] = r["denominazione"]
    az["cida"] = r["cida"]
    if r.get("codice_aziendale") and r["codice_aziendale"] != "-":
        az["codice_aziendale"] = r["codice_aziendale"]
    for chiave, colonna in (("zona_tariffaria", "zona_tariffaria"), ("codice_istat_fondo", "istat"),
                            ("codice_contratto", "codice_contratto"),
                            ("codice_retribuzione", "codice_retribuzione")):
        v = _piu_frequente(r, colonna)
        if v:
            az[chiave] = v
    if not _piu_frequente(r, "istat") and r.get("istat_comune") and not az.get("codice_istat_fondo"):
        az["codice_istat_fondo"] = r["istat_comune"]
    for chiave, v in zip(FLAG_AZIENDA, r.get("flag", [])):
        az[chiave] = v
    az = archivio.salva_azienda(az)
    cambi = [n for k, n in NOMI_AZIENDA.items() if prima.get(k) != az.get(k)]
    if not log:
        log.append(f"Azienda {az['ragione_sociale']}: " + (f"aggiornati {', '.join(cambi)}" if cambi
                                                          else "nessuna variazione"))
    log.append(f"  CIDA {az['cida']}, codice aziendale {az.get('codice_aziendale', '')}, "
               f"zona tariffaria {az.get('zona_tariffaria', '')}, ISTAT {az.get('codice_istat_fondo', '')}, "
               f"tipo contratto {az.get('codice_contratto', '')}, "
               f"tipo retribuzione {az.get('codice_retribuzione', '')}")
    log.append("  dichiarazioni: " + ", ".join(f"{NOMI_AZIENDA[k]} {'SI' if az.get(k) == 'S' else 'NO'}"
                                               for k in FLAG_AZIENDA))
    flag = r.get("flag", [])
    if len(flag) < len(FLAG_AZIENDA):
        log.append(f"  attenzione: nella ricevuta lette {len(flag)} dichiarazioni SI/NO su "
                   f"{len(FLAG_AZIENDA)}; le altre non sono state modificate")
    return az, log


def applica(archivio, ricevute, lavoratori=True):
    from archivio import nuovo_lavoratore
    log = []
    senza_inquadramento = []
    for r in ricevute:
        az, righe_log = applica_azienda(archivio, r)
        log += righe_log
        if not lavoratori:
            continue
        for l in r["lavoratori"]:
            lav = archivio.cerca_lavoratore(az["id"], l["cf"])
            nuovo = lav is None
            if nuovo:
                lav = nuovo_lavoratore(az, cf=l["cf"], cognome=l["cognome"], nome=l["nome"],
                                       note="Creato da ricevuta INPS: verificare area e livello")
            if r.get("tipo_manodopera") in ("1", "2"):
                lav["tipo_manodopera"] = r["tipo_manodopera"]
            ult = l["righe"][-1] if l["righe"] else None
            if ult:
                principale = next((x for x in l["righe"] if x.get("codice_retribuzione") == "O"), ult)
                lav["zona_tariffaria"] = principale.get("zona_tariffaria") or lav["zona_tariffaria"]
                lav["codice_contratto"] = principale.get("codice_contratto") or lav["codice_contratto"]
                lav["codice_istat_fondo"] = principale.get("istat", "") or lav["codice_istat_fondo"]
                if principale.get("rtg"):
                    lav["retrib_teorica_giorn"] = principale["rtg"]
                for k in ("area", "livello", "categoria"):
                    if principale.get(k):
                        lav[k] = principale[k]
                mancanti = [k for k in ("area", "livello", "categoria") if not principale.get(k)]
                if mancanti:
                    senza_inquadramento.append(f"{lav['cognome']} {lav['nome']}")
            archivio.salva_lavoratore(lav)
            log.append(f"  {'nuovo' if nuovo else 'aggiornato'}: {lav['cognome']} {lav['nome']}"
                       + (" – " + ", ".join(f"{n} {lav.get(k, '')}" for n, k in (
                           ("ZT", "zona_tariffaria"), ("TC", "codice_contratto"), ("ISTAT", "codice_istat_fondo"),
                           ("RTG", "retrib_teorica_giorn"), ("area", "area"), ("liv.", "livello"),
                           ("cat.", "categoria"))) if ult else ""))
    if senza_inquadramento:
        log += ["", "ATTENZIONE: in queste ricevute mancano le colonne area/livello/categoria; per "
                    "questi lavoratori i valori NON sono stati aggiornati (ai nuovi lavoratori sono stati "
                    "dati categoria 01, area 3, livello 01): " + ", ".join(senza_inquadramento)]
    return log


def avvia(app, lavoratori=True):
    file = filedialog.askopenfilenames(title="Scegli le ricevute INPS PosAgri (PDF)",
                                       filetypes=[("PDF", "*.pdf *.PDF")])
    if not file:
        return
    ricevute, errori = [], []
    for f in file:
        try:
            r = leggi_pdf(f)
            if r:
                ricevute.append(r)
            else:
                errori.append(f"{f}: non sembra una ricevuta INPS di denuncia agricola")
        except Exception as e:                              # noqa: BLE001
            errori.append(f"{f}: {e}")
    if not ricevute:
        messagebox.showwarning("Importa ricevute INPS", "\n".join(errori) or "Nessuna ricevuta letta.")
        return
    log = applica(app.arch, ricevute, lavoratori=lavoratori)
    app.aziende_cambiate()
    w = tk.Toplevel(app)
    w.title("Ricevute INPS importate")
    w.geometry("760x380")
    t = tk.Text(w, wrap="word", font=("Segoe UI", 10))
    t.pack(fill="both", expand=True, padx=8, pady=8)
    t.insert("end", "\n".join(log + ([""] + errori if errori else [])
))
    t.config(state="disabled")
    ttk.Button(w, text="Chiudi", command=w.destroy).pack(pady=(0, 8))
    return ricevute
