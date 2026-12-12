"""Uniemens Agricoli - flussi Uniemens/PosAgri per operai agricoli (OTD/OTI)."""
import calendar
import datetime as dt
import os
import queue
import subprocess
import sys
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

import aggiorna_programma
import flusso
import inps_update
from archivio import AZIENDA_DEFAULT, LAVORATORE_DEFAULT, RIGA_DEFAULT, Archivio, nuova_riga, nuovo_lavoratore
from percorsi import cartella_flussi, cartella_inps

VERSIONE = "1.5"
MESI = ["Gennaio", "Febbraio", "Marzo", "Aprile", "Maggio", "Giugno", "Luglio", "Agosto",
        "Settembre", "Ottobre", "Novembre", "Dicembre"]


def apri_cartella(p):
    if sys.platform.startswith("win"):
        os.startfile(p)                                     # noqa: S606
    else:
        subprocess.Popen(["xdg-open", p])


# ---------------------------------------------------------------- widget comuni
class CampoCodice(ttk.Combobox):
    """Combobox con 'codice – descrizione' presi dalle codifiche INPS; get_codice() restituisce il codice."""

    def __init__(self, master, app, elemento, larghezza=46, vuoto=True, **kw):
        super().__init__(master, width=larghezza, **kw)
        self.app, self.elemento, self.vuoto = app, elemento, vuoto
        self.ricarica()

    def ricarica(self):
        cod = self.app.codifiche.get(self.elemento, {}).get("codici", {})
        self.mappa = {f"{c} – {d[:90]}": c for c, d in cod.items()}
        valori = list(self.mappa)
        self["values"] = ([""] if self.vuoto else []) + valori

    def get_codice(self):
        v = self.get().strip()
        if v in self.mappa:
            return self.mappa[v]
        return v.split("–")[0].strip()

    def set_codice(self, c):
        c = c or ""
        for etichetta, codice in self.mappa.items():
            if codice == c:
                self.set(etichetta)
                return
        self.set(c)


class Modulo(ttk.Frame):
    """Modulo generato da una lista di campi: (chiave, etichetta, tipo, extra)."""

    def __init__(self, master, app, campi):
        super().__init__(master)
        self.app, self.campi, self.widget = app, campi, {}
        for r, (k, etichetta, tipo, extra) in enumerate(campi):
            ttk.Label(self, text=etichetta).grid(row=r, column=0, sticky="w", padx=(0, 8), pady=2)
            if tipo == "codice":
                w = CampoCodice(self, app, extra)
            elif tipo == "scelta":
                w = ttk.Combobox(self, values=[f"{v} – {t}" for v, t in extra], width=44, state="readonly")
                w._scelte = extra
            else:
                w = ttk.Entry(self, width=48)
            w.grid(row=r, column=1, sticky="we", pady=2)
            self.widget[k] = (w, tipo)
        self.columnconfigure(1, weight=1)

    def imposta(self, dati):
        for k, (w, tipo) in self.widget.items():
            v = dati.get(k, "") or ""
            if tipo == "codice":
                w.set_codice(v)
            elif tipo == "scelta":
                w.set(next((f"{a} – {b}" for a, b in w._scelte if a == v), ""))
            else:
                w.delete(0, "end")
                w.insert(0, v)

    def leggi(self):
        out = {}
        for k, (w, tipo) in self.widget.items():
            if tipo == "codice":
                out[k] = w.get_codice()
            elif tipo == "scelta":
                out[k] = w.get().split("–")[0].strip()
            else:
                out[k] = w.get().strip()
        return out

    def ricarica_codici(self):
        for w, tipo in self.widget.values():
            if tipo == "codice":
                w.ricarica()


SN = [("S", "Sì"), ("N", "No")]


# ---------------------------------------------------------------- scheda Studio
class SchedaStudio(ttk.Frame):
    CAMPI = [
        ("Tipo", "Tipo mittente", "scelta", [("1", "Azienda"), ("2", "Consulente del lavoro"),
                                            ("3", "Associazione di categoria / CAF"), ("4", "Avvocato"),
                                            ("5", "Dottore commercialista"), ("7", "Agrotecnico")]),
        ("CFPersonaMittente", "CF persona che trasmette (16 car.)", "testo", None),
        ("RagSocMittente", "Ragione sociale / nominativo mittente", "testo", None),
        ("CFMittente", "CF mittente (studio)", "testo", None),
        ("CFSoftwarehouse", "CF software house (vuoto = CF mittente)", "testo", None),
        ("SedeINPS", "Codice sede INPS (facoltativo, es. 0900)", "testo", None),
    ]

    def __init__(self, master, app):
        super().__init__(master, padding=12)
        self.app = app
        ttk.Label(self, text="Dati del mittente del flusso", font=("Segoe UI", 11, "bold")).pack(anchor="w")
        self.modulo = Modulo(self, app, self.CAMPI)
        self.modulo.pack(fill="x", pady=8)
        self.modulo.imposta(app.arch.dati["mittente"])
        ttk.Button(self, text="Salva", command=self.salva).pack(anchor="e")

    def salva(self):
        d = self.modulo.leggi()
        for k in ("CFPersonaMittente", "CFMittente", "CFSoftwarehouse"):
            d[k] = d[k].upper()
        self.app.arch.dati["mittente"].update(d)
        self.app.arch.salva()
        self.app.stato("Dati del mittente salvati.")


