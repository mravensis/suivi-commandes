package com.autodiag.pro.ui.screens

import android.net.Uri
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material.icons.filled.Add
import androidx.compose.material.icons.filled.Delete
import androidx.compose.material.icons.filled.History
import androidx.compose.material.icons.filled.Settings
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FilterChip
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.ListItem
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TopAppBar
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.unit.dp
import androidx.hilt.navigation.compose.hiltViewModel
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.autodiag.pro.R
import com.autodiag.pro.ocr.OcrHelper
import com.autodiag.pro.ui.components.Chip
import com.autodiag.pro.ui.components.EmptyState
import com.autodiag.pro.ui.components.ErrorBanner
import com.autodiag.pro.ui.components.SectionCard
import com.autodiag.pro.ui.components.StatTile
import com.autodiag.pro.ui.theme.Brand
import com.autodiag.pro.ui.objs
import com.autodiag.pro.ui.num
import com.autodiag.pro.ui.str
import kotlinx.coroutines.launch
import java.text.DateFormat
import java.util.Date

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun SimpleScaffold(title: String, onBack: (() -> Unit)?, actions: @Composable () -> Unit = {}, content: @Composable (Modifier) -> Unit) {
    Scaffold(topBar = {
        TopAppBar(title = { Text(title) }, navigationIcon = {
            if (onBack != null) IconButton(onClick = onBack) { Icon(Icons.AutoMirrored.Filled.ArrowBack, null) }
        }, actions = { actions() })
    }) { pad -> content(Modifier.padding(pad).fillMaxSize()) }
}

