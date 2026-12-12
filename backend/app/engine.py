from .config import SIMULATOR_INTERVAL_SECONDS
from .ml_engine import ml_model


def _estimate_speed(reading, drain):
    speed = getattr(reading, "water_speed_mps", None)
    if speed is not None:
        return float(speed)
    width_m = getattr(drain, "width_cm", 80.0) / 100.0
    depth_m = max(0.08, float(reading.water_level_cm) / 100.0)
    flow_m3s = float(reading.flow_rate_lps) / 1000.0
    return flow_m3s / max(0.05, width_m * depth_m)


def assess_ml(
    current,
    previous,
    drain,
    rain_forecast_3h_mm_hr: float = 0.0,
    upstream_pressure: float = 0.0,
) -> dict:
    """
    Hybrid AI/ML + Multi-Horizon Time-Series + Explainable Hydraulic Engine.
    Calculates water speed deficit BEFORE blockage turns into urban flooding,
    predicts +15m / +30m / +60m trajectories, and attaches causal XAI drivers.
    """
    depth_cm = max(float(getattr(drain, "depth_cm", 120.0)), 1.0)
    width_cm = max(float(getattr(drain, "width_cm", 80.0)), 20.0)
    capacity_lps = max(float(getattr(drain, "capacity_lps", 40.0)), 1.0)
    elev_m = float(getattr(drain, "elevation_m", 900.0))
    slope_factor = max(0.75, min(1.35, (elev_m - 868.0) / 36.0 + 0.75))
    level_pct = min(100.0, max(0.0, float(current.water_level_cm) / depth_cm * 100.0))
    flow_lps = max(0.0, float(current.flow_rate_lps))
    flow_utilization_pct = round(min(150.0, (flow_lps / capacity_lps) * 100.0), 1)
    rain_now = max(0.0, float(current.rainfall_mm_hr))

    curr_speed = _estimate_speed(current, drain)
    if previous is not None:
        prev_speed = _estimate_speed(previous, drain)
        level_rise = float(current.water_level_cm) - float(previous.water_level_cm)
        speed_delta = curr_speed - prev_speed
        flow_drop = max(
            0.0,
            (float(previous.flow_rate_lps) - float(current.flow_rate_lps))
            / max(float(previous.flow_rate_lps), 0.1)
            * 100.0,
        )
        speed_drop = max(0.0, (prev_speed - curr_speed) / max(prev_speed, 0.1) * 100.0)
    else:
        level_rise, speed_delta, flow_drop, speed_drop = 0.0, 0.0, 0.0, 0.0

    ml_out = ml_model.predict(
        water_speed_mps=curr_speed,
        water_level_cm=float(current.water_level_cm),
        depth_cm=depth_cm,
        flow_rate_lps=float(current.flow_rate_lps),
        capacity_lps=capacity_lps,
        speed_delta_mps=speed_delta,
        level_delta_cm=level_rise,
        rainfall_mm_hr=float(current.rainfall_mm_hr),
        rain_forecast_3h_mm_hr=float(rain_forecast_3h_mm_hr),
        upstream_pressure=float(upstream_pressure),
        slope_factor=slope_factor,
    )

    # Blend ML probability with real-time hydraulic physics guardrails
    hydraulic_choke = 0.0
    if level_pct >= 35.0 and curr_speed < 0.82:
        hydraulic_choke = min(100.0, ((0.95 - curr_speed) / 0.85) * 68.0 + (level_pct - 32.0) * 0.65)
    heuristic_block = min(
        100.0,
        max(0.0, 0.42 * max(flow_drop, speed_drop) + 0.30 * max(0.0, level_rise) * 4.5 + 0.36 * hydraulic_choke),
    )

    blockage = round(min(100.0, 0.65 * ml_out["ml_blockage_prob"] + 0.35 * heuristic_block), 1)
    flood = round(
        min(
            100.0,
            max(
                ml_out["ml_flood_risk_pct"],
                0.40 * level_pct + 0.32 * blockage + 0.18 * min(100.0, float(current.rainfall_mm_hr) * 1.4),
            ),
        ),
        1,
    )
    risk_tier_10 = int(min(100, max(10, round(flood / 10.0) * 10)))

    # Align multi-step horizons cleanly with current state (monotonically bounded if choked/raining)
    horizons = ml_out["forecast_horizons"]
    if blockage >= 50.0 or upstream_pressure >= 0.4 or float(rain_forecast_3h_mm_hr) >= 28.0:
        horizons["t15"]["risk_pct"] = round(min(100.0, max(flood, horizons["t15"]["risk_pct"])), 1)
        horizons["t30"]["risk_pct"] = round(min(100.0, max(horizons["t15"]["risk_pct"], horizons["t30"]["risk_pct"])), 1)
        horizons["t60"]["risk_pct"] = round(min(100.0, max(horizons["t30"]["risk_pct"], horizons["t60"]["risk_pct"])), 1)

    time_to_overflow_min = None
    remaining_cm = max(0.0, depth_cm - float(current.water_level_cm))
    if remaining_cm <= 2.0:
        time_to_overflow_min = 0.5
    elif level_rise > 0.4 and (level_pct >= 40.0 or level_rise >= 2.0):
        rise_per_min = level_rise * (60.0 / max(SIMULATOR_INTERVAL_SECONDS, 0.5))
        eta = remaining_cm / max(rise_per_min, 0.1)
        if eta <= 45.0:
            time_to_overflow_min = round(max(0.5, eta), 1)
    elif level_pct >= 70.0 and blockage >= 50.0:
        time_to_overflow_min = round(max(1.5, (100.0 - level_pct) * 0.45), 1)

    if flood > 75.0 and upstream_pressure > 0.25:
        signature = "CRITICAL_SPILL_CASCADE"
    elif blockage >= 50.0 or (ml_out["velocity_deficit_pct"] >= 28.0 and level_pct < 75.0):
        signature = "EARLY_BLOCKAGE_DROP"
    elif float(current.rainfall_mm_hr) >= 20.0 and blockage < 40.0 and curr_speed >= 0.9:
        signature = "RAIN_SURGE_SAFE"
    else:
        signature = "CLEAN_FLOW"

    if risk_tier_10 >= 80 or level_pct >= 88.0:
        severity = "CRITICAL"
        recommended_action = "ISSUE_PUBLIC_ALERT"
    elif risk_tier_10 >= 50 or blockage >= 55.0:
        severity = "WARNING"
        recommended_action = "DISPATCH_CREW"
    elif risk_tier_10 >= 30 or blockage >= 35.0:
        severity = "WATCH"
        recommended_action = "MONITOR_CLOSELY"
    else:
        severity = "NORMAL"
        recommended_action = "NONE"

    # Flow-Based Risk Index (0-100): evaluates both choked/stagnant flow and capacity surcharge
    vel_deficit = float(ml_out["velocity_deficit_pct"])
    flow_efficiency_pct = round(
        max(5.0, min(140.0, (curr_speed / max(ml_out["expected_speed_mps"], 0.2)) * 100.0)),
        1,
    )
    choke_flow_stress = min(100.0, vel_deficit * 1.05 + max(0.0, -speed_delta) * 28.0 + flow_drop * 0.35)
    surcharge_stress = min(100.0, max(0.0, flow_utilization_pct - 50.0) * 1.55)
    depth_rain_stress = min(100.0, 0.72 * level_pct + 0.35 * min(80.0, rain_now))
    flow_risk_index = round(
        min(
            100.0,
            max(
                5.0,
                0.38 * choke_flow_stress
                + 0.24 * surcharge_stress
                + 0.23 * depth_rain_stress
                + 0.15 * blockage,
            ),
        ),
        1,
    )
    if flow_risk_index >= 75.0:
        flow_risk_grade = "CRITICAL"
    elif flow_risk_index >= 55.0:
        flow_risk_grade = "HIGH"
    elif flow_risk_index >= 35.0:
        flow_risk_grade = "MODERATE"
    else:
        flow_risk_grade = "LOW"

    if blockage >= 50.0 or (vel_deficit >= 35.0 and level_pct >= 45.0):
        flow_regime = "CHOKED_BACKFLOW"
    elif flow_utilization_pct >= 80.0:
        flow_regime = "SURCHARGE_PEAK"
    elif vel_deficit >= 16.0 or speed_delta <= -0.10 or flow_drop >= 12.0:
        flow_regime = "SLOWING_CONVEYANCE"
    else:
        flow_regime = "OPTIMAL_FLOW"

    # Potential Blockage Prediction: identifies drains likely to block NEXT, not just existing blockages
    t30_risk = float(horizons.get("t30", {}).get("risk_pct", flood))
    t60_risk = float(horizons.get("t60", {}).get("risk_pct", flood))
    future_climb = max(0.0, t60_risk - flood)
    valley_sink_factor = max(0.0, min(18.0, (905.0 - elev_m) * 0.45))
    narrow_section_factor = max(0.0, min(12.0, (105.0 - width_cm) * 0.4))
    decel_score = max(0.0, -speed_delta) * 32.0 + flow_drop * 0.38 + max(0.0, level_rise) * 3.8
    cascade_score = float(upstream_pressure) * 34.0
    storm_silt_load = min(22.0, max(rain_now, float(rain_forecast_3h_mm_hr)) * 0.32)

    raw_potential = (
        0.34 * max(blockage, vel_deficit * 1.15)
        + 0.22 * min(100.0, decel_score)
        + 0.18 * min(100.0, cascade_score + future_climb * 1.35)
        + 0.14 * min(100.0, storm_silt_load * 2.2)
        + 0.12 * min(100.0, (valley_sink_factor + narrow_section_factor) * 2.5 + level_pct * 0.35)
    )
    potential_blockage_score = round(min(100.0, max(blockage, raw_potential)), 1)

    if blockage >= 50.0:
        blockage_state = "BLOCKED_NOW"
    elif potential_blockage_score >= 50.0:
        blockage_state = "HIGH_POTENTIAL"
    elif potential_blockage_score >= 28.0:
        blockage_state = "MODERATE_POTENTIAL"
    else:
        blockage_state = "LOW_POTENTIAL"

    potential_reasons = []
    if blockage >= 50.0:
        potential_reasons.append(f"Active blockage detected ({blockage:.0f}% obstruction)")
    if vel_deficit >= 12.0:
        potential_reasons.append(f"Velocity deficit {vel_deficit:.0f}% ({curr_speed:.2f} vs {ml_out['expected_speed_mps']:.2f} m/s)")
    if speed_delta <= -0.06 or flow_drop >= 10.0:
        potential_reasons.append(f"Decelerating flow ({speed_delta:+.2f} m/s, {flow_drop:.0f}% drop)")
    if upstream_pressure >= 0.25:
        potential_reasons.append(f"Upstream debris/spill cascade pressure ({upstream_pressure:.2f})")
    if future_climb >= 8.0 or t60_risk >= 45.0:
        potential_reasons.append(f"+60m risk climbing to {t60_risk:.0f}% (storm load {rain_forecast_3h_mm_hr:.0f} mm/h)")
    if valley_sink_factor >= 6.0:
        potential_reasons.append(f"Low-lying valley silt trap ({elev_m:.0f}m elevation)")
    elif narrow_section_factor >= 4.0:
        potential_reasons.append(f"Narrow culvert throat ({width_cm:.0f}cm width)")
    if not potential_reasons:
        potential_reasons.append("Clear open-channel flow with low debris accumulation risk")

    reasons = []
    if blockage >= 50.0:
        reasons.append(
            f"ML predicted {blockage:.0f}% blockage (speed {curr_speed:.2f} vs expected {ml_out['expected_speed_mps']:.2f} m/s)"
        )
    elif ml_out["velocity_deficit_pct"] >= 20.0:
        reasons.append(f"water speed {ml_out['velocity_deficit_pct']:.0f}% below normal velocity")
    if level_pct >= 70.0:
        reasons.append(f"drain at {level_pct:.0f}% depth")
    if float(current.rainfall_mm_hr) >= 25.0:
        reasons.append(f"heavy rainfall ({current.rainfall_mm_hr:.0f} mm/hr)")
    if time_to_overflow_min is not None and severity in ("WARNING", "CRITICAL"):
        reasons.append(f"est. {time_to_overflow_min:.1f} min to overflow")
    if not reasons:
        reasons.append("ML hydraulic model confirms free-flowing stormwater")

    return {
        "blockage_score": blockage,
        "flood_risk_score": flood,
        "risk_tier_10": risk_tier_10,
        "expected_speed_mps": ml_out["expected_speed_mps"],
        "velocity_deficit_pct": ml_out["velocity_deficit_pct"],
        "flow_risk_index": flow_risk_index,
        "flow_risk_grade": flow_risk_grade,
        "flow_utilization_pct": flow_utilization_pct,
        "flow_efficiency_pct": flow_efficiency_pct,
        "flow_regime": flow_regime,
        "potential_blockage_score": potential_blockage_score,
        "blockage_state": blockage_state,
        "potential_blockage_reasons": potential_reasons,
        "engineer_solution": build_engineer_solution(
            drain_name=getattr(drain, "name", "Stormwater Corridor"),
            drain_code=getattr(drain, "code", "CORRIDOR"),
            blockage_state=blockage_state,
            flow_regime=flow_regime,
            severity=severity,
            expected_speed_mps=ml_out["expected_speed_mps"],
            curr_speed_mps=curr_speed,
            level_pct=level_pct,
            flow_risk_index=flow_risk_index,
            t30_risk=t30_risk,
            potential_reasons=potential_reasons,
        ),
        "severity": severity,
        "signature": signature,
        "time_to_overflow_min": time_to_overflow_min,
        "recommended_action": recommended_action,
        "explanation": "; ".join(reasons),
        "forecast_horizons": horizons,
        "xai_drivers": ml_out["xai_drivers"],
    }


