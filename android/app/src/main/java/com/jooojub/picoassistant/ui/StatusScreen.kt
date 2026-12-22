package com.jooojub.picoassistant.ui

import androidx.activity.ComponentActivity
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.repeatOnLifecycle
import com.jooojub.picoassistant.data.*
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch

@Composable
fun StatusScreen(api: PicoApi, url: String, onUnauthorized: () -> Unit, modifier: Modifier = Modifier) {
    val lifecycle = (LocalContext.current as ComponentActivity).lifecycle
    var stats by remember { mutableStateOf<Stats?>(null) }
    var alerts by remember { mutableStateOf<AlertState?>(null) }
    var net by remember { mutableStateOf<NetState?>(null) }
    var error by remember { mutableStateOf<String?>(null) }
    val scope = rememberCoroutineScope()

    // Poll only while the app is on screen.
    LaunchedEffect(api) {
        lifecycle.repeatOnLifecycle(Lifecycle.State.STARTED) {
            while (true) {
                try {
                    stats = api.stats(); alerts = api.alerts(); net = api.net(); error = null
                } catch (e: Exception) {
                    if (isUnauthorized(e)) onUnauthorized() else error = describe(e)
                }
                delay(2000)
            }
        }
    }

    fun send(block: suspend () -> Unit) = scope.launch {
        try { block(); error = null } catch (e: Exception) { if (isUnauthorized(e)) onUnauthorized() else error = describe(e) }
    }

    Column(modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(16.dp).statusBarsPadding(),
        verticalArrangement = Arrangement.spacedBy(12.dp)) {
        if (url.startsWith("http://")) {
            Text("암호화되지 않은 연결(http)입니다. 신뢰하는 네트워크에서만 사용하세요.", color = MaterialTheme.colorScheme.error,
                style = MaterialTheme.typography.bodySmall)
        }
        error?.let { Text(it, color = MaterialTheme.colorScheme.error) }

        Section("서버") {
            net?.let {
                Text(describeLink(it))
                Text(describeWifi(it), style = MaterialTheme.typography.bodySmall)
            }
            stats?.let { s ->
                Meter("CPU", s.cpu, "%")
                Meter("메모리", s.mem, "%")
                Meter("디스크", s.disk, "%")
                Text("온도 ${s.temp?.let { "$it°C" } ?: "N/A"}   팬 ${s.fan?.let { "$it RPM" } ?: "N/A"}")
                Text("가동 ${formatUptime(s.uptime)}", style = MaterialTheme.typography.bodySmall)
            } ?: Text("불러오는 중…")
        }

        Section("알림") {
            val a = alerts
            if (a == null || a.active.isEmpty()) Text("이상 없음")
            else a.active.forEach { Text("• ${it.message}", color = MaterialTheme.colorScheme.error) }
            a?.watchers?.forEach { (k, v) -> Text("$k 감시: $v", style = MaterialTheme.typography.bodySmall) }
        }

        Section("Pico 화면") {
            Text("모드")
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                OutlinedButton({ send { api.mode("eyes") } }) { Text("눈") }
                OutlinedButton({ send { api.mode("monitor") } }) { Text("모니터") }
            }
            Text("테마")
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                OutlinedButton({ send { api.theme("minimal") } }) { Text("미니멀") }
                OutlinedButton({ send { api.theme("gauge") } }) { Text("게이지") }
            }
            Text("페이지")
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                listOf("서버", "부하", "온도").forEachIndexed { i, n -> OutlinedButton({ send { api.page(i) } }) { Text(n) } }
            }
        }
    }
}

@Composable
private fun Meter(label: String, value: Int, unit: String) {
    val color = when { value >= 85 -> Color(0xFFE5484D); value >= 60 -> Color(0xFFF5A524); else -> MaterialTheme.colorScheme.primary }
    Column {
        Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween) {
            Text(label); Text("$value$unit")
        }
        LinearProgressIndicator(progress = { value / 100f }, Modifier.fillMaxWidth(), color = color)
    }
}

internal fun formatUptime(s: Long): String {
    val d = s / 86400; val h = s % 86400 / 3600; val m = s % 3600 / 60
    return if (d > 0) "${d}일 ${h}시간" else if (h > 0) "${h}시간 ${m}분" else "${m}분"
}
