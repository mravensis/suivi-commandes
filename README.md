# 📦 Suivi Commandes

Petit logiciel pour suivre toutes vos commandes (Alibaba, AliExpress, Made-in-China, Amazon, eBay…),
qu'elles viennent par bateau, par avion avec un GP ou en express.

## Ce qu'il fait

- **Fiche complète par commande** : produit, quantité, site, n° et lien de commande, date et prix d'achat,
  devise, frais de transport, **client** (ou « Moi-même ») et son téléphone.
- **Vendeur** : nom, moyen de contact (chat de la plateforme, WhatsApp, WeChat, email…) et bouton
  **Contacter** (ouvre WhatsApp, l'email ou le lien du chat).
- **Transport** : mode (bateau, avion GP, express…), nom et contact du GP/transitaire, n° de tracking
  (bouton **Suivre** sur 17track), date d'expédition, **date d'arrivée prévue** (bouton **Estimer**
  selon la durée habituelle du mode de transport), **lieu de récupération**, statut.
- **Compte à rebours** : colonne « Jours restants » et couleurs :
  rouge = en retard, orange = arrive aujourd'hui, jaune = bientôt, vert = arrivé / à récupérer.
- **Rappels** : vous choisissez pour chaque commande combien de jours avant être prévenu (3 par défaut)
  et si vous voulez être prévenu le jour même. Une fenêtre s'ouvre au démarrage et le logiciel
  revérifie toutes les heures. Option « lancer au démarrage de Windows » dans Paramètres.
- **Factures, photos, captures** : onglet « Factures & photos » dans chaque commande. Les fichiers sont
  copiés dans la base du logiciel.
- Recherche, filtres (statut, client, transport), tri par colonne, clic droit pour changer le statut,
  dupliquer une commande, etc.
- **Export Excel** (CSV) et **sauvegarde / restauration** (.zip) de toutes les données.

## Remplir les commandes avec Claude Desktop

1. Bouton **🤖 Claude → Connecter à Claude Desktop**, puis quittez complètement Claude Desktop et rouvrez-le.
2. Parlez à Claude (micro de Claude ou Windows + H) et glissez vos captures, factures ou photos.
3. Claude prépare la fiche et affiche le tableau des cases remplies. Corrigez en lui parlant.
4. Répondez « oui » : la commande est enregistrée et apparaît dans le logiciel. Sans « oui », rien n'est enregistré.

Le connecteur (`SuiviCommandes_Claude.py`, `app/claude_connector.py`) est inclus dans le .exe et
se met à jour avec le logiciel.

## Installer sur Windows

1. Installez Python : https://www.python.org/downloads/ (cochez **« Add Python to PATH »**).
2. Double-cliquez sur **`build_windows.bat`**.
3. Le logiciel est créé dans **`dist\SuiviCommandes.exe`**. Copiez-le où vous voulez
   (Bureau, dossier Programmes…) et double-cliquez dessus.

(Mac / Linux : lancez `./build_mac_linux.sh`.)

Pour l'essayer sans créer l'exe : `python SuiviCommandes.py`.

## Où sont mes données ?

- Windows : `%APPDATA%\SuiviCommandes` (base `commandes.db` + dossier `documents`)
- **Mode portable** : menu 💾 Sauvegarde → « Passer en mode portable » (ou créez un dossier `data`
  à côté de `SuiviCommandes.exe`). Les données existantes y sont copiées automatiquement ; il suffit
  ensuite de copier le dossier complet (programme + data) sur une clé USB ou un autre PC.
- **Restaurer** : accepte une sauvegarde `.zip` (tout), un fichier `.db` (commandes seules, sans les
  documents) ou un dossier de données complet.

Le bouton **💾 Sauvegarde** crée un .zip de tout. Faites-en une régulièrement (clé USB, Google Drive…).

## Mettre à jour le logiciel

Bouton **🔄 Mises à jour** en haut de la fenêtre :

- **Installer une mise à jour depuis un fichier** : vous choisissez le nouveau `SuiviCommandes.exe`
  (reçu par WhatsApp, clé USB, email…). Le logiciel se ferme, se remplace et se relance tout seul.
- **Rechercher une mise à jour en ligne** : si une adresse est réglée dans *Paramètres → Mises à jour*,
  le logiciel vérifie (aussi automatiquement une fois par jour au démarrage), télécharge et s'installe.
  L'adresse peut être :
  - un dépôt GitHub : `https://api.github.com/repos/<utilisateur>/<depot>/releases/latest`
    (le fichier `.github/workflows/build.yml` construit et publie le .exe à chaque nouvelle version) ;
  - ou un petit fichier JSON en ligne (voir `latest.json.exemple`).

Sécurité des données : avant chaque mise à jour, une sauvegarde complète est faite automatiquement
dans le dossier `sauvegardes_auto` (les 5 dernières sont gardées). L'ancienne version du programme
est gardée en `.old` le temps de la mise à jour, et remise en place si le remplacement échoue.
Les nouveaux champs éventuels sont ajoutés à la base automatiquement (`MIGRATIONS` dans `app/database.py`).

## Organisation du code

| Fichier | Rôle |
|---|---|
| `SuiviCommandes.py` | Point de lancement |
| `app/database.py` | Base SQLite, documents, calcul des rappels |
| `app/main_window.py` | Fenêtre principale, rappels, export, sauvegarde, paramètres |
| `app/order_dialog.py` | Fiche d'une commande (5 onglets) |
| `app/widgets.py` | Champ date avec calendrier, ouverture de liens/fichiers |
| `app/claude_connector.py` | Connecteur Claude Desktop (serveur MCP : brouillon → aperçu → accord) |
| `app/claude_link.py` | Branchement du connecteur dans la configuration de Claude Desktop |
| `app/updater.py` | Mises à jour (fichier ou en ligne), sauvegarde automatique |
