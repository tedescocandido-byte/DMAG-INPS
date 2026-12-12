"""Costruzione e validazione del flusso Uniemens con la sezione <PosAgri>."""
import calendar
import datetime as dt
import re
import unicodedata

from lxml import etree

import inps_update

RE_CF = re.compile(r"^([A-Z]{6}[0-9]{2}[A-Z][0-9]{2}[A-Z][0-9A-Z]{3}[A-Z]|[0-9]{11})$")


def _ascii_maiuscolo(s, ammessi=r"[^A-Z0-9 /,@.\^\-*()+'\"&#]"):
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().upper()
    return re.sub(ammessi, " ", s).strip()


def _nome_persona(s, maxlen):
    s = (s or "").strip()
    s = re.sub(r"[^.òàùèìa-zA-Z'\-\s]", "", s)
    return s[:maxlen]


def euro(v):
    """Importo in unità di euro (arrotondato), come richiesto per gli elementi di tipo Importo."""
    if v in (None, ""):
        return None
    if isinstance(v, str):
        v = v.replace("€", "").replace(" ", "")
        if "," in v:
            v = v.replace(".", "").replace(",", ".")
    n = float(v)
    return str(int(n + 0.5)) if n >= 0 else None


def _data(s):
    """Accetta GG/MM/AAAA o AAAA-MM-GG; restituisce date o None."""
    s = (s or "").strip()
    if not s:
        return None
    for fmt in ("%d/%m/%Y", "%Y-%m-%d", "%d-%m-%Y", "%d.%m.%Y"):
        try:
            return dt.datetime.strptime(s, fmt).date()
        except ValueError:
            pass
    raise ValueError(f"data non valida: {s}")


def _sub(parent, tag, testo=None):
    e = etree.SubElement(parent, tag)
    if testo is not None:
        e.text = str(testo)
    return e


def controlli(archivio, azienda, anno_mese, den):
    """Controlli di merito prima della generazione. Restituisce (errori, avvisi)."""
    errori, avvisi = [], []
    m = archivio.dati["mittente"]
    for k, nome in (("CFPersonaMittente", "CF persona mittente"), ("CFMittente", "CF mittente"),
                    ("RagSocMittente", "Ragione sociale mittente")):
        if not m.get(k):
            errori.append(f"Dati mittente: manca {nome} (scheda Studio).")
    if m.get("CFPersonaMittente") and not re.match(r"^[A-Z]{6}\d{2}[A-Z]\d{2}[A-Z][0-9A-Z]{3}[A-Z]$", m["CFPersonaMittente"].upper()):
        errori.append("Dati mittente: il CF persona mittente deve essere un codice fiscale di 16 caratteri.")
    if not RE_CF.match((azienda.get("cf") or "").upper()):
        errori.append(f"Azienda {azienda.get('ragione_sociale')}: codice fiscale non valido.")
    if not re.match(r"^[1-9]\d{0,7}$", azienda.get("cida") or ""):
        errori.append(f"Azienda {azienda.get('ragione_sociale')}: CIDA mancante o non valido (max 8 cifre).")
    anno, mese = map(int, anno_mese.split("-"))
    ultimo = dt.date(anno, mese, calendar.monthrange(anno, mese)[1])
    primo = dt.date(anno, mese, 1)
    giorni_mese = ultimo.day
    righe = den.get("righe", [])
    if not righe:
        errori.append("La denuncia non ha righe.")
    for i, r in enumerate(righe, 1):
        lav = archivio.lavoratore(r["lavoratore_id"])
        if not lav:
            errori.append(f"Riga {i}: lavoratore non trovato in anagrafica.")
            continue
        chi = f"{lav['cognome']} {lav['nome']}"
        if not RE_CF.match(lav["cf"].upper()):
            errori.append(f"{chi}: codice fiscale non valido.")
        if not (lav.get("codice_contratto") or azienda.get("codice_contratto")):
            errori.append(f"{chi}: manca il codice contratto.")
        for campo, nome in (("area", "area"), ("livello", "livello")):
            if not lav.get(campo):
                errori.append(f"{chi}: manca {nome}.")
        if not (lav.get("categoria") or azienda.get("categoria")):
            errori.append(f"{chi}: manca la categoria contrattuale.")
        if not (lav.get("zona_tariffaria") or azienda.get("zona_tariffaria")):
            errori.append(f"{chi}: manca la zona tariffaria (lavoratore o azienda).")
        istat = lav.get("codice_istat_fondo") or azienda.get("codice_istat_fondo")
        if not re.match(r"^\d{6}$", istat or ""):
            errori.append(f"{chi}: codice ISTAT del fondo mancante o non di 6 cifre.")
        try:
            da = _data(lav.get("data_assunzione"))
            dc = _data(r.get("data_cessazione") or lav.get("data_cessazione"))
        except ValueError as e:
            errori.append(f"{chi}: {e}")
            continue
        if not da:
            errori.append(f"{chi}: manca la data di assunzione.")
        elif da > ultimo:
            errori.append(f"{chi}: assunto dopo il mese della denuncia.")
        if dc and dc < primo:
            avvisi.append(f"{chi}: cessato prima del mese della denuncia.")
        g = r.get("numero_giornate")
        if g not in (None, ""):
            try:
                gi = int(g)
                if gi < 0 or gi > giorni_mese:
                    errori.append(f"{chi}: giornate ({gi}) oltre i giorni del mese ({giorni_mese}).")
            except ValueError:
                errori.append(f"{chi}: numero giornate non numerico.")
        elif lav["tipo_manodopera"] == "1" and r.get("codice_retribuzione", "O") == "O":
            avvisi.append(f"{chi}: OTD senza giornate lavorate.")
        try:
            euro(r.get("retribuzione"))
        except ValueError:
            errori.append(f"{chi}: retribuzione non numerica.")
    return errori, avvisi


