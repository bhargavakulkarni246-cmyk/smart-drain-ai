import React, { useMemo, useState } from "react";
import {
  AlertTriangle,
  Building2,
  CheckCircle2,
  Clock,
  Navigation,
  Phone,
  Search,
  ShieldCheck,
  Siren,
  XCircle,
} from "lucide-react";

function fmtDateTime(iso) {
  if (!iso) return "—";
  try {
    return new Date(iso).toLocaleString([], {
      month: "short",
      day: "numeric",
      hour: "2-digit",
      minute: "2-digit",
      second: "2-digit",
    });
  } catch {
    return "—";
  }
}

export default function AlertsView({
  snapshot,
  busyAction,
  onDecideAlert,
  onLocateDrain,
  onConveyEngineer,
  onOpenPopup,
}) {
  const [statusFilter, setStatusFilter] = useState("ACTIVE"); // ACTIVE | UNACK | RESOLVED | ALL
  const [severityFilter, setSeverityFilter] = useState("ALL"); // ALL | CRITICAL | WARNING | WATCH
  const [query, setQuery] = useState("");

  const allAlerts = snapshot?.alert_history || snapshot?.alerts || [];

  const counts = useMemo(() => {
    const active = allAlerts.filter((a) => !a.resolved).length;
    const unack = allAlerts.filter((a) => !a.resolved && !a.acknowledged).length;
    const resolved = allAlerts.filter((a) => a.resolved).length;
    return { total: allAlerts.length, active, unack, resolved };
  }, [allAlerts]);

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    return allAlerts.filter((a) => {
      if (statusFilter === "ACTIVE" && a.resolved) return false;
      if (statusFilter === "UNACK" && (a.resolved || a.acknowledged)) return false;
      if (statusFilter === "RESOLVED" && !a.resolved) return false;
      if (severityFilter !== "ALL" && a.severity !== severityFilter) return false;
      if (q) {
        const hay = `${a.drain_code || ""} ${a.zone || ""} ${a.message || ""} ${a.bbmp_office_name || ""}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
  }, [allAlerts, statusFilter, severityFilter, query]);

  return (
    <div className="subview-stack">
      <section className="gov-section-header panel">
        <div>
          <span className="gov-eyebrow">EMERGENCY ALERT &amp; SLA OPERATIONS</span>
          <h1>BBMP Alert Management &amp; Resolution Queue</h1>
          <p className="gov-sub">
            Track severity, affected Bengaluru locations, acknowledgement state, crew dispatch ETAs, and resolution lifecycles in real time.
          </p>
        </div>

        <div className="alerts-filter-bar">
          <div className="pill-group" role="group" aria-label="Filter alerts by status">
            {[
              ["ACTIVE", `Active (${counts.active})`],
              ["UNACK", `Pending Ack (${counts.unack})`],
              ["RESOLVED", `Resolved (${counts.resolved})`],
              ["ALL", `All History (${counts.total})`],
            ].map(([id, label]) => (
              <button
                key={id}
                type="button"
                className={`pill-btn ${statusFilter === id ? "active" : ""}`}
                onClick={() => setStatusFilter(id)}
              >
                {label}
              </button>
            ))}
          </div>

          <div className="pill-group" role="group" aria-label="Filter alerts by severity">
            {["ALL", "CRITICAL", "WARNING", "WATCH"].map((sev) => (
              <button
                key={sev}
                type="button"
                className={`pill-btn ${severityFilter === sev ? "active" : ""}`}
                onClick={() => setSeverityFilter(sev)}
              >
                {sev === "ALL" ? "All Severities" : sev}
              </button>
            ))}
          </div>

          <div className="gov-search-box">
            <Search size={13} />
            <input
              type="text"
              aria-label="Filter alerts by zone, drain code, or BBMP office"
              placeholder="Search zone, drain code, BBMP office..."
              value={query}
              onChange={(e) => setQuery(e.target.value)}
            />
          </div>
        </div>
      </section>

      {filtered.length === 0 ? (
        <div className="panel gov-empty-state">
          <CheckCircle2 size={28} color="#22c55e" />
          <b>No Matching Alerts Found</b>
          <p>
            {statusFilter === "ACTIVE" && counts.total > 0
              ? "All active drainage alerts have been resolved cleanly. Switch to 'All History' or 'Resolved' to audit past incidents."
              : "No alerts match your current filters. Clear filters or simulate an event on the external simulator."}
          </p>
          {(statusFilter !== "ALL" || severityFilter !== "ALL" || query) && (
            <button
              type="button"
              className="btn-locate"
              onClick={() => {
                setStatusFilter("ALL");
                setSeverityFilter("ALL");
                setQuery("");
              }}
            >
              Show All Alerts
            </button>
          )}
        </div>
      ) : (
        <div className="alerts-table-list">
          {filtered.map((al) => {
            const isCrit = al.severity === "CRITICAL";
            const isWarn = al.severity === "WARNING";
            return (
              <article
                key={al.id}
                className={`panel alert-mgmt-card ${al.resolved ? "is-resolved" : isCrit ? "is-critical" : isWarn ? "is-warning" : ""}`}
              >
                <div className="amc-top">
                  <div className="amc-badges">
                    <span className={`sev-pill ${isCrit ? "crit" : isWarn ? "warn" : "watch"}`}>
                      <AlertTriangle size={11} /> {al.severity}
                    </span>
                    <span className={`ack-pill ${al.acknowledged ? "yes" : "no"}`}>
                      {al.acknowledged ? "Acknowledged" : "Pending Ack"}
                    </span>
                    <span className={`res-pill ${al.resolved ? "closed" : "open"}`}>
                      {al.resolved ? `Resolved (${al.status})` : `Open · ${al.status}`}
                    </span>
                    {al.sla_status && (
                      <span className="sla-chip">{al.sla_status === "WITHIN_SLA" ? "Within SLA" : "Extended ETA"}</span>
                    )}
                  </div>

                  <div className="amc-times">
                    <span><Clock size={11} /> Created: {fmtDateTime(al.created_at)}</span>
                    {al.decided_at && <span>Updated: {fmtDateTime(al.decided_at)}</span>}
                  </div>
                </div>

                <div className="amc-main">
                  <div>
                    <h3>
                      {al.zone} ({al.drain_code || "CITY"}) · <span>{al.risk_pct ?? 50}% Risk</span>
                    </h3>
                    <p className="amc-msg">{al.message}</p>
                  </div>
                  <div className="amc-office">
                    <div>
                      <Building2 size={13} color="#38bdf8" />
                      <b>{al.bbmp_office_name || al.bbmp_nearest?.office_name || "BBMP SWD Control"}</b>
                    </div>
                    <small>
                      {al.bbmp_distance_km ?? al.bbmp_nearest?.distance_km ?? "0.8"} km · Tel{" "}
                      {al.bbmp_phone || al.bbmp_nearest?.phone || "1533"} · Dispatch{" "}
                      <b>{al.dispatch_response_time_sec ?? 0.3}s</b> · Crew ETA{" "}
                      <b>~{al.estimated_arrival_min ?? al.bbmp_nearest?.estimated_arrival_min ?? 8}m</b>
                    </small>
                  </div>
                </div>

                {al.engineer_solution && (
                  <div className="amc-sol">
                    <b>Recommended Action:</b> {al.engineer_solution.title} ({al.engineer_solution.priority})
                  </div>
                )}

                <div className="amc-actions">
                  {al.drain_code && (
                    <button
                      type="button"
                      className="btn-locate"
                      onClick={() => onLocateDrain(al.drain_code, 16)}
                    >
                      <Navigation size={12} /> Locate on Map
                    </button>
                  )}

                  {!al.resolved && !al.acknowledged && (
                    <button
                      type="button"
                      className="handoff-chip"
                      disabled={busyAction}
                      onClick={() => onDecideAlert(al.id, "ACKNOWLEDGED")}
                    >
                      <ShieldCheck size={12} /> Acknowledge
                    </button>
                  )}

                  {!al.resolved && (
                    <>
                      <button
                        type="button"
                        className="btn-wa"
                        disabled={busyAction}
                        onClick={() => onConveyEngineer("WHATSAPP", al.drain_code, al.message)}
                      >
                        <Phone size={12} /> WhatsApp Engineer
                      </button>
                      <button
                        type="button"
                        className="handoff-chip"
                        disabled={busyAction}
                        onClick={() => onConveyEngineer("SMS", al.drain_code, al.message)}
                      >
                        Dispatch SMS
                      </button>
                      <button
                        type="button"
                        className="btn-oneclick-notify"
                        disabled={busyAction}
                        onClick={() => onDecideAlert(al.id, "CREW_DISPATCHED")}
                      >
                        <Siren size={12} /> Dispatch Crew / Fix
                      </button>
                      <button
                        type="button"
                        className="btn-resolve"
                        disabled={busyAction}
                        onClick={() => onDecideAlert(al.id, "RESOLVED")}
                      >
                        <CheckCircle2 size={12} /> Mark Resolved
                      </button>
                      <button
                        type="button"
                        className="handoff-chip"
                        disabled={busyAction}
                        onClick={() => onDecideAlert(al.id, "DISMISSED")}
                      >
                        <XCircle size={12} /> Dismiss
                      </button>
                    </>
                  )}

                  {!al.resolved && (
                    <button
                      type="button"
                      className="cp-locate-btn"
                      onClick={() => onOpenPopup(al.id)}
                    >
                      Open BBMP Popup
                    </button>
                  )}
                </div>
              </article>
            );
          })}
        </div>
      )}
    </div>
  );
}
