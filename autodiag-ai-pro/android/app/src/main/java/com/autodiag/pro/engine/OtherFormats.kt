package com.autodiag.pro.engine

import org.xmlpull.v1.XmlPullParser
import org.xmlpull.v1.XmlPullParserFactory
import java.io.ByteArrayInputStream
import java.util.zip.ZipInputStream

/** Importeurs CSV, Excel (.xlsx), texte / mesures manuelles. Aucune ligne supprimée en silence. */
object OtherFormats {
    private val NAME_COLS = setOf("name", "nom", "parameter", "paramètre", "parametre", "pid", "item", "product name", "data stream", "description")
    private val VALUE_COLS = setOf("value", "valeur", "val", "reading", "mesure")
    private val UNIT_COLS = setOf("unit", "unité", "unite", "units")
    private val TIME_COLS = setOf("time", "temps", "t", "timestamp", "time(s)", "time (s)", "sec", "s", "elapsed")
    private val MANUAL = Regex("""^\s*([^:=\t]+?)\s*[:=\t]\s*([-+]?[\d.,]+|[A-Za-zÀ-ÿ/ ]+?)\s*([^\d\s]\S*)?\s*$""")

    private fun doc(id: String, name: String, data: ByteArray, type: String, method: String) =
        ParsedDocument(documentId = id, filename = name, sha256 = AutelParser.sha256(data), docType = type, extractionMethod = method)

    private fun markDups(params: List<LiveParameter>) {
        val seen = HashMap<String, Int>()
        params.forEach { val k = it.originalName.lowercase(); seen[k] = (seen[k] ?: 0) + 1; it.occurrence = seen[k]!! }
    }

    private fun rowsToDoc(all: List<List<String>>, d: ParsedDocument, sheet: String? = null) {
        val rows = all.filter { r -> r.any { it.isNotBlank() } }
        if (rows.isEmpty()) { d.issues += ParseIssue("warning", "Fichier vide"); return }
        val header = rows[0].map { it.trim().lowercase() }
        fun col(c: Set<String>) = header.indexOfFirst { it in c }.takeIf { it >= 0 }
        var ni = col(NAME_COLS); var vi = col(VALUE_COLS); val ui = col(UNIT_COLS); val ti = col(TIME_COLS)
        if (ti != null && header.size >= 2 && ni == null) {
            // Série temporelle réelle : colonne de temps + une colonne par paramètre.
            rows[0].forEachIndexed { j, h ->
                if (j == ti) return@forEachIndexed
                val name = h.trim().ifEmpty { "col$j" }
                val series = mutableListOf<List<Double>>()
                rows.drop(1).forEachIndexed { k, r ->
                    val t = r.getOrNull(ti)?.replace(',', '.')?.trim()?.toDoubleOrNull()
                    if (t == null) { d.issues += ParseIssue("warning", "Ligne ${k + 2} non numérique (conservée)", raw = r.toString()); return@forEachIndexed }
                    Values.parse(r.getOrNull(j)).second?.let { series += listOf(t, it) }
                }
                d.timeseries[name] = series
                Regex("""\(([^)]+)\)\s*$""").find(name)?.let { d.timeseriesUnits[name] = it.groupValues[1] }
            }
            return
        }
        val start: Int
        if (ni == null || vi == null) {
            ni = 0; vi = if (header.size > 1) 1 else null
            start = if (header.none { it in NAME_COLS || it in VALUE_COLS }) 0 else 1
        } else start = 1
        rows.drop(start).forEachIndexed { i, r ->
            val k = i + start + 1
            val name = r.getOrNull(ni).orEmpty().trim()
            val value = vi?.let { r.getOrNull(it) }.orEmpty().trim()
            val unit = ui?.let { r.getOrNull(it) }.orEmpty().trim()
            val src = SourceRef(d.documentId, section = "${sheet ?: "csv"} ligne $k")
            if (name.isEmpty()) { d.issues += ParseIssue("warning", "Ligne $k sans nom", src, r.toString()); return@forEachIndexed }
            val (kind, num) = Values.parse(value)
            d.liveData += LiveParameter("${d.documentId}:ld:${d.liveData.size + 1}", d.liveData.size + 1, null, name, value, unit, kind, num, source = src)
        }
    }

    /** Lecture CSV (séparateur , ; ou tabulation détecté sur la première ligne ; guillemets gérés). */
    fun csvRows(text: String): List<List<String>> {
        val first = text.lineSequence().firstOrNull().orEmpty()
        val sep = listOf(';', '\t', ',').maxBy { c -> first.count { it == c } }
        val rows = mutableListOf<List<String>>(); var row = mutableListOf<String>(); val cell = StringBuilder(); var q = false; var i = 0
        while (i < text.length) {
            val c = text[i]
            when {
                q && c == '"' && text.getOrNull(i + 1) == '"' -> { cell.append('"'); i++ }
                c == '"' -> q = !q
                !q && c == sep -> { row += cell.toString(); cell.clear() }
                !q && (c == '\n' || c == '\r') -> { if (c == '\r' && text.getOrNull(i + 1) == '\n') i++; row += cell.toString(); cell.clear(); rows += row; row = mutableListOf() }
                else -> cell.append(c)
            }
            i++
        }
        if (cell.isNotEmpty() || row.isNotEmpty()) { row += cell.toString(); rows += row }
        return rows
    }

