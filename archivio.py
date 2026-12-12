"""Archivio dati in un file JSON (con copia di sicurezza a ogni salvataggio)."""
import json
import os
import shutil
import uuid

from percorsi import cartella_dati

FILE = os.path.join(cartella_dati(), "dati.json")

VUOTO = {
    "mittente": {
        "Tipo": "2",                 # 2 = Consulente del lavoro
        "CFPersonaMittente": "",
        "RagSocMittente": "",
        "CFMittente": "",
        "CFSoftwarehouse": "",
        "SedeINPS": "",
    },
    "aziende": [],
    "lavoratori": [],
    "denunce": {},                   # chiave "<id_azienda>|AAAA-MM"
}

AZIENDA_DEFAULT = {
    "cf": "", "ragione_sociale": "", "cida": "", "codice_aziendale": "", "tipo_ditta2": "",
    "zona_tariffaria": "", "codice_istat_fondo": "", "categoria": "01",
    "codice_contratto": "001",       # tipo contratto predefinito per i lavoratori
    "codice_retribuzione": "O",      # tipo retribuzione predefinito per le righe della denuncia
    "flag_aut_ris_pre_int": "S", "dich_benefici_contributivi": "S",
    "dich_tratt_quota_lav": "S", "piu_di_50_dipendenti": "N", "note": "",
}

LAVORATORE_DEFAULT = {
    "azienda_id": "", "cf": "", "cognome": "", "nome": "",
    "tipo_manodopera": "1",          # 1 = OTD, 2 = OTI
    "data_assunzione": "", "data_cessazione": "",
    "codice_contratto": "001", "categoria": "01", "area": "3", "livello": "01",
    "zona_tariffaria": "", "codice_istat_fondo": "",
    "num_mens_contr": "", "retrib_teorica_giorn": "",
    "cod_agio": "", "unilav": "",
    "flag_riallineamento": "N", "flag_emersione": "N", "flag_dimissioni": "N",
    "note": "",
}

RIGA_DEFAULT = {
    "lavoratore_id": "", "codice_retribuzione": "O", "tipo_retrib_particolare": "",
    "numero_giornate": "", "retribuzione": "", "retrib_teorica_giorn": "",
    "cod_agio": "", "codice_part_time": "", "ore_part_time": "",
    "data_cessazione": "", "flag_dimissioni": "",
}


def nuovo_lavoratore(azienda, **kw):
    """Lavoratore con i valori predefiniti (categoria 01, area 3, livello 01) e il contratto dell'azienda."""
    return dict(LAVORATORE_DEFAULT, azienda_id=azienda.get("id", ""),
                codice_contratto=azienda.get("codice_contratto") or LAVORATORE_DEFAULT["codice_contratto"], **kw)


def nuova_riga(azienda, **kw):
    """Riga di denuncia con il tipo retribuzione predefinito dell'azienda."""
    return dict(RIGA_DEFAULT, codice_retribuzione=azienda.get("codice_retribuzione") or "O", **kw)


def nuovo_id():
    return uuid.uuid4().hex[:12]


class Archivio:
    def __init__(self, file=FILE):
        self.file = file
        self.dati = json.loads(json.dumps(VUOTO))
        if os.path.exists(file):
            with open(file, encoding="utf-8") as f:
                caricati = json.load(f)
            self.dati.update(caricati)
            for k, v in VUOTO["mittente"].items():
                self.dati["mittente"].setdefault(k, v)

    def salva(self):
        if os.path.exists(self.file):
            shutil.copy2(self.file, self.file + ".bak")
        tmp = self.file + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self.dati, f, ensure_ascii=False, indent=1)
        os.replace(tmp, self.file)

    # --- aziende
    def aziende(self):
        return sorted(self.dati["aziende"], key=lambda a: a["ragione_sociale"].upper())

    def azienda(self, id_):
        return next((a for a in self.dati["aziende"] if a["id"] == id_), None)

    def salva_azienda(self, a):
        if not a.get("id"):
            a["id"] = nuovo_id()
            self.dati["aziende"].append(a)
        else:
            i = next(i for i, x in enumerate(self.dati["aziende"]) if x["id"] == a["id"])
            self.dati["aziende"][i] = a
        self.salva()
        return a

    def elimina_azienda(self, id_):
        self.dati["aziende"] = [a for a in self.dati["aziende"] if a["id"] != id_]
        self.dati["lavoratori"] = [l for l in self.dati["lavoratori"] if l["azienda_id"] != id_]
        self.dati["denunce"] = {k: v for k, v in self.dati["denunce"].items() if not k.startswith(id_ + "|")}
        self.salva()

    # --- lavoratori
    def lavoratori(self, azienda_id=None):
        l = [x for x in self.dati["lavoratori"] if azienda_id is None or x["azienda_id"] == azienda_id]
        return sorted(l, key=lambda x: (x["cognome"].upper(), x["nome"].upper()))

    def lavoratore(self, id_):
        return next((x for x in self.dati["lavoratori"] if x["id"] == id_), None)

    def cerca_lavoratore(self, azienda_id, cf):
        cf = (cf or "").upper().strip()
        return next((x for x in self.dati["lavoratori"]
                     if x["azienda_id"] == azienda_id and x["cf"].upper() == cf), None)

    def salva_lavoratore(self, l):
        if not l.get("id"):
            l["id"] = nuovo_id()
            self.dati["lavoratori"].append(l)
        else:
            i = next(i for i, x in enumerate(self.dati["lavoratori"]) if x["id"] == l["id"])
            self.dati["lavoratori"][i] = l
        self.salva()
        return l

    def elimina_lavoratore(self, id_):
        self.dati["lavoratori"] = [l for l in self.dati["lavoratori"] if l["id"] != id_]
        self.salva()

    # --- denunce mensili
    @staticmethod
    def chiave(azienda_id, anno_mese):
        return f"{azienda_id}|{anno_mese}"

    def denuncia(self, azienda_id, anno_mese):
        return self.dati["denunce"].get(self.chiave(azienda_id, anno_mese))

    def salva_denuncia(self, azienda_id, anno_mese, den):
        self.dati["denunce"][self.chiave(azienda_id, anno_mese)] = den
        self.salva()
