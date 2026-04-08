"""
HarvestMind — Multi-Agent Farm Operations System for Smallholders
"""

from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from app.db.models import init_db
from app.routers.api import router


@asynccontextmanager
async def lifespan(app: FastAPI):
    await init_db()
    print("✓ HarvestMind ready — 3 demo farms, market prices, pest alerts loaded")
    yield


app = FastAPI(
    title="HarvestMind",
    description="Multi-agent AI farm advisor for smallholder farmers. "
                "Agents: Crop Planner · Weather · Market · Pest Alert · Field Coordinator.",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(router, prefix="/api/v1")

@app.get("/")
async def root():
    return {
        "service": "HarvestMind",
        "tagline": "AI farm advisor for 750 million smallholders",
        "demo_farms": ["farm-ravi (Telangana, India)", "farm-amina (Kisumu, Kenya)", "farm-santos (Philippines)"],
        "docs": "/docs",
    }
