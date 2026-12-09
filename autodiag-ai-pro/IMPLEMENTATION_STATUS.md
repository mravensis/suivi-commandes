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

## Android (v0.2.0 — autonome, sans serveur)
| Fonction | État | Vérification |
|---|---|---|
| Projet Gradle (AGP 8.13, Kotlin 2.2, SDK 36, min 26) | ✅ | `assembleDebug`, `assembleRelease` (R8) et `lintDebug` (0 erreur) réussissent |
| Moteur embarqué : parseur Autel (PdfBox-Android), validation, catalogue, constats, fiche véhicule, séparation des véhicules | ✅ | **parité exacte avec le backend Python** sur les 3 rapports anonymisés (JVM) : Hilux **212** lignes, Corolla **255**, Freeze Frame `P017200` → STFT −11,719 %, LTFT −21,875 %, Total Fuel Trim −0,352 *times* ; statuts, traductions, constats et fiche identiques |
| CSV / Excel .xlsx / texte manuel | ✅ | tests JVM (doublons conservés) ; `.xls` ancien refusé avec message |
| OCR images et PDF scannés (ML Kit, PdfRenderer) | 🟡 | compilé ; non exécuté sur appareil |
| Hypothèses par règles (P0172), mode guidé, comparaison avant/après | ✅ | tests JVM (jamais « forte » sans source ; pas de verdict sans référence ; refus véhicules différents) |
| Claude (SDK officiel anthropic-java, web search, reprise `pause_turn`, effort élevé en Expertise max) | 🟡 | testé contre un **serveur local** renvoyant des réponses au format documenté (requête, citations, sources, erreurs 401). **Aucun appel réel** : pas de clé dans cet environnement |
| ChatGPT (Responses API + `web_search`) et Gemini (`generateContent` + `google_search`) | 🟡 | requêtes et lecture des réponses testées contre des exemples au format documenté ; **aucun appel réel** |
| Conclusion croisée, garde-fous, contre-expertise, échec d'une IA affiché (jamais simulé) | ✅ / 🟡 | testés avec des fournisseurs simulés ; qualité des réponses réelles non évaluée |
| Clés API chiffrées (EncryptedSharedPreferences), aucune clé dans l'APK, contexte anonymisé (pas de VIN/immatriculation) | ✅ | test : aucun motif VIN dans les données envoyées |
| Rapport PDF technique / client sur le téléphone | 🟡 | compilé ; rendu non vérifié sur appareil |
| 17 écrans, FR/EN/AR (RTL), 3D GLB (Filament), analyse en arrière-plan avec notification | 🟡 | compilés ; **non exécutés** (pas d'émulateur disponible) |
| Photo photoréaliste automatique | ❌ | volontairement non fait sans source sous licence |
| Tests unitaires JVM | ✅ | **29 tests** |

Le mode guidé est conservé en mémoire pendant l'utilisation (perdu si l'application est fermée).
Les dossiers créés avec l'ancienne version « serveur » restent consultables mais doivent être ré-analysés.

## Limites connues
- Les définitions DTC locales (P0171/P0172) sont **génériques SAE** et marquées « à confirmer » ; le reste doit
  venir de la Deep Research.
- Aucune valeur de référence constructeur n'est embarquée : elles ne s'affichent qu'une fois sourcées.
- Connecteurs Autodata / ALLDATA / HaynesPro / Identifix : non implémentés (nécessitent des accès sous contrat ;
  jamais de contournement).
- Application : le coût n'est pas estimé en euros (tarifs variables) ; les jetons consommés et le nombre de
  recherches web sont affichés après chaque analyse. Les noms de modèles OpenAI/Gemini par défaut peuvent
  devenir obsolètes : le bouton « tester les clés » signale un modèle absent et liste ceux disponibles.
- Le dépôt GitHub est public : seuls des rapports **anonymisés** y figurent.
