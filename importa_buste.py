"""Importazione dei dati dalle buste paga InfoPaghe (Libro Unico in PDF, modello IPWLU03).

Da ogni cedolino legge: azienda (ragione sociale, CF, matricola = codice aziendale),
periodo, lavoratore (cognome, nome, CF), OTD/OTI, livello, date di assunzione e
cessazione, giornate lavorate e imponibile contributivo INPS (riga "Ctr Inps").
Le pagine che non sono cedolini (riepiloghi, costo del personale, F24) e i
cedolini ripetuti nello stesso PDF vengono ignorati.
"""
import datetime as dt
import re
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

PRONTO = True

MESI = {"GEN": 1, "FEB": 2, "MAR": 3, "APR": 4, "MAG": 5, "GIU": 6,
        "LUG": 7, "AGO": 8, "SET": 9, "OTT": 10, "NOV": 11, "DIC": 12}
CF_PF = r"[A-Z]{6}\d{2}[A-Z]\d{2}[A-Z][0-9A-Z]{3}[A-Z]"
RE_AZ = re.compile(r"^(" + CF_PF + r"|\d{11})\s+(\d+)\s+(\S+)\s+(\S+)\s+([A-Z]{3})\.(\d{4})$")
RE_LAV = re.compile(r"^(" + CF_PF + r")\s+(-?[\d.]+,\d{2})$")
RE_DATE = re.compile(r"^(\d{2}/\d{2}/\d{4})(?:\s+(\d{2}/\d{2}/\d{4}))?(?:\s+(\d{2}/\d{2}/\d{4}))?$")
RE_ORE = re.compile(r"^([\d.]+,\d{2})\s+([\d.]+,\d{2})\s+((?:\d+\s+)+)(\d{2}/\d{2}/\d{4})$")
RE_CTR = re.compile(r"Ctr\s+Inps\s+[\d,]+%\s+([\d.]+,\d{2})", re.I)
RE_TIMESTAMP = re.compile(r"^\d{2}/\d{2}/\d{4}\s+\d{2}:\d{2}:\d{2}$")


def _num(s):
    return float(s.replace(".", "").replace(",", "."))


def leggi_cedolino(testo):
    """Restituisce il dizionario del cedolino o None se la pagina non è un cedolino."""
    if "ELEMENTI DELLA RETRIBUZIONE" not in testo or "INFOPAGHE" not in testo.upper():
        return None
    righe = [re.sub(r"\s+", " ", r).strip() for r in testo.splitlines()]
    righe = [r for r in righe if r]
    c = {"avvisi": []}

    # azienda: prima riga utile dopo data/ora di stampa
    for i, r in enumerate(righe):
        if RE_TIMESTAMP.match(r):
            j = i + 1
            while j < len(righe) and re.match(r"^(Sede |Autorizzazione|Del |NR\.)", righe[j]):
                j += 1
            c["ragione_sociale"] = righe[j] if j < len(righe) else ""
            break
    iaz = next((i for i, r in enumerate(righe) if RE_AZ.match(r)), None)
    if iaz is None:
        return None
    m = RE_AZ.match(righe[iaz])
    c["cf_azienda"] = m.group(1)
    c["matricola"] = m.group(2)
    mese = MESI.get(m.group(5))
    if not mese:
        return None
    c["anno_mese"] = f"{m.group(6)}-{mese:02d}"

    ilav = next((i for i in range(iaz, len(righe)) if RE_LAV.match(righe[i])), None)
    if ilav is None or ilav < 2:
        return None
    m = RE_LAV.match(righe[ilav])
    c["cf"] = m.group(1)
    c["cognome"] = righe[ilav - 2].strip()
    c["nome"] = righe[ilav - 1].split("/")[0].strip()

    dopo = righe[ilav + 1: ilav + 12]
    descr = " ".join(dopo)
    c["codice_contratto_paghe"] = dopo[0] if dopo and dopo[0].isdigit() else ""
    if re.search(r"O\.?\s*T\.?\s*I\.?|tempo indeterminato", descr, re.I):
        c["tipo_manodopera"] = "2"
    elif re.search(r"O\.?\s*T\.?\s*D\.?|tempo determinato", descr, re.I):
        c["tipo_manodopera"] = "1"
    else:
        c["tipo_manodopera"] = ""
        c["avvisi"].append("tipo OTD/OTI non riconosciuto")
    lv = re.search(r"Livello\s+(\w+)", descr)
    c["livello"] = lv.group(1) if lv else ""

    c["data_assunzione"] = c["data_cessazione"] = ""
    for r in righe[ilav + 1: ilav + 15]:
        md = RE_DATE.match(r)
        if md:
            date = [d for d in md.groups() if d]
            c["data_assunzione"] = date[0]
            if len(date) == 3:
                c["data_cessazione"] = date[1]
            break
    c["giornate"] = ""
    for r in righe[ilav + 1: ilav + 20]:
        mo = RE_ORE.match(r)
        if mo:
            interi = mo.group(3).split()
            c["giornate"] = interi[0] if interi else ""
            break
    imponibili = [_num(x) for x in RE_CTR.findall(testo)]
    if imponibili:
        c["imponibile"] = max(imponibili)
    else:
        c["imponibile"] = None
        c["avvisi"].append("imponibile contributivo (Ctr Inps) non trovato")
    if not c["giornate"]:
        c["avvisi"].append("giornate lavorate non trovate")
    return c


