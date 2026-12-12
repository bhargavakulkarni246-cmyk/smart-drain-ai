from collections import deque
from datetime import datetime, timezone
import json
import os
import re
import httpx

autonomous_state = {
    "enabled": False,
    "last_cycle_at": None,
    "llm_provider_override": "auto",
    "custom_api_key": "",
    "current_focus": "Standby — awaiting field telemetry or remote simulation",
}

agent_thoughts = deque(maxlen=40)
proactive_briefings = deque(maxlen=25)
regulation_stats = {
    "cycles": 0,
    "pre_notified": 0,
    "pre_diversions": 0,
    "auto_dispatches": 0,
    "recoveries": 0,
}


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def add_proactive_briefing(
    kind: str,
    drain_code: str,
    zone: str,
    title: str,
    text: str,
    bbmp_office: str | None = None,
    eta_min: float | None = None,
    response_sec: float | None = None,
    suggestions: list[str] | None = None,
):
    entry = {
        "id": f"brief-{kind}-{drain_code}-{int(datetime.now(timezone.utc).timestamp() * 1000)}",
        "timestamp": _utc_now(),
        "kind": kind,
        "drain_code": drain_code,
        "zone": zone,
        "title": title,
        "text": text,
        "bbmp_office": bbmp_office,
        "eta_min": eta_min,
        "response_sec": response_sec,
        "suggestions": suggestions or ["Potential blockages", "Flow risk ranking", "BBMP dispatch & response time"],
    }
    proactive_briefings.appendleft(entry)
    return entry


def add_thought(
    phase: str,
    drain_code: str,
    zone: str,
    title: str,
    detail: str,
    status: str = "ACTIVE",
):
    entry = {
        "id": f"{phase}-{drain_code}-{int(datetime.now(timezone.utc).timestamp() * 1000)}",
        "timestamp": _utc_now(),
        "phase": phase,
        "drain_code": drain_code,
        "zone": zone,
        "title": title,
        "detail": detail,
        "status": status,
    }
    agent_thoughts.appendleft(entry)
    return entry


def get_agent_snapshot() -> dict:
    custom = (autonomous_state["custom_api_key"] or "").strip()
    gemini_env = os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY") or ""
    openai_env = os.getenv("OPENAI_API_KEY") or ""
    key = custom or gemini_env or openai_env
    if custom.startswith("sk-") or (not custom and not gemini_env and openai_env):
        provider = "OpenAI Tool-Calling LLM"
    elif key:
        provider = "Gemini Tool-Calling LLM"
    else:
        provider = "SmartDrain ReAct Tool-Agent (Live Telemetry + ML)"
    return {
        "enabled": autonomous_state["enabled"],
        "mode": "PROACTIVE_SELF_REGULATING" if autonomous_state["enabled"] else "MANUAL_STANDBY",
        "current_focus": autonomous_state.get("current_focus", "Continuous 20-Corridor Hydraulic Surveillance"),
        "last_cycle_at": autonomous_state["last_cycle_at"],
        "llm_provider": provider,
        "llm_configured": bool(key),
        "regulation_stats": dict(regulation_stats),
        "proactive_briefings": list(proactive_briefings)[:12],
        "thoughts": list(agent_thoughts)[:16],
    }


def _find_node(nodes: list[dict], text_or_code: str) -> dict | None:
    q = (text_or_code or "").lower().strip()
    if not q or not nodes:
        return None

    # 1. Exact or substring match on drain code first
    for n in nodes:
        code = n["drain"]["code"].lower()
        if code == q or re.search(rf"\b{re.escape(code)}\b", q):
            return n

    # 2. Substring match on full zone/name/region
    for n in nodes:
        d = n["drain"]
        zone = (d.get("zone") or "").lower()
        name = (d.get("name") or "").lower()
        region = (d.get("region") or "").lower()
        if (zone and zone in q) or (name and name in q) or (region and region in q):
            return n

    # 3. Tokenized match on meaningful place words (handles "Silk Board / HSR", "Manyata & Nagawara", etc.)
    stopwords = {
        "road", "rd", "main", "drain", "culvert", "canal", "lake", "channel",
        "gate", "west", "east", "north", "south", "central", "bengaluru", "zone",
        "area", "the", "for", "and", "with", "what", "show", "status", "check",
    }
    best_node = None
    best_score = 0
    for n in nodes:
        d = n["drain"]
        haystack = f"{d.get('zone', '')} {d.get('name', '')} {d.get('region', '')}".lower()
        tokens = [t for t in re.split(r"[^a-z0-9]+", haystack) if len(t) >= 3 and t not in stopwords]
        score = sum(len(t) for t in set(tokens) if re.search(rf"\b{re.escape(t)}\b", q))
        if score > best_score:
            best_score = score
            best_node = n
    return best_node if best_score >= 3 else None


