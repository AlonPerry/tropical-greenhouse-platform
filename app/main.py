from datetime import datetime, timezone
import json
import math
import os
import random
from fastapi import FastAPI, Query
import psycopg
import redis

app = FastAPI(title="Tropical Greenhouse Multi-Season 24h Simulator")

REDIS_URL = os.getenv("REDIS_URL", "").strip()
DATABASE_URL = os.getenv("DATABASE_URL", "").strip()
STATE_KEY = "greenhouse:sim:state"

_redis_client = None
if REDIS_URL:
    _redis_client = redis.Redis.from_url(REDIS_URL, decode_responses=True, socket_connect_timeout=1.5)


def init_db() -> bool:
    """Create telemetry history table if DATABASE_URL is configured and reachable."""
    if not DATABASE_URL:
        return False
    try:
        with psycopg.connect(DATABASE_URL, connect_timeout=3) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    CREATE TABLE IF NOT EXISTS telemetry_logs (
                        id BIGSERIAL PRIMARY KEY,
                        recorded_at_utc TIMESTAMPTZ NOT NULL,
                        zone TEXT NOT NULL,
                        day INT NOT NULL,
                        season TEXT NOT NULL,
                        sim_time TEXT NOT NULL,
                        temperature_c REAL NOT NULL,
                        humidity_pct REAL NOT NULL,
                        soil_moisture_pct REAL NOT NULL,
                        natural_light_lux INT NOT NULL,
                        light_lux INT NOT NULL,
                        actuators_json JSONB NOT NULL,
                        triggers_json JSONB NOT NULL
                    )
                    """
                )
            conn.commit()
        return True
    except psycopg.Error:
        return False


def db_is_reachable() -> bool:
    """Check whether PostgreSQL accepts connections."""
    if not DATABASE_URL:
        return False
    try:
        with psycopg.connect(DATABASE_URL, connect_timeout=1.5) as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT 1")
        return True
    except psycopg.Error:
        return False


def record_telemetry_row(payload: dict) -> None:
    """Persist a single telemetry snapshot into PostgreSQL when configured."""
    if not DATABASE_URL:
        return
    try:
        with psycopg.connect(DATABASE_URL, connect_timeout=2) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO telemetry_logs (
                        recorded_at_utc, zone, day, season, sim_time,
                        temperature_c, humidity_pct, soil_moisture_pct,
                        natural_light_lux, light_lux, actuators_json, triggers_json
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s::jsonb)
                    """,
                    (
                        payload["timestamp_utc"],
                        payload["zone"],
                        payload["day"],
                        payload["season"],
                        payload["sim_time"],
                        payload["sensors"]["temperature_c"],
                        payload["sensors"]["humidity_pct"],
                        payload["sensors"]["soil_moisture_pct"],
                        payload["sensors"]["natural_light_lux"],
                        payload["sensors"]["light_lux"],
                        json.dumps(payload["actuators"]),
                        json.dumps(payload["last_triggers"]),
                    ),
                )
            conn.commit()
    except psycopg.Error:
        pass


@app.on_event("startup")
def on_startup() -> None:
    init_db()


def initial_state(
    season: str = "winter",
    season_days: int = 1,
    auto_rotate: bool = True,
) -> dict:
    """Initialize simulation state at 06:00 on Day 1 for the selected season."""
    is_winter = season == "winter"
    return {
        "season": season,
        "season_days": season_days,
        "auto_rotate": auto_rotate,
        "day": 1,
        "days_in_current_season": 1,
        "hour": 6,
        "temperature_c": 18.5 if is_winter else 26.5,
        "humidity_pct": 76.0,
        "soil_moisture_pct": 54.0,
        "natural_light_lux": 6000,
        "light_lux": 6000,
        "actuators": {
            "shading": False,
            "grow_light": False,
            "heating": False,
            "irrigation": False,
        },
        "last_triggers": [],
    }


_memory_state = initial_state(season="winter", season_days=1, auto_rotate=True)


def redis_is_reachable() -> bool:
    """Check whether configured Redis server responds to PING."""
    if _redis_client is None:
        return False
    try:
        return bool(_redis_client.ping())
    except redis.RedisError:
        return False


