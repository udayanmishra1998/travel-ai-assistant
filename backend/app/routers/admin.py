from typing import Literal

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel

from .. import analytics, db

router = APIRouter(prefix="/api/admin", tags=["admin"])


@router.get("/dashboard")
async def dashboard(days: int = Query(30, ge=7, le=180)):
    return analytics.dashboard(days)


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
