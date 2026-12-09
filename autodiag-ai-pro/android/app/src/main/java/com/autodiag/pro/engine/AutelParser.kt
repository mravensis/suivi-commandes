package com.autodiag.pro.engine

import java.security.MessageDigest

/**
 * Parseur positionnel des rapports PDF Autel MaxiCheck (validé sur MX900 V6.70).
 * Portage du parseur serveur : colonnes déduites de l'en-tête « NO. / Name / Value / Unit »,
 * lignes regroupées par proximité verticale (noms multi-lignes), en-têtes/pieds retirés,
 * aucune donnée supprimée en silence (toute anomalie produit un ParseIssue).
 */
object AutelParser {
    private val FOOTER = Regex("""^(Page \d+|MaxiCheck .*|MaxiSys .*|www\.autel\.com)$""")
    private val HEADER_KEY = Regex("""^(Shop Name|Tel|Email|Address|Report ID|Test Time|Technician):\s*(.*)$""")
    private val FIELD = Regex("""^(Odometer Reading|VIN|License Plate|Path|Sub Model|Name|Tel|Scanner|Serial Number|Version):\s*(.*)$""")
    private val FREEZE_TITLE = Regex("""^Freeze frame\s*\(\s*([A-Za-z0-9]+)\s*(?:-+\s*(.*?))?\s*\)?\s*$""", RegexOption.IGNORE_CASE)
    private val PERIOD = Regex("""^(\d{2}/\d{4})-(\d{2}/\d{4})""")
    private val YEAR = Regex("""^(19|20)\d{2}$""")
    private val ENGINE_CODE = Regex("""^\d?[A-Z]{1,3}\d?[A-Z]{0,2}-?[A-Z]{1,4}\d?$""")
    private val MODEL_CODE = Regex("""^[A-Z]{2,4}\d{2,3}[A-Z]?$""")
    private val TABLE_HEADER = setOf("NO.", "Name", "Product name", "Value", "Unit")
    private val KNOWN_MAKES = setOf("Toyota", "Lexus", "Nissan", "Honda", "Mazda", "Mitsubishi", "Subaru", "Suzuki", "Hyundai", "Kia",
        "Ford", "Chevrolet", "GM", "Renault", "Peugeot", "Citroen", "Dacia", "Volkswagen", "VW", "Audi", "Skoda", "Seat", "BMW",
        "Mercedes-Benz", "Benz", "Opel", "Fiat", "Volvo", "Land Rover", "Jeep", "Isuzu")
    private val REGIONS = setOf("Europe/Others", "USA", "Japan", "General", "China", "Asia", "Middle East")

    private class Columns(val nameX: Double, val valueX: Double, val unitX: Double, val noX: Double?) {
        fun classify(x0: Double): String {
            val tol = 4.0
            return when {
                noX != null && x0 < nameX - tol -> "no"
                x0 < valueX - tol -> "name"
                x0 < unitX - tol -> "value"
                else -> "unit"
            }
        }
    }

    private class Section(val title: String, val kind: String, val page: Int) {
        var columns: Columns? = null
        val spans = mutableListOf<Span>()
        var dtcOriginal: String? = null
        var dtcDescription: String? = null
    }

    private class Row(val page: Int, val no: String, val name: String, val value: String, val unit: String, val bbox: List<Double>)

    fun sha256(bytes: ByteArray): String = MessageDigest.getInstance("SHA-256").digest(bytes).joinToString("") { "%02x".format(it) }

