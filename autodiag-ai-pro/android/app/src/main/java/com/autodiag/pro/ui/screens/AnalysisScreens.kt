package com.autodiag.pro.ui.screens

import android.content.Intent
import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.material3.Button
import androidx.compose.material3.FilterChip
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalUriHandler
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.core.content.FileProvider
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.autodiag.pro.R
import com.autodiag.pro.ui.arr
import com.autodiag.pro.ui.components.Bullet
import com.autodiag.pro.ui.components.Chip
import com.autodiag.pro.ui.components.DivergingBars
import com.autodiag.pro.ui.components.EmptyState
import com.autodiag.pro.ui.components.ErrorBanner
import com.autodiag.pro.ui.components.KeyValue
import com.autodiag.pro.ui.components.ProgressPanel
import com.autodiag.pro.ui.components.STATUS_LABELS
import com.autodiag.pro.ui.components.SectionCard
import com.autodiag.pro.ui.components.StatTile
import com.autodiag.pro.ui.components.TimeSeriesChart
import com.autodiag.pro.ui.components.severityColor
import com.autodiag.pro.ui.components.statusColor
import com.autodiag.pro.ui.display
import com.autodiag.pro.ui.nav.CaseSection
import com.autodiag.pro.ui.num
import com.autodiag.pro.ui.obj
import com.autodiag.pro.ui.objs
import com.autodiag.pro.ui.str
import com.autodiag.pro.ui.strs
import com.autodiag.pro.ui.theme.Brand
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.doubleOrNull

val CONFIDENCE_FR = mapOf("forte" to "Forte", "moderee" to "Modérée", "faible" to "Faible", "donnees_insuffisantes" to "Données insuffisantes")
fun confidenceColor(c: String?) = when (c) { "forte" -> Brand.Cyan; "moderee" -> Brand.Electric; "faible" -> Brand.Attention; else -> Brand.Neutral }

/** Bandeau d'état commun : hors connexion, progression réelle, erreurs. */
@Composable
fun CaseStatus(vm: CaseViewModel) {
    val ui by vm.ui.collectAsStateWithLifecycle()
    if (ui.offline) Chip(stringResource(R.string.offline), Brand.Attention)
    ui.progress?.let { ProgressPanel(it, ui.progressMessage) }
    ui.error?.let { ErrorBanner(it) }
}

@Composable
fun NoAnalysis(vm: CaseViewModel) {
    Column(Modifier.padding(16.dp)) {
        CaseStatus(vm)
        EmptyState(stringResource(R.string.no_analysis))
        Button(onClick = { vm.analyze() }, Modifier.fillMaxWidth()) { Text(stringResource(R.string.action_analyze)) }
    }
}

