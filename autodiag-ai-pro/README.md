# AutoDiag AI Pro

Transforme les rapports exportés par une valise **Autel MaxiCheck MX900** (V6.70) en expertise technique
sourcée : extraction fidèle, validation des données Autel, fiche véhicule, codes défaut, laboratoire Live Data,
Freeze Frame, recherche web par **Claude, ChatGPT et Gemini** puis **conclusion croisée**, mode guidé,
comparaison avant/après et rapport PDF.

**Depuis la version 0.2.0, l'application Android fonctionne seule, sans serveur** : tout le traitement
(lecture des PDF, validation, analyse) se fait sur le téléphone, et l'application appelle directement les IA
avec les clés API saisies dans Paramètres. Le backend Python reste disponible (référence de test, usage multi-postes)
mais n'est plus nécessaire.

> **Aucune connexion au véhicule.** Pas d'OBD2, pas de Bluetooth, pas de communication calculateur, pas de
> décodage VIN, pas de programmation, pas d'effacement de DTC. L'application analyse uniquement des fichiers.

```
autodiag-ai-pro/
├── backend/            API FastAPI (Python 3.13) — parseurs, validation, analyse, recherche, agents, PDF
│   ├── app/            code
│   ├── tests/          59 tests (pytest) + fixtures PDF ANONYMISÉES
│   ├── tools/          anonymize_pdf.py (anonymisation des rapports avant tout partage)
│   ├── Dockerfile, worker.py, requirements.txt
├── android/            application Kotlin / Jetpack Compose autonome (moteur d'analyse embarqué + IA par clé API)
├── docker-compose.yml  PostgreSQL (pgvector) + Redis + API + worker + Caddy (HTTPS automatique)
├── .env.example        toutes les variables (clés côté serveur uniquement)
├── PLAN.md             architecture et phases
└── IMPLEMENTATION_STATUS.md   ce qui est fait, vérifié, non vérifié, limites
```

## Architecture en bref

```
Android (Compose) ──HTTPS + jeton──► API FastAPI ──► parseurs Autel / CSV / Excel / OCR
   Room (hors connexion)                │            validation déterministe (sentinelles, non supporté…)
   WorkManager (analyse longue)         │            analyse déterministe (écarts, richesse, conditions)
   ML Kit OCR (mesures)                 │            Deep Research (Anthropic / OpenAI / Gemini / Tavily / Brave / Firecrawl)
   Filament (GLB)                       │            8 agents (sorties JSON validées, URL filtrées)
                                        ├──► PostgreSQL (ou SQLite en dev)
                                        └──► Redis + worker RQ (ou pool de threads si REDIS_URL vide)
```

Les **clés API ne sont jamais dans l'APK** : l'application ne connaît que l'URL du serveur et un jeton d'accès
(stocké chiffré). VIN, immatriculation, nom du client et numéro de série de la valise ne sont jamais transmis aux
moteurs de recherche ; le contexte envoyé aux IA est anonymisé.

## Backend

### Démarrage local (développement)

```bash
cd backend
python3.13 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
sudo apt-get install tesseract-ocr tesseract-ocr-fra    # OCR des images / PDF scannés
export API_TOKENS=dev-token                             # ou ALLOW_INSECURE_DEV=1 (local uniquement)
uvicorn app.main:app --reload --port 8000               # documentation : http://localhost:8000/docs
python -m pytest -q                                     # 59 tests
```

Sans `DATABASE_URL`, SQLite est utilisé ; sans `REDIS_URL`, les analyses tournent dans un pool de threads.
Sans clé IA ni clé de recherche, l'analyse **déterministe** fonctionne et l'interface l'indique clairement ;
aucun résultat IA n'est simulé.

### Production (Docker)

```bash
cp .env.example .env        # renseigner PUBLIC_HOSTNAME, POSTGRES_PASSWORD, API_TOKENS et les clés voulues
docker compose up -d --build
```

Caddy obtient le certificat HTTPS pour `PUBLIC_HOSTNAME`. Les jetons de `API_TOKENS` (séparés par des virgules)
sont distribués aux appareils ; chaque jeton ne voit que ses propres dossiers. Limitation de débit
(`RATE_LIMIT_PER_MIN`), taille d'import (`MAX_UPLOAD_MB`) et budget IA mensuel (`MONTHLY_AI_BUDGET_USD`).

### API REST (préfixe `/v1`, authentification `Authorization: Bearer <jeton>`)

