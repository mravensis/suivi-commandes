package com.autodiag.pro.engine

/**
 * Validation déterministe des paramètres Autel. Aucune valeur n'est déclarée « en panne » ici :
 * chaque paramètre est classé (exploitable, non supporté, sentinelle probable, état, compteur…) avec la raison.
 */
object Validator {
    val SENTINELS: Map<Double, String> = mapOf(
        51199.0 to "51199 = 0xC7FF : valeur récurrente sur les régimes individuels de cylindres ; donnée probablement non calculée dans ces conditions (borne/valeur par défaut), à confirmer par la documentation ou un test actif",
        65535.0 to "65535 = 0xFFFF : valeur maximale sur 16 bits, typique d'une donnée non initialisée/non disponible",
        65534.0 to "65534 = 0xFFFE : valeur réservée/invalide fréquente sur 16 bits",
        32767.0 to "32767 = 0x7FFF : borne haute signée 16 bits",
        -32768.0 to "-32768 = 0x8000 : borne basse signée 16 bits",
        4294967295.0 to "0xFFFFFFFF : valeur maximale sur 32 bits",
        -1024.0 to "-1024 : borne basse d'échelle probable (puissance de 2), valeur vraisemblablement non calculée",
    )
    private const val TEMP_FLOOR = -40.0
    private const val REPEATED_IMPEDANCE = 21247.0
    private val UNSUPPORTED = setOf("unsupport", "unsupported", "not support", "not supported")
    private val UNAVAILABLE = setOf("unavailable", "not available", "not avl", "na", "n/a", "--", "")
    val USABLE = setOf("valid", "learned_value", "counter", "historical", "state", "active_test_dependent")

    fun norm(name: String) = name.lowercase().replace(Regex("[^a-z0-9]"), "")

    private fun plausibility(p: LiveParameter): List<String> {
        val v = p.numericValue ?: return emptyList()
        val u = p.rawUnit.trim().lowercase(); val n = p.originalName.lowercase()
        val out = mutableListOf<String>()
        fun g(x: Double) = if (x == Math.floor(x) && Math.abs(x) < 1e15) x.toLong().toString() else x.toString()
        if (u in setOf("°c", "c", "degc") && (v < -60 || v > 1300)) out += "Température ${g(v)} °C hors domaine physique plausible"
        if (u == "%" && listOf("fuel trim", "short ft", "long ft").any { it in n } && Math.abs(v) > 100) out += "Correction de richesse ${g(v)} % hors domaine (±100 %)"
        if (u == "kpa" && v < 0 && listOf("absolute", "atmospher", "atmosphere", "manifold", "(map)").any { it in n }) out += "Pression absolue négative impossible"
        if (u == "v" && ("battery" in n || "+bm" in n) && (v < 0 || v > 32)) out += "Tension batterie ${g(v)} V hors domaine plausible"
        if (u == "rpm" && n.startsWith("engine speed") && "cylinder" !in n && v > 12000) out += "Régime ${g(v)} tr/min hors domaine plausible"
        if (u == "km/h" && (v < 0 || v > 400)) out += "Vitesse ${g(v)} km/h hors domaine plausible"
        return out
    }

    fun validate(params: List<LiveParameter>) {
        val support = HashMap<String, Boolean>()
        for (p in params) {
            p.family = Catalog.familyOf(p.originalName)
            val (fr, method) = Catalog.translateFr(p.originalName)
            p.nameFr = fr
            if (method == "glossaire") p.statusReasons += "Traduction automatique par glossaire (à relire)"
            if (Catalog.natureOf(p.originalName) == "support_flag") {
                val base = Regex("""\s*supported\s*$""", RegexOption.IGNORE_CASE).replace(p.originalName, "")
                support[norm(base)] = p.rawValue.trim().lowercase() in setOf("support", "supported", "yes", "on")
            }
        }
        for (p in params) {
            val reasons = mutableListOf<String>()
            val raw = p.rawValue.trim().lowercase()
            val nature = Catalog.natureOf(p.originalName)
            val v = p.numericValue
            val impl = plausibility(p)
            val status = when {
                nature == "support_flag" -> { reasons += "Indicateur de support d'un autre paramètre (pas une mesure)"; "support_flag" }
                raw in UNSUPPORTED -> { reasons += "Valeur « Unsupport » renvoyée par le calculateur"; "unsupported" }
                raw in UNAVAILABLE || p.valueKind == "empty" -> { reasons += "Valeur indisponible dans ce rapport"; "unavailable" }
                support[norm(p.originalName)] == false -> {
                    reasons += "Le calculateur déclare ce paramètre NON supporté (ligne « … supported = Unsupport ») : la valeur affichée n'est pas une mesure"; "unsupported" }
                p.valueKind == "numeric" && v != null && SENTINELS.containsKey(v) -> { reasons += SENTINELS[v]!!; "suspected_sentinel" }
                p.valueKind == "numeric" && v == TEMP_FLOOR && p.rawUnit.trim().lowercase() in setOf("°c", "c") -> {
                    reasons += "-40 °C = bas d'échelle OBD (octet brut 0) : souvent une valeur par défaut si le capteur n'est pas lu ; plausible seulement par grand froid"; "suspected_sentinel" }
                p.valueKind == "numeric" && v != null && "impedance" in p.originalName.lowercase() && Math.abs(v - REPEATED_IMPEDANCE) < 1.0 -> {
                    reasons += "Impédance ≈ 21247.7 Ω observée à l'identique sur plusieurs véhicules différents : valeur probablement non mesurée (calcul seulement dans des conditions précises)"; "suspected_sentinel" }
                impl.isNotEmpty() -> { reasons += impl; "physically_implausible" }
                p.valueKind == "state" -> { reasons += "État logique : à interpréter selon les conditions, pas une anomalie en soi"; "state" }
                nature == "active_test_dependent" -> { reasons += "Valeur dépendante d'un test actif / d'un mode de contrôle"; "active_test_dependent" }
                nature == "learned_value" -> { reasons += "Valeur d'apprentissage/adaptation (cumul dans le temps, pas une mesure instantanée)"; "learned_value" }
                nature == "historical" -> { reasons += "Valeur historique / mémorisée"; "historical" }
                nature == "counter" -> { reasons += "Compteur"; "counter" }
                else -> "valid"
            }
            p.status = status
            p.statusReasons = (reasons + p.statusReasons.filter { it !in reasons }).toMutableList()
            p.processingStatus = "validated"
        }
    }

    fun validate(doc: ParsedDocument): ParsedDocument {
        validate(doc.liveData)
        doc.freezeFrames.forEach { validate(it.parameters) }
        doc.dtcs.forEach { it.processingStatus = "validated" }
        return doc
    }
}