def load_state() -> dict:
    """Load state from Redis when available, falling back to in-memory state."""
    if _redis_client is not None:
        try:
            raw = _redis_client.get(STATE_KEY)
            if raw:
                return json.loads(raw)
            save_state(_memory_state)
            return dict(_memory_state)
        except redis.RedisError:
            pass
    return _memory_state


def save_state(current: dict) -> None:
    """Persist state to in-memory fallback and to Redis when available."""
    global _memory_state
    _memory_state = current
    if _redis_client is not None:
        try:
            _redis_client.set(STATE_KEY, json.dumps(current))
        except redis.RedisError:
            pass


def next_season(current: str) -> str:
    """Toggle between winter and summer for fast day-by-day demonstration."""
    return "summer" if current == "winter" else "winter"


def natural_daylight_lux(hour: int, season: str) -> int:
    """Estimate external daylight (lux) in Israel by hour and season."""
    if season == "winter":
        if hour < 6 or hour >= 17:
            return 0
        progress = (hour - 6) / 11.0
        curve = max(0.0, math.sin(progress * math.pi))
        peak_lux = 29000
    else:
        if hour < 5 or hour >= 20:
            return 0
        progress = (hour - 5) / 14.5
        curve = max(0.0, math.sin(progress * math.pi))
        peak_lux = 44000

    jitter = random.uniform(0.92, 1.08)
    return int(round(peak_lux * curve * jitter))


def step_hour(advance_hours: int = 1) -> dict:
    """Advance simulation by `advance_hours` (1 step = 1 hour) and update controls."""
    state = load_state()

    for _ in range(advance_hours):
        triggers = []
        act = state["actuators"]

        state["hour"] = (state["hour"] + 1) % 24
        hour = state["hour"]

        if hour == 0:
            state["day"] += 1
            if state["auto_rotate"] and state["days_in_current_season"] >= state["season_days"]:
                old_season = state["season"]
                new_season = next_season(old_season)
                state["season"] = new_season
                state["days_in_current_season"] = 1
                triggers.append(f"season_switch: {old_season} -> {new_season}")
            else:
                state["days_in_current_season"] += 1

        season = state["season"]

        nat_lux = natural_daylight_lux(hour, season)
        state["natural_light_lux"] = nat_lux

        if season == "winter":
            daily_temp_wave = 20.5 + 5.5 * math.sin(((hour - 7) / 24.0) * 2 * math.pi)
        else:
            daily_temp_wave = 28.5 + 6.5 * math.sin(((hour - 7) / 24.0) * 2 * math.pi)

        state["temperature_c"] += 0.45 * (daily_temp_wave - state["temperature_c"]) + random.uniform(-0.6, 0.6)

        evaporation_rate = 2.4 if (10 <= hour <= 16) else 1.2
        state["soil_moisture_pct"] -= evaporation_rate + random.uniform(0.2, 1.0)

        target_humidity = 82.0 - 0.8 * (state["temperature_c"] - 20.0) + 0.15 * (state["soil_moisture_pct"] - 50.0)
        state["humidity_pct"] += 0.35 * (target_humidity - state["humidity_pct"]) + random.uniform(-1.5, 1.5)

        should_shade = (14 <= hour < 16) or (nat_lux > 36000)
        if should_shade and not act["shading"]:
            act["shading"] = True
            triggers.append("shading_on: afternoon window (14:00-16:00) or high external lux")
        elif not should_shade and act["shading"]:
            act["shading"] = False
            triggers.append("shading_off: exited shading condition")

        should_grow_light = (season == "winter") and (17 <= hour < 20)
        if should_grow_light and not act["grow_light"]:
            act["grow_light"] = True
            triggers.append("grow_light_on: winter evening extension (17:00-20:00)")
        elif not should_grow_light and act["grow_light"]:
            act["grow_light"] = False
            triggers.append("grow_light_off: winter evening extension ended")

        if state["temperature_c"] < 17.5 and not act["heating"]:
            act["heating"] = True
            triggers.append("heating_on: temperature below 17.5C")
        elif state["temperature_c"] >= 19.5 and act["heating"]:
            act["heating"] = False
            triggers.append("heating_off: temperature reached 19.5C")

        if state["soil_moisture_pct"] < 48.0 and not act["irrigation"]:
            act["irrigation"] = True
            triggers.append("irrigation_on: soil moisture below 48%")
        elif state["soil_moisture_pct"] >= 65.0 and act["irrigation"]:
            act["irrigation"] = False
            triggers.append("irrigation_off: soil moisture reached 65%")

        inside_lux = float(nat_lux)
        if act["shading"]:
            inside_lux *= 0.45
            state["temperature_c"] -= 1.2
        if act["grow_light"]:
            inside_lux += 9000.0
        if act["heating"]:
            state["temperature_c"] += 2.0
            state["humidity_pct"] -= 1.5
        if act["irrigation"]:
            state["soil_moisture_pct"] += 8.0
            state["humidity_pct"] += 2.5

        state["light_lux"] = int(max(0, min(60000, round(inside_lux))))
        state["temperature_c"] = round(max(5.0, min(45.0, state["temperature_c"])), 1)
        state["humidity_pct"] = round(max(25.0, min(98.0, state["humidity_pct"])), 1)
        state["soil_moisture_pct"] = round(max(10.0, min(95.0, state["soil_moisture_pct"])), 1)

        if triggers:
            state["last_triggers"] = triggers

    save_state(state)
    return state


