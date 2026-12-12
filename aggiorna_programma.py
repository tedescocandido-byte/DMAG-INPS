"""Aggiornamento automatico del programma (.exe) dalle Release di GitHub.

All'avvio controlla l'ultima Release del repository; se la versione è più nuova
scarica UniemensAgri.exe e lo sostituisce al riavvio (tramite un piccolo .bat,
perché Windows non permette di sovrascrivere un .exe in esecuzione).
Il download funziona senza credenziali solo se il repository è pubblico.
"""
import json
import os
import re
import subprocess
import sys
import tempfile
import urllib.request

REPO = "tedescocandido-byte/DMAG-INPS"
API = f"https://api.github.com/repos/{REPO}/releases/latest"
NOME_EXE = "UniemensAgri.exe"
UA = {"User-Agent": "UniemensAgri-updater", "Accept": "application/vnd.github+json"}


def _ver(s):
    return tuple(int(x) for x in re.findall(r"\d+", s or "0")[:3])


def in_exe():
    return getattr(sys, "frozen", False) and sys.platform.startswith("win")


def ultima_release(timeout=15):
    req = urllib.request.Request(API, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        d = json.load(r)
    asset = next((a for a in d.get("assets", []) if a["name"].lower() == NOME_EXE.lower()), None)
    return {"versione": d.get("tag_name", "").lstrip("vV"), "note": d.get("body") or "",
            "url": asset["browser_download_url"] if asset else None}


def disponibile(versione_attuale):
    """Restituisce la release più nuova o None."""
    r = ultima_release()
    if r["url"] and _ver(r["versione"]) > _ver(versione_attuale):
        return r
    return None


def installa(release, log=print):
    """Scarica il nuovo .exe e prepara la sostituzione; poi il programma deve chiudersi."""
    if not in_exe():
        raise RuntimeError("l'aggiornamento automatico funziona solo dall'eseguibile .exe")
    attuale = sys.executable
    nuovo = attuale + ".new"
    req = urllib.request.Request(release["url"], headers={"User-Agent": UA["User-Agent"]})
    with urllib.request.urlopen(req, timeout=300) as r, open(nuovo, "wb") as f:
        while True:
            b = r.read(1 << 16)
            if not b:
                break
            f.write(b)
    if os.path.getsize(nuovo) < 1_000_000:
        os.remove(nuovo)
        raise RuntimeError("file scaricato non valido")
    bat = os.path.join(tempfile.gettempdir(), "aggiorna_uniemensagri.bat")
    with open(bat, "w", encoding="utf-8") as f:
        f.write(f"""@echo off
chcp 65001 >nul
set /a n=0
:attendi
timeout /t 1 /nobreak >nul
move /y "{nuovo}" "{attuale}" >nul 2>&1
if errorlevel 1 (
  set /a n+=1
  if %n% lss 30 goto attendi
  echo Aggiornamento non riuscito: chiudi il programma e riprova.
  pause
  exit /b 1
)
start "" "{attuale}"
del "%~f0"
""")
    subprocess.Popen(["cmd", "/c", bat], creationflags=0x08000000)  # CREATE_NO_WINDOW
    log(f"Aggiornamento alla versione {release['versione']} pronto: il programma si riavvia.")
