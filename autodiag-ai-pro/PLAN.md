# AutoDiag AI Pro — Plan

## Principes non négociables
1. Aucune connexion au véhicule (ni OBD2, ni Bluetooth, ni calculateur, ni décodage VIN, ni effacement de DTC).
2. Donnée d'origine toujours conservée (valeur brute, unité brute, document, page) ; aucune ligne supprimée en silence.
3. Calculs déterministes en code (écarts, sommes de corrections, conversions) ; l'IA interprète, elle ne calcule pas.
4. Pas de référence universelle : une valeur cible n'est affichée que si elle est sourcée.
5. Confiance qualitative (forte / modérée / faible / données insuffisantes) — aucun pourcentage inventé.
6. Jamais d'URL, de citation, de brochage, de couple de serrage ou de référence pièce inventés ; les URL
   produites par les agents sont filtrées contre la liste des pages réellement consultées.
7. API indisponible ⇒ message explicite, jamais de faux résultat.
8. Un dossier = un véhicule (empreinte véhicule ; refus 409 à l'import d'un autre véhicule).
9. Contenus importés et pages web = données non fiables (neutralisation des instructions, balisage).
10. Clés côté serveur uniquement ; anonymisation avant envoi aux fournisseurs ; suppression complète des dossiers.

## Architecture
- **Backend** FastAPI : `parsers/` (Autel PDF positionnel PyMuPDF, CSV, Excel, texte, OCR Tesseract) →
  `validation/` (statuts : valide, non supporté, indisponible, sentinelle, incohérent, état, compteur,
  apprentissage, historique, dépendant d'un test actif, indicateur de support) → `analysis/` (index paramètres,
  constats, conditions de fonctionnement, Freeze Frame vs Live, graphe de relations, hypothèses) →
  `research/` (moteur Deep Research multi-fournisseurs, cache disque, déduplication, plafonds, classement des
  sources, compatibilité véhicule) → `agents/` (orchestrateur 8 agents, prompts, schémas JSON, garde-fous,
  reprise sur point de contrôle) → `services/` (fiche véhicule, mode guidé, assistant, comparaison) →
  `reports/` (PDF ReportLab technique et client) ; `db/` SQLAlchemy (SQLite/PostgreSQL) ; jobs RQ/Redis.
- **Android (autonome depuis 0.2.0)** : Compose + Material 3, MVVM, Hilt, Room (dossiers sur le téléphone),
  moteur embarqué `engine/` (port Kotlin du parseur, de la validation et de l'analyse, parité testée avec Python),
  PdfBox-Android, `engine/ai/` (Claude via SDK anthropic-java, ChatGPT Responses API, Gemini generateContent ;
  recherche web par chaque IA puis conclusion croisée), WorkManager (analyse longue, notification), ML Kit (OCR),
  Filament (GLB), EncryptedSharedPreferences (clés API saisies par l'utilisateur).

## Les 8 agents
| # | Agent | Nature |
|---|---|---|
| 1 | Extraction | déterministe (parseurs) |
| 2 | Validation | déterministe (règles Autel / physiques) |
| 3 | Recherche | Deep Research (moteurs + LLM avec recherche web) |
| 4 | Mécanique | LLM, sortie JSON validée |
| 5 | Électrique / électronique | LLM, sortie JSON validée |
| 6 | Corrélation | LLM, sortie JSON validée |
| 7 | Contre-expertise | LLM (EXPERTISE MAX) |
| 8 | Synthèse | LLM, ou synthèse déterministe si aucune IA |

Modes : RAPIDE (synthèse), APPROFONDI (4, 5, 6, 8), EXPERTISE MAX (4, 5, 6, 7, 8), avec cycles, langues et
plafonds de requêtes/coût croissants.

## Phases
1. Import / extraction — **fait**
2. Validation et fiche véhicule — **fait**
3. Recherche et IA — **fait** (non testé contre les vraies API, faute de clés)
4. Interface Android — **fait** (compilé, non exécuté sur appareil)
4bis. Application autonome sans serveur (clés API Claude / ChatGPT / Gemini, conclusion croisée) — **fait** (aucun appel réel testé, faute de clés)
5. Visualisation photo / 3D — **fait partiellement** (visualiseur GLB + silhouette ; pas de banque d'images)
6. Mode guidé, assistant, avant/après — **fait**
7. PDF et tests — **fait**

## Suite prévue
- Valider le parseur **Auto Scan multi-calculateurs** sur un vrai rapport (anonymisé).
- Exécuter des analyses réelles avec clés API et ajuster prompts / garde-fous.
- Tests instrumentés Android (Compose UI) sur appareil ou émulateur avec accélération matérielle.
- Source d'images sous licence (ex. Wikimedia Commons avec attribution) côté serveur.
- Recherche sémantique pgvector sur le cache de recherche.
