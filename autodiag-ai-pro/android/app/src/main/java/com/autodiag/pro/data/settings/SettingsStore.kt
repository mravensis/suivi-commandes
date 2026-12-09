package com.autodiag.pro.data.settings

import android.content.Context
import android.content.SharedPreferences
import androidx.security.crypto.EncryptedSharedPreferences
import androidx.security.crypto.MasterKey
import com.autodiag.pro.BuildConfig
import dagger.hilt.android.qualifiers.ApplicationContext
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import javax.inject.Inject
import javax.inject.Singleton

/** Paramètres de l'appareil. Le jeton d'accès au backend est chiffré (Android Keystore).
 *  Aucune clé de fournisseur IA n'est jamais stockée dans l'application. */
data class AppSettings(
    val backendUrl: String,
    val token: String,
    val theme: String,          // system | dark | light
    val language: String,       // fr | en | ar
    val defaultMode: String,    // rapide | approfondi | expertise_max
)

@Singleton
class SettingsStore @Inject constructor(@ApplicationContext private val ctx: Context) {
    private val prefs: SharedPreferences = EncryptedSharedPreferences.create(
        ctx, "autodiag_secure",
        MasterKey.Builder(ctx).setKeyScheme(MasterKey.KeyScheme.AES256_GCM).build(),
        EncryptedSharedPreferences.PrefKeyEncryptionScheme.AES256_SIV,
        EncryptedSharedPreferences.PrefValueEncryptionScheme.AES256_GCM,
    )
    private val _state = MutableStateFlow(read())
    val state: StateFlow<AppSettings> = _state

    private fun read() = AppSettings(
        backendUrl = prefs.getString("backend_url", BuildConfig.DEFAULT_BACKEND_URL)!!,
        token = prefs.getString("token", "")!!,
        theme = prefs.getString("theme", "dark")!!,
        language = prefs.getString("language", "fr")!!,
        defaultMode = prefs.getString("mode", "approfondi")!!,
    )

    fun update(s: AppSettings) {
        val url = normalizeUrl(s.backendUrl)
        prefs.edit().putString("backend_url", url).putString("token", s.token.trim())
            .putString("theme", s.theme).putString("language", s.language).putString("mode", s.defaultMode).apply()
        // Langue d'interface aussi en préférences simples (lue avant l'injection, dans attachBaseContext).
        ctx.getSharedPreferences(UI_PREFS, Context.MODE_PRIVATE).edit().putString("lang", s.language).apply()
        _state.value = read()
    }

    companion object {
        /** « 192.168.1.20:8000 » → « http://192.168.1.20:8000/ » ; « mon-serveur.fr » → « https://mon-serveur.fr/ ». */
        fun normalizeUrl(raw: String): String {
            var u = raw.trim()
            if (u.isEmpty()) return ""
            if (!u.startsWith("http://", true) && !u.startsWith("https://", true)) {
                val host = u.substringBefore('/').substringBefore(':')
                val local = host == "localhost" || Regex("""^\d{1,3}(\.\d{1,3}){3}$""").matches(host)
                u = (if (local) "http://" else "https://") + u
            }
            return if (u.endsWith("/")) u else "$u/"
        }
        const val UI_PREFS = "ui_prefs"
        fun uiLanguage(ctx: Context): String = ctx.getSharedPreferences(UI_PREFS, Context.MODE_PRIVATE).getString("lang", "fr") ?: "fr"
    }
}
