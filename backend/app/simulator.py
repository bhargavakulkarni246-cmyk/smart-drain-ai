import asyncio
from collections import defaultdict, deque
from datetime import datetime, timezone
import math
import random
from sqlalchemy import select, desc, delete
from .database import SessionLocal
from .models import (
    Drain,
    Reading,
    Assessment,
    Alert,
    AuthorityLog,
    CitizenIncident,
    Officer,
    OfficerMessage,
    DispatchRecord,
)
from .engine import assess_ml
from .bbmp_directory import BBMP_OFFICES, RISK_MATRIX_LEVELS, find_nearest_bbmp, calculate_response_metrics
from .ml_engine import ml_model
from .rajakaluve_paths import get_rajakaluve_waypoints
from .weather import get_bengaluru_weather
from .dispatcher import dispatch_config, build_handoff_links, dispatch_external_alert
from .ai_agent import (
    autonomous_state,
    add_thought,
    add_proactive_briefing,
    get_agent_snapshot,
    agent_thoughts,
    regulation_stats,
)
from .config import SIMULATOR_INTERVAL_SECONDS

state: dict[int, dict] = {}
history_buffer: dict[int, deque] = defaultdict(lambda: deque(maxlen=35))
latest_assess_extras: dict[int, dict] = {}
latest_snapshot: dict | None = None
pre_notified_state: dict[str, str] = {}

VALLEY_TRAIN_LINES = [
    {
        "id": "SOUTH_EXPRESS",
        "name": "Line 1 · Basavanagudi–Bellandur Express",
        "color": "#22c55e",
        "stations": ["BSG-01", "BSG-02", "BSG-03", "BLR-05", "BLR-07", "BLR-08", "BLR-09"],
    },
    {
        "id": "CENTRAL_TRUNK",
        "name": "Line 2 · Malleshwaram–Central Trunk",
        "color": "#38bdf8",
        "stations": ["BLR-06", "BLR-04", "BLR-15", "BLR-05"],
    },
    {
        "id": "EAST_FEEDER",
        "name": "Line 3 · Indiranagar–ORR Corridor",
        "color": "#a855f7",
        "stations": ["BLR-16", "BLR-10", "BLR-17", "BLR-09"],
    },
    {
        "id": "BTM_LINE",
        "name": "Line 4 · Jayanagar–Silk Board Line",
        "color": "#f59e0b",
        "stations": ["BLR-13", "BLR-14", "BLR-08"],
    },
    {
        "id": "NORTH_EXPRESS",
        "name": "Line 5 · Manyata–Hebbal Express",
        "color": "#ec4899",
        "stations": ["BLR-18", "BLR-19", "BLR-12"],
    },
    {
        "id": "OUTFALL_TERMINALS",
        "name": "Line 6 · Vrishabhavathi & Whitefield Outfalls",
        "color": "#14b8a6",
        "stations": ["BLR-20", "BLR-11"],
    },
]

sim_control = {
    "deployed": False,
    "paused": True,
    "scenario": "NORMAL",
    "rainfall_override_mm_hr": None,
    "speed_multiplier": 1.0,
    "tick": 0,
    "blocked_drains": {},
    "mitigated_drains": {},
    "diversion_drains": set(),
    "traffic_diversions": set(),
}

TRAFFIC_CORRIDOR_MAP = {
    "BLR-08": {
        "corridor_id": "TRF-SILKBOARD",
        "road_name": "Central Silk Board Junction & Outer Ring Road",
        "detour_route": "Divert ORR / Hosur Rd traffic via BTM 29th Main -> HSR Sector 2 (27th Main) -> Agara Flyover Service Rd",
        "alternate_corridors": ["HSR 27th Main", "BTM 29th Main", "Agara Elevated Loop"],
        "ambulance_corridor": "St. John's Hospital -> Koramangala 80ft Rd -> Sarjapur Signal Bypass",
        "commuter_impact": "~28,000 peak PCU/hr",
    },
    "BLR-04": {
        "corridor_id": "TRF-KRMARKET",
        "road_name": "KR Market & Majestic Bus Terminus Underpass",
        "detour_route": "Close KR Market Underpass entry; divert via Hudson Circle -> NR Road Elevated -> Mysuru Bank Circle",
        "alternate_corridors": ["NR Road Flyover", "Hudson Circle", "KG Road Bypass"],
        "ambulance_corridor": "Victoria Hospital -> Chamarajpet 5th Main -> Lalbagh West Gate",
        "commuter_impact": "~22,000 peak PCU/hr",
    },
    "BLR-18": {
        "corridor_id": "TRF-MANYATA",
        "road_name": "Manyata Tech Park / Nagawara ORR Service Rd",
        "detour_route": "Route Hebbal-KR Puram traffic onto Nagawara Flyover upper deck; divert tech-park entry via Thanisandra Main Rd",
        "alternate_corridors": ["Thanisandra Main Rd", "Hennur Cross Bypass", "Hebbal Ring Ramp"],
        "ambulance_corridor": "Baptist Hospital -> Bellary Rd Elevated -> Yelahanka Bypass",
        "commuter_impact": "~24,000 peak PCU/hr",
    },
    "BLR-20": {
        "corridor_id": "TRF-NAYANDA",
        "road_name": "Nayandahalli Junction & Mysuru Rd Underpass",
        "detour_route": "Close lower underpass ramp; divert Bengaluru-Mysuru expressway flow via NICE Ring Rd Link -> Vijayanagar Chord Rd",
        "alternate_corridors": ["NICE Link Ramp", "Vijayanagar Chord Rd", "Magadi Rd Outer"],
        "ambulance_corridor": "Rajarajeshwari Hospital -> NICE Peripheral -> Kengeri Satellite",
        "commuter_impact": "~19,500 peak PCU/hr",
    },
    "BLR-17": {
        "corridor_id": "TRF-MARATHAHALLI",
        "road_name": "Marathahalli Bridge & ORR Tech Belt",
        "detour_route": "Keep upper bridge open; divert Bellandur-bound service traffic via HAL Old Airport Rd -> Kundalahalli Gate",
        "alternate_corridors": ["HAL Old Airport Rd", "Kundalahalli Gate", "Varthur Main Rd"],
        "ambulance_corridor": "Sakra World Hospital -> Outer Ring Flyover Express Lane",
        "commuter_impact": "~26,000 peak PCU/hr",
    },
    "BLR-09": {
        "corridor_id": "TRF-ECOSPACE",
        "road_name": "Bellandur / RMZ Ecospace ORR Spillway",
        "detour_route": "Restrict Ecospace service lane; route traffic via Sarjapur Rd -> Haralur Rd -> Iblur Flyover",
        "alternate_corridors": ["Sarjapur Main Rd", "Haralur Cross", "Iblur Upper Deck"],
        "ambulance_corridor": "Manipal Hospital Sarjapur -> Iblur Elevated Corridor",
        "commuter_impact": "~25,000 peak PCU/hr",
    },
    "BLR-07": {
        "corridor_id": "TRF-EJIPURA",
        "road_name": "Koramangala 4th Block & Ejipura Inner Ring",
        "detour_route": "Divert Sony World junction flow via Indiranagar 100ft Rd -> Domlur Flyover -> Intermediate Ring Rd",
        "alternate_corridors": ["100ft Rd Indiranagar", "Domlur IRR", "80ft Koramangala"],
        "ambulance_corridor": "St. John's Trauma -> 100ft Rd -> Old Airport Rd",
        "commuter_impact": "~16,500 peak PCU/hr",
    },
    "BLR-12": {
        "corridor_id": "TRF-HEBBAL",
        "road_name": "Hebbal Flyover Ramp & Bellary Rd Outfall",
        "detour_route": "Shift Airport corridor buses to elevated express ramp; divert local loop via Sahakarnagar -> Vidyaranyapura",
        "alternate_corridors": ["Bellary Rd Elevated", "Sahakarnagar Main", "Yelahanka New Town"],
        "ambulance_corridor": "Aster CMI -> Bellary Rd Express Corridor",
        "commuter_impact": "~27,000 peak PCU/hr",
    },
    "BLR-11": {
        "corridor_id": "TRF-WHITEFIELD",
        "road_name": "Whitefield / ITPL Main Road Corridor",
        "detour_route": "Reroute Graph India / ITPB flow via Hoodi Circle -> Mahadevapura Outer Loop -> Graphite Bypass",
        "alternate_corridors": ["Hoodi Main Rd", "Kadugodi Bridge", "Mahadevapura Loop"],
        "ambulance_corridor": "Manipal Whitefield -> Hoodi Elevated Bypass",
        "commuter_impact": "~20,000 peak PCU/hr",
    },
    "BSG-01": {
        "corridor_id": "TRF-BULLTEMPLE",
        "road_name": "Bull Temple Rd & BMSCE Frontage Culvert",
        "detour_route": "Divert Basavanagudi commuter traffic via Gandhi Bazaar Main Rd -> Bugle Rock Rd -> Lalbagh West",
        "alternate_corridors": ["Bugle Rock Rd", "DVG Rd Parallel", "NR Colony Loop"],
        "ambulance_corridor": "Shekar Hospital -> Bull Temple Outer -> South End Circle",
        "commuter_impact": "~11,000 peak PCU/hr",
    },
    "BLR-14": {
        "corridor_id": "TRF-BTM",
        "road_name": "BTM Layout 2nd Stage & Madiwala Lake Front",
        "detour_route": "Divert Bannerghatta-Silk Board cross traffic via Jayanagar 9th Block -> East End Main Rd",
        "alternate_corridors": ["East End Main Rd", "Bannerghatta Parallel", "Jayanagar 4th T"],
        "ambulance_corridor": "Jayadeva Hospital -> Bannerghatta Elevated -> Dairy Circle",
        "commuter_impact": "~18,000 peak PCU/hr",
    },
}


def _iso_utc(dt):
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.isoformat()


def get_sim_state():
    return {
        "deployed": sim_control["deployed"],
        "paused": sim_control["paused"],
        "scenario": sim_control["scenario"],
        "rainfall_override_mm_hr": sim_control["rainfall_override_mm_hr"],
        "speed_multiplier": sim_control["speed_multiplier"],
        "tick": sim_control["tick"],
        "blocked_drains": dict(sim_control["blocked_drains"]),
        "mitigated_drains": dict(sim_control["mitigated_drains"]),
        "diversion_drains": sorted(sim_control["diversion_drains"]),
        "traffic_diversions": sorted(sim_control["traffic_diversions"]),
    }


