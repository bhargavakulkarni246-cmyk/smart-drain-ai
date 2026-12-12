import hashlib
from sqlalchemy import select
from .database import SessionLocal
from .models import Drain, Reading, Assessment, Alert, AuthorityLog, Officer, OfficerMessage
from .engine import assess_ml

SEED_DRAINS = [
    ("BSG-01", "BMSCE Main Gate Culvert", "Bull Temple Rd", "Basavanagudi", 12.9415, 77.5659, 130.0, 85.0, 38.0, 918.0, "BSG-02"),
    ("BSG-02", "Gandhi Bazaar Main Drain", "Gandhi Bazaar", "Basavanagudi", 12.9435, 77.5732, 120.0, 80.0, 45.0, 906.5, "BSG-03"),
    ("BSG-03", "Lalbagh West Gate Trunk", "Lalbagh West Gate", "Basavanagudi", 12.9462, 77.5802, 150.0, 110.0, 65.0, 901.0, "BLR-05"),
    ("BLR-04", "Majestic / KR Market Underpass", "Majestic & KR Market", "Central Bengaluru", 12.9634, 77.5756, 140.0, 100.0, 58.0, 905.0, "BLR-05"),
    ("BLR-05", "Shantinagar Stormwater Valley", "Shantinagar", "Central Bengaluru", 12.9550, 77.5960, 165.0, 130.0, 78.0, 895.0, "BLR-07"),
    ("BLR-06", "Malleshwaram / Sankey Tank Drain", "Malleshwaram", "North-West Bengaluru", 13.0068, 77.5692, 125.0, 85.0, 44.0, 922.0, "BLR-04"),
    ("BLR-07", "Koramangala 4th Block / Ejipura Canal", "Koramangala", "South-East Bengaluru", 12.9352, 77.6245, 160.0, 140.0, 82.0, 889.0, "BLR-08"),
    ("BLR-08", "Silk Board Junction Culvert", "Silk Board / HSR", "South-East Bengaluru", 12.9177, 77.6238, 150.0, 120.0, 70.0, 886.0, "BLR-09"),
    ("BLR-09", "Bellandur / Ecospace ORR Spillway", "Bellandur & Ecospace", "East / ORR", 12.9279, 77.6762, 180.0, 160.0, 95.0, 878.0, None),
    ("BLR-10", "Indiranagar 100ft Rd Drain", "Indiranagar", "East Bengaluru", 12.9784, 77.6408, 130.0, 90.0, 48.0, 904.0, "BLR-09"),
    ("BLR-11", "Whitefield / ITPL Main Drain", "Whitefield", "East / ORR", 12.9850, 77.7366, 145.0, 110.0, 62.0, 892.0, None),
    ("BLR-12", "Hebbal Flyover Valley Outfall", "Hebbal", "North Bengaluru", 13.0358, 77.5970, 175.0, 150.0, 90.0, 888.0, None),
    ("BLR-13", "Jayanagar 4th Block / South End Drain", "Jayanagar", "South Bengaluru", 12.9298, 77.5835, 135.0, 95.0, 52.0, 902.0, "BLR-14"),
    ("BLR-14", "BTM Layout / Madiwala Lake Channel", "BTM & Madiwala", "South Bengaluru", 12.9166, 77.6101, 155.0, 125.0, 72.0, 887.5, "BLR-08"),
    ("BLR-15", "Vidhana Soudha / Cubbon Ridge Drain", "Vidhana Soudha", "Central Bengaluru", 12.9794, 77.5912, 140.0, 100.0, 60.0, 912.0, "BLR-05"),
    ("BLR-16", "Shivajinagar / Ulsoor Lake Feeder", "Shivajinagar & Ulsoor", "Central / East", 12.9838, 77.6145, 145.0, 105.0, 58.0, 906.0, "BLR-10"),
    ("BLR-17", "Marathahalli Bridge / Varthur Canal", "Marathahalli", "East / ORR", 12.9569, 77.7011, 170.0, 140.0, 85.0, 882.0, "BLR-09"),
    ("BLR-18", "Manyata Tech Park / Nagawara Drain", "Manyata & Nagawara", "North Bengaluru", 13.0456, 77.6203, 165.0, 145.0, 80.0, 889.0, "BLR-12"),
    ("BLR-19", "Yelahanka / Kogilu Cross Channel", "Yelahanka", "North Bengaluru", 13.1007, 77.5963, 155.0, 120.0, 68.0, 901.0, "BLR-12"),
    ("BLR-20", "Nayandahalli / Mysore Rd Vrishabhavathi", "Nayandahalli & Kengeri", "West Bengaluru", 12.9424, 77.5234, 185.0, 160.0, 98.0, 868.0, None),
]