def leggi_pdf(percorso):
    import pypdf
    r = pypdf.PdfReader(percorso)
    visti, out = set(), []
    for p in r.pages:
        c = leggi_cedolino(p.extract_text() or "")
        if not c:
            continue
        k = (c["cf_azienda"], c["cf"], c["anno_mese"])
        if k in visti:
            continue
        visti.add(k)
        c["file"] = percorso
        out.append(c)
    return out


def _data_it(s):
    return s  # già nel formato gg/mm/aaaa


def applica(archivio, cedolini):
    """Inserisce i cedolini in anagrafica e nelle denunce mensili. Restituisce un riepilogo."""
    from archivio import AZIENDA_DEFAULT, nuova_riga, nuovo_lavoratore
    nuove_az, nuovi_lav, righe = 0, 0, 0
    toccate = set()
    for c in cedolini:
        az = next((a for a in archivio.dati["aziende"] if a["cf"].upper() == c["cf_azienda"]), None)
        if not az:
            az = archivio.salva_azienda(dict(AZIENDA_DEFAULT, cf=c["cf_azienda"],
                                             ragione_sociale=c.get("ragione_sociale", ""),
                                             codice_aziendale=c["matricola"],
                                             note="Creata dall'importazione buste: CIDA, zona tariffaria e "
                                                  "ISTAT si completano importando una ricevuta INPS"))
            nuove_az += 1
        elif not az.get("codice_aziendale"):
            az["codice_aziendale"] = c["matricola"]
            archivio.salva_azienda(az)
        lav = archivio.cerca_lavoratore(az["id"], c["cf"])
        if not lav:
            lav = nuovo_lavoratore(az, cf=c["cf"], cognome=c["cognome"],
                                   nome=c["nome"], note="Creato dall'importazione buste: verificare area e codice contratto")
            nuovi_lav += 1
        if c["tipo_manodopera"]:
            lav["tipo_manodopera"] = c["tipo_manodopera"]
        if c["livello"]:
            lav["livello"] = c["livello"]
        if c["data_assunzione"]:
            lav["data_assunzione"] = c["data_assunzione"]
        if c["data_cessazione"]:
            lav["data_cessazione"] = c["data_cessazione"]
        lav = archivio.salva_lavoratore(lav)

        den = archivio.denuncia(az["id"], c["anno_mese"]) or {"tipo_dichiarazione": "P", "righe": []}
        riga = next((r for r in den["righe"] if r["lavoratore_id"] == lav["id"]
                     and r.get("codice_retribuzione", "O") in ("O", "", az.get("codice_retribuzione") or "O")), None)
        if riga is None:
            riga = nuova_riga(az, lavoratore_id=lav["id"], cod_agio=lav.get("cod_agio", ""))
            den["righe"].append(riga)
        riga["codice_retribuzione"] = riga.get("codice_retribuzione") or az.get("codice_retribuzione") or "O"
        riga["numero_giornate"] = c["giornate"]
        if c["imponibile"] is not None:
            riga["retribuzione"] = f"{c['imponibile']:.2f}".replace(".", ",")
        riga["data_cessazione"] = c["data_cessazione"]
        den["importata_il"] = dt.datetime.now().strftime("%d/%m/%Y %H:%M")
        archivio.salva_denuncia(az["id"], c["anno_mese"], den)
        righe += 1
        toccate.add((az["id"], c["anno_mese"]))
    return {"aziende_nuove": nuove_az, "lavoratori_nuovi": nuovi_lav, "righe": righe, "denunce": toccate}


