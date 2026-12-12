"""Scarica in autonomia dal sito INPS schema XSD, allegato tecnico e documentazione Uniemens.

Prima legge la pagina INPS "Trasmissione UNIEMENS per datori di lavoro di aziende
private" per trovare i link e i numeri di versione aggiornati; se la pagina non
risponde usa gli indirizzi diretti conosciuti.
"""
import datetime as dt
import hashlib
import html
import io
import json
import os
import re
import shutil
import urllib.request
import zipfile

from percorsi import cartella_inps, risorsa

PAGINA = ("https://www.inps.it/it/it/dettaglio-scheda.it.schede-servizio-strumento."
          "schede-servizi.50252.trasmissione-uniemens-per-datori-di-lavoro-di-aziende-private.html")
BASE = "https://www.inps.it/content/dam/inps-site/pdf/prestazioni-e-servizi/uniemens-aziende-private/"

# chiave -> (parole da cercare nel testo del link, indirizzo di riserva, nome file locale)
DOCUMENTI = {
    "schema": (("schema di validazione",), BASE + "UniEMENSind.zip", "UniEMENSind.zip"),
    "allegato": (("allegato tecnico",), BASE + "UniemensInd_AllegatoTecnico.pdf", "AllegatoTecnico.pdf"),
    "documento": (("documento tecnico",),
                  "https://www.inps.it/content/dam/inps-site/pdf/prestazioni-e-servizi/UniEMENSind.pdf",
                  "DocumentoTecnico.pdf"),
    "codici_contratto": (("codici contratto",), BASE + "CodContrUniemens_AZConDip.xlsx",
                         "CodiciContratto.xlsx"),
}

UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) UniemensAgri/1.0"}
FILE_STATO = os.path.join(cartella_inps(), "stato.json")


def _get(url, timeout=60):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def stato():
    if os.path.exists(FILE_STATO):
        with open(FILE_STATO, encoding="utf-8") as f:
            return json.load(f)
    with open(risorsa("versioni.json"), encoding="utf-8") as f:
        v = json.load(f)
    return {"ultimo_controllo": "", "file": {k: {"versione": x["versione"], "data": x["data"],
                                                 "origine": "incluso nel programma"}
                                             for k, x in v.items()}}


def _salva_stato(s):
    with open(FILE_STATO, "w", encoding="utf-8") as f:
        json.dump(s, f, ensure_ascii=False, indent=1)


def leggi_link_pagina():
    """Restituisce {chiave: (url, versione, data)} trovati sulla pagina INPS."""
    testo = _get(PAGINA, timeout=40).decode("utf-8", "replace")
    trovati = {}
    for m in re.finditer(r'<a\b[^>]*href="([^"]+\.(?:zip|pdf|xlsx))"[^>]*>(.*?)</a>', testo, re.S | re.I):
        href, etichetta = m.group(1), html.unescape(re.sub(r"<[^>]+>", " ", m.group(2)))
        etichetta = re.sub(r"\s+", " ", etichetta).strip()
        if href.startswith("/"):
            href = "https://www.inps.it" + href
        low = etichetta.lower()
        for chiave, (parole, _, _) in DOCUMENTI.items():
            if chiave in trovati:
                continue
            if all(p in low for p in parole):
                v = re.search(r"vers\.?\s*([\d.]+\d)", etichetta, re.I)
                d = re.search(r"del\s+(\d{1,2}\s+\w+\s+\d{4}|\d{2}/\d{2}/\d{4})", etichetta, re.I)
                trovati[chiave] = (href, v.group(1) if v else "", d.group(1) if d else "")
    return trovati


def percorso_locale(chiave):
    return os.path.join(cartella_inps(), DOCUMENTI[chiave][2])


def percorso_schema():
    p = os.path.join(cartella_inps(), "schema.xsd")
    return p if os.path.exists(p) else risorsa("schema.xsd")


def percorso_codifiche():
    p = os.path.join(cartella_inps(), "codifiche.json")
    return p if os.path.exists(p) else risorsa("codifiche.json")


def carica_codifiche():
    with open(percorso_codifiche(), encoding="utf-8") as f:
        return json.load(f)


