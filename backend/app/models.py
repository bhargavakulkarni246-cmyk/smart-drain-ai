from datetime import datetime, timezone
from sqlalchemy import String, Float, Integer, DateTime, ForeignKey, Boolean, Text
from sqlalchemy.orm import Mapped, mapped_column
from .database import Base


def utcnow():
    return datetime.now(timezone.utc)


class Drain(Base):
    __tablename__ = "drains"
    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(30), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(120))
    zone: Mapped[str] = mapped_column(String(80), default="Basavanagudi")
    region: Mapped[str] = mapped_column(String(80), default="Bengaluru")
    latitude: Mapped[float] = mapped_column(Float)
    longitude: Mapped[float] = mapped_column(Float)
    depth_cm: Mapped[float] = mapped_column(Float, default=120)
    width_cm: Mapped[float] = mapped_column(Float, default=80)
    capacity_lps: Mapped[float] = mapped_column(Float, default=40)
    elevation_m: Mapped[float] = mapped_column(Float, default=910.0)
    downstream_code: Mapped[str | None] = mapped_column(String(30), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Reading(Base):
    __tablename__ = "readings"
    id: Mapped[int] = mapped_column(primary_key=True)
    drain_id: Mapped[int] = mapped_column(ForeignKey("drains.id"), index=True)
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    water_level_cm: Mapped[float] = mapped_column(Float)
    flow_rate_lps: Mapped[float] = mapped_column(Float)
    water_speed_mps: Mapped[float] = mapped_column(Float, default=1.2)
    rainfall_mm_hr: Mapped[float] = mapped_column(Float)
    sensor_online: Mapped[bool] = mapped_column(Boolean, default=True)


class Assessment(Base):
    __tablename__ = "assessments"
    id: Mapped[int] = mapped_column(primary_key=True)
    drain_id: Mapped[int] = mapped_column(ForeignKey("drains.id"), index=True)
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    blockage_score: Mapped[float] = mapped_column(Float)
    flood_risk_score: Mapped[float] = mapped_column(Float)
    risk_tier_10: Mapped[int] = mapped_column(Integer, default=10)
    severity: Mapped[str] = mapped_column(String(20))
    time_to_overflow_min: Mapped[float | None] = mapped_column(Float, nullable=True)
    recommended_action: Mapped[str] = mapped_column(String(40), default="NONE")
    explanation: Mapped[str] = mapped_column(Text)


class Alert(Base):
    __tablename__ = "alerts"
    id: Mapped[int] = mapped_column(primary_key=True)
    drain_id: Mapped[int] = mapped_column(ForeignKey("drains.id"), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    severity: Mapped[str] = mapped_column(String(20))
    message: Mapped[str] = mapped_column(Text)
    recommended_action: Mapped[str] = mapped_column(String(40), default="DISPATCH_CREW")
    status: Mapped[str] = mapped_column(String(30), default="PENDING_AUTHORITY")
    authority_decision: Mapped[str | None] = mapped_column(String(40), nullable=True)
    authority_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    bbmp_office_id: Mapped[str | None] = mapped_column(String(40), nullable=True)
    bbmp_office_name: Mapped[str | None] = mapped_column(String(160), nullable=True)
    bbmp_phone: Mapped[str | None] = mapped_column(String(40), nullable=True)
    bbmp_distance_km: Mapped[float | None] = mapped_column(Float, nullable=True)
    sent_to_bbmp_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    dispatch_response_time_sec: Mapped[float | None] = mapped_column(Float, nullable=True)
    estimated_arrival_min: Mapped[float | None] = mapped_column(Float, nullable=True)
    acknowledged: Mapped[bool] = mapped_column(Boolean, default=False)
    resolved: Mapped[bool] = mapped_column(Boolean, default=False)


class AuthorityLog(Base):
    __tablename__ = "authority_logs"
    id: Mapped[int] = mapped_column(primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    officer: Mapped[str] = mapped_column(String(80), default="BBMP Flood Cell")
    drain_code: Mapped[str] = mapped_column(String(30), default="CITY-WIDE")
    zone: Mapped[str] = mapped_column(String(80), default="Bengaluru")
    action: Mapped[str] = mapped_column(String(60))
    note: Mapped[str] = mapped_column(Text, default="")


class CitizenIncident(Base):
    __tablename__ = "citizen_incidents"
    id: Mapped[int] = mapped_column(primary_key=True)
    ticket_code: Mapped[str] = mapped_column(String(30), unique=True, index=True)
    drain_code: Mapped[str] = mapped_column(String(30), index=True)
    location_name: Mapped[str] = mapped_column(String(120))
    latitude: Mapped[float] = mapped_column(Float)
    longitude: Mapped[float] = mapped_column(Float)
    reporter_name: Mapped[str] = mapped_column(String(80), default="Bengaluru Citizen")
    description: Mapped[str] = mapped_column(Text, default="")

    before_photo_url: Mapped[str] = mapped_column(String(240))
    before_hash: Mapped[str] = mapped_column(String(80))
    before_dhash: Mapped[str] = mapped_column(String(32))
    before_ai_label: Mapped[str] = mapped_column(String(60))
    before_ai_confidence: Mapped[float] = mapped_column(Float, default=85.0)

    tagged_bbmp_office: Mapped[str] = mapped_column(String(160))
    tagged_authority_role: Mapped[str] = mapped_column(String(160))
    bbmp_phone: Mapped[str] = mapped_column(String(40))
    bbmp_whatsapp: Mapped[str] = mapped_column(String(40))
    distance_km: Mapped[float] = mapped_column(Float, default=0.5)
    risk_pct: Mapped[int] = mapped_column(Integer, default=70)

    status: Mapped[str] = mapped_column(String(30), default="OPEN_BBMP_NOTIFIED")
    engineer_name: Mapped[str | None] = mapped_column(String(80), nullable=True)
    arrived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    after_photo_url: Mapped[str | None] = mapped_column(String(240), nullable=True)
    after_hash: Mapped[str | None] = mapped_column(String(80), nullable=True)
    after_dhash: Mapped[str | None] = mapped_column(String(32), nullable=True)
    after_ai_label: Mapped[str | None] = mapped_column(String(60), nullable=True)
    after_ai_confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    cleanup_verified: Mapped[bool] = mapped_column(Boolean, default=False)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    solved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class Officer(Base):
    __tablename__ = "officers"
    id: Mapped[int] = mapped_column(primary_key=True)
    badge_id: Mapped[str] = mapped_column(String(40), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(80))
    role: Mapped[str] = mapped_column(String(40))
    zone: Mapped[str] = mapped_column(String(80))
    pin_hash: Mapped[str] = mapped_column(String(128))
    permissions: Mapped[str] = mapped_column(String(200), default="ISSUE_ALERT,DISPATCH_CREW,VERIFY_CLEANUP")
    is_online: Mapped[bool] = mapped_column(Boolean, default=False)
    last_active: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class OfficerMessage(Base):
    __tablename__ = "officer_messages"
    id: Mapped[int] = mapped_column(primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    sender_badge: Mapped[str] = mapped_column(String(40))
    sender_name: Mapped[str] = mapped_column(String(80))
    sender_role: Mapped[str] = mapped_column(String(40))
    sender_zone: Mapped[str] = mapped_column(String(80))
    channel: Mapped[str] = mapped_column(String(40), default="ALL_AGENCIES")
    priority: Mapped[str] = mapped_column(String(20), default="ROUTINE")
    tagged_drain: Mapped[str | None] = mapped_column(String(30), nullable=True)
    body: Mapped[str] = mapped_column(Text)


class OfficerSession(Base):
    __tablename__ = "officer_sessions"
    token: Mapped[str] = mapped_column(String(80), primary_key=True)
    badge_id: Mapped[str] = mapped_column(String(40), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class DispatchRecord(Base):
    __tablename__ = "dispatch_records"
    id: Mapped[int] = mapped_column(primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    channel: Mapped[str] = mapped_column(String(30))  # WEBHOOK | TELEGRAM | WHATSAPP | SMS
    drain_code: Mapped[str] = mapped_column(String(30))
    target_office: Mapped[str] = mapped_column(String(160))
    status: Mapped[str] = mapped_column(String(30))
    detail: Mapped[str] = mapped_column(Text)
    handoff_url: Mapped[str | None] = mapped_column(Text, nullable=True)
