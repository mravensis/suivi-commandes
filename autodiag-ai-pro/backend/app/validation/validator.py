"""Agent 2 — validation déterministe des paramètres Autel.

Aucune valeur n'est déclarée « en panne » ici. Le validateur classe chaque paramètre
(exploitable, non supporté, sentinelle probable, état logique, compteur, apprentissage,
historique, dépendant d'un test actif, physiquement incohérent) et explique pourquoi.
"""
from __future__ import annotations

import re
from collections import defaultdict
from typing import Iterable

from app.knowledge.param_catalog import family_of, nature_of, translate_fr
from app.schemas.models import LiveParameter, ParameterStatus, ParsedDocument, ValueKind

# Valeurs « bouchon » fréquentes dans les trames (bornes de codage 8/16 bits, etc.).
# Une sentinelle est une HYPOTHÈSE à vérifier, jamais une panne.
SENTINEL_VALUES: dict[float, str] = {
    51199.0: "51199 = 0xC7FF : valeur récurrente sur les régimes individuels de cylindres ; donnée probablement "
             "non calculée dans ces conditions (borne/valeur par défaut), à confirmer par la documentation ou un test actif",
    65535.0: "65535 = 0xFFFF : valeur maximale sur 16 bits, typique d'une donnée non initialisée/non disponible",
    65534.0: "65534 = 0xFFFE : valeur réservée/invalide fréquente sur 16 bits",
    32767.0: "32767 = 0x7FFF : borne haute signée 16 bits",
    -32768.0: "-32768 = 0x8000 : borne basse signée 16 bits",
    4294967295.0: "0xFFFFFFFF : valeur maximale sur 32 bits",
    -1024.0: "-1024 : borne basse d'échelle probable (puissance de 2), valeur vraisemblablement non calculée",
}
# Bas d'échelle OBD des températures (octet brut 0 → -40 °C).
TEMP_FLOOR = -40.0
REPEATED_IMPEDANCE_HINT = 21247.0  # ≈ 21247.67/21247.68 Ω observé sur plusieurs véhicules différents

UNSUPPORTED_WORDS = {"unsupport", "unsupported", "not support", "not supported"}
UNAVAILABLE_WORDS = {"unavailable", "not available", "not avl", "na", "n/a", "--", ""}


