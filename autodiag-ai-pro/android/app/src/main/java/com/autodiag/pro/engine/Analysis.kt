package com.autodiag.pro.engine

import java.util.Locale

/** Index de paramètres par motif. */
class ParamIndex(val params: List<LiveParameter>) {
    fun find(pattern: String, usableOnly: Boolean = true, numeric: Boolean = false): List<LiveParameter> {
        val rx = Regex(pattern, RegexOption.IGNORE_CASE)
        return params.filter { p ->
            rx.containsMatchIn(p.originalName) && (!usableOnly || p.status == null || p.status in Validator.USABLE) && (!numeric || p.numericValue != null)
        }
    }
    fun first(pattern: String, usableOnly: Boolean = true, numeric: Boolean = false) = find(pattern, usableOnly, numeric).firstOrNull()
}

/** Formatage « %g » à la Python (sans zéros inutiles). */
fun g(x: Double, sign: Boolean = false): String {
    var s = if (x == Math.rint(x) && Math.abs(x) < 1e15) x.toLong().toString() else String.format(Locale.US, "%.6g", x).trimEnd('0').trimEnd('.')
    if (sign && x >= 0) s = "+$s"
    return s
}
private fun f3(x: Double) = String.format(Locale.US, "%+.3f", x)
fun ref(p: LiveParameter) = "${p.uid} « ${p.originalName} » = ${p.rawValue} ${p.rawUnit}".trim()
private fun ev(p: LiveParameter, s: String = "") = Evidence("parameter", p.uid, s.ifEmpty { ref(p) })

/** Constats déterministes : décrivent les données, ne concluent jamais à une panne. */
object Findings {
    fun fuelTrims(idx: ParamIndex, ctx: String): List<Finding> {
        val out = mutableListOf<Finding>()
        for (bank in listOf("1", "2")) {
            val st = idx.first("^short ft bank $bank sensor 1$|^short (term )?fuel trim.*bank $bank", numeric = true)
            val lt = idx.first("^long fuel trim.*bank $bank sensor 1|^long ft bank $bank", numeric = true)
            if (st == null && lt == null) continue
            if (st != null && lt != null && st.rawUnit.trim() == "%" && lt.rawUnit.trim() == "%") {
                val total = Math.round((st.numericValue!! + lt.numericValue!!) * 1000) / 1000.0
                val sign = when { total < 0 -> "négative (le calculateur RETIRE du carburant → mélange détecté riche)"
                    total > 0 -> "positive (le calculateur AJOUTE du carburant → mélange détecté pauvre)"; else -> "nulle" }
                val m = Math.abs(total)
                out += Finding("fuel_trim_b${bank}_$ctx", "Corrections de richesse banc $bank ($ctx)",
                    if (m >= 20) "important" else if (m >= 10) "attention" else "info", "richesse", listOf(ev(st), ev(lt)),
                    "Somme STFT + LTFT = ${f3(total)} points de pourcentage, correction $sign. STFT = ${f3(st.numericValue)} %, LTFT = ${f3(lt.numericValue)} %. " +
                        "La somme est une approximation additive (points de %) de la correction totale.",
                    listOf("Seuils de diagnostic propres au constructeur/moteur : à confirmer par documentation",
                        "Interpréter avec l'état de boucle (Fuel system status) et la température moteur"))
            }
            idx.first("^total fuel trim.*(bank $bank|\\b$bank$)", numeric = true)?.let { t ->
                out += Finding("total_fuel_trim_b${bank}_$ctx", "Correction totale banc $bank (unité d'origine)", "info", "richesse", listOf(ev(t)),
                    "Valeur conservée dans son unité d'origine : ${t.rawValue} ${t.rawUnit}. Aucune conversion appliquée : l'échelle exacte de ce paramètre " +
                        "doit être confirmée par la documentation avant toute comparaison avec STFT/LTFT.",
                    listOf("Unité « times » = rapport sans dimension, pas un pourcentage"))
            }
        }
        val af = idx.find("^a/f learning value", numeric = true)
        if (af.isNotEmpty()) {
            val vals = af.map { it.numericValue!! }
            val same = vals.all { it < 0 } || vals.all { it > 0 }
            out += Finding("af_learning_$ctx", "Valeurs d'apprentissage richesse par zone de charge ($ctx)",
                if (same && vals.maxOf { Math.abs(it) } >= 10) "attention" else "info", "richesse", af.map { ev(it) },
                if (same) "Toutes les zones de charge ont une correction de même signe : l'écart de richesse est présent sur toute la plage de fonctionnement " +
                    "(indice de cause globale plutôt que liée à une seule zone de charge)."
                else "Les zones de charge ont des corrections de signes différents : l'écart dépend de la charge.",
                listOf("Les valeurs d'apprentissage cumulent l'historique ; un effacement/remise à zéro les modifie"))
        }
        return out
    }

