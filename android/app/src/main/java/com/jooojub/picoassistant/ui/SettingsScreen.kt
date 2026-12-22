package com.jooojub.picoassistant.ui

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.unit.dp
import com.jooojub.picoassistant.data.*
import kotlinx.coroutines.launch
import kotlin.math.roundToInt

private enum class Sub { Menu, Alerts, Display, Watch, Wifi, Devices }

@Composable
fun SettingsScreen(ctx: AppCtx) {
    val scope = rememberCoroutineScope()
    var sub by remember { mutableStateOf(Sub.Menu) }
    var settings by remember { mutableStateOf<PicoSettings?>(null) }
    var net by remember { mutableStateOf<NetState?>(null) }
    LaunchedEffect(ctx, sub) {
        ctx.attempt { settings() }?.let { settings = it }
        ctx.attempt({}) { net() }?.let { net = it }
    }

    val back = { sub = Sub.Menu }
    BackHandler(sub != Sub.Menu) { back() }
    fun save(next: PicoSettings) {
        scope.launch { ctx.attempt { saveSettings(next) }?.let { settings = it; ctx.say("저장했어요"); back() } }
    }

    val s = settings
    when (sub) {
        Sub.Menu -> Menu(ctx, s, net) { sub = it }
        Sub.Wifi -> WifiPage(ctx, back)
        Sub.Devices -> DevicesPage(ctx, back)
        else -> if (s == null) DetailPage("설정", back) { Text("불러오는 중…") } else when (sub) {
            Sub.Alerts -> AlertsPage(s, back, ::save)
            Sub.Display -> DisplayPage(s, back, ::save)
            else -> WatchPage(s, back, ::save)
        }
    }
}

@Composable
private fun Menu(ctx: AppCtx, s: PicoSettings?, net: NetState?, open: (Sub) -> Unit) {
    ScenePage(Mood.Calm, 230.dp, header = {
        Column(Modifier.statusBarsPadding().padding(start = 24.dp, top = 20.dp, end = 140.dp)) {
            Text("설정", style = MaterialTheme.typography.headlineMedium)
            Spacer(Modifier.height(4.dp))
            Text(ctx.url.substringAfter("://"), style = MaterialTheme.typography.bodySmall)
        }
        Mascot(Mood.Calm, Modifier.align(Alignment.BottomEnd).padding(end = 36.dp, bottom = 32.dp).height(138.dp))
    }) {
        PicoCard(padding = 8.dp) {
            Column {
                MenuRow(Icons.Default.Notifications, "알림 기준", s?.let { "CPU ${limit(it.alertCpu, "%")} · 온도 ${limit(it.alertTemp, "°C")}" } ?: " ") { open(Sub.Alerts) }
                MenuRow(PicoIcons.Display, "화면 동작", "시작 화면, 자동 넘김, 알림 표시") { open(Sub.Display) }
                MenuRow(PicoIcons.Eye, "서비스 감시", s?.let { (it.watchDocker.size + it.watchSystemd.size).let { n -> if (n == 0) "감시하는 서비스 없음" else "${n}개 감시 중" } } ?: " ") { open(Sub.Watch) }
            }
        }
        PicoCard(padding = 8.dp) {
            Column {
                MenuRow(PicoIcons.Wifi, "Pico WiFi", net?.let(::describeWifi) ?: " ") { open(Sub.Wifi) }
                MenuRow(PicoIcons.Phone, "연결된 기기", "이 서버에 접속할 수 있는 폰") { open(Sub.Devices) }
            }
        }
        if (ctx.insecure) PicoCard(color = Pal.ClayPale, padding = 16.dp) {
            Row(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                Icon(Icons.Default.Lock, null, tint = Pal.Clay)
                Hint("서버와의 연결이 암호화되지 않아요(http). 믿을 수 있는 네트워크에서만 사용하세요.", Pal.Ink)
            }
        }
    }
}

private fun limit(v: Int, unit: String) = if (v == 0) "끔" else "$v$unit"

// ---------------------------------------------------------------- alerts

