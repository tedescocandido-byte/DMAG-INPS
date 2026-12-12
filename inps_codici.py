"""Estrazione delle codifiche PosAgri (Appendice I) dall'Allegato tecnico INPS in PDF.

Legge le posizioni del testo nel PDF: nella tabella dell'allegato il codice è
centrato verticalmente rispetto alla sua descrizione, quindi il confine tra due
voci viene scelto combinando lo spazio tra le righe e la centratura del codice.
"""
import re

X_DESCR = 88.0          # le descrizioni iniziano oltre questa ascissa
RE_FOOT = re.compile(r"^\d+\s+di\s+\d+$")
RE_HEAD = re.compile(r"^(Elemento|Attributo)\s+([A-Za-z0-9_]+)$")
RE_COD = re.compile(r"^[A-Z0-9_]{1,12}$")


def _righe_pagina(page):
    frammenti = []

    def vis(text, cm, tm, fd, fs):
        if text and text.strip():
            x = tm[4] * cm[0] + cm[4]
            y = tm[5] * cm[3] + cm[5]
            frammenti.append((y, x, text))

    page.extract_text(visitor_text=vis)
    frammenti.sort(key=lambda f: (-f[0], f[1]))
    righe = []
    for y, x, t in frammenti:
        if righe and abs(righe[-1]["y"] - y) < 1.6:
            righe[-1]["seg"].append((x, t))
        else:
            righe.append({"y": y, "seg": [(x, t)]})
    for r in righe:
        r["seg"].sort()
    return righe


def _testo(segs):
    """Unisce i frammenti di una riga. Nel PDF gli spazi veri sono quasi sempre
    caratteri espliciti: se ne aggiunge uno solo per vuoti ampi tra lettere/cifre
    o attorno al trattino lungo."""
    s = ""
    fine = None
    for x, t in segs:
        if s and not s.endswith(" ") and not t.startswith(" "):
            largo = fine is not None and x > fine + 4.6
            if (largo and s[-1].isalnum() and t[0].isalnum()) or t[0] == "–" or s[-1] == "–":
                s += " "
        s += t
        fine = x + len(t.rstrip()) * 4.7
    return re.sub(r"\s+", " ", s).strip()


def _fine_frase(s):
    return bool(re.search(r"[.)\]]\s*$", s))


def _assegna(codici, descr):
    """codici: [(y, cod)], descr: [(y, testo)] ordinati per y decrescente.
    Restituisce {cod: [testi]} e le eventuali righe iniziali senza codice."""
    out = {c: [] for _, c in codici}
    if not codici:
        return out, [t for _, t in descr]
    # indice di inizio per ogni voce
    i0 = 0
    testa = []
    # righe sopra il primo codice: appartengono alla prima voce solo se la centratura lo permette
    for k, (yc, cod) in enumerate(codici):
        sotto = [j for j in range(i0, len(descr))]
        if k + 1 < len(codici):
            yn = codici[k + 1][0]
            # candidati: confine dopo la riga j (j = ultima riga della voce k)
            cand = [j for j in range(i0, len(descr)) if descr[j][0] > yn + 0.5]
            best, bscore = None, None
            for j in cand:
                top = descr[i0][0] if i0 <= j else yc
                bot = descr[j][0]
                if bot > yc + 0.5:      # la voce deve arrivare almeno alla riga del codice
                    continue
                gap = descr[j][0] - descr[j + 1][0] if j + 1 < len(descr) else 30
                imb = abs((top + bot) / 2 - yc)
                score = gap - 2 * imb + (1.5 if _fine_frase(descr[j][1]) else 0)
                if bscore is None or score > bscore:
                    best, bscore = j, score
            if best is None:
                best = i0 - 1
        else:
            best = len(descr) - 1
        out[cod] = [t for _, t in descr[i0:best + 1]]
        i0 = best + 1
    return out, testa


def estrai_codifiche(pdf_path):
    """Restituisce {nome: {"percorso": str, "codici": {cod: descrizione}}} per l'Appendice I."""
    import pypdf
    r = pypdf.PdfReader(pdf_path)
    # pagine dell'appendice I (in fondo al documento)
    start = None
    for i in range(len(r.pages) - 1, max(-1, len(r.pages) - 60), -1):
        tx = r.pages[i].extract_text() or ""
        if "APPENDICE I" in tx.upper() and "POSAGRI" in tx.upper().replace(" ", ""):
            start = i
            if "TipoDitta2" in tx:
                break
    if start is None:
        raise ValueError("Appendice I non trovata nell'Allegato tecnico")

    ris = {}
    nome = None
    percorso = ""
    in_tab = False
    for pi in range(start, len(r.pages)):
        codici, descr = [], []

        def chiudi_pagina():
            if nome and (codici or descr):
                voci, testa = _assegna(codici, descr)
                d = ris.setdefault(nome, {"percorso": percorso, "codici": {}})
                d["percorso"] = d["percorso"] or percorso
                if testa and d["codici"]:
                    ultimo = list(d["codici"])[-1]
                    d["codici"][ultimo] += " " + " ".join(testa)
                for c, tt in voci.items():
                    d["codici"][c] = (d["codici"].get(c, "") + " " + " ".join(tt)).strip()

        for riga in _righe_pagina(r.pages[pi]):
            if riga["y"] < 40:      # fuori dall'area del testo
                continue
            tutto = _testo(riga["seg"])
            if RE_FOOT.match(tutto):
                continue
            x0 = riga["seg"][0][0]
            m = re.match(r"^(Elemento|Attributo)\s+(.+)$", tutto)
            if m and x0 < 60 and re.fullmatch(r"[A-Za-z0-9_]+", m.group(2).replace(" ", "")):
                m = (None, None, m.group(2).replace(" ", ""))
                m = type("M", (), {"group": lambda self, i, _m=m: _m[i]})()
                chiudi_pagina()
                codici, descr = [], []
                nome, percorso, in_tab = m.group(2), "", False
                continue
            if nome is None:
                continue
            if re.match(r"^(Elemento|Attributo)\b", tutto):
                continue
            if tutto.startswith("Percorso"):
                percorso = "".join(tutto.split()[1:])
                continue
            if re.match(r"^Cod(ice|\.)?\s+Descrizione", tutto):
                in_tab = True
                continue
            if not in_tab:
                continue
            sx = [s for s in riga["seg"] if s[0] < X_DESCR]
            dx = [s for s in riga["seg"] if s[0] >= X_DESCR]
            cod = _testo(sx)
            if cod and RE_COD.match(cod.replace(" ", "")):
                codici.append((riga["y"], cod.replace(" ", "")))
            if dx:
                descr.append((riga["y"], _testo(dx)))
        chiudi_pagina()
    for d in ris.values():
        for c in d["codici"]:
            d["codici"][c] = re.sub(r"\s+", " ", d["codici"][c]).strip()
    return ris


if __name__ == "__main__":
    import sys
    d = estrai_codifiche(sys.argv[1])
    for k, v in d.items():
        print("==", k, len(v["codici"]), v["percorso"])
        for c, t in list(v["codici"].items())[: int(sys.argv[2]) if len(sys.argv) > 2 else 8]:
            print("  ", c, "|", t[:120])
