package com.autodiag.pro.ui.theme

import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Typography
import androidx.compose.material3.darkColorScheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.sp

object Brand {
    val Navy = Color(0xFF0B1426)
    val NavyLight = Color(0xFF111C33)
    val Graphite = Color(0xFF1C2230)
    val GraphiteLight = Color(0xFF262E3F)
    val Electric = Color(0xFF1F6FEB)
    val Cyan = Color(0xFF22D3EE)
    val TextSoft = Color(0xFF94A3B8)
    // Couleurs d'alerte : réservées aux états techniques significatifs.
    val Critical = Color(0xFFE5484D)
    val Important = Color(0xFFF5A524)
    val Attention = Color(0xFFEAB308)
    val Neutral = Color(0xFF64748B)
}

private val Dark = darkColorScheme(
    primary = Brand.Electric, onPrimary = Color.White, secondary = Brand.Cyan, onSecondary = Brand.Navy,
    background = Brand.Navy, onBackground = Color(0xFFE2E8F0), surface = Brand.Graphite, onSurface = Color(0xFFE2E8F0),
    surfaceVariant = Brand.GraphiteLight, onSurfaceVariant = Brand.TextSoft, outline = Color(0xFF334155),
    error = Brand.Critical,
)
private val Light = lightColorScheme(
    primary = Brand.Electric, onPrimary = Color.White, secondary = Color(0xFF0891B2), onSecondary = Color.White,
    background = Color(0xFFF4F6FB), onBackground = Brand.Navy, surface = Color.White, onSurface = Brand.Navy,
    surfaceVariant = Color(0xFFE8EDF5), onSurfaceVariant = Color(0xFF475569), outline = Color(0xFFCBD5E1),
    error = Brand.Critical,
)

private val Mono = FontFamily.Monospace
val AppTypography = Typography(
    headlineSmall = TextStyle(fontWeight = FontWeight.SemiBold, fontSize = 22.sp, letterSpacing = 0.2.sp),
    titleMedium = TextStyle(fontWeight = FontWeight.SemiBold, fontSize = 16.sp),
    titleSmall = TextStyle(fontWeight = FontWeight.Medium, fontSize = 14.sp, letterSpacing = 0.4.sp),
    bodyMedium = TextStyle(fontSize = 14.sp, lineHeight = 20.sp),
    bodySmall = TextStyle(fontSize = 12.sp, lineHeight = 16.sp),
    labelSmall = TextStyle(fontFamily = Mono, fontSize = 11.sp),
)

@Composable
fun AutoDiagTheme(mode: String = "dark", content: @Composable () -> Unit) {
    val dark = when (mode) { "light" -> false; "system" -> isSystemInDarkTheme(); else -> true }
    MaterialTheme(colorScheme = if (dark) Dark else Light, typography = AppTypography, content = content)
}
