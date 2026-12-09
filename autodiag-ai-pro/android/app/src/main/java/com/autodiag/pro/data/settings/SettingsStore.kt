package com.autodiag.pro.data.settings

import android.content.Context
import android.content.SharedPreferences
import androidx.security.crypto.EncryptedSharedPreferences
import androidx.security.crypto.MasterKey
import com.autodiag.pro.engine.ai.AiProvider
import com.autodiag.pro.engine.ai.ClaudeProvider
import com.autodiag.pro.engine.ai.GeminiProvider
import com.autodiag.pro.engine.ai.OpenAiProvider
import dagger.hilt.android.qualifiers.ApplicationContext
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import javax.inject.Inject
import javax.inject.Singleton

/**
 * Paramètres de l'appareil. Les clés API (Claude, OpenAI, Gemini) sont saisies par l'utilisateur et
 * stockées CHIFFRÉES (Android Keystore, AES-256-GCM). Aucune clé n'est jamais incluse dans l'APK.
 */
data class AppSettings(
    val claudeKey: String = "",
    val openaiKey: String = "",
    val geminiKey: String = "",
    val claudeModel: String = DEFAULT_CLAUDE,
    val openaiModel: String = DEFAULT_OPENAI,
    val geminiModel: String = DEFAULT_GEMINI,
    val judge: String = "claude",           // IA qui rédige la conclusion croisée
    val theme: String = "dark",              // system | dark | light
    val language: String = "fr",             // fr | en | ar
    val defaultMode: String = "approfondi",  // rapide | approfondi | expertise_max
) {
    companion object {
        const val DEFAULT_CLAUDE = "claude-opus-5-5"
        const val DEFAULT_OPENAI = "gpt-5"
        const val DEFAULT_GEMINI = "auto"   // meilleur modèle disponible pour la clé
    }
    fun providers(): List<AiProvider> = buildList {
        if (claudeKey.isNotBlank()) add(ClaudeProvider(claudeKey.trim(), claudeModel.trim().ifEmpty { DEFAULT_CLAUDE }))
        if (openaiKey.isNotBlank()) add(OpenAiProvider(openaiKey.trim(), openaiModel.trim().ifEmpty { DEFAULT_OPENAI }))
        if (geminiKey.isNotBlank()) add(GeminiProvider(geminiKey.trim(), geminiModel.trim().ifEmpty { DEFAULT_GEMINI }))
    }
}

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

    private fun s(k: String, d: String) = prefs.getString(k, d) ?: d
    private fun read() = AppSettings(
        claudeKey = s("key_claude", ""), openaiKey = s("key_openai", ""), geminiKey = s("key_gemini", ""),
        claudeModel = s("model_claude", AppSettings.DEFAULT_CLAUDE), openaiModel = s("model_openai", AppSettings.DEFAULT_OPENAI),
        // gemini-2.5-* arrêtés par Google le 01/12/2026 : passage automatique en « auto ».
        geminiModel = s("model_gemini", AppSettings.DEFAULT_GEMINI).let { if (it.startsWith("gemini-2.5-pro") || it.startsWith("gemini-2.5-flash") && "lite" !in it || it.isBlank()) "auto" else it }, judge = s("judge", "claude"),
        theme = s("theme", "dark"), language = s("language", "fr"), defaultMode = s("mode", "approfondi"),
    )

    fun update(n: AppSettings) {
        prefs.edit()
            .putString("key_claude", n.claudeKey.trim()).putString("key_openai", n.openaiKey.trim()).putString("key_gemini", n.geminiKey.trim())
            .putString("model_claude", n.claudeModel.trim()).putString("model_openai", n.openaiModel.trim()).putString("model_gemini", n.geminiModel.trim())
            .putString("judge", n.judge).putString("theme", n.theme).putString("language", n.language).putString("mode", n.defaultMode)
            .remove("backend_url").remove("token")   // anciens réglages serveur
            .apply()
        // Langue d'interface aussi en préférences simples (lue avant l'injection, dans attachBaseContext).
        ctx.getSharedPreferences(UI_PREFS, Context.MODE_PRIVATE).edit().putString("lang", n.language).apply()
        _state.value = read()
    }

    companion object {
        const val UI_PREFS = "ui_prefs"
        fun uiLanguage(ctx: Context): String = ctx.getSharedPreferences(UI_PREFS, Context.MODE_PRIVATE).getString("lang", "fr") ?: "fr"
    }
}
