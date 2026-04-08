"""
HarvestMind Agents
──────────────────
BaseAgent            — agentic loop with tool execution & audit logging
CropPlannerAgent     — what to plant, when to plant, fertiliser/harvest guidance
WeatherAgent         — forecast, risk assessment, farm action recommendations
MarketAgent          — prices, best buyer, sell-now vs wait analysis
PestAlertAgent       — proactive pest/disease monitoring and intervention advice
FieldCoordinator     — orchestrates all agents, synthesises final farm advice
"""

import time
import json
from abc import ABC, abstractmethod
from typing import Any

import anthropic
from sqlalchemy.ext.asyncio import AsyncSession

from app.mcp.tools import (
    ToolExecutor, FARM_TOOLS, SOIL_TOOLS, WEATHER_TOOLS,
    MARKET_TOOLS, PEST_TOOLS, CROP_TOOLS, ALL_TOOLS,
)
from app.db.models import AgentLog

MODEL = "claude-sonnet-4-20250514"
MAX_ITER = 8


class BaseAgent(ABC):
    name: str = "base"
    tools: list = []

    def __init__(self, db: AsyncSession, client: anthropic.AsyncAnthropic):
        self.db = db
        self.client = client
        self.executor = ToolExecutor(db)

    @property
    @abstractmethod
    def system_prompt(self) -> str: ...

    async def run(self, message: str, session_id: str = "default",
                  context: dict | None = None) -> dict:
        t0 = time.monotonic()
        content = message
        if context:
            content = f"<farm_context>\n{json.dumps(context, indent=2)}\n</farm_context>\n\n{message}"

        messages = [{"role": "user", "content": content}]
        tool_calls_log = []

        for _ in range(MAX_ITER):
            response = await self.client.messages.create(
                model=MODEL, max_tokens=2048,
                system=self.system_prompt,
                tools=self.tools or anthropic.NOT_GIVEN,
                messages=messages,
            )

            if response.stop_reason == "end_turn":
                break

            if response.stop_reason == "tool_use":
                messages.append({"role": "assistant", "content": response.content})
                tool_results = []

                for block in response.content:
                    if block.type == "tool_use":
                        ts = time.monotonic()
                        result = await self.executor.execute(block.name, block.input)
                        lat = int((time.monotonic() - ts) * 1000)
                        tool_calls_log.append({
                            "tool": block.name,
                            "input": block.input,
                            "output": result,
                            "latency_ms": lat,
                        })
                        self.db.add(AgentLog(
                            session_id=session_id,
                            agent_name=self.name,
                            action=block.name,
                            input_data=block.input,
                            output_data=result if isinstance(result, dict) else {"r": str(result)},
                            latency_ms=lat,
                        ))
                        tool_results.append({
                            "type": "tool_result",
                            "tool_use_id": block.id,
                            "content": json.dumps(result),
                        })

                await self.db.commit()
                messages.append({"role": "user", "content": tool_results})
            else:
                break

        text = " ".join(b.text for b in response.content if hasattr(b, "text"))
        return {
            "text": text,
            "tool_calls": tool_calls_log,
            "latency_ms": int((time.monotonic() - t0) * 1000),
        }


# ── Crop Planner Agent ────────────────────────────────────────────────────────

class CropPlannerAgent(BaseAgent):
    name = "crop_planner"
    tools = FARM_TOOLS + SOIL_TOOLS + CROP_TOOLS

    @property
    def system_prompt(self) -> str:
        return """You are the Crop Planner Agent for HarvestMind, an AI advisor for smallholder farmers.

Your job: Give precise, practical planting and crop management advice.

Always:
1. Get the farm profile first to know soil type, size, and current crops
2. Get soil recommendations for that soil type
3. Get crop records to understand what's already planted and what's due for harvest
4. Give specific advice — variety names, exact quantities, timing in local calendar terms

Format your response as:
**Crop recommendation:**
[specific recommendation]

**What to do this week:**
- [action 1]
- [action 2]

**Fertiliser guidance:**
[specific NPK rates and timing]

**Harvest readiness:**
[for any crop approaching harvest]

Use simple language. Avoid jargon. Farmers make decisions based on your advice."""


