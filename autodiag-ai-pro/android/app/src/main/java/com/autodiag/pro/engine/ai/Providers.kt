package com.autodiag.pro.engine.ai

import com.anthropic.client.AnthropicClient
import com.anthropic.client.okhttp.AnthropicOkHttpClient
import com.anthropic.errors.AnthropicServiceException
import com.anthropic.models.messages.MessageCreateParams
import com.anthropic.models.messages.OutputConfig
import com.anthropic.models.messages.StopReason
import com.anthropic.models.messages.WebSearchTool20260318
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonArray
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.jsonArray
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import kotlinx.serialization.json.longOrNull
import kotlinx.serialization.json.put
import kotlinx.serialization.json.putJsonArray
import kotlinx.serialization.json.putJsonObject
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import java.time.Duration
import java.util.concurrent.TimeUnit

/** Page web réellement consultée par un fournisseur (jamais générée). */
data class WebSource(val url: String, val title: String, val snippet: String? = null)

data class AiAnswer(
    val provider: String, val model: String, val text: String, val sources: List<WebSource>,
    val queries: List<String>, val inputTokens: Long, val outputTokens: Long, val searches: Long,
)

/** Erreur explicite d'un fournisseur : jamais remplacée par un faux résultat. */
class AiError(val provider: String, message: String) : Exception(message)

interface AiProvider {
    val id: String          // claude | openai | gemini
    val label: String
    val model: String
    /** Une requête, avec ou sans recherche web côté fournisseur. */
    suspend fun ask(system: String, user: String, webSearch: Boolean, maxSearches: Int, deep: Boolean = false): AiAnswer
    /** Vérifie la clé (liste des modèles : sans coût) et renvoie les modèles disponibles. */
    suspend fun listModels(): List<String>
    /** Meilleur modèle de remplacement parmi ceux du compte (null : pas de choix automatique). */
    fun pickBest(models: List<String>): String? = null
}

private val JSON_MT = "application/json".toMediaType()
private val json = Json { ignoreUnknownKeys = true }

private fun http(baseTimeoutMin: Long = 10) = OkHttpClient.Builder()
    .connectTimeout(20, TimeUnit.SECONDS).readTimeout(baseTimeoutMin, TimeUnit.MINUTES).callTimeout(baseTimeoutMin + 1, TimeUnit.MINUTES).build()

private fun httpError(provider: String, code: Int, body: String): AiError {
    val msg = runCatching { json.parseToJsonElement(body).jsonObject["error"]?.let { e ->
        (e as? JsonObject)?.get("message")?.jsonPrimitive?.contentOrNull ?: e.toString() } }.getOrNull() ?: body.take(300)
    val low = body.lowercase()
    val hint = when {
        "api key not valid" in low || "api_key_invalid" in low -> "clé API invalide (vérifiez qu'elle est copiée en entier, sans espace)"
        "location is not supported" in low -> "l'API n'est pas disponible depuis votre pays/région pour ce compte"
        "service_disabled" in low || "has not been used in project" in low -> "API non activée sur le projet Google de cette clé"
        "billing" in low && code in 400..429 -> "facturation requise pour ce modèle ou cet outil sur ce compte"
        else -> when (code) {
        401, 403 -> "clé API refusée ou sans droits"
        404 -> "modèle introuvable pour cette clé (vérifier le nom du modèle)"
        429 -> "quota ou limite de débit atteint (crédit API épuisé ?)"
        in 500..599 -> "service momentanément indisponible"
        else -> "erreur"
    } }
    return AiError(provider, "$provider : $hint (HTTP $code) — $msg")
}

// ------------------------------------------------------------------------------------------ Claude
/** Claude via le SDK officiel anthropic-java ; recherche web côté serveur Anthropic. */
class ClaudeProvider(private val apiKey: String, override val model: String, private val baseUrl: String? = null) : AiProvider {
    override val id = "claude"; override val label = "Claude"
    private val client: AnthropicClient by lazy {
        AnthropicOkHttpClient.builder().apiKey(apiKey).timeout(Duration.ofMinutes(10)).maxRetries(2)
            .apply { if (baseUrl != null) baseUrl(baseUrl) }.build()
    }

