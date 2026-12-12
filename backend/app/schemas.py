from datetime import datetime
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field


class ReadingIn(BaseModel):
    drain_id: int
    water_level_cm: float = Field(ge=0)
    flow_rate_lps: float = Field(ge=0)
    water_speed_mps: float = Field(ge=0, default=1.0)
    rainfall_mm_hr: float = Field(ge=0)
    sensor_online: bool = True


class DrainOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    code: str
    name: str
    zone: str
    region: str
    latitude: float
    longitude: float
    depth_cm: float
    width_cm: float
    capacity_lps: float
    elevation_m: float
    downstream_code: str | None = None


class ReadingOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    drain_id: int
    timestamp: datetime
    water_level_cm: float
    flow_rate_lps: float
    water_speed_mps: float
    rainfall_mm_hr: float
    sensor_online: bool


class AuthorityDecisionIn(BaseModel):
    decision: Literal[
        "ACKNOWLEDGED",
        "PUBLIC_ALERT_ISSUED",
        "CREW_DISPATCHED",
        "DIVERSION_ACTIVE",
        "FIX_IT",
        "DISMISSED",
        "RESOLVED",
    ]
    officer: str = "BBMP Command Officer"
    note: str = ""


class AuthorityLogIn(BaseModel):
    officer: str = Field(default="BBMP Command Officer", min_length=1, max_length=80)
    drain_code: str = Field(default="CITY-WIDE", max_length=30)
    zone: str = Field(default="Bengaluru", max_length=80)
    action: str = Field(default="INSPECTION_LOG", min_length=1, max_length=60)
    note: str = Field(min_length=1, max_length=500)


class ScenarioIn(BaseModel):
    scenario: Literal["NORMAL", "MONSOON_SURGE", "CLOUDBURST"]
    rainfall_mm_hr: float | None = Field(default=None, ge=0, le=200)


class CustomSimIn(BaseModel):
    drain_code: str = "BSG-01"
    rainfall_mm_hr: float = Field(default=35.0, ge=0, le=180)
    blockage_severity: float = Field(default=0.85, ge=0.0, le=1.0)
    auto_stream: bool = False


class BlockageActionIn(BaseModel):
    drain_code: str
    action: Literal["inject", "clear", "divert", "fix"] = "inject"
    severity: float = Field(default=0.88, ge=0.1, le=1.0)
    officer: str = "BBMP Command Officer"


class SimControlIn(BaseModel):
    paused: bool | None = None
    deployed: bool | None = None
    speed_multiplier: float | None = Field(default=None, ge=0.5, le=4.0)


class CitizenScanIn(BaseModel):
    drain_code: str | None = Field(default=None, max_length=30)
    reporter_name: str = Field(default="Bengaluru Citizen", min_length=1, max_length=80)
    description: str = Field(default="Visible drain blockage / overflowing water", max_length=400)
    before_photo_b64: str = Field(min_length=20)
    filename: str | None = None
    place_query: str | None = None
    latitude: float | None = None
    longitude: float | None = None


class EngineerArriveIn(BaseModel):
    engineer_name: str = Field(default="BBMP Field Engineer", min_length=1, max_length=80)


class IncidentSolveIn(BaseModel):
    engineer_name: str = Field(default="BBMP Field Engineer", min_length=1, max_length=80)
    after_photo_b64: str = Field(min_length=20)
    note: str = ""


class MLPredictIn(BaseModel):
    drain_code: str = "BSG-01"
    water_speed_mps: float = Field(ge=0.0, le=5.0)
    water_level_cm: float = Field(ge=0.0, le=200.0)
    rainfall_mm_hr: float = Field(ge=0.0, le=200.0)


class OfficerLoginIn(BaseModel):
    badge_id: str = Field(min_length=2, max_length=40)
    pin: str = Field(min_length=4, max_length=12)


class OfficerMessageIn(BaseModel):
    channel: Literal["ALL_AGENCIES", "SOUTH_ZONE", "FIELD_OPS"] = "ALL_AGENCIES"
    priority: Literal["ROUTINE", "URGENT", "DIRECTIVE"] = "ROUTINE"
    tagged_drain: str | None = None
    body: str = Field(min_length=1, max_length=600)


class DispatchConfigIn(BaseModel):
    webhook_url: str = ""
    telegram_bot_token: str = ""
    telegram_chat_id: str = ""


class DispatchSendIn(BaseModel):
    channel: Literal["WEBHOOK", "TELEGRAM", "WHATSAPP", "SMS"]
    drain_code: str = "BSG-01"
    message: str = ""


class AiAskIn(BaseModel):
    question: str = Field(min_length=1, max_length=500)
    selected_drain: str | None = None
    history: list[dict] = Field(default_factory=list, max_length=12)


class QuickAlertIn(BaseModel):
    drain_code: str = Field(default="BSG-01", min_length=1, max_length=30)
    note: str = ""
    escalate_critical: bool = False
    deploy_crew: bool = True


class AutopilotToggleIn(BaseModel):
    enabled: bool = True


class AgentConfigIn(BaseModel):
    api_key: str = ""


class DominoFixIn(BaseModel):
    root_code: str = Field(min_length=2, max_length=30)
    action: Literal["CONTAIN_AND_CLEAR", "DIVERT_CHAIN"] = "CONTAIN_AND_CLEAR"


class TrafficRerouteIn(BaseModel):
    drain_code: str = Field(min_length=2, max_length=30)
    mode: Literal["ACTIVATE_DIVERSION", "FIX_CORRIDOR", "CLEAR_DIVERSION"] = "FIX_CORRIDOR"
    note: str = ""