@Composable
fun HomeScreen(onNew: () -> Unit, onOpen: (String) -> Unit, onHistory: () -> Unit, onSettings: () -> Unit, vm: HomeViewModel = hiltViewModel()) {
    val cases by vm.cases.collectAsStateWithLifecycle()
    val health by vm.health.collectAsStateWithLifecycle()
    val error by vm.error.collectAsStateWithLifecycle()
    SimpleScaffold(stringResource(R.string.app_name), null, actions = {
        IconButton(onClick = onHistory) { Icon(Icons.Filled.History, stringResource(R.string.nav_history)) }
        IconButton(onClick = onSettings) { Icon(Icons.Filled.Settings, stringResource(R.string.nav_settings)) }
    }) { m ->
        LazyColumn(m.padding(horizontal = 16.dp)) {
            item {
                Text(stringResource(R.string.home_tagline), style = MaterialTheme.typography.headlineSmall)
                Text(stringResource(R.string.home_no_vehicle_link), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                Spacer(Modifier.height(12.dp))
                Chip(health, if (health.startsWith("IA")) Brand.Cyan else MaterialTheme.colorScheme.error)
                if (!health.startsWith("IA")) OutlinedButton(onClick = onSettings) { Text("Ajouter une clé API") }
                if (error != null) ErrorBanner(error!!)
                Spacer(Modifier.height(12.dp))
                Button(onClick = onNew, modifier = Modifier.fillMaxWidth()) { Icon(Icons.Filled.Add, null); Text(" " + stringResource(R.string.nav_new)) }
                Row { StatTile("Dossiers enregistrés", cases.size.toString(), Modifier.weight(1f)) }
                Text(stringResource(R.string.nav_history), style = MaterialTheme.typography.titleMedium, modifier = Modifier.padding(top = 12.dp))
            }
            if (cases.isEmpty()) item { EmptyState("Aucun dossier. Créez un diagnostic et importez un rapport MX900.") }
            items(cases.take(8), key = { it.id }) { c ->
                ListItem(headlineContent = { Text(c.title) },
                    supportingContent = { Text((c.vehicleLabel ?: "Véhicule non identifié") + " · " + DateFormat.getDateTimeInstance().format(Date(c.updatedAt))) },
                    modifier = Modifier.clickable { onOpen(c.id) })
            }
        }
    }
}

@Composable
fun NewDiagnosticScreen(onBack: () -> Unit, onCreated: (String) -> Unit, vm: HomeViewModel = hiltViewModel()) {
    var title by rememberSaveable { mutableStateOf("") }
    val error by vm.error.collectAsStateWithLifecycle()
    SimpleScaffold(stringResource(R.string.nav_new), onBack) { m ->
        Column(m.padding(16.dp).verticalScroll(rememberScrollState())) {
            OutlinedTextField(title, { title = it }, label = { Text(stringResource(R.string.case_title_hint)) }, modifier = Modifier.fillMaxWidth())
            Text("Un dossier = un seul véhicule. Les rapports d'un autre véhicule sont refusés à l'import.",
                style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
            if (error != null) ErrorBanner(error!!)
            Spacer(Modifier.height(12.dp))
            Button(onClick = { vm.create(title.ifBlank { "Nouveau diagnostic" }, onCreated) }, Modifier.fillMaxWidth()) { Text(stringResource(R.string.action_create)) }
        }
    }
}

@Composable
fun ImportScreen(vm: CaseViewModel, onDone: () -> Unit) {
    val ui by vm.ui.collectAsStateWithLifecycle()
    val ctx = LocalContext.current
    val scope = rememberCoroutineScope()
    var phase by rememberSaveable { mutableStateOf("before") }
    var manual by rememberSaveable { mutableStateOf("") }
    var ocrError by remember { mutableStateOf<String?>(null) }
    val picker = rememberLauncherForActivityResult(ActivityResultContracts.OpenMultipleDocuments()) { uris: List<Uri> ->
        if (uris.isNotEmpty()) vm.upload(uris, phase)
    }
    val ocrPicker = rememberLauncherForActivityResult(ActivityResultContracts.GetContent()) { uri ->
        if (uri != null) scope.launch {
            runCatching { OcrHelper.read(ctx, uri) }.onSuccess { manual = (manual + "\n" + it).trim() }.onFailure { ocrError = it.readable() }
        }
    }
    Column(Modifier.fillMaxSize().padding(16.dp).verticalScroll(rememberScrollState())) {
        SectionCard("Phase") {
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                FilterChip(phase == "before", { phase = "before" }, { Text(stringResource(R.string.phase_before)) })
                FilterChip(phase == "after", { phase = "after" }, { Text(stringResource(R.string.phase_after)) })
            }
        }
        SectionCard("Rapports Autel / fichiers", subtitle = "PDF Auto Scan, Live Data, Freeze Frame · images · CSV · Excel · texte") {
            Button(onClick = { picker.launch(arrayOf("application/pdf", "image/*", "text/*", "application/vnd.ms-excel",
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")) }, Modifier.fillMaxWidth()) {
                Text(stringResource(R.string.action_pick_files))
            }
            Text("Le texte natif du PDF est lu en priorité ; l'OCR n'intervient qu'en l'absence de texte. Aucune donnée n'est supprimée silencieusement : chaque ligne garde son document et sa page.",
                style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
        }
        SectionCard("Mesures manuelles") {
            OutlinedTextField(manual, { manual = it }, label = { Text(stringResource(R.string.manual_hint)) },
                modifier = Modifier.fillMaxWidth().heightIn(min = 120.dp))
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                OutlinedButton(onClick = { ocrPicker.launch("image/*") }) { Text("OCR photo (relire avant envoi)") }
                Button(onClick = { vm.uploadText(manual, phase) }, enabled = manual.isNotBlank()) { Text(stringResource(R.string.action_send)) }
            }
            if (ocrError != null) ErrorBanner(ocrError!!)
        }
        if (ui.loading) com.autodiag.pro.ui.components.ProgressPanel(0.5f, "Lecture et extraction sur le téléphone…")
        if (ui.error != null) ErrorBanner(ui.error!!)
        ui.importReport.forEach { Text("• $it", style = MaterialTheme.typography.bodySmall) }
        val docs = ui.case?.objs("documents").orEmpty()
        SectionCard("Documents du dossier (${docs.size})") {
            if (docs.isEmpty()) EmptyState("Aucun document importé.")
            docs.forEach { d ->
                ListItem(headlineContent = { Text(d.str("filename") ?: "?") },
                    supportingContent = { Text("${d.str("doc_type")} · ${d.str("phase")} · Live ${d.num("live_data")?.toInt()} · FF ${d.num("freeze_frames")?.toInt()} · DTC ${d.num("dtcs")?.toInt()} · alertes ${d.num("issues")?.toInt()}") })
            }
        }
        Button(onClick = onDone, enabled = docs.isNotEmpty(), modifier = Modifier.fillMaxWidth()) { Text(stringResource(R.string.nav_dashboard)) }
    }
}

@Composable
fun HistoryScreen(onBack: () -> Unit, onOpen: (String) -> Unit, vm: HomeViewModel = hiltViewModel()) {
    val cases by vm.cases.collectAsStateWithLifecycle()
    val error by vm.error.collectAsStateWithLifecycle()
    var confirm by remember { mutableStateOf<String?>(null) }
    SimpleScaffold(stringResource(R.string.nav_history), onBack) { m ->
        LazyColumn(m) {
            if (error != null) item { ErrorBanner(error!!) }
            if (cases.isEmpty()) item { EmptyState("Aucun dossier.") }
            items(cases, key = { it.id }) { c ->
                ListItem(headlineContent = { Text(c.title) },
                    supportingContent = { Text((c.vehicleLabel ?: "—") + " · " + DateFormat.getDateTimeInstance().format(Date(c.updatedAt)) +
                        if (c.analysisJson != null) " · analysé" else "") },
                    trailingContent = { IconButton(onClick = { confirm = c.id }) { Icon(Icons.Filled.Delete, stringResource(R.string.action_delete)) } },
                    modifier = Modifier.clickable { onOpen(c.id) })
            }
        }
    }
    if (confirm != null) AlertDialog(onDismissRequest = { confirm = null },
        title = { Text(stringResource(R.string.action_delete)) },
        text = { Text("Supprimer définitivement ce dossier et tous ses documents de ce téléphone ?") },
        confirmButton = { TextButton(onClick = { vm.delete(confirm!!); confirm = null }) { Text(stringResource(R.string.action_delete)) } },
        dismissButton = { TextButton(onClick = { confirm = null }) { Text(stringResource(R.string.action_cancel)) } })
}

@Composable
fun SettingsScreen(onBack: () -> Unit, onLanguageChanged: () -> Unit, vm: SettingsViewModel = hiltViewModel()) {
    val s by vm.settings.collectAsStateWithLifecycle()
    val error by vm.error.collectAsStateWithLifecycle()
    val test by vm.test.collectAsStateWithLifecycle()
    var claude by rememberSaveable { mutableStateOf(s.claudeKey) }
    var openai by rememberSaveable { mutableStateOf(s.openaiKey) }
    var gemini by rememberSaveable { mutableStateOf(s.geminiKey) }
    var mClaude by rememberSaveable { mutableStateOf(s.claudeModel) }
    var mOpenai by rememberSaveable { mutableStateOf(s.openaiModel) }
    var mGemini by rememberSaveable { mutableStateOf(s.geminiModel) }
    LaunchedEffect(s.geminiModel) { mGemini = s.geminiModel }   // modèle choisi automatiquement par le test
    fun current() = s.copy(claudeKey = claude, openaiKey = openai, geminiKey = gemini, claudeModel = mClaude, openaiModel = mOpenai, geminiModel = mGemini)
    SimpleScaffold(stringResource(R.string.nav_settings), onBack) { m ->
        Column(m.padding(16.dp).verticalScroll(rememberScrollState())) {
            SectionCard("Intelligences artificielles", subtitle = "Claude · ChatGPT · Gemini — chacune fait sa propre recherche web, puis l'application en tire une conclusion croisée") {
                Text("Les abonnements grand public (ChatGPT Plus, Claude Pro, Gemini Advanced) ne peuvent pas être utilisés par une autre application. " +
                    "Il faut une clé API, créée gratuitement puis facturée à l'usage (séparément de l'abonnement) :\n" +
                    "• Claude : console.anthropic.com → API Keys\n• ChatGPT : platform.openai.com → API keys\n• Gemini : aistudio.google.com → Get API key\n" +
                    "Une seule clé suffit pour commencer ; avec les trois, l'application confronte les trois analyses.",
                    style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                OutlinedTextField(claude, { claude = it }, label = { Text("Clé API Claude (sk-ant-…)") }, modifier = Modifier.fillMaxWidth(),
                    visualTransformation = PasswordVisualTransformation(), singleLine = true)
                OutlinedTextField(mClaude, { mClaude = it }, label = { Text("Modèle Claude") }, modifier = Modifier.fillMaxWidth(), singleLine = true)
                OutlinedTextField(openai, { openai = it }, label = { Text("Clé API OpenAI / ChatGPT (sk-…)") }, modifier = Modifier.fillMaxWidth(),
                    visualTransformation = PasswordVisualTransformation(), singleLine = true)
                OutlinedTextField(mOpenai, { mOpenai = it }, label = { Text("Modèle OpenAI") }, modifier = Modifier.fillMaxWidth(), singleLine = true)
                OutlinedTextField(gemini, { gemini = it }, label = { Text("Clé API Gemini (AIza…)") }, modifier = Modifier.fillMaxWidth(),
                    visualTransformation = PasswordVisualTransformation(), singleLine = true)
                OutlinedTextField(mGemini, { mGemini = it }, label = { Text("Modèle Gemini (« auto » = le meilleur disponible)") }, modifier = Modifier.fillMaxWidth(), singleLine = true)
                Text("Conclusion croisée rédigée par :", style = MaterialTheme.typography.labelLarge, modifier = Modifier.padding(top = 8.dp))
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    listOf("claude" to "Claude", "openai" to "ChatGPT", "gemini" to "Gemini").forEach { (k, l) ->
                        FilterChip(s.judge == k, { vm.save(current().copy(judge = k)) }, { Text(l) })
                    }
                }
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    Button(onClick = { vm.save(current()); vm.testKeys() }) { Text(stringResource(R.string.action_save) + " + tester les clés") }
                }
                Text("Clés stockées chiffrées sur ce téléphone (Android Keystore) et envoyées uniquement au fournisseur concerné. " +
                    "Le VIN, l'immatriculation, le client et le n° de série de la valise ne sont jamais transmis.",
                    style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                if (test != null) Text(test!!, style = MaterialTheme.typography.bodyMedium, modifier = Modifier.padding(top = 8.dp))
                if (error != null) ErrorBanner(error!!)
            }
            SectionCard(stringResource(R.string.settings_theme)) {
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    listOf("dark" to R.string.theme_dark, "light" to R.string.theme_light, "system" to R.string.theme_system).forEach { (k, l) ->
                        FilterChip(s.theme == k, { vm.save(current().copy(theme = k)) }, { Text(stringResource(l)) })
                    }
                }
            }
            SectionCard(stringResource(R.string.settings_language)) {
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    listOf("fr" to "Français", "en" to "English", "ar" to "العربية").forEach { (k, l) ->
                        FilterChip(s.language == k, { vm.save(current().copy(language = k)); onLanguageChanged() }, { Text(l) })
                    }
                }
            }
            SectionCard(stringResource(R.string.settings_mode)) {
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    listOf("rapide" to R.string.mode_rapide, "approfondi" to R.string.mode_approfondi, "expertise_max" to R.string.mode_expertise_max).forEach { (k, l) ->
                        FilterChip(s.defaultMode == k, { vm.save(current().copy(defaultMode = k)) }, { Text(stringResource(l)) })
                    }
                }
                Text("RAPIDE : jusqu'à 3 recherches web par IA · APPROFONDI : jusqu'à 6 par IA · EXPERTISE MAX : jusqu'à 10 par IA, raisonnement approfondi et contre-expertise par une deuxième IA. " +
                    "Le coût dépend des tarifs de chaque fournisseur : le nombre de jetons consommés est affiché après chaque analyse.",
                    style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
            }
        }
    }
}
