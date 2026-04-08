"""
HarvestMind MCP Tools and Executor.

Tools:
  Farm:    get_farm_profile, update_farm_crops
  Soil:    get_soil_recommendations
  Weather: get_weather_forecast, get_weather_risk
  Market:  get_market_prices, get_best_buyer, get_price_trend
  Pest:    get_pest_alerts, get_nearby_alerts
  Crop:    get_crop_records, add_crop_record, update_crop_status
  Advice:  save_advice
"""

from datetime import datetime, timedelta
from typing import Any
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, and_, or_, desc
from app.db.models import (
    Farm, CropRecord, PestAlert, MarketPrice,
    WeatherLog, AgentLog, FarmAdvice
)

# ── Soil knowledge base (offline, no API needed) ─────────────────────────────
SOIL_KNOWLEDGE = {
    "black": {
        "description": "Black cotton soil (Vertisol). Highly fertile, water-retentive, cracks in dry season.",
        "best_crops": ["cotton", "soybean", "wheat", "sorghum", "sunflower"],
        "avoid": ["rice", "groundnut"],
        "tips": "Avoid waterlogging. Add gypsum to improve structure. Ideal for Kharif cotton and Rabi wheat."
    },
    "red": {
        "description": "Red laterite soil. Well-drained, low moisture retention, slightly acidic.",
        "best_crops": ["maize", "groundnut", "millets", "beans", "cassava", "tobacco"],
        "avoid": ["rice", "wheat"],
        "tips": "Needs frequent irrigation. Responds well to organic matter. Add lime to correct acidity."
    },
    "loamy": {
        "description": "Loamy soil. Best agricultural soil — balanced sand, silt, clay. Good drainage and fertility.",
        "best_crops": ["rice", "wheat", "maize", "vegetables", "sugarcane", "almost any crop"],
        "avoid": [],
        "tips": "Maintain organic matter. Rotate crops to preserve nutrients. Ideal for intensive farming."
    },
    "sandy": {
        "description": "Sandy soil. Fast-draining, low nutrients, warms quickly in spring.",
        "best_crops": ["groundnut", "cassava", "watermelon", "sweet potato", "millets"],
        "avoid": ["rice", "cotton"],
        "tips": "Add compost heavily. Irrigate frequently in small amounts. Mulching reduces evaporation."
    },
    "clay": {
        "description": "Clay soil. High nutrients but poor drainage. Compacts easily.",
        "best_crops": ["rice", "sugarcane", "broccoli", "cabbage", "wheat"],
        "avoid": ["maize", "groundnut", "root vegetables"],
        "tips": "Improve drainage with raised beds. Add organic matter to break up compaction."
    },
}

# ── Crop calendar (season guidance) ──────────────────────────────────────────
CROP_CALENDAR = {
    "maize": {
        "duration_days": 90,
        "sow_months": [6, 7, 8],  # June–Aug (Kharif India) / March–May (East Africa)
        "water_needs": "medium",
        "fertilizer": "NPK 120:60:40 kg/ha. Top-dress urea at knee-height stage.",
        "harvest_signs": "Silks turn brown, husks dry, kernels dent. Moisture < 25%."
    },
    "rice": {
        "duration_days": 115,
        "sow_months": [6, 7],
        "water_needs": "high",
        "fertilizer": "Basal: DAP 100kg/ha. Topdress urea 2× at tillering and panicle initiation.",
        "harvest_signs": "80% of grains golden-yellow. Panicles drooping. Grain moisture ~20–22%."
    },
    "cotton": {
        "duration_days": 150,
        "sow_months": [5, 6, 7],
        "water_needs": "medium",
        "fertilizer": "NPK 120:60:60 kg/ha. Apply in 3 splits. Avoid excess N — promotes vegetative growth.",
        "harvest_signs": "Bolls open fully white. Pick in dry weather only. Do not delay — fibre degrades."
    },
    "beans": {
        "duration_days": 70,
        "sow_months": [3, 4, 9, 10],
        "water_needs": "low",
        "fertilizer": "Minimal N (nitrogen-fixing). Phosphorus 30kg/ha at planting.",
        "harvest_signs": "Pods dry and rattle. Harvest before pods shatter. Morning harvest preferred."
    },
    "wheat": {
        "duration_days": 120,
        "sow_months": [10, 11, 12],
        "water_needs": "medium",
        "fertilizer": "NPK 120:60:40. Irrigate 6 times (crown root, tillering, jointing, flowering, grain fill, dough).",
        "harvest_signs": "Straw turns golden. Grain hard. Moisture ~12–14% for storage."
    },
}


# ── Tool schemas ──────────────────────────────────────────────────────────────

