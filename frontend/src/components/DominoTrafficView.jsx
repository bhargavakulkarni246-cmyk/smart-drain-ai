import React from "react";
import {
  AlertTriangle,
  Ambulance,
  ArrowRight,
  CheckCircle2,
  GitBranch,
  Navigation,
  Route,
  ShieldCheck,
  Wrench,
} from "lucide-react";

export default function DominoTrafficView({
  snapshot,
  busyAction,
  onFixDomino,
  onTrafficAction,
  onLocateDrain,
}) {
  const cascades = snapshot?.domino_cascades || [];
  const reroutes = snapshot?.traffic_reroutes || [];

  return (
    <div className="subview-stack">
      <section className="gov-section-header panel">
        <div>
          <span className="gov-eyebrow">HYDRAULIC CASCADE MITIGATION &amp; BTP MOBILITY</span>
          <h1>Overflow Domino Effect Control &amp; Traffic Re-Routing</h1>
          <p className="gov-sub">
            Trace upstream blockages triggering downstream flood surges, deploy root-cause bypass relief, and coordinate Bengaluru Traffic Police (BTP) underpass detours + emergency ambulance corridors.
          </p>
        </div>
        <div className="domino-summary-chips">
          <span className={`domino-stat-pill ${cascades.length > 0 ? "warn" : "ok"}`}>
            <GitBranch size={13} /> Domino Chains: <b>{cascades.length}</b>
          </span>
          <span className={`domino-stat-pill ${reroutes.length > 0 ? "warn" : "ok"}`}>
            <Route size={13} /> Traffic Reroutes: <b>{reroutes.length}</b>
          </span>
        </div>
      </section>

      <div className="domino-traffic-grid">
        {/* LEFT COLUMN: OVERFLOW DOMINO CASCADE ENGINE */}
        <section className="panel dt-col">
          <div className="panel-head">
            <h2><GitBranch size={15} color="#f97316" /> Overflow Domino Cascade Chains ({cascades.length})</h2>
            <span className="fc-badge">{cascades.filter((c) => !c.fix_active).length} Uncontained</span>
          </div>

          {cascades.length === 0 ? (
            <div className="gov-empty-state compact">
              <CheckCircle2 size={26} color="#22c55e" />
              <b>Zero Downstream Domino Spillover</b>
              <p>
                No upstream drain overflow is cascading down Bengaluru's 6 valley lines. If an upstream drain exceeds 40% risk or 72% depth, its downstream domino wave and root-fix plan appear here automatically.
              </p>
            </div>
          ) : (
            <div className="dt-list">
              {cascades.map((cas) => (
                <article key={cas.root_code} className={`domino-card ${cas.fix_active ? "contained" : "active"}`}>
                  <div className="domino-card-head">
                    <div>
                      <span className={`sev-pill ${cas.fix_active ? "watch" : cas.cascade_severity === "ACTIVE_SPILL" ? "crit" : "warn"}`}>
                        {cas.fix_active ? "CONTAINED · RELIEVING" : cas.cascade_severity.replace("_", " ")}
                      </span>
                      <h3>
                        Root Bottleneck: {cas.root_zone} ({cas.root_code})
                      </h3>
                      <small>
                        Root Risk: <b>{cas.root_risk_pct}%</b> · Blockage: <b>{cas.root_blockage_pct}%</b> · Depth: <b>{cas.root_depth_pct}%</b> · Domino Index: <b>{cas.domino_risk_score}</b>
                      </small>
                    </div>
                  </div>

                  <div className="domino-chain-strip" aria-label="Downstream domino propagation chain">
                    <div className="domino-node root">
                      <small>ROOT</small>
                      <b>{cas.root_code}</b>
                      <span>{cas.root_risk_pct}%</span>
                    </div>
                    {cas.affected_chain.map((hop) => (
                      <React.Fragment key={hop.code}>
                        <ArrowRight size={14} className="domino-arrow" />
                        <button
                          type="button"
                          className="domino-node hop"
                          onClick={() => onLocateDrain(hop.code, 15.5)}
                          title={`${hop.zone} (${hop.code}) · +${hop.spill_surge_lps} L/s surge in ~${hop.eta_impact_min}m`}
                        >
                          <small>+{hop.eta_impact_min}m · +{hop.spill_surge_lps} L/s</small>
                          <b>{hop.code}</b>
                          <span>{hop.current_risk_pct}% → {hop.projected_domino_risk_pct}%</span>
                        </button>
                      </React.Fragment>
                    ))}
                  </div>

                  <div className="domino-fix-note">
                    <b>AI Fix Strategy:</b> {cas.recommended_fix}
                  </div>

                  <div className="dt-actions">
                    <button
                      type="button"
                      className="btn-locate"
                      onClick={() => onLocateDrain(cas.root_code, 16)}
                    >
                      <Navigation size={12} /> Locate Root
                    </button>
                    {cas.fix_active ? (
                      <span className="deployed-pill">
                        <ShieldCheck size={13} /> Bypass &amp; Hydro-Jet Active
                      </span>
                    ) : (
                      <button
                        type="button"
                        className="btn-oneclick-notify"
                        disabled={busyAction}
                        onClick={() => onFixDomino(cas.root_code, "CONTAIN_AND_CLEAR")}
                      >
                        <Wrench size={12} /> Fix Domino Root (Bypass + Crew)
                      </button>
                    )}
                  </div>
                </article>
              ))}
            </div>
          )}
        </section>

        {/* RIGHT COLUMN: BENGALURU TRAFFIC RE-ROUTING & UNDERPASS FIXES */}
        <section className="panel dt-col">
          <div className="panel-head">
            <h2><Route size={15} color="#38bdf8" /> Traffic Re-Routing &amp; Underpass Protection ({reroutes.length})</h2>
            <span className="fc-badge">{reroutes.filter((r) => r.diversion_active).length} Detours Live</span>
          </div>

          {reroutes.length === 0 ? (
            <div className="gov-empty-state compact">
              <CheckCircle2 size={26} color="#22c55e" />
              <b>All Road Corridors &amp; Underpasses Clear</b>
              <p>
                Silk Board, KR Market Underpass, Manyata ORR, Nayandahalli, Marathahalli, and Hebbal show normal road clearance with zero waterlogging diversions required.
              </p>
            </div>
          ) : (
            <div className="dt-list">
              {reroutes.map((rt) => (
                <article key={rt.corridor_id} className={`traffic-card ${rt.diversion_active ? "diverting" : ""}`}>
                  <div className="domino-card-head">
                    <div>
                      <span className={`sev-pill ${rt.diversion_active ? "watch" : rt.risk_pct > 75 ? "crit" : "warn"}`}>
                        {rt.btp_status.replaceAll("_", " ")}
                      </span>
                      <h3>{rt.road_name}</h3>
                      <small>
                        Linked Drain: <b>{rt.drain_code} ({rt.zone})</b> · Risk <b>{rt.risk_pct}%</b> · Est. Delay{" "}
                        <b>~{rt.estimated_delay_min} min</b> ({rt.commuter_impact})
                      </small>
                    </div>
                  </div>

                  <div className="traffic-detour-box">
                    <div>
                      <small><AlertTriangle size={11} color="#f97316" /> Hazard:</small>{" "}
                      <b>{rt.underpass_hazard.replaceAll("_", " ")}</b>
                      {rt.in_domino_path && <span className="sla-chip" style={{ marginLeft: 6 }}>Domino Surge Impacted</span>}
                    </div>
                    <div>
                      <small><Route size={11} color="#38bdf8" /> BTP Detour:</small> {rt.detour_route}
                    </div>
                    <div>
                      <small><Ambulance size={11} color="#4ade80" /> Ambulance Green Route:</small> {rt.ambulance_corridor}
                    </div>
                    <div className="alt-chips">
                      {rt.alternate_corridors.map((alt) => (
                        <span key={alt} className="equip-chip">{alt}</span>
                      ))}
                    </div>
                  </div>

                  <div className="dt-actions">
                    <button
                      type="button"
                      className="btn-locate"
                      onClick={() => onLocateDrain(rt.drain_code, 16)}
                    >
                      <Navigation size={12} /> Locate Junction
                    </button>

                    {!rt.diversion_active && (
                      <button
                        type="button"
                        className="handoff-chip"
                        disabled={busyAction}
                        onClick={() => onTrafficAction(rt.drain_code, "ACTIVATE_DIVERSION")}
                      >
                        <Route size={12} /> Activate BTP Detour
                      </button>
                    )}

                    {!(rt.diversion_active && rt.fix_active) ? (
                      <button
                        type="button"
                        className="btn-oneclick-notify"
                        disabled={busyAction}
                        onClick={() => onTrafficAction(rt.drain_code, "FIX_CORRIDOR")}
                      >
                        <Wrench size={12} /> Reroute + Fix Drain
                      </button>
                    ) : (
                      <span className="deployed-pill">
                        <ShieldCheck size={13} /> Detour &amp; Drain Fix Active
                      </span>
                    )}

                    {rt.diversion_active && (
                      <button
                        type="button"
                        className="btn-resolve"
                        disabled={busyAction}
                        onClick={() => onTrafficAction(rt.drain_code, "CLEAR_DIVERSION")}
                      >
                        Clear Detour
                      </button>
                    )}
                  </div>
                </article>
              ))}
            </div>
          )}
        </section>
      </div>
    </div>
  );
}
