"""Constats déterministes (Agent 4/5 partie « règles »).

Les constats décrivent les données et leurs relations ; ils ne concluent jamais à une panne.
Aucune valeur de référence universelle n'est appliquée : quand une tolérance constructeur est
nécessaire, le constat le dit et le moteur de recherche est chargé de la trouver.
"""
from __future__ import annotations

import re
from typing import Optional

from app.analysis.param_index import ParamIndex, deviation, ref
from app.schemas.models import Evidence, Finding, LiveParameter, ParameterStatus, ParsedDocument


def _ev(p: LiveParameter, statement: str = "") -> Evidence:
    return Evidence(kind="parameter", ref=p.uid, statement=statement or ref(p))


def fuel_trim_findings(idx: ParamIndex, context: str) -> list[Finding]:
    out: list[Finding] = []
    for bank in ("1", "2"):
        st = idx.first(rf"^short ft bank {bank} sensor 1$|^short (term )?fuel trim.*bank {bank}", numeric=True)
        lt = idx.first(rf"^long fuel trim.*bank {bank} sensor 1|^long ft bank {bank}", numeric=True)
        if not st and not lt:
            continue
        ev = [_ev(p) for p in (st, lt) if p]
        if st and lt and st.raw_unit.strip() == "%" and lt.raw_unit.strip() == "%":
            total = round(st.numeric_value + lt.numeric_value, 3)
            sign = "négative (le calculateur RETIRE du carburant → mélange détecté riche)" if total < 0 else \
                "positive (le calculateur AJOUTE du carburant → mélange détecté pauvre)" if total > 0 else "nulle"
            magnitude = abs(total)
            sev = "important" if magnitude >= 20 else "attention" if magnitude >= 10 else "info"
            interp = (f"Somme STFT + LTFT = {total:+.3f} points de pourcentage, correction {sign}. "
                      f"STFT = {st.numeric_value:+.3f} %, LTFT = {lt.numeric_value:+.3f} %. "
                      "La somme est une approximation additive (points de %) de la correction totale.")
            out.append(Finding(
                id=f"fuel_trim_b{bank}_{context}", title=f"Corrections de richesse banc {bank} ({context})",
                severity=sev, family="richesse", evidence=ev, interpretation=interp,
                caveats=["Seuils de diagnostic propres au constructeur/moteur : à confirmer par documentation",
                         "Interpréter avec l'état de boucle (Fuel system status) et la température moteur"],
            ))
        total_p = idx.first(rf"^total fuel trim.*(bank {bank}|\b{bank}$)", numeric=True)
        if total_p:
            out.append(Finding(
                id=f"total_fuel_trim_b{bank}_{context}", title=f"Correction totale banc {bank} (unité d'origine)",
                severity="info", family="richesse", evidence=[_ev(total_p)],
                interpretation=(f"Valeur conservée dans son unité d'origine : {total_p.raw_value} {total_p.raw_unit}. "
                                "Aucune conversion appliquée : l'échelle exacte de ce paramètre Toyota doit être "
                                "confirmée par la documentation avant toute comparaison avec STFT/LTFT."),
                caveats=["Unité « times » = rapport sans dimension, pas un pourcentage"],
            ))
    af_learn = idx.find(r"^a/f learning value", numeric=True)
    if af_learn:
        vals = [p.numeric_value for p in af_learn]
        same_sign = all(v < 0 for v in vals) or all(v > 0 for v in vals)
        out.append(Finding(
            id=f"af_learning_{context}", title=f"Valeurs d'apprentissage richesse par zone de charge ({context})",
            severity="attention" if same_sign and max(abs(v) for v in vals) >= 10 else "info", family="richesse",
            evidence=[_ev(p) for p in af_learn],
            interpretation=("Toutes les zones de charge ont une correction de même signe : l'écart de richesse est "
                            "présent sur toute la plage de fonctionnement (indice de cause globale plutôt que liée "
                            "à une seule zone de charge)." if same_sign else
                            "Les zones de charge ont des corrections de signes différents : l'écart dépend de la charge."),
            caveats=["Les valeurs d'apprentissage cumulent l'historique ; un effacement/remise à zéro les modifie"],
        ))
    return out


