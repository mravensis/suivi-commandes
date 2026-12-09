"""API REST AutoDiag AI Pro (FastAPI). Documentation OpenAPI : /docs."""
from __future__ import annotations

import hashlib
import hmac
import time
import uuid
from datetime import datetime, timezone
from collections import defaultdict, deque
from typing import Optional

from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel
from sqlalchemy import func, select

from app.agents.orchestrator import Orchestrator
from app.config import settings
from app.db.models import Case, ChatMessage, CostEntry, Document, GarageProfile, GuidedRow, Job, SessionLocal, init_db
from app.reports.pdf_report import build_report
from app.research.engine import build_default_engine
from app.schemas.models import ParsedDocument
from app.services import guided as guided_svc
from app.services.assistant import ask
from app.services.comparison import compare_reports
from app.services.importer import import_file
from app.services.jobs import enqueue
from app.services.vehicle_profile import build_profile, same_vehicle, vehicle_context

app = FastAPI(title="AutoDiag AI Pro API", version="0.1.0",
              description="Expertise des rapports Autel MaxiCheck MX900. Aucune connexion au véhicule.")
init_db()


# ------------------------------------------------------------------ sécurité
_hits: dict[str, deque] = defaultdict(deque)


def owner(request: Request) -> str:
    auth = request.headers.get("authorization", "")
    token = auth.removeprefix("Bearer ").strip()
    if not settings.api_tokens:
        if settings.allow_insecure_dev:
            return "dev"
        raise HTTPException(503, "Serveur non configuré : définir API_TOKENS")
    if not any(hmac.compare_digest(token, t) for t in settings.api_tokens):
        raise HTTPException(401, "Jeton invalide")
    who = hashlib.sha256(token.encode()).hexdigest()[:16]
    q, now = _hits[who], time.time()
    while q and now - q[0] > 60:
        q.popleft()
    if len(q) >= settings.rate_limit_per_min:
        raise HTTPException(429, "Trop de requêtes")
    q.append(now)
    return who


def _case(db, case_id: str, who: str) -> Case:
    c = db.get(Case, case_id)
    if c is None or c.owner != who:
        raise HTTPException(404, "Dossier introuvable")
    return c


def _docs(c: Case, phase: Optional[str] = None) -> list[ParsedDocument]:
    return [ParsedDocument.model_validate(d.parsed) for d in c.documents if phase is None or d.phase == phase]


def _month_spend(db, who: str) -> float:
    start = datetime.now(timezone.utc).replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    return float(db.scalar(select(func.coalesce(func.sum(CostEntry.usd), 0.0))
                           .where(CostEntry.owner == who, CostEntry.created_at >= start)) or 0.0)


def _llm():
    eng = build_default_engine()
    return eng, (eng.llm_providers[0] if eng.llm_providers else None)


# --------------------------------------------------------------------- routes
@app.get("/v1/health")
def health():
    eng = build_default_engine()
    return {"status": "ok", "search_providers": [p.name for p in eng.search_providers],
            "llm_providers": [p.name for p in eng.llm_providers], "page_fetcher": bool(eng.fetcher)}


class CaseIn(BaseModel):
    title: str = "Nouveau diagnostic"


@app.post("/v1/cases")
def create_case(body: CaseIn, who: str = Depends(owner)):
    with SessionLocal() as db:
        c = Case(owner=who, title=body.title[:200])
        db.add(c)
        db.commit()
        return {"id": c.id, "title": c.title}


@app.get("/v1/cases")
def list_cases(who: str = Depends(owner)):
    with SessionLocal() as db:
        rows = db.scalars(select(Case).where(Case.owner == who).order_by(Case.created_at.desc())).all()
        return [{"id": c.id, "title": c.title, "created_at": c.created_at, "documents": len(c.documents),
                 "vehicle": (c.vehicle_profile or {}).get("visual", {}).get("query"), "analysed": c.analysis is not None}
                for c in rows]


@app.get("/v1/cases/{case_id}")
def get_case(case_id: str, who: str = Depends(owner)):
    with SessionLocal() as db:
        c = _case(db, case_id, who)
        return {"id": c.id, "title": c.title, "vehicle_profile": c.vehicle_profile, "analysis_mode": c.analysis_mode,
                "documents": [{"id": d.id, "filename": d.filename, "doc_type": d.doc_type, "phase": d.phase,
                               "live_data": len(d.parsed.get("live_data", [])), "freeze_frames": len(d.parsed.get("freeze_frames", [])),
                               "dtcs": len(d.parsed.get("dtcs", [])), "issues": len(d.parsed.get("issues", []))} for d in c.documents]}


@app.delete("/v1/cases/{case_id}")
def delete_case(case_id: str, who: str = Depends(owner)):
    with SessionLocal() as db:
        c = _case(db, case_id, who)
        for m in db.scalars(select(ChatMessage).where(ChatMessage.case_id == case_id)):
            db.delete(m)
        for g in db.scalars(select(GuidedRow).where(GuidedRow.case_id == case_id)):
            db.delete(g)
        db.delete(c)
        db.commit()
    return {"deleted": case_id}


