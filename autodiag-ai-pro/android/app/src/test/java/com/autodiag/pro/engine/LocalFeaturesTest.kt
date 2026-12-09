package com.autodiag.pro.engine

import kotlinx.serialization.json.jsonArray
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class LocalFeaturesTest {
    @Test fun p0172RuleHypothesesNeverStrongWithoutSource() {
        val doc = Validator.validate(DesktopPdf.parse("corolla_hv_8zrfxe_freezeframe.pdf"))
        val d = doc.dtcs.first { it.original == "P017200" }
        val h = DtcKnowledge.hypotheses(d, doc.freezeFrames.first().parameters)
        assertEquals(7, h.size)
        assertTrue(h.none { it["confidence"]!!.jsonPrimitive.content == "forte" })
    }

    @Test fun guidedSessionUsesOnlySourcedOrTechnicianReferences() {
        val s = Guided.start(listOf(Triple("h1", "Purge EVAP", listOf(Triple("Test d'étanchéité", emptyList(), false), Triple("Obturer", emptyList(), false)))))
        val step = Guided.next(s)!!
        Guided.record(s, step.id, 12.0, "kPa", "", null, null)
        assertEquals("inconclusive", s.steps[0].outcome)                     // aucune référence → pas de verdict inventé
        Guided.record(s, Guided.next(s)!!.id, 5.0, "kPa", "", mapOf("min" to 0.0, "max" to 2.0, "unit" to "kPa", "source_url" to ""), null)
        assertEquals("supports", s.steps[1].outcome); assertEquals("confirmed", s.hypothesisState["h1"])
    }

    @Test fun comparisonRefusesDifferentVehicles() {
        val a = Validator.validate(DesktopPdf.parse("hilux_2gdftv_livedata.pdf"))
        val b = Validator.validate(DesktopPdf.parse("corolla_2zrfe_livedata.pdf"))
        val r = runCatching { Comparison.compare(listOf(a), listOf(b)) }
        assertTrue(r.isFailure && "véhicules différents" in r.exceptionOrNull()!!.message!!)
        val same = Comparison.compare(listOf(a), listOf(a))
        assertEquals(212, same["all_parameters"]!!.jsonArray.size)
    }

    @Test fun manualTextAndCsvAreParsed() {
        val t = Validator.validate(OtherFormats.parseText("Fuel pressure : 3.2 bar\nnote libre", "m1", "m.txt"))
        assertEquals(1, t.liveData.size); assertEquals(3.2, t.liveData[0].numericValue!!, 1e-9); assertEquals(1, t.issues.size)
        val c = OtherFormats.parseCsv("Name;Value;Unit\nShort FT B1;-11.719;%\nShort FT B1;-11.719;%\n".toByteArray(), "c1", "x.csv")
        assertEquals(2, c.liveData.size); assertEquals(listOf(1, 2), c.liveData.map { it.occurrence })  // doublons conservés
    }

    @Test fun cardCarriesGenericKnowledgeLabelledUnverified() {
        val doc = DesktopPdf.parse("corolla_hv_8zrfxe_freezeframe.pdf")
        val card = LocalEngine.card(doc.dtcs.first { it.original == "P017200" })
        assertEquals("generic_sae_unverified", card["knowledge"]!!.jsonObject["verification"]!!.jsonPrimitive.content)
    }
}
