package com.jooojub.picoassistant.ui

import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.foundation.layout.*
import androidx.compose.material3.*
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.unit.dp
import com.jooojub.picoassistant.data.ApiException
import com.jooojub.picoassistant.data.NetState

@Composable
fun PicoTheme(content: @Composable () -> Unit) {
    val dark = isSystemInDarkTheme()
    MaterialTheme(
        colorScheme = if (dark) darkColorScheme(primary = Color(0xFF4FD1C5)) else lightColorScheme(primary = Color(0xFF0E7C74)),
        content = { Surface(Modifier.fillMaxSize(), color = MaterialTheme.colorScheme.background) { content() } },
    )
}

/** What to show for a failed call; true when the token is no longer valid. */
fun describe(e: Exception): String = when (e) {
    is ApiException -> if (e.unauthorized) "인증이 만료되었습니다" else e.message ?: "오류 (${e.code})"
    else -> "서버에 연결할 수 없습니다"
}

fun describeLink(n: NetState): String = when (n.link) {
    "usb" -> "Pico 연결됨 (USB)"
    "wifi" -> "Pico 연결됨 (WiFi)"
    else -> "Pico 연결 안 됨"
}

fun describeWifi(n: NetState): String = "WiFi: " + when {
    n.wifiState == "online" -> "연결됨"
    n.wifiError != null -> when (n.wifiError) {
        "bad_password" -> "비밀번호가 맞지 않습니다"
        "not_found" -> "네트워크를 찾을 수 없습니다"
        "join_failed" -> "접속 실패 (비밀번호나 신호를 확인하세요)"
        "server_dns", "server_unreachable", "connection_lost" -> "서버에 접속할 수 없습니다 (서버 주소를 확인하세요)"
        "server_auth" -> "서버가 Pico의 인증을 거부했습니다"
        "radio_failed" -> "WiFi 칩을 시작하지 못했습니다"
        else -> "연결 실패 (${n.wifiError})"
    }
    n.wifiState == "connecting" -> "연결 중…"
    n.wifiState == "off" -> "설정 안 됨"
    else -> "상태 알 수 없음"
}

fun isUnauthorized(e: Exception) = e is ApiException && e.unauthorized

@Composable
fun Section(title: String, content: @Composable ColumnScope.() -> Unit) {
    Card(Modifier.fillMaxWidth()) {
        Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            Text(title, style = MaterialTheme.typography.titleMedium)
            content()
        }
    }
}
