"""Tests de régression obligatoires sur les rapports réels Autel MX900 V6.70 (anonymisés)."""
import pymupdf

from app.schemas.models import DocumentType, ParameterStatus
from tests.conftest import COROLLA, COROLLA_HV_FF, HILUX, param


def test_hilux_has_exactly_212_live_data_rows(hilux):
    assert hilux.doc_type == DocumentType.AUTEL_LIVE_DATA
    assert len(hilux.live_data) == 212
    assert [p.row_no for p in hilux.live_data] == list(range(1, 213))
    assert hilux.page_count == 11


def test_corolla_has_exactly_255_live_data_rows(corolla):
    assert len(corolla.live_data) == 255
    assert [p.row_no for p in corolla.live_data] == list(range(1, 256))
    assert corolla.page_count == 12


def test_freeze_frame_produces_P017200(corolla_hv):
    assert corolla_hv.doc_type == DocumentType.AUTEL_FREEZE_FRAME
    assert len(corolla_hv.freeze_frames) == 1
    ff = corolla_hv.freeze_frames[0]
    assert ff.dtc_original == "P017200"
    assert ff.dtc_description == "System too rich (bank 1)"
    d = corolla_hv.dtcs[0]
    assert (d.original, d.base_code, d.suffix, d.normalized) == ("P017200", "P0172", "00", "P0172-00")
    assert corolla_hv.page_count == 8


def test_fuel_trims_extracted_exactly(corolla_hv):
    st = param(corolla_hv, "Short ft bank 1 sensor 1")
    lt = param(corolla_hv, "Long fuel trim(FT) (bank 1 sensor 1)")
    assert (st.raw_value, st.raw_unit, st.numeric_value) == ("-11.719", "%", -11.719)
    assert (lt.raw_value, lt.raw_unit, lt.numeric_value) == ("-21.875", "%", -21.875)


def test_total_fuel_trim_keeps_original_unit(corolla_hv):
    t = param(corolla_hv, "Total fuel trim(FT) (bank 1)")
    assert (t.raw_value, t.raw_unit, t.numeric_value) == ("-0.352", "times", -0.352)


def test_negative_values(corolla_hv, hilux):
    assert param(corolla_hv, "Vapor pressure fuel tank sensor").numeric_value == -2.404
    assert param(corolla_hv, "A/F learning value idle (bank 1)").numeric_value == -21.1
    assert param(hilux, "Fuel temperature").numeric_value == -40.0


def test_duplicates_are_not_overwritten(corolla_hv):
    a = param(corolla_hv, "Battery voltage", 1)
    b = param(corolla_hv, "Battery voltage", 2)
    assert (a.raw_value, b.raw_value) == ("13.8", "13.920")
    assert a.uid != b.uid


def test_multiline_names_and_values(hilux, corolla_hv):
    assert param(hilux, "Transmission type").raw_value == "Electronically controlled transmission (ECT) 6th"
    p = param(corolla_hv, "Clogged exhaust gas recirculation (EGR) port imbalance ratio")
    assert (p.raw_value, p.raw_unit) == ("0.00", "times")
    assert param(corolla_hv, "Actual exhaust gas recirculation (EGR) valve position 1 supported").raw_value == "Unsupport"


def test_parameters_without_unit_and_text_states(corolla_hv, hilux):
    assert param(corolla_hv, "Actuator power supply").raw_unit == ""
    assert param(corolla_hv, "Current fuel type").raw_value == "Gasoline/petrol"
    assert param(hilux, "Speed test result").raw_value == "Complete"


def test_every_value_has_source_page(hilux, corolla, corolla_hv):
    for d in (hilux, corolla, corolla_hv):
        for p in d.all_parameters():
            assert p.source.document_id == d.document_id
            assert 1 <= p.source.page <= d.page_count
            assert p.source.bbox is not None


def test_no_silent_drop(hilux, corolla, corolla_hv):
    """Tout span de la zone tableau doit être retrouvé dans une ligne ou un ParseIssue."""
    for d, path in ((hilux, HILUX), (corolla, COROLLA), (corolla_hv, COROLLA_HV_FF)):
        assert not [i for i in d.issues if i.level in ("warning", "error")]
        pdf = pymupdf.open(str(path))
        extracted = " ".join(f"{p.row_no or ''} {p.original_name} {p.raw_value} {p.raw_unit}" for p in d.all_parameters())
        for page in pdf:
            for b in page.get_text("dict")["blocks"]:
                for line in b.get("lines", []):
                    for s in line["spans"]:
                        t = s["text"].strip()
                        y = s["bbox"][1]
                        in_body = y < page.rect.height - 45 and (y > 290 if page.number == 0 else y > 45)
                        if in_body:
                            if t and t not in ("NO.", "Name", "Value", "Unit", "Product name") and not t.startswith("Page "):
                                assert t in extracted, f"span perdu p.{page.number + 1}: {t!r}"


def test_report_metadata_export_time_not_fault_time(corolla_hv):
    assert corolla_hv.meta.export_time == "2025-11-19 20:41:23"
    assert corolla_hv.meta.scanner == "MaxiCheck MX900"
    assert corolla_hv.meta.software_version == "V6.70"


def test_vehicle_headers(hilux, corolla, corolla_hv):
    assert (hilux.vehicle.make, hilux.vehicle.model, hilux.vehicle.model_period) == ("Toyota", "Hilux", "08/2017-06/2018")
    assert hilux.vehicle.odometer_km == 190392
    assert (corolla.vehicle.model, corolla.vehicle.model_year, corolla.vehicle.engine_code) == ("Corolla", "2014", "2ZRFE")
    assert (corolla_hv.vehicle.model, corolla_hv.vehicle.engine_code, corolla_hv.vehicle.model_code) == ("Corolla HV", "8ZR-FXE", "ZWE211")


def test_personal_data_never_stored(hilux, corolla, corolla_hv):
    for d in (hilux, corolla, corolla_hv):
        dumped = d.model_dump_json()
        assert "ANONYMIZED" not in dumped  # les champs VIN/plaque/série ne sont jamais recopiés
        assert d.vehicle.vin_present is True


def test_every_parameter_and_dtc_has_processing_status(hilux, corolla, corolla_hv):
    for d in (hilux, corolla, corolla_hv):
        for p in d.all_parameters():
            assert p.status is not None and p.processing_status in ("validated", "analysed")
        for x in d.dtcs:
            assert x.processing_status == "validated"


def test_vehicles_stay_separated(hilux, corolla, corolla_hv):
    fps = {hilux.vehicle_fingerprint, corolla.vehicle_fingerprint, corolla_hv.vehicle_fingerprint}
    assert len(fps) == 3
    assert not set(p.uid for p in hilux.all_parameters()) & set(p.uid for p in corolla.all_parameters())


def test_dtc_count_parameter_never_becomes_dtcs(hilux):
    assert param(hilux, "Code numbers (include history)").raw_value == "3"
    assert hilux.dtcs == []  # un compteur de DTC ne crée jamais de codes