// ------------------------------------------------------------------ Tableau de bord
@Composable
fun DashboardScreen(vm: CaseViewModel, go: (CaseSection) -> Unit) {
    val ui by vm.ui.collectAsStateWithLifecycle()
    val ctx = LocalContext.current
    var mode by rememberSaveable { mutableStateOf("approfondi") }
    val a = ui.analysis
    LazyColumn(Modifier.fillMaxSize().padding(horizontal = 16.dp)) {
        item { CaseStatus(vm) }
        item {
            SectionCard("Analyse") {
                Row(Modifier.horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    listOf("rapide" to R.string.mode_rapide, "approfondi" to R.string.mode_approfondi, "expertise_max" to R.string.mode_expertise_max).forEach { (k, l) ->
                        FilterChip(mode == k, { mode = k }, { Text(stringResource(l)) })
                    }
                }
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    Button(onClick = { vm.analyze(mode) }, enabled = ui.progress == null) { Text(stringResource(R.string.action_analyze)) }
                    if (ui.progress != null) OutlinedButton(onClick = { vm.cancelAnalysis() }) { Text(stringResource(R.string.action_cancel)) }
                }
            }
        }
        if (a == null) { item { EmptyState(stringResource(R.string.no_analysis)) }; return@LazyColumn }
        item {
            val params = ui.documents.sumOf { (it["live_data"] as? JsonArray)?.size ?: 0 }
            val ff = ui.documents.sumOf { d -> d.objs("freeze_frames").sumOf { (it["parameters"] as? JsonArray)?.size ?: 0 } }
            val sources = a.objs("research").sumOf { (it["sources"] as? JsonArray)?.size ?: 0 }
            FlowRow {
                StatTile("Paramètres Live Data", params.toString(), Modifier.width(160.dp)) 
                StatTile("Paramètres Freeze Frame", ff.toString(), Modifier.width(160.dp))
                StatTile("Codes défaut", a.objs("dtc_cards").size.toString(), Modifier.width(160.dp), Brand.Important)
                StatTile("Constats", a.objs("findings").size.toString(), Modifier.width(160.dp))
                StatTile("Sources consultées", sources.toString(), Modifier.width(160.dp), Brand.Electric)
            }
        }
        item {
            SectionCard("État de l'analyse") {
                KeyValue("Mode", a.str("mode") ?: "—")
                KeyValue("IA", when (a.str("ai_status")) { "ok" -> "Toutes les IA configurées ont répondu"; "partial" -> "Réponse partielle (voir avertissements)"
                    else -> "Aucune IA disponible — analyses déterministes seulement" })
                listOf("claude", "openai", "gemini").forEach { id ->
                    val ag = a.obj("agents")?.obj(id) ?: return@forEach
                    KeyValue(ag.str("provider") ?: id, if (ag.str("error") != null) "Échec : ${ag.str("error")}" else "${ag.objs("hypotheses").size} hypothèse(s) · modèle ${ag.str("model")}")
                }
                a.obj("tokens")?.forEach { (k, v) -> (v as? JsonObject)?.let { KeyValue("Jetons $k", "entrée ${it.num("input")?.toLong()} · sortie ${it.num("output")?.toLong()}") } }
                val syn = a.obj("agents")?.obj("synthesis")
                if (syn != null) KeyValue("Conclusion", if (syn.str("origin") == "deterministic") "Déterministe (sans IA)" else "Croisée, rédigée par ${syn.str("judge")}")
                a.strs("warnings").take(12).forEach { Bullet(it, Brand.Attention) }
            }
        }
        item {
            SectionCard("Constats principaux") {
                val f = a.objs("findings").sortedBy { listOf("critique", "important", "attention", "info").indexOf(it.str("severity")) }
                if (f.isEmpty()) EmptyState("Aucun constat.")
                f.take(6).forEach { x ->
                    Row(verticalAlignment = Alignment.CenterVertically) { Chip(x.str("severity") ?: "", severityColor(x.str("severity"))); Text("  " + (x.str("title") ?: ""), fontWeight = FontWeight.Medium) }
                    Text(x.str("interpretation") ?: "", style = MaterialTheme.typography.bodySmall)
                    Spacer(Modifier.height(6.dp))
                }
            }
        }
        item {
            FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                listOf(CaseSection.Dtc, CaseSection.Live, CaseSection.Causes, CaseSection.Guided, CaseSection.Sources).forEach { s ->
                    OutlinedButton(onClick = { go(s) }) { Text(stringResource(s.label)) }
                }
            }
        }
        item {
            SectionCard("Rapports PDF") {
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    listOf("technique" to R.string.action_report_tech, "client" to R.string.action_report_client).forEach { (v, l) ->
                        Button(onClick = { vm.report(v) { f ->
                            val uri = FileProvider.getUriForFile(ctx, ctx.packageName + ".files", f)
                            ctx.startActivity(Intent.createChooser(Intent(Intent.ACTION_VIEW).setDataAndType(uri, "application/pdf")
                                .addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION), f.name))
                        } }) { Text(stringResource(l)) }
                    }
                }
            }
        }
        val warnings = a.strs("warnings")
        if (warnings.isNotEmpty()) item { SectionCard("Avertissements") { warnings.forEach { Bullet(it, Brand.Attention) } } }
    }
}