@app.post("/v1/cases/{case_id}/documents")
async def upload(case_id: str, files: list[UploadFile] = File(...), phase: str = Form("before"),
                 who: str = Depends(owner)):
    if phase not in ("before", "after"):
        raise HTTPException(422, "phase = before | after")
    out = []
    with SessionLocal() as db:
        c = _case(db, case_id, who)
        existing = _docs(c)
        for f in files:
            data = await f.read()
            if len(data) > settings.max_upload_mb * 1024 * 1024:
                raise HTTPException(413, f"{f.filename} : fichier trop volumineux")
            row = Document(id=uuid.uuid4().hex, case_id=c.id, filename=f.filename or "document", sha256="", doc_type="", parsed={})
            doc = import_file(data, row.filename, row.id)
            for other in existing:
                ok, why = same_vehicle(other, doc)
                if not ok:
                    raise HTTPException(409, f"{f.filename} concerne un autre véhicule ({why}) : créez un dossier séparé")
            if any(d.sha256 == doc.sha256 for d in c.documents):
                out.append({"filename": f.filename, "status": "duplicate_ignored"})
                continue
            row.sha256, row.doc_type, row.phase = doc.sha256, doc.doc_type.value, phase
            row.parsed = doc.model_dump(mode="json")
            db.add(row)
            existing.append(doc)
            out.append({"id": row.id, "filename": f.filename, "doc_type": doc.doc_type.value, "live_data": len(doc.live_data),
                        "freeze_frames": len(doc.freeze_frames), "dtcs": [d.original for d in doc.dtcs],
                        "issues": [i.message for i in doc.issues]})
        c.vehicle_profile = build_profile(existing)
        c.vehicle_fingerprint = existing[0].vehicle_fingerprint if existing else None
        db.commit()
    return {"documents": out}


@app.get("/v1/cases/{case_id}/documents/{doc_id}")
def get_document(case_id: str, doc_id: str, who: str = Depends(owner)):
    with SessionLocal() as db:
        c = _case(db, case_id, who)
        d = next((d for d in c.documents if d.id == doc_id), None)
        if d is None:
            raise HTTPException(404, "Document introuvable")
        return d.parsed


@app.get("/v1/cases/{case_id}/vehicle")
def vehicle(case_id: str, who: str = Depends(owner)):
    with SessionLocal() as db:
        return _case(db, case_id, who).vehicle_profile


class AnalyzeIn(BaseModel):
    mode: str = "approfondi"
    resume: bool = True


def _run_analysis(job_id: str, case_id: str, mode: str, resume: bool, who: str) -> None:
    with SessionLocal() as db:
        job = db.get(Job, job_id)
        job.status = "running"
        db.commit()

        def progress(msg: str, frac: float):
            job.message, job.progress = msg, round(frac, 3)
            db.commit()
        try:
            c = db.get(Case, case_id)
            research, llm = _llm()
            spent = _month_spend(db, who)
            if spent >= settings.monthly_budget_usd:
                llm = None
                research.llm_providers = []
                progress("Budget IA atteint : analyse déterministe et recherche classique uniquement", 0.0)
            result = Orchestrator(research, llm, state_dir=f"{settings.storage_dir}/cases").run(
                case_id, _docs(c, "before") or _docs(c), mode, progress, resume)
            c.analysis, c.analysis_mode = result, mode
            db.add(CostEntry(owner=who, case_id=case_id, kind=f"analysis:{mode}", usd=result.get("cost_usd", 0.0)))
            job.status, job.progress = "done", 1.0
        except Exception as e:  # l'erreur est rapportée, jamais masquée par un faux résultat
            job.status, job.error = "error", f"{type(e).__name__}: {e}"
        db.commit()


@app.post("/v1/cases/{case_id}/analyze")
def analyze(case_id: str, body: AnalyzeIn, who: str = Depends(owner)):
    if body.mode not in ("rapide", "approfondi", "expertise_max"):
        raise HTTPException(422, "mode = rapide | approfondi | expertise_max")
    with SessionLocal() as db:
        c = _case(db, case_id, who)
        if not c.documents:
            raise HTTPException(400, "Aucun document importé")
        job = Job(case_id=case_id, kind="analysis")
        db.add(job)
        db.commit()
        enqueue(_run_analysis, job.id, case_id, body.mode, body.resume, who)
        return {"job_id": job.id}


@app.get("/v1/jobs/{job_id}")
def job_status(job_id: str, who: str = Depends(owner)):
    with SessionLocal() as db:
        j = db.get(Job, job_id)
        if j is None:
            raise HTTPException(404, "Tâche introuvable")
        _case(db, j.case_id, who)
        return {"id": j.id, "status": j.status, "progress": j.progress, "message": j.message, "error": j.error}


@app.get("/v1/cases/{case_id}/analysis")
def analysis(case_id: str, who: str = Depends(owner)):
    with SessionLocal() as db:
        c = _case(db, case_id, who)
        if c.analysis is None:
            raise HTTPException(404, "Aucune analyse")
        return c.analysis


