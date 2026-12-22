package com.jooojub.picoassistant.data

import org.json.JSONArray
import org.json.JSONObject
import java.net.URI
import java.net.URLDecoder

data class Stats(val cpu: Int, val mem: Int, val disk: Int, val temp: Int?, val fan: Int?, val uptime: Long) {
    companion object {
        fun parse(j: JSONObject) = Stats(
            j.getInt("cpu"), j.getInt("mem"), j.getInt("disk"),
            if (j.isNull("temp")) null else j.getInt("temp"),
            if (j.isNull("fan")) null else j.getInt("fan"),
            j.getLong("uptime"),
        )
    }
}

data class AlertItem(val key: String, val message: String)

data class AlertState(val active: List<AlertItem>, val watchers: Map<String, String>) {
    companion object {
        fun parse(j: JSONObject): AlertState {
            val act = j.getJSONArray("active")
            val w = j.optJSONObject("watchers")
            return AlertState(
                (0 until act.length()).map { act.getJSONObject(it).let { a -> AlertItem(a.getString("key"), a.getString("message")) } },
                w?.keys()?.asSequence()?.associateWith { w.getString(it) } ?: emptyMap(),
            )
        }
    }
}

/** Mirrors the agent's GET/PATCH /settings. */
data class PicoSettings(
    val alertCpu: Int, val alertMem: Int, val alertDisk: Int, val alertTemp: Int,
    val alertSustain: Int, val rotateSeconds: Int,
    val defaultMode: String, val defaultTheme: String,
    val eyesStyle: String, val alertAction: String,
    val watchDocker: List<String>, val watchSystemd: List<String>,
) {
    fun toJson() = JSONObject()
        .put("alert_cpu", alertCpu).put("alert_mem", alertMem).put("alert_disk", alertDisk)
        .put("alert_temp", alertTemp).put("alert_sustain", alertSustain)
        .put("rotate_seconds", rotateSeconds)
        .put("default_mode", defaultMode).put("default_theme", defaultTheme)
        .put("eyes_style", eyesStyle).put("alert_action", alertAction)
        .put("watch_docker", JSONArray(watchDocker)).put("watch_systemd", JSONArray(watchSystemd))

    companion object {
        private fun list(a: JSONArray) = (0 until a.length()).map { a.getString(it) }
        fun parse(j: JSONObject) = PicoSettings(
            j.getInt("alert_cpu"), j.getInt("alert_mem"), j.getInt("alert_disk"), j.getInt("alert_temp"),
            j.getInt("alert_sustain"), j.getInt("rotate_seconds"),
            j.getString("default_mode"), j.getString("default_theme"),
            j.optString("eyes_style", ""), j.optString("alert_action", "monitor"),
            list(j.getJSONArray("watch_docker")), list(j.getJSONArray("watch_systemd")),
        )
    }
}

/** The agent's GET /net: which link carries the Pico, and how its WiFi is doing. */
data class NetState(
    val link: String?, val wifiState: String?, val wifiError: String?, val wifiConnected: Boolean, val serverHost: String?,
) {
    companion object {
        private fun str(j: JSONObject, k: String) = if (j.isNull(k)) null else j.getString(k)
        fun parse(j: JSONObject) = NetState(
            str(j, "active_link"), str(j, "wifi_state"), str(j, "wifi_error"),
            j.optBoolean("wifi_connected"), str(j, "server_host"),
        )
    }
}

data class WifiNetwork(val ssid: String, val rssi: Int, val secured: Boolean) {
    companion object {
        fun parseList(j: JSONObject): List<WifiNetwork> {
            val a = j.getJSONArray("networks")
            return (0 until a.length()).map {
                a.getJSONObject(it).let { n -> WifiNetwork(n.getString("ssid"), n.getInt("rssi"), n.getBoolean("secured")) }
            }
        }
    }
}

data class Device(val id: String, val name: String, val lastSeen: Long) {
    companion object {
        fun parseList(j: JSONObject): List<Device> {
            val a = j.getJSONArray("devices")
            return (0 until a.length()).map {
                a.getJSONObject(it).let { d -> Device(d.getString("id"), d.getString("name"), d.getLong("last_seen")) }
            }
        }
    }
}

/** What the pairing QR carries: `picoassistant://pair?u=<server url>&c=<one-time code>`. */
data class PairLink(val serverUrl: String, val code: String) {
    companion object {
        fun parse(text: String): PairLink? {
            val uri = try { URI(text.trim()) } catch (e: Exception) { return null }
            if (uri.scheme != "picoassistant" || uri.host != "pair") return null
            val q = uri.rawQuery ?: return null
            val params = q.split("&").mapNotNull {
                val i = it.indexOf('=')
                if (i < 0) null else it.substring(0, i) to URLDecoder.decode(it.substring(i + 1), "UTF-8")
            }.toMap()
            val url = normalizeUrl(params["u"] ?: return null) ?: return null
            val code = params["c"]?.takeIf { it.isNotBlank() } ?: return null
            return PairLink(url, code)
        }

        /** Accepts only http(s) URLs; drops a trailing slash. */
        fun normalizeUrl(raw: String): String? {
            val s = raw.trim().trimEnd('/')
            if (!(s.startsWith("https://") || s.startsWith("http://"))) return null
            return try { URI(s).takeIf { it.host != null }?.let { s } } catch (e: Exception) { null }
        }
    }
}
