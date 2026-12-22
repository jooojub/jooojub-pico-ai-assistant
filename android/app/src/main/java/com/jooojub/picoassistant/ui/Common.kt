package com.jooojub.picoassistant.ui

import androidx.activity.ComponentActivity
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material.icons.automirrored.filled.KeyboardArrowRight
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.repeatOnLifecycle
import com.jooojub.picoassistant.data.*
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.delay

/** What every screen needs: the server, a way to talk to the user, and the way out on a 401. */
class AppCtx(val api: PicoApi, val url: String, val say: (String) -> Unit, private val unpair: () -> Unit) {
    val insecure get() = url.startsWith("http://")

    /** Runs a call; on failure tells the user (or `onError`) and returns null. A 401 leads back to pairing. */
    suspend fun <T> attempt(onError: (Exception) -> Unit = { say(describe(it)) }, block: suspend PicoApi.() -> T): T? = try {
        api.block()
    } catch (e: CancellationException) {
        throw e
    } catch (e: Exception) {
        if (e is ApiException && e.unauthorized) unpair() else onError(e)
        null
    }
}

/** Repeats `block` every `ms` while the app is on screen. */
@Composable
fun PollWhileVisible(key: Any, ms: Long = 2000, block: suspend () -> Unit) {
    val lifecycle = (LocalContext.current as ComponentActivity).lifecycle
    LaunchedEffect(key) {
        lifecycle.repeatOnLifecycle(Lifecycle.State.STARTED) { while (true) { block(); delay(ms) } }
    }
}

// ---------------------------------------------------------------- wording

fun describe(e: Exception): String = when (e) {
    is ApiException -> if (e.unauthorized) "인증이 만료됐어요" else e.message ?: "오류 (${e.code})"
    else -> "서버에 연결할 수 없어요"
}

fun describeLink(n: NetState?): String = when (n?.link) {
    "usb" -> "USB로 연결됨"
    "wifi" -> "WiFi로 연결됨"
    else -> "Pico 연결 안 됨"
}

fun describeWifi(n: NetState): String = when {
    n.wifiState == "online" -> "WiFi에 연결돼 있어요"
    n.wifiError != null -> when (n.wifiError) {
        "bad_password" -> "비밀번호가 맞지 않아요"
        "not_found" -> "네트워크를 찾을 수 없어요"
        "join_failed" -> "접속하지 못했어요. 비밀번호와 신호를 확인하세요"
        "server_dns", "server_unreachable", "connection_lost" -> "서버에 접속할 수 없어요. 서버 주소를 확인하세요"
        "server_auth" -> "서버가 Pico의 인증을 거부했어요"
        "radio_failed" -> "WiFi 칩을 시작하지 못했어요"
        else -> "연결하지 못했어요 (${n.wifiError})"
    }
    n.wifiState == "connecting" -> "연결하는 중…"
    n.wifiState == "off" -> "아직 설정하지 않았어요"
    else -> "상태를 알 수 없어요"
}

fun describeAlert(a: AlertItem): String = when (a.key) {
    "cpu" -> "CPU 사용률이 높아요"
    "mem" -> "메모리가 부족해요"
    "disk" -> "디스크가 거의 찼어요"
    "temp" -> "서버가 뜨거워요"
    else -> a.message
}

internal fun formatUptime(s: Long): String {
    val d = s / 86400; val h = s % 86400 / 3600; val m = s % 3600 / 60
    return if (d > 0) "${d}일 ${h}시간" else if (h > 0) "${h}시간 ${m}분" else "${m}분"
}

// ---------------------------------------------------------------- layout

val BottomBarSpace = 112.dp

/** Illustrated header with a sheet of content sliding over it. */
@Composable
fun ScenePage(mood: Mood, headerHeight: Dp, header: @Composable BoxScope.() -> Unit, content: @Composable ColumnScope.() -> Unit) {
    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState())) {
        Box(Modifier.fillMaxWidth().height(headerHeight)) {
            Scenery(mood, Modifier.matchParentSize())
            header()
        }
        Surface(Modifier.fillMaxWidth().offset(y = (-28).dp), RoundedCornerShape(topStart = 32.dp, topEnd = 32.dp), Pal.Paper) {
            PageBody(Modifier.padding(top = 24.dp), content)
        }
    }
}

/** Detail page: back button, title, content. */
@Composable
fun DetailPage(title: String, onBack: () -> Unit, content: @Composable ColumnScope.() -> Unit) {
    Column(Modifier.fillMaxSize().statusBarsPadding().imePadding()) {
        Row(Modifier.fillMaxWidth().padding(horizontal = 8.dp, vertical = 8.dp), verticalAlignment = Alignment.CenterVertically) {
            IconButton(onBack) { Icon(Icons.AutoMirrored.Filled.ArrowBack, "뒤로") }
            Text(title, style = MaterialTheme.typography.titleLarge)
        }
        Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState())) { PageBody(Modifier.padding(top = 8.dp), content) }
    }
}