    override suspend fun ask(system: String, user: String, webSearch: Boolean, maxSearches: Int, deep: Boolean): AiAnswer = withContext(Dispatchers.IO) {
        val b = MessageCreateParams.builder().model(model).maxTokens(16000L).system(system).addUserMessage(user)
        if (webSearch) b.addTool(WebSearchTool20260318.builder().maxUses(maxSearches.toLong()).build())
        if (deep) b.outputConfig(OutputConfig.builder().effort(OutputConfig.Effort.HIGH).build())
        var params = b.build()
        val text = StringBuilder(); val sources = LinkedHashMap<String, WebSource>(); val queries = mutableListOf<String>()
        var inTok = 0L; var outTok = 0L; var searches = 0L
        try {
            for (turn in 0 until 6) {
                val msg = client.messages().create(params)
                inTok += msg.usage().inputTokens(); outTok += msg.usage().outputTokens()
                searches += msg.usage().serverToolUse().map { it.webSearchRequests() }.orElse(0L)
                for (block in msg.content()) {
                    block.text().ifPresent { t ->
                        text.append(t.text())
                        t.citations().ifPresent { cs -> cs.forEach { c -> c.webSearchResultLocation().ifPresent { w ->
                            sources.putIfAbsent(w.url(), WebSource(w.url(), w.title().orElse(w.url()), w.citedText()))
                        } } }
                    }
                    block.serverToolUse().ifPresent { s -> runCatching { (s._input().convert(Map::class.java) as? Map<*, *>)?.get("query")?.toString()?.let { queries += it } } }
                    block.webSearchToolResult().ifPresent { r -> r.content().resultBlocks().ifPresent { list -> list.forEach { w ->
                        sources.putIfAbsent(w.url(), WebSource(w.url(), w.title()))
                    } } }
                }
                val stop = msg.stopReason().orElse(null)
                when (stop) {
                    StopReason.PAUSE_TURN -> params = params.toBuilder().addMessage(msg).build()   // recherche longue : reprendre
                    StopReason.REFUSAL -> throw AiError(id, "Claude a refusé de répondre à cette requête")
                    else -> break
                }
            }
        } catch (e: AnthropicServiceException) {
            throw httpError(label, e.statusCode(), e.message ?: "")
        }
        AiAnswer(id, model, text.toString(), sources.values.toList(), queries, inTok, outTok, searches)
    }

    override suspend fun listModels(): List<String> = withContext(Dispatchers.IO) {
        try { client.models().list().data().map { it.id() } }
        catch (e: AnthropicServiceException) { throw httpError(label, e.statusCode(), e.message ?: "") }
    }
}

// ------------------------------------------------------------------------------------------ OpenAI
/** OpenAI (API Responses) avec l'outil web_search. */
class OpenAiProvider(private val apiKey: String, override val model: String, private val base: String = "https://api.openai.com/") : AiProvider {
    override val id = "openai"; override val label = "ChatGPT (OpenAI)"
    private val client = http()

    override suspend fun ask(system: String, user: String, webSearch: Boolean, maxSearches: Int, deep: Boolean): AiAnswer = withContext(Dispatchers.IO) {
        val body = buildJsonObject {
            put("model", model); put("instructions", system); put("input", user); put("max_output_tokens", 16000)
            if (webSearch) {
                putJsonArray("tools") { add(buildJsonObject { put("type", "web_search"); put("search_context_size", if (deep) "high" else "medium") }) }
                putJsonArray("include") { add(JsonPrimitive("web_search_call.action.sources")) }
            }
        }
        val req = Request.Builder().url(base + "v1/responses").header("Authorization", "Bearer $apiKey").post(body.toString().toRequestBody(JSON_MT)).build()
        val raw = client.newCall(req).execute().use { r -> val s = r.body.string(); if (!r.isSuccessful) throw httpError(label, r.code, s); s }
        parseResponse(raw)
    }