    fun targetActual(idx: ParamIndex, ctx: String): List<Finding> {
        val out = mutableListOf<Finding>()
        val byName = idx.params.associateBy { it.originalName.lowercase() }
        val ok = setOf("valid", null)
        for (p in idx.params) {
            val m = Regex("^target\\s+(.*)$", RegexOption.IGNORE_CASE).matchEntire(p.originalName) ?: continue
            if (p.numericValue == null || p.status !in ok) continue
            val base = m.groupValues[1].lowercase()
            val c = byName["actual $base"] ?: byName[base] ?: continue
            if (c.numericValue == null || c.status !in ok || c.rawUnit.trim().lowercase() != p.rawUnit.trim().lowercase()) continue
            val abs = Math.round((c.numericValue - p.numericValue) * 10000) / 10000.0
            val rel = if (p.numericValue == 0.0) null else Math.round(abs / Math.abs(p.numericValue) * 100 * 100) / 100.0
            val unit = p.rawUnit.trim()
            val relTxt = rel?.let { String.format(Locale.US, "%+.2f %% de la consigne", it) } ?: "n/a (consigne nulle)"
            out += Finding("pair_${base.replace(Regex("[^a-z0-9]+"), "_")}_$ctx", "Consigne vs mesure : ${c.originalName}", "info", c.family,
                listOf(ev(p), ev(c)),
                "Mesure ${c.rawValue} $unit pour une consigne ${p.rawValue} $unit : écart ${g(abs, true)} ${if (unit == "%") "points de %" else unit}, $relTxt.",
                listOf("Instantané unique : un écart transitoire est normal en régime variable", "Tolérance constructeur à rechercher avant toute conclusion"))
        }
        return out
    }

    fun conditions(idx: ParamIndex, ctx: String): List<Finding> {
        val out = mutableListOf<Finding>()
        val ect = idx.first("^coolant temperature$", numeric = true)
        val rpm = idx.first("^engine speed$", numeric = true)
        if (ect != null) {
            val warm = ect.numericValue!! >= 80
            out += Finding("conditions_$ctx", "Conditions de mesure ($ctx)", "info", "moteur_general",
                listOf(Evidence("parameter", ect.uid, "${ect.originalName} = ${g(ect.numericValue)} ${ect.rawUnit}")),
                "Liquide de refroidissement à ${g(ect.numericValue)} ${ect.rawUnit} — moteur ${if (warm) "probablement chaud" else "pas encore à température de fonctionnement"}" +
                    (rpm?.let { ", régime ${g(it.numericValue!!)} ${it.rawUnit}" } ?: "") + ". Les comparaisons avec d'autres enregistrements doivent tenir compte de ces conditions.",
                listOf("Le seuil « moteur chaud » dépend du constructeur ; 80 °C est indicatif"))
        }
        val mp = idx.first("manifold absolute pressure", numeric = true)
        val atm = idx.first("^atmospher(e|ic) pressure$", numeric = true)
        if (mp != null && atm != null && mp.rawUnit.lowercase() == atm.rawUnit.lowercase()) {
            val rel = Math.round((mp.numericValue!! - atm.numericValue!!) * 100) / 100.0
            out += Finding("map_relative_$ctx", "Pression collecteur : absolue vs relative", "info", "admission", listOf(ev(mp), ev(atm)),
                "MAP absolue ${g(mp.numericValue)} ${mp.rawUnit} ; pression atmosphérique ${g(atm.numericValue)} ${atm.rawUnit} → pression relative (MAP − atmosphère) = " +
                    "${g(rel, true)} ${mp.rawUnit} (${if (rel < 0) "dépression" else "surpression / suralimentation"}).",
                listOf("Ne pas comparer une pression absolue à une consigne exprimée en relatif"))
        }
        val mis = idx.find("misfire count", numeric = true).filter { (it.numericValue ?: 0.0) > 0 }
        if (mis.isNotEmpty()) out += Finding("misfire_counts_$ctx", "Compteurs de ratés non nuls", "attention", "allumage", mis.map { ev(it) },
            "Des ratés ont été comptés. Comparer la répartition par cylindre : " + mis.joinToString(", ") { "${it.originalName} = ${it.rawValue}" },
            listOf("Les compteurs sont cumulés sur une fenêtre propre au calculateur"))
        return out
    }

    fun dataValidity(params: List<LiveParameter>, ctx: String): List<Finding> {
        val flagged = params.filter { it.status in setOf("suspected_sentinel", "unsupported", "physically_implausible") && it.valueKind == "numeric" }
        if (flagged.isEmpty()) return emptyList()
        return listOf(Finding("data_validity_$ctx", "Paramètres numériques non exploitables ($ctx)", "info", null,
            flagged.map { ev(it, "${ref(it)} → ${it.status}") },
            "Ces valeurs sont écartées de l'expertise : sentinelles probables, paramètres non supportés ou valeurs physiquement incohérentes. Elles ne constituent PAS des pannes.",
            listOf("Signification exacte à confirmer par la documentation du calculateur")))
    }

