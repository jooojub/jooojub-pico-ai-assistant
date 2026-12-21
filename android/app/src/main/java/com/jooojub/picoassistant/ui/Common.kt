package com.jooojub.picoassistant.ui

import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.foundation.layout.*
import androidx.compose.material3.*
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.unit.dp
import com.jooojub.picoassistant.data.ApiException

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
