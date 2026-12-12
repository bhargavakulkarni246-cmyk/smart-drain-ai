import math

# Authentic BBMP Zonal & Stormwater Drain (SWD) Authority Directory (Bengaluru)
BBMP_OFFICES = [
    {
        "id": "BBMP-SOUTH-154",
        "office_name": "BBMP South Zone — Basavanagudi Ward 154 SWD Office",
        "zone": "South Zone",
        "ward": "Ward 154 (Basavanagudi)",
        "authority_to_reach": "Assistant Executive Engineer (SWD - South) & Ward 154 Engineer",
        "phone": "080-2656 6362",
        "whatsapp": "+91 94806 85704",
        "helpline": "1533",
        "latitude": 12.9428,
        "longitude": 77.5715,
    },
    {
        "id": "BBMP-SOUTH-KRM",
        "office_name": "BBMP South Zone — Koramangala SWD Sub-Division",
        "zone": "South Zone",
        "ward": "Ward 151 (Koramangala)",
        "authority_to_reach": "Executive Engineer (SWD - Koramangala Valley)",
        "phone": "080-2656 6703",
        "whatsapp": "+91 94806 85704",
        "helpline": "1533",
        "latitude": 12.9345,
        "longitude": 77.6210,
    },
    {
        "id": "BBMP-EAST-IND",
        "office_name": "BBMP East Zone — Central & Indiranagar SWD Control",
        "zone": "East Zone",
        "ward": "Ward 80 (Hoysala Nagar / Indiranagar)",
        "authority_to_reach": "Zonal Chief Engineer (East) & AEE Stormwater",
        "phone": "080-2297 5803",
        "whatsapp": "+91 94806 85702",
        "helpline": "1533",
        "latitude": 12.9685,
        "longitude": 77.6285,
    },
    {
        "id": "BBMP-WEST-MLM",
        "office_name": "BBMP West Zone — Malleshwaram SWD Sub-Division",
        "zone": "West Zone",
        "ward": "Ward 45 (Malleshwaram)",
        "authority_to_reach": "Assistant Executive Engineer (SWD - West)",
        "phone": "080-2356 1692",
        "whatsapp": "+91 94806 85703",
        "helpline": "1533",
        "latitude": 13.0040,
        "longitude": 77.5705,
    },
    {
        "id": "BBMP-BMM-HSR",
        "office_name": "BBMP Bommanahalli Zone — Silk Board / HSR SWD Office",
        "zone": "Bommanahalli Zone",
        "ward": "Ward 174 (HSR Layout)",
        "authority_to_reach": "Executive Engineer (SWD - Bommanahalli) & Traffic Flood Cell",
        "phone": "080-2573 5642",
        "whatsapp": "+91 94806 85707",
        "helpline": "1533",
        "latitude": 12.9165,
        "longitude": 77.6265,
    },
    {
        "id": "BBMP-MDP-ORR",
        "office_name": "BBMP Mahadevapura Zone — ORR / Whitefield SWD Control",
        "zone": "Mahadevapura Zone",
        "ward": "Ward 84 (Bellandur / Whitefield)",
        "authority_to_reach": "Joint Commissioner (Mahadevapura) & EE SWD Lakes",
        "phone": "080-2851 2300",
        "whatsapp": "+91 94806 85706",
        "helpline": "1533",
        "latitude": 12.9520,
        "longitude": 77.7020,
    },
    {
        "id": "BBMP-YLK-HBL",
        "office_name": "BBMP Yelahanka Zone — Hebbal / Nagawara SWD Office",
        "zone": "Yelahanka Zone",
        "ward": "Ward 21 (Hebbal / Nagawara)",
        "authority_to_reach": "Assistant Executive Engineer (SWD - Yelahanka)",
        "phone": "080-2363 6671",
        "whatsapp": "+91 94806 85705",
        "helpline": "1533",
        "latitude": 13.0380,
        "longitude": 77.5960,
    },
    {
        "id": "BBMP-RRN-KNG",
        "office_name": "BBMP RR Nagar Zone — Nayandahalli & Mysore Rd SWD Office",
        "zone": "RR Nagar Zone",
        "ward": "Ward 131 (Nayandahalli / RR Nagar)",
        "authority_to_reach": "Executive Engineer (SWD - Vrishabhavathi Valley)",
        "phone": "080-2860 0954",
        "whatsapp": "+91 94806 85708",
        "helpline": "1533",
        "latitude": 12.9365,
        "longitude": 77.5190,
    },
    {
        "id": "BBMP-CENT-HUD",
        "office_name": "BBMP Central Control — Hudson Circle Head Office (1533)",
        "zone": "Central Zone",
        "ward": "Ward 111 (Shanthala Nagar / Vidhana Soudha)",
        "authority_to_reach": "Chief Engineer (SWD Central) & Control Room (1533)",
        "phone": "080-2266 0000",
        "whatsapp": "+91 94806 85700",
        "helpline": "1533",
        "latitude": 12.9665,
        "longitude": 77.5872,
    },
]

