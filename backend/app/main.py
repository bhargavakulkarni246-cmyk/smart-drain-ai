from contextlib import asynccontextmanager
from datetime import datetime, timezone
import asyncio
import secrets
import socket
from fastapi import FastAPI, Depends, Header, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from sqlalchemy import select, desc, func, inspect
from sqlalchemy.orm import Session
from .database import Base, engine, get_db, SessionLocal
from . import models
from .schemas import (
    DrainOut,
    ReadingIn,
    ReadingOut,
    AuthorityDecisionIn,
    AuthorityLogIn,
    ScenarioIn,
    CustomSimIn,
    BlockageActionIn,
    SimControlIn,
    CitizenScanIn,
    EngineerArriveIn,
    IncidentSolveIn,
    MLPredictIn,
    OfficerLoginIn,
    OfficerMessageIn,
    DispatchConfigIn,
    DispatchSendIn,
    AiAskIn,
    QuickAlertIn,
    AutopilotToggleIn,
    AgentConfigIn,
    DominoFixIn,
    TrafficRerouteIn,
)
from .seed import seed, hash_pin
from .engine import assess_ml
from .bbmp_directory import find_nearest_bbmp, haversine_km
from .cv_analyzer import UPLOAD_DIR, analyze_drain_photo, hamming_distance_hex
from .ml_engine import ml_model
from .dispatcher import dispatch_config, build_handoff_links, dispatch_external_alert
from .ai_agent import autonomous_state, add_thought, ask_agent_with_tools
from .simulator import (
    run_simulator,
    build_network_snapshot,
    get_cached_snapshot,
    get_drain_history,
    warm_cache,
    step_simulation_once,
    set_scenario,
    inject_blockage,
    clear_blockage,
    dispatch_mitigation,
    reset_simulation,
    get_sim_state,
    sim_control,
    latest_assess_extras,
    dispatch_alert_to_nearest_bbmp,
    apply_domino_fix,
    apply_traffic_reroute,
)


class ConnectionManager:
    def __init__(self):
        self.connections = []

    async def connect(self, ws: WebSocket):
        await ws.accept()
        self.connections.append(ws)

    def disconnect(self, ws: WebSocket):
        if ws in self.connections:
            self.connections.remove(ws)

    async def broadcast(self, message: dict):
        for ws in list(self.connections):
            try:
                await ws.send_json(message)
            except Exception:
                self.disconnect(ws)


manager = ConnectionManager()


def _ensure_schema():
    inspector = inspect(engine)
    if inspector.has_table("drains"):
        cols = {c["name"] for c in inspector.get_columns("drains")}
        required = {"zone", "region", "width_cm", "elevation_m", "downstream_code"}
        if not required.issubset(cols):
            Base.metadata.drop_all(bind=engine)
    if inspector.has_table("assessments"):
        cols = {c["name"] for c in inspector.get_columns("assessments")}
        if "risk_tier_10" not in cols:
            Base.metadata.drop_all(bind=engine)
    if inspector.has_table("citizen_incidents"):
        cols = {c["name"] for c in inspector.get_columns("citizen_incidents")}
        if "before_photo_url" not in cols:
            Base.metadata.drop_all(bind=engine)
    if inspector.has_table("alerts"):
        cols = {c["name"] for c in inspector.get_columns("alerts")}
        if "status" not in cols or "authority_decision" not in cols or "sent_to_bbmp_at" not in cols:
            Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)


@asynccontextmanager
async def lifespan(app: FastAPI):
    _ensure_schema()
    seed()
    warm_cache()
    task = asyncio.create_task(run_simulator(manager))
    yield
    task.cancel()


app = FastAPI(title="SmartDrain AI — BBMP Multi-Officer Solution API", version="0.6.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.mount("/uploads", StaticFiles(directory=str(UPLOAD_DIR)), name="uploads")


def _record_log(db: Session, officer: str, drain_code: str, zone: str, action: str, note: str):
    db.add(
        models.AuthorityLog(
            officer=officer or "BBMP Duty Officer",
            drain_code=drain_code,
            zone=zone,
            action=action,
            note=note,
        )
    )


def _require_officer(
    x_officer_token: str | None = Header(default=None),
    db: Session = Depends(get_db),
) -> dict:
    if not x_officer_token:
        raise HTTPException(401, "Officer authentication token required.")
    sess = db.get(models.OfficerSession, x_officer_token)
    if not sess:
        raise HTTPException(401, "Session expired or invalid.")
    officer = db.scalar(select(models.Officer).where(models.Officer.badge_id == sess.badge_id))
    if not officer:
        raise HTTPException(401, "Officer not found.")
    return {
        "badge_id": officer.badge_id,
        "name": officer.name,
        "role": officer.role,
        "zone": officer.zone,
        "permissions": officer.permissions.split(","),
    }


def _get_lan_ip() -> str:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("8.8.8.8", 80))
            ip = s.getsockname()[0]
            if ip and not ip.startswith("127."):
                return ip
    except Exception:
        pass
    try:
        ip = socket.gethostbyname(socket.gethostname())
        if ip and not ip.startswith("127."):
            return ip
    except Exception:
        pass
    return "127.0.0.1"


