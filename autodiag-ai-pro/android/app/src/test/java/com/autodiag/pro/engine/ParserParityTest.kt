package com.autodiag.pro.engine

import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.doubleOrNull
import kotlinx.serialization.json.int
import kotlinx.serialization.json.jsonArray
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

/** Le parseur + validateur embarqués doivent donner EXACTEMENT les résultats du parseur serveur validé. */
class ParserParityTest {
    private fun ref(name: String) = Json.parseToJsonElement(javaClass.getResource("/reference/$name.json")!!.readText()).jsonObject

    private fun check(name: String) {
        val r = ref(name)
        val d = Validator.validate(DesktopPdf.parse(name, "doc"))
        assertEquals("lignes Live Data", r["live"]!!.jsonPrimitive.int, d.liveData.size)
        assertEquals("Freeze Frames", r["ff"]!!.jsonArray.map { it.jsonPrimitive.int }, d.freezeFrames.map { it.parameters.size })
        assertEquals("DTC", r["dtcs"]!!.jsonArray.map { it.jsonPrimitive.content }, d.dtcs.map { it.original })
        assertEquals("anomalies d'extraction", r["issues"]!!.jsonPrimitive.int, d.issues.size)
        assertEquals("date d'export", r["export_time"]!!.jsonPrimitive.contentOrNull, d.meta.exportTime)
        assertEquals("empreinte véhicule", r["fingerprint"]!!.jsonPrimitive.content, d.vehicleFingerprint)
        val v = r["vehicle"]!!.jsonObject
        assertEquals(v["make"]!!.jsonPrimitive.contentOrNull, d.vehicle.make)
        assertEquals(v["model"]!!.jsonPrimitive.contentOrNull, d.vehicle.model)
        assertEquals(v["model_period"]!!.jsonPrimitive.contentOrNull, d.vehicle.modelPeriod)
        assertEquals(v["engine_code"]!!.jsonPrimitive.contentOrNull, d.vehicle.engineCode)
        assertEquals(v["model_code"]!!.jsonPrimitive.contentOrNull, d.vehicle.modelCode)
        assertEquals(v["odometer_km"]!!.let { if (it is JsonNull) null else it.jsonPrimitive.int }, d.vehicle.odometerKm)
        val rows = r["rows"] as JsonArray
        val params = d.allParameters()
        assertEquals(rows.size, params.size)
        rows.zip(params).forEachIndexed { i, (e, p) ->
            e as JsonObject
            val ctx = "$name ligne ${i + 1} « ${p.originalName} »"
            assertEquals(ctx, e["name"]!!.jsonPrimitive.content, p.originalName)
            assertEquals(ctx, e["value"]!!.jsonPrimitive.content, p.rawValue)
            assertEquals(ctx, e["unit"]!!.jsonPrimitive.content, p.rawUnit)
            assertEquals(ctx, e["kind"]!!.jsonPrimitive.content, p.valueKind)
            assertEquals(ctx, e["num"]!!.jsonPrimitive.doubleOrNull, p.numericValue)
            assertEquals(ctx, e["occ"]!!.jsonPrimitive.int, p.occurrence)
            assertEquals(ctx, e["page"]!!.jsonPrimitive.int, p.source.page)
            assertEquals(ctx, e["family"]!!.jsonPrimitive.content, p.family)
            assertEquals(ctx, e["fr"]!!.jsonPrimitive.content, p.nameFr)
            assertEquals(ctx, e["status"]!!.jsonPrimitive.content, p.status)
            assertEquals(ctx, e["reasons"]!!.jsonArray.map { it.jsonPrimitive.content }, p.statusReasons)
        }
    }

    @Test fun hiluxParity() = check("hilux_2gdftv_livedata.pdf")
    @Test fun corollaParity() = check("corolla_2zrfe_livedata.pdf")
    @Test fun freezeFrameParity() = check("corolla_hv_8zrfxe_freezeframe.pdf")

    @Test fun mandatoryValues() {
        assertEquals(212, DesktopPdf.parse("hilux_2gdftv_livedata.pdf").liveData.size)
        assertEquals(255, DesktopPdf.parse("corolla_2zrfe_livedata.pdf").liveData.size)
        val ff = Validator.validate(DesktopPdf.parse("corolla_hv_8zrfxe_freezeframe.pdf"))
        val dtc = ff.dtcs.single()
        assertEquals("P017200", dtc.original); assertEquals("P0172", dtc.baseCode); assertEquals("00", dtc.suffix)
        val p = ff.freezeFrames.single().parameters
        fun find(rx: String) = p.first { Regex(rx, RegexOption.IGNORE_CASE).containsMatchIn(it.originalName) }
        assertEquals(-11.719, find("^short ft bank 1 sensor 1$").numericValue!!, 1e-9)
        assertEquals(-21.875, find("^long fuel trim.*sensor 1").numericValue!!, 1e-9)
        val total = find("^total fuel trim")
        assertEquals("-0.352", total.rawValue); assertEquals("times", total.rawUnit)
        // Chaque paramètre a un statut de traitement ; aucune ligne sans statut.
        assertTrue(ff.allParameters().all { it.status != null && it.processingStatus == "validated" })
        assertTrue(ff.dtcs.all { it.processingStatus == "validated" })
    }
}