// ------------------------------------------------------------------ Codes défaut
@Composable
fun DtcScreen(vm: CaseViewModel) {
    val ui by vm.ui.collectAsStateWithLifecycle()
    val cards = ui.analysis?.objs("dtc_cards")
    val raw = ui.documents.flatMap { it.objs("dtcs") }
    var open by remember { mutableStateOf<String?>(null) }
    LazyColumn(Modifier.fillMaxSize().padding(horizontal = 16.dp)) {
        item { CaseStatus(vm) }
        val list = cards ?: raw
        if (list.isEmpty()) item {
            EmptyState("Aucun code défaut lu dans les documents. (Un compteur de DTC sans code n'est jamais transformé en code.)")
        }
        items(list, key = { it.str("uid") ?: it.toString() }) { d ->
            val k = d.obj("knowledge")
            SectionCard(d.str("original") ?: "?", subtitle = listOfNotNull(d.str("ecu"), d.str("status")).joinToString(" · "),
                modifier = Modifier.clickable { open = if (open == d.str("uid")) null else d.str("uid") }) {
                KeyValue("Code normalisé", "${d.str("base_code")}" + (d.str("suffix")?.let { " + type de défaut $it" } ?: ""))
                KeyValue("Type", "${d.str("code_type")} · système ${d.str("letter_system")}")
                KeyValue("Description du rapport", d.str("description_report") ?: "—")
                val src = d.obj("source")
                KeyValue("Origine", "document ${src?.str("document_id")?.take(8)} · page ${src?.num("page")?.toInt()}")
                if (k != null) {
                    KeyValue("Définition (FR)", k.str("title_fr") ?: "—", note = k.str("verification_note"))
                    if (open == d.str("uid")) {
                        KeyValue("Système", k.str("system") ?: "—")
                        KeyValue("Mécanisme", k.str("mechanism") ?: "—")
                        KeyValue("Gravité", k.str("severity") ?: "—")
                        Text("Symptômes", style = MaterialTheme.typography.titleSmall); k.strs("symptoms").forEach { Bullet(it) }
                        Text("Conséquences", style = MaterialTheme.typography.titleSmall); k.strs("consequences").forEach { Bullet(it) }
                        Text("Codes liés", style = MaterialTheme.typography.titleSmall); Text(k.strs("related_codes").joinToString(", "))
                        Text("Outils", style = MaterialTheme.typography.titleSmall); k.strs("tools").forEach { Bullet(it) }
                        Text("Après réparation", style = MaterialTheme.typography.titleSmall); k.strs("post_repair").forEach { Bullet(it) }
                    } else Text("Toucher pour le détail", style = MaterialTheme.typography.labelSmall, color = Brand.Cyan)
                } else Text("Pas de fiche locale : voir Causes probables et Sources (Deep Research).", style = MaterialTheme.typography.bodySmall)
                Chip("Traitement : " + (ui.analysis?.obj("processing_status")?.obj("dtcs")?.str(d.str("uid") ?: "") ?: d.str("processing_status") ?: "—"), Brand.Neutral)
            }
        }
    }
}