@app.get("/api/health")
def health():
    lan_ip = _get_lan_ip()
    return {
        "status": "ok",
        "service": "SmartDrain AI",
        "city": "Bengaluru",
        "ml_ready": True,
        "lan_ip": lan_ip,
        "simulator_lan_url": f"http://{lan_ip}:5173/simulator",
    }


# --- PERSISTENT MULTI-OFFICER AUTH & COMMS ---

@app.get("/api/auth/officers")
def list_officers(db: Session = Depends(get_db)):
    rows = db.scalars(select(models.Officer).order_by(models.Officer.id)).all()
    return [
        {
            "badge_id": o.badge_id,
            "name": o.name,
            "role": o.role,
            "zone": o.zone,
            "permissions": o.permissions.split(","),
            "is_online": o.is_online,
        }
        for o in rows
    ]


@app.post("/api/auth/login")
async def officer_login(payload: OfficerLoginIn, db: Session = Depends(get_db)):
    officer = db.scalar(select(models.Officer).where(models.Officer.badge_id == payload.badge_id))
    if not officer or officer.pin_hash != hash_pin(payload.pin):
        raise HTTPException(401, "Invalid Officer Badge ID or Security PIN.")

    officer.is_online = True
    officer.last_active = datetime.now(timezone.utc)
    token = secrets.token_urlsafe(24)
    db.add(models.OfficerSession(token=token, badge_id=officer.badge_id))
    db.commit()

    profile = {
        "badge_id": officer.badge_id,
        "name": officer.name,
        "role": officer.role,
        "zone": officer.zone,
        "permissions": officer.permissions.split(","),
    }
    snapshot = build_network_snapshot(db)
    await manager.broadcast(snapshot)
    return {"token": token, "officer": profile, "snapshot": snapshot}


@app.post("/api/auth/logout")
async def officer_logout(x_officer_token: str | None = Header(default=None), db: Session = Depends(get_db)):
    if x_officer_token:
        sess = db.get(models.OfficerSession, x_officer_token)
        if sess:
            badge_id = sess.badge_id
            db.delete(sess)
            db.flush()
            remaining = db.scalar(select(models.OfficerSession).where(models.OfficerSession.badge_id == badge_id).limit(1))
            officer = db.scalar(select(models.Officer).where(models.Officer.badge_id == badge_id))
            if officer and not remaining:
                officer.is_online = False
            db.commit()
    snapshot = build_network_snapshot(db)
    await manager.broadcast(snapshot)
    return {"logged_out": True, "snapshot": snapshot}


@app.post("/api/comms/send")
async def send_officer_message(
    payload: OfficerMessageIn,
    officer: dict = Depends(_require_officer),
    db: Session = Depends(get_db),
):
    msg = models.OfficerMessage(
        sender_badge=officer["badge_id"],
        sender_name=officer["name"],
        sender_role=officer["role"],
        sender_zone=officer["zone"],
        channel=payload.channel,
        priority=payload.priority,
        tagged_drain=payload.tagged_drain or None,
        body=payload.body.strip(),
    )
    db.add(msg)
    if payload.priority in ("URGENT", "DIRECTIVE"):
        _record_log(
            db,
            f"{officer['name']} ({officer['badge_id']})",
            payload.tagged_drain or "CITY-WIDE",
            officer["zone"],
            f"COMMS_{payload.priority}",
            payload.body.strip(),
        )
    db.commit()
    snapshot = build_network_snapshot(db)
    await manager.broadcast(snapshot)
    return snapshot


# --- REAL DISPATCH (WEBHOOK / TELEGRAM / WHATSAPP / SMS) ---

@app.post("/api/dispatch/config")
async def update_dispatch_config(
    payload: DispatchConfigIn,
    officer: dict = Depends(_require_officer),
    db: Session = Depends(get_db),
):
    dispatch_config["webhook_url"] = payload.webhook_url.strip()
    dispatch_config["telegram_bot_token"] = payload.telegram_bot_token.strip()
    dispatch_config["telegram_chat_id"] = payload.telegram_chat_id.strip()
    snapshot = build_network_snapshot(db)
    await manager.broadcast(snapshot)
    return snapshot