FARM_TOOLS = [
    {
        "name": "get_farm_profile",
        "description": "Get the farm profile including location, soil type, size, and current crops.",
        "input_schema": {
            "type": "object",
            "properties": {"farm_id": {"type": "string"}},
            "required": ["farm_id"],
        },
    },
    {
        "name": "update_farm_crops",
        "description": "Update the list of crops currently being grown on the farm.",
        "input_schema": {
            "type": "object",
            "properties": {
                "farm_id": {"type": "string"},
                "crops": {"type": "array", "items": {"type": "string"}},
            },
            "required": ["farm_id", "crops"],
        },
    },
]

SOIL_TOOLS = [
    {
        "name": "get_soil_recommendations",
        "description": "Get crop recommendations and farming tips based on soil type.",
        "input_schema": {
            "type": "object",
            "properties": {
                "soil_type": {"type": "string", "enum": ["black", "red", "loamy", "sandy", "clay"]},
                "season": {"type": "string", "description": "kharif | rabi | zaid | long_rain | short_rain"},
            },
            "required": ["soil_type"],
        },
    },
]

WEATHER_TOOLS = [
    {
        "name": "get_weather_forecast",
        "description": "Get the 7-day weather forecast for a region.",
        "input_schema": {
            "type": "object",
            "properties": {
                "region": {"type": "string"},
                "days": {"type": "integer", "default": 7},
            },
            "required": ["region"],
        },
    },
    {
        "name": "get_weather_risk",
        "description": "Assess weather risks (drought, flood, frost, heat stress) for a region and crop.",
        "input_schema": {
            "type": "object",
            "properties": {
                "region": {"type": "string"},
                "crop": {"type": "string"},
            },
            "required": ["region"],
        },
    },
]

MARKET_TOOLS = [
    {
        "name": "get_market_prices",
        "description": "Get current market prices for a crop across all buyers in a region.",
        "input_schema": {
            "type": "object",
            "properties": {
                "crop_name": {"type": "string"},
                "region": {"type": "string"},
            },
            "required": ["crop_name", "region"],
        },
    },
    {
        "name": "get_best_buyer",
        "description": "Find the best buyer for a crop given quantity, urgency, and transport constraints.",
        "input_schema": {
            "type": "object",
            "properties": {
                "crop_name": {"type": "string"},
                "region": {"type": "string"},
                "quantity_kg": {"type": "number"},
                "prefer": {"type": "string", "description": "speed | price | reliability"},
            },
            "required": ["crop_name", "region"],
        },
    },
]

PEST_TOOLS = [
    {
        "name": "get_nearby_pest_alerts",
        "description": "Get active pest and disease alerts near a farm location.",
        "input_schema": {
            "type": "object",
            "properties": {
                "region": {"type": "string"},
                "crops": {"type": "array", "items": {"type": "string"}},
                "radius_km": {"type": "number", "default": 100},
            },
            "required": ["region"],
        },
    },
]

CROP_TOOLS = [
    {
        "name": "get_crop_records",
        "description": "Get all crop records for a farm.",
        "input_schema": {
            "type": "object",
            "properties": {"farm_id": {"type": "string"}},
            "required": ["farm_id"],
        },
    },
    {
        "name": "add_crop_record",
        "description": "Record a new crop planting on the farm.",
        "input_schema": {
            "type": "object",
            "properties": {
                "farm_id":    {"type": "string"},
                "crop_name":  {"type": "string"},
                "variety":    {"type": "string"},
                "planted_on": {"type": "string"},
                "area_acres": {"type": "number"},
            },
            "required": ["farm_id", "crop_name"],
        },
    },
    {
        "name": "get_crop_guidance",
        "description": "Get fertiliser, water, and harvest guidance for a specific crop.",
        "input_schema": {
            "type": "object",
            "properties": {"crop_name": {"type": "string"}},
            "required": ["crop_name"],
        },
    },
    {
        "name": "save_advice",
        "description": "Save the final advice package for a farm session.",
        "input_schema": {
            "type": "object",
            "properties": {
                "farm_id":    {"type": "string"},
                "session_id": {"type": "string"},
                "query":      {"type": "string"},
                "advice":     {"type": "string"},
                "agents_used":{"type": "array", "items": {"type": "string"}},
            },
            "required": ["farm_id", "session_id", "query", "advice"],
        },
    },
]

ALL_TOOLS = FARM_TOOLS + SOIL_TOOLS + WEATHER_TOOLS + MARKET_TOOLS + PEST_TOOLS + CROP_TOOLS


# ── Tool Executor ─────────────────────────────────────────────────────────────

