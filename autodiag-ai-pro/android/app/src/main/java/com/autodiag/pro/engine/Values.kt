package com.autodiag.pro.engine

/** Interprétation des valeurs brutes Autel, sans perte d'information. */
object Values {
    private val NUMERIC = Regex("""^[-+]?(\d+(\.\d*)?|\.\d+)([eE][-+]?\d+)?$""")
    private val COMMA = Regex("""^[-+]?\d+,\d+$""")
    val STATE_WORDS = setOf(
        "on", "off", "active", "inactive", "unavailable", "unsupport", "unsupported", "supported", "support",
        "yes", "no", "ok", "ng", "complete", "incomplete", "not complete", "open", "close", "closed", "valid",
        "invalid", "normal", "abnormal", "ready", "not ready", "lean", "rich", "idle", "lock", "unlock",
        "high", "low", "fail", "pass", "na", "n/a", "set", "unset", "not avl", "not available", "avail",
        "available", "running", "stop", "stopped", "enable", "enabled", "disable", "disabled", "detected",
        "not detected", "ready to start", "first", "second", "third", "fourth", "fifth", "sixth",
    )

    /** (type de valeur, valeur numérique éventuelle). */
    fun parse(raw: String?): Pair<String, Double?> {
        val v = raw.orEmpty().trim()
        if (v.isEmpty() || v == "--" || v == "---") return "empty" to null
        val compact = v.replace(" ", "")
        if (NUMERIC.matches(compact)) return "numeric" to compact.toDouble()
        if (COMMA.matches(compact)) return "numeric" to compact.replace(',', '.').toDouble()
        if (v.lowercase() in STATE_WORDS) return "state" to null
        return "text" to null
    }
}

/** Normalisation des codes défaut (SAE J2012 / ISO 15031-6 / UDS 3 octets). L'original est toujours conservé. */
object DtcCodes {
    val LETTER_SYSTEM = mapOf("P" to "Powertrain (groupe motopropulseur)", "C" to "Chassis (châssis)",
        "B" to "Body (carrosserie)", "U" to "Network (réseau / communication)")
    private val LETTERS_BY_BITS = listOf("P", "C", "B", "U")
    val TOKEN = Regex("""\b(?:[PCBU][0-9A-F]{4}(?:[-:\s]?[0-9A-F]{2})?|0x[0-9A-F]{6}|[0-9A-F]{6}(?=\b))\b""", RegexOption.IGNORE_CASE)
    private val SAE = Regex("""^([PCBU])([0-3])([0-9A-F]{3})(?:[-:\s]?([0-9A-F]{2}))?$""", RegexOption.IGNORE_CASE)
    private val HEX = Regex("""^(?:0x)?([0-9A-F]{2})([0-9A-F]{2})([0-9A-F]{2})$""", RegexOption.IGNORE_CASE)

    data class Info(val normalized: String, val base: String?, val suffix: String?, val system: String?, val type: String, val format: String)

    private fun codeType(letter: String, d2: String, d3: Char): String {
        val d = d2.toInt()
        if (letter == "P") return when (d) { 0, 2 -> "generic_sae"; 1 -> "manufacturer"
            else -> if (d3.uppercaseChar() in "456789") "generic_sae" else "manufacturer" }
        return if (d == 0 || d == 3) "generic_sae" else "manufacturer"
    }

    fun normalize(code: String): Info {
        val raw = code.trim()
        SAE.matchEntire(raw.replace(" ", ""))?.let { m ->
            val (l, d2, rest) = Triple(m.groupValues[1].uppercase(), m.groupValues[2], m.groupValues[3].uppercase())
            val suffix = m.groupValues[4].takeIf { it.isNotEmpty() }?.uppercase()
            val base = "$l$d2$rest"
            return Info(if (suffix != null) "$base-$suffix" else base, base, suffix, LETTER_SYSTEM[l], codeType(l, d2, rest[0]),
                if (suffix != null) "sae_with_failure_type" else "sae_5")
        }
        HEX.matchEntire(raw)?.let { m ->
            if (raw.lowercase().startsWith("0x") || !raw.all { it.isDigit() }) {
                val (b1, b2, b3) = m.groupValues.drop(1).map { it.toInt(16) }
                val l = LETTERS_BY_BITS[(b1 shr 6) and 3]
                val base = "%s%d%X%02X".format(l, (b1 shr 4) and 3, b1 and 0xF, b2)
                val s = "%02X".format(b3)
                return Info("$base-$s", base, s, LETTER_SYSTEM[l], "hex_uds", "uds_3_bytes_hex")
            }
        }
        return Info(raw.uppercase(), null, null, null, "unknown", "unknown")
    }
}
