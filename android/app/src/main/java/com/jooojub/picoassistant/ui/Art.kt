package com.jooojub.picoassistant.ui

import androidx.compose.animation.core.*
import androidx.compose.foundation.Canvas
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.*
import androidx.compose.ui.graphics.drawscope.*
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.graphics.vector.addPathNodes
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.delay

/** How the server is doing; decides the mascot's face and the scenery. */
enum class Mood { Calm, Worried, Asleep }

// ---------------------------------------------------------------- mascot

private val Fur = Color(0xFFB88A61)
private val FurDark = Color(0xFF5A4038)
private val FurPale = Color(0xFFF6E6CF)

/** Our own mascot: a raccoon dog with a leaf on its head, drawn on a 100 x 100 grid. */
@Composable
fun Mascot(mood: Mood, modifier: Modifier = Modifier) {
    var blink by remember { mutableStateOf(false) }
    LaunchedEffect(Unit) { while (true) { delay(3200); blink = true; delay(140); blink = false } }
    Canvas(modifier) {
        val u = size.minDimension / 100f
        withTransform({ scale(u, u, Offset.Zero) }) { mascot(mood, blink) }
    }
}

private fun DrawScope.oval(cx: Float, cy: Float, w: Float, h: Float, c: Color, deg: Float = 0f) =
    rotate(deg, Offset(cx, cy)) { drawOval(c, Offset(cx - w / 2, cy - h / 2), Size(w, h)) }

private fun DrawScope.arcLine(cx: Float, cy: Float, w: Float, h: Float, start: Float, sweep: Float, c: Color, width: Float) =
    drawArc(c, start, sweep, false, Offset(cx - w / 2, cy - h / 2), Size(w, h), style = Stroke(width, cap = StrokeCap.Round))

private fun DrawScope.mascot(mood: Mood, blink: Boolean) {
    for (s in listOf(-1f, 1f)) {
        oval(50 + s * 29, 28f, 25f, 26f, FurDark)
        oval(50 + s * 28, 30f, 13f, 14f, Color(0xFFE2AE86))
    }
    oval(50f, 58f, 88f, 70f, Fur)
    for (s in listOf(-1f, 1f)) oval(50 + s * 24, 69f, 34f, 32f, FurPale, s * -20)     // cheeks
    oval(50f, 73f, 42f, 32f, FurPale)
    for (s in listOf(-1f, 1f)) {
        oval(50 + s * 20, 40.5f, 17f, 7f, FurPale, s * 14)                             // brow marks
        oval(50 + s * 21, 55f, 29f, 21f, FurDark, s * 24)                              // mask
    }

    val closed = blink || mood == Mood.Asleep
    for (s in listOf(-1f, 1f)) {
        val x = 50 + s * 18.5f
        if (closed) arcLine(x, 53f, 11f, 7f, 15f, 150f, FurPale, 2.2f)
        else {
            drawCircle(Color.White, 6.6f, Offset(x, 54f))
            drawCircle(Color(0xFF2A1A18), 4.3f, Offset(x - s * 0.8f, 54.4f))
            drawCircle(Color.White, 1.5f, Offset(x - s * 0.8f + 1.5f, 52.8f))
        }
        oval(50 + s * 31, 70f, 11f, 6.5f, Color(0x66E8825E))
    }
    oval(50f, 65f, 11f, 7.5f, Color(0xFF2A1A18))
    oval(48.3f, 63.4f, 3f, 1.6f, Color(0x99FFFFFF))
    when (mood) {
        Mood.Calm -> {
            arcLine(45.5f, 71.5f, 9f, 8f, 10f, 160f, FurDark, 2f)
            arcLine(54.5f, 71.5f, 9f, 8f, 10f, 160f, FurDark, 2f)
        }
        Mood.Worried -> {
            arcLine(50f, 79f, 12f, 8f, 200f, 140f, FurDark, 2f)
            val drop = Path().apply {
                moveTo(86f, 34f); cubicTo(91f, 41f, 92f, 47f, 86f, 47f); cubicTo(80f, 47f, 81f, 41f, 86f, 34f); close()
            }
            drawPath(drop, Color(0xFF7FB6D6))
        }
        Mood.Asleep -> oval(50f, 76f, 6f, 5f, FurDark)
    }
    rotate(-14f, Offset(50f, 24f)) {
        val leaf = Path().apply {
            moveTo(50f, 26f); cubicTo(34f, 22f, 38f, 6f, 54f, 3f); cubicTo(64f, 12f, 62f, 24f, 50f, 26f); close()
        }
        drawPath(leaf, Color(0xFF8DBB4B))
        drawLine(Color(0xFF5E8C31), Offset(50f, 28f), Offset(53f, 9f), 1.4f, StrokeCap.Round)
    }
}

