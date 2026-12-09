"""Rapport PDF professionnel (ReportLab) — version technique ou version client simplifiée."""
from __future__ import annotations

import io
from datetime import datetime
from typing import Optional
from xml.sax.saxutils import escape

from reportlab.graphics.charts.barcharts import HorizontalBarChart
from reportlab.graphics.shapes import Drawing, String
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import (Image, KeepTogether, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table,
                                TableStyle)

NAVY = colors.HexColor("#0B1426")
ELECTRIC = colors.HexColor("#1F6FEB")
CYAN = colors.HexColor("#22D3EE")
GRAPHITE = colors.HexColor("#1C2230")
SEV_COLORS = {"critique": colors.HexColor("#E5484D"), "important": colors.HexColor("#F5A524"),
              "attention": colors.HexColor("#EAB308"), "info": colors.HexColor("#64748B")}
FIELD_FR = {"make": "Marque", "model": "Modèle", "model_period": "Période de modèle", "model_year_selected": "Année modèle (sélection)",
            "model_year_ecu": "Année modèle (calculateur)", "engine_code": "Code moteur", "model_code": "Code modèle",
            "model_code_ecu": "Code modèle (calculateur)", "region": "Région", "odometer_km": "Kilométrage (km)",
            "fuel": "Carburant", "cylinders": "Cylindres", "transmission": "Transmission", "destination": "Destination",
            "manufacture_date": "Date de fabrication", "generation": "Génération", "displacement_cc": "Cylindrée (cm³)",
            "power": "Puissance", "engine_family_description": "Motorisation", "color": "Couleur", "trim": "Finition",
            "equipment": "Équipements"}
STATUS_FR = {"report": "rapport", "ecu": "calculateur", "derived": "déduit", "researched": "recherché",
             "user": "saisi", "unknown": "inconnu", "not_applicable": "non déduit"}

styles = getSampleStyleSheet()
H1 = ParagraphStyle("h1", parent=styles["Heading1"], textColor=NAVY, fontSize=16, spaceAfter=6)
H2 = ParagraphStyle("h2", parent=styles["Heading2"], textColor=ELECTRIC, fontSize=12.5, spaceBefore=8, spaceAfter=4)
BODY = ParagraphStyle("b", parent=styles["BodyText"], fontSize=8.8, leading=11.5)
SMALL = ParagraphStyle("s", parent=BODY, fontSize=7.5, leading=9.5, textColor=colors.HexColor("#475569"))


def P(text, style=BODY):
    return Paragraph(escape(str(text if text is not None else "—")), style)


def _table(rows, widths, header=True):
    t = Table(rows, colWidths=widths, repeatRows=1 if header else 0)
    st = [("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#CBD5E1")),
          ("VALIGN", (0, 0), (-1, -1), "TOP"), ("FONTSIZE", (0, 0), (-1, -1), 7.8)]
    if header:
        st += [("BACKGROUND", (0, 0), (-1, 0), NAVY), ("TEXTCOLOR", (0, 0), (-1, 0), colors.white)]
    t.setStyle(TableStyle(st))
    return t


def _trim_chart(findings: list[dict], params_by_uid: dict) -> Optional[Drawing]:
    """Barres des corrections de richesse (valeurs réelles uniquement, en points de %)."""
    items = []
    for f in findings:
        if f["id"].startswith("fuel_trim") or f["id"].startswith("af_learning"):
            for e in f["evidence"]:
                p = params_by_uid.get(e["ref"])
                if p and p.get("numeric_value") is not None and p.get("raw_unit") == "%":
                    items.append((p["original_name"][:42], p["numeric_value"]))
    if not items:
        return None
    d = Drawing(170 * mm, 12 * len(items) + 40)
    c = HorizontalBarChart()
    c.x, c.y, c.width, c.height = 75 * mm, 20, 90 * mm, 12 * len(items)
    c.data = [[v for _, v in items]]
    c.categoryAxis.categoryNames = [n for n, _ in items]
    c.categoryAxis.labels.fontSize = 6.5
    c.categoryAxis.labels.boxAnchor = "e"
    c.categoryAxis.labels.dx = -4
    c.categoryAxis.labels.fontName = "Helvetica"
    c.categoryAxis.joinAxisMode = "left"
    c.valueAxis.labels.fontSize = 6.5
    lim = max(abs(v) for _, v in items) * 1.2 or 1
    c.valueAxis.valueMin, c.valueAxis.valueMax = -lim, lim
    c.bars[0].fillColor = ELECTRIC
    d.add(c)
    d.add(String(0, 4, "Corrections de richesse / apprentissages (%) — valeurs extraites du rapport", fontSize=7))
    return d


