"""
HarvestMind API routes.

POST /ask                      — main advisory endpoint
GET  /farms                    — list farms
GET  /farms/{id}               — farm detail
GET  /farms/{id}/crops         — crop records
GET  /farms/{id}/advice        — advice history
GET  /markets                  — market prices
GET  /pests                    — active pest alerts
GET  /weather/{region}         — weather forecast
GET  /logs                     — agent activity
GET  /health
"""

from typing import Optional
import uuid

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, desc, and_

from app.db.models import (
    get_db, Farm, CropRecord, MarketPrice,
    PestAlert, WeatherLog, AgentLog, FarmAdvice
)

router = APIRouter()

import anthropic
from functools import lru_cache

@lru_cache(maxsize=1)
def _client():
    import os
    return anthropic.AsyncAnthropic(api_key=os.environ.get("ANTHROPIC_API_KEY", ""))

async def get_coordinator(db: AsyncSession = Depends(get_db)):
    from app.agents.agents import FieldCoordinator
    return FieldCoordinator(db, _client())


# ── Schemas ──────────────────────────────────────────────────────────────────

class AskRequest(BaseModel):
    query: str
    farm_id: str
    session_id: Optional[str] = None
    language: Optional[str] = "english"


# ── Advisory ──────────────────────────────────────────────────────────────────

@router.post("/ask")
async def ask(req: AskRequest, coordinator=Depends(get_coordinator)):
    """Main advisory endpoint — farmer asks a question, gets actionable advice."""
    session_id = req.session_id or str(uuid.uuid4())
    result = await coordinator.handle(req.query, req.farm_id, session_id)
    return {"session_id": session_id, **result}


# ── Farms ─────────────────────────────────────────────────────────────────────

@router.get("/farms")
async def list_farms(db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(Farm).order_by(Farm.created_at))
    return [_farm(f) for f in result.scalars().all()]

@router.get("/farms/{farm_id}")
async def get_farm(farm_id: str, db: AsyncSession = Depends(get_db)):
    farm = await db.get(Farm, farm_id)
    if not farm: raise HTTPException(404, "Farm not found")
    return _farm(farm)

@router.get("/farms/{farm_id}/crops")
async def get_crops(farm_id: str, db: AsyncSession = Depends(get_db)):
    result = await db.execute(
        select(CropRecord).where(CropRecord.farm_id == farm_id)
    )
    from datetime import datetime
    now = datetime.utcnow()
    return [
        {
            "id": c.id, "crop": c.crop_name, "variety": c.variety,
            "status": c.status, "area_acres": c.area_acres,
            "planted_on": c.planted_on.isoformat() if c.planted_on else None,
            "harvest_due": c.harvest_due.isoformat() if c.harvest_due else None,
            "days_to_harvest": (c.harvest_due - now).days if c.harvest_due else None,
        }
        for c in result.scalars().all()
    ]

@router.get("/farms/{farm_id}/advice")
async def get_advice(farm_id: str, limit: int = 20, db: AsyncSession = Depends(get_db)):
    result = await db.execute(
        select(FarmAdvice).where(FarmAdvice.farm_id == farm_id)
        .order_by(desc(FarmAdvice.created_at)).limit(limit)
    )
    return [
        {"id": a.id, "query": a.query, "advice": a.advice,
         "agents_used": a.agents_used, "created_at": a.created_at.isoformat()}
        for a in result.scalars().all()
    ]


# ── Markets ───────────────────────────────────────────────────────────────────

@router.get("/markets")
async def get_markets(crop: Optional[str] = None, region: Optional[str] = None,
                      db: AsyncSession = Depends(get_db)):
    q = select(MarketPrice).order_by(desc(MarketPrice.price_per_kg))
    if crop:
        q = q.where(MarketPrice.crop_name.ilike(f"%{crop}%"))
    if region:
        q = q.where(MarketPrice.region.ilike(f"%{region.split(',')[0]}%"))
    result = await db.execute(q)
    return [
        {"crop": p.crop_name, "market": p.market_name, "region": p.region,
         "price_per_kg": p.price_per_kg, "currency": p.currency,
         "buyer_type": p.buyer_type}
        for p in result.scalars().all()
    ]


# ── Pests ─────────────────────────────────────────────────────────────────────

@router.get("/pests")
async def get_pests(region: Optional[str] = None, db: AsyncSession = Depends(get_db)):
    q = select(PestAlert).where(PestAlert.active == True).order_by(PestAlert.severity)
    if region:
        q = q.where(PestAlert.region.ilike(f"%{region.split(',')[0]}%"))
    result = await db.execute(q)
    return [
        {"pest": a.pest_name, "region": a.region, "severity": a.severity,
         "distance_km": a.distance_km, "crops": a.affected_crops,
         "description": a.description, "intervention": a.intervention}
        for a in result.scalars().all()
    ]


# ── Weather ───────────────────────────────────────────────────────────────────

@router.get("/weather/{region}")
async def get_weather(region: str, db: AsyncSession = Depends(get_db)):
    q = select(WeatherLog).where(
        WeatherLog.region.ilike(f"%{region}%")
    ).order_by(WeatherLog.date).limit(7)
    result = await db.execute(q)
    return [
        {"date": w.date.isoformat(), "condition": w.condition,
         "temp_max": w.temp_max_c, "temp_min": w.temp_min_c,
         "rainfall_mm": w.rainfall_mm, "forecast": w.forecast}
        for w in result.scalars().all()
    ]


# ── Logs ──────────────────────────────────────────────────────────────────────

@router.get("/logs")
async def get_logs(limit: int = 50, db: AsyncSession = Depends(get_db)):
    result = await db.execute(
        select(AgentLog).order_by(desc(AgentLog.created_at)).limit(limit)
    )
    return [
        {"agent": l.agent_name, "action": l.action,
         "latency_ms": l.latency_ms, "created_at": l.created_at.isoformat()}
        for l in result.scalars().all()
    ]


# ── Health ────────────────────────────────────────────────────────────────────

@router.get("/health")
async def health():
    return {"status": "ok", "service": "harvestmind", "version": "1.0.0"}


# ── Helpers ───────────────────────────────────────────────────────────────────

def _farm(f: Farm) -> dict:
    return {
        "id": f.id, "name": f.name, "farmer_name": f.farmer_name,
        "location": f.location, "size_acres": f.size_acres,
        "soil_type": f.soil_type, "water_source": f.water_source,
        "language": f.language, "crops": f.crops or [],
        "latitude": f.latitude, "longitude": f.longitude,
    }