@Composable
private fun AlertsPage(s: PicoSettings, back: () -> Unit, save: (PicoSettings) -> Unit) {
    var d by remember(s) { mutableStateOf(s) }
    DetailPage("알림 기준", back) {
        Limit("CPU", "%", d.alertCpu, 50, 100, 90) { d = d.copy(alertCpu = it) }
        Limit("메모리", "%", d.alertMem, 50, 100, 90) { d = d.copy(alertMem = it) }
        Limit("디스크", "%", d.alertDisk, 50, 100, 90) { d = d.copy(alertDisk = it) }
        Limit("온도", "°C", d.alertTemp, 40, 110, 80) { d = d.copy(alertTemp = it) }
        SectionTitle("얼마나 이어지면 알릴까요?")
        Pills(withCurrent(listOf(1 to "바로", 3 to "3번 연속", 10 to "10번 연속", 30 to "30번 연속"), d.alertSustain) { "${it}번 연속" }, d.alertSustain) {
            d = d.copy(alertSustain = it)
        }
        Hint("서버는 보통 2초마다 한 번씩 확인해요.")
        PrimaryButton("저장", enabled = d != s) { save(d) }
    }
}

@Composable
private fun Limit(label: String, unit: String, value: Int, min: Int, max: Int, default: Int, onChange: (Int) -> Unit) = PicoCard {
    val on = value > 0
    Row(verticalAlignment = Alignment.CenterVertically) {
        Text(label, Modifier.weight(1f), style = MaterialTheme.typography.titleMedium)
        Text(if (on) "$value$unit 이상" else "알리지 않음", Modifier.padding(end = 12.dp), color = if (on) Pal.Ink else Pal.InkSoft, style = MaterialTheme.typography.labelLarge)
        Switch(on, { onChange(if (it) default else 0) }, colors = SwitchDefaults.colors(checkedTrackColor = Pal.Leaf))
    }
    if (on) Slider(value.toFloat().coerceIn(min.toFloat(), max.toFloat()), { onChange(it.roundToInt()) }, valueRange = min.toFloat()..max.toFloat(),
        colors = SliderDefaults.colors(thumbColor = Pal.Amber, activeTrackColor = Pal.Amber, inactiveTrackColor = Pal.Peach))
}

/** Keeps a value that was set elsewhere visible among the presets. */
private fun withCurrent(presets: List<Pair<Int, String>>, now: Int, label: (Int) -> String) =
    if (presets.any { it.first == now }) presets else (presets + (now to label(now))).sortedBy { it.first }

// ---------------------------------------------------------------- display

@Composable
private fun DisplayPage(s: PicoSettings, back: () -> Unit, save: (PicoSettings) -> Unit) {
    var d by remember(s) { mutableStateOf(s) }
    DetailPage("화면 동작", back) {
        SectionTitle("켜질 때 보여줄 화면")
        Pills(listOf("eyes" to "캐릭터", "monitor" to "서버 상태", "" to "그대로"), d.defaultMode) { d = d.copy(defaultMode = it) }
        SectionTitle("서버 상태 테마")
        Pills(listOf("minimal" to "미니멀", "gauge" to "게이지", "" to "그대로"), d.defaultTheme) { d = d.copy(defaultTheme = it) }
        SectionTitle("페이지 자동 넘김")
        Pills(withCurrent(listOf(0 to "끔", 5 to "5초", 10 to "10초", 30 to "30초"), d.rotateSeconds) { "${it}초" }, d.rotateSeconds) { d = d.copy(rotateSeconds = it) }
        SectionTitle("알림이 오면")
        Pills(listOf("monitor" to "서버 상태로 전환", "face" to "걱정하는 표정"), d.alertAction) { d = d.copy(alertAction = it) }
        PrimaryButton("저장", enabled = d != s) { save(d) }
    }
}

// ---------------------------------------------------------------- watch

