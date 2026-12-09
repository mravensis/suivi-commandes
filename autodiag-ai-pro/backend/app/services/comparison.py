"""Comparaison avant / après réparation (même véhicule uniquement)."""
from __future__ import annotations

from app.analysis.findings import compare_params, operating_conditions
from app.analysis.param_index import ParamIndex
from app.schemas.models import ParsedDocument
from app.services.vehicle_profile import same_vehicle

FOCUS = [r"fuel trim|short ft|long ft", r"injection feedback|injection volume|injector", r"pressure",
         r"monitor", r"a/f learning", r"misfire"]


def compare_reports(before: list[ParsedDocument], after: list[ParsedDocument]) -> dict:
    for a in before:
        for b in after:
            ok, why = same_vehicle(a, b)
            if not ok:
                raise ValueError(f"Comparaison refusée — véhicules différents ({why})")
    dtc_b = {d.normalized: d for x in before for d in x.dtcs}
    dtc_a = {d.normalized: d for x in after for d in x.dtcs}
    pb = [p for x in before for p in x.all_parameters()]
    pa = [p for x in after for p in x.all_parameters()]
    rows = compare_params(pb, pa)
    import re
    focus_rows = [r for r in rows if any(re.search(f, r["name"], re.I) for f in FOCUS)]
    cond_b, cond_a = operating_conditions(ParamIndex(pb)), operating_conditions(ParamIndex(pa))
    warnings = []
    for k in ("coolant_temp", "engine_speed", "calculated_load", "vehicle_speed"):
        x, y = cond_b.get(k), cond_a.get(k)
        if x and y and x["value"] and abs(y["value"] - x["value"]) > max(5.0, 0.15 * abs(x["value"])):
            warnings.append(f"Conditions différentes pour {k} : {x['value']} → {y['value']} {x['unit']} — comparaison à nuancer")
    after_idx = ParamIndex(pa)
    since_clear = after_idx.first(r"time after (dtc|diagnostic trouble code\(dtc\)) cleared", numeric=True)
    warmups = after_idx.first(r"warm-up cycle cleared", numeric=True)
    disappeared = sorted(set(dtc_b) - set(dtc_a))
    if disappeared:
        warnings.append("La disparition d'un DTC juste après effacement n'est PAS une preuve de réparation : "
                        "valider par un cycle de conduite complet et l'état des moniteurs OBD.")
        if warmups is not None and (warmups.numeric_value or 0) < 3:
            warnings.append(f"Seulement {warmups.raw_value} cycle(s) de chauffe depuis effacement : moniteurs probablement incomplets.")
        if since_clear is not None:
            warnings.append(f"Temps depuis effacement : {since_clear.raw_value} {since_clear.raw_unit}.")
    monitors = [{"name": p.original_name, "after": p.raw_value} for p in after_idx.find(r"monitor.*(cmpl|completed)", usable_only=False)]
    return {
        "dtc_disappeared": disappeared,
        "dtc_new": sorted(set(dtc_a) - set(dtc_b)),
        "dtc_persisting": sorted(set(dtc_a) & set(dtc_b)),
        "focus_parameters": focus_rows,
        "all_parameters": rows,
        "conditions_before": cond_b,
        "conditions_after": cond_a,
        "obd_monitors_after": monitors,
        "warnings": warnings,
        "verdict": ("non_concluant" if warnings and disappeared else
                    "defauts_persistants" if dtc_a else "a_confirmer_apres_cycle"),
    }
