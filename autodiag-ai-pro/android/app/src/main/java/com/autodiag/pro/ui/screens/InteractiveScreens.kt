package com.autodiag.pro.ui.screens

import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.Button
import androidx.compose.material3.FilterChip
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.autodiag.pro.R
import com.autodiag.pro.data.remote.MeasureIn
import com.autodiag.pro.ocr.OcrHelper
import com.autodiag.pro.ui.components.Bullet
import com.autodiag.pro.ui.components.Chip
import com.autodiag.pro.ui.components.EmptyState
import com.autodiag.pro.ui.components.ErrorBanner
import com.autodiag.pro.ui.components.KeyValue
import com.autodiag.pro.ui.components.SectionCard
import com.autodiag.pro.ui.obj
import com.autodiag.pro.ui.objs
import com.autodiag.pro.ui.str
import com.autodiag.pro.ui.strs
import com.autodiag.pro.ui.theme.Brand
import kotlinx.coroutines.launch
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonObject

// ------------------------------------------------------------------ Mode mécanicien guidé
@Composable
fun GuidedScreen(vm: GuidedViewModel) {
    val state by vm.state.collectAsStateWithLifecycle()
    val error by vm.error.collectAsStateWithLifecycle()
    val busy by vm.busy.collectAsStateWithLifecycle()
    val ctx = LocalContext.current
    val scope = rememberCoroutineScope()
    var value by rememberSaveable { mutableStateOf("") }
    var unit by rememberSaveable { mutableStateOf("") }
    var obs by rememberSaveable { mutableStateOf("") }
    var verdict by rememberSaveable { mutableStateOf<String?>(null) }
    val ocr = rememberLauncherForActivityResult(ActivityResultContracts.GetContent()) { uri ->
        if (uri != null) scope.launch { runCatching { OcrHelper.read(ctx, uri) }.onSuccess { t ->
            OcrHelper.firstNumber(t)?.let { value = it.toString() }; obs = (obs + " [OCR: ${t.take(80)}]").trim()
        } }
    }
    LazyColumn(Modifier.fillMaxSize().padding(horizontal = 16.dp)) {
        item {
            Text("Étapes issues des tests discriminants. Les systèmes critiques (freinage, direction, airbags, haute tension) exigent la procédure constructeur.",
                style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
            if (error != null) ErrorBanner(error!!)
            if (busy) LinearProgressIndicator(Modifier.fillMaxWidth())
            if (state == null) Button(onClick = { vm.start() }, Modifier.fillMaxWidth()) { Text(stringResource(R.string.guided_start)) }
        }
        val session = state?.obj("session")
        val next = state?.obj("next")
        if (session != null) {
            item {
                SectionCard("Hypothèses") {
                    session.obj("hypothesis_state")?.forEach { (k, v) -> KeyValue(k, v.toString().trim('"')) }
                }
            }
            if (next == null) item { EmptyState("Toutes les étapes sont traitées. Relancez l'analyse pour intégrer les mesures.") }
            else item {
                SectionCard("Étape en cours", subtitle = next.str("hypothesis_title")) {
                    Text(next.str("instruction") ?: "", fontWeight = FontWeight.Medium)
                    next.strs("safety_notes").forEach { Bullet(it, Brand.Important) }
                    val ref = next.obj("reference")
                    KeyValue("Référence", if (ref == null) "Aucune valeur de référence sourcée : la mesure sera jugée par le technicien" else "${ref["min"]} – ${ref["max"]} ${ref.str("unit") ?: ""}", note = ref?.str("source_url"))
                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        OutlinedTextField(value, { value = it }, label = { Text("Valeur") }, modifier = Modifier.weight(1f),
                            keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Decimal))
                        OutlinedTextField(unit, { unit = it }, label = { Text("Unité") }, modifier = Modifier.weight(0.6f))
                    }
                    OutlinedTextField(obs, { obs = it }, label = { Text("Observation") }, modifier = Modifier.fillMaxWidth())
                    Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                        listOf("supports" to "Confirme", "contradicts" to "Infirme", "inconclusive" to "Non concluant").forEach { (k, l) ->
                            FilterChip(verdict == k, { verdict = if (verdict == k) null else k }, { Text(l) })
                        }
                    }
                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        OutlinedButton(onClick = { ocr.launch("image/*") }) { Text("Photo afficheur (OCR)") }
                        Button(enabled = !busy, onClick = {
                            vm.record(session.str("id")!!, next.str("id")!!, MeasureIn(value.replace(',', '.').toDoubleOrNull(), unit, obs, null, verdict))
                            value = ""; obs = ""; verdict = null
                        }) { Text(stringResource(R.string.action_save)) }
                    }
                }
            }
            items(session.objs("steps").filter { it.str("status") != "pending" }) { st ->
                SectionCard(st.str("instruction") ?: "", subtitle = st.str("hypothesis_title")) {
                    KeyValue("Mesure", "${st.obj("measurement")?.get("value") ?: "—"} ${st.obj("measurement")?.str("unit") ?: ""}")
                    Chip("Résultat : " + (st.str("outcome") ?: "—"), when (st.str("outcome")) { "supports" -> Brand.Cyan; "contradicts" -> Brand.Important; else -> Brand.Neutral })
                }
            }
        }
    }
}

