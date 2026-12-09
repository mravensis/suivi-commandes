package com.autodiag.pro.data

import android.content.ContentResolver
import android.content.Context
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.Color
import android.graphics.pdf.PdfRenderer
import android.net.Uri
import android.os.ParcelFileDescriptor
import android.provider.OpenableColumns
import com.autodiag.pro.data.local.CaseDao
import com.autodiag.pro.data.local.CaseEntity
import com.autodiag.pro.data.local.ChatEntity
import com.autodiag.pro.data.local.DocumentEntity
import com.autodiag.pro.data.settings.SettingsStore
import com.autodiag.pro.engine.AutelParser
import com.autodiag.pro.engine.Comparison
import com.autodiag.pro.engine.Guided
import com.autodiag.pro.engine.LocalEngine
import com.autodiag.pro.engine.OtherFormats
import com.autodiag.pro.engine.ParseIssue
import com.autodiag.pro.engine.ParsedDocument
import com.autodiag.pro.engine.PdfReport
import com.autodiag.pro.engine.PdfText
import com.autodiag.pro.engine.Profile
import com.autodiag.pro.engine.Validator
import com.autodiag.pro.engine.ai.CrossAnalysis
import com.autodiag.pro.engine.jv
import com.autodiag.pro.ocr.OcrHelper
import dagger.hilt.android.qualifiers.ApplicationContext
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.withContext
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.contentOrNull
import java.io.File
import java.util.UUID
import javax.inject.Inject
import javax.inject.Singleton

/** Mesure saisie en mode guidé. */
data class MeasureIn(val value: Double? = null, val unit: String = "", val observation: String = "",
                     val reference: Map<String, Any?>? = null, val technician_verdict: String? = null)

class UserError(msg: String) : Exception(msg)

/**
 * Dossiers 100 % sur le téléphone (Room) : import, analyse, assistant, mode guidé, avant/après, rapport PDF.
 * Les seuls appels réseau sont ceux vers les IA dont l'utilisateur a saisi la clé.
 * En cas d'erreur, l'erreur est affichée — jamais de faux résultat.
 */