    fun parseCsv(data: ByteArray, id: String, name: String): ParsedDocument {
        val d = doc(id, name, data, "csv", "tabular")
        rowsToDoc(csvRows(data.toString(Charsets.UTF_8).removePrefix("\uFEFF")), d)
        markDups(d.liveData)
        return d
    }

    /** .xlsx : lecture directe du XML (chaînes partagées + feuilles), sans bibliothèque externe. */
    fun parseXlsx(data: ByteArray, id: String, name: String): ParsedDocument {
        val d = doc(id, name, data, "excel", "tabular")
        val entries = HashMap<String, ByteArray>()
        ZipInputStream(ByteArrayInputStream(data)).use { z -> generateSequence { z.nextEntry }.forEach { e -> if (!e.isDirectory) entries[e.name] = z.readBytes() } }
        val shared = mutableListOf<String>()
        entries["xl/sharedStrings.xml"]?.let { bytes ->
            val p = parser(bytes); var inSi = false; val sb = StringBuilder()
            while (p.next() != XmlPullParser.END_DOCUMENT) {
                when {
                    p.eventType == XmlPullParser.START_TAG && p.name == "si" -> { inSi = true; sb.clear() }
                    p.eventType == XmlPullParser.TEXT && inSi -> sb.append(p.text)
                    p.eventType == XmlPullParser.END_TAG && p.name == "si" -> { inSi = false; shared += sb.toString() }
                }
            }
        }
        val sheets = entries.keys.filter { it.matches(Regex("xl/worksheets/sheet\\d+\\.xml")) }.sortedBy { it.filter(Char::isDigit).toInt() }
        if (sheets.isEmpty()) d.issues += ParseIssue("error", "Classeur sans feuille lisible (seul le format .xlsx est pris en charge)")
        for (sh in sheets) {
            val rows = mutableListOf<List<String>>()
            val p = parser(entries[sh]!!)
            var row = sortedMapOf<Int, String>(); var col = 0; var type: String? = null; val v = StringBuilder(); var inV = false
            while (p.next() != XmlPullParser.END_DOCUMENT) {
                if (p.eventType == XmlPullParser.START_TAG) when (p.name) {
                    "row" -> row = sortedMapOf()
                    "c" -> { col = colIndex(p.getAttributeValue(null, "r").orEmpty()); type = p.getAttributeValue(null, "t"); v.clear() }
                    "v", "t" -> inV = true
                } else if (p.eventType == XmlPullParser.TEXT && inV) v.append(p.text)
                else if (p.eventType == XmlPullParser.END_TAG) when (p.name) {
                    "v", "t" -> inV = false
                    "c" -> row[col] = if (type == "s") shared.getOrElse(v.toString().trim().toIntOrNull() ?: -1) { "" } else v.toString()
                    "row" -> rows += if (row.isEmpty()) emptyList() else (0..row.lastKey()).map { row[it].orEmpty() }
                }
            }
            rowsToDoc(rows, d, "feuille ${sh.filter(Char::isDigit)}")
        }
        markDups(d.liveData)
        return d
    }

    private fun colIndex(ref: String): Int = ref.takeWhile { it.isLetter() }.fold(0) { acc, c -> acc * 26 + (c.uppercaseChar() - 'A' + 1) } - 1

    private fun parser(bytes: ByteArray): XmlPullParser =
        XmlPullParserFactory.newInstance().newPullParser().apply { setInput(ByteArrayInputStream(bytes), "UTF-8") }

    /** Mesures saisies ou texte OCR : « nom : valeur unité » par ligne ; le reste est conservé en anomalie. */
    fun parseText(text: String, id: String, name: String, type: String = "text", method: String = "manual"): ParsedDocument {
        val d = doc(id, name, text.toByteArray(), type, method)
        d.rawText = text
        text.lines().forEachIndexed { i, line ->
            if (line.isBlank()) return@forEachIndexed
            val src = SourceRef(id, section = "ligne ${i + 1}")
            val m = MANUAL.matchEntire(line)
            if (m == null) { d.issues += ParseIssue("info", "Ligne de texte libre conservée (non structurée)", src, line); return@forEachIndexed }
            val (kind, num) = Values.parse(m.groupValues[2])
            d.liveData += LiveParameter("$id:m:${d.liveData.size + 1}", d.liveData.size + 1, null, m.groupValues[1].trim(), m.groupValues[2].trim(),
                m.groupValues[3].trim(), kind, num, source = src)
        }
        markDups(d.liveData)
        return d
    }
}