// ------------------------------------------------------------------ Labo Live Data
@Composable
fun LiveDataScreen(vm: CaseViewModel) {
    val ui by vm.ui.collectAsStateWithLifecycle()
    var q by rememberSaveable { mutableStateOf("") }
    var family by rememberSaveable { mutableStateOf<String?>(null) }
    var status by rememberSaveable { mutableStateOf<String?>(null) }
    var selected by remember { mutableStateOf<JsonObject?>(null) }
    val all = remember(ui.documents) { vm.allParameters() }
    val families = remember(all) { all.mapNotNull { it.second.str("family") }.distinct().sorted() }
    val statuses = remember(all) { all.mapNotNull { it.second.str("status") }.distinct().sorted() }
    val shown = all.filter { (_, p) ->
        (q.isBlank() || listOfNotNull(p.str("original_name"), p.str("name_fr")).any { it.contains(q, ignoreCase = true) }) &&
            (family == null || p.str("family") == family) && (status == null || p.str("status") == status)
    }
    LazyColumn(Modifier.fillMaxSize().padding(horizontal = 16.dp)) {
        item { CaseStatus(vm) }
        item {
            OutlinedTextField(q, { q = it }, label = { Text(stringResource(R.string.search_hint)) }, modifier = Modifier.fillMaxWidth(), singleLine = true)
            Row(Modifier.horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                FilterChip(family == null, { family = null }, { Text("Toutes familles") })
                families.forEach { f -> FilterChip(family == f, { family = if (family == f) null else f }, { Text(f) }) }
            }
            Row(Modifier.horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                FilterChip(status == null, { status = null }, { Text("Tous statuts") })
                statuses.forEach { s -> FilterChip(status == s, { status = if (status == s) null else s }, { Text(STATUS_LABELS[s] ?: s) }) }
            }
            Text("${shown.size} / ${all.size} lignes (aucune ligne masquée sans filtre)", style = MaterialTheme.typography.labelSmall)
        }
        item {
            // Corrections de richesse : valeurs réelles en %, regroupées en barres (pas de courbe : ce sont des instantanés).
            val trims = all.map { it.second }.filter { p -> (p.str("raw_unit") == "%") && Regex("fuel trim|correction", RegexOption.IGNORE_CASE).containsMatchIn(p.str("original_name") ?: "") && p.num("numeric_value") != null && p.str("status") == "valid" }
            if (trims.isNotEmpty()) SectionCard("Corrections de richesse (instantané)", subtitle = "Valeurs en % ; somme STFT+LTFT exprimée en points de %") {
                DivergingBars(trims.map { (it.str("name_fr") ?: it.str("original_name")!!) to it.num("numeric_value")!! }, "%")
            }
            ui.documents.forEach { d ->
                val ts = d.obj("timeseries") ?: return@forEach
                val units = d.obj("timeseries_units")
                ts.entries.take(6).forEach { (name, el) ->
                    val pts = (el as? JsonArray)?.mapNotNull { pair -> (pair as? JsonArray)?.let { (it[0] as JsonPrimitive).doubleOrNull!! to (it[1] as JsonPrimitive).doubleOrNull!! } }.orEmpty()
                    SectionCard("Série temporelle réelle — ${d.str("filename")}") { TimeSeriesChart(pts, "$name (${units?.str(name) ?: ""})") }
                }
            }
        }
        items(shown, key = { it.first.str("document_id") + (it.second.str("uid") ?: "") }) { (_, p) ->
            Column(Modifier.fillMaxWidth().clickable { selected = if (selected == p) null else p }.padding(vertical = 6.dp)) {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Text("${p.num("row_no")?.toInt() ?: p.num("index")?.toInt() ?: ""}", Modifier.width(36.dp), style = MaterialTheme.typography.labelSmall)
                    Column(Modifier.weight(1f)) {
                        Text(p.str("name_fr") ?: p.str("original_name") ?: "", style = MaterialTheme.typography.bodyMedium)
                        if (p.str("name_fr") != null) Text(p.str("original_name") ?: "", style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                    }
                    Text("${p.str("raw_value") ?: "—"} ${p.str("raw_unit") ?: ""}", style = MaterialTheme.typography.bodyMedium, fontWeight = FontWeight.SemiBold)
                    Spacer(Modifier.width(6.dp))
                    Chip(STATUS_LABELS[p.str("status")] ?: (p.str("status") ?: "?"), statusColor(p.str("status")))
                }
                if (selected == p) {
                    KeyValue("Famille", p.str("family") ?: "—")
                    KeyValue("Type de valeur", p.str("value_kind") ?: "—")
                    KeyValue("Occurrence (doublon)", p.num("occurrence")?.toInt()?.toString() ?: "1")
                    KeyValue("Source", "page ${p.obj("source")?.num("page")?.toInt()} · ${p.obj("source")?.str("section") ?: ""}")
                    KeyValue("Référence", "Aucune référence vérifiée — à obtenir par Deep Research (pas de référence universelle)")
                    p.strs("status_reasons").forEach { Bullet(it, MaterialTheme.colorScheme.onSurfaceVariant) }
                }
                HorizontalDivider()
            }
        }
    }
}

