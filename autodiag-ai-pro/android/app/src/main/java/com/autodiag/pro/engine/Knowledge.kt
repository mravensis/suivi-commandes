package com.autodiag.pro.engine

import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put
import java.util.UUID

fun ParamIndex.value(pattern: String): Double? = first(pattern, numeric = true)?.numericValue

/**
 * Connaissances DTC génériques (SAE J2012) — point de départ, JAMAIS une conclusion (port de dtc_knowledge.py).
 * Les règles produisent des preuves favorables / contradictoires, jamais un pourcentage.
 */
object DtcKnowledge {
    class Check(val description: String, val fn: (ParamIndex) -> Pair<String?, String>)
    class Cause(val id: String, val title: String, val category: String, val checks: List<Check>, val missingIfAbsent: List<String>,
                val tests: List<String>, val confirm: List<String>)
    class Entry(val base: String, val titleEn: String, val titleFr: String, val system: String, val mechanism: String, val severity: String,
                val symptoms: List<String>, val consequences: List<String>, val causes: List<Cause>, val related: List<String>,
                val postRepair: List<String>, val tools: List<String>)

    private fun sg(x: Double) = g(x, true)

    private val purge = Check("Commande de purge") { idx ->
        val duty = idx.value("evap.*purge.*(vsv|vacuum switching)|purge cut")
        when {
            duty == null -> null to "Commande de purge EVAP absente des données"
            duty == 0.0 -> null to "Purge EVAP commandée à ${g(duty)} % lors de l'enregistrement : une électrovanne bloquée ouverte reste possible (débit non commandé) — test d'étanchéité de l'électrovanne requis"
            else -> "for" to "Purge EVAP active (${g(duty)} %) au moment de l'enregistrement"
        }
    }
    private val allRich = Check("Excès global") { idx ->
        val vals = idx.find("^a/f learning value", numeric = true).map { it.numericValue!! }
        when {
            vals.isEmpty() -> null to "Valeurs d'apprentissage par zone indisponibles"
            vals.all { it < 0 } -> "for" to "Apprentissages négatifs dans toutes les zones (${vals.joinToString(", ") { sg(it) }} %) : excès de carburant global"
            else -> "against" to "Apprentissages de signes différents selon la charge"
        }
    }
    private val idleDominant = Check("Correction dominante au ralenti") { idx ->
        val idle = idx.value("^a/f learning value idle"); val high = idx.value("^a/f learning value high")
        when {
            idle == null || high == null -> null to "Comparaison ralenti / forte charge impossible"
            Math.abs(idle) > Math.abs(high) * 1.5 -> "for" to "Correction au ralenti (${sg(idle)} %) nettement supérieure à la forte charge (${sg(high)} %) : cause dont l'effet relatif diminue quand le débit augmente (fuite d'injecteur, purge, dilution d'huile)"
            else -> "against" to "Correction ralenti (${sg(idle)} %) comparable à la forte charge (${sg(high)} %)"
        }
    }
    private val maf = Check("Débit d'air") { idx ->
        val m = idx.value("mass air flow \\(maf\\)( sensor)?$"); val st = idx.first("^mass air flow \\(maf\\) circuit$")
        var t = if (m != null) "MAF = ${g(m)} g/s" else "MAF indisponible"
        if (st != null) t += ", état circuit = ${st.rawValue}"
        null to "$t — un débitmètre surestimant l'air enrichirait le mélange ; valeur de référence à rechercher"
    }
    private val ect = Check("Température moteur") { idx ->
        val e = idx.value("^coolant temperature$"); val iat = idx.value("^intake air temperature \\(iat\\)$|^intake air$")
        when {
            e == null -> null to "Température moteur indisponible"
            e < 70 && (idx.value("^engine run time$") ?: 0.0) > 600 -> "for" to "Température moteur basse (${g(e)} °C) après un long fonctionnement : capteur ECT/thermostat à contrôler"
            else -> null to "Température moteur ${g(e)} °C ; IAT ${iat?.let { g(it) } ?: "None"} °C (cohérence à vérifier à froid moteur reposé)"
        }
    }
    private val afSensor = Check("Cohérence sonde") { idx ->
        val af = idx.value("^a/f oxygen sensor \\(bank 1 sensor 1\\)$|^air-fuel\\(af\\) oxygen"); val tgt = idx.value("^target air/fuel ratio$")
        val rear = idx.value("^oxygen sensor voltage \\(bank 1 sensor 2\\)$"); val ltRear = idx.value("^long fuel trim.*sensor 2")
        val parts = mutableListOf<String>()
        if (af != null && tgt != null) parts += "Sonde A/F amont λ ≈ ${g(af)} pour une consigne ${g(tgt)}"
        if (rear != null) parts += "tension sonde aval ${g(rear)} V"
        if (ltRear != null) parts += "correction sonde aval ${sg(ltRear)} %"
        var t = parts.joinToString(", ").ifEmpty { "Données sonde insuffisantes" }
        if (rear == 0.0) t += " (tension aval nulle : sonde aval froide/réchauffeur inactif — non exploitable pour confirmer la richesse)"
        null to "$t. Un biais de la sonde amont fausserait la régulation : comparaison avec analyseur 4/5 gaz nécessaire"
    }
    private val misfire = Check("Ratés") { idx ->
        val total = idx.value("^all cylinders misfire count$")
        val per = idx.find("^cylinder \\d misfire count$", numeric = true).map { g(it.numericValue!!) }
        if (total != null && total != 0.0) "for" to "${total.toInt()} ratés comptés au total (compteurs individuels : $per) : un excès de carburant peut provoquer des ratés, et des ratés peuvent fausser la lecture de richesse"
        else null to "Aucun raté compté"
    }

