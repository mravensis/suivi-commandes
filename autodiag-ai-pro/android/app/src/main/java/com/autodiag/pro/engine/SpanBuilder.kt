package com.autodiag.pro.engine

/** Mot positionné tel que fourni par PDFBox (x gauche, ligne de base depuis le haut, largeur, taille). */
data class Word(val page: Int, val x: Double, val baseline: Double, val width: Double, val size: Double, val text: String)

/**
 * Convertit les segments de texte PDFBox en « spans » équivalents à ceux de PyMuPDF.
 * Mesuré sur les rapports Autel : PDFBox rend déjà chaque bloc de texte entier (aucun écart < 1,4 em entre
 * deux segments d'une même ligne) ; on ne fusionne donc que des segments qui se touchent (< 0,3 em),
 * jamais deux cellules voisines (un nom long peut finir à 2 em de la colonne Valeur).
 */
object SpanBuilder {
    // Boîte verticale approchée d'après la taille de police (calibrée sur les spans PyMuPDF des rapports Autel).
    private const val ASCENT = 0.93
    private const val DESCENT = 0.24

    fun build(words: List<Word>): List<Span> {
        val out = mutableListOf<Span>()
        var cur: MutableList<Word> = mutableListOf()
        fun flush() {
            if (cur.isEmpty()) return
            val f = cur.first(); val l = cur.last()
            val text = cur.joinToString(" ") { it.text }.trim()
            if (text.isNotEmpty()) out += Span(f.page, f.x, f.baseline - ASCENT * f.size, l.x + l.width, f.baseline + DESCENT * f.size, f.size, text)
            cur = mutableListOf()
        }
        for (w in words) {
            val p = cur.lastOrNull()
            val sameLine = p != null && p.page == w.page && Math.abs(p.baseline - w.baseline) < 1.0 && Math.abs(p.size - w.size) < 0.2
            val gap = if (p != null) w.x - (p.x + p.width) else 0.0
            if (!(sameLine && gap > -1.0 && gap < 0.3 * w.size)) flush()
            cur += w
        }
        flush()
        return out
    }
}