@Composable
private fun PageBody(modifier: Modifier, content: @Composable ColumnScope.() -> Unit) {
    Box(Modifier.fillMaxWidth(), contentAlignment = Alignment.TopCenter) {
        Column(modifier.widthIn(max = 600.dp).fillMaxWidth().padding(horizontal = 20.dp).padding(bottom = BottomBarSpace).navigationBarsPadding(),
            verticalArrangement = Arrangement.spacedBy(16.dp), content = content)
    }
}

// ---------------------------------------------------------------- pieces

@Composable
fun PicoCard(modifier: Modifier = Modifier, color: Color = Pal.Card, padding: Dp = 20.dp, content: @Composable ColumnScope.() -> Unit) {
    Surface(modifier.fillMaxWidth(), RoundedCornerShape(24.dp), color, border = if (color == Pal.Card) androidx.compose.foundation.BorderStroke(1.dp, Pal.Line) else null) {
        Column(Modifier.padding(padding), verticalArrangement = Arrangement.spacedBy(12.dp), content = content)
    }
}

@Composable
fun SectionTitle(text: String) = Text(text, Modifier.padding(top = 4.dp), style = MaterialTheme.typography.titleLarge)

@Composable
fun Hint(text: String, color: Color = Pal.InkSoft) = Text(text, color = color, style = MaterialTheme.typography.bodySmall)

@Composable
fun IconBadge(icon: ImageVector, tint: Color = Pal.Amber, back: Color = Pal.Peach) {
    Box(Modifier.size(44.dp).background(back, CircleShape), contentAlignment = Alignment.Center) {
        Icon(icon, null, Modifier.size(22.dp), tint = tint)
    }
}

@Composable
fun MenuRow(icon: ImageVector, title: String, detail: String, onClick: () -> Unit) {
    Row(Modifier.fillMaxWidth().clip(RoundedCornerShape(20.dp)).clickable(onClick = onClick).padding(horizontal = 12.dp, vertical = 12.dp),
        verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(14.dp)) {
        IconBadge(icon)
        Column(Modifier.weight(1f)) {
            Text(title, style = MaterialTheme.typography.titleMedium)
            Hint(detail)
        }
        Icon(Icons.AutoMirrored.Filled.KeyboardArrowRight, null, tint = Pal.InkSoft)
    }
}

@Composable
fun PrimaryButton(text: String, modifier: Modifier = Modifier, enabled: Boolean = true, onClick: () -> Unit) =
    Button(onClick, modifier.fillMaxWidth().height(54.dp), enabled, CircleShape) { Text(text, style = MaterialTheme.typography.titleMedium) }

@Composable
fun SoftButton(text: String, modifier: Modifier = Modifier, enabled: Boolean = true, icon: ImageVector? = null, onClick: () -> Unit) =
    Button(onClick, modifier.heightIn(min = 48.dp), enabled, CircleShape,
        colors = ButtonDefaults.buttonColors(containerColor = Pal.Peach, contentColor = Pal.Ink)) {
        icon?.let { Icon(it, null, Modifier.size(18.dp)); Spacer(Modifier.width(8.dp)) }
        Text(text)
    }

/** One choice out of a few, as pills that wrap. */
@OptIn(ExperimentalLayoutApi::class)
@Composable
fun <T> Pills(options: List<Pair<T, String>>, selected: T?, onSelect: (T) -> Unit) {
    FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
        options.forEach { (v, label) ->
            val on = v == selected
            Box(Modifier.heightIn(min = 44.dp).clip(CircleShape).background(if (on) Pal.Ink else Pal.Card)
                .border(1.dp, if (on) Pal.Ink else Pal.Line, CircleShape)
                .selectable(on, role = Role.RadioButton) { onSelect(v) }.padding(horizontal = 18.dp),
                contentAlignment = Alignment.Center) {
                Text(label, color = if (on) Color.White else Pal.Ink, style = MaterialTheme.typography.labelLarge)
            }
        }
    }
}

@Composable
fun PicoField(value: String, onChange: (String) -> Unit, label: String, modifier: Modifier = Modifier,
              password: Boolean = false, trailing: @Composable (() -> Unit)? = null) =
    OutlinedTextField(value, onChange, modifier.fillMaxWidth(), singleLine = true, label = { Text(label) }, trailingIcon = trailing,
        shape = RoundedCornerShape(16.dp),
        visualTransformation = if (password) androidx.compose.ui.text.input.PasswordVisualTransformation() else androidx.compose.ui.text.input.VisualTransformation.None,
        keyboardOptions = if (password) androidx.compose.foundation.text.KeyboardOptions(keyboardType = androidx.compose.ui.text.input.KeyboardType.Password)
        else androidx.compose.foundation.text.KeyboardOptions.Default)