def get_cached_snapshot(db=None):
    global latest_snapshot
    if latest_snapshot is not None:
        return latest_snapshot
    if db is not None:
        latest_snapshot = build_network_snapshot(db)
        return latest_snapshot
    with SessionLocal() as session:
        latest_snapshot = build_network_snapshot(session)
        return latest_snapshot


def get_drain_history(drain_id: int, limit: int = 35):
    buf = history_buffer.get(drain_id)
    if buf:
        return list(buf)[-limit:]
    with SessionLocal() as db:
        rows = db.scalars(
            select(Reading)
            .where(Reading.drain_id == drain_id)
            .order_by(desc(Reading.timestamp))
            .limit(limit)
        ).all()
        assesses = db.scalars(
            select(Assessment)
            .where(Assessment.drain_id == drain_id)
            .order_by(desc(Assessment.timestamp))
            .limit(limit)
        ).all()
        rows.reverse()
        assesses.reverse()
        items = []
        for idx, r in enumerate(rows):
            a = assesses[idx] if idx < len(assesses) else (assesses[-1] if assesses else None)
            items.append(
                {
                    "timestamp": _iso_utc(r.timestamp),
                    "water_level_cm": r.water_level_cm,
                    "flow_rate_lps": r.flow_rate_lps,
                    "water_speed_mps": r.water_speed_mps,
                    "rainfall_mm_hr": r.rainfall_mm_hr,
                    "blockage_score": round(float(a.blockage_score), 1) if a else 0.0,
                    "flood_risk_score": round(float(a.flood_risk_score), 1) if a else 10.0,
                    "flow_risk_index": round(float(a.flood_risk_score), 1) if a else 10.0,
                }
            )
        history_buffer[drain_id].extend(items)
        return items


def warm_cache():
    global latest_snapshot
    get_bengaluru_weather()
    with SessionLocal() as db:
        stale = db.scalars(select(Alert).where(Alert.resolved == False)).all()
        for al in stale:
            al.status = "RESOLVED"
            al.resolved = True
        db.commit()

        drains = db.scalars(select(Drain).order_by(Drain.code)).all()
        for d in drains:
            rows = db.scalars(
                select(Reading)
                .where(Reading.drain_id == d.id)
                .order_by(desc(Reading.timestamp))
                .limit(35)
            ).all()
            assesses = db.scalars(
                select(Assessment)
                .where(Assessment.drain_id == d.id)
                .order_by(desc(Assessment.timestamp))
                .limit(35)
            ).all()
            rows.reverse()
            assesses.reverse()
            history_buffer[d.id].clear()
            for idx, r in enumerate(rows):
                a = assesses[idx] if idx < len(assesses) else (assesses[-1] if assesses else None)
                history_buffer[d.id].append(
                    {
                        "timestamp": _iso_utc(r.timestamp),
                        "water_level_cm": r.water_level_cm,
                        "flow_rate_lps": r.flow_rate_lps,
                        "water_speed_mps": r.water_speed_mps,
                        "rainfall_mm_hr": r.rainfall_mm_hr,
                        "blockage_score": round(float(a.blockage_score), 1) if a else 0.0,
                        "flood_risk_score": round(float(a.flood_risk_score), 1) if a else 10.0,
                        "flow_risk_index": round(float(a.flood_risk_score), 1) if a else 10.0,
                    }
                )
        if not agent_thoughts:
            add_thought(
                "OBSERVE",
                "CITY-WIDE",
                "Bengaluru",
                "Autonomous AI Regulator Online · 6 Valley Lines Monitored",
                "Continuously scanning all 20 corridors for velocity decay, pre-blockage cascades, and flow risk index.",
                "ACTIVE",
            )
        latest_snapshot = build_network_snapshot(db)


def set_scenario(scenario: str, rainfall_mm_hr: float | None = None, auto_stream: bool = True):
    sim_control["scenario"] = scenario
    sim_control["rainfall_override_mm_hr"] = rainfall_mm_hr
    sim_control["deployed"] = auto_stream
    sim_control["paused"] = not auto_stream
    if scenario == "CLOUDBURST" and not sim_control["blocked_drains"]:
        sim_control["blocked_drains"]["BLR-08"] = 0.88
        sim_control["blocked_drains"]["BSG-02"] = 0.82


def inject_blockage(drain_code: str, severity: float = 0.88):
    sim_control["mitigated_drains"].pop(drain_code, None)
    if severity <= 0.05:
        sim_control["blocked_drains"].pop(drain_code, None)
    else:
        sim_control["blocked_drains"][drain_code] = max(0.25, min(1.0, float(severity)))


def clear_blockage(drain_code: str):
    sim_control["blocked_drains"].pop(drain_code, None)
    sim_control["mitigated_drains"].pop(drain_code, None)
    sim_control["diversion_drains"].discard(drain_code)


def dispatch_mitigation(drain_code: str, mode: str = "CREW"):
    if mode == "DIVERSION":
        sim_control["diversion_drains"].add(drain_code)
    else:
        sim_control["mitigated_drains"][drain_code] = 3


def reset_simulation():
    sim_control["deployed"] = False
    sim_control["paused"] = True
    sim_control["scenario"] = "NORMAL"
    sim_control["rainfall_override_mm_hr"] = None
    sim_control["speed_multiplier"] = 1.0
    sim_control["blocked_drains"].clear()
    sim_control["mitigated_drains"].clear()
    sim_control["diversion_drains"].clear()
    sim_control["traffic_diversions"].clear()
    pre_notified_state.clear()
    state.clear()
    autonomous_state["enabled"] = False
    autonomous_state["current_focus"] = "Standby — awaiting field telemetry or remote simulation"


def _base_rainfall(tick: int) -> float:
    override = sim_control["rainfall_override_mm_hr"]
    if override is not None:
        return max(0.0, float(override) + random.uniform(-1.2, 1.2))
    scenario = sim_control["scenario"]
    if scenario == "CLOUDBURST":
        return max(38.0, 56.0 + 12.0 * math.sin(tick / 5.0) + random.uniform(-3.0, 4.0))
    if scenario == "MONSOON_SURGE":
        return max(16.0, 28.0 + 7.0 * math.sin(tick / 6.0) + random.uniform(-2.5, 2.5))
    # Default standby rain mirrors live Open-Meteo Bengaluru weather!
    live_rain = get_bengaluru_weather().get("current_rain_mm_hr", 0.0)
    return max(0.0, float(live_rain) + 3.2 + 2.5 * math.sin(tick / 8.0))


def dispatch_alert_to_nearest_bbmp(
    db,
    drain: Drain,
    alert: Alert,
    risk_pct: int,
    rainfall_mm_hr: float = 0.0,
    message_text: str = "",
) -> dict:
    """
    Automatically route an alert to the nearest BBMP SWD office and compute both
    alert dispatch response time (seconds) and estimated field crew arrival ETA (minutes).
    """
    nearest = find_nearest_bbmp(
        drain.latitude,
        drain.longitude,
        risk_pct,
        rainfall_mm_hr=rainfall_mm_hr,
    )
    now = datetime.now(timezone.utc)
    created = alert.created_at or now
    if created.tzinfo is None:
        created = created.replace(tzinfo=timezone.utc)

    first_send = alert.sent_to_bbmp_at is None
    if first_send:
        alert.sent_to_bbmp_at = now
        elapsed_sec = max(0.2, round((now - created).total_seconds(), 2))
        alert.dispatch_response_time_sec = elapsed_sec
    else:
        elapsed_sec = alert.dispatch_response_time_sec or 0.4

    alert.bbmp_office_id = nearest["id"]
    alert.bbmp_office_name = nearest["office_name"]
    alert.bbmp_phone = nearest["phone"]
    alert.bbmp_distance_km = nearest["distance_km"]
    alert.estimated_arrival_min = nearest["estimated_arrival_min"]

    drain_dict = {
        "code": drain.code,
        "zone": drain.zone,
        "latitude": drain.latitude,
        "longitude": drain.longitude,
    }
    msg = message_text or alert.message
    eng_sol = (latest_assess_extras.get(drain.id) or {}).get("engineer_solution")
    links = build_handoff_links(nearest, drain_dict, risk_pct, msg, engineer_solution=eng_sol)

    if first_send:
        db.add(
            DispatchRecord(
                channel="BBMP_AUTO",
                drain_code=drain.code,
                target_office=nearest["office_name"],
                status="SENT",
                detail=(
                    f"Auto-sent to {nearest['office_name']} ({nearest['distance_km']} km) · "
                    f"Dispatch {elapsed_sec}s · Crew ETA ~{nearest['estimated_arrival_min']}m"
                ),
                handoff_url=links["whatsapp_url"],
            )
        )
        db.add(
            AuthorityLog(
                officer="SmartDrain BBMP Auto-Router",
                drain_code=drain.code,
                zone=drain.zone,
                action="BBMP_ALERT_SENT",
                note=(
                    f"Alert sent to nearest office: {nearest['office_name']} (Tel {nearest['phone']}, "
                    f"{nearest['distance_km']} km). Dispatch response: {elapsed_sec}s | Est. Crew ETA: ~{nearest['estimated_arrival_min']} min."
                ),
            )
        )
        for ch, key in (("WEBHOOK", "webhook_url"), ("TELEGRAM", "telegram_bot_token")):
            if dispatch_config.get(key):
                res = dispatch_external_alert(
                    ch,
                    {
                        "drain_code": drain.code,
                        "zone": drain.zone,
                        "risk_pct": risk_pct,
                        "message": msg,
                        "bbmp_office": nearest["office_name"],
                        "bbmp_phone": nearest["phone"],
                        "dispatch_response_time_sec": elapsed_sec,
                        "estimated_arrival_min": nearest["estimated_arrival_min"],
                        "maps_url": links["maps_url"],
                    },
                )
                db.add(
                    DispatchRecord(
                        channel=ch,
                        drain_code=drain.code,
                        target_office=nearest["office_name"],
                        status=res["status"],
                        detail=res["detail"],
                        handoff_url=links["maps_url"],
                    )
                )

    return {
        "bbmp_nearest": nearest,
        "handoff": links,
        "dispatch_response_time_sec": elapsed_sec,
        "estimated_arrival_min": nearest["estimated_arrival_min"],
    }


