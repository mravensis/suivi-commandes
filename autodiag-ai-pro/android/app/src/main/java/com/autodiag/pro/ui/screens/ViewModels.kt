package com.autodiag.pro.ui.screens

import android.content.Context
import android.net.Uri
import androidx.lifecycle.SavedStateHandle
import androidx.lifecycle.ViewModel
import androidx.lifecycle.asFlow
import androidx.lifecycle.viewModelScope
import androidx.work.WorkInfo
import androidx.work.WorkManager
import com.autodiag.pro.data.CaseRepository
import com.autodiag.pro.data.local.CaseEntity
import com.autodiag.pro.data.remote.MeasureIn
import com.autodiag.pro.data.settings.AppSettings
import com.autodiag.pro.data.settings.SettingsStore
import com.autodiag.pro.work.AnalysisWorker
import dagger.hilt.android.lifecycle.HiltViewModel
import dagger.hilt.android.qualifiers.ApplicationContext
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.SharingStarted
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.stateIn
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import kotlinx.serialization.json.JsonObject
import retrofit2.HttpException
import java.io.File
import javax.inject.Inject

/** Message d'erreur lisible et précis ; jamais remplacé par un faux résultat. */
fun Throwable.readable(): String {
    val chain = generateSequence(this) { it.cause }.toList()
    fun has(name: String) = chain.any { it.javaClass.simpleName == name }
    val text = chain.joinToString(" ") { it.message.orEmpty() }
    return when {
        this is com.autodiag.pro.di.ServerNotConfigured -> message!!
        this is HttpException && code() == 401 -> "Jeton refusé par le serveur (401) : vérifiez le jeton dans Paramètres (variable API_TOKENS du serveur)."
        this is HttpException && code() == 503 -> "Le serveur n'a aucun jeton configuré (503) : définir API_TOKENS sur le serveur."
        this is HttpException && code() == 429 -> "Trop de requêtes (429) : réessayez dans une minute."
        this is HttpException -> "Serveur : HTTP ${code()} — " + (response()?.errorBody()?.string()?.take(300) ?: message())
        text.contains("CLEARTEXT", true) -> "HTTP non chiffré refusé par Android : utilisez une adresse https:// (ou l'APK debug pour un serveur local)."
        has("UnknownHostException") -> "Nom de serveur introuvable (DNS) : vérifiez l'adresse dans Paramètres, ou la connexion Internet du téléphone."
        has("ConnectException") -> "Connexion refusée : le serveur ne tourne pas, ou n'écoute pas sur le réseau (lancer uvicorn avec --host 0.0.0.0), ou pare-feu."
        has("SocketTimeoutException") -> "Délai dépassé : serveur injoignable depuis ce réseau (même Wi-Fi que le PC ? pare-feu ?)."
        has("SSLHandshakeException") || has("SSLPeerUnverifiedException") -> "Erreur HTTPS (certificat) : le serveur doit avoir un certificat valide."
        else -> message ?: javaClass.simpleName
    }
}

@HiltViewModel
class HomeViewModel @Inject constructor(private val repo: CaseRepository) : ViewModel() {
    val cases: StateFlow<List<CaseEntity>> = repo.observeLocalCases().stateIn(viewModelScope, SharingStarted.Eagerly, emptyList())
    val health = MutableStateFlow<String?>(null)
    val error = MutableStateFlow<String?>(null)

    fun checkHealth() = viewModelScope.launch {
        error.value = null
        runCatching { repo.health() }
            .onSuccess { health.value = "Connecté — recherche : " + (it["search_providers"]?.toString() ?: "[]") + " · IA : " + (it["llm_providers"]?.toString() ?: "[]") }
            .onFailure { health.value = null; error.value = it.readable() }
    }

    fun create(title: String, onCreated: (String) -> Unit) = viewModelScope.launch {
        runCatching { repo.createCase(title) }.onSuccess(onCreated).onFailure { error.value = it.readable() }
    }

