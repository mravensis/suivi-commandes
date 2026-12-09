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
import com.autodiag.pro.data.MeasureIn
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
import kotlinx.coroutines.flow.map
import java.io.File
import javax.inject.Inject

/** Message d'erreur lisible et précis ; jamais remplacé par un faux résultat. */
fun Throwable.readable(): String {
    val chain = generateSequence(this) { it.cause }.toList()
    fun has(name: String) = chain.any { it.javaClass.simpleName == name }
    return when {
        this is com.autodiag.pro.data.UserError || this is com.autodiag.pro.engine.ai.AiError -> message!!
        has("UnknownHostException") -> "Pas d'accès Internet (DNS) : vérifiez la connexion du téléphone."
        has("ConnectException") || has("SocketTimeoutException") -> "Fournisseur IA injoignable ou trop lent : vérifiez la connexion et réessayez."
        has("SSLHandshakeException") -> "Erreur HTTPS : la date/heure du téléphone est-elle correcte ? Réseau filtré ?"
        else -> message ?: javaClass.simpleName
    }
}

@HiltViewModel
class HomeViewModel @Inject constructor(private val repo: CaseRepository, settings: SettingsStore) : ViewModel() {
    val cases: StateFlow<List<CaseEntity>> = repo.observeLocalCases().stateIn(viewModelScope, SharingStarted.Eagerly, emptyList())
    val health: StateFlow<String> = settings.state.map { s ->
        val p = s.providers()
        if (p.isEmpty()) "Aucune clé API : analyse par règles uniquement (sans recherche web)" else "IA configurées : " + p.joinToString { it.label }
    }.stateIn(viewModelScope, SharingStarted.Eagerly, "")
    val error = MutableStateFlow<String?>(null)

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
    val importReport: List<String> = emptyList(),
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
                            progressMessage = w.progress.getString(AnalysisWorker.KEY_MESSAGE) ?: "En file…")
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
        _ui.update { it.copy(loading = false) }
    }

    fun upload(uris: List<Uri>, phase: String) = viewModelScope.launch {
        _ui.update { it.copy(loading = true, error = null) }
        runCatching { repo.upload(caseId, uris, ctx.contentResolver, phase) }
            .onSuccess { r -> loadLocal().join(); _ui.update { it.copy(loading = false, importReport = r) } }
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
        runCatching { repo.report(caseId, version, File(ctx.cacheDir, "reports").apply { mkdirs() }) }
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
    val error = MutableStateFlow<String?>(null)
    val test = MutableStateFlow<String?>(null)
    fun save(s: AppSettings) = store.update(s)

    /** Teste réellement chaque clé auprès de son fournisseur (liste des modèles, sans coût de génération). */
    fun testKeys() = viewModelScope.launch {
        test.value = "Test en cours…"; error.value = null
        runCatching { repo.testKeys() }.onSuccess { test.value = it.joinToString("\n") }.onFailure { test.value = null; error.value = it.readable() }
    }
}
