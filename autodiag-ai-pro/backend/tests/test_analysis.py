from app.analysis.findings import analyse_document
from app.analysis.root_cause import build_graph, hypotheses_for_dtc
from app.schemas.models import Confidence
from app.services.comparison import compare_reports
from app.services.vehicle_profile import build_profile, same_vehicle


def _f(findings, prefix):
    return [f for f in findings if f.id.startswith(prefix)]


def test_fuel_trim_finding_freeze_frame(corolla_hv):
    fs = analyse_document(corolla_hv)
    ft = _f(fs, "fuel_trim_b1_freeze_frame")[0]
    assert "-33.594 points de pourcentage" in ft.interpretation
    assert ft.severity == "important"
    total = _f(fs, "total_fuel_trim_b1")[0]
    assert "-0.352 times" in total.interpretation and "Aucune conversion" in total.interpretation


def test_freeze_frame_timing_not_export_date(corolla_hv):
    t = _f(analyse_document(corolla_hv), "ff_timing")[0]
    assert "56264 km" in t.interpretation and "172 km avant" in t.interpretation
    assert "PAS la date d'apparition" in t.interpretation


def test_target_actual_rail_pressure(hilux):
    fs = analyse_document(hilux)
    rail = [f for f in fs if "Common rail pressure" in f.title][0]
    assert "-2250 Kpa" in rail.interpretation and "-6.39 %" in rail.interpretation


def test_map_absolute_vs_relative(hilux):
    f = _f(analyse_document(hilux), "map_relative")[0]
    assert "-20 Kpa" in f.interpretation


def test_sentinels_never_findings_of_failure(hilux):
    for f in analyse_document(hilux):
        for e in f.evidence:
            assert "51199" not in e.statement or f.id.startswith("data_validity")


def test_model_year_conflict_hilux(hilux):
    c = _f(analyse_document(hilux), "model_year_conflict")
    assert c and "2015" in c[0].interpretation and "08/2017-06/2018" in c[0].interpretation


def test_hypotheses_no_percentages_and_capped_without_sources(corolla_hv):
    hyps = hypotheses_for_dtc(corolla_hv.dtcs[0], corolla_hv.freeze_frames[0].parameters)
    assert hyps
    assert all(h.confidence != Confidence.STRONG for h in hyps)  # aucune source attachée
    for h in hyps:
        assert "%" not in h.confidence.value
        assert h.discriminating_tests
    purge = [h for h in hyps if "purge" in h.title.lower()][0]
    assert any("0.0 %" in m for m in purge.missing_data)


def test_graph_links_trims_to_dtc(corolla_hv):
    fs = analyse_document(corolla_hv)
    g = build_graph(corolla_hv.dtcs, fs)
    assert any(e["relation"] == "supports" and e["to"] == corolla_hv.dtcs[0].uid for e in g["edges"])


def test_profile_never_invents(hilux, corolla_hv):
    p = build_profile([hilux])["fields"]
    assert p["engine_code"]["value"] == "2GD-FTV" and p["engine_code"]["status"] == "ecu"
    assert p["manufacture_date"]["value"] is None
    assert p["power"]["status"] == "unknown" and p["color"]["value"] is None
    assert "model_year_ecu_vs_period" in build_profile([hilux])["conflicts"]
    q = build_profile([corolla_hv])["fields"]
    assert q["model_code"]["value"] == "ZWE211"


def test_same_vehicle_guard(corolla, corolla_hv, hilux):
    assert same_vehicle(corolla, corolla_hv)[0] is False
    assert same_vehicle(hilux, corolla)[0] is False
    assert same_vehicle(hilux, hilux)[0] is True


def test_compare_refuses_different_vehicles(hilux, corolla):
    import pytest
    with pytest.raises(ValueError):
        compare_reports([hilux], [corolla])


def test_compare_same_vehicle_dtc_disappearance_is_not_proof(corolla_hv):
    after = corolla_hv.model_copy(deep=True)
    after.dtcs = []
    after.freeze_frames = []
    r = compare_reports([corolla_hv], [after])
    assert r["dtc_disappeared"] == ["P0172-00"]
    assert any("PAS une preuve" in w for w in r["warnings"])
    assert r["verdict"] == "non_concluant"