def build_report(case: dict, docs_params: list[dict], *, version: str = "technique",
                 garage: Optional[dict] = None, vehicle_image: Optional[bytes] = None,
                 test_results: Optional[list[dict]] = None) -> bytes:
    buf = io.BytesIO()
    garage = garage or {}

    def on_page(canvas, doc):
        canvas.saveState()
        canvas.setFillColor(NAVY)
        canvas.rect(0, A4[1] - 14 * mm, A4[0], 14 * mm, fill=1, stroke=0)
        canvas.setFillColor(colors.white)
        canvas.setFont("Helvetica-Bold", 10)
        canvas.drawString(12 * mm, A4[1] - 9 * mm, garage.get("name") or "AutoDiag AI Pro")
        canvas.setFont("Helvetica", 7)
        canvas.drawRightString(A4[0] - 12 * mm, A4[1] - 9 * mm, " · ".join(x for x in (garage.get("phone"), garage.get("email"), garage.get("address")) if x))
        canvas.setFillColor(colors.HexColor("#64748B"))
        canvas.drawString(12 * mm, 8 * mm, f"Rapport {version} — généré le {datetime.now():%d/%m/%Y %H:%M} — page {doc.page}")
        canvas.restoreState()

    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=12 * mm, rightMargin=12 * mm, topMargin=20 * mm, bottomMargin=14 * mm,
                            title="Rapport AutoDiag AI Pro")
    story = []
    if garage.get("logo"):
        try:
            story.append(Image(io.BytesIO(garage["logo"]), width=30 * mm, height=15 * mm, kind="proportional"))
        except Exception:
            pass
    prof = case.get("profile", {}).get("fields", {})
    v = lambda k: (prof.get(k) or {}).get("value")
    story.append(P(f"{v('make') or ''} {v('model') or ''} — {v('engine_code') or 'moteur non identifié'}", H1))
    if vehicle_image:
        story.append(Image(io.BytesIO(vehicle_image), width=120 * mm, height=60 * mm, kind="proportional"))
        story.append(P(case.get("profile", {}).get("visual", {}).get("disclaimer", ""), SMALL))

    # Véhicule
    story.append(P("Présentation du véhicule", H2))
    rows = [["Champ", "Valeur", "Origine", "Remarque"]]
    for k, f in prof.items():
        if f.get("value") is None and version == "client":
            continue
        rows.append([P(FIELD_FR.get(k, k)), P(f.get("value")), P(STATUS_FR.get(f.get("status"), f.get("status"))), P(f.get("note") or "", SMALL)])
    story.append(_table(rows, [35 * mm, 55 * mm, 22 * mm, 74 * mm]))
    if case.get("profile", {}).get("conflicts"):
        story.append(P("Incohérences d'identification : " + ", ".join(case["profile"]["conflicts"]), SMALL))

    synth = case.get("agents", {}).get("synthesis", {})
    if version == "client":
        story.append(P("Résumé", H2))
        story.append(P(synth.get("client_summary")))
        story.append(P("Défauts relevés", H2))
        for c in case.get("dtc_cards", []):
            k = c.get("knowledge") or {}
            story.append(P(f"{c['original']} — {k.get('title_fr') or c.get('description_report') or ''}"))
        story.append(P("Prochaines étapes", H2))
        for s in synth.get("diagnostic_plan", [])[:6]:
            story.append(P(f"{s['order']}. {s['action']}"))
        story.append(P("Ce document résume une analyse de données de diagnostic ; il ne constitue pas un devis ni une "
                       "garantie de réparation.", SMALL))
        doc.build(story, onFirstPage=on_page, onLaterPages=on_page)
        return buf.getvalue()

    # DTC
    story.append(P("Codes défaut (liste complète)", H2))
    rows = [["Code original", "Normalisé", "Statut", "Calculateur", "Description"]]
    for c in case.get("dtc_cards", []):
        k = c.get("knowledge") or {}
        rows.append([P(c["original"]), P(c["normalized"]), P(c["status"]), P(c.get("ecu") or "—"),
                     P((k.get("title_fr") or "") + " / " + (c.get("description_report") or ""))])
    story.append(_table(rows, [24 * mm, 22 * mm, 30 * mm, 30 * mm, 80 * mm]) if len(rows) > 1 else P("Aucun DTC dans les documents importés."))

    # Constats
    story.append(P("Analyse des données (constats déterministes)", H2))
    params_by_uid = {p["uid"]: p for p in docs_params}
    chart = _trim_chart(case.get("findings", []), params_by_uid)
    if chart:
        story.append(chart)
    for f in case.get("findings", []):
        story.append(KeepTogether([P(f"[{f['severity'].upper()}] {f['title']}", ParagraphStyle("f", parent=BODY,
                                   textColor=SEV_COLORS.get(f["severity"], NAVY), fontName="Helvetica-Bold")),
                                   P(f["interpretation"]), P(" ; ".join(f.get("caveats", [])), SMALL)]))

    # Hypothèses
    story.append(P("Causes probables (sans pourcentage de certitude)", H2))
    for h in case.get("deterministic_hypotheses", []):
        block = [P(f"{h['title']} — confiance : {h['confidence']}", ParagraphStyle("hh", parent=BODY, fontName="Helvetica-Bold"))]
        block += [P("+ " + e["statement"]) for e in h.get("supporting", [])]
        block += [P("− " + e["statement"]) for e in h.get("contradicting", [])]
        block += [P("? " + m, SMALL) for m in h.get("missing_data", [])]
        block += [P("Test : " + t) for t in h.get("discriminating_tests", [])]
        story.append(KeepTogether(block))
    for name in ("mechanical", "electrical", "counter"):
        a = case.get("agents", {}).get(name)
        if a:
            story.append(P(f"Analyse IA — {name}", H2))
            for h in a.get("hypotheses", a.get("challenges", [])):
                story.append(P(f"• {h.get('title') or h.get('hypothesis_title')} ({h.get('confidence') or h.get('verdict')})"))

    # Plan
    story.append(P("Plan de diagnostic et solutions conditionnelles", H2))
    if synth.get("origin") == "deterministic":
        story.append(P("Synthèse produite sans IA (règles déterministes uniquement).", SMALL))
    for s in synth.get("diagnostic_plan", []):
        story.append(P(f"{s['order']}. {s['action']} {('— ' + s['condition']) if s.get('condition') else ''}"))
    for s in synth.get("conditional_solutions", []):
        story.append(P("• " + s))
    story.append(P("Après réparation", H2))
    for s in synth.get("post_repair_checks", []):
        story.append(P("• " + s))
    if test_results:
        story.append(P("Résultats des tests réalisés", H2))
        rows = [["Test", "Mesure", "Résultat"]] + [[P(t["instruction"]), P(f"{(t.get('measurement') or {}).get('value')} {(t.get('measurement') or {}).get('unit', '')}"),
                                                    P(t.get("outcome"))] for t in test_results]
        story.append(_table(rows, [100 * mm, 40 * mm, 46 * mm]))

    # Sources
    story.append(PageBreak())
    story.append(P("Sources Internet consultées", H2))
    srcs = [s for r in case.get("research", []) for s in r.get("sources", [])]
    if not srcs:
        story.append(P("Aucune source consultée (recherche non configurée ou sans résultat)."))
    rows = [["Titre", "URL", "Type", "Compatibilité"]] + [[P(s["title"][:90], SMALL), P(s["url"], SMALL), P(s["source_class"], SMALL),
                                                          P(s["vehicle_compatibility"], SMALL)] for s in srcs[:80]]
    if srcs:
        story.append(_table(rows, [55 * mm, 85 * mm, 22 * mm, 24 * mm]))

    story.append(P("Conclusion et incertitudes", H2))
    story.append(P(synth.get("technical_summary")))
    for u in synth.get("uncertainties", []):
        story.append(P("• " + u, SMALL))
    for lim in sorted({l for r in case.get("research", []) for l in r.get("limitations", [])}):
        story.append(P("Limite de recherche : " + lim, SMALL))
    for w in case.get("warnings", []):
        story.append(P("Avertissement : " + w, SMALL))
    doc.build(story, onFirstPage=on_page, onLaterPages=on_page)
    return buf.getvalue()
