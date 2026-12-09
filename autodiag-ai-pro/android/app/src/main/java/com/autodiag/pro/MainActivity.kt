package com.autodiag.pro

import android.content.Context
import android.content.res.Configuration
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.compose.runtime.getValue
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.autodiag.pro.data.settings.SettingsStore
import com.autodiag.pro.ui.nav.AppNav
import com.autodiag.pro.ui.theme.AutoDiagTheme
import dagger.hilt.android.AndroidEntryPoint
import java.util.Locale
import javax.inject.Inject

@AndroidEntryPoint
class MainActivity : ComponentActivity() {
    @Inject lateinit var settings: SettingsStore

    override fun attachBaseContext(base: Context) {
        // Français par défaut ; anglais et arabe (RTL automatique via supportsRtl + locale).
        val locale = Locale.forLanguageTag(SettingsStore.uiLanguage(base))
        Locale.setDefault(locale)
        val cfg = Configuration(base.resources.configuration).apply { setLocale(locale); setLayoutDirection(locale) }
        super.attachBaseContext(base.createConfigurationContext(cfg))
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        setContent {
            val s by settings.state.collectAsStateWithLifecycle()
            AutoDiagTheme(mode = s.theme) {
                AppNav(onLanguageChanged = { recreate() })
            }
        }
    }
}