@Composable
private fun WatchPage(s: PicoSettings, back: () -> Unit, save: (PicoSettings) -> Unit) {
    var d by remember(s) { mutableStateOf(s) }
    DetailPage("서비스 감시", back) {
        Hint("멈추면 Pico와 앱에서 알려 줘요.")
        NameList("Docker 컨테이너", d.watchDocker) { d = d.copy(watchDocker = it) }
        NameList("systemd 유닛", d.watchSystemd) { d = d.copy(watchSystemd = it) }
        PrimaryButton("저장", enabled = d != s) { save(d) }
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun NameList(title: String, names: List<String>, onChange: (List<String>) -> Unit) = PicoCard {
    var text by remember { mutableStateOf("") }
    val add = { text.trim().let { if (it.isNotEmpty() && it !in names) onChange(names + it) }; text = "" }
    Text(title, style = MaterialTheme.typography.titleMedium)
    if (names.isNotEmpty()) FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        names.forEach { n ->
            InputChip(true, { onChange(names - n) }, { Text(n) }, trailingIcon = { Icon(Icons.Default.Close, "$n 빼기", Modifier.size(18.dp)) },
                colors = InputChipDefaults.inputChipColors(selectedContainerColor = Pal.LeafPale, selectedLabelColor = Pal.Ink))
        }
    }
    PicoField(text, { text = it }, "이름 추가") { IconButton(add, enabled = text.isNotBlank()) { Icon(Icons.Default.Add, "추가") } }
}

// ---------------------------------------------------------------- wifi

@Composable
private fun WifiPage(ctx: AppCtx, back: () -> Unit) {
    val scope = rememberCoroutineScope()
    var net by remember { mutableStateOf<NetState?>(null) }
    var networks by remember { mutableStateOf<List<WifiNetwork>?>(null) }
    var scanning by remember { mutableStateOf(false) }
    var ssid by remember { mutableStateOf("") }
    var password by remember { mutableStateOf("") }
    var host by remember { mutableStateOf("") }
    var hostTouched by remember { mutableStateOf(false) }

    PollWhileVisible(ctx) {
        net = ctx.attempt({}) { net() }?.also { n -> if (!hostTouched && host.isEmpty()) n.serverHost?.let { host = it } }
    }

    DetailPage("Pico WiFi", back) {
        val n = net
        val bad = n?.wifiError != null
        PicoCard(color = if (bad) Pal.ClayPale else Pal.LeafPale) {
            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(14.dp)) {
                IconBadge(PicoIcons.Wifi, if (bad) Pal.Clay else Pal.LeafDeep, Pal.Card)
                Column {
                    Text(n?.let(::describeWifi) ?: "확인하는 중…", style = MaterialTheme.typography.titleMedium)
                    n?.let { Hint("지금은 ${describeLink(it)}", Pal.Ink) }
                }
            }
        }
        if (n?.link == "wifi") Hint("지금 WiFi로만 연결돼 있어요. 잘못 바꾸면 USB로 다시 연결해야 해요.", Pal.Clay)

        SoftButton(if (scanning) "Pico가 찾는 중…" else "주변 WiFi 찾기", Modifier.fillMaxWidth(), !scanning && n?.link != null, Icons.Default.Search) {
            scanning = true
            scope.launch { try { ctx.attempt { scanWifi() }?.let { networks = it } } finally { scanning = false } }
        }
        networks?.let { list ->
            PicoCard(padding = 8.dp) {
                if (list.isEmpty()) Text("찾은 네트워크가 없어요", Modifier.padding(12.dp))
                Column {
                    list.forEach { w ->
                        Row(Modifier.fillMaxWidth().clip(RoundedCornerShape(16.dp)).selectable(ssid == w.ssid, role = Role.RadioButton) { ssid = w.ssid }
                            .heightIn(min = 48.dp).padding(horizontal = 8.dp), verticalAlignment = Alignment.CenterVertically) {
                            RadioButton(ssid == w.ssid, null, Modifier.padding(8.dp))
                            Text(w.ssid, Modifier.weight(1f))
                            Hint("${if (w.secured) "" else "공개 · "}${signalLabel(w.rssi)}")
                        }
                    }
                }
            }
        }

        PicoField(ssid, { ssid = it }, "WiFi 이름")
        PicoField(password, { password = it }, "비밀번호 (공개 WiFi면 비워 두세요)", password = true)
        PicoField(host, { host = it; hostTouched = true }, "서버 주소 (Pico가 접속할 곳)")
        if (ctx.insecure) Hint("연결이 암호화되지 않으니 폰이 집 WiFi에 있을 때만 보내세요.", Pal.Clay)
        PrimaryButton("Pico에 보내기", enabled = ssid.isNotBlank() && host.isNotBlank() && !scanning) {
            val pw = password
            password = ""
            scope.launch { if (ctx.attempt { wifi(ssid.trim(), pw, host.trim()); true } != null) ctx.say("보냈어요. 연결되면 위에 표시돼요") }
        }
        Hint("2.4GHz WiFi만 쓸 수 있어요. 비밀번호는 Pico에만 저장되고 서버에는 남지 않아요.")
    }
}

private fun signalLabel(rssi: Int) = when { rssi >= -60 -> "강함"; rssi >= -75 -> "보통"; else -> "약함" }
