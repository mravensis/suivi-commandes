package com.autodiag.pro.ui.components

import androidx.compose.animation.animateContentSize
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.nativeCanvas
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import com.autodiag.pro.ui.theme.Brand
import kotlin.math.abs
import kotlin.math.max

@Composable
fun SectionCard(title: String, modifier: Modifier = Modifier, subtitle: String? = null, content: @Composable () -> Unit) {
    Card(
        modifier = modifier.fillMaxWidth().padding(vertical = 6.dp).animateContentSize(),
        colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surface),
        shape = RoundedCornerShape(14.dp),
    ) {
        Column(Modifier.padding(14.dp)) {
            Text(title.uppercase(), style = MaterialTheme.typography.titleSmall, color = MaterialTheme.colorScheme.secondary)
            if (subtitle != null) Text(subtitle, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
            Spacer(Modifier.height(8.dp))
            content()
        }
    }
}

fun severityColor(sev: String?): Color = when (sev) {
    "critique" -> Brand.Critical; "important" -> Brand.Important; "attention" -> Brand.Attention; else -> Brand.Neutral
}

fun statusColor(status: String?): Color = when (status) {
    "physically_implausible" -> Brand.Important
    "valid" -> Brand.Cyan
    "learned_value", "counter", "historical" -> Brand.Electric
    else -> Brand.Neutral
}

val STATUS_LABELS = mapOf(
    "valid" to "Mesure", "unsupported" to "Non supporté", "unavailable" to "Indisponible",
    "suspected_sentinel" to "Sentinelle ?", "physically_implausible" to "Incohérent", "state" to "État",
    "counter" to "Compteur", "learned_value" to "Apprentissage", "historical" to "Historique",
    "active_test_dependent" to "Test actif", "support_flag" to "Support", "needs_review" to "À revoir",
)

@Composable
fun Chip(text: String, color: Color) {
    Box(
        Modifier.border(1.dp, color.copy(alpha = 0.6f), RoundedCornerShape(50))
            .background(color.copy(alpha = 0.12f), RoundedCornerShape(50)).padding(horizontal = 8.dp, vertical = 2.dp)
    ) { Text(text, style = MaterialTheme.typography.labelSmall, color = color, maxLines = 1) }
}

@Composable
fun KeyValue(key: String, value: String, note: String? = null, badge: (@Composable () -> Unit)? = null) {
    Column(Modifier.fillMaxWidth().padding(vertical = 4.dp)) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Text(key, Modifier.weight(0.42f), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
            Text(value, Modifier.weight(0.58f), style = MaterialTheme.typography.bodyMedium, fontWeight = FontWeight.Medium)
            badge?.invoke()
        }
        if (!note.isNullOrBlank()) Text(note, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
    }
}

@Composable
fun ProgressPanel(progress: Float, message: String) {
    SectionCard("Traitement en cours") {
        LinearProgressIndicator(progress = { progress.coerceIn(0f, 1f) }, modifier = Modifier.fillMaxWidth(), color = Brand.Cyan)
        Spacer(Modifier.height(6.dp))
        Text("${(progress * 100).toInt()} % — $message", style = MaterialTheme.typography.bodySmall)
    }
}

@Composable
fun StatTile(label: String, value: String, modifier: Modifier = Modifier, accent: Color = Brand.Cyan) {
    Card(modifier.padding(4.dp), colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surface)) {
        Column(Modifier.padding(12.dp)) {
            Text(value, style = MaterialTheme.typography.headlineSmall, color = accent)
            Text(label, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant, maxLines = 2, overflow = TextOverflow.Ellipsis)
        }
    }
}