@app.post("/api/dispatch/send")
async def send_external_dispatch(
    payload: DispatchSendIn,
    officer: dict = Depends(_require_officer),
    db: Session = Depends(get_db),
):
    drain = db.scalar(select(models.Drain).where(models.Drain.code == payload.drain_code))
    if not drain:
        raise HTTPException(404, f"Drain {payload.drain_code} not found")
    assess = db.scalar(
        select(models.Assessment).where(models.Assessment.drain_id == drain.id).order_by(desc(models.Assessment.timestamp)).limit(1)
    )
    risk_pct = assess.risk_tier_10 if assess else 10
    nearest = find_nearest_bbmp(drain.latitude, drain.longitude, risk_pct)
    drain_dict = {"code": drain.code, "zone": drain.zone, "latitude": drain.latitude, "longitude": drain.longitude}
    msg = payload.message or (assess.explanation if assess else f"Alert for {drain.zone}")
    eng_sol = (latest_assess_extras.get(drain.id) or {}).get("engineer_solution")
    links = build_handoff_links(nearest, drain_dict, risk_pct, msg, engineer_solution=eng_sol)

    result = dispatch_external_alert(
        payload.channel,
        {
            "drain_code": drain.code,
            "zone": drain.zone,
            "risk_pct": risk_pct,
            "message": msg,
            "bbmp_office": nearest["office_name"],
            "bbmp_phone": nearest["phone"],
            "maps_url": links["maps_url"],
        },
    )
    handoff_url = (
        links["whatsapp_url"] if payload.channel == "WHATSAPP"
        else links["sms_url"] if payload.channel == "SMS"
        else links["maps_url"]
    )
    db.add(
        models.DispatchRecord(
            channel=payload.channel,
            drain_code=drain.code,
            target_office=nearest["office_name"],
            status="CONVEYED" if payload.channel in ("WHATSAPP", "SMS") else result["status"],
            detail=result["detail"],
            handoff_url=handoff_url,
        )
    )
    _record_log(
        db,
        f"{officer['name']} ({officer['badge_id']})",
        drain.code,
        drain.zone,
        f"DISPATCH_{payload.channel}",
        f"{payload.channel} brief conveyed to {nearest['office_name']} ({nearest['whatsapp']}) -> {result['status']}",
    )
    db.commit()
    snapshot = build_network_snapshot(db)
    await manager.broadcast(snapshot)
    return {
        "dispatch": result,
        "handoff_url": handoff_url,
        "conveyed_brief": links["conveyed_brief"],
        "maps_url": links["maps_url"],
        "bbmp_office": nearest["office_name"],
        "target_phone": nearest["phone"],
        "target_whatsapp": nearest["whatsapp"],
        "engineer_solution": eng_sol,
        "snapshot": snapshot,
    }


# --- AUTONOMOUS THINKING AI AGENT & TOOL-CALLING FLOOD ASSISTANT ---

def _autonomous_solve_helper(db: Session, drain_code: str, source: str = "AI_AGENT") -> dict:
    drain = db.scalar(select(models.Drain).where(models.Drain.code == drain_code))
    if not drain:
        return {"office_name": "BBMP Control"}
    assess = db.scalar(
        select(models.Assessment).where(models.Assessment.drain_id == drain.id).order_by(desc(models.Assessment.timestamp)).limit(1)
    )
    risk_pct = assess.risk_tier_10 if assess else 50
    nearest = find_nearest_bbmp(drain.latitude, drain.longitude, risk_pct)
    dispatch_mitigation(drain.code, mode="DIVERSION")
    dispatch_mitigation(drain.code, mode="CREW")
    active = db.scalar(
        select(models.Alert).where(models.Alert.drain_id == drain.id, models.Alert.resolved == False).limit(1)
    )
    if not active:
        active = models.Alert(
            drain_id=drain.id,
            severity="CRITICAL" if risk_pct > 75 else "WARNING",
            message=f"{drain.code} ({drain.zone}) · {risk_pct}% Risk: Autonomous resolution active -> {nearest['office_name']}",
            recommended_action="DISPATCH_CREW",
            status="CREW_DISPATCHED",
            authority_decision="AI_AUTONOMOUS_SOLVE",
            decided_at=datetime.now(timezone.utc),
            acknowledged=True,
        )
        db.add(active)
        db.flush()
    else:
        active.status = "CREW_DISPATCHED"
        active.authority_decision = "AI_AUTONOMOUS_SOLVE"
        active.decided_at = datetime.now(timezone.utc)
        active.acknowledged = True
    dispatch_alert_to_nearest_bbmp(db, drain, active, risk_pct, message_text=active.message)
    _record_log(
        db,
        "SmartDrain AI Agent",
        drain.code,
        drain.zone,
        "AI_AUTONOMOUS_DISPATCH",
        f"[{source}] Relief diversion opened & {nearest['office_name']} dispatched automatically.",
    )
    add_thought(
        "ACT",
        drain.code,
        drain.zone,
        f"Self-Healing Dispatched · {drain.zone}",
        f"Opened relief gate & notified {nearest['office_name']} ({nearest['phone']}).",
        "MITIGATING",
    )
    db.commit()
    return {"drain_code": drain.code, "office_name": nearest["office_name"], "phone": nearest["phone"]}


@app.post("/api/ai/ask")
async def ask_ai_copilot(payload: AiAskIn, db: Session = Depends(get_db)):
    snap = get_cached_snapshot(db)
    res = ask_agent_with_tools(
        payload.question,
        snap,
        solve_callback=lambda code, src: _autonomous_solve_helper(db, code, src),
        domino_callback=lambda code: apply_domino_fix(db, code, "CONTAIN_AND_CLEAR", "Thinking AI Assistant"),
        traffic_callback=lambda code, mode: apply_traffic_reroute(db, code, mode, "", "Thinking AI Assistant"),
        selected_drain=payload.selected_drain,
        history=payload.history,
    )
    db.commit()
    updated_snap = build_network_snapshot(db)
    await manager.broadcast(updated_snap)
    return {**res, "snapshot": updated_snap}


@app.post("/api/domino/fix")
async def fix_domino_cascade(
    payload: DominoFixIn,
    officer: dict = Depends(_require_officer),
    db: Session = Depends(get_db),
):
    actor = f"{officer['name']} ({officer['badge_id']})"
    res = apply_domino_fix(db, payload.root_code, payload.action, actor=actor)
    if not res.get("ok"):
        raise HTTPException(404, res.get("error", "Drain not found"))
    db.commit()
    snap = build_network_snapshot(db)
    await manager.broadcast(snap)
    return {**res, "snapshot": snap}


