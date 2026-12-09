"""Index de recherche de paramètres par motif, et calculs déterministes."""
from __future__ import annotations

import re
from typing import Optional

from app.schemas.models import LiveParameter, ParameterStatus

USABLE = {ParameterStatus.VALID, ParameterStatus.LEARNED_VALUE, ParameterStatus.COUNTER,
          ParameterStatus.HISTORICAL, ParameterStatus.STATE, ParameterStatus.ACTIVE_TEST_DEPENDENT}


class ParamIndex:
    def __init__(self, params: list[LiveParameter]):
        self.params = params

    def find(self, pattern: str, *, usable_only: bool = True, numeric: bool = False) -> list[LiveParameter]:
        rx = re.compile(pattern, re.I)
        out = []
        for p in self.params:
            if not rx.search(p.original_name):
                continue
            if usable_only and p.status is not None and p.status not in USABLE:
                continue
            if numeric and p.numeric_value is None:
                continue
            out.append(p)
        return out

    def first(self, pattern: str, **kw) -> Optional[LiveParameter]:
        r = self.find(pattern, **kw)
        return r[0] if r else None

    def value(self, pattern: str) -> Optional[float]:
        p = self.first(pattern, numeric=True)
        return p.numeric_value if p else None


def deviation(measured: float, target: float) -> dict:
    """Écart absolu (unité d'origine) et relatif (% de la consigne).
    Pour des grandeurs déjà en %, l'écart absolu est exprimé en POINTS de pourcentage."""
    absolute = measured - target
    relative = None if target == 0 else (absolute / abs(target)) * 100.0
    return {"absolute": round(absolute, 4), "relative_percent": None if relative is None else round(relative, 2)}


def ref(p: LiveParameter) -> str:
    return f"{p.uid} « {p.original_name} » = {p.raw_value} {p.raw_unit}".strip()