// ------------------------------------------------------------------ Freeze Frame
@Composable
fun FreezeFrameScreen(vm: CaseViewModel) {
    val ui by vm.ui.collectAsStateWithLifecycle()
    val frames = ui.documents.flatMap { d -> d.objs("freeze_frames").map { d to it } }
    LazyColumn(Modifier.fillMaxSize().padding(horizontal = 16.dp)) {
        item { CaseStatus(vm) }
        item {
            Text("La date du rapport (Test Time) est la date d'export, pas la date d'apparition du défaut.",
                style = MaterialTheme.typography.bodySmall, color = Brand.Attention)
            ui.analysis?.objs("findings")?.filter { it.str("id")?.contains("freeze") == true }?.forEach { f ->
                SectionCard(f.str("title") ?: "") { Text(f.str("interpretation") ?: ""); f.strs("caveats").forEach { Bullet(it) } }
            }
        }
        if (frames.isEmpty()) item { EmptyState("Aucun Freeze Frame dans les documents.") }
        frames.forEach { (d, ff) ->
            item {
                SectionCard("Freeze Frame ${ff.str("dtc_original")}", subtitle = (ff.str("dtc_description") ?: "") + " · " + d.str("filename")) {
                    ff.objs("parameters").forEach { p ->
                        Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.padding(vertical = 2.dp)) {
                            Text(p.str("name_fr") ?: p.str("original_name") ?: "", Modifier.weight(1f), style = MaterialTheme.typography.bodySmall)
                            Text("${p.str("raw_value")} ${p.str("raw_unit") ?: ""}", style = MaterialTheme.typography.bodySmall, fontWeight = FontWeight.SemiBold)
                            Spacer(Modifier.width(6.dp)); Chip(STATUS_LABELS[p.str("status")] ?: "?", statusColor(p.str("status")))
                        }
                    }
                }
            }
        }
        val cmp = ui.analysis?.objs("freeze_vs_live").orEmpty().filter { it.num("delta") != null }
        if (cmp.isNotEmpty()) item {
            SectionCard("Freeze Frame vs Live Data (même nom, même unité)", subtitle = "Conditions de fonctionnement différentes : comparer avec prudence") {
                cmp.take(40).forEach { r -> KeyValue(r.str("name") ?: "", "${r.str("a")} → ${r.str("b")} ${r.str("unit") ?: ""} (Δ ${r.num("delta")})") }
            }
        }
    }
}

