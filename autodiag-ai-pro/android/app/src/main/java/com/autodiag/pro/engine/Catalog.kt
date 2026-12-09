package com.autodiag.pro.engine

/** Catalogue déterministe des paramètres : famille, traduction française, nature. Aucune valeur de référence. */
object Catalog {
    val FAMILY_RULES: List<Pair<String, List<Regex>>> = listOf(
        "identification" to listOf(Regex("^model code\$"), Regex("^engine type\$"), Regex("^model year\$"), Regex("^destination\$"), Regex("^cylinder number\$"), Regex("^transmission type"), Regex("^system identification\$"), Regex("^current fuel type\$"), Regex("^obd requirements\$"), Regex("^variable nozzle turbocharger \\(vnt\\) type\$")),
        "diagnostic_obd" to listOf(Regex("\\bmonitor"), Regex("\\bmil\\b"), Regex("malfunction indicator"), Regex("\\bdtc\\b"), Regex("trouble code"), Regex("code numbers"), Regex("check mode"), Regex("tc terminal"), Regex("warm-up cycle"), Regex("key cycle"), Regex("complete parts")),
        "hybride_electrique" to listOf(Regex("\\bhv\\b"), Regex("hybrid"), Regex("\\bmg[12]\\b"), Regex("inverter"), Regex("\\bsoc\\b"), Regex("boost converter"), Regex("engine independent")),
        "egr" to listOf(Regex("\\begr\\b"), Regex("exhaust gas recirculation")),
        "fap" to listOf(Regex("\\bdpf\\b"), Regex("particulate"), Regex("\\bsoot\\b"), Regex("\\bpm\\b"), Regex("diesel particulate")),
        "scr_adblue" to listOf(Regex("\\bscr\\b"), Regex("urea"), Regex("adblue"), Regex("\\bnox\\b"), Regex("\\bdef\\b")),
        "richesse" to listOf(Regex("fuel trim"), Regex("short ft"), Regex("long ft"), Regex("\\ba/f\\b"), Regex("air.?fuel"), Regex("oxygen"), Regex("\\bo2\\b"), Regex("\\boxs"), Regex("lambda"), Regex("fuel system status"), Regex("purge density"), Regex("\\bafs\\b")),
        "suralimentation" to listOf(Regex("turbo"), Regex("variable nozzle"), Regex("\\bvnt\\b"), Regex("\\bvn\\b"), Regex("booster"), Regex("boost pressure")),
        "injection" to listOf(Regex("inject"), Regex("common rail"), Regex("\\brail\\b"), Regex("pilot"), Regex("fuel pressure"), Regex("fuel temperature"), Regex("fuel return"), Regex("pressure discharge"), Regex("pressure control valve"), Regex("pump difference"), Regex("fuel cut"), Regex("\\bf/c\\b"), Regex("fc tau"), Regex("fuel pump"), Regex("fuel level"), Regex("deposit loss"), Regex("engine stall control")),
        "allumage" to listOf(Regex("spark"), Regex("ignition timing"), Regex("ignition advance"), Regex("knock"), Regex("misfire"), Regex("glow"), Regex("rough idle"), Regex("ignition trigger"), Regex("compression leakage"), Regex("speed fluctuation")),
        "echappement" to listOf(Regex("catalyst"), Regex("exhaust"), Regex("2nd air"), Regex("secondary air")),
        "evap" to listOf(Regex("evap"), Regex("vapor"), Regex("purge"), Regex("vent valve"), Regex("fuel lid"), Regex("fuel filler"), Regex("vacuum pump"), Regex("vacuum switching valve \\(vsv\\) for vent")),
        "distribution" to listOf(Regex("\\bvvt\\b"), Regex("variable valve timing"), Regex("camshaft"), Regex("crankshaft"), Regex("\\bocv\\b")),
        "admission" to listOf(Regex("intake"), Regex("\\bmaf\\b"), Regex("mass air flow"), Regex("\\bmap\\b"), Regex("manifold"), Regex("throttle"), Regex("accelerat"), Regex("atmospher"), Regex("\\biat\\b"), Regex("idle speed control"), Regex("\\bisc\\b"), Regex("calculate load"), Regex("vehicle load")),
        "refroidissement" to listOf(Regex("coolant"), Regex("radiator"), Regex("cooling fan"), Regex("electric fan"), Regex("water pump"), Regex("thermostat")),
        "transmission" to listOf(Regex("\\batf\\b"), Regex("\\ba/t\\b"), Regex("\\bcvt\\b"), Regex("shift"), Regex("\\bgear\\b"), Regex("lock up"), Regex("solenoid"), Regex("torque converter"), Regex("\\bsl[tu]?\\b"), Regex("\\bnt\\b"), Regex("\\bnin\\b"), Regex("\\bnout\\b"), Regex("\\bsp2\\b"), Regex("n range"), Regex("neutral"), Regex("transfer"), Regex("sports (up|down)shift"), Regex("sports mode"), Regex("pattern switch")),
        "abs_esp" to listOf(Regex("\\babs\\b"), Regex("\\besc\\b"), Regex("\\besp\\b"), Regex("\\bvsc\\b"), Regex("wheel speed"), Regex("yaw"), Regex("g sensor"), Regex("brake"), Regex("stop lamp")),
        "alimentation_electrique" to listOf(Regex("battery"), Regex("\\+bm"), Regex("alternat"), Regex("voltage\$"), Regex("electrical load"), Regex("electric load"), Regex("actuator power"), Regex("starter"), Regex("electric duty"), Regex("soak")),
        "moteur_general" to listOf(Regex("engine speed"), Regex("engine run"), Regex("engine torque"), Regex("engine oil"), Regex("run time"), Regex("engine start"), Regex("vehicle speed"), Regex("idle"), Regex("engine driving"), Regex("elapsed time"), Regex("distance"), Regex("racing"), Regex("ambient"), Regex("run dist"), Regex("ignition on time"), Regex("judge time"), Regex("request warm-up"), Regex("low revolution")),
        "confort_autres" to listOf(Regex("air conditioner"), Regex("power steering"), Regex("\\bps\\b"), Regex("eco switch"), Regex("immobilizer"), Regex("cruise"), Regex("set/coast"), Regex("res/acc"), Regex("\\bst 1\\b")),
    )
    val FAMILY_LABELS_FR = mapOf("identification" to "Identification calculateur", "diagnostic_obd" to "Diagnostic OBD / moniteurs", "hybride_electrique" to "Systèmes hybrides et électriques", "egr" to "EGR", "fap" to "FAP / filtre à particules", "scr_adblue" to "SCR / AdBlue", "richesse" to "Richesse / sondes", "suralimentation" to "Suralimentation", "injection" to "Injection / carburant", "allumage" to "Allumage / combustion", "echappement" to "Échappement / catalyseur", "evap" to "Recyclage vapeurs (EVAP)", "distribution" to "Distribution / calage variable", "admission" to "Admission", "refroidissement" to "Refroidissement", "transmission" to "Transmission", "abs_esp" to "ABS / ESP", "alimentation_electrique" to "Alimentation électrique", "moteur_general" to "Moteur (général)", "confort_autres" to "Autres calculateurs / confort", "autres" to "Autres")
    val EXACT_FR = mapOf(
        "calculate load" to "Charge calculée",
        "vehicle load" to "Charge véhicule (absolue)",
        "mass air flow (maf)" to "Débit massique d'air (MAF)",
        "manifold absolute pressure (map)" to "Pression absolue collecteur (MAP)",
        "intake air" to "Température d'air d'admission",
        "atmosphere pressure" to "Pression atmosphérique",
        "atmospheric pressure" to "Pression atmosphérique",
        "coolant temperature" to "Température liquide de refroidissement",
        "engine speed" to "Régime moteur",
        "vehicle speed" to "Vitesse véhicule",
        "engine run time" to "Temps de fonctionnement moteur",
        "battery voltage" to "Tension batterie",
        "+bm voltage" to "Tension +BM (alimentation permanente calculateur)",
        "short ft bank 1 sensor 1" to "Correction de richesse court terme (STFT) banc 1 sonde 1",
        "short ft bank 1 sensor 2" to "Correction de richesse court terme (STFT) banc 1 sonde 2",
        "long fuel trim(ft) (bank 1 sensor 1)" to "Correction de richesse long terme (LTFT) banc 1 sonde 1",
        "long fuel trim(ft) (bank 1 sensor 2)" to "Correction de richesse long terme (LTFT) banc 1 sonde 2",
        "total fuel trim(ft) (bank 1)" to "Correction de richesse totale banc 1",
        "total fuel trim 1" to "Correction de richesse totale 1",
        "common rail pressure" to "Pression rampe commune (mesurée)",
        "target common rail pressure" to "Pression rampe commune (consigne)",
        "fuel temperature" to "Température carburant",
        "target booster pressure" to "Pression de suralimentation (consigne)",
        "automatic transmission fluid(atf) thermal degradation estimate" to "Estimation de dégradation thermique de l'huile ATF",
        "oxygen sensor impedance (bank 1 sensor 2)" to "Impédance sonde à oxygène aval (banc 1 sonde 2)",
        "average engine speed of all cylinder" to "Régime moyen de tous les cylindres",
        "average engine speed of all cylinders" to "Régime moyen de tous les cylindres",
        "catalyst temperature (bank 1 sensor 1)" to "Température catalyseur (banc 1 capteur 1, estimée)",
        "catalyst temperature (bank 1 sensor 2)" to "Température catalyseur (banc 1 capteur 2, estimée)",
        "model code" to "Code modèle (calculateur)",
        "engine type" to "Type moteur (calculateur)",
        "model year" to "Année modèle (déclarée par le calculateur)",
        "cylinder number" to "Nombre de cylindres",
        "transmission type" to "Type de transmission",
        "destination" to "Destination (marché)",
        "time after dtc cleared" to "Temps depuis effacement des DTC",
        "time after diagnostic trouble code(dtc) cleared" to "Temps depuis effacement des DTC",
        "distance from dtc cleared" to "Distance depuis effacement des DTC",
        "distance from diagnostic trouble code(dtc) cleared" to "Distance depuis effacement des DTC",
        "warm-up cycle cleared dtc" to "Cycles de chauffe depuis effacement des DTC",
        "warm-up cycle cleared diagnostic trouble code(dtc)" to "Cycles de chauffe depuis effacement des DTC",
        "number of emission diagnostic trouble code(dtc)" to "Nombre de DTC antipollution (compteur)",
        "code numbers (include history)" to "Nombre de codes (historique inclus)",
    )
    private val GLOSSARY = listOf("supported" to "supporté ?", "bank" to "banc", "sensor" to "capteur", "target" to "consigne", "actual" to "réel", "position" to "position", "pressure" to "pression", "temperature" to "température", "voltage" to "tension", "current" to "courant", "learning value" to "valeur d'apprentissage", "learn value" to "valeur d'apprentissage", "learning" to "apprentissage", "injection" to "injection", "injector" to "injecteur", "cylinder" to "cylindre", "misfire count" to "compteur de ratés", "misfire" to "raté d'allumage", "throttle" to "papillon", "accelerator" to "accélérateur", "acceleration sensor" to "capteur pédale d'accélérateur", "heater" to "réchauffeur", "duty" to "rapport cyclique", "valve" to "vanne", "exhaust gas recirculation" to "recirculation des gaz d'échappement", "variable valve timing" to "calage variable des soupapes", "intake" to "admission", "exhaust" to "échappement", "engine speed" to "régime moteur", "engine" to "moteur", "fuel" to "carburant", "idle" to "ralenti", "catalyst" to "catalyseur", "monitor" to "moniteur", "completed" to "terminé", "enabled" to "activé", "status" to "état", "switch" to "contacteur", "solenoid" to "électrovanne", "oil" to "huile", "previous trip" to "trajet précédent", "distance" to "distance", "time" to "temps", "count" to "compteur", "history" to "historique", "correction" to "correction", "feedback" to "rétroaction", "speed" to "vitesse", "timing" to "calage", "period" to "durée", "pilot" to "pilote", "main" to "principale", "air conditioner" to "climatisation", "alternator" to "alternateur", "starter" to "démarreur", "oxygen" to "oxygène", "vapor" to "vapeur", "purge" to "purge", "result" to "résultat").sortedByDescending { it.first.length }
    private val LEARNED_RE = Regex("learn|long fuel trim|long ft|adaptation|feedback value|purge density|quantity learning", RegexOption.IGNORE_CASE)
    private val COUNTER_RE = Regex("count\\b|counter|number of|code numbers|key cycle|warm-up cycle|starter count|cylinder number", RegexOption.IGNORE_CASE)
    private val HISTORICAL_RE = Regex("history|previous trip|since|cleared|from mil|mil on|elapsed|soak|initial |ignition on |total distance|distance travel|run dist|driving time|judge time|from battery", RegexOption.IGNORE_CASE)
    private val ACTIVE_TEST_RE = Regex("active test|test result|check mode|tc terminal|request|test results", RegexOption.IGNORE_CASE)
    private val SUPPORT_FLAG_RE = Regex("\\bsupported\\s*\$", RegexOption.IGNORE_CASE)

    fun familyOf(name: String): String {
        val n = name.lowercase()
        return FAMILY_RULES.firstOrNull { (_, pats) -> pats.any { it.containsMatchIn(n) } }?.first ?: "autres"
    }

    /** (traduction, méthode) ; méthode = « exact » ou « glossaire ». */
    fun translateFr(name: String): Pair<String, String> {
        EXACT_FR[name.trim().lowercase()]?.let { return it to "exact" }
        var out = name
        for ((en, fr) in GLOSSARY) out = Regex("\\b" + Regex.escape(en) + "\\b", RegexOption.IGNORE_CASE).replace(out, Regex.escapeReplacement(fr))
        return out to "glossaire"
    }

    fun natureOf(name: String): String? = when {
        SUPPORT_FLAG_RE.containsMatchIn(name) -> "support_flag"
        ACTIVE_TEST_RE.containsMatchIn(name) -> "active_test_dependent"
        LEARNED_RE.containsMatchIn(name) -> "learned_value"
        HISTORICAL_RE.containsMatchIn(name) -> "historical"
        COUNTER_RE.containsMatchIn(name) -> "counter"
        else -> null
    }
}
