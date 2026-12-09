package com.autodiag.pro.engine

import android.graphics.Color
import android.graphics.Paint
import android.graphics.Typeface
import android.graphics.pdf.PdfDocument
import android.text.Layout
import android.text.StaticLayout
import android.text.TextPaint
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.contentOrNull
import java.io.File
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

/** Rapport PDF généré sur le téléphone (version technique ou client). Aucune donnée inventée : tout vient de l'analyse. */
object PdfReport {
    private const val W = 595; private const val H = 842; private const val M = 40f

    private class Writer(val file: File) {
        val pdf = PdfDocument(); var page: PdfDocument.Page? = null; var y = 0f; var n = 0
        val body = TextPaint().apply { textSize = 9.5f; color = Color.BLACK; isAntiAlias = true }
        val small = TextPaint(body).apply { textSize = 7.5f; color = Color.DKGRAY }
        val h1 = TextPaint(body).apply { textSize = 16f; typeface = Typeface.DEFAULT_BOLD; color = Color.rgb(11, 20, 38) }
        val h2 = TextPaint(body).apply { textSize = 12f; typeface = Typeface.DEFAULT_BOLD; color = Color.rgb(31, 111, 235) }
        fun newPage() {
            page?.let { pdf.finishPage(it) }
            n++; page = pdf.startPage(PdfDocument.PageInfo.Builder(W, H, n).create()); y = M
            page!!.canvas.drawText("AutoDiag AI Pro — page $n", M, H - 20f, small)
        }
        fun text(s: String?, p: TextPaint = body, gap: Float = 3f) {
            val t = s?.takeIf { it.isNotBlank() } ?: "—"
            val l = StaticLayout.Builder.obtain(t, 0, t.length, p, (W - 2 * M).toInt()).setAlignment(Layout.Alignment.ALIGN_NORMAL).build()
            var start = 0
            // Coupe le paragraphe sur plusieurs pages si nécessaire.
            while (start < l.lineCount) {
                if (page == null || y + l.getLineBottom(start) - l.getLineTop(start) > H - 50) newPage()
                var end = start
                while (end < l.lineCount && y + (l.getLineBottom(end) - l.getLineTop(start)) <= H - 50) end++
                val c = page!!.canvas; c.save(); c.translate(M, y)
                c.clipRect(0f, 0f, (W - 2 * M), (l.getLineBottom(end - 1) - l.getLineTop(start)).toFloat())
                c.translate(0f, -l.getLineTop(start).toFloat()); l.draw(c); c.restore()
                y += (l.getLineBottom(end - 1) - l.getLineTop(start)) + gap
                start = end
            }
        }
        fun h2(s: String) { if (y > H - 120) newPage(); y += 6; text(s, h2, 4f) }
        fun rule() { page?.canvas?.drawLine(M, y, W - M, y, Paint().apply { color = Color.LTGRAY }); y += 4 }
        fun close() { page?.let { pdf.finishPage(it) }; file.outputStream().use { pdf.writeTo(it) }; pdf.close() }
    }

    private fun JsonObject.s(k: String) = (this[k] as? JsonPrimitive)?.contentOrNull
    private fun JsonObject.o(k: String) = this[k] as? JsonObject
    private fun JsonObject.objs(k: String) = (this[k] as? JsonArray)?.mapNotNull { it as? JsonObject }.orEmpty()
    private fun JsonObject.strs(k: String) = (this[k] as? JsonArray)?.mapNotNull { (it as? JsonPrimitive)?.contentOrNull ?: (it as? JsonObject)?.toString() }.orEmpty()

