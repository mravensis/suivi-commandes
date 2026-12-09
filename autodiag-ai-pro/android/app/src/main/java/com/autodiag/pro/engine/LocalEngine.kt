package com.autodiag.pro.engine

import com.autodiag.pro.engine.ai.AiProvider
import com.autodiag.pro.engine.ai.CrossAnalysis
import com.autodiag.pro.engine.ai.Mode
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.put

/**
 * Analyse complète sur le téléphone (remplace le serveur) :
 * validation → constats déterministes → fiche véhicule → fiches DTC → hypothèses par règles →
 * recherche web par chaque IA configurée (en parallèle) → conclusion croisée → contre-expertise (Expertise max).
 * Sortie : même forme JSON que l'ancien serveur, lue par les écrans.
 */
object LocalEngine {
    suspend fun analyze(docs: List<ParsedDocument>, modeKey: String, providers: List<AiProvider>, judge: String,
                        progress: (Float, String) -> Unit = { _, _ -> }): JsonObject {
        require(docs.isNotEmpty()) { "Aucun document importé" }
        val mode = Mode.of(modeKey)
        progress(0.05f, "Validation des paramètres")
        progress(0.10f, "Analyse déterministe")
        val findings = docs.flatMap { Findings.analyse(it) }
        val profile = Profile.build(docs)
        val dtcs = docs.flatMap { it.dtcs }
        val params = docs.flatMap { it.allParameters() }
        val hyps = dtcs.flatMap { d ->
            val ff = docs.flatMap { doc -> doc.freezeFrames.filter { it.dtcOriginal == d.original }.flatMap { it.parameters } }
            DtcKnowledge.hypotheses(d, ff.ifEmpty { params })
        }
        dtcs.forEach { it.processingStatus = "analysed" }
        val data = LinkedHashMap<String, kotlinx.serialization.json.JsonElement>()
        data["profile"] = profile
        data["findings"] = jv(findings.map { f -> mapOf("id" to f.id, "title" to f.title, "severity" to f.severity, "family" to f.family,
            "evidence" to f.evidence.map { mapOf("kind" to it.kind, "ref" to it.ref, "statement" to it.statement) },
            "interpretation" to f.interpretation, "caveats" to f.caveats) })
        data["dtc_cards"] = JsonArray(dtcs.map { card(it) })
        data["graph"] = Relations.graph(dtcs, findings)
        data["deterministic_hypotheses"] = JsonArray(hyps)
        val live = docs.firstOrNull { it.liveData.isNotEmpty() }; val ffd = docs.firstOrNull { it.freezeFrames.isNotEmpty() }
        if (live != null && ffd != null) data["freeze_vs_live"] = jv(Findings.compare(ffd.freezeFrames[0].parameters, live.liveData))

        val r = CrossAnalysis.run(providers, judge, docs, profile, findings, mode, progress)
        val agents = LinkedHashMap(r.agents)
        if (agents["synthesis"] == null) agents["synthesis"] = deterministicSynthesis(findings, hyps)
        if (r.aiStatus != "unavailable") dtcs.forEach { it.processingStatus = "researched" }
        data["processing_status"] = jv(mapOf("parameters" to params.associate { it.uid to it.processingStatus },
            "dtcs" to dtcs.associate { it.uid to it.processingStatus }))
        data["research"] = JsonArray(r.research)
        data["agents"] = JsonObject(agents)
        data["ai_status"] = JsonPrimitive(r.aiStatus)
        data["mode"] = JsonPrimitive(mode.key)
        data["warnings"] = jv(r.warnings)
        data["tokens"] = jv(r.tokens.mapValues { (_, t) -> mapOf("input" to t.first, "output" to t.second) })
        progress(1f, "Terminé")
        return JsonObject(data)
    }

    fun card(d: Dtc): JsonObject {
        val base = Relations.card(d)
        val k = DtcKnowledge.lookup(d.baseCode) ?: return base
        return JsonObject(base + ("knowledge" to DtcKnowledge.knowledgeJson(k)))
    }

    private fun JsonObject.s(k: String) = (this[k] as? JsonPrimitive)?.contentOrNull
    private fun JsonObject.strs(k: String) = (this[k] as? JsonArray)?.mapNotNull { (it as? JsonPrimitive)?.contentOrNull }.orEmpty()

    /** Synthèse sans IA (étiquetée comme telle) : uniquement règles et données. */
    fun deterministicSynthesis(findings: List<Finding>, hyps: List<JsonObject>): JsonObject {
        var order = 1
        val steps = hyps.flatMap { h -> h.strs("discriminating_tests").take(2).map { t ->
            mapOf("order" to order++, "action" to t, "condition" to "Pour évaluer : ${h.s("title")}", "tools" to emptyList<String>(),
                "safety_notes" to emptyList<String>(), "source_urls" to emptyList<String>()) } }
        return buildJsonObject {
            put("origin", "deterministic")
            put("technical_summary", findings.filter { it.severity in setOf("attention", "important", "critique") }
                .joinToString(" ; ") { "${it.title} — ${it.interpretation}" }.ifEmpty { "Aucun constat significatif." })
            put("ranked_hypotheses", jv(hyps.map { "${it.s("title")} (${it.s("confidence")})" }))
            put("diagnostic_plan", jv(steps))
            put("conditional_solutions", jv(hyps.flatMap { h -> h.strs("confirmation_conditions").map { "Si $it → traiter : ${h.s("title")}" } }))
            put("post_repair_checks", jv(listOf("Effacer les DTC, réaliser un cycle de conduite complet et relire DTC, Freeze Frame et corrections de richesse",
                "Ne pas considérer la disparition immédiate d'un DTC après effacement comme une preuve de réparation")))
            put("uncertainties", jv(hyps.flatMap { it.strs("missing_data") }.toSortedSet().toList()))
            put("extra_parameters_mx900", jv(emptyList<String>()))
            put("client_summary", "Analyse automatique des données de diagnostic. Des contrôles complémentaires sont nécessaires avant toute réparation.")
        }
    }
}