    fun parse(pages: List<PdfPageText>, documentId: String, filename: String, sha: String): ParsedDocument {
        val result = ParsedDocument(documentId = documentId, filename = filename, sha256 = sha, docType = "autel_unknown", pageCount = pages.size)
        val spans = pages.flatMap { it.spans }
        pages.forEachIndexed { i, p -> if (p.spans.isEmpty()) result.issues += ParseIssue("warning", "Page sans texte natif : OCR nécessaire", SourceRef(documentId, i + 1)) }
        if (spans.isEmpty()) { result.extractionMethod = "ocr_required"; return result }
        val body = spans.groupingBy { Math.round(it.size * 10) / 10.0 }.eachCount().maxBy { it.value }.key
        val content = spans.filter { s ->
            val h = pages[s.page - 1].height
            !(s.y0 > h - 45 && (FOOTER.matches(s.text))) && !(s.page > 1 && s.y0 < 45)
        }
        parseHeader(content, result, body)
        for (sec in splitSections(content, result, body)) {
            result.sections += sec.title
            when (sec.kind) {
                "live_data", "freeze_frame" -> {
                    val params = rowsToParams(tableRows(sec, result), sec, result)
                    if (sec.kind == "live_data") {
                        val offset = result.liveData.size
                        params.forEach { it.index += offset; it.uid = "$documentId:ld:${it.index}" }
                        result.liveData += params
                    } else {
                        val ffUid = "$documentId:ff:${result.freezeFrames.size + 1}"
                        params.forEach { it.uid = "$ffUid:${it.index}" }
                        result.freezeFrames += FreezeFrame(ffUid, sec.dtcOriginal.orEmpty(), sec.dtcDescription, params,
                            SourceRef(documentId, sec.page, section = sec.title))
                        sec.dtcOriginal?.let { code ->
                            val i = DtcCodes.normalize(code)
                            result.dtcs += Dtc("$documentId:dtc:${result.dtcs.size + 1}", code, i.normalized, i.base, i.suffix, i.system, i.type,
                                i.format, sec.dtcDescription, null, "freeze_frame_reference", "Freeze frame record", SourceRef(documentId, sec.page, section = sec.title))
                        }
                    }
                }
                "dtc" -> result.dtcs += parseDtcSection(sec, documentId, result)
                "unknown" -> sec.spans.forEach { s ->
                    result.issues += ParseIssue("warning", "Texte dans une section non reconnue « ${sec.title} » (conservé)",
                        SourceRef(documentId, s.page, bbox(s), sec.title), s.text)
                }
            }
        }
        markDuplicates(result.liveData)
        result.freezeFrames.forEach { markDuplicates(it.parameters) }
        result.docType = when {
            result.freezeFrames.isNotEmpty() -> "autel_freeze_frame"
            result.liveData.isNotEmpty() -> "autel_live_data"
            result.dtcs.isNotEmpty() -> if (result.sections.any { it.lowercase().contains("auto scan") }) "autel_auto_scan" else "autel_dtc"
            else -> "autel_unknown"
        }
        result.vehicleFingerprint = fingerprint(result.vehicle)
        return result
    }

    private fun bbox(s: Span) = listOf(s.x0, s.y0, s.x1, s.y1).map { Math.round(it * 10) / 10.0 }

    private fun sectionKind(title: String): String {
        val t = title.lowercase()
        return when {
            t.startsWith("freeze frame") -> "freeze_frame"
            t.startsWith("live data") || t.startsWith("data stream") -> "live_data"
            listOf("trouble code", "fault code", "dtc", "auto scan", "autoscan", "system status").any { it in t } -> "dtc"
            t in setOf("vehicle information", "customer information", "device information") -> "info"
            else -> "unknown"
        }
    }

    private fun parseVehicleLine(line: String, h: VehicleHeader) {
        h.rawVehicleLine = line
        var rest = line
        PERIOD.find(rest)?.let { m -> h.modelPeriod = "${m.groupValues[1]}-${m.groupValues[2]}"; rest = rest.substring(m.range.last + 1).trimStart('/') }
        val tokens = rest.split("/").map { it.trim() }.filter { it.isNotEmpty() }
        for (tok in tokens) {
            when {
                YEAR.matches(tok) && h.modelYear == null -> h.modelYear = tok
                tok in KNOWN_MAKES && h.make == null -> h.make = tok
                h.make != null && h.model == null -> h.model = tok
                ENGINE_CODE.matches(tok.replace(" ", "")) && h.engineCode == null -> h.engineCode = tok
            }
        }
        if (h.make == null && tokens.isNotEmpty()) h.make = tokens[0]
    }

    private fun parsePath(path: String, h: VehicleHeader) {
        for (p in path.split(">").map { it.trim() }.filter { it.isNotEmpty() }) {
            when {
                p in REGIONS -> h.region = h.region ?: p
                MODEL_CODE.matches(p) && h.modelCode == null -> h.modelCode = p
                h.engineCode == null && ENGINE_CODE.matches(p) && "-" in p -> h.engineCode = p
            }
        }
    }