    private val P0172 = listOf(
        Cause("p0172_injector_leak", "Injecteur(s) fuyard(s) ou débit excessif", "fuel", listOf(idleDominant, allRich, misfire), listOf("injector", "fuel pressure"),
            listOf("Test de chute de pression carburant moteur arrêté (maintien de pression)", "Test d'équilibrage / débit injecteurs sur banc", "Contrôle des bougies (encrassement noir sur un cylindre)"),
            listOf("Chute de pression anormale en maintien", "Débit d'un injecteur hors tolérance constructeur")),
        Cause("p0172_evap_purge", "Électrovanne de purge EVAP bloquée ouverte / canister saturé", "fuel", listOf(purge, idleDominant), listOf("purge", "evap"),
            listOf("Débrancher/obturer la purge et observer l'évolution de STFT au ralenti", "Test d'étanchéité de l'électrovanne de purge non alimentée (vacuum)", "Test actif de l'électrovanne de purge avec la valise (si disponible)"),
            listOf("STFT remonte nettement purge obturée", "Électrovanne passante non alimentée")),
        Cause("p0172_fuel_pressure", "Pression carburant trop élevée (régulateur)", "fuel", listOf(allRich), listOf("fuel pressure"),
            listOf("Mesure de pression carburant au manomètre comparée à la valeur constructeur"), listOf("Pression mesurée supérieure à la spécification constructeur")),
        Cause("p0172_af_sensor", "Biais de la sonde A/F amont", "sensor", listOf(afSensor), listOf("a/f", "oxygen"),
            listOf("Analyse des gaz (CO, HC, O2, λ) comparée à la lecture sonde", "Test de réponse de la sonde A/F (test actif de richesse Toyota si disponible)"),
            listOf("λ mesuré à l'analyseur incohérent avec la sonde")),
        Cause("p0172_maf", "Débitmètre (MAF) surestimant le débit d'air", "air", listOf(maf), listOf("maf", "mass air flow"),
            listOf("Comparer MAF mesuré au débit théorique (cylindrée, régime, rendement volumétrique)", "Inspection visuelle de l'élément sensible (contamination)"),
            listOf("MAF hors valeurs de référence constructeur à régime stabilisé")),
        Cause("p0172_ect", "Information température moteur erronée (capteur ECT / thermostat)", "sensor", listOf(ect), listOf("coolant"),
            listOf("Comparer ECT et IAT moteur froid reposé (> 8 h)", "Contrôle de la montée en température / thermostat"),
            listOf("Écart ECT/IAT anormal moteur froid", "Température réelle différente de la lecture")),
        Cause("p0172_oil_dilution", "Dilution de l'huile par du carburant (vapeurs aspirées par le recyclage des gaz de carter)", "fuel", listOf(idleDominant), emptyList(),
            listOf("Contrôle du niveau et de l'odeur d'essence dans l'huile", "Débrancher le reniflard (PCV) et observer STFT"),
            listOf("Niveau d'huile en hausse / odeur carburant ; STFT varie nettement reniflard débranché")),
    )