@Singleton
class CaseRepository @Inject constructor(
    @ApplicationContext private val ctx: Context,
    private val dao: CaseDao,
    private val json: Json,
    private val settings: SettingsStore,
) {
    private val guided = HashMap<String, Pair<String, Guided.Session>>()   // sessionId -> (caseId, session)

    fun observeLocalCases(): Flow<List<CaseEntity>> = dao.observeAll()
    fun observeChat(caseId: String): Flow<List<ChatEntity>> = dao.chat(caseId)

    suspend fun createCase(title: String): String {
        val id = UUID.randomUUID().toString().replace("-", "").take(16)
        dao.upsert(CaseEntity(id, title, null, caseJson(id, title, emptyList(), null), null, System.currentTimeMillis()))
        return id
    }

    suspend fun localCase(id: String): JsonObject? = dao.get(id)?.caseJson?.let { json.parseToJsonElement(it) as JsonObject }
    suspend fun localAnalysis(id: String): JsonObject? = dao.get(id)?.analysisJson?.let { json.parseToJsonElement(it) as JsonObject }
    suspend fun localDocuments(id: String): List<JsonObject> = dao.docs(id).map { json.parseToJsonElement(it.json) as JsonObject }
    private suspend fun parsedDocs(id: String): List<ParsedDocument> = dao.docs(id).map { json.decodeFromString(ParsedDocument.serializer(), it.json) }

    private fun caseJson(id: String, title: String, docs: List<ParsedDocument>, mode: String?): String = jv(mapOf(
        "id" to id, "title" to title, "analysis_mode" to mode,
        "vehicle_profile" to if (docs.isEmpty()) null else Profile.build(docs),
        "documents" to docs.map { d -> mapOf("id" to d.documentId, "filename" to d.filename, "doc_type" to d.docType, "phase" to d.phase,
            "live_data" to d.liveData.size, "freeze_frames" to d.freezeFrames.size, "dtcs" to d.dtcs.size, "issues" to d.issues.size) },
    )).toString()

    /** Importe des fichiers : PDF Autel (texte natif, sinon OCR), images (OCR), CSV, Excel .xlsx, texte. */
    suspend fun upload(caseId: String, uris: List<Uri>, resolver: ContentResolver, phase: String): List<String> = withContext(Dispatchers.IO) {
        val c = dao.get(caseId) ?: throw UserError("Dossier introuvable")
        val existing = parsedDocs(caseId).toMutableList()
        val report = mutableListOf<String>()
        for (uri in uris) {
            val name = displayName(resolver, uri)
            val bytes = resolver.openInputStream(uri)?.use { it.readBytes() } ?: throw UserError("$name : lecture impossible")
            if (bytes.size > 50 * 1024 * 1024) throw UserError("$name : fichier trop volumineux (50 Mo max)")
            val sha = AutelParser.sha256(bytes)
            if (existing.any { it.sha256 == sha }) { report += "$name : déjà importé (ignoré)"; continue }
            val doc = importBytes(bytes, name, UUID.randomUUID().toString().replace("-", "").take(16), sha)
            doc.phase = phase
            for (o in existing) {
                val (ok, why) = Profile.sameVehicle(o, doc)
                if (!ok) throw UserError("$name concerne un autre véhicule ($why) : créez un dossier séparé. Les données de véhicules différents ne sont jamais mélangées.")
            }
            dao.upsertDoc(DocumentEntity(caseId, doc.documentId, json.encodeToString(ParsedDocument.serializer(), doc)))
            existing += doc
            report += "$name : ${doc.liveData.size} Live Data, ${doc.freezeFrames.size} Freeze Frame, ${doc.dtcs.size} DTC" +
                (if (doc.issues.isNotEmpty()) ", ${doc.issues.size} remarque(s)" else "")
        }
        val label = Profile.build(existing).let { (it["visual"] as? JsonObject)?.get("query")?.let { q -> (q as? JsonPrimitive)?.contentOrNull } }
        dao.upsert(c.copy(vehicleLabel = label, caseJson = caseJson(caseId, c.title, existing, localCase(caseId)?.get("analysis_mode")?.let { (it as? JsonPrimitive)?.contentOrNull }),
            updatedAt = System.currentTimeMillis()))
        report
    }

    suspend fun uploadText(caseId: String, text: String, phase: String) = withContext(Dispatchers.IO) {
        val c = dao.get(caseId) ?: throw UserError("Dossier introuvable")
        val existing = parsedDocs(caseId)
        val doc = Validator.validate(OtherFormats.parseText(text, UUID.randomUUID().toString().replace("-", "").take(16), "mesures_manuelles.txt"))
        doc.phase = phase
        dao.upsertDoc(DocumentEntity(caseId, doc.documentId, json.encodeToString(ParsedDocument.serializer(), doc)))
        dao.upsert(c.copy(caseJson = caseJson(caseId, c.title, existing + doc, null), updatedAt = System.currentTimeMillis()))
    }

    private suspend fun importBytes(bytes: ByteArray, name: String, id: String, sha: String): ParsedDocument {
        val n = name.lowercase()
        val doc = when {
            bytes.size > 5 && String(bytes, 0, 5) == "%PDF-" -> {
                PdfText.init(ctx)
                val d = AutelParser.parse(PdfText.pages(bytes), id, name, sha)
                if (d.extractionMethod == "ocr_required") {
                    OtherFormats.parseText(ocrPdf(bytes), id, name, "pdf_ocr", "ocr").also {
                        it.issues += ParseIssue("warning", "PDF sans texte : lu par OCR — vérifier chaque valeur avant interprétation")
                    }
                } else d.also {
                    if (it.docType == "autel_unknown" && it.liveData.isEmpty() && it.dtcs.isEmpty())
                        it.issues += ParseIssue("warning", "PDF non reconnu comme rapport Autel exploitable")
                }
            }
            n.endsWith(".xlsx") || n.endsWith(".xlsm") -> OtherFormats.parseXlsx(bytes, id, name)
            n.endsWith(".xls") -> throw UserError("$name : format .xls ancien non pris en charge — enregistrez-le en .xlsx ou .csv")
            n.endsWith(".csv") || n.endsWith(".tsv") -> OtherFormats.parseCsv(bytes, id, name)
            isImage(bytes, n) -> {
                val bmp = BitmapFactory.decodeByteArray(bytes, 0, bytes.size) ?: throw UserError("$name : image illisible")
                OtherFormats.parseText(OcrHelper.read(bmp), id, name, "image", "ocr").also {
                    it.issues += ParseIssue("warning", "Image lue par OCR — vérifier chaque valeur avant interprétation")
                }
            }
            else -> OtherFormats.parseText(bytes.toString(Charsets.UTF_8), id, name)
        }
        return Validator.validate(doc)
    }

    private fun isImage(b: ByteArray, n: String) = (b.size > 3 && b[0] == 0x89.toByte() && b[1] == 'P'.code.toByte()) ||
        (b.size > 3 && b[0] == 0xFF.toByte() && b[1] == 0xD8.toByte()) || listOf(".png", ".jpg", ".jpeg", ".webp", ".bmp").any { n.endsWith(it) }

    private suspend fun ocrPdf(bytes: ByteArray): String {
        val f = File(ctx.cacheDir, "ocr_${System.nanoTime()}.pdf").apply { writeBytes(bytes) }
        try {
            ParcelFileDescriptor.open(f, ParcelFileDescriptor.MODE_READ_ONLY).use { fd ->
                PdfRenderer(fd).use { r ->
                    val sb = StringBuilder()
                    for (i in 0 until minOf(r.pageCount, 40)) r.openPage(i).use { p ->
                        val bmp = Bitmap.createBitmap(p.width * 2, p.height * 2, Bitmap.Config.ARGB_8888).apply { eraseColor(Color.WHITE) }
                        p.render(bmp, null, null, PdfRenderer.Page.RENDER_MODE_FOR_DISPLAY)
                        sb.append(OcrHelper.read(bmp)).append('\n'); bmp.recycle()
                    }
                    return sb.toString()
                }
            }
        } finally { f.delete() }
    }

    /** Analyse complète (appelée par AnalysisWorker). */
    suspend fun analyze(caseId: String, mode: String, progress: (Float, String) -> Unit) {
        val c = dao.get(caseId) ?: throw UserError("Dossier introuvable")
        val all = parsedDocs(caseId)
        if (all.isEmpty()) throw UserError("Aucun document importé")
        val docs = all.filter { it.phase == "before" }.ifEmpty { all }
        val s = settings.state.value
        val result = LocalEngine.analyze(docs, mode, s.providers(), s.judge, progress)
        dao.upsert(c.copy(analysisJson = result.toString(), caseJson = caseJson(caseId, c.title, all, mode), updatedAt = System.currentTimeMillis()))
    }

    suspend fun chat(caseId: String, question: String): JsonObject {
        val s = settings.state.value
        val providers = s.providers()
        if (providers.isEmpty()) throw UserError("Aucune clé API : ajoutez une clé Claude, OpenAI ou Gemini dans Paramètres.")
        val p = providers.firstOrNull { it.id == s.judge } ?: providers.first()
        val docs = parsedDocs(caseId).ifEmpty { throw UserError("Aucun document importé") }
        val a = localAnalysis(caseId)
        val findings = docs.flatMap { com.autodiag.pro.engine.Findings.analyse(it) }
        var ctxText = CrossAnalysis.context(docs, Profile.build(docs), findings)
        (a?.get("agents") as? JsonObject)?.get("synthesis")?.let { ctxText += "\n\nCONCLUSION CROISÉE ACTUELLE :\n$it" }
        val hist = dao.chatOnce(caseId).map { m -> m.role to ((json.parseToJsonElement(m.json) as JsonObject).let { (it["text"] ?: it["answer"])?.let { x -> (x as? JsonPrimitive)?.contentOrNull } }.orEmpty()) }
        dao.addChat(ChatEntity(caseId = caseId, role = "user", json = jv(mapOf("text" to question)).toString(), at = System.currentTimeMillis()))
        val r = CrossAnalysis.ask(p, question, ctxText, hist)
        dao.addChat(ChatEntity(caseId = caseId, role = "assistant", json = r.toString(), at = System.currentTimeMillis()))
        return r
    }

    /** Mode guidé : tests des hypothèses par règles + tests proposés par les IA (après garde-fous). */
    suspend fun guidedStart(caseId: String): JsonObject {
        val a = localAnalysis(caseId) ?: throw UserError("Lancez d'abord une analyse")
        fun JsonObject.s(k: String) = (this[k] as? JsonPrimitive)?.contentOrNull
        fun JsonObject.arr(k: String) = (this[k] as? JsonArray).orEmpty()
        val hyps = mutableListOf<Triple<String, String, List<Triple<String, List<String>, Boolean>>>>()
        a.arr("deterministic_hypotheses").mapNotNull { it as? JsonObject }.forEach { h ->
            hyps += Triple(h.s("id")!!, h.s("title")!!, h.arr("discriminating_tests").mapNotNull { (it as? JsonPrimitive)?.contentOrNull }.map { Triple(it, emptyList(), false) })
        }
        val agents = a["agents"] as? JsonObject
        for (id in listOf("claude", "openai", "gemini")) {
            val ag = agents?.get(id) as? JsonObject ?: continue
            ag.arr("hypotheses").mapNotNull { it as? JsonObject }.forEachIndexed { i, h ->
                val tests = h.arr("tests").mapNotNull { it as? JsonObject }.map { t ->
                    Triple("${t.s("name") ?: ""} : ${t.s("method") ?: ""}".trim(' ', ':'), t.arr("tools").mapNotNull { (it as? JsonPrimitive)?.contentOrNull },
                        t.s("safety_critical") == "true")
                }
                if (tests.isNotEmpty()) hyps += Triple("$id:$i", "${h.s("title")} (${ag.s("provider")})", tests)
            }
        }
        if (hyps.all { it.third.isEmpty() }) throw UserError("Aucun test disponible : relancez l'analyse avec au moins une clé API, ou importez des données plus complètes.")
        val s = Guided.start(hyps)
        guided[s.id] = caseId to s
        return Guided.toJson(s)
    }

    fun guidedMeasure(sid: String, step: String, m: MeasureIn): JsonObject {
        val (_, s) = guided[sid] ?: throw UserError("Session guidée expirée : redémarrez le mode guidé")
        Guided.record(s, step, m.value, m.unit, m.observation, m.reference, m.technician_verdict)
        return Guided.toJson(s)
    }

    suspend fun compare(caseId: String): JsonObject {
        val docs = parsedDocs(caseId)
        val before = docs.filter { it.phase == "before" }; val after = docs.filter { it.phase == "after" }
        if (before.isEmpty() || after.isEmpty()) throw UserError("Il faut des documents « avant » et « après » réparation")
        return try { Comparison.compare(before, after) } catch (e: IllegalArgumentException) { throw UserError(e.message ?: "Comparaison refusée") }
    }

    suspend fun report(caseId: String, version: String, dir: File): File = withContext(Dispatchers.IO) {
        val a = localAnalysis(caseId) ?: throw UserError("Lancez d'abord une analyse")
        PdfReport.build(a, version, File(dir, "autodiag_${caseId}_$version.pdf"))
    }

    suspend fun delete(caseId: String) { dao.delete(caseId); dao.deleteDocs(caseId); dao.deleteChat(caseId); guided.entries.removeIf { it.value.first == caseId } }

    /** Teste chaque clé saisie (liste des modèles) et vérifie que le modèle choisi existe. */
    suspend fun testKeys(): List<String> {
        val s = settings.state.value
        val ps = s.providers()
        if (ps.isEmpty()) return listOf("Aucune clé saisie.")
        return ps.map { p ->
            runCatching { p.listModels() }.fold({ models ->
                val ok = models.isEmpty() || models.any { it == p.model || it.endsWith("/${p.model}") }
                val best = if (ok) null else p.pickBest(models)
                when {
                    ok -> "✓ ${p.label} : clé acceptée, modèle « ${p.model} » disponible"
                    best != null -> {
                        val cur = settings.state.value
                        if (p.id == "gemini") settings.update(cur.copy(geminiModel = best))
                        "✓ ${p.label} : clé acceptée. Modèle « ${p.model} » indisponible → « $best » choisi automatiquement"
                    }
                    else -> "⚠ ${p.label} : clé acceptée mais modèle « ${p.model} » absent. Disponibles : ${models.take(10).joinToString()}"
                }
            }, { "✗ ${p.label} : ${it.message}" })
        }
    }

    private fun displayName(r: ContentResolver, uri: Uri): String =
        r.query(uri, arrayOf(OpenableColumns.DISPLAY_NAME), null, null, null)?.use {
            if (it.moveToFirst()) it.getString(0) else null
        } ?: uri.lastPathSegment ?: "document"
}
