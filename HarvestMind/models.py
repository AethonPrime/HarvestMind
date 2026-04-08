"""
HarvestMind database models.
Tables: Farm, CropRecord, PestAlert, MarketPrice, WeatherLog, AgentLog, FarmAdvice
"""

from datetime import datetime
from sqlalchemy import Column, String, Text, DateTime, Float, Boolean, Integer, JSON
from sqlalchemy.orm import DeclarativeBase
from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession, async_sessionmaker
import uuid

def new_id(): return str(uuid.uuid4())

class Base(DeclarativeBase): pass


class Farm(Base):
    __tablename__ = "farms"
    id           = Column(String, primary_key=True, default=new_id)
    name         = Column(String(200), default="My Farm")
    farmer_name  = Column(String(200), default="")
    location     = Column(String(200), nullable=False)   # district, state, country
    latitude     = Column(Float, nullable=True)
    longitude    = Column(Float, nullable=True)
    size_acres   = Column(Float, default=2.0)
    soil_type    = Column(String(100), default="loamy")  # sandy | loamy | clay | red | black
    water_source = Column(String(100), default="rain")   # rain | irrigation | both
    language     = Column(String(20), default="english") # english | hindi | swahili | tagalog
    crops        = Column(JSON, default=list)            # current crops being grown
    created_at   = Column(DateTime, default=datetime.utcnow)


class CropRecord(Base):
    __tablename__ = "crop_records"
    id          = Column(String, primary_key=True, default=new_id)
    farm_id     = Column(String, nullable=False, index=True)
    crop_name   = Column(String(100), nullable=False)
    variety     = Column(String(100), default="")
    planted_on  = Column(DateTime, nullable=True)
    harvest_due = Column(DateTime, nullable=True)
    area_acres  = Column(Float, default=1.0)
    status      = Column(String(50), default="planted")  # planned | planted | growing | ready | harvested
    yield_kg    = Column(Float, nullable=True)           # actual yield after harvest
    notes       = Column(Text, default="")
    created_at  = Column(DateTime, default=datetime.utcnow)


class PestAlert(Base):
    __tablename__ = "pest_alerts"
    id           = Column(String, primary_key=True, default=new_id)
    region       = Column(String(200), nullable=False, index=True)
    pest_name    = Column(String(200), nullable=False)
    affected_crops = Column(JSON, default=list)
    severity     = Column(String(20), default="medium")  # low | medium | high | critical
    distance_km  = Column(Float, default=0)              # distance from farm
    description  = Column(Text, default="")
    intervention = Column(Text, default="")              # recommended action
    active       = Column(Boolean, default=True)
    reported_at  = Column(DateTime, default=datetime.utcnow)


class MarketPrice(Base):
    __tablename__ = "market_prices"
    id           = Column(String, primary_key=True, default=new_id)
    crop_name    = Column(String(100), nullable=False, index=True)
    market_name  = Column(String(200), nullable=False)
    region       = Column(String(200), nullable=False)
    price_per_kg = Column(Float, nullable=False)
    currency     = Column(String(10), default="INR")
    buyer_type   = Column(String(50), default="mandi")   # mandi | cooperative | export | local
    recorded_at  = Column(DateTime, default=datetime.utcnow)


class WeatherLog(Base):
    __tablename__ = "weather_logs"
    id          = Column(String, primary_key=True, default=new_id)
    region      = Column(String(200), nullable=False, index=True)
    date        = Column(DateTime, nullable=False)
    temp_max_c  = Column(Float, nullable=True)
    temp_min_c  = Column(Float, nullable=True)
    rainfall_mm = Column(Float, default=0)
    humidity_pct= Column(Float, nullable=True)
    condition   = Column(String(100), default="")  # sunny | cloudy | rainy | stormy | drought
    forecast    = Column(Boolean, default=False)   # True = forecast, False = historical
    recorded_at = Column(DateTime, default=datetime.utcnow)


class AgentLog(Base):
    __tablename__ = "agent_logs"
    id          = Column(String, primary_key=True, default=new_id)
    session_id  = Column(String, nullable=False, index=True)
    farm_id     = Column(String, nullable=True)
    agent_name  = Column(String(100), nullable=False)
    action      = Column(String(200), nullable=False)
    input_data  = Column(JSON, default=dict)
    output_data = Column(JSON, default=dict)
    latency_ms  = Column(Integer, default=0)
    created_at  = Column(DateTime, default=datetime.utcnow)