    val DB = mapOf(
        "P0172" to Entry("P0172", "System Too Rich (Bank 1)", "Mélange trop riche (banc 1)", "Gestion moteur / régulation de richesse",
            "Le calculateur a dû retirer du carburant (corrections négatives) au-delà de sa limite de diagnostic pendant une durée donnée, en boucle fermée.",
            "moyenne — à traiter rapidement (risque catalyseur et surconsommation)",
            listOf("Surconsommation", "Odeur d'essence", "Fumée noire possible", "Ralenti instable possible", "Ratés possibles"),
            listOf("Surchauffe/détérioration du catalyseur", "Encrassement des bougies", "Dilution de l'huile"), P0172,
            listOf("P0171", "P0174", "P0175", "P0300", "P0301", "P0302", "P0303", "P0304", "P0420", "P2195", "P2196", "P0441", "P0455"),
            listOf("Effacer les DTC puis réinitialiser les apprentissages de richesse selon procédure constructeur",
                "Rouler un cycle de conduite complet ; vérifier STFT/LTFT moteur chaud et le moniteur Fuel System",
                "Ne pas considérer la disparition immédiate du DTC après effacement comme preuve de réparation"),
            listOf("Valise Autel MX900 (Live Data, tests actifs)", "Manomètre de pression carburant", "Analyseur de gaz", "Multimètre", "Pompe à vide manuelle")),
        "P0171" to Entry("P0171", "System Too Lean (Bank 1)", "Mélange trop pauvre (banc 1)", "Gestion moteur / régulation de richesse",
            "Le calculateur a dû ajouter du carburant au-delà de sa limite de diagnostic, en boucle fermée.", "moyenne",
            listOf("Ralenti instable", "Trous à l'accélération", "Ratés possibles"), listOf("Ratés, surchauffe de combustion"), emptyList(),
            listOf("P0172", "P0174", "P0300", "P0101"), listOf("Réinitialiser les apprentissages de richesse et vérifier les corrections après cycle de conduite"),
            listOf("Fumigène (détection prise d'air)", "Manomètre de pression carburant", "Valise")),
    )

    fun lookup(base: String?) = DB[(base ?: "").uppercase()]

    fun knowledgeJson(e: Entry): JsonObject = buildJsonObject {
        put("title_en", e.titleEn); put("title_fr", e.titleFr); put("system", e.system); put("mechanism", e.mechanism); put("severity", e.severity)
        put("symptoms", jv(e.symptoms)); put("consequences", jv(e.consequences)); put("related_codes", jv(e.related)); put("tools", jv(e.tools))
        put("post_repair", jv(e.postRepair)); put("verification", "generic_sae_unverified")
        put("verification_note", "Définition SAE générique : à confirmer par sources constructeur (recherche des IA)")
    }

    private val ORDER = listOf("forte", "moderee", "faible", "donnees_insuffisantes")