// ---------------------------------------------------------------- scenery

private class Scene(val sky: Color, val skyLow: Color, val orb: Color, val cloud: Color, val far: Color, val mid: Color, val near: Color, val tree: Color, val trunk: Color)

private fun sceneOf(m: Mood) = when (m) {
    Mood.Calm -> Scene(Color(0xFFB9D38C), Color(0xFFDDEABF), Color(0xFFFFF3C9), Color(0x80FFFFFF), Color(0xFFC6DAA0), Color(0xFFA9C878), Color(0xFF8DB35C), Color(0xFF6E9C43), Color(0xFF6B4A3C))
    Mood.Worried -> Scene(Color(0xFFF6BC7C), Color(0xFFFCE0BC), Color(0xFFFFEFD2), Color(0x80FFFFFF), Color(0xFFF3C792), Color(0xFFE5A565), Color(0xFFCC8248), Color(0xFFAC5F3A), Color(0xFF5F3B30))
    Mood.Asleep -> Scene(Color(0xFF9DB1BE), Color(0xFFCFD9DD), Color(0xFFF7F3E1), Color(0x59FFFFFF), Color(0xFFB3C3C9), Color(0xFF93A8AE), Color(0xFF788F94), Color(0xFF5F7A7C), Color(0xFF4B4A4C))
}

/** Rolling hills that change with the server's mood; clouds drift slowly. */
@Composable
fun Scenery(mood: Mood, modifier: Modifier = Modifier) {
    val s = sceneOf(mood)
    val spec = tween<Color>(700)
    val sky by animateColorAsState2(s.sky, spec); val low by animateColorAsState2(s.skyLow, spec)
    val far by animateColorAsState2(s.far, spec); val mid by animateColorAsState2(s.mid, spec)
    val near by animateColorAsState2(s.near, spec); val tree by animateColorAsState2(s.tree, spec)
    val drift by rememberInfiniteTransition(label = "clouds").animateFloat(
        0f, 1f, infiniteRepeatable(tween(26000, easing = LinearEasing), RepeatMode.Reverse), label = "drift")
    Canvas(modifier) {
        val w = size.width; val h = size.height; val d = 1.dp.toPx()
        drawRect(Brush.verticalGradient(listOf(sky, low)))
        drawCircle(s.orb, 24 * d, Offset(w * 0.84f, h * 0.30f))
        fun cloud(x: Float, y: Float, k: Float) {
            drawRoundRect(s.cloud, Offset(x, y), Size(64 * d * k, 16 * d * k), androidx.compose.ui.geometry.CornerRadius(8 * d * k))
            drawCircle(s.cloud, 13 * d * k, Offset(x + 26 * d * k, y + 2 * d * k))
            drawCircle(s.cloud, 9 * d * k, Offset(x + 42 * d * k, y + 3 * d * k))
        }
        cloud(w * 0.03f + drift * 18 * d, h * 0.52f, 0.9f)
        cloud(w * 0.74f - drift * 14 * d, h * 0.45f, 0.7f)
        fun hill(c: Color, y0: Float, y1: Float, y2: Float, y3: Float) = drawPath(Path().apply {
            moveTo(0f, h * y0); cubicTo(w * .3f, h * y1, w * .62f, h * y2, w, h * y3); lineTo(w, h); lineTo(0f, h); close()
        }, c)
        fun tree(x: Float, y: Float, k: Float) {
            drawOval(tree, Offset(x - 13 * d * k, y - 58 * d * k), Size(26 * d * k, 46 * d * k))
            drawLine(s.trunk, Offset(x, y), Offset(x, y - 38 * d * k), 2.4f * d * k, StrokeCap.Round)
            drawLine(s.trunk, Offset(x, y - 22 * d * k), Offset(x + 6 * d * k, y - 30 * d * k), 1.8f * d * k, StrokeCap.Round)
        }
        hill(far, .62f, .40f, .74f, .52f)
        tree(w * .13f, h * .74f, .9f)
        hill(mid, .70f, .62f, .84f, .64f)
        tree(w * .90f, h * .82f, 1.15f)
        hill(near, .90f, .74f, .72f, .88f)
    }
}

