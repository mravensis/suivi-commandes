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
import androidx.compose.foundation.text.KeyboardOptions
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
import androidx.compose.ui.text.input.KeyboardType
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
    LaunchedEffect(Unit) { vm.checkHealth() }
    SimpleScaffold(stringResource(R.string.app_name), null, actions = {
        IconButton(onClick = onHistory) { Icon(Icons.Filled.History, stringResource(R.string.nav_history)) }
        IconButton(onClick = onSettings) { Icon(Icons.Filled.Settings, stringResource(R.string.nav_settings)) }
    }) { m ->
        LazyColumn(m.padding(horizontal = 16.dp)) {
            item {
                Text(stringResource(R.string.home_tagline), style = MaterialTheme.typography.headlineSmall)
                Text(stringResource(R.string.home_no_vehicle_link), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                Spacer(Modifier.height(12.dp))
                if (health != null) Chip(health!!, Brand.Cyan)
                if (error != null) {
                    ErrorBanner(error!!)
                    OutlinedButton(onClick = onSettings) { Text(stringResource(R.string.nav_settings)) }
                }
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
        if (ui.loading) com.autodiag.pro.ui.components.ProgressPanel(0.5f, "Envoi et extraction…")
        if (ui.error != null) ErrorBanner(ui.error!!)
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
        text = { Text("Supprimer définitivement ce dossier (serveur et appareil) ?") },
        confirmButton = { TextButton(onClick = { vm.delete(confirm!!); confirm = null }) { Text(stringResource(R.string.action_delete)) } },
        dismissButton = { TextButton(onClick = { confirm = null }) { Text(stringResource(R.string.action_cancel)) } })
}

@Composable
fun SettingsScreen(onBack: () -> Unit, onLanguageChanged: () -> Unit, vm: SettingsViewModel = hiltViewModel()) {
    val s by vm.settings.collectAsStateWithLifecycle()
    val usage by vm.usage.collectAsStateWithLifecycle()
    val error by vm.error.collectAsStateWithLifecycle()
    var url by rememberSaveable { mutableStateOf(s.backendUrl) }
    var token by rememberSaveable { mutableStateOf(s.token) }
    LaunchedEffect(Unit) { vm.loadUsage() }
    SimpleScaffold(stringResource(R.string.nav_settings), onBack) { m ->
        Column(m.padding(16.dp).verticalScroll(rememberScrollState())) {
            SectionCard("Serveur") {
                OutlinedTextField(url, { url = it }, label = { Text(stringResource(R.string.settings_backend)) }, modifier = Modifier.fillMaxWidth(),
                    keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Uri))
                OutlinedTextField(token, { token = it }, label = { Text(stringResource(R.string.settings_token)) }, modifier = Modifier.fillMaxWidth(),
                    visualTransformation = PasswordVisualTransformation())
                Text("Les clés des fournisseurs IA et de recherche restent sur le serveur : elles ne sont jamais dans l'application.",
                    style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                val test by vm.test.collectAsStateWithLifecycle()
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    Button(onClick = { vm.save(s.copy(backendUrl = url, token = token)); vm.testConnection() }) { Text(stringResource(R.string.action_save) + " + test") }
                }
                Text("Exemples : https://autodiag.mon-domaine.fr  ·  192.168.1.20:8000 (PC sur le même Wi-Fi, APK debug)",
                    style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                if (test != null) Chip(test!!, Brand.Cyan)
                if (error != null) ErrorBanner(error!!)
            }
            SectionCard(stringResource(R.string.settings_theme)) {
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    listOf("dark" to R.string.theme_dark, "light" to R.string.theme_light, "system" to R.string.theme_system).forEach { (k, l) ->
                        FilterChip(s.theme == k, { vm.save(s.copy(theme = k)) }, { Text(stringResource(l)) })
                    }
                }
            }
            SectionCard(stringResource(R.string.settings_language)) {
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    listOf("fr" to "Français", "en" to "English", "ar" to "العربية").forEach { (k, l) ->
                        FilterChip(s.language == k, { vm.save(s.copy(language = k)); onLanguageChanged() }, { Text(l) })
                    }
                }
            }
            SectionCard(stringResource(R.string.settings_mode)) {
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    listOf("rapide" to R.string.mode_rapide, "approfondi" to R.string.mode_approfondi, "expertise_max" to R.string.mode_expertise_max).forEach { (k, l) ->
                        FilterChip(s.defaultMode == k, { vm.save(s.copy(defaultMode = k)) }, { Text(stringResource(l)) })
                    }
                }
                Text("RAPIDE : 2 cycles de recherche (≤ 8 requêtes, FR/EN), synthèse · APPROFONDI : 5 cycles (≤ 24 requêtes, FR/EN/DE), 4 agents IA · EXPERTISE MAX : 7 cycles (≤ 60 requêtes, 5 langues), 5 agents dont contre-expertise. Plafonds de coût appliqués par le serveur.",
                    style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
            }
            SectionCard("Coûts") {
                Text(usage ?: "Non disponible", style = MaterialTheme.typography.bodySmall)
            }
        }
    }
}