    /** Hypothèses déterministes (même forme JSON que le serveur). Confiance qualitative par règles explicites. */
    fun hypotheses(d: Dtc, params: List<LiveParameter>): List<JsonObject> {
        val e = lookup(d.baseCode) ?: return listOf(buildJsonObject {
            put("id", "${d.uid}:unknown"); put("title", "${d.original} : cause à établir par recherche documentaire"); put("category", "other"); put("role", "unknown")
            put("supporting", jv(emptyList<Any>())); put("contradicting", jv(emptyList<Any>()))
            put("missing_data", jv(listOf("Aucune connaissance locale pour ce code : recherche par les IA indispensable")))
            put("discriminating_tests", jv(emptyList<String>())); put("confirmation_conditions", jv(emptyList<String>())); put("sources", jv(emptyList<String>()))
            put("confidence", "donnees_insuffisantes")
        })
        val idx = ParamIndex(params)
        val names = params.joinToString(" | ") { it.originalName }.lowercase()
        return e.causes.map { c ->
            val sup = LinkedHashMap<String, Map<String, String>>(); val con = mutableListOf<Map<String, String>>(); val miss = mutableListOf<String>()
            for (chk in c.checks) {
                val (verdict, s) = chk.fn(idx)
                val ev = mapOf("kind" to "rule", "ref" to "${d.original}:${chk.description}", "statement" to s)
                when (verdict) { "for" -> sup[s] = ev; "against" -> con += ev; else -> miss += s }
            }
            c.missingIfAbsent.filter { it !in names }.forEach { miss += "Aucun paramètre « $it » dans les données : à enregistrer avec la valise si disponible" }
            val conf = when {
                sup.isEmpty() -> if (con.isEmpty()) "donnees_insuffisantes" else "faible"
                con.isNotEmpty() -> "faible"
                else -> "moderee"   // « forte » exige une source compatible : jamais attribuée sans recherche
            }
            buildJsonObject {
                put("id", "${d.uid}:${c.id}"); put("title", c.title); put("category", c.category); put("role", "primary")
                put("supporting", jv(sup.values.toList())); put("contradicting", jv(con)); put("missing_data", jv(miss))
                put("discriminating_tests", jv(c.tests)); put("confirmation_conditions", jv(c.confirm)); put("sources", jv(emptyList<String>()))
                put("confidence", conf); put("_n", sup.size)
            }
        }.sortedWith(compareBy({ ORDER.indexOf((it["confidence"] as kotlinx.serialization.json.JsonPrimitive).content) },
            { -(it["_n"] as kotlinx.serialization.json.JsonPrimitive).content.toInt() }))
            .map { JsonObject(it - "_n") }
    }
}

/** Mode mécanicien guidé (port de guided.py) : test → mesure → interprétation → étape suivante. */
object Guided {
    private val CRITICAL = listOf("frein", "brake", "airbag", "srs", "direction", "steering", "haute tension", "hv ", "hybrid", "hybride", "inverter")
    const val CRITICAL_NOTE = "Système critique : appliquer STRICTEMENT la procédure constructeur (consignation haute tension, EPI, habilitation, outils isolés, temps d'attente de décharge). L'application ne remplace pas cette procédure."

    data class Step(val id: String, val hypothesisId: String, val hypothesisTitle: String, val instruction: String, val tools: List<String> = emptyList(),
                    var reference: Map<String, Any?>? = null, val safetyNotes: List<String> = emptyList(), var status: String = "pending",
                    var measurement: Map<String, Any?>? = null, var outcome: String? = null)
    class Session(val id: String, val steps: List<Step>, val hypothesisState: MutableMap<String, String>, val log: MutableList<String>)