# ---------------------------------------------------------------- scheda Aziende
class SchedaAziende(ttk.Frame):
    CAMPI = [
        ("ragione_sociale", "Ragione sociale", "testo", None),
        ("cf", "Codice fiscale / P.IVA", "testo", None),
        ("cida", "CIDA (codice azienda agricola)", "testo", None),
        ("codice_aziendale", "Codice aziendale (matricola su busta)", "testo", None),
        ("tipo_ditta2", "Tipo ditta 2 (facoltativo)", "codice", "TipoDitta2"),
        ("zona_tariffaria", "Zona tariffaria predefinita", "codice", "ZonaTariffaria"),
        ("codice_istat_fondo", "Codice ISTAT fondo predefinito (6 cifre)", "testo", None),
        ("categoria", "Categoria contrattuale predefinita", "codice", "CategoriaContrattuale"),
        ("codice_contratto", "Tipo contratto predefinito", "codice", "CodiceContratto"),
        ("codice_retribuzione", "Tipo retribuzione predefinito", "codice", "CodiceRetribuzione"),
        ("flag_aut_ris_pre_int", "Dich. riscossione contributi integrativi", "scelta", SN),
        ("dich_benefici_contributivi", "Autocertificazione benefici contributivi", "scelta", SN),
        ("dich_tratt_quota_lav", "Dich. trattenuta quota lavoratori", "scelta", SN),
        ("piu_di_50_dipendenti", "Più di 50 dipendenti", "scelta", SN),
        ("note", "Note", "testo", None),
    ]

    def __init__(self, master, app):
        super().__init__(master, padding=8)
        self.app, self.corrente = app, None
        sx = ttk.Frame(self)
        sx.pack(side="left", fill="y")
        self.albero = ttk.Treeview(sx, columns=("rs", "cf", "cida"), show="headings", height=22)
        for c, t, w in (("rs", "Ragione sociale", 220), ("cf", "Codice fiscale", 110), ("cida", "CIDA", 70)):
            self.albero.heading(c, text=t)
            self.albero.column(c, width=w)
        self.albero.pack(fill="y", expand=True)
        self.albero.bind("<<TreeviewSelect>>", self.seleziona)
        dx = ttk.Frame(self, padding=(12, 0))
        dx.pack(side="left", fill="both", expand=True)
        self.modulo = Modulo(dx, app, self.CAMPI)
        self.modulo.pack(fill="x")
        b = ttk.Frame(dx)
        b.pack(fill="x", pady=10)
        ttk.Button(b, text="Nuova", command=self.nuova).pack(side="left")
        ttk.Button(b, text="Salva", command=self.salva).pack(side="left", padx=6)
        ttk.Button(b, text="Importa da denuncia…", command=self.importa_da_denuncia).pack(side="left", padx=(12, 0))
        ttk.Button(b, text="Elimina", command=self.elimina).pack(side="right")
        ttk.Label(dx, text="Importa da denuncia: dalla ricevuta INPS di invio denuncia mensile (PDF) prende "
                           "dati azienda, CIDA, zona tariffaria, ISTAT, tipo contratto, tipo retribuzione e "
                           "le 4 dichiarazioni SI/NO.", foreground="#555", wraplength=520,
                  justify="left").pack(anchor="w")
        self.aggiorna()
        self.nuova()

    def aggiorna(self):
        self.albero.delete(*self.albero.get_children())
        for a in self.app.arch.aziende():
            self.albero.insert("", "end", iid=a["id"], values=(a["ragione_sociale"], a["cf"], a["cida"]))
        if self.corrente and self.albero.exists(self.corrente.get("id", "")):
            self.albero.selection_set(self.corrente["id"])

    def importa_da_denuncia(self):
        import importa_ricevute
        ricevute = importa_ricevute.avvia(self.app, lavoratori=False)
        if not ricevute:
            return
        self.corrente = None
        self.aggiorna()
        cf = ricevute[-1]["cf"]
        az = next((a for a in self.app.arch.dati["aziende"] if a["cf"].upper() == cf), None)
        if az:
            self.albero.selection_set(az["id"])
            self.albero.see(az["id"])
            self.corrente = az
            self.modulo.imposta(az)
        self.app.stato("Dati azienda importati dalla ricevuta INPS.")

    def seleziona(self, _=None):
        s = self.albero.selection()
        if s:
            self.corrente = self.app.arch.azienda(s[0])
            self.modulo.imposta(self.corrente)

    def nuova(self):
        self.corrente = None
        self.albero.selection_remove(self.albero.selection())
        self.modulo.imposta(AZIENDA_DEFAULT)

    def salva(self):
        d = dict(AZIENDA_DEFAULT, **(self.corrente or {}), **self.modulo.leggi())
        d["cf"] = d["cf"].upper()
        if not d["ragione_sociale"] or not d["cf"]:
            messagebox.showwarning("Aziende", "Ragione sociale e codice fiscale sono obbligatori.")
            return
        self.corrente = self.app.arch.salva_azienda(d)
        self.aggiorna()
        self.albero.selection_set(self.corrente["id"])
        self.app.aziende_cambiate()
        self.app.stato(f"Azienda {d['ragione_sociale']} salvata.")

    def elimina(self):
        if self.corrente and messagebox.askyesno(
                "Elimina", f"Eliminare {self.corrente['ragione_sociale']} con lavoratori e denunce?"):
            self.app.arch.elimina_azienda(self.corrente["id"])
            self.aggiorna()
            self.nuova()
            self.app.aziende_cambiate()


