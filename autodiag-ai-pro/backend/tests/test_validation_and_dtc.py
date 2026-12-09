import pytest

from app.parsers.dtc_codes import normalize_dtc
from app.schemas.models import ParameterStatus
from tests.conftest import param


def test_sentinel_51199(hilux, corolla, corolla_hv):
    for d, name in ((hilux, "Engine speed of cylinder 1"), (corolla, "Engine speed of cylinder 2"),
                    (corolla_hv, "Engine speed cylinder 3")):
        assert param(d, name).status == ParameterStatus.SUSPECTED_SENTINEL


def test_sentinel_65535_atf(hilux):
    p = param(hilux, "Automatic transmission fluid(ATF) thermal degradation estimate")
    assert p.raw_value == "65535" and p.status == ParameterStatus.SUSPECTED_SENTINEL


def test_fuel_temp_minus40_flagged_unsupported(hilux):
    p = param(hilux, "Fuel temperature")
    assert p.status == ParameterStatus.UNSUPPORTED
    assert any("NON supporté" in r for r in p.status_reasons)


def test_rear_o2_impedance_sentinel(corolla, corolla_hv):
    assert param(corolla, "Oxygen sensor impedance (bank 1 sensor 2)").status == ParameterStatus.SUSPECTED_SENTINEL
    assert param(corolla_hv, "Oxygen sensor impedance (bank 1 sensor 2)").status == ParameterStatus.SUSPECTED_SENTINEL


def test_states_are_not_anomalies(corolla_hv):
    for name in ("Engine cooling fan", "Catalyst OT misfire fuel cut cylinder 1", "Oxygen sensor heater (bank 1 sensor 2)"):
        assert param(corolla_hv, name).status == ParameterStatus.STATE
    assert param(corolla_hv, "Catalyst OT misfire fuel cut").status == ParameterStatus.UNAVAILABLE


def test_learned_values_identified(corolla_hv):
    assert param(corolla_hv, "Long fuel trim(FT) (bank 1 sensor 1)").status == ParameterStatus.LEARNED_VALUE
    assert param(corolla_hv, "A/F learning value idle (bank 1)").status == ParameterStatus.LEARNED_VALUE
    assert param(corolla_hv, "Short ft bank 1 sensor 1").status == ParameterStatus.VALID


def test_families_and_translation(corolla_hv):
    p = param(corolla_hv, "Short ft bank 1 sensor 1")
    assert p.family == "richesse" and "STFT" in p.name_fr


@pytest.mark.parametrize("code,exp", [
    ("P017200", ("P0172-00", "P0172", "00", "generic_sae")),
    ("P0172", ("P0172", "P0172", None, "generic_sae")),
    ("P1349", ("P1349", "P1349", None, "manufacturer")),
    ("U0100-87", ("U0100-87", "U0100", "87", "generic_sae")),
    ("C1201", ("C1201", "C1201", None, "manufacturer")),
    ("B2799:00", ("B2799-00", "B2799", "00", "manufacturer")),
    ("P3400", ("P3400", "P3400", None, "generic_sae")),
    ("0x017200", ("P0172-00", "P0172", "00", "hex_uds")),
    ("0xC10087", ("U0100-87", "U0100", "87", "hex_uds")),
])
def test_dtc_normalization(code, exp):
    r = normalize_dtc(code)
    assert (r["normalized"], r["base_code"], r["suffix"], r["code_type"]) == exp


def test_unknown_dtc_format_kept():
    r = normalize_dtc("XYZ-12")
    assert r["code_type"] == "unknown" and r["normalized"] == "XYZ-12"