    /** hyps : liste (id, titre, tests[(instruction, outils, critique)]) — tests issus des règles ou des IA (déjà filtrés). */
    fun start(hyps: List<Triple<String, String, List<Triple<String, List<String>, Boolean>>>>): Session {
        val steps = hyps.flatMap { (id, title, tests) -> tests.map { (t, tools, crit) ->
            val notes = if (crit || CRITICAL.any { k -> (t + title).lowercase().contains(k) }) listOf(CRITICAL_NOTE) else emptyList()
            Step(UUID.randomUUID().toString().take(8), id, title, t, tools, safetyNotes = notes)
        } }
        return Session(UUID.randomUUID().toString(), steps, hyps.associate { it.first to "open" }.toMutableMap(), mutableListOf())
    }

    fun record(s: Session, stepId: String, value: Double?, unit: String, observation: String, reference: Map<String, Any?>?, verdict: String?) {
        val step = s.steps.first { it.id == stepId }
        if (reference != null) step.reference = reference
        step.measurement = mapOf("value" to value, "unit" to unit, "observation" to observation)
        val r = step.reference
        val lo = (r?.get("min") as? Number)?.toDouble(); val hi = (r?.get("max") as? Number)?.toDouble()
        val v = value?.let { g(it) } ?: "None"
        if (verdict in setOf("supports", "contradicts", "inconclusive")) {
            step.outcome = verdict; s.log += "${step.instruction} → verdict technicien : $verdict"
        } else if (value != null && r != null && (r["unit"] as? String).orEmpty().equals(unit, true) && (lo != null || hi != null)) {
            val inSpec = value >= (lo ?: Double.NEGATIVE_INFINITY) && value <= (hi ?: Double.POSITIVE_INFINITY)
            step.outcome = if (inSpec) "contradicts" else "supports"
            s.log += "${step.instruction} : $v $unit ${if (inSpec) "dans" else "HORS"} tolérance [${lo?.let { g(it) } ?: "-inf"};${hi?.let { g(it) } ?: "inf"}] (réf. ${(r["source_url"] as? String)?.ifBlank { null } ?: "saisie technicien"})"
        } else {
            step.outcome = "inconclusive"
            s.log += "${step.instruction} : mesure $v $unit enregistrée — aucune référence sourcée, interprétation manuelle requise"
        }
        step.status = "done"
        for (hid in s.hypothesisState.keys) {
            val outs = s.steps.filter { it.hypothesisId == hid && it.status == "done" }.map { it.outcome }
            s.hypothesisState[hid] = when {
                "supports" in outs && "contradicts" !in outs -> "confirmed"
                outs.isNotEmpty() && outs.all { it == "contradicts" } -> "ruled_out"
                else -> "open"
            }
        }
    }

    fun next(s: Session): Step? {
        val confirmed = s.hypothesisState.filterValues { it == "confirmed" }.keys
        return s.steps.firstOrNull { it.status == "pending" && it.hypothesisId in confirmed }
            ?: s.steps.firstOrNull { it.status == "pending" && s.hypothesisState[it.hypothesisId] != "ruled_out" }
    }

    fun toJson(s: Session): JsonObject = buildJsonObject {
        put("session", buildJsonObject {
            put("id", s.id)
            put("steps", jv(s.steps.map { stepMap(it) }))
            put("hypothesis_state", jv(s.hypothesisState)); put("log", jv(s.log))
        })
        put("next", next(s)?.let { jv(stepMap(it)) } ?: kotlinx.serialization.json.JsonNull)
    }
    private fun stepMap(x: Step) = mapOf("id" to x.id, "hypothesis_id" to x.hypothesisId, "hypothesis_title" to x.hypothesisTitle, "instruction" to x.instruction,
        "tools" to x.tools, "reference" to x.reference, "safety_notes" to x.safetyNotes, "status" to x.status, "measurement" to x.measurement, "outcome" to x.outcome)
}

/** Comparaison avant / après réparation (même véhicule uniquement) — port de comparison.py. */
object Comparison {
    private val FOCUS = listOf("fuel trim|short ft|long ft", "injection feedback|injection volume|injector", "pressure", "monitor", "a/f learning", "misfire")

