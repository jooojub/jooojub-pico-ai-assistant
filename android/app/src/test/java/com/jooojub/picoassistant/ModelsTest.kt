package com.jooojub.picoassistant

import com.jooojub.picoassistant.data.*
import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Test

class ModelsTest {
    @Test fun parsesPairLinkFromTheAgent() {
        val l = PairLink.parse("picoassistant://pair?u=https%3A%2F%2Fpico.example.com&c=8PAA6VHTQJ")!!
        assertEquals("https://pico.example.com", l.serverUrl)
        assertEquals("8PAA6VHTQJ", l.code)
    }

    @Test fun rejectsForeignOrBrokenLinks() {
        assertNull(PairLink.parse("https://evil.example/pair?u=x&c=y"))
        assertNull(PairLink.parse("picoassistant://pair?u=ftp%3A%2F%2Fx&c=ABC"))
        assertNull(PairLink.parse("picoassistant://pair?u=https%3A%2F%2Fa.b"))       // no code
        assertNull(PairLink.parse("picoassistant://other?u=https%3A%2F%2Fa.b&c=ABC"))
        assertNull(PairLink.parse("not a uri at all"))
    }

    @Test fun normalizesUrls() {
        assertEquals("http://192.168.0.5:8000", PairLink.normalizeUrl(" http://192.168.0.5:8000/ "))
        assertNull(PairLink.normalizeUrl("pico.local"))
        assertNull(PairLink.normalizeUrl("https://"))
    }

    @Test fun parsesStatsWithMissingSensors() {
        val s = Stats.parse(JSONObject("""{"cpu":12,"mem":40,"disk":70,"temp":null,"fan":null,"uptime":99}"""))
        assertNull(s.temp); assertNull(s.fan); assertEquals(99L, s.uptime)
    }

    @Test fun settingsRoundTrip() {
        val json = JSONObject("""{"alert_cpu":90,"alert_mem":80,"alert_disk":95,"alert_temp":75,"alert_sustain":3,
            "rotate_seconds":10,"default_mode":"eyes","default_theme":"","eyes_style":"oval","alert_action":"face","watch_docker":["plex"],"watch_systemd":[]}""")
        val s = PicoSettings.parse(json)
        assertEquals(listOf("plex"), s.watchDocker)
        assertEquals("oval", s.eyesStyle); assertEquals("face", s.alertAction)
        val back = PicoSettings.parse(s.toJson())
        assertEquals(s, back)
    }

    @Test fun parsesLinkStateAndScan() {
        val n = NetState.parse(JSONObject("""{"active_link":"usb","wifi_state":"connecting","wifi_error":"bad_password","wifi_connected":false,"server_host":null}"""))
        assertEquals("usb", n.link); assertEquals("bad_password", n.wifiError); assertNull(n.serverHost)
        assertNull(NetState.parse(JSONObject("""{"active_link":null}""")).link)
        val w = WifiNetwork.parseList(JSONObject("""{"networks":[{"ssid":"my home","rssi":-50,"secured":true}]}"""))
        assertEquals(WifiNetwork("my home", -50, true), w.single())
    }

    @Test fun parsesAlertsAndDevices() {
        val a = AlertState.parse(JSONObject("""{"active":[{"key":"temp","message":"TEMP 81C"}],"watchers":{"docker":"ok"}}"""))
        assertEquals("TEMP 81C", a.active.single().message)
        assertEquals("ok", a.watchers["docker"])
        val d = Device.parseList(JSONObject("""{"devices":[{"id":"ab12","name":"Pixel","created":1,"last_seen":5}]}"""))
        assertEquals("Pixel", d.single().name)
    }
}