@app.post("/api/traffic/reroute")
async def reroute_traffic_corridor(
    payload: TrafficRerouteIn,
    officer: dict = Depends(_require_officer),
    db: Session = Depends(get_db),
):
    actor = f"{officer['name']} ({officer['badge_id']})"
    res = apply_traffic_reroute(db, payload.drain_code, payload.mode, payload.note, actor=actor)
    if not res.get("ok"):
        raise HTTPException(404, res.get("error", "Corridor not found"))
    db.commit()
    snap = build_network_snapshot(db)
    await manager.broadcast(snap)
    return {**res, "snapshot": snap}


@app.post("/api/ai/autopilot")
async def toggle_ai_autopilot(payload: AutopilotToggleIn, db: Session = Depends(get_db)):
    autonomous_state["enabled"] = bool(payload.enabled)
    add_thought(
        "MODE",
        "CITY-WIDE",
        "Bengaluru",
        f"Autonomous Autopilot {'ENABLED' if autonomous_state['enabled'] else 'PAUSED'}",
        (
            "Agent will automatically diagnose XAI anomalies, predict +30m/+60m threats, and self-resolve floods."
            if autonomous_state["enabled"]
            else "Manual control active; agent pauses self-healing until re-enabled."
        ),
        "ACTIVE" if autonomous_state["enabled"] else "PAUSED",
    )
    _record_log(
        db,
        "SmartDrain AI Agent",
        "CITY-WIDE",
        "Bengaluru",
        "AUTOPILOT_TOGGLED",
        f"Autonomous Thinking Agent {'ENABLED' if autonomous_state['enabled'] else 'PAUSED'}.",
    )
    db.commit()
    snap = step_simulation_once() if autonomous_state["enabled"] else build_network_snapshot(db)
    await manager.broadcast(snap)
    return snap


@app.post("/api/ai/config")
async def configure_llm_key(payload: AgentConfigIn, db: Session = Depends(get_db)):
    autonomous_state["custom_api_key"] = payload.api_key.strip()
    snap = build_network_snapshot(db)
    await manager.broadcast(snap)
    return snap


# --- NETWORK, LOGS, PHOTO UPLOAD, ML & SIMULATION ---

@app.get("/api/drains", response_model=list[DrainOut])
def list_drains(db: Session = Depends(get_db)):
    return db.scalars(select(models.Drain).order_by(models.Drain.code)).all()


@app.get("/api/network")
def network_snapshot(db: Session = Depends(get_db)):
    return get_cached_snapshot(db)


@app.get("/api/drains/{drain_id}/history")
def drain_history(drain_id: int, limit: int = 35, db: Session = Depends(get_db)):
    drain = db.get(models.Drain, drain_id)
    if not drain:
        raise HTTPException(404, "Drain not found")
    return get_drain_history(drain_id, max(5, min(limit, 120)))


@app.post("/api/logs")
async def create_log(
    payload: AuthorityLogIn,
    officer: dict = Depends(_require_officer),
    db: Session = Depends(get_db),
):
    _record_log(
        db,
        f"{officer['name']} ({officer['badge_id']})",
        payload.drain_code,
        payload.zone,
        payload.action,
        payload.note,
    )
    db.commit()
    snapshot = build_network_snapshot(db)
    await manager.broadcast(snapshot)
    return snapshot