class FarmAdvice(Base):
    """Stores every advice package generated for a farm."""
    __tablename__ = "farm_advice"
    id          = Column(String, primary_key=True, default=new_id)
    farm_id     = Column(String, nullable=False, index=True)
    session_id  = Column(String, nullable=False)
    query       = Column(Text, nullable=False)
    advice      = Column(Text, nullable=False)
    agents_used = Column(JSON, default=list)
    created_at  = Column(DateTime, default=datetime.utcnow)


# ── Async DB ──────────────────────────────────────────────────────────────────
DATABASE_URL = "sqlite+aiosqlite:///./harvestmind.db"
engine = create_async_engine(DATABASE_URL, echo=False)
AsyncSessionLocal = async_sessionmaker(engine, expire_on_commit=False)

async def init_db():
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    await _seed_data()

async def get_db():
    async with AsyncSessionLocal() as session:
        yield session


# ── Seed realistic demo data ──────────────────────────────────────────────────
async def _seed_data():
    from sqlalchemy import select, func
    async with AsyncSessionLocal() as db:
        count = await db.execute(select(func.count()).select_from(Farm))
        if count.scalar() > 0:
            return

        from datetime import timedelta
        now = datetime.utcnow()

        # Demo farms
        farms = [
            Farm(id="farm-ravi", name="Ravi's Farm", farmer_name="Ravi Kumar",
                 location="Nizamabad, Telangana, India", latitude=18.67, longitude=78.09,
                 size_acres=3.5, soil_type="black", water_source="rain",
                 language="hindi", crops=["maize", "cotton"]),
            Farm(id="farm-amina", name="Amina's Shamba", farmer_name="Amina Odhiambo",
                 location="Kisumu, Nyanza, Kenya", latitude=-0.09, longitude=34.76,
                 size_acres=2.0, soil_type="red", water_source="both",
                 language="swahili", crops=["maize", "beans"]),
            Farm(id="farm-santos", name="Santos Farm", farmer_name="Maria Santos",
                 location="Nueva Ecija, Central Luzon, Philippines", latitude=15.57, longitude=121.08,
                 size_acres=1.5, soil_type="loamy", water_source="irrigation",
                 language="tagalog", crops=["rice"]),
        ]
        for f in farms: db.add(f)

        # Crop records
        crops = [
            CropRecord(farm_id="farm-ravi", crop_name="Maize", variety="DHM 117",
                       planted_on=now - timedelta(days=45), harvest_due=now + timedelta(days=30),
                       area_acres=2.0, status="growing"),
            CropRecord(farm_id="farm-ravi", crop_name="Cotton", variety="Narayana",
                       planted_on=now - timedelta(days=20), harvest_due=now + timedelta(days=100),
                       area_acres=1.5, status="planted"),
            CropRecord(farm_id="farm-amina", crop_name="Maize", variety="H614D",
                       planted_on=now - timedelta(days=60), harvest_due=now + timedelta(days=15),
                       area_acres=1.5, status="ready"),
            CropRecord(farm_id="farm-amina", crop_name="Beans", variety="Rosecoco",
                       planted_on=now - timedelta(days=30), harvest_due=now + timedelta(days=60),
                       area_acres=0.5, status="growing"),
            CropRecord(farm_id="farm-santos", crop_name="Rice", variety="NSIC Rc222",
                       planted_on=now - timedelta(days=70), harvest_due=now + timedelta(days=20),
                       area_acres=1.5, status="ready"),
        ]
        for c in crops: db.add(c)

        # Pest alerts
        alerts = [
            PestAlert(region="Telangana, India", pest_name="Fall Armyworm",
                      affected_crops=["maize", "sorghum"],
                      severity="high", distance_km=45,
                      description="Fall armyworm outbreak confirmed in Karimnagar district, spreading southwest at ~20km/week.",
                      intervention="Apply chlorpyrifos or emamectin benzoate within 7 days. Check young leaf whorls for egg masses every 3 days.",
                      active=True),
            PestAlert(region="Telangana, India", pest_name="Pink Bollworm",
                      affected_crops=["cotton"],
                      severity="medium", distance_km=80,
                      description="Pink bollworm activity elevated in northern Telangana.",
                      intervention="Set pheromone traps. Monitor boll entry holes. Spray Bt-based insecticide if trap catches >8/week.",
                      active=True),
            PestAlert(region="Nyanza, Kenya", pest_name="Maize Lethal Necrosis",
                      affected_crops=["maize"],
                      severity="critical", distance_km=25,
                      description="MLN confirmed in Kisumu North sub-county. Highly contagious virus spread by thrips.",
                      intervention="Remove and burn infected plants immediately. Do NOT compost. Plant resistant variety (DH04) next season.",
                      active=True),
            PestAlert(region="Central Luzon, Philippines", pest_name="Rice Blast",
                      affected_crops=["rice"],
                      severity="medium", distance_km=15,
                      description="Rice blast (Magnaporthe oryzae) detected in neighbouring farms in Cabanatuan.",
                      intervention="Apply tricyclazole or isoprothiolane fungicide. Avoid excessive nitrogen. Drain fields periodically.",
                      active=True),
        ]
        for a in alerts: db.add(a)

        # Market prices — multiple buyers, multiple crops
        prices = [
            # Maize in Telangana
            MarketPrice(crop_name="maize", market_name="Nizamabad APMC Mandi",
                        region="Telangana, India", price_per_kg=18.4, currency="INR", buyer_type="mandi"),
            MarketPrice(crop_name="maize", market_name="Telangana Co-operative",
                        region="Telangana, India", price_per_kg=19.1, currency="INR", buyer_type="cooperative"),
            MarketPrice(crop_name="maize", market_name="Hyderabad Export Hub",
                        region="Telangana, India", price_per_kg=21.5, currency="INR", buyer_type="export"),
            # Cotton in Telangana
            MarketPrice(crop_name="cotton", market_name="Nizamabad Mandi",
                        region="Telangana, India", price_per_kg=62.0, currency="INR", buyer_type="mandi"),
            MarketPrice(crop_name="cotton", market_name="CCI Procurement",
                        region="Telangana, India", price_per_kg=66.5, currency="INR", buyer_type="cooperative"),
            # Maize in Kenya
            MarketPrice(crop_name="maize", market_name="Kisumu Wakulima Market",
                        region="Nyanza, Kenya", price_per_kg=48.0, currency="KES", buyer_type="mandi"),
            MarketPrice(crop_name="maize", market_name="Kenya Co-operative Creameries",
                        region="Nyanza, Kenya", price_per_kg=52.0, currency="KES", buyer_type="cooperative"),
            MarketPrice(crop_name="maize", market_name="Nairobi Export Processor",
                        region="Nyanza, Kenya", price_per_kg=58.5, currency="KES", buyer_type="export"),
            # Beans in Kenya
            MarketPrice(crop_name="beans", market_name="Kisumu Market",
                        region="Nyanza, Kenya", price_per_kg=90.0, currency="KES", buyer_type="mandi"),
            MarketPrice(crop_name="beans", market_name="Export Grade Buyer",
                        region="Nyanza, Kenya", price_per_kg=115.0, currency="KES", buyer_type="export"),
            # Rice in Philippines
            MarketPrice(crop_name="rice", market_name="Nueva Ecija NFA",
                        region="Central Luzon, Philippines", price_per_kg=22.0, currency="PHP", buyer_type="cooperative"),
            MarketPrice(crop_name="rice", market_name="Cabanatuan Palay Buyer",
                        region="Central Luzon, Philippines", price_per_kg=19.5, currency="PHP", buyer_type="mandi"),
            MarketPrice(crop_name="rice", market_name="Manila Rice Mill",
                        region="Central Luzon, Philippines", price_per_kg=25.0, currency="PHP", buyer_type="export"),
        ]
        for p in prices: db.add(p)

        # Weather forecasts — next 7 days for each region
        weather_regions = [
            ("Telangana, India",   [(32,22,0,"sunny"),(34,23,0,"sunny"),(31,21,12,"cloudy"),
                                     (28,20,45,"rainy"),(27,20,60,"rainy"),(30,21,5,"cloudy"),(33,22,0,"sunny")]),
            ("Nyanza, Kenya",      [(29,18,0,"sunny"),(30,19,0,"sunny"),(27,17,20,"cloudy"),
                                     (25,16,55,"rainy"),(26,17,30,"rainy"),(28,18,0,"cloudy"),(29,18,0,"sunny")]),
            ("Central Luzon, Philippines", [(33,24,5,"sunny"),(34,25,0,"sunny"),(32,23,10,"cloudy"),
                                             (30,22,80,"rainy"),(29,22,90,"rainy"),(31,23,15,"cloudy"),(33,24,0,"sunny")]),
        ]
        for region, days in weather_regions:
            for i, (tmax, tmin, rain, cond) in enumerate(days):
                db.add(WeatherLog(
                    region=region,
                    date=now + timedelta(days=i),
                    temp_max_c=tmax, temp_min_c=tmin,
                    rainfall_mm=rain, condition=cond,
                    forecast=(i > 0)
                ))

        await db.commit()
        print("✓ HarvestMind seed data loaded")
