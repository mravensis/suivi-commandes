package com.autodiag.pro.engine

import com.autodiag.pro.engine.ai.AiAnswer
import com.autodiag.pro.engine.ai.AiError
import com.autodiag.pro.engine.ai.AiProvider
import com.autodiag.pro.engine.ai.CrossAnalysis
import com.autodiag.pro.engine.ai.GeminiProvider
import com.autodiag.pro.engine.ai.OpenAiProvider
import com.autodiag.pro.engine.ai.WebSource
import kotlinx.coroutines.runBlocking
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.jsonArray
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * Tests SANS appel réseau : les réponses des fournisseurs sont des exemples au format documenté
 * (OpenAI Responses API, Gemini generateContent). Les vrais appels n'ont pas pu être testés ici (aucune clé).
 */
class CrossAnalysisTest {
    private fun JsonObject.s(k: String) = (this[k] as JsonPrimitive).content

    @Test fun openAiResponseIsParsedWithRealSourcesOnly() {
        val raw = """{"id":"resp_1","model":"gpt-x","status":"completed","output":[
          {"type":"web_search_call","id":"ws_1","status":"completed","action":{"type":"search","query":"P0172 2ZR-FE",
             "sources":[{"type":"url","url":"https://example.org/p0172"}]}},
          {"type":"message","role":"assistant","content":[{"type":"output_text","text":"```json\n{\"hypotheses\":[]}\n```",
             "annotations":[{"type":"url_citation","url":"https://example.org/p0172","title":"P0172 guide","start_index":0,"end_index":5}]}]}],
          "usage":{"input_tokens":1200,"output_tokens":300}}"""
        val a = OpenAiProvider("k", "gpt-x").parseResponse(raw)
        assertEquals(listOf("P0172 2ZR-FE"), a.queries)
        assertEquals(1, a.sources.size); assertEquals("P0172 guide", a.sources[0].title)
        assertEquals(1200L, a.inputTokens); assertEquals(1L, a.searches)
        assertTrue(CrossAnalysis.extractJson(a.text)!!.containsKey("hypotheses"))
    }

    @Test fun geminiResponseIsParsed() {
        val raw = """{"candidates":[{"content":{"role":"model","parts":[{"text":"{\"notes\":[\"ok\"]}"}]},"finishReason":"STOP",
          "groundingMetadata":{"webSearchQueries":["toyota 2zr-fe p0172"],
            "groundingChunks":[{"web":{"uri":"https://vertexaisearch.cloud.google.com/grounding-api-redirect/abc","title":"toyota-club.net"}}]}}],
          "usageMetadata":{"promptTokenCount":900,"candidatesTokenCount":120},"modelVersion":"gemini-x"}"""
        val a = GeminiProvider("k", "gemini-x").parseResponse(raw)
        assertEquals("gemini-x", a.model); assertEquals(1, a.sources.size); assertEquals(listOf("toyota 2zr-fe p0172"), a.queries)
        assertEquals(900L, a.inputTokens)
    }

    @Test(expected = AiError::class) fun geminiWithoutCandidateIsAnErrorNotAFakeAnswer() {
        GeminiProvider("k", "g").parseResponse("""{"promptFeedback":{"blockReason":"SAFETY"}}""")
    }

    @Test fun guardRemovesInventedUrlsRefsAndUnsourcedValues() {
        val obj = CrossAnalysis.extractJson("""Voici : ```json
        {"hypotheses":[{"title":"Injecteur fuyard","supporting_refs":["p1","inventé"],"source_urls":["https://real.org/a","https://fake.org/x"],"confidence":"forte"},
                       {"title":"MAF","supporting_refs":[],"source_urls":[],"confidence":"forte"}],
         "reference_values":[{"parameter":"pression","value":"3.5 bar","source_url":"https://fake.org/y"},
                             {"parameter":"STFT","value":"±10","source_url":"https://real.org/a"}]}
        ```""")!!
        val (c, w) = CrossAnalysis.guard(obj, setOf("https://real.org/a"), setOf("p1"), "test")
        val h = c["hypotheses"]!!.jsonArray.map { it.jsonObject }
        assertEquals(listOf("p1"), h[0]["supporting_refs"]!!.jsonArray.map { it.jsonPrimitive.content })
        assertEquals(listOf("https://real.org/a"), h[0]["source_urls"]!!.jsonArray.map { it.jsonPrimitive.content })
        assertEquals("forte", h[0].s("confidence"))
        assertEquals("faible", h[1].s("confidence"))          // aucune preuve, aucune source
        assertEquals(1, c["reference_values"]!!.jsonArray.size)
        assertTrue(w.any { "fake.org/x" in it }); assertTrue(w.any { "inventé" in it })
    }

    @Test fun geminiRedirectLinksMapCitedUrlsOfTheSameSite() {
        val src = listOf(WebSource("https://vertexaisearch.cloud.google.com/grounding-api-redirect/abc", "toyota-club.net"))
        val obj = CrossAnalysis.extractJson("""{"hypotheses":[{"title":"x","supporting_refs":["p1"],"source_urls":["https://www.toyota-club.net/forum/123"],"confidence":"moderee"}]}""")!!
        val (c, _) = CrossAnalysis.guard(obj, src.map { it.url }.toSet(), setOf("p1"), "Gemini", CrossAnalysis.domainMap(src))
        assertEquals(src[0].url, c["hypotheses"]!!.jsonArray[0].jsonObject["source_urls"]!!.jsonArray[0].jsonPrimitive.content)
    }