# ---------------------------------------------------------------- scheda Lavoratori
class SelettoreAzienda(ttk.Combobox):
    def __init__(self, master, app, **kw):
        super().__init__(master, state="readonly", width=50, **kw)
        self.app = app
        self.ricarica()

    def ricarica(self):
        self.elenco = self.app.arch.aziende()
        self["values"] = [f"{a['ragione_sociale']} ({a['cf']})" for a in self.elenco]
        if self.elenco and self.current() < 0:
            self.current(0)

    def azienda(self):
        i = self.current()
        return self.elenco[i] if 0 <= i < len(self.elenco) else None


class SchedaLavoratori(ttk.Frame):
    CAMPI = [
        ("cognome", "Cognome", "testo", None),
        ("nome", "Nome", "testo", None),
        ("cf", "Codice fiscale", "testo", None),
        ("tipo_manodopera", "Tipo manodopera", "scelta", [("1", "OTD - tempo determinato"),
                                                         ("2", "OTI - tempo indeterminato")]),
        ("data_assunzione", "Data assunzione (gg/mm/aaaa)", "testo", None),
        ("data_cessazione", "Data cessazione (gg/mm/aaaa)", "testo", None),
        ("codice_contratto", "Codice contratto", "codice", "CodiceContratto"),
        ("categoria", "Categoria contrattuale (vuoto = azienda)", "codice", "CategoriaContrattuale"),
        ("area", "Area", "codice", "Area"),
        ("livello", "Livello (2 cifre, es. 03)", "testo", None),
        ("zona_tariffaria", "Zona tariffaria (vuoto = azienda)", "codice", "ZonaTariffaria"),
        ("codice_istat_fondo", "Codice ISTAT fondo (vuoto = azienda)", "testo", None),
        ("num_mens_contr", "N. mensilità contrattuali (es. 14)", "testo", None),
        ("retrib_teorica_giorn", "Retribuzione teorica giornaliera €", "testo", None),
        ("cod_agio", "Codice agevolazione abituale", "codice", "CodAGIO"),
        ("unilav", "Codice UNILAV (solo casi previsti)", "testo", None),
        ("flag_riallineamento", "Riallineamento provinciale", "scelta", SN),
        ("flag_emersione", "Emersione", "scelta", [("N", "No"), ("P", "Parziale"), ("T", "Totale")]),
        ("flag_dimissioni", "Dimissioni", "scelta", SN),
        ("note", "Note", "testo", None),
    ]

    def __init__(self, master, app):
        super().__init__(master, padding=8)
        self.app, self.corrente = app, None
        top = ttk.Frame(self)
        top.pack(fill="x", pady=(0, 6))
        ttk.Label(top, text="Azienda:").pack(side="left")
        self.sel = SelettoreAzienda(top, app)
        self.sel.pack(side="left", padx=6)
        self.sel.bind("<<ComboboxSelected>>", lambda e: (self.aggiorna(), self.nuovo()))
        corpo = ttk.Frame(self)
        corpo.pack(fill="both", expand=True)
        sx = ttk.Frame(corpo)
        sx.pack(side="left", fill="y")
        cols = (("nom", "Cognome e nome", 170), ("cf", "Codice fiscale", 130), ("tipo", "Tipo", 40),
                ("ass", "Assunzione", 80), ("ces", "Cessazione", 80))
        self.albero = ttk.Treeview(sx, columns=[c[0] for c in cols], show="headings", height=24)
        for c, t, w in cols:
            self.albero.heading(c, text=t)
            self.albero.column(c, width=w)
        self.albero.pack(fill="y", expand=True)
        self.albero.bind("<<TreeviewSelect>>", self.seleziona)
        dx = ttk.Frame(corpo, padding=(12, 0))
        dx.pack(side="left", fill="both", expand=True)
        self.modulo = Modulo(dx, app, self.CAMPI)
        self.modulo.pack(fill="x")
        b = ttk.Frame(dx)
        b.pack(fill="x", pady=10)
        ttk.Button(b, text="Nuovo", command=self.nuovo).pack(side="left")
        ttk.Button(b, text="Salva", command=self.salva).pack(side="left", padx=6)
        ttk.Button(b, text="Elimina", command=self.elimina).pack(side="right")
        self.aggiorna()
        self.nuovo()

    def aggiorna(self):
        self.albero.delete(*self.albero.get_children())
        az = self.sel.azienda()
        if not az:
            return
        for l in self.app.arch.lavoratori(az["id"]):
            self.albero.insert("", "end", iid=l["id"], values=(
                f"{l['cognome']} {l['nome']}", l["cf"], "OTI" if l["tipo_manodopera"] == "2" else "OTD",
                l["data_assunzione"], l["data_cessazione"]))

    def seleziona(self, _=None):
        s = self.albero.selection()
        if s:
            self.corrente = self.app.arch.lavoratore(s[0])
            self.modulo.imposta(self.corrente)

    def nuovo(self):
        self.corrente = None
        self.albero.selection_remove(self.albero.selection())
        az = self.sel.azienda()
        self.modulo.imposta(nuovo_lavoratore(az) if az else LAVORATORE_DEFAULT)

    def salva(self):
        az = self.sel.azienda()
        if not az:
            messagebox.showwarning("Lavoratori", "Inserisci prima un'azienda.")
            return
        d = dict(LAVORATORE_DEFAULT, **(self.corrente or {}), **self.modulo.leggi())
        d["azienda_id"] = az["id"]
        d["cf"] = d["cf"].upper()
        try:
            for k in ("data_assunzione", "data_cessazione"):
                v = flusso._data(d[k])
                d[k] = v.strftime("%d/%m/%Y") if v else ""
        except ValueError as e:
            messagebox.showwarning("Lavoratori", str(e))
            return
        if not (d["cognome"] and d["cf"]):
            messagebox.showwarning("Lavoratori", "Cognome e codice fiscale sono obbligatori.")
            return
        altro = self.app.arch.cerca_lavoratore(az["id"], d["cf"])
        if altro and altro["id"] != d.get("id"):
            messagebox.showwarning("Lavoratori", "Questo codice fiscale è già presente per l'azienda.")
            return
        self.corrente = self.app.arch.salva_lavoratore(d)
        self.aggiorna()
        self.albero.selection_set(self.corrente["id"])
        self.app.stato(f"Lavoratore {d['cognome']} {d['nome']} salvato.")

    def elimina(self):
        if self.corrente and messagebox.askyesno("Elimina", "Eliminare il lavoratore dall'anagrafica?"):
            self.app.arch.elimina_lavoratore(self.corrente["id"])
            self.aggiorna()
            self.nuovo()