def costruisci(archivio, aziende_mesi):
    """aziende_mesi: lista di (azienda, anno_mese, denuncia). Restituisce l'albero XML."""
    m = archivio.dati["mittente"]
    root = etree.Element("DenunceMensili")
    dm = _sub(root, "DatiMittente")
    dm.set("Tipo", str(m.get("Tipo") or "2"))
    _sub(dm, "CFPersonaMittente", m["CFPersonaMittente"].upper().strip())
    _sub(dm, "RagSocMittente", _ascii_maiuscolo(m["RagSocMittente"])[:50])
    _sub(dm, "CFMittente", m["CFMittente"].upper().strip())
    _sub(dm, "CFSoftwarehouse", (m.get("CFSoftwarehouse") or m["CFMittente"]).upper().strip())
    if m.get("SedeINPS"):
        _sub(dm, "SedeINPS", m["SedeINPS"].strip())

    for azienda, anno_mese, den in aziende_mesi:
        az = _sub(root, "Azienda")
        _sub(az, "AnnoMeseDenuncia", anno_mese)
        _sub(az, "CFAzienda", azienda["cf"].upper().strip())
        _sub(az, "RagSocAzienda", _ascii_maiuscolo(azienda["ragione_sociale"])[:50])

        # raggruppa per tipo manodopera (1 OTD, 2 OTI): una <PosAgri> per ciascuno
        gruppi = {}
        for r in den["righe"]:
            lav = archivio.lavoratore(r["lavoratore_id"])
            gruppi.setdefault(lav["tipo_manodopera"], {}).setdefault(lav["id"], (lav, []))[1].append(r)

        for tipo in sorted(gruppi):
            pa = _sub(az, "PosAgri")
            pa.set("TipoDichiarazione", den.get("tipo_dichiarazione", "P"))
            _sub(pa, "CIDA", azienda["cida"].strip())
            if azienda.get("tipo_ditta2"):
                _sub(pa, "TipoDitta2", azienda["tipo_ditta2"])
            _sub(pa, "TipoManodopera", tipo)
            cf_distinti = set()
            for lav, righe in gruppi[tipo].values():
                cf_distinti.add(lav["cf"].upper())
                di = _sub(pa, "DenunciaAgriIndividuale")
                _sub(di, "CodiceFiscaleLavoratore", lav["cf"].upper().strip())
                _sub(di, "Cognome", _nome_persona(lav["cognome"], 40))
                _sub(di, "Nome", _nome_persona(lav["nome"], 30))
                if lav.get("unilav"):
                    _sub(di, "UnilavCod", lav["unilav"].strip())
                for r in righe:
                    _dati_retribuzione(di, azienda, lav, r)
            da = _sub(pa, "DenunciaAgriAziendale")
            _sub(da, "QuadraturaNumLav", len(cf_distinti))
            _sub(da, "FlagAutRisPreInt", azienda.get("flag_aut_ris_pre_int") or "S")
            _sub(da, "DichBeneficiContributivi", azienda.get("dich_benefici_contributivi") or "S")
            _sub(da, "DichTrattQuotaLav", azienda.get("dich_tratt_quota_lav") or "S")
            if azienda.get("piu_di_50_dipendenti") in ("S", "N"):
                _sub(da, "PiuDi50Dipendenti", azienda["piu_di_50_dipendenti"])
    return root


