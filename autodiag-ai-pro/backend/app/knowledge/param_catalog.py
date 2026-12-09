"""Catalogue déterministe des paramètres Live Data : famille, traduction française, nature.

Aucune valeur de référence constructeur n'est stockée ici : les références sont obtenues
par le moteur de recherche (avec source) ou saisies par le technicien. Ce module ne fait
que classer et traduire.
"""
from __future__ import annotations

import re
from typing import Optional

# Ordre important : la première règle qui correspond gagne.
FAMILY_RULES: list[tuple[str, list[str]]] = [
    ("identification", [r"^model code$", r"^engine type$", r"^model year$", r"^destination$", r"^cylinder number$",
                        r"^transmission type", r"^system identification$", r"^current fuel type$", r"^obd requirements$",
                        r"^variable nozzle turbocharger \(vnt\) type$"]),
    ("diagnostic_obd", [r"\bmonitor", r"\bmil\b", r"malfunction indicator", r"\bdtc\b", r"trouble code", r"code numbers",
                        r"check mode", r"tc terminal", r"warm-up cycle", r"key cycle", r"complete parts"]),
    ("hybride_electrique", [r"\bhv\b", r"hybrid", r"\bmg[12]\b", r"inverter", r"\bsoc\b", r"boost converter", r"engine independent"]),
    ("egr", [r"\begr\b", r"exhaust gas recirculation"]),
    ("fap", [r"\bdpf\b", r"particulate", r"\bsoot\b", r"\bpm\b", r"diesel particulate"]),
    ("scr_adblue", [r"\bscr\b", r"urea", r"adblue", r"\bnox\b", r"\bdef\b"]),
    ("richesse", [r"fuel trim", r"short ft", r"long ft", r"\ba/f\b", r"air.?fuel", r"oxygen", r"\bo2\b", r"\boxs",
                  r"lambda", r"fuel system status", r"purge density", r"\bafs\b"]),
    ("suralimentation", [r"turbo", r"variable nozzle", r"\bvnt\b", r"\bvn\b", r"booster", r"boost pressure"]),
    ("injection", [r"inject", r"common rail", r"\brail\b", r"pilot", r"fuel pressure", r"fuel temperature",
                   r"fuel return", r"pressure discharge", r"pressure control valve", r"pump difference", r"fuel cut",
                   r"\bf/c\b", r"fc tau", r"fuel pump", r"fuel level", r"deposit loss", r"engine stall control"]),
    ("allumage", [r"spark", r"ignition timing", r"ignition advance", r"knock", r"misfire", r"glow", r"rough idle",
                  r"ignition trigger", r"compression leakage", r"speed fluctuation"]),
    ("echappement", [r"catalyst", r"exhaust", r"2nd air", r"secondary air"]),
    ("evap", [r"evap", r"vapor", r"purge", r"vent valve", r"fuel lid", r"fuel filler", r"vacuum pump",
              r"vacuum switching valve \(vsv\) for vent"]),
    ("distribution", [r"\bvvt\b", r"variable valve timing", r"camshaft", r"crankshaft", r"\bocv\b"]),
    ("admission", [r"intake", r"\bmaf\b", r"mass air flow", r"\bmap\b", r"manifold", r"throttle", r"accelerat",
                   r"atmospher", r"\biat\b", r"idle speed control", r"\bisc\b", r"calculate load", r"vehicle load"]),
    ("refroidissement", [r"coolant", r"radiator", r"cooling fan", r"electric fan", r"water pump", r"thermostat"]),
    ("transmission", [r"\batf\b", r"\ba/t\b", r"\bcvt\b", r"shift", r"\bgear\b", r"lock up", r"solenoid", r"torque converter",
                      r"\bsl[tu]?\b", r"\bnt\b", r"\bnin\b", r"\bnout\b", r"\bsp2\b", r"n range", r"neutral", r"transfer",
                      r"sports (up|down)shift", r"sports mode", r"pattern switch"]),
    ("abs_esp", [r"\babs\b", r"\besc\b", r"\besp\b", r"\bvsc\b", r"wheel speed", r"yaw", r"g sensor", r"brake", r"stop lamp"]),
    ("alimentation_electrique", [r"battery", r"\+bm", r"alternat", r"voltage$", r"electrical load", r"electric load",
                                 r"actuator power", r"starter", r"electric duty", r"soak"]),
    ("moteur_general", [r"engine speed", r"engine run", r"engine torque", r"engine oil", r"run time", r"engine start",
                        r"vehicle speed", r"idle", r"engine driving", r"elapsed time", r"distance", r"racing", r"ambient", r"run dist",
                        r"ignition on time", r"judge time", r"request warm-up", r"low revolution"]),
    ("confort_autres", [r"air conditioner", r"power steering", r"\bps\b", r"eco switch", r"immobilizer",
                        r"cruise", r"set/coast", r"res/acc", r"\bst 1\b"]),
]

