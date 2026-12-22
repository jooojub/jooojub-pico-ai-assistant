package com.jooojub.picoassistant.ui

import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.CheckCircle
import androidx.compose.material.icons.filled.Warning
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.unit.dp
import com.jooojub.picoassistant.data.*

@Composable
fun HomeScreen(ctx: AppCtx) {
    var stats by remember { mutableStateOf<Stats?>(null) }
    var alerts by remember { mutableStateOf<AlertState?>(null) }
    var net by remember { mutableStateOf<NetState?>(null) }
    var error by remember { mutableStateOf<String?>(null) }

    PollWhileVisible(ctx) {
        ctx.attempt({ error = describe(it) }) { stats = stats(); alerts = alerts(); net = net(); error = null }
    }

    val active = alerts?.active.orEmpty()
    val mood = when {
        error != null -> Mood.Asleep
        active.isNotEmpty() -> Mood.Worried
        else -> Mood.Calm
    }
    val headline = when {
        error != null -> error!!
        stats == null -> "서버를 살펴보는 중…"
        active.size > 1 -> "확인할 게 ${active.size}개 있어요"
        active.size == 1 -> describeAlert(active[0])
        else -> "서버가 편안해요"
    }

    ScenePage(mood, 360.dp, header = {
        Column(Modifier.statusBarsPadding().padding(start = 24.dp, end = 24.dp, top = 20.dp)) {
            Text(headline, style = MaterialTheme.typography.headlineMedium)
            Spacer(Modifier.height(10.dp))
            LinkChip(net, error != null)
        }
        Mascot(mood, Modifier.align(Alignment.BottomCenter).padding(bottom = 32.dp).height(200.dp))
    }) {
        val s = stats
        PicoCard {
            Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween) {
                Ring("CPU", s?.cpu, Modifier.weight(1f))
                Ring("메모리", s?.mem, Modifier.weight(1f))
                Ring("디스크", s?.disk, Modifier.weight(1f))
            }
        }
        Row(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
            val hot = active.any { it.key == "temp" }
            Fact("온도", s?.temp?.let { "$it°C" } ?: "–", if (hot) Pal.ClayPale else Pal.Peach, Modifier.weight(1f))
            s?.fan?.let { Fact("팬", "$it", Pal.LeafPale, Modifier.weight(1f)) }
            Fact("켜진 시간", s?.let { formatUptime(it.uptime) } ?: "–", Pal.LeafPale, Modifier.weight(1.4f))
        }

        SectionTitle("알림")
        if (active.isEmpty()) PicoCard {
            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(14.dp)) {
                IconBadge(Icons.Default.CheckCircle, Pal.LeafDeep, Pal.LeafPale)
                Text(if (alerts == null) "확인하는 중…" else "지금은 알림이 없어요")
            }
        }
        active.forEach { a ->
            PicoCard {
                Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(14.dp)) {
                    IconBadge(Icons.Default.Warning, Pal.Clay, Pal.ClayPale)
                    Column {
                        Text(describeAlert(a), style = MaterialTheme.typography.titleMedium)
                        val now = when (a.key) {
                            "cpu" -> s?.let { "지금 ${it.cpu}%" }
                            "mem" -> s?.let { "지금 ${it.mem}%" }
                            "disk" -> s?.let { "지금 ${it.disk}%" }
                            "temp" -> s?.temp?.let { "지금 $it°C" }
                            else -> null
                        }
                        now?.let { Hint(it) }
                    }
                }
            }
        }
        alerts?.watchers?.forEach { (k, v) -> Hint("$k 감시: $v") }
    }
}

@Composable
private fun LinkChip(net: NetState?, offline: Boolean) {
    val up = !offline && net?.link != null
    Row(Modifier.background(Color.White.copy(alpha = .72f), CircleShape).padding(horizontal = 14.dp, vertical = 7.dp),
        verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        Box(Modifier.size(8.dp).background(if (up) Pal.LeafDeep else Pal.Clay, CircleShape))
        Text(when { offline -> "서버 응답 없음"; net == null -> "연결 확인 중"; else -> describeLink(net) }, style = MaterialTheme.typography.labelLarge)
    }
}

@Composable
private fun Ring(label: String, value: Int?, modifier: Modifier) {
    val v by animateFloatAsState((value ?: 0) / 100f, label = label)
    val color = when { (value ?: 0) >= 85 -> Pal.Clay; (value ?: 0) >= 60 -> Pal.Amber; else -> Pal.Leaf }
    Column(modifier, horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.spacedBy(8.dp)) {
        Box(Modifier.size(84.dp), contentAlignment = Alignment.Center) {
            Canvas(Modifier.fillMaxSize()) {
                val w = 9.dp.toPx(); val o = Offset(w / 2, w / 2); val sz = Size(size.width - w, size.height - w)
                drawArc(Pal.Line, 0f, 360f, false, o, sz, style = Stroke(w))
                if (v > 0f) drawArc(color, -90f, 360f * v, false, o, sz, style = Stroke(w, cap = StrokeCap.Round))
            }
            Text(value?.let { "$it%" } ?: "–", style = MaterialTheme.typography.titleMedium)
        }
        Text(label, style = MaterialTheme.typography.labelLarge, color = Pal.InkSoft)
    }
}

@Composable
private fun Fact(label: String, value: String, color: Color, modifier: Modifier) =
    PicoCard(modifier, color, 16.dp) {
        Column {
            Text(label, style = MaterialTheme.typography.bodySmall)
            Text(value, style = MaterialTheme.typography.titleLarge, maxLines = 1)
        }
    }