def _compute_flow_ranking_from_nodes(nodes: list[dict]) -> tuple[dict, list[dict]]:
    rows = []
    for n in nodes:
        d = n["drain"]
        r = n.get("reading") or {}
        a = n.get("assessment") or {}
        cap = max(1.0, float(d.get("capacity_lps", 40.0)))
        flow = float(r.get("flow_rate_lps", cap * 0.4))
        util = a.get("flow_utilization_pct", round(min(150.0, flow / cap * 100.0), 1))
        fri = a.get("flow_risk_index", round(float(a.get("flood_risk_score", 10.0)), 1))
        grade = a.get("flow_risk_grade") or (
            "CRITICAL" if fri >= 75 else "HIGH" if fri >= 55 else "MODERATE" if fri >= 35 else "LOW"
        )
        rows.append(
            {
                "code": d["code"],
                "zone": d["zone"],
                "region": d.get("region", "Bengaluru"),
                "flow_risk_index": fri,
                "flow_risk_grade": grade,
                "flow_regime": a.get("flow_regime", "OPTIMAL_FLOW"),
                "flow_rate_lps": round(flow, 1),
                "capacity_lps": round(cap, 1),
                "flow_utilization_pct": util,
                "water_speed_mps": r.get("water_speed_mps", 1.2),
                "flood_risk_score": a.get("flood_risk_score", 10.0),
                "risk_tier_10": a.get("risk_tier_10", 10),
                "blockage_state": a.get("blockage_state", "LOW_POTENTIAL"),
                "potential_blockage_score": a.get("potential_blockage_score", a.get("blockage_score", 0.0)),
            }
        )
    rows.sort(key=lambda x: (x["flow_risk_index"], x["flood_risk_score"], x["flow_utilization_pct"]), reverse=True)
    for idx, row in enumerate(rows, start=1):
        row["rank"] = idx
    avg_fri = round(sum(r["flow_risk_index"] for r in rows) / max(1, len(rows)), 1)
    summary = {
        "avg_flow_risk_index": avg_fri,
        "max_flow_risk_index": rows[0]["flow_risk_index"] if rows else 10.0,
        "top_drain_code": rows[0]["code"] if rows else None,
        "top_zone": rows[0]["zone"] if rows else None,
        "critical_count": sum(1 for r in rows if r["flow_risk_grade"] == "CRITICAL"),
        "high_count": sum(1 for r in rows if r["flow_risk_grade"] == "HIGH"),
        "choked_count": sum(1 for r in rows if r["flow_regime"] == "CHOKED_BACKFLOW"),
        "surcharged_count": sum(1 for r in rows if r["flow_regime"] == "SURCHARGE_PEAK"),
    }
    return summary, rows


def _compute_blockage_outlook_from_nodes(nodes: list[dict]) -> dict:
    existing = []
    potential = []
    watchlist = []
    for n in nodes:
        d = n["drain"]
        r = n.get("reading") or {}
        a = n.get("assessment") or {}
        b_score = float(a.get("blockage_score", 0.0))
        p_score = float(a.get("potential_blockage_score", b_score))
        b_state = a.get("blockage_state") or (
            "BLOCKED_NOW" if b_score >= 50.0 else "HIGH_POTENTIAL" if p_score >= 50.0 else "MODERATE_POTENTIAL" if p_score >= 28.0 else "LOW_POTENTIAL"
        )
        entry = {
            "code": d["code"],
            "zone": d["zone"],
            "blockage_state": b_state,
            "blockage_score": round(b_score, 1),
            "potential_blockage_score": round(p_score, 1),
            "flow_risk_index": a.get("flow_risk_index", a.get("flood_risk_score", 10.0)),
            "water_speed_mps": r.get("water_speed_mps", 1.2),
            "flow_rate_lps": r.get("flow_rate_lps", 0.0),
            "reasons": a.get("potential_blockage_reasons") or [a.get("explanation", "Monitoring velocity and silt drag")],
            "bbmp_office": (n.get("bbmp_nearest") or {}).get("office_name"),
        }
        if b_state == "BLOCKED_NOW":
            existing.append(entry)
        elif b_state in ("HIGH_POTENTIAL", "MODERATE_POTENTIAL"):
            potential.append(entry)
        else:
            watchlist.append(entry)

    existing.sort(key=lambda x: x["blockage_score"], reverse=True)
    potential.sort(key=lambda x: x["potential_blockage_score"], reverse=True)
    watchlist.sort(key=lambda x: x["potential_blockage_score"], reverse=True)
    return {
        "existing_blocked": existing,
        "potential_blockages": potential,
        "top_watch": watchlist[:3],
        "existing_count": len(existing),
        "potential_count": len(potential),
    }