# ---------------------------------------------------------------- interfaccia
class Anteprima(tk.Toplevel):
    COLS = (("rs", "Azienda", 170), ("per", "Periodo", 65), ("nom", "Lavoratore", 160),
            ("cf", "Codice fiscale", 135), ("tipo", "Tipo", 40), ("liv", "Liv.", 35),
            ("ass", "Assunzione", 80), ("ces", "Cessazione", 80), ("gg", "Giornate", 60),
            ("imp", "Imponibile €", 90), ("avv", "Avvisi", 200))

    def __init__(self, scheda, cedolini):
        super().__init__(scheda)
        self.scheda, self.cedolini = scheda, cedolini
        self.title(f"Buste paga lette: {len(cedolini)}")
        self.geometry("1180x460")
        t = ttk.Treeview(self, columns=[c[0] for c in self.COLS], show="headings")
        for k, h, w in self.COLS:
            t.heading(k, text=h)
            t.column(k, width=w, anchor="w" if k in ("rs", "nom", "avv") else "center")
        for c in cedolini:
            t.insert("", "end", values=(
                c.get("ragione_sociale", ""), c["anno_mese"], f"{c['cognome']} {c['nome']}", c["cf"],
                {"1": "OTD", "2": "OTI"}.get(c["tipo_manodopera"], "?"), c["livello"],
                c["data_assunzione"], c["data_cessazione"], c["giornate"],
                "" if c["imponibile"] is None else f"{c['imponibile']:,.2f}".replace(",", "X").replace(".", ",").replace("X", "."),
                "; ".join(c["avvisi"])))
        t.pack(fill="both", expand=True, padx=8, pady=8)
        ttk.Label(self, text="Le righe esistenti con codice retribuzione O dello stesso lavoratore e mese "
                             "verranno aggiornate; aziende e lavoratori nuovi verranno creati in anagrafica.",
                  foreground="#555").pack(anchor="w", padx=8)
        b = ttk.Frame(self)
        b.pack(fill="x", padx=8, pady=8)
        ttk.Button(b, text="Importa", command=self.importa).pack(side="right")
        ttk.Button(b, text="Annulla", command=self.destroy).pack(side="right", padx=6)

    def importa(self):
        app = self.scheda.app
        ris = applica(app.arch, self.cedolini)
        self.destroy()
        app.aziende_cambiate()
        # apre la prima denuncia importata
        az_id, am = sorted(ris["denunce"])[0]
        sel = self.scheda.sel
        sel.ricarica()
        idx = next((i for i, a in enumerate(sel.elenco) if a["id"] == az_id), 0)
        sel.current(idx)
        anno, mese = am.split("-")
        self.scheda.anno.set(int(anno))
        self.scheda.mese.current(int(mese) - 1)
        self.scheda.apri()
        app.lavoratori.aggiorna()
        msg = (f"Importate {ris['righe']} buste in {len(ris['denunce'])} denunce.\n"
               f"Aziende nuove: {ris['aziende_nuove']}   Lavoratori nuovi: {ris['lavoratori_nuovi']}")
        if ris["aziende_nuove"] or ris["lavoratori_nuovi"]:
            msg += ("\n\nI dati che le buste non riportano (CIDA, zona tariffaria, codice ISTAT del fondo, "
                    "codice contratto) si completano con \"Importa ricevute INPS…\". Area e categoria "
                    "vanno verificate in anagrafica.")
        messagebox.showinfo("Importazione buste paga", msg)


def avvia(scheda):
    file = filedialog.askopenfilenames(title="Scegli le buste paga InfoPaghe (PDF)",
                                       filetypes=[("PDF", "*.pdf *.PDF")])
    if not file:
        return
    cedolini, errori = [], []
    for f in file:
        try:
            letti = leggi_pdf(f)
            if not letti:
                errori.append(f"{f}: nessun cedolino InfoPaghe trovato")
            cedolini += letti
        except Exception as e:                              # noqa: BLE001
            errori.append(f"{f}: {e}")
    if errori:
        messagebox.showwarning("Importazione buste paga", "\n".join(errori))
    if cedolini:
        Anteprima(scheda, cedolini)