    fun delete(id: String) = viewModelScope.launch {
        runCatching { repo.delete(id) }.onFailure { error.value = it.readable() }
    }
}

data class CaseUi(
    val case: JsonObject? = null,
    val analysis: JsonObject? = null,
    val documents: List<JsonObject> = emptyList(),
    val loading: Boolean = false,
    val error: String? = null,
    val offline: Boolean = false,
    val progress: Float? = null,
    val progressMessage: String = "",
)

/** État partagé d'un dossier véhicule : copie locale d'abord (consultation hors connexion), puis rafraîchissement réseau. */
@HiltViewModel
class CaseViewModel @Inject constructor(
    private val repo: CaseRepository,
    private val settings: SettingsStore,
    @ApplicationContext private val ctx: Context,
    handle: SavedStateHandle,
) : ViewModel() {
    val caseId: String = checkNotNull(handle["id"])
    private val _ui = MutableStateFlow(CaseUi())
    val ui = _ui.asStateFlow()

    init {
        load()
        viewModelScope.launch {
            WorkManager.getInstance(ctx).getWorkInfosForUniqueWorkLiveData(AnalysisWorker.uniqueName(caseId)).asFlow().collect { infos ->
                val w = infos.firstOrNull() ?: return@collect
                when (w.state) {
                    WorkInfo.State.RUNNING, WorkInfo.State.ENQUEUED -> _ui.update {
                        it.copy(progress = w.progress.getFloat(AnalysisWorker.KEY_PROGRESS, 0f),
                            progressMessage = w.progress.getString(AnalysisWorker.KEY_MESSAGE) ?: "En attente du réseau…")
                    }
                    WorkInfo.State.SUCCEEDED -> { _ui.update { it.copy(progress = null) }; loadLocal() }
                    WorkInfo.State.FAILED -> _ui.update { it.copy(progress = null, error = w.outputData.getString(AnalysisWorker.KEY_MESSAGE) ?: "Analyse échouée") }
                    else -> _ui.update { it.copy(progress = null) }
                }
            }
        }
    }

    private fun loadLocal() = viewModelScope.launch {
        _ui.update { it.copy(case = repo.localCase(caseId) ?: it.case, analysis = repo.localAnalysis(caseId) ?: it.analysis, documents = repo.localDocuments(caseId)) }
    }

    fun load() = viewModelScope.launch {
        _ui.update { it.copy(loading = true, error = null) }
        loadLocal().join()
        runCatching {
            repo.refreshCase(caseId)
            runCatching { repo.fetchAnalysis(caseId) }   // 404 = pas encore d'analyse : normal
        }.onSuccess {
            loadLocal().join(); _ui.update { it.copy(loading = false, offline = false) }
        }.onFailure { e -> _ui.update { it.copy(loading = false, offline = true, error = e.readable()) } }
    }

    fun upload(uris: List<Uri>, phase: String) = viewModelScope.launch {
        _ui.update { it.copy(loading = true, error = null) }
        runCatching { repo.upload(caseId, uris, ctx.contentResolver, phase) }
            .onSuccess { loadLocal().join(); _ui.update { it.copy(loading = false) } }
            .onFailure { e -> _ui.update { it.copy(loading = false, error = e.readable()) } }
    }

    fun uploadText(text: String, phase: String) = viewModelScope.launch {
        _ui.update { it.copy(loading = true, error = null) }
        runCatching { repo.uploadText(caseId, text, phase) }
            .onSuccess { loadLocal().join(); _ui.update { it.copy(loading = false) } }
            .onFailure { e -> _ui.update { it.copy(loading = false, error = e.readable()) } }
    }

    fun analyze(mode: String = settings.state.value.defaultMode) {
        _ui.update { it.copy(progress = 0f, progressMessage = "Mise en file…", error = null) }
        AnalysisWorker.enqueue(ctx, caseId, mode)
    }

    fun cancelAnalysis() { WorkManager.getInstance(ctx).cancelUniqueWork(AnalysisWorker.uniqueName(caseId)) }

    fun report(version: String, onFile: (File) -> Unit) = viewModelScope.launch {
        _ui.update { it.copy(loading = true, error = null) }
        runCatching { repo.downloadReport(caseId, version, File(ctx.cacheDir, "reports").apply { mkdirs() }) }
            .onSuccess { _ui.update { s -> s.copy(loading = false) }; onFile(it) }
            .onFailure { e -> _ui.update { it.copy(loading = false, error = e.readable()) } }
    }

    /** Tous les paramètres (Live Data + Freeze Frame) de tous les documents, avec leur document d'origine. */
    fun allParameters(): List<Pair<JsonObject, JsonObject>> = _ui.value.documents.flatMap { d ->
        val live = (d["live_data"] as? kotlinx.serialization.json.JsonArray).orEmpty().mapNotNull { it as? JsonObject }
        live.map { d to it }
    }
}

