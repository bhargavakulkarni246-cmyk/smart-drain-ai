import React, { useEffect, useMemo, useState } from "react";
import {
  Activity,
  AlertTriangle,
  Camera,
  CheckCircle2,
  Droplets,
  ExternalLink,
  Navigation,
  Play,
  Radio,
  RotateCcw,
  Upload,
  Waves,
  Wifi,
} from "lucide-react";
import { BENGALURU_PLACES } from "./bengaluruPlaces";

const getWsUrl = () => {
  const proto = window.location.protocol === "https:" ? "wss" : "ws";
  return `${proto}://${window.location.host}/ws/live`;
};

export default function ExternalSimulator() {
  const [snapshot, setSnapshot] = useState(null);
  const [wsConnected, setWsConnected] = useState(false);
  const [targetDrain, setTargetDrain] = useState("BSG-01");
  const [blockagePct, setBlockagePct] = useState(88);
  const [rainfallMm, setRainfallMm] = useState(46);
  const [autoStream, setAutoStream] = useState(false);
  const [busy, setBusy] = useState(false);
  const [feedback, setFeedback] = useState(null);
  const [lanSimUrl, setLanSimUrl] = useState(`${window.location.origin}/simulator`);

  // Field Photo Incident Injector state (EXIF GPS + Place Match -> Main Screen Map)
  const [photoFileName, setPhotoFileName] = useState("");
  const [photoB64, setPhotoB64] = useState("");
  const [photoPlaceQuery, setPhotoPlaceQuery] = useState("");
  const [photoDesc, setPhotoDesc] = useState("");
  const [photoBusy, setPhotoBusy] = useState(false);
  const [photoResult, setPhotoResult] = useState(null);

  useEffect(() => {
    fetch("/api/health")
      .then((r) => (r.ok ? r.json() : null))
      .then((h) => {
        if (h?.simulator_lan_url && (window.location.hostname === "localhost" || window.location.hostname === "127.0.0.1")) {
          setLanSimUrl(h.simulator_lan_url);
        }
      })
      .catch(() => {});

    fetch("/api/network")
      .then((r) => (r.ok ? r.json() : null))
      .then((d) => d && setSnapshot(d))
      .catch(() => {});

    let ws;
    let timer;
    const connect = () => {
      ws = new WebSocket(getWsUrl());
      ws.onopen = () => setWsConnected(true);
      ws.onclose = () => {
        setWsConnected(false);
        timer = setTimeout(connect, 2000);
      };
      ws.onerror = () => ws.close();
      ws.onmessage = (evt) => {
        try {
          const msg = JSON.parse(evt.data);
          if (msg.type === "tick") setSnapshot(msg);
        } catch {
          // ignore
        }
      };
    };
    connect();
    return () => {
      clearTimeout(timer);
      if (ws) ws.close();
    };
  }, []);

  const nodes = snapshot?.nodes || [];
  const sortedNodes = useMemo(
    () =>
      [...nodes].sort(
        (a, b) => (b.assessment?.flood_risk_score ?? 0) - (a.assessment?.flood_risk_score ?? 0)
      ),
    [nodes]
  );

  async function runSimulation(drainCode, pct, rain, stream) {
    setBusy(true);
    setFeedback(null);
    try {
      const res = await fetch("/api/simulation/custom", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          drain_code: drainCode,
          rainfall_mm_hr: Number(rain),
          blockage_severity: Math.max(0, Math.min(1, Number(pct) / 100)),
          auto_stream: Boolean(stream),
        }),
      });
      if (res.ok) {
        const data = await res.json();
        setSnapshot(data);
        setFeedback({
          type: "ok",
          text: `Live Update Sent -> ${drainCode} (${pct}% blockage, ${rain} mm/hr). Check Main Command Screen now!`,
        });
      } else {
        setFeedback({ type: "err", text: "Failed to trigger simulation on server." });
      }
    } catch (err) {
      setFeedback({ type: "err", text: `Connection error: ${err.message}` });
    } finally {
      setBusy(false);
    }
  }

  async function resetAllGreen() {
    setBusy(true);
    try {
      const res = await fetch("/api/simulation/reset", { method: "POST" });
      if (res.ok) {
        setSnapshot(await res.json());
        setFeedback({ type: "ok", text: "All 20 Bengaluru corridors reset to Green calm state." });
      }
    } finally {
      setBusy(false);
    }
  }

  function handlePhotoFileChange(e) {
    const file = e.target.files?.[0];
    if (!file) return;
    setPhotoFileName(file.name);
    setPhotoResult(null);
    const reader = new FileReader();
    reader.onload = () => setPhotoB64(String(reader.result || ""));
    reader.readAsDataURL(file);
  }

  async function handlePhotoUploadSubmit(e) {
    e.preventDefault();
    if (!photoB64) return;
    setPhotoBusy(true);
    setPhotoResult(null);
    try {
      let resolvedLat = null;
      let resolvedLon = null;
      let matchedDrain = targetDrain !== "ALL" ? targetDrain : "AUTO";
      const pq = photoPlaceQuery.trim().toLowerCase();

      if (pq) {
        const placeHit = BENGALURU_PLACES.find(
          (p) => p.name.toLowerCase().includes(pq) || p.area.toLowerCase().includes(pq)
        );
        if (placeHit) {
          resolvedLat = placeHit.lat;
          resolvedLon = placeHit.lon;
          matchedDrain = placeHit.nearestDrain;
        } else {
          const drainHit = nodes.find(
            (n) =>
              n.drain.code.toLowerCase() === pq ||
              n.drain.zone.toLowerCase().includes(pq) ||
              n.drain.name.toLowerCase().includes(pq)
          );
          if (drainHit) {
            resolvedLat = drainHit.drain.latitude;
            resolvedLon = drainHit.drain.longitude;
            matchedDrain = drainHit.drain.code;
          } else {
            try {
              const geoUrl = `https://nominatim.openstreetmap.org/search?format=json&limit=1&bounded=1&viewbox=77.38,13.18,77.82,12.78&q=${encodeURIComponent(
                `${photoPlaceQuery.trim()}, Bengaluru, Karnataka`
              )}`;
              const geoRes = await fetch(geoUrl);
              const geoData = await geoRes.json();
              if (Array.isArray(geoData) && geoData.length > 0) {
                resolvedLat = parseFloat(geoData[0].lat);
                resolvedLon = parseFloat(geoData[0].lon);
                matchedDrain = "AUTO";
              }
            } catch {
              // fallback to EXIF GPS or selected corridor
            }
          }
        }
      }

      const res = await fetch("/api/incidents/scan", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          drain_code: matchedDrain || "AUTO",
          reporter_name: "Field Simulator Reporter",
          description: photoDesc.trim() || `Field photo (${photoPlaceQuery.trim() || photoFileName || "Bengaluru"})`,
          before_photo_b64: photoB64,
          filename: photoFileName || null,
          place_query: photoPlaceQuery.trim() || null,
          latitude: resolvedLat,
          longitude: resolvedLon,
        }),
      });
      const data = await res.json();
      if (!res.ok) {
        setPhotoResult({ ok: false, error: data?.detail || "Photo upload failed" });
        return;
      }
      if (data.snapshot) setSnapshot(data.snapshot);
      setPhotoResult({ ok: true, data });
      setFeedback({
        type: "ok",
        text: `Photo ${data.ticket_code} sent -> ${data.nearest_drain_code} (${data.gps_source}: ${data.latitude.toFixed(5)}, ${data.longitude.toFixed(5)}) -> Main Screen updated!`,
      });
    } catch (err) {
      setPhotoResult({ ok: false, error: `Upload error: ${err.message}` });
    } finally {
      setPhotoBusy(false);
    }
  }

  const lanUrl = lanSimUrl;

  return (
    <div className="ext-sim-shell">
      <header className="topbar">
        <div className="topbar-left">
          <div className="brand">
            <div className="brand-icon">
              <Radio size={18} />
            </div>
            <div>
              <b>
                SmartDrain <span>External Simulator</span>
              </b>
              <small>REMOTE FIELD INJECTOR · UPDATES MAIN SCREEN LIVE</small>
            </div>
          </div>
        </div>
        <div className="topbar-right">
          <div className={`auth-pill ${wsConnected ? "signed-in" : ""}`}>
            <Wifi size={13} />
            <span>{wsConnected ? "LIVE CONNECTED TO SERVER" : "RECONNECTING..."}</span>
          </div>
          <a href="/" className="pill-btn active" target="_blank" rel="noreferrer">
            <ExternalLink size={12} /> Open Main Screen
          </a>
        </div>
      </header>

      <main className="ext-sim-grid">
        <section className="panel">
          <div className="panel-head">
            <h2>
              <Activity size={16} /> Remote Flood &amp; Blockage Injector
            </h2>
            <span className="badge-count">Multi-Tab / Multi-Laptop Ready</span>
          </div>

          <div className="clarity-banner">
            <b>Connected Host URL:</b> <code>{lanUrl}</code> — Open this URL on another laptop or browser tab. Any
            simulation triggered here streams in real time via WebSocket to the Main Bengaluru Command Screen.
          </div>

          <div className="sim-preset-row" style={{ marginTop: 12 }}>
            <button
              type="button"
              className="pill-btn"
              disabled={busy}
              onClick={() => {
                setBlockagePct(55);
                setRainfallMm(24);
                runSimulation(targetDrain, 55, 24, false);
              }}
            >
              Warning &gt;40% (Yellow)
            </button>
            <button
              type="button"
              className="pill-btn"
              disabled={busy}
              onClick={() => {
                setBlockagePct(90);
                setRainfallMm(48);
                runSimulation(targetDrain, 90, 48, false);
              }}
            >
              Critical Blockage &gt;75% (Red)
            </button>
            <button
              type="button"
              className="pill-btn"
              disabled={busy}
              onClick={() => {
                setTargetDrain("BLR-18");
                setBlockagePct(92);
                setRainfallMm(62);
                runSimulation("BLR-18", 92, 62, false);
              }}
            >
              Manyata Tech Park Flood
            </button>
            <button
              type="button"
              className="pill-btn"
              disabled={busy}
              onClick={() => {
                setTargetDrain("BLR-08");
                setBlockagePct(90);
                setRainfallMm(60);
                runSimulation("BLR-08", 90, 60, false);
              }}
            >
              Silk Board / ORR Surge
            </button>
            <button
              type="button"
              className="pill-btn"
              disabled={busy}
              onClick={() => {
                setTargetDrain("ALL");
                setBlockagePct(85);
                setRainfallMm(75);
                setAutoStream(true);
                runSimulation("ALL", 85, 75, true);
              }}
            >
              Bengaluru Cloudburst (ALL)
            </button>
          </div>

          <form
            className="scan-form"
            style={{ marginTop: 14 }}
            onSubmit={(e) => {
              e.preventDefault();
              runSimulation(targetDrain, blockagePct, rainfallMm, autoStream);
            }}
          >
            <label>
              Target Bengaluru Location / Drain
              <select value={targetDrain} onChange={(e) => setTargetDrain(e.target.value)}>
                <option value="ALL">ALL 20 BENGALURU CORRIDORS (City-Wide)</option>
                {nodes.map((n) => (
                  <option key={n.drain.code} value={n.drain.code}>
                    {n.drain.code} · {n.drain.zone} — {n.drain.name}
                  </option>
                ))}
              </select>
            </label>

            <div className="two-col-inputs">
              <label>
                Blockage Severity: <b>{blockagePct}%</b>
                <input
                  type="range"
                  min="0"
                  max="100"
                  step="5"
                  value={blockagePct}
                  onChange={(e) => setBlockagePct(Number(e.target.value))}
                />
              </label>
              <label>
                Rainfall Intensity: <b>{rainfallMm} mm/hr</b>
                <input
                  type="range"
                  min="0"
                  max="130"
                  step="2"
                  value={rainfallMm}
                  onChange={(e) => setRainfallMm(Number(e.target.value))}
                />
              </label>
            </div>

            <label className="stream-check">
              <input
                type="checkbox"
                checked={autoStream}
                onChange={(e) => setAutoStream(e.target.checked)}
              />
              <span>Auto-Stream Continuous Hydraulic Ticks (Cascade downstream valleys)</span>
            </label>

            <div className="popup-actions">
              <button type="submit" className="btn-primary-full" style={{ flex: 1 }} disabled={busy}>
                <Play size={14} /> Trigger Live Simulation on Main Screen
              </button>
              <button type="button" className="btn-resolve" disabled={busy} onClick={resetAllGreen}>
                <RotateCcw size={14} /> Reset All Green
              </button>
            </div>

            {feedback && <div className={`form-msg ${feedback.type}`}>{feedback.text}</div>}
          </form>

          <div className="sim-photo-divider" />

          <div className="panel-head" style={{ marginTop: 12 }}>
            <h2>
              <Camera size={16} /> Field Photo Incident Injector (EXIF GPS &amp; AI Scan)
            </h2>
            <span className="badge-count">Jumps Main Map to Exact Spot</span>
          </div>
          <form className="photo-scan-form" onSubmit={handlePhotoUploadSubmit}>
            <label className="photo-dropzone">
              <Upload size={18} color="#38bdf8" />
              <span>{photoFileName || "Select drain / flood photo (JPG, PNG, WEBP)"}</span>
              <input type="file" accept="image/*" onChange={handlePhotoFileChange} />
            </label>

            {photoB64 && <img src={photoB64} alt="Field preview" className="photo-preview-img" />}

            <div className="two-col-inputs">
              <label className="modal-field">
                <span>Location / Landmark (optional if photo has EXIF GPS)</span>
                <input
                  type="text"
                  list="sim-blr-places"
                  placeholder="e.g. Silk Board, Manyata, Koramangala..."
                  value={photoPlaceQuery}
                  onChange={(e) => setPhotoPlaceQuery(e.target.value)}
                />
                <datalist id="sim-blr-places">
                  {BENGALURU_PLACES.map((p) => (
                    <option key={p.id} value={p.name} />
                  ))}
                  {nodes.map((n) => (
                    <option key={n.drain.code} value={`${n.drain.zone} (${n.drain.code})`} />
                  ))}
                </datalist>
              </label>
              <label className="modal-field">
                <span>Incident Note</span>
                <input
                  type="text"
                  placeholder="e.g. Debris choking inlet"
                  value={photoDesc}
                  onChange={(e) => setPhotoDesc(e.target.value)}
                />
              </label>
            </div>

            <button type="submit" className="btn-locate" disabled={!photoB64 || photoBusy}>
              <Navigation size={13} /> {photoBusy ? "Analyzing & Sending to Main Map..." : "Send Photo Incident to Main Screen"}
            </button>

            {photoResult && (
              <div className={`form-msg ${photoResult.ok ? "ok" : "err"}`}>
                {photoResult.ok
                  ? `Ticket ${photoResult.data.ticket_code} -> ${photoResult.data.nearest_drain_code} (${photoResult.data.gps_source}) · BBMP: ${photoResult.data.bbmp_tagged?.office_name}`
                  : photoResult.error}
              </div>
            )}
          </form>
        </section>

        <section className="panel">
          <div className="panel-head">
            <h2>
              <Waves size={16} /> Live Synchronized Bengaluru Network ({nodes.length} Corridors)
            </h2>
            <span className="sub-note">Mirrors Main Screen state in real time</span>
          </div>
          <div className="channels-grid">
            {sortedNodes.map((n) => {
              const risk = n.assessment?.risk_tier_10 ?? 10;
              const score = n.assessment?.flood_risk_score ?? 10;
              const tier = score > 75 ? "red" : score > 40 ? "yellow" : "green";
              const color = score > 75 ? "#ef4444" : score > 40 ? "#eab308" : "#22c55e";
              return (
                <button
                  key={n.drain.code}
                  type="button"
                  className={`flow-tile tier-${tier} ${targetDrain === n.drain.code ? "selected" : ""}`}
                  onClick={() => setTargetDrain(n.drain.code)}
                >
                  <div className="tile-top">
                    <b>{n.drain.zone}</b>
                    <span style={{ color }}>{risk}%</span>
                  </div>
                  <div className="tile-meta">
                    <span>{n.drain.code} · {n.reading?.water_speed_mps?.toFixed(2) ?? "1.40"} m/s</span>
                    <span style={{ color }}>
                      {score > 75 ? (
                        <AlertTriangle size={11} />
                      ) : score > 40 ? (
                        <Droplets size={11} />
                      ) : (
                        <CheckCircle2 size={11} />
                      )}
                    </span>
                  </div>
                </button>
              );
            })}
          </div>
        </section>
      </main>
    </div>
  );
}