    private fun parseHeader(content: List<Span>, r: ParsedDocument, body: Double) {
        val page1 = content.filter { it.page == 1 }
        for (s in page1.sortedWith(compareBy({ it.y0 }, { it.x0 }))) {
            val m = HEADER_KEY.matchEntire(s.text)
            if (m != null && s.y0 < 75) {
                val v = m.groupValues[2].trim().ifEmpty { null }
                when (m.groupValues[1]) { "Report ID" -> r.meta.reportId = v; "Test Time" -> r.meta.exportTime = v }
                continue
            }
            if (s.size > body * 1.6 && "Report" in s.text) r.meta.reportTitle = s.text
        }
        val info = page1.filter { it.y0 > 100 && it.y0 < 300 && Math.abs(it.size - body) < 0.6 }
        val pathParts = mutableListOf<String>()
        for (column in listOf(info.filter { it.x0 < 200 }.sortedBy { it.y0 }, info.filter { it.x0 >= 200 }.sortedBy { it.y0 })) {
            var collecting = false
            for (s in column) {
                val m = FIELD.matchEntire(s.text)
                if (m != null) {
                    val key = m.groupValues[1]; val v = m.groupValues[2].trim()
                    collecting = key == "Path"
                    when (key) {
                        "Odometer Reading" -> Regex("""(\d[\d\s,.]*)\s*(km|mi|miles)?""").find(v)?.let { mm ->
                            val n = mm.groupValues[1].filter { it.isDigit() }.toIntOrNull()
                            if (n != null) r.vehicle.odometerKm = if (mm.groupValues[2].startsWith("mi")) Math.round(n * 1.609344).toInt() else n
                        }
                        "VIN" -> r.vehicle.vinPresent = v !in setOf("", "--")         // jamais stocké ni décodé
                        "License Plate" -> r.vehicle.platePresent = v !in setOf("", "--")
                        "Path" -> pathParts += v
                        "Sub Model" -> r.vehicle.subModel = v.takeUnless { it in setOf("", "--") }
                        "Scanner" -> r.meta.scanner = v.ifEmpty { null }
                        "Version" -> r.meta.softwareVersion = v.ifEmpty { null }
                        // Name / Tel / Serial Number : données personnelles ignorées volontairement.
                    }
                } else if (collecting) pathParts += s.text
                else if ("/" in s.text && r.vehicle.rawVehicleLine == null && s.x0 < 200) parseVehicleLine(s.text, r.vehicle)
            }
        }
        if (pathParts.isNotEmpty()) { r.vehicle.path = pathParts.joinToString(" ").trim(); parsePath(r.vehicle.path!!, r.vehicle) }
        if (r.meta.reportTitle != null && r.vehicle.modelPeriod == null)
            PERIOD.find(r.meta.reportTitle!!)?.let { r.vehicle.modelPeriod = "${it.groupValues[1]}-${it.groupValues[2]}" }
    }

    private fun splitSections(content: List<Span>, r: ParsedDocument, body: Double): List<Section> {
        val ordered = content.sortedWith(compareBy({ it.page }, { it.y0 }, { it.x0 }))
        val sections = mutableListOf<Section>()
        var current: Section? = null
        var lastColumns: Columns? = null
        val skip = HashSet<Span>()
        for (s in ordered) {
            if (s in skip) continue
            val isTitle = s.size > body * 1.15 && s.x0 < 40 && s.size < body * 1.6
            if (isTitle) {
                current = Section(s.text, sectionKind(s.text), s.page)
                if (current.kind == "freeze_frame") {
                    val m = FREEZE_TITLE.matchEntire(s.text)
                    if (m != null) { current.dtcOriginal = m.groupValues[1]; current.dtcDescription = m.groupValues[2].trim().ifEmpty { null } }
                    else r.issues += ParseIssue("warning", "Titre Freeze Frame non décodé", SourceRef(r.documentId, s.page), s.text)
                }
                sections += current
                continue
            }
            val cur = current ?: continue
            if (cur.kind == "info") continue
            if (s.text in TABLE_HEADER) {
                val row = ordered.filter { it.page == s.page && Math.abs(it.y0 - s.y0) < 2 && it.text in TABLE_HEADER }
                val cols = row.associate { it.text to it.x0 }
                val nameX = cols["Name"] ?: cols["Product name"]
                val valueX = cols["Value"]
                if (nameX != null && valueX != null) {
                    cur.columns = Columns(nameX, valueX, cols["Unit"] ?: 10_000.0, cols["NO."])
                    lastColumns = cur.columns
                    skip += row
                    continue
                }
            }
            if (cur.columns == null && lastColumns != null && cur.kind in setOf("live_data", "freeze_frame")) cur.columns = lastColumns
            cur.spans += s
        }
        return sections
    }