TARGET_RE = re.compile(r"^target\s+(.*)$", re.I)


def target_actual_findings(idx: ParamIndex, context: str) -> list[Finding]:
    """Paires consigne/mesure : « Target X » ↔ « Actual X » ou « X »."""
    out: list[Finding] = []
    by_name = {p.original_name.lower(): p for p in idx.params}
    for p in idx.params:
        m = TARGET_RE.match(p.original_name)
        if not m or p.numeric_value is None or p.status not in (ParameterStatus.VALID, None):
            continue
        base = m.group(1).lower()
        cand = by_name.get(f"actual {base}") or by_name.get(base)
        if cand is None and base.startswith("variable nozzle turbocharger (vnt) position"):
            cand = by_name.get("actual " + base)
        if not cand or cand.numeric_value is None or cand.status not in (ParameterStatus.VALID, None):
            continue
        if cand.raw_unit.strip().lower() != p.raw_unit.strip().lower():
            continue
        d = deviation(cand.numeric_value, p.numeric_value)
        unit = p.raw_unit.strip()
        abs_txt = f"{d['absolute']:+g} {'points de %' if unit == '%' else unit}"
        rel_txt = "n/a (consigne nulle)" if d["relative_percent"] is None else f"{d['relative_percent']:+.2f} % de la consigne"
        out.append(Finding(
            id=f"pair_{re.sub(r'[^a-z0-9]+', '_', base)}_{context}",
            title=f"Consigne vs mesure : {cand.original_name}",
            severity="info", family=cand.family,
            evidence=[_ev(p), _ev(cand)],
            interpretation=f"Mesure {cand.raw_value} {unit} pour une consigne {p.raw_value} {unit} : écart {abs_txt}, {rel_txt}.",
            caveats=["Instantané unique : un écart transitoire est normal en régime variable",
                     "Tolérance constructeur à rechercher avant toute conclusion"],
        ))
    return out


def operating_conditions(idx: ParamIndex) -> dict:
    """Conditions de mesure (régime, température, charge, vitesse...)."""
    def v(pat):
        p = idx.first(pat, numeric=True)
        return None if p is None else {"value": p.numeric_value, "unit": p.raw_unit, "ref": p.uid, "name": p.original_name}
    loop = idx.first(r"^fuel system status( \(bank 1\)| 1)?$")
    return {
        "engine_speed": v(r"^engine speed$"),
        "coolant_temp": v(r"^coolant temperature$"),
        "intake_air_temp": v(r"^intake air( temperature \(iat\))?$"),
        "calculated_load": v(r"^calculate load$"),
        "vehicle_speed": v(r"^vehicle speed$"),
        "engine_run_time": v(r"^engine run time$"),
        "battery_voltage": v(r"^battery voltage$"),
        "atmospheric_pressure": v(r"^atmospher(e|ic) pressure$"),
        "fuel_loop_status": None if loop is None else {"value": loop.raw_value, "ref": loop.uid},
    }