# ---------------------------------------------------------------- scheda Denuncia mensile
COLONNE = [
    # chiave, intestazione, larghezza, tipo editor (None = sola lettura)
    ("nominativo", "Lavoratore", 170, None),
    ("tipo", "Tipo", 40, None),
    ("codice_retribuzione", "Cod. retr.", 70, "CodiceRetribuzione"),
    ("tipo_retrib_particolare", "Retr. part.", 70, "TipoRetribParticolare"),
    ("numero_giornate", "Giornate", 65, "testo"),
    ("retribuzione", "Retribuzione €", 95, "testo"),
    ("retrib_teorica_giorn", "Teorica gg €", 85, "testo"),
    ("cod_agio", "Cod. agev.", 70, "CodAGIO"),
    ("codice_part_time", "Part time", 65, "CodicePartTimeGOR"),
    ("ore_part_time", "Ore PT", 55, "testo"),
    ("data_cessazione", "Cessazione", 80, "testo"),
    ("flag_dimissioni", "Dimiss.", 55, "SN"),
]


class SchedaDenuncia(ttk.Frame):
    def __init__(self, master, app):
        super().__init__(master, padding=8)
        self.app = app
        self.righe = []
        oggi = dt.date.today().replace(day=1) - dt.timedelta(days=1)

        r1 = ttk.Frame(self)
        r1.pack(fill="x")
        ttk.Label(r1, text="Azienda:").pack(side="left")
        self.sel = SelettoreAzienda(r1, app)
        self.sel.pack(side="left", padx=6)
        ttk.Label(r1, text="Mese:").pack(side="left", padx=(12, 0))
        self.mese = ttk.Combobox(r1, values=MESI, state="readonly", width=11)
        self.mese.current(oggi.month - 1)
        self.mese.pack(side="left", padx=4)
        self.anno = ttk.Spinbox(r1, from_=2020, to=2100, width=6)
        self.anno.set(oggi.year)
        self.anno.pack(side="left")
        ttk.Label(r1, text="Tipo:").pack(side="left", padx=(12, 0))
        self.tipo = ttk.Combobox(r1, values=["P – Principale", "V – Variazione"], state="readonly", width=15)
        self.tipo.current(0)
        self.tipo.pack(side="left", padx=4)
        ttk.Button(r1, text="Apri", command=self.apri).pack(side="left", padx=8)
        for w in (self.sel, self.mese):
            w.bind("<<ComboboxSelected>>", lambda e: self.apri())

        r0 = ttk.Frame(self)
        r0.pack(fill="x", pady=(6, 0))
        ttk.Button(r0, text="Importa buste paga…", command=self.importa_buste).pack(side="left")
        ttk.Button(r0, text="Importa ricevute INPS…", command=self.importa_ricevute).pack(side="left", padx=6)
        ttk.Label(r0, text="buste = giornate e retribuzioni · ricevute INPS = CIDA, zona tariffaria, "
                           "ISTAT, codice contratto", foreground="#555").pack(side="left", padx=8)
        r2 = ttk.Frame(self)
        r2.pack(fill="x", pady=6)
        ttk.Button(r2, text="Aggiungi lavoratori in forza", command=self.aggiungi_attivi).pack(side="left")
        ttk.Button(r2, text="Aggiungi riga…", command=self.aggiungi_riga).pack(side="left", padx=6)
        ttk.Button(r2, text="Duplica riga", command=self.duplica).pack(side="left")
        ttk.Button(r2, text="Elimina riga", command=self.elimina_riga).pack(side="left", padx=6)
        ttk.Button(r2, text="Genera flusso XML", command=self.genera).pack(side="right")
        ttk.Button(r2, text="Controlla", command=self.controlla).pack(side="right", padx=6)
        ttk.Button(r2, text="Salva", command=self.salva).pack(side="right")

        fr = ttk.Frame(self)
        fr.pack(fill="both", expand=True)
        self.albero = ttk.Treeview(fr, columns=[c[0] for c in COLONNE], show="headings", selectmode="browse")
        for k, t, w, _ in COLONNE:
            self.albero.heading(k, text=t)
            self.albero.column(k, width=w, anchor="w" if k == "nominativo" else "center")
        sb = ttk.Scrollbar(fr, orient="vertical", command=self.albero.yview)
        self.albero.configure(yscrollcommand=sb.set)
        self.albero.pack(side="left", fill="both", expand=True)
        sb.pack(side="left", fill="y")
        self.albero.bind("<Double-1>", self.modifica_cella)
        self.totali = ttk.Label(self, text="")
        self.totali.pack(anchor="w", pady=4)
        ttk.Label(self, text="Doppio clic su una cella per modificarla. Più righe per lo stesso lavoratore "
                             "servono per codici retribuzione diversi (es. O + F).",
                  foreground="#555").pack(anchor="w")
        self.editor = None
        self.apri()

    # -- dati correnti
    def anno_mese(self):
        return f"{int(self.anno.get()):04d}-{self.mese.current() + 1:02d}"

    def apri(self):
        az = self.sel.azienda()
        self.righe = []
        if az:
            den = self.app.arch.denuncia(az["id"], self.anno_mese())
            if den:
                self.righe = [dict(RIGA_DEFAULT, **r) for r in den["righe"]]
                self.tipo.current(0 if den.get("tipo_dichiarazione", "P") == "P" else 1)
        self.ridisegna()

    def denuncia_corrente(self):
        return {"tipo_dichiarazione": self.tipo.get()[:1], "righe": self.righe,
                "modificata_il": dt.datetime.now().strftime("%d/%m/%Y %H:%M")}

    def salva(self, silenzioso=False):
        az = self.sel.azienda()
        if not az:
            return
        self.app.arch.salva_denuncia(az["id"], self.anno_mese(), self.denuncia_corrente())
        if not silenzioso:
            self.app.stato(f"Denuncia {self.anno_mese()} di {az['ragione_sociale']} salvata.")

    def ridisegna(self):
        self.albero.delete(*self.albero.get_children())
        gg = tot = 0.0
        cf = set()
        for i, r in enumerate(self.righe):
            lav = self.app.arch.lavoratore(r["lavoratore_id"]) or {}
            cf.add(lav.get("cf"))
            vals = []
            for k, *_ in COLONNE:
                if k == "nominativo":
                    vals.append(f"{lav.get('cognome', '?')} {lav.get('nome', '')}")
                elif k == "tipo":
                    vals.append("OTI" if lav.get("tipo_manodopera") == "2" else "OTD")
                else:
                    vals.append(r.get(k, ""))
            self.albero.insert("", "end", iid=str(i), values=vals)
            try:
                gg += float(r.get("numero_giornate") or 0)
                tot += float(flusso.euro(r.get("retribuzione")) or 0)
            except ValueError:
                pass
        self.totali.config(text=f"Lavoratori: {len(cf)}   Righe: {len(self.righe)}   "
                                f"Giornate: {gg:g}   Retribuzioni: € {tot:,.0f}".replace(",", "."))

    # -- modifica righe
    def aggiungi_attivi(self):
        az = self.sel.azienda()
        if not az:
            return
        anno, mese = map(int, self.anno_mese().split("-"))
        primo = dt.date(anno, mese, 1)
        ultimo = dt.date(anno, mese, calendar.monthrange(anno, mese)[1])
        presenti = {r["lavoratore_id"] for r in self.righe}
        n = 0
        for l in self.app.arch.lavoratori(az["id"]):
            try:
                da, dc = flusso._data(l["data_assunzione"]), flusso._data(l["data_cessazione"])
            except ValueError:
                continue
            if l["id"] in presenti or (da and da > ultimo) or (dc and dc < primo):
                continue
            self.righe.append(nuova_riga(az, lavoratore_id=l["id"], cod_agio=l.get("cod_agio", ""),
                                   retrib_teorica_giorn=l.get("retrib_teorica_giorn", ""),
                                   data_cessazione=l["data_cessazione"] if dc and dc <= ultimo else ""))
            n += 1
        self.ridisegna()
        self.app.stato(f"Aggiunti {n} lavoratori in forza nel mese.")

    def aggiungi_riga(self):
        az = self.sel.azienda()
        if not az:
            return
        lav = self.app.arch.lavoratori(az["id"])
        if not lav:
            messagebox.showinfo("Denuncia", "Nessun lavoratore in anagrafica per questa azienda.")
            return
        w = tk.Toplevel(self)
        w.title("Aggiungi riga")
        w.transient(self)
        cb = ttk.Combobox(w, values=[f"{l['cognome']} {l['nome']} – {l['cf']}" for l in lav],
                          state="readonly", width=50)
        cb.pack(padx=12, pady=12)
        cb.current(0)

        def ok():
            self.righe.append(nuova_riga(az, lavoratore_id=lav[cb.current()]["id"]))
            self.ridisegna()
            w.destroy()
        ttk.Button(w, text="Aggiungi", command=ok).pack(pady=(0, 12))

    def _indice(self):
        s = self.albero.selection()
        return int(s[0]) if s else None

    def duplica(self):
        i = self._indice()
        if i is not None:
            r = dict(self.righe[i], codice_retribuzione="", numero_giornate="", retribuzione="")
            self.righe.insert(i + 1, r)
            self.ridisegna()

    def elimina_riga(self):
        i = self._indice()
        if i is not None:
            del self.righe[i]
            self.ridisegna()

    def modifica_cella(self, ev):
        if self.editor:
            self.editor.destroy()
        riga, col = self.albero.identify_row(ev.y), self.albero.identify_column(ev.x)
        if not riga or not col:
            return
        k, _, _, tipo = COLONNE[int(col[1:]) - 1]
        if tipo is None:
            return
        x, y, w, h = self.albero.bbox(riga, col)
        i = int(riga)
        if tipo == "testo":
            e = ttk.Entry(self.albero)
            e.insert(0, self.righe[i].get(k, ""))
            leggi = e.get
        elif tipo == "SN":
            e = ttk.Combobox(self.albero, values=["", "S", "N"], state="readonly")
            e.set(self.righe[i].get(k, ""))
            leggi = e.get
        else:
            e = CampoCodice(self.albero, self.app, tipo, larghezza=40)
            e.set_codice(self.righe[i].get(k, ""))
            leggi = e.get_codice
            w = max(w, 320)
        e.place(x=x, y=y, width=w, height=h)
        e.focus_set()
        self.editor = e

        fatto = []

        def conferma(_=None):
            if fatto:
                return
            fatto.append(1)
            try:
                self.righe[i][k] = leggi().strip()
            except tk.TclError:
                pass
            e.destroy()
            self.editor = None
            self.ridisegna()
            self.albero.selection_set(str(i))

        def annulla(_=None):
            fatto.append(1)
            e.destroy()
            self.editor = None
        e.bind("<Return>", conferma)
        e.bind("<Tab>", conferma)
        e.bind("<Escape>", annulla)
        if isinstance(e, ttk.Combobox):
            e.bind("<<ComboboxSelected>>", conferma)
        e.bind("<FocusOut>", conferma)

    # -- controlli e generazione
    def controlla(self, mostra_ok=True):
        az = self.sel.azienda()
        if not az:
            return False
        errori, avvisi = flusso.controlli(self.app.arch, az, self.anno_mese(), self.denuncia_corrente())
        if errori or avvisi:
            Elenco(self, "Controlli", errori, avvisi)
        elif mostra_ok:
            messagebox.showinfo("Controlli", "Nessun problema trovato.")
        return not errori

    def genera(self):
        az = self.sel.azienda()
        if not az or not self.controlla(mostra_ok=False):
            return
        self.salva(silenzioso=True)
        try:
            root = flusso.costruisci(self.app.arch, [(az, self.anno_mese(), self.denuncia_corrente())])
            errori = flusso.valida(root)
        except Exception as ex:                             # noqa: BLE001
            messagebox.showerror("Flusso", f"Errore nella costruzione del flusso:\n{ex}")
            return
        if errori:
            Elenco(self, "Il flusso non supera lo schema XSD INPS", errori, [])
            return
        nome = f"{az['cf']}_{self.anno_mese().replace('-', '')}_PosAgri.xml"
        p = filedialog.asksaveasfilename(initialdir=cartella_flussi(), initialfile=nome,
                                         defaultextension=".xml", filetypes=[("Flusso XML", "*.xml")])
        if not p:
            return
        flusso.scrivi(root, p)
        if messagebox.askyesno("Flusso generato",
                               f"Flusso valido salvato in:\n{p}\n\nVa caricato sul sito INPS "
                               "(Trasmissione UNIEMENS). Aprire la cartella?"):
            apri_cartella(os.path.dirname(p))

    def importa_ricevute(self):
        import importa_ricevute
        importa_ricevute.avvia(self.app)
        self.apri()

    def importa_buste(self):
        try:
            import importa_buste
        except ImportError:
            importa_buste = None
        if importa_buste is None or not getattr(importa_buste, "PRONTO", False):
            messagebox.showinfo(
                "Importa buste paga",
                "L'importazione delle buste InfoPaghe sarà attivata appena disponibile il modello "
                "di lettura delle buste. Nel frattempo puoi inserire giornate e retribuzioni "
                "direttamente nella tabella.")
            return
        importa_buste.avvia(self)


