package com.jooojub.picoassistant

import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.compose.foundation.layout.padding
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Home
import androidx.compose.material.icons.filled.Person
import androidx.compose.material.icons.filled.Settings
import androidx.compose.material3.Icon
import androidx.compose.material3.NavigationBar
import androidx.compose.material3.NavigationBarItem
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import com.jooojub.picoassistant.data.ServerStore
import com.jooojub.picoassistant.ui.*

class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContent { PicoTheme { Root() } }
    }
}

private enum class Tab(val label: String) { Status("상태"), Settings("설정"), Devices("기기") }

@Composable
private fun Root() {
    val context = LocalContext.current
    val store = remember { ServerStore(context) }
    var paired by remember { mutableStateOf(store.isPaired) }
    var tab by remember { mutableStateOf(Tab.Status) }

    if (!paired) {
        PairScreen(store) { paired = true }
        return
    }
    // A 401 means this phone's token was revoked (or the agent was reset): go back to pairing.
    val unpair = { store.clear(); paired = false }
    val api = remember(paired) { store.api() }

    Scaffold(bottomBar = {
        NavigationBar {
            Tab.entries.forEach { t ->
                NavigationBarItem(
                    selected = tab == t, onClick = { tab = t }, label = { Text(t.label) },
                    icon = {
                        Icon(when (t) {
                            Tab.Status -> Icons.Default.Home
                            Tab.Settings -> Icons.Default.Settings
                            Tab.Devices -> Icons.Default.Person
                        }, null)
                    },
                )
            }
        }
    }) { pad ->
        val m = Modifier.padding(pad)
        when (tab) {
            Tab.Status -> StatusScreen(api, store.url.orEmpty(), unpair, m)
            Tab.Settings -> SettingsScreen(api, unpair, m)
            Tab.Devices -> DevicesScreen(api, unpair, m)
        }
    }
}
