"""Test di base: un flusso PosAgri costruito con dati di prova deve superare l'XSD INPS incluso."""
import os
import sys
import tempfile
import unittest

QUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(QUI))
os.environ["APPDATA"] = tempfile.mkdtemp()

import flusso  # noqa: E402
from archivio import AZIENDA_DEFAULT, LAVORATORE_DEFAULT, RIGA_DEFAULT, Archivio  # noqa: E402
from archivio import nuova_riga, nuovo_lavoratore  # noqa: E402
from importa_ricevute import applica, leggi_testo  # noqa: E402

RISORSE = os.path.join(os.path.dirname(QUI), "risorse")


def archivio_prova():
    a = Archivio(os.path.join(os.environ["APPDATA"], "prova.json"))
    a.dati["mittente"].update(CFPersonaMittente="RSSMRA80A01H501U", RagSocMittente="Studio Prova",
                              CFMittente="RSSMRA80A01H501U")
    az = a.salva_azienda(dict(AZIENDA_DEFAULT, cf="01234567890", ragione_sociale="Azienda Agricola Prova",
                              cida="12345", zona_tariffaria="04", codice_istat_fondo="072039"))
    otd = a.salva_lavoratore(dict(LAVORATORE_DEFAULT, azienda_id=az["id"], cf="BNCLGU90A01A662Y",
                                  cognome="Bianchi", nome="Luigi", tipo_manodopera="1",
                                  data_assunzione="01/09/2026", area="3", livello="03", categoria="01"))
    oti = a.salva_lavoratore(dict(LAVORATORE_DEFAULT, azienda_id=az["id"], cf="VRDGNN75B02A662Z",
                                  cognome="Verdi", nome="Gianni", tipo_manodopera="2",
                                  data_assunzione="02/05/2019", area="2", livello="02", num_mens_contr="14"))
    den = {"tipo_dichiarazione": "P", "righe": [
        dict(RIGA_DEFAULT, lavoratore_id=otd["id"], numero_giornate="13", retribuzione="1021,00"),
        dict(RIGA_DEFAULT, lavoratore_id=oti["id"], numero_giornate="22", retribuzione="1890"),
    ]}
    return a, az, den


class TestFlusso(unittest.TestCase):
    def test_valido_su_xsd(self):
        a, az, den = archivio_prova()
        errori, _ = flusso.controlli(a, az, "2026-09", den)
        self.assertEqual(errori, [])
        root = flusso.costruisci(a, [(az, "2026-09", den)])
        self.assertEqual(flusso.valida(root, os.path.join(RISORSE, "schema.xsd")), [])
        self.assertEqual(len(root.findall(".//PosAgri")), 2)      # una per OTD e una per OTI

    def test_piu_di_50_e_default_azienda(self):
        a, az, den = archivio_prova()
        az.update(piu_di_50_dipendenti="N", codice_contratto="002", codice_retribuzione="O")
        root = flusso.costruisci(a, [(az, "2026-09", den)])
        self.assertEqual(flusso.valida(root, os.path.join(RISORSE, "schema.xsd")), [])
        self.assertEqual(root.find(".//PiuDi50Dipendenti").text, "N")

    def test_default_lavoratore_e_riga(self):
        lav = nuovo_lavoratore({"id": "x", "codice_contratto": "002"})
        self.assertEqual((lav["categoria"], lav["area"], lav["livello"], lav["codice_contratto"]),
                         ("01", "3", "01", "002"))
        self.assertEqual(nuova_riga({"codice_retribuzione": "C"})["codice_retribuzione"], "C")
        self.assertEqual(nuova_riga({})["codice_retribuzione"], "O")

    def test_importi_in_euro(self):
        self.assertEqual(flusso.euro("1.234,56"), "1235")
        self.assertEqual(flusso.euro("79"), "79")


class TestRicevuta(unittest.TestCase):
    TESTO = """DATI AZIENDA
CF/PI AZIENDA                   CIDA                            DENOMINAZIONE COGNOME/NOME AZIENDA                              TRIMESTRE-ANNO                  MESE
01234567890                     38589                           AZIENDA PROVA                                                   4 - 2026                        NOVEMBRE
TIPO DITTA                      TIPO MANODOPERA                 TIPO DICHIARAZIONE                                              CODICE AZIENDALE                COD. AUT. TFR
06                              1 - OTD                         P                                                               07203901                        -
DATI LAVORATORE: BNCLGU90A01A662Y
COGNOME                                                                                          NOME
BIANCHI                                                                                          LUIGI
       MESE                      ZT                       TC                      TR                      Istat                    GG                    Retr(€)                 RTG(€)       Area      Liv      Cat
Novembre                         04                      001                       O                    072039                     13                   1027,00                     79          3       03       01
"""

    def test_lettura(self):
        r = leggi_testo(self.TESTO)
        self.assertEqual(r["cida"], "38589")
        self.assertEqual(r["codice_aziendale"], "07203901")
        riga = r["lavoratori"][0]["righe"][0]
        self.assertEqual((riga["zona_tariffaria"], riga["codice_contratto"], riga["istat"], riga["rtg"]),
                         ("04", "001", "072039", "79"))
        self.assertEqual((riga["area"], riga["livello"], riga["categoria"]), ("3", "03", "01"))

    DICHIARAZIONI = """DICHIARAZIONI                                                                                    SI        NO
Autorizzazione riscossione contributi integrativi                                                X
Benefici contributivi                                                                            X
Trattamento quota lavoratori                                                                               X
Piu' di 50 dipendenti                                                                            X
"""

    def test_importa_azienda(self):
        r = leggi_testo(self.TESTO.replace("DATI LAVORATORE", self.DICHIARAZIONI + "DATI LAVORATORE", 1))
        self.assertEqual(r["flag"], ["S", "S", "N", "S"])
        a = Archivio(os.path.join(os.environ["APPDATA"], "ricevuta.json"))
        applica(a, [r], lavoratori=False)
        az = a.dati["aziende"][0]
        self.assertEqual((az["ragione_sociale"], az["cida"], az["codice_aziendale"], az["zona_tariffaria"],
                          az["codice_istat_fondo"], az["codice_contratto"], az["codice_retribuzione"]),
                         ("AZIENDA PROVA", "38589", "07203901", "04", "072039", "001", "O"))
        self.assertEqual((az["flag_aut_ris_pre_int"], az["dich_benefici_contributivi"], az["dich_tratt_quota_lav"],
                          az["piu_di_50_dipendenti"]), ("S", "S", "N", "S"))
        self.assertEqual(a.dati["lavoratori"], [])          # dalla scheda Aziende solo i dati azienda


if __name__ == "__main__":
    unittest.main()
