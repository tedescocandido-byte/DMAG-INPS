@echo off
REM Crea UniemensAgri.exe (serve Python 3.10 o successivo installato)
cd /d "%~dp0"
python -m pip install --upgrade -r requirements.txt
if errorlevel 1 goto errore
python -m PyInstaller --noconfirm --onefile --windowed --name UniemensAgri --add-data "risorse;risorse" main.py
if errorlevel 1 goto errore
echo.
echo Fatto: il programma e' in dist\UniemensAgri.exe
pause
exit /b 0
:errore
echo.
echo Si e' verificato un errore. Verifica che Python sia installato (python.org) e riprova.
pause