    fun build(analysis: JsonObject, version: String, out: File): File {
        val w = Writer(out); w.newPage()
        val f = analysis.o("profile")?.o("fields")
        fun v(k: String) = f?.o(k)?.s("value")
        val syn = analysis.o("agents")?.o("synthesis") ?: JsonObject(emptyMap())
        w.text("${v("make") ?: ""} ${v("model") ?: ""} — ${v("engine_code") ?: "moteur non identifié"}", w.h1, 6f)
        w.text("Rapport ${if (version == "client") "client" else "technique"} — généré le " +
            SimpleDateFormat("dd/MM/yyyy HH:mm", Locale.FRANCE).format(Date()) + " — mode ${analysis.s("mode") ?: "?"}", w.small)
        w.rule()
        w.h2("Véhicule")
        f?.forEach { (k, x) -> (x as? JsonObject)?.let { o -> o.s("value")?.let { w.text("$k : $it  [${o.s("status")}${o.s("source")?.let { s -> " — $s" } ?: ""}]") } } }
        w.text("VIN, immatriculation et identité du client ne sont ni extraits ni transmis.", w.small)
        val cards = analysis.objs("dtc_cards")

        if (version == "client") {
            w.h2("Résumé"); w.text(syn.s("client_summary"))
            w.h2("Défauts relevés")
            cards.forEach { c -> w.text("${c.s("original")} — ${c.o("knowledge")?.s("title_fr") ?: c.s("description_report") ?: ""}") }
            w.h2("Prochaines étapes")
            syn.objs("diagnostic_plan").forEach { s -> w.text("${s.s("order") ?: "•"}. ${s.s("action")}") }
            w.text("Ce document résume une analyse de données de diagnostic ; il ne constitue pas un devis ni une garantie de réparation.", w.small)
            w.close(); return out
        }

        w.h2("Codes défaut")
        if (cards.isEmpty()) w.text("Aucun DTC dans les documents importés.")
        cards.forEach { c -> w.text("${c.s("original")} (${c.s("normalized")}) — ${c.s("status")} — ECU ${c.s("ecu") ?: "?"} — «${c.s("description_report") ?: ""}»") }
        w.h2("Constats calculés (déterministes)")
        analysis.objs("findings").forEach { x -> w.text("[${x.s("severity")?.uppercase()}] ${x.s("title")} : ${x.s("interpretation")}") }
        w.h2("Causes probables par règles (sans pourcentage)")
        analysis.objs("deterministic_hypotheses").forEach { h -> w.text("• ${h.s("title")} — confiance ${h.s("confidence")}") }
        for (id in listOf("claude", "openai", "gemini")) {
            val a = analysis.o("agents")?.o(id) ?: continue
            w.h2("Analyse ${a.s("provider") ?: id} (${a.s("model") ?: ""})")
            a.s("error")?.let { w.text("Échec : $it") }
            a.objs("hypotheses").forEach { h -> w.text("• ${h.s("title")} — ${h.s("confidence")} : ${h.s("mechanism") ?: ""}") }
        }
        w.h2("Conclusion croisée" + (syn.s("judge")?.let { " (rédigée par $it)" } ?: ""))
        if (syn.s("origin") == "deterministic") w.text("Synthèse produite sans IA (règles déterministes uniquement).", w.small)
        w.text(syn.s("technical_summary"))
        syn.objs("consensus").forEach { c -> w.text("Consensus : ${c.s("hypothesis")} — ${c.strs("providers").joinToString()} (${c.s("confidence")})") }
        syn.objs("divergences").forEach { d -> w.text("Divergence : ${d.s("topic")} — test décisif : ${d.s("deciding_test")}") }
        w.h2("Plan de diagnostic")
        syn.objs("diagnostic_plan").forEach { s -> w.text("${s.s("order")}. ${s.s("action")}${s.s("condition")?.let { " — $it" } ?: ""}") }
        syn.strs("conditional_solutions").forEach { w.text("• $it") }
        w.h2("Après réparation"); syn.strs("post_repair_checks").forEach { w.text("• $it") }
        w.h2("Sources Internet consultées")
        val src = analysis.objs("research").flatMap { r -> r.objs("sources").map { it to r.s("provider") } }
        if (src.isEmpty()) w.text("Aucune source consultée.")
        src.forEach { (s, p) -> w.text("${s.s("title")} — ${s.s("url")} [${s.s("source_class")}, trouvée par $p]", w.small) }
        w.h2("Incertitudes et avertissements")
        syn.strs("uncertainties").forEach { w.text("• $it", w.small) }
        analysis.strs("warnings").forEach { w.text("Avertissement : $it", w.small) }
        w.close(); return out
    }
}