FAMILY_LABELS_FR = {
    "identification": "Identification calculateur",
    "diagnostic_obd": "Diagnostic OBD / moniteurs",
    "hybride_electrique": "Systèmes hybrides et électriques",
    "egr": "EGR",
    "fap": "FAP / filtre à particules",
    "scr_adblue": "SCR / AdBlue",
    "richesse": "Richesse / sondes",
    "suralimentation": "Suralimentation",
    "injection": "Injection / carburant",
    "allumage": "Allumage / combustion",
    "echappement": "Échappement / catalyseur",
    "evap": "Recyclage vapeurs (EVAP)",
    "distribution": "Distribution / calage variable",
    "admission": "Admission",
    "refroidissement": "Refroidissement",
    "transmission": "Transmission",
    "abs_esp": "ABS / ESP",
    "alimentation_electrique": "Alimentation électrique",
    "moteur_general": "Moteur (général)",
    "confort_autres": "Autres calculateurs / confort",
    "autres": "Autres",
}

# Traductions exactes des paramètres les plus importants (en minuscules).
EXACT_FR = {
    "calculate load": "Charge calculée",
    "vehicle load": "Charge véhicule (absolue)",
    "mass air flow (maf)": "Débit massique d'air (MAF)",
    "manifold absolute pressure (map)": "Pression absolue collecteur (MAP)",
    "intake air": "Température d'air d'admission",
    "atmosphere pressure": "Pression atmosphérique",
    "atmospheric pressure": "Pression atmosphérique",
    "coolant temperature": "Température liquide de refroidissement",
    "engine speed": "Régime moteur",
    "vehicle speed": "Vitesse véhicule",
    "engine run time": "Temps de fonctionnement moteur",
    "battery voltage": "Tension batterie",
    "+bm voltage": "Tension +BM (alimentation permanente calculateur)",
    "short ft bank 1 sensor 1": "Correction de richesse court terme (STFT) banc 1 sonde 1",
    "short ft bank 1 sensor 2": "Correction de richesse court terme (STFT) banc 1 sonde 2",
    "long fuel trim(ft) (bank 1 sensor 1)": "Correction de richesse long terme (LTFT) banc 1 sonde 1",
    "long fuel trim(ft) (bank 1 sensor 2)": "Correction de richesse long terme (LTFT) banc 1 sonde 2",
    "total fuel trim(ft) (bank 1)": "Correction de richesse totale banc 1",
    "total fuel trim 1": "Correction de richesse totale 1",
    "common rail pressure": "Pression rampe commune (mesurée)",
    "target common rail pressure": "Pression rampe commune (consigne)",
    "fuel temperature": "Température carburant",
    "target booster pressure": "Pression de suralimentation (consigne)",
    "automatic transmission fluid(atf) thermal degradation estimate": "Estimation de dégradation thermique de l'huile ATF",
    "oxygen sensor impedance (bank 1 sensor 2)": "Impédance sonde à oxygène aval (banc 1 sonde 2)",
    "average engine speed of all cylinder": "Régime moyen de tous les cylindres",
    "average engine speed of all cylinders": "Régime moyen de tous les cylindres",
    "catalyst temperature (bank 1 sensor 1)": "Température catalyseur (banc 1 capteur 1, estimée)",
    "catalyst temperature (bank 1 sensor 2)": "Température catalyseur (banc 1 capteur 2, estimée)",
    "model code": "Code modèle (calculateur)",
    "engine type": "Type moteur (calculateur)",
    "model year": "Année modèle (déclarée par le calculateur)",
    "cylinder number": "Nombre de cylindres",
    "transmission type": "Type de transmission",
    "destination": "Destination (marché)",
    "time after dtc cleared": "Temps depuis effacement des DTC",
    "time after diagnostic trouble code(dtc) cleared": "Temps depuis effacement des DTC",
    "distance from dtc cleared": "Distance depuis effacement des DTC",
    "distance from diagnostic trouble code(dtc) cleared": "Distance depuis effacement des DTC",
    "warm-up cycle cleared dtc": "Cycles de chauffe depuis effacement des DTC",
    "warm-up cycle cleared diagnostic trouble code(dtc)": "Cycles de chauffe depuis effacement des DTC",
    "number of emission diagnostic trouble code(dtc)": "Nombre de DTC antipollution (compteur)",
    "code numbers (include history)": "Nombre de codes (historique inclus)",
}