class Elenco(tk.Toplevel):
    def __init__(self, master, titolo, errori, avvisi):
        super().__init__(master)
        self.title(titolo)
        self.geometry("760x420")
        t = tk.Text(self, wrap="word", font=("Segoe UI", 10))
        t.pack(fill="both", expand=True, padx=8, pady=8)
        t.tag_configure("e", foreground="#b00020")
        t.tag_configure("a", foreground="#8a5a00")
        for x in errori:
            t.insert("end", "✖ " + x + "\n", "e")
        for x in avvisi:
            t.insert("end", "⚠ " + x + "\n", "a")
        t.config(state="disabled")
        ttk.Button(self, text="Chiudi", command=self.destroy).pack(pady=(0, 8))


# ---------------------------------------------------------------- scheda Aggiornamenti
class SchedaAggiornamenti(ttk.Frame):
    NOMI = {"schema": "Schema di validazione XSD", "allegato": "Allegato tecnico (codifiche)",
            "documento": "Documento tecnico", "codici_contratto": "Codici contratto PosContributiva"}

    def __init__(self, master, app):
        super().__init__(master, padding=10)
        self.app = app
        self.info = ttk.Label(self, justify="left", font=("Consolas", 10))
        self.info.pack(anchor="w")
        b = ttk.Frame(self)
        b.pack(fill="x", pady=8)
        ttk.Button(b, text="Controlla aggiornamenti ora", command=lambda: app.controlla_aggiornamenti(False)).pack(side="left")
        ttk.Button(b, text="Scarica di nuovo tutto", command=lambda: app.controlla_aggiornamenti(True)).pack(side="left", padx=6)
        ttk.Button(b, text="Apri cartella documenti INPS", command=lambda: apri_cartella(cartella_inps())).pack(side="left")
        ttk.Button(b, text="Aggiorna il programma", command=lambda: app.controlla_programma(True)).pack(side="right")
        ttk.Label(b, text=f"Versione programma {VERSIONE}").pack(side="right", padx=8)

        ttk.Label(self, text="Consulta codifiche PosAgri", font=("Segoe UI", 10, "bold")).pack(anchor="w", pady=(10, 2))
        f = ttk.Frame(self)
        f.pack(fill="x")
        self.elem = ttk.Combobox(f, state="readonly", width=30)
        self.elem.pack(side="left")
        self.cerca = ttk.Entry(f, width=30)
        self.cerca.pack(side="left", padx=6)
        self.elem.bind("<<ComboboxSelected>>", lambda e: self.mostra())
        self.cerca.bind("<KeyRelease>", lambda e: self.mostra())
        self.tab = ttk.Treeview(self, columns=("c", "d"), show="headings", height=12)
        self.tab.heading("c", text="Codice")
        self.tab.heading("d", text="Descrizione")
        self.tab.column("c", width=80, anchor="center")
        self.tab.column("d", width=900)
        self.tab.pack(fill="both", expand=True, pady=4)
        self.log = tk.Text(self, height=6, font=("Consolas", 9))
        self.log.pack(fill="x")
        self.aggiorna()

    def aggiorna(self):
        s = inps_update.stato()
        righe = [f"Ultimo controllo: {s.get('ultimo_controllo') or 'mai'}"]
        for k, nome in self.NOMI.items():
            x = s["file"].get(k, {})
            righe.append(f"{nome:<34} vers. {x.get('versione', '-'):<8} {x.get('data', ''):<18} "
                         f"{x.get('origine', 'non ancora scaricato')}")
        self.info.config(text="\n".join(righe))
        self.elem["values"] = list(self.app.codifiche)
        if self.app.codifiche and not self.elem.get():
            self.elem.current(0)
        self.mostra()

    def mostra(self):
        self.tab.delete(*self.tab.get_children())
        d = self.app.codifiche.get(self.elem.get(), {}).get("codici", {})
        q = self.cerca.get().lower()
        for c, t in d.items():
            if not q or q in c.lower() or q in t.lower():
                self.tab.insert("", "end", values=(c, t))

    def scrivi_log(self, s):
        self.log.insert("end", s + "\n")
        self.log.see("end")