/** Barres horizontales centrées sur zéro (valeurs réelles uniquement). */
@Composable
fun DivergingBars(items: List<Pair<String, Double>>, unit: String, modifier: Modifier = Modifier) {
    if (items.isEmpty()) return
    val lim = max(items.maxOf { abs(it.second) } * 1.15, 1e-6)
    val onSurface = MaterialTheme.colorScheme.onSurface
    val axis = MaterialTheme.colorScheme.outline
    Column(modifier) {
        items.forEach { (label, v) ->
            Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.padding(vertical = 3.dp)) {
                Text(label, Modifier.width(150.dp), style = MaterialTheme.typography.bodySmall, maxLines = 2, overflow = TextOverflow.Ellipsis)
                Canvas(Modifier.weight(1f).height(18.dp)) {
                    val mid = size.width / 2
                    drawLine(axis, Offset(mid, 0f), Offset(mid, size.height), 2f)
                    val w = (abs(v) / lim * mid).toFloat()
                    val x = if (v < 0) mid - w else mid
                    drawRoundRect(if (v < 0) Brand.Electric else Brand.Cyan, Offset(x, 3f), Size(w, size.height - 6f),
                        androidx.compose.ui.geometry.CornerRadius(4f))
                }
                Text("%+.3f %s".format(v, unit), Modifier.width(92.dp), style = MaterialTheme.typography.labelSmall, color = onSurface)
            }
        }
    }
}

/** Courbe temporelle — affichée UNIQUEMENT pour de vraies séries (CSV/Excel avec temps). */
@Composable
fun TimeSeriesChart(points: List<Pair<Double, Double>>, label: String, modifier: Modifier = Modifier) {
    if (points.size < 2) return
    val minX = points.minOf { it.first }; val maxX = points.maxOf { it.first }
    val minY = points.minOf { it.second }; val maxY = points.maxOf { it.second }
    val grid = MaterialTheme.colorScheme.outline
    val textColor = MaterialTheme.colorScheme.onSurfaceVariant
    Column(modifier) {
        Text(label, style = MaterialTheme.typography.bodySmall)
        Canvas(Modifier.fillMaxWidth().height(160.dp)) {
            val sx = { x: Double -> ((x - minX) / (maxX - minX).coerceAtLeast(1e-9) * size.width).toFloat() }
            val sy = { y: Double -> (size.height - (y - minY) / (maxY - minY).coerceAtLeast(1e-9) * size.height).toFloat() }
            for (i in 0..4) { val y = size.height * i / 4; drawLine(grid, Offset(0f, y), Offset(size.width, y), 1f) }
            val path = Path().apply { points.forEachIndexed { i, p -> if (i == 0) moveTo(sx(p.first), sy(p.second)) else lineTo(sx(p.first), sy(p.second)) } }
            drawPath(path, Brand.Cyan, style = Stroke(width = 3f))
            drawContext.canvas.nativeCanvas.drawText("%.2f".format(maxY), 4f, 24f, android.graphics.Paint().apply { color = textColor.hashCode(); textSize = 24f })
        }
        Text("t = %.2f → %.2f s · min %.3f · max %.3f".format(minX, maxX, minY, maxY), style = MaterialTheme.typography.labelSmall)
    }
}

@Composable
fun EmptyState(text: String) {
    Box(Modifier.fillMaxWidth().padding(24.dp), contentAlignment = Alignment.Center) {
        Text(text, style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
    }
}

@Composable
fun ErrorBanner(text: String) {
    Box(Modifier.fillMaxWidth().padding(vertical = 6.dp).background(Brand.Critical.copy(alpha = 0.12f), RoundedCornerShape(10.dp)).padding(12.dp)) {
        Text(text, color = Brand.Critical, style = MaterialTheme.typography.bodySmall)
    }
}

@Composable
fun Bullet(text: String, color: Color = MaterialTheme.colorScheme.onSurface) {
    Row(Modifier.padding(vertical = 2.dp), horizontalArrangement = Arrangement.spacedBy(6.dp)) {
        Text("•", color = Brand.Cyan); Text(text, style = MaterialTheme.typography.bodySmall, color = color)
    }
}