def _derive_flow_status(drain_code: str, reading, assessment):
    if drain_code in sim_control["mitigated_drains"]:
        return "CREW_FIXING"
    if not assessment:
        return "FLOWING_SMOOTHLY"
    risk = assessment.flood_risk_score
    if risk > 75.0 or assessment.severity == "CRITICAL":
        return "CRITICAL_OVERFLOW"
    if drain_code in sim_control["blocked_drains"] or assessment.blockage_score >= 50:
        return "BLOCKED_BACKUP"
    if risk > 40.0:
        return "SLOWING_SILT"
    if reading and reading.rainfall_mm_hr >= 20:
        return "HEAVY_LOAD"
    return "FLOWING_SMOOTHLY"


def build_domino_cascades(items: list[dict], node_by_code: dict[str, dict]) -> list[dict]:
    """Trace upstream->downstream overflow domino chains across Bengaluru's Raja Kaluve DAG."""
    cascades = []
    for item in items:
        d = item["drain"]
        a = item.get("assessment") or {}
        r = item.get("reading") or {}
        root_code = d["code"]
        depth_pct = round((float(r.get("water_level_cm", 20.0)) / max(1.0, float(d.get("depth_cm", 120.0)))) * 100.0, 1)
        risk_pct = float(a.get("flood_risk_score", 10.0))
        block_pct = float(a.get("blockage_score", 0.0))
        has_downstream = bool(d.get("downstream_code") and d["downstream_code"] in node_by_code)
        if not has_downstream:
            continue
        if risk_pct <= 40.0 and block_pct < 42.0 and depth_pct < 72.0:
            continue

        chain = []
        visited = {root_code}
        cur_code = d.get("downstream_code")
        hop = 1
        while cur_code and cur_code in node_by_code and cur_code not in visited and hop <= 5:
            visited.add(cur_code)
            target = node_by_code[cur_code]
            td = target["drain"]
            ta = target.get("assessment") or {}
            tr = target.get("reading") or {}
            t_risk = float(ta.get("flood_risk_score", 10.0))
            atten = max(0.32, 1.0 - (hop - 1) * 0.18)
            spill_surge_lps = round(max(4.5, (float(d.get("capacity_lps", 50.0)) * (risk_pct / 100.0) * 0.55) * atten), 1)
            projected_pct = round(min(99.0, max(t_risk, t_risk + (risk_pct - 35.0) * 0.42 * atten)), 1)
            chain.append(
                {
                    "hop": hop,
                    "code": td["code"],
                    "zone": td["zone"],
                    "current_risk_pct": round(t_risk, 1),
                    "projected_domino_risk_pct": projected_pct,
                    "spill_surge_lps": spill_surge_lps,
                    "eta_impact_min": hop * 9,
                    "water_speed_mps": tr.get("water_speed_mps", 1.1),
                }
            )
            cur_code = td.get("downstream_code")
            hop += 1

        if not chain:
            continue
        fix_active = (root_code in sim_control["mitigated_drains"]) or (root_code in sim_control["diversion_drains"])
        severity = "CONTAINED" if fix_active else ("ACTIVE_SPILL" if (risk_pct > 70.0 or depth_pct >= 80.0) else "DOMINO_WATCH")
        domino_score = round(min(100.0, risk_pct * 0.6 + len(chain) * 9.5 + (block_pct * 0.25)), 1)
        cascades.append(
            {
                "root_code": root_code,
                "root_zone": d["zone"],
                "root_risk_pct": round(risk_pct, 1),
                "root_blockage_pct": round(block_pct, 1),
                "root_depth_pct": depth_pct,
                "cascade_severity": severity,
                "domino_risk_score": domino_score,
                "affected_count": len(chain),
                "affected_chain": chain,
                "fix_active": fix_active,
                "recommended_fix": (
                    f"Engage relief bypass gate & hydro-jet root blockage at {d['zone']} ({root_code}) "
                    f"to prevent +{chain[0]['spill_surge_lps']} L/s spill surge into {len(chain)} downstream corridor(s)."
                ),
            }
        )
    cascades.sort(key=lambda c: (0 if c["fix_active"] else 1, c["domino_risk_score"]), reverse=True)
    return cascades


def build_traffic_reroutes(items: list[dict], node_by_code: dict[str, dict], domino_cascades: list[dict]) -> list[dict]:
    """Generate live Bengaluru Traffic Re-Routing plans for flood-affected junctions & underpasses."""
    domino_downstream_codes = set()
    for cas in domino_cascades:
        if not cas.get("fix_active"):
            for step in cas.get("affected_chain", []):
                domino_downstream_codes.add(step["code"])

    reroutes = []
    for drain_code, info in TRAFFIC_CORRIDOR_MAP.items():
        node = node_by_code.get(drain_code)
        if not node:
            continue
        d = node["drain"]
        r = node.get("reading") or {}
        a = node.get("assessment") or {}
        risk_pct = float(a.get("flood_risk_score", 10.0))
        depth_pct = round((float(r.get("water_level_cm", 20.0)) / max(1.0, float(d.get("depth_cm", 120.0)))) * 100.0, 1)
        in_domino = drain_code in domino_downstream_codes
        manually_active = drain_code in sim_control["traffic_diversions"]
        fix_active = drain_code in sim_control["mitigated_drains"] or drain_code in sim_control["diversion_drains"]
        triggered = risk_pct > 40.0 or depth_pct >= 68.0 or in_domino or manually_active
        if not triggered:
            continue

        if manually_active:
            btp_status = "DIVERSION_ACTIVE"
        elif risk_pct > 75.0 or depth_pct >= 80.0:
            btp_status = "URGENT_REROUTE_REQUIRED"
        else:
            btp_status = "PREVENTIVE_ADVISORY"

        hazard = (
            "UNDERPASS_SUBMERGENCE"
            if risk_pct > 75.0 or depth_pct >= 82.0
            else ("DOMINO_SURGE_RISK" if in_domino else "SURFACE_WATERLOGGING")
        )
        delay_min = int(max(6, round((risk_pct * 0.35) + (10 if in_domino else 0) - (8 if manually_active else 0))))
        reroutes.append(
            {
                "corridor_id": info["corridor_id"],
                "drain_code": drain_code,
                "zone": d["zone"],
                "road_name": info["road_name"],
                "latitude": d["latitude"],
                "longitude": d["longitude"],
                "risk_pct": round(risk_pct, 1),
                "depth_pct": depth_pct,
                "underpass_hazard": hazard,
                "detour_route": info["detour_route"],
                "alternate_corridors": info["alternate_corridors"],
                "ambulance_corridor": info["ambulance_corridor"],
                "commuter_impact": info["commuter_impact"],
                "estimated_delay_min": delay_min,
                "btp_status": btp_status,
                "diversion_active": manually_active,
                "fix_active": fix_active,
                "in_domino_path": in_domino,
            }
        )
    reroutes.sort(key=lambda x: (1 if x["diversion_active"] else 2, x["risk_pct"]), reverse=True)
    return reroutes


def build_analytics_summary(items: list[dict], all_alerts: list[dict], incidents: list[dict]) -> dict:
    """Compute real backend telemetry trend series and alert/incident statistics."""
    buf_lists = [list(history_buffer[item["drain"]["id"]]) for item in items if history_buffer.get(item["drain"]["id"])]
    min_len = max((len(b) for b in buf_lists), default=0)
    network_trends = []
    if min_len > 0:
        # Align from the tail across all populated drain buffers
        tail_count = min(24, min_len)
        for idx in range(tail_count):
            levels, flows, rains, blockages, risks = [], [], [], [], []
            ts = None
            for b in buf_lists:
                pos = len(b) - tail_count + idx
                if 0 <= pos < len(b):
                    pt = b[pos]
                    ts = ts or pt.get("timestamp")
                    levels.append(float(pt.get("water_level_cm", 22.0)))
                    flows.append(float(pt.get("flow_rate_lps", 20.0)))
                    rains.append(float(pt.get("rainfall_mm_hr", 0.0)))
                    blockages.append(float(pt.get("blockage_score", 0.0)))
                    risks.append(float(pt.get("flood_risk_score", 10.0)))
            if levels:
                network_trends.append(
                    {
                        "timestamp": ts or _iso_utc(datetime.now(timezone.utc)),
                        "avg_water_level_cm": round(sum(levels) / len(levels), 1),
                        "avg_flow_rate_lps": round(sum(flows) / len(flows), 1),
                        "avg_rainfall_mm_hr": round(sum(rains) / len(rains), 1),
                        "avg_blockage_score": round(sum(blockages) / len(blockages), 1),
                        "avg_risk_score": round(sum(risks) / len(risks), 1),
                        "peak_risk_score": round(max(risks), 1),
                    }
                )

    total_alerts = len(all_alerts)
    active_alerts = [a for a in all_alerts if not a["resolved"]]
    resolved_alerts = [a for a in all_alerts if a["resolved"]]
    ack_alerts = [a for a in all_alerts if a["acknowledged"]]
    crit_active = [a for a in active_alerts if a["severity"] == "CRITICAL"]
    warn_active = [a for a in active_alerts if a["severity"] == "WARNING"]
    watch_active = [a for a in active_alerts if a["severity"] == "WATCH"]

    resp_times = [float(a["dispatch_response_time_sec"]) for a in all_alerts if a.get("dispatch_response_time_sec") is not None]
    etas = [float(a["estimated_arrival_min"]) for a in all_alerts if a.get("estimated_arrival_min") is not None]
    within_sla = sum(1 for a in all_alerts if a.get("sla_status") == "WITHIN_SLA")

    zone_counts: dict[str, int] = defaultdict(int)
    for a in all_alerts:
        zone_counts[a.get("zone") or "Bengaluru"] += 1
    alerts_by_zone = [
        {"zone": z, "count": c}
        for z, c in sorted(zone_counts.items(), key=lambda kv: kv[1], reverse=True)[:8]
    ]

    open_tickets = [inc for inc in incidents if inc.get("status") != "RESOLVED_VERIFIED"]
    solved_tickets = [inc for inc in incidents if inc.get("status") == "RESOLVED_VERIFIED"]

    return {
        "network_trends": network_trends,
        "incident_stats": {
            "total_alerts": total_alerts,
            "active_alerts": len(active_alerts),
            "resolved_alerts": len(resolved_alerts),
            "acknowledged_alerts": len(ack_alerts),
            "critical_active": len(crit_active),
            "warning_active": len(warn_active),
            "watch_active": len(watch_active),
            "avg_dispatch_sec": round(sum(resp_times) / max(1, len(resp_times)), 2) if resp_times else 0.3,
            "avg_eta_min": round(sum(etas) / max(1, len(etas)), 1) if etas else 8.5,
            "within_sla_pct": round((within_sla / max(1, total_alerts)) * 100.0, 1) if total_alerts else 100.0,
            "citizen_tickets_total": len(incidents),
            "citizen_tickets_open": len(open_tickets),
            "citizen_tickets_resolved": len(solved_tickets),
            "alerts_by_severity": [
                {"name": "Critical", "count": sum(1 for a in all_alerts if a["severity"] == "CRITICAL"), "color": "#ef4444"},
                {"name": "Warning", "count": sum(1 for a in all_alerts if a["severity"] == "WARNING"), "color": "#eab308"},
                {"name": "Watch", "count": sum(1 for a in all_alerts if a["severity"] == "WATCH"), "color": "#38bdf8"},
            ],
            "alerts_by_zone": alerts_by_zone,
        },
    }


