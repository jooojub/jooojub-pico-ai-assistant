package com.jooojub.picoassistant.ui

import android.graphics.BitmapFactory
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Refresh
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.ImageBitmap
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import com.jooojub.picoassistant.data.*
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

val EYE_STYLES = listOf("buddy" to "캐릭터", "original" to "원본", "round" to "둥근 점", "oval" to "타원", "cat" to "고양이 입")

/** See what the Pico shows and change it. */
@Composable
fun PicoScreen(ctx: AppCtx) {
    val scope = rememberCoroutineScope()
    var changes by remember { mutableIntStateOf(0) }           // bumped after a command: reload the picture
    // The agent does not know what the Pico shows, so only choices made here are marked.
    var mode by remember { mutableStateOf<String?>(null) }
    var theme by remember { mutableStateOf<String?>(null) }
    var page by remember { mutableStateOf<Int?>(null) }
    var eyes by remember { mutableStateOf<String?>(null) }
    LaunchedEffect(ctx) { eyes = ctx.attempt { settings() }?.eyesStyle }

    fun send(block: suspend PicoApi.() -> Unit, done: () -> Unit) {
        scope.launch { if (ctx.attempt { block(); true } != null) { done(); changes++ } }
    }

    ScenePage(Mood.Calm, 400.dp, header = {
        Column(Modifier.fillMaxSize().statusBarsPadding().padding(top = 20.dp, bottom = 44.dp),
            horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.spacedBy(16.dp)) {
            Text("지금 피코 화면", style = MaterialTheme.typography.titleLarge)
            LiveDisplay(ctx, changes, Modifier.weight(1f))
        }
    }) {
        SectionTitle("무엇을 보여줄까요?")
        Pills(listOf("eyes" to "캐릭터", "monitor" to "서버 상태"), mode) { m -> send({ mode(m) }) { mode = m } }

        SectionTitle("캐릭터와 눈 모양")
        Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(4.dp)) {
            EYE_STYLES.forEach { (id, label) ->
                val on = eyes == id
                Column(Modifier.weight(1f).clip(RoundedCornerShape(20.dp))
                    .selectable(on, role = Role.RadioButton) {
                        send({ setEyes(id); mode("eyes") }) { eyes = id; mode = "eyes" }
                    }.padding(4.dp), horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.spacedBy(6.dp)) {
                    EyesPreview(id, Modifier.fillMaxWidth().aspectRatio(1f).clip(RoundedCornerShape(18.dp)).background(Color(0xFF17110F))
                        .border(3.dp, if (on) Pal.Amber else Color.Transparent, RoundedCornerShape(18.dp)))
                    Text(label, style = MaterialTheme.typography.bodySmall, color = if (on) Pal.Ink else Pal.InkSoft)
                }
            }
        }

        SectionTitle("서버 상태 화면")
        PicoCard {
            Text("테마", style = MaterialTheme.typography.titleMedium)
            Pills(listOf("minimal" to "미니멀", "gauge" to "게이지"), theme) { t ->
                send({ theme(t); mode("monitor") }) { theme = t; mode = "monitor" }
            }
            Text("페이지", style = MaterialTheme.typography.titleMedium)
            Pills(listOf(0 to "서버", 1 to "부하", 2 to "온도"), page) { p ->
                send({ page(p); mode("monitor") }) { page = p; mode = "monitor" }
            }
        }
    }
}

/** The real display contents in a small device frame. */
@Composable
private fun LiveDisplay(ctx: AppCtx, changes: Int, modifier: Modifier) {
    var image by remember { mutableStateOf<ImageBitmap?>(null) }
    var takenAt by remember { mutableStateOf("") }
    var error by remember { mutableStateOf<String?>(null) }
    var loading by remember { mutableStateOf(true) }
    var refresh by remember { mutableIntStateOf(0) }

    LaunchedEffect(ctx, changes, refresh) {
        loading = true
        if (changes > 0) delay(400)                             // let the Pico redraw first
        ctx.attempt({ error = if (it is ApiException) "Pico가 화면을 보내지 않았어요.\n펌웨어가 최신인지 확인해 주세요." else describe(it) }) { screen() }?.let { png ->
            image = BitmapFactory.decodeByteArray(png, 0, png.size)?.asImageBitmap()
            takenAt = SimpleDateFormat("HH:mm:ss", Locale.KOREA).format(Date())
            error = null
        }
        loading = false
    }

    Column(modifier, horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.spacedBy(12.dp)) {
        Box(Modifier.weight(1f).aspectRatio(1f).background(Pal.Ink, RoundedCornerShape(30.dp)).padding(12.dp)
            .clip(RoundedCornerShape(18.dp)).background(Color.Black), contentAlignment = Alignment.Center) {
            val img = image
            if (error != null) Text(error!!, Modifier.padding(14.dp), Color.White, textAlign = TextAlign.Center, style = MaterialTheme.typography.bodySmall)
            else if (img != null) Image(img, "Pico 화면", Modifier.fillMaxSize(), contentScale = ContentScale.Fit)
            if (loading && (img == null || error != null)) CircularProgressIndicator(color = Pal.Amber)
        }
        Surface(onClick = { refresh++ }, enabled = !loading, shape = CircleShape, color = Color.White.copy(alpha = .85f)) {
            Row(Modifier.heightIn(min = 44.dp).padding(horizontal = 18.dp), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                Icon(Icons.Default.Refresh, null, Modifier.size(18.dp))
                Text(if (loading) "가져오는 중…" else if (takenAt.isEmpty()) "새로고침" else "새로고침 · $takenAt", style = MaterialTheme.typography.labelLarge)
            }
        }
    }
}
