import React, { useEffect, useMemo, useState, useCallback, useRef } from "react";
import L from "leaflet";
import {
  MapContainer,
  TileLayer,
  Marker,
  Circle,
  Polyline,
  Popup,
  Tooltip as MapTooltip,
  useMap,
  useMapEvents,
} from "react-leaflet";
import {
  Activity,
  AlertTriangle,
  BarChart3,
  Bot,
  Brain,
  Building2,
  CheckCircle2,
  ClipboardList,
  Clock,
  CloudRain,
  Copy,
  Cpu,
  Download,
  Droplets,
  ExternalLink,
  GitBranch,
  Layers,
  Lock,
  Map as MapIcon,
  MapPin,
  Menu,
  Navigation,
  Phone,
  Radio,
  RotateCcw,
  Route,
  Search,
  Send,
  ShieldAlert,
  ShieldCheck,
  Siren,
  Unlock,
  Wrench,
  X,
} from "lucide-react";
import {
  ComposedChart,
  Area,
  Line,
  XAxis,
  YAxis,
  Tooltip,
  ResponsiveContainer,
} from "recharts";
import { BENGALURU_PLACES } from "./bengaluruPlaces";
import ExternalSimulator from "./ExternalSimulator";
import AnalyticsView from "./components/AnalyticsView";
import AlertsView from "./components/AlertsView";
import DominoTrafficView from "./components/DominoTrafficView";

const getWsUrl = () => {
  const proto = window.location.protocol === "https:" ? "wss" : "ws";
  return `${proto}://${window.location.host}/ws/live`;
};

const REGION_VIEWS = [
  { id: "ALL", label: "All Bengaluru", center: [12.9716, 77.5946], zoom: 12 },
  { id: "CENTRAL", label: "Central & Basavanagudi", center: [12.958, 77.582], zoom: 14 },
  { id: "ORR", label: "Silk Board & ORR", center: [12.933, 77.658], zoom: 13 },
  { id: "NORTH", label: "Manyata & Hebbal", center: [13.046, 77.606], zoom: 13 },
  { id: "WEST", label: "Nayandahalli & West", center: [12.942, 77.530], zoom: 13 },
];

function getLineRiskState(riskPct, blockageState = null) {
  if (riskPct > 75 || blockageState === "BLOCKED_NOW") {
    return { band: "RED", label: "Red Line (Hazardous / Blocked)", short: "Hazardous", color: "#ef4444", tier: "red" };
  }
  if (riskPct > 40 || blockageState === "HIGH_POTENTIAL" || blockageState === "MODERATE_POTENTIAL") {
    return { band: "YELLOW", label: "Yellow Line (Watch / Potential)", short: "Watch", color: "#eab308", tier: "yellow" };
  }
  return { band: "GREEN", label: "Green Line (Safe)", short: "Safe", color: "#22c55e", tier: "green" };
}

const DrainBeacon = React.memo(
  function DrainBeacon({ node, isSelected, showCatchment, onSelect, registerMarkerRef }) {
    const { drain, reading, assessment } = node;
    const riskScore = assessment?.flood_risk_score ?? 10;
    const blockageState = assessment?.blockage_state || "LOW_POTENTIAL";
    const tier10 = assessment?.risk_tier_10 ?? 10;
    const lineState = getLineRiskState(riskScore, blockageState);
    const speedStr = reading ? reading.water_speed_mps.toFixed(1) : "—";
    const depthPct = reading
      ? Math.round((reading.water_level_cm / Math.max(1, drain.depth_cm)) * 100)
      : 0;
    const showTag = isSelected || lineState.tier !== "green";

    const icon = useMemo(() => {
      const html = `
        <div class="gis-sensor tier-${lineState.tier} ${isSelected ? "selected" : ""}">
          ${lineState.tier !== "green" ? `<span class="gis-pulse" style="border-color:${lineState.color}"></span>` : ""}
          <span class="gis-pin" style="background:${lineState.color}">
            <span class="gis-pin-inner"></span>
          </span>
          ${
            showTag
              ? `<div class="gis-callout" style="border-left-color:${lineState.color}">
                   <b>${drain.zone} (${tier10}%)</b>
                   <span>${lineState.short} · ${depthPct}% depth · ${speedStr} m/s</span>
                 </div>`
              : ""
          }
        </div>
      `;
      return L.divIcon({
        className: "beacon-wrapper",
        html,
        iconSize: [22, 22],
        iconAnchor: [11, 11],
      });
    }, [drain.zone, lineState.color, lineState.short, lineState.tier, speedStr, depthPct, tier10, isSelected, showTag]);

    return (
      <>
        {showCatchment && lineState.tier !== "green" && (
          <Circle
            center={[drain.latitude, drain.longitude]}
            radius={lineState.tier === "red" ? 760 : 480}
            pathOptions={{
              color: lineState.color,
              fillColor: lineState.color,
              fillOpacity: lineState.tier === "red" ? 0.26 : 0.14,
              weight: lineState.tier === "red" ? 2.2 : 1.5,
              dashArray: lineState.tier === "red" ? undefined : "4 4",
            }}
          />
        )}
        <Marker
          position={[drain.latitude, drain.longitude]}
          icon={icon}
          ref={(m) => registerMarkerRef && registerMarkerRef(drain.id, m)}
          eventHandlers={{ click: () => onSelect(drain.id) }}
        >
          <Popup>
            <div className="map-popup">
              <b>
                {drain.zone} ({drain.code})
              </b>
              <div>{drain.name}</div>
              <div>
                Risk: <b>{tier10}%</b> ({lineState.short}) | Depth: <b>{reading?.water_level_cm ?? "—"} cm ({depthPct}%)</b>
              </div>
              <div>
                Speed: <b>{reading?.water_speed_mps?.toFixed(2) ?? "—"} m/s</b> | Flow:{" "}
                <b>{reading?.flow_rate_lps ?? "—"}/{drain.capacity_lps} L/s</b>
              </div>
              <div>
                Blockage: <b>{blockageState}</b> ({assessment?.potential_blockage_score ?? 0}%)
              </div>
              <div>
                Authority: <b>{node.bbmp_nearest?.office_name}</b> ({node.bbmp_nearest?.phone})
              </div>
            </div>
          </Popup>
        </Marker>
      </>
    );
  },
  (prev, next) =>
    prev.isSelected === next.isSelected &&
    prev.showCatchment === next.showCatchment &&
    prev.node.assessment?.flood_risk_score === next.node.assessment?.flood_risk_score &&
    prev.node.assessment?.blockage_state === next.node.assessment?.blockage_state &&
    prev.node.reading?.water_level_cm === next.node.reading?.water_level_cm &&
    prev.node.reading?.water_speed_mps?.toFixed(1) === next.node.reading?.water_speed_mps?.toFixed(1)
);

const CORE_PLACE_IDS = new Set([
  "bld-vidhana",
  "bld-bbmp",
  "bld-bmsce",
  "bld-iisc",
  "trn-majestic",
  "tp-manyata",
  "tp-ecospace",
  "tp-itpl",
  "fld-silkboard",
  "fld-nayandahalli",
]);

const PlaceMarker = React.memo(function PlaceMarker({ place, compact, onClickPlace }) {
  const isHotspot = place.category === "Flood Hotspot" || place.riskTag === "HIGH-RISK FLOOD ZONE";
  const badgeColor =
    place.riskTag === "HIGH-RISK FLOOD ZONE"
      ? "#f97316"
      : place.category === "Lake"
      ? "#06b6d4"
      : place.category === "Tech Park"
      ? "#8b5cf6"
      : place.category === "Transit"
      ? "#38bdf8"
      : "#cbd5e1";

  const icon = useMemo(
    () =>
      L.divIcon({
        className: "place-pin-wrap",
        html: compact
          ? `<div class="place-dot-only" title="${place.name}" style="background:${badgeColor}"></div>`
          : `<div class="place-tag ${isHotspot ? "hotspot" : ""}" style="border-color:${badgeColor}">
               <span class="place-dot" style="background:${badgeColor}"></span>
               <span class="place-txt">${place.name.split("(")[0].trim()}</span>
             </div>`,
        iconSize: compact ? [12, 12] : [140, 20],
        iconAnchor: compact ? [6, 6] : [10, 10],
      }),
    [place.name, badgeColor, isHotspot, compact]
  );

  return (
    <Marker
      position={[place.lat, place.lon]}
      icon={icon}
      eventHandlers={{ click: () => onClickPlace(place) }}
    >
      {compact && <MapTooltip direction="top" offset={[0, -6]}>{place.name}</MapTooltip>}
      <Popup>
        <div className="map-popup">
          <b>{place.name}</b>
          <div>
            {place.area} · {place.category}
          </div>
          <div>
            Flood Classification: <b>{place.riskTag}</b>
          </div>
          <div>
            Nearest Monitored Drain: <b>{place.nearestDrain}</b>
          </div>
        </div>
      </Popup>
    </Marker>
  );
});

function BbmpOfficeMarker({ office }) {
  const icon = useMemo(
    () =>
      L.divIcon({
        className: "bbmp-office-icon",
        html: `<div class="bbmp-pin" title="${office.office_name}">BBMP</div>`,
        iconSize: [38, 18],
        iconAnchor: [19, 9],
      }),
    [office.office_name]
  );
  return (
    <Marker position={[office.latitude, office.longitude]} icon={icon}>
      <Popup>
        <div className="map-popup">
          <b>{office.office_name}</b>
          <div>{office.ward}</div>
          <div>Authority: {office.authority_to_reach}</div>
          <div>
            Phone: <b>{office.phone}</b> | Helpline: <b>{office.helpline}</b>
          </div>
        </div>
      </Popup>
    </Marker>
  );
}

function MapController({ regionFilter, flyTarget, panTarget, nodes, mapActive, onZoomChange }) {
  const map = useMap();
  const initialDone = useRef(false);
  const onZoomRef = useRef(onZoomChange);
  onZoomRef.current = onZoomChange;

  useMapEvents({
    zoomend: () => onZoomRef.current(map.getZoom()),
    moveend: () => map.invalidateSize({ animate: false, pan: false }),
  });

  useEffect(() => {
    const container = map.getContainer();
    const syncSize = () => map.invalidateSize({ animate: false, pan: false });
    const t1 = setTimeout(syncSize, 120);
    const t2 = setTimeout(syncSize, 450);
    let ro = null;
    if (typeof ResizeObserver !== "undefined" && container) {
      ro = new ResizeObserver(syncSize);
      ro.observe(container);
    }
    window.addEventListener("resize", syncSize, { passive: true });
    return () => {
      clearTimeout(t1);
      clearTimeout(t2);
      if (ro) ro.disconnect();
      window.removeEventListener("resize", syncSize);
    };
  }, [map]);

  useEffect(() => {
    if (!mapActive) {
      map.dragging.disable();
      map.scrollWheelZoom.disable();
      map.doubleClickZoom.disable();
      map.boxZoom.disable();
      map.touchZoom.disable();
    } else {
      map.dragging.enable();
      map.scrollWheelZoom.enable();
      map.doubleClickZoom.enable();
      map.boxZoom.enable();
      map.touchZoom.enable();
    }
  }, [mapActive, map]);

  useEffect(() => {
    if (!nodes.length) return;
    if (!initialDone.current && regionFilter === "ALL") {
      const pts = nodes.map((n) => [n.drain.latitude, n.drain.longitude]);
      map.fitBounds(pts, { padding: [32, 32], maxZoom: 12 });
      onZoomRef.current(map.getZoom());
      initialDone.current = true;
      return;
    }
    const preset = REGION_VIEWS.find((r) => r.id === regionFilter);
    if (preset) map.flyTo(preset.center, preset.zoom, { duration: 0.55 });
  }, [regionFilter, map, nodes.length]);

  useEffect(() => {
    if (flyTarget?.lat && flyTarget?.lon) {
      map.flyTo([flyTarget.lat, flyTarget.lon], flyTarget.zoom || 15, { duration: 0.65 });
    }
  }, [flyTarget, map]);

  useEffect(() => {
    if (panTarget?.lat && panTarget?.lon && mapActive) {
      map.panTo([panTarget.lat, panTarget.lon], { animate: true, duration: 0.45 });
    }
  }, [panTarget, mapActive, map]);

  return null;
}