    fun freezeFrameTiming(ff: List<LiveParameter>, doc: ParsedDocument): List<Finding> {
        val idx = ParamIndex(ff)
        val evs = mutableListOf<Evidence>(); val parts = mutableListOf<String>()
        val dist = idx.first("^total distance traveled$", numeric = true)
        val odo = doc.vehicle.odometerKm
        if (dist != null && odo != null) {
            val unit = (idx.first("^total distance traveled - unit$", usableOnly = false)?.rawValue ?: dist.rawUnit).ifEmpty { "?" }
            evs += ev(dist)
            if (unit.lowercase() == "km") parts += "Distance totale enregistrée dans le Freeze Frame : ${dist.numericValue!!.toInt()} km, odomètre au moment du rapport : $odo km → " +
                "enregistrement environ ${odo - dist.numericValue.toInt()} km avant l'export du rapport."
        }
        for ((pat, label) in listOf("^time after dtc cleared$" to "temps depuis effacement DTC", "^warm-up cycle cleared dtc$" to "cycles de chauffe depuis effacement",
            "^engine run time$" to "temps de fonctionnement moteur", "^distance from dtc cleared$" to "distance depuis effacement DTC")) {
            idx.first(pat, numeric = true)?.let { evs += ev(it); parts += "$label : ${it.rawValue} ${it.rawUnit}" }
        }
        doc.meta.exportTime?.let { parts += "Date d'export du rapport : $it (ce n'est PAS la date d'apparition du défaut)." }
        return if (parts.isEmpty()) emptyList() else listOf(Finding("ff_timing", "Moment d'enregistrement du Freeze Frame", "info", "diagnostic_obd", evs,
            parts.joinToString(" "), listOf("La date exacte d'apparition du défaut n'est pas fournie par le rapport")))
    }

    fun identification(doc: ParsedDocument): List<Finding> {
        val my = ParamIndex(doc.liveData).first("^model year$", usableOnly = false) ?: return emptyList()
        val per = doc.vehicle.modelPeriod ?: return emptyList()
        val m = Regex("""\d{2}/(\d{4})-\d{2}/(\d{4})""").find(per) ?: return emptyList()
        val y = my.rawValue.toDoubleOrNull()?.toInt() ?: return emptyList()
        if (y in m.groupValues[1].toInt()..m.groupValues[2].toInt()) return emptyList()
        return listOf(Finding("model_year_conflict", "Année modèle calculateur ≠ période sélectionnée", "attention", "identification", listOf(ev(my)),
            "Le calculateur déclare « Model year » = ${my.rawValue} alors que la période de modèle sélectionnée dans la valise est $per. Ces deux informations ne " +
                "désignent pas la même chose (donnée calibrage ECU vs sélection) ; aucune n'est la date de fabrication. Vérifier la sélection véhicule et la plaque constructeur.",
            listOf("Ne pas corriger automatiquement l'une par l'autre")))
    }

    fun analyse(doc: ParsedDocument): List<Finding> {
        val out = mutableListOf<Finding>()
        if (doc.liveData.isNotEmpty()) {
            val idx = ParamIndex(doc.liveData)
            out += fuelTrims(idx, "live_data") + targetActual(idx, "live_data") + conditions(idx, "live_data") +
                dataValidity(doc.liveData, "live_data") + identification(doc)
        }
        doc.freezeFrames.forEachIndexed { i, ff ->
            val ctx = "freeze_frame_${ff.dtcOriginal.ifEmpty { "${i + 1}" }}"
            val idx = ParamIndex(ff.parameters)
            out += freezeFrameTiming(ff.parameters, doc) + fuelTrims(idx, ctx) + targetActual(idx, ctx) + conditions(idx, ctx) + dataValidity(ff.parameters, ctx)
        }
        doc.allParameters().forEach { it.processingStatus = "analysed" }
        return out
    }

    /** Comparaison paramètre à paramètre (même nom + même occurrence + même unité). */
    fun compare(a: List<LiveParameter>, b: List<LiveParameter>): List<Map<String, Any?>> {
        val bmap = b.associateBy { it.originalName.lowercase() to it.occurrence }
        return a.mapNotNull { p ->
            val q = bmap[p.originalName.lowercase() to p.occurrence] ?: return@mapNotNull null
            val row = mutableMapOf<String, Any?>("name" to p.originalName, "a" to p.rawValue, "b" to q.rawValue, "unit" to p.rawUnit,
                "a_ref" to p.uid, "b_ref" to q.uid, "comparable" to true, "delta" to null)
            if (p.rawUnit.trim().lowercase() != q.rawUnit.trim().lowercase()) { row["comparable"] = false; row["note"] = "Unités différentes" }
            else if (p.numericValue != null && q.numericValue != null) row["delta"] = Math.round((q.numericValue - p.numericValue) * 10000) / 10000.0
            if (listOf(p, q).any { it.status in setOf("suspected_sentinel", "unsupported") }) { row["comparable"] = false; row["note"] = "Valeur non exploitable (sentinelle / non supportée)" }
            row
        }
    }
}