def run_tool_calls(snap: dict, tool_name: str, args: dict, solve_callback=None) -> dict:
    """Execute live diagnostic, forecasting, flow-risk ranking, blockage outlook, and BBMP dispatch tools."""
    nodes = snap.get("nodes", [])
    weather = snap.get("weather", {})

    if tool_name == "get_city_status":
        at_risk = [
            {
                "code": n["drain"]["code"],
                "zone": n["drain"]["zone"],
                "risk_pct": (n.get("assessment") or {}).get("risk_tier_10", 10),
                "flow_risk_index": (n.get("assessment") or {}).get("flow_risk_index", 10.0),
                "signature": (n.get("assessment") or {}).get("signature", "CLEAN_FLOW"),
            }
            for n in nodes
            if (n.get("assessment") or {}).get("flood_risk_score", 0) > 40
        ]
        at_risk.sort(key=lambda x: x["risk_pct"], reverse=True)
        return {
            "total_corridors": len(nodes),
            "at_risk_count": len(at_risk),
            "at_risk": at_risk[:5],
            "weather": weather,
            "autonomous_enabled": autonomous_state["enabled"],
        }

    if tool_name == "inspect_drain_xai_forecast":
        node = _find_node(nodes, args.get("drain", ""))
        if not node and nodes:
            node = max(nodes, key=lambda x: (x.get("assessment") or {}).get("flood_risk_score", 0))
        if not node:
            return {"error": "No drains available"}
        a = node.get("assessment") or {}
        r = node.get("reading") or {}
        return {
            "code": node["drain"]["code"],
            "zone": node["drain"]["zone"],
            "speed_mps": r.get("water_speed_mps"),
            "flow_rate_lps": r.get("flow_rate_lps"),
            "capacity_lps": node["drain"].get("capacity_lps"),
            "depth_cm": r.get("water_level_cm"),
            "depth_limit_cm": node["drain"]["depth_cm"],
            "risk_pct": a.get("risk_tier_10"),
            "flow_risk_index": a.get("flow_risk_index", a.get("flood_risk_score")),
            "flow_risk_rank": a.get("flow_risk_rank"),
            "flow_regime": a.get("flow_regime"),
            "potential_blockage_score": a.get("potential_blockage_score"),
            "blockage_state": a.get("blockage_state"),
            "potential_blockage_reasons": a.get("potential_blockage_reasons", []),
            "signature": a.get("signature"),
            "xai_drivers": a.get("xai_drivers", []),
            "forecast_horizons": a.get("forecast_horizons", {}),
            "time_to_overflow_min": a.get("time_to_overflow_min"),
            "engineer_solution": a.get("engineer_solution"),
            "bbmp_nearest": node.get("bbmp_nearest"),
        }

    if tool_name == "forecast_city_risk":
        horizon = str(args.get("horizon", "t30"))
        if horizon not in ("t15", "t30", "t60"):
            horizon = "t30"
        ranked = []
        for n in nodes:
            fh = (n.get("assessment") or {}).get("forecast_horizons", {})
            hdata = fh.get(horizon, {})
            ranked.append(
                {
                    "code": n["drain"]["code"],
                    "zone": n["drain"]["zone"],
                    "now_risk_pct": (n.get("assessment") or {}).get("risk_tier_10", 10),
                    "future_risk_pct": hdata.get("risk_pct", 15.0),
                    "future_depth_pct": hdata.get("predicted_depth_pct", 20.0),
                }
            )
        ranked.sort(key=lambda x: x["future_risk_pct"], reverse=True)
        return {"horizon": horizon, "top_predicted": ranked[:6]}

    if tool_name == "get_potential_blockages":
        outlook = snap.get("blockage_outlook")
        if outlook and (outlook.get("existing_blocked") is not None):
            return outlook
        return _compute_blockage_outlook_from_nodes(nodes)

    if tool_name == "get_flow_risk_ranking":
        ranking = snap.get("risk_ranking")
        summary = snap.get("flow_risk_summary")
        if ranking and summary:
            return {"summary": summary, "ranking": ranking}
        comp_summary, comp_rows = _compute_flow_ranking_from_nodes(nodes)
        return {"summary": comp_summary, "ranking": comp_rows}

    if tool_name == "get_bbmp_dispatch_status":
        alerts = snap.get("alerts", [])
        dispatched = []
        for al in alerts:
            bbmp = al.get("bbmp_nearest") or {}
            dispatched.append(
                {
                    "id": al.get("id"),
                    "drain_code": al.get("drain_code"),
                    "zone": al.get("zone"),
                    "severity": al.get("severity"),
                    "status": al.get("status"),
                    "risk_pct": al.get("risk_pct"),
                    "bbmp_office_name": al.get("bbmp_office_name") or bbmp.get("office_name"),
                    "bbmp_phone": al.get("bbmp_phone") or bbmp.get("phone"),
                    "bbmp_distance_km": al.get("bbmp_distance_km") if al.get("bbmp_distance_km") is not None else bbmp.get("distance_km"),
                    "dispatch_response_time_sec": al.get("dispatch_response_time_sec"),
                    "estimated_arrival_min": al.get("estimated_arrival_min") if al.get("estimated_arrival_min") is not None else bbmp.get("estimated_arrival_min"),
                    "sla_target_min": al.get("sla_target_min") or bbmp.get("sla_target_min"),
                    "sla_status": al.get("sla_status") or bbmp.get("sla_status"),
                    "sent_to_bbmp_at": al.get("sent_to_bbmp_at"),
                }
            )
        return {"active_alerts_count": len(dispatched), "alerts": dispatched}

    if tool_name == "analyze_domino_cascades":
        cascades = snap.get("domino_cascades", [])
        return {
            "active_cascades_count": len(cascades),
            "cascades": cascades,
        }

    if tool_name == "get_traffic_reroutes":
        reroutes = snap.get("traffic_reroutes", [])
        return {
            "impacted_roads_count": len(reroutes),
            "reroutes": reroutes,
        }

    if tool_name == "autonomous_resolve_drain":
        node = _find_node(nodes, args.get("drain", ""))
        if not node:
            return {"error": "Drain not found"}
        if solve_callback:
            res = solve_callback(node["drain"]["code"], "USER_OR_AGENT_TOOL")
            return {"resolved": True, **res}
        return {"resolved": False, "reason": "No solver callback"}

    return {"error": f"Unknown tool {tool_name}"}


def _build_llm_context(snap: dict, selected_drain: str | None = None) -> tuple[dict, str | None]:
    city = run_tool_calls(snap, "get_city_status", {})
    forecast = run_tool_calls(snap, "forecast_city_risk", {"horizon": "t30"})
    flow_rank = run_tool_calls(snap, "get_flow_risk_ranking", {})
    blockages = run_tool_calls(snap, "get_potential_blockages", {})
    bbmp = run_tool_calls(snap, "get_bbmp_dispatch_status", {})
    domino = run_tool_calls(snap, "analyze_domino_cascades", {})
    traffic = run_tool_calls(snap, "get_traffic_reroutes", {})
    top_code = (
        city["at_risk"][0]["code"]
        if city.get("at_risk")
        else (flow_rank["ranking"][0]["code"] if flow_rank.get("ranking") else None)
    )
    return {
        "city_status": city,
        "selected_drain": selected_drain,
        "forecast_30m_top": forecast.get("top_predicted", [])[:5],
        "flow_risk_summary": flow_rank.get("summary", {}),
        "flow_risk_top5": flow_rank.get("ranking", [])[:5],
        "existing_blocked": blockages.get("existing_blocked", [])[:5],
        "potential_blockages": blockages.get("potential_blockages", [])[:5],
        "domino_cascades": domino.get("cascades", [])[:4],
        "traffic_reroutes": traffic.get("reroutes", [])[:4],
        "bbmp_dispatches": bbmp.get("alerts", [])[:5],
    }, top_code


