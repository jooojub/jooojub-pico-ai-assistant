package com.jooojub.picoassistant.ui

import androidx.compose.foundation.layout.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import com.jooojub.picoassistant.data.Device
import kotlinx.coroutines.launch
import java.text.DateFormat
import java.util.Date

@Composable
fun DevicesPage(ctx: AppCtx, back: () -> Unit) {
    val scope = rememberCoroutineScope()
    var devices by remember { mutableStateOf<List<Device>?>(null) }
    var removing by remember { mutableStateOf<Device?>(null) }
    var help by remember { mutableStateOf<String?>(null) }

    suspend fun refresh() { ctx.attempt { devices() }?.let { devices = it } }
    LaunchedEffect(ctx) { refresh() }

    DetailPage("연결된 기기", back) {
        val list = devices
        if (list == null) Text("불러오는 중…")
        list?.forEach { d ->
            PicoCard(padding = 14.dp) {
                Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(14.dp)) {
                    IconBadge(PicoIcons.Phone)
                    Column(Modifier.weight(1f)) {
                        Text(d.name, style = MaterialTheme.typography.titleMedium)
                        Hint("마지막 접속 " + DateFormat.getDateTimeInstance(DateFormat.SHORT, DateFormat.SHORT).format(Date(d.lastSeen * 1000)))
                    }
                    TextButton({ removing = d }) { Text("해제", color = Pal.Clay) }
                }
            }
        }
        SectionTitle("다른 기기 추가")
        Hint("새 QR을 만들어요. 2분 안에 한 번만 쓸 수 있어요.")
        SoftButton("페어링 시작", Modifier.fillMaxWidth()) {
            scope.launch {
                ctx.attempt { startPairing() }?.let {
                    help = if (it) "Pico 화면의 QR을 새 기기로 스캔하세요." else "서버에서 `python pico_setup.py pair`를 실행하면 QR이 나와요."
                }
            }
        }
        help?.let { PicoCard(color = Pal.LeafPale) { Text(it) } }
    }

    removing?.let { d ->
        AlertDialog({ removing = null }, containerColor = Pal.Card,
            title = { Text("${d.name} 연결을 해제할까요?") },
            text = { Text("이 기기에서 다시 쓰려면 QR로 새로 연결해야 해요.") },
            confirmButton = {
                TextButton({ removing = null; scope.launch { ctx.attempt { revoke(d.id) }; refresh() } }) { Text("해제", color = Pal.Clay) }
            },
            dismissButton = { TextButton({ removing = null }) { Text("취소") } })
    }
}