def condition_findings(idx: ParamIndex, context: str) -> list[Finding]:
    out: list[Finding] = []
    c = operating_conditions(idx)
    ect = c["coolant_temp"]
    rpm = c["engine_speed"]
    if ect is not None:
        warm = ect["value"] >= 80
        evidence = [Evidence(kind="parameter", ref=ect["ref"], statement=f"{ect['name']} = {ect['value']} {ect['unit']}")]
        out.append(Finding(
            id=f"conditions_{context}", title=f"Conditions de mesure ({context})", severity="info", family="moteur_general",
            evidence=evidence,
            interpretation=(f"Liquide de refroidissement à {ect['value']} {ect['unit']} — moteur "
                            f"{'probablement chaud' if warm else 'pas encore à température de fonctionnement'}"
                            + (f", régime {rpm['value']} {rpm['unit']}" if rpm else "") + ". "
                            "Les comparaisons avec d'autres enregistrements doivent tenir compte de ces conditions."),
            caveats=["Le seuil « moteur chaud » dépend du constructeur ; 80 °C est indicatif"],
        ))
    # Pression absolue : rappeler la distinction absolue/relative.
    mp = idx.first(r"manifold absolute pressure", numeric=True)
    atm = idx.first(r"^atmospher(e|ic) pressure$", numeric=True)
    if mp and atm and mp.raw_unit.lower() == atm.raw_unit.lower():
        rel = round(mp.numeric_value - atm.numeric_value, 2)
        out.append(Finding(
            id=f"map_relative_{context}", title="Pression collecteur : absolue vs relative", severity="info",
            family="admission", evidence=[_ev(mp), _ev(atm)],
            interpretation=(f"MAP absolue {mp.numeric_value} {mp.raw_unit} ; pression atmosphérique {atm.numeric_value} "
                            f"{atm.raw_unit} → pression relative (MAP − atmosphère) = {rel:+g} {mp.raw_unit} "
                            f"({'dépression' if rel < 0 else 'surpression / suralimentation'})."),
            caveats=["Ne pas comparer une pression absolue à une consigne exprimée en relatif"],
        ))
    misfires = [p for p in idx.find(r"misfire count", numeric=True) if p.numeric_value and p.numeric_value > 0]
    if misfires:
        out.append(Finding(
            id=f"misfire_counts_{context}", title="Compteurs de ratés non nuls", severity="attention", family="allumage",
            evidence=[_ev(p) for p in misfires],
            interpretation="Des ratés ont été comptés. Comparer la répartition par cylindre : "
                           + ", ".join(f"{p.original_name} = {p.raw_value}" for p in misfires),
            caveats=["Les compteurs sont cumulés sur une fenêtre propre au calculateur",
                     "Un compteur global non nul avec compteurs individuels nuls peut refléter une fenêtre différente"],
        ))
    return out


def sentinel_findings(params: list[LiveParameter], context: str) -> list[Finding]:
    flagged = [p for p in params if p.status in (ParameterStatus.SUSPECTED_SENTINEL, ParameterStatus.UNSUPPORTED,
                                                 ParameterStatus.PHYSICALLY_IMPLAUSIBLE) and p.value_kind.value == "numeric"]
    if not flagged:
        return []
    return [Finding(
        id=f"data_validity_{context}", title=f"Paramètres numériques non exploitables ({context})", severity="info",
        family=None, evidence=[_ev(p, f"{ref(p)} → {p.status.value}") for p in flagged],
        interpretation=("Ces valeurs sont écartées de l'expertise : sentinelles probables, paramètres non supportés "
                        "ou valeurs physiquement incohérentes. Elles ne constituent PAS des pannes."),
        caveats=["Signification exacte à confirmer par la documentation du calculateur"],
    )]


def freeze_frame_context(ff_params: list[LiveParameter], doc: ParsedDocument) -> list[Finding]:
    """Contexte d'enregistrement du défaut. La date d'export n'est PAS la date du défaut."""
    idx = ParamIndex(ff_params)
    out: list[Finding] = []
    total_dist = idx.first(r"^total distance traveled$", numeric=True)
    ev: list[Evidence] = []
    parts: list[str] = []
    if total_dist and doc.vehicle.odometer_km:
        unit_p = idx.first(r"^total distance traveled - unit$", usable_only=False)
        unit = (unit_p.raw_value if unit_p else total_dist.raw_unit) or "?"
        ev.append(_ev(total_dist))
        if unit.lower() == "km":
            delta = doc.vehicle.odometer_km - int(total_dist.numeric_value)
            parts.append(f"Distance totale enregistrée dans le Freeze Frame : {int(total_dist.numeric_value)} km, "
                         f"odomètre au moment du rapport : {doc.vehicle.odometer_km} km → enregistrement environ "
                         f"{delta} km avant l'export du rapport.")
    for pat, label in ((r"^time after dtc cleared$", "temps depuis effacement DTC"),
                       (r"^warm-up cycle cleared dtc$", "cycles de chauffe depuis effacement"),
                       (r"^engine run time$", "temps de fonctionnement moteur"),
                       (r"^distance from dtc cleared$", "distance depuis effacement DTC")):
        p = idx.first(pat, numeric=True)
        if p:
            ev.append(_ev(p))
            parts.append(f"{label} : {p.raw_value} {p.raw_unit}")
    if doc.meta.export_time:
        parts.append(f"Date d'export du rapport : {doc.meta.export_time} (ce n'est PAS la date d'apparition du défaut).")
    if parts:
        out.append(Finding(id="ff_timing", title="Moment d'enregistrement du Freeze Frame", severity="info",
                           family="diagnostic_obd", evidence=ev, interpretation=" ".join(parts),
                           caveats=["La date exacte d'apparition du défaut n'est pas fournie par le rapport"]))
    return out


