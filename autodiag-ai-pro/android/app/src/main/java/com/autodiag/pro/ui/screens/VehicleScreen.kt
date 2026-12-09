package com.autodiag.pro.ui.screens

import android.graphics.BitmapFactory
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.FilterChip
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.key
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.window.Dialog
import androidx.compose.ui.window.DialogProperties
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.autodiag.pro.R
import com.autodiag.pro.ui.components.Chip
import com.autodiag.pro.ui.components.EmptyState
import com.autodiag.pro.ui.components.ErrorBanner
import com.autodiag.pro.ui.components.KeyValue
import com.autodiag.pro.ui.components.SectionCard
import com.autodiag.pro.ui.components.severityColor
import com.autodiag.pro.ui.display
import com.autodiag.pro.ui.obj
import com.autodiag.pro.ui.objs
import com.autodiag.pro.ui.str
import com.autodiag.pro.ui.strs
import com.autodiag.pro.ui.theme.Brand
import com.autodiag.pro.ui.viewer.CameraView
import com.autodiag.pro.ui.viewer.GlbViewer
import com.autodiag.pro.ui.viewer.IllustrativeSilhouette
import com.autodiag.pro.ui.viewer.Zone
import com.autodiag.pro.ui.viewer.zoneOf
import java.io.File

val FIELD_FR = linkedMapOf(
    "make" to "Marque", "model" to "Modèle", "generation" to "Génération", "model_period" to "Période de modèle",
    "model_year_selected" to "Année modèle (sélection valise)", "model_year_ecu" to "Année modèle (calculateur)",
    "manufacture_date" to "Date de fabrication", "engine_code" to "Code moteur", "engine_family_description" to "Famille moteur",
    "displacement_cc" to "Cylindrée", "power" to "Puissance", "fuel" to "Carburant", "transmission" to "Transmission",
    "cylinders" to "Cylindres", "odometer_km" to "Kilométrage (km)", "model_code" to "Code modèle", "model_code_ecu" to "Code modèle (calculateur)",
    "region" to "Région", "destination" to "Marché", "color" to "Couleur", "trim" to "Finition", "equipment" to "Équipements",
)
val FIELD_STATUS_FR = mapOf("report" to "rapport", "ecu" to "calculateur", "derived" to "déduit", "user" to "technicien",
    "research" to "recherche", "unknown" to "inconnu", "not_applicable" to "non déduit")

