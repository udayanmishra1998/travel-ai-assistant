from fastapi import APIRouter

router = APIRouter(prefix="/api/admin", tags=["admin"])


@router.get("/overview")
async def overview():
    # Placeholder until analytics are built.
    return {"conversations": 0, "leads": 0, "deflection_rate": None}