def _norm(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", name.lower())


def _plausibility(p: LiveParameter) -> list[str]:
    """Contrôles physiques grossiers (bornes larges, indépendantes du moteur)."""
    v, u, n = p.numeric_value, p.raw_unit.strip().lower(), p.original_name.lower()
    if v is None:
        return []
    issues = []
    if u in ("°c", "c", "degc"):
        if v < -60 or v > 1300:
            issues.append(f"Température {v} °C hors domaine physique plausible")
    if u == "%" and ("fuel trim" in n or "short ft" in n or "long ft" in n) and abs(v) > 100:
        issues.append(f"Correction de richesse {v} % hors domaine (±100 %)")
    if u in ("kpa",) and v < 0 and any(k in n for k in ("absolute", "atmospher", "atmosphere", "manifold", "(map)")):
        issues.append("Pression absolue négative impossible")
    if u in ("v",) and ("battery" in n or "+bm" in n) and (v < 0 or v > 32):
        issues.append(f"Tension batterie {v} V hors domaine plausible")
    if u == "rpm" and n.startswith("engine speed") and "cylinder" not in n and v > 12000:
        issues.append(f"Régime {v} tr/min hors domaine plausible")
    if u in ("km/h",) and (v < 0 or v > 400):
        issues.append(f"Vitesse {v} km/h hors domaine plausible")
    return issues


def validate_parameters(params: list[LiveParameter]) -> None:
    """Valide en place une liste de paramètres d'UN même document/section."""
    support_map: dict[str, bool] = {}
    for p in params:
        p.family = family_of(p.original_name)
        p.name_fr, method = translate_fr(p.original_name)
        if method == "glossaire":
            p.status_reasons.append("Traduction automatique par glossaire (à relire)")
        if nature_of(p.original_name) == "support_flag":
            base = re.sub(r"\s*supported\s*$", "", p.original_name, flags=re.I)
            supported = p.raw_value.strip().lower() in ("support", "supported", "yes", "on")
            support_map[_norm(base)] = supported

    for p in params:
        reasons: list[str] = []
        raw_l = p.raw_value.strip().lower()
        nature = nature_of(p.original_name)
        status: ParameterStatus

        if nature == "support_flag":
            status = ParameterStatus.SUPPORT_FLAG
            reasons.append("Indicateur de support d'un autre paramètre (pas une mesure)")
        elif raw_l in UNSUPPORTED_WORDS:
            status = ParameterStatus.UNSUPPORTED
            reasons.append("Valeur « Unsupport » renvoyée par le calculateur")
        elif raw_l in UNAVAILABLE_WORDS or p.value_kind == ValueKind.EMPTY:
            status = ParameterStatus.UNAVAILABLE
            reasons.append("Valeur indisponible dans ce rapport")
        elif support_map.get(_norm(p.original_name)) is False:
            status = ParameterStatus.UNSUPPORTED
            reasons.append("Le calculateur déclare ce paramètre NON supporté (ligne « … supported = Unsupport ») : "
                           "la valeur affichée n'est pas une mesure")
        elif p.value_kind == ValueKind.NUMERIC and p.numeric_value in SENTINEL_VALUES:
            status = ParameterStatus.SUSPECTED_SENTINEL
            reasons.append(SENTINEL_VALUES[p.numeric_value])
        elif (p.value_kind == ValueKind.NUMERIC and p.numeric_value == TEMP_FLOOR
              and p.raw_unit.strip().lower() in ("°c", "c")):
            status = ParameterStatus.SUSPECTED_SENTINEL
            reasons.append("-40 °C = bas d'échelle OBD (octet brut 0) : souvent une valeur par défaut "
                           "si le capteur n'est pas lu ; plausible seulement par grand froid")
        elif (p.value_kind == ValueKind.NUMERIC and p.numeric_value is not None
              and "impedance" in p.original_name.lower() and abs(p.numeric_value - REPEATED_IMPEDANCE_HINT) < 1.0):
            status = ParameterStatus.SUSPECTED_SENTINEL
            reasons.append("Impédance ≈ 21247.7 Ω observée à l'identique sur plusieurs véhicules différents : "
                           "valeur probablement non mesurée (calcul seulement dans des conditions précises)")
        elif _plausibility(p):
            status = ParameterStatus.PHYSICALLY_IMPLAUSIBLE
            reasons.extend(_plausibility(p))
        elif p.value_kind == ValueKind.STATE:
            status = ParameterStatus.STATE
            reasons.append("État logique : à interpréter selon les conditions, pas une anomalie en soi")
        elif nature == "active_test_dependent":
            status = ParameterStatus.ACTIVE_TEST_DEPENDENT
            reasons.append("Valeur dépendante d'un test actif / d'un mode de contrôle")
        elif nature == "learned_value":
            status = ParameterStatus.LEARNED_VALUE
            reasons.append("Valeur d'apprentissage/adaptation (cumul dans le temps, pas une mesure instantanée)")
        elif nature == "historical":
            status = ParameterStatus.HISTORICAL
            reasons.append("Valeur historique / mémorisée")
        elif nature == "counter":
            status = ParameterStatus.COUNTER
            reasons.append("Compteur")
        else:
            status = ParameterStatus.VALID
        p.status = status
        p.status_reasons = reasons + [r for r in p.status_reasons if r not in reasons]
        p.processing_status = "validated"


def validate_document(doc: ParsedDocument) -> ParsedDocument:
    validate_parameters(doc.live_data)
    for ff in doc.freeze_frames:
        validate_parameters(ff.parameters)
    for d in doc.dtcs:
        d.processing_status = "validated"
    return doc


def cross_document_repeated_values(docs: Iterable[ParsedDocument]) -> list[dict]:
    """Détecte des valeurs numériques non triviales identiques sur des VÉHICULES différents
    pour un même paramètre — indice fort de valeur sentinelle (ex. 21247.68 Ω)."""
    seen: dict[tuple[str, float], set[str]] = defaultdict(set)
    for d in docs:
        for p in d.all_parameters():
            v = p.numeric_value
            if v is None:
                continue
            non_trivial = abs(v) >= 1000 and v != int(v)
            if non_trivial or v in SENTINEL_VALUES:
                seen[(_norm(p.original_name), round(v, 1))].add(d.vehicle_fingerprint or d.document_id)
    return [{"parameter": k[0], "value": k[1], "vehicles": len(v)} for k, v in seen.items() if len(v) > 1]