// ------------------------------------------------------------------ Assistant IA
@Composable
fun AssistantScreen(vm: ChatViewModel) {
    val msgs by vm.messages.collectAsStateWithLifecycle()
    val busy by vm.busy.collectAsStateWithLifecycle()
    val error by vm.error.collectAsStateWithLifecycle()
    var q by rememberSaveable { mutableStateOf("") }
    val json = remember { Json { ignoreUnknownKeys = true } }
    Column(Modifier.fillMaxSize().padding(horizontal = 12.dp)) {
        LazyColumn(Modifier.weight(1f), reverseLayout = false) {
            item { Text("L'assistant connaît le dossier, peut lancer une recherche et réviser les hypothèses. Il ne répond rien si aucun fournisseur IA n'est disponible.",
                style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant) }
            items(msgs, key = { it.id }) { m ->
                val o = runCatching { json.parseToJsonElement(m.json) as JsonObject }.getOrNull()
                val mine = m.role == "user"
                Box(Modifier.fillMaxWidth().padding(vertical = 4.dp), contentAlignment = if (mine) Alignment.CenterEnd else Alignment.CenterStart) {
                    Column(Modifier.widthIn(max = 560.dp).background(if (mine) Brand.Electric.copy(alpha = 0.25f) else MaterialTheme.colorScheme.surface, RoundedCornerShape(12.dp)).padding(10.dp)) {
                        if (mine) Text(o?.str("text") ?: "")
                        else {
                            o?.str("error")?.let { ErrorBanner(it) }
                            o?.str("answer")?.let { Text(it) }
                            o?.objs("hypotheses_update")?.forEach { Bullet("${it.str("hypothesis")} : ${it.str("change")} — ${it.str("reason")}", Brand.Cyan) }
                            o?.strs("recommended_mx900_parameters")?.takeIf { it.isNotEmpty() }?.let { Text("Paramètres MX900 : " + it.joinToString(", "), style = MaterialTheme.typography.bodySmall) }
                            o?.strs("source_urls")?.forEach { Text(it, style = MaterialTheme.typography.labelSmall, color = Brand.Electric) }
                            o?.strs("warnings")?.forEach { Bullet(it, Brand.Attention) }
                        }
                    }
                }
            }
        }
        if (error != null) ErrorBanner(error!!)
        if (busy) LinearProgressIndicator(Modifier.fillMaxWidth())
        Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.padding(vertical = 8.dp)) {
            OutlinedTextField(q, { q = it }, Modifier.weight(1f), label = { Text(stringResource(R.string.ask_hint)) })
            Button(onClick = { vm.ask(q); q = "" }, enabled = q.isNotBlank() && !busy, modifier = Modifier.padding(start = 8.dp)) { Text(stringResource(R.string.action_send)) }
        }
    }
}

// ------------------------------------------------------------------ Avant / après
@Composable
fun CompareScreen(vm: CompareViewModel, caseVm: CaseViewModel) {
    val r by vm.result.collectAsStateWithLifecycle()
    val error by vm.error.collectAsStateWithLifecycle()
    LaunchedEffect(Unit) { vm.load() }
    LazyColumn(Modifier.fillMaxSize().padding(horizontal = 16.dp)) {
        item {
            CaseStatus(caseVm)
            Text("Importez un rapport « Après réparation » dans le même dossier. La disparition d'un DTC après effacement n'est pas une preuve de réparation.",
                style = MaterialTheme.typography.bodySmall, color = Brand.Attention)
            if (error != null) ErrorBanner(error!!)
            OutlinedButton(onClick = { vm.load() }) { Text(stringResource(R.string.compare_run)) }
        }
        val res = r ?: return@LazyColumn
        item {
            SectionCard("Verdict") {
                Chip(res.str("verdict") ?: "—", when (res.str("verdict")) { "defauts_persistants" -> Brand.Important; "a_confirmer_apres_cycle" -> Brand.Cyan; else -> Brand.Attention })
                res.strs("warnings").forEach { Bullet(it, Brand.Attention) }
            }
        }
        item {
            SectionCard("Codes défaut") {
                KeyValue("Disparus", res.strs("dtc_disappeared").joinToString().ifBlank { "—" })
                KeyValue("Nouveaux", res.strs("dtc_new").joinToString().ifBlank { "—" })
                KeyValue("Persistants", res.strs("dtc_persisting").joinToString().ifBlank { "—" })
            }
        }
        item {
            SectionCard("Paramètres clés (avant → après)") {
                res.objs("focus_parameters").forEach { p ->
                    KeyValue(p.str("name") ?: "", "${p.str("a")} → ${p.str("b")} ${p.str("unit") ?: ""}", note = p.str("note") ?: p["delta"]?.let { "Δ $it" })
                }
            }
        }
        item {
            SectionCard("Moniteurs OBD après réparation") {
                val m = res.objs("obd_monitors_after")
                if (m.isEmpty()) EmptyState("Non disponibles dans le rapport.")
                m.forEach { KeyValue(it.str("name") ?: "", it.str("after") ?: "") }
            }
        }
    }
}