@Composable
fun VehicleScreen(vm: CaseViewModel) {
    val ui by vm.ui.collectAsStateWithLifecycle()
    val ctx = LocalContext.current
    val profile = ui.analysis?.obj("profile") ?: ui.case?.obj("vehicle_profile")
    val dir = remember { File(ctx.filesDir, "vehicle_media").apply { mkdirs() } }
    val glb = File(dir, "${vm.caseId}.glb"); val photo = File(dir, "${vm.caseId}.jpg")
    var version by remember { mutableIntStateOf(0) }
    var view by remember { mutableStateOf(CameraView.THREE_QUARTER) }
    var fullscreen by remember { mutableStateOf(false) }
    var error by remember { mutableStateOf<String?>(null) }
    val pickGlb = rememberLauncherForActivityResult(ActivityResultContracts.OpenDocument()) { uri ->
        if (uri != null) runCatching {
            val bytes = ctx.contentResolver.openInputStream(uri)!!.use { it.readBytes() }
            require(bytes.size > 12 && String(bytes, 0, 4) == "glTF") { "Ce fichier n'est pas un glTF binaire (.glb)" }
            glb.writeBytes(bytes); version++
        }.onFailure { error = it.message }
    }
    val pickPhoto = rememberLauncherForActivityResult(ActivityResultContracts.GetContent()) { uri ->
        if (uri != null) runCatching { ctx.contentResolver.openInputStream(uri)!!.use { i -> photo.outputStream().use { i.copyTo(it) } }; version++ }
            .onFailure { error = it.message }
    }
    // Zones d'anomalie à partir des constats (famille → zone), couleur = sévérité la plus haute.
    val zones: Map<Zone, Color> = ui.analysis?.objs("findings").orEmpty()
        .filter { it.str("severity") != "info" }
        .groupBy { zoneOf(it.str("family")) }.filterKeys { it != null }
        .mapKeys { it.key!! }
        .mapValues { (_, fs) -> severityColor(fs.minBy { listOf("critique", "important", "attention").indexOf(it.str("severity")) }.str("severity")) }
    val disclaimer = profile?.obj("visual")?.str("disclaimer") ?: stringResource(R.string.illustrative)

    Column(Modifier.fillMaxSize().padding(horizontal = 16.dp).verticalScroll(rememberScrollState())) {
        CaseStatus(vm)
        if (profile == null) { EmptyState("Fiche indisponible : importez un rapport."); return@Column }
        val f = profile.obj("fields")
        Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.padding(vertical = 8.dp)) {
            val make = f?.obj("make")?.str("value") ?: "?"
            // Monogramme neutre : aucun logo de marque déposée n'est embarqué.
            Box(Modifier.size(48.dp).background(Brand.Electric, CircleShape), contentAlignment = Alignment.Center) {
                Text(make.take(1).uppercase(), color = Color.White, style = MaterialTheme.typography.headlineSmall)
            }
            Column(Modifier.padding(start = 12.dp)) {
                Text("$make ${f?.obj("model")?.str("value") ?: ""}", style = MaterialTheme.typography.headlineSmall)
                Text(listOfNotNull(f?.obj("engine_code")?.str("value"), f?.obj("model_period")?.str("value")).joinToString(" · "),
                    color = MaterialTheme.colorScheme.onSurfaceVariant)
            }
        }
        if (error != null) ErrorBanner(error!!)
        SectionCard("Visualisation", subtitle = "Rotation · zoom · vues · plein écran · zones en anomalie") {
            key(version) {
                if (glb.exists()) {
                    GlbViewer(glb, view, Modifier.fillMaxWidth().aspectRatio(1.5f), onError = { error = it })
                    Row(Modifier.horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                        CameraView.entries.forEach { v -> FilterChip(view == v, { view = v }, { Text(v.label) }) }
                    }
                    TextButton(onClick = { fullscreen = true }) { Text("Plein écran") }
                    Text("Modèle 3D fourni par l'utilisateur (licence à sa charge). $disclaimer", style = MaterialTheme.typography.bodySmall, color = Brand.Attention)
                    if (zones.isNotEmpty()) IllustrativeSilhouette(zones, "Zones en anomalie (schéma) : " + zones.keys.joinToString { it.label })
                } else {
                    IllustrativeSilhouette(zones, disclaimer)
                }
            }
            FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                zones.forEach { (z, c) -> Chip(z.label, c) }
            }
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                OutlinedButton(onClick = { pickGlb.launch(arrayOf("model/gltf-binary", "application/octet-stream", "*/*")) }) { Text(stringResource(R.string.load_glb)) }
            }
        }
        SectionCard("Photo") {
            key(version) {
                if (photo.exists()) {
                    val bmp = remember(version) { BitmapFactory.decodeFile(photo.path)?.asImageBitmap() }
                    if (bmp != null) Image(bmp, null, Modifier.fillMaxWidth().aspectRatio(1.6f), contentScale = ContentScale.Crop)
                    Text("Photo réelle fournie par l'utilisateur (reste sur l'appareil).", style = MaterialTheme.typography.bodySmall)
                } else Text("Aucune photo. Aucune image du véhicule n'est générée ni inventée.", style = MaterialTheme.typography.bodySmall)
            }
            OutlinedButton(onClick = { pickPhoto.launch("image/*") }) { Text(stringResource(R.string.load_photo)) }
        }
        SectionCard("Fiche technique", subtitle = "Chaque valeur indique sa provenance. Le VIN n'est jamais décodé.") {
            FIELD_FR.forEach { (k, label) ->
                val fld = f?.obj(k) ?: return@forEach
                val variants = fld.objs("variants")
                KeyValue(label, fld["value"].display(),
                    note = listOfNotNull(fld.str("note"), fld.str("source")?.let { "source : $it" },
                        variants.takeIf { it.isNotEmpty() }?.joinToString(prefix = "Variantes : ") { "${it["value"].display()} (${it.str("source")})" }).joinToString(" · ").ifBlank { null }) {
                    Chip(FIELD_STATUS_FR[fld.str("status")] ?: (fld.str("status") ?: "?"),
                        when (fld.str("status")) { "unknown", "not_applicable" -> Brand.Neutral; "derived" -> Brand.Attention; else -> Brand.Cyan })
                }
            }
        }
        val conflicts = profile.strs("conflicts")
        if (conflicts.isNotEmpty()) SectionCard("Incohérences d'identification") {
            conflicts.forEach { Text("• $it", color = Brand.Important) }
            ui.analysis?.objs("findings")?.filter { it.str("id")?.startsWith("ident") == true }?.forEach { Text(it.str("interpretation") ?: "", style = MaterialTheme.typography.bodySmall) }
        }
        val missing = profile.strs("research_needed")
        if (missing.isNotEmpty()) SectionCard("À compléter par recherche ciblée") {
            Text(missing.joinToString { FIELD_FR[it] ?: it }, fontWeight = FontWeight.Medium)
        }
    }
    if (fullscreen && glb.exists()) Dialog(onDismissRequest = { fullscreen = false }, properties = DialogProperties(usePlatformDefaultWidth = false)) {
        Box(Modifier.fillMaxSize().background(Brand.Navy)) {
            GlbViewer(glb, view, Modifier.fillMaxSize())
            Row(Modifier.align(Alignment.BottomCenter).horizontalScroll(rememberScrollState()).padding(8.dp), horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                CameraView.entries.forEach { v -> FilterChip(view == v, { view = v }, { Text(v.label) }) }
                TextButton(onClick = { fullscreen = false }) { Text("Fermer") }
            }
        }
    }
}

