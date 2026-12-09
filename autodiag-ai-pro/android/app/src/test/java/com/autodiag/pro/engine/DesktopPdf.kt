package com.autodiag.pro.engine

import org.apache.pdfbox.pdmodel.PDDocument
import org.apache.pdfbox.text.PDFTextStripper
import org.apache.pdfbox.text.TextPosition
import java.io.File

/** Même extraction que PdfText (Android), avec PDFBox de bureau : permet de tester le parseur sur la JVM. */
object DesktopPdf {
    val FIXTURES = File("../../backend/tests/fixtures")
    fun pages(f: File): List<PdfPageText> = PDDocument.load(f).use { doc ->
        (1..doc.numberOfPages).map { pno ->
            val words = mutableListOf<Word>()
            val stripper = object : PDFTextStripper() {
                override fun writeString(text: String, positions: MutableList<TextPosition>) {
                    if (positions.isEmpty() || text.isBlank()) return
                    val a = positions.first(); val b = positions.last()
                    words += Word(pno, a.xDirAdj.toDouble(), a.yDirAdj.toDouble(), (b.xDirAdj + b.widthDirAdj - a.xDirAdj).toDouble(),
                        a.fontSizeInPt.toDouble(), text.trim())
                }
            }
            stripper.sortByPosition = true; stripper.startPage = pno; stripper.endPage = pno
            stripper.getText(doc)
            PdfPageText(doc.getPage(pno - 1).mediaBox.height.toDouble(), SpanBuilder.build(words))
        }
    }
    fun parse(name: String, id: String = name.substringBefore('.')): ParsedDocument {
        val f = File(FIXTURES, name)
        return AutelParser.parse(pages(f), id, name, AutelParser.sha256(f.readBytes()))
    }
}