class ChatIn(BaseModel):
    question: str


@app.post("/v1/cases/{case_id}/chat")
def chat(case_id: str, body: ChatIn, who: str = Depends(owner)):
    with SessionLocal() as db:
        c = _case(db, case_id, who)
        hist = [m.content for m in db.scalars(select(ChatMessage).where(ChatMessage.case_id == case_id).order_by(ChatMessage.id))]
        research, llm = _llm()
        ans = ask(body.question, c.analysis or {}, hist, llm, research, vehicle_context(c.vehicle_profile or {}))
        db.add(ChatMessage(case_id=case_id, role="user", content={"text": body.question}))
        db.add(ChatMessage(case_id=case_id, role="assistant", content=ans))
        if ans.get("cost_usd"):
            db.add(CostEntry(owner=who, case_id=case_id, kind="chat", usd=ans["cost_usd"]))
        db.commit()
        return ans


@app.post("/v1/cases/{case_id}/guided")
def guided_start(case_id: str, who: str = Depends(owner)):
    with SessionLocal() as db:
        c = _case(db, case_id, who)
        if not c.analysis:
            raise HTTPException(400, "Lancer d'abord une analyse")
        s = guided_svc.start_session(case_id, c.analysis.get("deterministic_hypotheses", []))
        db.add(GuidedRow(id=s.id, case_id=case_id, state=s.to_dict()))
        db.commit()
        nxt = guided_svc.next_step(s)
        return {"session": s.to_dict(), "next": nxt.__dict__ if nxt else None}


class MeasureIn(BaseModel):
    value: Optional[float] = None
    unit: str = ""
    observation: str = ""
    reference: Optional[dict] = None
    technician_verdict: Optional[str] = None


@app.post("/v1/guided/{session_id}/steps/{step_id}")
def guided_measure(session_id: str, step_id: str, body: MeasureIn, who: str = Depends(owner)):
    with SessionLocal() as db:
        row = db.get(GuidedRow, session_id)
        if row is None:
            raise HTTPException(404, "Session introuvable")
        _case(db, row.case_id, who)
        st = row.state
        s = guided_svc.GuidedSession(id=st["id"], case_id=st["case_id"],
                                     steps=[guided_svc.GuidedStep(**x) for x in st["steps"]],
                                     hypothesis_state=st["hypothesis_state"], log=st["log"])
        guided_svc.record_measurement(s, step_id, body.value, body.unit, body.observation, body.reference, body.technician_verdict)
        row.state = s.to_dict()
        db.commit()
        nxt = guided_svc.next_step(s)
        return {"session": row.state, "next": nxt.__dict__ if nxt else None}


@app.get("/v1/cases/{case_id}/compare")
def compare(case_id: str, who: str = Depends(owner)):
    with SessionLocal() as db:
        c = _case(db, case_id, who)
        before, after = _docs(c, "before"), _docs(c, "after")
        if not before or not after:
            raise HTTPException(400, "Il faut des documents 'before' et 'after'")
        try:
            return compare_reports(before, after)
        except ValueError as e:
            raise HTTPException(409, str(e))


class GarageIn(BaseModel):
    name: Optional[str] = None
    phone: Optional[str] = None
    email: Optional[str] = None
    address: Optional[str] = None


@app.put("/v1/garage")
def set_garage(body: GarageIn, who: str = Depends(owner)):
    with SessionLocal() as db:
        g = db.get(GarageProfile, who) or GarageProfile(owner=who, data={})
        g.data = {**g.data, **body.model_dump(exclude_none=True)}
        db.merge(g)
        db.commit()
        return g.data


@app.get("/v1/cases/{case_id}/report.pdf")
def report(case_id: str, version: str = "technique", who: str = Depends(owner)):
    if version not in ("technique", "client"):
        raise HTTPException(422, "version = technique | client")
    with SessionLocal() as db:
        c = _case(db, case_id, who)
        if not c.analysis:
            raise HTTPException(400, "Aucune analyse")
        g = db.get(GarageProfile, who)
        params = [p for d in _docs(c) for p in d.model_dump(mode="json")["live_data"]] + \
                 [p for d in _docs(c) for ff in d.model_dump(mode="json")["freeze_frames"] for p in ff["parameters"]]
        guided_rows = db.scalars(select(GuidedRow).where(GuidedRow.case_id == case_id)).all()
        tests = [s for r in guided_rows for s in r.state["steps"] if s["status"] == "done"]
        pdf = build_report(c.analysis, params, version=version, garage=g.data if g else None, test_results=tests)
        return Response(pdf, media_type="application/pdf",
                        headers={"Content-Disposition": f'attachment; filename="autodiag_{case_id}_{version}.pdf"'})


@app.get("/v1/usage")
def usage(who: str = Depends(owner)):
    with SessionLocal() as db:
        return {"spent_usd_this_month": round(_month_spend(db, who), 4), "budget_usd": settings.monthly_budget_usd}
