package com.autodiag.pro.engine

import com.autodiag.pro.engine.ai.AiError
import com.autodiag.pro.engine.ai.ClaudeProvider
import kotlinx.coroutines.runBlocking
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import java.net.InetAddress
import java.net.ServerSocket
import kotlin.concurrent.thread

/** Chemin complet du SDK anthropic-java contre un serveur LOCAL qui renvoie des réponses au format documenté
 *  de l'API Messages (pas d'appel réel à Anthropic : aucune clé disponible dans cet environnement). */
class ClaudeProviderTest {
    private lateinit var server: ServerSocket
    private val bodies = java.util.Collections.synchronizedList(mutableListOf<String>())
    private val heads = java.util.Collections.synchronizedList(mutableListOf<String>())
    private val responses = java.util.concurrent.ConcurrentLinkedDeque<Pair<Int, String>>()

    /** Mini serveur HTTP/1.1 (une requête par connexion). */
    @Before fun start() {
        server = ServerSocket(0, 50, InetAddress.getLoopbackAddress())
        thread(isDaemon = true) {
            while (!server.isClosed) {
                val sock = runCatching { server.accept() }.getOrNull() ?: break
                sock.use { so ->
                    val inp = so.getInputStream().buffered()
                    var len = 0; val h = StringBuilder()
                    while (true) {
                        val line = StringBuilder(); while (true) { val c = inp.read(); if (c < 0 || c == '\n'.code) break; if (c != '\r'.code) line.append(c.toChar()) }
                        if (line.isEmpty()) break
                        h.append(line).append('\n')
                        if (line.startsWith("content-length:", true)) len = line.toString().substringAfter(':').trim().toInt()
                    }
                    heads += h.toString()
                    bodies += String(ByteArray(len).also { var o = 0; while (o < len) o += inp.read(it, o, len - o) })
                    val (code, body) = responses.pollFirst() ?: (500 to "{}")
                    val b = body.toByteArray()
                    so.getOutputStream().apply {
                        write("HTTP/1.1 $code X\r\nContent-Type: application/json\r\nContent-Length: ${b.size}\r\nConnection: close\r\n\r\n".toByteArray()); write(b); flush()
                    }
                }
            }
        }
    }
    @After fun stop() = server.close()
    private fun url() = "http://127.0.0.1:${server.localPort}"

    private fun msg(content: String, stop: String) = """{"id":"msg_1","type":"message","role":"assistant","model":"claude-opus-5-5",
        "content":[$content],"stop_reason":"$stop","stop_sequence":null,
        "usage":{"input_tokens":100,"output_tokens":50,"server_tool_use":{"web_search_requests":1}}}"""

    @Test fun webSearchCitationsAndPauseTurnAreHandled() = runBlocking {
        val search = """{"type":"server_tool_use","id":"srvtoolu_1","name":"web_search","input":{"query":"2ZR-FE P0172"}},
           {"type":"web_search_tool_result","tool_use_id":"srvtoolu_1","content":[{"type":"web_search_result","url":"https://example.org/a","title":"Page A","encrypted_content":"x","page_age":null}]}"""
        responses.addLast(200 to msg(search, "pause_turn"))
        responses.addLast(200 to msg("""{"type":"text","text":"```json\n{\"notes\":[]}\n```","citations":[{"type":"web_search_result_location","url":"https://example.org/a","title":"Page A","cited_text":"extrait","encrypted_index":"i"}]}""", "end_turn"))
        val a = ClaudeProvider("test-key", "claude-opus-5-5", url()).ask("sys", "user", webSearch = true, maxSearches = 3, deep = true)
        assertEquals(listOf("2ZR-FE P0172"), a.queries)
        assertEquals(listOf("https://example.org/a"), a.sources.map { it.url })
        assertEquals(200L, a.inputTokens); assertEquals(2L, a.searches)
        assertTrue("\"web_search_20260318\"" in bodies[0] && "\"max_uses\":3" in bodies[0])
        assertTrue("\"effort\":\"high\"" in bodies[0])
        assertTrue(bodies[1].contains("srvtoolu_1"))      // la reprise renvoie le tour interrompu
    }

    @Test fun invalidKeyGivesAClearErrorNotAFakeAnswer() = runBlocking {
        repeat(3) { responses.addLast(401 to """{"type":"error","error":{"type":"authentication_error","message":"invalid x-api-key"}}""") }
        val e = runCatching { ClaudeProvider("bad", "claude-opus-5-5", url()).ask("s", "u", false, 0) }.exceptionOrNull()
        assertTrue(e is AiError && "clé API refusée" in e.message!!)
    }

    @Test fun openAiRequestUsesResponsesApiWithWebSearch() = runBlocking {
        responses.addLast(200 to """{"model":"m","status":"completed","output":[{"type":"message","content":[{"type":"output_text","text":"{}","annotations":[]}]}],"usage":{"input_tokens":1,"output_tokens":1}}""")
        com.autodiag.pro.engine.ai.OpenAiProvider("sk-test", "m", url() + "/").ask("sys", "user", true, 3)
        assertTrue(heads[0].startsWith("POST /v1/responses") && "Authorization: Bearer sk-test" in heads[0])
        assertTrue("\"web_search\"" in bodies[0] && "\"instructions\":\"sys\"" in bodies[0])
    }

    @Test fun geminiRequestUsesGoogleSearchGrounding() = runBlocking {
        responses.addLast(200 to """{"candidates":[{"content":{"parts":[{"text":"{}"}]}}]}""")
        com.autodiag.pro.engine.ai.GeminiProvider("AIza-test", "g", url() + "/").ask("sys", "user", true, 3)
        assertTrue(heads[0].startsWith("POST /v1beta/models/g:generateContent") && "x-goog-api-key: AIza-test" in heads[0])
        assertTrue("\"google_search\"" in bodies[0])
    }

    @Test fun geminiRetiredModelSwitchesToBestAvailable() = runBlocking {
        responses.addLast(404 to """{"error":{"code":404,"message":"models/gemini-2.5-pro is not found","status":"NOT_FOUND"}}""")
        responses.addLast(200 to """{"models":[
            {"name":"models/gemini-3.8-flash","supportedGenerationMethods":["generateContent"]},
            {"name":"models/gemini-3.5-pro","supportedGenerationMethods":["generateContent"]},
            {"name":"models/text-embedding-004","supportedGenerationMethods":["embedContent"]}]}""")
        responses.addLast(200 to """{"candidates":[{"content":{"parts":[{"text":"{}"}]}}]}""")
        val p = com.autodiag.pro.engine.ai.GeminiProvider("AIza-test", "gemini-2.5-pro", url() + "/")
        p.ask("sys", "user", true, 3)
        assertEquals("gemini-3.8-flash", p.model)
        assertTrue(heads[2].startsWith("POST /v1beta/models/gemini-3.8-flash:generateContent"))
    }

    @Test fun geminiInvalidKeyMessageIsExplicit() = runBlocking {
        responses.addLast(400 to """{"error":{"code":400,"message":"API key not valid. Please pass a valid API key.","status":"INVALID_ARGUMENT"}}""")
        val e = runCatching { com.autodiag.pro.engine.ai.GeminiProvider("x", "gemini-3.8-flash", url() + "/").ask("s", "u", false, 0) }.exceptionOrNull()
        assertTrue(e!!.message!!.contains("clé API invalide"))
    }
}
