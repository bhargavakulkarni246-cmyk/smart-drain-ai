import React, { useMemo, useState } from "react";
import {
  Activity,
  BarChart3,
  CheckCircle2,
  CloudRain,
  Droplets,
  Gauge,
  ShieldAlert,
  Waves,
} from "lucide-react";
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  ComposedChart,
  Legend,
  Line,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

const TOOLTIP_STYLE = {
  background: "#091322",
  border: "1px solid #2b4162",
  borderRadius: "8px",
  fontSize: "11px",
  color: "#f8fafc",
};

function formatTickTime(ts) {
  if (!ts) return "—";
  try {
    return new Date(ts).toLocaleTimeString([], {
      hour: "2-digit",
      minute: "2-digit",
      second: "2-digit",
    });
  } catch {
    return "—";
  }
}

export default function AnalyticsView({ snapshot, selectedId, onSelectDrain }) {
  const [scope, setScope] = useState("NETWORK"); // NETWORK | SELECTED
  const [windowSize, setWindowSize] = useState(24); // 12 | 24 | 35

  const nodes = snapshot?.nodes || [];
  const analytics = snapshot?.analytics || {};
  const incidentStats = analytics.incident_stats || {};
  const selectedNode = useMemo(
    () => nodes.find((n) => n.drain.id === selectedId) || nodes[0] || null,
    [nodes, selectedId]
  );

  const seriesData = useMemo(() => {
    if (scope === "SELECTED" && selectedNode) {
      const raw = snapshot?.histories?.[String(selectedNode.drain.id)] || [];
      return raw.slice(-windowSize).map((pt) => ({
        time: formatTickTime(pt.timestamp),
        water_level_cm: Number(pt.water_level_cm ?? 0),
        flow_rate_lps: Number(pt.flow_rate_lps ?? 0),
        water_speed_mps: Number(pt.water_speed_mps ?? 0),
        rainfall_mm_hr: Number(pt.rainfall_mm_hr ?? 0),
        blockage_score: Number(pt.blockage_score ?? selectedNode.assessment?.blockage_score ?? 0),
        risk_score: Number(pt.flood_risk_score ?? selectedNode.assessment?.flood_risk_score ?? 10),
        peak_risk_score: Number(pt.flood_risk_score ?? selectedNode.assessment?.flood_risk_score ?? 10),
      }));
    }
    const rawNet = analytics.network_trends || [];
    return rawNet.slice(-windowSize).map((pt) => ({
      time: formatTickTime(pt.timestamp),
      water_level_cm: Number(pt.avg_water_level_cm ?? 0),
      flow_rate_lps: Number(pt.avg_flow_rate_lps ?? 0),
      rainfall_mm_hr: Number(pt.avg_rainfall_mm_hr ?? 0),
      blockage_score: Number(pt.avg_blockage_score ?? 0),
      risk_score: Number(pt.avg_risk_score ?? 10),
      peak_risk_score: Number(pt.peak_risk_score ?? 10),
    }));
  }, [scope, selectedNode, snapshot?.histories, analytics.network_trends, windowSize]);

  const severityBars = incidentStats.alerts_by_severity || [];
  const zoneBars = incidentStats.alerts_by_zone || [];

  return (
    <div className="subview-stack">
      <section className="gov-section-header panel">
        <div>
          <span className="gov-eyebrow">BBMP HYDRAULIC ANALYTICS &amp; INCIDENT TELEMETRY</span>
          <h1>Corridor Trends, Rainfall Impact &amp; Incident Statistics</h1>
          <p className="gov-sub">
            Real-time and historical series sourced directly from SmartDrain SQLite readings, ML assessments, and BBMP dispatch records.
          </p>
        </div>
        <div className="analytics-controls">
          <div className="pill-group" role="group" aria-label="Telemetry scope">
            <button
              type="button"
              className={`pill-btn ${scope === "NETWORK" ? "active" : ""}`}
              onClick={() => setScope("NETWORK")}
            >
              Citywide Network Avg ({nodes.length})
            </button>
            <button
              type="button"
              className={`pill-btn ${scope === "SELECTED" ? "active" : ""}`}
              onClick={() => setScope("SELECTED")}
            >
              Corridor: {selectedNode?.drain?.code || "Select"}
            </button>
          </div>

          <select
            aria-label="Choose drainage location for analytics"
            className="gov-select"
            value={selectedNode?.drain?.id || ""}
            onChange={(e) => {
              onSelectDrain(Number(e.target.value));
              setScope("SELECTED");
            }}
          >
            {nodes.map((n) => (
              <option key={n.drain.id} value={n.drain.id}>
                {n.drain.code} · {n.drain.zone} ({n.assessment?.risk_tier_10 ?? 10}% risk)
              </option>
            ))}
          </select>

          <div className="pill-group" role="group" aria-label="History window">
            {[12, 24, 35].map((cnt) => (
              <button
                key={cnt}
                type="button"
                className={`pill-btn ${windowSize === cnt ? "active" : ""}`}
                onClick={() => setWindowSize(cnt)}
              >
                Last {cnt} ticks
              </button>
            ))}
          </div>
        </div>
      </section>

      {/* Incident Statistics KPI Strip */}
      <section className="stats-kpi-grid" aria-label="Incident Statistics Summary">
        <div className="stat-box">
          <small>Total Alerts Logged</small>
          <b>{incidentStats.total_alerts ?? 0}</b>
          <span>{incidentStats.active_alerts ?? 0} active · {incidentStats.resolved_alerts ?? 0} resolved</span>
        </div>
        <div className="stat-box">
          <small>Acknowledged Rate</small>
          <b>
            {incidentStats.total_alerts
              ? `${Math.round(((incidentStats.acknowledged_alerts ?? 0) / incidentStats.total_alerts) * 100)}%`
              : "100%"}
          </b>
          <span>{incidentStats.acknowledged_alerts ?? 0} officer-confirmed</span>
        </div>
        <div className="stat-box">
          <small>Avg Dispatch Response</small>
          <b style={{ color: "#4ade80" }}>{incidentStats.avg_dispatch_sec ?? 0.3}s</b>
          <span>SLA Compliance: {incidentStats.within_sla_pct ?? 100}%</span>
        </div>
        <div className="stat-box">
          <small>Avg BBMP Crew ETA</small>
          <b style={{ color: "#facc15" }}>~{incidentStats.avg_eta_min ?? 8.5} min</b>
          <span>Nearest SWD sub-division routing</span>
        </div>
        <div className="stat-box">
          <small>Field Photo Tickets</small>
          <b>{incidentStats.citizen_tickets_total ?? 0}</b>
          <span>
            {incidentStats.citizen_tickets_open ?? 0} open · {incidentStats.citizen_tickets_resolved ?? 0} verified solved
          </span>
        </div>
      </section>

      {seriesData.length === 0 ? (
        <div className="panel gov-empty-state">
          <Activity size={26} color="#38bdf8" />
          <b>Waiting for Telemetry History Ticks</b>
          <p>
            No historical time-series samples exist yet for this scope. Trigger a stress simulation tick from the external simulator to populate live charts.
          </p>
        </div>
      ) : (
        <div className="analytics-grid">
          {/* 1. Water-Level History */}
          <article className="panel chart-card">
            <div className="chart-head">
              <div>
                <h3><Waves size={14} color="#38bdf8" /> Water-Level History (cm)</h3>
                <small>
                  {scope === "SELECTED" && selectedNode
                    ? `${selectedNode.drain.zone} (${selectedNode.drain.code}) · Chamber Depth ${selectedNode.drain.depth_cm} cm`
                    : "Citywide Mean Chamber Depth across 20 Bengaluru Corridors"}
                </small>
              </div>
              <span className="chart-latest">
                Latest: <b>{seriesData[seriesData.length - 1]?.water_level_cm ?? 0} cm</b>
              </span>
            </div>
            <div className="chart-body">
              <ResponsiveContainer width="100%" height={220} minWidth={0}>
                <AreaChart data={seriesData}>
                  <defs>
                    <linearGradient id="waterLvlGrad" x1="0" y1="0" x2="0" y2="1">
                      <stop offset="5%" stopColor="#38bdf8" stopOpacity={0.4} />
                      <stop offset="95%" stopColor="#38bdf8" stopOpacity={0.03} />
                    </linearGradient>
                  </defs>
                  <CartesianGrid stroke="rgba(148,163,184,0.12)" strokeDasharray="3 3" />
                  <XAxis dataKey="time" tick={{ fill: "#94a3b8", fontSize: 10 }} minTickGap={22} />
                  <YAxis tick={{ fill: "#94a3b8", fontSize: 10 }} width={38} />
                  <Tooltip contentStyle={TOOLTIP_STYLE} />
                  <Area
                    type="monotone"
                    dataKey="water_level_cm"
                    name="Water Level (cm)"
                    stroke="#38bdf8"
                    strokeWidth={2}
                    fill="url(#waterLvlGrad)"
                    isAnimationActive={false}
                  />
                </AreaChart>
              </ResponsiveContainer>
            </div>
          </article>

          {/* 2. Flow-Rate History */}
          <article className="panel chart-card">
            <div className="chart-head">
              <div>
                <h3><Droplets size={14} color="#22c55e" /> Flow-Rate History (L/s)</h3>
                <small>
                  {scope === "SELECTED" && selectedNode
                    ? `Rated Capacity ${selectedNode.drain.capacity_lps} L/s · Velocity Tracking`
                    : "Average Stormwater Discharge Rate (L/s)"}
                </small>
              </div>
              <span className="chart-latest">
                Latest: <b>{seriesData[seriesData.length - 1]?.flow_rate_lps ?? 0} L/s</b>
              </span>
            </div>
            <div className="chart-body">
              <ResponsiveContainer width="100%" height={220} minWidth={0}>
                <ComposedChart data={seriesData}>
                  <CartesianGrid stroke="rgba(148,163,184,0.12)" strokeDasharray="3 3" />
                  <XAxis dataKey="time" tick={{ fill: "#94a3b8", fontSize: 10 }} minTickGap={22} />
                  <YAxis yAxisId="flow" tick={{ fill: "#94a3b8", fontSize: 10 }} width={38} />
                  {scope === "SELECTED" && (
                    <YAxis yAxisId="spd" orientation="right" tick={{ fill: "#eab308", fontSize: 10 }} width={34} domain={[0, 3.5]} />
                  )}
                  <Tooltip contentStyle={TOOLTIP_STYLE} />
                  <Legend wrapperStyle={{ fontSize: 10 }} />
                  <Area
                    yAxisId="flow"
                    type="monotone"
                    dataKey="flow_rate_lps"
                    name="Flow Rate (L/s)"
                    stroke="#22c55e"
                    fill="rgba(34,197,94,0.18)"
                    strokeWidth={2}
                    isAnimationActive={false}
                  />
                  {scope === "SELECTED" && (
                    <Line
                      yAxisId="spd"
                      type="monotone"
                      dataKey="water_speed_mps"
                      name="Velocity (m/s)"
                      stroke="#eab308"
                      strokeWidth={2}
                      dot={false}
                      isAnimationActive={false}
                    />
                  )}
                </ComposedChart>
              </ResponsiveContainer>
            </div>
          </article>

          {/* 3. Rainfall Trends */}
          <article className="panel chart-card">
            <div className="chart-head">
              <div>
                <h3><CloudRain size={14} color="#60a5fa" /> Rainfall Trends (mm/hr)</h3>
                <small>Precipitation intensity driving catchment runoff</small>
              </div>
              <span className="chart-latest">
                Latest: <b>{seriesData[seriesData.length - 1]?.rainfall_mm_hr ?? 0} mm/h</b>
              </span>
            </div>
            <div className="chart-body">
              <ResponsiveContainer width="100%" height={220} minWidth={0}>
                <AreaChart data={seriesData}>
                  <defs>
                    <linearGradient id="rainGrad" x1="0" y1="0" x2="0" y2="1">
                      <stop offset="5%" stopColor="#60a5fa" stopOpacity={0.45} />
                      <stop offset="95%" stopColor="#60a5fa" stopOpacity={0.04} />
                    </linearGradient>
                  </defs>
                  <CartesianGrid stroke="rgba(148,163,184,0.12)" strokeDasharray="3 3" />
                  <XAxis dataKey="time" tick={{ fill: "#94a3b8", fontSize: 10 }} minTickGap={22} />
                  <YAxis tick={{ fill: "#94a3b8", fontSize: 10 }} width={38} />
                  <Tooltip contentStyle={TOOLTIP_STYLE} />
                  <Area
                    type="monotone"
                    dataKey="rainfall_mm_hr"
                    name="Rainfall (mm/hr)"
                    stroke="#60a5fa"
                    strokeWidth={2}
                    fill="url(#rainGrad)"
                    isAnimationActive={false}
                  />
                </AreaChart>
              </ResponsiveContainer>
            </div>
          </article>

          {/* 4. Blockage Trends */}
          <article className="panel chart-card">
            <div className="chart-head">
              <div>
                <h3><ShieldAlert size={14} color="#f97316" /> Blockage Trends (%)</h3>
                <small>Silt, debris &amp; velocity-deficit obstruction index over time</small>
              </div>
              <span className="chart-latest">
                Latest: <b>{seriesData[seriesData.length - 1]?.blockage_score ?? 0}%</b>
              </span>
            </div>
            <div className="chart-body">
              <ResponsiveContainer width="100%" height={220} minWidth={0}>
                <AreaChart data={seriesData}>
                  <defs>
                    <linearGradient id="blkGrad" x1="0" y1="0" x2="0" y2="1">
                      <stop offset="5%" stopColor="#f97316" stopOpacity={0.4} />
                      <stop offset="95%" stopColor="#f97316" stopOpacity={0.03} />
                    </linearGradient>
                  </defs>
                  <CartesianGrid stroke="rgba(148,163,184,0.12)" strokeDasharray="3 3" />
                  <XAxis dataKey="time" tick={{ fill: "#94a3b8", fontSize: 10 }} minTickGap={22} />
                  <YAxis tick={{ fill: "#94a3b8", fontSize: 10 }} width={38} domain={[0, 100]} />
                  <Tooltip contentStyle={TOOLTIP_STYLE} />
                  <Area
                    type="monotone"
                    dataKey="blockage_score"
                    name="Blockage (%)"
                    stroke="#f97316"
                    strokeWidth={2}
                    fill="url(#blkGrad)"
                    isAnimationActive={false}
                  />
                </AreaChart>
              </ResponsiveContainer>
            </div>
          </article>

          {/* 5. Risk-Score History */}
          <article className="panel chart-card">
            <div className="chart-head">
              <div>
                <h3><Gauge size={14} color="#ef4444" /> Risk-Score History (%)</h3>
                <small>ML flood risk probability &amp; peak corridor threat envelope</small>
              </div>
              <span className="chart-latest">
                Latest: <b>{seriesData[seriesData.length - 1]?.risk_score ?? 10}%</b>
              </span>
            </div>
            <div className="chart-body">
              <ResponsiveContainer width="100%" height={220} minWidth={0}>
                <ComposedChart data={seriesData}>
                  <CartesianGrid stroke="rgba(148,163,184,0.12)" strokeDasharray="3 3" />
                  <XAxis dataKey="time" tick={{ fill: "#94a3b8", fontSize: 10 }} minTickGap={22} />
                  <YAxis tick={{ fill: "#94a3b8", fontSize: 10 }} width={38} domain={[0, 100]} />
                  <Tooltip contentStyle={TOOLTIP_STYLE} />
                  <Legend wrapperStyle={{ fontSize: 10 }} />
                  <Area
                    type="monotone"
                    dataKey="risk_score"
                    name={scope === "NETWORK" ? "Network Avg Risk (%)" : "Corridor Risk (%)"}
                    stroke="#eab308"
                    fill="rgba(234,179,8,0.18)"
                    strokeWidth={2}
                    isAnimationActive={false}
                  />
                  {scope === "NETWORK" && (
                    <Line
                      type="monotone"
                      dataKey="peak_risk_score"
                      name="Peak Drain Risk (%)"
                      stroke="#ef4444"
                      strokeWidth={2}
                      dot={false}
                      isAnimationActive={false}
                    />
                  )}
                </ComposedChart>
              </ResponsiveContainer>
            </div>
          </article>

          {/* 6. Incident Statistics Breakdown */}
          <article className="panel chart-card">
            <div className="chart-head">
              <div>
                <h3><BarChart3 size={14} color="#a855f7" /> Incident Statistics (Severity &amp; Hotspots)</h3>
                <small>Logged BBMP alerts segmented by severity and ward corridor</small>
              </div>
              <span className="chart-latest">
                <CheckCircle2 size={12} color="#22c55e" /> {incidentStats.total_alerts ?? 0} Records
              </span>
            </div>
            <div className="chart-body dual-mini-bars">
              {incidentStats.total_alerts > 0 ? (
                <>
                  <ResponsiveContainer width="100%" height={105} minWidth={0}>
                    <BarChart data={severityBars} layout="vertical" margin={{ left: 10, right: 16 }}>
                      <CartesianGrid stroke="rgba(148,163,184,0.08)" horizontal={false} />
                      <XAxis type="number" allowDecimals={false} tick={{ fill: "#94a3b8", fontSize: 10 }} />
                      <YAxis type="category" dataKey="name" tick={{ fill: "#e2e8f0", fontSize: 10 }} width={60} />
                      <Tooltip contentStyle={TOOLTIP_STYLE} />
                      <Bar dataKey="count" name="Alerts" radius={[0, 4, 4, 0]} isAnimationActive={false}>
                        {severityBars.map((entry) => (
                          <Cell key={entry.name} fill={entry.color} />
                        ))}
                      </Bar>
                    </BarChart>
                  </ResponsiveContainer>
                  {zoneBars.length > 0 && (
                    <ResponsiveContainer width="100%" height={110} minWidth={0}>
                      <BarChart data={zoneBars} margin={{ top: 8, left: 0, right: 10 }}>
                        <CartesianGrid stroke="rgba(148,163,184,0.08)" vertical={false} />
                        <XAxis dataKey="zone" tick={{ fill: "#94a3b8", fontSize: 9 }} interval={0} />
                        <YAxis allowDecimals={false} tick={{ fill: "#94a3b8", fontSize: 10 }} width={26} />
                        <Tooltip contentStyle={TOOLTIP_STYLE} />
                        <Bar dataKey="count" name="Zone Alerts" fill="#38bdf8" radius={[4, 4, 0, 0]} isAnimationActive={false} />
                      </BarChart>
                    </ResponsiveContainer>
                  )}
                </>
              ) : (
                <div className="gov-empty-inline">
                  Zero alerts recorded in current session. All severity &amp; zone counts will populate automatically when an alert triggers.
                </div>
              )}
            </div>
          </article>
        </div>
      )}
    </div>
  );
}