def apply_domino_fix(db, root_code: str, action: str = "CONTAIN_AND_CLEAR", actor: str = "BBMP Control") -> dict:
    """Contain & resolve an upstream overflow domino cascade across its downstream chain."""
    drain = db.scalar(select(Drain).where(Drain.code == root_code))
    if not drain:
        return {"ok": False, "error": f"Drain {root_code} not found"}

    drains = db.scalars(select(Drain)).all()
    drain_map = {d.code: d for d in drains}
    chain_codes = [drain.code]
    cur = drain.downstream_code
    while cur and cur in drain_map and cur not in chain_codes and len(chain_codes) < 6:
        chain_codes.append(cur)
        cur = drain_map[cur].downstream_code

    for code in chain_codes:
        dispatch_mitigation(code, mode="DIVERSION")
    if action == "CONTAIN_AND_CLEAR":
        dispatch_mitigation(drain.code, mode="CREW")

    now = datetime.now(timezone.utc)
    open_alerts = db.scalars(
        select(Alert).where(Alert.drain_id == drain.id, Alert.resolved == False)
    ).all()
    for al in open_alerts:
        al.acknowledged = True
        al.authority_decision = "CREW_DISPATCHED" if action == "CONTAIN_AND_CLEAR" else "DIVERSION_ACTIVE"
        al.status = "CREW_DISPATCHED" if action == "CONTAIN_AND_CLEAR" else "DIVERSION_ACTIVE"
        al.decided_at = now
        al.authority_note = f"Domino root containment across {' -> '.join(chain_codes)}"

    db.add(
        AuthorityLog(
            officer=actor,
            drain_code=drain.code,
            zone=drain.zone,
            action="DOMINO_CASCADE_CONTAINED",
            note=(
                f"Contained domino overflow at {drain.zone} ({drain.code}): opened relief gates along "
                f"{' -> '.join(chain_codes)} & dispatched hydro-jet crew."
            ),
        )
    )
    add_thought(
        "ACT",
        drain.code,
        drain.zone,
        f"Domino Cascade Contained · {' -> '.join(chain_codes[:3])}",
        f"Executed upstream root fix at {drain.code} and relief bypass across {len(chain_codes)} chained drains.",
        "MITIGATING",
    )
    return {"ok": True, "root_code": drain.code, "chain_codes": chain_codes}


def apply_traffic_reroute(db, drain_code: str, mode: str = "FIX_CORRIDOR", note: str = "", actor: str = "BBMP & BTP Control") -> dict:
    """Activate/clear BTP traffic detour & optionally execute linked drainage flood fix."""
    drain = db.scalar(select(Drain).where(Drain.code == drain_code))
    if not drain:
        return {"ok": False, "error": f"Drain {drain_code} not found"}
    info = TRAFFIC_CORRIDOR_MAP.get(drain.code, {
        "road_name": f"{drain.zone} Corridor",
        "detour_route": f"Divert traffic away from {drain.zone} primary junction onto parallel arterial road.",
    })

    now = datetime.now(timezone.utc)
    if mode == "CLEAR_DIVERSION":
        sim_control["traffic_diversions"].discard(drain.code)
        log_action = "TRAFFIC_DIVERSION_CLEARED"
        log_note = note or f"Restored normal traffic on {info['road_name']}."
    else:
        sim_control["traffic_diversions"].add(drain.code)
        if mode == "FIX_CORRIDOR":
            dispatch_mitigation(drain.code, mode="DIVERSION")
            dispatch_mitigation(drain.code, mode="CREW")
            open_alerts = db.scalars(
                select(Alert).where(Alert.drain_id == drain.id, Alert.resolved == False)
            ).all()
            for al in open_alerts:
                al.acknowledged = True
                al.status = "CREW_DISPATCHED"
                al.authority_decision = "DIVERSION_ACTIVE"
                al.decided_at = now
            log_action = "TRAFFIC_AND_DRAIN_FIX"
            log_note = note or f"BTP detour active ({info['detour_route']}) + SWD pumping/jetting crew clearing {drain.code}."
            add_thought(
                "ACT",
                drain.code,
                drain.zone,
                f"Traffic Reroute + Drain Fix · {info['road_name']}",
                f"Activated BTP detour and launched SWD flood clearance for {drain.code}.",
                "MITIGATING",
            )
        else:
            log_action = "TRAFFIC_DIVERSION_ACTIVE"
            log_note = note or f"Activated BTP detour on {info['road_name']}: {info['detour_route']}"

    db.add(
        AuthorityLog(
            officer=actor,
            drain_code=drain.code,
            zone=drain.zone,
            action=log_action,
            note=log_note,
        )
    )
    return {
        "ok": True,
        "drain_code": drain.code,
        "road_name": info["road_name"],
        "detour_route": info["detour_route"],
        "mode": mode,
    }