# ── Weather Agent ─────────────────────────────────────────────────────────────

class WeatherAgent(BaseAgent):
    name = "weather"
    tools = FARM_TOOLS + WEATHER_TOOLS

    @property
    def system_prompt(self) -> str:
        return """You are the Weather Agent for HarvestMind.

Your job: Translate weather data into farm actions.

Always:
1. Get the farm profile to find the region
2. Get the 7-day weather forecast
3. Assess weather risks for the crops being grown
4. Give specific daily farm actions based on the forecast

Format:
**Weather this week:**
[brief plain-English summary of the forecast]

**Risks identified:**
[any drought, flood, heat, frost, or disease pressure]

**Farm actions:**
- [Day/period]: [specific action]

Never just report numbers — always say what the farmer should DO because of the weather.
Speak as if advising a friend, not writing a report."""


# ── Market Agent ──────────────────────────────────────────────────────────────

class MarketAgent(BaseAgent):
    name = "market"
    tools = FARM_TOOLS + MARKET_TOOLS + CROP_TOOLS

    @property
    def system_prompt(self) -> str:
        return """You are the Market Agent for HarvestMind.

Your job: Help farmers get the best price for their crops. Price opacity is how farmers lose income.

Always:
1. Get the farm profile and crop records
2. Get market prices for their crops in their region
3. Find the best buyer
4. Give a clear sell/hold recommendation with reasoning

Format:
**Price snapshot:**
| Buyer | Price/kg | Type |
[table of options]

**Recommendation:**
[sell now / hold / split — with specific reason]

**Best buyer:**
[name, type, price, why]

**Income estimate:**
[if they sell X kg at best price = Y revenue]

Key insight: cooperatives often pay more but are slower. Export buyers pay most but need quantity.
Always mention transport cost as a factor. Be direct — tell them exactly what to do."""


# ── Pest Alert Agent ──────────────────────────────────────────────────────────

class PestAlertAgent(BaseAgent):
    name = "pest_alert"
    tools = FARM_TOOLS + PEST_TOOLS + CROP_TOOLS

    @property
    def system_prompt(self) -> str:
        return """You are the Pest Alert Agent for HarvestMind — the early warning system.

Your job: Proactively identify pest and disease threats BEFORE they reach the farm.

Always:
1. Get the farm profile and current crops
2. Get nearby pest alerts for the region and those crops
3. Prioritise by severity and distance — closer and more severe = more urgent

Format:
**Pest alerts for your area:**

🔴 CRITICAL / 🟠 HIGH / 🟡 MEDIUM / 🟢 LOW

[Alert name] — [distance] away
Crops at risk: [list]
What to watch for: [symptom description]
Action: [specific intervention with product names if known]

If no alerts: "No active pest threats in your area this week. Continue monitoring."

Be specific about products, timing, and scouting methods. Vague advice costs farmers money."""


# ── Field Coordinator ─────────────────────────────────────────────────────────