@app.post("/api/alerts/quick")
async def trigger_quick_alert(
    payload: QuickAlertIn,
    officer: dict = Depends(_require_officer),
    db: Session = Depends(get_db),
):
    drain = db.scalar(select(models.Drain).where(models.Drain.code == payload.drain_code))
    if not drain:
        raise HTTPException(404, f"Drain {payload.drain_code} not found")

    assess = db.scalar(
        select(models.Assessment).where(models.Assessment.drain_id == drain.id).order_by(desc(models.Assessment.timestamp)).limit(1)
    )
    risk_pct = assess.risk_tier_10 if assess else 10
    if payload.escalate_critical and risk_pct < 80:
        risk_pct = 80
    nearest = find_nearest_bbmp(drain.latitude, drain.longitude, risk_pct)
    drain_dict = {"code": drain.code, "zone": drain.zone, "latitude": drain.latitude, "longitude": drain.longitude}
    msg_text = payload.note.strip() or (
        f"QUICK BBMP ALERT · {drain.code} ({drain.zone}) · {risk_pct}% Flood Risk. "
        f"{assess.explanation if assess else 'Immediate field inspection requested.'}"
    )
    links = build_handoff_links(nearest, drain_dict, risk_pct, msg_text)

    sev = "CRITICAL" if (risk_pct > 75 or payload.escalate_critical) else "WARNING"
    alert_status = "PUBLIC_ALERT_ISSUED" if payload.escalate_critical else ("CREW_DISPATCHED" if payload.deploy_crew else "PENDING_AUTHORITY")
    decision_str = "CREW_DISPATCHED" if payload.deploy_crew else "PUBLIC_ALERT_ISSUED"
    now = datetime.now(timezone.utc)
    active = db.scalar(
        select(models.Alert).where(models.Alert.drain_id == drain.id, models.Alert.resolved == False).limit(1)
    )
    if not active:
        active = models.Alert(
            drain_id=drain.id,
            severity=sev,
            message=f"{drain.code} ({drain.zone}) · {risk_pct}% Risk: {msg_text} -> {nearest['office_name']} ({nearest['phone']})",
            recommended_action=assess.recommended_action if assess else "DISPATCH_CREW",
            status=alert_status,
            authority_decision=decision_str,
            decided_at=now,
            acknowledged=True,
        )
        db.add(active)
        db.flush()
    else:
        active.severity = sev
        active.status = alert_status
        active.authority_decision = decision_str
        active.decided_at = now
        active.acknowledged = True
        active.message = f"{drain.code} ({drain.zone}) · {risk_pct}% Risk: {msg_text} -> {nearest['office_name']} ({nearest['phone']})"

    dispatch_info = dispatch_alert_to_nearest_bbmp(
        db,
        drain,
        active,
        risk_pct,
        message_text=msg_text,
    )
    if payload.deploy_crew:
        dispatch_mitigation(drain.code, mode="DIVERSION")
        dispatch_mitigation(drain.code, mode="CREW")

    actor = f"{officer['name']} ({officer['badge_id']})"
    _record_log(
        db,
        actor,
        drain.code,
        drain.zone,
        "AUTHORITY_DEPLOYED" if payload.deploy_crew else "QUICK_ALERT_TRIGGERED",
        f"Deployed to {nearest['office_name']} ({nearest['phone']}) [{sev}]",
    )

    for ch, key in (("WEBHOOK", "webhook_url"), ("TELEGRAM", "telegram_bot_token")):
        if dispatch_config.get(key):
            res = dispatch_external_alert(
                ch,
                {
                    "drain_code": drain.code,
                    "zone": drain.zone,
                    "risk_pct": risk_pct,
                    "message": msg_text,
                    "bbmp_office": nearest["office_name"],
                    "bbmp_phone": nearest["phone"],
                    "maps_url": links["maps_url"],
                },
            )
            db.add(
                models.DispatchRecord(
                    channel=ch,
                    drain_code=drain.code,
                    target_office=nearest["office_name"],
                    status=res["status"],
                    detail=res["detail"],
                    handoff_url=links["maps_url"],
                )
            )

    db.commit()
    snapshot = build_network_snapshot(db)
    await manager.broadcast(snapshot)
    return {
        "alert_id": active.id,
        "bbmp_nearest": nearest,
        "dispatch_response_time_sec": dispatch_info["dispatch_response_time_sec"],
        "estimated_arrival_min": dispatch_info["estimated_arrival_min"],
        "handoff": links,
        "snapshot": snapshot,
    }


@app.post("/api/alerts/{alert_id}/decide")
async def authority_decide(
    alert_id: int,
    payload: AuthorityDecisionIn,
    officer: dict = Depends(_require_officer),
    db: Session = Depends(get_db),
):
    alert = db.get(models.Alert, alert_id)
    if not alert:
        raise HTTPException(404, "Alert not found")
    drain = db.get(models.Drain, alert.drain_id)
    now = datetime.now(timezone.utc)
    actor = f"{officer['name']} ({officer['badge_id']})"

    alert.authority_decision = payload.decision
    alert.authority_note = payload.note or None
    alert.decided_at = now
    alert.acknowledged = True

    code = drain.code if drain else f"DRAIN-{alert.drain_id}"
    zone = drain.zone if drain else "Bengaluru"

    if payload.decision == "ACKNOWLEDGED":
        alert.status = "ACKNOWLEDGED" if alert.status in ("PENDING_AUTHORITY", "BBMP_NOTIFIED", "PRE_NOTIFIED_BBMP") else alert.status
        _record_log(db, actor, code, zone, "ALERT_ACKNOWLEDGED", payload.note or f"Alert acknowledged by {actor}.")
    elif payload.decision == "PUBLIC_ALERT_ISSUED":
        if "ISSUE_ALERT" not in officer["permissions"]:
            raise HTTPException(403, "Officer role lacks ISSUE_ALERT permission.")
        alert.status = "PUBLIC_ALERT_ISSUED"
        _record_log(db, actor, code, zone, "PUBLIC_ALERT_ISSUED", payload.note or f"Public flood alert authorized for {zone}.")
    elif payload.decision in ("CREW_DISPATCHED", "FIX_IT"):
        alert.status = "CREW_DISPATCHED"
        if drain:
            dispatch_mitigation(drain.code, mode="CREW")
        _record_log(db, actor, code, zone, "FIX_IT_DISPATCHED", payload.note or f"BBMP jetting crew dispatched to {code}.")
    elif payload.decision == "DIVERSION_ACTIVE":
        alert.status = "DIVERSION_ACTIVE"
        if drain:
            dispatch_mitigation(drain.code, mode="DIVERSION")
        _record_log(db, actor, code, zone, "DIVERSION_ACTIVE", payload.note or f"Relief gate opened for {code}.")
    elif payload.decision in ("DISMISSED", "RESOLVED"):
        alert.status = payload.decision
        alert.resolved = True
        if drain and payload.decision == "RESOLVED":
            clear_blockage(drain.code)
        _record_log(db, actor, code, zone, payload.decision, payload.note or f"Incident {payload.decision.lower()} by {actor}.")

    db.commit()
    snapshot = build_network_snapshot(db)
    await manager.broadcast(snapshot)
    return {"status": alert.status, "snapshot": snapshot}