function LiveClock() {
  const [now, setNow] = useState(() => new Date());
  useEffect(() => {
    const id = setInterval(() => setNow(new Date()), 1000);
    return () => clearInterval(id);
  }, []);
  return (
    <div className="clock-pill">
      <Clock size={12} />
      <span>
        {now.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" })} IST
      </span>
    </div>
  );
}

function CommandCenter() {
  const [viewTab, setViewTab] = useState("operations"); // operations | analytics | alerts | domino
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const [snapshot, setSnapshot] = useState(null);
  const [selectedId, setSelectedId] = useState(null);
  const [initialLoading, setInitialLoading] = useState(true);
  const [globalError, setGlobalError] = useState(null);

  // Map & Place Search state
  const [basemap, setBasemap] = useState("street");
  const [tileFallback, setTileFallback] = useState(false);
  const tileErrCountRef = useRef(0);
  const [regionFilter, setRegionFilter] = useState("ALL");
  const [flyTarget, setFlyTarget] = useState(null);
  const [panTarget, setPanTarget] = useState(null);
  const [mapLocked, setMapLocked] = useState(false);
  const [mapInteractive, setMapInteractive] = useState(false);
  const mapWrapperRef = useRef(null);
  const [mapZoom, setMapZoom] = useState(12);
  const [forecastHorizon, setForecastHorizon] = useState("now");
  const [searchQuery, setSearchQuery] = useState("");
  const [searchedPin, setSearchedPin] = useState(null);
  const [searchBusy, setSearchBusy] = useState(false);
  const [searchNotice, setSearchNotice] = useState(null);
  const [layers, setLayers] = useState({
    lines: true,
    buildings: true,
    hotspots: true,
    sensors: true,
    bbmp: true,
    catchment: true,
  });

  // Persistent Auth Session & Selected Auto-Deploy state
  const [authToken, setAuthToken] = useState(() => localStorage.getItem("sd_token") || "");
  const [currentUser, setCurrentUser] = useState(() => {
    try {
      return JSON.parse(localStorage.getItem("sd_officer") || "null");
    } catch {
      return null;
    }
  });

  const [busyAction, setBusyAction] = useState(false);
  const [autoDeploySelected, setAutoDeploySelected] = useState(false);
  const [actionFeedback, setActionFeedback] = useState(null);
  const autoDeployedRef = useRef(new Set());
  const markerRefs = useRef({});
  const lastSeenIncidentRef = useRef(null);
  const [logNote, setLogNote] = useState("");
  const [copiedUrl, setCopiedUrl] = useState(false);
  const [lanSimUrl, setLanSimUrl] = useState(`${window.location.origin}/simulator`);

  // Engineer Conveyance preview modal
  const [dispatchPreview, setDispatchPreview] = useState(null);

  // Thinking Assistant + Alert Notifier + BBMP Dispatch Popup
  const [copilotOpen, setCopilotOpen] = useState(false);
  const [copilotInput, setCopilotInput] = useState("");
  const [copilotBusy, setCopilotBusy] = useState(false);
  const [notifiedAlertKey, setNotifiedAlertKey] = useState(null);
  const [rightTab, setRightTab] = useState("corridors");
  const [rankingMode, setRankingMode] = useState("trains");
  const [addressedAlertIds, setAddressedAlertIds] = useState(() => new Set());
  const [forcedPopupAlertId, setForcedPopupAlertId] = useState(null);
  const copilotFeedEndRef = useRef(null);
  const seenBriefingIdsRef = useRef(new Set());
  const [latestPreAlert, setLatestPreAlert] = useState(null);
  const [copilotMessages, setCopilotMessages] = useState([
    {
      id: "init",
      sender: "ai",
      text: "SmartDrain Thinking Assistant ready. Ask about overflow domino cascades, Bengaluru traffic rerouting & fixes, obstruction forecasts, hydraulic risk ranking, or BBMP SLA dispatch.",
      suggestions: [
        "Analyze domino cascade",
        "Traffic rerouting status",
        "Obstruction forecast",
        "Hydraulic risk ranking",
      ],
    },
  ]);

  const applySnapshot = useCallback((data) => {
    if (!data || !Array.isArray(data.nodes)) return;
    setSnapshot(data);
    setInitialLoading(false);
    setGlobalError(null);
    setSelectedId((prev) => {
      if (prev && data.nodes.some((n) => n.drain.id === prev)) return prev;
      return data.nodes[0]?.drain.id ?? null;
    });
  }, []);

  const fetchNetwork = useCallback(async () => {
    try {
      const [netRes, healthRes] = await Promise.all([
        fetch("/api/network"),
        fetch("/api/health").catch(() => null),
      ]);
      if (netRes.ok) {
        applySnapshot(await netRes.json());
      } else {
        setGlobalError("Unable to load live drainage telemetry from backend API.");
        setInitialLoading(false);
      }
      if (healthRes && healthRes.ok) {
        const h = await healthRes.json();
        if (
          h?.simulator_lan_url &&
          (window.location.hostname === "localhost" || window.location.hostname === "127.0.0.1")
        ) {
          setLanSimUrl(h.simulator_lan_url);
        }
      }
    } catch {
      setGlobalError("Backend server unreachable. Verify SmartDrain FastAPI service on port 8000.");
      setInitialLoading(false);
    }
  }, [applySnapshot]);

  // Click-to-Activate Map: clicking outside map or pressing Esc returns scroll control to full screen
  useEffect(() => {
    if (!mapInteractive) return;
    const handleOutsideClick = (e) => {
      if (mapWrapperRef.current && !mapWrapperRef.current.contains(e.target)) {
        setMapInteractive(false);
      }
    };
    const handleEsc = (e) => {
      if (e.key === "Escape") setMapInteractive(false);
    };
    document.addEventListener("pointerdown", handleOutsideClick);
    window.addEventListener("keydown", handleEsc);
    return () => {
      document.removeEventListener("pointerdown", handleOutsideClick);
      window.removeEventListener("keydown", handleEsc);
    };
  }, [mapInteractive]);

  // Auto-fly map when a remote Photo Incident arrives from /simulator
  useEffect(() => {
    const topInc = snapshot?.incidents?.[0];
    if (!topInc?.ticket_code) return;
    if (lastSeenIncidentRef.current === null) {
      lastSeenIncidentRef.current = topInc.ticket_code;
      return;
    }
    if (lastSeenIncidentRef.current !== topInc.ticket_code) {
      lastSeenIncidentRef.current = topInc.ticket_code;
      setViewTab("operations");
      setFlyTarget({ lat: topInc.latitude, lon: topInc.longitude, zoom: 16.5, ts: Date.now() });
      const match = (snapshot?.nodes || []).find((n) => n.drain.code === topInc.drain_code);
      if (match) setSelectedId(match.drain.id);
    }
  }, [snapshot?.incidents, snapshot?.nodes]);

  // Auto-authenticate User 1 on startup
  useEffect(() => {
    const autoSignIn = async () => {
      try {
        const res = await fetch("/api/auth/login", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ badge_id: "BBMP-CMD-01", pin: "1533" }),
        });
        if (res.ok) {
          const data = await res.json();
          setAuthToken(data.token);
          setCurrentUser(data.officer);
          localStorage.setItem("sd_token", data.token);
          localStorage.setItem("sd_officer", JSON.stringify(data.officer));
          if (data.snapshot) applySnapshot(data.snapshot);
        }
      } catch {
        // handled by fetchNetwork
      }
    };
    autoSignIn();
  }, [applySnapshot]);

  useEffect(() => {
    fetchNetwork();
    let ws;
    let retryTimer;

    const connectWs = () => {
      ws = new WebSocket(getWsUrl());
      ws.onclose = () => {
        retryTimer = setTimeout(connectWs, 2000);
      };
      ws.onerror = () => ws.close();
      ws.onmessage = (evt) => {
        try {
          const msg = JSON.parse(evt.data);
          if (msg.type === "tick") applySnapshot(msg);
        } catch {
          // ignore
        }
      };
    };

    connectWs();
    return () => {
      clearTimeout(retryTimer);
      if (ws) ws.close();
    };
  }, [fetchNetwork, applySnapshot]);

  const nodes = snapshot?.nodes || [];
  const riskRanking = snapshot?.risk_ranking || [];
  const flowRiskSummary = snapshot?.flow_risk_summary || {};
  const blockageOutlook = snapshot?.blockage_outlook || { existing_blocked: [], potential_blockages: [] };
  const dominoCascades = snapshot?.domino_cascades || [];
  const trafficReroutes = snapshot?.traffic_reroutes || [];
  const valleyLines = snapshot?.valley_lines || [];
  const rajakaluveLines = snapshot?.rajakaluve_lines || [];
  const weather = snapshot?.weather || {};
  const alerts = snapshot?.alerts || [];
  const bbmpOffices = snapshot?.bbmp_offices || [];
  const logs = snapshot?.logs || [];
  const agent = snapshot?.agent || {
    enabled: false,
    mode: "MANUAL_STANDBY",
    current_focus: "Monitoring 20 Bengaluru Corridors",
    llm_provider: "SmartDrain ReAct Tool-Agent",
    regulation_stats: {},
    proactive_briefings: [],
    thoughts: [],
  };
  const maxRiskTier10 = snapshot?.max_risk_tier_10 || 10;

  // LIVE MONITORING 6 CORE METRICS (computed strictly from backend nodes & alerts)
  const liveKpis = useMemo(() => {
    const totalLocations = nodes.length;
    const onlineNodes = nodes.filter((n) => n.reading?.sensor_online !== false);
    const healthySensors = nodes.filter(
      (n) => n.reading?.sensor_online !== false && (n.assessment?.flood_risk_score ?? 10) <= 40
    ).length;
    const activeBlockages =
      blockageOutlook.existing_count ??
      nodes.filter((n) => n.assessment?.blockage_state === "BLOCKED_NOW").length;
    const potentialBlockages = blockageOutlook.potential_count ?? 0;
    const highRiskNodes = nodes.filter((n) => (n.assessment?.flood_risk_score ?? 10) > 40);
    const criticalNodesCount = nodes.filter((n) => (n.assessment?.flood_risk_score ?? 10) > 75).length;
    const criticalAlerts = alerts.filter((a) => a.severity === "CRITICAL").length;
    const unackAlerts = alerts.filter((a) => !a.acknowledged).length;

    const corridorRains = nodes
      .map((n) => n.reading?.rainfall_mm_hr)
      .filter((v) => typeof v === "number");
    const avgTelemetryRain = corridorRains.length
      ? corridorRains.reduce((acc, v) => acc + v, 0) / corridorRains.length
      : 0;
    const overrideRain = snapshot?.simulation?.rainfall_override_mm_hr;
    const effectiveRain =
      overrideRain != null
        ? Number(overrideRain)
        : Math.max(Number(weather.current_rain_mm_hr ?? 0), avgTelemetryRain);

    return {
      totalLocations,
      onlineCount: onlineNodes.length,
      healthySensors,
      activeBlockages,
      potentialBlockages,
      highRiskCount: highRiskNodes.length,
      criticalNodesCount,
      criticalAlerts,
      totalActiveAlerts: alerts.length,
      unackAlerts,
      effectiveRain,
    };
  }, [nodes, blockageOutlook, alerts, weather, snapshot?.simulation?.rainfall_override_mm_hr]);

  const selectedNode = useMemo(
    () => nodes.find((n) => n.drain.id === selectedId) || nodes[0] || null,
    [nodes, selectedId]
  );

  const history = useMemo(() => {
    if (!selectedNode || !snapshot?.histories) return [];
    const raw = snapshot.histories[String(selectedNode.drain.id)] || [];
    return raw.map((r) => ({
      time: new Date(r.timestamp).toLocaleTimeString([], {
        hour: "2-digit",
        minute: "2-digit",
        second: "2-digit",
      }),
      level: r.water_level_cm,
      speed: r.water_speed_mps,
    }));
  }, [selectedNode, snapshot?.histories]);

  const sortedNodes = useMemo(() => {
    return [...nodes].sort((a, b) => {
      const ra = a.assessment?.flood_risk_score ?? 10;
      const rb = b.assessment?.flood_risk_score ?? 10;
      if (rb !== ra) return rb - ra;
      return a.drain.code.localeCompare(b.drain.code);
    });
  }, [nodes]);

  const problemNodes = useMemo(
    () => sortedNodes.filter((n) => (n.assessment?.flood_risk_score ?? 0) > 40),
    [sortedNodes]
  );

  const topAlert = alerts[0] || null;
  const topAlertNode = topAlert ? nodes.find((n) => n.drain.id === topAlert.drain_id) : null;
  const topProblemNode = problemNodes[0] || topAlertNode || null;
  const hasProblem = Boolean(topProblemNode);
  const topRiskPct = topProblemNode?.assessment?.risk_tier_10 ?? maxRiskTier10;
  const topLineState = getLineRiskState(topProblemNode?.assessment?.flood_risk_score ?? maxRiskTier10);

  const topAlertForProblem = alerts.find((a) => a.drain_code === topProblemNode?.drain?.code) || topAlert;
  const currentAlertSignature = topProblemNode ? `${topProblemNode.drain.code}-${topRiskPct}` : null;
  const isUnnotifiedProblem = Boolean(
    hasProblem && !topAlertForProblem?.acknowledged && currentAlertSignature !== notifiedAlertKey
  );

  const isAlertAddressed = useCallback(
    (al) => {
      if (!al) return true;
      if (addressedAlertIds.has(al.id)) return true;
      if (al.acknowledged || al.authority_decision) return true;
      return ["CREW_DISPATCHED", "PUBLIC_ALERT_ISSUED", "DIVERSION_ACTIVE", "DISMISSED", "RESOLVED"].includes(
        al.status
      );
    },
    [addressedAlertIds]
  );

  const popupAlert = useMemo(() => {
    if (forcedPopupAlertId != null) {
      return alerts.find((a) => a.id === forcedPopupAlertId) || null;
    }
    return alerts.find((a) => !isAlertAddressed(a)) || null;
  }, [alerts, forcedPopupAlertId, isAlertAddressed]);

  useEffect(() => {
    if (copilotOpen) {
      copilotFeedEndRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
    }
  }, [copilotMessages, copilotBusy, copilotOpen]);

  const selectedAlert = alerts.find((a) => a.drain_code === selectedNode?.drain?.code) || null;
  const selectedRiskScore = selectedNode?.assessment?.flood_risk_score ?? 10;
  const selectedRiskTier = selectedNode?.assessment?.risk_tier_10 ?? 10;
  const selectedHasError = Boolean(
    selectedNode && (selectedRiskScore > 40 || selectedNode.reading?.sensor_online === false)
  );
  const selectedIsDeployed = Boolean(selectedAlert?.acknowledged && selectedAlert?.authority_decision);

  const seriousEmergency = Boolean(
    snapshot?.public_alert_active ||
      problemNodes.some((n) => (n.assessment?.flood_risk_score ?? 0) > 75)
  );

  // Thinking Assistant 4-stage live pipeline data
  const liveThinkingSteps = useMemo(() => {
    const topFlow = riskRanking[0];
    const topCascade = dominoCascades[0];
    const topReroute = trafficReroutes[0];
    return [
      {
        stage: "1. TELEMETRY",
        state: problemNodes.length > 0 ? "warn" : "ok",
        text: topFlow
          ? `Peak FRI ${topFlow.flow_risk_index}/100 at ${topFlow.zone} (${topFlow.code})`
          : "Monitoring 20 corridors",
      },
      {
        stage: "2. DOMINO TRACE",
        state: topCascade && !topCascade.fix_active ? "crit" : topCascade ? "ok" : "idle",
        text: topCascade
          ? `${topCascade.root_code} impacts ${topCascade.affected_count} downstream (${topCascade.fix_active ? "CONTAINED" : "SPILL RISK"})`
          : "0 active downstream spill chains",
      },
      {
        stage: "3. TRAFFIC CHECK",
        state: topReroute && !topReroute.diversion_active ? "warn" : topReroute ? "ok" : "idle",
        text: topReroute
          ? `${topReroute.road_name.split("&")[0].trim()} · ${topReroute.diversion_active ? "DETOUR LIVE" : "REROUTE NEEDED"}`
          : "All underpasses flowing normally",
      },
      {
        stage: "4. ACTION PLAN",
        state: agent.enabled ? "ok" : "idle",
        text: agent.thoughts?.[0]?.title || "Standby — ready for one-click dispatch",
      },
    ];
  }, [riskRanking, dominoCascades, trafficReroutes, problemNodes.length, agent]);

  useEffect(() => {
    const briefings = agent?.proactive_briefings || [];
    if (!briefings.length) return;
    const fresh = [...briefings]
      .reverse()
      .filter((b) => b?.id && !seenBriefingIdsRef.current.has(b.id));
    if (!fresh.length) return;

    for (const b of fresh) {
      seenBriefingIdsRef.current.add(b.id);
    }
    const newestPre = [...fresh].reverse().find((b) => b.kind === "PRE_BLOCKAGE_ALERT" || b.kind === "AUTONOMOUS_DISPATCH");
    if (newestPre) setLatestPreAlert(newestPre);

    setCopilotMessages((prev) => [
      ...prev,
      ...fresh.map((b) => ({
        id: `pro-${b.id}`,
        sender: "ai",
        isAlert: b.kind === "AUTONOMOUS_DISPATCH" || b.kind === "PRE_BLOCKAGE_ALERT",
        isProactive: true,
        kind: b.kind,
        drainCode: b.drain_code,
        reasoning_trace: [
          `PROACTIVE AI (${b.kind}) · ${b.title}`,
          b.bbmp_office
            ? `AUTO-ROUTED -> ${b.bbmp_office} (${b.response_sec ?? 0.3}s · ETA ~${b.eta_min ?? 8}m)`
            : "CONTINUOUS AI REGULATION",
        ],
        text: b.text,
        locate_drain_code: b.drain_code,
        suggestions: b.suggestions,
      })),
    ]);
  }, [agent?.proactive_briefings]);

  const lastAnnouncedRef = useRef(null);
  useEffect(() => {
    if (!topProblemNode) {
      lastAnnouncedRef.current = null;
      return;
    }
    const sig = `${topProblemNode.drain.code}-${topRiskPct}`;
    if (lastAnnouncedRef.current !== sig) {
      lastAnnouncedRef.current = sig;
      const b = topAlertForProblem?.bbmp_nearest || topProblemNode.bbmp_nearest;
      const respSec = topAlertForProblem?.dispatch_response_time_sec;
      const etaMin = topAlertForProblem?.estimated_arrival_min ?? b?.estimated_arrival_min ?? 8.0;
      const respText = respSec != null ? `Dispatch Response: ${respSec}s · ` : "";
      setCopilotMessages((prev) => [
        ...prev,
        {
          id: `alert-${Date.now()}`,
          sender: "ai",
          isAlert: true,
          drainCode: topProblemNode.drain.code,
          text: `ALERT SENT TO NEAREST BBMP: ${topProblemNode.drain.zone} (${topProblemNode.drain.code}) at ${topRiskPct}% flood risk routed to ${b?.office_name || "BBMP SWD"} (${b?.distance_km ?? "0.8"} km, Tel ${b?.phone || "1533"}). ${respText}Crew ETA: ~${etaMin} min.`,
          suggestions: ["Analyze domino cascade", "Traffic rerouting status", "BBMP dispatch & response time"],
        },
      ]);
    }
  }, [topProblemNode, topRiskPct, topAlertForProblem]);

  const postJson = useCallback(
    async (path, body) => {
      setBusyAction(true);
      try {
        const headers = { "Content-Type": "application/json" };
        if (authToken) headers["X-Officer-Token"] = authToken;
        let res = await fetch(path, {
          method: "POST",
          headers,
          body: body ? JSON.stringify(body) : undefined,
        });
        if (res.status === 401) {
          const loginRes = await fetch("/api/auth/login", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ badge_id: "BBMP-CMD-01", pin: "1533" }),
          });
          if (loginRes.ok) {
            const loginData = await loginRes.json();
            setAuthToken(loginData.token);
            setCurrentUser(loginData.officer);
            localStorage.setItem("sd_token", loginData.token);
            localStorage.setItem("sd_officer", JSON.stringify(loginData.officer));
            headers["X-Officer-Token"] = loginData.token;
            res = await fetch(path, {
              method: "POST",
              headers,
              body: body ? JSON.stringify(body) : undefined,
            });
          }
        }
        const data = await res.json().catch(() => ({}));
        if (!res.ok) {
          const errText = data?.detail || "Action failed on backend";
          setGlobalError(errText);
          return { ok: false, error: errText };
        }
        applySnapshot(data.snapshot || data);
        return { ok: true, data };
      } catch {
        setGlobalError("Backend server unreachable while executing command.");
        return { ok: false, error: "Backend server unreachable" };
      } finally {
        setBusyAction(false);
      }
    },
    [authToken, applySnapshot]
  );

  async function notifyAuthorityOneClick(drainCodeOverride, deployCrew = true, alertIdToMark = null) {
    const code = drainCodeOverride || topProblemNode?.drain?.code || selectedNode?.drain?.code || "BSG-01";
    const targetNode = nodes.find((n) => n.drain.code === code);
    const isCritical = (targetNode?.assessment?.flood_risk_score ?? 0) > 75;
    setActionFeedback(null);
    const res = await postJson("/api/alerts/quick", {
      drain_code: code,
      escalate_critical: isCritical,
      deploy_crew: deployCrew,
      note: `Authority deployment & treatment triggered for ${code} (${targetNode?.assessment?.risk_tier_10 ?? 50}% risk).`,
    });
    if (res.ok) {
      setNotifiedAlertKey(currentAlertSignature || `${code}-${targetNode?.assessment?.risk_tier_10 ?? 50}`);
      const office = res.data.bbmp_nearest?.office_name || "BBMP Control";
      const phone = res.data.bbmp_nearest?.phone || "1533";
      const respSec = res.data.dispatch_response_time_sec ?? 0.4;
      const etaMin = res.data.estimated_arrival_min ?? res.data.bbmp_nearest?.estimated_arrival_min ?? 8.5;
      setAddressedAlertIds((prev) => {
        const next = new Set(prev);
        if (alertIdToMark != null) next.add(alertIdToMark);
        if (res.data.alert_id != null) next.add(res.data.alert_id);
        return next;
      });
      setForcedPopupAlertId(null);
      setActionFeedback({
        type: "ok",
        text: `Treated & Dispatched to ${office} (Tel ${phone}) · Response ${respSec}s · Crew ETA ~${etaMin} min.`,
      });
      setCopilotMessages((prev) => [
        ...prev,
        {
          id: `ack-${Date.now()}`,
          sender: "ai",
          text: `Treatment & BBMP Dispatch Confirmed! Relief diversion + crew dispatched for ${code} to ${office} (Tel ${phone}). Response: ${respSec}s | Crew ETA: ~${etaMin} min.`,
        },
      ]);
    } else {
      setActionFeedback({
        type: "err",
        text: res.error || `Failed to deploy ${code} to authority.`,
      });
    }
  }

  async function decideAlertAction(alertId, decision) {
    const res = await postJson(`/api/alerts/${alertId}/decide`, {
      decision,
      officer: currentUser?.name || "BBMP Command Officer",
      note: `Operator triggered ${decision}`,
    });
    if (res.ok) {
      setAddressedAlertIds((prev) => new Set(prev).add(alertId));
      setForcedPopupAlertId(null);
      setActionFeedback({ type: "ok", text: `Alert #${alertId} updated to ${decision}.` });
    } else {
      setActionFeedback({ type: "err", text: res.error || "Failed to update alert." });
    }
  }

  async function fixDominoCascade(rootCode, action = "CONTAIN_AND_CLEAR") {
    const res = await postJson("/api/domino/fix", { root_code: rootCode, action });
    if (res.ok) {
      setActionFeedback({
        type: "ok",
        text: `Domino cascade contained at ${rootCode} along ${(res.data.chain_codes || [rootCode]).join(" -> ")}.`,
      });
    } else {
      setActionFeedback({ type: "err", text: res.error || "Failed to contain domino cascade." });
    }
  }

  async function rerouteTrafficCorridor(drainCode, mode = "FIX_CORRIDOR") {
    const res = await postJson("/api/traffic/reroute", { drain_code: drainCode, mode });
    if (res.ok) {
      const road = res.data.road_name || drainCode;
      setActionFeedback({
        type: "ok",
        text:
          mode === "CLEAR_DIVERSION"
            ? `Cleared BTP traffic detour on ${road}.`
            : `Traffic reroute active on ${road}${mode === "FIX_CORRIDOR" ? " + SWD drain fix dispatched." : "."}`,
      });
    } else {
      setActionFeedback({ type: "err", text: res.error || "Traffic reroute command failed." });
    }
  }

  async function conveyToEngineer(channel, drainCodeOverride, customMsg = "") {
    const code = drainCodeOverride || popupAlert?.drain_code || selectedNode?.drain?.code || "BSG-01";
    const res = await postJson("/api/dispatch/send", {
      channel,
      drain_code: code,
      message: customMsg || "",
    });
    if (res.ok) {
      const payload = {
        channel,
        drain_code: code,
        bbmp_office: res.data.bbmp_office || "BBMP SWD",
        target_phone: res.data.target_phone || "1533",
        target_whatsapp: res.data.target_whatsapp || "+91 94806 85700",
        conveyed_brief: res.data.conveyed_brief || "",
        handoff_url: res.data.handoff_url,
        maps_url: res.data.maps_url,
        sentAt: new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" }),
      };
      setDispatchPreview(payload);
      setActionFeedback({
        type: "ok",
        text: `${channel} brief conveyed to ${payload.bbmp_office} (${channel === "WHATSAPP" ? payload.target_whatsapp : payload.target_phone}).`,
      });
      if (channel === "WHATSAPP" && payload.handoff_url) {
        window.open(payload.handoff_url, "_blank", "noopener,noreferrer");
      } else if (channel === "SMS" && payload.handoff_url) {
        try {
          window.location.href = payload.handoff_url;
        } catch {
          // fallback modal displayed
        }
      }
    } else {
      setActionFeedback({
        type: "err",
        text: res.error || `Failed to convey via ${channel}.`,
      });
    }
  }

  useEffect(() => {
    for (const key of Array.from(autoDeployedRef.current)) {
      const code = key.split("-")[0];
      const n = nodes.find((item) => item.drain.code === code);
      if (!n || (n.assessment?.flood_risk_score ?? 0) <= 40) {
        autoDeployedRef.current.delete(key);
      }
    }
    if (!selectedHasError) {
      setActionFeedback((prev) => (prev?.type === "ok" ? null : prev));
      return;
    }
    if (!selectedNode || !autoDeploySelected || selectedIsDeployed) return;
    const deployKey = `${selectedNode.drain.code}-${selectedRiskTier}`;
    if (autoDeployedRef.current.has(deployKey)) return;
    autoDeployedRef.current.add(deployKey);
    notifyAuthorityOneClick(selectedNode.drain.code, true);
  }, [selectedNode, autoDeploySelected, selectedHasError, selectedIsDeployed, selectedRiskTier, nodes]);

  function focusDrainByCode(code, zoomLevel = 15.5) {
    const match = nodes.find((n) => n.drain.code === code);
    if (!match) return;
    setViewTab("operations");
    setSelectedId(match.drain.id);
    setActionFeedback(null);
    setFlyTarget({
      lat: match.drain.latitude,
      lon: match.drain.longitude,
      zoom: zoomLevel,
      ts: Date.now(),
    });
    setTimeout(() => {
      try {
        markerRefs.current[match.drain.id]?.openPopup();
      } catch {
        // ignore if not mounted yet
      }
    }, 350);
  }

  function handleMapPlaceClick(place) {
    if (place.nearestDrain) {
      const m = nodes.find((n) => n.drain.code === place.nearestDrain);
      if (m) setSelectedId(m.drain.id);
    }
  }

  function openPlaceOnMap(place) {
    setSearchNotice(null);
    setViewTab("operations");
    setSearchedPin({
      name: place.name,
      area: place.area,
      riskTag: place.riskTag,
      lat: place.lat,
      lon: place.lon,
      nearestDrain: place.nearestDrain,
    });
    setFlyTarget({ lat: place.lat, lon: place.lon, zoom: 15, ts: Date.now() });
    if (place.nearestDrain) {
      const m = nodes.find((n) => n.drain.code === place.nearestDrain);
      if (m) setSelectedId(m.drain.id);
    }
  }

  const searchMatches = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    if (!q) return [];
    const fromPlaces = BENGALURU_PLACES.filter(
      (p) =>
        p.name.toLowerCase().includes(q) ||
        p.area.toLowerCase().includes(q) ||
        p.category.toLowerCase().includes(q)
    ).map((p) => ({ ...p, kind: "place" }));
    const fromDrains = nodes
      .filter(
        (n) =>
          n.drain.zone.toLowerCase().includes(q) ||
          n.drain.name.toLowerCase().includes(q) ||
          n.drain.code.toLowerCase().includes(q)
      )
      .map((n) => ({
        id: `drain-${n.drain.code}`,
        name: `${n.drain.zone} (${n.drain.code})`,
        area: n.drain.region,
        category: "Monitored Drain",
        riskTag: `${n.assessment?.risk_tier_10 ?? 10}% RISK`,
        lat: n.drain.latitude,
        lon: n.drain.longitude,
        nearestDrain: n.drain.code,
        kind: "drain",
      }));
    return [...fromPlaces, ...fromDrains].slice(0, 7);
  }, [searchQuery, nodes]);

  async function handlePlaceSearchSubmit(e) {
    e.preventDefault();
    const q = searchQuery.trim();
    if (!q) return;
    setSearchNotice(null);

    if (searchMatches.length > 0) {
      openPlaceOnMap(searchMatches[0]);
      setSearchQuery(searchMatches[0].name);
      return;
    }

    setSearchBusy(true);
    try {
      const url = `https://nominatim.openstreetmap.org/search?format=json&limit=1&bounded=1&viewbox=77.38,13.18,77.82,12.78&q=${encodeURIComponent(
        `${q}, Bengaluru, Karnataka`
      )}`;
      const res = await fetch(url);
      const data = await res.json();
      if (Array.isArray(data) && data.length > 0) {
        const hit = data[0];
        const lat = parseFloat(hit.lat);
        const lon = parseFloat(hit.lon);
        let closest = nodes[0]?.drain?.code || "BSG-01";
        let bestDist = 1e9;
        for (const n of nodes) {
          const d = Math.hypot(n.drain.latitude - lat, n.drain.longitude - lon);
          if (d < bestDist) {
            bestDist = d;
            closest = n.drain.code;
          }
        }
        openPlaceOnMap({
          name: hit.display_name.split(",").slice(0, 2).join(","),
          area: "Bengaluru",
          riskTag: "SEARCHED LOCATION",
          lat,
          lon,
          nearestDrain: closest,
        });
      } else {
        setSearchNotice("Location not found in Bengaluru bounds. Try a landmark or area name.");
      }
    } catch {
      setSearchNotice("Offline geocoding fallback unavailable; select a suggested Bengaluru landmark.");
    } finally {
      setSearchBusy(false);
    }
  }

  async function askCopilot(questionText) {
    const q = (questionText || copilotInput).trim();
    if (!q || copilotBusy) return;
    setCopilotInput("");
    const userMsg = { id: `u-${Date.now()}`, sender: "user", text: q };
    const nextHistory = [...copilotMessages, userMsg].slice(-6).map((m) => ({
      sender: m.sender,
      text: m.text,
    }));
    setCopilotMessages((prev) => [...prev, userMsg]);
    setCopilotBusy(true);

    try {
      const res = await fetch("/api/ai/ask", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          question: q,
          selected_drain: selectedNode?.drain?.code || null,
          history: nextHistory,
        }),
      });
      const data = await res.json().catch(() => null);
      if (res.ok && data) {
        setCopilotMessages((prev) => [
          ...prev,
          {
            id: `a-${Date.now()}`,
            sender: "ai",
            text: data.answer,
            data: data.data || null,
            action_button: data.action_button || null,
            reasoning_trace: data.reasoning_trace,
            locate_drain_code: data.locate_drain_code,
            suggestions: data.suggestions,
          },
        ]);
        if (data.snapshot) applySnapshot(data.snapshot);
      } else {
        setCopilotMessages((prev) => [
          ...prev,
          {
            id: `e-${Date.now()}`,
            sender: "ai",
            text: data?.detail || "Thinking Assistant could not process that request. Please try again.",
          },
        ]);
      }
    } catch {
      setCopilotMessages((prev) => [
        ...prev,
        { id: `e-${Date.now()}`, sender: "ai", text: "Unable to reach AI backend. Check that the backend server is running." },
      ]);
    } finally {
      setCopilotBusy(false);
    }
  }

  async function submitNote(e) {
    e.preventDefault();
    if (!logNote.trim()) return;
    const res = await postJson("/api/logs", {
      officer: currentUser?.name || "User 1",
      drain_code: selectedNode?.drain?.code || "CITY-WIDE",
      zone: selectedNode?.drain?.zone || "Bengaluru",
      action: "AUTHORITY_NOTE",
      note: logNote.trim(),
    });
    if (res.ok) setLogNote("");
  }

  function exportShiftCsv() {
    if (!logs.length) return;
    const header = "Timestamp,Operator,DrainCode,Zone,Action,Note\n";
    const rows = logs
      .map(
        (l) =>
          `"${new Date(l.created_at).toISOString()}","${l.officer}","${l.drain_code}","${l.zone}","${l.action}","${(
            l.note || ""
          ).replace(/"/g, '""')}"`
      )
      .join("\n");
    const blob = new Blob([header + rows], { type: "text/csv;charset=utf-8;" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = "bengaluru-flood-command-log.csv";
    a.click();
    URL.revokeObjectURL(url);
  }

  const visiblePlaces = useMemo(() => {
    return BENGALURU_PLACES.filter((p) => {
      if (p.category === "Flood Hotspot" || p.riskTag === "HIGH-RISK FLOOD ZONE") {
        return layers.hotspots;
      }
      return layers.buildings;
    });
  }, [layers.buildings, layers.hotspots]);

  const tileConfig =
    basemap === "dark"
      ? {
          url: "https://{s}.basemaps.cartocdn.com/dark_all/{z}/{x}/{y}{r}.png",
          attr: "&copy; OpenStreetMap &copy; CARTO",
        }
      : basemap === "satellite"
      ? {
          url: "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}",
          attr: "Tiles &copy; Esri",
        }
      : basemap === "terrain"
      ? {
          url: "https://{s}.tile.opentopomap.org/{z}/{x}/{y}.png",
          attr: "&copy; OpenStreetMap, OpenTopoMap",
        }
      : tileFallback
      ? {
          url: "https://{s}.basemaps.cartocdn.com/rastertiles/voyager/{z}/{x}/{y}{r}.png",
          attr: "&copy; OpenStreetMap &copy; CARTO",
        }
      : {
          url: "https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png",
          attr: "&copy; OpenStreetMap contributors",
        };

  const extSimUrl = lanSimUrl;
  const dominoIssueCount = dominoCascades.filter((c) => !c.fix_active).length;
  const navItems = [
    { id: "operations", label: "Live Map & Telemetry", icon: MapIcon, badge: null },
    { id: "analytics", label: "Analytics & History", icon: BarChart3, badge: null },
    {
      id: "alerts",
      label: "Alert Management",
      icon: Siren,
      badge: alerts.length > 0 ? `${alerts.length}` : null,
      badgeTone: liveKpis.criticalAlerts > 0 ? "crit" : "warn",
    },
    {
      id: "domino",
      label: "Domino & Traffic Rerouting",
      icon: Route,
      badge: dominoCascades.length + trafficReroutes.length > 0 ? `${dominoCascades.length + trafficReroutes.length}` : null,
      badgeTone: dominoIssueCount > 0 ? "crit" : "warn",
    },
  ];

  return (
    <div className={`app ${seriousEmergency ? "emergency-active" : ""}`}>
      {/* Government Command Header */}
      <header className="topbar">
        <div className="topbar-left">
          <button
            type="button"
            className="sidebar-menu-btn"
            onClick={() => setSidebarOpen((v) => !v)}
            title={sidebarOpen ? "Close Navigation Drawer" : "Open Navigation Drawer"}
            aria-label={sidebarOpen ? "Hide Navigation Drawer" : "Open Navigation Drawer"}
          >
            <Menu size={18} />
          </button>
          <div className="brand">
            <div className="brand-icon">
              <Droplets size={18} />
            </div>
            <div>
              <b>
                SmartDrain <span>AI</span>
              </b>
              <small>BBMP INTEGRATED URBAN DRAINAGE &amp; FLOOD COMMAND</small>
            </div>
          </div>
        </div>

        <div
          className={`status-strip ${hasProblem ? `tier-${topLineState.tier}` : "tier-green"} ${
            isUnnotifiedProblem ? "alert-blink" : ""
          }`}
        >
          {hasProblem ? <AlertTriangle size={14} /> : <CheckCircle2 size={14} />}
          <span>
            {hasProblem
              ? `ALERT: ${topProblemNode.drain.zone} (${topProblemNode.drain.code}) · ${topRiskPct}% FLOOD RISK`
              : `ALL ${nodes.length || 20} BENGALURU CORRIDORS NOMINAL (≤40% SAFE)`}
          </span>
          {hasProblem && (
            <>
              <button
                type="button"
                className="strip-pop-btn"
                disabled={busyAction}
                onClick={() => {
                  focusDrainByCode(topProblemNode.drain.code);
                  notifyAuthorityOneClick(topProblemNode.drain.code);
                }}
              >
                Tell Authority (1-Click)
              </button>
              {topAlert && (
                <button
                  type="button"
                  className="strip-pop-btn secondary"
                  onClick={() => setForcedPopupAlertId(topAlert.id)}
                >
                  BBMP Dispatch Popup
                </button>
              )}
            </>
          )}
        </div>

        <div className="topbar-right">
          <button
            type="button"
            className={`autopilot-btn ${agent.enabled ? "on" : ""}`}
            disabled={busyAction}
            onClick={() => postJson("/api/ai/autopilot", { enabled: !agent.enabled })}
            title="Thinking AI Autopilot: auto-diagnoses blockages, contains domino cascades, activates traffic detours & dispatches BBMP"
          >
            <Cpu size={13} />
            <span>Thinking Autopilot: {agent.enabled ? "ACTIVE" : "STANDBY"}</span>
          </button>
          <div className="weather-pill" title="Live Open-Meteo Bengaluru Weather">
            <CloudRain size={13} />
            <span>
              {weather.temperature_c ?? 22}°C · {liveKpis.effectiveRain.toFixed(1)} mm/h
            </span>
          </div>
          <LiveClock />
          <div className="auth-pill signed-in">
            <ShieldCheck size={14} />
            <span>{currentUser?.name || "User 1"}</span>
          </div>
        </div>
      </header>

      {/* Primary Section Navigation Strip */}
      <nav className="gov-subnav" aria-label="Dashboard sections">
        <div className="gov-nav-tabs" role="tablist">
          {navItems.map((item) => {
            const IconComp = item.icon;
            return (
              <button
                key={item.id}
                type="button"
                role="tab"
                aria-selected={viewTab === item.id}
                className={`gov-nav-btn ${viewTab === item.id ? "active" : ""}`}
                onClick={() => setViewTab(item.id)}
              >
                <IconComp size={14} />
                <span>{item.label}</span>
                {item.badge && (
                  <span className={`gov-nav-badge ${item.badgeTone || "warn"}`}>{item.badge}</span>
                )}
              </button>
            );
          })}
        </div>

        <div className="gov-nav-right">
          <a href="/simulator" target="_blank" rel="noreferrer" className="gov-sim-link">
            <ExternalLink size={12} /> Open Simulator
          </a>
        </div>
      </nav>

      {/* BBMP ALERT DISPATCH & RESPONSE TIME POPUP */}
      {popupAlert && (
        <div className="alert-popup-overlay" role="dialog" aria-label="BBMP Alert Dispatch Popup">
          <div className={`alert-popup-card ${popupAlert.severity === "CRITICAL" ? "critical" : ""}`}>
            <div className="popup-head">
              <div className="popup-title">
                <Siren size={20} color={popupAlert.severity === "CRITICAL" ? "#ef4444" : "#eab308"} />
                <div>
                  <span
                    className="popup-eyebrow"
                    style={{ color: popupAlert.severity === "CRITICAL" ? "#fca5a5" : "#fde047" }}
                  >
                    ALERT SENT TO NEAREST BBMP · {popupAlert.severity}
                  </span>
                  <h3>
                    {popupAlert.zone} ({popupAlert.drain_code}) · {popupAlert.risk_pct ?? 50}% Risk
                  </h3>
                </div>
              </div>
              <button
                type="button"
                className="popup-close"
                aria-label="Dismiss BBMP Alert Popup"
                onClick={() => {
                  setAddressedAlertIds((prev) => new Set(prev).add(popupAlert.id));
                  setForcedPopupAlertId(null);
                }}
              >
                <X size={16} />
              </button>
            </div>

            <p className="popup-msg">{popupAlert.message}</p>

            <div className="bbmp-route-box">
              <div className="bbmp-route-head">
                <Building2 size={14} />
                <b>Sent to: {popupAlert.bbmp_office_name || popupAlert.bbmp_nearest?.office_name || "BBMP SWD Control"}</b>
              </div>
              <div className="bbmp-route-grid">
                <div>
                  <small>Authority / Ward</small>
                  <b>{popupAlert.bbmp_nearest?.ward || "BBMP SWD"}</b>
                </div>
                <div>
                  <small>Distance &amp; Contact</small>
                  <b>
                    {popupAlert.bbmp_distance_km ?? popupAlert.bbmp_nearest?.distance_km ?? "0.8"} km ·{" "}
                    {popupAlert.bbmp_phone || popupAlert.bbmp_nearest?.phone || "1533"}
                  </b>
                </div>
                <div>
                  <small>Dispatch Response Time</small>
                  <b style={{ color: "#86efac" }}>
                    {popupAlert.dispatch_response_time_sec ?? 0.4}s (Auto-Routed)
                  </b>
                </div>
                <div>
                  <small>Est. BBMP Crew Arrival (ETA)</small>
                  <b style={{ color: "#fde047" }}>
                    ~{popupAlert.estimated_arrival_min ?? popupAlert.bbmp_nearest?.estimated_arrival_min ?? 9.5} min{" "}
                    <span className="sla-chip">
                      {popupAlert.sla_status === "WITHIN_SLA" ? "Within SLA" : "Extended"}
                    </span>
                  </b>
                </div>
              </div>
            </div>

            {popupAlert.engineer_solution && (
              <div className="popup-solution-box">
                <div className="sol-head">
                  <b>Field Treatment Plan: {popupAlert.engineer_solution.title}</b>
                  <span className="sol-prio">{popupAlert.engineer_solution.priority}</span>
                </div>
                <ul className="sol-steps">
                  {(popupAlert.engineer_solution.steps || []).slice(0, 2).map((st) => (
                    <li key={st}>{st}</li>
                  ))}
                </ul>
                {popupAlert.engineer_solution.equipment?.length > 0 && (
                  <div className="sol-equip-row">
                    <small>Equipment:</small>
                    {popupAlert.engineer_solution.equipment.slice(0, 3).map((eq) => (
                      <span key={eq} className="equip-chip">{eq}</span>
                    ))}
                  </div>
                )}
              </div>
            )}

            <div className="popup-actions">
              {popupAlert.drain_code && (
                <button
                  type="button"
                  className="btn-locate"
                  onClick={() => focusDrainByCode(popupAlert.drain_code, 16)}
                >
                  <Navigation size={13} /> Locate on Map
                </button>
              )}
              <button
                type="button"
                className="btn-wa"
                disabled={busyAction}
                onClick={() => conveyToEngineer("WHATSAPP", popupAlert.drain_code, popupAlert.message)}
              >
                <Phone size={13} /> WhatsApp Engineer
              </button>
              <button
                type="button"
                className="handoff-chip"
                disabled={busyAction}
                onClick={() => conveyToEngineer("SMS", popupAlert.drain_code, popupAlert.message)}
              >
                Dispatch SMS ({popupAlert.bbmp_phone || "1533"})
              </button>
              <button
                type="button"
                className="btn-oneclick-notify"
                disabled={busyAction}
                onClick={() => notifyAuthorityOneClick(popupAlert.drain_code, true, popupAlert.id)}
              >
                <Siren size={13} /> Treat &amp; Dispatch Crew
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Slide-Over Operations Drawer */}
      <div className="shell-layout">
        {sidebarOpen && (
          <div className="sidebar-backdrop" onClick={() => setSidebarOpen(false)} aria-hidden="true" />
        )}
        <aside className={`left-sidebar ${sidebarOpen ? "open" : "closed"}`} aria-hidden={!sidebarOpen}>
          <div className="sidebar-top">
            <div className="sidebar-drawer-head">
              <b>BBMP Operations Menu</b>
              <button
                type="button"
                className="popup-close"
                aria-label="Close Navigation Drawer"
                onClick={() => setSidebarOpen(false)}
              >
                <X size={15} />
              </button>
            </div>

            <div className="sidebar-officer-card">
              <small>SIGNED IN SESSION</small>
              <b>{currentUser?.name || "User 1"}</b>
              <span>{currentUser?.zone || "Central Control (1533)"}</span>
              <div className="sidebar-badge-row">
                <code>{currentUser?.badge_id || "BBMP-CMD-01"}</code>
                <span className="dot-online">LIVE</span>
              </div>
            </div>

            <div className="ext-link-card">
              <small>EXTERNAL SIMULATOR (SECOND LAPTOP / TAB)</small>
              <p>Open on your friend's laptop to inject floods &amp; photos live onto this dashboard:</p>
              <code>{extSimUrl}</code>
              <div className="ext-link-btns">
                <a
                  href="/simulator"
                  target="_blank"
                  rel="noreferrer"
                  className="pill-btn active"
                  onClick={() => setSidebarOpen(false)}
                >
                  <ExternalLink size={12} /> Open Simulator Tab
                </a>
                <button
                  type="button"
                  className="pill-btn"
                  onClick={() => {
                    navigator.clipboard?.writeText(extSimUrl);
                    setCopiedUrl(true);
                    setTimeout(() => setCopiedUrl(false), 2000);
                  }}
                >
                  <Copy size={12} /> {copiedUrl ? "Copied!" : "Copy URL"}
                </button>
              </div>
            </div>
          </div>

          <div className="lower-left-nav">
            <div className="nav-section-label">DASHBOARD SECTIONS</div>
            {navItems.map((item) => {
              const IconComp = item.icon;
              return (
                <button
                  key={item.id}
                  type="button"
                  className={viewTab === item.id ? "active" : ""}
                  onClick={() => {
                    setViewTab(item.id);
                    setSidebarOpen(false);
                  }}
                >
                  <IconComp size={15} />
                  <span>{item.label}</span>
                </button>
              );
            })}

            <div className="nav-section-label" style={{ marginTop: 10 }}>QUICK REGION JUMP</div>
            {REGION_VIEWS.map((rv) => (
              <button
                key={rv.id}
                type="button"
                className={regionFilter === rv.id ? "active" : ""}
                onClick={() => {
                  setViewTab("operations");
                  setRegionFilter(rv.id);
                  setSidebarOpen(false);
                }}
              >
                <MapPin size={15} />
                <span>{rv.label}</span>
              </button>
            ))}
          </div>
        </aside>

        <div className="workspace-area">
          {/* Global Error or Feedback Banner */}
          {globalError && (
            <div className="gov-banner error" role="alert">
              <AlertTriangle size={15} />
              <span>{globalError}</span>
              <button type="button" onClick={fetchNetwork} className="pill-btn">Retry</button>
              <button type="button" onClick={() => setGlobalError(null)} className="popup-close" aria-label="Dismiss error">
                <X size={14} />
              </button>
            </div>
          )}

          {actionFeedback && (
            <div className={`gov-banner ${actionFeedback.type === "err" ? "error" : "ok"}`} role="status">
              {actionFeedback.type === "err" ? <AlertTriangle size={14} /> : <CheckCircle2 size={14} />}
              <span>{actionFeedback.text}</span>
              <button type="button" onClick={() => setActionFeedback(null)} className="popup-close" aria-label="Dismiss notice">
                <X size={14} />
              </button>
            </div>
          )}

          {/* REQUIREMENT 1: LIVE MONITORING 6 CORE KPIS */}
          <section className="live-kpi-strip" aria-label="Live Drainage Monitoring Overview">
            <div className="kpi-card">
              <div className="kpi-head">
                <MapPin size={13} color="#38bdf8" />
                <span>Monitored Locations</span>
              </div>
              <b className="kpi-val">{liveKpis.totalLocations}</b>
              <small>{valleyLines.length} Bengaluru Drainage Valleys</small>
            </div>

            <div className="kpi-card">
              <div className="kpi-head">
                <Radio size={13} color="#22c55e" />
                <span>Healthy Sensors</span>
              </div>
              <b className="kpi-val" style={{ color: "#4ade80" }}>
                {liveKpis.healthySensors} <span className="kpi-denom">/ {liveKpis.onlineCount}</span>
              </b>
              <small>{liveKpis.onlineCount}/{liveKpis.totalLocations} Telemetry Online (≤40% Safe)</small>
            </div>

            <button
              type="button"
              className="kpi-card kpi-click"
              onClick={() => {
                setViewTab("operations");
                setRightTab("blockages");
              }}
            >
              <div className="kpi-head">
                <ShieldAlert size={13} color="#f97316" />
                <span>Active Blockages</span>
              </div>
              <b className="kpi-val" style={{ color: liveKpis.activeBlockages > 0 ? "#fb923c" : "#f8fafc" }}>
                {liveKpis.activeBlockages}
              </b>
              <small>{liveKpis.potentialBlockages} Potential Chokepoints Predicted</small>
            </button>

            <button
              type="button"
              className="kpi-card kpi-click"
              onClick={() => {
                setViewTab("operations");
                setRightTab("ranking");
              }}
            >
              <div className="kpi-head">
                <AlertTriangle size={13} color="#eab308" />
                <span>High-Risk Locations</span>
              </div>
              <b className="kpi-val" style={{ color: liveKpis.highRiskCount > 0 ? "#facc15" : "#f8fafc" }}>
                {liveKpis.highRiskCount}
              </b>
              <small>{liveKpis.criticalNodesCount} Critical (&gt;75%) · Peak FRI {flowRiskSummary.max_flow_risk_index ?? 12}</small>
            </button>

            <button
              type="button"
              className="kpi-card kpi-click"
              onClick={() => setViewTab("alerts")}
            >
              <div className="kpi-head">
                <Siren size={13} color="#ef4444" />
                <span>Critical Alerts</span>
              </div>
              <b className="kpi-val" style={{ color: liveKpis.criticalAlerts > 0 ? "#f87171" : "#f8fafc" }}>
                {liveKpis.criticalAlerts}
              </b>
              <small>{liveKpis.totalActiveAlerts} Active · {liveKpis.unackAlerts} Pending Ack</small>
            </button>

            <div className="kpi-card">
              <div className="kpi-head">
                <CloudRain size={13} color="#60a5fa" />
                <span>Rainfall Conditions</span>
              </div>
              <b className="kpi-val" style={{ color: "#93c5fd" }}>
                {liveKpis.effectiveRain.toFixed(1)} <span className="kpi-denom">mm/h</span>
              </b>
              <small>
                {weather.temperature_c ?? 22}°C · 3h Peak {weather.next_3h_max_rain_mm_hr ?? 0} mm/h
              </small>
            </div>
          </section>

          {initialLoading ? (
            <div className="panel gov-empty-state" role="status" aria-live="polite">
              <Activity size={28} color="#38bdf8" className="spin-slow" />
              <b>Initializing SmartDrain AI Bengaluru Command Grid...</b>
              <p>Loading 20 monitored corridors, Raja Kaluve GIS topology, ML predictions, and BBMP dispatch directory.</p>
            </div>
          ) : viewTab === "analytics" ? (
            <AnalyticsView
              snapshot={snapshot}
              selectedId={selectedId}
              onSelectDrain={(id) => setSelectedId(id)}
            />
          ) : viewTab === "alerts" ? (
            <AlertsView
              snapshot={snapshot}
              busyAction={busyAction}
              onDecideAlert={decideAlertAction}
              onLocateDrain={(code, z) => focusDrainByCode(code, z)}
              onConveyEngineer={conveyToEngineer}
              onOpenPopup={(id) => setForcedPopupAlertId(id)}
            />
          ) : viewTab === "domino" ? (
            <DominoTrafficView
              snapshot={snapshot}
              busyAction={busyAction}
              onFixDomino={fixDominoCascade}
              onTrafficAction={rerouteTrafficCorridor}
              onLocateDrain={(code, z) => focusDrainByCode(code, z)}
            />
          ) : (
            <main className="command-grid">
              {/* LEFT: INTERACTIVE GIS MAP */}
              <section className="left-column">
                <div className="panel map-panel">
                  <div className="map-top-controls">
                    <form className="place-search-form" onSubmit={handlePlaceSearchSubmit}>
                      <div className="search-input-wrap">
                        <Search size={14} className="search-icon" />
                        <input
                          type="text"
                          aria-label="Search Bengaluru place, building, or drain"
                          placeholder="Search Bengaluru corridor, building, or flood spot (e.g. Silk Board, Manyata Tech Park, KR Market)..."
                          value={searchQuery}
                          onChange={(e) => {
                            setSearchQuery(e.target.value);
                            setSearchNotice(null);
                          }}
                        />
                        {searchQuery && (
                          <button
                            type="button"
                            className="popup-close"
                            aria-label="Clear search"
                            onClick={() => {
                              setSearchQuery("");
                              setSearchNotice(null);
                            }}
                          >
                            <X size={13} />
                          </button>
                        )}
                      </div>
                      <button type="submit" className="btn-locate" disabled={searchBusy}>
                        {searchBusy ? "Locating..." : "Locate"}
                      </button>

                      {searchMatches.length > 0 && searchQuery.trim() && (
                        <div className="search-dropdown" role="listbox">
                          {searchMatches.map((m) => (
                            <button
                              key={m.id}
                              type="button"
                              className="search-option"
                              onClick={() => {
                                setSearchQuery(m.name);
                                openPlaceOnMap(m);
                              }}
                            >
                              <div>
                                <b>{m.name}</b>
                                <small>
                                  {m.area} · {m.category}
                                </small>
                              </div>
                              <span className={`risk-tag-pill ${m.riskTag.includes("HIGH") ? "high" : ""}`}>
                                {m.riskTag}
                              </span>
                            </button>
                          ))}
                        </div>
                      )}
                    </form>
                    {searchNotice && <div className="search-warn">{searchNotice}</div>}

                    <div className="map-bar">
                      <div className="map-controls">
                        {REGION_VIEWS.map((rv) => (
                          <button
                            key={rv.id}
                            type="button"
                            className={`pill-btn ${regionFilter === rv.id ? "active" : ""}`}
                            onClick={() => setRegionFilter(rv.id)}
                          >
                            {rv.label}
                          </button>
                        ))}
                        <span className="divider-v" />
                        {["street", "dark", "satellite", "terrain"].map((bm) => (
                          <button
                            key={bm}
                            type="button"
                            className={`pill-btn ${basemap === bm ? "active" : ""}`}
                            onClick={() => {
                              setBasemap(bm);
                              if (bm === "street") {
                                setTileFallback(false);
                                tileErrCountRef.current = 0;
                              }
                            }}
                          >
                            {bm.charAt(0).toUpperCase() + bm.slice(1)}
                          </button>
                        ))}
                        <span className="divider-v" />
                        <button
                          type="button"
                          className={`pill-btn ${mapInteractive && !mapLocked ? "active" : ""} ${mapLocked ? "lock-on" : ""}`}
                          aria-label={mapLocked ? "Unlock Map Movement" : mapInteractive ? "Exit Map Interaction" : "Activate Map Interaction"}
                          onClick={() => {
                            if (mapLocked) {
                              setMapLocked(false);
                              setMapInteractive(true);
                            } else {
                              setMapInteractive((v) => !v);
                            }
                          }}
                        >
                          {mapLocked ? <Lock size={11} /> : <Unlock size={11} />}
                          {mapLocked ? "Locked" : mapInteractive ? "Map Active (Exit)" : "Click Map to Move"}
                        </button>
                        <span className="divider-v" />
                        {[
                          ["now", "Live Now"],
                          ["t15", "+15m"],
                          ["t30", "+30m"],
                          ["t60", "+60m"],
                        ].map(([hk, hlabel]) => (
                          <button
                            key={hk}
                            type="button"
                            className={`pill-btn horizon ${forecastHorizon === hk ? "active" : ""}`}
                            onClick={() => setForecastHorizon(hk)}
                          >
                            {hlabel}
                          </button>
                        ))}
                      </div>
                    </div>

                    <div className="layer-strip">
                      <span className="layer-lbl">
                        <Layers size={12} /> Layers:
                      </span>
                      {[
                        ["lines", "Raja Kaluve Lines (G/Y/R)"],
                        ["buildings", "Landmarks & Tech Parks"],
                        ["hotspots", "Flood Hotspots"],
                        ["sensors", "Drain Sensors"],
                        ["bbmp", "BBMP Offices"],
                        ["catchment", "Urgent Perimeters"],
                      ].map(([k, label]) => (
                        <button
                          key={k}
                          type="button"
                          className={`layer-chip ${layers[k] ? "on" : ""}`}
                          onClick={() => setLayers((prev) => ({ ...prev, [k]: !prev[k] }))}
                        >
                          {label}
                        </button>
                      ))}
                    </div>
                  </div>

                  <div
                    ref={mapWrapperRef}
                    className={`map-wrap ${mapInteractive && !mapLocked ? "is-active" : "is-passive"}`}
                    onClick={() => {
                      if (!mapLocked && !mapInteractive) setMapInteractive(true);
                    }}
                  >
                    <div className={`map-mode-badge ${mapInteractive && !mapLocked ? "active" : ""}`}>
                      <span>
                        {mapLocked
                          ? "Map Locked · Scroll moves page"
                          : mapInteractive
                          ? "Map Active · Click outside or Esc to scroll page"
                          : "Click map to pan/zoom · Scroll moves page"}
                      </span>
                      {mapInteractive && !mapLocked && (
                        <button
                          type="button"
                          onClick={(e) => {
                            e.stopPropagation();
                            setMapInteractive(false);
                          }}
                        >
                          Exit Map
                        </button>
                      )}
                    </div>

                    <MapContainer
                      center={[12.9716, 77.5946]}
                      zoom={12}
                      className={`map ${mapInteractive && !mapLocked ? "map-active" : "map-passive"}`}
                      scrollWheelZoom={false}
                      wheelDebounceTime={60}
                      wheelPxPerZoomLevel={120}
                      doubleClickZoom={false}
                      boxZoom={false}
                      dragging={false}
                      touchZoom={false}
                      zoomSnap={0.5}
                      zoomDelta={0.5}
                      keyboard={false}
                      inertia
                      inertiaDeceleration={1600}
                      inertiaMaxSpeed={1400}
                    >
                      <TileLayer
                        key={tileConfig.url}
                        attribution={tileConfig.attr}
                        url={tileConfig.url}
                        keepBuffer={8}
                        updateWhenIdle={false}
                        updateWhenZooming={false}
                        maxNativeZoom={19}
                        maxZoom={19}
                        eventHandlers={{
                          tileerror: () => {
                            tileErrCountRef.current += 1;
                            if (basemap === "street" && !tileFallback && tileErrCountRef.current >= 2) {
                              setTileFallback(true);
                            }
                          },
                        }}
                      />
                      <MapController
                        regionFilter={regionFilter}
                        flyTarget={flyTarget}
                        panTarget={panTarget}
                        nodes={nodes}
                        mapActive={mapInteractive && !mapLocked}
                        onZoomChange={setMapZoom}
                      />

                      {layers.lines &&
                        rajakaluveLines.map((edge) => {
                          const lineRisk =
                            forecastHorizon === "t15"
                              ? edge.risk_t15_pct ?? edge.risk_pct
                              : forecastHorizon === "t30"
                              ? edge.risk_t30_pct ?? edge.risk_pct
                              : forecastHorizon === "t60"
                              ? edge.risk_t60_pct ?? edge.risk_pct
                              : edge.risk_pct ?? 10;
                          const ls = getLineRiskState(lineRisk);
                          return (
                            <React.Fragment key={edge.id}>
                              <Polyline
                                positions={edge.waypoints}
                                pathOptions={{
                                  color: ls.color,
                                  weight: 14,
                                  opacity: 0.22,
                                  lineCap: "round",
                                  lineJoin: "round",
                                }}
                              />
                              <Polyline
                                positions={edge.waypoints}
                                pathOptions={{
                                  color: ls.color,
                                  weight: 7,
                                  opacity: 0.84,
                                  lineCap: "round",
                                  lineJoin: "round",
                                }}
                              />
                              <Polyline
                                positions={edge.waypoints}
                                className={`drain-line-${ls.tier}`}
                                pathOptions={{
                                  color: "#f8fafc",
                                  weight: 2.5,
                                  opacity: 0.65,
                                  dashArray: "8 14",
                                  lineCap: "round",
                                }}
                              >
                                <MapTooltip sticky>
                                  <div>
                                    <b>{edge.valley}</b> ({edge.from_zone} → {edge.to_zone})
                                    <br />
                                    {forecastHorizon === "now"
                                      ? "Live Status"
                                      : `Predicted (${forecastHorizon.replace("t", "+")}m)`}:{" "}
                                    <b style={{ color: ls.color }}>{ls.label}</b> ({lineRisk}% risk)
                                  </div>
                                </MapTooltip>
                              </Polyline>
                            </React.Fragment>
                          );
                        })}

                      {visiblePlaces.map((place) => (
                        <PlaceMarker
                          key={place.id}
                          place={place}
                          compact={mapZoom < 13 && !CORE_PLACE_IDS.has(place.id)}
                          onClickPlace={handleMapPlaceClick}
                        />
                      ))}

                      {layers.bbmp && bbmpOffices.map((off) => <BbmpOfficeMarker key={off.id} office={off} />)}

                      {layers.sensors &&
                        nodes.map((node) => (
                          <DrainBeacon
                            key={node.drain.id}
                            node={node}
                            isSelected={selectedNode?.drain.id === node.drain.id}
                            showCatchment={layers.catchment}
                            onSelect={setSelectedId}
                            registerMarkerRef={(id, m) => {
                              if (m) markerRefs.current[id] = m;
                            }}
                          />
                        ))}

                      {/* Traffic Re-Routing Map Overlays */}
                      {trafficReroutes.map((rt) => (
                        <Circle
                          key={rt.corridor_id}
                          center={[rt.latitude, rt.longitude]}
                          radius={rt.diversion_active ? 320 : 220}
                          pathOptions={{
                            color: rt.diversion_active ? "#38bdf8" : "#f59e0b",
                            fillColor: rt.diversion_active ? "#38bdf8" : "#f59e0b",
                            fillOpacity: 0.18,
                            weight: 2,
                            dashArray: "5 5",
                          }}
                        >
                          <Popup>
                            <div className="map-popup">
                              <b>Traffic Re-Routing: {rt.road_name}</b>
                              <div>Status: <b>{rt.btp_status}</b> · Est. Delay ~{rt.estimated_delay_min}m</div>
                              <div>Detour: {rt.detour_route}</div>
                            </div>
                          </Popup>
                        </Circle>
                      ))}

                      {(snapshot?.incidents || []).slice(0, 10).map((inc) => (
                        <Circle
                          key={inc.ticket_code}
                          center={[inc.latitude, inc.longitude]}
                          radius={130}
                          pathOptions={{ color: "#f97316", fillColor: "#f97316", fillOpacity: 0.25, weight: 2 }}
                        >
                          <Popup>
                            <div className="map-popup">
                              <b>{inc.ticket_code} · {inc.drain_code}</b>
                              <div>{inc.location_name}</div>
                              {inc.before_photo_url && (
                                <img
                                  src={inc.before_photo_url}
                                  alt={inc.ticket_code}
                                  style={{ width: "100%", maxWidth: 180, borderRadius: 6, margin: "6px 0" }}
                                />
                              )}
                              <div>AI Scan: <b>{inc.before_ai_label}</b> ({inc.before_ai_confidence}%)</div>
                              <div>BBMP: <b>{inc.tagged_bbmp_office}</b> ({inc.bbmp_phone})</div>
                            </div>
                          </Popup>
                        </Circle>
                      ))}

                      {searchedPin && (
                        <Circle
                          center={[searchedPin.lat, searchedPin.lon]}
                          radius={240}
                          pathOptions={{ color: "#38bdf8", fillColor: "#38bdf8", fillOpacity: 0.24, weight: 2.5 }}
                        >
                          <Popup>
                            <div className="map-popup">
                              <b>{searchedPin.name}</b>
                              <div>{searchedPin.area}</div>
                              <div>Classification: <b>{searchedPin.riskTag}</b></div>
                              <div>Nearest Corridor: <b>{searchedPin.nearestDrain}</b></div>
                            </div>
                          </Popup>
                        </Circle>
                      )}
                    </MapContainer>
                  </div>

                  <div className="line-legend">
                    <span><i style={{ background: "#22c55e" }} /> Green = Safe (≤40%)</span>
                    <span><i style={{ background: "#eab308" }} /> Yellow = Watch / Potential (41–75%)</span>
                    <span><i style={{ background: "#ef4444" }} /> Red = Urgent / Blocked (&gt;75%)</span>
                    <span><i style={{ background: "#38bdf8" }} /> BTP Traffic Reroute Zone</span>
                  </div>
                </div>

                {/* Live Domino & Traffic Action Strip below Map when triggered */}
                {(dominoCascades.length > 0 || trafficReroutes.length > 0) && (
                  <div className="panel ops-cascade-strip">
                    <div className="panel-head">
                      <h2><GitBranch size={14} color="#f97316" /> Active Domino Spill &amp; Traffic Re-Routing Advisories</h2>
                      <button type="button" className="cp-locate-btn" onClick={() => setViewTab("domino")}>
                        Open Full Cascade &amp; Traffic View
                      </button>
                    </div>
                    <div className="ops-dt-cards">
                      {dominoCascades.slice(0, 2).map((cas) => (
                        <div key={cas.root_code} className="ops-dt-item">
                          <div>
                            <b>Domino Root: {cas.root_zone} ({cas.root_code})</b>
                            <small>
                              Propagates to {cas.affected_chain.map((h) => h.code).join(" → ")} (+{cas.affected_chain[0]?.spill_surge_lps} L/s)
                            </small>
                          </div>
                          {cas.fix_active ? (
                            <span className="deployed-pill">Contained</span>
                          ) : (
                            <button
                              type="button"
                              className="btn-oneclick-notify"
                              disabled={busyAction}
                              onClick={() => fixDominoCascade(cas.root_code)}
                            >
                              <Wrench size={12} /> Fix Domino Root
                            </button>
                          )}
                        </div>
                      ))}

                      {trafficReroutes.slice(0, 2).map((rt) => (
                        <div key={rt.corridor_id} className="ops-dt-item traffic">
                          <div>
                            <b>Traffic Reroute: {rt.road_name}</b>
                            <small>{rt.detour_route}</small>
                          </div>
                          {rt.diversion_active && rt.fix_active ? (
                            <span className="deployed-pill">Detour + Fix Live</span>
                          ) : (
                            <button
                              type="button"
                              className="handoff-chip wa"
                              disabled={busyAction}
                              onClick={() => rerouteTrafficCorridor(rt.drain_code, "FIX_CORRIDOR")}
                            >
                              <Route size={12} /> Reroute + Fix
                            </button>
                          )}
                        </div>
                      ))}
                    </div>
                  </div>
                )}
              </section>

              {/* RIGHT: SELECTED DRAIN TELEMETRY + NETWORK INTELLIGENCE + LOGS */}
              <section className="right-column">
                <div className="panel inspector-panel">
                  {selectedNode?.reading ? (
                    <>
                      <div className="inspector-head">
                        <div>
                          <div className="inspector-title-row">
                            <h3>
                              {selectedNode.drain.zone} · <span>{selectedNode.drain.code}</span>
                            </h3>
                            <span className={`sensor-pill ${selectedNode.reading.sensor_online !== false ? "on" : "off"}`}>
                              {selectedNode.reading.sensor_online !== false ? "Sensor Online" : "Sensor Offline"}
                            </span>
                            <button
                              type="button"
                              className={`auto-deploy-pill ${autoDeploySelected ? "on" : ""}`}
                              onClick={() => setAutoDeploySelected((v) => !v)}
                              title="Automatically deploy elevated risk on the selected corridor to nearest BBMP office"
                            >
                              Auto-Deploy: {autoDeploySelected ? "ON" : "OFF"}
                            </button>
                          </div>
                          <small>
                            BBMP Office: <b>{selectedNode.bbmp_nearest?.office_name}</b> ({selectedNode.bbmp_nearest?.phone}) ·{" "}
                            Rain: <b>{selectedNode.reading.rainfall_mm_hr} mm/h</b>
                          </small>
                        </div>

                        <div className="inspector-stats">
                          <div>
                            <small>Water Level</small>
                            <b>
                              {selectedNode.reading.water_level_cm} cm (
                              {Math.round((selectedNode.reading.water_level_cm / selectedNode.drain.depth_cm) * 100)}%)
                            </b>
                          </div>
                          <div>
                            <small>Speed / Flow</small>
                            <b>
                              {selectedNode.reading.water_speed_mps.toFixed(2)} m/s ·{" "}
                              {Math.round(selectedNode.reading.flow_rate_lps)}/{Math.round(selectedNode.drain.capacity_lps)} L/s
                            </b>
                          </div>
                          <div>
                            <small>Flow Risk Index</small>
                            <b
                              style={{
                                color: getLineRiskState(
                                  selectedNode.assessment?.flow_risk_index ?? selectedRiskScore
                                ).color,
                              }}
                            >
                              {selectedNode.assessment?.flow_risk_index ?? 10} (#{selectedNode.assessment?.flow_risk_rank ?? "-"})
                            </b>
                          </div>
                          <div>
                            <small>Blockage Risk</small>
                            <b
                              style={{
                                color:
                                  selectedNode.assessment?.blockage_state === "BLOCKED_NOW"
                                    ? "#ef4444"
                                    : selectedNode.assessment?.blockage_state === "HIGH_POTENTIAL"
                                    ? "#f97316"
                                    : selectedNode.assessment?.blockage_state === "MODERATE_POTENTIAL"
                                    ? "#eab308"
                                    : "#22c55e",
                              }}
                            >
                              {selectedNode.assessment?.potential_blockage_score ?? 0}%
                            </b>
                          </div>
                          {selectedNode.assessment?.time_to_overflow_min != null && (
                            <div>
                              <small>Overflow ETA</small>
                              <b style={{ color: "#f97316" }}>
                                ~{Math.round(selectedNode.assessment.time_to_overflow_min)}m
                              </b>
                            </div>
                          )}
                        </div>
                      </div>

                      <div className="mini-chart">
                        <ResponsiveContainer width="100%" height={80} minWidth={0}>
                          <ComposedChart data={history}>
                            <defs>
                              <linearGradient id="lvlGrad" x1="0" y1="0" x2="0" y2="1">
                                <stop offset="5%" stopColor="#22c55e" stopOpacity={0.35} />
                                <stop offset="95%" stopColor="#22c55e" stopOpacity={0.02} />
                              </linearGradient>
                            </defs>
                            <XAxis dataKey="time" hide />
                            <YAxis yAxisId="l" hide />
                            <YAxis yAxisId="r" orientation="right" hide domain={[0, 3.5]} />
                            <Tooltip
                              contentStyle={{
                                background: "#0b1524",
                                border: "1px solid #334155",
                                borderRadius: "8px",
                                fontSize: "11px",
                              }}
                            />
                            <Area
                              yAxisId="l"
                              type="monotone"
                              dataKey="level"
                              stroke="#22c55e"
                              strokeWidth={2}
                              fill="url(#lvlGrad)"
                              name="Water Depth (cm)"
                              isAnimationActive={false}
                            />
                            <Line
                              yAxisId="r"
                              type="monotone"
                              dataKey="speed"
                              stroke="#eab308"
                              strokeWidth={2.2}
                              dot={false}
                              name="Water Speed (m/s)"
                              isAnimationActive={false}
                            />
                          </ComposedChart>
                        </ResponsiveContainer>
                      </div>

                      <div className="plain-insight">
                        <div className="insight-top-row">
                          <div>
                            <b>Authority: {selectedNode.bbmp_nearest?.escalation_authority}</b>
                            <p>{selectedNode.assessment?.explanation}</p>
                          </div>
                          {selectedHasError && (
                            selectedIsDeployed ? (
                              <span className="deployed-pill">
                                <CheckCircle2 size={13} /> Deployed to BBMP
                              </span>
                            ) : (
                              <button
                                type="button"
                                className="btn-oneclick-notify"
                                disabled={busyAction}
                                onClick={() => notifyAuthorityOneClick(selectedNode.drain.code, true)}
                              >
                                <Siren size={13} /> Deploy to Authority
                              </button>
                            )
                          )}
                        </div>
                      </div>

                      <div className="xai-forecast-box">
                        <div className="forecast-strip">
                          <span className="sig-pill">{selectedNode.assessment?.signature || "CLEAN_FLOW"}</span>
                          <div className="horizon-chips">
                            <span>Now <b>{selectedNode.assessment?.risk_tier_10 ?? 10}%</b></span>
                            <span>+15m <b>{Math.round(selectedNode.assessment?.forecast_horizons?.t15?.risk_pct ?? 15)}%</b></span>
                            <span>+30m <b>{Math.round(selectedNode.assessment?.forecast_horizons?.t30?.risk_pct ?? 18)}%</b></span>
                            <span>+60m <b>{Math.round(selectedNode.assessment?.forecast_horizons?.t60?.risk_pct ?? 20)}%</b></span>
                          </div>
                        </div>
                        <div className="xai-bars">
                          {(selectedNode.assessment?.xai_drivers || []).slice(0, 3).map((d) => (
                            <div key={d.factor} className="xai-row" title={d.detail}>
                              <span className="xai-name">{d.factor}</span>
                              <div className="xai-track">
                                <div
                                  className="xai-fill"
                                  style={{
                                    width: `${Math.min(100, Math.max(4, Math.abs(d.impact_pct) * 2))}%`,
                                    background: d.impact_pct > 25 ? "#ef4444" : d.impact_pct > 10 ? "#eab308" : "#22c55e",
                                  }}
                                />
                              </div>
                              <span className="xai-val">
                                {d.impact_pct >= 0 ? `+${d.impact_pct}%` : `${d.impact_pct}%`}
                              </span>
                            </div>
                          ))}
                        </div>
                      </div>

                      {(selectedHasError || selectedAlert) && selectedNode.assessment?.engineer_solution && (
                        <div className="engineer-solution-box">
                          <div className="sol-head">
                            <div>
                              <b>Field Treatment Plan: {selectedNode.assessment.engineer_solution.title}</b>
                              <small className="sol-role">
                                Assigned: {selectedNode.bbmp_nearest?.authority_to_reach} · Est. Arrival ~
                                {selectedNode.bbmp_nearest?.estimated_arrival_min ?? 8} min
                              </small>
                            </div>
                            <span className={`sol-prio ${selectedNode.assessment.engineer_solution.priority === "IMMEDIATE" ? "urgent" : ""}`}>
                              {selectedNode.assessment.engineer_solution.priority}
                            </span>
                          </div>
                          <ul className="sol-steps">
                            {(selectedNode.assessment.engineer_solution.steps || []).map((st) => (
                              <li key={st}>{st}</li>
                            ))}
                          </ul>
                          <div className="sol-equip-row">
                            <small>Gear:</small>
                            {(selectedNode.assessment.engineer_solution.equipment || []).map((eq) => (
                              <span key={eq} className="equip-chip">{eq}</span>
                            ))}
                          </div>
                          <div className="convey-actions">
                            <span className="convey-label">Conveyance:</span>
                            <button
                              type="button"
                              className="handoff-chip wa"
                              disabled={busyAction}
                              onClick={() => conveyToEngineer("WHATSAPP", selectedNode.drain.code)}
                            >
                              WhatsApp Engineer
                            </button>
                            <button
                              type="button"
                              className="handoff-chip"
                              disabled={busyAction}
                              onClick={() => conveyToEngineer("SMS", selectedNode.drain.code)}
                            >
                              Dispatch SMS
                            </button>
                            <button
                              type="button"
                              className="btn-oneclick-notify"
                              disabled={busyAction}
                              onClick={() => notifyAuthorityOneClick(selectedNode.drain.code, true, selectedAlert?.id)}
                            >
                              <Siren size={12} /> Treat &amp; Dispatch
                            </button>
                          </div>
                        </div>
                      )}
                    </>
                  ) : (
                    <div className="empty">Select a Bengaluru drainage corridor on the map.</div>
                  )}
                </div>

                {/* NETWORK INTELLIGENCE TABS */}
                <div className="panel channels-panel">
                  <div className="panel-head">
                    <h2>Stormwater Network Intelligence ({nodes.length})</h2>
                    <div className="kpi-mini-row">
                      <span>Avg FRI: <b>{flowRiskSummary.avg_flow_risk_index ?? 12}</b></span>
                      <span>Flagged: <b>{blockageOutlook.existing_count ?? 0}/{blockageOutlook.potential_count ?? 0}</b></span>
                      <span>Alerts: <b>{alerts.length}</b></span>
                    </div>
                  </div>

                  <div className="panel-tabs" role="tablist">
                    {[
                      ["corridors", `Corridors (${nodes.length})`],
                      ["ranking", "Hydraulic Ranking"],
                      ["blockages", `Obstructions (${(blockageOutlook.existing_count ?? 0) + (blockageOutlook.potential_count ?? 0)})`],
                      ["bbmp", `BBMP SLA (${alerts.length})`],
                    ].map(([tabId, label]) => (
                      <button
                        key={tabId}
                        type="button"
                        role="tab"
                        aria-selected={rightTab === tabId}
                        className={`panel-tab-btn ${rightTab === tabId ? "active" : ""}`}
                        onClick={() => setRightTab(tabId)}
                      >
                        {label}
                      </button>
                    ))}
                  </div>

                  {rightTab === "corridors" && (
                    <div className="channels-grid scrollable">
                      {sortedNodes.map((node) => {
                        const { drain, reading, assessment } = node;
                        const riskScore = assessment?.flood_risk_score ?? 10;
                        const tier10 = assessment?.risk_tier_10 ?? 10;
                        const fri = assessment?.flow_risk_index ?? tier10;
                        const bState = assessment?.blockage_state || "LOW_POTENTIAL";
                        const ls = getLineRiskState(riskScore);
                        const speed = reading?.water_speed_mps ?? 1.2;
                        const isSelected = selectedNode?.drain.id === drain.id;
                        return (
                          <button
                            key={drain.id}
                            type="button"
                            className={`flow-tile tier-${ls.tier} ${isSelected ? "selected" : ""}`}
                            onClick={() => focusDrainByCode(drain.code)}
                          >
                            <div className="tile-top">
                              <b>{drain.zone}</b>
                              <span style={{ color: ls.color }}>{tier10}% · FRI {fri}</span>
                            </div>
                            <div className="tile-meta">
                              <span>{drain.code} · {speed.toFixed(2)} m/s</span>
                              <span
                                style={{
                                  color:
                                    bState === "BLOCKED_NOW"
                                      ? "#ef4444"
                                      : bState.includes("POTENTIAL") && bState !== "LOW_POTENTIAL"
                                      ? "#f97316"
                                      : ls.color,
                                }}
                              >
                                {bState === "BLOCKED_NOW"
                                  ? "BLOCKED"
                                  : bState === "HIGH_POTENTIAL"
                                  ? "HIGH POT."
                                  : bState === "MODERATE_POTENTIAL"
                                  ? "WATCH POT."
                                  : ls.short}
                              </span>
                            </div>
                          </button>
                        );
                      })}
                    </div>
                  )}

                  {rightTab === "ranking" && (
                    <div className="intel-scroll">
                      <div className="fri-summary-strip">
                        <span>Avg Index: <b>{flowRiskSummary.avg_flow_risk_index ?? 12}/100</b></span>
                        <span>Peak: <b>{flowRiskSummary.max_flow_risk_index ?? 12}/100</b> ({flowRiskSummary.top_drain_code || "—"})</span>
                        <span>Choked: <b>{flowRiskSummary.choked_count ?? 0}</b></span>
                        <span>Surcharged: <b>{flowRiskSummary.surcharged_count ?? 0}</b></span>
                      </div>

                      <div className="submode-row">
                        <button
                          type="button"
                          className={`submode-btn ${rankingMode === "trains" ? "active" : ""}`}
                          onClick={() => setRankingMode("trains")}
                        >
                          Drainage Valleys ({valleyLines.length})
                        </button>
                        <button
                          type="button"
                          className={`submode-btn ${rankingMode === "board" ? "active" : ""}`}
                          onClick={() => setRankingMode("board")}
                        >
                          Risk Leaderboard (#1–#{riskRanking.length})
                        </button>
                      </div>

                      {rankingMode === "trains" ? (
                        <div className="train-lines-wrap">
                          {valleyLines.map((line) => (
                            <div key={line.id} className="train-line-card">
                              <div className="train-line-head">
                                <span className="train-line-bar" style={{ background: line.color }} />
                                <b>{line.name}</b>
                                <small>{line.stations.length} stops</small>
                              </div>
                              <div className="train-track-scroll">
                                {line.stations.map((st, idx) => {
                                  const sigClass = st.signal === "RED" ? "red" : st.signal === "AMBER" ? "amber" : "green";
                                  const isSel = selectedNode?.drain.code === st.code;
                                  return (
                                    <React.Fragment key={st.code}>
                                      <button
                                        type="button"
                                        className={`train-station ${sigClass} ${isSel ? "selected" : ""}`}
                                        onClick={() => focusDrainByCode(st.code)}
                                      >
                                        <div className="station-top">
                                          <span className={`signal-bulb ${sigClass}`} />
                                          <b>{st.code}</b>
                                          <span className="station-fri">FRI {st.flow_risk_index}</span>
                                        </div>
                                        <div className="station-zone">{st.zone}</div>
                                        <div className="station-flow">
                                          {st.water_speed_mps.toFixed(2)} m/s · {Math.round(st.flow_utilization_pct)}% cap
                                        </div>
                                        {st.ai_regulation !== "CLEAR" && (
                                          <span className={`station-reg-tag ${sigClass}`}>{st.ai_regulation.replace("_", " ")}</span>
                                        )}
                                      </button>
                                      {idx < line.stations.length - 1 && (
                                        <div className={`track-connector ${sigClass}`}>
                                          <span className="track-train-pulse" />
                                          <span className="track-arrow">→</span>
                                        </div>
                                      )}
                                    </React.Fragment>
                                  );
                                })}
                              </div>
                            </div>
                          ))}
                        </div>
                      ) : (
                        <div className="rank-list">
                          {riskRanking.map((r) => {
                            const gradeColor =
                              r.flow_risk_grade === "CRITICAL"
                                ? "#ef4444"
                                : r.flow_risk_grade === "HIGH"
                                ? "#f97316"
                                : r.flow_risk_grade === "MODERATE"
                                ? "#eab308"
                                : "#22c55e";
                            const sigClass =
                              r.flow_risk_grade === "CRITICAL"
                                ? "red"
                                : r.flow_risk_grade === "HIGH" || r.flow_risk_grade === "MODERATE"
                                ? "amber"
                                : "green";
                            const utilPct = Math.min(100, Math.round(r.flow_utilization_pct || 0));
                            return (
                              <button
                                key={r.code}
                                type="button"
                                className={`rank-row train-board ${selectedNode?.drain.code === r.code ? "selected" : ""}`}
                                onClick={() => focusDrainByCode(r.code)}
                              >
                                <span className={`signal-bulb ${sigClass}`} />
                                <span className="rank-num">#{r.rank}</span>
                                <div className="rank-main">
                                  <b>{r.zone} <small>({r.code})</small></b>
                                  <div className="flow-track-mini">
                                    <div
                                      className="flow-track-fill"
                                      style={{ width: `${Math.max(8, utilPct)}%`, background: gradeColor }}
                                    />
                                  </div>
                                  <span>
                                    {r.flow_rate_lps}/{r.capacity_lps} L/s ({utilPct}%) · {r.water_speed_mps.toFixed(2)} m/s
                                  </span>
                                </div>
                                <span className="rank-score" style={{ color: gradeColor, borderColor: gradeColor }}>
                                  FRI {r.flow_risk_index}
                                </span>
                              </button>
                            );
                          })}
                        </div>
                      )}
                    </div>
                  )}

                  {rightTab === "blockages" && (
                    <div className="intel-scroll">
                      <div className="blockage-group-title">
                        Active Obstructions ({blockageOutlook.existing_blocked?.length || 0})
                      </div>
                      {blockageOutlook.existing_blocked?.length > 0 ? (
                        blockageOutlook.existing_blocked.map((b) => (
                          <button
                            key={b.code}
                            type="button"
                            className="blockage-item existing"
                            onClick={() => focusDrainByCode(b.code)}
                          >
                            <div className="blk-head">
                              <b>{b.zone} ({b.code})</b>
                              <span className="blk-badge red">BLOCKED {b.blockage_score}%</span>
                            </div>
                            <small>{b.reasons?.[0] || "Active obstruction detected"}</small>
                          </button>
                        ))
                      ) : (
                        <div className="empty-mini">No active obstructions detected across the network.</div>
                      )}

                      <div className="blockage-group-title" style={{ marginTop: 8 }}>
                        Predicted Bottleneck Corridors ({blockageOutlook.potential_blockages?.length || 0})
                      </div>
                      {blockageOutlook.potential_blockages?.length > 0 ? (
                        blockageOutlook.potential_blockages.map((p) => (
                          <button
                            key={p.code}
                            type="button"
                            className="blockage-item potential"
                            onClick={() => focusDrainByCode(p.code)}
                          >
                            <div className="blk-head">
                              <b>{p.zone} ({p.code})</b>
                              <span className={`blk-badge ${p.blockage_state === "HIGH_POTENTIAL" ? "orange" : "yellow"}`}>
                                {p.blockage_state === "HIGH_POTENTIAL" ? "HIGH POTENTIAL" : "MODERATE POT."} {p.potential_blockage_score}%
                              </span>
                            </div>
                            <small>{(p.reasons || []).slice(0, 2).join(" · ")}</small>
                          </button>
                        ))
                      ) : (
                        <div className="empty-mini">All remaining corridors show low blockage potential.</div>
                      )}
                    </div>
                  )}

                  {rightTab === "bbmp" && (
                    <div className="intel-scroll">
                      {alerts.length > 0 ? (
                        alerts.map((al) => (
                          <div key={al.id} className="bbmp-alert-row">
                            <div className="blk-head">
                              <b>{al.zone} ({al.drain_code}) · {al.risk_pct ?? 50}%</b>
                              <span className={`blk-badge ${al.severity === "CRITICAL" ? "red" : "yellow"}`}>{al.status}</span>
                            </div>
                            <small className="bbmp-target-line">
                              Sent to: <b>{al.bbmp_office_name || al.bbmp_nearest?.office_name}</b> ({al.bbmp_distance_km ?? al.bbmp_nearest?.distance_km} km · Tel {al.bbmp_phone || al.bbmp_nearest?.phone})
                            </small>
                            <div className="bbmp-resp-metrics">
                              <span>Response: <b>{al.dispatch_response_time_sec ?? 0.4}s</b></span>
                              <span>Crew ETA: <b>~{al.estimated_arrival_min ?? al.bbmp_nearest?.estimated_arrival_min ?? 9}m</b></span>
                              <span>SLA: <b>{al.sla_target_min ?? 20}m</b></span>
                            </div>
                            <div className="cp-alert-btns" style={{ marginTop: 5 }}>
                              <button
                                type="button"
                                className="cp-locate-btn"
                                onClick={() => {
                                  focusDrainByCode(al.drain_code, 16);
                                  setForcedPopupAlertId(al.id);
                                }}
                              >
                                Open Popup
                              </button>
                              <button
                                type="button"
                                className="handoff-chip wa"
                                disabled={busyAction}
                                onClick={() => conveyToEngineer("WHATSAPP", al.drain_code, al.message)}
                              >
                                WhatsApp
                              </button>
                              <button
                                type="button"
                                className="btn-resolve"
                                disabled={busyAction}
                                onClick={() => decideAlertAction(al.id, "RESOLVED")}
                              >
                                Resolve
                              </button>
                            </div>
                          </div>
                        ))
                      ) : (
                        <div className="empty-mini">
                          No active alerts. Escalations auto-route to the nearest BBMP SWD office with SLA tracking.
                        </div>
                      )}
                    </div>
                  )}
                </div>

                <div className="panel log-panel">
                  <div className="panel-head">
                    <h2><ClipboardList size={14} /> Authority Dispatch &amp; Audit Log</h2>
                    <button type="button" className="export-btn" onClick={exportShiftCsv} disabled={!logs.length}>
                      <Download size={11} /> CSV
                    </button>
                  </div>
                  <form className="quick-log-form" onSubmit={submitNote}>
                    <input
                      type="text"
                      aria-label="Record Bengaluru flood or inspection note"
                      placeholder="Record Bengaluru flood or inspection note..."
                      value={logNote}
                      onChange={(e) => setLogNote(e.target.value)}
                    />
                    <button type="submit" disabled={!logNote.trim() || busyAction}>
                      <Send size={12} /> Log
                    </button>
                  </form>
                  <div className="log-list">
                    {logs.length > 0 ? (
                      logs.slice(0, 4).map((l) => (
                        <div key={l.id} className="log-item">
                          <span className="log-tag">{l.drain_code}</span>
                          <span className="log-text">{l.note}</span>
                          <time>
                            {new Date(l.created_at).toLocaleTimeString([], {
                              hour: "2-digit",
                              minute: "2-digit",
                            })}
                          </time>
                        </div>
                      ))
                    ) : (
                      <div className="empty-mini">No shift entries recorded yet.</div>
                    )}
                  </div>
                </div>
              </section>
            </main>
          )}
        </div>
      </div>

      {/* THINKING AI ASSISTANT DOCK */}
      <div className="copilot-root">
        {!copilotOpen && (hasProblem || latestPreAlert) && (
          <div className={`copilot-alert-card ${isUnnotifiedProblem || latestPreAlert ? "alert-blink" : ""}`}>
            <div className="cp-alert-info" onClick={() => setCopilotOpen(true)}>
              <Siren size={16} />
              <div>
                <b>
                  {hasProblem
                    ? `${topProblemNode.drain.zone} (${topProblemNode.drain.code}) · ${topRiskPct}% RISK`
                    : latestPreAlert.title}
                </b>
                <small>
                  {hasProblem
                    ? isUnnotifiedProblem
                      ? "Flood alert detected! Click once to tell BBMP authority."
                      : `Sent to ${topAlertForProblem?.bbmp_office_name || topProblemNode.bbmp_nearest?.office_name} — open Thinking Assistant.`
                    : `${latestPreAlert.bbmp_office || "BBMP"} pre-notified (${latestPreAlert.response_sec ?? 0.3}s) · Open Briefing`}
                </small>
              </div>
            </div>
            {hasProblem ? (
              <button
                type="button"
                className="btn-oneclick-notify"
                disabled={busyAction}
                onClick={() => notifyAuthorityOneClick(topProblemNode.drain.code)}
              >
                {isUnnotifiedProblem ? "Tell Authority (1-Click)" : "Re-Notify Authority"}
              </button>
            ) : (
              <button
                type="button"
                className="cp-locate-btn"
                onClick={() => {
                  if (latestPreAlert?.drain_code) focusDrainByCode(latestPreAlert.drain_code);
                  setLatestPreAlert(null);
                  setCopilotOpen(true);
                }}
              >
                Inspect Pre-Alert
              </button>
            )}
          </div>
        )}

        {copilotOpen && (
          <div className="copilot-panel" role="dialog" aria-label="SmartDrain Thinking AI Assistant">
            <div className="copilot-head">
              <div className="copilot-title">
                <Brain size={18} color="#38bdf8" />
                <div>
                  <b>SmartDrain Thinking Assistant</b>
                  <small>{agent.llm_provider}</small>
                </div>
              </div>
              <div className="copilot-head-actions">
                <button
                  type="button"
                  className="popup-close"
                  title="Reset Chat"
                  aria-label="Reset AI Chat"
                  onClick={() =>
                    setCopilotMessages([
                      {
                        id: `init-${Date.now()}`,
                        sender: "ai",
                        text: "Thinking Assistant reset. Ask about overflow domino chains, Bengaluru traffic rerouting & fixes, obstruction outlook, hydraulic ranking, or BBMP dispatch ETAs.",
                        suggestions: [
                          "Analyze domino cascade",
                          "Traffic rerouting status",
                          "Obstruction forecast",
                          "Hydraulic risk ranking",
                        ],
                      },
                    ])
                  }
                >
                  <RotateCcw size={14} />
                </button>
                <button
                  type="button"
                  className="popup-close"
                  aria-label="Close Thinking Assistant"
                  onClick={() => setCopilotOpen(false)}
                >
                  <X size={16} />
                </button>
              </div>
            </div>

            {/* Live 4-Stage Thinking Chain Pipeline */}
            <div className="cp-brain-live">
              <div className="cp-brain-top">
                <span className={`reg-pulse-dot ${agent.enabled ? "" : "idle"}`} />
                <b>{agent.enabled ? "AUTONOMOUS THINKING ACTIVE" : "THINKING ASSISTANT STANDBY"}</b>
                <span>
                  Pre-Alerts: <b>{agent.regulation_stats?.pre_notified ?? 0}</b> · Recoveries:{" "}
                  <b>{agent.regulation_stats?.recoveries ?? 0}</b>
                </span>
              </div>
              <div className="thinking-chain-grid">
                {liveThinkingSteps.map((st) => (
                  <div key={st.stage} className={`think-step ${st.state}`}>
                    <small>{st.stage}</small>
                    <span>{st.text}</span>
                  </div>
                ))}
              </div>
            </div>

            {hasProblem && (
              <div className={`cp-top-alert ${isUnnotifiedProblem ? "alert-blink" : ""}`}>
                <div>
                  <b>{topProblemNode.drain.zone} ({topRiskPct}% Risk)</b>
                  <small>
                    Sent to: {topAlertForProblem?.bbmp_office_name || topProblemNode.bbmp_nearest?.office_name} · ETA ~
                    {topAlertForProblem?.estimated_arrival_min ?? topProblemNode.bbmp_nearest?.estimated_arrival_min ?? 9}m
                  </small>
                </div>
                <button
                  type="button"
                  className="btn-oneclick-notify"
                  disabled={busyAction}
                  onClick={() => {
                    if (!isUnnotifiedProblem && topAlertForProblem) {
                      setForcedPopupAlertId(topAlertForProblem.id);
                    } else {
                      notifyAuthorityOneClick(topProblemNode.drain.code);
                    }
                  }}
                >
                  <Siren size={13} /> {isUnnotifiedProblem ? "Tell Authority Now" : "Open BBMP Popup"}
                </button>
              </div>
            )}

            <div className="copilot-feed">
              {copilotMessages.map((m) => (
                <div key={m.id} className={`cp-msg ${m.sender} ${m.isAlert ? "is-alert" : ""}`}>
                  {m.reasoning_trace && (
                    <div className="cp-trace">
                      {m.reasoning_trace.map((step) => (
                        <div key={step}>{step}</div>
                      ))}
                    </div>
                  )}
                  <p>{m.text}</p>

                  {m.data?.type === "domino_cascades" && m.data.items?.length > 0 && (
                    <div className="cp-data-card">
                      <div className="cp-card-title">
                        <GitBranch size={12} /> Domino Overflow Chains ({m.data.items.length})
                      </div>
                      {m.data.items.map((c) => (
                        <button
                          key={c.root_code}
                          type="button"
                          className="cp-card-row"
                          onClick={() => focusDrainByCode(c.root_code)}
                        >
                          <span>
                            <b>{c.root_code}</b> → {c.affected_chain.map((h) => h.code).join("→")}
                          </span>
                          <span className={`cp-pill ${c.fix_active ? "green" : "red"}`}>
                            {c.fix_active ? "CONTAINED" : `${c.affected_count} HOPS`}
                          </span>
                        </button>
                      ))}
                    </div>
                  )}

                  {m.data?.type === "traffic_reroutes" && m.data.items?.length > 0 && (
                    <div className="cp-data-card">
                      <div className="cp-card-title">
                        <Route size={12} /> Traffic Re-Routing Advisories ({m.data.items.length})
                      </div>
                      {m.data.items.map((rt) => (
                        <button
                          key={rt.corridor_id}
                          type="button"
                          className="cp-card-row"
                          onClick={() => focusDrainByCode(rt.drain_code)}
                        >
                          <span><b>{rt.drain_code}</b> · {rt.road_name}</span>
                          <span className={`cp-pill ${rt.diversion_active ? "green" : "orange"}`}>
                            {rt.diversion_active ? "DETOUR ON" : `~${rt.estimated_delay_min}m`}
                          </span>
                        </button>
                      ))}
                    </div>
                  )}

                  {m.data?.type === "risk_ranking" && m.data.items?.length > 0 && (
                    <div className="cp-data-card">
                      <div className="cp-card-title">
                        <BarChart3 size={12} /> Flow Risk Ranking (Avg FRI {m.data.summary?.avg_flow_risk_index})
                      </div>
                      {m.data.items.map((r) => (
                        <button
                          key={r.code}
                          type="button"
                          className="cp-card-row"
                          onClick={() => focusDrainByCode(r.code)}
                        >
                          <span><b>#{r.rank}</b> {r.zone} ({r.code}) · {r.flow_rate_lps}/{r.capacity_lps} L/s</span>
                          <span className="cp-pill">{r.flow_risk_index} FRI</span>
                        </button>
                      ))}
                    </div>
                  )}

                  {m.data?.type === "blockage_outlook" && (
                    <div className="cp-data-card">
                      <div className="cp-card-title">
                        <Activity size={12} /> Existing &amp; Potential Blockages
                      </div>
                      {(m.data.existing || []).map((b) => (
                        <button
                          key={`ex-${b.code}`}
                          type="button"
                          className="cp-card-row"
                          onClick={() => focusDrainByCode(b.code)}
                        >
                          <span>{b.zone} ({b.code})</span>
                          <span className="cp-pill red">BLOCKED {b.blockage_score}%</span>
                        </button>
                      ))}
                      {(m.data.potential || []).map((p) => (
                        <button
                          key={`pot-${p.code}`}
                          type="button"
                          className="cp-card-row"
                          onClick={() => focusDrainByCode(p.code)}
                        >
                          <span>{p.zone} ({p.code})</span>
                          <span className="cp-pill orange">POTENTIAL {p.potential_blockage_score}%</span>
                        </button>
                      ))}
                    </div>
                  )}

                  {m.data?.type === "bbmp_dispatch" && m.data.alerts?.length > 0 && (
                    <div className="cp-data-card">
                      <div className="cp-card-title">
                        <Building2 size={12} /> Nearest BBMP Dispatch &amp; Response Time
                      </div>
                      {m.data.alerts.map((al) => (
                        <button
                          key={al.id || al.drain_code}
                          type="button"
                          className="cp-card-row"
                          onClick={() => {
                            focusDrainByCode(al.drain_code, 16);
                            setForcedPopupAlertId(al.id);
                          }}
                        >
                          <span><b>{al.drain_code}</b> → {al.bbmp_office_name}</span>
                          <span className="cp-pill green">
                            {al.dispatch_response_time_sec ?? 0.4}s · ETA ~{al.estimated_arrival_min ?? 9}m
                          </span>
                        </button>
                      ))}
                    </div>
                  )}

                  {/* Executable Domino / Traffic Fix CTA inside Assistant */}
                  {m.action_button && (
                    <div className="cp-alert-btns">
                      <button
                        type="button"
                        className="btn-oneclick-notify"
                        disabled={busyAction}
                        onClick={() =>
                          m.action_button.kind === "domino_fix"
                            ? fixDominoCascade(m.action_button.drain_code)
                            : rerouteTrafficCorridor(m.action_button.drain_code, "FIX_CORRIDOR")
                        }
                      >
                        <Wrench size={12} /> {m.action_button.label}
                      </button>
                    </div>
                  )}

                  {m.isAlert && m.drainCode && (
                    <div className="cp-alert-btns">
                      <button
                        type="button"
                        className="btn-oneclick-notify"
                        disabled={busyAction}
                        onClick={() => notifyAuthorityOneClick(m.drainCode)}
                      >
                        <Siren size={12} /> Tell Authority Now
                      </button>
                      <button
                        type="button"
                        className="cp-locate-btn"
                        onClick={() => focusDrainByCode(m.drainCode)}
                      >
                        <Navigation size={11} /> Locate on Map
                      </button>
                    </div>
                  )}

                  {!m.isAlert && m.locate_drain_code && (
                    <button
                      type="button"
                      className="cp-locate-btn"
                      onClick={() => focusDrainByCode(m.locate_drain_code)}
                    >
                      <Navigation size={11} /> Open {m.locate_drain_code} on Map
                    </button>
                  )}

                  {m.suggestions && (
                    <div className="cp-chips">
                      {m.suggestions.map((s) => (
                        <button key={s} type="button" disabled={copilotBusy} onClick={() => askCopilot(s)}>
                          {s}
                        </button>
                      ))}
                    </div>
                  )}
                </div>
              ))}
              {copilotBusy && (
                <div className="cp-msg ai typing">
                  <span>Thinking across live telemetry, domino cascades &amp; traffic corridors...</span>
                </div>
              )}
              <div ref={copilotFeedEndRef} />
            </div>

            <form
              className="copilot-input-row"
              onSubmit={(e) => {
                e.preventDefault();
                askCopilot();
              }}
            >
              <input
                type="text"
                aria-label="Ask Thinking Assistant"
                placeholder="Ask: domino effect / traffic rerouting / fix BSG-01..."
                value={copilotInput}
                disabled={copilotBusy}
                onChange={(e) => setCopilotInput(e.target.value)}
              />
              <button type="submit" disabled={copilotBusy || !copilotInput.trim()} aria-label="Send message">
                <Send size={14} />
              </button>
            </form>
          </div>
        )}

        <button
          type="button"
          className={`copilot-launcher ${hasProblem ? "has-issue" : ""} ${isUnnotifiedProblem || latestPreAlert ? "alert-blink" : ""}`}
          aria-label="Open SmartDrain Thinking AI Assistant"
          onClick={() => {
            setLatestPreAlert(null);
            setCopilotOpen((v) => !v);
          }}
        >
          {hasProblem || latestPreAlert ? <Siren size={18} /> : <Brain size={18} />}
          <span>
            {isUnnotifiedProblem
              ? `ALERT: ${topProblemNode.drain.zone} (${topRiskPct}%)`
              : latestPreAlert
              ? `PRE-ALERT: ${latestPreAlert.zone}`
              : "Thinking Assistant"}
          </span>
        </button>
      </div>

      {/* ENGINEER DISPATCH CONVEYANCE PREVIEW MODAL */}
      {dispatchPreview && (
        <div className="modal-backdrop" role="dialog" aria-label="Engineer Dispatch Brief">
          <div className="modal-card">
            <div className="popup-head">
              <div className="popup-title">
                <CheckCircle2 size={18} color="#22c55e" />
                <div>
                  <span className="popup-eyebrow" style={{ color: "#86efac" }}>
                    {dispatchPreview.channel} BRIEF CONVEYED · {dispatchPreview.sentAt}
                  </span>
                  <h3>{dispatchPreview.drain_code} → {dispatchPreview.bbmp_office}</h3>
                </div>
              </div>
              <button
                type="button"
                className="popup-close"
                aria-label="Close Dispatch Preview"
                onClick={() => setDispatchPreview(null)}
              >
                <X size={16} />
              </button>
            </div>

            <div className="dispatch-meta-row">
              <span>WhatsApp: <b>{dispatchPreview.target_whatsapp}</b></span>
              <span>Office Tel: <b>{dispatchPreview.target_phone}</b></span>
            </div>

            <pre className="dispatch-brief-pre">{dispatchPreview.conveyed_brief}</pre>

            <div className="popup-actions">
              {dispatchPreview.handoff_url && (
                <a
                  href={dispatchPreview.handoff_url}
                  target="_blank"
                  rel="noreferrer"
                  className={dispatchPreview.channel === "WHATSAPP" ? "btn-wa" : "btn-locate"}
                >
                  <ExternalLink size={13} /> Open {dispatchPreview.channel === "WHATSAPP" ? "WhatsApp" : "SMS App"}
                </a>
              )}
              <button
                type="button"
                className="handoff-chip"
                onClick={() => {
                  navigator.clipboard?.writeText(dispatchPreview.conveyed_brief || "");
                  setActionFeedback({ type: "ok", text: "Engineer dispatch brief copied to clipboard." });
                }}
              >
                <Copy size={12} /> Copy Message
              </button>
              <button type="button" className="handoff-chip" onClick={() => setDispatchPreview(null)}>
                Close
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

export default function App() {
  const isExternalSim =
    window.location.pathname === "/simulator" ||
    new URLSearchParams(window.location.search).get("mode") === "simulator";

  return isExternalSim ? <ExternalSimulator /> : <CommandCenter />;
}
