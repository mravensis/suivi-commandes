package com.autodiag.pro.ui.viewer

import androidx.compose.foundation.Canvas
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.drawscope.Stroke
import com.autodiag.pro.ui.theme.Brand

/** Zones techniques mises en évidence sur la silhouette (coordonnées relatives, vue de profil, avant à gauche). */
enum class Zone(val label: String, val x: Float, val y: Float, val w: Float, val h: Float) {
    ENGINE("Compartiment moteur", 0.06f, 0.30f, 0.26f, 0.30f),
    EXHAUST("Ligne d'échappement", 0.30f, 0.70f, 0.62f, 0.08f),
    TRANSMISSION("Transmission", 0.30f, 0.55f, 0.18f, 0.16f),
    WHEELS("Roues / freinage", 0.10f, 0.62f, 0.80f, 0.22f),
    CABIN("Habitacle / confort", 0.33f, 0.12f, 0.42f, 0.38f),
    BATTERY("Alimentation électrique", 0.08f, 0.28f, 0.10f, 0.12f),
    FUEL_TANK("Réservoir / EVAP", 0.62f, 0.55f, 0.18f, 0.14f),
}

/** Correspondance famille de paramètres → zone du véhicule. */
fun zoneOf(family: String?): Zone? = when (family) {
    "egr", "suralimentation", "injection", "allumage", "distribution", "admission", "refroidissement", "moteur_general", "richesse" -> Zone.ENGINE
    "fap", "scr_adblue", "echappement" -> Zone.EXHAUST
    "transmission" -> Zone.TRANSMISSION
    "abs_esp" -> Zone.WHEELS
    "alimentation_electrique", "hybride_electrique" -> Zone.BATTERY
    "evap" -> Zone.FUEL_TANK
    "confort_autres" -> Zone.CABIN
    else -> null
}

/** Silhouette générique ILLUSTRATIVE (pas le véhicule réel) avec zones d'anomalie. */
@Composable
fun IllustrativeSilhouette(zones: Map<Zone, Color>, disclaimer: String, modifier: Modifier = Modifier) {
    val outline = MaterialTheme.colorScheme.onSurfaceVariant
    Column(modifier) {
        Canvas(Modifier.fillMaxWidth().aspectRatio(2.4f)) {
            val w = size.width; val h = size.height
            val body = Path().apply {
                moveTo(0.04f * w, 0.62f * h); lineTo(0.05f * w, 0.42f * h); lineTo(0.30f * w, 0.34f * h)
                lineTo(0.40f * w, 0.14f * h); lineTo(0.72f * w, 0.14f * h); lineTo(0.84f * w, 0.36f * h)
                lineTo(0.96f * w, 0.40f * h); lineTo(0.97f * w, 0.62f * h); close()
            }
            zones.forEach { (z, c) ->
                drawRoundRect(c.copy(alpha = 0.35f), Offset(z.x * w, z.y * h), Size(z.w * w, z.h * h),
                    androidx.compose.ui.geometry.CornerRadius(12f))
                drawRoundRect(c, Offset(z.x * w, z.y * h), Size(z.w * w, z.h * h), androidx.compose.ui.geometry.CornerRadius(12f), style = Stroke(3f))
            }
            drawPath(body, outline, style = Stroke(width = 4f))
            listOf(0.22f, 0.78f).forEach { cx ->
                drawCircle(Brand.Graphite, radius = 0.13f * h, center = Offset(cx * w, 0.66f * h))
                drawCircle(outline, radius = 0.13f * h, center = Offset(cx * w, 0.66f * h), style = Stroke(4f))
            }
        }
        Text(disclaimer, style = MaterialTheme.typography.bodySmall, color = Brand.Attention)
    }
}