@app.post("/api/incidents/scan")
async def submit_citizen_scan(payload: CitizenScanIn, db: Session = Depends(get_db)):
    count = db.scalar(select(func.count(models.CitizenIncident.id))) or 0
    ticket_code = f"BBMP-{101 + count}"

    try:
        cv_res = analyze_drain_photo(
            payload.before_photo_b64,
            mode="before",
            save_name=f"{ticket_code}_before.png",
        )
    except Exception as exc:
        raise HTTPException(400, f"Invalid photo upload: {exc}")

    all_drains = db.scalars(select(models.Drain).order_by(models.Drain.code)).all()
    if not all_drains:
        raise HTTPException(404, "No monitored drains configured")

    exif_gps = cv_res.get("exif_gps")
    gps_source = "CORRIDOR_MATCH"
    drain = None

    if exif_gps:
        lat = float(exif_gps["latitude"])
        lon = float(exif_gps["longitude"])
        gps_source = "EXIF_GPS"
        drain = min(all_drains, key=lambda d: haversine_km(lat, lon, d.latitude, d.longitude))
    elif payload.latitude is not None and payload.longitude is not None:
        lat = float(payload.latitude)
        lon = float(payload.longitude)
        gps_source = "EXACT_LOCATION_PIN"
        drain = min(all_drains, key=lambda d: haversine_km(lat, lon, d.latitude, d.longitude))
    else:
        hint = f"{payload.place_query or ''} {payload.filename or ''} {payload.description or ''}".lower()
        if payload.drain_code and payload.drain_code.upper() != "AUTO":
            drain = next((d for d in all_drains if d.code.lower() == payload.drain_code.lower()), None)
        if not drain and hint.strip():
            best_score = 0
            for d in all_drains:
                words = [w for w in f"{d.code} {d.zone} {d.name} {d.region}".lower().replace("/", " ").replace("&", " ").split() if len(w) >= 3]
                score = sum(len(w) for w in set(words) if w in hint)
                if score > best_score:
                    best_score = score
                    drain = d
        if not drain:
            drain = all_drains[0]
        lat = drain.latitude
        lon = drain.longitude

    risk_pct = max(60, min(100, int(round(cv_res["obstruction_index"] / 10.0) * 10)))
    nearest = find_nearest_bbmp(lat, lon, risk_pct)

    inc = models.CitizenIncident(
        ticket_code=ticket_code,
        drain_code=drain.code,
        location_name=f"{payload.place_query or drain.zone} — {drain.name}",
        latitude=lat,
        longitude=lon,
        reporter_name=payload.reporter_name,
        description=payload.description,
        before_photo_url=cv_res["photo_url"],
        before_hash=cv_res["sha256"],
        before_dhash=cv_res["dhash"],
        before_ai_label=cv_res["label"],
        before_ai_confidence=cv_res["confidence_pct"],
        tagged_bbmp_office=nearest["office_name"],
        tagged_authority_role=nearest["authority_to_reach"],
        bbmp_phone=nearest["phone"],
        bbmp_whatsapp=nearest["whatsapp"],
        distance_km=nearest["distance_km"],
        risk_pct=risk_pct,
        status="OPEN_BBMP_NOTIFIED",
    )
    db.add(inc)
    _record_log(
        db,
        payload.reporter_name,
        drain.code,
        drain.zone,
        "CITIZEN_PHOTO_UPLOADED",
        f"[{ticket_code}] Photo geolocated ({gps_source}: {lat:.5f}, {lon:.5f}) · {cv_res['vision_model']} ({cv_res['confidence_pct']}%) -> {nearest['office_name']}.",
    )

    inject_blockage(drain.code, severity=0.86)
    active_alert = db.scalar(
        select(models.Alert).where(models.Alert.drain_id == drain.id, models.Alert.resolved == False).limit(1)
    )
    if not active_alert:
        active_alert = models.Alert(
            drain_id=drain.id,
            severity="CRITICAL" if risk_pct >= 80 else "WARNING",
            message=(
                f"{drain.code} ({drain.zone}) · {risk_pct}% Risk [Photo {ticket_code}]: "
                f"{cv_res['label']} ({cv_res['vision_model']}, {cv_res['confidence_pct']}% conf) -> {nearest['office_name']}"
            ),
            recommended_action="DISPATCH_CREW",
            status="BBMP_NOTIFIED",
        )
        db.add(active_alert)
        db.flush()
    dispatch_alert_to_nearest_bbmp(db, drain, active_alert, risk_pct, message_text=active_alert.message)
    db.commit()

    snapshot = step_simulation_once()
    await manager.broadcast(snapshot)
    return {
        "ticket_code": ticket_code,
        "latitude": lat,
        "longitude": lon,
        "gps_source": gps_source,
        "nearest_drain_code": drain.code,
        "alert_id": active_alert.id,
        "cv_analysis": cv_res,
        "bbmp_tagged": nearest,
        "snapshot": snapshot,
    }