def build_engineer_solution(
    drain_name: str,
    drain_code: str,
    blockage_state: str,
    flow_regime: str,
    severity: str,
    expected_speed_mps: float,
    curr_speed_mps: float,
    level_pct: float,
    flow_risk_index: float = 10.0,
    t30_risk: float = 10.0,
    potential_reasons: list[str] | None = None,
) -> dict:
    """Generate actionable field-engineer solution SOP and required equipment for the drain state."""
    if blockage_state == "BLOCKED_NOW" or flow_regime == "CHOKED_BACKFLOW":
        priority = "IMMEDIATE" if severity == "CRITICAL" else "HIGH"
        title = "Deploy Hydro-Jetting & Clear Culvert Throat"
        equipment = ["High-Pressure Hydro-Jetter", "Silt Grabber / Rake", "Relief Gate Key", "Traffic Cones"]
        steps = [
            f"1. Open upstream relief diversion gate at {drain_code} to drop headwater ({level_pct:.0f}% depth).",
            f"2. Jet & clear debris/silt choke at {drain_name} until flow velocity recovers from {curr_speed_mps:.2f} to >= {expected_speed_mps:.2f} m/s.",
            "3. Inspect downstream grating and upload post-cleanup verification photo.",
        ]
    elif blockage_state in ("HIGH_POTENTIAL", "MODERATE_POTENTIAL") or flow_regime == "SLOWING_CONVEYANCE":
        priority = "PREVENTIVE_URGENT" if blockage_state == "HIGH_POTENTIAL" else "PREVENTIVE_WATCH"
        title = "Preventive Trash-Rack Clearing & Silt Trap Flush"
        equipment = ["Desilting Crew (3-person)", "Trash-Rack Rake", "Portable Dewatering Pump"]
        steps = [
            f"1. Clear upstream inlet screen & silt trap at {drain_name} before debris solidifies.",
            f"2. Pre-open relief bypass if depth climbs past 60% (currently {level_pct:.0f}%).",
            f"3. Monitor speed recovery toward {expected_speed_mps:.2f} m/s ({(potential_reasons or ['Velocity dip'])[0]}).",
        ]
    elif flow_regime == "SURCHARGE_PEAK" or severity in ("WARNING", "CRITICAL") or level_pct >= 65.0:
        priority = "HIGH" if severity == "CRITICAL" else "PREVENTIVE_URGENT"
        title = "Open Spillway Bypass & Storm-Inlet Clearing"
        equipment = ["Mobile Dewatering Pump", "Inlet Clearing Crew", "Barricades"]
        steps = [
            f"1. Open downstream spillway / relief gate to shave peak storm load at {drain_code}.",
            f"2. Clear surface inlet grates at {drain_name} ({level_pct:.0f}% depth, {curr_speed_mps:.2f} m/s) & stage bypass pump.",
            "3. Coordinate with BBMP traffic cell if chamber depth exceeds 85%.",
        ]
    elif flow_risk_index >= 35.0 or t30_risk >= 45.0 or severity == "WATCH":
        priority = "PREVENTIVE_WATCH"
        title = "Preventive Inlet Screen Check & Pre-Surge Readiness"
        equipment = ["Ward Inspection Crew", "Trash-Rack Rake"]
        steps = [
            f"1. Inspect and clear inlet grates at {drain_name} ahead of +30m surge ({t30_risk:.0f}% forecast risk).",
            f"2. Verify free-flow discharge ({curr_speed_mps:.2f} m/s) and keep relief bypass ready.",
        ]
    else:
        priority = "ROUTINE"
        title = "Routine Telemetry Patrol — No Intervention Needed"
        equipment = ["Standard Inspection Kit"]
        steps = [
            f"1. Maintain normal automated sensor watch on {drain_name} ({curr_speed_mps:.2f} m/s).",
            "2. Keep upstream grating clear during routine ward round.",
        ]

    return {
        "priority": priority,
        "title": title,
        "equipment": equipment,
        "steps": steps,
        "target_velocity_mps": round(float(expected_speed_mps), 2),
    }


def assess(current, previous, drain):
    res = assess_ml(current, previous, drain)
    return (
        res["blockage_score"],
        res["flood_risk_score"],
        res["severity"],
        res["time_to_overflow_min"],
        res["recommended_action"],
        res["explanation"],
    )
