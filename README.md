# SmartDrain AI — Basavanagudi Urban Drainage & Early Warning System

An intelligent stormwater drainage monitoring, blockage detection, and authority-gated early warning command center built for **Basavanagudi, Bengaluru**.

> **Note:** Sensor telemetry and hydraulic simulations are synthetic demonstration data for hackathon prototyping and must not be used for real municipal emergency decisions.

## Core Capabilities
- **Real Basavanagudi GIS Network (`react-leaflet`)**: Live interactive map centered on Basavanagudi (`BMSCE Main Gate`, `Bull Temple Rd`, `Bugle Rock`, `NR Colony`, `Gandhi Bazaar`, `Nettakallappa Circle`, `Lalbagh West Gate`, `National College Outfall`) with animated upstream-to-downstream stormwater conduits and flood hazard spread zones.
- **Live Hydraulic Telemetry (`WebSocket`)**: Streams real-time water velocity (`m/s`), flow rate (`L/s`), water depth (`cm` & `%`), rainfall intensity (`mm/hr`), blockage probability, and predicted **time-to-overflow ETA (min)**.
- **AI Blockage & Flood Early-Warning Engine**: Detects obstructions early via velocity-depth mismatch (`low water speed + rising depth`) before street flooding occurs.
- **Interactive Simulation Deck**: Trigger `Normal Flow`, `Monsoon Surge`, or `Cloudburst`, inject/clear blockages on any drain, open relief diversion gates, or adjust simulation speed live.
- **Authority-Only Decision Control**: AI never auto-broadcasts public panic alerts. Authorities explicitly choose to **Issue Public Flood Alert**, **Dispatch Desilting Crew**, **Activate Relief Diversion**, or **Resolve**.
- **Screen-Level Operational State Transitions**: Entire command-center viewport transforms across `NORMAL` -> `WATCH` -> `WARNING` -> `CRITICAL / PUBLIC ALERT ACTIVE`.

## Run Backend (Windows PowerShell)

```powershell
cd backend
.\.venv\Scripts\Activate.ps1
uvicorn app.main:app --reload
```

Backend API: `http://localhost:8000` (Swagger docs at `http://localhost:8000/docs`)

## Run Frontend (New Terminal)

```powershell
cd frontend
npm run dev
```

Dashboard: `http://localhost:5173`

## Run Backend Tests

```powershell
cd backend
$env:PYTHONPATH="."
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```
