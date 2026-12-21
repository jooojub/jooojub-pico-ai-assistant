package com.jooojub.picoassistant.ui

import android.os.Build
import androidx.compose.foundation.layout.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import com.google.mlkit.vision.barcode.common.Barcode
import com.google.mlkit.vision.codescanner.GmsBarcodeScannerOptions
import com.google.mlkit.vision.codescanner.GmsBarcodeScanning
import com.jooojub.picoassistant.data.PairLink
import com.jooojub.picoassistant.data.PicoApi
import com.jooojub.picoassistant.data.ServerStore
import kotlinx.coroutines.launch

@Composable
fun PairScreen(store: ServerStore, onPaired: () -> Unit) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    var busy by remember { mutableStateOf(false) }
    var error by remember { mutableStateOf<String?>(null) }
    var manual by remember { mutableStateOf("") }

    fun pair(text: String) {
        val link = PairLink.parse(text)
        if (link == null) {
            error = "페어링 QR이 아닙니다"
            return
        }
        busy = true; error = null
        scope.launch {
            try {
                val token = PicoApi(link.serverUrl, null).redeem(link.code, Build.MODEL)
                store.save(link.serverUrl, token)
                onPaired()
            } catch (e: Exception) {
                error = if (e is com.jooojub.picoassistant.data.ApiException && e.code == 403)
                    "코드가 만료되었거나 이미 사용되었습니다. QR을 다시 만들어 주세요" else describe(e)
            } finally { busy = false }
        }
    }

    Column(Modifier.fillMaxSize().padding(24.dp).statusBarsPadding(), verticalArrangement = Arrangement.spacedBy(16.dp)) {
        Text("Pico Assistant", style = MaterialTheme.typography.headlineMedium)
        Text("서버에서 `python pico_setup.py pair`를 실행하거나, Pico 화면의 QR을 스캔해 연결합니다.")
        Button(enabled = !busy, modifier = Modifier.fillMaxWidth(), onClick = {
            val opts = GmsBarcodeScannerOptions.Builder().setBarcodeFormats(Barcode.FORMAT_QR_CODE).build()
            GmsBarcodeScanning.getClient(context, opts).startScan()
                .addOnSuccessListener { it.rawValue?.let(::pair) }
                .addOnFailureListener { error = "스캔을 시작할 수 없습니다" }
        }) { Text("QR 스캔") }

        HorizontalDivider()
        Text("QR을 쓸 수 없을 때: 페어링 링크를 붙여넣기", style = MaterialTheme.typography.labelLarge)
        OutlinedTextField(manual, { manual = it }, Modifier.fillMaxWidth(), singleLine = true,
            label = { Text("picoassistant://pair?...") })
        OutlinedButton(enabled = !busy && manual.isNotBlank(), onClick = { pair(manual) }) { Text("연결") }

        if (busy) CircularProgressIndicator()
        error?.let { Text(it, color = MaterialTheme.colorScheme.error) }
    }
}
