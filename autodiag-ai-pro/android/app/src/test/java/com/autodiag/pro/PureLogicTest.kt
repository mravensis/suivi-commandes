package com.autodiag.pro

import com.autodiag.pro.ocr.OcrHelper
import com.autodiag.pro.ui.arr
import com.autodiag.pro.ui.display
import com.autodiag.pro.ui.num
import com.autodiag.pro.ui.objs
import com.autodiag.pro.ui.str
import com.autodiag.pro.ui.viewer.Zone
import com.autodiag.pro.ui.viewer.zoneOf
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class PureLogicTest {
    private val sample = Json.parseToJsonElement(
        """{"original":"P017200","base_code":"P0172","suffix":"00","value":-11.719,"missing":null,
           "params":[{"original_name":"Short FT #1","raw_value":"-11.719","raw_unit":"%"},{"original_name":"Total Fuel Trim","raw_value":"-0.352","raw_unit":"times"}]}"""
    ) as JsonObject

    @Test fun jsonHelpersKeepOriginalValues() {
        assertEquals("P017200", sample.str("original"))
        assertEquals("P0172", sample.str("base_code"))
        assertEquals(-11.719, sample.num("value")!!, 1e-9)
        assertNull(sample.str("missing"))
        assertEquals("—", sample["missing"].display())
        // L'unité d'origine (« times ») est conservée telle quelle.
        assertEquals("times", sample.objs("params")[1].str("raw_unit"))
        assertEquals(2, sample.arr("params")!!.size)
    }

    @Test fun ocrFirstNumberHandlesNegativeAndComma() {
        assertEquals(-21.875, OcrHelper.firstNumber("LTFT -21,875 %")!!, 1e-9)
        assertEquals(12.6, OcrHelper.firstNumber("V 12.6")!!, 1e-9)
        assertNull(OcrHelper.firstNumber("OL"))
    }

    @Test fun familiesMapToZones() {
        assertEquals(Zone.ENGINE, zoneOf("richesse"))
        assertEquals(Zone.EXHAUST, zoneOf("fap"))
        assertEquals(Zone.FUEL_TANK, zoneOf("evap"))
        assertNull(zoneOf("identification"))
        assertNull(zoneOf(null))
    }
}
