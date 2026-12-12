"""Cartelle del programma (Windows: %APPDATA% e Documenti; altrove: home)."""
import os
import sys

NOME_APP = "UniemensAgri"


def _base_dati():
    base = os.environ.get("APPDATA") or os.path.join(os.path.expanduser("~"), ".config")
    p = os.path.join(base, NOME_APP)
    os.makedirs(p, exist_ok=True)
    return p


def cartella_dati():
    return _base_dati()


def cartella_inps():
    p = os.path.join(_base_dati(), "inps")
    os.makedirs(p, exist_ok=True)
    return p


def cartella_flussi():
    doc = os.path.join(os.path.expanduser("~"), "Documents")
    if not os.path.isdir(doc):
        doc = os.path.expanduser("~")
    p = os.path.join(doc, NOME_APP, "Flussi")
    os.makedirs(p, exist_ok=True)
    return p


def risorsa(nome):
    """File incluso nel programma (funziona anche dentro l'.exe di PyInstaller)."""
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, "risorse", nome)