@app.post("/api/incidents/{incident_id}/arrive")
async def engineer_arrive(
    incident_id: int,
    payload: EngineerArriveIn,
    officer: dict = Depends(_require_officer),
    db: Session = Depends(get_db),
):
    inc = db.get(models.CitizenIncident, incident_id)
    if not inc:
        raise HTTPException(404, "Incident not found")
    if inc.status == "SOLVED_VERIFIED":
        raise HTTPException(400, "Incident is already verified and solved")

    eng_display = f"{officer['name']} ({officer['badge_id']})"
    inc.status = "ENGINEER_ON_SITE"
    inc.engineer_name = eng_display
    inc.arrived_at = datetime.now(timezone.utc)
    _record_log(
        db,
        eng_display,
        inc.drain_code,
        inc.location_name,
        "ENGINEER_ON_SITE",
        f"[{inc.ticket_code}] {eng_display} arrived on-site; cleanup started.",
    )
    db.commit()
    snapshot = build_network_snapshot(db)
    await manager.broadcast(snapshot)
    return snapshot


@app.post("/api/incidents/{incident_id}/solve")
async def solve_incident_with_photo(
    incident_id: int,
    payload: IncidentSolveIn,
    officer: dict = Depends(_require_officer),
    db: Session = Depends(get_db),
):
    if "VERIFY_CLEANUP" not in officer["permissions"]:
        raise HTTPException(403, "Officer role lacks VERIFY_CLEANUP permission.")
    inc = db.get(models.CitizenIncident, incident_id)
    if not inc:
        raise HTTPException(404, "Incident not found")
    if inc.status != "ENGINEER_ON_SITE":
        raise HTTPException(400, "Cannot solve: Authenticated BBMP Engineer must check in on-site first.")

    try:
        cv_after = analyze_drain_photo(
            payload.after_photo_b64,
            mode="after",
            save_name=f"{inc.ticket_code}_after.png",
        )
    except Exception as exc:
        raise HTTPException(400, f"Invalid verification photo: {exc}")

    dhash_dist = hamming_distance_hex(inc.before_dhash, cv_after["dhash"])
    if cv_after["sha256"] == inc.before_hash or dhash_dist <= 5:
        raise HTTPException(
            400,
            "Verification rejected: Photo matches the original Before photo. Post a NEW post-cleanup photo.",
        )

    eng_display = f"{officer['name']} ({officer['badge_id']})"
    inc.after_photo_url = cv_after["photo_url"]
    inc.after_hash = cv_after["sha256"]
    inc.after_dhash = cv_after["dhash"]
    inc.after_ai_label = cv_after["label"]
    inc.after_ai_confidence = cv_after["confidence_pct"]
    inc.cleanup_verified = True
    inc.engineer_name = eng_display
    inc.status = "SOLVED_VERIFIED"
    inc.solved_at = datetime.now(timezone.utc)

    drain = db.scalar(select(models.Drain).where(models.Drain.code == inc.drain_code))
    if drain:
        clear_blockage(drain.code)
        open_alerts = db.scalars(
            select(models.Alert).where(models.Alert.drain_id == drain.id, models.Alert.resolved == False)
        ).all()
        for al in open_alerts:
            al.status = "RESOLVED"
            al.resolved = True

    _record_log(
        db,
        eng_display,
        inc.drain_code,
        inc.location_name,
        "CLEANUP_PHOTO_VERIFIED",
        f"[{inc.ticket_code}] {cv_after['vision_model']} verified ({cv_after['confidence_pct']}%). Ticket SOLVED.",
    )
    db.commit()

    ml_model.record_verified_cleanup(water_speed_mps=1.55, level_pct=22.0, rainfall_mm_hr=6.0)
    snapshot = step_simulation_once()
    await manager.broadcast(snapshot)
    return {"verified": True, "cv_after": cv_after, "ml_metrics": ml_model.metrics, "snapshot": snapshot}


@app.get("/api/ml/status")
def ml_status():
    return ml_model.metrics


@app.post("/api/ml/retrain")
async def ml_retrain(db: Session = Depends(get_db)):
    metrics = ml_model.train()
    _record_log(
        db,
        "SmartDrain ML Engine",
        "CITY-WIDE",
        "Bengaluru",
        "ML_MODEL_RETRAINED",
        f"Retrained on {metrics['training_samples']} samples (CV Acc: {metrics['cv_blockage_accuracy_pct']}%).",
    )
    db.commit()
    snapshot = build_network_snapshot(db)
    await manager.broadcast(snapshot)
    return snapshot