@Composable
private fun animateColorAsState2(c: Color, spec: AnimationSpec<Color>) =
    androidx.compose.animation.animateColorAsState(c, spec, label = "scene")

// ---------------------------------------------------------------- previews of the Pico's eye styles

/** Small sketch of what FACE <style> looks like on the Pico. */
@Composable
fun EyesPreview(style: String, modifier: Modifier = Modifier) = Canvas(modifier) {
    val u = size.minDimension / 100f
    withTransform({ scale(u, u, Offset.Zero) }) {
        val white = Color.White
        for (s in listOf(-1f, 1f)) {
            val x = 50 + s * 22
            when (style) {
                "original" -> drawCircle(white, 5f, Offset(x, 45f))
                "oval" -> oval(x, 45f, 11f, 16f, white)
                else -> drawCircle(white, 6.5f, Offset(x, 45f))
            }
            if (style != "original") oval(x + s * 7, 60f, 12f, 6f, Color(0xFF8C4F59))
        }
        when (style) {
            "original" -> drawLine(white, Offset(40f, 66f), Offset(60f, 66f), 3f, StrokeCap.Round)
            "cat" -> { arcLine(45.5f, 60f, 9f, 8f, 10f, 160f, white, 2.6f); arcLine(54.5f, 60f, 9f, 8f, 10f, 160f, white, 2.6f) }
            else -> arcLine(50f, 58f, 16f, 12f, 25f, 130f, white, 2.8f)
        }
    }
}

// ---------------------------------------------------------------- icons missing from material-icons-core

object PicoIcons {
    private fun icon(name: String, d: String) = ImageVector.Builder(name, 24.dp, 24.dp, 24f, 24f)
        .addPath(addPathNodes(d), fill = SolidColor(Color.Black)).build()

    val Wifi by lazy { icon("Wifi", "M1,9l2,2c4.97,-4.97 13.03,-4.97 18,0l2,-2C16.93,2.93 7.08,2.93 1,9zM9,17l3,3 3,-3c-1.65,-1.66 -4.34,-1.66 -6,0zM5,13l2,2c2.76,-2.76 7.24,-2.76 10,0l2,-2C15.14,9.14 8.87,9.14 5,13z") }
    val Display by lazy { icon("Display", "M21,3H3C1.9,3 1,3.9 1,5v12c0,1.1 0.9,2 2,2h5v2h8v-2h5c1.1,0 1.99,-0.9 1.99,-2L23,5c0,-1.1 -0.9,-2 -2,-2zM21,17H3V5h18v12z") }
    val Phone by lazy { icon("Phone", "M17,1.01L7,1c-1.1,0 -2,0.9 -2,2v18c0,1.1 0.9,2 2,2h10c1.1,0 2,-0.9 2,-2V3c0,-1.1 -0.9,-1.99 -2,-1.99zM17,19H7V5h10v14z") }
    val Eye by lazy { icon("Eye", "M12,4.5C7,4.5 2.73,7.61 1,12c1.73,4.39 6,7.5 11,7.5s9.27,-3.11 11,-7.5c-1.73,-4.39 -6,-7.5 -11,-7.5zM12,17c-2.76,0 -5,-2.24 -5,-5s2.24,-5 5,-5 5,2.24 5,5 -2.24,5 -5,5zM12,9c-1.66,0 -3,1.34 -3,3s1.34,3 3,3 3,-1.34 3,-3 -1.34,-3 -3,-3z") }
}