def build_network_snapshot(db):
    global latest_snapshot
    drains = db.scalars(select(Drain).order_by(Drain.code)).all()
    items = []
    highest_severity = "NORMAL"
    max_risk_tier_10 = 10
    severity_rank = {"NORMAL": 0, "WATCH": 1, "WARNING": 2, "CRITICAL": 3}

    drain_by_id = {}
    node_by_code = {}
    live_weather = get_bengaluru_weather()
    rain_3h = float(live_weather.get("next_3h_max_rain_mm_hr", 0.0) or 0.0)

    for drain in drains:
        drain_by_id[drain.id] = drain
        reading = db.scalar(
            select(Reading).where(Reading.drain_id == drain.id).order_by(Reading.timestamp.desc()).limit(1)
        )
        assessment = db.scalar(
            select(Assessment).where(Assessment.drain_id == drain.id).order_by(Assessment.timestamp.desc()).limit(1)
        )
        if reading and drain.id not in latest_assess_extras:
            computed = assess_ml(reading, None, drain, rain_forecast_3h_mm_hr=rain_3h)
            latest_assess_extras[drain.id] = {
                "forecast_horizons": computed["forecast_horizons"],
                "xai_drivers": computed["xai_drivers"],
                "signature": computed["signature"],
                "flow_risk_index": computed["flow_risk_index"],
                "flow_risk_grade": computed["flow_risk_grade"],
                "flow_utilization_pct": computed["flow_utilization_pct"],
                "flow_efficiency_pct": computed["flow_efficiency_pct"],
                "flow_regime": computed["flow_regime"],
                "potential_blockage_score": computed["potential_blockage_score"],
                "blockage_state": computed["blockage_state"],
                "potential_blockage_reasons": computed["potential_blockage_reasons"],
                "engineer_solution": computed["engineer_solution"],
            }
        extras = latest_assess_extras.get(drain.id, {})
        tier10 = assessment.risk_tier_10 if assessment else 10
        max_risk_tier_10 = max(max_risk_tier_10, tier10)
        if assessment and severity_rank.get(assessment.severity, 0) > severity_rank.get(highest_severity, 0):
            highest_severity = assessment.severity
        rain_val = reading.rainfall_mm_hr if reading else 0.0
        bbmp_nearest = find_nearest_bbmp(drain.latitude, drain.longitude, tier10, rainfall_mm_hr=rain_val)

        drain_dict = {
            "id": drain.id,
            "code": drain.code,
            "name": drain.name,
            "zone": drain.zone,
            "region": drain.region,
            "latitude": drain.latitude,
            "longitude": drain.longitude,
            "depth_cm": drain.depth_cm,
            "width_cm": drain.width_cm,
            "capacity_lps": drain.capacity_lps,
            "elevation_m": drain.elevation_m,
            "downstream_code": drain.downstream_code,
        }
        item = {
            "drain": drain_dict,
            "reading": {
                "id": reading.id,
                "drain_id": reading.drain_id,
                "timestamp": _iso_utc(reading.timestamp),
                "water_level_cm": reading.water_level_cm,
                "flow_rate_lps": reading.flow_rate_lps,
                "water_speed_mps": reading.water_speed_mps,
                "rainfall_mm_hr": reading.rainfall_mm_hr,
                "sensor_online": reading.sensor_online,
            }
            if reading
            else None,
            "assessment": {
                "blockage_score": assessment.blockage_score,
                "flood_risk_score": assessment.flood_risk_score,
                "risk_tier_10": tier10,
                "severity": assessment.severity,
                "time_to_overflow_min": assessment.time_to_overflow_min,
                "recommended_action": assessment.recommended_action,
                "explanation": assessment.explanation,
                "signature": extras.get("signature", "CLEAN_FLOW"),
                "forecast_horizons": extras.get("forecast_horizons", {}),
                "xai_drivers": extras.get("xai_drivers", []),
                "flow_risk_index": extras.get("flow_risk_index", round(float(assessment.flood_risk_score), 1)),
                "flow_risk_grade": extras.get("flow_risk_grade", "LOW"),
                "flow_utilization_pct": extras.get("flow_utilization_pct", 35.0),
                "flow_efficiency_pct": extras.get("flow_efficiency_pct", 100.0),
                "flow_regime": extras.get("flow_regime", "OPTIMAL_FLOW"),
                "potential_blockage_score": extras.get("potential_blockage_score", round(float(assessment.blockage_score), 1)),
                "blockage_state": extras.get("blockage_state", "BLOCKED_NOW" if assessment.blockage_score >= 50 else "LOW_POTENTIAL"),
                "potential_blockage_reasons": extras.get("potential_blockage_reasons", []),
                "engineer_solution": extras.get("engineer_solution"),
            }
            if assessment
            else None,
            "bbmp_nearest": bbmp_nearest,
            "handoff": build_handoff_links(
                bbmp_nearest,
                drain_dict,
                tier10,
                assessment.explanation if assessment else "Monitoring flow",
                engineer_solution=extras.get("engineer_solution"),
            ),
            "flow_status": _derive_flow_status(drain.code, reading, assessment),
        }
        items.append(item)
        node_by_code[drain.code] = item

    # Compute Flow-Based Risk Index Ranking (#1 = highest flow risk)
    ranked_nodes = sorted(
        items,
        key=lambda n: (
            (n.get("assessment") or {}).get("flow_risk_index", 0.0),
            (n.get("assessment") or {}).get("flood_risk_score", 0.0),
            (n.get("assessment") or {}).get("flow_utilization_pct", 0.0),
        ),
        reverse=True,
    )
    risk_ranking = []
    for rank_idx, node in enumerate(ranked_nodes, start=1):
        d = node["drain"]
        r = node.get("reading") or {}
        a = node.get("assessment")
        if a is not None:
            a["flow_risk_rank"] = rank_idx
        risk_ranking.append(
            {
                "rank": rank_idx,
                "drain_id": d["id"],
                "code": d["code"],
                "zone": d["zone"],
                "region": d["region"],
                "flow_risk_index": a.get("flow_risk_index", 10.0) if a else 10.0,
                "flow_risk_grade": a.get("flow_risk_grade", "LOW") if a else "LOW",
                "flow_regime": a.get("flow_regime", "OPTIMAL_FLOW") if a else "OPTIMAL_FLOW",
                "flow_rate_lps": r.get("flow_rate_lps", 0.0),
                "capacity_lps": d.get("capacity_lps", 40.0),
                "flow_utilization_pct": a.get("flow_utilization_pct", 0.0) if a else 0.0,
                "flow_efficiency_pct": a.get("flow_efficiency_pct", 100.0) if a else 100.0,
                "water_speed_mps": r.get("water_speed_mps", 0.0),
                "flood_risk_score": a.get("flood_risk_score", 10.0) if a else 10.0,
                "risk_tier_10": a.get("risk_tier_10", 10) if a else 10,
                "blockage_state": a.get("blockage_state", "LOW_POTENTIAL") if a else "LOW_POTENTIAL",
                "potential_blockage_score": a.get("potential_blockage_score", 0.0) if a else 0.0,
            }
        )

    fri_values = [row["flow_risk_index"] for row in risk_ranking]
    flow_risk_summary = {
        "avg_flow_risk_index": round(sum(fri_values) / max(1, len(fri_values)), 1),
        "max_flow_risk_index": max(fri_values) if fri_values else 10.0,
        "top_drain_code": risk_ranking[0]["code"] if risk_ranking else None,
        "top_zone": risk_ranking[0]["zone"] if risk_ranking else None,
        "critical_count": sum(1 for row in risk_ranking if row["flow_risk_grade"] == "CRITICAL"),
        "high_count": sum(1 for row in risk_ranking if row["flow_risk_grade"] == "HIGH"),
        "choked_count": sum(1 for row in risk_ranking if row["flow_regime"] == "CHOKED_BACKFLOW"),
        "surcharged_count": sum(1 for row in risk_ranking if row["flow_regime"] == "SURCHARGE_PEAK"),
    }

    # Build Existing + Potential Blockage Outlook
    existing_blocked = []
    potential_blockages = []
    for node in items:
        d = node["drain"]
        r = node.get("reading") or {}
        a = node.get("assessment") or {}
        b_state = a.get("blockage_state", "LOW_POTENTIAL")
        entry = {
            "drain_id": d["id"],
            "code": d["code"],
            "zone": d["zone"],
            "region": d["region"],
            "blockage_state": b_state,
            "blockage_score": a.get("blockage_score", 0.0),
            "potential_blockage_score": a.get("potential_blockage_score", 0.0),
            "flow_risk_index": a.get("flow_risk_index", 10.0),
            "water_speed_mps": r.get("water_speed_mps", 0.0),
            "flow_rate_lps": r.get("flow_rate_lps", 0.0),
            "reasons": a.get("potential_blockage_reasons", []),
            "bbmp_office": (node.get("bbmp_nearest") or {}).get("office_name"),
        }
        if b_state == "BLOCKED_NOW":
            existing_blocked.append(entry)
        elif b_state in ("HIGH_POTENTIAL", "MODERATE_POTENTIAL"):
            potential_blockages.append(entry)
    existing_blocked.sort(key=lambda x: x["blockage_score"], reverse=True)
    potential_blockages.sort(key=lambda x: x["potential_blockage_score"], reverse=True)
    blockage_outlook = {
        "existing_blocked": existing_blocked,
        "potential_blockages": potential_blockages,
        "existing_count": len(existing_blocked),
        "potential_count": len(potential_blockages),
    }

    # Build Train-Style Valley Line Topology for live corridor schematics
    valley_lines = []
    for line in VALLEY_TRAIN_LINES:
        stations = []
        for code in line["stations"]:
            node = node_by_code.get(code)
            if not node:
                continue
            d = node["drain"]
            r = node.get("reading") or {}
            a = node.get("assessment") or {}
            bbmp = node.get("bbmp_nearest") or {}
            fri = a.get("flow_risk_index", 10.0)
            b_state = a.get("blockage_state", "LOW_POTENTIAL")
            if a.get("flood_risk_score", 0) > 75 or b_state == "BLOCKED_NOW":
                signal = "RED"
            elif a.get("flood_risk_score", 0) > 40 or b_state in ("HIGH_POTENTIAL", "MODERATE_POTENTIAL") or fri >= 45:
                signal = "AMBER"
            else:
                signal = "GREEN"

            if d["code"] in sim_control["mitigated_drains"]:
                ai_reg = "CREW_EN_ROUTE"
            elif d["code"] in sim_control["diversion_drains"]:
                ai_reg = "DIVERSION_OPEN"
            elif d["code"] in pre_notified_state:
                ai_reg = "PRE_NOTIFIED"
            else:
                ai_reg = "CLEAR"

            stations.append(
                {
                    "code": d["code"],
                    "zone": d["zone"],
                    "downstream_code": d.get("downstream_code"),
                    "flow_risk_index": fri,
                    "flow_risk_rank": a.get("flow_risk_rank"),
                    "flow_risk_grade": a.get("flow_risk_grade", "LOW"),
                    "flow_regime": a.get("flow_regime", "OPTIMAL_FLOW"),
                    "water_speed_mps": r.get("water_speed_mps", 1.2),
                    "flow_rate_lps": r.get("flow_rate_lps", 0.0),
                    "capacity_lps": d.get("capacity_lps", 40.0),
                    "flow_utilization_pct": a.get("flow_utilization_pct", 35.0),
                    "blockage_state": b_state,
                    "potential_blockage_score": a.get("potential_blockage_score", 0.0),
                    "signal": signal,
                    "ai_regulation": ai_reg,
                    "bbmp_office": bbmp.get("office_name"),
                    "eta_min": bbmp.get("estimated_arrival_min"),
                }
            )
        valley_lines.append(
            {
                "id": line["id"],
                "name": line["name"],
                "color": line["color"],
                "stations": stations,
            }
        )

    # Build authentic multi-waypoint Raja Kaluve valley geometries with dynamic 3-line risk state
    rajakaluve_lines = []
    for item in items:
        d = item["drain"]
        ds_code = d.get("downstream_code")
        if ds_code and ds_code in node_by_code:
            target = node_by_code[ds_code]
            td = target["drain"]
            geom = get_rajakaluve_waypoints(
                d["code"],
                td["code"],
                [[d["latitude"], d["longitude"]], [td["latitude"], td["longitude"]]],
            )
            risk_val = max(
                item["assessment"]["flood_risk_score"] if item["assessment"] else 10.0,
                target["assessment"]["flood_risk_score"] if target["assessment"] else 10.0,
            )
            fh_a = (item["assessment"] or {}).get("forecast_horizons", {})
            fh_b = (target["assessment"] or {}).get("forecast_horizons", {})
            r15 = max(fh_a.get("t15", {}).get("risk_pct", risk_val), fh_b.get("t15", {}).get("risk_pct", risk_val))
            r30 = max(fh_a.get("t30", {}).get("risk_pct", risk_val), fh_b.get("t30", {}).get("risk_pct", risk_val))
            r60 = max(fh_a.get("t60", {}).get("risk_pct", risk_val), fh_b.get("t60", {}).get("risk_pct", risk_val))
            band = "RED" if risk_val > 75.0 else "YELLOW" if risk_val > 40.0 else "GREEN"
    rajakaluve_lines.append(
                {
                    "id": f"{d['code']}->{td['code']}",
                    "from_zone": d["zone"],
                    "to_zone": td["zone"],
                    "valley": geom["valley"],
                    "waypoints": geom["waypoints"],
                    "risk_pct": round(risk_val, 1),
                    "risk_t15_pct": round(r15, 1),
                    "risk_t30_pct": round(r30, 1),
                    "risk_t60_pct": round(r60, 1),
                    "speed_mps": item["reading"]["water_speed_mps"] if item["reading"] else 1.2,
                    "band": band,
                }
            )

    domino_cascades = build_domino_cascades(items, node_by_code)
    traffic_reroutes = build_traffic_reroutes(items, node_by_code, domino_cascades)

    all_alert_rows = db.scalars(
        select(Alert).order_by(Alert.created_at.desc()).limit(60)
    ).all()
    active_alerts = [a for a in all_alert_rows if not a.resolved]
    recent_logs = db.scalars(
        select(AuthorityLog).order_by(desc(AuthorityLog.created_at)).limit(35)
    ).all()
    incidents = db.scalars(
        select(CitizenIncident).order_by(desc(CitizenIncident.created_at)).limit(30)
    ).all()
    officers = db.scalars(select(Officer).order_by(Officer.id)).all()
    comms = db.scalars(
        select(OfficerMessage).order_by(desc(OfficerMessage.created_at)).limit(45)
    ).all()
    comms.reverse()
    dispatches = db.scalars(
        select(DispatchRecord).order_by(desc(DispatchRecord.created_at)).limit(20)
    ).all()

    public_alert_active = any(a.status == "PUBLIC_ALERT_ISSUED" for a in active_alerts)
    pending_decisions = sum(1 for a in active_alerts if a.status == "PENDING_AUTHORITY")
    system_mode = "PUBLIC_ALERT_ACTIVE" if public_alert_active else highest_severity

    now_utc = datetime.now(timezone.utc)

    def _serialize_alert(a: Alert) -> dict:
        d = drain_by_id.get(a.drain_id)
        node_info = node_by_code.get(d.code) if d else None
        drain_risk_tier = ((node_info or {}).get("assessment") or {}).get("risk_tier_10", max_risk_tier_10)
        drain_rain = ((node_info or {}).get("reading") or {}).get("rainfall_mm_hr", 0.0)
        bbmp_info = (
            find_nearest_bbmp(d.latitude, d.longitude, drain_risk_tier, rainfall_mm_hr=drain_rain)
            if d
            else None
        )
        created_dt = a.created_at
        if created_dt and created_dt.tzinfo is None:
            created_dt = created_dt.replace(tzinfo=timezone.utc)
        sent_dt = a.sent_to_bbmp_at
        if sent_dt and sent_dt.tzinfo is None:
            sent_dt = sent_dt.replace(tzinfo=timezone.utc)
        decided_dt = a.decided_at
        if decided_dt and decided_dt.tzinfo is None:
            decided_dt = decided_dt.replace(tzinfo=timezone.utc)

        elapsed_sec = round(max(0.0, (now_utc - created_dt).total_seconds()), 1) if created_dt else 0.0
        if a.dispatch_response_time_sec is not None:
            dispatch_resp_sec = round(float(a.dispatch_response_time_sec), 2)
        elif sent_dt and created_dt:
            dispatch_resp_sec = max(0.2, round((sent_dt - created_dt).total_seconds(), 2))
        elif decided_dt and created_dt:
            dispatch_resp_sec = max(0.2, round((decided_dt - created_dt).total_seconds(), 2))
        else:
            dispatch_resp_sec = elapsed_sec

        est_eta_min = (
            a.estimated_arrival_min
            if a.estimated_arrival_min is not None
            else (bbmp_info.get("estimated_arrival_min") if bbmp_info else None)
        )
        sla_metrics = (
            calculate_response_metrics(bbmp_info["distance_km"], a.severity, drain_rain)
            if bbmp_info
            else {"sla_target_min": 20.0, "sla_status": "WITHIN_SLA"}
        )

        node_eng_sol = ((node_info or {}).get("assessment") or {}).get("engineer_solution")
        handoff = (
            build_handoff_links(
                bbmp_info,
                {"code": d.code, "zone": d.zone, "latitude": d.latitude, "longitude": d.longitude},
                drain_risk_tier,
                a.message,
                engineer_solution=node_eng_sol,
            )
            if d and bbmp_info
            else None
        )
        drain_dispatches = [dr for dr in dispatches if d and dr.drain_code == d.code]
        auto_rec = next((dr for dr in drain_dispatches if dr.channel == "BBMP_AUTO"), None)
        wh_rec = next((dr for dr in drain_dispatches if dr.channel == "WEBHOOK"), None)
        tg_rec = next((dr for dr in drain_dispatches if dr.channel == "TELEGRAM"), None)
        conveyance_channels = [
            {
                "channel": "BBMP Auto-Router",
                "status": auto_rec.status if auto_rec else ("SENT" if a.sent_to_bbmp_at else "QUEUED"),
                "detail": f"Sent to {a.bbmp_office_name or (bbmp_info or {}).get('office_name', 'BBMP SWD')} in {dispatch_resp_sec}s",
            },
            {
                "channel": "WhatsApp Field Brief",
                "status": "READY_1_CLICK",
                "detail": f"To {bbmp_info.get('authority_to_reach', 'Ward AEE')} ({bbmp_info.get('whatsapp', '1533')})" if bbmp_info else "Handoff ready",
            },
            {
                "channel": "SMS Dispatch",
                "status": "READY_1_CLICK",
                "detail": f"Direct SMS to {a.bbmp_phone or (bbmp_info or {}).get('phone', '1533')}",
            },
            {
                "channel": "Webhook / Telegram",
                "status": (wh_rec.status if wh_rec else tg_rec.status) if (wh_rec or tg_rec) else (
                    "ACTIVE" if (dispatch_config.get("webhook_url") or dispatch_config.get("telegram_bot_token")) else "STANDBY"
                ),
                "detail": (wh_rec.detail if wh_rec else tg_rec.detail) if (wh_rec or tg_rec) else "Auto-fires when Webhook/Telegram configured",
            },
        ]
        return {
            "id": a.id,
            "drain_id": a.drain_id,
            "drain_code": d.code if d else None,
            "zone": d.zone if d else "Bengaluru",
            "risk_pct": drain_risk_tier,
            "severity": a.severity,
            "message": a.message,
            "recommended_action": a.recommended_action,
            "status": a.status,
            "authority_decision": a.authority_decision,
            "authority_note": a.authority_note,
            "decided_at": _iso_utc(a.decided_at),
            "created_at": _iso_utc(a.created_at),
            "sent_to_bbmp_at": _iso_utc(a.sent_to_bbmp_at),
            "bbmp_office_id": a.bbmp_office_id or (bbmp_info.get("id") if bbmp_info else None),
            "bbmp_office_name": a.bbmp_office_name or (bbmp_info.get("office_name") if bbmp_info else None),
            "bbmp_phone": a.bbmp_phone or (bbmp_info.get("phone") if bbmp_info else None),
            "bbmp_distance_km": a.bbmp_distance_km if a.bbmp_distance_km is not None else (bbmp_info.get("distance_km") if bbmp_info else None),
            "dispatch_response_time_sec": dispatch_resp_sec,
            "estimated_arrival_min": est_eta_min,
            "elapsed_sec": elapsed_sec,
            "sla_target_min": sla_metrics["sla_target_min"],
            "sla_status": sla_metrics["sla_status"],
            "engineer_solution": node_eng_sol,
            "conveyance_channels": conveyance_channels,
            "acknowledged": a.acknowledged,
            "resolved": a.resolved,
            "bbmp_nearest": bbmp_info,
            "handoff": handoff,
        }

    all_alerts_serialized = [_serialize_alert(a) for a in all_alert_rows]
    alert_list = [al for al in all_alerts_serialized if not al["resolved"]]

    sev_priority = {"CRITICAL": 3, "WARNING": 2, "WATCH": 1, "NORMAL": 0}
    alert_list.sort(
        key=lambda x: (sev_priority.get(x["severity"], 0), x.get("risk_pct", 0), x.get("id", 0)),
        reverse=True,
    )

    incident_list = [
        {
            "id": inc.id,
            "ticket_code": inc.ticket_code,
            "drain_code": inc.drain_code,
            "location_name": inc.location_name,
            "latitude": inc.latitude,
            "longitude": inc.longitude,
            "reporter_name": inc.reporter_name,
            "description": inc.description,
            "before_photo_url": inc.before_photo_url,
            "before_ai_label": inc.before_ai_label,
            "before_ai_confidence": inc.before_ai_confidence,
            "tagged_bbmp_office": inc.tagged_bbmp_office,
            "tagged_authority_role": inc.tagged_authority_role,
            "bbmp_phone": inc.bbmp_phone,
            "bbmp_whatsapp": inc.bbmp_whatsapp,
            "distance_km": inc.distance_km,
            "risk_pct": inc.risk_pct,
            "status": inc.status,
            "engineer_name": inc.engineer_name,
            "arrived_at": _iso_utc(inc.arrived_at),
            "after_photo_url": inc.after_photo_url,
            "after_ai_label": inc.after_ai_label,
            "after_ai_confidence": inc.after_ai_confidence,
            "cleanup_verified": inc.cleanup_verified,
            "created_at": _iso_utc(inc.created_at),
            "solved_at": _iso_utc(inc.solved_at),
        }
        for inc in incidents
    ]

    analytics_payload = build_analytics_summary(items, all_alerts_serialized, incident_list)

    snap = {
        "type": "tick",
        "system_mode": system_mode,
        "max_risk_tier_10": max_risk_tier_10,
        "public_alert_active": public_alert_active,
        "pending_decisions": pending_decisions,
        "nodes": items,
        "risk_ranking": risk_ranking,
        "flow_risk_summary": flow_risk_summary,
        "blockage_outlook": blockage_outlook,
        "domino_cascades": domino_cascades,
        "traffic_reroutes": traffic_reroutes,
        "valley_lines": valley_lines,
        "rajakaluve_lines": rajakaluve_lines,
        "weather": get_bengaluru_weather(),
        "histories": {str(d_id): list(buf) for d_id, buf in history_buffer.items()},
        "analytics": analytics_payload,
        "alerts": alert_list,
        "alert_history": all_alerts_serialized,
        "incidents": incident_list,
        "bbmp_offices": BBMP_OFFICES,
        "risk_matrix": RISK_MATRIX_LEVELS,
        "ml_metrics": ml_model.metrics,
        "officers": [
            {
                "badge_id": o.badge_id,
                "name": o.name,
                "role": o.role,
                "zone": o.zone,
                "permissions": o.permissions.split(","),
                "is_online": o.is_online,
                "last_active": _iso_utc(o.last_active),
            }
            for o in officers
        ],
        "comms": [
            {
                "id": m.id,
                "created_at": _iso_utc(m.created_at),
                "sender_badge": m.sender_badge,
                "sender_name": m.sender_name,
                "sender_role": m.sender_role,
                "sender_zone": m.sender_zone,
                "channel": m.channel,
                "priority": m.priority,
                "tagged_drain": m.tagged_drain,
                "body": m.body,
            }
            for m in comms
        ],
        "dispatches": [
            {
                "id": d.id,
                "created_at": _iso_utc(d.created_at),
                "channel": d.channel,
                "drain_code": d.drain_code,
                "target_office": d.target_office,
                "status": d.status,
                "detail": d.detail,
                "handoff_url": d.handoff_url,
            }
            for d in dispatches
        ],
        "dispatch_config": {
            "webhook_configured": bool(dispatch_config.get("webhook_url")),
            "telegram_configured": bool(dispatch_config.get("telegram_bot_token") and dispatch_config.get("telegram_chat_id")),
        },
        "logs": [
            {
                "id": log.id,
                "created_at": _iso_utc(log.created_at),
                "officer": log.officer,
                "drain_code": log.drain_code,
                "zone": log.zone,
                "action": log.action,
                "note": log.note,
            }
            for log in recent_logs
        ],
        "agent": get_agent_snapshot(),
        "simulation": get_sim_state(),
    }
    latest_snapshot = snap
    return snap


