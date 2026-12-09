package com.autodiag.pro.engine

import android.content.Context
import com.tom_roush.pdfbox.android.PDFBoxResourceLoader
import com.tom_roush.pdfbox.pdmodel.PDDocument
import com.tom_roush.pdfbox.text.PDFTextStripper
import com.tom_roush.pdfbox.text.TextPosition
import java.io.ByteArrayInputStream

/** Extraction du texte natif positionné des PDF (PdfBox-Android), page par page. */
object PdfText {
    @Volatile private var ready = false
    fun init(ctx: Context) { if (!ready) { PDFBoxResourceLoader.init(ctx.applicationContext); ready = true } }

    fun pages(bytes: ByteArray): List<PdfPageText> = PDDocument.load(ByteArrayInputStream(bytes)).use { doc ->
        (1..doc.numberOfPages).map { pno ->
            val words = mutableListOf<Word>()
            val stripper = object : PDFTextStripper() {
                override fun writeString(text: String, positions: MutableList<TextPosition>) {
                    if (positions.isEmpty() || text.isBlank()) return
                    val f = positions.first(); val l = positions.last()
                    words += Word(pno, f.xDirAdj.toDouble(), f.yDirAdj.toDouble(), (l.xDirAdj + l.widthDirAdj - f.xDirAdj).toDouble(),
                        f.fontSizeInPt.toDouble(), text.trim())
                }
            }
            stripper.sortByPosition = true
            stripper.startPage = pno; stripper.endPage = pno
            stripper.getText(doc)
            PdfPageText(doc.getPage(pno - 1).mediaBox.height.toDouble(), SpanBuilder.build(words))
        }
    }
}