@app.post("/api/ml/predict-test")
async def ml_predict_test(payload: MLPredictIn, db: Session = Depends(get_db)):
    drain = db.scalar(select(models.Drain).where(models.Drain.code == payload.drain_code))
    if not drain:
        raise HTTPException(404, f"Drain {payload.drain_code} not found")

    prev = db.scalar(
        select(models.Reading).where(models.Reading.drain_id == drain.id).order_by(desc(models.Reading.timestamp)).limit(1)
    )
    est_flow = round(max(1.2, payload.water_speed_mps * (drain.width_cm / 100.0) * (payload.water_level_cm / 100.0) * 1000.0), 1)
    reading = models.Reading(
        drain_id=drain.id,
        water_level_cm=payload.water_level_cm,
        flow_rate_lps=est_flow,
        water_speed_mps=payload.water_speed_mps,
        rainfall_mm_hr=payload.rainfall_mm_hr,
    )
    db.add(reading)
    db.flush()

    res = assess_ml(reading, prev, drain)
    db.add(
        models.Assessment(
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
    nearest = find_nearest_bbmp(drain.latitude, drain.longitude, res["risk_tier_10"], rainfall_mm_hr=payload.rainfall_mm_hr)
    if res["flood_risk_score"] > 40.0 or res["risk_tier_10"] > 40:
        sev = "CRITICAL" if res["flood_risk_score"] > 75.0 else "WARNING"
        active = db.scalar(
            select(models.Alert).where(models.Alert.drain_id == drain.id, models.Alert.resolved == False).limit(1)
        )
        msg = f"{drain.code} ({drain.zone}) · {res['risk_tier_10']}% Risk: {res['explanation']} -> {nearest['office_name']} ({nearest['phone']})"
        if not active:
            active = models.Alert(
                drain_id=drain.id,
                severity=sev,
                message=msg,
                recommended_action=res["recommended_action"],
                status="BBMP_NOTIFIED",
            )
            db.add(active)
            db.flush()
        else:
            active.severity = sev
            active.message = msg
        dispatch_alert_to_nearest_bbmp(
            db,
            drain,
            active,
            res["risk_tier_10"],
            rainfall_mm_hr=payload.rainfall_mm_hr,
            message_text=msg,
        )
    db.commit()
    snapshot = build_network_snapshot(db)
    await manager.broadcast(snapshot)
    return {"prediction": res, "bbmp_nearest": nearest, "snapshot": snapshot}


@app.post("/api/simulation/custom")
async def simulation_custom(payload: CustomSimIn, db: Session = Depends(get_db)):
    from .simulator import state as sim_state
    sim_control["rainfall_override_mm_hr"] = payload.rainfall_mm_hr
    sim_control["deployed"] = payload.auto_stream
    sim_control["paused"] = not payload.auto_stream
    targets = db.scalars(select(models.Drain)).all() if payload.drain_code == "ALL" else [
        db.scalar(select(models.Drain).where(models.Drain.code == payload.drain_code))
    ]
    for d in targets:
        if not d:
            continue
        inject_blockage(d.code, payload.blockage_severity)
        if payload.blockage_severity >= 0.4:
            sim_state[d.id] = {
                "level": round(d.depth_cm * (0.48 + 0.42 * payload.blockage_severity), 1),
                "flow": round(d.capacity_lps * max(0.08, 1.0 - 0.85 * payload.blockage_severity), 1),
                "speed": round(max(0.14, 1.45 * (1.0 - 0.86 * payload.blockage_severity)), 2),
            }
    snapshot = step_simulation_once()
    await manager.broadcast(snapshot)
    return snapshot


@app.post("/api/simulation/reset")
async def simulation_reset(db: Session = Depends(get_db)):
    open_alerts = db.scalars(select(models.Alert).where(models.Alert.resolved == False)).all()
    for alert in open_alerts:
        alert.status = "RESOLVED"
        alert.resolved = True
    _record_log(db, "BBMP Control", "CITY-WIDE", "Bengaluru", "NETWORK_STANDBY", "Network reset to standby.")
    db.commit()
    reset_simulation()
    snapshot = step_simulation_once()
    await manager.broadcast(snapshot)
    return snapshot


@app.post("/api/readings")
async def ingest_reading(payload: ReadingIn, db: Session = Depends(get_db)):
    drain = db.get(models.Drain, payload.drain_id)
    if not drain:
        raise HTTPException(404, "Drain not found")
    previous = db.scalar(
        select(models.Reading).where(models.Reading.drain_id == drain.id).order_by(desc(models.Reading.timestamp)).limit(1)
    )
    reading = models.Reading(**payload.model_dump())
    db.add(reading)
    db.flush()
    res = assess_ml(reading, previous, drain)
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
        models.Assessment(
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
    if res["flood_risk_score"] > 40.0 or res["forecast_horizons"]["t30"]["risk_pct"] >= 62.0:
        sev = "CRITICAL" if res["flood_risk_score"] > 75.0 else "WARNING"
        active = db.scalar(
            select(models.Alert).where(models.Alert.drain_id == drain.id, models.Alert.resolved == False).limit(1)
        )
        if not active:
            active = models.Alert(
                drain_id=drain.id,
                severity=sev,
                message=f"{drain.code} ({drain.zone}) · {res['risk_tier_10']}% Risk: {res['explanation']}",
                recommended_action=res["recommended_action"],
                status="BBMP_NOTIFIED",
            )
            db.add(active)
            db.flush()
        dispatch_alert_to_nearest_bbmp(
            db,
            drain,
            active,
            res["risk_tier_10"],
            rainfall_mm_hr=payload.rainfall_mm_hr,
            message_text=res["explanation"],
        )
    db.commit()
    if autonomous_state["enabled"] and (res["flood_risk_score"] > 40.0 or res["forecast_horizons"]["t30"]["risk_pct"] >= 62.0):
        _autonomous_solve_helper(db, drain.code, "HARDWARE_SENSOR_STREAM")
    snapshot = build_network_snapshot(db)
    await manager.broadcast(snapshot)
    return {"accepted": True, **res}


@app.websocket("/ws/live")
async def websocket_live(ws: WebSocket):
    await manager.connect(ws)
    try:
        await ws.send_json(get_cached_snapshot())
        while True:
            await ws.receive_text()
    except WebSocketDisconnect:
        manager.disconnect(ws)