    private fun tableRows(sec: Section, r: ParsedDocument): List<Row> {
        val cols = sec.columns ?: run {
            r.issues += ParseIssue("error", "Colonnes introuvables pour la section « ${sec.title} »", SourceRef(r.documentId, sec.page)); return emptyList()
        }
        val rows = mutableListOf<Row>()
        for ((page, list) in sec.spans.groupBy { it.page }.toSortedMap()) {
            val groups = mutableListOf<MutableList<Span>>()
            for (s in list.sortedWith(compareBy({ it.y0 }, { it.x0 }))) {
                if (groups.isNotEmpty() && s.y0 - groups.last().maxOf { it.y0 } <= s.size * 1.6) groups.last() += s else groups += mutableListOf(s)
            }
            for (g in groups) {
                val cells = g.groupBy { cols.classify(it.x0) }
                fun join(k: String) = cells[k].orEmpty().sortedWith(compareBy({ it.y0 }, { it.x0 })).joinToString(" ") { it.text }
                rows += Row(page, join("no"), join("name"), join("value"), join("unit"),
                    listOf(g.minOf { it.x0 }, g.minOf { it.y0 }, g.maxOf { it.x1 }, g.maxOf { it.y1 }).map { Math.round(it * 10) / 10.0 })
            }
        }
        return rows
    }

    private fun rowsToParams(rows: List<Row>, sec: Section, r: ParsedDocument): List<LiveParameter> {
        val out = mutableListOf<LiveParameter>()
        var idx = 1
        var prevNo: Int? = null
        for (row in rows) {
            val src = SourceRef(r.documentId, row.page, row.bbox, sec.title)
            if (row.name.isEmpty()) {
                r.issues += ParseIssue("warning", "Ligne sans nom de paramètre (conservée en anomalie d'extraction)", src, "${row.no} | ${row.value} | ${row.unit}")
                continue
            }
            var rowNo: Int? = null
            if (row.no.isNotEmpty()) {
                rowNo = row.no.toIntOrNull()
                if (rowNo == null) r.issues += ParseIssue("warning", "Numéro de ligne non numérique", src, row.no)
                if (rowNo != null && prevNo != null && rowNo != prevNo + 1) r.issues += ParseIssue("warning", "Rupture de numérotation : $prevNo → $rowNo", src)
                if (rowNo != null) prevNo = rowNo
            }
            val (kind, num) = Values.parse(row.value)
            out += LiveParameter("", idx++, rowNo, row.name, row.value, row.unit, kind, num, source = src)
        }
        return out
    }

    private fun markDuplicates(params: List<LiveParameter>) {
        val seen = HashMap<String, Int>()
        params.forEach { p -> val k = p.originalName.trim().lowercase(); seen[k] = (seen[k] ?: 0) + 1; p.occurrence = seen[k]!! }
    }

    /** Sections DTC (Auto Scan / lecture codes) — heuristique NON validée sur un vrai rapport Auto Scan. */
    private fun parseDtcSection(sec: Section, documentId: String, r: ParsedDocument): List<Dtc> {
        val out = mutableListOf<Dtc>()
        val statuses = listOf("Permanent", "Pending", "Current", "Active", "History", "Stored", "Intermittent", "Confirmed")
        val map = mapOf("permanent" to "permanent", "pending" to "pending", "current" to "active", "active" to "active",
            "history" to "history", "stored" to "stored", "intermittent" to "intermittent", "confirmed" to "stored")
        val lines = sec.spans.groupBy { it.page to Math.round(it.y0 / 3) }.toSortedMap(compareBy({ it.first }, { it.second }))
        for ((key, spans) in lines) {
            val text = spans.sortedBy { it.x0 }.joinToString(" ") { it.text }
            val m = DtcCodes.TOKEN.find(text)
            if (m == null) {
                r.issues += ParseIssue("info", "Ligne de section DTC sans code (conservée)", SourceRef(documentId, key.first, section = sec.title), text); continue
            }
            var rest = (text.substring(0, m.range.first) + text.substring(m.range.last + 1)).trim(' ', '-', ':')
            var statusRaw: String? = null
            for (st in statuses) {
                val rx = Regex("""\b$st\b""", RegexOption.IGNORE_CASE)
                if (rx.containsMatchIn(rest)) { statusRaw = st; rest = rx.replace(rest, "").trim(' ', '-', ':'); break }
            }
            val i = DtcCodes.normalize(m.value)
            out += Dtc("$documentId:dtc:${r.dtcs.size + out.size + 1}", m.value, i.normalized, i.base, i.suffix, i.system, i.type, i.format,
                rest.ifEmpty { null }, sec.title, map[statusRaw?.lowercase()] ?: "unknown", statusRaw, SourceRef(documentId, key.first, section = sec.title))
        }
        return out
    }

    /** Empreinte non réversible et sans VIN, pour ne jamais mélanger deux véhicules. */
    fun fingerprint(v: VehicleHeader): String {
        val key = listOf(v.make, v.model, v.modelPeriod ?: v.modelYear, v.engineCode, v.modelCode)
            .joinToString("|") { (it ?: "").uppercase().replace("-", "") }
        return sha256(key.toByteArray()).take(16)
    }
}