// ------------------------------------------------------------------ Carte des systèmes
@Composable
fun SystemsMapScreen(vm: CaseViewModel) {
    val ui by vm.ui.collectAsStateWithLifecycle()
    val a = ui.analysis ?: return NoAnalysis(vm)
    val graph = a.obj("graph") ?: a.obj("relation_graph")
    val all = vm.allParameters().map { it.second }
    val byFamily = all.groupBy { it.str("family") ?: "autre" }
    val findingsByFamily = a.objs("findings").groupBy { it.str("family") ?: "autre" }
    LazyColumn(Modifier.fillMaxSize().padding(horizontal = 16.dp)) {
        item { CaseStatus(vm) }
        item {
            SectionCard("Systèmes", subtitle = "Couleur = constat le plus sévère du système ; gris = rien de notable") {
                FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    byFamily.keys.sorted().forEach { fam ->
                        val worst = findingsByFamily[fam].orEmpty().minByOrNull { listOf("critique", "important", "attention", "info").indexOf(it.str("severity")) }
                        Chip("$fam · ${byFamily[fam]!!.size}", severityColor(worst?.str("severity")))
                    }
                }
            }
        }
        item {
            SectionCard("Relations entre défauts et constats", subtitle = "Règles déterministes ; une corrélation n'est pas une preuve") {
                val nodes = graph?.objs("nodes").orEmpty().associateBy { it.str("id") }
                val edges = graph?.objs("edges").orEmpty()
                if (edges.isEmpty()) EmptyState("Aucune relation établie.")
                edges.forEach { e ->
                    Text("${nodes[e.str("from")]?.str("label")}  —${e.str("relation")}→  ${nodes[e.str("to")]?.str("label")}", fontWeight = FontWeight.Medium)
                    Text(e.str("rationale") ?: "", style = MaterialTheme.typography.bodySmall); Spacer(Modifier.height(6.dp))
                }
            }
        }
    }
}

