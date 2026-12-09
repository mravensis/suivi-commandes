package com.autodiag.pro.di

import com.autodiag.pro.data.remote.ApiService
import com.autodiag.pro.data.settings.SettingsStore
import dagger.Module
import dagger.Provides
import dagger.hilt.InstallIn
import dagger.hilt.components.SingletonComponent
import kotlinx.serialization.json.Json
import okhttp3.HttpUrl.Companion.toHttpUrl
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import retrofit2.Retrofit
import retrofit2.converter.kotlinx.serialization.asConverterFactory
import java.util.concurrent.TimeUnit
import javax.inject.Singleton

/** Fournit un ApiService qui suit l'URL et le jeton courants des paramètres. */
class ApiProvider(private val settings: SettingsStore, private val client: OkHttpClient, private val json: Json) {
    @Volatile private var cached: Pair<String, ApiService>? = null
    fun api(): ApiService {
        val url = settings.state.value.backendUrl
        cached?.let { if (it.first == url) return it.second }
        val svc = Retrofit.Builder().baseUrl(url.toHttpUrl()).client(client)
            .addConverterFactory(json.asConverterFactory("application/json".toMediaType()))
            .build().create(ApiService::class.java)
        cached = url to svc
        return svc
    }
}

@Module
@InstallIn(SingletonComponent::class)
object NetworkModule {
    @Provides @Singleton
    fun json(): Json = Json { ignoreUnknownKeys = true; explicitNulls = false; encodeDefaults = true }

    @Provides @Singleton
    fun okHttp(settings: SettingsStore): OkHttpClient = OkHttpClient.Builder()
        .connectTimeout(20, TimeUnit.SECONDS)
        .readTimeout(120, TimeUnit.SECONDS)
        .addInterceptor { chain ->
            val token = settings.state.value.token
            chain.proceed(chain.request().newBuilder().apply {
                if (token.isNotBlank()) header("Authorization", "Bearer $token")
            }.build())
        }.build()

    @Provides @Singleton
    fun apiProvider(settings: SettingsStore, client: OkHttpClient, json: Json) = ApiProvider(settings, client, json)
}
