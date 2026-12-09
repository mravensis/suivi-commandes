package com.autodiag.pro.engine

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable

/** Modèle de données de l'analyse embarquée (même forme JSON que l'ancien serveur, lue par les écrans). */
@Serializable
data class SourceRef(
    @SerialName("document_id") val documentId: String,
    val page: Int? = null,
    val bbox: List<Double>? = null,
    val section: String? = null,
)

@Serializable
data class LiveParameter(
    var uid: String,
    var index: Int,
    @SerialName("row_no") val rowNo: Int? = null,
    @SerialName("original_name") val originalName: String,
    @SerialName("raw_value") val rawValue: String,
    @SerialName("raw_unit") val rawUnit: String = "",
    @SerialName("value_kind") val valueKind: String,
    @SerialName("numeric_value") val numericValue: Double? = null,
    var occurrence: Int = 1,
    val source: SourceRef,
    var family: String? = null,
    @SerialName("name_fr") var nameFr: String? = null,
    var status: String? = null,
    @SerialName("status_reasons") var statusReasons: MutableList<String> = mutableListOf(),
    @SerialName("processing_status") var processingStatus: String = "extracted",
)

@Serializable
data class Dtc(
    val uid: String,
    val original: String,
    val normalized: String,
    @SerialName("base_code") val baseCode: String? = null,
    val suffix: String? = null,
    @SerialName("letter_system") val letterSystem: String? = null,
    @SerialName("code_type") val codeType: String? = null,
    val format: String = "unknown",
    @SerialName("description_report") val descriptionReport: String? = null,
    val ecu: String? = null,
    val status: String = "unknown",
    @SerialName("status_raw") val statusRaw: String? = null,
    val source: SourceRef,
    @SerialName("processing_status") var processingStatus: String = "extracted",
)

@Serializable
data class FreezeFrame(
    val uid: String,
    @SerialName("dtc_original") val dtcOriginal: String,
    @SerialName("dtc_description") val dtcDescription: String? = null,
    val parameters: List<LiveParameter> = emptyList(),
    val source: SourceRef,
)

@Serializable
data class VehicleHeader(
    @SerialName("raw_vehicle_line") var rawVehicleLine: String? = null,
    var make: String? = null,
    var model: String? = null,
    @SerialName("model_period") var modelPeriod: String? = null,
    @SerialName("model_year") var modelYear: String? = null,
    @SerialName("engine_code") var engineCode: String? = null,
    @SerialName("model_code") var modelCode: String? = null,
    var region: String? = null,
    @SerialName("odometer_km") var odometerKm: Int? = null,
    var path: String? = null,
    @SerialName("sub_model") var subModel: String? = null,
    // Le VIN et l'immatriculation ne sont jamais stockés : seulement leur présence.
    @SerialName("vin_present") var vinPresent: Boolean = false,
    @SerialName("plate_present") var platePresent: Boolean = false,
)

@Serializable
data class ReportMeta(
    @SerialName("report_id") var reportId: String? = null,
    @SerialName("export_time") var exportTime: String? = null,
    var scanner: String? = null,
    @SerialName("software_version") var softwareVersion: String? = null,
    @SerialName("report_title") var reportTitle: String? = null,
)

@Serializable
data class ParseIssue(val level: String, val message: String, val source: SourceRef? = null, val raw: String? = null)

@Serializable
data class ParsedDocument(
    @SerialName("document_id") val documentId: String,
    val filename: String,
    val sha256: String,
    @SerialName("doc_type") var docType: String = "unknown",
    @SerialName("page_count") var pageCount: Int = 0,
    @SerialName("extraction_method") var extractionMethod: String = "native_text",
    val meta: ReportMeta = ReportMeta(),
    val vehicle: VehicleHeader = VehicleHeader(),
    @SerialName("live_data") val liveData: MutableList<LiveParameter> = mutableListOf(),
    @SerialName("freeze_frames") val freezeFrames: MutableList<FreezeFrame> = mutableListOf(),
    val dtcs: MutableList<Dtc> = mutableListOf(),
    val issues: MutableList<ParseIssue> = mutableListOf(),
    val sections: MutableList<String> = mutableListOf(),
    val timeseries: MutableMap<String, List<List<Double>>> = mutableMapOf(),
    @SerialName("timeseries_units") val timeseriesUnits: MutableMap<String, String> = mutableMapOf(),
    @SerialName("raw_text") var rawText: String? = null,
    @SerialName("vehicle_fingerprint") var vehicleFingerprint: String? = null,
    var phase: String = "before",
) {
    fun allParameters(): List<LiveParameter> = liveData + freezeFrames.flatMap { it.parameters }
}

@Serializable
data class Evidence(val kind: String, val ref: String, val statement: String)

@Serializable
data class Finding(
    val id: String,
    val title: String,
    val severity: String,
    val family: String? = null,
    val evidence: List<Evidence> = emptyList(),
    val interpretation: String,
    val caveats: List<String> = emptyList(),
)

/** Bloc de texte positionné (une « span ») extrait d'un PDF : entrée du parseur Autel. */
data class Span(val page: Int, val x0: Double, val y0: Double, val x1: Double, val y1: Double, val size: Double, val text: String)

/** Page PDF : hauteur + spans (produits par PdfBox sur Android, ou PDFBox de bureau dans les tests). */
data class PdfPageText(val height: Double, val spans: List<Span>)
