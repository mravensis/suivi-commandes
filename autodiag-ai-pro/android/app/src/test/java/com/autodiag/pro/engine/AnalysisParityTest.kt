package com.autodiag.pro.engine

import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.jsonArray
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class AnalysisParityTest {
    private fun check(name: String) {
        val r = Json.parseToJsonElement(javaClass.getResource("/reference/$name.analysis.json")!!.readText()).jsonObject
        val d = Validator.validate(DesktopPdf.parse(name, "doc"))
        val fs = Findings.analyse(d)
        val expected = r["findings"]!!.jsonArray.map { it.jsonObject }
        assertEquals(expected.map { it["id"]!!.jsonPrimitive.content to it["severity"]!!.jsonPrimitive.content }, fs.map { it.id to it.severity })
        expected.zip(fs).forEach { (e, f) -> assertEquals(f.id, e["evidence"]!!.jsonArray.map { it.jsonPrimitive.content }, f.evidence.map { it.ref }) }
        val prof = Profile.build(listOf(d))
        val fields = prof["fields"]!!.jsonObject
        r["profile"]!!.jsonObject.forEach { (k, v) ->
            val mine = fields[k]?.jsonObject ?: error("champ manquant $k")
            val ev = v.jsonObject["value"]!!
            assertEquals(k, if (ev is JsonNull) null else ev.jsonPrimitive.content, (mine["value"] as? kotlinx.serialization.json.JsonPrimitive)?.contentOrNull)
            assertEquals(k, v.jsonObject["status"]!!.jsonPrimitive.content, mine["status"]!!.jsonPrimitive.content)
        }
        assertEquals(r["conflicts"]!!.jsonArray.map { it.jsonPrimitive.content }, prof["conflicts"]!!.jsonArray.map { it.jsonPrimitive.content })
    }

    @Test fun hilux() = check("hilux_2gdftv_livedata.pdf")
    @Test fun corolla() = check("corolla_2zrfe_livedata.pdf")
    @Test fun freezeFrame() = check("corolla_hv_8zrfxe_freezeframe.pdf")

    @Test fun fuelTrimSumInPercentagePoints() {
        val d = Validator.validate(DesktopPdf.parse("corolla_hv_8zrfxe_freezeframe.pdf"))
        val f = Findings.analyse(d).first { it.id == "fuel_trim_b1_freeze_frame_P017200" }
        assertTrue(f.interpretation, f.interpretation.contains("-33.594 points de pourcentage"))
    }

    @Test fun vehiclesAreNeverMixed() {
        val hilux = DesktopPdf.parse("hilux_2gdftv_livedata.pdf")
        val corolla = DesktopPdf.parse("corolla_2zrfe_livedata.pdf")
        val hv = DesktopPdf.parse("corolla_hv_8zrfxe_freezeframe.pdf")
        assertFalse(Profile.sameVehicle(hilux, corolla).first)
        assertFalse(Profile.sameVehicle(corolla, hv).first)
        assertTrue(Profile.sameVehicle(hilux, DesktopPdf.parse("hilux_2gdftv_livedata.pdf", "autre")).first)
    }
}
