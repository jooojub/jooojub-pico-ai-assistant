package com.jooojub.picoassistant.ui

import androidx.compose.foundation.layout.*
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.unit.dp
import com.jooojub.picoassistant.data.PicoApi
import com.jooojub.picoassistant.data.PicoSettings
import kotlinx.coroutines.launch

@Composable
fun SettingsScreen(api: PicoApi, onUnauthorized: () -> Unit, modifier: Modifier = Modifier) {
    val scope = rememberCoroutineScope()
    var loaded by remember { mutableStateOf<PicoSettings?>(null) }
    var message by remember { mutableStateOf<String?>(null) }

    fun fail(e: Exception) { if (isUnauthorized(e)) onUnauthorized() else message = describe(e) }

    LaunchedEffect(api) { try { loaded = api.settings() } catch (e: Exception) { fail(e) } }

    Column(modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(16.dp).statusBarsPadding(),
        verticalArrangement = Arrangement.spacedBy(12.dp)) {
        message?.let { Text(it, color = MaterialTheme.colorScheme.primary) }
        val s = loaded
        if (s == null) { Text("불러오는 중…"); return@Column }

        var cpu by remember(s) { mutableStateOf(s.alertCpu.toString()) }
        var mem by remember(s) { mutableStateOf(s.alertMem.toString()) }
        var disk by remember(s) { mutableStateOf(s.alertDisk.toString()) }
        var temp by remember(s) { mutableStateOf(s.alertTemp.toString()) }
        var sustain by remember(s) { mutableStateOf(s.alertSustain.toString()) }
        var rotate by remember(s) { mutableStateOf(s.rotateSeconds.toString()) }
        var mode by remember(s) { mutableStateOf(s.defaultMode) }
        var theme by remember(s) { mutableStateOf(s.defaultTheme) }
        var eyes by remember(s) { mutableStateOf(s.eyesStyle) }
        var alertAction by remember(s) { mutableStateOf(s.alertAction) }
        var docker by remember(s) { mutableStateOf(s.watchDocker.joinToString(", ")) }
        var systemd by remember(s) { mutableStateOf(s.watchSystemd.joinToString(", ")) }

        Section("알림 기준 (0이면 끔)") {
            NumberField("CPU %", cpu) { cpu = it }
            NumberField("메모리 %", mem) { mem = it }
            NumberField("디스크 %", disk) { disk = it }
            NumberField("온도 °C", temp) { temp = it }
            NumberField("연속 횟수 (2초 단위)", sustain) { sustain = it }
        }
        Section("화면") {
            NumberField("페이지 자동 넘김 (초, 0이면 끔)", rotate) { rotate = it }
            Text("시작 모드")
            Choice(listOf("" to "그대로", "eyes" to "눈", "monitor" to "모니터"), mode) { mode = it }
            Text("시작 테마")
            Choice(listOf("" to "그대로", "minimal" to "미니멀", "gauge" to "게이지"), theme) { theme = it }
        }
        Section("눈 모드") {
            Text("눈 모양")
            Choice(listOf("" to "그대로", "original" to "원본", "round" to "둥근 점", "oval" to "타원", "cat" to "고양이 입"),
                eyes) { eyes = it }
            Text("알림이 오면")
            Choice(listOf("monitor" to "모니터로 전환", "face" to "걱정 표정"), alertAction) { alertAction = it }
        }
        Section("서비스 감시 (쉼표로 구분)") {
            OutlinedTextField(docker, { docker = it }, Modifier.fillMaxWidth(), label = { Text("Docker 컨테이너") })
            OutlinedTextField(systemd, { systemd = it }, Modifier.fillMaxWidth(), label = { Text("systemd 유닛") })
        }
        Button(modifier = Modifier.fillMaxWidth(), onClick = {
            fun names(t: String) = t.split(",").map { it.trim() }.filter { it.isNotEmpty() }
            val n = listOf(cpu, mem, disk, temp, sustain, rotate).map { it.toIntOrNull() }
            if (n.any { it == null }) { message = "숫자를 확인해 주세요"; return@Button }
            val next = PicoSettings(n[0]!!, n[1]!!, n[2]!!, n[3]!!, n[4]!!, n[5]!!, mode, theme, eyes, alertAction, names(docker), names(systemd))
            scope.launch {
                try { loaded = api.saveSettings(next); message = "저장했습니다" } catch (e: Exception) { fail(e) }
            }
        }) { Text("저장") }

        WifiSection(api, ::fail) { message = it }
    }
}

@Composable
private fun WifiSection(api: PicoApi, onError: (Exception) -> Unit, onDone: (String) -> Unit) {
    val scope = rememberCoroutineScope()
    var ssid by remember { mutableStateOf("") }
    var password by remember { mutableStateOf("") }
    var host by remember { mutableStateOf("") }
    Section("Pico WiFi (2.4GHz만 지원)") {
        Text("비밀번호는 서버를 거쳐 Pico에만 저장되고 서버에는 남지 않습니다.", style = MaterialTheme.typography.bodySmall)
        OutlinedTextField(ssid, { ssid = it }, Modifier.fillMaxWidth(), singleLine = true, label = { Text("SSID") })
        OutlinedTextField(password, { password = it }, Modifier.fillMaxWidth(), singleLine = true,
            label = { Text("비밀번호 (공개망이면 비움)") }, visualTransformation = PasswordVisualTransformation(),
            keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Password))
        OutlinedTextField(host, { host = it }, Modifier.fillMaxWidth(), singleLine = true,
            label = { Text("서버의 LAN 주소 (Pico가 접속할 주소)") })
        OutlinedButton(enabled = ssid.isNotBlank() && host.isNotBlank(), onClick = {
            val pw = password
            password = ""
            scope.launch {
                try { api.wifi(ssid.trim(), pw, host.trim()); onDone("WiFi 설정을 Pico로 보냈습니다") } catch (e: Exception) { onError(e) }
            }
        }) { Text("Pico에 WiFi 설정 보내기") }
    }
}

@Composable
private fun NumberField(label: String, value: String, onChange: (String) -> Unit) {
    OutlinedTextField(value, onChange, Modifier.fillMaxWidth(), singleLine = true, label = { Text(label) },
        keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number))
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun Choice(options: List<Pair<String, String>>, selected: String, onSelect: (String) -> Unit) {
    FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        options.forEach { (v, label) -> FilterChip(selected == v, { onSelect(v) }, { Text(label) }) }
    }
}
