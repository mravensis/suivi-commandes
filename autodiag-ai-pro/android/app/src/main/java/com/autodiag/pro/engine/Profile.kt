package com.autodiag.pro.engine

import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonArray
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put

fun jv(v: Any?): JsonElement = when (v) {
    null -> JsonNull
    is JsonElement -> v
    is String -> JsonPrimitive(v)
    is Number -> JsonPrimitive(v)
    is Boolean -> JsonPrimitive(v)
    is Map<*, *> -> JsonObject(v.entries.associate { it.key.toString() to jv(it.value) })
    is Iterable<*> -> JsonArray(v.map { jv(it) })
    else -> JsonPrimitive(v.toString())
}

/**
 * Fiche véhicule : chaque champ porte valeur, statut (report / ecu / derived / user / unknown / not_applicable),
 * provenance et variantes. Pas de décodage VIN ; année modèle ≠ période ≠ date de fabrication ;
 * couleur, finition, équipements jamais déduits.
 */
object Profile {
    private val TOYOTA_ENGINE = Regex("^(\\d[A-Z]{2})([A-Z]{1,4})$")
    val RESEARCHABLE = listOf("generation", "displacement_cc", "power", "engine_family_description")

    private class Field(var value: Any?, var status: String, var source: String?, var note: String?, val variants: MutableList<Map<String, Any?>> = mutableListOf())

    fun formatEngineCode(raw: String, make: String?): Pair<String, String?> {
        if (make?.lowercase() in setOf("toyota", "lexus") && "-" !in raw) TOYOTA_ENGINE.matchEntire(raw.uppercase())?.let {
            return "${it.groupValues[1]}-${it.groupValues[2]}" to "Trait d'union inséré selon la convention de nommage Toyota"
        }
        return raw to null
    }