def _prune_old_rows(db):
    max_reading_id = db.scalar(select(Reading.id).order_by(desc(Reading.id)).limit(1))
    if max_reading_id and max_reading_id > 900:
        db.execute(delete(Reading).where(Reading.id < max_reading_id - 720))
    max_assess_id = db.scalar(select(Assessment.id).order_by(desc(Assessment.id)).limit(1))
    if max_assess_id and max_assess_id > 900:
        db.execute(delete(Assessment).where(Assessment.id < max_assess_id - 720))


def step_simulation_once():
    """Advance directed-graph Raja Kaluve hydraulic cascade simulation and run ML inference."""
    tick = sim_control["tick"]
    rain = _base_rainfall(tick)

    finished_fixes = []
    for code in list(sim_control["mitigated_drains"].keys()):
        rem = sim_control["mitigated_drains"][code] - 1
        if rem <= 0:
            sim_control["mitigated_drains"].pop(code, None)
            sim_control["blocked_drains"].pop(code, None)
            finished_fixes.append(code)
        else:
            sim_control["mitigated_drains"][code] = rem
            if code in sim_control["blocked_drains"]:
                sim_control["blocked_drains"][code] = max(0.0, sim_control["blocked_drains"][code] - 0.34)

    rain_3h = float(get_bengaluru_weather().get("next_3h_max_rain_mm_hr", 0.0) or 0.0)
    with SessionLocal() as db:
        drains = db.scalars(select(Drain).order_by(Drain.code)).all()
        # Compute upstream -> downstream cascade contribution (DAG flow propagation)
        downstream_inflow_mod: dict[str, float] = defaultdict(float)
        upstream_pressure_map: dict[str, float] = defaultdict(float)
        for d in drains:
            if not d.downstream_code:
                continue
            prev_state = state.get(d.id, {"level": 24.0})
            up_block = sim_control["blocked_drains"].get(d.code, 0.0)
            if up_block > 0.25:
                upstream_pressure_map[d.downstream_code] = max(upstream_pressure_map[d.downstream_code], float(up_block))
            if up_block > 0.4:
                # Blocked upstream chokes normal outflow, or spills over if >82% full
                if prev_state["level"] / d.depth_cm > 0.82:
                    downstream_inflow_mod[d.downstream_code] += 1.4
                else:
                    downstream_inflow_mod[d.downstream_code] -= 0.7 * up_block

        for idx, drain in enumerate(drains):
            if drain.code in finished_fixes:
                open_alerts = db.scalars(
                    select(Alert).where(Alert.drain_id == drain.id, Alert.resolved == False)
                ).all()
                for al in open_alerts:
                    if al.status in ("CREW_DISPATCHED", "FIX_IT", "PUBLIC_ALERT_ISSUED", "PENDING_AUTHORITY", "BBMP_NOTIFIED"):
                        al.status = "RESOLVED"
                        al.resolved = True
                db.add(
                    AuthorityLog(
                        officer="SmartDrain AI Agent",
                        drain_code=drain.code,
                        zone=drain.zone,
                        action="AI_AUTONOMOUS_SOLVED",
                        note=f"Autonomous diversion & hydro-jetting cleared {drain.zone} ({drain.code}); normal flow restored.",
                    )
                )
                add_thought(
                    "SOLVED",
                    drain.code,
                    drain.zone,
                    f"Autonomous Recovery Complete · {drain.zone}",
                    f"Relief diversion & desilting crew cleared {drain.code}. Water speed recovered; status Green.",
                    "RESOLVED",
                )
                regulation_stats["recoveries"] += 1
                pre_notified_state.pop(drain.code, None)
                add_proactive_briefing(
                    "RECOVERY_VERIFIED",
                    drain.code,
                    drain.zone,
                    f"Corridor Recovered · {drain.zone} ({drain.code})",
                    f"AI autonomous diversion & BBMP desilting restored normal flow at {drain.zone} ({drain.code}). Status back to GREEN.",
                )
                sim_control["diversion_drains"].discard(drain.code)
                sim_control["traffic_diversions"].discard(drain.code)
                if not sim_control["blocked_drains"] and not sim_control["deployed"]:
                    sim_control["rainfall_override_mm_hr"] = None

            old = state.get(
                drain.id,
                {"level": 24.0 + (idx % 4) * 3.0, "flow": drain.capacity_lps * 0.42, "speed": 1.42},
            )
            block_sev = sim_control["blocked_drains"].get(drain.code, 0.0)
            diverted = drain.code in sim_control["diversion_drains"]
            flushing = drain.code in sim_control["mitigated_drains"]
            cascade_mod = downstream_inflow_mod.get(drain.code, 0.0)

            inflow_pressure = max(0.0, (rain / 14.0) * (0.85 + (idx % 3) * 0.1) + cascade_mod)
            if block_sev > 0:
                target_speed = max(0.12, 1.45 * (1.0 - 0.88 * block_sev)) + random.uniform(-0.04, 0.04)
                speed = max(0.10, old["speed"] * 0.55 + target_speed * 0.45)
                target_flow = max(1.5, drain.capacity_lps * (1.0 - 0.82 * block_sev))
                flow = max(1.2, old["flow"] * 0.58 + target_flow * 0.42 + random.uniform(-0.6, 0.6))
                level_delta = inflow_pressure + (4.5 * block_sev) - (3.2 if diverted else 0.0)
            else:
                slope_factor = max(0.9, (drain.elevation_m - 876.0) / 24.0)
                load_ratio = min(1.0, (old["level"] / drain.depth_cm) + (rain / 90.0))
                target_speed = min(2.95, (1.18 + 1.12 * load_ratio) * (0.86 + 0.14 * slope_factor))
                if flushing:
                    target_speed = min(3.2, target_speed * 1.32)
                speed = max(0.45, old["speed"] * 0.55 + target_speed * 0.45 + random.uniform(-0.07, 0.07))
                target_flow = min(drain.capacity_lps * 1.15, drain.capacity_lps * (0.34 + 0.7 * load_ratio))
                flow = max(4.0, old["flow"] * 0.55 + target_flow * 0.45 + random.uniform(-1.0, 1.0))
                drainage_pull = 2.8 + (2.4 if diverted else 0.0) + (3.8 if flushing else 0.0)
                level_delta = inflow_pressure - drainage_pull

            new_level = min(
                drain.depth_cm * 0.98,
                max(10.0, old["level"] + level_delta + random.uniform(-0.7, 0.7)),
            )
            state[drain.id] = {"level": new_level, "flow": flow, "speed": speed}

            previous = db.scalar(
                select(Reading).where(Reading.drain_id == drain.id).order_by(Reading.timestamp.desc()).limit(1)
            )
            reading = Reading(
                drain_id=drain.id,
                water_level_cm=round(new_level, 1),
                flow_rate_lps=round(flow, 1),
                water_speed_mps=round(speed, 2),
                rainfall_mm_hr=round(rain, 1),
            )
            db.add(reading)
            db.flush()

            res = assess_ml(
                reading,
                previous,
                drain,
                rain_forecast_3h_mm_hr=rain_3h,
                upstream_pressure=upstream_pressure_map.get(drain.code, 0.0),
            )
            history_buffer[drain.id].append(
                {
                    "timestamp": _iso_utc(reading.timestamp),
                    "water_level_cm": reading.water_level_cm,
                    "flow_rate_lps": reading.flow_rate_lps,
                    "water_speed_mps": reading.water_speed_mps,
                    "rainfall_mm_hr": reading.rainfall_mm_hr,
                    "blockage_score": round(float(res["blockage_score"]), 1),
                    "flood_risk_score": round(float(res["flood_risk_score"]), 1),
                    "flow_risk_index": round(float(res["flow_risk_index"]), 1),
                }
            )
            latest_assess_extras[drain.id] = {
                "forecast_horizons": res["forecast_horizons"],
                "xai_drivers": res["xai_drivers"],
                "signature": res["signature"],
                "flow_risk_index": res["flow_risk_index"],
                "flow_risk_grade": res["flow_risk_grade"],
                "flow_utilization_pct": res["flow_utilization_pct"],
                "flow_efficiency_pct": res["flow_efficiency_pct"],
                "flow_regime": res["flow_regime"],
                "potential_blockage_score": res["potential_blockage_score"],
                "blockage_state": res["blockage_state"],
                "potential_blockage_reasons": res["potential_blockage_reasons"],
                "engineer_solution": res["engineer_solution"],
            }
            db.add(
                Assessment(
                    drain_id=drain.id,
                    blockage_score=res["blockage_score"],
                    flood_risk_score=res["flood_risk_score"],
                    risk_tier_10=res["risk_tier_10"],
                    severity=res["severity"],
                    time_to_overflow_min=res["time_to_overflow_min"],
                    recommended_action=res["recommended_action"],
                    explanation=res["explanation"],
                )
            )

            t30_risk = res["forecast_horizons"]["t30"]["risk_pct"]
            needs_action = res["flood_risk_score"] > 40.0 or t30_risk >= 62.0
            pre_warning_needed = (
                not needs_action
                and (
                    res["blockage_state"] in ("HIGH_POTENTIAL", "MODERATE_POTENTIAL")
                    or res["flow_risk_index"] >= 35.0
                    or res["flow_utilization_pct"] >= 72.0
                    or t30_risk >= 45.0
                )
            )

            if not needs_action and not pre_warning_needed:
                pre_notified_state.pop(drain.code, None)

            # Proactive Pre-Notification BEFORE blockage or overflow occurs
            if pre_warning_needed and autonomous_state["enabled"] and drain.code not in sim_control["mitigated_drains"]:
                sig_key = f"{res['blockage_state']}-{res['flow_regime']}"
                if pre_notified_state.get(drain.code) != sig_key:
                    pre_notified_state[drain.code] = sig_key
                    nearest = find_nearest_bbmp(
                        drain.latitude,
                        drain.longitude,
                        max(30, res["risk_tier_10"]),
                        rainfall_mm_hr=reading.rainfall_mm_hr,
                    )
                    reason_txt = (res.get("potential_blockage_reasons") or [res["explanation"]])[0]
                    pre_msg = (
                        f"PRE-BLOCKAGE EARLY WARNING · {drain.code} ({drain.zone}) · "
                        f"FRI {res['flow_risk_index']}/100 · Potential {res['potential_blockage_score']}%: "
                        f"{reason_txt} -> Pre-notified {nearest['office_name']} (ETA ~{nearest['estimated_arrival_min']}m)"
                    )
                    active_pre = db.scalar(
                        select(Alert)
                        .where(Alert.drain_id == drain.id, Alert.resolved == False)
                        .order_by(Alert.created_at.desc())
                        .limit(1)
                    )
                    if not active_pre:
                        active_pre = Alert(
                            drain_id=drain.id,
                            severity="WATCH",
                            message=pre_msg,
                            recommended_action="PREEMPTIVE_DIVERSION",
                            status="PRE_NOTIFIED_BBMP",
                            acknowledged=True,
                            authority_decision="AI_PRE_NOTIFY",
                            decided_at=datetime.now(timezone.utc),
                        )
                        db.add(active_pre)
                        db.flush()
                    dispatch_info = dispatch_alert_to_nearest_bbmp(
                        db,
                        drain,
                        active_pre,
                        max(30, res["risk_tier_10"]),
                        rainfall_mm_hr=reading.rainfall_mm_hr,
                        message_text=pre_msg,
                    )
                    regulation_stats["pre_notified"] += 1
                    if res["potential_blockage_score"] >= 45.0 or res["flow_utilization_pct"] >= 78.0:
                        dispatch_mitigation(drain.code, mode="DIVERSION")
                        regulation_stats["pre_diversions"] += 1
                        reg_note = "Opened pre-emptive relief diversion & pre-notified"
                    else:
                        reg_note = "Pre-notified before blockage"

                    add_thought(
                        "PRE_NOTIFY",
                        drain.code,
                        drain.zone,
                        f"Pre-Blockage Warning · {drain.zone} (FRI {res['flow_risk_index']})",
                        f"{reg_note} {nearest['office_name']} ({dispatch_info['dispatch_response_time_sec']}s · ETA ~{nearest['estimated_arrival_min']}m). Reason: {reason_txt}",
                        "PRE_WARNED",
                    )
                    add_proactive_briefing(
                        "PRE_BLOCKAGE_ALERT",
                        drain.code,
                        drain.zone,
                        f"Pre-Notification Sent Before Blockage · {drain.zone}",
                        (
                            f"AI predicted rising blockage/flow stress at {drain.zone} ({drain.code}) BEFORE overflow "
                            f"(FRI {res['flow_risk_index']}/100, Potential {res['potential_blockage_score']}%). "
                            f"Pre-notified {nearest['office_name']} in {dispatch_info['dispatch_response_time_sec']}s "
                            f"(Crew ETA ~{nearest['estimated_arrival_min']}m). Trigger: {reason_txt}."
                        ),
                        bbmp_office=nearest["office_name"],
                        eta_min=nearest["estimated_arrival_min"],
                        response_sec=dispatch_info["dispatch_response_time_sec"],
                    )
                    autonomous_state["last_cycle_at"] = _iso_utc(reading.timestamp)

            if needs_action and drain.code not in sim_control["mitigated_drains"] and drain.code not in finished_fixes:
                nearest = find_nearest_bbmp(
                    drain.latitude,
                    drain.longitude,
                    res["risk_tier_10"],
                    rainfall_mm_hr=reading.rainfall_mm_hr,
                )
                active = db.scalar(
                    select(Alert)
                    .where(Alert.drain_id == drain.id, Alert.resolved == False)
                    .order_by(Alert.created_at.desc())
                    .limit(1)
                )
                msg = (
                    f"{drain.code} ({drain.zone}) · {res['risk_tier_10']}% Risk (+30m: {t30_risk:.0f}%): "
                    f"{res['explanation']} -> {nearest['office_name']} ({nearest['phone']})"
                )
                sev = "CRITICAL" if res["flood_risk_score"] > 75.0 else "WARNING"
                if not active:
                    active = Alert(
                        drain_id=drain.id,
                        severity=sev,
                        message=msg,
                        recommended_action=res["recommended_action"],
                        status="BBMP_NOTIFIED",
                    )
                    db.add(active)
                    db.flush()
                elif active.status in ("PENDING_AUTHORITY", "BBMP_NOTIFIED", "PRE_NOTIFIED_BBMP") and active.severity != sev:
                    active.severity = sev
                    active.recommended_action = res["recommended_action"]
                    active.message = msg

                # Always auto-route every alert to nearest BBMP SWD office & calculate response time
                dispatch_info = dispatch_alert_to_nearest_bbmp(
                    db,
                    drain,
                    active,
                    res["risk_tier_10"],
                    rainfall_mm_hr=reading.rainfall_mm_hr,
                    message_text=msg,
                )

                # Self-Driven Thinking AI Agent: Observe -> XAI Diagnose -> Autonomous Mitigation (Zero Human Input)
                if autonomous_state["enabled"]:
                    top_driver = res["xai_drivers"][0] if res["xai_drivers"] else {"factor": "Velocity", "impact_pct": 0}
                    add_thought(
                        "THINKING",
                        drain.code,
                        drain.zone,
                        f"Autonomous Regulation · {drain.zone} ({res['risk_tier_10']}%)",
                        (
                            f"XAI Driver: {top_driver['factor']} ({top_driver['impact_pct']:+.1f}%). "
                            f"+30m Forecast: {t30_risk:.0f}%. Alert sent to {nearest['office_name']} "
                            f"({dispatch_info['dispatch_response_time_sec']}s · ETA ~{nearest['estimated_arrival_min']}m)."
                        ),
                        "MITIGATING",
                    )
                    dispatch_mitigation(drain.code, mode="DIVERSION")
                    dispatch_mitigation(drain.code, mode="CREW")
                    if drain.downstream_code:
                        dispatch_mitigation(drain.downstream_code, mode="DIVERSION")
                    if drain.code in TRAFFIC_CORRIDOR_MAP and res["flood_risk_score"] > 50.0:
                        sim_control["traffic_diversions"].add(drain.code)
                    regulation_stats["auto_dispatches"] += 1
                    active.status = "CREW_DISPATCHED"
                    active.acknowledged = True
                    active.authority_decision = "AI_AUTONOMOUS_SOLVE"
                    active.decided_at = active.decided_at or datetime.now(timezone.utc)
                    db.add(
                        AuthorityLog(
                            officer="SmartDrain AI Agent",
                            drain_code=drain.code,
                            zone=drain.zone,
                            action="AI_AUTONOMOUS_DISPATCH",
                            note=(
                                f"Self-driven agent engaged relief gate + dispatched {nearest['office_name']} "
                                f"(Response {dispatch_info['dispatch_response_time_sec']}s, ETA ~{nearest['estimated_arrival_min']}m | XAI: {top_driver['factor']} {top_driver['impact_pct']:+.1f}%)."
                            ),
                        )
                    )
                    if pre_notified_state.get(drain.code) != f"DISPATCHED-{res['risk_tier_10']}":
                        pre_notified_state[drain.code] = f"DISPATCHED-{res['risk_tier_10']}"
                        add_proactive_briefing(
                            "AUTONOMOUS_DISPATCH",
                            drain.code,
                            drain.zone,
                            f"AI Regulated & Dispatched BBMP · {drain.zone}",
                            (
                                f"AI opened diversion & dispatched {nearest['office_name']} for {drain.zone} ({drain.code}) "
                                f"at {res['risk_tier_10']}% risk (FRI {res['flow_risk_index']}). "
                                f"Response: {dispatch_info['dispatch_response_time_sec']}s | Crew ETA: ~{nearest['estimated_arrival_min']}m."
                            ),
                            bbmp_office=nearest["office_name"],
                            eta_min=nearest["estimated_arrival_min"],
                            response_sec=dispatch_info["dispatch_response_time_sec"],
                        )
                    autonomous_state["last_cycle_at"] = _iso_utc(reading.timestamp)

        if tick % 20 == 0:
            _prune_old_rows(db)

        db.commit()
        snapshot = build_network_snapshot(db)

        if autonomous_state["enabled"]:
            regulation_stats["cycles"] += 1
            top_flow = (snapshot.get("risk_ranking") or [{}])[0]
            autonomous_state["current_focus"] = (
                f"Regulating {top_flow.get('zone', 'Bengaluru')} ({top_flow.get('code', 'BSG-01')}) · "
                f"Peak FRI {top_flow.get('flow_risk_index', 12)} · "
                f"Watchlist {snapshot.get('blockage_outlook', {}).get('potential_count', 0)}"
            )
            autonomous_state["last_cycle_at"] = datetime.now(timezone.utc).isoformat()
            if tick % 6 == 0 and not snapshot.get("alerts"):
                add_thought(
                    "OBSERVE",
                    top_flow.get("code", "CITY-WIDE"),
                    top_flow.get("zone", "Bengaluru"),
                    f"Network Scan · All 6 Drainage Valleys Clear",
                    (
                        f"Peak Flow Risk Index: {top_flow.get('zone', 'N/A')} ({top_flow.get('code', '')} at FRI {top_flow.get('flow_risk_index', 12)}). "
                        f"Pre-notified: {regulation_stats['pre_notified']} | Diversions: {regulation_stats['pre_diversions']}."
                    ),
                    "ACTIVE",
                )
                snapshot["agent"] = get_agent_snapshot()

    sim_control["tick"] += 1
    return snapshot


async def run_simulator(manager):
    while True:
        try:
            active_storm = sim_control["deployed"] and not sim_control["paused"]
            active_mitigation = bool(sim_control["mitigated_drains"])
            if active_storm or active_mitigation:
                snapshot = step_simulation_once()
                await manager.broadcast(snapshot)
        except Exception as exc:
            print(f"Simulator iteration failed: {exc}")
        interval = max(1.8, SIMULATOR_INTERVAL_SECONDS / max(sim_control["speed_multiplier"], 0.5))
        await asyncio.sleep(interval)