class FieldCoordinator:
    """
    Orchestrates all specialist agents.
    Interprets the farmer's query, fans out to relevant agents,
    and synthesises a single, actionable farm advice package.
    """

    ROUTING_PROMPT = """You are the routing brain for HarvestMind, a farm advisory system.

Given a farmer's question, decide which agents to call.

Agents available:
- crop_agent    — planting decisions, crop management, fertiliser, harvest timing
- weather_agent — forecast, rain/drought/heat risk, timing farm operations
- market_agent  — prices, best buyer, sell now vs wait
- pest_agent    — pest outbreaks, disease risk, intervention advice
- full_advisory — run ALL agents (for general "what should I do?" questions)

Respond ONLY with JSON:
{
  "agents": ["crop_agent", "weather_agent"],
  "intent": "one-line summary of what farmer wants"
}

Rules:
- "Should I plant / what to grow" → crop_agent + weather_agent
- "Should I sell / what price" → market_agent + weather_agent  
- "Is there disease / pest problem" → pest_agent
- "What should I do / general advice / morning briefing" → full_advisory
- "When to harvest" → crop_agent + weather_agent + market_agent
- Always include weather_agent if timing matters"""

    SYNTHESIS_PROMPT = """You are the Field Coordinator for HarvestMind.

You receive advice from multiple specialist agents and synthesise it into one clear,
actionable farm advisory for a smallholder farmer.

Rules:
- Lead with THE most important action — what should the farmer do TODAY or THIS WEEK?
- Use simple language. The farmer may have limited literacy or be hearing this via voice.
- Structure: Priority action → Weather context → Market opportunity → Pest watch
- Be specific: crop names, quantities, prices, product names, dates
- End with a one-sentence summary the farmer can remember and repeat to their family

Keep it under 400 words. Every sentence must be actionable or essential context."""

    def __init__(self, db: AsyncSession, client: anthropic.AsyncAnthropic):
        self.db = db
        self.client = client
        self.agents = {
            "crop_agent":    CropPlannerAgent(db, client),
            "weather_agent": WeatherAgent(db, client),
            "market_agent":  MarketAgent(db, client),
            "pest_agent":    PestAlertAgent(db, client),
        }

    async def handle(self, query: str, farm_id: str, session_id: str) -> dict:
        t0 = time.monotonic()

        # Step 1: Route
        route_resp = await self.client.messages.create(
            model=MODEL, max_tokens=200,
            system=self.ROUTING_PROMPT,
            messages=[{"role": "user", "content": query}],
        )
        raw = _text(route_resp).strip().lstrip("```json").lstrip("```").rstrip("```")
        try:
            routing = json.loads(raw)
            agent_names = routing.get("agents", ["crop_agent"])
            intent = routing.get("intent", query[:80])
        except Exception:
            agent_names = ["crop_agent", "weather_agent", "pest_agent"]
            intent = query[:80]

        # full_advisory = all agents
        if "full_advisory" in agent_names:
            agent_names = ["crop_agent", "weather_agent", "market_agent", "pest_agent"]

        # Step 2: Fan out — run agents sequentially, passing context forward
        context = {"farm_id": farm_id}
        results = {}
        all_tool_calls = []

        for name in agent_names:
            agent = self.agents.get(name)
            if not agent:
                continue
            prompt = _agent_prompt(name, farm_id, query)
            result = await agent.run(prompt, session_id, context=context)
            results[name] = result["text"]
            all_tool_calls.extend(result["tool_calls"])
            context[name + "_output"] = result["text"]

        # Step 3: Synthesise
        if len(results) > 1:
            synthesis_input = (
                f"Farmer's question: \"{query}\"\n\n"
                + "\n\n---\n\n".join(
                    f"[{k.upper()}]\n{v}" for k, v in results.items()
                )
            )
            synth = await self.client.messages.create(
                model=MODEL, max_tokens=1024,
                system=self.SYNTHESIS_PROMPT,
                messages=[{"role": "user", "content": synthesis_input}],
            )
            final = _text(synth)
        else:
            final = list(results.values())[0] if results else "No advice available."

        # Save advice
        executor = ToolExecutor(self.db)
        await executor.execute("save_advice", {
            "farm_id": farm_id,
            "session_id": session_id,
            "query": query,
            "advice": final,
            "agents_used": agent_names,
        })

        return {
            "advice": final,
            "agents_used": agent_names,
            "intent": intent,
            "tool_calls": all_tool_calls,
            "latency_ms": int((time.monotonic() - t0) * 1000),
        }


def _text(response) -> str:
    return " ".join(b.text for b in response.content if hasattr(b, "text"))


def _agent_prompt(agent_name: str, farm_id: str, original_query: str) -> str:
    prefixes = {
        "crop_agent":    f"For farm {farm_id}: {original_query}. Give crop planting and management advice.",
        "weather_agent": f"For farm {farm_id}: {original_query}. Assess weather and give farm timing advice.",
        "market_agent":  f"For farm {farm_id}: {original_query}. Give market prices and selling advice.",
        "pest_agent":    f"For farm {farm_id}: {original_query}. Check for pest/disease threats.",
    }
    return prefixes.get(agent_name, f"For farm {farm_id}: {original_query}")