    fun build(docs: List<ParsedDocument>, overrides: Map<String, String> = emptyMap()): JsonObject {
        if (docs.isEmpty()) return JsonObject(emptyMap())
        val prof = LinkedHashMap<String, Field>()
        val conflicts = mutableSetOf<String>()
        fun put(key: String, value: Any?, status: String, source: String, note: String? = null) {
            if (value == null || value == "") return
            val cur = prof[key]
            if (cur == null || cur.status == "unknown") { prof[key] = Field(value, status, source, note); return }
            if (cur.value.toString().uppercase().replace("-", "") != value.toString().uppercase().replace("-", "")) {
                cur.variants += mapOf("value" to value, "status" to status, "source" to source)
                conflicts += key
                cur.note = (cur.note?.let { "$it ; " } ?: "") + "Valeurs divergentes selon les sources"
            }
        }
        for (d in docs) {
            val src = "${d.filename} (en-tête p.1)"
            val v = d.vehicle
            put("make", v.make, "report", src); put("model", v.model, "report", src)
            put("model_period", v.modelPeriod, "report", src, "Période de modèle sélectionnée dans la valise — pas une date de fabrication")
            put("model_year_selected", v.modelYear, "report", src, "Année modèle choisie dans le chemin de sélection Autel")
            v.engineCode?.let { val (c, n) = formatEngineCode(it, v.make); put("engine_code", c, if (n == null) "report" else "derived", src, n) }
            put("model_code", v.modelCode, "report", "${d.filename} (chemin de sélection)")
            put("region", v.region, "report", src)
            v.odometerKm?.let { put("odometer_km", it, "report", "$src, relevé du ${d.meta.exportTime ?: "?"}") }
            val idx = ParamIndex(d.allParameters())
            for ((key, pat, note) in listOf(
                Triple("engine_code", "^engine type$", null),
                Triple("model_code_ecu", "^model code$", "Préfixe de code modèle renvoyé par le calculateur"),
                Triple("model_year_ecu", "^model year$", "Année modèle déclarée par le calculateur (calibrage) — à ne pas confondre avec la période"),
                Triple("cylinders", "^cylinder number$", null), Triple("transmission", "^transmission type$", null),
                Triple("fuel", "^system identification$|^current fuel type$", null), Triple("destination", "^destination$", "Code de marché constructeur"))) {
                val p = idx.first(pat, usableOnly = false)?.takeUnless { it.rawValue.trim().uppercase() in setOf("", "NA", "--", "UNSUPPORT", "UNAVAILABLE") } ?: continue
                var value: Any = p.rawValue; var n = note
                if (key == "engine_code") { val (c, fn) = formatEngineCode(p.rawValue, v.make); value = c; n = fn }
                if (key == "cylinders" && p.numericValue != null) value = p.numericValue.toInt()
                put(key, value, "ecu", "${p.uid} p.${p.source.page}", n)
            }
        }
        val model = prof["model"]?.value?.toString().orEmpty()
        val hv = Regex("\\b(HV|Hybrid)\\b", RegexOption.IGNORE_CASE).containsMatchIn(model)
        if (prof["fuel"] == null && hv) prof["fuel"] = Field("Hybride essence (déduit de la désignation « HV »)", "derived", "désignation modèle", "Désignation HV = Hybrid Vehicle chez Toyota ; à confirmer")
        prof["fuel"]?.takeIf { it.value == "Gasoline/petrol" }?.let { it.value = "Essence (Gasoline/petrol)"; if (hv) it.note = "Moteur thermique essence d'un véhicule hybride (HV)" }
        prof.getOrPut("manufacture_date") { Field(null, "unknown", null, "Date exacte de fabrication non vérifiable sans plaque constructeur (VIN non décodé par choix)") }
        RESEARCHABLE.forEach { prof.getOrPut(it) { Field(null, "unknown", null, "À compléter par recherche ciblée modèle + code moteur") } }
        listOf("color", "trim", "equipment").forEach { prof[it] = Field(null, "not_applicable", null, "Jamais déduit : ne figure pas dans les rapports") }
        overrides.forEach { (k, v) -> prof[k] = Field(v, "user", "saisie technicien", null) }
        val my = prof["model_year_ecu"]?.value?.toString()?.toDoubleOrNull()
        Regex("""\d{2}/(\d{4})-\d{2}/(\d{4})""").find(prof["model_period"]?.value?.toString().orEmpty())?.let { m ->
            if (my != null && my.toInt() !in m.groupValues[1].toInt()..m.groupValues[2].toInt()) conflicts += "model_year_ecu_vs_period"
        }
        val make = prof["make"]?.value; val period = prof["model_period"]?.value ?: prof["model_year_selected"]?.value
        return buildJsonObject {
            put("fields", JsonObject(prof.mapValues { (_, f) -> jv(mapOf("value" to f.value, "status" to f.status, "source" to f.source, "note" to f.note, "variants" to f.variants)) }))
            put("conflicts", jv(conflicts.sorted()))
            put("research_needed", jv(RESEARCHABLE.filter { prof[it]?.status == "unknown" }))
            put("visual", buildJsonObject {
                put("query", listOfNotNull(make, model.ifEmpty { null }, period).joinToString(" "))
                put("illustrative_only", true)
                put("disclaimer", "Représentation illustrative de la génération identifiée — couleur, finition et équipements du véhicule réel non connus.")
            })
        }
    }

    /** Deux dossiers ne concernent le même véhicule que si marque/modèle/moteur ne se contredisent pas. */
    fun sameVehicle(a: ParsedDocument, b: ParsedDocument): Pair<Boolean, String?> {
        fun n(s: String?) = s?.uppercase()?.replace("-", "")?.replace(" ", "")
        val pairs = listOf("marque" to (a.vehicle.make to b.vehicle.make), "modèle" to (a.vehicle.model to b.vehicle.model),
            "code moteur" to (a.vehicle.engineCode to b.vehicle.engineCode), "période" to (a.vehicle.modelPeriod to b.vehicle.modelPeriod))
        for ((label, p) in pairs) {
            val (x, y) = p
            if (x != null && y != null && n(x) != n(y)) return false to "$label différent(e) : « $x » / « $y »"
        }
        val ea = ParamIndex(a.allParameters()).first("^engine type$", usableOnly = false)?.rawValue
        val eb = ParamIndex(b.allParameters()).first("^engine type$", usableOnly = false)?.rawValue
        if (ea != null && eb != null && n(ea) != n(eb)) return false to "type moteur calculateur différent : « $ea » / « $eb »"
        return true to null
    }
}