def hash_pin(pin: str) -> str:
    return hashlib.sha256(f"smartdrain-bbmp:{pin}".encode("utf-8")).hexdigest()


SEED_OFFICERS = [
    ("BBMP-CMD-01", "User 1", "CONTROL_COMMAND", "Central Control (1533)", "1533", "ISSUE_ALERT,DISPATCH_CREW,VERIFY_CLEANUP,SIMULATE"),
    ("SWD-SOUTH-154", "User 2", "SWD_ENGINEER", "South Zone SWD", "1540", "DISPATCH_CREW,VERIFY_CLEANUP,ISSUE_ALERT"),
    ("SWD-BMM-174", "User 3", "SWD_ENGINEER", "Bommanahalli & ORR", "1740", "DISPATCH_CREW,VERIFY_CLEANUP"),
    ("BTP-FLOOD-09", "User 4", "TRAFFIC_LIAISON", "North & West SWD", "1120", "ISSUE_ALERT,DISPATCH_CREW"),
]


def seed():
    with SessionLocal() as db:
        # Seed Officers if empty, or replace any legacy personal names with User 1..4
        if not db.scalar(select(Officer.id).limit(1)):
            for badge, name, role, zone, pin, perms in SEED_OFFICERS:
                db.add(
                    Officer(
                        badge_id=badge,
                        name=name,
                        role=role,
                        zone=zone,
                        pin_hash=hash_pin(pin),
                        permissions=perms,
                        is_online=(badge == "BBMP-CMD-01"),
                    )
                )
            db.add(
                OfficerMessage(
                    sender_badge="BBMP-CMD-01",
                    sender_name="User 1",
                    sender_role="CONTROL_COMMAND",
                    sender_zone="Central Control (1533)",
                    channel="ALL_AGENCIES",
                    priority="ROUTINE",
                    body="Bengaluru Flood Command active. All city zones monitoring stormwater drains.",
                )
            )
            db.commit()
        else:
            name_map = {badge: name for badge, name, *_ in SEED_OFFICERS}
            for off in db.scalars(select(Officer)).all():
                if off.badge_id in name_map and off.name != name_map[off.badge_id]:
                    off.name = name_map[off.badge_id]
            db.commit()

        existing_codes = set(db.scalars(select(Drain.code)).all())
        if existing_codes == {row[0] for row in SEED_DRAINS}:
            return

        if existing_codes:
            db.query(Alert).delete()
            db.query(Assessment).delete()
            db.query(Reading).delete()
            db.query(Drain).delete()
            db.commit()

        created_drains = []
        for code, name, zone, region, lat, lon, depth, width, cap, elev, downstream in SEED_DRAINS:
            drain = Drain(
                code=code,
                name=name,
                zone=zone,
                region=region,
                latitude=lat,
                longitude=lon,
                depth_cm=depth,
                width_cm=width,
                capacity_lps=cap,
                elevation_m=elev,
                downstream_code=downstream,
            )
            db.add(drain)
            created_drains.append(drain)
        db.commit()

        for idx, drain in enumerate(created_drains):
            db.refresh(drain)
            base_level = round(22.0 + (idx % 4) * 3.0, 1)
            base_flow = round(drain.capacity_lps * 0.42, 1)
            base_speed = round(1.40 + (idx % 3) * 0.12, 2)
            reading = Reading(
                drain_id=drain.id,
                water_level_cm=base_level,
                flow_rate_lps=base_flow,
                water_speed_mps=base_speed,
                rainfall_mm_hr=3.5,
            )
            db.add(reading)
            db.flush()
            res = assess_ml(reading, None, drain)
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

        if not db.scalar(select(AuthorityLog.id).limit(1)):
            db.add(
                AuthorityLog(
                    officer="BBMP Flood Cell",
                    drain_code="CITY-WIDE",
                    zone="Bengaluru",
                    action="SYSTEM_STANDBY",
                    note="SmartDrain AI solution online. Multi-officer security & citizen verification active.",
                )
            )
        db.commit()
