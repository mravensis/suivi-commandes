from pathlib import Path

import pytest

from app.parsers.autel_pdf import AutelPdfParser
from app.validation.validator import validate_document

FIX = Path(__file__).parent / "fixtures"
HILUX = FIX / "hilux_2gdftv_livedata.pdf"
COROLLA = FIX / "corolla_2zrfe_livedata.pdf"
COROLLA_HV_FF = FIX / "corolla_hv_8zrfxe_freezeframe.pdf"


@pytest.fixture(scope="session")
def hilux():
    return validate_document(AutelPdfParser().parse(str(HILUX), "hilux"))


@pytest.fixture(scope="session")
def corolla():
    return validate_document(AutelPdfParser().parse(str(COROLLA), "corolla"))


@pytest.fixture(scope="session")
def corolla_hv():
    return validate_document(AutelPdfParser().parse(str(COROLLA_HV_FF), "corolla_hv"))


def param(doc, name, occurrence=1):
    for p in doc.all_parameters():
        if p.original_name == name and p.occurrence == occurrence:
            return p
    raise AssertionError(f"paramètre absent : {name}")
