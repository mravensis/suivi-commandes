#!/bin/sh
# Création de l'application pour Mac ou Linux
set -e
cd "$(dirname "$0")"
python3 -m pip install -r requirements.txt
python3 -m PyInstaller --noconfirm --onefile --console --name SuiviCommandes-Claude --exclude-module tkinter SuiviCommandes_Claude.py
python3 -m PyInstaller --noconfirm --onefile --windowed --name SuiviCommandes --collect-data sv_ttk --icon icone.ico --add-data "icone.png:." --add-data "dist/SuiviCommandes-Claude:connecteur" SuiviCommandes.py
echo "Terminé ! Le logiciel se trouve dans le dossier dist/"