def identification_conflicts(doc: ParsedDocument) -> list[Finding]:
    idx = ParamIndex(doc.live_data)
    out: list[Finding] = []
    my = idx.first(r"^model year$", usable_only=False)
    if my and doc.vehicle.model_period:
        m = re.match(r"\d{2}/(\d{4})-\d{2}/(\d{4})", doc.vehicle.model_period)
        try:
            y = int(float(my.raw_value))
        except ValueError:
            y = None
        if m and y and not (int(m.group(1)) <= y <= int(m.group(2))):
            out.append(Finding(
                id="model_year_conflict", title="Année modèle calculateur ≠ période sélectionnée", severity="attention",
                family="identification", evidence=[_ev(my)],
                interpretation=(f"Le calculateur déclare « Model year » = {my.raw_value} alors que la période de modèle "
                                f"sélectionnée dans la valise est {doc.vehicle.model_period}. Ces deux informations ne "
                                "désignent pas la même chose (donnée calibrage ECU vs sélection manuelle/automatique) ; "
                                "aucune n'est la date de fabrication. Vérifier la sélection véhicule et la plaque constructeur."),
                caveats=["Ne pas corriger automatiquement l'une par l'autre"],
            ))
    return out


def analyse_document(doc: ParsedDocument) -> list[Finding]:
    findings: list[Finding] = []
    if doc.live_data:
        idx = ParamIndex(doc.live_data)
        findings += fuel_trim_findings(idx, "live_data")
        findings += target_actual_findings(idx, "live_data")
        findings += condition_findings(idx, "live_data")
        findings += sentinel_findings(doc.live_data, "live_data")
        findings += identification_conflicts(doc)
    for i, ff in enumerate(doc.freeze_frames, 1):
        ctx = f"freeze_frame_{ff.dtc_original or i}"
        idx = ParamIndex(ff.parameters)
        findings += freeze_frame_context(ff.parameters, doc)
        findings += fuel_trim_findings(idx, ctx)
        findings += target_actual_findings(idx, ctx)
        findings += condition_findings(idx, ctx)
        findings += sentinel_findings(ff.parameters, ctx)
    for p in doc.all_parameters():
        p.processing_status = "analysed"
    return findings


def compare_params(a: list[LiveParameter], b: list[LiveParameter]) -> list[dict]:
    """Comparaison paramètre à paramètre (même nom + même occurrence + même unité)."""
    key = lambda p: (p.original_name.lower(), p.occurrence)
    bmap = {key(p): p for p in b}
    rows = []
    for p in a:
        q: Optional[LiveParameter] = bmap.get(key(p))
        if not q:
            continue
        row = {"name": p.original_name, "a": p.raw_value, "b": q.raw_value, "unit": p.raw_unit,
               "a_ref": p.uid, "b_ref": q.uid, "comparable": True, "delta": None}
        if p.raw_unit.strip().lower() != q.raw_unit.strip().lower():
            row["comparable"] = False
            row["note"] = "Unités différentes"
        elif p.numeric_value is not None and q.numeric_value is not None:
            row["delta"] = round(q.numeric_value - p.numeric_value, 4)
        if any(x.status in (ParameterStatus.SUSPECTED_SENTINEL, ParameterStatus.UNSUPPORTED) for x in (p, q)):
            row["comparable"] = False
            row["note"] = "Valeur non exploitable (sentinelle / non supportée)"
        rows.append(row)
    return rows