    @Test fun extractJsonReturnsNullOnPlainText() { assertNull(CrossAnalysis.extractJson("Je ne peux pas répondre.")) }

    /** Fournisseur simulé : enregistre ce qui lui est envoyé et renvoie une réponse fixe. */
    private class Fake(override val id: String, override val label: String, val reply: (String) -> String, val src: List<WebSource>,
                       val fail: Boolean = false) : AiProvider {
        override val model = "fake"; val prompts = mutableListOf<String>()
        override suspend fun ask(system: String, user: String, webSearch: Boolean, maxSearches: Int, deep: Boolean): AiAnswer {
            prompts += user
            if (fail) throw AiError(label, "$label : clé API refusée (401)")
            return AiAnswer(id, model, reply(system), if (webSearch) src else emptyList(), listOf("q"), 10, 5, 1)
        }
        override suspend fun listModels() = listOf("fake")
    }

    private fun expert(url: String, ref: String) = """```json
        {"hypotheses":[{"title":"Purge EVAP","category":"fuel","role":"primary","mechanism":"m","supporting_refs":["$ref"],"contradicting_refs":[],
          "missing_data":[],"tests":[{"name":"Obturer la purge","method":"observer STFT","tools":[],"expected_result":"","source_urls":["$url"],"safety_critical":false}],
          "source_urls":["$url","https://invented.example/zz"],"confidence":"moderee"}],"reference_values":[],"extra_parameters_mx900":[],"notes":[]}```"""

    @Test fun crossAnalysisWithThreeFakeProviders() = runBlocking {
        val doc = Validator.validate(DesktopPdf.parse("corolla_hv_8zrfxe_freezeframe.pdf"))
        val ref = doc.allParameters().first { it.status in Validator.USABLE }.uid
        val judge = """```json {"technical_summary":"résumé","consensus":[{"hypothesis":"Purge EVAP","providers":["claude","openai"],"confidence":"moderee","note":""}],
            "divergences":[],"ranked_hypotheses":["Purge EVAP"],"diagnostic_plan":[{"order":1,"action":"Obturer la purge","condition":"","tools":[],"safety_notes":[],"source_urls":["https://a.org/1"]}],
            "conditional_solutions":[],"post_repair_checks":[],"uncertainties":[],"extra_parameters_mx900":[],"client_summary":"c"}```"""
        val reply = { u: String -> { sys: String -> if ("RÔLE : arbitre" in sys) judge else expert(u, ref) } }
        val claude = Fake("claude", "Claude", reply("https://a.org/1"), listOf(WebSource("https://a.org/1", "A")))
        val openai = Fake("openai", "ChatGPT", reply("https://b.org/2"), listOf(WebSource("https://b.org/2", "B")))
        val gemini = Fake("gemini", "Gemini", reply("x"), emptyList(), fail = true)
        val r = LocalEngine.analyze(listOf(doc), "approfondi", listOf(claude, openai, gemini), "claude")
        val agents = r["agents"]!!.jsonObject
        assertEquals("partial", r.s("ai_status"))
        assertTrue(agents["gemini"]!!.jsonObject.containsKey("error"))           // échec affiché, aucune réponse simulée
        val syn = agents["synthesis"]!!.jsonObject
        assertEquals("cross_ai", syn.s("origin")); assertEquals("Claude", syn.s("judge"))
        val urls = agents["claude"]!!.jsonObject["hypotheses"]!!.jsonArray[0].jsonObject["source_urls"]!!.jsonArray.map { it.jsonPrimitive.content }
        assertEquals(listOf("https://a.org/1"), urls)                             // URL inventée retirée
        assertEquals(2, (r["research"] as JsonArray).size)
        // Données transmises : encadrées comme non fiables, sans VIN ni immatriculation
        val sent = claude.prompts.first()
        assertTrue("<donnees_rapport>" in sent)
        assertFalse(Regex("\\b[A-HJ-NPR-Z0-9]{17}\\b").containsMatchIn(sent))
        assertTrue("P017200" in sent)
    }

    @Test fun withoutKeysTheAnalysisIsDeterministicAndSaysSo() = runBlocking {
        val doc = Validator.validate(DesktopPdf.parse("corolla_hv_8zrfxe_freezeframe.pdf"))
        val r = LocalEngine.analyze(listOf(doc), "rapide", emptyList(), "claude")
        assertEquals("unavailable", r.s("ai_status"))
        assertEquals("deterministic", r["agents"]!!.jsonObject["synthesis"]!!.jsonObject.s("origin"))
        assertTrue((r["research"] as JsonArray).isEmpty())
        val cards = r["dtc_cards"]!!.jsonArray.map { it.jsonObject }
        assertTrue(cards.any { it.s("normalized").startsWith("P0172") || it.s("original") == "P017200" })
    }

    @Test fun bestGeminiModelChoice() {
        val ms = listOf("gemini-2.5-flash-lite", "gemini-3.5-pro", "gemini-3.8-flash", "gemini-3.8-pro-preview", "gemini-3.8-flash-image", "text-embedding-004")
        assertEquals("gemini-3.8-flash", com.autodiag.pro.engine.ai.bestGemini(ms))   // stable préféré à une préversion de même version
        assertEquals("gemini-3.8-pro", com.autodiag.pro.engine.ai.bestGemini(ms + "gemini-3.8-pro"))
        assertNull(com.autodiag.pro.engine.ai.bestGemini(listOf("text-embedding-004")))
    }
}
