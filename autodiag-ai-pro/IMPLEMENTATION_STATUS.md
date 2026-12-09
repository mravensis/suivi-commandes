# État d'implémentation — vérifié le 2026-12-09

Légende : ✅ vérifié par test ou exécution · 🟡 implémenté, non vérifié en conditions réelles · ❌ non fait

## Backend
| Fonction | État | Vérification |
|---|---|---|
| Parseur Autel Live Data (PDF natif, colonnes par position, multipage, lignes multi-lignes, négatifs, sans unité, doublons) | ✅ | Hilux 2GD-FTV = **212** lignes, Corolla 2ZR-FE = **255** lignes (tests) |
| Parseur Autel Freeze Frame | ✅ | `P017200` → `P0172` + type `00` ; STFT −11,719 % ; LTFT −21,875 % ; Total Fuel Trim −0,352 **times** (unité d'origine conservée) |
| Parseur Autel Auto Scan multi-ECU | 🟡 | heuristique écrite ; **aucun rapport réel disponible** pour le valider |
| CSV / Excel / texte manuel / séries temporelles | ✅ | tests unitaires |
| OCR image / PDF scanné (Tesseract) | 🟡 | code présent ; qualité dépendante des images |
| Aucune perte silencieuse ; statut de traitement par paramètre et par DTC | ✅ | tests |
| Validation Autel (non supporté, indisponible, sentinelles 51199 tr/min, 65535, −40 °C, 21247,68 Ω…) | ✅ | tests |
| Normalisation DTC (P/B/C/U, constructeur, étendu, hex UDS) ; pas de code inventé depuis un compteur | ✅ | tests |
| Fiche véhicule (provenance par champ, variantes, conflits ; année modèle ≠ période ≠ fabrication) | ✅ | tests (conflit année modèle Hilux détecté) |
| Séparation des véhicules (refus d'import d'un autre véhicule) | ✅ | tests + intégration (HTTP 409) |
| Analyse déterministe (corrections de richesse, consignes/réelles, pression absolue vs relative, Freeze Frame vs Live, date d'export ≠ date du défaut) | ✅ | tests |
| Deep Research : Anthropic (web search), OpenAI (Responses + web_search), Gemini (Google Search grounding), Tavily, Brave, Firecrawl | 🟡 | logique testée avec doubles de test ; **aucune clé disponible : aucun appel réel effectué**. Signatures vérifiées contre les SDK installés (anthropic, openai, google-genai, tavily) ; documentation en ligne de certains fournisseurs inaccessible depuis l'environnement |
| Orchestrateur 8 agents, reprise, garde-fous (URL non consultées retirées, références inexistantes retirées, confiance abaissée) | ✅ / 🟡 | garde-fous et repli déterministe testés ; sorties LLM réelles non testées |
| Assistant contextuel | 🟡 | renvoie une erreur explicite sans IA (testé) ; réponses réelles non testées |
| Mode guidé (étapes, mesures, jugement uniquement contre une référence sourcée ou le verdict du technicien) | ✅ | tests |
| Comparaison avant / après (disparition d'un DTC ≠ preuve) | ✅ | tests |
| Rapport PDF technique et client | ✅ | généré et relu visuellement |
| API REST, jeton Bearer, limitation de débit, budget mensuel, suppression complète | ✅ | tests API |
| PostgreSQL + Redis + worker RQ | ✅ | intégration locale : import, refus 409, analyse via worker, PDF, suppression (0 ligne restante) |
| Image Docker / docker compose / Caddy HTTPS | 🟡 | pas de démon Docker dans l'environnement : image non construite. Bug corrigé à la relecture (worker.py non copié) |

**Tests backend : 59 réussis** (`python -m pytest -q`).

## Android
| Fonction | État | Vérification |
|---|---|---|
| Projet Gradle (AGP 8.13, Kotlin 2.2, SDK 36, min 26) | ✅ | `assembleDebug` et `assembleRelease` (R8) réussissent |
| 17 écrans, navigation tiroir / rail tablette, thème sombre/clair | 🟡 | compilés ; **non exécutés** (pas d'accélération KVM ni d'image système pour un émulateur) |
| FR / EN / AR (RTL) | 🟡 | ressources présentes dans l'APK (`aapt2` : ar, en, fr) ; affichage non vérifié. Les contenus d'analyse générés par le serveur sont en français |
| Données hors connexion (Room), jeton chiffré, aucune clé API dans l'APK | ✅ / 🟡 | vérifié par inspection de l'APK (permissions : INTERNET, état réseau + permissions WorkManager ; aucune Bluetooth/USB) ; comportement non exécuté |
| Analyse en arrière-plan (WorkManager) avec progression réelle | 🟡 | compilé |
| OCR ML Kit pour mesures | 🟡 | compilé ; extraction numérique testée (JVM) |
| Visualiseur 3D GLB (Filament : rotation, zoom, vues, plein écran) | 🟡 | compilé ; rendu non vérifié sur appareil |
| Photo photoréaliste automatique | ❌ | volontairement non fait sans source sous licence : photo réelle fournie par l'utilisateur, ou silhouette « illustrative » |
| Tests unitaires JVM | ✅ | 3 tests ; `lintDebug` : 0 erreur |
| HTTPS obligatoire en release ; HTTP (réseau local) en debug uniquement | ✅ | vérifié dans les APK |
| Adresse serveur à saisir (aucune adresse fictive), bouton « Enregistrer + test », erreurs réseau explicites | 🟡 | compilé ; non exécuté sur appareil |

APK de test : `android/app/build/outputs/apk/debug/app-arm64-v8a-debug.apk` (≈ 42 Mo, non versionné).

## Limites connues
- Les définitions DTC locales (P0171/P0172) sont **génériques SAE** et marquées « à confirmer » ; le reste doit
  venir de la Deep Research.
- Aucune valeur de référence constructeur n'est embarquée : elles ne s'affichent qu'une fois sourcées.
- Connecteurs Autodata / ALLDATA / HaynesPro / Identifix : non implémentés (nécessitent des accès sous contrat ;
  jamais de contournement).
- Les tarifs utilisés pour le suivi des coûts sont indicatifs (`.env`) et doivent être mis à jour.
- Le dépôt GitHub est public : seuls des rapports **anonymisés** y figurent.
