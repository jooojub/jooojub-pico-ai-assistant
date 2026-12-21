package com.jooojub.picoassistant.data

import android.content.Context
import android.content.SharedPreferences
import androidx.security.crypto.EncryptedSharedPreferences
import androidx.security.crypto.MasterKey

/** The paired agent's address and this phone's token, in Keystore-backed encrypted prefs. */
class ServerStore(context: Context) {
    private val prefs = createEncryptedPrefs(context, "pico_server")

    val url: String? get() = prefs.getString(KEY_URL, null)
    val token: String? get() = prefs.getString(KEY_TOKEN, null)
    val isPaired: Boolean get() = !url.isNullOrBlank() && !token.isNullOrBlank()

    fun save(url: String, token: String) {
        prefs.edit().putString(KEY_URL, url).putString(KEY_TOKEN, token).apply()
    }

    fun clear() = prefs.edit().clear().apply()

    fun api() = PicoApi(url.orEmpty(), token)

    private companion object {
        const val KEY_URL = "url"
        const val KEY_TOKEN = "token"
    }
}

/** Self-healing: a restored prefs file without its Keystore key would otherwise crash every launch. */
private fun createEncryptedPrefs(context: Context, fileName: String): SharedPreferences {
    val masterKey = MasterKey.Builder(context).setKeyScheme(MasterKey.KeyScheme.AES256_GCM).build()
    fun build() = EncryptedSharedPreferences.create(
        context, fileName, masterKey,
        EncryptedSharedPreferences.PrefKeyEncryptionScheme.AES256_SIV,
        EncryptedSharedPreferences.PrefValueEncryptionScheme.AES256_GCM,
    )
    return try { build() } catch (e: Exception) {
        context.deleteSharedPreferences(fileName)
        build()
    }
}