# ---------------------------------------------------------------- applicazione
class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(f"Uniemens Agricoli {VERSIONE} – flussi PosAgri")
        self.geometry("1280x760")
        try:
            ttk.Style().theme_use("vista" if sys.platform.startswith("win") else "clam")
        except tk.TclError:
            pass
        self.arch = Archivio()
        self.codifiche = inps_update.carica_codifiche()
        self.coda = queue.Queue()

        nb = ttk.Notebook(self)
        nb.pack(fill="both", expand=True)
        self.denuncia = SchedaDenuncia(nb, self)
        self.aziende = SchedaAziende(nb, self)
        self.lavoratori = SchedaLavoratori(nb, self)
        self.studio = SchedaStudio(nb, self)
        self.agg = SchedaAggiornamenti(nb, self)
        nb.add(self.denuncia, text="Denuncia mensile")
        nb.add(self.aziende, text="Aziende")
        nb.add(self.lavoratori, text="Lavoratori")
        nb.add(self.studio, text="Studio / mittente")
        nb.add(self.agg, text="Aggiornamenti INPS")
        nb.bind("<<NotebookTabChanged>>", lambda e: self.lavoratori.aggiorna())
        self.barra = ttk.Label(self, relief="sunken", anchor="w", padding=(6, 2))
        self.barra.pack(fill="x", side="bottom")
        self.stato("Pronto.")
        self.after(200, self._leggi_coda)
        if inps_update.da_controllare():
            self.after(800, lambda: self.controlla_aggiornamenti(False))
        if aggiorna_programma.in_exe():
            self.after(3000, lambda: self.controlla_programma(False))

    def controlla_programma(self, manuale):
        def lavoro():
            try:
                self.coda.put(("programma", (aggiorna_programma.disponibile(VERSIONE), manuale)))
            except Exception as e:                          # noqa: BLE001
                self.coda.put(("programma_err", (str(e), manuale)))
        threading.Thread(target=lavoro, daemon=True).start()

    def stato(self, s):
        self.barra.config(text=s)

    def aziende_cambiate(self):
        self.aziende.aggiorna()
        for sel in (self.denuncia.sel, self.lavoratori.sel):
            sel.ricarica()
        self.lavoratori.aggiorna()
        self.denuncia.apri()

    def controlla_aggiornamenti(self, forza):
        self.stato("Controllo aggiornamenti INPS in corso…")

        def lavoro():
            try:
                nov = inps_update.aggiorna(forza=forza, log=lambda s: self.coda.put(("log", s)))
                self.coda.put(("fine", nov))
            except Exception as e:                          # noqa: BLE001
                self.coda.put(("errore", str(e)))
        threading.Thread(target=lavoro, daemon=True).start()

    def _leggi_coda(self):
        try:
            while True:
                tipo, x = self.coda.get_nowait()
                if tipo == "log":
                    self.agg.scrivi_log(x)
                elif tipo == "programma":
                    rel, manuale = x
                    if rel and messagebox.askyesno(
                            "Aggiornamento disponibile",
                            f"È disponibile la versione {rel['versione']} (installata: {VERSIONE}).\n\n"
                            f"{rel['note'][:600]}\n\nAggiornare ora? Il programma si riavvierà."):
                        try:
                            self.denuncia.salva(silenzioso=True)
                            aggiorna_programma.installa(rel, log=self.stato)
                            self.after(500, self.destroy)
                        except Exception as e:              # noqa: BLE001
                            messagebox.showerror("Aggiornamento", f"Aggiornamento non riuscito:\n{e}")
                    elif not rel and manuale:
                        messagebox.showinfo("Aggiornamento", f"Hai già l'ultima versione ({VERSIONE}).")
                elif tipo == "programma_err":
                    err, manuale = x
                    if manuale:
                        messagebox.showwarning("Aggiornamento", f"Controllo non riuscito:\n{err}")
                elif tipo == "errore":
                    self.stato(f"Aggiornamento INPS non riuscito: {x}")
                else:
                    self.codifiche = inps_update.carica_codifiche()
                    for m in (self.aziende.modulo, self.lavoratori.modulo):
                        m.ricarica_codici()
                    self.agg.aggiorna()
                    self.stato("Documentazione INPS aggiornata: " + "; ".join(x) if x
                               else "Documentazione INPS già aggiornata.")
        except queue.Empty:
            pass
        self.after(300, self._leggi_coda)


if __name__ == "__main__":
    App().mainloop()
