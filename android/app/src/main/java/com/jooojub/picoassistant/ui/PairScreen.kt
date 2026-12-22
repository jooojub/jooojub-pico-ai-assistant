package com.jooojub.picoassistant.ui

import android.os.Build
import androidx.compose.foundation.layout.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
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
            error = "페어링 QR이 아니에요"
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
                    "코드가 만료됐거나 이미 사용됐어요. QR을 다시 만들어 주세요." else describe(e)
            } finally { busy = false }
        }
    }

    ScenePage(if (error != null) Mood.Worried else Mood.Calm, 380.dp, header = {
        Column(Modifier.statusBarsPadding().padding(24.dp)) {
            Text("반가워요!\n서버와 연결해 볼까요?", style = MaterialTheme.typography.headlineMedium)
        }
        Mascot(if (error != null) Mood.Worried else Mood.Calm, Modifier.align(Alignment.BottomCenter).padding(bottom = 12.dp).size(190.dp))
    }) {
        Text("서버에서 `python pico_setup.py pair`를 실행한 뒤 나오는 QR을 스캔하세요.")
        PrimaryButton(if (busy) "연결하는 중…" else "QR 스캔", enabled = !busy) {
            val opts = GmsBarcodeScannerOptions.Builder().setBarcodeFormats(Barcode.FORMAT_QR_CODE).build()
            GmsBarcodeScanning.getClient(context, opts).startScan()
                .addOnSuccessListener { it.rawValue?.let(::pair) }
                .addOnFailureListener { error = "스캔을 시작할 수 없어요" }
        }
        error?.let { PicoCard(color = Pal.ClayPale, padding = 16.dp) { Text(it) } }
        SectionTitle("QR을 쓸 수 없다면")
        PicoField(manual, { manual = it }, "페어링 링크 붙여넣기")
        SoftButton("링크로 연결", Modifier.fillMaxWidth(), !busy && manual.isNotBlank()) { pair(manual) }
    }
}
