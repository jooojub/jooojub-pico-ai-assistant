package com.jooojub.picoassistant.data

import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import org.json.JSONObject
import java.util.concurrent.TimeUnit

class ApiException(val code: Int, message: String) : Exception(message) {
    val unauthorized get() = code == 401
}

/** Talks to the agent only; the Pico itself is never contacted. */
class PicoApi(baseUrl: String, private val token: String?) {
    private val base = baseUrl.trimEnd('/')

    private suspend fun call(method: String, path: String, body: JSONObject? = null, http: OkHttpClient = client): JSONObject =
        withContext(Dispatchers.IO) {
            val req = Request.Builder().url(base + path)
                .method(method, body?.toString()?.toRequestBody(JSON) ?: if (method == "GET") null else "".toRequestBody(JSON))
                .apply { token?.let { header("X-API-Key", it) } }
                .build()
            http.newCall(req).execute().use { r ->
                val text = r.body.string()
                if (!r.isSuccessful) {
                    val detail = try { JSONObject(text).opt("detail")?.toString() } catch (e: Exception) { null }
                    throw ApiException(r.code, detail ?: "HTTP ${r.code}")
                }
                if (text.isBlank()) JSONObject() else JSONObject(text)
            }
        }

    suspend fun redeem(code: String, name: String): String =
        call("POST", "/pair/redeem", JSONObject().put("code", code).put("name", name)).getString("token")

    suspend fun stats() = Stats.parse(call("GET", "/stats"))
    suspend fun alerts() = AlertState.parse(call("GET", "/alerts"))
    suspend fun health(): Boolean = call("GET", "/health").optBoolean("pico_connected")
    suspend fun settings() = PicoSettings.parse(call("GET", "/settings"))
    suspend fun saveSettings(s: PicoSettings) = PicoSettings.parse(call("PATCH", "/settings", s.toJson()))
    /** Changes only the eye style; the agent applies it right away. */
    suspend fun setEyes(style: String) { call("PATCH", "/settings", JSONObject().put("eyes_style", style)) }
    suspend fun mode(m: String) { call("POST", "/mode", JSONObject().put("mode", m)) }
    suspend fun theme(t: String) { call("POST", "/theme", JSONObject().put("theme", t)) }
    suspend fun page(p: Int) { call("POST", "/page", JSONObject().put("page", p)) }
    suspend fun devices() = Device.parseList(call("GET", "/devices"))
    suspend fun revoke(id: String) { call("DELETE", "/devices/$id") }
    suspend fun startPairing(): Boolean = call("POST", "/pair/start", JSONObject()).optBoolean("shown_on_pico")

    suspend fun net() = NetState.parse(call("GET", "/net"))
    suspend fun scanWifi() = WifiNetwork.parseList(call("POST", "/wifi/scan", http = slowClient))

    /** PNG of the Pico display. */
    suspend fun screen(): ByteArray = withContext(Dispatchers.IO) {
        val req = Request.Builder().url("$base/screen").apply { token?.let { header("X-API-Key", it) } }.build()
        slowClient.newCall(req).execute().use { r ->
            if (!r.isSuccessful) {
                val detail = try { JSONObject(r.body.string()).opt("detail")?.toString() } catch (e: Exception) { null }
                throw ApiException(r.code, detail ?: "HTTP ${r.code}")
            }
            r.body.bytes()
        }
    }

    /** The password is passed straight through to the Pico; the agent does not keep it. */
    suspend fun wifi(ssid: String, password: String, host: String) {
        call("POST", "/wifi", JSONObject().put("ssid", ssid).put("password", password).put("host", host))
    }

    private companion object {
        val JSON = "application/json".toMediaType()
        val client: OkHttpClient = OkHttpClient.Builder()
            .connectTimeout(5, TimeUnit.SECONDS).readTimeout(10, TimeUnit.SECONDS).build()
        /** The agent waits up to 20 s for the Pico to scan. */
        val slowClient: OkHttpClient = client.newBuilder().readTimeout(30, TimeUnit.SECONDS).build()
    }
}