GLOSSARY = [
    ("supported", "supporté ?"), ("bank", "banc"), ("sensor", "capteur"), ("target", "consigne"), ("actual", "réel"),
    ("position", "position"), ("pressure", "pression"), ("temperature", "température"), ("voltage", "tension"),
    ("current", "courant"), ("learning value", "valeur d'apprentissage"), ("learn value", "valeur d'apprentissage"),
    ("learning", "apprentissage"), ("injection", "injection"), ("injector", "injecteur"), ("cylinder", "cylindre"),
    ("misfire count", "compteur de ratés"), ("misfire", "raté d'allumage"), ("throttle", "papillon"),
    ("accelerator", "accélérateur"), ("acceleration sensor", "capteur pédale d'accélérateur"),
    ("heater", "réchauffeur"), ("duty", "rapport cyclique"), ("valve", "vanne"), ("exhaust gas recirculation", "recirculation des gaz d'échappement"),
    ("variable valve timing", "calage variable des soupapes"), ("intake", "admission"), ("exhaust", "échappement"),
    ("engine speed", "régime moteur"), ("engine", "moteur"), ("fuel", "carburant"), ("idle", "ralenti"),
    ("catalyst", "catalyseur"), ("monitor", "moniteur"), ("completed", "terminé"), ("enabled", "activé"),
    ("status", "état"), ("switch", "contacteur"), ("solenoid", "électrovanne"), ("oil", "huile"),
    ("previous trip", "trajet précédent"), ("distance", "distance"), ("time", "temps"), ("count", "compteur"),
    ("history", "historique"), ("correction", "correction"), ("feedback", "rétroaction"), ("speed", "vitesse"),
    ("timing", "calage"), ("period", "durée"), ("pilot", "pilote"), ("main", "principale"),
    ("air conditioner", "climatisation"), ("alternator", "alternateur"), ("starter", "démarreur"),
    ("oxygen", "oxygène"), ("vapor", "vapeur"), ("purge", "purge"), ("result", "résultat"),
]

LEARNED_RE = re.compile(r"learn|long fuel trim|long ft|adaptation|feedback value|purge density|quantity learning", re.I)
COUNTER_RE = re.compile(r"count\b|counter|number of|code numbers|key cycle|warm-up cycle|starter count|cylinder number", re.I)
HISTORICAL_RE = re.compile(r"history|previous trip|since|cleared|from mil|mil on|elapsed|soak|initial |ignition on |"
                           r"total distance|distance travel|run dist|driving time|judge time|from battery", re.I)
ACTIVE_TEST_RE = re.compile(r"active test|test result|check mode|tc terminal|request|test results", re.I)
SUPPORT_FLAG_RE = re.compile(r"\bsupported\s*$", re.I)


def family_of(name: str) -> str:
    n = name.lower()
    for fam, pats in FAMILY_RULES:
        if any(re.search(p, n) for p in pats):
            return fam
    return "autres"


def translate_fr(name: str) -> tuple[str, str]:
    """Retourne (traduction, méthode) ; méthode = 'exact' ou 'glossaire'."""
    key = name.strip().lower()
    if key in EXACT_FR:
        return EXACT_FR[key], "exact"
    out = name
    for en, fr in sorted(GLOSSARY, key=lambda t: -len(t[0])):
        out = re.sub(rf"\b{re.escape(en)}\b", fr, out, flags=re.I)
    return out, "glossaire"


def nature_of(name: str) -> Optional[str]:
    if SUPPORT_FLAG_RE.search(name):
        return "support_flag"
    if ACTIVE_TEST_RE.search(name):
        return "active_test_dependent"
    if LEARNED_RE.search(name):
        return "learned_value"
    if HISTORICAL_RE.search(name):
        return "historical"
    if COUNTER_RE.search(name):
        return "counter"
    return None