def _installa_schema(dati_zip):
    """Estrae l'XSD dallo zip e lo attiva solo se lxml lo compila senza errori."""
    from lxml import etree
    with zipfile.ZipFile(io.BytesIO(dati_zip)) as z:
        nomi = [n for n in z.namelist() if n.lower().endswith(".xsd")]
        if not nomi:
            raise ValueError("nello zip non c'è nessun file .xsd")
        xsd = z.read(nomi[0])
    etree.XMLSchema(etree.fromstring(xsd))
    tmp = os.path.join(cartella_inps(), "schema.xsd.tmp")
    with open(tmp, "wb") as f:
        f.write(xsd)
    os.replace(tmp, os.path.join(cartella_inps(), "schema.xsd"))


def _installa_codifiche(pdf_path):
    from inps_codici import estrai_codifiche
    d = estrai_codifiche(pdf_path)
    if len(d.get("CodiceContratto", {}).get("codici", {})) < 30 or "CodiceRetribuzione" not in d:
        raise ValueError("lettura dell'Appendice I non riuscita: codifiche precedenti mantenute")
    with open(os.path.join(cartella_inps(), "codifiche.json"), "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=1)


def aggiorna(forza=False, log=print):
    """Controlla e scarica gli aggiornamenti. Restituisce l'elenco delle novità."""
    s = stato()
    novita = []
    raggiunto = False
    try:
        link = leggi_link_pagina()
        raggiunto = True
        log("Pagina INPS letta.")
    except Exception as e:                                   # noqa: BLE001
        link = {}
        log(f"Pagina INPS non raggiungibile ({e}); uso gli indirizzi diretti.")

    for chiave, (_, url_riserva, _) in DOCUMENTI.items():
        url, versione, data = link.get(chiave, (url_riserva, "", ""))
        prec = s["file"].get(chiave, {})
        locale = percorso_locale(chiave)
        if (not forza and versione and versione == prec.get("versione")
                and os.path.exists(locale)):
            continue
        try:
            dati = _get(url)
            raggiunto = True
        except Exception as e:                               # noqa: BLE001
            log(f"{chiave}: download non riuscito ({e}).")
            continue
        impronta = hashlib.sha256(dati).hexdigest()
        if impronta == prec.get("sha256") and os.path.exists(locale) and not forza:
            continue
        with open(locale + ".tmp", "wb") as f:
            f.write(dati)
        os.replace(locale + ".tmp", locale)
        esito = "scaricato"
        try:
            if chiave == "schema":
                _installa_schema(dati)
                esito = "schema XSD aggiornato"
            elif chiave == "allegato":
                _installa_codifiche(locale)
                esito = "codifiche PosAgri aggiornate"
        except Exception as e:                               # noqa: BLE001
            esito = f"scaricato ma non attivato: {e}"
        s["file"][chiave] = {"versione": versione or prec.get("versione", ""), "data": data,
                             "url": url, "sha256": impronta, "origine": "sito INPS",
                             "scaricato_il": dt.datetime.now().strftime("%d/%m/%Y %H:%M")}
        novita.append(f"{chiave}: {esito}" + (f" (vers. {versione})" if versione else ""))
        log(novita[-1])
    if not raggiunto:
        raise ConnectionError("sito INPS non raggiungibile: verrà ritentato al prossimo avvio")
    s["ultimo_controllo"] = dt.datetime.now().strftime("%d/%m/%Y %H:%M")
    _salva_stato(s)
    return novita


def da_controllare(ore=20):
    """True se l'ultimo controllo è più vecchio di `ore` ore."""
    u = stato().get("ultimo_controllo")
    if not u:
        return True
    try:
        t = dt.datetime.strptime(u, "%d/%m/%Y %H:%M")
    except ValueError:
        return True
    return dt.datetime.now() - t > dt.timedelta(hours=ore)


def ripristina_inclusi():
    """Torna allo schema e alle codifiche inclusi nel programma."""
    for n in ("schema.xsd", "codifiche.json", "stato.json"):
        p = os.path.join(cartella_inps(), n)
        if os.path.exists(p):
            shutil.move(p, p + ".old")