@HiltViewModel
class ChatViewModel @Inject constructor(private val repo: CaseRepository, handle: SavedStateHandle) : ViewModel() {
    val caseId: String = checkNotNull(handle["id"])
    val messages = repo.observeChat(caseId).stateIn(viewModelScope, SharingStarted.Eagerly, emptyList())
    val busy = MutableStateFlow(false)
    val error = MutableStateFlow<String?>(null)
    fun ask(q: String) = viewModelScope.launch {
        busy.value = true; error.value = null
        runCatching { repo.chat(caseId, q) }.onFailure { error.value = it.readable() }
        busy.value = false
    }
}

@HiltViewModel
class GuidedViewModel @Inject constructor(private val repo: CaseRepository, handle: SavedStateHandle) : ViewModel() {
    val caseId: String = checkNotNull(handle["id"])
    val state = MutableStateFlow<JsonObject?>(null)
    val error = MutableStateFlow<String?>(null)
    val busy = MutableStateFlow(false)
    fun start() = viewModelScope.launch {
        busy.value = true; error.value = null
        runCatching { repo.guidedStart(caseId) }.onSuccess { state.value = it }.onFailure { error.value = it.readable() }
        busy.value = false
    }
    fun record(sid: String, step: String, m: MeasureIn) = viewModelScope.launch {
        busy.value = true; error.value = null
        runCatching { repo.guidedMeasure(sid, step, m) }.onSuccess { state.value = it }.onFailure { error.value = it.readable() }
        busy.value = false
    }
}

@HiltViewModel
class CompareViewModel @Inject constructor(private val repo: CaseRepository, handle: SavedStateHandle) : ViewModel() {
    val caseId: String = checkNotNull(handle["id"])
    val result = MutableStateFlow<JsonObject?>(null)
    val error = MutableStateFlow<String?>(null)
    fun load() = viewModelScope.launch {
        runCatching { repo.compare(caseId) }.onSuccess { result.value = it }.onFailure { error.value = it.readable() }
    }
}

@HiltViewModel
class SettingsViewModel @Inject constructor(private val store: SettingsStore, private val repo: CaseRepository) : ViewModel() {
    val settings: StateFlow<AppSettings> = store.state
    val usage = MutableStateFlow<String?>(null)
    val error = MutableStateFlow<String?>(null)
    val test = MutableStateFlow<String?>(null)
    fun save(s: AppSettings) = store.update(s)

    /** Teste réellement l'adresse et le jeton (health ne demande pas de jeton ; usage oui). */
    fun testConnection() = viewModelScope.launch {
        test.value = "Test en cours…"; error.value = null
        runCatching { repo.health(); repo.usage() }
            .onSuccess { test.value = "✓ Connexion et jeton OK" }
            .onFailure { test.value = null; error.value = it.readable() }
    }
    fun loadUsage() = viewModelScope.launch {
        runCatching { repo.usage() }.onSuccess { usage.value = "Dépense IA ce mois : ${it["spent_usd_this_month"]} USD / budget ${it["budget_usd"]} USD" }
            .onFailure { error.value = it.readable() }
    }
}
