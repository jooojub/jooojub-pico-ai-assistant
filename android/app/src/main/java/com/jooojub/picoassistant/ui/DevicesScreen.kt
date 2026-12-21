package com.jooojub.picoassistant.ui

import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import com.jooojub.picoassistant.data.Device
import com.jooojub.picoassistant.data.PicoApi
import kotlinx.coroutines.launch
import java.text.DateFormat
import java.util.Date

@Composable
fun DevicesScreen(api: PicoApi, onUnauthorized: () -> Unit, modifier: Modifier = Modifier) {
    val scope = rememberCoroutineScope()
    var devices by remember { mutableStateOf<List<Device>>(emptyList()) }
    var message by remember { mutableStateOf<String?>(null) }

    fun fail(e: Exception) { if (isUnauthorized(e)) onUnauthorized() else message = describe(e) }
    suspend fun refresh() { try { devices = api.devices() } catch (e: Exception) { fail(e) } }
    LaunchedEffect(api) { refresh() }

    Column(modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(16.dp).statusBarsPadding(),
        verticalArrangement = Arrangement.spacedBy(12.dp)) {
        message?.let { Text(it) }
        Section("연결된 기기") {
            devices.forEach { d ->
                Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween) {
                    Column {
                        Text(d.name)
                        Text("마지막 접속 " + DateFormat.getDateTimeInstance(DateFormat.SHORT, DateFormat.SHORT).format(Date(d.lastSeen * 1000)),
                            style = MaterialTheme.typography.bodySmall)
                    }
                    TextButton({ scope.launch { try { api.revoke(d.id); refresh() } catch (e: Exception) { fail(e) } } }) { Text("해제") }
                }
            }
            if (devices.isEmpty()) Text("없음")
        }
        Section("다른 기기 추가") {
            Text("새 페어링 코드를 만들어 Pico 화면(지원 펌웨어일 때) 또는 서버 터미널에 QR로 표시합니다. 2분 안에 한 번만 쓸 수 있습니다.",
                style = MaterialTheme.typography.bodySmall)
            OutlinedButton({
                scope.launch {
                    try {
                        message = if (api.startPairing()) "Pico 화면의 QR을 스캔하세요" else "서버에서 `python pico_setup.py pair`로 QR을 확인하세요"
                    } catch (e: Exception) { fail(e) }
                }
            }) { Text("페어링 시작") }
        }
    }
}
