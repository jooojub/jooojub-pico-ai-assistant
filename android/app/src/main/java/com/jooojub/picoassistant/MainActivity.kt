package com.jooojub.picoassistant

import android.graphics.Color.TRANSPARENT
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.SystemBarStyle
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Home
import androidx.compose.material.icons.filled.Settings
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.shadow
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.unit.dp
import com.jooojub.picoassistant.data.ServerStore
import com.jooojub.picoassistant.ui.*
import kotlinx.coroutines.launch

class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val bars = SystemBarStyle.light(TRANSPARENT, TRANSPARENT)
        enableEdgeToEdge(bars, bars)
        setContent { PicoTheme { Root() } }
    }
}

private enum class Tab(val label: String) { Home("홈"), Pico("피코"), Settings("설정") }

@Composable
private fun Root() {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    val store = remember { ServerStore(context) }
    var paired by remember { mutableStateOf(store.isPaired) }
    var tab by rememberSaveable { mutableStateOf(Tab.Home) }
    val snack = remember { SnackbarHostState() }

    if (!paired) {
        PairScreen(store) { paired = true }
        return
    }
    val ctx = remember(paired) {
        AppCtx(store.api(), store.url.orEmpty(),
            say = { scope.launch { snack.currentSnackbarData?.dismiss(); snack.showSnackbar(it) } },
            // A 401 means this phone's token was revoked (or the agent was reset): go back to pairing.
            unpair = { store.clear(); paired = false })
    }

    Box(Modifier.fillMaxSize()) {
        when (tab) {
            Tab.Home -> HomeScreen(ctx)
            Tab.Pico -> PicoScreen(ctx)
            Tab.Settings -> SettingsScreen(ctx)
        }
        // Content fades out under the floating bar.
        Box(Modifier.align(Alignment.BottomCenter).fillMaxWidth().height(BottomBarSpace + 24.dp)
            .background(Brush.verticalGradient(0f to Pal.Paper.copy(alpha = 0f), .45f to Pal.Paper.copy(alpha = .94f), 1f to Pal.Paper)))
        Column(Modifier.align(Alignment.BottomCenter).navigationBarsPadding().padding(bottom = 16.dp), horizontalAlignment = Alignment.CenterHorizontally) {
            SnackbarHost(snack) { Snackbar(it, shape = CircleShape, containerColor = Pal.LeafDeep, contentColor = Color.White) }
            BottomBar(tab) { tab = it }
        }
    }
}

@Composable
private fun BottomBar(tab: Tab, onSelect: (Tab) -> Unit) {
    Row(Modifier.shadow(12.dp, CircleShape, ambientColor = Pal.Ink, spotColor = Pal.Ink).background(Pal.Card, CircleShape).padding(6.dp),
        horizontalArrangement = Arrangement.spacedBy(4.dp)) {
        Tab.entries.forEach { t ->
            val on = t == tab
            Row(Modifier.clip(CircleShape).background(if (on) Pal.Ink else Color.Transparent)
                .selectable(on, role = Role.Tab) { onSelect(t) }.heightIn(min = 50.dp).padding(horizontal = 20.dp),
                verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                Icon(when (t) { Tab.Home -> Icons.Default.Home; Tab.Pico -> PicoIcons.Display; Tab.Settings -> Icons.Default.Settings },
                    if (on) null else t.label, Modifier.size(22.dp), tint = if (on) Color.White else Pal.InkSoft)
                if (on) Text(t.label, color = Color.White, style = MaterialTheme.typography.labelLarge)
            }
        }
    }
}