    fun conditions(idx: ParamIndex): Map<String, Map<String, Any?>?> {
        fun v(p: String) = idx.first(p, numeric = true)?.let { mapOf("value" to it.numericValue, "unit" to it.rawUnit, "ref" to it.uid, "name" to it.originalName) }
        val loop = idx.first("^fuel system status( \\(bank 1\\)| 1)?$")
        return linkedMapOf("engine_speed" to v("^engine speed$"), "coolant_temp" to v("^coolant temperature$"), "intake_air_temp" to v("^intake air( temperature \\(iat\\))?$"),
            "calculated_load" to v("^calculate load$"), "vehicle_speed" to v("^vehicle speed$"), "engine_run_time" to v("^engine run time$"),
            "battery_voltage" to v("^battery voltage$"), "atmospheric_pressure" to v("^atmospher(e|ic) pressure$"),
            "fuel_loop_status" to loop?.let { mapOf("value" to it.rawValue, "ref" to it.uid) })
    }

    fun compare(before: List<ParsedDocument>, after: List<ParsedDocument>): JsonObject {
        for (a in before) for (b in after) { val (ok, why) = Profile.sameVehicle(a, b); require(ok) { "Comparaison refusée — véhicules différents ($why)" } }
        val db = before.flatMap { it.dtcs }.map { it.normalized }.toSet(); val da = after.flatMap { it.dtcs }.map { it.normalized }.toSet()
        val pb = before.flatMap { it.allParameters() }; val pa = after.flatMap { it.allParameters() }
        val rows = Findings.compare(pb, pa)
        val focus = rows.filter { r -> FOCUS.any { Regex(it, RegexOption.IGNORE_CASE).containsMatchIn(r["name"] as String) } }
        val cb = conditions(ParamIndex(pb)); val ca = conditions(ParamIndex(pa))
        val warnings = mutableListOf<String>()
        for (k in listOf("coolant_temp", "engine_speed", "calculated_load", "vehicle_speed")) {
            val x = (cb[k]?.get("value") as? Double); val y = (ca[k]?.get("value") as? Double)
            if (x != null && y != null && x != 0.0 && Math.abs(y - x) > maxOf(5.0, 0.15 * Math.abs(x)))
                warnings += "Conditions différentes pour $k : ${g(x)} → ${g(y)} ${cb[k]?.get("unit")} — comparaison à nuancer"
        }
        val ai = ParamIndex(pa)
        val sinceClear = ai.first("time after (dtc|diagnostic trouble code\\(dtc\\)) cleared", numeric = true)
        val warmups = ai.first("warm-up cycle cleared", numeric = true)
        val disappeared = (db - da).sorted()
        if (disappeared.isNotEmpty()) {
            warnings += "La disparition d'un DTC juste après effacement n'est PAS une preuve de réparation : valider par un cycle de conduite complet et l'état des moniteurs OBD."
            if (warmups != null && (warmups.numericValue ?: 0.0) < 3) warnings += "Seulement ${warmups.rawValue} cycle(s) de chauffe depuis effacement : moniteurs probablement incomplets."
            if (sinceClear != null) warnings += "Temps depuis effacement : ${sinceClear.rawValue} ${sinceClear.rawUnit}."
        }
        val monitors = ai.find("monitor.*(cmpl|completed)", usableOnly = false).map { mapOf("name" to it.originalName, "after" to it.rawValue) }
        return buildJsonObject {
            put("dtc_disappeared", jv(disappeared)); put("dtc_new", jv((da - db).sorted())); put("dtc_persisting", jv((da intersect db).sorted()))
            put("focus_parameters", jv(focus)); put("all_parameters", jv(rows)); put("conditions_before", jv(cb)); put("conditions_after", jv(ca))
            put("obd_monitors_after", jv(monitors)); put("warnings", jv(warnings))
            put("verdict", if (warnings.isNotEmpty() && disappeared.isNotEmpty()) "non_concluant" else if (da.isNotEmpty()) "defauts_persistants" else "a_confirmer_apres_cycle")
        }
    }
}