// ------------------------------------------------------------------ Causes probables
@Composable
fun CausesScreen(vm: CaseViewModel) {
    val ui by vm.ui.collectAsStateWithLifecycle()
    val a = ui.analysis ?: return NoAnalysis(vm)
    LazyColumn(Modifier.fillMaxSize().padding(horizontal = 16.dp)) {
        item { CaseStatus(vm); Text("Niveaux de confiance qualitatifs — aucun pourcentage. L'accord entre agents n'est pas une preuve indépendante.",
            style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant) }
        items(a.objs("deterministic_hypotheses"), key = { it.str("id")!! }) { h ->
            SectionCard(h.str("title") ?: "", subtitle = "Règle déterministe · ${h.str("category")} · rôle ${h.str("role")}") {
                Chip("Confiance : " + (CONFIDENCE_FR[h.str("confidence")] ?: h.str("confidence")), confidenceColor(h.str("confidence")))
                if (h.objs("supporting").isNotEmpty()) { Text("Éléments pour", style = MaterialTheme.typography.titleSmall); h.objs("supporting").forEach { Bullet(it.str("statement") ?: "", Brand.Cyan) } }
                if (h.objs("contradicting").isNotEmpty()) { Text("Éléments contre", style = MaterialTheme.typography.titleSmall); h.objs("contradicting").forEach { Bullet(it.str("statement") ?: "", Brand.Important) } }
                if (h.strs("missing_data").isNotEmpty()) { Text("Données manquantes", style = MaterialTheme.typography.titleSmall); h.strs("missing_data").forEach { Bullet(it) } }
                if (h.strs("discriminating_tests").isNotEmpty()) { Text("Tests discriminants", style = MaterialTheme.typography.titleSmall); h.strs("discriminating_tests").forEach { Bullet(it) } }
            }
        }
        a.obj("agents")?.obj("synthesis")?.takeIf { it.str("origin") == "cross_ai" }?.let { syn ->
            item { SectionCard("Conclusion croisée des IA", subtitle = "Rédigée par ${syn.str("judge")} à partir des analyses de ${syn.strs("providers_used").joinToString()}") {
                val cons = syn.objs("consensus")
                if (cons.isEmpty()) EmptyState("Aucun point de consensus.")
                cons.forEach { c ->
                    Text(c.str("hypothesis") ?: "", fontWeight = FontWeight.Medium)
                    Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                        Chip("Confiance : " + (CONFIDENCE_FR[c.str("confidence")] ?: c.str("confidence")), confidenceColor(c.str("confidence")))
                        Chip(c.strs("providers").joinToString(" + "), Brand.Electric)
                    }
                    c.str("note")?.takeIf { it.isNotBlank() }?.let { Text(it, style = MaterialTheme.typography.bodySmall) }
                    Spacer(Modifier.height(6.dp))
                }
                if (syn.strs("shared_sources").isNotEmpty()) Bullet("${syn.strs("shared_sources").size} page(s) consultée(s) par plusieurs IA : leur accord n'est pas une preuve indépendante.", Brand.Attention)
            } }
            if (syn.objs("divergences").isNotEmpty()) item { SectionCard("Divergences entre IA", subtitle = "Le test indiqué permet de trancher") {
                syn.objs("divergences").forEach { d ->
                    Text(d.str("topic") ?: "", fontWeight = FontWeight.Medium)
                    d.obj("positions")?.forEach { (k, v) -> v.display().takeIf { it != "—" && it.isNotBlank() }?.let { KeyValue(k, it) } }
                    d.str("deciding_test")?.let { Bullet("Test décisif : $it", Brand.Cyan) }
                    Spacer(Modifier.height(6.dp))
                }
            } }
        }
        listOf("claude", "openai", "gemini").forEach { k ->
            val out = a.obj("agents")?.obj(k) ?: return@forEach
            val label = "${out.str("provider") ?: k} (${out.str("model") ?: ""})"
            out.str("error")?.let { e -> item { SectionCard(label) { ErrorBanner("Échec : $e — aucune réponse simulée.") } } }
            out.str("raw_text")?.let { t -> item { SectionCard(label, subtitle = "Réponse non structurée (affichée telle quelle, non exploitée)") { Text(t.take(4000), style = MaterialTheme.typography.bodySmall) } } }
            items(out.objs("hypotheses")) { h ->
                SectionCard(h.str("title") ?: "", subtitle = "$label · ${h.str("category")} · rôle ${h.str("role")}") {
                    Chip("Confiance : " + (CONFIDENCE_FR[h.str("confidence")] ?: h.str("confidence")), confidenceColor(h.str("confidence")))
                    Text(h.str("mechanism") ?: "", style = MaterialTheme.typography.bodySmall)
                    h.strs("missing_data").forEach { Bullet("Manque : $it") }
                    h.objs("tests").forEach { t -> Bullet("Test : ${t.str("name")} — ${t.str("method")}" + if (t.str("safety_critical") == "true") " (procédure constructeur obligatoire)" else "") }
                    h.strs("source_urls").forEach { Text(it, style = MaterialTheme.typography.labelSmall, color = Brand.Electric) }
                }
            }
        }
        a.obj("agents")?.obj("counter")?.let { c ->
            item { SectionCard("Contre-expertise") {
                Text("Par ${c.str("provider")}", style = MaterialTheme.typography.labelSmall)
                c.objs("challenges").forEach { ch -> KeyValue(ch.str("hypothesis_title") ?: "", ch.str("verdict") ?: "", note = ch.strs("objections").joinToString(" · ")) }
            } }
        }
    }
}