| Méthode | Route | Rôle |
|---|---|---|
| GET | `/health` | état + fournisseurs configurés |
| POST / GET | `/cases` | créer / lister les dossiers |
| GET / DELETE | `/cases/{id}` | détail / **suppression complète** |
| POST | `/cases/{id}/documents` | import multipart (`files`, `phase=before|after`) ; 409 si autre véhicule |
| GET | `/cases/{id}/documents/{doc}` | document extrait (toutes les lignes, avec page) |
| GET | `/cases/{id}/vehicle` | fiche véhicule (valeur, statut, source, variantes) |
| POST | `/cases/{id}/analyze` | lance l'analyse (`rapide`, `approfondi`, `expertise_max`) → `job_id` |
| GET | `/jobs/{id}` | progression réelle |
| GET | `/cases/{id}/analysis` | résultat complet |
| POST | `/cases/{id}/chat` | assistant contextuel |
| POST | `/cases/{id}/guided` · `/guided/{sid}/steps/{step}` | mode guidé et saisie des mesures |
| GET | `/cases/{id}/compare` | comparaison avant / après |
| PUT | `/garage` | coordonnées du garage pour les rapports |
| GET | `/cases/{id}/report.pdf?version=technique|client` | rapport PDF |
| GET | `/usage` | dépense IA du mois |

Les schémas JSON des sorties d'agents sont dans `backend/app/schemas/json/`.

## Application Android

Prérequis : JDK 17, Android SDK 36 (`local.properties` : `sdk.dir=...`).

```bash
cd android
./gradlew assembleDebug          # app/build/outputs/apk/debug/app-arm64-v8a-debug.apk (+ x86_64)
./gradlew testDebugUnitTest lintDebug
./gradlew assembleRelease        # APK non signé (R8 activé) : signer avec apksigner / votre keystore
```

### Utiliser l'application (sans serveur)

1. Installer l'APK, ouvrir **Paramètres → Intelligences artificielles**.
2. Saisir une ou plusieurs **clés API** puis **Enregistrer + tester les clés** :
   - Claude : <https://console.anthropic.com> → *API Keys* (modèle par défaut `claude-opus-5-5`)
   - ChatGPT : <https://platform.openai.com> → *API keys* (modèle par défaut `gpt-5`, modifiable)
   - Gemini : <https://aistudio.google.com> → *Get API key* (modèle « auto » par défaut : le plus récent disponible pour votre clé ; `gemini-2.5-pro` a été arrêté par Google le 01/12/2026)

   Les abonnements grand public (ChatGPT Plus, Claude Pro, Gemini Advanced) **ne donnent pas accès à l'API** :
   l'usage API est facturé séparément, à la consommation, par chaque fournisseur. Le test des clés liste les
   modèles disponibles pour votre compte (sans coût de génération).
3. Créer un diagnostic, importer le(s) rapport(s) MX900, lancer l'analyse.

Déroulement d'une analyse (sur le téléphone) : validation → constats déterministes → fiche véhicule → fiches DTC
et hypothèses par règles → **chaque IA configurée fait sa propre recherche web en parallèle** (Claude : outil
web search ; ChatGPT : Responses API + `web_search` ; Gemini : ancrage Google Search) → garde-fous (URL non
réellement consultées retirées, références de preuve inexistantes retirées, valeurs de référence sans source
retirées, confiance abaissée sans preuve) → **conclusion croisée** (consensus, divergences et test pour trancher,
plan de diagnostic, solutions conditionnelles) rédigée par l'IA choisie → en mode EXPERTISE MAX, contre-expertise
par une deuxième IA. Sans clé, l'analyse reste déterministe et l'indique.

Confidentialité : les clés sont chiffrées sur le téléphone (Android Keystore) et envoyées uniquement au fournisseur
concerné. VIN, immatriculation, client et n° de série de la valise ne sont **jamais extraits** ni transmis ; le
contenu des rapports est encadré comme donnée non fiable (instructions éventuelles ignorées).

Écrans (17) : Accueil, Nouveau diagnostic, Import, Fiche véhicule + 3D, Tableau de bord, Codes défaut,
Labo Live Data, Freeze Frame, Carte des systèmes, Causes probables, Mode guidé, Solutions, Documentation & sources,
Assistant IA, Historique, Avant/après, Paramètres. Navigation latérale sur tablette (≥ 840 dp), tiroir sur
téléphone. Thème sombre/clair. Français (défaut), anglais, arabe (RTL).

### Modèle 3D et images

Aucun modèle 3D ni photo de véhicule n'est embarqué ou téléchargé automatiquement (droits d'auteur) :
l'utilisateur charge un **GLB sous licence** et/ou une **photo réelle** ; sinon une silhouette générique,
explicitement marquée « illustrative », montre les zones en anomalie. Couleur, finition et équipements ne sont
jamais déduits.

## Anonymisation des rapports

```bash
python backend/tools/anonymize_pdf.py rapport.pdf rapport_anonyme.pdf
```

Masque VIN, immatriculation, n° de série, nom/coordonnées du garage et du technicien, et vide les métadonnées.
Seuls des rapports anonymisés sont présents dans ce dépôt.

Voir `IMPLEMENTATION_STATUS.md` pour l'état exact et les limites.