def _dati_retribuzione(di, azienda, lav, r):
    d = _sub(di, "DatiAgriRetribuzione")
    _sub(d, "ZonaTariffaria", lav.get("zona_tariffaria") or azienda.get("zona_tariffaria"))
    tc = _sub(d, "TipoContratto")
    _sub(tc, "CodiceContratto", lav.get("codice_contratto") or azienda.get("codice_contratto") or "001")
    tr = _sub(d, "TipoRetribuzione")
    _sub(tr, "CodiceRetribuzione", r.get("codice_retribuzione") or azienda.get("codice_retribuzione") or "O")
    if r.get("tipo_retrib_particolare"):
        _sub(tr, "TipoRetribParticolare", r["tipo_retrib_particolare"])
    if r.get("numero_giornate") not in (None, ""):
        _sub(d, "NumeroGiornate", int(r["numero_giornate"]))
    _sub(d, "CodiceIstatFondo", lav.get("codice_istat_fondo") or azienda.get("codice_istat_fondo"))
    _sub(d, "DataAssunzione", _data(lav["data_assunzione"]).isoformat())
    dc = _data(r.get("data_cessazione") or lav.get("data_cessazione"))
    if dc:
        _sub(d, "DataCessazione", dc.isoformat())
    if r.get("codice_part_time"):
        pt = _sub(d, "PartTimeGOR")
        _sub(pt, "CodicePartTimeGOR", r["codice_part_time"])
        if r.get("ore_part_time"):
            ore = float(str(r["ore_part_time"]).replace(",", "."))
            _sub(pt, "OrePartTimeGOR", int(round(ore * 100)))
    rtg = euro(r.get("retrib_teorica_giorn") or lav.get("retrib_teorica_giorn"))
    if rtg:
        _sub(d, "RetribTeoricaGiorn", rtg)
    if lav.get("num_mens_contr"):
        n = float(str(lav["num_mens_contr"]).replace(",", "."))
        _sub(d, "NumMensContr", int(round(n * 1000)) if n < 100 else int(n))
    ret = euro(r.get("retribuzione"))
    if ret is not None:
        _sub(d, "Retribuzione", ret)
    agio = r.get("cod_agio") or lav.get("cod_agio")
    if agio:
        ag = _sub(d, "AgevolazioneAgr")
        _sub(ag, "CodAGIO", agio)
    _sub(d, "CategoriaContrattuale", lav.get("categoria") or azienda.get("categoria"))
    _sub(d, "Area", lav["area"])
    _sub(d, "Livello", lav["livello"])
    _sub(d, "FlagRiallineamento", lav.get("flag_riallineamento") or "N")
    _sub(d, "FlagEmersioneLav", lav.get("flag_emersione") or "N")
    _sub(d, "FlagDimissioni", r.get("flag_dimissioni") or lav.get("flag_dimissioni") or "N")


def valida(root, xsd_path=None):
    """Valida sull'XSD ufficiale INPS. Restituisce la lista degli errori (vuota se valido)."""
    schema = etree.XMLSchema(etree.parse(xsd_path or inps_update.percorso_schema()))
    doc = etree.ElementTree(root)
    if schema.validate(doc):
        return []
    return [f"riga {e.line}: {e.message}" for e in schema.error_log]


def scrivi(root, percorso):
    etree.ElementTree(root).write(percorso, encoding="UTF-8", xml_declaration=True, pretty_print=True)