// ------------------------------------------------------------------ Solutions
@Composable
fun SolutionsScreen(vm: CaseViewModel) {
    val ui by vm.ui.collectAsStateWithLifecycle()
    val s = ui.analysis?.obj("agents")?.obj("synthesis") ?: return NoAnalysis(vm)
    LazyColumn(Modifier.fillMaxSize().padding(horizontal = 16.dp)) {
        item { CaseStatus(vm) }
        item { SectionCard("Synthèse technique", subtitle = if (s.str("origin") == "deterministic") "Produite sans IA (règles déterministes)" else "Conclusion croisée — ${s.str("judge")}") {
            Text(s.str("technical_summary") ?: "")
        } }
        item { SectionCard("Hypothèses classées") { s.strs("ranked_hypotheses").forEachIndexed { i, h -> Text("${i + 1}. $h") } } }
        if (s.objs("diagnostic_plan").any { it.strs("source_urls").isNotEmpty() }) item { SectionCard("Sources du plan") {
            s.objs("diagnostic_plan").flatMap { it.strs("source_urls") }.distinct().forEach { Text(it, style = MaterialTheme.typography.labelSmall, color = Brand.Electric) }
        } }
        item { SectionCard("Plan de diagnostic", subtitle = "Ne remplacer aucune pièce sans confirmation par mesure") {
            s.objs("diagnostic_plan").forEach { st ->
                Text("${st.num("order")?.toInt()}. ${st.str("action")}", fontWeight = FontWeight.Medium)
                if (!st.str("condition").isNullOrBlank()) Text(st.str("condition")!!, style = MaterialTheme.typography.bodySmall)
                st.strs("safety_notes").forEach { Bullet(it, Brand.Important) }
                Spacer(Modifier.height(4.dp))
            }
        } }
        item { SectionCard("Solutions conditionnelles") { s.strs("conditional_solutions").forEach { Bullet(it) } } }
        item { SectionCard("Contrôles après réparation") { s.strs("post_repair_checks").forEach { Bullet(it) } } }
        item { SectionCard("Paramètres MX900 à enregistrer") {
            val extra = s.objs("extra_parameters_mx900")
            if (extra.isEmpty()) EmptyState("Aucune recommandation.")
            extra.forEach { KeyValue(it.str("parameter") ?: "", it.str("recording_conditions") ?: "", note = it.str("reason")) }
        } }
        item { SectionCard("Incertitudes") { s.strs("uncertainties").forEach { Bullet(it, Brand.Attention) } } }
        item { SectionCard("Résumé client") { Text(s.str("client_summary") ?: "") } }
    }
}

// ------------------------------------------------------------------ Documentation & sources
@Composable
fun SourcesScreen(vm: CaseViewModel) {
    val ui by vm.ui.collectAsStateWithLifecycle()
    val a = ui.analysis ?: return NoAnalysis(vm)
    val uriHandler = LocalUriHandler.current
    val reports = a.objs("research")
    LazyColumn(Modifier.fillMaxSize().padding(horizontal = 16.dp)) {
        item { CaseStatus(vm); Text("Seules les pages réellement consultées par chaque IA pendant sa recherche web sont listées. Toute URL citée par une IA sans l'avoir consultée est retirée.",
            style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant) }
        if (reports.isEmpty()) item { EmptyState("Aucune recherche effectuée.") }
        reports.forEach { r ->
            item {
                SectionCard(r.obj("topic")?.str("subject") ?: "Recherche", subtitle = "Mode ${r.str("mode")} · ${(r["queries"] as? JsonArray)?.size ?: 0} requête(s) · ${r.obj("tokens")?.num("web_searches")?.toLong() ?: 0} recherche(s) web") {
                    val src = r.objs("sources")
                    if (src.isEmpty()) Text("Aucune source trouvée.", style = MaterialTheme.typography.bodySmall)
                    src.forEach { s ->
                        Column(Modifier.fillMaxWidth().clickable { runCatching { uriHandler.openUri(s.str("url")!!) } }.padding(vertical = 4.dp)) {
                            Text(s.str("title") ?: s.str("url") ?: "", color = Brand.Electric, fontWeight = FontWeight.Medium)
                            Text(s.str("url") ?: "", style = MaterialTheme.typography.labelSmall)
                            Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                                Chip(s.str("source_class") ?: "other", Brand.Neutral)
                                Chip("compatibilité : " + (s.str("vehicle_compatibility") ?: "?"), Brand.Cyan)
                                Chip("pertinence : " + (s.str("relevance") ?: "?"), Brand.Electric)
                            }
                            s.str("snippet")?.let { Text(it.take(280), style = MaterialTheme.typography.bodySmall) }
                        }
                    }
                    r.strs("limitations").forEach { Bullet(it, Brand.Attention) }
                }
            }
        }
    }
}

@Suppress("unused") private fun JsonObject.safe(k: String) = this[k].display()
