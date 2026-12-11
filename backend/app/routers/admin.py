from fastapi import APIRouter

from .. import db

router = APIRouter(prefix="/api/admin", tags=["admin"])


@router.get("/overview")
async def overview():
    # Full KPIs come with the dashboard; basic counts for now.
    with db.connect() as c:
        convs = c.execute("SELECT COUNT(*) FROM conversations").fetchone()[0]
        leads = c.execute("SELECT COUNT(*) FROM leads").fetchone()[0]
    return {"conversations": convs, "leads": leads}


@router.get("/leads")
async def leads():
    return db.list_leads()