RISK_MATRIX_LEVELS = [
    {"pct": 10, "band": "NORMAL", "action": "Routine automated telemetry logging", "authority": "Automated Sensor Grid"},
    {"pct": 20, "band": "NORMAL", "action": "Normal stormwater conveyance", "authority": "Automated Sensor Grid"},
    {"pct": 30, "band": "WATCH", "action": "Velocity dip noticed — pre-check scheduled", "authority": "Ward Junior Engineer (JE)"},
    {"pct": 40, "band": "WATCH", "action": "Early silt/debris drag — inspect upstream grating", "authority": "Ward Junior Engineer (JE)"},
    {"pct": 50, "band": "EARLY_WARNING", "action": "Pre-blockage alert popup -> notify nearest BBMP SWD", "authority": "Nearest BBMP AEE (SWD)"},
    {"pct": 60, "band": "EARLY_WARNING", "action": "Confirmed obstruction forming — dispatch desilting crew", "authority": "Nearest BBMP AEE (SWD)"},
    {"pct": 70, "band": "HIGH_RISK", "action": "High backup risk — deploy jetting truck & relief gate", "authority": "BBMP Executive Engineer (SWD)"},
    {"pct": 80, "band": "HIGH_RISK", "action": "Severe chokage — barricade low-lying road & pump out", "authority": "BBMP Zonal Control Room"},
    {"pct": 90, "band": "CRITICAL", "action": "Imminent urban flooding — issue public flood warning", "authority": "BBMP Central Control (1533) & Traffic"},
    {"pct": 100, "band": "CRITICAL", "action": "Surface overflow emergency — rescue & emergency pumps", "authority": "BBMP Commissioner & NDRF/SDRF (112)"},
]


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return round(2 * r * math.asin(math.sqrt(a)), 2)


def calculate_response_metrics(
    distance_km: float,
    severity: str = "WARNING",
    rainfall_mm_hr: float = 0.0,
) -> dict:
    """
    Calculate BBMP alert dispatch SLA and estimated field crew arrival response time (minutes)
    using Haversine road-adjusted distance, mobilization buffer, and monsoon traffic drag.
    """
    sev = (severity or "WARNING").upper()
    # Bengaluru road factor (~1.38x straight-line distance) and monsoon traffic speed (18-26 km/h)
    road_km = max(0.3, float(distance_km) * 1.38)
    rain_drag = min(0.35, max(0.0, float(rainfall_mm_hr) / 140.0))
    effective_speed_kmh = (25.0 if sev == "CRITICAL" else 21.0) * (1.0 - rain_drag)
    mobilization_min = 2.5 if sev == "CRITICAL" else 4.0
    travel_min = (road_km / max(10.0, effective_speed_kmh)) * 60.0
    eta_min = round(mobilization_min + travel_min, 1)
    sla_target_min = 15.0 if sev == "CRITICAL" else 25.0 if sev == "WARNING" else 40.0
    return {
        "road_distance_km": round(road_km, 2),
        "estimated_arrival_min": eta_min,
        "sla_target_min": sla_target_min,
        "sla_status": "WITHIN_SLA" if eta_min <= sla_target_min else "TRAFFIC_EXTENDED",
    }


def find_nearest_bbmp(
    lat: float,
    lon: float,
    risk_pct: int = 50,
    rainfall_mm_hr: float = 0.0,
) -> dict:
    best = None
    best_dist = 1e9
    for office in BBMP_OFFICES:
        d = haversine_km(lat, lon, office["latitude"], office["longitude"])
        if d < best_dist:
            best_dist = d
            best = office
    tier = next((row for row in RISK_MATRIX_LEVELS if row["pct"] >= risk_pct), RISK_MATRIX_LEVELS[-1])
    sev = "CRITICAL" if risk_pct > 75 else "WARNING" if risk_pct > 40 else "NORMAL"
    resp_metrics = calculate_response_metrics(best_dist, sev, rainfall_mm_hr)
    return {
        **best,
        "distance_km": best_dist,
        **resp_metrics,
        "central_helpline": "080-2266 0000",
        "toll_free": "1533",
        "escalation_authority": tier["authority"],
        "recommended_protocol": tier["action"],
    }