class ToolExecutor:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def execute(self, name: str, inp: dict) -> Any:
        handler = getattr(self, f"_tool_{name}", None)
        if not handler:
            return {"error": f"Unknown tool: {name}"}
        try:
            return await handler(**inp)
        except Exception as e:
            return {"error": str(e)}

    # ── Farm ──
    async def _tool_get_farm_profile(self, farm_id, **_):
        farm = await self.db.get(Farm, farm_id)
        if not farm:
            return {"error": "Farm not found"}
        return {
            "id": farm.id, "name": farm.name, "farmer_name": farm.farmer_name,
            "location": farm.location, "size_acres": farm.size_acres,
            "soil_type": farm.soil_type, "water_source": farm.water_source,
            "language": farm.language, "crops": farm.crops or [],
            "latitude": farm.latitude, "longitude": farm.longitude,
        }

    async def _tool_update_farm_crops(self, farm_id, crops, **_):
        farm = await self.db.get(Farm, farm_id)
        if not farm:
            return {"error": "Farm not found"}
        farm.crops = crops
        await self.db.commit()
        return {"updated": True, "crops": crops}

    # ── Soil ──
    async def _tool_get_soil_recommendations(self, soil_type, season=None, **_):
        info = SOIL_KNOWLEDGE.get(soil_type, SOIL_KNOWLEDGE["loamy"])
        return {
            "soil_type": soil_type,
            "description": info["description"],
            "best_crops": info["best_crops"],
            "avoid_crops": info["avoid"],
            "farming_tips": info["tips"],
            "season_note": f"Season: {season}" if season else "No season filter applied.",
        }

    # ── Weather ──
    async def _tool_get_weather_forecast(self, region, days=7, **_):
        q = select(WeatherLog).where(
            WeatherLog.region.ilike(f"%{region.split(',')[0].strip()}%")
        ).order_by(WeatherLog.date).limit(days)
        result = await self.db.execute(q)
        rows = result.scalars().all()
        forecast = []
        for r in rows:
            forecast.append({
                "date": r.date.strftime("%A %b %d"),
                "temp_max": r.temp_max_c,
                "temp_min": r.temp_min_c,
                "rainfall_mm": r.rainfall_mm,
                "condition": r.condition,
                "is_forecast": r.forecast,
            })
        if not forecast:
            # Fallback generic
            forecast = [{"date": "Today", "condition": "data not available — use local weather app"}]
        return {"region": region, "forecast": forecast, "days": len(forecast)}

    async def _tool_get_weather_risk(self, region, crop=None, **_):
        q = select(WeatherLog).where(
            WeatherLog.region.ilike(f"%{region.split(',')[0].strip()}%")
        ).order_by(WeatherLog.date).limit(7)
        result = await self.db.execute(q)
        rows = result.scalars().all()

        risks = []
        total_rain = sum(r.rainfall_mm for r in rows)
        max_temp = max((r.temp_max_c for r in rows), default=30)
        rainy_days = sum(1 for r in rows if r.rainfall_mm > 10)

        if total_rain > 150:
            risks.append({"risk": "flood", "severity": "high",
                          "detail": f"{total_rain:.0f}mm forecast in 7 days — waterlogging risk.",
                          "action": "Ensure drainage channels are open. Delay sowing if planting."})
        if total_rain < 5:
            risks.append({"risk": "drought", "severity": "medium",
                          "detail": "Less than 5mm rain forecast. Soil moisture stress likely.",
                          "action": "Irrigate if available. Mulch to retain soil moisture."})
        if max_temp > 38:
            risks.append({"risk": "heat_stress", "severity": "medium",
                          "detail": f"Temperatures reaching {max_temp}°C.",
                          "action": "Irrigate in early morning. Avoid spraying pesticides in peak heat."})
        if rainy_days >= 3 and crop in ["cotton", "wheat"]:
            risks.append({"risk": "fungal_disease", "severity": "medium",
                          "detail": f"{rainy_days} rainy days — humidity favours fungal infections.",
                          "action": "Apply preventive fungicide. Ensure crop canopy airflow."})
        if not risks:
            risks.append({"risk": "none", "severity": "low",
                          "detail": "No significant weather risks identified this week.",
                          "action": "Proceed with planned farm operations."})
        return {"region": region, "crop": crop, "risks": risks, "total_rain_7d_mm": total_rain}

    # ── Market ──
    async def _tool_get_market_prices(self, crop_name, region, **_):
        q = select(MarketPrice).where(
            and_(
                MarketPrice.crop_name.ilike(f"%{crop_name}%"),
                MarketPrice.region.ilike(f"%{region.split(',')[0].strip()}%"),
            )
        ).order_by(desc(MarketPrice.price_per_kg))
        result = await self.db.execute(q)
        prices = result.scalars().all()
        return {
            "crop": crop_name, "region": region,
            "prices": [
                {"market": p.market_name, "price_per_kg": p.price_per_kg,
                 "currency": p.currency, "buyer_type": p.buyer_type}
                for p in prices
            ],
            "best_price": prices[0].price_per_kg if prices else None,
            "currency": prices[0].currency if prices else "?",
        }

    async def _tool_get_best_buyer(self, crop_name, region, quantity_kg=None,
                                    prefer="price", **_):
        q = select(MarketPrice).where(
            and_(
                MarketPrice.crop_name.ilike(f"%{crop_name}%"),
                MarketPrice.region.ilike(f"%{region.split(',')[0].strip()}%"),
            )
        ).order_by(desc(MarketPrice.price_per_kg))
        result = await self.db.execute(q)
        prices = result.scalars().all()
        if not prices:
            return {"error": "No buyers found for this crop in this region"}

        best = prices[0]
        earnings = round(best.price_per_kg * quantity_kg, 2) if quantity_kg else None
        return {
            "recommendation": best.market_name,
            "buyer_type": best.buyer_type,
            "price_per_kg": best.price_per_kg,
            "currency": best.currency,
            "estimated_earnings": earnings,
            "quantity_kg": quantity_kg,
            "all_options": [
                {"market": p.market_name, "price": p.price_per_kg,
                 "type": p.buyer_type, "currency": p.currency}
                for p in prices
            ],
        }

    # ── Pest ──
    async def _tool_get_nearby_pest_alerts(self, region, crops=None, radius_km=100, **_):
        q = select(PestAlert).where(
            and_(
                PestAlert.active == True,
                PestAlert.region.ilike(f"%{region.split(',')[0].strip()}%"),
            )
        ).order_by(PestAlert.severity)
        result = await self.db.execute(q)
        alerts = result.scalars().all()

        if crops:
            alerts = [a for a in alerts
                      if any(c.lower() in [x.lower() for x in (a.affected_crops or [])]
                             for c in crops)]
        return {
            "region": region,
            "alerts": [
                {
                    "pest": a.pest_name,
                    "severity": a.severity,
                    "distance_km": a.distance_km,
                    "affected_crops": a.affected_crops,
                    "description": a.description,
                    "intervention": a.intervention,
                }
                for a in alerts
            ],
            "total_alerts": len(alerts),
            "critical_count": sum(1 for a in alerts if a.severity == "critical"),
        }

    # ── Crop ──
    async def _tool_get_crop_records(self, farm_id, **_):
        q = select(CropRecord).where(CropRecord.farm_id == farm_id)
        result = await self.db.execute(q)
        records = result.scalars().all()
        now = datetime.utcnow()
        out = []
        for r in records:
            days_to_harvest = (r.harvest_due - now).days if r.harvest_due else None
            out.append({
                "id": r.id, "crop": r.crop_name, "variety": r.variety,
                "status": r.status, "area_acres": r.area_acres,
                "planted_on": r.planted_on.strftime("%b %d") if r.planted_on else None,
                "harvest_due": r.harvest_due.strftime("%b %d") if r.harvest_due else None,
                "days_to_harvest": days_to_harvest,
                "notes": r.notes,
            })
        return {"farm_id": farm_id, "crops": out, "count": len(out)}

    async def _tool_add_crop_record(self, farm_id, crop_name, variety="",
                                     planted_on=None, area_acres=1.0, **_):
        from dateutil.parser import parse as parse_date
        duration = CROP_CALENDAR.get(crop_name.lower(), {}).get("duration_days", 90)
        sow_date = parse_date(planted_on) if planted_on else datetime.utcnow()
        record = CropRecord(
            farm_id=farm_id, crop_name=crop_name, variety=variety,
            planted_on=sow_date,
            harvest_due=sow_date + timedelta(days=duration),
            area_acres=area_acres, status="planted",
        )
        self.db.add(record)
        await self.db.commit()
        await self.db.refresh(record)
        return {"id": record.id, "crop": crop_name, "harvest_due": record.harvest_due.strftime("%b %d %Y")}

    async def _tool_get_crop_guidance(self, crop_name, **_):
        info = CROP_CALENDAR.get(crop_name.lower())
        if not info:
            return {"crop": crop_name, "note": "Specific guidance not available. Consult local extension officer."}
        return {
            "crop": crop_name,
            "duration_days": info["duration_days"],
            "best_sow_months": info["sow_months"],
            "water_needs": info["water_needs"],
            "fertilizer_schedule": info["fertilizer"],
            "harvest_signs": info["harvest_signs"],
        }

    async def _tool_save_advice(self, farm_id, session_id, query, advice,
                                 agents_used=None, **_):
        record = FarmAdvice(
            farm_id=farm_id, session_id=session_id,
            query=query, advice=advice, agents_used=agents_used or [],
        )
        self.db.add(record)
        await self.db.commit()
        return {"saved": True, "advice_id": record.id}