@app.get("/health")
def health() -> dict:
    """Return service liveness, Redis & DB status, and current simulated clock/season."""
    current = load_state()
    return {
        "status": "ok",
        "service": "tropical-greenhouse-sim",
        "redis_connected": redis_is_reachable(),
        "db_connected": db_is_reachable(),
        "day": current["day"],
        "season": current["season"],
        "sim_time": f"{current['hour']:02d}:00",
    }


@app.get("/telemetry")
def telemetry(hours: int = Query(default=1, ge=1, le=48)) -> dict:
    """Advance simulation by `hours` (default 1h), log snapshot to DB, and return state."""
    current = step_hour(advance_hours=hours)
    payload = {
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "zone": "tropical-house-israel",
        "day": current["day"],
        "season": current["season"],
        "season_days": current["season_days"],
        "auto_rotate": current["auto_rotate"],
        "sim_time": f"{current['hour']:02d}:00",
        "sensors": {
            "temperature_c": current["temperature_c"],
            "humidity_pct": current["humidity_pct"],
            "soil_moisture_pct": current["soil_moisture_pct"],
            "natural_light_lux": current["natural_light_lux"],
            "light_lux": current["light_lux"],
        },
        "actuators": dict(current["actuators"]),
        "last_triggers": list(current["last_triggers"]),
    }
    record_telemetry_row(payload)
    return payload


@app.get("/history")
def history(limit: int = Query(default=10, ge=1, le=100)) -> dict:
    """Return latest stored telemetry rows from PostgreSQL."""
    if not DATABASE_URL:
        return {"db_connected": False, "rows": []}
    try:
        with psycopg.connect(DATABASE_URL, connect_timeout=2) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT id, recorded_at_utc, day, season, sim_time,
                           temperature_c, humidity_pct, soil_moisture_pct, light_lux
                    FROM telemetry_logs
                    ORDER BY id DESC
                    LIMIT %s
                    """,
                    (limit,),
                )
                cols = [d.name for d in cur.description]
                rows = [
                    {
                        k: (v.isoformat() if hasattr(v, "isoformat") else v)
                        for k, v in zip(cols, r)
                    }
                    for r in cur.fetchall()
                ]
        return {"db_connected": True, "count": len(rows), "rows": rows}
    except psycopg.Error as exc:
        return {"db_connected": False, "error": str(exc), "rows": []}


@app.post("/reset")
def reset(
    season: str = Query(default="winter", pattern="^(winter|summer)$"),
    season_days: int = Query(default=1, ge=1, le=30),
    auto_rotate: bool = Query(default=True),
) -> dict:
    """Reset simulation to Day 1, 06:00 with configurable season duration and rotation."""
    fresh = initial_state(season=season, season_days=season_days, auto_rotate=auto_rotate)
    save_state(fresh)
    return {
        "status": "reset",
        "day": fresh["day"],
        "season": fresh["season"],
        "season_days": fresh["season_days"],
        "auto_rotate": fresh["auto_rotate"],
        "sim_time": f"{fresh['hour']:02d}:00",
    }
