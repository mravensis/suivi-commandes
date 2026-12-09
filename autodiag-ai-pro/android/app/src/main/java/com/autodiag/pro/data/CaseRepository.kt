package com.autodiag.pro.data

import android.content.ContentResolver
import android.net.Uri
import android.provider.OpenableColumns
import com.autodiag.pro.data.local.CaseDao
import com.autodiag.pro.data.local.CaseEntity
import com.autodiag.pro.data.local.ChatEntity
import com.autodiag.pro.data.local.DocumentEntity
import com.autodiag.pro.data.remote.AnalyzeIn
import com.autodiag.pro.data.remote.CaseIn
import com.autodiag.pro.data.remote.ChatIn
import com.autodiag.pro.data.remote.JobStatus
import com.autodiag.pro.data.remote.MeasureIn
import com.autodiag.pro.di.ApiProvider
import com.autodiag.pro.ui.arr
import com.autodiag.pro.ui.obj
import com.autodiag.pro.ui.str
import kotlinx.coroutines.flow.Flow
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonObject
import okhttp3.MediaType.Companion.toMediaTypeOrNull
import okhttp3.MultipartBody
import okhttp3.RequestBody.Companion.toRequestBody
import java.io.File
import javax.inject.Inject
import javax.inject.Singleton

/** Source unique des dossiers : réseau d'abord, copie locale Room pour le hors connexion.
 *  En cas d'erreur réseau, l'erreur est propagée — jamais de faux résultat. */
@Singleton
class CaseRepository @Inject constructor(
    private val api: ApiProvider,
    private val dao: CaseDao,
    private val json: Json,
) {
    fun observeLocalCases(): Flow<List<CaseEntity>> = dao.observeAll()
    fun observeChat(caseId: String): Flow<List<ChatEntity>> = dao.chat(caseId)

    suspend fun health(): JsonObject = api.api().health()

    suspend fun createCase(title: String): String {
        val r = api.api().createCase(CaseIn(title))
        val id = r.str("id")!!
        dao.upsert(CaseEntity(id, title, null, null, null, System.currentTimeMillis()))
        return id
    }

    suspend fun refreshCase(id: String): JsonObject {
        val c = api.api().getCase(id)
        val prev = dao.get(id)
        val label = c.obj("vehicle_profile")?.obj("visual")?.str("query")
        dao.upsert(CaseEntity(id, c.str("title") ?: "", label, c.toString(), prev?.analysisJson, System.currentTimeMillis()))
        c.arr("documents")?.forEach { d ->
            val docId = (d as JsonObject).str("id")!!
            if (dao.docs(id).none { it.docId == docId }) {
                dao.upsertDoc(DocumentEntity(id, docId, api.api().document(id, docId).toString()))
            }
        }
        return c
    }

    suspend fun localCase(id: String): JsonObject? = dao.get(id)?.caseJson?.let { json.parseToJsonElement(it) as JsonObject }
    suspend fun localAnalysis(id: String): JsonObject? = dao.get(id)?.analysisJson?.let { json.parseToJsonElement(it) as JsonObject }
    suspend fun localDocuments(id: String): List<JsonObject> = dao.docs(id).map { json.parseToJsonElement(it.json) as JsonObject }

    suspend fun upload(caseId: String, uris: List<Uri>, resolver: ContentResolver, phase: String): JsonObject {
        val parts = uris.map { uri ->
            val name = displayName(resolver, uri)
            val bytes = resolver.openInputStream(uri)!!.use { it.readBytes() }
            MultipartBody.Part.createFormData("files", name, bytes.toRequestBody(resolver.getType(uri)?.toMediaTypeOrNull()))
        }
        val r = api.api().upload(caseId, parts, phase.toRequestBody("text/plain".toMediaTypeOrNull()))
        refreshCase(caseId)
        return r
    }

    suspend fun uploadText(caseId: String, text: String, phase: String): JsonObject {
        val part = MultipartBody.Part.createFormData("files", "mesures_manuelles.txt", text.toRequestBody("text/plain".toMediaTypeOrNull()))
        val r = api.api().upload(caseId, listOf(part), phase.toRequestBody("text/plain".toMediaTypeOrNull()))
        refreshCase(caseId)
        return r
    }

    suspend fun startAnalysis(caseId: String, mode: String): String = api.api().analyze(caseId, AnalyzeIn(mode)).job_id
    suspend fun job(jobId: String): JobStatus = api.api().job(jobId)

    suspend fun fetchAnalysis(caseId: String): JsonObject {
        val a = api.api().analysis(caseId)
        dao.get(caseId)?.let { dao.upsert(it.copy(analysisJson = a.toString(), updatedAt = System.currentTimeMillis())) }
        return a
    }

    suspend fun chat(caseId: String, question: String): JsonObject {
        dao.addChat(ChatEntity(caseId = caseId, role = "user", json = json.encodeToString(JsonObject.serializer(),
            JsonObject(mapOf("text" to kotlinx.serialization.json.JsonPrimitive(question)))), at = System.currentTimeMillis()))
        val r = api.api().chat(caseId, ChatIn(question))
        dao.addChat(ChatEntity(caseId = caseId, role = "assistant", json = r.toString(), at = System.currentTimeMillis()))
        return r
    }

    suspend fun guidedStart(caseId: String) = api.api().guidedStart(caseId)
    suspend fun guidedMeasure(sid: String, step: String, m: MeasureIn) = api.api().guidedMeasure(sid, step, m)
    suspend fun compare(caseId: String) = api.api().compare(caseId)
    suspend fun usage() = api.api().usage()

    suspend fun downloadReport(caseId: String, version: String, dir: File): File {
        val f = File(dir, "autodiag_${caseId}_$version.pdf")
        api.api().report(caseId, version).byteStream().use { input -> f.outputStream().use { input.copyTo(it) } }
        return f
    }

    suspend fun delete(caseId: String) {
        api.api().deleteCase(caseId)
        dao.delete(caseId); dao.deleteDocs(caseId); dao.deleteChat(caseId)
    }

    private fun displayName(r: ContentResolver, uri: Uri): String =
        r.query(uri, arrayOf(OpenableColumns.DISPLAY_NAME), null, null, null)?.use {
            if (it.moveToFirst()) it.getString(0) else null
        } ?: uri.lastPathSegment ?: "document"
}