    fun parseResponse(raw: String): AiAnswer {
        val o = json.parseToJsonElement(raw).jsonObject
        val text = StringBuilder(); val sources = LinkedHashMap<String, WebSource>(); val queries = mutableListOf<String>(); var searches = 0L
        for (item in (o["output"] as? JsonArray).orEmpty()) {
            val it = item.jsonObject
            when (it["type"]?.jsonPrimitive?.contentOrNull) {
                "web_search_call" -> {
                    searches++
                    val action = it["action"] as? JsonObject
                    action?.get("query")?.jsonPrimitive?.contentOrNull?.let { q -> queries += q }
                    (action?.get("queries") as? JsonArray)?.forEach { q -> q.jsonPrimitive.contentOrNull?.let { queries += it } }
                    (action?.get("sources") as? JsonArray)?.forEach { s -> s.jsonObject["url"]?.jsonPrimitive?.contentOrNull?.let { u -> sources.putIfAbsent(u, WebSource(u, u)) } }
                }
                "message" -> for (c in (it["content"] as? JsonArray).orEmpty()) {
                    val co = c.jsonObject
                    if (co["type"]?.jsonPrimitive?.contentOrNull != "output_text") continue
                    text.append(co["text"]?.jsonPrimitive?.contentOrNull.orEmpty())
                    for (a in (co["annotations"] as? JsonArray).orEmpty()) {
                        val ao = a.jsonObject
                        if (ao["type"]?.jsonPrimitive?.contentOrNull != "url_citation") continue
                        val u = ao["url"]?.jsonPrimitive?.contentOrNull ?: continue
                        sources[u] = WebSource(u, ao["title"]?.jsonPrimitive?.contentOrNull ?: u)   // le titre cité remplace l'URL brute
                    }
                }
            }
        }
        if (o["status"]?.jsonPrimitive?.contentOrNull == "incomplete" && text.isEmpty()) throw AiError(id, "ChatGPT : réponse incomplète (limite de jetons atteinte)")
        val usage = o["usage"] as? JsonObject
        return AiAnswer(id, o["model"]?.jsonPrimitive?.contentOrNull ?: model, text.toString(), sources.values.toList(), queries,
            usage?.get("input_tokens")?.jsonPrimitive?.longOrNull ?: 0, usage?.get("output_tokens")?.jsonPrimitive?.longOrNull ?: 0, searches)
    }

    override suspend fun listModels(): List<String> = withContext(Dispatchers.IO) {
        val req = Request.Builder().url(base + "v1/models").header("Authorization", "Bearer $apiKey").build()
        client.newCall(req).execute().use { r ->
            val s = r.body.string(); if (!r.isSuccessful) throw httpError(label, r.code, s)
            json.parseToJsonElement(s).jsonObject["data"]!!.jsonArray.mapNotNull { it.jsonObject["id"]?.jsonPrimitive?.contentOrNull }.sorted()
        }
    }
}

// ------------------------------------------------------------------------------------------ Gemini
/** Gemini (API generateContent) avec l'ancrage Recherche Google. */
class GeminiProvider(private val apiKey: String, model: String, private val base: String = "https://generativelanguage.googleapis.com/") : AiProvider {
    override val id = "gemini"; override val label = "Gemini"
    private val client = http()
    /** « auto » (ou vide) : le meilleur modèle disponible pour cette clé est choisi via la liste des modèles. */
    @Volatile private var current: String = model.trim().ifEmpty { "auto" }
    override val model: String get() = current

    override suspend fun ask(system: String, user: String, webSearch: Boolean, maxSearches: Int, deep: Boolean): AiAnswer = withContext(Dispatchers.IO) {
        if (current == "auto") current = pickBest(listModels()) ?: throw AiError(id, "Gemini : aucun modèle de génération disponible pour cette clé")
        try { call(system, user, webSearch) } catch (e: AiError) {
            // Modèle retiré ou inconnu (ex. gemini-2.5-pro arrêté le 01/12/2026) : bascule automatique, une seule fois.
            if (e.message?.contains("HTTP 404") != true) throw e
            val best = pickBest(listModels())?.takeIf { it != current } ?: throw e
            current = best
            call(system, user, webSearch)
        }
    }

    private fun call(system: String, user: String, webSearch: Boolean): AiAnswer {
        val body = buildJsonObject {
            putJsonObject("systemInstruction") { putJsonArray("parts") { add(buildJsonObject { put("text", system) }) } }
            putJsonArray("contents") { add(buildJsonObject { put("role", "user"); putJsonArray("parts") { add(buildJsonObject { put("text", user) }) } }) }
            if (webSearch) putJsonArray("tools") { add(buildJsonObject { putJsonObject("google_search") {} }) }
            putJsonObject("generationConfig") { put("maxOutputTokens", 32768) }
        }
        val req = Request.Builder().url(base + "v1beta/models/$current:generateContent").header("x-goog-api-key", apiKey)
            .post(body.toString().toRequestBody(JSON_MT)).build()
        val raw = client.newCall(req).execute().use { r -> val s = r.body.string(); if (!r.isSuccessful) throw httpError(label, r.code, s); s }
        return parseResponse(raw)
    }

