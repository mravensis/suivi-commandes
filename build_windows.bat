@echo off
chcp 65001 >nul
echo ================================================
echo   Creation de SuiviCommandes.exe
echo ================================================
where python >nul 2>nul
if errorlevel 1 (
  echo Python n'est pas installe. Installez-le depuis https://www.python.org/downloads/
  echo IMPORTANT : cochez "Add Python to PATH" pendant l'installation.
  pause
  exit /b 1
)
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python -m PyInstaller --noconfirm --onefile --console --name SuiviCommandes-Claude --exclude-module tkinter SuiviCommandes_Claude.py
python -m PyInstaller --noconfirm --onefile --windowed --name SuiviCommandes --collect-data sv_ttk --icon icone.ico --add-data "icone.png;." --add-data "dist/SuiviCommandes-Claude.exe;connecteur" SuiviCommandes.py
echo.
echo Termine ! Le logiciel se trouve dans le dossier "dist" : dist\SuiviCommandes.exe
pause