/** Graphe déterministe défauts ↔ constats, et fiche DTC. */
object Relations {
    private val RULES = listOf(
        Triple(setOf("P0172", "P0175"), "common_cause", "Excès de richesse sur les deux bancs → cause commune probable (alimentation, purge, MAF)"),
        Triple(setOf("P0171", "P0174"), "common_cause", "Mélange pauvre sur les deux bancs → cause commune probable (prise d'air, pression carburant, MAF)"),
        Triple(setOf("P0172", "P0300"), "related", "Richesse et ratés peuvent être cause et conséquence l'un de l'autre"),
        Triple(setOf("P0172", "P0420"), "consequence", "Un excès de richesse prolongé peut dégrader le catalyseur (P0420 possiblement secondaire)"),
        Triple(setOf("P0171", "P0300"), "related", "Mélange pauvre et ratés souvent liés"),
    )

    fun graph(dtcs: List<Dtc>, findings: List<Finding>): JsonObject {
        val nodes = dtcs.map { mapOf("id" to it.uid, "type" to "dtc", "label" to it.original, "base" to it.baseCode, "status" to it.status, "ecu" to it.ecu) } +
            findings.filter { it.severity in setOf("attention", "important", "critique") }.map { mapOf("id" to it.id, "type" to "finding", "label" to it.title, "severity" to it.severity) }
        val edges = mutableListOf<Map<String, Any?>>()
        val bases = dtcs.filter { it.baseCode != null }.associateBy { it.baseCode!! }
        for ((codes, rel, why) in RULES) if (codes.all { it in bases }) {
            val (a, b) = codes.sorted().map { bases[it]!! }
            edges += mapOf("from" to a.uid, "to" to b.uid, "relation" to rel, "rationale" to why, "origin" to "deterministic_rule")
        }
        for (d in dtcs) {
            if (d.baseCode in setOf("P0172", "P0175", "P0171", "P0174")) findings.filter { it.family == "richesse" && it.severity in setOf("attention", "important") }.forEach {
                edges += mapOf("from" to it.id, "to" to d.uid, "relation" to "supports", "rationale" to "Les corrections de richesse enregistrées corroborent le DTC", "origin" to "deterministic_rule")
            }
            if (d.baseCode?.startsWith("U") == true) dtcs.filter { it !== d && it.baseCode != null && !it.baseCode.startsWith("U") }.forEach {
                edges += mapOf("from" to d.uid, "to" to it.uid, "relation" to "possible_cause", "rationale" to "Défaut de communication : vérifier d'abord le réseau avant les défauts fonctionnels", "origin" to "deterministic_rule")
            }
        }
        return buildJsonObject { put("nodes", jv(nodes)); put("edges", jv(edges)) }
    }

    fun card(d: Dtc): JsonObject = buildJsonObject {
        put("uid", d.uid); put("original", d.original); put("normalized", d.normalized); put("base_code", d.baseCode); put("suffix", d.suffix)
        put("code_type", d.codeType); put("letter_system", d.letterSystem); put("description_report", d.descriptionReport); put("ecu", d.ecu)
        put("status", d.status); put("source", jv(mapOf("document_id" to d.source.documentId, "page" to d.source.page, "section" to d.source.section)))
        put("knowledge", JsonNull)
        d.suffix?.let { put("suffix_note", "Suffixe $it : octet de type de défaut (Failure Type Byte, ISO 15031-6/UDS). « 00 » signifie généralement « aucune sous-information » ; signification exacte selon constructeur.") }
    }
}

fun stringsJson(list: List<String>) = buildJsonArray { list.forEach { add(JsonPrimitive(it)) } }