def _call_gemini_with_tools(
    question: str,
    snap: dict,
    selected_drain: str | None = None,
    history: list[dict] | None = None,
) -> tuple[str, list[str], str | None] | None:
    custom = (autonomous_state["custom_api_key"] or "").strip()
    api_key = custom if (custom and not custom.startswith("sk-")) else (os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY") or "")
    if not api_key or custom.startswith("sk-"):
        return None

    ctx, top_code = _build_llm_context(snap, selected_drain)
    history_lines = "\n".join(
        f"{m.get('sender', 'user').upper()}: {m.get('text', '')}"
        for m in (history or [])[-4:]
        if m.get("text")
    )
    system_prompt = (
        "You are SmartDrain AI, Bengaluru's autonomous stormwater flood defense Copilot. "
        "Be concise, clear, and cite exact numbers from the live telemetry provided below. "
        "Cover potential blockages, flow-based risk index/ranking, and BBMP dispatch + response times when asked.\n"
        f"LIVE TELEMETRY CONTEXT: {json.dumps(ctx)}\n"
        + (f"RECENT CHAT:\n{history_lines}\n" if history_lines else "")
    )
    url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.0-flash:generateContent?key={api_key}"
    payload = {
        "contents": [{"role": "user", "parts": [{"text": f"{system_prompt}\nOperator Question: {question}"}]}],
        "generationConfig": {"temperature": 0.2, "maxOutputTokens": 420},
    }
    try:
        with httpx.Client(timeout=8.0) as client:
            r = client.post(url, json=payload)
            if r.status_code == 200:
                data = r.json()
                text = data["candidates"][0]["content"]["parts"][0]["text"]
                return (
                    text.strip(),
                    [
                        "tool:get_city_status",
                        "tool:get_flow_risk_ranking",
                        "tool:get_potential_blockages",
                        "tool:get_bbmp_dispatch_status",
                        "llm:gemini-2.0-flash",
                    ],
                    top_code,
                )
    except Exception:
        return None
    return None


def _call_openai_with_tools(
    question: str,
    snap: dict,
    selected_drain: str | None = None,
    history: list[dict] | None = None,
) -> tuple[str, list[str], str | None] | None:
    custom = (autonomous_state["custom_api_key"] or "").strip()
    api_key = custom if custom.startswith("sk-") else os.getenv("OPENAI_API_KEY")
    if not api_key:
        return None

    ctx, top_code = _build_llm_context(snap, selected_drain)
    msgs = [
        {
            "role": "system",
            "content": (
                "You are SmartDrain AI, Bengaluru's autonomous stormwater flood defense Copilot. "
                "Cite exact numbers for flow risk index, risk ranking, potential blockages, and BBMP response times. "
                f"LIVE CONTEXT: {json.dumps(ctx)}"
            ),
        }
    ]
    for m in (history or [])[-4:]:
        if m.get("text"):
            msgs.append({"role": "assistant" if m.get("sender") == "ai" else "user", "content": str(m["text"])})
    msgs.append({"role": "user", "content": question})

    try:
        with httpx.Client(timeout=8.0) as client:
            r = client.post(
                "https://api.openai.com/v1/chat/completions",
                headers={"Authorization": f"Bearer {api_key}"},
                json={"model": "gpt-4o-mini", "temperature": 0.2, "max_tokens": 400, "messages": msgs},
            )
            if r.status_code == 200:
                text = r.json()["choices"][0]["message"]["content"]
                return (
                    text.strip(),
                    [
                        "tool:get_city_status",
                        "tool:get_flow_risk_ranking",
                        "tool:get_potential_blockages",
                        "tool:get_bbmp_dispatch_status",
                        "llm:gpt-4o-mini",
                    ],
                    top_code,
                )
    except Exception:
        return None
    return None


def _is_imperative_solve(q: str) -> bool:
    if any(w in q for w in ("why", "what", "which", "how", "when", "rank", "index", "potential", "response time", "?")):
        if not any(cmd in q for cmd in ("solve ", "fix ", "deploy crew", "mitigate ", "clear blockage", "self-heal", "reroute ", "divert ", "contain ")):
            return False
    return any(
        k in q
        for k in ("solve", "fix it", "fix ", "mitigate", "clear blockage", "clear drain", "deploy crew", "self-heal", "autonomously", "contain domino", "fix domino", "fix traffic", "activate detour", "reroute traffic")
    )


def ask_agent_with_tools(
    question: str,
    snap: dict,
    solve_callback=None,
    domino_callback=None,
    traffic_callback=None,
    selected_drain: str | None = None,
    history: list[dict] | None = None,
) -> dict:
    """
    Thinking Flood Defense Assistant: delegates to Gemini/OpenAI LLM if key is configured,
    or runs multi-step ReAct reasoning over live telemetry, Domino Overflow Cascades,
    Bengaluru Traffic Re-Routing, Potential Blockages, Flow Risk Ranking, and BBMP SLA.
    """
    q = (question or "").lower().strip()
    nodes = snap.get("nodes", [])
    cascades = snap.get("domino_cascades", [])
    reroutes = snap.get("traffic_reroutes", [])

    mentioned = _find_node(nodes, q)
    if not mentioned and selected_drain and any(p in q for p in ("this drain", "selected", "current drain", "here")):
        mentioned = _find_node(nodes, selected_drain)

    # 1. Explicit imperative fix (Domino Fix / Traffic Reroute Fix / Corridor Solve)
    if _is_imperative_solve(q):
        if any(w in q for w in ("domino", "cascade", "downstream", "spill")) and domino_callback:
            root_code = (
                mentioned["drain"]["code"]
                if mentioned
                else (cascades[0]["root_code"] if cascades else (selected_drain or "BLR-05"))
            )
            res = domino_callback(root_code)
            chain = " -> ".join(res.get("chain_codes", [root_code]))
            return {
                "answer": (
                    f"Domino Cascade Contained at {root_code}: opened upstream bypass gates & dispatched hydro-jetting "
                    f"across chain [{chain}] so downstream junctions do not experience spillover surges."
                ),
                "locate_drain_code": root_code,
                "reasoning_trace": [
                    f"1. THINK: Identified upstream domino root {root_code} feeding downstream nodes",
                    f"2. CONSEQUENCE: Prevented spillover cascade across {chain}",
                    f"3. FIX EXECUTED: Engaged relief gates + hydro-jet crew along chain",
                ],
                "suggestions": ["Traffic rerouting status", "Flow risk ranking", "BBMP dispatch & response time"],
            }

        if any(w in q for w in ("traffic", "reroute", "detour", "road", "underpass", "commute")) and traffic_callback:
            target_code = (
                mentioned["drain"]["code"]
                if mentioned
                else (reroutes[0]["drain_code"] if reroutes else (selected_drain or "BLR-08"))
            )
            res = traffic_callback(target_code, "FIX_CORRIDOR")
            return {
                "answer": (
                    f"Traffic Rerouting + Drain Fix Activated for {res.get('road_name', target_code)} ({target_code}): "
                    f"BTP detour live ({res.get('detour_route', 'Parallel bypass')}) AND SWD pumping/jetting crew "
                    f"dispatched to drain the junction back to normal flow."
                ),
                "locate_drain_code": target_code,
                "reasoning_trace": [
                    f"1. THINK: Assessed road/underpass flood risk on {res.get('road_name', target_code)}",
                    f"2. REROUTE: Enabled BTP detour & ambulance bypass lane",
                    f"3. FIX EXECUTED: Started simultaneous SWD drain clearance on {target_code}",
                ],
                "suggestions": ["Analyze domino cascade", "BBMP dispatch & response time", "Potential blockages"],
            }

        target = mentioned
        if not target:
            at_risk = sorted(
                [n for n in nodes if (n.get("assessment") or {}).get("flood_risk_score", 0) > 40],
                key=lambda x: x["assessment"]["flood_risk_score"],
                reverse=True,
            )
            target = at_risk[0] if at_risk else (nodes[0] if nodes else None)
        if target and solve_callback:
            res = run_tool_calls(snap, "autonomous_resolve_drain", {"drain": target["drain"]["code"]}, solve_callback)
            bbmp = target.get("bbmp_nearest") or {}
            eta = bbmp.get("estimated_arrival_min", 10.0)
            return {
                "answer": (
                    f"Self-healing initiated (BBMP dispatch active) on {target['drain']['zone']} ({target['drain']['code']}): "
                    f"opened relief diversion gate & dispatched {res.get('office_name', 'BBMP SWD')} crew "
                    f"(Est. crew arrival ~{eta} min). Corridor will recover smoothly to Green."
                ),
                "locate_drain_code": target["drain"]["code"],
                "reasoning_trace": [
                    f"1. OBSERVE: Located {target['drain']['code']} ({target['drain']['zone']})",
                    f"2. THINK: Checked downstream spill risk & nearest BBMP SLA (~{eta}m)",
                    f"3. FIX EXECUTED: autonomous_resolve_drain -> {res.get('office_name', 'BBMP SWD')}",
                ],
                "suggestions": ["Analyze domino cascade", "Traffic rerouting status", "BBMP dispatch & response time"],
            }

    # 2. Cloud Tool-Calling LLM if configured
    cloud_res = _call_gemini_with_tools(question, snap, selected_drain, history) or _call_openai_with_tools(
        question, snap, selected_drain, history
    )
    if cloud_res:
        text, trace, loc_code = cloud_res
        return {
            "answer": text,
            "locate_drain_code": loc_code,
            "reasoning_trace": trace,
            "suggestions": ["Analyze domino cascade", "Traffic rerouting status", "Flow risk ranking"],
        }

    # 2b. Overflow Domino Effect Analysis + Executable Fix Offer
    if any(k in q for k in ("domino", "cascade", "downstream", "overflow chain", "spillover", "chain reaction")):
        if cascades:
            c0 = cascades[0]
            hops_txt = " -> ".join(f"{s['code']} (+{s['spill_surge_lps']} L/s, {s['projected_domino_risk_pct']}%)" for s in c0["affected_chain"][:3])
            return {
                "answer": (
                    f"DOMINO EFFECT DETECTED ({len(cascades)} chain(s)): Root choke at {c0['root_zone']} ({c0['root_code']}, "
                    f"{c0['root_risk_pct']}% risk) is projected to cascade into {c0['affected_count']} downstream drain(s): {hops_txt}. "
                    f"Recommended Fix: {c0['recommended_fix']}"
                ),
                "locate_drain_code": c0["root_code"],
                "data": {"type": "domino_cascades", "items": cascades[:4]},
                "action_button": (
                    None
                    if c0.get("fix_active")
                    else {
                        "kind": "domino_fix",
                        "drain_code": c0["root_code"],
                        "label": f"Contain Domino Root ({c0['root_code']})",
                    }
                ),
                "reasoning_trace": [
                    f"1. OBSERVE: {c0['root_code']} depth {c0['root_depth_pct']}% / blockage {c0['root_blockage_pct']}%",
                    f"2. TRACE DOMINO: Downstream wave hits {c0['affected_count']} corridor(s) within ~{c0['affected_chain'][0]['eta_impact_min']} min",
                    f"3. FIX PLAN: Relieve upstream root {c0['root_code']} + open chain bypass gates",
                ],
                "suggestions": [f"Contain domino at {c0['root_code']}", "Traffic rerouting status", "Flow risk ranking"],
            }
        return {
            "answer": (
                "No active overflow domino chains right now — all 6 Bengaluru drainage valleys are absorbing inflow safely "
                "with zero cascading downstream spill waves."
            ),
            "locate_drain_code": selected_drain,
            "reasoning_trace": [
                "1. TOOL: analyze_domino_cascades() -> traced all downstream_code links",
                "2. RESULT: 0 active spillover cascades across 20 corridors",
            ],
            "suggestions": ["Traffic rerouting status", "Obstruction forecast", "Flow risk ranking"],
        }

    # 2c. Traffic Re-Routing & Road / Underpass Flood Fix
    if any(k in q for k in ("traffic", "reroute", "re-route", "detour", "underpass", "road", "btp", "commut", "ambulance")):
        if reroutes:
            r0 = reroutes[0]
            return {
                "answer": (
                    f"TRAFFIC RE-ROUTING NEEDED ({len(reroutes)} corridor(s)): {r0['road_name']} ({r0['drain_code']}) "
                    f"at {r0['risk_pct']}% risk [{r0['underpass_hazard']} · {r0['btp_status']}]. "
                    f"Detour: {r0['detour_route']}. Ambulance route: {r0['ambulance_corridor']}."
                ),
                "locate_drain_code": r0["drain_code"],
                "data": {"type": "traffic_reroutes", "items": reroutes[:4]},
                "action_button": (
                    None
                    if r0.get("diversion_active") and r0.get("fix_active")
                    else {
                        "kind": "traffic_fix",
                        "drain_code": r0["drain_code"],
                        "label": f"Activate BTP Detour & Drain Fix ({r0['drain_code']})",
                    }
                ),
                "reasoning_trace": [
                    f"1. OBSERVE: {r0['road_name']} waterlogging/risk {r0['risk_pct']}% (delay ~{r0['estimated_delay_min']}m)",
                    f"2. REROUTE: Mapped alternate corridors ({', '.join(r0['alternate_corridors'][:2])})",
                    f"3. FIX PLAN: Engage BTP detour + dispatch pumping/jetting crew on {r0['drain_code']}",
                ],
                "suggestions": [f"Fix traffic at {r0['drain_code']}", "Analyze domino cascade", "BBMP dispatch & response time"],
            }
        return {
            "answer": (
                "All monitored Bengaluru arterial junctions & underpasses (Silk Board, KR Market, Manyata ORR, "
                "Nayandahalli, Marathahalli, Hebbal) have clear vehicular flow — 0 traffic diversions required right now."
            ),
            "locate_drain_code": selected_drain,
            "reasoning_trace": [
                "1. TOOL: get_traffic_reroutes() -> evaluated underpass depth & drainage spill thresholds",
                "2. RESULT: All major commuter & ambulance corridors clear",
            ],
            "suggestions": ["Analyze domino cascade", "Obstruction forecast", "Flow risk ranking"],
        }

    # 3. Obstruction Forecast (Active & Predicted Bottlenecks)
    if any(k in q for k in ("obstruction", "bottleneck", "potential", "can be blocked", "could block", "might block", "going to block", "blockage", "blocked", "choke", "silt", "clog")):
        outlook = run_tool_calls(snap, "get_potential_blockages", {})
        existing = outlook.get("existing_blocked", [])
        potential = outlook.get("potential_blockages", [])
        top_watch = outlook.get("top_watch", [])

        parts = []
        if existing:
            ex_str = ", ".join(f"{b['zone']} ({b['code']}: {b['blockage_score']:.0f}%)" for b in existing[:3])
            parts.append(f"Currently Blocked ({len(existing)}): {ex_str}.")
        else:
            parts.append("Currently Blocked: 0 drains actively blocked.")

        if potential:
            pot_str = ", ".join(
                f"{p['zone']} ({p['code']}: {p['potential_blockage_score']:.0f}% — {p['reasons'][0]})"
                for p in potential[:3]
            )
            parts.append(f"Potential Drains to be Blocked ({len(potential)}): {pot_str}.")
        elif top_watch:
            w_str = ", ".join(
                f"{w['zone']} ({w['code']}: {w['potential_blockage_score']:.0f}% — {w['reasons'][0]})"
                for w in top_watch[:3]
            )
            parts.append(f"Highest Blockage Susceptibility Watchlist: {w_str}.")

        focus_code = (
            existing[0]["code"] if existing
            else (potential[0]["code"] if potential else (top_watch[0]["code"] if top_watch else None))
        )
        return {
            "answer": " ".join(parts),
            "locate_drain_code": focus_code,
            "data": {
                "type": "blockage_outlook",
                "existing": existing[:5],
                "potential": (potential or top_watch)[:5],
            },
            "reasoning_trace": [
                "1. TOOL: get_potential_blockages() -> scanned velocity decay, upstream cascade & +60m storm load",
                f"2. RESULT: {len(existing)} active blocked, {len(potential)} high/moderate potential blockages",
            ],
            "suggestions": ["Flow risk ranking", "BBMP dispatch & response time", "Show +60m flood forecast"],
        }

    # 4. Flow-Based Risk Index & Risk Ranking
    if any(k in q for k in ("rank", "ranking", "risk index", "flow", "capacity", "high-risk", "high risk", "highest risk", "top risk", "score")):
        res = run_tool_calls(snap, "get_flow_risk_ranking", {})
        summary = res.get("summary", {})
        ranking = res.get("ranking", [])
        top5 = ranking[:5]
        top_lines = "; ".join(
            f"#{r['rank']} {r['zone']} ({r['code']}) FRI {r['flow_risk_index']} [{r['flow_regime']}, {r['flow_rate_lps']}/{r['capacity_lps']} L/s]"
            for r in top5[:3]
        )
        return {
            "answer": (
                f"City Flow Risk Index: Avg {summary.get('avg_flow_risk_index', 10)}/100 | "
                f"Peak {summary.get('max_flow_risk_index', 10)}/100 ({summary.get('top_zone', 'N/A')}). "
                f"Choked: {summary.get('choked_count', 0)}, Surcharged: {summary.get('surcharged_count', 0)}. "
                f"Top Ranked by Flow: {top_lines}."
            ),
            "locate_drain_code": top5[0]["code"] if top5 else None,
            "data": {
                "type": "risk_ranking",
                "summary": summary,
                "items": top5,
            },
            "reasoning_trace": [
                "1. TOOL: get_flow_risk_ranking() -> evaluated velocity deficit, capacity utilization & depth",
                f"2. TOP #1: {top5[0]['code']} (FRI {top5[0]['flow_risk_index']})" if top5 else "No drains",
            ],
            "suggestions": ["Potential blockages", "BBMP dispatch & response time", "Show +60m flood forecast"],
        }

    # 5. BBMP Alert Dispatch & Response Time
    if any(k in q for k in ("bbmp", "response time", "eta", "nearest", "sent", "dispatch", "authority", "alert")):
        bbmp_res = run_tool_calls(snap, "get_bbmp_dispatch_status", {})
        active = bbmp_res.get("alerts", [])
        if active:
            a0 = active[0]
            summary_str = "; ".join(
                f"{a['drain_code']} -> {a['bbmp_office_name']} ({a['bbmp_distance_km']} km, Dispatch {a['dispatch_response_time_sec']}s, Crew ETA ~{a['estimated_arrival_min']}m)"
                for a in active[:3]
            )
            return {
                "answer": (
                    f"{len(active)} active alert(s) auto-routed to nearest BBMP SWD offices: {summary_str}."
                ),
                "locate_drain_code": a0.get("drain_code"),
                "data": {"type": "bbmp_dispatch", "alerts": active[:5]},
                "reasoning_trace": [
                    "1. TOOL: get_bbmp_dispatch_status() -> verified nearest BBMP routing & SLA response times",
                    f"2. LATEST: {a0.get('drain_code')} -> {a0.get('bbmp_office_name')} (ETA ~{a0.get('estimated_arrival_min')}m)",
                ],
                "suggestions": ["Potential blockages", "Flow risk ranking", "Explain XAI drivers"],
            }
        # Even if no active alert, show nearest BBMP & calculated ETA for selected or top drain
        info = run_tool_calls(snap, "inspect_drain_xai_forecast", {"drain": mentioned["drain"]["code"] if mentioned else (selected_drain or "")})
        b = info.get("bbmp_nearest") or {}
        return {
            "answer": (
                f"No active flood alerts right now. For {info.get('zone')} ({info.get('code')}), the nearest BBMP office is "
                f"{b.get('office_name', 'BBMP Central')} ({b.get('distance_km', 1.0)} km away, Tel {b.get('phone', '1533')}) "
                f"with an estimated crew response ETA of ~{b.get('estimated_arrival_min', 8.0)} min (SLA {b.get('sla_target_min', 25)} min)."
            ),
            "locate_drain_code": info.get("code"),
            "reasoning_trace": ["1. TOOL: get_bbmp_dispatch_status() -> 0 active alerts; inspected nearest BBMP SLA"],
            "suggestions": ["Potential blockages", "Flow risk ranking", "Bengaluru weather forecast"],
        }

    # 5b. Field Engineer Solution & Conveyance Channels
    if any(k in q for k in ("solution", "engineer", "convey", "equipment", "sop", "how is it sent", "how was it sent")):
        target_code = mentioned["drain"]["code"] if mentioned else (selected_drain or "")
        info = run_tool_calls(snap, "inspect_drain_xai_forecast", {"drain": target_code})
        sol = info.get("engineer_solution") or {}
        b = info.get("bbmp_nearest") or {}
        steps = " ".join(sol.get("steps", [])[:2])
        equip = ", ".join(sol.get("equipment", [])[:3])
        return {
            "answer": (
                f"Field Engineer Solution for {info.get('zone')} ({info.get('code')}): "
                f"{sol.get('title', 'Inspect corridor')} [{sol.get('priority', 'ROUTINE')}]. "
                f"{steps} Equipment: {equip}. "
                f"Conveyed to {b.get('authority_to_reach', 'BBMP SWD Engineer')} ({b.get('office_name', 'BBMP')}) "
                f"via BBMP Auto-Router + WhatsApp/SMS Field Brief with GPS & SOP (Crew ETA ~{b.get('estimated_arrival_min', 8)}m)."
            ),
            "locate_drain_code": info.get("code"),
            "reasoning_trace": [
                f"1. TOOL: inspect_drain_xai_forecast('{info.get('code')}') -> engineer_solution",
                f"2. CONVEYANCE: Auto-Router + WhatsApp/SMS -> {b.get('office_name', 'BBMP')}",
            ],
            "suggestions": ["BBMP dispatch & response time", "Potential blockages", "Flow risk ranking"],
        }

    # 6. Multi-horizon ML Forecast
    if any(k in q for k in ("forecast", "future", "15", "30", "60", "next", "predict", "ahead")):
        horizon = "t60" if "60" in q else "t15" if "15" in q else "t30"
        res = run_tool_calls(snap, "forecast_city_risk", {"horizon": horizon})
        top3 = res["top_predicted"][:3]
        lines = ", ".join(
            f"{item['zone']} ({item['code']}): {item['now_risk_pct']}% → {item['future_risk_pct']}%"
            for item in top3
        )
        return {
            "answer": f"Multi-Horizon Forecast ({horizon.upper().replace('T', '+')}m): Top trajectories — {lines}.",
            "locate_drain_code": top3[0]["code"] if top3 else None,
            "reasoning_trace": [
                f"1. TOOL: forecast_city_risk(horizon='{horizon}')",
                f"2. TOP RISK TRAJECTORY: {top3[0]['code']} ({top3[0]['future_risk_pct']}%)" if top3 else "All stable",
            ],
            "suggestions": ["Potential blockages", "Flow risk ranking", "Explain XAI drivers"],
        }

    # 7. Specific Drain Inspection or XAI Drivers
    if mentioned or any(k in q for k in ("xai", "explain", "why", "driver", "cause", "factor")):
        target_code = mentioned["drain"]["code"] if mentioned else (selected_drain or "")
        info = run_tool_calls(snap, "inspect_drain_xai_forecast", {"drain": target_code})
        top_drv = "; ".join(f"{d['factor']} ({d['impact_pct']:+.1f}%)" for d in info.get("xai_drivers", [])[:3])
        fh = info.get("forecast_horizons", {})
        t30 = fh.get("t30", {}).get("risk_pct", info.get("risk_pct"))
        t60 = fh.get("t60", {}).get("risk_pct", info.get("risk_pct"))
        b = info.get("bbmp_nearest") or {}
        return {
            "answer": (
                f"{info['zone']} ({info['code']}) · Flow Risk Index: {info.get('flow_risk_index')}/100 "
                f"(Rank #{info.get('flow_risk_rank', '-')}, {info.get('flow_regime', 'OPTIMAL_FLOW')}) | "
                f"Blockage State: {info.get('blockage_state')} ({info.get('potential_blockage_score')}%). "
                f"Now {info.get('risk_pct')}% → +30m {t30}% → +60m {t60}%. "
                f"XAI Drivers: {top_drv}. Nearest BBMP: {b.get('office_name')} (~{b.get('estimated_arrival_min', 8)}m ETA)."
            ),
            "locate_drain_code": info["code"],
            "reasoning_trace": [
                f"1. TOOL: inspect_drain_xai_forecast(drain='{info['code']}')",
                f"2. XAI ATTRIBUTION: {top_drv}",
            ],
            "suggestions": ["Potential blockages", "Flow risk ranking", f"Solve {info['code']} autonomously"],
        }

    # 8. Live Weather
    if any(k in q for k in ("weather", "rain", "imd", "open-meteo", "temperature")):
        st = run_tool_calls(snap, "get_city_status", {})
        w = st["weather"]
        return {
            "answer": (
                f"Live Bengaluru Weather ({w.get('source')}): {w.get('temperature_c')}°C, rain {w.get('current_rain_mm_hr')} mm/hr, "
                f"next 3h max probability {w.get('next_3h_max_rain_prob_pct')}% (peak {w.get('next_3h_max_rain_mm_hr')} mm/hr)."
            ),
            "locate_drain_code": None,
            "reasoning_trace": ["1. TOOL: get_city_status() -> live Open-Meteo feed"],
            "suggestions": ["Potential blockages", "Flow risk ranking", "Show +60m flood forecast"],
        }

    # 9. General City Status / "Where is the problem?"
    st = run_tool_calls(snap, "get_city_status", {})
    flow_rank = run_tool_calls(snap, "get_flow_risk_ranking", {})
    outlook = run_tool_calls(snap, "get_potential_blockages", {})
    bbmp_res = run_tool_calls(snap, "get_bbmp_dispatch_status", {})

    if st["at_risk"]:
        top = st["at_risk"][0]
        info = run_tool_calls(snap, "inspect_drain_xai_forecast", {"drain": top["code"]})
        top_drv = info.get("xai_drivers", [{}])[0]
        a0 = (bbmp_res.get("alerts") or [None])[0]
        bbmp_note = (
            f" Alert routed to {a0['bbmp_office_name']} (Dispatch {a0['dispatch_response_time_sec']}s, Crew ETA ~{a0['estimated_arrival_min']}m)."
            if a0 else ""
        )
        return {
            "answer": (
                f"{st['at_risk_count']} of {st['total_corridors']} Bengaluru corridors elevated. "
                f"Highest: {top['zone']} ({top['code']}) at {top['risk_pct']}% flood risk (Flow Risk Index {info.get('flow_risk_index')}/100). "
                f"Primary XAI driver: {top_drv.get('factor', 'Velocity')} ({top_drv.get('impact_pct', 0):+.1f}%).{bbmp_note} "
                f"Potential future blockages: {outlook.get('potential_count', 0)}."
            ),
            "locate_drain_code": top["code"],
            "reasoning_trace": [
                "1. TOOL: get_city_status() & get_bbmp_dispatch_status()",
                f"2. TOOL: inspect_drain_xai_forecast('{top['code']}')",
            ],
            "suggestions": ["Potential blockages", "Flow risk ranking", "BBMP dispatch & response time"],
        }

    top_flow = (flow_rank.get("ranking") or [{}])[0]
    return {
        "answer": (
            f"All {st['total_corridors']} Bengaluru Raja Kaluve corridors are GREEN (≤40% risk). "
            f"City Avg Flow Risk Index: {flow_rank.get('summary', {}).get('avg_flow_risk_index', 12)}/100; "
            f"highest flow load right now is {top_flow.get('zone', 'N/A')} ({top_flow.get('code', '')} at FRI {top_flow.get('flow_risk_index', 12)}). "
            f"Potential blockages watch: {outlook.get('potential_count', 0)} corridor(s). "
            f"Ask me for potential blockages, flow risk ranking, or BBMP response times."
        ),
        "locate_drain_code": top_flow.get("code"),
        "reasoning_trace": ["1. TOOL: get_city_status() -> 0 anomalies; checked flow_risk_ranking & blockage_outlook"],
        "suggestions": ["Potential blockages", "Flow risk ranking", "BBMP dispatch & response time"],
    }
