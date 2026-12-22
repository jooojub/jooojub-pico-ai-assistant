package com.jooojub.picoassistant.ui

import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.material3.*
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.sp

object Pal {
    val Ink = Color(0xFF3B2422)        // text, primary buttons, selected tab
    val InkSoft = Color(0xFF7D6B64)
    val Paper = Color(0xFFFBF8F1)      // page
    val Card = Color(0xFFFFFFFF)
    val Line = Color(0xFFEDE6DA)
    val Leaf = Color(0xFF7FA650)
    val LeafDeep = Color(0xFF4F7A3A)
    val LeafPale = Color(0xFFE6F0D5)
    val Amber = Color(0xFFD9860B)
    val Peach = Color(0xFFFCE6CC)
    val Clay = Color(0xFFB4533A)       // alerts
    val ClayPale = Color(0xFFF9E1D9)
}

private val colors = lightColorScheme(
    primary = Pal.Ink, onPrimary = Color.White,
    secondary = Pal.Amber, onSecondary = Color.White,
    secondaryContainer = Pal.Peach, onSecondaryContainer = Pal.Ink,
    background = Pal.Paper, onBackground = Pal.Ink,
    surface = Pal.Card, onSurface = Pal.Ink, onSurfaceVariant = Pal.InkSoft,
    surfaceVariant = Pal.Line, outline = Color(0xFFCFC4B4), outlineVariant = Pal.Line,
    error = Pal.Clay, onError = Color.White,
)

private val type = Typography().run {
    copy(
        headlineMedium = TextStyle(fontSize = 26.sp, lineHeight = 34.sp, fontWeight = FontWeight.Bold, letterSpacing = (-0.4).sp),
        titleLarge = TextStyle(fontSize = 20.sp, lineHeight = 28.sp, fontWeight = FontWeight.Bold, letterSpacing = (-0.2).sp),
        titleMedium = TextStyle(fontSize = 16.sp, lineHeight = 22.sp, fontWeight = FontWeight.SemiBold),
        bodyLarge = TextStyle(fontSize = 15.sp, lineHeight = 22.sp),
        bodySmall = TextStyle(fontSize = 13.sp, lineHeight = 19.sp),
        labelLarge = TextStyle(fontSize = 14.sp, lineHeight = 20.sp, fontWeight = FontWeight.SemiBold),
    )
}

/** One light look on purpose: the illustrations are drawn for it. */
@Composable
fun PicoTheme(content: @Composable () -> Unit) {
    MaterialTheme(colorScheme = colors, typography = type) {
        Surface(Modifier.fillMaxSize(), color = Pal.Paper, contentColor = Pal.Ink) { content() }
    }
}