    override fun pickBest(models: List<String>): String? = bestGemini(models)

    fun parseResponse(raw: String): AiAnswer {
        val o = json.parseToJsonElement(raw).jsonObject
        val cand = (o["candidates"] as? JsonArray)?.firstOrNull()?.jsonObject
            ?: throw AiError(id, "Gemini : aucune réponse (${o["promptFeedback"] ?: "raison inconnue"})")
        val text = (cand["content"] as? JsonObject)?.get("parts")?.let { it as? JsonArray }.orEmpty()
            .joinToString("") { it.jsonObject["text"]?.jsonPrimitive?.contentOrNull.orEmpty() }
        val gm = cand["groundingMetadata"] as? JsonObject
        val sources = (gm?.get("groundingChunks") as? JsonArray).orEmpty().mapNotNull { ch ->
            val w = ch.jsonObject["web"] as? JsonObject ?: return@mapNotNull null
            val u = w["uri"]?.jsonPrimitive?.contentOrNull ?: return@mapNotNull null
            // Les liens Gemini passent par une redirection Google ; le titre indique le site d'origine.
            WebSource(u, w["title"]?.jsonPrimitive?.contentOrNull ?: w["domain"]?.jsonPrimitive?.contentOrNull ?: u)
        }.distinctBy { it.url }
        val queries = (gm?.get("webSearchQueries") as? JsonArray).orEmpty().mapNotNull { it.jsonPrimitive.contentOrNull }
        val usage = o["usageMetadata"] as? JsonObject
        if (text.isBlank()) throw AiError(id, if (cand["finishReason"]?.jsonPrimitive?.contentOrNull == "MAX_TOKENS")
            "Gemini : réponse interrompue (limite de longueur atteinte pendant le raisonnement) — réessayer en mode RAPIDE"
            else "Gemini : réponse vide (finishReason ${cand["finishReason"]})")
        return AiAnswer(id, o["modelVersion"]?.jsonPrimitive?.contentOrNull ?: model, text, sources, queries,
            usage?.get("promptTokenCount")?.jsonPrimitive?.longOrNull ?: 0, usage?.get("candidatesTokenCount")?.jsonPrimitive?.longOrNull ?: 0, queries.size.toLong())
    }

    override suspend fun listModels(): List<String> = withContext(Dispatchers.IO) {
        val req = Request.Builder().url(base + "v1beta/models?pageSize=200").header("x-goog-api-key", apiKey).build()
        client.newCall(req).execute().use { r ->
            val s = r.body.string(); if (!r.isSuccessful) throw httpError(label, r.code, s)
            (json.parseToJsonElement(s).jsonObject["models"] as? JsonArray).orEmpty().map { it.jsonObject }
                .filter { m -> (m["supportedGenerationMethods"] as? JsonArray)?.any { it.jsonPrimitive.contentOrNull == "generateContent" } ?: true }
                .mapNotNull { it["name"]?.jsonPrimitive?.contentOrNull?.removePrefix("models/") }.sorted()
        }
    }
}

/**
 * Choix du modèle Gemini : modèles texte uniquement ; version la plus récente ; stable avant préversion ;
 * puis Pro > Flash > Flash-Lite.
 */
fun bestGemini(models: List<String>): String? {
    val excluded = Regex("embed|image|tts|audio|live|vision|aqa|imagen|veo|robotics|computer|gemma|learnlm|nano|native", RegexOption.IGNORE_CASE)
    fun version(m: String) = Regex("""gemini-(\d+(?:\.\d+)?)""").find(m)?.groupValues?.get(1)?.toDoubleOrNull()
    return models.filter { it.startsWith("gemini-") && !excluded.containsMatchIn(it) && version(it) != null }
        .maxWithOrNull(compareBy<String>({ version(it)!! },
            { if ("preview" in it || "exp" in it) 0 else 1 },
            { when { "flash-lite" in it -> 1; "flash" in it -> 2; "pro" in it -> 3; else -> 0 } },
            { if ("latest" in it) 1 else 0 }, { -it.length }))
}

private fun JsonArray?.orEmpty(): List<kotlinx.serialization.json.JsonElement> = this ?: emptyList()
@Suppress("unused") private fun unusedArr() = buildJsonArray { }
