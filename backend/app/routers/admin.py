from typing import Literal

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from .. import analytics, db, governance, pricing

router = APIRouter(prefix="/api/admin", tags=["admin"])


@router.get("/dashboard")
async def dashboard(days: int = Query(30, ge=7, le=180), data: Literal["all", "real", "sample"] = "all"):
    return analytics.dashboard(days, data)


class CostSetting(BaseModel):
    cost_per_contact_inr: int = Field(ge=0, le=100_000)


@router.put("/settings/cost-per-contact")
async def set_cost_per_contact(body: CostSetting):
    db.set_setting("cost_per_contact_inr", str(body.cost_per_contact_inr))
    return {"cost_per_contact_inr": body.cost_per_contact_inr}


@router.get("/leads")
async def leads():
    return db.list_leads()


class LeadStatus(BaseModel):
    status: Literal["new", "contacted", "converted", "lost"]


@router.patch("/leads/{lead_id}")
async def update_lead(lead_id: int, body: LeadStatus):
    with db.connect() as c:
        if c.execute("UPDATE leads SET status=? WHERE id=?", (body.status, lead_id)).rowcount == 0:
            raise HTTPException(404, "Lead not found")
    return {"ok": True}


# ---------------- demand-based pricing ----------------

@router.get("/pricing")
async def pricing_overview():
    return pricing.overview()


class PriceDecision(BaseModel):
    action: Literal["approved", "dismissed"]
    adjustment_pct: float = Field(ge=0, le=pricing.MAX_UP_PCT)  # 0 = back to base price
    reason: str | None = Field(default=None, max_length=300)


@router.post("/pricing/{package_id}")
async def pricing_decide(package_id: str, body: PriceDecision):
    try:
        return pricing.decide(package_id, body.action, body.adjustment_pct, body.reason)
    except KeyError:
        raise HTTPException(404, "Package not found") from None
    except ValueError as e:
        raise HTTPException(400, str(e)) from None


# ---------------- content governance ----------------

@router.get("/documents")
async def documents():
    return governance.list_documents()


class DocumentStatus(BaseModel):
    source: str = Field(min_length=3, max_length=300)
    status: Literal["draft", "approved", "retired"]


@router.post("/documents/status")
async def set_document_status(body: DocumentStatus):
    doc = governance.set_status(body.source, body.status)
    if not doc:
        raise HTTPException(404, "Document not found")
    return doc


@router.get("/performance")
async def performance(days: int = Query(7, ge=1, le=90)):
    return analytics.performance(days)
