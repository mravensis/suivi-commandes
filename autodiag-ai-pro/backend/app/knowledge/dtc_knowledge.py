"""Connaissances DTC génériques (SAE J2012) — point de départ, JAMAIS une conclusion.

Chaque entrée est marquée `verification="generic_sae_unverified"` : la description et les
causes sont celles de la définition SAE générique et des mécanismes physiques connus. Le
moteur Deep Research doit les confirmer/infirmer avec des sources compatibles avec le
véhicule (constructeur, moteur, génération) avant affichage comme « vérifié ».

Les règles `checks` sont des prédicats déterministes sur les paramètres disponibles : elles
produisent des preuves favorables / contradictoires, jamais un pourcentage.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, Optional

from app.analysis.param_index import ParamIndex


@dataclass
class Check:
    """Prédicat sur les données ; retourne (verdict, phrase) avec verdict in {'for','against',None}."""
    description: str
    fn: Callable[[ParamIndex], tuple[Optional[str], str]]


@dataclass
class CauseTemplate:
    id: str
    title: str
    category: str
    checks: list[Check] = field(default_factory=list)
    missing_if_absent: list[str] = field(default_factory=list)  # motifs de paramètres utiles
    tests: list[str] = field(default_factory=list)
    confirm: list[str] = field(default_factory=list)


@dataclass
class DtcEntry:
    base: str
    title_en: str
    title_fr: str
    system: str
    mechanism: str
    severity: str
    symptoms: list[str]
    consequences: list[str]
    causes: list[CauseTemplate]
    related: list[str]
    post_repair: list[str]
    tools: list[str]
    verification: str = "generic_sae_unverified"


def _v(idx: ParamIndex, pat: str) -> Optional[float]:
    return idx.value(pat)


def _purge_check(idx: ParamIndex):
    duty = _v(idx, r"evap.*purge.*(vsv|vacuum switching)|purge cut")
    if duty is None:
        return None, "Commande de purge EVAP absente des données"
    if duty == 0:
        return None, (f"Purge EVAP commandée à {duty} % lors de l'enregistrement : une électrovanne bloquée ouverte "
                      "reste possible (débit non commandé) — test d'étanchéité de l'électrovanne requis")
    return "for", f"Purge EVAP active ({duty} %) au moment de l'enregistrement"


def _all_zones_rich(idx: ParamIndex):
    vals = [p.numeric_value for p in idx.find(r"^a/f learning value", numeric=True)]
    if not vals:
        return None, "Valeurs d'apprentissage par zone indisponibles"
    if all(v < 0 for v in vals):
        return "for", f"Apprentissages négatifs dans toutes les zones ({', '.join(f'{v:+g}' for v in vals)} %) : excès de carburant global"
    return "against", "Apprentissages de signes différents selon la charge"


def _idle_dominant(idx: ParamIndex):
    idle = _v(idx, r"^a/f learning value idle")
    high = _v(idx, r"^a/f learning value high")
    if idle is None or high is None:
        return None, "Comparaison ralenti / forte charge impossible"
    if abs(idle) > abs(high) * 1.5:
        return "for", (f"Correction au ralenti ({idle:+g} %) nettement supérieure à la forte charge ({high:+g} %) : "
                       "cause dont l'effet relatif diminue quand le débit augmente (fuite d'injecteur, purge, dilution d'huile)")
    return "against", f"Correction ralenti ({idle:+g} %) comparable à la forte charge ({high:+g} %)"


def _maf_check(idx: ParamIndex):
    maf = _v(idx, r"mass air flow \(maf\)( sensor)?$")
    status = idx.first(r"^mass air flow \(maf\) circuit$")
    txt = f"MAF = {maf} g/s" if maf is not None else "MAF indisponible"
    if status:
        txt += f", état circuit = {status.raw_value}"
    return None, txt + " — un débitmètre surestimant l'air enrichirait le mélange ; valeur de référence à rechercher"


def _ect_check(idx: ParamIndex):
    ect = _v(idx, r"^coolant temperature$")
    iat = _v(idx, r"^intake air temperature \(iat\)$|^intake air$")
    if ect is None:
        return None, "Température moteur indisponible"
    if ect < 70 and (_v(idx, r"^engine run time$") or 0) > 600:
        return "for", f"Température moteur basse ({ect} °C) après un long fonctionnement : capteur ECT/thermostat à contrôler"
    return None, f"Température moteur {ect} °C ; IAT {iat} °C (cohérence à vérifier à froid moteur reposé)"


def _af_sensor_check(idx: ParamIndex):
    af = _v(idx, r"^a/f oxygen sensor \(bank 1 sensor 1\)$|^air-fuel\(af\) oxygen")
    tgt = _v(idx, r"^target air/fuel ratio$")
    rear_v = _v(idx, r"^oxygen sensor voltage \(bank 1 sensor 2\)$")
    lt_rear = _v(idx, r"^long fuel trim.*sensor 2")
    parts = []
    if af is not None and tgt is not None:
        parts.append(f"Sonde A/F amont λ ≈ {af} pour une consigne {tgt}")
    if rear_v is not None:
        parts.append(f"tension sonde aval {rear_v} V")
    if lt_rear is not None:
        parts.append(f"correction sonde aval {lt_rear:+g} %")
    txt = ", ".join(parts) or "Données sonde insuffisantes"
    if rear_v is not None and rear_v == 0.0:
        txt += " (tension aval nulle : sonde aval froide/réchauffeur inactif — non exploitable pour confirmer la richesse)"
    return None, txt + ". Un biais de la sonde amont fausserait la régulation : comparaison avec analyseur 4/5 gaz nécessaire"


def _misfire_check(idx: ParamIndex):
    total = _v(idx, r"^all cylinders misfire count$")
    per = [p.numeric_value for p in idx.find(r"^cylinder \d misfire count$", numeric=True)]
    if total:
        return "for", (f"{int(total)} ratés comptés au total (compteurs individuels : {per}) : un excès de carburant peut "
                       "provoquer des ratés, et des ratés peuvent fausser la lecture de richesse")
    return None, "Aucun raté compté"


P0172_CAUSES = [
    CauseTemplate("p0172_injector_leak", "Injecteur(s) fuyard(s) ou débit excessif", "fuel",
                  [Check("Correction dominante au ralenti", _idle_dominant), Check("Excès global", _all_zones_rich),
                   Check("Ratés", _misfire_check)],
                  ["injector", "fuel pressure"],
                  ["Test de chute de pression carburant moteur arrêté (maintien de pression)",
                   "Test d'équilibrage / débit injecteurs sur banc",
                   "Contrôle des bougies (encrassement noir sur un cylindre)"],
                  ["Chute de pression anormale en maintien", "Débit d'un injecteur hors tolérance constructeur"]),
    CauseTemplate("p0172_evap_purge", "Électrovanne de purge EVAP bloquée ouverte / canister saturé", "fuel",
                  [Check("Commande de purge", _purge_check), Check("Correction dominante au ralenti", _idle_dominant)],
                  ["purge", "evap"],
                  ["Débrancher/obturer la purge et observer l'évolution de STFT au ralenti",
                   "Test d'étanchéité de l'électrovanne de purge non alimentée (vacuum)",
                   "Test actif de l'électrovanne de purge avec la valise (si disponible)"],
                  ["STFT remonte nettement purge obturée", "Électrovanne passante non alimentée"]),
    CauseTemplate("p0172_fuel_pressure", "Pression carburant trop élevée (régulateur)", "fuel",
                  [Check("Excès global", _all_zones_rich)],
                  ["fuel pressure"],
                  ["Mesure de pression carburant au manomètre comparée à la valeur constructeur"],
                  ["Pression mesurée supérieure à la spécification constructeur"]),
    CauseTemplate("p0172_af_sensor", "Biais de la sonde A/F amont", "sensor",
                  [Check("Cohérence sonde", _af_sensor_check)],
                  ["a/f", "oxygen"],
                  ["Analyse des gaz (CO, HC, O2, λ) comparée à la lecture sonde",
                   "Test de réponse de la sonde A/F (test actif de richesse Toyota si disponible)"],
                  ["λ mesuré à l'analyseur incohérent avec la sonde"]),
    CauseTemplate("p0172_maf", "Débitmètre (MAF) surestimant le débit d'air", "air",
                  [Check("Débit d'air", _maf_check)],
                  ["maf", "mass air flow"],
                  ["Comparer MAF mesuré au débit théorique (cylindrée, régime, rendement volumétrique)",
                   "Inspection visuelle de l'élément sensible (contamination)"],
                  ["MAF hors valeurs de référence constructeur à régime stabilisé"]),
    CauseTemplate("p0172_ect", "Information température moteur erronée (capteur ECT / thermostat)", "sensor",
                  [Check("Température moteur", _ect_check)],
                  ["coolant"],
                  ["Comparer ECT et IAT moteur froid reposé (> 8 h)", "Contrôle de la montée en température / thermostat"],
                  ["Écart ECT/IAT anormal moteur froid", "Température réelle différente de la lecture"]),
    CauseTemplate("p0172_oil_dilution", "Dilution de l'huile par du carburant (vapeurs aspirées par le recyclage des gaz de carter)", "fuel",
                  [Check("Correction dominante au ralenti", _idle_dominant)],
                  [],
                  ["Contrôle du niveau et de l'odeur d'essence dans l'huile",
                   "Débrancher le reniflard (PCV) et observer STFT"],
                  ["Niveau d'huile en hausse / odeur carburant ; STFT varie nettement reniflard débranché"]),
]

DTC_DB: dict[str, DtcEntry] = {
    "P0172": DtcEntry(
        base="P0172", title_en="System Too Rich (Bank 1)", title_fr="Mélange trop riche (banc 1)", system="Gestion moteur / régulation de richesse",
        mechanism=("Le calculateur a dû retirer du carburant (corrections négatives) au-delà de sa limite de "
                   "diagnostic pendant une durée donnée, en boucle fermée."),
        severity="moyenne — à traiter rapidement (risque catalyseur et surconsommation)",
        symptoms=["Surconsommation", "Odeur d'essence", "Fumée noire possible", "Ralenti instable possible", "Ratés possibles"],
        consequences=["Surchauffe/détérioration du catalyseur", "Encrassement des bougies", "Dilution de l'huile"],
        causes=P0172_CAUSES,
        related=["P0171", "P0174", "P0175", "P0300", "P0301", "P0302", "P0303", "P0304", "P0420", "P2195", "P2196", "P0441", "P0455"],
        post_repair=["Effacer les DTC puis réinitialiser les apprentissages de richesse selon procédure constructeur",
                     "Rouler un cycle de conduite complet ; vérifier STFT/LTFT moteur chaud et le moniteur Fuel System",
                     "Ne pas considérer la disparition immédiate du DTC après effacement comme preuve de réparation"],
        tools=["Valise Autel MX900 (Live Data, tests actifs)", "Manomètre de pression carburant", "Analyseur de gaz",
               "Multimètre", "Pompe à vide manuelle"],
    ),
    "P0171": DtcEntry(
        base="P0171", title_en="System Too Lean (Bank 1)", title_fr="Mélange trop pauvre (banc 1)", system="Gestion moteur / régulation de richesse",
        mechanism="Le calculateur a dû ajouter du carburant au-delà de sa limite de diagnostic, en boucle fermée.",
        severity="moyenne", symptoms=["Ralenti instable", "Trous à l'accélération", "Ratés possibles"],
        consequences=["Ratés, surchauffe de combustion"],
        causes=[], related=["P0172", "P0174", "P0300", "P0101"],
        post_repair=["Réinitialiser les apprentissages de richesse et vérifier les corrections après cycle de conduite"],
        tools=["Fumigène (détection prise d'air)", "Manomètre de pression carburant", "Valise"],
    ),
}


def lookup(base_code: Optional[str]) -> Optional[DtcEntry]:
    return DTC_DB.get((base_code or "").upper())
